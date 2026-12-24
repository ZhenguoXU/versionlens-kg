from pathlib import Path

root = Path(".")
setattr(root, "glob", unknown)
root.glob("**")
