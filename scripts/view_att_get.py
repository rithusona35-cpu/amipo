path = r"C:/Users/AnbuRithu/OneDrive/Desktop/NCCT-Ecosystem-GitHub-Ready/backend/app/routers/attendance.py"
with open(path, "r", encoding="utf-8") as f:
    text = f.read()

idx = text.find("/trainee")
print(text[idx:idx+1500])
