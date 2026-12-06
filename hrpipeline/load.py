"""Load the cleaned tables into PostgreSQL (or Supabase) in one transaction.

A full refresh: existing hiring data is replaced, so running it twice gives the same result.
If anything fails, the transaction rolls back and the database is left exactly as it was.
Sign-in links (team_members.auth_user_id) are kept across refreshes, matched by email.
"""

from __future__ import annotations

from pathlib import Path

import psycopg
from psycopg.types.json import Jsonb

from hrpipeline.transform import Result

SQL = Path(__file__).resolve().parent.parent / "sql"
DATA_TABLES = [
    "notes",
    "scorecards",
    "interviews",
    "offers",
    "swipe_decisions",
    "stage_events",
    "applications",
    "employees",
    "candidates",
    "jobs",
    "sources",
    "locations",
    "departments",
]


def apply_schema(conn: psycopg.Connection) -> None:
    for name in ("schema.sql", "views.sql"):
        conn.execute((SQL / name).read_text())


def _insert(cur, table: str, rows: list[dict], cols: list[str]) -> list[int]:
    """Insert rows and return their new ids, in order."""
    if not rows:
        return []
    placeholders = ", ".join(["%s"] * len(cols))
    sql = f"insert into {table} ({', '.join(cols)}) values ({placeholders}) returning id"
    ids = []
    for row in rows:
        cur.execute(sql, [row.get(c) for c in cols])
        ids.append(cur.fetchone()[0])
    return ids


def load(result: Result, dsn: str) -> dict:
    # No prepared statements, so it works behind a connection pooler.
    # One transaction: commits on success, rolls back on error.
    with psycopg.connect(dsn, prepare_threshold=None) as conn:
        apply_schema(conn)
        cur = conn.cursor()
        cur.execute(f"truncate {', '.join(DATA_TABLES)} restart identity cascade")

        dept = dict(
            zip(
                [d["name"] for d in result.departments],
                _insert(cur, "departments", result.departments, ["name"]),
                strict=True,
            )
        )
        loc = dict(
            zip(
                [x["name"] for x in result.locations],
                _insert(cur, "locations", result.locations, ["name"]),
                strict=True,
            )
        )
        src = dict(
            zip(
                [s["name"] for s in result.sources],
                _insert(cur, "sources", result.sources, ["name", "category"]),
                strict=True,
            )
        )

        team = {}
        for m in result.team:
            cur.execute(
                """insert into team_members (full_name, email, role, title) values (%s, %s, %s, %s)
                   on conflict (email) do update set full_name = excluded.full_name, role = excluded.role,
                     title = excluded.title
                   returning id""",
                [m["full_name"], m["email"], m["role"], m["title"]],
            )
            team[m["key"]] = cur.fetchone()[0]

        job_rows = [
            {
                **j,
                "department_id": dept.get(j["department"]),
                "location_id": loc.get(j["location"]),
                "hiring_manager_id": team.get(j["hiring_manager"]),
                "recruiter_id": team.get(j["recruiter"]),
            }
            for j in result.jobs
        ]
        job_ids = dict(
            zip(
                [j["code"] for j in result.jobs],
                _insert(
                    cur,
                    "jobs",
                    job_rows,
                    [
                        "code",
                        "title",
                        "department_id",
                        "location_id",
                        "employment_type",
                        "status",
                        "openings",
                        "hiring_manager_id",
                        "recruiter_id",
                        "salary_min",
                        "salary_max",
                        "skills",
                        "opened_at",
                        "target_fill_date",
                        "closed_at",
                    ],
                ),
                strict=True,
            )
        )

        cand_ids = dict(
            zip(
                [c["key"] for c in result.candidates],
                _insert(
                    cur,
                    "candidates",
                    result.candidates,
                    [
                        "first_name",
                        "last_name",
                        "email",
                        "phone",
                        "city",
                        "current_title",
                        "current_company",
                        "years_experience",
                        "skills",
                        "created_at",
                    ],
                ),
                strict=True,
            )
        )

        app_rows = [
            {
                **a,
                "candidate_id": cand_ids[a["candidate"]],
                "job_id": job_ids[a["job"]],
                "source_id": src.get(a["source"]),
                "owner_id": team.get(a["owner"]),
            }
            for a in result.applications
        ]
        app_ids = dict(
            zip(
                [(a["candidate"], a["job"]) for a in result.applications],
                _insert(
                    cur,
                    "applications",
                    app_rows,
                    [
                        "candidate_id",
                        "job_id",
                        "source_id",
                        "stage",
                        "status",
                        "match_score",
                        "applied_at",
                        "stage_changed_at",
                        "rejected_reason",
                        "owner_id",
                    ],
                ),
                strict=True,
            )
        )

        events = [
            (app_ids[(a["candidate"], a["job"])], e["from_stage"], e["to_stage"], e["changed_at"], e.get("note"))
            for a in result.applications
            for e in a["events"]
        ]
        cur.executemany(
            "insert into stage_events (application_id, from_stage, to_stage, changed_at, note) values (%s,%s,%s,%s,%s)",
            events,
        )

        for iv in result.interviews:
            cur.execute(
                """insert into interviews (application_id, interviewer_id, kind, scheduled_at, duration_min, status)
                   values (%s, %s, %s, %s, %s, %s) returning id""",
                [
                    app_ids[iv["application"]],
                    team.get(iv["interviewer"]),
                    iv["kind"],
                    iv["scheduled_at"],
                    iv["duration_min"],
                    iv["status"],
                ],
            )
            iv_id = cur.fetchone()[0]
            if iv["scorecard"]:
                cur.execute(
                    "insert into scorecards (interview_id, overall, recommendation, ratings, submitted_at) "
                    "values (%s, %s, %s, %s, %s)",
                    [
                        iv_id,
                        iv["scorecard"]["overall"],
                        iv["scorecard"]["recommendation"],
                        Jsonb({}),
                        iv["scheduled_at"],
                    ],
                )

        cur.executemany(
            """insert into offers (application_id, salary, start_date, status, created_at, sent_at, responded_at)
               values (%s, %s, %s, %s, coalesce(%s, now()), %s, %s)""",
            [
                (
                    app_ids[o["application"]],
                    o["salary"],
                    o["start_date"],
                    o["status"],
                    o["created_at"],
                    o["sent_at"],
                    o["responded_at"],
                )
                for o in result.offers
            ],
        )
        cur.executemany(
            """insert into employees (employee_number, candidate_id, full_name, email, department_id, hire_date,
                 termination_date, termination_reason) values (%s, %s, %s, %s, %s, %s, %s, %s)""",
            [
                (
                    e["employee_number"],
                    cand_ids.get(e["candidate"]),
                    e["full_name"],
                    e["email"],
                    dept.get(e["department"]),
                    e["hire_date"],
                    e["termination_date"],
                    e["termination_reason"],
                )
                for e in result.employees
            ],
        )
        # remove team members no longer in the data, unless they've signed in
        cur.execute(
            "delete from team_members where auth_user_id is null and not (email = any(%s))",
            [[m["email"] for m in result.team]],
        )

        counts = {}
        for t in [
            "departments",
            "locations",
            "team_members",
            "sources",
            "jobs",
            "candidates",
            "applications",
            "stage_events",
            "interviews",
            "scorecards",
            "offers",
            "employees",
        ]:
            cur.execute(f"select count(*) from {t}")
            counts[t] = cur.fetchone()[0]
        return counts
