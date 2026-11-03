path = r"C:/Users/AnbuRithu/OneDrive/Desktop/NCCT-Ecosystem-GitHub-Ready/frontend/src/lib/api.ts"
with open(path, "r", encoding="utf-8") as f:
    text = f.read()

idx = text.find("import {")
print(text[idx:idx+600])
