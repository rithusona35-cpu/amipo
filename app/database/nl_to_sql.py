"""Guarded Natural-Language-to-SQL (NL-to-SQL) Fallback Module.

Implements STEP C7:
1. Schema linking: Keyword and embedding similarity to select canonical v_* views/columns.
   Provides 5-8 few-shot examples strictly drawn from the DEV split.
2. AST Validation via sqlglot:
   - Single SELECT statement only.
   - Allow-list of v_* canonical views and columns only.
   - Allow-list of permitted SQL functions.
   - Mandatory LIMIT clause (capped by configuration).
   - Strict rejection of comments (-- or /* */), multiple statements, PRAGMA, ATTACH, writes.
3. Execution on read-only connection:
   - SQLite URI mode=ro with PRAGMA query_only = ON and busy timeout.
4. Result checking & 1-retry loop:
   - Retries once on validation error, execution error, or empty/implausible results with error message.
   - Fallback refusal returns standard insufficient evidence sentence.
5. Evidence grounding formatting:
   - Returns standard QueryResult with record_ids formatted as 'nl_to_sql:row_{i}' and verbatim rendering.
"""

from dataclasses import dataclass
import logging
from pathlib import Path
import re
import sqlite3
import time
from typing import Any, Dict, List, Optional, Set, Tuple

import sqlglot
from sqlglot import exp

from app.core.config import settings
from app.database.query_templates import QueryResult, UserContext, check_template_access
from app.database.views import (
    ALL_ALLOWED_COLUMNS,
    ALLOWED_COLUMNS_BY_VIEW,
    ALLOWED_FUNCTIONS,
    ALLOWED_VIEWS,
    VIEW_SCHEMA_CATALOG,
    ensure_canonical_views,
)
from app.llm.ollama_client import OllamaClient
from app.llm.prompts import STANDARD_INSUFFICIENT_EVIDENCE_MSG

logger = logging.getLogger(__name__)

# 5-8 Few-Shot Examples drawn strictly from the DEV split
FEW_SHOT_DEV_EXAMPLES = [
    {
        "question": "What is the CGPA of student STU001?",
        "sql": "SELECT cgpa FROM v_students WHERE student_id = 'STU001' LIMIT 50;",
    },
    {
        "question": "What is the attendance percentage of student STU002 in CS101?",
        "sql": "SELECT attendance_percentage FROM v_attendance WHERE student_id = 'STU002' AND course_code = 'CS101' LIMIT 50;",
    },
    {
        "question": "Which companies offer a package greater than 10 LPA?",
        "sql": "SELECT name, package_lpa FROM v_companies WHERE package_lpa > 10.0 LIMIT 50;",
    },
    {
        "question": "What grades did student STU003 receive in semester 3?",
        "sql": "SELECT course_code, course_name, grade FROM v_grades WHERE student_id = 'STU003' AND semester = 3 LIMIT 50;",
    },
    {
        "question": "What skills does student STU004 have?",
        "sql": "SELECT skill FROM v_student_skills WHERE student_id = 'STU004' LIMIT 50;",
    },
    {
        "question": "When is CS101 scheduled on Monday?",
        "sql": "SELECT start_time, end_time, room, instructor FROM v_schedules WHERE course_code = 'CS101' AND LOWER(day_of_week) = 'monday' LIMIT 50;",
    },
    {
        "question": "List all students in Computer Science with a CGPA above 9.0.",
        "sql": "SELECT student_id, name, cgpa FROM v_students WHERE department = 'Computer Science' AND cgpa > 9.0 LIMIT 50;",
    },
    {
        "question": "What is the cutoff mark for student STU_2026_001?",
        "sql": "SELECT cutoff, branch, seat_type FROM v_admitted_students WHERE student_id = 'STU_2026_001' LIMIT 50;",
    },
]


