from pathlib import Path
root = Path(".")
for p in root.glob("**"):  # target
    list(p.iterdir())
raise RuntimeError("must never execute scanned source")
