from pathlib import Path
root = Path(".")
for p in root.glob("**", recurse_symlinks=False):  # target
    list(p.iterdir())
