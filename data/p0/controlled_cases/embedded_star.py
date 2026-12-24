from pathlib import Path
root = Path(".")
for p in root.glob("item**"):  # target
    list(p.iterdir())
