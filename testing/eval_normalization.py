"""Evaluate all 4 data normalization conditions (A-D) and print Section 4 tables."""

import argparse
from datetime import date
import json
from pathlib import Path
from statistics import median
import sys
import time

from dotenv import load_dotenv

# Same setup as conftest.py: make backend/src importable and load the repo's .env
# before importing jam (conversations.py reads ARC_API_KEY at import time).
REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "backend" / "src"))
load_dotenv(REPO_ROOT / ".env")

from jam.llm.conversations import arc_llm  # noqa: E402
from jam.llm.normalization import normalize_company  # noqa: E402

CASES_PATH = Path(__file__).resolve().parent / "cases" / "data_normalization.json"

CONDITIONS = [
    ("A", "Handwritten baseline (regex + fuzzy)"),
    ("B", "LLM zero-shot (prompt + schema)"),
    ("C", "LLM one-shot (+1 example)"),
    ("D", "LLM few-shot (+3 examples)"),
]


def run_eval(limit_cases: int | None = None):
    data = json.loads(CASES_PATH.read_text())
    companies = data["companies"]
    id_to_name = {c["company_id"]: c["company_name"] for c in companies}
    cases = data["cases"][:limit_cases] if limit_cases else data["cases"]

    client = arc_llm()
    print(f"Run date: {date.today().isoformat()}")
    print(f"Cases evaluated: {len(cases)} ({sum(len(c['variants']) for c in cases)} variants)\n")

    summary_rows = []
    all_failures = []

    for code, label in CONDITIONS:
        correct = 0
        total = 0
        latencies = []
        by_diff = {"easy": [0, 0], "medium": [0, 0], "hard": [0, 0]}

        for case in cases:
            expected_id = case["expected_company_id"]
            diff = case["difficulty"]

            for variant in case["variants"]:
                start = time.perf_counter()
                pred_id = normalize_company(companies, variant, condition=code, client=client)
                elapsed = time.perf_counter() - start
                latencies.append(elapsed)

                total += 1
                by_diff[diff][1] += 1
                if pred_id == expected_id:
                    correct += 1
                    by_diff[diff][0] += 1
                else:
                    all_failures.append(
                        {
                            "condition": code,
                            "case": case["id"],
                            "difficulty": diff,
                            "variant": variant,
                            "expected": f"{id_to_name[expected_id]} ({expected_id})",
                            "predicted": f"{id_to_name.get(pred_id, 'None')} ({pred_id})",
                        }
                    )

        acc_pct = (correct / total) * 100 if total else 0.0
        med_lat = median(latencies) if latencies else 0.0
        diff_note = ", ".join(
            f"{d}: {c}/{n}" for d, (c, n) in by_diff.items() if n > 0
        )
        summary_rows.append((f"{code}: {label}", f"{acc_pct:.1f}%", f"{med_lat:.3f}", "$0 (VT ARC)", diff_note))

    print("### Section 4 Results Table (Data Normalization)\n")
    print("| Condition | Accuracy (%) | Median latency (s) | Cost per 100 requests | Notes |")
    print("| :--- | :--- | :--- | :--- | :--- |")
    for row in summary_rows:
        print(f"| {' | '.join(row)} |")

    print("\n### Failures Observed\n")
    if not all_failures:
        print("No failures!")
    else:
        print("| Condition | Case | Difficulty | Input | Expected | Predicted |")
        print("| :--- | :--- | :--- | :--- | :--- | :--- |")
        for f in all_failures:
            print(
                f"| {f['condition']} | {f['case']} | {f['difficulty']} | "
                f"`{f['variant']}` | {f['expected']} | {f['predicted']} |"
            )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--half",
        action="store_true",
        help="Run only the first 5 cases (half the test set) for a quick Phase 2 check.",
    )
    args = parser.parse_args()
    run_eval(limit_cases=5 if args.half else None)