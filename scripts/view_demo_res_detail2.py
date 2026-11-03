path = r"C:/Users/AnbuRithu/OneDrive/Desktop/NCCT-Ecosystem-GitHub-Ready/backend/scripts/demo_seed.py"
with open(path, "r", encoding="utf-8") as f:
    text = f.read()

idx = text.find("AssessmentResult(")
print(text[idx+350:idx+800])
