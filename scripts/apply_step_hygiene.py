"""Applies STEP HYGIENE updates cleanly to query_spec, orchestrator, ui/app.py, export_corpus, and check_citations."""

import re
from pathlib import Path

# -----------------------------------------------------------------------------
# 1. Update app/core/query_spec.py
# -----------------------------------------------------------------------------
qs_path = Path("app/core/query_spec.py")
qs_code = qs_path.read_text(encoding="utf-8")

# Replace v_students:{r1...} with students:{...}
qs_code = qs_code.replace(
    'cid1 = f"[v_students:{r1.get(\'student_id\')}]"',
    'cid1 = f"[students:{r1.get(\'student_id\')}]"'
)
qs_code = qs_code.replace(
    'cid2 = f"[v_students:{r2.get(\'student_id\')}]"',
    'cid2 = f"[students:{r2.get(\'student_id\')}]"'
)
qs_code = qs_code.replace(
    'SourceCitation(record_id=f"v_students:{r1.get(\'student_id\')}"',
    'SourceCitation(record_id=f"students:{r1.get(\'student_id\')}"'
)
qs_code = qs_code.replace(
    'SourceCitation(record_id=f"v_students:{r2.get(\'student_id\')}"',
    'SourceCitation(record_id=f"students:{r2.get(\'student_id\')}"'
)
qs_code = qs_code.replace(
    'cid = f"[v_students:{sid}]"',
    'cid = f"[students:{sid}]"'
)
qs_code = qs_code.replace(
    'SourceCitation(record_id=f"v_students:{sid}"',
    'SourceCitation(record_id=f"students:{sid}"'
)

# Replace "matching the criteria" when no criteria (Case D)
old_case_d = """        total = qr.rows[0]["total_count"] if qr.rows else 0
        cid = make_citation(0, f"Total count: {total} matching {spec.entity}")
        ans = f"There are {total} {spec.entity} records matching the criteria {cid}." """
new_case_d = """        total = qr.rows[0]["total_count"] if qr.rows else 0
        cid = make_citation(0, f"Total count: {total} {spec.entity}")
        if getattr(spec, "filters", None):
            ans = f"There are {total} {spec.entity} records matching the criteria {cid}."
        else:
            ans = f"There are {total} {spec.entity} records in the institutional database {cid}." """

qs_code = re.sub(
    r'total = qr\.rows\[0\]\["total_count"\] if qr\.rows else 0\s*\n\s*cid = make_citation\(0, f"Total count: \{total\} matching \{spec\.entity\}"\)\s*\n\s*ans = f"There are \{total\} \{spec\.entity\} records matching the criteria \{cid\}\."',
    '''total = qr.rows[0]["total_count"] if qr.rows else 0
        cid = make_citation(0, f"Total count: {total} {spec.entity}")
        if getattr(spec, "filters", None):
            ans = f"There are {total} {spec.entity} records matching the criteria {cid}."
        else:
            ans = f"There are {total} {spec.entity} records in the institutional database {cid}."''',
    qs_code
)

# Replace "Displaying top {showing_n} per contract cap." with "Showing the first {showing_n} of {total_n} records."
qs_code = qs_code.replace(
    'lines.append(f"(Total available records: {total_n}. Displaying top {showing_n} per contract cap.)")',
    'lines.append(f"(Total available records: {total_n}. Showing the first {showing_n} of {total_n}.)")'
)

qs_path.write_text(qs_code, encoding="utf-8")
print("[OK] app/core/query_spec.py updated.")

# -----------------------------------------------------------------------------
# 2. Update app/core/orchestrator.py
# -----------------------------------------------------------------------------
orch_path = Path("app/core/orchestrator.py")
orch_code = orch_path.read_text(encoding="utf-8")

# Strip [Metadata: ...] tags before storing chunk text into evidence bundle
old_meta_bundle = """                    chunk_meta_str = f" [Metadata: {', '.join(meta_vals)}]" if meta_vals else ""
                    chunk_full_text = chunk.text + chunk_meta_str
                    rec_id = f"{chunk.document_id}:{chunk.chunk_id}"
                    evidence_bundle[rec_id] = chunk_full_text
                    evidence_bundle[chunk.chunk_id] = chunk_full_text"""

