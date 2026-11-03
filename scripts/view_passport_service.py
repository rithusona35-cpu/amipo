path = r"C:/Users/AnbuRithu/OneDrive/Desktop/NCCT-Ecosystem-GitHub-Ready/backend/app/services/skill_passport_service.py"
with open(path, "r", encoding="utf-8") as f:
    text = f.read()

idx = text.find("practical_results_count")
print(text[idx-50:idx+600])
