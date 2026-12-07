"""Evaluate all 4 weekly summary conditions (A-D) and print results tables.

Each output is scored the same way as test_personalized_summary.py: share of required
features included, plus sentiment from an LLM judge. Full summary texts are written to
testing/results/eval_personalized_summary.json.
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
from jam.llm.weekly_summary import generate_summary  # noqa: E402
from adapters import _rows_from_stats, judge_sentiment, summary_context  # noqa: E402
from scoring import feature_inclusion, parse_sentiment  # noqa: E402

CASES_PATH = TESTING_DIR / "cases" / "personalized_summary.json"
RESULTS_PATH = TESTING_DIR / "results" / "eval_personalized_summary.json"

CONDITIONS = [
    ("A", "Handwritten baseline (template, no LLM)", "$0 (no LLM)"),
    ("B", "LLM zero-shot (prompt only, current router)", "$0 (VT ARC)"),
    ("C", "LLM one-shot (+1 example)", "$0 (VT ARC)"),
    ("D", "LLM few-shot (+3 examples)", "$0 (VT ARC)"),
]

EXCERPT_CHARS = 160


def _describe_input(inp: dict) -> str:
    """One-line view of a case's input: student name plus the stats handed to the summary."""
    stats = ", ".join(f"{k}={v}" for k, v in inp["stats"].items())
    return f"{inp['student_name']}: {stats}"


def _excerpt(text: str, limit: int = EXCERPT_CHARS) -> str:
    """Collapse the summary onto one line (table-safe) and cut it at a word boundary."""
    flat = " ".join(text.split()).replace("|", "\\|")
    if len(flat) <= limit:
        return flat
    return flat[:limit].rsplit(" ", 1)[0] + "…"


def _result(record: dict) -> str:
    """'pass', or which check(s) failed: missing features, sentiment out of range, or both."""
    if record["passed"]:
        return "pass"
    reasons = []
    if not record["features_ok"]:
        reasons.append(f"missing features: {', '.join(record['missing_features'])}")
    if not record["sentiment_ok"]:
        reasons.append(f"sentiment {record['sentiment']:.2f} vs target {record['target_sentiment']}")
    return "FAIL (" + "; ".join(reasons) + ")"


def run_eval(limit_cases: int | None = None):
    data = json.loads(CASES_PATH.read_text())
    cases = data["cases"][:limit_cases] if limit_cases else data["cases"]
    context = summary_context()

    client = arc_llm()
    print(f"Run date: {date.today().isoformat()}")
    print(f"Cases evaluated: {len(cases)}")
    print("Latency covers generating the summary only, not the sentiment judge call.\n")

    summary_rows = []
    failures = []
    records = []

    for code, label, cost in CONDITIONS:
        feature_scores, sentiment_errors, latencies, words = [], [], [], []
        passed = 0
        by_diff = {"easy": [0, 0], "medium": [0, 0], "hard": [0, 0]}

        for case in cases:
            inp = case["input"]
            rows = _rows_from_stats(inp["stats"])

            start = time.perf_counter()
            text = generate_summary(*rows, inp["student_name"], condition=code, client=client)
            latencies.append(time.perf_counter() - start)

            features = feature_inclusion(text, case["required_features"], context)
            sentiment = parse_sentiment(judge_sentiment(text))
            target, tol = case["reference"]["sentiment"], case["sentiment_tolerance"]

            features_ok = features["score"] >= case["min_feature_score"]
            sentiment_ok = abs(sentiment - target) <= tol
            ok = features_ok and sentiment_ok

            feature_scores.append(features["score"])
            sentiment_errors.append(abs(sentiment - target))
            words.append(len(text.split()))
            passed += ok
            by_diff[case["difficulty"]][1] += 1
            by_diff[case["difficulty"]][0] += ok

            records.append({"condition": code, "id": case["id"], "difficulty": case["difficulty"],
                            "input": inp, "output": text, "latency_s": latencies[-1],
                            "feature_score": features["score"], "missing_features": features["missing"],
                            "sentiment": sentiment, "target_sentiment": target, "passed": ok,
                            "features_ok": features_ok, "sentiment_ok": sentiment_ok})
            if not ok:
                failures.append((code, case, features, sentiment, features_ok, sentiment_ok, text))

        n = len(cases)
        diff_note = ", ".join(f"{d}: {c}/{t}" for d, (c, t) in by_diff.items() if t)
        summary_rows.append((
            f"{code}: {label}",
            f"{mean(feature_scores) * 100:.1f}%" if n else "0.0%",
            f"{mean(sentiment_errors):.2f}" if n else "0.00",
            f"{passed / n * 100:.1f}%" if n else "0.0%",
            f"{median(latencies):.3f}" if latencies else "0.000",
            cost,
            f"passed {diff_note}; median {median(words):.0f} words" if n else "",
        ))

    print("### Results Table (Personalized Summary)\n")
    print("| Condition | Feature inclusion (%) | Sentiment MAE | Pass rate (%) | Median latency (s) | Cost per 100 requests | Notes |")
    print("| :--- | :--- | :--- | :--- | :--- | :--- | :--- |")
    for row in summary_rows:
        print(f"| {' | '.join(row)} |")

    print("\n### Failures Observed\n")
    if not failures:
        print("No failures!")
    else:
        print("| Condition | Case | Difficulty | Input | Feature score | Missing features | Sentiment (target ± tol) | Output excerpt |")
        print("| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |")
        for code, case, features, sentiment, features_ok, sentiment_ok, text in failures:
            target, tol = case["reference"]["sentiment"], case["sentiment_tolerance"]
            fs = f"{features['score']:.2f} (min {case['min_feature_score']})" + ("" if features_ok else " ✗")
            sent = f"{sentiment:.2f} ({target} ± {tol})" + ("" if sentiment_ok else " ✗")
            print(f"| {code} | {case['id']} | {case['difficulty']} | "
                  f"`{_describe_input(case['input'])}` | {fs} | "
                  f"{', '.join(features['missing']) or '-'} | {sent} | {_excerpt(text)} |")

    print("\n### Sample Inputs and Outputs\n")
    print(f"Output is the first ~{EXCERPT_CHARS} characters of each summary.\n")
    print("| Case | Input | Condition | Output excerpt | Result |")
    print("| :--- | :--- | :--- | :--- | :--- |")
    for case in cases:
        for r in (r for r in records if r["id"] == case["id"]):
            print(f"| {r['id']} | `{_describe_input(r['input'])}` | {r['condition']} | "
                  f"{_excerpt(r['output'])} | {_result(r)} |")

    RESULTS_PATH.parent.mkdir(exist_ok=True)
    RESULTS_PATH.write_text(json.dumps(records, indent=2))
    print(f"\nFull summary texts written to {RESULTS_PATH.relative_to(REPO_ROOT)}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--half",
        action="store_true",
        help="Run only the first 5 cases (half the test set) for a quick check.",
    )
    args = parser.parse_args()
    run_eval(limit_cases=5 if args.half else None)
