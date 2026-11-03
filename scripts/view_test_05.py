path = r"C:/Users/AnbuRithu/OneDrive/Desktop/NCCT-Ecosystem-GitHub-Ready/backend/tests/test_e2e_lifecycle.py"
with open(path, "r", encoding="utf-8") as f:
    text = f.read()

idx = text.find("def test_05_attendance_tracking")
print(text[idx:idx+600])
