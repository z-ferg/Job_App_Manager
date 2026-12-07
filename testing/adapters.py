"""The one place where tests connect to the real feature code.

Each function takes a test case's input and returns the feature's output. When a feature's
real implementation lands (or changes signature), update only the matching function here;
the case files and scoring stay the same.
"""

import os
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

from dotenv import load_dotenv

# Make backend/src importable and load the repo's .env even when this module is used
# outside pytest (conftest.py does the same, but only when pytest loads it).
_REPO_ROOT = Path(__file__).resolve().parent.parent
if str(_REPO_ROOT / "backend" / "src") not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT / "backend" / "src"))
load_dotenv(_REPO_ROOT / ".env")

from jam.llm.conversations import chat_func  # noqa: E402
from jam.llm.normalization import normalize_company as _normalize_company  # noqa: E402
from jam.llm.smart_filter import smart_filter as _smart_filter  # noqa: E402
from jam.llm.weekly_summary import _week_boundaries, generate_summary  # noqa: E402

# ---------------------------------------------------------------------- #
#  Smart filtering                                                       #
# ---------------------------------------------------------------------- #

def smart_filter(candidates: list[str], query: str) -> list[str]:
    """Runs the selected experimental condition (A-E; default D) via SMART_CONDITION."""
    return _smart_filter(candidates, query, condition=os.getenv("SMART_CONDITION", "D"))


# ---------------------------------------------------------------------- #
#  Personalized summary                                                  #
# ---------------------------------------------------------------------- #

COMPANIES = [
    ("Google", "Software Engineer"), ("Amazon", "Software Development Engineer Intern"),
    ("Microsoft", "Software Engineer Intern"), ("NVIDIA", "Deep Learning Software Intern"),
    ("Apple", "Hardware Engineering Intern"), ("Intel", "Data Analyst"),
    ("Wells Fargo", "Data Engineer"), ("Verizon", "IT Specialist"),
]


def this_thursday() -> date:
    return _week_boundaries()[0] + timedelta(days=3)


def summary_context() -> dict:
    """Values for {placeholders} in personalized_summary.json phrases."""
    thu = this_thursday()
    return {"thursday_iso": thu.isoformat(), "thursday_short": f"{thu:%b} {thu.day}"}


def _rows_from_stats(stats: dict) -> tuple[list, list, list, list]:
    """Turn summary stats into the row shapes the weekly_summary router fetches from the DB."""
    monday = _week_boundaries()[0]
    companies = iter(COMPANIES * 4)
    applications, reminders, completed = [], [], []

    for _ in range(stats.get("already_applied", 0)):
        company, role = next(companies)
        applications.append({"company_name": company, "role_title": role, "status": "Applied",
                             "date_applied": monday + timedelta(days=1), "notes": None})
    for _ in range(stats.get("awaiting_application", 0)):
        company, role = next(companies)
        applications.append({"company_name": company, "role_title": role, "status": "Not Applied",
                             "date_applied": None, "notes": None})

    for _ in range(stats.get("reminders_completed", 0)):
        company, role = next(companies)
        completed.append({"reminder_type": "Follow-up", "target_label": f"{company} · {role}"})
    for i in range(stats.get("reminders_upcoming", 0)):
        company, role = next(companies)
        due = datetime.combine(monday + timedelta(days=i % 5), datetime.min.time()).replace(hour=9)
        reminders.append({"reminder_type": "Deadline", "target_label": f"{company} · {role}",
                          "reminder_date": due, "completed": False})
    for _ in range(stats.get("upcoming_fair", 0)):
        due = datetime.combine(this_thursday(), datetime.min.time()).replace(hour=10)
        reminders.append({"reminder_type": "Event Application", "target_label": "Fall Career Fair",
                          "reminder_date": due, "completed": False})

    # Interviews are for the first applications (COMPANIES order: Google, Amazon, Microsoft, ...)
    interviews = []
    for i in range(stats.get("interviews_upcoming", 0)):
        company, role = COMPANIES[i % len(COMPANIES)]
        when = datetime.combine(monday + timedelta(days=2 + i % 3), datetime.min.time()).replace(hour=14)
        interviews.append({"company_name": company, "role_title": role, "interview_modality": "Video",
                           "interview_type": "Technical", "interview_date": when, "notes": None})

    reminders.sort(key=lambda r: r["reminder_date"])
    return applications, reminders, interviews, completed


def personalized_summary(student_name: str, stats: dict, condition: str | None = None) -> str:
    """Runs a weekly summary condition (A-D; default B, what the router uses, or
    SUMMARY_CONDITION) on synthetic rows (no database needed)."""
    applications, reminders, interviews, completed = _rows_from_stats(stats)
    return generate_summary(applications, reminders, interviews, completed, student_name,
                            condition=condition or os.getenv("SUMMARY_CONDITION", "B"))


def judge_sentiment(text: str) -> str:
    """LLM-as-judge: raw reply should contain a single number from -1 to 1."""
    return chat_func(
        "Rate the overall sentiment of the following message on a scale from -1 (very negative) "
        "to 1 (very positive), where 0 is neutral. Reply with only the number.\n\n"
        f"Message:\n{text}"
    )


# ---------------------------------------------------------------------- #
#  Data normalization                                                    #
# ---------------------------------------------------------------------- #

def normalize_company(companies: list[dict], variant: str) -> int | None:
    """Runs the selected experimental condition (A, B, C, or D; default D)."""
    condition = os.getenv("NORM_CONDITION", "D")
    return _normalize_company(companies, variant, condition=condition)