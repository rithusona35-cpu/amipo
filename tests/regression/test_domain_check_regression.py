"""Permanent regression test suite for STEP DOMAIN-CHECK across all five institutional domains.

Covers:
1. Domain 1: Academic Attendance & Condonation Regulations (5 cases)
2. Domain 2: Examinations, Grades & Evaluation Regulations (5 cases)
3. Domain 3: Campus Placements & Company Recruitment Analytics (5 cases)
4. Domain 4: Hostel & Residential Regulations (5 cases)
5. Domain 5: Academic Calendar, Schedules & Nominal Roll Records (5 cases)
"""

import pytest
from fastapi.testclient import TestClient

from app.core.orchestrator import STANDARD_INSUFFICIENT_EVIDENCE_MSG
from app.main import app

client = TestClient(app)


@pytest.fixture(autouse=True)
def _authenticate_director_client():
    """Authenticate legacy DIR001 domain regression requests via valid offline token."""
    from app.core.auth import create_offline_token
    tok = create_offline_token(user_id="DIR001", role="admin")
    client.headers.update({"Authorization": f"Bearer {tok}"})
    yield
    client.headers.pop("Authorization", None)


# =============================================================================
# Domain 1: Academic Attendance & Condonation Regulations
# =============================================================================
class TestDomain1Attendance:
    """Verifies attendance threshold, medical condonation, waivers, student attendance, and exam eligibility."""

    @pytest.mark.slow
    def test_d1_01_minimum_attendance_requirement(self):
        q = "What is the minimum attendance requirement to write end-semester examinations?"
        res = client.post("/api/v1/ask", json={"question": q, "user_id": "DIR001"})
        assert res.status_code == 200
        data = res.json()
        assert res.headers.get("X-Query-Type") == "DOCUMENT_QUERY"
        assert STANDARD_INSUFFICIENT_EVIDENCE_MSG not in data["answer"]
        assert len(data["sources"]) >= 1
        assert data["confidence"] > 0.0

    def test_d1_02_medical_condonation_fee_rules(self):
        q = "What are the rules and fee for medical condonation if attendance is between 65% and 75%?"
        res = client.post("/api/v1/ask", json={"question": q, "user_id": "DIR001"})
        assert res.status_code == 200
        data = res.json()
        assert res.headers.get("X-Query-Type") == "DOCUMENT_QUERY"
        assert STANDARD_INSUFFICIENT_EVIDENCE_MSG not in data["answer"]
        assert len(data["sources"]) >= 1
        assert data["confidence"] > 0.0

    def test_d1_03_statutory_attendance_waiver(self):
        q = "What is the relaxed attendance threshold for recognized student founders or sports representatives?"
        res = client.post("/api/v1/ask", json={"question": q, "user_id": "DIR001"})
        assert res.status_code == 200
        data = res.json()
        assert res.headers.get("X-Query-Type") == "DOCUMENT_QUERY"
        assert STANDARD_INSUFFICIENT_EVIDENCE_MSG not in data["answer"]
        assert len(data["sources"]) >= 1
        assert data["confidence"] > 0.0

    def test_d1_04_student_attendance_lookup(self):
        q = "What is the attendance percentage of student STU001 in enrolled courses?"
        res = client.post("/api/v1/ask", json={"question": q, "user_id": "DIR001"})
        assert res.status_code == 200
        data = res.json()
        assert res.headers.get("X-Query-Type") == "DATABASE_QUERY"
        assert "STU001" in data["answer"]
        assert len(data["sources"]) >= 1
        assert data["confidence"] >= 0.85

    def test_d1_05_hybrid_attendance_exam_eligibility(self):
        q = "Is student STU001 eligible for final exams based on their attendance?"
        res = client.post("/api/v1/ask", json={"question": q, "user_id": "DIR001"})
        assert res.status_code == 200
        data = res.json()
        assert res.headers.get("X-Query-Type") in ("HYBRID_QUERY", "DATABASE_QUERY")
        assert "STU001" in data["answer"]
        assert len(data["sources"]) >= 1
        assert data["confidence"] >= 0.85


