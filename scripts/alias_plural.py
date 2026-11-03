import os
﻿path = os.environ.get("SCRATCH_TARGET", "")
with open(path, "r", encoding="utf-8") as f:
    text = f.read()

target = 'router_plural = APIRouter(prefix="/api/assessments", tags=["Skill-Linked Assessment"])'
replacement = 'router_plural = APIRouter(prefix="/api/assessments", tags=["Skill-Linked Assessment"])\nplural_router = router_plural'

if target in text:
    text = text.replace(target, replacement, 1)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)
    print("plural_router aliased in scratch assessment.py")
else:
    print("Target not found")
