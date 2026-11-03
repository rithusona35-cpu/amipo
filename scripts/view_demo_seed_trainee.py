import os
﻿path = os.environ.get("NCCT_TARGET", "")
with open(path, "r", encoding="utf-8") as f:
    text = f.read()

idx = text.find("demo.trainee@ncct.gov.in")
print(text[idx-100:idx+1500])
