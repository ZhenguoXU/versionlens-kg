"""Conservative P0 AST analysis; scanned code is never executed."""
import ast
import tokenize
from collections import Counter
from dataclasses import dataclass
from pathlib import Path


def parse_source(file_path):
    # Match Python source decoding: UTF-8 (including BOM) or PEP 263 cookie.
    # tokenize.open only reads text; it does not import or execute the file.
    try:
        with tokenize.open(str(file_path)) as stream:
            source = stream.read()
    except LookupError as error:
        # E.g. a declared codec exists but is not a text encoding.
        raise SyntaxError(f"invalid Python source encoding: {error}") from error
    return source, ast.parse(source, filename=str(file_path))


@dataclass(frozen=True)
class _Binding:
    kind: str
    origin: tuple | None = None


_UNKNOWN = _Binding("unknown")
_PATH_CLASS = _Binding("path_class")
_PATHLIB = _Binding("pathlib")
_GLOB_MODULE = _Binding("glob_module")
_OTHER = _Binding("other")


class _Writes(ast.NodeVisitor):
    """Names bound in one lexical scope, without descending into child scopes."""
    def __init__(self, statements):
        self.names = Counter()
        self.star_import = False
        self.declarations = set()
        for statement in statements:
            self.visit(statement)

    def visit_Name(self, node):
        if isinstance(node.ctx, (ast.Store, ast.Del)):
            self.names[node.id] += 1

    def visit_Import(self, node):
        for alias in node.names:
            self.names[alias.asname or alias.name.split(".")[0]] += 1

    def visit_ImportFrom(self, node):
        for alias in node.names:
            if alias.name == "*":
                self.star_import = True
            else:
                self.names[alias.asname or alias.name] += 1

    def visit_FunctionDef(self, node):
        self.names[node.name] += 1

    visit_AsyncFunctionDef = visit_FunctionDef
    visit_ClassDef = visit_FunctionDef

    def visit_Lambda(self, node):
        pass

    def visit_Global(self, node):
        self.declarations.update(node.names)

    visit_Nonlocal = visit_Global

    def visit_ExceptHandler(self, node):
        if node.name:
            self.names[node.name] += 1
        self.generic_visit(node)

    def visit_MatchAs(self, node):
        if node.name:
            self.names[node.name] += 1
        self.generic_visit(node)

    def visit_MatchStar(self, node):
        if node.name:
            self.names[node.name] += 1

    def visit_MatchMapping(self, node):
        if node.rest:
            self.names[node.rest] += 1
        self.generic_visit(node)


def _merge(left, right):
    """A binding survives a branch join only when both paths agree."""
    return {
        name: left[name]
        for name in left.keys() & right.keys()
        if left[name] == right[name]
    }


