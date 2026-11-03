path = r"C:/Users/AnbuRithu/OneDrive/Desktop/NCCT-Ecosystem-GitHub-Ready/backend/scripts/demo_seed.py"
with open(path, "r", encoding="utf-8") as f:
    text = f.read()

target = """            if not res:
                res = AssessmentResult(
                    trainee_id=trainee.id,
                    assessment_id=assessment.id,
                    skill_wise_score=spec_scores,
                    overall_score=68,
                    total_marks_earned=338,
                    total_marks_possible=500,
                    answers={f"q_{i}": 0 for i in range(1, 21)},
                    submitted_at=datetime.utcnow() - timedelta(days=2)
                )
                db.add(res)
            else:
                res.skill_wise_score = spec_scores
                res.overall_score = 68
                res.total_marks_earned = 338
                res.total_marks_possible = 500
                res.submitted_at = datetime.utcnow() - timedelta(days=2)"""

replacement = """            if not res:
                res = AssessmentResult(
                    trainee_id=trainee.id,
                    assessment_id=assessment.id,
                    skill_wise_score=spec_scores,
                    overall_score=68,
                    total_marks_earned=338,
                    total_marks_possible=500,
                    answers={f"q_{i}": 0 for i in range(1, 21)},
                    is_current=True,
                    submitted_at=datetime.utcnow() - timedelta(days=2)
                )
                db.add(res)
            else:
                res.skill_wise_score = spec_scores
                res.overall_score = 68
                res.total_marks_earned = 338
                res.total_marks_possible = 500
                res.is_current = True
                res.submitted_at = datetime.utcnow() - timedelta(days=2)"""

if target in text:
    text = text.replace(target, replacement, 1)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)
    print("demo_seed.py patched successfully")
else:
    print("Target not found in demo_seed.py")
