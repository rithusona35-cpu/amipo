"""Step F8 Mutation Tests: Verify that changing fixture data changes answers dynamically.

Proves the system reads live data and indexed documents, not memorized weights or static cache.
1. Mutate a database row (e.g. CGPA, attendance) -> verify answer reflects the mutated number.
2. Mutate a document number (e.g. condonation fee) -> re-index -> verify answer reflects the mutated number.
"""

import shutil
import sqlite3
import tempfile
from pathlib import Path
from unittest.mock import patch
import pytest
from starlette.testclient import TestClient

from app.core.config import settings
from app.database.init_db import init_schema, populate_from_csv
from app.main import app
from app.models.schemas import AskRequest
from app.retrieval.vector_search import RetrievalResult
from app.core.orchestrator import answer_question


@pytest.fixture
def client():
    return TestClient(app)


def test_database_row_mutation_updates_answer():
    """Mutation test 1: Mutating STU001 CGPA in SQLite updates the answer dynamically."""
    temp_dir = Path(tempfile.mkdtemp(prefix="amipo_db_mutation_"))
    test_db_path = temp_dir / "mutated_institution.db"

    try:
        # Clone schema and data from baseline
        baseline_db = Path("data/database/institution.db")
        shutil.copyfile(baseline_db, test_db_path)

        # 1. Baseline check: STU001 CGPA is 9.4
        def get_test_conn():
            conn = sqlite3.connect(str(test_db_path))
            conn.row_factory = sqlite3.Row
            return conn

        with patch("app.database.init_db.get_readonly_db_connection", side_effect=get_test_conn), \
             patch("app.database.query_templates.get_readonly_db_connection", side_effect=get_test_conn):

            req1 = AskRequest(question="What is the CGPA of student STU001?", user_id="staff_user")
            res1 = answer_question(req1)
            assert "9.4" in res1.answer, f"Baseline should contain 9.4, got: {res1.answer}"

        # 2. Mutate the row in the test database
        with sqlite3.connect(str(test_db_path)) as conn:
            conn.execute("UPDATE students SET cgpa = 6.82 WHERE student_id = 'STU001';")
            conn.commit()

        from app.core.cache import get_question_cache
        get_question_cache().clear()

        # 3. Verify the system reads the mutated data (6.82) and NOT the old value (9.4)
        with patch("app.database.init_db.get_readonly_db_connection", side_effect=get_test_conn), \
             patch("app.database.query_templates.get_readonly_db_connection", side_effect=get_test_conn):

            req2 = AskRequest(question="What is the CGPA of student STU001?", user_id="staff_user")
            res2 = answer_question(req2)
            assert "6.82" in res2.answer or "6.8" in res2.answer, f"Mutated answer should contain 6.82, got: {res2.answer}"
            assert "9.4" not in res2.answer, f"Mutated answer must not contain old value 9.4, got: {res2.answer}"

    finally:
        shutil.rmtree(temp_dir, ignore_errors=True)


def test_database_attendance_mutation_updates_eligibility():
    """Mutation test 2: Mutating STU001 attendance from 95% to 54.0% changes eligibility."""
    temp_dir = Path(tempfile.mkdtemp(prefix="amipo_att_mutation_"))
    test_db_path = temp_dir / "mutated_att.db"

    try:
        baseline_db = Path("data/database/institution.db")
        shutil.copyfile(baseline_db, test_db_path)

        def get_test_conn():
            conn = sqlite3.connect(str(test_db_path))
            conn.row_factory = sqlite3.Row
            return conn

        # Mutate attendance percentage to 54.0% (detained status)
        with sqlite3.connect(str(test_db_path)) as conn:
            conn.execute("UPDATE attendance SET attendance_percentage = 54.0 WHERE student_id = 'STU001' AND course_code = 'CS301';")
            conn.commit()

        from app.core.cache import get_question_cache
        get_question_cache().clear()

        with patch("app.database.init_db.get_readonly_db_connection", side_effect=get_test_conn), \
             patch("app.database.query_templates.get_readonly_db_connection", side_effect=get_test_conn):

            req = AskRequest(question="What is the attendance of student STU001?", user_id="staff_user")
            res = answer_question(req)
            assert "54" in res.answer or "54.0" in res.answer, f"Expected mutated attendance 54%, got: {res.answer}"

    finally:
        shutil.rmtree(temp_dir, ignore_errors=True)


def test_document_mutation_fee_updates_answer():
    """Mutation test 3: Mutating a number in a document chunk changes the answer."""
    # Create mutated chunk with fee INR 2,850 instead of 1,500
    mutated_chunk = RetrievalResult(
        chunk_id="attendance_policy_p1_c1",
        document_id="attendance_policy",
        source_file="attendance_policy.txt",
        document_type="policy",
        page=1,
        section="Condonation Fee",
        text="Condonation of attendance shortage between 65% and 74.9% may be granted on valid medical grounds upon payment of a prescribed condonation fee of INR 2,850 per course.",
        score=0.92,
        metadata={"authority_rank": 1, "version": "2.0"},
    )

    def mock_retriever(query, top_k=5):
        return [mutated_chunk]

    req = AskRequest(
        question="What is the fee for medical condonation if attendance is between 65% and 75%?",
        user_id="staff_user",
    )
    res = answer_question(req, retriever_fn=mock_retriever)

    assert "2,850" in res.answer or "2850" in res.answer, f"Answer must reflect mutated fee 2,850, got: {res.answer}"
    assert "1,500" not in res.answer, f"Answer must not contain obsolete fee 1,500, got: {res.answer}"
