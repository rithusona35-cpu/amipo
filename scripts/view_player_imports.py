path = r"C:/Users/AnbuRithu/OneDrive/Desktop/NCCT-Ecosystem-GitHub-Ready/frontend/src/app/trainee/courses/[id]/player/page.tsx"
with open(path, "r", encoding="utf-8") as f:
    lines = f.readlines()
for i, l in enumerate(lines[:35]):
    print(f"{i+1}: {l}", end="")
