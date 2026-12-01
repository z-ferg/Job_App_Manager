"""Weekly summary: generate an LLM-powered report of the student's progress."""

import asyncio
import openai
from datetime import date, datetime, timedelta

from fastapi import APIRouter, Depends, Query, HTTPException
from psycopg import AsyncConnection

from ..db import fetch_all, get_conn
from ..llm.conversations import llm_chat, arc_llm

router = APIRouter(prefix="/weekly-summary", tags=["weekly summary"])


def _week_boundaries() -> tuple[date, date]:
    """Return (monday, sunday) for the current calendar week."""
    today = date.today()
    monday = today - timedelta(days=today.weekday())
    sunday = monday + timedelta(days=6)
    return monday, sunday


def _build_prompt(applications: list[dict], reminders: list[dict],
                  interviews: list[dict], completed: list[dict],
                  student_name: str | None) -> list[dict]:
    """Construct the messages list for the LLM."""

    # Format applications for the prompt
    apps_text = ""
    if applications:
        for a in applications:
            apps_text += (
                f"- {a['company_name']} · {a['role_title']} "
                f"[{a['status']}] applied {a['date_applied']}"
            )
            if a.get('notes'):
                apps_text += f" — {a['notes']}"
            apps_text += "\n"
    else:
        apps_text = "  (no applications yet)"

    # Format reminders for the prompt
    reminders_text = ""
    if reminders:
        for r in reminders:
            due = r['reminder_date'].strftime('%Y-%m-%d') if isinstance(r['reminder_date'], datetime) else str(r['reminder_date'])
            reminders_text += (
                f"- {r['reminder_type']}: {r['target_label']} "
                f"(due {due})"
            )
            if r.get('completed'):
                reminders_text += " [completed]"
            reminders_text += "\n"
    else:
        reminders_text = "  (no reminders)"

    # Format interviews for the prompt
    interviews_text = ""
    if interviews:
        for i in interviews:
            i_date = i['interview_date'].strftime('%Y-%m-%d %H:%M') if isinstance(i['interview_date'], datetime) else str(i['interview_date'])
            interviews_text += (
                f"- {i['company_name']} · {i['role_title']}: "
                f"{i['interview_modality']} {i['interview_type']} "
                f"at {i_date}"
            )
            if i.get('notes'):
                interviews_text += f" — {i['notes']}"
            interviews_text += "\n"
    else:
        interviews_text = "  (no interviews scheduled)"

    # Completed items from last week for context
    completed_text = ""
    if completed:
        for c in completed:
            completed_text += f"- {c['reminder_type']}: {c['target_label']}\n"
    else:
        completed_text = "  (none)"

    name_line = f"Student: {student_name}" if student_name else "Student: (name not available)"

    system_content = (
        "You are a supportive career coach helping a student review their job search progress. "
        "Produce a concise weekly summary report. Structure your response with these sections:\n"
        "1. **Progress This Week** — note any status changes, completed reminders, or momentum.\n"
        "2. **Upcoming This Week** — list deadlines, interviews, and follow-ups.\n"
        "3. **Action Items** — 2-3 concrete next steps the student should take.\n"
        "4. **Encouragement** — a brief positive note validating their effort.\n"
        "Keep it brief (under 300 words). Be specific, referencing actual companies and dates."
    )

    user_content = (
        f"{name_line}\n\n"
        f"Current week: {_week_boundaries()[0]} to {_week_boundaries()[1]}\n\n"
        f"## Applications\n{apps_text}"
        f"## Upcoming Reminders\n{reminders_text}"
        f"## Interviews\n{interviews_text}"
        f"## Completed Last Week\n{completed_text}"
        f"\n\nGenerate the weekly summary report."
    )

    return [
        {"role": "system", "content": system_content},
        {"role": "user", "content": user_content},
    ]


