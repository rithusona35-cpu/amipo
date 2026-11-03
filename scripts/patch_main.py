path = r"C:/Users/AnbuRithu/OneDrive/Desktop/NCCT-Ecosystem-GitHub-Ready/backend/app/main.py"
with open(path, "r", encoding="utf-8") as f:
    text = f.read()

target1 = """            c.execute("UPDATE certificates SET completion_date = issued_date WHERE completion_date IS NULL")
            raw_conn.commit()"""

replacement1 = """            c.execute("UPDATE certificates SET completion_date = issued_date WHERE completion_date IS NULL")
            # Ensure is_current column exists on assessment_results table
            res_cols = [col[1] for col in c.execute("PRAGMA table_info(assessment_results)").fetchall()]
            if "is_current" not in res_cols:
                c.execute("ALTER TABLE assessment_results ADD COLUMN is_current BOOLEAN DEFAULT 1")
            raw_conn.commit()"""

target2 = """app.include_router(attendance.router)
app.include_router(assessment.router)
app.include_router(assessment.skills_router)"""

replacement2 = """app.include_router(attendance.router)
app.include_router(assessment.router)
app.include_router(assessment.router_plural)
app.include_router(assessment.skills_router)"""

if target1 in text and target2 in text:
    text = text.replace(target1, replacement1, 1).replace(target2, replacement2, 1)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)
    print("main.py updated successfully")
else:
    print("Targets not found in main.py", target1 in text, target2 in text)
