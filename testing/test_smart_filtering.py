import pytest

import adapters
from conftest import case_params, load_cases, record_result
from scoring import set_metrics

FEATURE = "smart_filtering"
CANDIDATES = load_cases(FEATURE)["candidates"]


@pytest.mark.llm
@pytest.mark.parametrize("case", case_params(FEATURE))
def test_smart_filtering(case):
    predicted = adapters.smart_filter(CANDIDATES, case["query"])
    metrics = set_metrics(predicted, case["expected"])
    record_result(FEATURE, {"id": case["id"], "difficulty": case["difficulty"],
                            "query": case["query"], "predicted": predicted, **metrics})

    assert metrics["f1"] >= case["min_f1"], (
        f"F1 {metrics['f1']} < {case['min_f1']}; missing={metrics['missing']} extra={metrics['extra']}"
    )


if __name__ == "__main__":
    raise SystemExit(pytest.main([__file__, "-v"]))
