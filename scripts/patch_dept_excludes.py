"""Update dept_excludes in orchestrator.py (STEP COVERAGE)."""

from pathlib import Path

root = Path(__file__).resolve().parent.parent
orch_path = root / "app" / "core" / "orchestrator.py"

with open(orch_path, "r", encoding="utf-8") as f:
    text = f.read()

text_lf = text.replace("\r\n", "\n")

old = """    # STEP ALIGN Requirement 3: Distinct Department Inquiries
    if re.search(r"\\b(how\\s+many\\s+departments?|count\\s+(?:of\\s+)?departments?|number\\s+of\\s+departments?|department\\s+count)\\b", clean_q) and not any(w in clean_q for w in ["student", "students", "faculty", "cgpa", "attendance"]):
        return query_count_departments(user_context=user_context)
    if re.search(r"\\b(list\\s+(?:all\\s+)?departments?|names?\\s+of\\s+(?:all\\s+)?departments?|what\\s+departments?|which\\s+departments?|all\\s+departments?)\\b", clean_q) and not any(w in clean_q for w in ["student", "students", "faculty", "cgpa", "attendance"]):
        return query_list_departments(user_context=user_context)"""

new = """    # STEP ALIGN Requirement 3: Distinct Department Inquiries
    dept_excludes = ["student", "students", "faculty", "cgpa", "attendance", "strength", "highest", "lowest", "max", "maximum", "compare", "enrollment", "most", "least"]
    if re.search(r"\\b(how\\s+many\\s+departments?|count\\s+(?:of\\s+)?departments?|number\\s+of\\s+departments?|department\\s+count)\\b", clean_q) and not any(w in clean_q for w in dept_excludes):
        return query_count_departments(user_context=user_context)
    if re.search(r"\\b(list\\s+(?:all\\s+)?departments?|names?\\s+of\\s+(?:all\\s+)?departments?|what\\s+departments?|which\\s+departments?|all\\s+departments?)\\b", clean_q) and not any(w in clean_q for w in dept_excludes):
        return query_list_departments(user_context=user_context)"""

assert old in text_lf, "old pattern not found"
text_lf = text_lf.replace(old, new, 1)

with open(orch_path, "wb") as f:
    f.write(text_lf.replace("\n", "\r\n").encode("utf-8"))

print("orchestrator.py updated with dept_excludes!")

