"""Smart filtering: map a fuzzy search phrase ("SWE", "CS", "logistics") onto the
job titles that exist in the database.

Conditions for the report:
  A  keyword_filter           handwritten baseline (substring match)
  B  llm_filter(num_shots=0)  gpt-oss-120b, prompt only
  C  llm_filter(num_shots=1)  + 1 worked example
  D  llm_filter(num_shots=3)  + 3 worked examples
  E  embedding_filter         Qwen3-Embedding-4B + cosine (extra row)
"""

import json
import math
import re

from .conversations import arc_llm

SYSTEM_PROMPT = (
    "You help students search a job tracker. You are given a search phrase and a list of "
    "job titles. Return every title from the list that a student typing that phrase would "
    "plausibly want to see: abbreviations (SWE = software engineer), related fields and "
    "synonyms all count. Only return titles copied exactly from the list. If nothing is "
    "relevant, return []. Respond with ONLY a JSON array of strings."
)

# Disjoint from testing/cases/smart_filtering.json to avoid test-set leakage.
FEW_SHOT_EXAMPLES = [
    ("Programmer", ["Software Developer", "Software Engineer", "Registered Nurse", "Data Analyst"],
     ["Software Developer", "Software Engineer"]),
    ("Accounting", ["Financial Analyst", "Sales Associate", "Mechanical Engineer"],
     ["Financial Analyst"]),
    ("Cybersecurity", ["IT Specialist", "Marketing Coordinator", "Supply Chain Manager"],
     ["IT Specialist"]),
]


def keyword_filter(titles: list[str], query: str) -> list[str]:
    """Condition A: case-insensitive substring match."""
    q = query.strip().lower()
    return [t for t in titles if q and q in t.lower()]


def build_filter_messages(titles: list[str], query: str, num_shots: int = 0) -> list[dict]:
    messages = [{"role": "system", "content": SYSTEM_PROMPT}]
    for q, cands, answer in FEW_SHOT_EXAMPLES[:num_shots]:
        messages.append({"role": "user", "content": f"Titles: {json.dumps(cands)}\nSearch: {q}"})
        messages.append({"role": "assistant", "content": json.dumps(answer)})
    messages.append({"role": "user", "content": f"Titles: {json.dumps(titles)}\nSearch: {query}"})
    return messages


def parse_titles(raw: str, titles: list[str]) -> list[str]:
    """Extract the JSON array from the reply, keeping only titles that really exist."""
    cleaned = re.sub(r"^```(?:json)?|```$", "", (raw or "").strip(), flags=re.MULTILINE).strip()
    match = re.search(r"\[.*\]", cleaned, flags=re.DOTALL)
    if not match:
        return []
    try:
        items = json.loads(match.group())
    except json.JSONDecodeError:
        return []
    canon = {t.lower(): t for t in titles}
    out: list[str] = []
    for item in items if isinstance(items, list) else []:
        title = canon.get(str(item).strip().lower())
        if title and title not in out:
            out.append(title)
    return out


def llm_filter(titles: list[str], query: str, num_shots: int = 3, client=None) -> list[str]:
    """Conditions B/C/D."""
    if not titles or not query.strip():
        return []
    llm = client or arc_llm()
    response = llm.chat.completions.create(
        model="gpt-oss-120b",
        messages=build_filter_messages(titles, query, num_shots),
        temperature=0,
    )
    return parse_titles(response.choices[0].message.content or "", titles)


_title_vectors: dict[str, list[float]] = {}  # embed each title once per process


def _cosine(a, b) -> float:
    dot = sum(x * y for x, y in zip(a, b))
    return dot / ((math.sqrt(sum(x * x for x in a)) * math.sqrt(sum(y * y for y in b))) or 1.0)


def embedding_filter(titles: list[str], query: str, top_k: int = 6,
                     min_score: float = 0.45, client=None) -> list[str]:
    """Extra condition E. min_score is a guess: tune it with the testing suite."""
    if not titles or not query.strip():
        return []
    llm = client or arc_llm()
    missing = [t for t in titles if t not in _title_vectors]
    task = "Given a job search query, retrieve job titles relevant to it"
    texts = [f"Instruct: {task}\nQuery: {query}"] + missing
    vecs = [d.embedding for d in llm.embeddings.create(model="Qwen3-Embedding-4B", input=texts).data]
    for t, v in zip(missing, vecs[1:]):
        _title_vectors[t] = v
    scored = sorted(((_cosine(vecs[0], _title_vectors[t]), t) for t in titles), reverse=True)
    return [t for s, t in scored[:top_k] if s >= min_score]


def smart_filter(titles: list[str], query: str, condition: str = "D", client=None) -> list[str]:
    """Unified entry point (same shape as normalize_company). No fallback: used by the tests."""
    cond = condition.upper()
    if cond == "A":
        return keyword_filter(titles, query)
    if cond == "E":
        return embedding_filter(titles, query, client=client)
    shots = {"B": 0, "C": 1, "D": 3}
    if cond not in shots:
        raise ValueError(f"Unknown condition {condition!r}; expected A-E")
    return llm_filter(titles, query, num_shots=shots[cond], client=client)


def smart_filter_safe(titles: list[str], query: str) -> list[str]:
    """What the API uses: never raises. Falls back to substring search if the LLM errors
    or finds nothing."""
    titles = sorted(set(titles))
    try:
        hits = smart_filter(titles, query, "D")
    except Exception:
        hits = []
    return hits or keyword_filter(titles, query)
