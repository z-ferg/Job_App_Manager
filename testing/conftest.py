"""Shared pytest setup: import path, .env loading, case loading, results reports."""

import json
import os
import sys
from pathlib import Path

import pytest
from dotenv import load_dotenv

TESTING_DIR = Path(__file__).parent
REPO_ROOT = TESTING_DIR.parent
CASES_DIR = TESTING_DIR / "cases"
RESULTS_DIR = TESTING_DIR / "results"

sys.path.insert(0, str(REPO_ROOT / "backend" / "src"))
load_dotenv(REPO_ROOT / ".env")


def load_cases(feature: str) -> dict:
    """Load testing/cases/<feature>.json."""
    with open(CASES_DIR / f"{feature}.json", encoding="utf-8") as f:
        return json.load(f)


def case_params(feature: str):
    """pytest.param per case, with the case id as the test id."""
    data = load_cases(feature)
    return [pytest.param(case, id=f"{case['id']}-{case['difficulty']}") for case in data["cases"]]


_results: dict[str, list[dict]] = {}


def record_result(feature: str, result: dict) -> None:
    """Collect one case's output and scores; written to testing/results/ at session end."""
    _results.setdefault(feature, []).append(result)


def pytest_sessionfinish(session, exitstatus):
    if not _results:
        return
    RESULTS_DIR.mkdir(exist_ok=True)
    for feature, results in _results.items():
        path = RESULTS_DIR / f"{feature}.json"
        with open(path, "w", encoding="utf-8") as f:
            json.dump(results, f, indent=2, default=str)


def pytest_collection_modifyitems(config, items):
    if os.getenv("ARC_API_KEY") and os.getenv("ARC_API_KEY") != "...":
        return
    skip = pytest.mark.skip(reason="ARC_API_KEY not set in .env")
    for item in items:
        if "llm" in item.keywords:
            item.add_marker(skip)
