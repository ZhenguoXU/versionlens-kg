from pathlib import Path
root = Path(".")
for p in root.glob("**", **options):  # target
    list(p.iterdir())
