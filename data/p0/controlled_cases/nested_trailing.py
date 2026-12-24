from pathlib import Path
root = Path(".")
for p in root.glob("assets/**/"):  # target
    list(p.iterdir())
