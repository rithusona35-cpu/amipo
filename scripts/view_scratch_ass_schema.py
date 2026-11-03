path = r"C:/Users/AnbuRithu/.gemini/antigravity-ide/scratch/ncct-auth/backend/app/schemas.py"
with open(path, "r", encoding="utf-8") as f:
    text = f.read()

idx = text.find("class AssessmentSubmitRequest")
print(text[idx-50:idx+600])
