path = r"C:/Users/AnbuRithu/OneDrive/Desktop/NCCT-Ecosystem-GitHub-Ready/frontend/src/lib/api.ts"
with open(path, "r", encoding="utf-8") as f:
    text = f.read()

idx = text.find("submitAssessment")
print(text[idx-50:idx+450])
