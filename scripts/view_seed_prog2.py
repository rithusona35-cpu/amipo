path = r"C:/Users/AnbuRithu/OneDrive/Desktop/NCCT-Ecosystem-GitHub-Ready/backend/scripts/seed_data.py"
with open(path, "r", encoding="utf-8") as f:
    text = f.read()

idx = text.find("Progress marked completed")
print(text[idx-200:idx+600])
