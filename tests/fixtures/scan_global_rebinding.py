from pathlib import Path as P


def late_global():
    P(".").glob("global_rebound")


P = unknown

from pathlib import Path as Q


def mutate_global():
    global Q
    Q = unknown


mutate_global()
Q(".").glob("global_mutated_by_call")
