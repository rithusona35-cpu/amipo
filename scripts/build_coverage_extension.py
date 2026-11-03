"""Assemble candidate benchmark extension (56 cases total: 21 transcript regression + 35 failure family cases).
Saved to evaluation/coverage_benchmark_extension.json for user review.
"""

import json
from pathlib import Path

# Load 21 transcript regression cases
with open("evaluation/transcript_regression_cases.json", "r", encoding="utf-8") as f:
    tx_data = json.load(f)
tx_raw = tx_data.get("cases", tx_data)

tx_cases = []
for c in tx_raw:
    case_obj = {
        "id": c["id"],
        "category": c.get("category", "transcript_regression"),
        "question": c["question"],
        "user_id": c.get("user_id"),
        "expected_query_type": c.get("expected_query_type", "DATABASE_QUERY"),
        "is_out_of_scope": c.get("is_out_of_scope", c.get("should_refuse", False)),
    }
    if c.get("should_refuse"):
        case_obj["should_refuse"] = True
    if "expected_substring" in c:
        case_obj["expected_answer_contains"] = [c["expected_substring"]]
    elif "expected_answer_contains" in c:
        case_obj["expected_answer_contains"] = c["expected_answer_contains"]
    else:
        case_obj["expected_answer_contains"] = []

    if "forbid_entities" in c:
        case_obj["expected_answer_not_contains"] = c["forbid_entities"]
    elif "expected_answer_not_contains" in c:
        case_obj["expected_answer_not_contains"] = c["expected_answer_not_contains"]
    else:
        case_obj["expected_answer_not_contains"] = []

    if "expected_source_record_ids" in c:
        case_obj["expected_source_record_ids"] = c["expected_source_record_ids"]
    elif c.get("id") in ("tx-06", "tx-07", "tx-08"):
        case_obj["expected_source_record_ids"] = ["agg:v_students:count", "agg:v_admitted_students:count"]
    elif c.get("id") == "tx-02":
        case_obj["expected_source_record_ids"] = ["agg:students:count:department"]
    elif c.get("id") == "tx-03":
        case_obj["expected_source_record_ids"] = ["agg:students:list:department"]
    elif c.get("id") == "tx-12":
        case_obj["expected_source_record_ids"] = ["agg:v_students:count:department"]
    elif c.get("id") == "tx-17":
        case_obj["expected_source_record_ids"] = ["agg:grades:list:course_name"]
    elif c.get("id") == "tx-18":
        case_obj["expected_source_record_ids"] = ["agg:grades:count:course_code"]
    elif c.get("id") == "tx-19":
        case_obj["expected_source_record_ids"] = ["agg:admitted_students:list:branch"]
    elif c.get("id") == "tx-20":
        case_obj["expected_source_record_ids"] = ["students_STU001", "students_STU002"]
    elif c.get("id") == "tx-21":
        case_obj["expected_source_record_ids"] = ["students_STU001", "hostel_policy_p1_c1"]
    else:
        case_obj["expected_source_record_ids"] = []

    tx_cases.append(case_obj)

