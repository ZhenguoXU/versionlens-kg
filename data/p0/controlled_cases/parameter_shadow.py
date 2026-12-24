from pathlib import Path as P
def scan(P):
    for p in P(".").glob("**"):  # target
        list(p.iterdir())
