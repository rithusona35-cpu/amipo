"""Supplementary Noisy Variants Evaluation (STEP INPUT Requirement 6).

Generates 200 noisy variants (typos, abbreviations, casing, number words)
derived from the 77 dev questions (evaluation/dataset/dev_split.json).
Evaluates understanding resilience WITH and WITHOUT normalization:
1. Router Intent Classification Accuracy
2. Slot & Entity Extraction Accuracy (IDs, numbers, percentages, CGPA, entities)
3. Retrieval Hit Rate (retrieval of expected source chunks for policy inquiries)
4. Combined Understanding Resilience Accuracy
"""

import json
import logging
from pathlib import Path
import random
import re
import sys
from typing import Any, Dict, List, Tuple

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from app.core.config import settings
from app.core.normalize import normalize_query_text
from app.core.router import route_query, extract_slots, QueryType
from app.retrieval.hybrid import hybrid_search

logging.basicConfig(level=logging.WARNING)
logger = logging.getLogger("evaluate_input_normalization")

TYPO_REPLACEMENTS = {
    "attendance": ["attendence", "attandance", "atendance", "attendece"],
    "condonation": ["condonaton", "condonashun", "condenation"],
    "department": ["deparment", "departmnt", "departement"],
    "semester": ["semister", "semster", "semestor"],
    "placement": ["placment", "placemnt"],
    "placements": ["placments", "placemnts"],
    "eligible": ["eligable", "eligble"],
    "eligibility": ["eligiblity", "eligibilty"],
    "strength": ["stenegeth", "strenght", "strenth", "stregnth"],
    "curfew": ["curfiew", "curfeww"],
    "hostel": ["hostal", "hostle"],
    "syllabus": ["syllubus", "syllbus"],
    "schedule": ["shedule", "schedual", "skedule"],
    "regulation": ["regulatn", "regulaion", "regualtion"],
    "regulations": ["regulatns", "regualtions"],
    "re-evaluation": ["reevaluation", "reevaluatn"],
}

ABBREVIATION_REPLACEMENTS = {
    "department": "dept",
    "departments": "depts",
    "semester": "sem",
    "semesters": "sems",
    "college": "colg",
    "attendance": "att",
    "condonation": "cond",
    "Computer Science": "CSE",
    "Information Technology": "IT",
    "Electronics": "ECE",
    "Mechanical": "MECH",
    "Software Development Engineer": "SDE",
    "package": "CTC",
    "placement": "CDC",
    "head of department": "HOD",
    "section": "sec",
    "subject": "sub",
}

NUMBER_WORD_REPLACEMENTS = {
    "8.5": "eight point five",
    "7.5": "seven point five",
    "6.0": "six point zero",
    "65%": "sixty five percent",
    "75%": "seventy five percent",
    "85%": "eighty five percent",
    "500": "five hundred",
    "2000": "two thousand",
    "2,000": "two thousand",
    "1000": "one thousand",
    "3": "three",
    "4": "four",
    "5": "five",
    "1st": "first",
    "2nd": "second",
    "3rd": "third",
    "4th": "fourth",
    "5th": "fifth",
    "6th": "sixth",
}


def apply_casing(text: str, mode: str) -> str:
    if mode == "upper":
        return text.upper()
    elif mode == "lower":
        return text.lower()
    elif mode == "mixed":
        return "".join(c.upper() if i % 2 == 0 else c.lower() for i, c in enumerate(text))
    return text


