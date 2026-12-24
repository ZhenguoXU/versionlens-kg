from pathlib import Path
root = Path(".")
for p in root.glob(*args):  # target
    list(p.iterdir())
