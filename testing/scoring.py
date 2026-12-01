"""Scoring functions used by the tests. Pure functions so they can be unit tested."""

import re


def set_metrics(predicted: list[str], expected: list[str]) -> dict:
    """Precision / recall / F1 / exact match between two lists, order ignored."""
    pred, exp = set(predicted), set(expected)
    tp = len(pred & exp)
    precision = tp / len(pred) if pred else 0.0
    recall = tp / len(exp) if exp else 0.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    return {
        "precision": round(precision, 3),
        "recall": round(recall, 3),
        "f1": round(f1, 3),
        "exact_match": pred == exp,
        "missing": sorted(exp - pred),
        "extra": sorted(pred - exp),
    }


def feature_inclusion(text: str, features: list[dict], context: dict | None = None) -> dict:
    """Share of required features found in `text`. A feature is found if any of its phrases appears.

    Phrases are matched case-insensitively on word boundaries, so "3" does not match "30".
    Placeholders like {thursday_iso} are filled from `context`.
    """
    context = context or {}
    found, missing = [], []
    for feat in features:
        phrases = [p.format(**context) for p in feat["any_of"]]
        hit = any(re.search(rf"(?<!\w){re.escape(p)}(?!\w)", text, re.IGNORECASE) for p in phrases)
        (found if hit else missing).append(feat["name"])
    score = len(found) / len(features) if features else 1.0
    return {"score": round(score, 3), "found": found, "missing": missing}


def accuracy(predicted_ids: list, expected_id) -> float:
    """Share of predictions equal to the expected ID."""
    if not predicted_ids:
        return 0.0
    return round(sum(p == expected_id for p in predicted_ids) / len(predicted_ids), 3)


def parse_sentiment(raw: str) -> float:
    """Pull the first number in [-1, 1] out of an LLM judge reply."""
    match = re.search(r"-?\d+(?:\.\d+)?", raw)
    if not match:
        raise ValueError(f"No sentiment score in judge reply: {raw!r}")
    return max(-1.0, min(1.0, float(match.group())))
