"""Build and smoke-test a local wheel using only already installed build tools.

This never installs the wheel, downloads dependencies, uploads artifacts or publishes.
All build products are confined to a temporary directory under .pytest_cache.
"""
from __future__ import annotations

from configparser import ConfigParser
from importlib.metadata import PackageNotFoundError, version
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
CATALOGUE = ("path_glob_evidence.json", "change_events.json")
MODULES = ("__init__.py", "__main__.py", "paths.py", "models.py", "evidence.py",
           "changes.py", "scanner.py", "assessment.py", "report.py", "cli.py")


def require(condition: bool, message: str) -> None:
    if not condition:
        raise ValueError(message)


def run(args: list[str], cwd: Path, env: dict[str, str]) -> str:
    result = subprocess.run([sys.executable, "-B", *args], cwd=cwd, env=env,
                            capture_output=True, encoding="utf-8", errors="replace", timeout=180)
    if result.returncode:
        raise RuntimeError(f"{args[0]} exited {result.returncode}\n{result.stdout}\n{result.stderr}")
    return result.stdout


def main() -> int:
    try:
        setuptools_version = version("setuptools")
        wheel_version = version("wheel")
        require(int(setuptools_version.split(".")[0]) >= 68, "setuptools>=68 is required; do not install automatically")
        cache = ROOT / ".pytest_cache"
        cache.mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(dir=cache) as temporary:
            temp = Path(temporary)
            source = temp / "source"
            source.mkdir()
            for name in ("pyproject.toml", "README.MD"):
                shutil.copy2(ROOT / name, source / name)
            package = source / "versionlens_kg"
            package.mkdir()
            for name in MODULES:
                shutil.copy2(ROOT / "versionlens_kg" / name, package / name)
            data = source / "data" / "p0"
            data.mkdir(parents=True)
            for name in CATALOGUE:
                shutil.copy2(ROOT / "data" / "p0" / name, data / name)
            out = temp / "wheel"
            out.mkdir()
            env = os.environ.copy()
            env.pop("PYTHONPATH", None)
            env.update(PIP_NO_INDEX="1", PIP_DISABLE_PIP_VERSION_CHECK="1",
                       PYTHONIOENCODING="utf-8", PYTHONDONTWRITEBYTECODE="1",
                       TEMP=str(temp), TMP=str(temp))
            # Direct backend invocation: no pip/isolated environment and no dependency resolution.
            run(["-c", "import setuptools.build_meta as b, sys; print(b.build_wheel(sys.argv[1]))",
                 str(out)], source, env)
            wheels = list(out.glob("*.whl"))
            require(len(wheels) == 1, "expected exactly one local wheel")
            unpacked = temp / "unpacked"
            unpacked.mkdir()
            with ZipFile(wheels[0]) as wheel:
                names = wheel.namelist()
                expected = {f"versionlens_kg/{name}" for name in MODULES} | {
                    f"versionlens_kg/_catalogue/{name}" for name in CATALOGUE}
                require({n for n in names if n.startswith("versionlens_kg/")} == expected,
                        "unexpected package contents")
                require(all(n in expected or ".dist-info/" in n for n in names), "unexpected wheel files")
                for name in CATALOGUE:
                    require(wheel.read(f"versionlens_kg/_catalogue/{name}") ==
                            (ROOT / "data" / "p0" / name).read_bytes(), f"catalogue bytes differ: {name}")
                entry_file = next(n for n in names if n.endswith(".dist-info/entry_points.txt"))
                entries = ConfigParser()
                entries.read_string(wheel.read(entry_file).decode("utf-8"))
                require(entries["console_scripts"]["versionlens"] == "versionlens_kg.cli:main",
                        "console script entry mismatch")
                for name in names:
                    require((unpacked / name).resolve().is_relative_to(unpacked.resolve()),
                            "wheel path escapes temporary directory")
                wheel.extractall(unpacked)
            args = [str(ROOT / "data" / "p0" / "controlled_cases"),
                    "--source", "3.12", "--target", "3.13"]
            expected_report = json.loads(run(["-m", "versionlens_kg", *args], ROOT, env))
            env["PYTHONPATH"] = str(unpacked)
            location = run(["-P", "-c", "import versionlens_kg; print(versionlens_kg.__file__)"],
                           temp, env).strip()
            require(Path(location).resolve().is_relative_to(unpacked.resolve()),
                    "smoke test did not import the unpacked wheel")
            actual = json.loads(run(["-P", "-m", "versionlens_kg", *args], temp, env))
            console = json.loads(run(["-P", "-c",
                                      "from versionlens_kg.cli import main; raise SystemExit(main())",
                                      *args], temp, env))
            require(actual == console == expected_report, "wheel and source CLI reports differ")
            print(json.dumps({"status": "local_wheel_verified_without_installation",
                              "wheel": wheels[0].name, "setuptools": setuptools_version,
                              "wheel_tool": wheel_version, "module_files": len(MODULES),
                              "catalogue_files": len(CATALOGUE), "source_report_equal": True,
                              "console_entry_equal": True,
                              "installed_or_published": False}, indent=2))
        return 0
    except (PackageNotFoundError, OSError, ValueError, RuntimeError, subprocess.TimeoutExpired) as error:
        print(f"Local wheel check failed: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
