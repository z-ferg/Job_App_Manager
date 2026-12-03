"""Smart filter: LLM-assisted search over application / job-listing titles."""

import asyncio

from fastapi import APIRouter, Depends, Query
from psycopg import AsyncConnection

from ..db import fetch_all, get_conn
from ..llm.smart_filter import smart_filter_safe

router = APIRouter(prefix="/smart-filter", tags=["smart filter"])


@router.get("/applications")
async def smart_filter_applications(
    student_id: int,
    q: str = Query(..., min_length=1, max_length=100),
    conn: AsyncConnection = Depends(get_conn),
) -> list[int]:
    """application_ids (for this student) whose role_title matches the phrase."""
    rows = await fetch_all(
        conn, "SELECT application_id, role_title FROM application WHERE student_id = %s",
        (student_id,),
    )
    hits = set(await asyncio.to_thread(smart_filter_safe, [r["role_title"] for r in rows], q))
    return [r["application_id"] for r in rows if r["role_title"] in hits]


@router.get("/job-listings")
async def smart_filter_job_listings(
    q: str = Query(..., min_length=1, max_length=100),
    conn: AsyncConnection = Depends(get_conn),
) -> list[int]:
    """listing_ids whose title matches the phrase."""
    rows = await fetch_all(conn, "SELECT listing_id, title FROM job_listing")
    hits = set(await asyncio.to_thread(smart_filter_safe, [r["title"] for r in rows], q))
    return [r["listing_id"] for r in rows if r["title"] in hits]
