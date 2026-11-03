import re
import numpy as np

INSTITUTIONAL_TOPICS = [
    {
        "title": "Examination and Grading Regulations",
        "text": "Examination and Grading Regulations. Theory and practical examination evaluation structure, passing standards, answer script re-evaluation fees and procedures, supplementary exams, and academic malpractice penalties.",
        "keywords": {"exam", "exams", "examination", "examinations", "grading", "grade", "grades", "marks", "mark", "assessment", "internal assessment", "re-evaluation", "reevaluation", "recheck", "supplementary", "eval", "passing"},
    },
    {
        "title": "Student Attendance Regulations",
        "text": "Student Attendance Regulations. Mandatory minimum attendance requirement, medical condonation criteria, condonation fee, and exam detention rules.",
        "keywords": {"attendance", "attend", "absent", "condonation", "detention", "shortage", "classes attended"},
    },
    {
        "title": "Campus Placement Policy & Recruiter Criteria",
        "text": "Campus Placement Policy & Recruiter Criteria. Career Development Centre (CDC) placement eligibility, dream company options, tier-1 and tier-2 company classifications, and job offer acceptance.",
        "keywords": {"placement", "placements", "job", "jobs", "recruitment", "recruiter", "dream company", "tier-1", "tier-2", "offer", "package", "salary", "ctc"},
    },
    {
        "title": "Hostel Regulations and Residential Guidelines",
        "text": "Hostel Regulations and Residential Guidelines. Hostel room allotment, resident curfew hours, night leave approvals, mess regulations, and visitor protocols.",
        "keywords": {"hostel", "hostels", "curfew", "warden", "matron", "night leave", "residential", "mess", "room", "rooms"},
    },
    {
        "title": "Academic Calendar & Working Days Policy",
        "text": "Academic Calendar & Working Days Policy. Six-day instructional week, minimum 90 instructional working days per semester, examination windows, and official holidays.",
        "keywords": {"calendar", "working days", "operating days", "instructional days", "schedule", "holidays", "term dates"},
    },
    {
        "title": "Central Library Regulations & Borrowing Policy",
        "text": "Central Library Regulations & Borrowing Policy. Textbook borrowing limits, loan periods, overdue penalty fines, and reserve collection borrowing.",
        "keywords": {"library", "book", "books", "borrow", "borrowing", "textbook", "lending", "overdue", "fine"},
    },
    {
        "title": "Institutional Fee Structure & Schedule",
        "text": "Institutional Fee Structure & Schedule. Tuition fees, examination re-evaluation fees, hostel fees, and condonation administrative charges.",
        "keywords": {"fee", "fees", "tuition", "payment", "dues", "cost"},
    },
    {
        "title": "Student Academic Profiles & CGPA",
        "text": "Student Academic Profiles. Student records, department enrollments, semester standing, and cumulative grade point average (CGPA).",
        "keywords": {"student", "students", "cgpa", "sgpa", "profile", "profiles", "department", "semester"},
    },
    {
        "title": "Course Grades & Academic Transcripts",
        "text": "Course Grades & Academic Transcripts. Subject examination marks, letter grades, course credits earned, and standing arrears.",
        "keywords": {"grades", "transcript", "arrear", "arrears", "credits", "passed"},
    },
    {
        "title": "Campus Recruitment & Company Cutoffs",
        "text": "Campus Recruitment & Company Cutoffs. Visiting recruiting companies, CTC package LPA, hiring roles, and minimum cutoff criteria.",
        "keywords": {"company", "companies", "technova", "coremech", "quantfin", "apex", "recruiter", "cutoff"},
    },
    {
        "title": "Course Lecture Timetables & Schedules",
        "text": "Course Lecture Timetables & Schedules. Weekly course lecture sessions, instruction classrooms, room allocations, and faculty instructors.",
        "keywords": {"timetable", "timetables", "lecture", "classroom", "timing", "timings", "session"},
    },
    {
        "title": "First-Year Admissions & Nominal Roll",
        "text": "First-Year Admissions & Nominal Roll. First-year nominal rolls, branch admission cutoffs, enrollment seat quotas, and student intake statistics.",
        "keywords": {"admission", "admissions", "admitted", "nominal roll", "intake", "cutoff", "quota", "seat type"},
    },
]

def compute_closest_topics(query: str, top_k: int = 3):
    q_lower = query.lower()
    q_tokens = set(re.findall(r"\b[a-zA-Z0-9_\-]+\b", q_lower))

    scored_topics = []
    for item in INSTITUTIONAL_TOPICS:
        kw_overlap = len(q_tokens.intersection(item["keywords"]))
        score = kw_overlap * 2.5
        scored_topics.append((score, item))

    try:
        from app.ingestion.embed_and_store import get_embedding_model
        model = get_embedding_model()
        texts = [item["text"] for item in INSTITUTIONAL_TOPICS]
        embs = model.encode(texts, normalize_embeddings=True)
        q_emb = model.encode([query], normalize_embeddings=True)[0]
        sims = np.dot(embs, q_emb)
        scored_topics = [
            (scored_topics[i][0] + float(sims[i]) * 3.0, scored_topics[i][1])
            for i in range(len(INSTITUTIONAL_TOPICS))
        ]
    except Exception as exc:
        pass

    scored_topics.sort(key=lambda x: x[0], reverse=True)
    selected = []
    for _, item in scored_topics:
        t = item["title"]
        if t not in selected:
            selected.append(t)
        if len(selected) >= top_k:
            break
    return selected

if __name__ == "__main__":
    q1 = "What is the examination procedure?"
    q2 = "What are the rules for campus jobs?"
    q3 = "Where can students sleep on campus?"
    
    t1 = compute_closest_topics(q1)
    t2 = compute_closest_topics(q2)
    t3 = compute_closest_topics(q3)
    
    print("Q1 Exam:", t1)
    print("Q2 Jobs:", t2)
    print("Q3 Sleep:", t3)
    
    assert "Examination and Grading Regulations" in t1
    assert "Campus Placement Policy & Recruiter Criteria" in t2
    assert "Hostel Regulations and Residential Guidelines" in t3
    assert set(t1) != set(t2)
    print("ALL ASSERTIONS PASSED!")

