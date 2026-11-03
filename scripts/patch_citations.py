with open('scripts/check_citations.py', 'r', encoding='utf-8') as f:
    text = f.read()

target = """        with open(qf, "r", encoding="utf-8") as f:
            cases_data = json.load(f)
        for c in cases_data:"""

replacement = """        with open(qf, "r", encoding="utf-8") as f:
            cases_data = json.load(f)
        case_items = cases_data["cases"] if isinstance(cases_data, dict) and "cases" in cases_data else cases_data
        for c in case_items:"""

text = text.replace(target, replacement, 1)

with open('scripts/check_citations.py', 'w', encoding='utf-8') as f:
    f.write(text)

print("Successfully patched scripts/check_citations.py")

