import ast
from pathlib import Path

def parse_source(file_path):
    source = Path(file_path).read_text(encoding="utf-8")
    return source,ast.parse(source)

def scan_calls(file_path):
    source,tree = parse_source(file_path)
    calls = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            record = {
                "file":str(file_path),
                "line":node.lineno,
                "expression":ast.get_source_segment(source,node),
                "api":None
            }
            calls.append(record)
    return calls