# =============================================================================
# Domain 2: Examinations, Grades & Evaluation Regulations
# =============================================================================
class TestDomain2Examinations:
    """Verifies re-evaluation fee/rules, passing criteria, malpractice, student grades, and exam attendance checks."""

    @pytest.mark.slow
    def test_d2_01_reevaluation_fee_procedure(self):
        q = "What is the re-evaluation fee per paper and procedure under the examination policy?"
        res = client.post("/api/v1/ask", json={"question": q, "user_id": "DIR001"})
        assert res.status_code == 200
        data = res.json()
        assert res.headers.get("X-Query-Type") == "DOCUMENT_QUERY"
        assert STANDARD_INSUFFICIENT_EVIDENCE_MSG not in data["answer"]
        assert len(data["sources"]) >= 1
        assert data["confidence"] > 0.0

    def test_d2_02_passing_marks_criteria(self):
        q = "What is the minimum passing mark or grade required for theory courses?"
        res = client.post("/api/v1/ask", json={"question": q, "user_id": "DIR001"})
        assert res.status_code == 200
        data = res.json()
        assert res.headers.get("X-Query-Type") in ("DOCUMENT_QUERY", "DATABASE_QUERY")
        assert STANDARD_INSUFFICIENT_EVIDENCE_MSG not in data["answer"]
        assert len(data["sources"]) >= 1
        assert data["confidence"] > 0.0

    def test_d2_03_malpractice_penalties(self):
        q = "What are the penalties for examination malpractice under regulation M-14?"
        res = client.post("/api/v1/ask", json={"question": q, "user_id": "DIR001"})
        assert res.status_code == 200
        data = res.json()
        assert res.headers.get("X-Query-Type") == "DOCUMENT_QUERY"
        assert STANDARD_INSUFFICIENT_EVIDENCE_MSG not in data["answer"]
        assert len(data["sources"]) >= 1
        assert data["confidence"] > 0.0

    def test_d2_04_student_grades_lookup(self):
        q = "What grades were obtained by student STU002?"
        res = client.post("/api/v1/ask", json={"question": q, "user_id": "DIR001"})
        assert res.status_code == 200
        data = res.json()
        assert res.headers.get("X-Query-Type") == "DATABASE_QUERY"
        assert "STU002" in data["answer"]
        assert len(data["sources"]) >= 1
        assert data["confidence"] >= 0.85

    @pytest.mark.slow
    def test_d2_05_student_exam_attendance_evaluation(self):
        q = "Can student STU003 attend the final exam with their current attendance? Check attendance regulations."
        res = client.post("/api/v1/ask", json={"question": q, "user_id": "DIR001"})
        assert res.status_code == 200
        data = res.json()
        assert res.headers.get("X-Query-Type") == "HYBRID_QUERY"
        assert "STU003" in data["answer"]
        assert len(data["sources"]) >= 1
        assert data["confidence"] >= 0.85


# =============================================================================
# Domain 3: Campus Placements & Company Recruitment Analytics
# =============================================================================
class TestDomain3Placements:
    """Verifies one-student-one-job rules, company cutoffs, packages, student eligibility, and candidate rankings."""

    @pytest.mark.slow
    def test_d3_01_one_student_one_job_policy(self):
        q = "What is the one student one job placement policy and dream company option?"
        res = client.post("/api/v1/ask", json={"question": q, "user_id": "DIR001"})
        assert res.status_code == 200
        data = res.json()
        assert res.headers.get("X-Query-Type") == "DOCUMENT_QUERY"
        assert STANDARD_INSUFFICIENT_EVIDENCE_MSG not in data["answer"]
        assert len(data["sources"]) >= 1
        assert data["confidence"] > 0.0

    def test_d3_02_company_cutoff_and_package(self):
        q = "What is the minimum CGPA required to apply for QuantFin Analytics?"
        res = client.post("/api/v1/ask", json={"question": q, "user_id": "DIR001"})
        assert res.status_code == 200
        data = res.json()
        assert res.headers.get("X-Query-Type") == "DATABASE_QUERY"
        assert "8.0" in data["answer"]
        assert len(data["sources"]) >= 1
        assert data["confidence"] >= 0.85

    def test_d3_03_visiting_companies_high_package(self):
        q = "Which recruiting companies offer a package above 8 LPA?"
        res = client.post("/api/v1/ask", json={"question": q, "user_id": "DIR001"})
        assert res.status_code == 200
        data = res.json()
        assert res.headers.get("X-Query-Type") == "DATABASE_QUERY"
        assert len(data["sources"]) >= 1
        assert data["confidence"] >= 0.85

    def test_d3_04_student_company_eligibility(self):
        q = "Is student STU001 eligible to apply for QuantFin Analytics?"
        res = client.post("/api/v1/ask", json={"question": q, "user_id": "DIR001"})
        assert res.status_code == 200
        data = res.json()
        assert res.headers.get("X-Query-Type") == "DATABASE_QUERY"
        assert "STU001" in data["answer"]
        assert len(data["sources"]) >= 1
        assert data["confidence"] >= 0.85

    def test_d3_05_eligible_candidates_ranking(self):
        q = "Which students are eligible for TechNova Solutions?"
        res = client.post("/api/v1/ask", json={"question": q, "user_id": "DIR001"})
        assert res.status_code == 200
        data = res.json()
        assert res.headers.get("X-Query-Type") == "DATABASE_QUERY"
        assert len(data["sources"]) >= 1
        assert data["confidence"] >= 0.85


