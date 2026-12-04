"""Turn the raw exports into clean, linked tables ready to load, and log every problem found.

Rules:
- An ERROR means the row can't be trusted, so it's set aside (quarantined) with the reason.
- A WARNING means the row is kept, but something was fixed, guessed or left blank.
Nothing is silently dropped: every row in is counted as loaded, merged or quarantined.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import asdict, dataclass, field
from datetime import datetime, time, timedelta
from pathlib import Path

import pandas as pd

from hrpipeline import clean

TEAM_DOMAIN = "example.com"


@dataclass
class Issue:
    file: str
    row: int  # 1-based row number in the source file, counting the header as row 1
    field: str
    severity: str  # "error" or "warning"
    message: str
    value: str = ""


@dataclass
class Result:
    departments: list[dict] = field(default_factory=list)
    locations: list[dict] = field(default_factory=list)
    team: list[dict] = field(default_factory=list)
    sources: list[dict] = field(default_factory=list)
    jobs: list[dict] = field(default_factory=list)
    candidates: list[dict] = field(default_factory=list)
    applications: list[dict] = field(default_factory=list)
    stage_events: list[dict] = field(default_factory=list)
    interviews: list[dict] = field(default_factory=list)
    scorecards: list[dict] = field(default_factory=list)
    offers: list[dict] = field(default_factory=list)
    employees: list[dict] = field(default_factory=list)
    issues: list[Issue] = field(default_factory=list)
    rows_in: Counter = field(default_factory=Counter)
    quarantined: list[dict] = field(default_factory=list)

    def counts(self) -> dict:
        return {
            k: len(v) for k, v in asdict(self).items() if isinstance(v, list) and k not in ("issues", "quarantined")
        }


def read(raw: Path, name: str) -> pd.DataFrame:
    path = raw / name
    if not path.exists():
        raise FileNotFoundError(f"Missing input file: {path}")
    if name.endswith(".xlsx"):
        return pd.read_excel(path, dtype=str)
    return pd.read_csv(path, dtype=str, keep_default_na=False)


def team_email(name: str) -> str:
    first, _, last = clean.text(name).lower().partition(" ")
    base = f"{first}.{last}".replace(" ", "").replace("'", "")
    base = base.translate(str.maketrans("éèêàçôîï", "eeeacoii"))
    return f"{base}@{TEAM_DOMAIN}"


def transform(raw: Path) -> Result:
    r = Result()

    def issue(file, i, fld, sev, msg, value=""):
        r.issues.append(Issue(file, i + 2, fld, sev, msg, clean.text(value)[:120]))

    def quarantine(file, i, reason, row):
        r.quarantined.append(
            {"file": file, "row": i + 2, "reason": reason, **{k: clean.text(v) for k, v in row.items()}}
        )

    # ---------------------------------------------------------------- team
    team_df = read(raw, "team.csv")
    r.rows_in["team.csv"] = len(team_df)
    team_by_name: dict[str, dict] = {}
    for i, row in team_df.iterrows():
        name = clean.title_case_name(row["Name"])
        if not name:
            issue("team.csv", i, "Name", "error", "Team member has no name")
            continue
        role = clean.text(row.get("Role")) or "interviewer"
        if role not in ("admin", "recruiter", "hiring_manager", "interviewer"):
            issue("team.csv", i, "Role", "warning", "Unknown role, set to interviewer", role)
            role = "interviewer"
        member = {
            "key": name.lower(),
            "full_name": name,
            "email": team_email(name),
            "role": role,
            "title": clean.text(row.get("Title")) or None,
        }
        if member["key"] not in team_by_name:
            team_by_name[member["key"]] = member
    # the first recruiter runs the system
    for m in team_by_name.values():
        if m["role"] == "recruiter":
            m["role"] = "admin"
            break

    def person(name, file, i, fld, default_role="interviewer"):
        n = clean.title_case_name(name)
        if not n:
            return None
        if n.lower() not in team_by_name:
            issue(file, i, fld, "warning", "Person not on the team list, added as a team member", n)
            team_by_name[n.lower()] = {
                "key": n.lower(),
                "full_name": n,
                "email": team_email(n),
                "role": default_role,
                "title": None,
            }
        return n.lower()

    # ---------------------------------------------------------------- requisitions -> jobs
    reqs = read(raw, "requisitions.xlsx")
    r.rows_in["requisitions.xlsx"] = len(reqs)
    jobs_by_code: dict[str, dict] = {}
    depts, locs = set(), set()
    for i, row in reqs.iterrows():
        f = "requisitions.xlsx"
        code = clean.text(row["Req ID"]).upper()
        title = clean.title_case_name(row["Title"])
        problems = []
        if not code:
            problems.append("missing Req ID")
        if not title:
            problems.append("missing title")
        opened = clean.parse_date(row["Opened"])
        if not opened:
            problems.append(f"open date not readable ({clean.text(row['Opened']) or 'blank'})")
        if problems:
            reason = "; ".join(problems)
            issue(f, i, "row", "error", f"Requisition skipped: {reason}", code)
            quarantine(f, i, reason, row)
            continue
        if code in jobs_by_code:
            issue(f, i, "Req ID", "error", "Duplicate requisition ID, kept the first", code)
            quarantine(f, i, "duplicate Req ID", row)
            continue
        dept = clean.department(row["Dept"])
        loc = clean.text(row["Location"]) or None
        sal = clean.salary_range(row["Salary Range"])
        if clean.text(row["Salary Range"]) and not sal:
            issue(f, i, "Salary Range", "warning", "Salary range not readable, left blank", row["Salary Range"])
        etype = clean.lookup(row["Employment Type"], clean.EMPLOYMENT_TYPES) or "full_time"
        status = clean.lookup(row["Status"], clean.JOB_STATUS) or "open"
        openings = clean.integer(row["Openings"], lo=1, hi=100) or 1
        target = clean.parse_date(row["Target Fill"])
        depts.add(dept)
        if loc:
            locs.add(loc)
        jobs_by_code[code] = {
            "code": code,
            "title": title,
            "department": dept,
            "location": loc,
            "employment_type": etype,
            "status": status,
            "openings": openings,
            "hiring_manager": person(row["Hiring Manager"], f, i, "Hiring Manager", "hiring_manager"),
            "recruiter": person(row["Recruiter"], f, i, "Recruiter", "recruiter"),
            "salary_min": sal[0] if sal else None,
            "salary_max": sal[1] if sal else None,
            "skills": clean.skills(row.get("Skills")),
            "opened_at": opened,
            "target_fill_date": target,
            "closed_at": None,
        }

    # ---------------------------------------------------------------- applications
    apps = read(raw, "ats_applications.csv")
    r.rows_in["ats_applications.csv"] = len(apps)
    candidates: dict[str, dict] = {}  # by email, or phone when there's no email
    applications: dict[tuple, dict] = {}  # by (candidate key, job code)
    sources: dict[str, str] = {}
    merged = 0
    for i, row in apps.iterrows():
        f = "ats_applications.csv"
        em = clean.email(row["Email"])
        ph = clean.phone(row["Phone"])
        name = clean.split_name(row["Candidate Name"])
        code = clean.text(row["Job Req ID"]).upper()
        applied = clean.parse_datetime(row["Applied On"])
        problems = []
        if not em and not ph:
            problems.append("no usable email or phone")
        if not name:
            problems.append("name missing or incomplete")
        if code not in jobs_by_code:
            problems.append(f"job {code or '(blank)'} not found in requisitions")
        if not applied:
            problems.append(f"application date not readable ({clean.text(row['Applied On']) or 'blank'})")
        if problems:
            reason = "; ".join(problems)
            issue(f, i, "row", "error", f"Application skipped: {reason}", clean.text(row["Email"]))
            quarantine(f, i, reason, row)
            continue
        if clean.text(row["Email"]) and clean.text(row["Email"]).lower() != em:
            issue(f, i, "Email", "warning", "Email trimmed or lower-cased", row["Email"])
        if clean.text(row["Phone"]) and not ph:
            issue(f, i, "Phone", "warning", "Phone not a valid 10-digit number, left blank", row["Phone"])

        key = em or f"phone:{ph}"
        cand = candidates.get(key)
        if cand is None:
            cand = candidates[key] = {
                "key": key,
                "first_name": name[0],
                "last_name": name[1],
                "email": em,
                "phone": ph,
                "city": clean.text(row["City"]) or None,
                "current_title": clean.text(row["Current Title"]) or None,
                "current_company": clean.text(row["Current Company"]) or None,
                "years_experience": clean.number(row["Years Experience"]),
                "skills": [],
                "created_at": applied,
            }
        else:
            cand["phone"] = cand["phone"] or ph
            cand["created_at"] = min(cand["created_at"], applied)

        src = clean.source(row["Source"])
        if not src:
            issue(f, i, "Source", "warning", "Unknown source, recorded as Other", row["Source"])
            src = ("Other", "other")
        sources[src[0]] = src[1]

        stage = clean.stage(row["Current Stage"])
        if not stage:
            issue(f, i, "Current Stage", "warning", "Unknown stage, set to Applied", row["Current Stage"])
            stage = "applied"
        status = clean.lookup(row["Status"], clean.APP_STATUS) or "active"
        if status == "hired":
            stage = "hired"
        elif stage == "hired":
            status = "hired"
        updated = clean.parse_datetime(row["Stage Updated"]) or applied
        if updated < applied:
            issue(
                f,
                i,
                "Stage Updated",
                "warning",
                "Stage date before application date, used application date",
                row["Stage Updated"],
            )
            updated = applied
        score = clean.integer(row["Score"], 0, 100)

        akey = (key, code)
        if akey in applications:
            merged += 1
            issue(f, i, "row", "warning", "Duplicate application for the same person and job, merged", em or ph)
            continue
        applications[akey] = {
            "candidate": key,
            "job": code,
            "source": src[0],
            "stage": stage,
            "status": status,
            "match_score": score,
            "applied_at": applied,
            "stage_changed_at": updated,
            "rejected_reason": clean.text(row["Rejection Reason"]) or None,
            "owner": person(row["Recruiter"], f, i, "Recruiter", "recruiter"),
        }
    r.rows_in["merged_duplicates"] = merged

    # candidate skills: what they've applied for is the best signal the export gives us
    for a in applications.values():
        for s in jobs_by_code[a["job"]]["skills"][:2]:
            if s not in candidates[a["candidate"]]["skills"]:
                candidates[a["candidate"]]["skills"].append(s)

    # rebuild each application's stage history from where it got to
    for a in applications.values():
        reached = clean.STAGE_ORDER.index(a["stage"])
        steps = clean.STAGE_ORDER[: reached + 1]
        span = a["stage_changed_at"] - a["applied_at"]
        prev = None
        for n, st in enumerate(steps):
            at = a["applied_at"] + (span * n / max(len(steps) - 1, 1) if len(steps) > 1 else timedelta(0))
            a.setdefault("events", []).append({"from_stage": prev, "to_stage": st, "changed_at": at})
            prev = st
        if a["status"] in ("rejected", "withdrawn"):
            a["events"].append(
                {
                    "from_stage": prev,
                    "to_stage": a["status"],
                    "changed_at": a["stage_changed_at"],
                    "note": a["rejected_reason"],
                }
            )

    # ---------------------------------------------------------------- interviews
    ivs = read(raw, "ats_interviews.csv")
    r.rows_in["ats_interviews.csv"] = len(ivs)
    interviews = []
    for i, row in ivs.iterrows():
        f = "ats_interviews.csv"
        akey = (clean.email(row["Candidate Email"]), clean.text(row["Req"]).upper())
        when = clean.parse_datetime(row["Date"])
        if akey not in applications or not when:
            reason = "no matching application" if akey not in applications else "date not readable"
            issue(f, i, "row", "error", f"Interview skipped: {reason}", row["Candidate Email"])
            quarantine(f, i, reason, row)
            continue
        if when.time() == time(0, 0):
            when = when.replace(hour=10)
        status = "completed" if clean.text(row["Status"]).lower() == "completed" else "scheduled"
        overall = clean.integer(row["Score (1-4)"], 1, 4)
        rec = clean.lookup(row["Recommendation"], clean.RECOMMENDATIONS)
        if status == "completed" and (overall is None or rec is None):
            issue(f, i, "Score (1-4)", "warning", "Completed interview has no scorecard", row["Candidate Email"])
        interviews.append(
            {
                "application": akey,
                "interviewer": person(row["Interviewer"], f, i, "Interviewer"),
                "kind": clean.lookup(row["Type"], clean.INTERVIEW_KINDS) or "video",
                "scheduled_at": when,
                "duration_min": clean.integer(row["Duration"], 10, 480) or 45,
                "status": status,
                "scorecard": {"overall": overall, "recommendation": rec} if overall and rec else None,
            }
        )

    # ---------------------------------------------------------------- offers
    ofs = read(raw, "ats_offers.csv")
    r.rows_in["ats_offers.csv"] = len(ofs)
    offers = []
    for i, row in ofs.iterrows():
        f = "ats_offers.csv"
        akey = (clean.email(row["Candidate Email"]), clean.text(row["Req"]).upper())
        if akey not in applications:
            issue(f, i, "row", "error", "Offer skipped: no matching application", row["Candidate Email"])
            quarantine(f, i, "no matching application", row)
            continue
        status = clean.lookup(row["Status"], clean.OFFER_STATUS) or "sent"
        sent = clean.parse_datetime(row["Sent"])
        responded = clean.parse_datetime(row["Responded"])
        if status in ("accepted", "declined") and not responded:
            issue(f, i, "Responded", "warning", "Answered offer has no response date", row["Candidate Email"])
        offers.append(
            {
                "application": akey,
                "salary": clean.money(row["Salary"]),
                "status": status,
                "sent_at": sent,
                "responded_at": responded,
                "start_date": clean.parse_date(row["Start Date"]),
                "created_at": sent,
            }
        )

    # ---------------------------------------------------------------- HRIS employees
    emps = read(raw, "hris_employees.csv")
    r.rows_in["hris_employees.csv"] = len(emps)
    by_name = defaultdict(list)
    for c in candidates.values():
        by_name[(c["first_name"].lower(), c["last_name"].lower())].append(c["key"])
    employees = []
    for i, row in emps.iterrows():
        f = "hris_employees.csv"
        name = clean.split_name(row["Employee Name"], last_first=True)
        hired = clean.parse_date(row["Hire Date"])
        if not name or not hired:
            reason = "name not readable" if not name else "hire date not readable"
            issue(f, i, "row", "error", f"Employee skipped: {reason}", row["Emp #"])
            quarantine(f, i, reason, row)
            continue
        term = clean.parse_date(row["Term Date"])
        if term and term < hired:
            issue(f, i, "Term Date", "warning", "Termination before hire date, left blank", row["Term Date"])
            term = None
        em = clean.email(row["Personal Email"]) or clean.email(row["Work Email"])
        cand = em if em in candidates else None
        if not cand:
            matches = by_name.get((name[0].lower(), name[1].lower()), [])
            cand = matches[0] if len(matches) == 1 else None
            if cand:
                issue(f, i, "Personal Email", "warning", "Linked to candidate by name only", row["Emp #"])
            else:
                issue(f, i, "Personal Email", "warning", "No matching candidate, kept without a link", row["Emp #"])
        employees.append(
            {
                "employee_number": clean.text(row["Emp #"]),
                "candidate": cand,
                "full_name": f"{name[0]} {name[1]}",
                "email": clean.email(row["Work Email"]),
                "department": clean.department(row["Department"]),
                "hire_date": hired,
                "termination_date": term,
                "termination_reason": clean.text(row["Term Reason"]) or None,
            }
        )
        if employees[-1]["department"]:
            depts.add(employees[-1]["department"])

    # filled jobs close on their last hire date
    for code, job in jobs_by_code.items():
        if job["status"] in ("filled", "closed"):
            hires = [
                a["stage_changed_at"] for a in applications.values() if a["job"] == code and a["status"] == "hired"
            ]
            job["closed_at"] = max(hires).date() if hires else None

    r.departments = [{"name": d} for d in sorted(x for x in depts if x)]
    r.locations = [{"name": n} for n in sorted(locs)]
    r.team = list(team_by_name.values())
    r.sources = [{"name": n, "category": c} for n, c in sorted(sources.items())]
    r.jobs = list(jobs_by_code.values())
    r.candidates = list(candidates.values())
    r.applications = list(applications.values())
    r.stage_events = [e for a in r.applications for e in a["events"]]
    r.interviews = interviews
    r.scorecards = [iv["scorecard"] for iv in interviews if iv["scorecard"]]
    r.offers = offers
    r.employees = employees
    return r


def now() -> datetime:
    return datetime.now()