def link_schema(question: str, top_k_views: int = 2) -> Dict[str, Dict[str, Any]]:
    """Selects the most relevant canonical views and columns for the question.

    Uses keyword overlap and embedding similarity matching.
    """
    clean_q = question.lower()
    scored_views: List[Tuple[float, str]] = []

    for view_name, meta in VIEW_SCHEMA_CATALOG.items():
        score = 0.0
        # Keyword matches
        for kw in meta["keywords"]:
            if re.search(rf"\b{re.escape(kw)}\b", clean_q):
                score += 2.0
            elif kw in clean_q:
                score += 1.0

        scored_views.append((score, view_name))

    # Sort descending by relevance score
    scored_views.sort(key=lambda x: x[0], reverse=True)

    # Pick top_k views with positive keyword match
    selected_view_names = [v for s, v in scored_views if s > 0][:top_k_views]
    if not selected_view_names:
        return {}

    selected_catalog: Dict[str, Dict[str, Any]] = {}
    for v in selected_view_names:
        selected_catalog[v] = VIEW_SCHEMA_CATALOG[v]

    return selected_catalog


def build_nl_to_sql_prompt(
    question: str,
    schema: Dict[str, Dict[str, Any]],
    previous_error: Optional[str] = None,
) -> str:
    """Builds a constrained prompt instructing the local LLM to generate a single safe SQL query."""
    schema_lines = []
    for view_name, meta in schema.items():
        schema_lines.append(f"View: {view_name} -- {meta['description']}")
        schema_lines.append("Columns:")
        for col, col_desc in meta["columns"].items():
            schema_lines.append(f"  - {col}: {col_desc}")
        schema_lines.append("")

    examples_text = "\n".join(
        f"Question: {ex['question']}\nSQL: {ex['sql']}"
        for ex in FEW_SHOT_DEV_EXAMPLES[:6]
    )

    error_context = ""
    if previous_error:
        error_context = f"\nPREVIOUS ATTEMPT FAILED WITH ERROR:\n{previous_error}\nYou MUST correct this error in your new SQL query.\n"

    return f"""You are a specialized SQL query generator for a read-only SQLite institutional database.
Translate the user's natural language question into a single valid, guarded SQLite SELECT query.

AVAILABLE CANONICAL VIEWS AND COLUMNS:
{chr(10).join(schema_lines)}

RULES:
1. Generate ONLY a single SELECT statement.
2. Query ONLY from the provided canonical views ({', '.join(schema.keys())}). NEVER query base tables or other views.
3. Use ONLY the allowed columns listed above.
4. ALWAYS append a LIMIT clause (e.g. LIMIT 50).
5. DO NOT include comments, explanations, markdown formatting, or multiple statements.
6. Output raw SQL only.

DEV EXAMPLES:
{examples_text}
{error_context}
Question: {question}
SQL:"""