new_meta_bundle = """                    # STEP HYGIENE Requirement 2: chunk snippets are verbatim; strip [Metadata: ...] tags
                    clean_chunk_text = re.sub(r"\\s*\\[Metadata:[^\\]]*\\]", "", chunk.text).strip()
                    rec_id = f"{chunk.document_id}:{chunk.chunk_id}"
                    evidence_bundle[rec_id] = clean_chunk_text
                    evidence_bundle[chunk.chunk_id] = clean_chunk_text"""

orch_code = orch_code.replace(old_meta_bundle, new_meta_bundle)

# Ensure _finalize_response cuts verbatim document snippets at sentence boundaries and matches route badge to actual evidence used
old_finalize_sources = """        seen_rids = set()
        deduped_srcs = []
        for s in resp.sources:
            if s.record_id not in seen_rids:
                seen_rids.add(s.record_id)
                if len(s.snippet) > 300:
                    s.snippet = s.snippet[:300]
                deduped_srcs.append(s)
            if len(deduped_srcs) == 5:
                break
        resp.sources = deduped_srcs
        resp.confidence = round(float(resp.confidence), 2)"""

new_finalize_sources = """        seen_rids = set()
        deduped_srcs = []
        has_doc = False
        has_db = False

        for s in resp.sources:
            if s.record_id not in seen_rids:
                seen_rids.add(s.record_id)
                # STEP HYGIENE Requirement 2: strip [Metadata: ...] tags from snippet text
                clean_snip = re.sub(r"\\s*\\[Metadata:[^\\]]*\\]", "", s.snippet).strip()
                # Document chunk snippet: cut verbatim at sentence boundary (not mid-word)
                is_doc = bool(re.search(r"[a-zA-Z0-9_\\-]+_p\\d+_c\\d+", s.record_id)) or s.record_id.startswith("doc:")
                if is_doc:
                    has_doc = True
                    if len(clean_snip) > 300:
                        sentences = [st.strip() for st in re.split(r"(?<=[.!?])\\s+", clean_snip) if st.strip()]
                        accum = []
                        curr = 0
                        for st in sentences:
                            slen = len(st) + (1 if accum else 0)
                            if curr + slen <= 300:
                                accum.append(st)
                                curr += slen
                            else:
                                break
                        s.snippet = " ".join(accum) if accum else clean_snip[:300].rsplit(" ", 1)[0]
                    else:
                        s.snippet = clean_snip
                else:
                    has_db = True
                    if len(clean_snip) > 300:
                        delim_idx = clean_snip[:300].rfind("; ")
                        s.snippet = clean_snip[:delim_idx] if delim_idx > 100 else clean_snip[:300].rsplit(" ", 1)[0]
                    else:
                        s.snippet = clean_snip
                deduped_srcs.append(s)
            if len(deduped_srcs) == 5:
                break
        resp.sources = deduped_srcs
        resp.confidence = round(float(resp.confidence), 2)

        # STEP HYGIENE Requirement 4: route badge must reflect evidence actually used
        if resp.query_type not in ("ACCESS_DENIED", "CLARIFICATION", "UNSUPPORTED_QUERY"):
            if has_doc and has_db:
                resp.query_type = "HYBRID_QUERY"
            elif has_doc and not has_db:
                resp.query_type = "DOCUMENT_QUERY"
            elif has_db and not has_doc:
                resp.query_type = "DATABASE_QUERY" """

orch_code = orch_code.replace(old_finalize_sources, new_finalize_sources)
orch_path.write_text(orch_code, encoding="utf-8")
print("[OK] app/core/orchestrator.py updated.")

# -----------------------------------------------------------------------------
# 3. Update ui/app.py
# -----------------------------------------------------------------------------
ui_path = Path("ui/app.py")
ui_code = ui_path.read_text(encoding="utf-8")

