import os
﻿path = os.environ.get("SCRATCH_TARGET", "")
with open(path, "r", encoding="utf-8") as f:
    text = f.read()

idx = text.find("class AssessmentSubmitRequest")
print(text[idx-50:idx+600])
