import os
﻿path = os.environ.get("NCCT_TARGET", "")
with open(path, "r", encoding="utf-8") as f:
    text = f.read()

idx = text.find("def get_my_attendance")
if idx == -1:
    idx = text.find("trainee/me")
print(text[idx-50:idx+1200])
