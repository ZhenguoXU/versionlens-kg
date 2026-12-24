from pathlib import Path as P
Alias = P
root = Alias(".")
for p in root.glob("**"):  # target
    list(p.iterdir())
