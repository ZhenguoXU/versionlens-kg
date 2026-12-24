from pathlib import Path
root = Path(".")
if flag:
    root = external
for p in root.glob("**"):  # target
    list(p.iterdir())