@router.get("", response_model=str)
async def weekly_summary(
    student_id: int = Query(..., description="Student ID to generate the summary for"),
    conn: AsyncConnection = Depends(get_conn),
):
    """Generate an LM-powered weekly summary of the student's job search progress."""
    monday, sunday = _week_boundaries()
    monday_dt = datetime.combine(monday, datetime.min.time())
    sunday_dt = datetime.combine(sunday, datetime.max.time())

    # Fetch applications for this student
    applications = await fetch_all(
        conn,
        """
        SELECT application_id, company_name, role_title, status::text AS status,
               date_applied, notes
        FROM application
        WHERE student_id = %s
        ORDER BY date_applied DESC
        """,
        (student_id,),
    )

    # Fetch upcoming reminders for this student's applications/interviews/registrations
    reminders = await fetch_all(
        conn,
        """
        SELECT r.reminder_id, r.reminder_type, r.reminder_date, r.completed,
               COALESCE(a.company_name || ' · ' || a.role_title,
                        ia.company_name || ' · ' || ia.role_title,
                        e.event_name) AS target_label
        FROM reminder r
        LEFT JOIN application a ON a.application_id = r.application_id
        LEFT JOIN interview i ON i.interview_id = r.interview_id
        LEFT JOIN application ia ON ia.application_id = i.application_id
        LEFT JOIN event_registration er ON er.registration_id = r.registration_id
        LEFT JOIN career_fair_event e ON e.event_id = er.event_id
        WHERE COALESCE(a.student_id, ia.student_id, er.student_id) = %s
          AND r.reminder_date >= %s
          AND r.reminder_date <= %s
          AND r.completed = false
        ORDER BY r.reminder_date
        """,
        (student_id, monday_dt, sunday_dt),
    )

    # Fetch interviews this week
    interviews = await fetch_all(
        conn,
        """
        SELECT i.interview_id, i.interview_modality, i.interview_type,
               i.interview_date, i.notes,
               a.company_name, a.role_title
        FROM interview i
        JOIN application a ON a.application_id = i.application_id
        WHERE a.student_id = %s
          AND i.interview_date >= %s
          AND i.interview_date <= %s
        ORDER BY i.interview_date
        """,
        (student_id, monday_dt, sunday_dt),
    )

    # Fetch completed reminders from last week (for context)
    last_monday = monday - timedelta(days=7)
    last_sunday = sunday - timedelta(days=7)
    last_monday_dt = datetime.combine(last_monday, datetime.min.time())
    last_sunday_dt = datetime.combine(last_sunday, datetime.max.time())

    completed = await fetch_all(
        conn,
        """
        SELECT r.reminder_type,
               COALESCE(a.company_name || ' · ' || a.role_title,
                        ia.company_name || ' · ' || ia.role_title,
                        e.event_name) AS target_label
        FROM reminder r
        LEFT JOIN application a ON a.application_id = r.application_id
        LEFT JOIN interview i ON i.interview_id = r.interview_id
        LEFT JOIN application ia ON ia.application_id = i.application_id
        LEFT JOIN event_registration er ON er.registration_id = r.registration_id
        LEFT JOIN career_fair_event e ON e.event_id = er.event_id
        WHERE COALESCE(a.student_id, ia.student_id, er.student_id) = %s
          AND r.reminder_date >= %s
          AND r.reminder_date <= %s
          AND r.completed = true
        ORDER BY r.reminder_date
        """,
        (student_id, last_monday_dt, last_sunday_dt),
    )

    # Fetch student name
    student = await fetch_all(
        conn,
        "SELECT name FROM student WHERE student_id = %s",
        (student_id,),
    )
    student_name = student[0]['name'] if student else None

    # Build prompt and call LLM
    messages = _build_prompt(applications, reminders, interviews, completed, student_name)
    client = arc_llm()

    try:
        response = await asyncio.to_thread(llm_chat, client, messages)
    except openai.APIStatusError as e:
        raise HTTPException(status_code=502, detail="LLM server did not respond. Are you connected to the Virginia Tech VPN?")

    return response.choices[0].message.content