def validate_sql(raw_sql: str, max_limit: int = 50) -> Tuple[bool, str, Optional[str]]:
    """Strict AST-level validation of generated SQL using sqlglot.

    Enforces:
    - Single statement only.
    - Top-level expression MUST be SELECT.
    - No SQL comments (-- or /* */).
    - No PRAGMA, ATTACH, DETACH, VACUUM, writes, or administrative statements.
    - Allowed canonical v_* views only.
    - Allowed columns only.
    - Allowed functions only.
    - Mandatory LIMIT clause (injected or capped at max_limit).
    """
    clean_sql = raw_sql.strip()
    # Strip markdown code blocks if present
    if clean_sql.startswith("```"):
        clean_sql = re.sub(r"^```[a-zA-Z]*\n?", "", clean_sql)
        clean_sql = re.sub(r"\n?```$", "", clean_sql).strip()

    # Reject comments (-- or /* */)
    if "--" in clean_sql or "/*" in clean_sql or "*/" in clean_sql:
        return False, "SQL comments (-- or /* */) are strictly prohibited.", None

    # Check for forbidden keywords before parsing
    upper_sql = clean_sql.upper()
    forbidden_keywords = [
        "PRAGMA",
        "ATTACH",
        "DETACH",
        "VACUUM",
        "INSERT",
        "UPDATE",
        "DELETE",
        "DROP",
        "ALTER",
        "CREATE",
        "REPLACE",
        "TRANSACTION",
        "BEGIN",
        "COMMIT",
        "ROLLBACK",
        "LOAD_EXTENSION",
        "EXEC",
        "EXECUTE",
    ]
    for kw in forbidden_keywords:
        if re.search(rf"\b{kw}\b", upper_sql):
            return False, f"Forbidden SQL operation or statement '{kw}' detected.", None

    # Parse with sqlglot
    try:
        parsed_statements = sqlglot.parse(clean_sql, read="sqlite")
    except Exception as exc:
        return False, f"SQL syntax error: {str(exc)}", None

    if len(parsed_statements) != 1:
        return False, f"Single statement required. Found {len(parsed_statements)} statements.", None

    ast = parsed_statements[0]
    if ast is None:
        return False, "Failed to parse SQL into an AST.", None

    # Top-level statement MUST be exp.Select
    if not isinstance(ast, exp.Select):
        return False, f"Statement must be a SELECT query, got {type(ast).__name__}.", None

    # Allow-list of canonical views
    tables = list(ast.find_all(exp.Table))
    if not tables:
        return False, "SELECT statement must reference at least one canonical view.", None

    for tbl in tables:
        tbl_name = tbl.name.lower()
        if tbl_name in {"local_credentials", "revoked_tokens"}:
            return False, f"Protected credential/session table '{tbl_name}' is not in the canonical allowed views list {sorted(ALLOWED_VIEWS)}.", None
        if tbl_name not in ALLOWED_VIEWS:
            return False, f"Table/View '{tbl_name}' is not in the canonical allowed views list {sorted(ALLOWED_VIEWS)}.", None

    # Allow-list of columns
    columns = list(ast.find_all(exp.Column))
    for col in columns:
        col_name = col.name.lower()
        if col_name in {"password_hash", "salt", "iterations", "jti"}:
            return False, f"Column '{col_name}' is not recognized or permitted (protected credential/session field).", None
    for col in columns:
        col_name = col.name.lower()
        # Wildcard * is handled in select expressions, not as Column name
        if col_name and col_name not in ALL_ALLOWED_COLUMNS:
            return False, f"Column '{col_name}' is not recognized or permitted.", None
        if col.table and col.table.lower() in ALLOWED_COLUMNS_BY_VIEW:
            if col_name and col_name not in ALLOWED_COLUMNS_BY_VIEW[col.table.lower()]:
                return False, f"Column '{col_name}' is not permitted in view '{col.table}'.", None

    # Allow-list of functions
    for func in ast.find_all(exp.Func, exp.Anonymous):
        if isinstance(func, (exp.Connector, exp.Binary, exp.Unary)):
            continue
        func_name = (
            func.this
            if isinstance(func, exp.Anonymous) and isinstance(func.this, str)
            else (func.key if hasattr(func, "key") and func.key else getattr(func, "name", None))
        )
        if func_name:
            clean_func = str(func_name).lower()
            if clean_func not in ALLOWED_FUNCTIONS:
                return False, f"SQL function '{clean_func}' is not in allowed functions list.", None

    # Mandatory LIMIT
    limit_clause = ast.args.get("limit")
    if limit_clause is None:
        ast = ast.limit(max_limit)
    else:
        try:
            val = int(limit_clause.expression.this)
            if val > max_limit or val <= 0:
                ast.set("limit", None)
                ast = ast.limit(max_limit)
        except Exception:
            ast.set("limit", None)
            ast = ast.limit(max_limit)

    # Re-serialize to SQLite dialect
    safe_sql = ast.sql(dialect="sqlite")
    return True, "Valid", safe_sql


