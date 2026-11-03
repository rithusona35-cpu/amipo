with open('app/grounding/validator.py', 'r', encoding='utf-8') as f:
    text = f.read()

old_block = """        for p in re.findall(r"\\b[A-Za-z0-9_']+\\b", name):
            p_base = re.sub(r"['\ufffds?$", "", p)"""

idx = text.find("for p in re.findall(r\"\\b[A-Za-z0-9_']+\\b\", name):")
print("Found idx:", idx)

lines = text.splitlines(keepends=True)
for i, l in enumerate(lines):
    if "for p in re.findall(r\"\\b[A-Za-z0-9_']+\\b\", name):" in l:
        print(f"Line {i}: {l}")
        # Insert check right after p_base calculation
        insert_idx = i + 2
        new_lines = [
            "            if re.match(r\"^[PCpc]\\d+$\", p_base):\n",
            "                continue\n",
            "            if any(p_base.lower() in cid.lower() for cid in cited_ids):\n",
            "                continue\n",
        ]
        lines[insert_idx:insert_idx] = new_lines
        break

new_text = "".join(lines)
with open('app/grounding/validator.py', 'w', encoding='utf-8') as f:
    f.write(new_text)

print("Patch applied to validator.py successfully.")