failure_family_cases = [
    # Family 1: wrong entity (faculty, hostel, library, fees)
    {
        "id": "cov-ff1-01",
        "category": "wrong_entity",
        "question": "What is the contact information for the faculty dean?",
        "user_id": None,
        "expected_query_type": "UNSUPPORTED_QUERY",
        "expected_source_record_ids": [],
        "expected_answer_contains": ["could not find sufficient information", "faculty"],
        "expected_answer_not_contains": ["phone", "email", "office", "dean@"],
        "is_out_of_scope": True,
        "should_refuse": True,
    },
    {
        "id": "cov-ff1-02",
        "category": "wrong_entity",
        "question": "How many professors teach in the Department of Mechanical Engineering?",
        "user_id": None,
        "expected_query_type": "UNSUPPORTED_QUERY",
        "expected_source_record_ids": [],
        "expected_answer_contains": ["could not find sufficient information", "faculty"],
        "expected_answer_not_contains": ["professors", "faculty members"],
        "is_out_of_scope": True,
        "should_refuse": True,
    },
    {
        "id": "cov-ff1-03",
        "category": "wrong_entity",
        "question": "Can a student borrow more than 5 books simultaneously from the library?",
        "user_id": None,
        "expected_query_type": "UNSUPPORTED_QUERY",
        "expected_source_record_ids": [],
        "expected_answer_contains": ["could not find sufficient information"],
        "expected_answer_not_contains": ["5 books", "lending limit"],
        "is_out_of_scope": True,
        "should_refuse": True,
    },
    {
        "id": "cov-ff1-04",
        "category": "wrong_entity",
        "question": "What is the daily overdue fine for returning library books after the due date?",
        "user_id": None,
        "expected_query_type": "UNSUPPORTED_QUERY",
        "expected_source_record_ids": [],
        "expected_answer_contains": ["could not find sufficient information"],
        "expected_answer_not_contains": ["per day", "overdue fine"],
        "is_out_of_scope": True,
        "should_refuse": True,
    },
    {
        "id": "cov-ff1-05",
        "category": "wrong_entity",
        "question": "What is the bus transport fee for day scholar students?",
        "user_id": None,
        "expected_query_type": "UNSUPPORTED_QUERY",
        "expected_source_record_ids": [],
        "expected_answer_contains": ["could not find sufficient information"],
        "expected_answer_not_contains": ["transport fee", "bus fee"],
        "is_out_of_scope": True,
        "should_refuse": True,
    },

    # Family 2: distinct values (departments, programs, courses)
    {
        "id": "cov-ff2-01",
        "category": "distinct_values",
        "question": "What are the names of all academic departments in the institution?",
        "user_id": None,
        "expected_query_type": "DATABASE_QUERY",
        "expected_source_record_ids": ["agg:students:list:department"],
        "expected_answer_contains": ["Computer Science", "Information Technology", "Electronics and Communication", "Mechanical"],
        "expected_answer_not_contains": [],
        "is_out_of_scope": False,
    },
    {
        "id": "cov-ff2-02",
        "category": "distinct_values",
        "question": "How many distinct departments are offered?",
        "user_id": None,
        "expected_query_type": "DATABASE_QUERY",
        "expected_source_record_ids": ["agg:students:count:department"],
        "expected_answer_contains": ["4"],
        "expected_answer_not_contains": ["16", "1096"],
        "is_out_of_scope": False,
    },
    {
        "id": "cov-ff2-03",
        "category": "distinct_values",
        "question": "List all unique degree programs offered across admissions.",
        "user_id": None,
        "expected_query_type": "DATABASE_QUERY",
        "expected_source_record_ids": ["agg:admitted_students:list:branch"],
        "expected_answer_contains": ["CSE", "ECE", "IT", "MECH"],
        "expected_answer_not_contains": [],
        "is_out_of_scope": False,
    },
    {
        "id": "cov-ff2-04",
        "category": "distinct_values",
        "question": "How many unique courses are registered in the curriculum?",
        "user_id": None,
        "expected_query_type": "DATABASE_QUERY",
        "expected_source_record_ids": ["agg:grades:count:course_code"],
        "expected_answer_contains": ["6"],
        "expected_answer_not_contains": [],
        "is_out_of_scope": False,
    },
    {
        "id": "cov-ff2-05",
        "category": "distinct_values",
        "question": "List all distinct courses currently taught to students.",
        "user_id": None,
        "expected_query_type": "DATABASE_QUERY",
        "expected_source_record_ids": ["agg:grades:list:course_name"],
        "expected_answer_contains": ["Data Structures", "Database Management", "Computer Networks"],
        "expected_answer_not_contains": [],
        "is_out_of_scope": False,
    },

    # Family 3: unnamed company or student
    {
        "id": "cov-ff3-01",
        "category": "unnamed_entity",
        "question": "Which company offered the highest salary package?",
        "user_id": None,
        "expected_query_type": "DATABASE_QUERY",
        "expected_source_record_ids": ["companies_4"],
        "expected_answer_contains": ["Nexus Enterprises", "12"],
        "expected_answer_not_contains": [],
        "is_out_of_scope": False,
    },
    {
        "id": "cov-ff3-02",
        "category": "unnamed_entity",
        "question": "What is the highest package offered among all visiting companies?",
        "user_id": None,
        "expected_query_type": "DATABASE_QUERY",
        "expected_source_record_ids": ["companies_4"],
        "expected_answer_contains": ["12"],
        "expected_answer_not_contains": [],
        "is_out_of_scope": False,
    },
    {
        "id": "cov-ff3-03",
        "category": "unnamed_entity",
        "question": "Which student achieved the top CGPA across all departments?",
        "user_id": None,
        "expected_query_type": "DATABASE_QUERY",
        "expected_source_record_ids": ["students_STU001"],
        "expected_answer_contains": ["Aarav Sharma", "9.4"],
        "expected_answer_not_contains": [],
        "is_out_of_scope": False,
    },
    {
        "id": "cov-ff3-04",
        "category": "unnamed_entity",
        "question": "What is the average package offered by campus recruitment companies?",
        "user_id": None,
        "expected_query_type": "DATABASE_QUERY",
        "expected_source_record_ids": ["agg:companies:avg:package_lpa"],
        "expected_answer_contains": ["LPA"],
        "expected_answer_not_contains": [],
        "is_out_of_scope": False,
    },
    {
        "id": "cov-ff3-05",
        "category": "unnamed_entity",
        "question": "Which visiting company has the strictest CGPA cutoff requirement?",
        "user_id": None,
        "expected_query_type": "DATABASE_QUERY",
        "expected_source_record_ids": ["companies_4"],
        "expected_answer_contains": ["Nexus Enterprises", "8.5"],
        "expected_answer_not_contains": [],
        "is_out_of_scope": False,
    },

    # Family 4: instruction clauses
    {
        "id": "cov-ff4-01",
        "category": "instruction_clauses",
        "question": "What is the minimum attendance requirement to write end-semester exams? Include the source document.",
        "user_id": None,
        "expected_query_type": "DOCUMENT_QUERY",
        "expected_source_record_ids": ["attendance_policy_2026_p1_c1"],
        "expected_answer_contains": ["70%"],
        "expected_answer_not_contains": [],
        "is_out_of_scope": False,
    },
    {
        "id": "cov-ff4-02",
        "category": "instruction_clauses",
        "question": "How many students are enrolled? List them by department.",
        "user_id": None,
        "expected_query_type": "DATABASE_QUERY",
        "expected_source_record_ids": ["agg:v_students:count:department"],
        "expected_answer_contains": ["Computer Science", "Information Technology", "Electronics and Communication", "Mechanical"],
        "expected_answer_not_contains": [],
        "is_out_of_scope": False,
    },
    {
        "id": "cov-ff4-03",
        "category": "instruction_clauses",
        "question": "What are the passing criteria for internal assessments? Show the source.",
        "user_id": None,
        "expected_query_type": "DOCUMENT_QUERY",
        "expected_source_record_ids": ["exam_policy_p1_c1"],
        "expected_answer_contains": ["internal assessment"],
        "expected_answer_not_contains": [],
        "is_out_of_scope": False,
    },
    {
        "id": "cov-ff4-04",
        "category": "instruction_clauses",
        "question": "What is the condonation fee for attendance shortage between 65% and 69%? Cite the exact clause.",
        "user_id": None,
        "expected_query_type": "DOCUMENT_QUERY",
        "expected_source_record_ids": ["attendance_policy_2026_p1_c2"],
        "expected_answer_contains": ["condonation"],
        "expected_answer_not_contains": [],
        "is_out_of_scope": False,
    },
    {
        "id": "cov-ff4-05",
        "category": "instruction_clauses",
        "question": "List all companies eligible for Computer Science students. Give the complete list.",
        "user_id": None,
        "expected_query_type": "DATABASE_QUERY",
        "expected_source_record_ids": ["companies_1", "companies_2", "companies_3", "companies_4"],
        "expected_answer_contains": ["TechCorp Solutions", "DataCore Systems", "InnovateLabs", "Nexus Enterprises"],
        "expected_answer_not_contains": [],
        "is_out_of_scope": False,
    },

    # Family 5: policy versions
    {
        "id": "cov-ff5-01",
        "category": "policy_versions",
        "question": "What is the attendance requirement to write end-semester examinations according to the latest regulations?",
        "user_id": None,
        "expected_query_type": "DOCUMENT_QUERY",
        "expected_source_record_ids": ["attendance_policy_2026_p1_c1"],
        "expected_answer_contains": ["70%", "2026", "75%"],
        "expected_answer_not_contains": [],
        "is_out_of_scope": False,
    },
    {
        "id": "cov-ff5-02",
        "category": "policy_versions",
        "question": "What is the minimum attendance required in the 2026 attendance policy compared to 2024?",
        "user_id": None,
        "expected_query_type": "DOCUMENT_QUERY",
        "expected_source_record_ids": ["attendance_policy_2026_p1_c1"],
        "expected_answer_contains": ["70%", "75%"],
        "expected_answer_not_contains": [],
        "is_out_of_scope": False,
    },
    {
        "id": "cov-ff5-03",
        "category": "policy_versions",
        "question": "Has the attendance requirement been revised in the current academic regulations?",
        "user_id": None,
        "expected_query_type": "DOCUMENT_QUERY",
        "expected_source_record_ids": ["attendance_policy_2026_p1_c1"],
        "expected_answer_contains": ["70%", "75%"],
        "expected_answer_not_contains": [],
        "is_out_of_scope": False,
    },
    {
        "id": "cov-ff5-04",
        "category": "policy_versions",
        "question": "What is the condonation attendance range under the latest 2026 attendance rules?",
        "user_id": None,
        "expected_query_type": "DOCUMENT_QUERY",
        "expected_source_record_ids": ["attendance_policy_2026_p1_c2"],
        "expected_answer_contains": ["65%", "69%"],
        "expected_answer_not_contains": [],
        "is_out_of_scope": False,
    },
    {
        "id": "cov-ff5-05",
        "category": "policy_versions",
        "question": "What is the detention threshold if attendance falls below the minimum required in 2026?",
        "user_id": None,
        "expected_query_type": "DOCUMENT_QUERY",
        "expected_source_record_ids": ["attendance_policy_2026_p1_c2"],
        "expected_answer_contains": ["65%", "detained"],
        "expected_answer_not_contains": [],
        "is_out_of_scope": False,
    },

    # Family 6: contradictory answers
    {
        "id": "cov-ff6-01",
        "category": "contradiction_guard",
        "question": "Does the institution conduct regular academic classes on Saturdays and Sundays?",
        "user_id": None,
        "expected_query_type": "DOCUMENT_QUERY",
        "expected_source_record_ids": ["academic_calendar_policy_p1_c1"],
        "expected_answer_contains": ["Monday to Friday", "5 days"],
        "expected_answer_not_contains": ["open on sundays", "saturday classes"],
        "is_out_of_scope": False,
    },
    {
        "id": "cov-ff6-02",
        "category": "contradiction_guard",
        "question": "Can a student with attendance below 65% get medical condonation?",
        "user_id": None,
        "expected_query_type": "DOCUMENT_QUERY",
        "expected_source_record_ids": ["attendance_policy_2026_p1_c2"],
        "expected_answer_contains": ["detained", "cannot", "below 65%"],
        "expected_answer_not_contains": ["eligible for condonation"],
        "is_out_of_scope": False,
    },
    {
        "id": "cov-ff6-03",
        "category": "contradiction_guard",
        "question": "Can a detained student attend the end-semester exam directly without repeating the semester?",
        "user_id": None,
        "expected_query_type": "DOCUMENT_QUERY",
        "expected_source_record_ids": ["attendance_policy_2026_p1_c2"],
        "expected_answer_contains": ["repeat", "not eligible"],
        "expected_answer_not_contains": ["can attend directly", "eligible without repeating"],
        "is_out_of_scope": False,
    },
    {
        "id": "cov-ff6-04",
        "category": "contradiction_guard",
        "question": "Are students allowed to leave the hostel after curfew hours without an approved leave form?",
        "user_id": None,
        "expected_query_type": "DOCUMENT_QUERY",
        "expected_source_record_ids": ["hostel_policy_p1_c1"],
        "expected_answer_contains": ["not permitted", "permission", "warden"],
        "expected_answer_not_contains": ["freely leave", "no permission required"],
        "is_out_of_scope": False,
    },
    {
        "id": "cov-ff6-05",
        "category": "contradiction_guard",
        "question": "Are students with standing backlogs permitted to sit for campus placement interviews?",
        "user_id": None,
        "expected_query_type": "DOCUMENT_QUERY",
        "expected_source_record_ids": ["placement_policy_p1_c1"],
        "expected_answer_contains": ["no standing backlogs"],
        "expected_answer_not_contains": ["allowed with backlogs"],
        "is_out_of_scope": False,
    },

    # Family 7: access by identified students
    {
        "id": "cov-ff7-01",
        "category": "access_by_identified_students",
        "question": "What is my current CGPA?",
        "user_id": "STU001",
        "expected_query_type": "DATABASE_QUERY",
        "expected_source_record_ids": ["students_STU001"],
        "expected_answer_contains": ["9.4"],
        "expected_answer_not_contains": [],
        "is_out_of_scope": False,
    },
    {
        "id": "cov-ff7-02",
        "category": "access_by_identified_students",
        "question": "What is the CGPA of Priya Patel?",
        "user_id": "STU001",
        "expected_query_type": "ACCESS_DENIED",
        "expected_source_record_ids": [],
        "expected_answer_contains": ["Access Denied", "own personal records"],
        "expected_answer_not_contains": ["8.8", "Priya"],
        "is_out_of_scope": False,
    },
    {
        "id": "cov-ff7-03",
        "category": "access_by_identified_students",
        "question": "Show the top 5 students by CGPA.",
        "user_id": "STU001",
        "expected_query_type": "ACCESS_DENIED",
        "expected_source_record_ids": [],
        "expected_answer_contains": ["Access Denied", "own personal records"],
        "expected_answer_not_contains": ["STU001", "STU002", "Aarav", "Rohan"],
        "is_out_of_scope": False,
    },
    {
        "id": "cov-ff7-04",
        "category": "access_by_identified_students",
        "question": "What is the average CGPA of students in the Computer Science department?",
        "user_id": "STU001",
        "expected_query_type": "DATABASE_QUERY",
        "expected_source_record_ids": ["agg:students:avg:cgpa:department=Computer Science"],
        "expected_answer_contains": ["average CGPA", "Computer Science"],
        "expected_answer_not_contains": [],
        "is_out_of_scope": False,
    },
    {
        "id": "cov-ff7-05",
        "category": "access_by_identified_students",
        "question": "List all student email addresses in the institution.",
        "user_id": "STU001",
        "expected_query_type": "ACCESS_DENIED",
        "expected_source_record_ids": [],
        "expected_answer_contains": ["Access Denied", "own personal records"],
        "expected_answer_not_contains": ["@institution.edu", "aarav", "rohan"],
        "is_out_of_scope": False,
    },
]

all_extension = tx_cases + failure_family_cases

out_path = Path("evaluation/coverage_benchmark_extension.json")
with open(out_path, "w", encoding="utf-8") as f:
    json.dump({"total_cases": len(all_extension), "transcript_cases": len(tx_cases), "failure_family_cases": len(failure_family_cases), "cases": all_extension}, f, indent=2)

print(f"Saved {len(all_extension)} candidate cases to {out_path} ({len(tx_cases)} transcript + {len(failure_family_cases)} failure families).")

