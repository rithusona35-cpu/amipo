import os
﻿path = os.environ.get("NCCT_TARGET", "")
with open(path, "r", encoding="utf-8") as f:
    text = f.read()

idx = text.find("# 6. ATTENDANCE RECORDS")
print(text[idx-50:idx+1200])
