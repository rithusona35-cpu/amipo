"""Unit and integration tests for placement data canonical views, skill normalization, and module mapping (STEP PLACEMENT-DATA)."""

import sqlite3
import pytest
from pathlib import Path

from app.core.skills import (
    normalize_skill_name,
    get_skill_type,
    get_skill_synonyms,
    get_skill_taxonomy,
)
from app.database.init_db import get_db_connection
from app.database.views import (
    ALLOWED_VIEWS,
    VIEW_SCHEMA_CATALOG,
    ensure_canonical_views,
)
from app.services.skill_module_mapper import (
    DEFAULT_EMBEDDING_THRESHOLD,
    SkillModuleMapper,
    build_skill_module_map,
    get_skill_module_mapper,
)


# =============================================================================
# 1. Tests for Centralized Skill Normalization
# =============================================================================

def test_skill_normalization_single_place():
    """Requirement: Normalise skill names in one place (JS/JavaScript)."""
    assert normalize_skill_name("JS") == "JavaScript"
    assert normalize_skill_name("js") == "JavaScript"
    assert normalize_skill_name("javascript") == "JavaScript"
    assert normalize_skill_name("JavaScript") == "JavaScript"
    assert normalize_skill_name("ecmascript") == "JavaScript"

    assert normalize_skill_name("TS") == "TypeScript"
    assert normalize_skill_name("typescript") == "TypeScript"

    assert normalize_skill_name("k8s") == "Kubernetes"
    assert normalize_skill_name("kube") == "Kubernetes"
    assert normalize_skill_name("kubernetes") == "Kubernetes"

    assert normalize_skill_name("postgres") == "PostgreSQL"
    assert normalize_skill_name("Postgres") == "PostgreSQL"
    assert normalize_skill_name("psql") == "PostgreSQL"

    assert normalize_skill_name("py") == "Python"
    assert normalize_skill_name("python3") == "Python"

    assert normalize_skill_name("reactjs") == "React"
    assert normalize_skill_name("react.js") == "React"
    assert normalize_skill_name("nodejs") == "Node.js"
    assert normalize_skill_name("node.js") == "Node.js"

    assert normalize_skill_name("cpp") == "C++"
    assert normalize_skill_name("cplusplus") == "C++"

    assert normalize_skill_name("ML") == "Machine Learning"
    assert normalize_skill_name("DL") == "Deep Learning"
    assert normalize_skill_name("AI") == "Artificial Intelligence"


def test_skill_types_classification():
    """Requirement: skill_type in ('language', 'framework', 'tool', 'soft')."""
    # Languages
    assert get_skill_type("JavaScript") == "language"
    assert get_skill_type("js") == "language"
    assert get_skill_type("Python") == "language"
    assert get_skill_type("C++") == "language"
    assert get_skill_type("Java") == "language"
    assert get_skill_type("SQL") == "language"

    # Frameworks
    assert get_skill_type("React") == "framework"
    assert get_skill_type("reactjs") == "framework"
    assert get_skill_type("Spring Boot") == "framework"
    assert get_skill_type("PyTorch") == "framework"
    assert get_skill_type("Node.js") == "framework"

    # Tools
    assert get_skill_type("Docker") == "tool"
    assert get_skill_type("Kubernetes") == "tool"
    assert get_skill_type("k8s") == "tool"
    assert get_skill_type("PostgreSQL") == "tool"
    assert get_skill_type("AWS") == "tool"
    assert get_skill_type("Machine Learning") == "tool"

    # Soft skills
    assert get_skill_type("Communication") == "soft"
    assert get_skill_type("comm") == "soft"
    assert get_skill_type("Presentation") == "soft"
    assert get_skill_type("Leadership") == "soft"
    assert get_skill_type("Teamwork") == "soft"


def test_synonym_resolution_set():
    """Verifies that synonym sets include canonical and colloquial aliases."""
    js_syns = get_skill_synonyms("JavaScript")
    assert "js" in js_syns
    assert "javascript" in js_syns

    k8s_syns = get_skill_synonyms("Kubernetes")
    assert "k8s" in k8s_syns
    assert "kube" in k8s_syns


# =============================================================================
# 2. Tests for Skill to Module Mapping
# =============================================================================

def test_exact_and_synonym_module_mapping():
    """Requirement: Exact and synonym matching first (config/skill_synonyms.yaml)."""
    mapper = get_skill_module_mapper()

    # Exact match in skills_covered
    res_docker = mapper.match_skill("Docker")
    assert res_docker.module_code == "CS-MOD-01"
    assert res_docker.match_type == "exact"
    assert res_docker.similarity_score == 1.0

    res_sql = mapper.match_skill("PostgreSQL")
    assert res_sql.module_code == "CS-MOD-04"
    assert res_sql.match_type == "exact"

    # Synonym match
    res_js = mapper.match_skill("JS")
    assert res_js.module_code == "CS-MOD-03"
    assert res_js.match_type in ("exact", "synonym")

    res_k8s = mapper.match_skill("k8s")
    assert res_k8s.module_code == "CS-MOD-02"
    assert res_k8s.match_type in ("exact", "synonym")


