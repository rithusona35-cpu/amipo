"""Patch confidence calculation in orchestrator.py (STEP COVERAGE)."""

from pathlib import Path

root = Path(__file__).resolve().parent.parent
orch_path = root / "app" / "core" / "orchestrator.py"

with open(orch_path, "r", encoding="utf-8") as f:
    content = f.read()

# Normalize CRLF -> LF for matching
content_lf = content.replace("\r\n", "\n")

# 1. Cap ambig_ans confidence at 0.70
old1 = """                ambig_ans = "\\n\\n".join(interps[:3])
                resp = AskResponse(
                    answer=ambig_ans,
                    sources=interp_sources[:3],
                    confidence=0.90,
                    query_type="DATABASE_QUERY",
                )"""

new1 = """                ambig_ans = "\\n\\n".join(interps[:3])
                resp = AskResponse(
                    answer=ambig_ans,
                    sources=interp_sources[:3],
                    confidence=float(settings.confidence_caps.get("assumed_interpretation", 0.70)),
                    query_type="DATABASE_QUERY",
                )"""

assert old1 in content_lf, "old1 not found"
content_lf = content_lf.replace(old1, new1, 1)

# 2. Cap entity resolution interp_answers confidence at 0.70
old2 = """                            ans_text = "The query is ambiguous. Here are the data-backed interpretations:\\n\\n" + "\\n\\n".join(interp_answers)
                            resp = AskResponse(
                                answer=ans_text,
                                sources=interp_cites,
                                confidence=0.95,
                                query_type=decision.query_type.value,
                            )"""

new2 = """                            ans_text = "The query is ambiguous. Here are the data-backed interpretations:\\n\\n" + "\\n\\n".join(interp_answers)
                            resp = AskResponse(
                                answer=ans_text,
                                sources=interp_cites,
                                confidence=float(settings.confidence_caps.get("assumed_interpretation", 0.70)),
                                query_type=decision.query_type.value,
                            )"""

assert old2 in content_lf, "old2 not found"
content_lf = content_lf.replace(old2, new2, 1)

# 3. Cap admission requirements fallback confidence at 0.70
old3 = """                resp = AskResponse(
                    answer=full_ans,
                    sources=cites,
                    confidence=0.95,
                    query_type="DOCUMENT_QUERY",
                )"""

new3 = """                resp = AskResponse(
                    answer=full_ans,
                    sources=cites,
                    confidence=float(settings.confidence_caps.get("assumed_interpretation", 0.70)),
                    query_type="DOCUMENT_QUERY",
                )"""

assert old3 in content_lf, "old3 not found"
content_lf = content_lf.replace(old3, new3, 1)

# 4. Generative confidence computation factors
old4 = """        try:
            confidence = confidence_fn(
                avg_similarity=avg_sim,
                supporting_sources_count=len(val_result.validated_citations),
                k_expected=settings.retrieval_k,
                sql_valid=sql_valid,
                is_grounded=val_result.is_valid,
                has_sql=decision.query_type in (QueryType.DATABASE_QUERY, QueryType.HYBRID_QUERY),
                has_docs=decision.query_type in (QueryType.DOCUMENT_QUERY, QueryType.HYBRID_QUERY),
                question=effective_question,
            )"""

new4 = """        from app.grounding.confidence import compute_numeric_support_coverage
        num_support = compute_numeric_support_coverage(val_result.final_answer, evidence_bundle)
        is_partial = (num_support < 1.0) or getattr(val_result, "is_partial", False)
        is_assumed = bool(decision.extracted_slots.get("is_assumed_interpretation", False))

        try:
            confidence = confidence_fn(
                avg_similarity=avg_sim,
                supporting_sources_count=len(val_result.validated_citations),
                k_expected=settings.retrieval_k,
                sql_valid=sql_valid,
                is_grounded=val_result.is_valid,
                has_sql=decision.query_type in (QueryType.DATABASE_QUERY, QueryType.HYBRID_QUERY),
                has_docs=decision.query_type in (QueryType.DOCUMENT_QUERY, QueryType.HYBRID_QUERY),
                question=effective_question,
                numeric_support=num_support,
                is_partial_support=is_partial,
                is_assumed_interpretation=is_assumed,
            )"""

assert old4 in content_lf, "old4 not found"
content_lf = content_lf.replace(old4, new4, 1)

# Save with CRLF line endings
content_crlf = content_lf.replace("\n", "\r\n")
with open(orch_path, "wb") as f:
    f.write(content_crlf.encode("utf-8"))

print("orchestrator.py patched successfully!")

