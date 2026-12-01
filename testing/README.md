# LLM Feature Tests
> `jam/testing/`

Evaluation suite for JAM's LLM features. Each test case is data in `cases/`, separate from the code that runs and scores it.

## Layout
```
testing/
├── cases/                       # Test sets: one JSON file per feature
│   ├── smart_filtering.json
│   ├── personalized_summary.json
│   └── data_normalization.json
├── adapters.py                  # Connects each test to the real feature code
├── scoring.py                   # Metrics (F1, feature inclusion, accuracy, sentiment parse)
├── test_<feature>.py            # One pytest file per feature
├── test_scoring.py              # Offline tests of the metrics (no LLM calls)
└── results/                     # Generated per-case outputs + scores (gitignored)
```

## Running
Install the backend with dev extras (from `backend/`): `pip install ".[dev]"`, and set `ARC_API_KEY` in the repo's `.env`. Then, from the repo root:
```bash
pytest testing                    # everything
pytest testing -k summary         # one feature
pytest testing -k hard            # one difficulty
pytest testing -m "not llm"       # offline only (scoring tests)
```
Tests marked `llm` are skipped automatically when `ARC_API_KEY` is missing. After a run, `testing/results/<feature>.json` holds each case's raw output and scores, ready for the report.

## Case format
Every case has an `id`, a `difficulty` (`easy` / `medium` / `hard`), its input, the expected output, and its own pass threshold.

| Feature | Input | Expected | Scored by | Threshold field |
|---|---|---|---|---|
| Smart filtering | `query` (+ shared `candidates`) | `expected` titles | Precision / recall / F1 | `min_f1` |
| Personalized summary | `input.student_name`, `input.stats` | `reference.text`, `reference.sentiment`, `required_features` | Share of features included + LLM-judged sentiment | `min_feature_score`, `sentiment_tolerance` |
| Data normalization | `variants` (+ shared `companies`) | `expected_company_id` | Share of variants mapped correctly | `min_accuracy` |

To add a test, add an entry to the right `cases/*.json` file. No code changes are needed.

`required_features` entries pass if **any** phrase in `any_of` appears (case-insensitive, whole word). `{thursday_iso}` / `{thursday_short}` are filled in with this week's Thursday.

## Baselines
`smart_filter` and `normalize_company` in `adapters.py` are stand-ins built on `semantic_search` until the real features exist. When they do, change only those functions. Note that the filtering baseline takes the top *k = number of expected titles*, so for now it measures ranking, not cutoff selection.

The summary adapter turns `stats` into the same row shapes the `/weekly-summary` router reads from the database, then calls the real `_build_prompt` and LLM. No database is needed.

LLM output varies between runs, so run the suite a few times before trusting a single pass or fail.
