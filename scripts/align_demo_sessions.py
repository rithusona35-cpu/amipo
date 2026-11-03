path = r"C:/Users/AnbuRithu/OneDrive/Desktop/NCCT-Ecosystem-GitHub-Ready/backend/scripts/demo_seed.py"
with open(path, "r", encoding="utf-8") as f:
    text = f.read()

text = text.replace('f"DEMO-SESSION-{i+1}"', 'f"SESSION-2025-0{i+1}"')
with open(path, "w", encoding="utf-8") as f:
    f.write(text)
print("demo_seed.py session IDs aligned")
