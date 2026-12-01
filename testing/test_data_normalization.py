import pytest

import adapters
from conftest import case_params, load_cases, record_result
from scoring import accuracy

FEATURE = "data_normalization"
COMPANIES = load_cases(FEATURE)["companies"]


@pytest.mark.llm
@pytest.mark.parametrize("case", case_params(FEATURE))
def test_data_normalization(case):
    predicted = {v: adapters.normalize_company(COMPANIES, v) for v in case["variants"]}
    acc = accuracy(list(predicted.values()), case["expected_company_id"])
    wrong = {v: pid for v, pid in predicted.items() if pid != case["expected_company_id"]}

    record_result(FEATURE, {"id": case["id"], "difficulty": case["difficulty"],
                            "predicted": predicted, "accuracy": acc, "wrong": wrong})

    assert acc >= case["min_accuracy"], f"Accuracy {acc} < {case['min_accuracy']}; wrong: {wrong}"