def test_embedding_similarity_fallback_and_threshold():
    """Requirement: Local embedding similarity restricted to catalog modules with documented threshold."""
    mapper = get_skill_module_mapper()
    assert mapper.similarity_threshold == DEFAULT_EMBEDDING_THRESHOLD

    # Semantic phrase without exact keyword overlap should match via embedding
    res_cluster = mapper.match_skill("cluster orchestration and helm container deployments")
    assert res_cluster.module_code == "CS-MOD-02"
    assert res_cluster.match_type in ("exact", "synonym", "embedding_similarity")
    assert res_cluster.is_in_catalog is True

    # Rejection below threshold: Out-of-catalog / non-technical phrase
    res_pottery = mapper.match_skill("Ancient pottery crafting and clay sculpturing")
    assert res_pottery.module_code is None
    assert res_pottery.match_type == "unmapped"
    assert res_pottery.is_in_catalog is False


def test_never_map_to_non_catalog_module_invariant():
    """Requirement: NEVER map to a module that is not in the catalog."""
    mapper = get_skill_module_mapper()
    valid_catalog_codes = mapper.catalog_module_codes

    # Build entire map
    full_map = mapper.build_skill_module_map()
    assert len(full_map) > 0

    for skill, mapped_code in full_map.items():
        assert (
            mapped_code in valid_catalog_codes
        ), f"Invariant violation: Skill '{skill}' mapped to '{mapped_code}' which is not in catalog!"


# =============================================================================
# 3. Tests for Canonical Views and Supplementary Data
# =============================================================================

EXPECTED_CANONICAL_VIEWS = [
    "v_course_completion",
    "v_module_scores",
    "v_project_grades",
    "v_coding_challenges",
    "v_attendance",
    "v_skill_proficiency",
    "v_project_experience",
    "v_communication_rating",
    "v_company_criteria",
    "v_module_catalog",
]


def test_all_ten_canonical_views_exist_and_queryable():
    """Requirement: All 10 placement canonical views exist and return valid data."""
    ensure_canonical_views()
    conn = get_db_connection()
    try:
        cur = conn.cursor()
        for view_name in EXPECTED_CANONICAL_VIEWS:
            assert view_name in ALLOWED_VIEWS, f"{view_name} must be registered in ALLOWED_VIEWS"
            assert view_name in VIEW_SCHEMA_CATALOG, f"{view_name} must be in VIEW_SCHEMA_CATALOG"

            cur.execute(f"SELECT COUNT(*) FROM {view_name}")
            row_count = cur.fetchone()[0]
            assert row_count > 0, f"View {view_name} should contain valid rows, got {row_count}"
    finally:
        conn.close()


def test_supp_tables_labeled_and_contain_realistic_data():
    """Requirement: Anything missing from AMYPO's data goes into a clearly labelled supp_ table."""
    conn = get_db_connection()
    try:
        cur = conn.cursor()
        # Verify supp tables exist
        supp_tables = [
            "supp_module_catalog",
            "supp_course_completions",
            "supp_module_scores",
            "supp_project_grades",
            "supp_coding_challenges",
            "supp_skill_proficiency",
            "supp_project_experience",
            "supp_communication_ratings",
        ]
        for tbl in supp_tables:
            cur.execute(f"SELECT COUNT(*) FROM {tbl}")
            count = cur.fetchone()[0]
            assert count > 0, f"Table {tbl} must have realistic sample rows, got {count}"

        # Check skill_type domain constraint in supp_skill_proficiency
        cur.execute("SELECT DISTINCT skill_type FROM supp_skill_proficiency")
        types = {r[0] for r in cur.fetchall()}
        assert types.issubset({"language", "framework", "tool", "soft"})
        assert "language" in types
        assert "framework" in types
        assert "tool" in types
        assert "soft" in types

        # Check communication rating bounds
        cur.execute("SELECT MIN(overall_rating), MAX(overall_rating) FROM supp_communication_ratings")
        min_r, max_r = cur.fetchone()
        assert min_r >= 0.0 and max_r <= 10.0

        # Foreign key integrity check: students in supp tables link to real students
        cur.execute("SELECT DISTINCT student_id FROM supp_course_completions")
        comp_stu = [r[0] for r in cur.fetchall()]
        cur.execute("SELECT student_id FROM students")
        real_stu = {r[0] for r in cur.fetchall()}
        for s in comp_stu:
            assert s in real_stu, f"Student {s} in supp_course_completions does not exist in students table"
    finally:
        conn.close()