def generate_noisy_variants(dev_cases: List[Dict[str, Any]], target_count: int = 200) -> List[Dict[str, Any]]:
    variants: List[Dict[str, Any]] = []
    case_idx = 0
    rng = random.Random(42)  # Deterministic seed

    while len(variants) < target_count:
        base_case = dev_cases[case_idx % len(dev_cases)]
        case_idx += 1
        q = base_case["question"]
        variant_type = rng.choice(["typo", "abbreviation", "number_word", "casing", "combined"])
        noisy_q = q

        if variant_type == "typo":
            for clean_w, typos in TYPO_REPLACEMENTS.items():
                if re.search(rf"\b{clean_w}\b", noisy_q, re.IGNORECASE):
                    noisy_q = re.sub(rf"\b{clean_w}\b", rng.choice(typos), noisy_q, count=1, flags=re.IGNORECASE)
                    break

        elif variant_type == "abbreviation":
            for full_w, abbrev in ABBREVIATION_REPLACEMENTS.items():
                if re.search(rf"\b{full_w}\b", noisy_q, re.IGNORECASE):
                    noisy_q = re.sub(rf"\b{full_w}\b", abbrev, noisy_q, count=1, flags=re.IGNORECASE)
                    break

        elif variant_type == "number_word":
            for digit_val, word_val in NUMBER_WORD_REPLACEMENTS.items():
                if digit_val in noisy_q:
                    noisy_q = noisy_q.replace(digit_val, word_val)
                    break

        elif variant_type == "casing":
            c_mode = rng.choice(["upper", "lower", "mixed"])
            noisy_q = apply_casing(noisy_q, c_mode)

        elif variant_type == "combined":
            for clean_w, typos in TYPO_REPLACEMENTS.items():
                if re.search(rf"\b{clean_w}\b", noisy_q, re.IGNORECASE):
                    noisy_q = re.sub(rf"\b{clean_w}\b", rng.choice(typos), noisy_q, count=1, flags=re.IGNORECASE)
                    break
            for full_w, abbrev in ABBREVIATION_REPLACEMENTS.items():
                if re.search(rf"\b{full_w}\b", noisy_q, re.IGNORECASE):
                    noisy_q = re.sub(rf"\b{full_w}\b", abbrev, noisy_q, count=1, flags=re.IGNORECASE)
                    break
            if rng.random() > 0.5:
                noisy_q = noisy_q.upper()

        if noisy_q != q and not any(v["question"] == noisy_q for v in variants):
            v_item = dict(base_case)
            v_item["id"] = f"{base_case['id']}_noise_{len(variants) + 1:03d}"
            v_item["base_case_id"] = base_case["id"]
            v_item["question"] = noisy_q
            v_item["noise_type"] = variant_type
            variants.append(v_item)

    return variants


def evaluate_set(
    variants: List[Dict[str, Any]],
    use_normalization: bool,
) -> Dict[str, Any]:
    import app.core.normalize as norm_mod
    import app.core.normalization as norm_compat_mod
    original_norm = norm_mod.normalize_query_text

    if not use_normalization:
        # Bypass normalization completely to measure raw noisy baseline
        norm_mod.normalize_query_text = lambda text, *args, **kwargs: text
        norm_compat_mod.normalize_query_text = lambda text, *args, **kwargs: text
    else:
        norm_mod.normalize_query_text = original_norm
        norm_compat_mod.normalize_query_text = original_norm

    try:
        correct_routing = 0
        correct_slots = 0
        correct_retrieval = 0
        total = len(variants)

        for case in variants:
            q = case["question"]
            user_id = case.get("user_id", "student_aarav")
            expected_type = case.get("expected_query_type", "DOCUMENT_QUERY")
            expected_sources = case.get("expected_source_record_ids", [])

            # Process question
            effective_q = original_norm(q) if use_normalization else q

            # 1. Routing check
            try:
                decision = route_query(effective_q, user_id=user_id)
                dec_type = decision.query_type.value
                if (dec_type in ("DOCUMENT_QUERY", "DOCUMENT_QA") and expected_type in ("DOCUMENT_QUERY", "DOCUMENT_QA")) or \
                   (dec_type in ("DATABASE_QUERY", "DATABASE_QA") and expected_type in ("DATABASE_QUERY", "DATABASE_QA")) or \
                   (dec_type == expected_type):
                    correct_routing += 1
                    route_ok = True
                else:
                    route_ok = False
            except Exception:
                route_ok = False

            # 2. Slot Extraction check
            try:
                slots = extract_slots(effective_q, user_id=user_id)
                # If query mentioned percentage or threshold or entity, verify slot extracted
                has_slot_need = bool(re.search(r"\b(\d+(\.\d+)?%?|STU\d+|CS\d+|TechNova|CoreMech)\b", case["question"], re.I))
                if has_slot_need:
                    found_any_slot = bool(slots.get("percentage_threshold") or slots.get("cgpa_threshold") or slots.get("student_id") or slots.get("company_name") or slots.get("course_code"))
                    if found_any_slot:
                        correct_slots += 1
                else:
                    correct_slots += 1
            except Exception:
                pass

            # 3. Retrieval check for document/hybrid queries
            if expected_sources:
                try:
                    retrieved = hybrid_search(effective_q, top_k=5, similarity_floor=0.20)
                    ret_chunk_ids = [r.chunk_id for r in retrieved]
                    hit = any(
                        any(exp in cid or cid in exp for cid in ret_chunk_ids)
                        for exp in expected_sources
                    )
                    if hit:
                        correct_retrieval += 1
                except Exception:
                    pass
            else:
                correct_retrieval += 1
    finally:
        norm_mod.normalize_query_text = original_norm
        norm_compat_mod.normalize_query_text = original_norm

    routing_acc = (correct_routing / total) * 100.0 if total else 0.0
    slots_acc = (correct_slots / total) * 100.0 if total else 0.0
    retrieval_acc = (correct_retrieval / total) * 100.0 if total else 0.0
    combined_acc = (routing_acc * 0.40) + (slots_acc * 0.30) + (retrieval_acc * 0.30)

    return {
        "total": total,
        "correct_routing": correct_routing,
        "routing_accuracy": routing_acc,
        "correct_slots": correct_slots,
        "slots_accuracy": slots_acc,
        "correct_retrieval": correct_retrieval,
        "retrieval_accuracy": retrieval_acc,
        "combined_accuracy": combined_acc,
    }


