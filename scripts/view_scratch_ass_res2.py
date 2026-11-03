import os
﻿path = os.environ.get("SCRATCH_TARGET", "")
with open(path, "r", encoding="utf-8") as f:
    text = f.read()

idx = text.find("class AssessmentResult")
print(text[idx+400:idx+900])
