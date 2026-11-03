"""Generates committed 70/30 dev/holdout benchmark splits and supplementary variants (Step C6)."""

import json
from pathlib import Path
import random
import re

PROJECT_ROOT = Path(__file__).resolve().parent.parent

# Fixed seed for strictly reproducible benchmark split
RANDOM_SEED = 42

def create_dataset_splits():
    random.seed(RANDOM_SEED)
    src_path = PROJECT_ROOT / "evaluation" / "test_cases.json"
    with open(src_path, "r", encoding="utf-8") as f:
        cases = json.load(f)

    # Stratified split across categories
    by_category = {}
    for c in cases:
        by_category.setdefault(c["category"], []).append(c)

    dev_cases = []
    holdout_cases = []

    for cat in sorted(by_category.keys()):
        cat_items = list(by_category[cat])
        random.shuffle(cat_items)
        n_holdout = max(1, int(round(len(cat_items) * 0.3)))
        holdout = cat_items[:n_holdout]
        dev = cat_items[n_holdout:]
        holdout_cases.extend(holdout)
        dev_cases.extend(dev)

    # Sort by ID for deterministic consistency
    dev_cases.sort(key=lambda x: x["id"])
    holdout_cases.sort(key=lambda x: x["id"])

    out_dir = PROJECT_ROOT / "evaluation" / "dataset"
    out_dir.mkdir(parents=True, exist_ok=True)

    dev_path = out_dir / "dev_split.json"
    holdout_path = out_dir / "holdout_split.json"

    with open(dev_path, "w", encoding="utf-8") as f:
        json.dump(dev_cases, f, indent=2)

    with open(holdout_path, "w", encoding="utf-8") as f:
        json.dump(holdout_cases, f, indent=2)

    print(f"Created Splits: Total={len(cases)} -> Dev={len(dev_cases)} ({len(dev_cases)/len(cases)*100:.1f}%), Holdout={len(holdout_cases)} ({len(holdout_cases)/len(cases)*100:.1f}%)")
    return dev_cases, holdout_cases


def generate_supplementary_variants(dev_cases):
    """Generates 3 realistic generalization variants per dev question:

    1. Conversational paraphrase
    2. Typo / abbreviation variant
    3. Informal shorthand variant
    """
    variants = []

    for c in dev_cases:
        base_id = c["id"]
        q = c["question"]

        # Variant 1: Conversational paraphrase
        if q.startswith("What is the "):
            v1_q = "Could you tell me the " + q[len("What is the "):]
        elif q.startswith("What are the "):
            v1_q = "Please explain the " + q[len("What are the "):]
        elif q.startswith("Can student "):
            v1_q = "Is it possible for student " + q[len("Can student "):]
        elif q.startswith("Is student "):
            v1_q = "Check if student " + q[len("Is student "):]
        elif q.startswith("List all "):
            v1_q = "Show me all " + q[len("List all "):]
        else:
            v1_q = f"Could you clarify: {q}"

        # Variant 2: Typo / abbreviation
        v2_q = q
        replacements = [
            ("attendance", "attndnce"),
            ("requirement", "req"),
            ("placement", "plcmnt"),
            ("examination", "exam"),
            ("policy", "rule"),
            ("schedule", "schdl"),
            ("room", "rm"),
            ("Computer Science", "CSE"),
            ("Information Technology", "IT"),
            ("Electronics", "ECE"),
            ("Mechanical", "MECH"),
        ]
        for old, new in replacements:
            if old in v2_q:
                v2_q = v2_q.replace(old, new)
                break
        if v2_q == q:
            v2_q = q.rstrip("?").lower() + "?"

        # Variant 3: Informal shorthand / direct keyword style
        v3_q = q
        shorthands = [
            (r"^What is the CGPA of student (STU\d{3})\??", r"cgpa of \1?"),
            (r"^What is the attendance percentage of student (STU\d{3})\??", r"attendance of \1?"),
            (r"^What classroom and time slot is scheduled for course ([A-Z]{2,4}\d{3})\??", r"\1 class timing and room?"),
            (r"^Who teaches course ([A-Z]{2,4}\d{3})\b.*", r"\1 faculty instructor?"),
            (r"^What is the package offered by ([A-Za-z\s]+)\b.*", r"ctc of \1?"),
        ]
        matched = False
        for pat, rep in shorthands:
            if re.search(pat, v3_q, re.IGNORECASE):
                v3_q = re.sub(pat, rep, v3_q, flags=re.IGNORECASE)
                matched = True
                break
        if not matched:
            v3_q = "need info: " + q.lower()

        # Build variant records preserving evaluation ground truth
        var_list = [
            {"id": f"{base_id}_v1_paraphrase", "variant_type": "paraphrase", "question": v1_q},
            {"id": f"{base_id}_v2_typo", "variant_type": "typo_abbrev", "question": v2_q},
            {"id": f"{base_id}_v3_shorthand", "variant_type": "informal_shorthand", "question": v3_q},
        ]

        for v in var_list:
            variant_record = dict(c)
            variant_record["id"] = v["id"]
            variant_record["question"] = v["question"]
            variant_record["variant_type"] = v["variant_type"]
            variant_record["base_case_id"] = base_id
            variants.append(variant_record)

    out_path = PROJECT_ROOT / "evaluation" / "dataset" / "supplementary_variants.json"
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(variants, f, indent=2)

    print(f"Generated {len(variants)} supplementary generalization variants ({len(dev_cases)} dev cases x 3 variants).")


if __name__ == "__main__":
    dev, holdout = create_dataset_splits()
    generate_supplementary_variants(dev)
