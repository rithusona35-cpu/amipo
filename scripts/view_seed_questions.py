path = r"C:/Users/AnbuRithu/OneDrive/Desktop/NCCT-Ecosystem-GitHub-Ready/backend/scripts/seed_data.py"
with open(path, "r", encoding="utf-8") as f:
    text = f.read()

idx = text.find("questions_spec = [")
print(text[idx-100:idx+2500])
