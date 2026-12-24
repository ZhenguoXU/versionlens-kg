from pathlib import Path
root = Path(".")
for p in root.glob("**", pattern="**"):  # target
    list(p.iterdir())
