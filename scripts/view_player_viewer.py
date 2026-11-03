path = r"C:/Users/AnbuRithu/OneDrive/Desktop/NCCT-Ecosystem-GitHub-Ready/frontend/src/app/trainee/courses/[id]/player/page.tsx"
with open(path, "r", encoding="utf-8") as f:
    text = f.read()

idx = text.find("{/* Main Media Player Column */}")
print(text[idx:idx+1500])
