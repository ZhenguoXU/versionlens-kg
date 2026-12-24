"""Synthetic static-analysis fixture; never execute this source."""
from pathlib import Path


def inspect_generated_tree():
    found = []
    for entry in Path("synthetic_inbox").glob("**"):
        print("checking", entry)
        for child in entry.iterdir():
            if child.name.endswith(".txt"):
                found.append(child)
    return found


raise RuntimeError("synthetic source must not be executed")
