from pathlib import Path
root = Path(".")
if flag:
    alias = root
else:
    alias = root
for p in alias.glob("**"):  # target
    list(p.iterdir())
