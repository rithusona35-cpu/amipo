path = r"C:/Users/AnbuRithu/OneDrive/Desktop/NCCT-Ecosystem-GitHub-Ready/backend/app/services/skill_passport_service.py"
with open(path, "r", encoding="utf-8") as f:
    text = f.read()

target = """        # 4. Count completed practical assessments / projects
        practical_results_count = db.query(AssessmentResult).join(
            Assessment, AssessmentResult.assessment_id == Assessment.id
        ).filter(
            AssessmentResult.trainee_id == user.id,
            Assessment.type.in_(["practical", "project"])
        ).count()

        # Fallback to total assessments completed if types are standard quiz/practical
        total_assessments_count = db.query(AssessmentResult).filter(
            AssessmentResult.trainee_id == user.id
        ).count()"""

replacement = """        # 4. Count completed practical assessments / projects (reading only is_current attempts)
        practical_results_count = db.query(AssessmentResult).join(
            Assessment, AssessmentResult.assessment_id == Assessment.id
        ).filter(
            AssessmentResult.trainee_id == user.id,
            AssessmentResult.is_current == True,
            Assessment.type.in_(["practical", "project"])
        ).count()

        # Fallback to total assessments completed if types are standard quiz/practical
        total_assessments_count = db.query(AssessmentResult).filter(
            AssessmentResult.trainee_id == user.id,
            AssessmentResult.is_current == True
        ).count()"""

if target in text:
    new_text = text.replace(target, replacement, 1)
    with open(path, "w", encoding="utf-8") as f:
        f.write(new_text)
    print("skill_passport_service.py patched successfully")
else:
    print("Target not found in skill_passport_service.py")
