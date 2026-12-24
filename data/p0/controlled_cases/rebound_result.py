from pathlib import Path
root = Path(".")
for p in root.glob("**"):  # target
    if p.is_dir():
        p = Path('.')
        list(p.iterdir())
