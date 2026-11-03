import os
﻿path = os.environ.get("NCCT_TARGET", "")
with open(path, "r", encoding="utf-8") as f:
    text = f.read()

idx = text.find("# 1e. 1 Trainee (Ravi Kumar)")
print(text[idx-50:idx+800])
