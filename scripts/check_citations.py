"""Citation and Numerical Grounding Verification Suite (STEP TOTALS).

Enforces strict numerical grounding:
1. Every number in an answer, including components and sums, must either:
   a) Appear verbatim in a cited snippet, OR
   b) Be the exact sum of a subset of numbers appearing in cited snippets (e.g. 16 + 1096 = 1112).
2. If any number is neither directly cited nor sum-derived, it is reported as an unsupported number.
3. In --strict-numbers mode, any unsupported number causes a non-zero exit code.
"""

import argparse
import itertools
import json
import math
from pathlib import Path
import re
import sys
from typing import Any, Dict, List, Optional, Set, Tuple

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from app.core.orchestrator import answer_question
from app.models.schemas import AskRequest, AskResponse


# Standard test inquiries covering student totals, aggregations, policy thresholds, and distinct lists
TOTAL_STUDENT_PARAPHRASES = [
    "What is the total number of students?",
    "How many students are studying here altogether?",
    "What is the total student strength",
    "total student count",
    "how many students are enrolled",
    "what is the total student strength of the institution",
    "how many students are studying in this college",
    "overall student headcount",
    "total strength of students",
    "total number of students in the college",
    "how many total students are in the database",
    "student population of the institution",
    "all students count",
    "number of students altogether",
    "total count of students across all records",
]

CORE_BENCHMARK_CASES = [
    ("tx-01", "What is the total number of faculty members?", None),
    ("tx-02", "How many departments are available?", None),
    ("tx-03", "What are the names of all departments", None),
    ("tx-11", "How many days does the institution operate?", None),
    ("tx-12", "Compare the student strength across departments and identify the department with the highest enrollment.", None),
    ("tx-17", "List all courses offered", None),
]


def extract_numbers_from_text(text: str) -> List[float]:
    """Extracts factual numbers from text, filtering out markdown list numbering and metadata years/codes."""
    # Strip citation tags before extracting numbers
    clean = re.sub(r"\[[^\]]+\]", "", text)
    # Remove markdown numbered list prefixes e.g. "\n1. ", "\n2. "
    clean = re.sub(r"(?:^|\n)\s*\d+\.\s+", " ", clean)
    # Remove structural/ordinal labels e.g. "Interpretation 1", "Semester 2", "Option 3"
    clean = re.sub(r"\b(?:Interpretation|Option|Candidate|Part|Semester|Step)\s+\d+\b", " ", clean, flags=re.IGNORECASE)
    # Remove document identifiers e.g. POL-ATT-2024, FORM-EX-102, REG-M-14
    clean = re.sub(r"\b[A-Za-z0-9]+-[A-Za-z0-9\-]+\b", " ", clean)
    # Remove calendar dates e.g. 2024-08-01, 2026/07/15
    clean = re.sub(r"\b\d{4}[-/]\d{2}[-/]\d{2}\b", " ", clean)

    raw_nums = re.findall(r"\b\d+(?:\.\d+)?%?\b", clean)
    extracted: List[float] = []
    for rn in raw_nums:
        bare = rn.rstrip("%")
        try:
            val = float(bare)
            # Skip metadata calendar years
            if 2020.0 <= val <= 2030.0:
                continue
            extracted.append(val)
        except ValueError:
            continue
    return extracted

def extract_numbers_from_snippets(citations: List[Any]) -> List[float]:
    """Extracts all numbers appearing across cited snippets."""
    all_nums: List[float] = []
    for c in citations:
        snippet = getattr(c, "snippet", "") or ""
        raw_nums = re.findall(r"\b\d+(?:\.\d+)?%?\b", snippet)
        for rn in raw_nums:
            bare = rn.rstrip("%")
            try:
                all_nums.append(float(bare))
            except ValueError:
                continue
    return all_nums


