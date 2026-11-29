"""Regression tests for Stage 2: exact COUNT(*) reporting vs LIMIT-capped previews."""

import sqlite3

from app.core.composer import compose_deterministic_answer
from app.database.init_db import get_readonly_db_connection
from app.database.query_templates import (
    UserContext,
    query_imported_nominal_attendance_filter,
    query_imported_nominal_cgpa_filter,
    query_imported_nominal_lab_clearance,
    query_imported_nominal_library_dues,
    query_imported_nominal_placement_eligibility,
)
from ui.app import check_sources_coverage


def _make_large_synthetic_db(n_total: int = 120) -> sqlite3.Connection:
    conn = sqlite3.connect(":memory:")
    conn.execute(
        """
        CREATE TABLE v_imported_nominal_roll (
            student_id TEXT PRIMARY KEY,
            student_name TEXT,
            department TEXT,
            year TEXT,
            semester INTEGER,
            cgpa REAL,
            attendance_percentage REAL,
            placement_eligibility_status TEXT,
            library_dues TEXT,
            lab_clearance TEXT
        );
        """
    )
    rows = []
    for i in range(1, n_total + 1):
        sid = f"STU_SYN_{i:04d}"
        # 95 students have pending library dues & pending lab clearance
        dues = "Pending Rs 200" if i <= 95 else "CLEAR"
        lab = "PENDING" if i <= 85 else "CLEARED"
        cgpa = 9.0 if i <= 75 else 7.0
        att = 65.0 if i <= 65 else 88.0
        place = "Conditionally Eligible" if i <= 70 else "Eligible"
        rows.append((sid, f"Student {i}", "CSE", "Second", 4, cgpa, att, place, dues, lab))
    conn.executemany(
        "INSERT INTO v_imported_nominal_roll VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        rows,
    )
    conn.commit()
    return conn


def test_capped_imported_nominal_queries_report_true_total_count():
    """All 5 LIMIT-capped nominal queries must report true COUNT(*) > limit instead of len(rows)."""
    conn = _make_large_synthetic_db(120)
    admin_ctx = UserContext(user_id="admin_user", role="admin", is_authenticated=True)
    try:
        cases = [
            (
                query_imported_nominal_library_dues(limit=50, has_dues=True, conn=conn, user_context=admin_ctx),
                95,
                "Students with pending library dues",
            ),
            (
                query_imported_nominal_lab_clearance(status_filter="PENDING", limit=50, conn=conn, user_context=admin_ctx),
                85,
                "Students with pending lab clearance",
            ),
            (
                query_imported_nominal_cgpa_filter(threshold=8.5, operator=">=", limit=50, conn=conn, user_context=admin_ctx),
                75,
                "Students with CGPA >= 8.5",
            ),
            (
                query_imported_nominal_attendance_filter(threshold=70.0, operator="<=", limit=50, conn=conn, user_context=admin_ctx),
                65,
                "Students with attendance <= 70%",
            ),
            (
                query_imported_nominal_placement_eligibility(status_keyword="Conditional", limit=50, conn=conn, user_context=admin_ctx),
                70,
                "Students conditionally eligible for placement",
            ),
        ]

        for res, expected_total, question in cases:
            assert res.row_count == 50
            assert res.metadata is not None
            assert res.metadata["total_matching_count"] == expected_total
            assert f"total_matching={expected_total}" in res.custom_citations[0]["snippet"]

            ans, cites = compose_deterministic_answer(res, question)
            assert f"Total matching students: {expected_total}" in ans
            assert f"and {expected_total - 25} more matching students" in ans
            assert "(50 students)" not in ans
            assert "(50 candidates)" not in ans

            cite_dicts = [{"record_id": c.record_id, "snippet": c.snippet} for c in cites]
            ok, msg = check_sources_coverage(ans, cite_dicts)
            assert ok, f"Composer emitted ungrounded content for {res.template_name}: {msg}"
    finally:
        conn.close()


def test_operator_precedence_preserves_gte_and_lte():
    """'>=' and '<=' must not be stripped down to '>' and '<'."""
    conn = _make_large_synthetic_db(10)
    admin_ctx = UserContext(user_id="admin_user", role="admin", is_authenticated=True)
    try:
        res_cgpa = query_imported_nominal_cgpa_filter(threshold=9.0, operator=">=", conn=conn, user_context=admin_ctx)
        assert "cgpa >= ?" in res_cgpa.sql_executed
        assert res_cgpa.metadata["total_matching_count"] == 10

        res_att = query_imported_nominal_attendance_filter(threshold=65.0, operator="<=", conn=conn, user_context=admin_ctx)
        assert "attendance_percentage <= ?" in res_att.sql_executed
        assert res_att.metadata["total_matching_count"] == 10
    finally:
        conn.close()


def test_live_db_library_dues_and_lab_clearance_match_exact_sql_count():
    """Against institution.db, library dues & lab clearance must match SQL COUNT(*) rather than 50."""
    conn = get_readonly_db_connection()
    admin_ctx = UserContext(user_id="admin_user", role="admin", is_authenticated=True)
    try:
        dues_true_count = conn.execute(
            """
            SELECT COUNT(*) FROM v_imported_nominal_roll
            WHERE library_dues IS NOT NULL
              AND UPPER(TRIM(library_dues)) NOT IN ('CLEAR', 'CLEARED', 'NIL', 'NONE', '', 'COMPLETED', 'NO DUES', 'NO DUE', '0', 'RS. 0', 'RS 0')
              AND UPPER(TRIM(library_dues)) NOT LIKE 'NO DUE%';
            """
        ).fetchone()[0]
        lab_true_count = conn.execute(
            "SELECT COUNT(*) FROM v_imported_nominal_roll WHERE UPPER(TRIM(lab_clearance)) = 'PENDING';"
        ).fetchone()[0]

        res_dues = query_imported_nominal_library_dues(limit=50, has_dues=True, conn=conn, user_context=admin_ctx)
        assert res_dues.metadata["total_matching_count"] == dues_true_count
        ans_dues, cites_dues = compose_deterministic_answer(res_dues, "List students with pending library dues")
        if dues_true_count > 50:
            assert str(dues_true_count) in ans_dues
            assert "(50 students)" not in ans_dues
        ok_d, msg_d = check_sources_coverage(ans_dues, [{"record_id": c.record_id, "snippet": c.snippet} for c in cites_dues])
        assert ok_d, msg_d

        res_lab = query_imported_nominal_lab_clearance(status_filter="PENDING", limit=50, conn=conn, user_context=admin_ctx)
        assert res_lab.metadata["total_matching_count"] == lab_true_count
        ans_lab, cites_lab = compose_deterministic_answer(res_lab, "Students with pending lab clearance")
        if lab_true_count > 50:
            assert str(lab_true_count) in ans_lab
            assert "(50 students)" not in ans_lab
        ok_l, msg_l = check_sources_coverage(ans_lab, [{"record_id": c.record_id, "snippet": c.snippet} for c in cites_lab])
        assert ok_l, msg_l
    finally:
        conn.close()
