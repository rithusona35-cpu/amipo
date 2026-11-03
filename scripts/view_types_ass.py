path = r"C:/Users/AnbuRithu/OneDrive/Desktop/NCCT-Ecosystem-GitHub-Ready/frontend/src/lib/types.ts"
with open(path, "r", encoding="utf-8") as f:
    text = f.read()

idx = text.find("export interface AssessmentSubmitRequest")
print(text[idx-50:idx+600])
