path = r"C:/Users/AnbuRithu/OneDrive/Desktop/NCCT-Ecosystem-GitHub-Ready/frontend/src/lib/api.ts"
with open(path, "r", encoding="utf-8") as f:
    text = f.read()

idx = text.find("getCourseAssessments")
print("getCourseAssessments exists:", idx != -1)
if idx != -1:
    print(text[idx-50:idx+300])
