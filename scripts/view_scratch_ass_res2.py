path = r"C:/Users/AnbuRithu/.gemini/antigravity-ide/scratch/ncct-auth/backend/app/models.py"
with open(path, "r", encoding="utf-8") as f:
    text = f.read()

idx = text.find("class AssessmentResult")
print(text[idx+400:idx+900])