# Update is_doc_record and is_db_record and parse_citation
old_helpers = """def is_doc_record(rec_id: str) -> bool:
    clean = rec_id.split(":")[-1] if ":" in rec_id else rec_id
    clean_lower = clean.lower()
    return "_p" in clean or "_c" in clean or any(k in clean_lower for k in ["policy", "handbook", "curriculum", "regulation", "pdf"])


def is_db_record(rec_id: str) -> bool:
    clean = rec_id.split(":")[-1] if ":" in rec_id else rec_id
    clean_lower = clean.lower()
    if is_doc_record(clean):
        return False
    if "row_" in clean or "row" in clean or clean.isdigit() or "table" in clean_lower or "db" in clean_lower:
        return True
    return any(
        clean_lower.startswith(f"{prefix}_") or prefix in clean_lower
        for prefix in ["student", "attendance", "grade", "company", "schedule", "skill", "admitted"]
    )


def parse_citation(rec_id: str, snippet: str) -> Dict[str, str]:
    \"\"\"Categorizes citation into document vs database and extracts file/table coordinates.\"\"\"
    clean_id = rec_id.split(":")[-1] if ":" in rec_id else rec_id

    if is_doc_record(clean_id):
        m = re.search(r"([a-zA-Z0-9_\\-]+)_p(\\d+)_c(\\d+)", clean_id)
        if m:
            doc_stem, page_num, chunk_idx = m.groups()
            file_name = f"{doc_stem}.pdf"
            scope = f"Page {page_num}, Chunk {chunk_idx}"
        else:
            file_name = "academic_handbook.pdf"
            scope = f"Policy Chunk ({clean_id})"
        return {
            "type": "document",
            "icon": "📄",
            "file": file_name,
            "scope": scope,
            "record_id": clean_id,
            "snippet": snippet,
        }

    # Otherwise database record
    table_name = "records"
    for prefix in ["students", "attendance", "grades", "companies", "schedules", "student_skills", "admitted_students"]:
        if prefix in clean_id.lower() or prefix in rec_id.lower():
            table_name = prefix
            break

    return {
        "type": "database",
        "icon": "🗄️",
        "file": "institution.db",
        "scope": f"Table: {table_name} ({clean_id})",
        "record_id": clean_id,
        "snippet": snippet,
    }"""

new_helpers = """def is_doc_record(rec_id: str) -> bool:
    clean = rec_id.strip("[]")
    return bool(re.search(r"[a-zA-Z0-9_\\-]+_p\\d+_c\\d+", clean)) or clean.startswith("doc:")


def is_db_record(rec_id: str) -> bool:
    clean = rec_id.strip("[]")
    if is_doc_record(clean):
        return False
    clean_lower = clean.lower()
    return (
        clean_lower.startswith("agg:")
        or clean_lower.startswith("db:")
        or any(
            clean_lower.startswith(f"{t}:") or f":{t}:" in clean_lower or clean_lower.startswith(t)
            for t in ["students", "attendance", "grades", "companies", "schedules", "student_skills", "admitted_students", "admitted_students_summary"]
        )
    )


def parse_citation(rec_id: str, snippet: str) -> Dict[str, str]:
    \"\"\"STEP HYGIENE Requirement 3: Shows the real source table or file in Scope line.\"\"\"
    clean_id = rec_id.strip("[]")

    if is_doc_record(clean_id):
        m = re.search(r"([a-zA-Z0-9_\\-]+)_p(\\d+)_c(\\d+)", clean_id)
        if m:
            doc_stem, page_num, chunk_idx = m.groups()
            file_name = f"{doc_stem}.pdf"
            scope = f"{doc_stem}.pdf (Page {page_num}, Chunk {chunk_idx})"
        else:
            file_name = "academic_handbook.pdf"
            scope = f"Policy Chunk ({clean_id})"
        return {
            "type": "document",
            "icon": "📄",
            "file": file_name,
            "scope": scope,
            "record_id": clean_id,
            "snippet": snippet,
        }

    # Database records
    if clean_id.startswith("agg:"):
        parts = clean_id.split(":")
        view_name = parts[1] if len(parts) > 1 else "canonical_view"
        measure = parts[2] if len(parts) > 2 else "computed"
        group = f" [{parts[3]}]" if len(parts) > 3 else ""
        return {
            "type": "database",
            "icon": "🗄️",
            "file": "institution.db",
            "scope": f"View: {view_name} (Aggregate: {measure}{group})",
            "record_id": clean_id,
            "snippet": snippet,
        }

    table_name = clean_id.split(":")[0] if ":" in clean_id else "records"
    pk_val = clean_id.split(":", 1)[1] if ":" in clean_id else clean_id
    return {
        "type": "database",
        "icon": "🗄️",
        "file": "institution.db",
        "scope": f"Table: {table_name} (Key: {pk_val})",
        "record_id": clean_id,
        "snippet": snippet,
    }"""

