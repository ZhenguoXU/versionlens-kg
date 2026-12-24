from pathlib import Path
root = Path(".")
alias = root
for p in alias.glob("**"):  # target
    list(p.iterdir())
