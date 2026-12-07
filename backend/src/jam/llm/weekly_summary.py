"""Weekly summary: turn a student's applications, reminders and interviews into a short report.

Conditions for the report:
  A  template_summary                 handwritten baseline (no LLM)
  B  build_summary_messages(shots=0)  gpt-oss-120b, prompt only (what /weekly-summary uses)
  C  build_summary_messages(shots=1)  + 1 worked example
  D  build_summary_messages(shots=3)  + 3 worked examples

The functions here are pure (no database), so the router and the tests share them.
"""

from datetime import date, datetime, timedelta

from .conversations import arc_llm, llm_chat

SYSTEM_PROMPT = (
    "You are a supportive career coach helping a student review their job search progress. "
    "Produce a concise weekly summary report. Structure your response with these sections:\n"
    "1. **Progress This Week** — note any status changes, completed reminders, or momentum.\n"
    "2. **Upcoming This Week** — list deadlines, interviews, and follow-ups.\n"
    "3. **Action Items** — 2-3 concrete next steps the student should take.\n"
    "4. **Encouragement** — a brief positive note validating their effort.\n"
    "Keep it brief (under 300 words). Be specific, referencing actual companies and dates."
)


def _week_boundaries() -> tuple[date, date]:
    """Return (monday, sunday) for the current calendar week."""
    today = date.today()
    monday = today - timedelta(days=today.weekday())
    sunday = monday + timedelta(days=6)
    return monday, sunday


def _fmt(value, with_time: bool = False) -> str:
    if isinstance(value, datetime):
        return value.strftime("%Y-%m-%d %H:%M" if with_time else "%Y-%m-%d")
    return str(value)


def build_user_content(applications: list[dict], reminders: list[dict],
                       interviews: list[dict], completed: list[dict],
                       student_name: str | None) -> str:
    """The student's data, formatted as the user message."""
    apps_text = ""
    for a in applications:
        apps_text += f"- {a['company_name']} · {a['role_title']} [{a['status']}] applied {a['date_applied']}"
        if a.get("notes"):
            apps_text += f" — {a['notes']}"
        apps_text += "\n"
    apps_text = apps_text or "  (no applications yet)"

    reminders_text = ""
    for r in reminders:
        reminders_text += f"- {r['reminder_type']}: {r['target_label']} (due {_fmt(r['reminder_date'])})"
        if r.get("completed"):
            reminders_text += " [completed]"
        reminders_text += "\n"
    reminders_text = reminders_text or "  (no reminders)"

    interviews_text = ""
    for i in interviews:
        interviews_text += (
            f"- {i['company_name']} · {i['role_title']}: "
            f"{i['interview_modality']} {i['interview_type']} at {_fmt(i['interview_date'], True)}"
        )
        if i.get("notes"):
            interviews_text += f" — {i['notes']}"
        interviews_text += "\n"
    interviews_text = interviews_text or "  (no interviews scheduled)"

    completed_text = "".join(f"- {c['reminder_type']}: {c['target_label']}\n" for c in completed) or "  (none)"

    name_line = f"Student: {student_name}" if student_name else "Student: (name not available)"
    monday, sunday = _week_boundaries()
    return (
        f"{name_line}\n\n"
        f"Current week: {monday} to {sunday}\n\n"
        f"## Applications\n{apps_text}"
        f"## Upcoming Reminders\n{reminders_text}"
        f"## Interviews\n{interviews_text}"
        f"## Completed Last Week\n{completed_text}"
        f"\n\nGenerate the weekly summary report."
    )


