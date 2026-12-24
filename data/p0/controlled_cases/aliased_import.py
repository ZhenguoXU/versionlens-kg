import pathlib as pl
root = pl.Path(".")
for p in root.glob("**"):  # target
    list(p.iterdir())
