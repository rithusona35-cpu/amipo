"""Dataset Leakage & Test Contamination Verification (STEP G2).

Audits behavior-training datasets (train.jsonl) against protected evaluation suites
and held-out benchmark documents to guarantee zero test leakage.
"""

import argparse
import glob
import json
import logging
from pathlib import Path
import re
import sys
from typing import Dict, List, Set, Tuple

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("check_leakage")


def normalize_text(text: str) -> str:
    """Normalizes text for comparison by stripping punctuation and casing."""
    t = text.lower().strip()
    t = re.sub(r"[^\w\s]", "", t)
    return " ".join(t.split())


def compute_jaccard_similarity(s1: str, s2: str) -> float:
    """Computes word-level Jaccard similarity between two strings."""
    w1 = set(s1.split())
    w2 = set(s2.split())
    if not w1 or not w2:
        return 0.0
    return len(w1 & w2) / len(w1 | w2)


def extract_user_question_and_citations(example: Dict) -> Tuple[str, List[str]]:
    """Extracts user question and cited record IDs from a chat-formatted JSONL record."""
    question = ""
    citations = []

    messages = example.get("messages", [])
    for m in messages:
        role = m.get("role")
        content = m.get("content", "")
        if role == "user":
            # Extract text following === QUESTION ===
            if "=== QUESTION ===" in content:
                parts = content.split("=== QUESTION ===")[1].split("=== EVIDENCE BUNDLE ===")[0]
                question = parts.strip()
            else:
                question = content.strip()
        elif role == "assistant":
            # Extract [record_id] citations
            matches = re.findall(r"\[([a-zA-Z0-9_:\-]+)\]", content)
            citations.extend(matches)

    return question, citations


def check_leakage(
    protect_args: List[str],
    train_path: Path,
    val_path: Path,
    threshold: float = 0.80,
) -> int:
    print("=" * 70)
    print("           DATASET LEAKAGE & TEST CONTAMINATION AUDIT")
    print("=" * 70)

    # 1. Gather protected questions and protected document stems
    protected_questions: Dict[str, str] = {}  # norm_q -> original_q (source)
    protected_doc_stems: Set[str] = set()

    for pattern in protect_args:
        matched = glob.glob(pattern, recursive=True)
        if not matched:
            p = Path(pattern)
            if p.exists():
                matched = [str(p)]

        for fpath in matched:
            p = Path(fpath)
            stem = p.stem.lower()

            # Document stems in data/provided
            if "data/provided" in fpath.replace("\\", "/") or "policy" in stem:
                protected_doc_stems.add(stem)

            # Evaluation cases in JSON files
            if p.suffix.lower() == ".json":
                try:
                    with open(p, "r", encoding="utf-8") as f:
                        data = json.load(f)
                    case_list = data if isinstance(data, list) else data.get("cases", [])
                    for c in case_list:
                        if isinstance(c, dict) and "question" in c:
                            q_raw = c["question"].strip()
                            q_norm = normalize_text(q_raw)
                            cid = c.get("id", p.name)
                            protected_questions[q_norm] = f"{cid}: {q_raw}"
                except Exception as exc:
                    logger.warning("Could not read %s: %s", fpath, exc)

    print(f"  [INFO] Protected Evaluation Questions Loaded : {len(protected_questions)}")
    print(f"  [INFO] Protected Benchmark Documents Held Out: {sorted(list(protected_doc_stems))}")
    print(f"  [INFO] Target Train File Path               : {train_path}")
    print("-" * 70)

    if not train_path.exists():
        print(f"  [FAIL] Train file does not exist: {train_path}")
        return 1

    # 2. Inspect train.jsonl
    train_records = []
    with open(train_path, "r", encoding="utf-8") as f:
        for idx, line in enumerate(f, 1):
            line = line.strip()
            if line:
                train_records.append((idx, json.loads(line)))

    print(f"  [INFO] Total Train Records Inspected        : {len(train_records)}")

    exact_matches: List[Tuple[int, str, str]] = []
    fuzzy_matches: List[Tuple[int, str, str, float]] = []
    doc_leaks: List[Tuple[int, str, str]] = []

    for line_no, ex in train_records:
        q, cites = extract_user_question_and_citations(ex)
        q_norm = normalize_text(q)

        # Check A: Exact Question Match
        if q_norm in protected_questions:
            exact_matches.append((line_no, q, protected_questions[q_norm]))

        # Check B: Fuzzy / Jaccard Similarity
        for pq_norm, pq_orig in protected_questions.items():
            sim = compute_jaccard_similarity(q_norm, pq_norm)
            if sim >= threshold and q_norm != pq_norm:
                fuzzy_matches.append((line_no, q, pq_orig, round(sim, 3)))

        # Check C: Protected Document / Citation Contamination
        for c in cites:
            for stem in protected_doc_stems:
                if stem in c.lower():
                    doc_leaks.append((line_no, stem, c))

    print("-" * 70)
    print(" AUDIT FINDINGS:")
    print(f"  - Exact Question Overlaps   : {len(exact_matches)}")
    print(f"  - High-Similarity Overlaps  : {len(fuzzy_matches)}")
    print(f"  - Benchmark Doc Citations   : {len(doc_leaks)}")

    all_clean = (len(exact_matches) == 0 and len(fuzzy_matches) == 0 and len(doc_leaks) == 0)

    if exact_matches:
        print("\n  [LEAK] Exact Matches Found:")
        for lno, t_q, p_q in exact_matches[:5]:
            print(f"    Line {lno}: '{t_q}' == '{p_q}'")

    if fuzzy_matches:
        print("\n  [LEAK] High-Similarity Matches Found:")
        for lno, t_q, p_q, sim in fuzzy_matches[:5]:
            print(f"    Line {lno} (sim={sim}): '{t_q}' =~ '{p_q}'")

    if doc_leaks:
        print("\n  [LEAK] Protected Document Citations Found in Train Set:")
        for lno, stem, cid in doc_leaks[:5]:
            print(f"    Line {lno}: Protected '{stem}' cited via [{cid}]")

    print("-" * 70)
    if all_clean:
        print("  FINAL RESULT: PASS [Zero Test Contamination / Zero Benchmark Leakage]")
        print("=" * 70)
        return 0
    else:
        print("  FINAL RESULT: FAIL [Dataset Contamination Detected]")
        print("=" * 70)
        return 1


def main():
    parser = argparse.ArgumentParser(description="Check training dataset for evaluation leakage.")
    parser.add_argument("--protect", nargs="+", default=["evaluation/*.json", "data/provided/placement_policy.txt"], help="Protected evaluation suites and benchmark documents")
    parser.add_argument("--train-file", type=str, default="training/train.jsonl", help="Path to train.jsonl")
    parser.add_argument("--val-file", type=str, default="training/val.jsonl", help="Path to val.jsonl")
    parser.add_argument("--threshold", type=float, default=0.80, help="Jaccard similarity threshold for fuzzy leakage")

    args = parser.parse_args()

    res = check_leakage(
        protect_args=args.protect,
        train_path=Path(args.train_file),
        val_path=Path(args.val_file),
        threshold=args.threshold,
    )
    sys.exit(res)


if __name__ == "__main__":
    main()

