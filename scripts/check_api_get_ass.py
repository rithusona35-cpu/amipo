import os
﻿path = os.environ.get("NCCT_TARGET", "")
with open(path, "r", encoding="utf-8") as f:
    text = f.read()

idx = text.find("getCourseAssessments")
print("getCourseAssessments exists:", idx != -1)
if idx != -1:
    print(text[idx-50:idx+300])
