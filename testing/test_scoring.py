"""Offline checks of the scoring functions (no LLM calls)."""

from scoring import accuracy, feature_inclusion, parse_sentiment, set_metrics


def test_set_metrics_partial():
    m = set_metrics(["A", "B", "X"], ["A", "B", "C"])
    assert m["precision"] == 0.667 and m["recall"] == 0.667 and not m["exact_match"]
    assert m["missing"] == ["C"] and m["extra"] == ["X"]


def test_set_metrics_ignores_order():
    assert set_metrics(["B", "A"], ["A", "B"])["exact_match"]


def test_feature_inclusion_word_boundary_and_placeholders():
    feats = [{"name": "count", "any_of": ["3"]}, {"name": "day", "any_of": ["{day}"]}]
    assert feature_inclusion("You sent 30 apps", feats, {"day": "Thursday"})["score"] == 0.0
    assert feature_inclusion("3 apps, fair on thursday", feats, {"day": "Thursday"})["score"] == 1.0


def test_accuracy():
    assert accuracy([1, 1, 2], 1) == 0.667
    assert accuracy([], 1) == 0.0


def test_parse_sentiment_clamps():
    assert parse_sentiment("0.75") == 0.75
    assert parse_sentiment("Score: 1.5") == 1.0