# Disjoint from testing/cases/personalized_summary.json (different names, companies and
# counts) to avoid test-set leakage. Each pair is (user message, ideal reply).
FEW_SHOT_EXAMPLES = [
    (
        "Student: Jordan\n\nCurrent week: 2025-03-03 to 2025-03-09\n\n"
        "## Applications\n"
        "- Boeing · Systems Engineering Intern [Applied] applied 2025-03-04\n"
        "- Capital One · Data Analyst Intern [Applied] applied 2025-03-05\n"
        "## Upcoming Reminders\n  (no reminders)"
        "## Interviews\n  (no interviews scheduled)"
        "## Completed Last Week\n  (none)"
        "\n\nGenerate the weekly summary report.",
        "**Progress This Week**\n"
        "Nice work, Jordan! You submitted 2 applications this week: Boeing (Systems Engineering "
        "Intern) and Capital One (Data Analyst Intern).\n\n"
        "**Upcoming This Week**\n"
        "Nothing is scheduled yet, which leaves room to build momentum.\n\n"
        "**Action Items**\n"
        "1. Set a follow-up reminder for Boeing and Capital One about a week out.\n"
        "2. Pick 2 more roles to apply to before Sunday.\n\n"
        "**Encouragement**\n"
        "Two applications in one week is a solid start, Jordan. Keep that pace going!",
    ),
    (
        "Student: Sam\n\nCurrent week: 2025-03-10 to 2025-03-16\n\n"
        "## Applications\n"
        "- Deloitte · Technology Consulting Intern [Interviewing] applied 2025-02-20\n"
        "- IBM · Cloud Engineer Intern [Not Applied] applied None\n"
        "## Upcoming Reminders\n"
        "- Deadline: IBM · Cloud Engineer Intern (due 2025-03-13)\n"
        "## Interviews\n"
        "- Deloitte · Technology Consulting Intern: Video Behavioral at 2025-03-12 15:00\n"
        "## Completed Last Week\n"
        "- Follow-up: Deloitte · Technology Consulting Intern\n"
        "\n\nGenerate the weekly summary report.",
        "**Progress This Week**\n"
        "Great job, Sam! Your follow-up with Deloitte paid off: you landed an interview for the "
        "Technology Consulting Intern role.\n\n"
        "**Upcoming This Week**\n"
        "- Wednesday, Mar 12 at 3:00 PM: video behavioral interview with Deloitte.\n"
        "- Thursday, Mar 13: application deadline for IBM's Cloud Engineer Intern role.\n\n"
        "**Action Items**\n"
        "1. Prepare 3-4 STAR stories for the Deloitte behavioral interview.\n"
        "2. Finish and submit the IBM application before Thursday.\n\n"
        "**Encouragement**\n"
        "An interview is a big milestone, Sam. Your persistence is clearly working!",
    ),
    (
        "Student: Taylor\n\nCurrent week: 2025-03-17 to 2025-03-23\n\n"
        "## Applications\n  (no applications yet)"
        "## Upcoming Reminders\n"
        "- Event Application: Spring Engineering Expo (due 2025-03-20)\n"
        "## Interviews\n  (no interviews scheduled)"
        "## Completed Last Week\n  (none)"
        "\n\nGenerate the weekly summary report.",
        "**Progress This Week**\n"
        "Welcome, Taylor! You haven't logged any applications yet, and that's okay: every job "
        "search starts somewhere.\n\n"
        "**Upcoming This Week**\n"
        "- Thursday, Mar 20: Spring Engineering Expo.\n\n"
        "**Action Items**\n"
        "1. Get started by choosing 3 companies attending the Expo and researching them.\n"
        "2. Update your resume so it's ready to hand out on Thursday.\n"
        "3. Submit your first application by the end of the week.\n\n"
        "**Encouragement**\n"
        "The Expo is a great first step, Taylor. You've got this!",
    ),
]


def build_summary_messages(applications: list[dict], reminders: list[dict],
                           interviews: list[dict], completed: list[dict],
                           student_name: str | None, num_shots: int = 0) -> list[dict]:
    """Conditions B/C/D: system prompt, num_shots worked examples, then the student's data."""
    messages = [{"role": "system", "content": SYSTEM_PROMPT}]
    for user, reply in FEW_SHOT_EXAMPLES[:num_shots]:
        messages.append({"role": "user", "content": user})
        messages.append({"role": "assistant", "content": reply})
    messages.append({"role": "user", "content": build_user_content(
        applications, reminders, interviews, completed, student_name)})
    return messages