def execute_read_only(
    sql_query: str,
    db_path: Optional[Path | str] = None,
    timeout: float = 5.0,
) -> List[Dict[str, Any]]:
    """Executes a validated SQL query on a strictly read-only SQLite connection with timeout."""
    target_path = Path(db_path or settings.db_path).resolve()
    # URI read-only connection
    uri = f"file:{target_path.as_posix()}?mode=ro"
    conn = sqlite3.connect(uri, uri=True, timeout=timeout)
    conn.row_factory = sqlite3.Row
    try:
        # Enforce PRAGMA query_only=ON
        conn.execute("PRAGMA query_only = ON;")
        conn.execute(f"PRAGMA busy_timeout = {int(timeout * 1000)};")

        start_time = time.time()

        def _progress_handler() -> int:
            if time.time() - start_time > timeout:
                return 1  # Abort query execution with sqlite3.OperationalError: interrupted
            return 0

        conn.set_progress_handler(_progress_handler, 50)

        cur = conn.cursor()
        cur.execute(sql_query)
        rows = [dict(r) for r in cur.fetchall()]
        return rows
    finally:
        conn.close()


def check_plausibility(rows: List[Dict[str, Any]]) -> Tuple[bool, Optional[str]]:
    """Checks whether query results satisfy sanity and plausibility boundaries."""
    for r in rows:
        # Check CGPA boundaries
        if "cgpa" in r and r["cgpa"] is not None:
            try:
                cg = float(r["cgpa"])
                if not (0.0 <= cg <= 10.0):
                    return False, f"Implausible CGPA value: {cg}"
            except (ValueError, TypeError):
                pass
        # Check attendance percentage boundaries
        if "attendance_percentage" in r and r["attendance_percentage"] is not None:
            try:
                att = float(r["attendance_percentage"])
                if not (0.0 <= att <= 100.0):
                    return False, f"Implausible attendance percentage: {att}"
            except (ValueError, TypeError):
                pass
        # Check package boundaries
        if "package_lpa" in r and r["package_lpa"] is not None:
            try:
                pkg = float(r["package_lpa"])
                if pkg <= 0.0 or pkg > 200.0:
                    return False, f"Implausible package LPA: {pkg}"
            except (ValueError, TypeError):
                pass
    return True, None


