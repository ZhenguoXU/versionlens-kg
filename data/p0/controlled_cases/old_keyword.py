from pathlib import Path
root = Path(".")
for p in root.glob("**", case_sensitive=False):  # target
    list(p.iterdir())
