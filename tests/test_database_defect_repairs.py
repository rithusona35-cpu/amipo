"""Test suite verifying the repair of all 7 critical database query intelligence defects.

Defects tested:
1. Defect A: Attendance below 75% - strict '<' operator and student-level deduplication.
2. Defect B: Total student count - query about "the database" does not hallucinate a "Database" department filter.
3. Defect C: Company minimum CGPA requirements - returns company criteria, not minimum student CGPA.
4. Defect D: CGPA above 8.5 - strict filtering excludes CGPA <= 8.5.
5. Defect E: Multi-condition AND logic - CGPA > 8.0 AND attendance > 80% filters both conditions.
6. Defect F: Unknown student ID - "student 101" cleanly returns NOT_FOUND without fallthrough.
7. Defect G: Generic placement eligibility - "company requiring an 8.0 CGPA" evaluates academic criteria with disclosure.
"""

import pytest
from app.models.schemas import AskRequest
from app.core.orchestrator import answer_question, default_sql_executor
from app.core.router import route_query, extract_slots


class TestCriticalDatabaseDefectRepairs:
    """Verifies that all 7 critical database defects are repaired deterministically."""

    # -------------------------------------------------------------------------
    # Defect A: Attendance below 75%
    # -------------------------------------------------------------------------
    def test_defect_a_attendance_below_75_operator_and_deduplication(self):
        query = "List students whose attendance is below 75%."
        slots = extract_slots(query)
        assert slots.get("percentage_threshold") == 75.0
        assert slots.get("percentage_operator") == "<"

        res = default_sql_executor(query, slots=slots)
        assert res.template_name == "students_by_attendance_threshold"

        # 1. Verify deduplication: each student_id must appear exactly once
        student_ids = [r["student_id"] for r in res.rows]
        assert len(student_ids) == len(set(student_ids)), f"Duplicate students found: {student_ids}"

        # 2. Verify strict '<' operator: no row with 75.0% or higher is included
        for r in res.rows:
            assert r["min_attendance_percentage"] < 75.0, f"Row included with attendance >= 75%: {r}"

        # 3. Test through end-to-end answer_question
        resp = answer_question(AskRequest(question=query))
        assert "75.0%" not in resp.answer or "< 75" in resp.answer or "below" in resp.answer
        # STU005 should appear once in the student list
        assert resp.answer.count("STU005: ") == 1

    # -------------------------------------------------------------------------
    # Defect B: Total student count in the database
    # -------------------------------------------------------------------------
    def test_defect_b_total_students_in_database(self):
        query = "How many students are currently in the database?"
        slots = extract_slots(query)
        # "database" must not be parsed as a department
        assert slots.get("department") is None

        res = default_sql_executor(query, slots=slots)
        # Must return the senior student count (16)
        actual_count = res.rows[0].get("student_count") or res.rows[0].get("total_count")
        assert actual_count == 16, f"Expected 16 students, got {actual_count}"

        resp = answer_question(AskRequest(question=query))
        assert "Database department" not in resp.answer
        assert "16" in resp.answer

    # -------------------------------------------------------------------------
    # Defect C: Company minimum CGPA requirements
    # -------------------------------------------------------------------------
    def test_defect_c_minimum_cgpa_required_by_each_company(self):
        query = "What is the minimum CGPA required by each company?"
        slots = extract_slots(query)
        res = default_sql_executor(query, slots=slots)
        assert res.template_name == "company_cgpa_requirements"

        # Must return multiple companies with their min_cgpa
        assert res.row_count >= 4
        comp_names = [r["name"] for r in res.rows]
        assert "TechNova Systems" in comp_names
        assert "QuantFin Analytics" in comp_names

        # Verify min_cgpa thresholds are company thresholds, not 6.4 (student minimum)
        technova_row = next(r for r in res.rows if "TechNova" in r["name"])
        assert technova_row["min_cgpa"] == 8.5

        resp = answer_question(AskRequest(question=query))
        assert "TechNova Systems" in resp.answer
        assert "8.5" in resp.answer
        # Must not report 6.4 as the company threshold
        assert "6.4" not in resp.answer

    # -------------------------------------------------------------------------
    # Defect D: CGPA strictly above 8.5
    # -------------------------------------------------------------------------
    def test_defect_d_cgpa_above_8_5_strict_filtering(self):
        query = "Find students whose CGPA is above 8.5."
        slots = extract_slots(query)
        assert slots.get("cgpa_threshold") == 8.5
        assert slots.get("cgpa_operator") == ">"

        res = default_sql_executor(query, slots=slots)
        assert res.template_name == "students_by_cgpa_threshold"

        # Every student returned must strictly have CGPA > 8.5
        for r in res.rows:
            assert float(r["cgpa"]) > 8.5, f"Student {r['student_id']} has CGPA {r['cgpa']} <= 8.5"

        resp = answer_question(AskRequest(question=query))
        # STU001 (9.4) and STU012 (9.6) are above 8.5
        assert "STU001" in resp.answer
        assert "STU012" in resp.answer
        # STU003 has CGPA 7.8 - must NOT be included under strict '>'
        assert "STU003" not in resp.answer
        # STU006 has CGPA 8.4 - must NOT be included
        assert "STU006" not in resp.answer
        # STU005 has CGPA 6.9 - must NOT be included
        assert "STU005" not in resp.answer

    # -------------------------------------------------------------------------
    # Defect E: Multi-condition AND logic (CGPA > 8.0 AND attendance > 80%)
    # -------------------------------------------------------------------------
    def test_defect_e_multi_criteria_cgpa_and_attendance(self):
        query = "Which students have a CGPA greater than 8.0 and attendance above 80%?"
        slots = extract_slots(query)
        assert slots.get("cgpa_threshold") == 8.0
        assert slots.get("cgpa_operator") == ">"
        assert slots.get("percentage_threshold") == 80.0
        assert slots.get("percentage_operator") == ">"

        res = default_sql_executor(query, slots=slots)
        assert res.template_name == "students_by_multi_criteria"

        # Every returned student must satisfy BOTH conditions
        for r in res.rows:
            assert float(r["cgpa"]) > 8.0, f"Student {r['student_id']} CGPA {r['cgpa']} not > 8.0"
            assert float(r["avg_attendance"]) > 80.0, f"Student {r['student_id']} attendance {r['avg_attendance']} not > 80%"

        resp = answer_question(AskRequest(question=query))
        assert "STU001" in resp.answer  # 9.4, 92.5%
        assert "STU004" in resp.answer  # 9.1, 96.3%
        # STU005 has CGPA 6.9 - must NOT be included
        assert "STU005" not in resp.answer
        # STU003 has CGPA 7.8 - must NOT be included
        assert "STU003" not in resp.answer
        # STU009 has CGPA 6.4 - must NOT be included
        assert "STU009" not in resp.answer

    # -------------------------------------------------------------------------
    # Defect F: Unknown student ID clean not-found response
    # -------------------------------------------------------------------------
    def test_defect_f_unknown_student_id_101(self):
        query = "What subjects and attendance does student 101 have?"
        slots = extract_slots(query)
        assert slots.get("student_id") == "STU101"

        res = default_sql_executor(query, slots=slots)
        assert res.template_name == "student_not_found"

        resp = answer_question(AskRequest(question=query, user_id="admin_user"))
        # Must explicitly state not found without dumping all students
        assert "STU101" in resp.answer or "student 101" in resp.answer.lower()
        assert "not found" in resp.answer.lower() or "no student record" in resp.answer.lower()
        # Must not list senior student roster records
        assert "STU001: " not in resp.answer
        assert "Aarav Sharma" not in resp.answer

    # -------------------------------------------------------------------------
    # Defect G: Generic placement eligibility criterion
    # -------------------------------------------------------------------------
    def test_defect_g_placement_eligibility_by_cgpa_criterion(self):
        query = "Which students are eligible for a company requiring an 8.0 CGPA?"
        slots = extract_slots(query)
        # "requiring" must NOT be captured as company name
        assert slots.get("company_name") != "requiring"
        assert slots.get("cgpa_threshold") == 8.0

        res = default_sql_executor(query, slots=slots)
        assert res.template_name == "students_by_cgpa_criterion"

        # Must return candidates with CGPA >= 8.0
        for r in res.rows:
            assert float(r["cgpa"]) >= 8.0

        resp = answer_question(AskRequest(question=query))
        assert "8.0" in resp.answer
        assert "STU001" in resp.answer  # CGPA 9.4
        # Caveat / note about company-specific criteria must be present
        assert "academic" in resp.answer.lower()
        assert "company" in resp.answer.lower()