# =============================================================================
# Domain 4: Hostel & Residential Regulations
# =============================================================================
class TestDomain4Hostel:
    """Verifies curfew hours, visitor rules, prohibited appliances, night leave, and room rent schedule."""

    @pytest.mark.slow
    def test_d4_01_curfew_hours(self):
        q = "What are the hostel curfew hours on weekdays and weekends?"
        res = client.post("/api/v1/ask", json={"question": q, "user_id": "DIR001"})
        assert res.status_code == 200
        data = res.json()
        assert res.headers.get("X-Query-Type") == "DOCUMENT_QUERY"
        assert STANDARD_INSUFFICIENT_EVIDENCE_MSG not in data["answer"]
        assert len(data["sources"]) >= 1
        assert data["confidence"] > 0.0

    def test_d4_02_visitor_guidelines(self):
        q = "Can day scholars visit hostel rooms during daytime?"
        res = client.post("/api/v1/ask", json={"question": q, "user_id": "DIR001"})
        assert res.status_code == 200
        data = res.json()
        assert res.headers.get("X-Query-Type") == "DOCUMENT_QUERY"
        assert STANDARD_INSUFFICIENT_EVIDENCE_MSG not in data["answer"]
        assert len(data["sources"]) >= 1
        assert data["confidence"] > 0.0

    def test_d4_03_electrical_appliances_rules(self):
        q = "Are electrical heating or cooking appliances permitted in hostel rooms?"
        res = client.post("/api/v1/ask", json={"question": q, "user_id": "DIR001"})
        assert res.status_code == 200
        data = res.json()
        assert res.headers.get("X-Query-Type") == "DOCUMENT_QUERY"
        assert STANDARD_INSUFFICIENT_EVIDENCE_MSG not in data["answer"]
        assert len(data["sources"]) >= 1
        assert data["confidence"] > 0.0

    def test_d4_04_night_leave_procedure(self):
        q = "What is the procedure for taking hostel night leave?"
        res = client.post("/api/v1/ask", json={"question": q, "user_id": "DIR001"})
        assert res.status_code == 200
        data = res.json()
        assert res.headers.get("X-Query-Type") == "DOCUMENT_QUERY"
        assert STANDARD_INSUFFICIENT_EVIDENCE_MSG not in data["answer"]
        assert len(data["sources"]) >= 1
        assert data["confidence"] > 0.0

    def test_d4_05_hostel_room_rent_schedule(self):
        q = "What is the hostel room rent fee per semester?"
        res = client.post("/api/v1/ask", json={"question": q, "user_id": "DIR001"})
        assert res.status_code == 200
        data = res.json()
        assert res.headers.get("X-Query-Type") in ("DATABASE_QUERY", "DOCUMENT_QUERY")
        assert len(data["sources"]) >= 1
        assert data["confidence"] > 0.0


# =============================================================================
# Domain 5: Academic Calendar, Schedules & Nominal Roll Records
# =============================================================================
class TestDomain5CalendarAndRecords:
    """Verifies operating days/hours, course timetables, day schedules, nominal roll counts, and admission cutoffs."""

    @pytest.mark.slow
    def test_d5_01_working_days_and_hours(self):
        q = "What are the official working days and college operating hours?"
        res = client.post("/api/v1/ask", json={"question": q, "user_id": "DIR001"})
        assert res.status_code == 200
        data = res.json()
        assert res.headers.get("X-Query-Type") == "DOCUMENT_QUERY"
        assert STANDARD_INSUFFICIENT_EVIDENCE_MSG not in data["answer"]
        assert len(data["sources"]) >= 1
        assert data["confidence"] > 0.0

    def test_d5_02_course_schedule_lookup(self):
        q = "What is the schedule, classroom and timing for course CS301?"
        res = client.post("/api/v1/ask", json={"question": q, "user_id": "DIR001"})
        assert res.status_code == 200
        data = res.json()
        assert res.headers.get("X-Query-Type") == "DATABASE_QUERY"
        assert "CS301" in data["answer"]
        assert len(data["sources"]) >= 1
        assert data["confidence"] >= 0.85

    def test_d5_03_weekly_schedule_day_lookup(self):
        q = "What classes are scheduled on Wednesday?"
        res = client.post("/api/v1/ask", json={"question": q, "user_id": "DIR001"})
        assert res.status_code == 200
        data = res.json()
        assert res.headers.get("X-Query-Type") == "DATABASE_QUERY"
        assert len(data["sources"]) >= 1
        assert data["confidence"] >= 0.70

    def test_d5_04_admitted_students_nominal_roll(self):
        q = "What is the admitted students nominal roll summary for Mechanical Engineering?"
        res = client.post("/api/v1/ask", json={"question": q, "user_id": "DIR001"})
        assert res.status_code == 200
        data = res.json()
        assert res.headers.get("X-Query-Type") == "DATABASE_QUERY"
        assert "Mechanical Engineering" in data["answer"]
        assert "Total admitted: 86" in data["answer"]
        assert len(data["sources"]) >= 1
        assert data["confidence"] >= 0.85

    def test_d5_05_admission_cutoff_analysis(self):
        q = "What was the average admission cutoff for Mechanical Engineering nominal roll?"
        res = client.post("/api/v1/ask", json={"question": q, "user_id": "DIR001"})
        assert res.status_code == 200
        data = res.json()
        assert res.headers.get("X-Query-Type") == "DATABASE_QUERY"
        assert "157.79" in data["answer"]
        assert len(data["sources"]) >= 1
        assert data["confidence"] >= 0.85
