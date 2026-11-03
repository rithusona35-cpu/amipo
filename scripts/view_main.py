import os
﻿path = os.environ.get("NCCT_TARGET", "")
with open(path, "r", encoding="utf-8") as f:
    lines = f.readlines()
for i, line in enumerate(lines[35:85]):
    print(f"{i+36}: {line}", end="")
