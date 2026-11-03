import os
﻿path = os.environ.get("NCCT_TARGET", "")
with open(path, "r", encoding="utf-8") as f:
    text = f.read()

import re
matches = [m.start() for m in re.finditer(r"trainee", text)]
for idx in matches[:5]:
    print(text[idx-20:idx+300])
    print("="*40)