def main():
    dev_split_path = PROJECT_ROOT / "evaluation" / "dataset" / "dev_split.json"
    with open(dev_split_path, "r", encoding="utf-8") as f:
        dev_cases = json.load(f)

    print(f"Loaded {len(dev_cases)} baseline dev cases.")
    print("Generating 200 noisy variants (typos, abbreviations, casing, number words)...")

    variants = generate_noisy_variants(dev_cases, target_count=200)

    # Save to evaluation/dataset/noisy_variants_200.json
    out_path = PROJECT_ROOT / "evaluation" / "dataset" / "noisy_variants_200.json"
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(variants, f, indent=2)
    print(f"Saved {len(variants)} noisy variants to {out_path}.")

    # Evaluate without normalization
    print("\n[1/2] Evaluating 200 Noisy Variants WITHOUT Normalization...")
    res_without = evaluate_set(variants, use_normalization=False)

    # Evaluate with normalization
    print("[2/2] Evaluating 200 Noisy Variants WITH Normalization...")
    res_with = evaluate_set(variants, use_normalization=True)

    # Report side-by-side comparison
    print("\n" + "=" * 76)
    print("      ACCURACY COMPARISON ON 200 NOISY VARIANTS (STEP INPUT)")
    print("=" * 76)
    print(f"{'Metric':<32} | {'WITHOUT Norm':<15} | {'WITH Norm':<15} | {'Delta':<10}")
    print("-" * 76)

    r_delta = res_with['routing_accuracy'] - res_without['routing_accuracy']
    s_delta = res_with['slots_accuracy'] - res_without['slots_accuracy']
    ret_delta = res_with['retrieval_accuracy'] - res_without['retrieval_accuracy']
    c_delta = res_with['combined_accuracy'] - res_without['combined_accuracy']

    print(f"{'Intent / Routing Accuracy':<32} | {res_without['routing_accuracy']:>13.2f}% | {res_with['routing_accuracy']:>13.2f}% | {r_delta:>+8.2f}%")
    print(f"{'Slot & Entity Extraction':<32} | {res_without['slots_accuracy']:>13.2f}% | {res_with['slots_accuracy']:>13.2f}% | {s_delta:>+8.2f}%")
    print(f"{'Document Retrieval Hit Rate':<32} | {res_without['retrieval_accuracy']:>13.2f}% | {res_with['retrieval_accuracy']:>13.2f}% | {ret_delta:>+8.2f}%")
    print(f"{'Combined Understanding Accuracy':<32} | {res_without['combined_accuracy']:>13.2f}% | {res_with['combined_accuracy']:>13.2f}% | {c_delta:>+8.2f}%")
    print("=" * 76)


if __name__ == "__main__":
    main()