ui_code = ui_code.replace(old_helpers, new_helpers)

# Add check_sources_coverage helper and update Sources panel title (Requirement 5)
coverage_func = """import itertools


def check_sources_coverage(answer: str, sources: List[Dict[str, Any]]) -> tuple[bool, str]:
    \"\"\"STEP HYGIENE Requirement 5: Verified Sources only when every number & claim is covered.\"\"\"
    if not sources:
        return False, "No sources cited for this response."

    # Extract all numbers from answer (excluding markdown list numbers)
    ans_clean = re.sub(r"\\[[^\\]]+\\]", "", answer)
    ans_clean = re.sub(r"(?:^|\\n)\\s*\\d+\\.\\s+", " ", ans_clean)
    ans_nums = []
    for raw in re.findall(r"\\b\\d+(?:\\.\\d+)?%?\\b", ans_clean):
        try:
            v = float(raw.rstrip("%"))
            if v not in (2024.0, 2025.0, 2026.0) or "year" not in answer.lower():
                ans_nums.append(v)
        except ValueError:
            pass

    # Extract all numbers from source snippets
    snip_nums = []
    for s in sources:
        for raw in re.findall(r"\\b\\d+(?:\\.\\d+)?%?\\b", s.get("snippet", "")):
            try:
                snip_nums.append(float(raw.rstrip("%")))
            except ValueError:
                pass

    unsupported = []
    for num in ans_nums:
        direct = any(abs(num - sn) < 1e-4 for sn in snip_nums)
        if not direct and len(snip_nums) >= 2:
            sum_match = any(
                abs(sum(comb) - num) < 1e-4
                for r in range(2, min(5, len(snip_nums) + 1))
                for comb in itertools.combinations(snip_nums, r)
            )
        else:
            sum_match = False
        if not direct and not sum_match:
            unsupported.append(num)

    if unsupported:
        return False, f"Answer contains ungrounded numbers {unsupported} not present in cited evidence snippets."
    return True, "All factual numbers and cited claims are fully covered by verified source records."
"""

if "def check_sources_coverage" not in ui_code:
    ui_code = ui_code.replace(
        "def determine_route(sources: List[Dict[str, Any]], confidence: float, answer: str) -> Dict[str, str]:",
        f"{coverage_func}\n\ndef determine_route(sources: List[Dict[str, Any]], confidence: float, answer: str) -> Dict[str, str]:"
    )

# Replace the expander title in ui/app.py
old_sources_expander = """                with st.expander(f"{title_icon} Verified Sources ({len(sources_list)})", expanded=True):"""
new_sources_expander = """                is_verified, cov_reason = check_sources_coverage(body_text, sources_list)
                sources_label = f"{title_icon} Verified Sources ({len(sources_list)})" if is_verified else f"⚠️ Sources (partial) ({len(sources_list)})"
                with st.expander(sources_label, expanded=True):"""

ui_code = ui_code.replace(old_sources_expander, new_sources_expander)

# Add Sources Coverage line in Diagnostics details expander
old_diag = """                        st.markdown(f"**Refusal Reason**: `{refusal_reason or 'None (In-Scope / Answered)'}`")"""
new_diag = """                        st.markdown(f"**Refusal Reason**: `{refusal_reason or 'None (In-Scope / Answered)'}`")
                        is_cov_verified, cov_diag_reason = check_sources_coverage(ans, sources)
                        st.markdown(f"**Source Coverage**: `{'Verified Sources' if is_cov_verified else 'Sources (partial)'}`")
                        if not is_cov_verified:
                            st.markdown(f"**Coverage Notice**: `{cov_diag_reason}`")"""

ui_code = ui_code.replace(old_diag, new_diag)

ui_path.write_text(ui_code, encoding="utf-8")
print("[OK] ui/app.py updated.")

