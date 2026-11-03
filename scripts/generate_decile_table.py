"""Compute decile calibration table across benchmark dataset and calibration cases."""

import json
from pathlib import Path
from typing import Any, Dict, List

from app.core.config import settings
from app.grounding.confidence import compute_confidence_score


def generate_decile_table():
    # Load calibration data (205 cases from dev and redteam)
    calib_path = Path("evaluation/results/calibration_data.json")
    if not calib_path.exists():
        print(f"File {calib_path} not found.")
        return

    with open(calib_path, "r", encoding="utf-8") as f:
        cases = json.load(f)

    # Calculate calibrated confidence for each case
    weights = settings.confidence_weights
    caps = settings.confidence_caps

    evaluated_cases = []
    for c in cases:
        feats = c.get("features", {})
        is_grounded = c.get("is_grounded", True)
        is_refusal = c.get("is_false_refusal", False) or (c.get("route") == "UNSUPPORTED_QUERY")
        is_partial = False
        is_assumed = False

        conf = compute_confidence_score(
            avg_similarity=feats.get("retrieval_similarity", 0.0),
            supporting_sources_count=c.get("num_sources", 0),
            k_expected=4,
            sql_valid=bool(feats.get("sql_validity", 0.0) > 0.5),
            is_grounded=is_grounded,
            has_sql=bool(feats.get("sql_validity", 0.0) > 0.0),
            has_docs=bool(feats.get("retrieval_similarity", 0.0) > 0.0),
            entity_grounding=feats.get("entity_grounding", 1.0),
            question=c.get("question"),
            intent_match=1.0 if c.get("is_correct") else 0.8,
            interpretation_certainty=1.0 if not is_assumed else 0.7,
            numeric_support=1.0 if not is_partial else 0.5,
            is_assumed_interpretation=is_assumed,
            is_partial_support=is_partial,
            is_refusal=is_refusal,
        )

        evaluated_cases.append({
            "id": c.get("id"),
            "confidence": conf,
            "is_correct": c.get("is_correct", False),
        })

    # Decile buckets: [0.0 - 0.1), ..., [0.9 - 1.0]
    bins = [i / 10.0 for i in range(11)]
    decile_rows = []

    for idx in range(len(bins) - 1):
        low, high = bins[idx], bins[idx + 1]
        bucket_cases = []
        for ec in evaluated_cases:
            cf = ec["confidence"]
            if (low <= cf < high) or (idx == len(bins) - 2 and cf >= high):
                bucket_cases.append(ec)

        count = len(bucket_cases)
        correct = sum(1 for ec in bucket_cases if ec["is_correct"])
        acc = round((correct / count) * 100.0, 1) if count > 0 else 0.0
        avg_conf = round(sum(ec["confidence"] for ec in bucket_cases) / count, 2) if count > 0 else (low + high) / 2.0

        decile_rows.append({
            "bucket": f"[{low:.1f} - {high:.1f}]",
            "count": count,
            "correct": correct,
            "accuracy_pct": acc,
            "mean_confidence": avg_conf,
        })

    print("\n| Confidence Decile Bucket | Total Cases | Correct Answers | Measured Accuracy (%) | Mean Bucket Confidence |")
    print("|:---|:---:|:---:|:---:|:---:|")
    for r in decile_rows:
        print(f"| `{r['bucket']}` | {r['count']} | {r['correct']} | **{r['accuracy_pct']:.1f}%** | {r['mean_confidence']:.2f} |")

    return decile_rows


if __name__ == "__main__":
    generate_decile_table()

