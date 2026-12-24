from pathlib import Path
root = Path(".")
for p in root.glob("**", case_sensitive=flag):  # target
    list(p.iterdir())