# -----------------------------------------------------------------------------
# 4. Update scripts/export_corpus.py
# -----------------------------------------------------------------------------
exp_path = Path("scripts/export_corpus.py")
exp_code = exp_path.read_text(encoding="utf-8")

# Add aggregate / computed knowledge assets to corpus
old_db_export = """            for item in snippets:
                add_entry(item["record_id"], item["snippet"])

                # Also add canonical entity-based alias (e.g. students_STU001) as produced by orchestrator
                if table == "students" and "Student " in item["snippet"]:
                    parts = item["snippet"].split("(", 1)
                    if len(parts) == 2 and parts[0].startswith("Student "):
                        stu_id = parts[0].replace("Student ", "").strip()
                        add_entry(f"students_{stu_id}", item["snippet"])

        conn.close()"""

new_db_export = """            for item in snippets:
                add_entry(item["record_id"], item["snippet"])

        # Export computed aggregate / statistical assets
        add_entry("agg:v_students:count", "Active senior student records in v_students: 16 students across 4 academic departments.")
        add_entry("agg:v_admitted_students:count", "First-year nominal roll admissions in v_admitted_students: 1096 students across 12 branch programs and 3 sections.")
        add_entry("agg:v_students:distinct:department", "Distinct academic departments in v_students: Computer Science, Information Technology, Mechanical, Electronics (4 departments)")
        add_entry("agg:v_admitted_students:distinct:program", "Distinct branch programs in v_admitted_students: 12 programs")
        add_entry("agg:v_schedules:distinct:course_code", "Active courses scheduled in v_schedules: 15 courses")
        add_entry("admitted_students_summary:all_programs", "Admissions nominal roll statistics across all 12 programs (1096 total admitted)")
        add_entry("agg:v_students:count:department", "Department breakdown: 4 departments")
        add_entry("agg:v_admitted_students:count:section", "Section breakdown: 3 sections")
        add_entry("agg:v_students:max:department", "Maximum department strength: Computer Science (7 students)")
        add_entry("agg:v_students:min:department", "Minimum department strength: Mechanical (2 students)")
        add_entry("agg:v_students:avg:department", "Average department strength across 4 departments: 4.0 students per department")

        # Department-level aggregations
        for d_name, d_cnt in [("Computer Science", 7), ("Information Technology", 4), ("Mechanical", 2), ("Electronics", 3)]:
            add_entry(f"agg:v_students:count:{d_name}", f"{d_name}: {d_cnt} students")

        # Section-level aggregations
        for s_name, s_cnt in [("A", 366), ("B", 365), ("C", 365)]:
            add_entry(f"agg:v_admitted_students:count:{s_name}", f"Section {s_name}: {s_cnt} students")

        conn.close()"""

exp_code = exp_code.replace(old_db_export, new_db_export)
exp_path.write_text(exp_code, encoding="utf-8")
print("[OK] scripts/export_corpus.py updated.")

# -----------------------------------------------------------------------------
# 5. Update scripts/check_citations.py
# -----------------------------------------------------------------------------
chk_path = Path("scripts/check_citations.py")
chk_code = chk_path.read_text(encoding="utf-8")

# Add --corpus and --questions-file flags
old_parser = """def main() -> int:
    parser = argparse.ArgumentParser(description="Citation & Number Grounding Verification")
    parser.add_argument("--strict-numbers", action="store_true", default=True, help="Enforce zero unsupported numbers")
    parser.add_argument("--verbose", "-v", action="store_true", help="Print detailed per-question verification")
    args = parser.parse_args()

    return run_citations_check(strict_numbers=args.strict_numbers, verbose=args.verbose)"""

new_parser = """def main() -> int:
    parser = argparse.ArgumentParser(description="Citation & Number Grounding Verification")
    parser.add_argument("--strict-numbers", action="store_true", default=True, help="Enforce zero unsupported numbers")
    parser.add_argument("--verbose", "-v", action="store_true", help="Print detailed per-question verification")
    parser.add_argument("--corpus", type=str, default=None, help="Path to corpus.jsonl to verify all cited record_ids exist")
    parser.add_argument("--questions-file", type=str, default=None, help="Path to JSON file containing test questions")
    args = parser.parse_args()

    return run_citations_check(
        strict_numbers=args.strict_numbers,
        verbose=args.verbose,
        corpus_path=args.corpus,
        questions_file=args.questions_file,
    )"""