class _Analyzer:
    def __init__(self, source, tree, file_path):
        self.source = source
        self.tree = tree
        self.file_path = str(file_path)
        self.records = {}
        self.by_position = {}
        self.module_writes = _Writes(tree.body)
        self.unsafe_globals = {
            name for node in ast.walk(tree) if isinstance(node, ast.Global)
            for name in node.names
        }
        # Explicit dynamic namespace/attribute mutation can invalidate a
        # simple binding analysis even across a later import. Reject facts
        # conservatively for this file rather than claiming soundness.
        self.dynamic_mutation = any(
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id in {"exec", "eval", "setattr", "delattr", "globals", "locals", "vars"}
            or isinstance(node, ast.Attribute) and isinstance(node.ctx, (ast.Store, ast.Del))
            for node in ast.walk(tree)
        )
        for node in ast.walk(tree):
            if isinstance(node, ast.Call):
                pos = self.position(node)
                record = {
                    "file": self.file_path,
                    "line": node.lineno,
                    "column_utf8": node.col_offset,
                    "end_line": node.end_lineno,
                    "end_column_utf8": node.end_col_offset,
                    "expression": self.text(node),
                    "api": None,
                    "api_resolution": "unknown",
                    "receiver": self.text(node.func.value) if isinstance(node.func, ast.Attribute) else None,
                    "pattern": None,
                    "pattern_known": False,
                    "arguments": [self.text(arg) for arg in node.args],
                    "keywords": [{"name": kw.arg, "expression": self.text(kw.value)} for kw in node.keywords],
                    "loop_target": None,
                    "downstream": [],
                    "context_status": "unknown",
                    "loop_body_supported": False,
                }
                self.records[node] = record
                self.by_position[pos] = record

    @staticmethod
    def position(node):
        return (node.lineno, node.col_offset, node.end_lineno, node.end_col_offset)

    def text(self, node):
        return ast.get_source_segment(self.source, node)

    def binding(self, node, env):
        if isinstance(node, ast.Name):
            if node.id in self.unsafe_globals:
                return _UNKNOWN
            return env.get(node.id, _UNKNOWN)
        if isinstance(node, ast.Attribute) and node.attr == "Path":
            if self.binding(node.value, env) == _PATHLIB:
                return _PATH_CLASS
        if isinstance(node, ast.Call) and self.binding(node.func, env) == _PATH_CLASS:
            return _Binding("path", self.position(node))
        if isinstance(node, (ast.Constant, ast.List, ast.Tuple, ast.Dict, ast.Set)):
            return _OTHER
        return _UNKNOWN

    def call_api(self, node, env):
        if self.binding(node.func, env) == _PATH_CLASS:
            return "pathlib.Path"
        if isinstance(node.func, ast.Attribute):
            receiver = self.binding(node.func.value, env)
            if receiver.kind in {"path", "glob_result"} and node.func.attr in {"glob", "iterdir", "is_dir"}:
                return "pathlib.Path." + node.func.attr
            if receiver == _GLOB_MODULE and node.func.attr == "glob":
                return "glob.glob"
        return None

    def pattern(self, node):
        if any(isinstance(arg, ast.Starred) for arg in node.args) or any(kw.arg is None for kw in node.keywords):
            return None
        positional = list(node.args)
        keywords = [kw.value for kw in node.keywords if kw.arg == "pattern"]
        if len(positional) + len(keywords) != 1:
            return None
        value = (positional + keywords)[0]
        return value.value if isinstance(value, ast.Constant) and isinstance(value.value, str) else None

    def expr(self, node, env, guards, uncertain):
        if node is None:
            return
        # Comprehensions, lambdas and assignment expressions need a separate
        # data-flow model. Their calls remain visible but unresolved.
        if isinstance(node, (ast.Lambda, ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp, ast.NamedExpr)):
            if any(isinstance(child, ast.NamedExpr) for child in ast.walk(node)):
                env.clear()
            return
        for child in ast.iter_child_nodes(node):
            # Short-circuit or conditional expression evaluation is not
            # modeled as proof of an unconditionally reached downstream use.
            self.expr(child, env, guards, uncertain or isinstance(node, (ast.BoolOp, ast.IfExp)))
        if not isinstance(node, ast.Call):
            return
        record = self.records[node]
        api = self.call_api(node, env)
        record["api"] = api
        if api is not None:
            record["api_resolution"] = "resolved"
        elif isinstance(node.func, ast.Attribute) and self.binding(node.func.value, env) == _OTHER:
            record["api_resolution"] = "known_non_path_receiver"
        if api == "pathlib.Path.glob":
            pattern = self.pattern(node)
            record["pattern"] = pattern
            record["pattern_known"] = pattern is not None
        if api == "pathlib.Path.iterdir" and not node.args and not node.keywords:
            receiver = self.binding(node.func.value, env)
            if receiver.kind != "glob_result":
                return
            source_call = self.by_position[receiver.origin]
            same = [g for g in guards if g["binding"] == receiver]
            status = ("unknown" if uncertain else "same_object_is_dir" if same
                      else "other_object_is_dir" if guards else "no_recognized_guard")
            relevant = same or guards
            source_call["downstream"].append({
                "api": api,
                "line": node.lineno,
                "column_utf8": node.col_offset,
                "expression": record["expression"],
                "receiver": record["receiver"],
                "guard_status": status,
                "guards": [{"line": g["line"], "expression": g["expression"], "receiver": g["receiver"]}
                           for g in relevant],
            })

    def guard(self, node, env):
        if (
            isinstance(node, ast.Call)
            and self.call_api(node, env) == "pathlib.Path.is_dir"
            and not node.args and not node.keywords
            and isinstance(node.func.value, ast.Name)
        ):
            return {"binding": self.binding(node.func.value, env), "line": node.lineno,
                    "expression": self.text(node), "receiver": node.func.value.id}
        return None

    @staticmethod
    def assign(target, value, env):
        if isinstance(target, ast.Name):
            env[target.id] = value
        else:
            # Destructuring and attribute or subscript writes are not resolved.
            for node in ast.walk(target):
                if isinstance(node, ast.Name) and isinstance(node.ctx, (ast.Store, ast.Del)):
                    env.pop(node.id, None)

    def imports(self, node, env):
        for alias in node.names:
            if alias.name == "*":
                env.clear()
                continue
            if isinstance(node, ast.Import):
                name = alias.asname or alias.name.split(".")[0]
                value = {"pathlib": _PATHLIB, "glob": _GLOB_MODULE}.get(alias.name, _UNKNOWN)
            else:
                name = alias.asname or alias.name
                value = _PATH_CLASS if node.level == 0 and node.module == "pathlib" and alias.name == "Path" else _UNKNOWN
            env[name] = value

    def supported_loop_body(self, statements, target, safe_builtins):
        """Recognize only the narrow non-escaping loop form for exclusion.

        Every statement must be a direct iterdir use (possibly wrapped in
        list()), a direct positive is_dir guard, or pass. Other constructs
        may be scanned for risk evidence, but cannot establish exclusion.
        """
        def direct_method(node, name):
            return (isinstance(node, ast.Call) and not node.args and not node.keywords
                    and isinstance(node.func, ast.Attribute)
                    and isinstance(node.func.value, ast.Name)
                    and node.func.value.id == target and node.func.attr == name)

        for stmt in statements:
            if isinstance(stmt, ast.Pass):
                continue
            if isinstance(stmt, ast.If):
                if (not direct_method(stmt.test, "is_dir") or stmt.orelse
                        or not self.supported_loop_body(stmt.body, target, safe_builtins)):
                    return False
            elif isinstance(stmt, ast.Expr):
                expr = stmt.value
                if (isinstance(expr, ast.Call) and isinstance(expr.func, ast.Name)
                        and expr.func.id == "list" and "list" in safe_builtins
                        and len(expr.args) == 1 and not expr.keywords):
                    expr = expr.args[0]
                if not direct_method(expr, "iterdir"):
                    return False
            else:
                return False
        return True

    def _transparent_print(self, node, env, unshadowed):
        """Narrow logging exception for a direct unshadowed built-in print.

        Only literal arguments or already identified pathlib objects are
        supported. Arbitrary formatting, starred/keyword arguments and
        functions named print that might be shadowed are opaque.
        """
        return (unshadowed and isinstance(node, ast.Call)
                and isinstance(node.func, ast.Name) and node.func.id == "print"
                and not node.keywords
                and all(isinstance(arg, ast.Constant)
                        or isinstance(arg, ast.Name)
                        and self.binding(arg, env).kind in {"path", "glob_result"}
                        for arg in node.args))

    @staticmethod
    def _active_glob_result(env):
        return any(value.kind == "glob_result" for value in env.values())

    @staticmethod
    def _contains_call(node):
        return node is not None and any(isinstance(child, ast.Call) for child in ast.walk(node))

    def function(self, node, env, scope):
        writes = _Writes(node.body)
        if writes.declarations:
            return
        local_names = set(writes.names)
        args = node.args
        for arg in args.posonlyargs + args.args + args.kwonlyargs:
            local_names.add(arg.arg)
        for arg in (args.vararg, args.kwarg):
            if arg:
                local_names.add(arg.arg)
        # Only stable module imports are inherited. No inference from outer
        # function closures, annotations, caller arguments or module objects.
        inherited = {}
        if scope == "module" and not self.module_writes.star_import:
            inherited = {
                name: value for name, value in env.items()
                if value in {_PATH_CLASS, _PATHLIB, _GLOB_MODULE}
                and self.module_writes.names[name] == 1
                and name not in local_names and name not in self.unsafe_globals
            }
        safe_builtins = {
            name for name in {"print", "list"}
            if scope == "module" and not self.module_writes.star_import and not writes.star_import
            and name not in local_names and name not in self.module_writes.names
            and name not in self.unsafe_globals
        }
        self.block(node.body, inherited, [], False, "function", safe_builtins)

    def block(self, statements, env, guards, uncertain, scope, safe_builtins):
        env = dict(env)
        for statement in statements:
            active_result = self._active_glob_result(env)
            if isinstance(statement, (ast.Import, ast.ImportFrom)):
                self.imports(statement, env)
                if active_result:
                    uncertain = True
            elif isinstance(statement, (ast.FunctionDef, ast.AsyncFunctionDef)):
                self.function(statement, env, scope)
                env.pop(statement.name, None)
                if active_result:
                    uncertain = True
            elif isinstance(statement, ast.ClassDef):
                env.pop(statement.name, None)
                if active_result:
                    uncertain = True
            elif isinstance(statement, (ast.Assign, ast.AnnAssign)):
                self.expr(statement.value, env, guards, uncertain)
                value = self.binding(statement.value, env)
                targets = statement.targets if isinstance(statement, ast.Assign) else [statement.target]
                for target in targets:
                    self.assign(target, value, env)
                if active_result and self._contains_call(statement.value):
                    uncertain = True
            elif isinstance(statement, ast.AugAssign):
                self.expr(statement.value, env, guards, uncertain)
                self.assign(statement.target, _UNKNOWN, env)
                if active_result:
                    uncertain = True
            elif isinstance(statement, ast.Delete):
                for target in statement.targets:
                    self.assign(target, _UNKNOWN, env)
                if active_result:
                    uncertain = True
            elif isinstance(statement, ast.Expr):
                self.expr(statement.value, env, guards, uncertain)
                # We do not assume arbitrary preceding call expressions are
                # harmless. Preserve the narrow positive case with ordinary
                # print, and otherwise abstain for later downstream uses.
                if (active_result and self._contains_call(statement.value)
                        and not self._transparent_print(statement.value, env, "print" in safe_builtins)):
                    uncertain = True
            elif isinstance(statement, ast.If):
                self.expr(statement.test, env, guards, uncertain)
                guard = self.guard(statement.test, env)
                yes = self.block(statement.body, env, guards + ([guard] if guard else []),
                                 uncertain or guard is None, scope, safe_builtins)
                no = self.block(statement.orelse, env, guards, True, scope, safe_builtins)
                env = _merge(yes, no)
                if active_result or any(isinstance(child, (ast.Break, ast.Continue, ast.Return, ast.Raise))
                                        for child in ast.walk(statement)):
                    uncertain = True
            elif isinstance(statement, ast.For):
                self.expr(statement.iter, env, guards, uncertain)
                body_env = dict(env)
                writes = _Writes(statement.body)
                for name in writes.names:
                    body_env.pop(name, None)
                value = _UNKNOWN
                if (isinstance(statement.target, ast.Name) and isinstance(statement.iter, ast.Call)
                        and self.records[statement.iter]["api"] == "pathlib.Path.glob"):
                    value = _Binding("glob_result", self.position(statement.iter))
                    record = self.records[statement.iter]
                    record["loop_target"] = statement.target.id
                    record["context_status"] = "direct_loop_partial"
                    record["loop_body_supported"] = (
                        not statement.orelse
                        and self.supported_loop_body(statement.body, statement.target.id, safe_builtins)
                    )
                self.assign(statement.target, value, body_env)
                body_end = self.block(statement.body, body_env, guards, uncertain, scope, safe_builtins)
                env = _merge(env, body_end)
                self.assign(statement.target, _UNKNOWN, env)
                if active_result:
                    uncertain = True
                if statement.orelse:
                    # Loop-else execution and early exits are outside this model.
                    env.clear()
                    uncertain = True
            elif isinstance(statement, ast.Return):
                self.expr(statement.value, env, guards, uncertain)
                break
            elif isinstance(statement, (ast.Break, ast.Continue, ast.Raise)):
                if isinstance(statement, ast.Raise):
                    self.expr(statement.exc, env, guards, uncertain)
                break
            elif isinstance(statement, ast.Pass):
                pass
            else:
                # Unsupported control flow (try, with, while, match, etc.):
                # preserve syntactic records but do not infer bindings.
                env.clear()
                uncertain = True
        return env

    def run(self):
        if not self.dynamic_mutation:
            safe_builtins = {
                name for name in {"print", "list"}
                if not self.module_writes.star_import and name not in self.module_writes.names
                and name not in self.unsafe_globals
            }
            self.block(self.tree.body, {}, [], False, "module", safe_builtins)
        return list(self.records.values())


def scan_call_contexts(file_path):
    """Return source locations, conservative identities and direct-loop context."""
    source, tree = parse_source(file_path)
    return _Analyzer(source, tree, file_path).run()


def scan_calls(file_path):
    """Retain the original four-field interface and AST traversal order."""
    return [
        {key: record[key] for key in ("file", "line", "expression", "api")}
        for record in scan_call_contexts(file_path)
    ]
