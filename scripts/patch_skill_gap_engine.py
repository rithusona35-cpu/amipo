path = r"C:/Users/AnbuRithu/OneDrive/Desktop/NCCT-Ecosystem-GitHub-Ready/backend/app/services/skill_gap_engine.py"
with open(path, "r", encoding="utf-8") as f:
    text = f.read()

target = """    # Get results ordered latest first
    results = db.query(AssessmentResult).filter(
        AssessmentResult.trainee_id == user.id
    ).order_by(desc(AssessmentResult.submitted_at)).all()

    scores_by_name: Dict[str, Dict[str, Any]] = {}

    for res in results:
        scores = res.skill_wise_score or {}
        for _, s_data in scores.items():
            s_name = s_data.get("skill_name")
            if s_name and s_name.lower() not in scores_by_name:
                scores_by_name[s_name.lower()] = {
                    "skill_id": s_data.get("skill_id"),
                    "skill_name": s_name,
                    "percentage": float(s_data.get("percentage", 0.0)),
                    "marks_obtained": s_data.get("marks_obtained", 0),
                    "total_marks": s_data.get("total_marks", 0),
                }"""

replacement = """    # Get only is_current == True results ordered latest first
    results = db.query(AssessmentResult).filter(
        AssessmentResult.trainee_id == user.id,
        AssessmentResult.is_current == True
    ).order_by(desc(AssessmentResult.submitted_at)).all()

    scores_by_name: Dict[str, Dict[str, Any]] = {}

    for res in results:
        scores = res.skill_wise_score or {}
        for k, s_data in scores.items():
            if isinstance(s_data, dict):
                s_name = s_data.get("skill_name") or k
                pct = float(s_data.get("percentage", s_data.get("score", 0.0)))
                s_id = s_data.get("skill_id")
                marks_ob = s_data.get("marks_obtained", 0)
                tot_m = s_data.get("total_marks", 0)
            elif isinstance(s_data, (int, float)):
                s_name = k
                pct = float(s_data)
                s_id = None
                marks_ob = 0
                tot_m = 0
            else:
                continue

            if s_name and s_name.lower() not in scores_by_name:
                scores_by_name[s_name.lower()] = {
                    "skill_id": s_id,
                    "skill_name": s_name,
                    "percentage": pct,
                    "marks_obtained": marks_ob,
                    "total_marks": tot_m,
                }"""

if target in text:
    new_text = text.replace(target, replacement, 1)
    with open(path, "w", encoding="utf-8") as f:
        f.write(new_text)
    print("skill_gap_engine.py patched successfully")
else:
    print("Target not found in skill_gap_engine.py")