def _build_prompt(applications, reminders, interviews, completed, student_name) -> list[dict]:
    """Zero-shot messages, as used by the /weekly-summary router."""
    return build_summary_messages(applications, reminders, interviews, completed, student_name, 0)


def _day(value) -> str:
    d = value.date() if isinstance(value, datetime) else value
    return f"{d:%A, %b} {d.day}" if isinstance(d, date) else str(d)


def _plural(n: int, word: str) -> str:
    return f"{n} {word}{'' if n == 1 else 's'}"


def template_summary(applications: list[dict], reminders: list[dict],
                     interviews: list[dict], completed: list[dict],
                     student_name: str | None) -> str:
    """Condition A: fill a fixed four-section template from the rows. No LLM."""
    name = student_name or "there"
    applied = [a for a in applications if a["status"] != "Not Applied"]
    awaiting = [a for a in applications if a["status"] == "Not Applied"]

    progress = []
    if applied:
        progress.append(f"You have submitted {_plural(len(applied), 'application')}.")
    if completed:
        progress.append(f"You completed {_plural(len(completed), 'reminder')} last week.")
    if awaiting:
        progress.append(f"You have {_plural(len(awaiting), 'application')} awaiting submission.")
    if not progress:
        progress.append("You haven't logged any applications yet.")

    upcoming = [f"- {r['reminder_type']}: {r['target_label']} ({_day(r['reminder_date'])})" for r in reminders]
    upcoming += [
        f"- {i['interview_modality']} {i['interview_type']} interview with {i['company_name']} "
        f"({i['role_title']}) on {_day(i['interview_date'])}"
        for i in interviews
    ]
    if reminders:
        upcoming.insert(0, f"You have {_plural(len(reminders), 'upcoming reminder')}:")
    upcoming = upcoming or ["Nothing is scheduled this week."]

    actions = []
    if interviews:
        companies = ", ".join(dict.fromkeys(i["company_name"] for i in interviews))
        actions.append(f"Prepare for your {_plural(len(interviews), 'interview')} with {companies}.")
    if awaiting:
        actions.append(f"Aim to submit {min(3, len(awaiting))} of your {len(awaiting)} pending applications.")
    if reminders:
        actions.append("Prioritize the reminders due earliest in the week.")
    if not applications and not reminders and not interviews:
        actions.append("Get started by adding a company you're interested in and submitting your first application.")
    if len(actions) < 2:
        actions.append("Set a follow-up reminder for each application you submit.")

    return "\n".join([
        "**Progress This Week**",
        f"Hi {name}! " + " ".join(progress),
        "",
        "**Upcoming This Week**",
        *upcoming,
        "",
        "**Action Items**",
        *(f"{n}. {a}" for n, a in enumerate(actions, 1)),
        "",
        "**Encouragement**",
        f"Keep it up, {name}. Steady effort adds up!",
    ])


def generate_summary(applications: list[dict], reminders: list[dict],
                     interviews: list[dict], completed: list[dict],
                     student_name: str | None, condition: str = "B", client=None) -> str:
    """Unified entry point (same shape as normalize_company / smart_filter)."""
    cond = condition.upper()
    if cond == "A":
        return template_summary(applications, reminders, interviews, completed, student_name)
    shots = {"B": 0, "C": 1, "D": 3}
    if cond not in shots:
        raise ValueError(f"Unknown condition {condition!r}; expected A, B, C, or D")
    messages = build_summary_messages(applications, reminders, interviews, completed,
                                      student_name, shots[cond])
    return llm_chat(client or arc_llm(), messages).choices[0].message.content
