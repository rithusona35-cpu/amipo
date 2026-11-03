path = r"C:/Users/AnbuRithu/OneDrive/Desktop/NCCT-Ecosystem-GitHub-Ready/backend/app/services/skill_gap_engine.py"
with open(path, "r", encoding="utf-8") as f:
    text = f.read()

idx = text.find("def get_trainee_skill_scores")
print(text[idx:idx+1500])
