path = r"C:/Users/AnbuRithu/OneDrive/Desktop/NCCT-Ecosystem-GitHub-Ready/backend/scripts/seed_data.py"
with open(path, "r", encoding="utf-8") as f:
    text = f.read()

# 1. Update questions_spec to include Cooperative Accounting
target_qspec = """            # 5 Accounting questions
            ("Accounting", "Under cooperative double-entry rules, how is statutory reserve allocation recorded?"),
            ("Accounting", "What financial statement records the assets, liabilities, and member equity of a PACS?"),
            ("Accounting", "Which account is credited when dividend equalization funds are appropriated from net profit?"),
            ("Accounting", "How are bad debt provisions classified under standard cooperative accounting guidelines?"),
            ("Accounting", "What is the primary difference between cooperative surplus distribution and corporate dividends?"),"""

replacement_qspec = """            # 5 Accounting questions
            ("Accounting", "Under cooperative double-entry rules, how is statutory reserve allocation recorded?"),
            ("Accounting", "What financial statement records the assets, liabilities, and member equity of a PACS?"),
            ("Accounting", "Which account is credited when dividend equalization funds are appropriated from net profit?"),
            ("Accounting", "How are bad debt provisions classified under standard cooperative accounting guidelines?"),
            ("Accounting", "What is the primary difference between cooperative surplus distribution and corporate dividends?"),
            # 3 Cooperative Accounting questions
            ("Cooperative Accounting", "What accounting standard governs member equity reporting in primary agricultural societies?"),
            ("Cooperative Accounting", "How are government interest subventions accounted for in the cooperative income statement?"),
            ("Cooperative Accounting", "Under PACS guidelines, how should common good fund appropriations be treated in the balance sheet?"),"""

if target_qspec in text:
    text = text.replace(target_qspec, replacement_qspec, 1)

# 2. Update is_current on AssessmentResult
target_res = """            res = AssessmentResult(
                trainee_id=ravi.id,
                assessment_id=assessment.id,
                skill_wise_score=skill_wise_score_spec,
                overall_score=68,
                total_marks_earned=338,
                total_marks_possible=500,
                answers={"q_1": 0, "q_2": 1},
                submitted_at=datetime.utcnow() - timedelta(days=1)
            )"""

replacement_res = """            res = AssessmentResult(
                trainee_id=ravi.id,
                assessment_id=assessment.id,
                skill_wise_score=skill_wise_score_spec,
                overall_score=68,
                total_marks_earned=338,
                total_marks_possible=500,
                answers={"q_1": 0, "q_2": 1},
                is_current=True,
                submitted_at=datetime.utcnow() - timedelta(days=1)
            )"""

if target_res in text:
    text = text.replace(target_res, replacement_res, 1)

# 3. Add demo accounts and module assessments at the end of seed_all
target_end = """        print("\n=======================================================")
        print("  NCCT ECOSYSTEM: DATA SEEDING COMPLETE!")
        print("=======================================================\n")"""

