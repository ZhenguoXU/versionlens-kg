from pathlib import Path
root = Path(".")
for p in root.glob("**"):  # target
    if root.is_dir():
        list(p.iterdir())
