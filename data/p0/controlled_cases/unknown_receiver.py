def scan(root):
    for p in root.glob("**"):  # target
        list(p.iterdir())
