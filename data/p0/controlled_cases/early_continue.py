from pathlib import Path
root = Path(".")
for p in root.glob("**"):  # target
    if not p.is_dir():
        continue
    list(p.iterdir())
