import os
﻿path = os.environ.get("NCCT_TARGET", "")
with open(path, "r", encoding="utf-8") as f:
    lines = f.readlines()
for i, line in enumerate(lines[:36]):
    print(f"{i+1}: {line}", end="")
