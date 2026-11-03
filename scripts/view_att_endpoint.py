path = r"C:/Users/AnbuRithu/OneDrive/Desktop/NCCT-Ecosystem-GitHub-Ready/backend/app/routers/attendance.py"
with open(path, "r", encoding="utf-8") as f:
    text = f.read()

idx = text.find("def get_my_attendance")
if idx == -1:
    idx = text.find("trainee/me")
print(text[idx-50:idx+1200])
