"""Static test input; the analyzer must never import or execute this file."""
import pathlib as pl
from pathlib import Path as P
import glob as std_glob


def guarded():
    root = P(".")
    for p in root.glob("**"):
        if p.is_dir():
            list(p.iterdir())


def wrong_guard():
    root = pl.Path(".")
    for p in root.glob("**"):
        if root.is_dir():
            list(p.iterdir())


def unguarded():
    root = P(".")
    for p in root.glob("**"):
        list(p.iterdir())


def directory_only():
    root = P(".")
    for p in root.glob("**/"):
        list(p.iterdir())


def unknown_pattern(pattern):
    root = P(".")
    for p in root.glob(pattern):
        list(p.iterdir())


def unknown_receiver(root):
    root.glob("**")


def aliases():
    Alias = P
    root = Alias(".")
    other = root
    other.glob(pattern="**")
    pl.Path(".").glob("*.txt")
    P(".").glob(**kwargs)


def rebound(root):
    value = P(".")
    value = root
    value.glob("rebound")


def branch_conflict(flag, other):
    value = P(".")
    if flag:
        value = other
    value.glob("conflict")


def branch_agreement(flag):
    value = P(".")
    if flag:
        alias = value
    else:
        alias = value
    alias.glob("agreed")


def shadowed(P):
    P(".").glob("parameter_shadow")


def local_late_shadow():
    P(".").glob("late_shadow")
    P = unknown


def dynamic(root, method):
    getattr(root, method)("**")
    std_glob.glob("**")
    "not_path".glob("**")


def rebound_result():
    root = P(".")
    for p in root.glob("**"):
        if p.is_dir():
            p = P(".")
            list(p.iterdir())


def complex_guard(flag):
    root = P(".")
    for p in root.glob("**"):
        if flag and p.is_dir():
            list(p.iterdir())


def early_continue():
    root = P(".")
    for p in root.glob("**"):
        if not p.is_dir():
            continue
        list(p.iterdir())


def nested_scope():
    local = P(".")
    def inner():
        local.glob("closure")
    return inner
