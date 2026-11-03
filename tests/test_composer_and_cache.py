"""Unit tests for Step E2 optimizations: Deterministic Composer, Caching, and Concurrency."""

import pytest
from app.core.cache import (
    NormalizedQuestionCache,
    EmbeddingCache,
    normalize_question_text,
    get_question_cache,
    get_embedding_cache,
)
from app.core.composer import (
    compose_deterministic_answer,
    check_summary_grounding,
    maybe_attach_llm_summary,
)
from app.database.query_templates import QueryResult
from app.models.schemas import AskResponse, SourceCitation


def test_question_normalization():
    assert normalize_question_text("  What is the CGPA of STU001???  ") == "what is the cgpa of stu001"
    assert normalize_question_text("Which   students   are   eligible   for TechNova?  ") == "which students are eligible for technova"
    assert normalize_question_text("hello!...") == "hello"


def test_normalized_question_cache_lru_and_invalidation():
    cache = NormalizedQuestionCache(maxsize=3)
    resp1 = AskResponse(answer="Answer 1", sources=[], confidence=0.9)
    resp2 = AskResponse(answer="Answer 2", sources=[], confidence=0.85)
    resp3 = AskResponse(answer="Answer 3", sources=[], confidence=0.8)
    resp4 = AskResponse(answer="Answer 4", sources=[], confidence=0.95)

    cache.set("What is CGPA of STU001?", resp1, user_id="user1")
    cache.set("What is attendance of STU001?", resp2, user_id="user1")
    cache.set("Who is eligible for TechNova?", resp3, user_id="user1")

    # Hit test (case and punctuation insensitive)
    hit = cache.get("what is cgpa of stu001", user_id="user1")
    assert hit is not None
    assert hit.answer == "Answer 1"

    # User separation test
    miss_diff_user = cache.get("what is cgpa of stu001", user_id="user2")
    assert miss_diff_user is None

    # Eviction test (resp2 was least recently used)
    cache.set("Where is room 204?", resp4, user_id="user1")
    assert cache.get("What is attendance of STU001?", user_id="user1") is None
    assert cache.get("What is CGPA of STU001?", user_id="user1") is not None

    # Invalidation test
    v_before = cache.data_version
    cache.invalidate()
    assert cache.data_version == v_before + 1
    assert cache.get("What is CGPA of STU001?", user_id="user1") is None


def test_embedding_cache():
    emb_cache = EmbeddingCache(maxsize=2)
    vec1 = [0.1, 0.2, 0.3]
    vec2 = [0.4, 0.5, 0.6]
    vec3 = [0.7, 0.8, 0.9]

    emb_cache.set("Query One?", vec1)
    emb_cache.set("Query Two", vec2)

    assert emb_cache.get("query one") == vec1
    assert emb_cache.get("QUERY TWO?") == vec2

    # Evict vec1
    emb_cache.set("Query Three", vec3)
    assert emb_cache.get("query one") is None
    assert emb_cache.get("Query Three") == vec3


def test_composer_company_eligibility():
    qr = QueryResult(
        template_name="company_eligibility_check",
        sql_executed="SELECT ...",
        parameters=(),
        columns=["student_id", "company_name", "eligible", "cgpa", "min_cgpa_required", "reason"],
        rows=[
            {
                "student_id": "STU001",
                "name": "Aarav Sharma",
                "company_name": "TechNova Systems",
                "eligible": True,
                "cgpa": 8.75,
                "min_cgpa_required": 8.0,
                "reason": "Meets CGPA and department criteria",
            }
        ],
        row_count=1,
    )
    ans, sources = compose_deterministic_answer(qr, "Is STU001 eligible for TechNova?")
    assert "is eligible" in ans.lower()
    assert "Aarav Sharma" in ans
    assert "8.75" in ans
    assert "8.0" in ans
    assert len(sources) > 0
    assert "[company_eligibility_check:row_1]" in ans


def test_composer_students_eligible_list():
    qr = QueryResult(
        template_name="students_eligible_for_company",
        sql_executed="SELECT ...",
        parameters=(),
        columns=["student_id", "name", "eligible_for_company", "cgpa", "department"],
        rows=[
            {"student_id": "STU001", "name": "Aarav Sharma", "eligible_for_company": "TechNova Systems", "cgpa": 8.75, "department": "Computer Science"},
            {"student_id": "STU004", "name": "Diya Patel", "eligible_for_company": "TechNova Systems", "cgpa": 8.60, "department": "Information Technology"},
        ],
        row_count=2,
    )
    ans, sources = compose_deterministic_answer(qr, "Which students are eligible for TechNova Systems?")
    assert "There are 2 students eligible for TechNova Systems" in ans
    assert "Aarav Sharma" in ans
    assert "Diya Patel" in ans
    assert len(sources) == 3  # Header count + 2 student rows


def test_composer_student_skill_gap():
    qr = QueryResult(
        template_name="student_skill_gap",
        sql_executed="SELECT ...",
        parameters=(),
        columns=["student_id", "student_name", "possessed_skills", "matching_skills", "missing_skills", "has_all_skills", "match_ratio"],
        rows=[
            {
                "student_id": "STU001",
                "student_name": "Aarav Sharma",
                "department": "Computer Science",
                "possessed_skills": ["Python", "SQL", "Git"],
                "matching_skills": ["Python", "SQL"],
                "missing_skills": ["Docker", "Kubernetes"],
                "has_all_skills": False,
                "match_ratio": 0.5,
            }
        ],
        row_count=1,
    )
    ans, sources = compose_deterministic_answer(qr, "What are the skill gaps for student STU001 for DevOps?")
    assert "Skill gap identified" in ans
    assert "Docker" in ans
    assert "Kubernetes" in ans
    assert "50%" in ans
    assert "Suggested Bridging Modules" in ans


def test_summary_grounding_verification():
    rows = [
        {"student_id": "STU001", "name": "Aarav Sharma", "cgpa": 8.75, "attendance": 88.5}
    ]
    # Valid summary
    valid_summary = "Student STU001 (Aarav Sharma) has a CGPA of 8.75 and 88.5% attendance."
    assert check_summary_grounding(valid_summary, rows) is True

    # Hallucinated student ID
    hallucinated_id = "Student STU009 has a CGPA of 8.75."
    assert check_summary_grounding(hallucinated_id, rows) is False

    # Hallucinated number
    hallucinated_num = "Student STU001 has a CGPA of 9.20."
    assert check_summary_grounding(hallucinated_num, rows) is False
