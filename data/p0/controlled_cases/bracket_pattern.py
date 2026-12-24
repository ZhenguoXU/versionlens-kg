from pathlib import Path
root = Path(".")
for p in root.glob("[ab]/**"):  # target
    list(p.iterdir())