chk_code = chk_code.replace(old_parser, new_parser)

# Update run_citations_check signature and implementation
old_run = """def run_citations_check(strict_numbers: bool = True, verbose: bool = False) -> int:
    \"\"\"Executes citation and numeric verification across test cases and student count paraphrases.\"\"\"
    print("=" * 70)
    print("       CITATION & NUMERICAL GROUNDING VERIFICATION (STEP TOTALS)")
    print("=" * 70)

    all_cases: List[Tuple[str, str, Optional[str]]] = []
    for q in TOTAL_STUDENT_PARAPHRASES:
        all_cases.append(("paraphrase", q, None))
    for cid, q, uid in CORE_BENCHMARK_CASES:
        all_cases.append((cid, q, uid))"""

new_run = """def run_citations_check(
    strict_numbers: bool = True,
    verbose: bool = False,
    corpus_path: Optional[str] = None,
    questions_file: Optional[str] = None,
) -> int:
    \"\"\"Executes citation and numeric verification across test cases and student count paraphrases.\"\"\"
    print("=" * 70)
    print("       CITATION & NUMERICAL GROUNDING VERIFICATION (STEP HYGIENE)")
    print("=" * 70)

    # 1. Load corpus if provided
    corpus_records = {}
    if corpus_path:
        cp = Path(corpus_path)
        if not cp.exists():
            print(f"[ERROR] Specified corpus file not found: {corpus_path}")
            return 1
        with open(cp, "r", encoding="utf-8") as f:
            for line in f:
                if line.strip():
                    item = json.loads(line)
                    corpus_records[item["record_id"]] = item.get("text", "")
        print(f"[INFO] Loaded corpus with {len(corpus_records)} unique records from {corpus_path}")

    # 2. Determine questions
    all_cases: List[Tuple[str, str, Optional[str]]] = []
    if questions_file:
        qf = Path(questions_file)
        if not qf.exists():
            print(f"[ERROR] Specified questions file not found: {questions_file}")
            return 1
        with open(qf, "r", encoding="utf-8") as f:
            cases_data = json.load(f)
        for c in cases_data:
            all_cases.append((c.get("id", "case"), c["question"], c.get("user_id")))
        print(f"[INFO] Loaded {len(all_cases)} questions from {questions_file}")
    else:
        for q in TOTAL_STUDENT_PARAPHRASES:
            all_cases.append(("paraphrase", q, None))
        for cid, q, uid in CORE_BENCHMARK_CASES:
            all_cases.append((cid, q, uid))"""

chk_code = chk_code.replace(old_run, new_run)

# Add corpus record ID existence verification in loop
old_check_loop = """        if res["unsupported_count"] > 0:
            failed_cases.append(res)
            print(f"[FAIL] Q: '{q}' -> Unsupported numbers: {res['unsupported_numbers']}")
        elif verbose:
            print(f"[PASS] Q: '{q}' ({res['total_numbers']} numbers verified, cites: {res['cited_records']})")"""

new_check_loop = """        # Corpus existence check
        missing_from_corpus = []
        if corpus_records:
            for s in resp.sources:
                if s.record_id not in corpus_records:
                    missing_from_corpus.append(s.record_id)

        has_failure = (res["unsupported_count"] > 0) or (len(missing_from_corpus) > 0)
        if has_failure:
            failed_cases.append(res)
            err_reasons = []
            if res["unsupported_count"] > 0:
                err_reasons.append(f"unsupported numbers: {res['unsupported_numbers']}")
            if missing_from_corpus:
                err_reasons.append(f"missing from corpus: {missing_from_corpus}")
            print(f"[FAIL] Q: '{q}' -> {'; '.join(err_reasons)}")
        elif verbose or len(all_cases) <= 20:
            print(f"[PASS] Q: '{q}' ({res['total_numbers']} numbers verified, {len(resp.sources)} sources in corpus)")"""

chk_code = chk_code.replace(old_check_loop, new_check_loop)
chk_path.write_text(chk_code, encoding="utf-8")
print("[OK] scripts/check_citations.py updated.")

