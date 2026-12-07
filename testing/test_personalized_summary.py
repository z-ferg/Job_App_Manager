import pytest

import adapters
from conftest import case_params, record_result
from scoring import feature_inclusion, parse_sentiment

FEATURE = "personalized_summary"


@pytest.mark.llm
@pytest.mark.parametrize("case", case_params(FEATURE))
def test_personalized_summary(case):
    inp = case["input"]
    text = adapters.personalized_summary(inp["student_name"], inp["stats"])

    features = feature_inclusion(text, case["required_features"], adapters.summary_context())
    sentiment = parse_sentiment(adapters.judge_sentiment(text))
    target, tol = case["reference"]["sentiment"], case["sentiment_tolerance"]

    record_result(FEATURE, {"id": case["id"], "difficulty": case["difficulty"], "output": text,
                            "sentiment": sentiment, "target_sentiment": target,
                            "feature_score": features["score"], "missing_features": features["missing"]})

    assert features["score"] >= case["min_feature_score"], f"Missing features: {features['missing']}"
    assert abs(sentiment - target) <= tol, f"Sentiment {sentiment} not within {tol} of {target}"


if __name__ == "__main__":
    raise SystemExit(pytest.main([__file__, "-v"]))
