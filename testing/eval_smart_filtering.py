"""Evaluate all 5 smart filtering conditions (A-E) and print results tables.

Per-case outputs are also written to testing/results/eval_smart_filtering.json.
"""

import argparse
from datetime import date
import json
from pathlib import Path
from statistics import mean, median
import sys
import time

from dotenv import load_dotenv

# Same setup as conftest.py: make backend/src importable and load the repo's .env
# before importing jam (conversations.py reads ARC_API_KEY at import time).
TESTING_DIR = Path(__file__).resolve().parent
REPO_ROOT = TESTING_DIR.parent
sys.path.insert(0, str(REPO_ROOT / "backend" / "src"))
sys.path.insert(0, str(TESTING_DIR))
load_dotenv(REPO_ROOT / ".env")

from jam.llm.conversations import arc_llm  # noqa: E402
from jam.llm.smart_filter import smart_filter  # noqa: E402
from scoring import set_metrics  # noqa: E402

CASES_PATH = TESTING_DIR / "cases" / "smart_filtering.json"
RESULTS_PATH = TESTING_DIR / "results" / "eval_smart_filtering.json"

CONDITIONS = [
    ("A", "Handwritten baseline (substring match)", "$0 (no LLM)"),
    ("B", "LLM zero-shot (prompt only)", "$0 (VT ARC)"),
    ("C", "LLM one-shot (+1 example)", "$0 (VT ARC)"),
    ("D", "LLM few-shot (+3 examples)", "$0 (VT ARC)"),
    ("E", "Embeddings (Qwen3-Embedding-4B + cosine)", "$0 (VT ARC)"),
]


def run_eval(limit_cases: int | None = None):
    data = json.loads(CASES_PATH.read_text())
    candidates = data["candidates"]
    cases = data["cases"][:limit_cases] if limit_cases else data["cases"]

    client = arc_llm()
    print(f"Run date: {date.today().isoformat()}")
    print(f"Cases evaluated: {len(cases)} ({len(candidates)} candidate titles)\n")

    summary_rows = []
    failures = []
    records = []

    for code, label, cost in CONDITIONS:
        f1s, latencies = [], []
        passed = exact = 0
        by_diff = {"easy": [0, 0], "medium": [0, 0], "hard": [0, 0]}

        for case in cases:
            start = time.perf_counter()
            predicted = smart_filter(candidates, case["query"], condition=code, client=client)
            latencies.append(time.perf_counter() - start)

            m = set_metrics(predicted, case["expected"])
            ok = m["f1"] >= case["min_f1"]
            f1s.append(m["f1"])
            exact += m["exact_match"]
            passed += ok
            by_diff[case["difficulty"]][1] += 1
            by_diff[case["difficulty"]][0] += ok

            records.append({"condition": code, "id": case["id"], "difficulty": case["difficulty"],
                            "query": case["query"], "predicted": predicted, "latency_s": latencies[-1],
                            "passed": ok, **m})
            if not ok:
                failures.append((code, case, m))

        n = len(cases)
        diff_note = ", ".join(f"{d}: {c}/{t}" for d, (c, t) in by_diff.items() if t)
        summary_rows.append((
            f"{code}: {label}",
            f"{mean(f1s):.3f}" if f1s else "0.000",
            f"{exact / n * 100:.1f}%" if n else "0.0%",
            f"{passed / n * 100:.1f}%" if n else "0.0%",
            f"{median(latencies):.3f}" if latencies else "0.000",
            cost,
            f"passed {diff_note}",
        ))

    print("### Results Table (Smart Filtering)\n")
    print("| Condition | Mean F1 | Exact match (%) | Pass rate (%) | Median latency (s) | Cost per 100 requests | Notes |")
    print("| :--- | :--- | :--- | :--- | :--- | :--- | :--- |")
    for row in summary_rows:
        print(f"| {' | '.join(row)} |")

    print("\n### Failures Observed (F1 below the case's min_f1)\n")
    if not failures:
        print("No failures!")
    else:
        print("| Condition | Case | Difficulty | Query | F1 | Missing | Extra |")
        print("| :--- | :--- | :--- | :--- | :--- | :--- | :--- |")
        for code, case, m in failures:
            print(f"| {code} | {case['id']} | {case['difficulty']} | `{case['query']}` | "
                  f"{m['f1']:.3f} (min {case['min_f1']}) | {', '.join(m['missing']) or '-'} | "
                  f"{', '.join(m['extra']) or '-'} |")

    RESULTS_PATH.parent.mkdir(exist_ok=True)
    RESULTS_PATH.write_text(json.dumps(records, indent=2))
    print(f"\nPer-case outputs written to {RESULTS_PATH.relative_to(REPO_ROOT)}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--half",
        action="store_true",
        help="Run only the first 5 cases (half the test set) for a quick check.",
    )
    args = parser.parse_args()
    run_eval(limit_cases=5 if args.half else None)
