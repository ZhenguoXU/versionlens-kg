from pathlib import Path
root = Path(".")
for p in root.glob("**/*.txt"):  # target
    list(p.iterdir())