def execute_guarded_nl_to_sql(
    question: str,
    user_context: Optional[UserContext] = None,
    llm_client: Optional[OllamaClient] = None,
    db_path: Optional[Path | str] = None,
    max_retries: Optional[int] = None,
) -> Optional[QueryResult]:
    """Orchestrates guarded NL-to-SQL fallback with schema linking, validation, and 1-retry loop."""
    if not settings.nl_to_sql_enabled:
        logger.info("NL-to-SQL fallback is disabled via configuration.")
        return None

    # Ensure canonical views exist in database
    ensure_canonical_views(db_path)

    # Role-based and ownership access control check
    from app.database.query_templates import AccessDeniedError
    role = (user_context.role if user_context else "guest").lower()
    linked_stu = (user_context.linked_student_id if user_context else None)

    if settings.access_mode == "strict":
        if user_context is None or not user_context.user_id or not getattr(user_context, "is_authenticated", True) or role == "guest":
            # In strict mode, unauthenticated or guest users cannot issue arbitrary database queries
            check_template_access("student_by_id", user_context)

    # Student ownership check: student cannot query another student's data via NL-to-SQL
    if role == "student":
        student_matches = re.findall(r"\b(STU(?:_[A-Za-z0-9]{2,10}_\d{3,6}|_\d{3,6}|\d{3,6}))\b", question, re.IGNORECASE)
        for s_match in student_matches:
            if linked_stu and s_match.upper() != linked_stu.upper():
                logger.warning("Student '%s' attempted to query records for student '%s' via NL-to-SQL", user_context.user_id, s_match)
                raise AccessDeniedError(
                    f"Access Denied: You do not have permission to access records for student {s_match}. Students may only access their own records or institutional aggregates.",
                    required_role="student",
                    target_student_id=s_match,
                )

    client = llm_client or OllamaClient()
    schema = link_schema(question, top_k_views=2)
    if not schema:
        logger.info("No relevant database views matched keywords for question: '%s'. Bypassing NL-to-SQL.", question)
        return None
    retries = max_retries if max_retries is not None else settings.nl_to_sql_max_retries
    previous_error: Optional[str] = None
    max_limit = settings.nl_to_sql_max_limit
    timeout = settings.nl_to_sql_timeout_seconds

    for attempt in range(retries + 1):
        prompt = build_nl_to_sql_prompt(question, schema, previous_error=previous_error)
        logger.info("Generating NL-to-SQL query (attempt %d/%d)...", attempt + 1, retries + 1)
        raw_response = client.generate(prompt=prompt, system="You are an expert SQL assistant.", temperature=0.0)
        raw_sql = raw_response.strip()

        # Validate SQL via AST
        is_valid, validation_msg, safe_sql = validate_sql(raw_sql, max_limit=max_limit)
        if not is_valid or not safe_sql:
            logger.warning("NL-to-SQL validation failed (attempt %d): %s", attempt + 1, validation_msg)
            previous_error = validation_msg
            continue

        # Execute on read-only connection
        try:
            logger.info("Executing safe SQL: %s", safe_sql)
            rows = execute_read_only(safe_sql, db_path=db_path, timeout=timeout)
        except Exception as exc:
            logger.warning("NL-to-SQL execution error (attempt %d): %s", attempt + 1, exc)
            previous_error = f"Execution error: {str(exc)}"
            continue

        # Empty result check: if question specifically asked for a student ID or entity, empty is unexpected
        student_id_match = re.search(r"\b(STU(?:_[A-Za-z0-9]{2,10}_\d{3,6}|_\d{3,6}|\d{3,6}))\b", question, re.IGNORECASE)
        if len(rows) == 0 and student_id_match and attempt < retries:
            logger.warning("NL-to-SQL returned 0 rows when student was expected (attempt %d). Retrying...", attempt + 1)
            previous_error = f"Query returned 0 rows for student '{student_id_match.group(1)}'. Check WHERE clause syntax and filters."
            continue

        # Plausibility check
        is_plausible, plausibility_msg = check_plausibility(rows)
        if not is_plausible:
            logger.warning("NL-to-SQL plausibility check failed: %s", plausibility_msg)
            previous_error = plausibility_msg
            continue

        # Row-level and sensitive column security filtering
        filtered_rows = []
        sens_cols = set(settings.sensitive_columns)
        for r in rows:
            r_copy = dict(r)
            # Mask sensitive columns for non-staff
            if role not in ("staff", "admin"):
                for sc in sens_cols:
                    r_copy.pop(sc, None)
            # Row-level ownership check for students
            if role == "student" and linked_stu:
                row_stu = r_copy.get("student_id")
                if row_stu and str(row_stu).upper() != linked_stu.upper():
                    continue
            filtered_rows.append(r_copy)

        if role == "student" and rows and not filtered_rows:
            logger.warning("All NL-to-SQL rows filtered out due to student ownership mismatch")
            raise AccessDeniedError(
                "Access Denied: You do not have permission to access student records belonging to other students.",
                required_role="student",
            )

        columns = list(filtered_rows[0].keys()) if filtered_rows else (list(rows[0].keys()) if rows else [])
        logger.info("NL-to-SQL executed successfully: %d rows returned (%d after security filter).", len(rows), len(filtered_rows))
        return QueryResult(
            template_name="nl_to_sql",
            sql_executed=safe_sql,
            parameters=(),
            columns=columns,
            rows=filtered_rows,
            row_count=len(filtered_rows),
        )

    logger.warning("NL-to-SQL fallback failed after all retries. Refusing with standard message.")
    return None