replacement_end = """        # Seed Module Assessments for all 3 modules
        module_assessments_spec = [
            ("Module 1 Skill Assessment - Cooperative Bookkeeping", 1, [
                ("Accounting", "Under double-entry bookkeeping, what is the debit entry for receiving cash from a cooperative member?"),
                ("Cooperative Accounting", "How are statutory reserve appropriations calculated under cooperative regulations?")
            ]),
            ("Module 2 Skill Assessment - PACS ERP & Core Accounting", 2, [
                ("ERP", "How does a core PACS ERP prevent duplicate loan disbursements?"),
                ("Excel", "Which spreadsheet formula computes loan repayment amortizations accurately?")
            ]),
            ("Module 3 Skill Assessment - Taxation & Statutory Compliance", 3, [
                ("GST", "What is the GST treatment on fertilizers supplied by marketing cooperatives?"),
                ("Communication", "How should audit discrepancies be formally communicated to cooperative committee members?")
            ])
        ]
        for ass_title_mod, mod_order, q_list in module_assessments_spec:
            m_ass = db.query(Assessment).filter(Assessment.course_id == programme.id, Assessment.title == ass_title_mod).first()
            if not m_ass:
                m_ass = Assessment(
                    course_id=programme.id,
                    title=ass_title_mod,
                    type="quiz"
                )
                db.add(m_ass)
                db.commit()
                db.refresh(m_ass)
                summary["assessments"] += 1
            for sk_name, q_txt in q_list:
                sk_obj = skill_objects[sk_name]
                mq_obj = db.query(AssessmentQuestion).filter(AssessmentQuestion.assessment_id == m_ass.id, AssessmentQuestion.text == q_txt).first()
                if not mq_obj:
                    mq_obj = AssessmentQuestion(
                        assessment_id=m_ass.id,
                        skill_id=sk_obj.id,
                        text=q_txt,
                        options=[
                            "Option A: Conforming standard compliant with cooperative regulations",
                            "Option B: Discretionary handling subject to board review",
                            "Option C: Provisional quarterly adjustment entry",
                            "Option D: Direct debit against current operational account"
                        ],
                        correct_option=0,
                        marks=10
                    )
                    db.add(mq_obj)
                    db.commit()
                    summary["assessment_questions"] += 1

        # Seed official demo accounts (demo.trainee@ncct.gov.in / Demo@2025)
        demo_pw = hash_password("Demo@2025")
        demo_accounts = [
            ("demo.trainee@ncct.gov.in", "Ravi Kumar", UserRole.TRAINEE),
            ("demo.trainer@ncct.gov.in", "Dr. Ananya Sharma", UserRole.TRAINER),
            ("demo.admin@ncct.gov.in", "NCCT Central Administrator", UserRole.ADMIN),
            ("demo.employer@ncct.gov.in", "Amul Cooperative Dairy HR", UserRole.EMPLOYER),
        ]
        for d_email, d_name, d_role in demo_accounts:
            d_user = db.query(User).filter(User.email == d_email).first()
            if not d_user:
                d_user = User(name=d_name, email=d_email, hashed_password=demo_pw, role=d_role)
                db.add(d_user)
                db.commit()
                db.refresh(d_user)
            else:
                d_user.hashed_password = demo_pw
                db.commit()

            if d_role == UserRole.TRAINEE:
                d_prof = db.query(TraineeProfile).filter(TraineeProfile.user_id == d_user.id).first()
                if not d_prof:
                    d_prof = TraineeProfile(
                        user_id=d_user.id,
                        trainee_id="NCCT-TR-2026-00001",
                        institution=inst.name,
                        course_enrolled=programme.title,
                        education="B.Com (Finance)",
                        preferred_language="en",
                        previous_skills=["Basic Computer Skills", "Bookkeeping", "Hindi", "English"],
                        phone="+91 98765 43210",
                        address="Flat 4B, Shanti Enclave, Anna Nagar, Chennai - 600040"
                    )
                    db.add(d_prof)
                    db.commit()
                    db.refresh(d_prof)
                if batch not in d_prof.enrolled_batches:
                    d_prof.enrolled_batches.append(batch)
                    db.commit()

                # Seed AssessmentResult for demo.trainee
                d_res = db.query(AssessmentResult).filter(
                    AssessmentResult.trainee_id == d_user.id,
                    AssessmentResult.assessment_id == assessment.id
                ).first()
                if not d_res:
                    d_res = AssessmentResult(
                        trainee_id=d_user.id,
                        assessment_id=assessment.id,
                        skill_wise_score=skill_wise_score_spec,
                        overall_score=68.0,
                        total_marks_earned=338,
                        total_marks_possible=500,
                        answers={"q_1": 0, "q_2": 1},
                        is_current=True,
                        submitted_at=datetime.utcnow() - timedelta(days=1)
                    )
                    db.add(d_res)
                    db.commit()

        print("\\n=======================================================")
        print("  NCCT ECOSYSTEM: DATA SEEDING COMPLETE!")
        print("=======================================================\\n")"""

if target_end in text:
    text = text.replace(target_end, replacement_end, 1)

with open(path, "w", encoding="utf-8") as f:
    f.write(text)
print("seed_data.py updated successfully")
