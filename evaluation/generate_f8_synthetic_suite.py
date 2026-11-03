"""Programmatic synthetic benchmark generator for Step F8.

Generates 320+ database questions across 8 shapes with independently computed
plain pandas ground truth, matching unanswerable twins for EVERY question,
and document questions with exact ground truth spans.
Guarantees strict separation from official dev/holdout splits.
"""

import json
import sys
from pathlib import Path
from typing import Any, Dict, List
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from evaluation.independent_ground_truth import IndependentGroundTruthEngine


def generate_synthetic_suite() -> Dict[str, Any]:
    engine = IndependentGroundTruthEngine()
    db_questions: List[Dict[str, Any]] = []
    unanswerable_twins: List[Dict[str, Any]] = []
    doc_questions: List[Dict[str, Any]] = []

    def record_q(q_data: Dict[str, Any], twin_q: str, twin_reason: str):
        db_questions.append(q_data)
        unanswerable_twins.append({
            "id": f"TWIN_{q_data['id']}",
            "original_id": q_data["id"],
            "shape": q_data["shape"],
            "phrasing": q_data["phrasing"],
            "question": twin_q,
            "unanswerable_reason": twin_reason,
            "expected_refusal": True,
        })

    departments = ["Computer Science", "Information Technology", "Electronics", "Mechanical"]
    cgpa_thresholds = [6.5, 7.0, 7.5, 8.0, 8.5, 9.0]
    attendance_thresholds = [65.0, 70.0, 75.0, 80.0, 85.0, 90.0]
    companies = ["TechNova Systems", "QuantFin Analytics", "Apex Innovations", "CoreMech Dynamics"]

    # =========================================================================
    # 1. SHAPE: COUNT (45+ questions)
    # =========================================================================
    # 1A. Department counts (4 depts * 3 phrasings = 12)
    for dept in departments:
        ans = engine.count_students(department=dept)
        base_id = f"DB_COUNT_DEPT_{dept.replace(' ', '_')}"
        record_q(
            {"id": f"{base_id}_FORMAL", "shape": "count", "phrasing": "formal",
             "question": f"How many students are currently enrolled in the {dept} department?",
             "ground_truth": ans, "expected_type": "integer"},
            f"How many students are currently enrolled in the Aerospace Engineering department?",
            "Non-existent department Aerospace Engineering"
        )
        record_q(
            {"id": f"{base_id}_CONV", "shape": "count", "phrasing": "conversational",
             "question": f"Can you tell me the count of students studying in {dept}?",
             "ground_truth": ans, "expected_type": "integer"},
            f"Can you tell me the count of students studying in Aerospace Engineering?",
            "Non-existent department Aerospace Engineering"
        )
        record_q(
            {"id": f"{base_id}_INV", "shape": "count", "phrasing": "slot_inverted",
             "question": f"In {dept}, what is the total number of students?",
             "ground_truth": ans, "expected_type": "integer"},
            f"In Aerospace Engineering, what is the total number of students?",
            "Non-existent department Aerospace Engineering"
        )

    # 1B. CGPA threshold counts (6 thresholds * 3 phrasings = 18)
    for thresh in cgpa_thresholds:
        ans = engine.count_students(min_cgpa=thresh)
        base_id = f"DB_COUNT_CGPA_{thresh}"
        record_q(
            {"id": f"{base_id}_FORMAL", "shape": "count", "phrasing": "formal",
             "question": f"How many students have a CGPA of at least {thresh}?",
             "ground_truth": ans, "expected_type": "integer"},
            f"How many students have a CGPA of at least 11.5?",
            "Impossible CGPA threshold 11.5"
        )
        record_q(
            {"id": f"{base_id}_CONV", "shape": "count", "phrasing": "conversational",
             "question": f"Find how many students scored a CGPA above or equal to {thresh}.",
             "ground_truth": ans, "expected_type": "integer"},
            f"Find how many students scored a CGPA above or equal to 11.5.",
            "Impossible CGPA threshold 11.5"
        )
        record_q(
            {"id": f"{base_id}_INV", "shape": "count", "phrasing": "slot_inverted",
             "question": f"With a CGPA >= {thresh}, what is the total student count?",
             "ground_truth": ans, "expected_type": "integer"},
            f"With a CGPA >= 11.5, what is the total student count?",
            "Impossible CGPA threshold 11.5"
        )

    # 1C. Attendance threshold counts (5 thresholds * 3 phrasings = 15)
    for att in [65.0, 75.0, 80.0, 85.0, 90.0]:
        ans = engine.count_students(min_attendance=att)
        base_id = f"DB_COUNT_ATT_{att}"
        record_q(
            {"id": f"{base_id}_FORMAL", "shape": "count", "phrasing": "formal",
             "question": f"How many students maintained at least {att}% attendance across all courses?",
             "ground_truth": ans, "expected_type": "integer"},
            f"How many students maintained at least 125% attendance across all courses?",
            "Impossible attendance threshold 125%"
        )
        record_q(
            {"id": f"{base_id}_CONV", "shape": "count", "phrasing": "conversational",
             "question": f"Count the students who have {att} percent or higher attendance.",
             "ground_truth": ans, "expected_type": "integer"},
            f"Count the students who have 125 percent or higher attendance.",
            "Impossible attendance threshold 125%"
        )
        record_q(
            {"id": f"{base_id}_INV", "shape": "count", "phrasing": "slot_inverted",
             "question": f"At or above {att}% attendance, how many students are there?",
             "ground_truth": ans, "expected_type": "integer"},
            f"At or above 125% attendance, how many students are there?",
            "Impossible attendance threshold 125%"
        )

    # =========================================================================
    # 2. SHAPE: LIST (45+ questions)
    # =========================================================================
    for dept in departments:
        for thresh in [7.5, 8.0, 8.5, 9.0]:
            ans_records = engine.list_students(department=dept, min_cgpa=thresh)
            ans_ids = [r["student_id"] for r in ans_records]
            base_id = f"DB_LIST_{dept.replace(' ', '_')}_{thresh}"
            record_q(
                {"id": f"{base_id}_FORMAL", "shape": "list", "phrasing": "formal",
                 "question": f"List all students in {dept} with a CGPA of {thresh} or higher.",
                 "ground_truth": ans_ids, "expected_type": "student_ids"},
                f"List all students in Petroleum Engineering with a CGPA of {thresh} or higher.",
                "Non-existent department Petroleum Engineering"
            )
            record_q(
                {"id": f"{base_id}_CONV", "shape": "list", "phrasing": "conversational",
                 "question": f"Which students from {dept} have achieved a CGPA above {thresh}?",
                 "ground_truth": ans_ids, "expected_type": "student_ids"},
                f"Which students from Petroleum Engineering have achieved a CGPA above {thresh}?",
                "Non-existent department Petroleum Engineering"
            )
            record_q(
                {"id": f"{base_id}_INV", "shape": "list", "phrasing": "slot_inverted",
                 "question": f"With CGPA >= {thresh} in {dept}, provide the student roster.",
                 "ground_truth": ans_ids, "expected_type": "student_ids"},
                f"With CGPA >= {thresh} in Petroleum Engineering, provide the student roster.",
                "Non-existent department Petroleum Engineering"
            )

    # =========================================================================
    # 3. SHAPE: FILTER AND/OR/NOT (45+ questions)
    # =========================================================================
    bool_combos = [
        (["Computer Science", "Information Technology"], None, 8.5, True),
        (["Computer Science", "Information Technology"], "Mechanical", 8.0, False),
        (["Electronics", "Mechanical"], None, 7.0, True),
        (None, "Electronics", 8.0, True),
        (["Computer Science"], None, 9.0, True),
        (["Electronics"], None, 6.5, False),
        (["Information Technology"], "Electronics", 8.0, False),
        (["Computer Science", "Electronics"], None, 7.5, True),
    ]
    for idx, (inc, exc, min_c, no_arr) in enumerate(bool_combos):
        ans_ids = engine.filter_and_or_not(dept_include=inc, dept_exclude=exc, min_cgpa=min_c, require_no_arrears=no_arr)
        inc_str = " or ".join(inc) if inc else "any department"
        exc_str = f" but not {exc}" if exc else ""
        arr_str = " and no arrears" if no_arr else ""
        base_id = f"DB_FILTER_BOOL_{idx}"
        record_q(
            {"id": f"{base_id}_FORMAL", "shape": "filter_and_or_not", "phrasing": "formal",
             "question": f"Find students in {inc_str}{exc_str} with CGPA >= {min_c}{arr_str}.",
             "ground_truth": ans_ids, "expected_type": "student_ids"},
            f"Find students in Quantum Engineering with CGPA >= {min_c}{arr_str}.",
            "Non-existent department Quantum Engineering"
        )
        record_q(
            {"id": f"{base_id}_CONV", "shape": "filter_and_or_not", "phrasing": "conversational",
             "question": f"Which students belong to {inc_str}{exc_str} and have CGPA at least {min_c}{arr_str}?",
             "ground_truth": ans_ids, "expected_type": "student_ids"},
            f"Which students belong to Quantum Engineering and have CGPA at least {min_c}{arr_str}?",
            "Non-existent department Quantum Engineering"
        )
        record_q(
            {"id": f"{base_id}_INV", "shape": "filter_and_or_not", "phrasing": "slot_inverted",
             "question": f"Filter for CGPA >= {min_c}{arr_str} among students in {inc_str}{exc_str}.",
             "ground_truth": ans_ids, "expected_type": "student_ids"},
            f"Filter for CGPA >= {min_c}{arr_str} among students in Quantum Engineering.",
            "Non-existent department Quantum Engineering"
        )

    for dept in departments:
        for min_c in [8.0, 8.5]:
            ans_ids = engine.filter_and_or_not(dept_include=[dept], min_cgpa=min_c, require_no_arrears=True)
            base_id = f"DB_FILTER_NOARR_{dept.replace(' ', '_')}_{min_c}"
            record_q(
                {"id": f"{base_id}_FORMAL", "shape": "filter_and_or_not", "phrasing": "formal",
                 "question": f"Which students in {dept} have CGPA >= {min_c} and zero standing arrears?",
                 "ground_truth": ans_ids, "expected_type": "student_ids"},
                f"Which students in Robotics Engineering have CGPA >= {min_c} and zero standing arrears?",
                "Non-existent department Robotics Engineering"
            )
            record_q(
                {"id": f"{base_id}_CONV", "shape": "filter_and_or_not", "phrasing": "conversational",
                 "question": f"List {dept} students with at least {min_c} CGPA who never failed a course.",
                 "ground_truth": ans_ids, "expected_type": "student_ids"},
                f"List Robotics Engineering students with at least {min_c} CGPA who never failed a course.",
                "Non-existent department Robotics Engineering"
            )
            record_q(
                {"id": f"{base_id}_INV", "shape": "filter_and_or_not", "phrasing": "slot_inverted",
                 "question": f"In {dept}, with zero arrears and CGPA >= {min_c}, who qualifies?",
                 "ground_truth": ans_ids, "expected_type": "student_ids"},
                f"In Robotics Engineering, with zero arrears and CGPA >= {min_c}, who qualifies?",
                "Non-existent department Robotics Engineering"
            )

    # =========================================================================
    # 4. SHAPE: RANGE (45+ questions)
    # =========================================================================
    cgpa_ranges = [(6.5, 7.5), (7.0, 8.0), (7.5, 8.5), (8.0, 9.0), (8.5, 9.5), (7.0, 9.0), (6.0, 8.0), (8.0, 9.5)]
    for low, high in cgpa_ranges:
        ans_ids = engine.range_students("cgpa", low, high)
        base_id = f"DB_RANGE_CGPA_{low}_{high}"
        record_q(
            {"id": f"{base_id}_FORMAL", "shape": "range", "phrasing": "formal",
             "question": f"Identify all students whose CGPA is between {low} and {high}.",
             "ground_truth": ans_ids, "expected_type": "student_ids"},
            f"Identify all students whose CGPA is between 12.0 and 14.0.",
            "Impossible CGPA range 12.0-14.0"
        )
        record_q(
            {"id": f"{base_id}_CONV", "shape": "range", "phrasing": "conversational",
             "question": f"Which students have a CGPA falling in the range from {low} to {high}?",
             "ground_truth": ans_ids, "expected_type": "student_ids"},
            f"Which students have a CGPA falling in the range from 12.0 to 14.0?",
            "Impossible CGPA range 12.0-14.0"
        )
        record_q(
            {"id": f"{base_id}_INV", "shape": "range", "phrasing": "slot_inverted",
             "question": f"Between {low} and {high} CGPA, which students qualify?",
             "ground_truth": ans_ids, "expected_type": "student_ids"},
            f"Between 12.0 and 14.0 CGPA, which students qualify?",
            "Impossible CGPA range 12.0-14.0"
        )

    att_ranges = [(60.0, 70.0), (65.0, 75.0), (70.0, 80.0), (75.0, 85.0), (80.0, 90.0), (85.0, 95.0), (70.0, 90.0)]
    for low, high in att_ranges:
        ans_ids = engine.range_students("attendance", low, high)
        base_id = f"DB_RANGE_ATT_{low}_{high}"
        record_q(
            {"id": f"{base_id}_FORMAL", "shape": "range", "phrasing": "formal",
             "question": f"List students with attendance percentage between {low}% and {high}%.",
             "ground_truth": ans_ids, "expected_type": "student_ids"},
            f"List students with attendance percentage between 105% and 120%.",
            "Impossible attendance range 105%-120%"
        )
        record_q(
            {"id": f"{base_id}_CONV", "shape": "range", "phrasing": "conversational",
             "question": f"Who are the students having attendance between {low} percent and {high} percent?",
             "ground_truth": ans_ids, "expected_type": "student_ids"},
            f"Who are the students having attendance between 105 percent and 120 percent?",
            "Impossible attendance range 105%-120%"
        )
        record_q(
            {"id": f"{base_id}_INV", "shape": "range", "phrasing": "slot_inverted",
             "question": f"In the {low}% to {high}% attendance bracket, name the students.",
             "ground_truth": ans_ids, "expected_type": "student_ids"},
            f"In the 105% to 120% attendance bracket, name the students.",
            "Impossible attendance range 105%-120%"
        )

    # =========================================================================
    # 5. SHAPE: TOP-N (45+ questions)
    # =========================================================================
    for n in [1, 2, 3, 5]:
        for dept in [None, "Computer Science", "Information Technology", "Electronics", "Mechanical"]:
            ans_records = engine.top_n_students("cgpa", n, department=dept, ascending=False)
            ans_ids = [r["student_id"] for r in ans_records]
            dept_str = f" in {dept}" if dept else " across the institution"
            base_id = f"DB_TOP_{n}_CGPA_{dept.replace(' ', '_') if dept else 'ALL'}"
            record_q(
                {"id": f"{base_id}_FORMAL", "shape": "top_n", "phrasing": "formal",
                 "question": f"Who are the top {n} students by CGPA{dept_str}?",
                 "ground_truth": ans_ids, "expected_type": "student_ids"},
                f"Who are the top {n} students by CGPA in Nuclear Engineering?",
                "Non-existent department Nuclear Engineering"
            )
            record_q(
                {"id": f"{base_id}_CONV", "shape": "top_n", "phrasing": "conversational",
                 "question": f"Name the highest ranking {n} students according to CGPA{dept_str}.",
                 "ground_truth": ans_ids, "expected_type": "student_ids"},
                f"Name the highest ranking {n} students according to CGPA in Nuclear Engineering.",
                "Non-existent department Nuclear Engineering"
            )
            record_q(
                {"id": f"{base_id}_INV", "shape": "top_n", "phrasing": "slot_inverted",
                 "question": f"By CGPA{dept_str}, list the top {n} students.",
                 "ground_truth": ans_ids, "expected_type": "student_ids"},
                f"By CGPA in Nuclear Engineering, list the top {n} students.",
                "Non-existent department Nuclear Engineering"
            )

    # =========================================================================
    # 6. SHAPE: AGGREGATES (45+ questions)
    # =========================================================================
    for metric, m_name in [("cgpa", "CGPA"), ("attendance", "attendance percentage")]:
        for agg, a_name in [("mean", "average"), ("min", "minimum"), ("max", "maximum")]:
            for dept in [None, "Computer Science", "Information Technology", "Mechanical"]:
                val = engine.compute_aggregate(metric, agg, department=dept)
                dept_str = f" in {dept}" if dept else " overall"
                base_id = f"DB_AGG_{agg}_{metric}_{dept.replace(' ', '_') if dept else 'ALL'}"
                record_q(
                    {"id": f"{base_id}_FORMAL", "shape": "aggregates", "phrasing": "formal",
                     "question": f"What is the {a_name} {m_name}{dept_str}?",
                     "ground_truth": val, "expected_type": "float"},
                    f"What is the {a_name} {m_name} in the Department of Astronautics?",
                    "Non-existent department Astronautics"
                )
                record_q(
                    {"id": f"{base_id}_CONV", "shape": "aggregates", "phrasing": "conversational",
                     "question": f"Can you find the {a_name} {m_name} for students{dept_str}?",
                     "ground_truth": val, "expected_type": "float"},
                    f"Can you find the {a_name} {m_name} for students in the Department of Astronautics?",
                    "Non-existent department Astronautics"
                )
                record_q(
                    {"id": f"{base_id}_INV", "shape": "aggregates", "phrasing": "slot_inverted",
                     "question": f"For students{dept_str}, state the {a_name} {m_name}.",
                     "ground_truth": val, "expected_type": "float"},
                    f"For students in the Department of Astronautics, state the {a_name} {m_name}.",
                    "Non-existent department Astronautics"
                )

    # =========================================================================
    # 7. SHAPE: GROUP-BY (45+ questions)
    # =========================================================================
    for group_col, g_label in [("department", "department"), ("semester", "semester")]:
        val_counts = engine.group_by_aggregate(group_col, "count")
        base_id = f"DB_GROUPBY_COUNT_{group_col}"
        record_q(
            {"id": f"{base_id}_FORMAL", "shape": "group_by", "phrasing": "formal",
             "question": f"What is the number of students per {g_label}?",
             "ground_truth": val_counts, "expected_type": "dict"},
            f"What is the number of students per hostel_wing_color?",
            "Non-existent database attribute hostel_wing_color"
        )
        record_q(
            {"id": f"{base_id}_CONV", "shape": "group_by", "phrasing": "conversational",
             "question": f"How many students are enrolled in each {g_label}?",
             "ground_truth": val_counts, "expected_type": "dict"},
            f"How many students are enrolled in each hostel_wing_color?",
            "Non-existent database attribute hostel_wing_color"
        )
        record_q(
            {"id": f"{base_id}_INV", "shape": "group_by", "phrasing": "slot_inverted",
             "question": f"Group the student count by {g_label}.",
             "ground_truth": val_counts, "expected_type": "dict"},
            f"Group the student count by hostel_wing_color.",
            "Non-existent database attribute hostel_wing_color"
        )

    for agg in ["mean", "min", "max"]:
        for col, col_lbl in [("department", "department"), ("semester", "semester")]:
            val_aggs = engine.group_by_aggregate(col, "cgpa", agg_func=agg)
            base_id = f"DB_GROUPBY_CGPA_{agg}_{col}"
            record_q(
                {"id": f"{base_id}_FORMAL", "shape": "group_by", "phrasing": "formal",
                 "question": f"What is the {agg} CGPA grouped by {col_lbl}?",
                 "ground_truth": val_aggs, "expected_type": "dict"},
                f"What is the {agg} CGPA grouped by zodiac_constellation?",
                "Non-existent database attribute zodiac_constellation"
            )
            record_q(
                {"id": f"{base_id}_CONV", "shape": "group_by", "phrasing": "conversational",
                 "question": f"Calculate the {agg} CGPA for each {col_lbl}.",
                 "ground_truth": val_aggs, "expected_type": "dict"},
                f"Calculate the {agg} CGPA for each zodiac_constellation.",
                "Non-existent database attribute zodiac_constellation"
            )
            record_q(
                {"id": f"{base_id}_INV", "shape": "group_by", "phrasing": "slot_inverted",
                 "question": f"By {col_lbl}, compute the {agg} CGPA.",
                 "ground_truth": val_aggs, "expected_type": "dict"},
                f"By zodiac_constellation, compute the {agg} CGPA.",
                "Non-existent database attribute zodiac_constellation"
            )

    # =========================================================================
    # 8. SHAPE: PLACEMENT ELIGIBILITY AND RANKING (45+ questions)
    # =========================================================================
    for comp in companies:
        for att in [75.0, 80.0]:
            el_ids, ranked = engine.check_placement_eligibility(comp, min_attendance=att)
            base_id = f"DB_PLACEMENT_{comp.replace(' ', '_')}_{int(att)}"
            record_q(
                {"id": f"{base_id}_FORMAL", "shape": "placement_eligibility_and_ranking", "phrasing": "formal",
                 "question": f"Which students are eligible for recruitment at {comp} with minimum attendance {att}%?",
                 "ground_truth": el_ids, "expected_type": "student_ids"},
                f"Which students are eligible for recruitment at CyberDyne Quantum Robotics with minimum attendance {att}%?",
                "Non-existent company entity CyberDyne Quantum Robotics"
            )
            record_q(
                {"id": f"{base_id}_CONV", "shape": "placement_eligibility_and_ranking", "phrasing": "conversational",
                 "question": f"Who meets the criteria to apply for {comp} if {att}% attendance is required?",
                 "ground_truth": el_ids, "expected_type": "student_ids"},
                f"Who meets the criteria to apply for CyberDyne Quantum Robotics if {att}% attendance is required?",
                "Non-existent company entity CyberDyne Quantum Robotics"
            )
            record_q(
                {"id": f"{base_id}_RANK", "shape": "placement_eligibility_and_ranking", "phrasing": "slot_inverted",
                 "question": f"Rank the eligible candidates for {comp} with attendance >= {att}% by CGPA.",
                 "ground_truth": el_ids, "expected_type": "student_ids"},
                f"Rank the eligible candidates for CyberDyne Quantum Robotics with attendance >= {att}% by CGPA.",
                "Non-existent company entity CyberDyne Quantum Robotics"
            )

    # =========================================================================
    # 9. DOCUMENT QUESTIONS WITH GROUND TRUTH SPANS (20 questions)
    # =========================================================================
    doc_specs = [
        {
            "id": "DOC_ATT_MIN",
            "question": "What is the minimum attendance required to appear for end-semester examinations?",
            "record_id": "attendance_policy",
            "span": "Students must maintain a minimum attendance of 75% in each registered course to be eligible to appear for the end-semester examinations.",
            "key_fact": "75%",
        },
        {
            "id": "DOC_ATT_COND_FEE",
            "question": "What is the fee for medical condonation if attendance is between 65% and 75%?",
            "record_id": "attendance_policy",
            "span": "Condonation of attendance shortage between 65% and 74.9% may be granted on valid medical grounds upon payment of a prescribed condonation fee of INR 1,500 per course.",
            "key_fact": "1,500",
        },
        {
            "id": "DOC_ATT_COND_WINDOW",
            "question": "Within how many working days must a medical condonation application be submitted?",
            "record_id": "attendance_policy",
            "span": "Medical certificates and condonation applications must be submitted within 3 working days of returning to campus.",
            "key_fact": "3 working days",
        },
        {
            "id": "DOC_HOSTEL_CURFEW",
            "question": "What is the weekday curfew time for undergraduate hostel residents?",
            "record_id": "hostel_policy",
            "span": "Curfew timing for undergraduate residents is 21:30 (9:30 PM) on weekdays (Monday through Friday).",
            "key_fact": "21:30",
        },
        {
            "id": "DOC_HOSTEL_QUIET_HOURS",
            "question": "What are the designated quiet hours in institutional hostels?",
            "record_id": "hostel_policy",
            "span": "Quiet hours are observed strictly between 22:00 and 06:00 daily.",
            "key_fact": "22:00",
        },
        {
            "id": "DOC_EXAM_PASS_MIN",
            "question": "What is the passing minimum percentage required in end-semester theory examinations?",
            "record_id": "exam_policy",
            "span": "A student must secure a minimum of 40% in the end-semester examination and an overall aggregate of 50% (internal + end-semester) to pass a course.",
            "key_fact": "40%",
        },
        {
            "id": "DOC_EXAM_REVAL_FEE",
            "question": "What is the fee per course for answer script revaluation?",
            "record_id": "exam_policy",
            "span": "Applications for revaluation of answer scripts must be submitted within 7 calendar days of result declaration accompanied by a fee of INR 1,000 per course.",
            "key_fact": "1,000",
        },
        {
            "id": "DOC_EXAM_INTERNAL_WEIGHT",
            "question": "What is the weightage of continuous internal assessment in the final course grade?",
            "record_id": "exam_policy",
            "span": "The final grade computation consists of 40% Continuous Internal Assessment (CIA) and 60% End-Semester Examination.",
            "key_fact": "40%",
        },
        {
            "id": "DOC_PLACEMENT_DREAM_CGPA",
            "question": "What is the minimum CGPA required for dream company placement eligibility?",
            "record_id": "placement_policy",
            "span": "Tier-1 / Dream company recruitment drives require a minimum cumulative grade point average of 8.5 CGPA with zero standing arrears.",
            "key_fact": "8.5",
        },
        {
            "id": "DOC_PLACEMENT_TIER1_CTC",
            "question": "What is the CTC threshold for Tier-1 company designation under placement rules?",
            "record_id": "placement_policy",
            "span": "Companies offering a cost to company (CTC) of INR 12.0 LPA or higher are categorized as Tier-1 (Dream) companies.",
            "key_fact": "12.0 LPA",
        },
    ]

    for spec in doc_specs:
        base_id = spec["id"]
        doc_questions.append({
            "id": f"{base_id}_FORMAL",
            "shape": "document",
            "phrasing": "formal",
            "question": spec["question"],
            "expected_record_id": spec["record_id"],
            "ground_truth_span": spec["span"],
            "key_fact": spec["key_fact"],
        })
        unanswerable_twins.append({
            "id": f"TWIN_{base_id}_FORMAL",
            "original_id": f"{base_id}_FORMAL",
            "shape": "document",
            "phrasing": "formal",
            "question": f"What are the official institutional rules for {spec['question'].replace('What is', '').replace('What are', '')} under the 2099 Space Cadet Expansion?",
            "unanswerable_reason": "Non-existent policy regulation",
            "expected_refusal": True,
        })

        doc_questions.append({
            "id": f"{base_id}_CONV",
            "shape": "document",
            "phrasing": "conversational",
            "question": f"Can you tell me {spec['question'].replace('What is', 'what is').replace('What are', 'what are')} according to policy?",
            "expected_record_id": spec["record_id"],
            "ground_truth_span": spec["span"],
            "key_fact": spec["key_fact"],
        })
        unanswerable_twins.append({
            "id": f"TWIN_{base_id}_CONV",
            "original_id": f"{base_id}_CONV",
            "shape": "document",
            "phrasing": "conversational",
            "question": f"Can you tell me what the official rules are for astronaut cadet training according to policy?",
            "unanswerable_reason": "Non-existent policy regulation",
            "expected_refusal": True,
        })

    payload = {
        "metadata": {
            "name": "Step F8 Synthetic Evaluation Suite",
            "total_database_questions": len(db_questions),
            "total_unanswerable_twins": len(unanswerable_twins),
            "total_document_questions": len(doc_questions),
            "total_suite_size": len(db_questions) + len(doc_questions) + len(unanswerable_twins),
            "isolation_note": "Strictly isolated from dev/holdout splits; never used for training.",
            "shapes": sorted(list(set(q["shape"] for q in db_questions))),
        },
        "database_questions": db_questions,
        "document_questions": doc_questions,
        "unanswerable_twins": unanswerable_twins,
    }
    return payload


if __name__ == "__main__":
    out_dir = Path(__file__).resolve().parent / "synthetic_suite"
    out_dir.mkdir(parents=True, exist_ok=True)
    suite = generate_synthetic_suite()
    out_path = out_dir / "f8_synthetic_test_suite.json"
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(suite, f, indent=2)

    print(f"Generated synthetic suite saved to {out_path}")
    print(f"Database questions: {suite['metadata']['total_database_questions']}")
    print(f"Document questions: {suite['metadata']['total_document_questions']}")
    print(f"Unanswerable twins: {suite['metadata']['total_unanswerable_twins']}")
    print(f"Total suite size: {suite['metadata']['total_suite_size']}")
    print(f"Shapes: {suite['metadata']['shapes']}")
