import sys
sys.path.insert(0, r"C:/Users/AnbuRithu/OneDrive/Desktop/NCCT-Ecosystem-GitHub-Ready/backend")
from app.database import SessionLocal
from app.models import Attendance, QuizAttempt, Quiz
from app.routers.lms import seed_sample_quiz_if_needed
from app.models import Module, User

db = SessionLocal()
# Remove DEMO-SESSION records
db.query(Attendance).filter(Attendance.session_id.like("DEMO-SESSION-%")).delete()
db.commit()

# Ensure all module quizzes have attempts for ravi
ravi = db.query(User).filter(User.email == "ravi.kumar@example.com").first()
if ravi:
    modules = db.query(Module).all()
    for m in modules:
        qz = seed_sample_quiz_if_needed(db, m)
        if qz:
            qa = db.query(QuizAttempt).filter(QuizAttempt.trainee_id == ravi.id, QuizAttempt.quiz_id == qz.id).first()
            if not qa:
                qa = QuizAttempt(
                    trainee_id=ravi.id,
                    quiz_id=qz.id,
                    score=10,
                    total_marks=10,
                    answers={"q_1": 0, "q_2": 1},
                )
                db.add(qa)
    db.commit()
print("Attendance cleaned and quiz attempts completed for ravi")
