path = r"C:/Users/AnbuRithu/OneDrive/Desktop/NCCT-Ecosystem-GitHub-Ready/frontend/src/components/SkillScoreBarChart.tsx"
with open(path, "r", encoding="utf-8") as f:
    text = f.read()

idx = text.find("const skillsList =")
print(text[idx-50:idx+400])