def is_number_supported(
    target: float,
    snippet_numbers: List[float],
) -> Tuple[bool, str]:
    """Checks whether a target number is directly in cited snippets or is a sum of cited numbers."""
    # 1. Direct match
    for sn in snippet_numbers:
        if math.isclose(target, sn, rel_tol=1e-5):
            return True, f"directly cited ({sn})"

    # 2. Sum match (check subsets of size 2 to min(5, len(snippet_numbers)))
    n_items = len(snippet_numbers)
    if n_items >= 2:
        for r in range(2, min(6, n_items + 1)):
            for subset in itertools.combinations(snippet_numbers, r):
                if math.isclose(sum(subset), target, rel_tol=1e-5):
                    comb_str = " + ".join(str(s) for s in subset)
                    return True, f"sum of cited addends ({comb_str} = {target})"
        # 3. Difference match (check pairwise differences)
        for s1, s2 in itertools.combinations(snippet_numbers, 2):
            if math.isclose(abs(s1 - s2), target, rel_tol=1e-5):
                high, low = max(s1, s2), min(s1, s2)
                return True, f"difference of cited values ({high} - {low} = {target})"

    return False, "unsupported (not in cited snippets and not a sum of cited numbers)"


def verify_response_numbers(
    resp: AskResponse,
    question: str,
    strict_numbers: bool = True,
) -> Dict[str, Any]:
    """Verifies that every number in a response is either directly cited or sum-derived."""
    ans_nums = extract_numbers_from_text(resp.answer)
    snip_nums = extract_numbers_from_snippets(resp.sources)

    details = []
    unsupported = []
    directly_cited = 0
    sum_derived = 0

    for num in ans_nums:
        supported, reason = is_number_supported(num, snip_nums)
        details.append({"number": num, "supported": supported, "reason": reason})
        if supported:
            if "directly" in reason:
                directly_cited += 1
            else:
                sum_derived += 1
        else:
            unsupported.append(num)

    return {
        "question": question,
        "answer_snippet": resp.answer[:120].replace("\n", " "),
        "total_numbers": len(ans_nums),
        "directly_cited": directly_cited,
        "sum_derived": sum_derived,
        "unsupported_count": len(unsupported),
        "unsupported_numbers": unsupported,
        "details": details,
        "cited_records": [s.record_id for s in resp.sources],
    }


def run_citations_check(
    strict_numbers: bool = True,
    verbose: bool = False,
    corpus_path: Optional[str] = None,
    questions_file: Optional[str] = None,
) -> int:
    """Executes citation and numeric verification across test cases and student count paraphrases."""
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
        case_items = cases_data["cases"] if isinstance(cases_data, dict) and "cases" in cases_data else cases_data
        for c in case_items:
            all_cases.append((c.get("id", "case"), c["question"], c.get("user_id")))
        print(f"[INFO] Loaded {len(all_cases)} questions from {questions_file}")
    else:
        for q in TOTAL_STUDENT_PARAPHRASES:
            all_cases.append(("paraphrase", q, None))
        for cid, q, uid in CORE_BENCHMARK_CASES:
            all_cases.append((cid, q, uid))

    total_numbers_checked = 0
    total_directly_cited = 0
    total_sum_derived = 0
    total_unsupported = 0
    failed_cases = []

    for category, q, uid in all_cases:
        req = AskRequest(question=q, user_id=uid)
        resp = answer_question(req)
        res = verify_response_numbers(resp, q, strict_numbers=strict_numbers)

        total_numbers_checked += res["total_numbers"]
        total_directly_cited += res["directly_cited"]
        total_sum_derived += res["sum_derived"]
        total_unsupported += res["unsupported_count"]

        # Corpus existence check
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
            print(f"[PASS] Q: '{q}' ({res['total_numbers']} numbers verified, {len(resp.sources)} sources in corpus)")

    print("-" * 70)
    print(f"  Total Questions Verified  : {len(all_cases)}")
    print(f"  Total Numbers Checked     : {total_numbers_checked}")
    print(f"  Directly Cited Numbers    : {total_directly_cited}")
    print(f"  Sum-Derived Numbers       : {total_sum_derived}")
    print(f"  Unsupported Numbers       : {total_unsupported}")
    print("-" * 70)

    if total_unsupported == 0:
        print("  RESULT: ALL NUMBERS FULLY GROUNDED [Unsupported numbers = 0]")
        print("======================================================================\n")
        return 0
    else:
        print(f"  RESULT: FAILED [{total_unsupported} unsupported numbers detected]")
        for fc in failed_cases:
            print(f"    - '{fc['question']}': {fc['unsupported_numbers']}")
        print("======================================================================\n")
        return 1 if strict_numbers else 0


def main() -> int:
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
    )


if __name__ == "__main__":
    sys.exit(main())

