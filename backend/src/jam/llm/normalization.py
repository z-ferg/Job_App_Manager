"""Company name normalization: handwritten baseline (A) and LLM prompting (B/C/D)."""

from difflib import SequenceMatcher
import json
import re

from .conversations import arc_llm

# Disjoint from testing/cases/data_normalization.json to avoid test-set leakage.
FEW_SHOT_EXAMPLES = [
    (
        "Input: 'Starbuks'",
        '{"company_id": 101, "company_name": "Starbucks"}',
    ),
    (
        "Input: 'Walt Disney Co.'",
        '{"company_id": 102, "company_name": "Disney"}',
    ),
    (
        "Input: 'Chevrolet'",
        '{"company_id": 103, "company_name": "General Motors"}',
    ),
]

SYSTEM_PROMPT = (
    "You are a database entity-matching engine for a student job application tracker. "
    "The target PostgreSQL table is: company(company_id INT PRIMARY KEY, company_name VARCHAR(255)). "
    "Given a user-entered company string and the existing rows in the company table, determine "
    "whether the input refers to one of the existing companies—accounting for typos, capitalization, "
    "legal suffixes, abbreviations, stock tickers, former names, or well-known subsidiaries/brands. "
    'Respond with ONLY a valid JSON object: {"company_id": <int or null>, "company_name": <string or null>}. '
    "Return null for both fields if no existing company in the list matches."
)


def _clean_text(text: str) -> str:
    """Lowercase, drop common legal suffixes, and strip punctuation/spaces."""
    s = text.lower().strip()
    s = re.sub(r"\b(inc|llc|corp|corporation|ltd|co|company|platforms)\b\.?", "", s)
    return re.sub(r"[^a-z0-9]", "", s)


def normalize_baseline(
    companies: list[dict], variant: str, threshold: float = 0.80
) -> int | None:
    """Condition A: handwritten string cleaning + fuzzy SequenceMatcher baseline."""
    target = _clean_text(variant)
    if not target:
        return None

    best_id: int | None = None
    best_score = 0.0

    for c in companies:
        cand = _clean_text(c["company_name"])
        if target == cand:
            return c["company_id"]
        score = SequenceMatcher(None, target, cand).ratio()
        if score > best_score:
            best_score = score
            best_id = c["company_id"]

    return best_id if best_score >= threshold else None


def build_normalization_messages(
    companies: list[dict], variant: str, num_shots: int = 0
) -> list[dict]:
    """Build system + user messages for Conditions B (0), C (1), and D (3)."""
    rows = "\n".join(f"- {c['company_id']}: {c['company_name']}" for c in companies)

    examples_block = ""
    if num_shots > 0:
        shots = "\n".join(
            f"{inp} -> {out}" for inp, out in FEW_SHOT_EXAMPLES[:num_shots]
        )
        examples_block = (
            "\nIllustrative examples (using external sample IDs):\n"
            f"{shots}\n"
        )

    user_prompt = (
        f"Existing rows in table `company`:\n{rows}\n"
        f"{examples_block}\n"
        f"Input: '{variant}'\n"
        "JSON output:"
    )
    return [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": user_prompt},
    ]


def _parse_company_id(raw: str, valid_ids: set[int]) -> int | None:
    """Extract and validate company_id from the LLM reply."""
    cleaned = re.sub(r"^```(?:json)?|```$", "", raw.strip(), flags=re.MULTILINE).strip()
    match = re.search(r"\{.*\}", cleaned, flags=re.DOTALL)
    if not match:
        return None

    try:
        payload = json.loads(match.group())
    except json.JSONDecodeError:
        return None

    cid = payload.get("company_id")
    if cid is None:
        return None

    try:
        cid_int = int(cid)
    except (TypeError, ValueError):
        return None

    return cid_int if cid_int in valid_ids else None


def normalize_llm(
    companies: list[dict],
    variant: str,
    num_shots: int = 3,
    client=None,
) -> int | None:
    """Call VT ARC gpt-oss-120b to match a variant to an existing company_id."""
    if not companies or not variant or not variant.strip():
        return None

    llm_client = client or arc_llm()
    messages = build_normalization_messages(companies, variant, num_shots=num_shots)
    response = llm_client.chat.completions.create(
        model="gpt-oss-120b",
        messages=messages,
        temperature=0,
    )
    raw = response.choices[0].message.content or ""
    valid_ids = {c["company_id"] for c in companies}
    return _parse_company_id(raw, valid_ids)


def normalize_company(
    companies: list[dict],
    variant: str,
    condition: str = "D",
    client=None,
) -> int | None:
    """Unified entry point for all four experimental conditions (A, B, C, D)."""
    cond = condition.upper()
    if cond == "A":
        return normalize_baseline(companies, variant)
    shots_map = {"B": 0, "C": 1, "D": 3}
    if cond not in shots_map:
        raise ValueError(f"Unknown condition {condition!r}; expected A, B, C, or D")
    return normalize_llm(companies, variant, num_shots=shots_map[cond], client=client)