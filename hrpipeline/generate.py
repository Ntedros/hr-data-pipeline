"""Make realistic, messy sample exports from an ATS and an HRIS.

Everything here is made up. The mess is on purpose, because real exports look like this:
mixed date formats, the same job board spelled five ways, duplicate candidates with
different capitalisation, "Last, First" names in the HRIS, stray spaces, missing phones,
salary ranges typed as text, and a few rows that are simply broken.

    python -m hrpipeline generate --out data/raw --seed 7
"""

from __future__ import annotations

import csv
import random
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path

from openpyxl import Workbook

FIRST = """Amara Ben Chloe Dawit Elena Farah Grace Hamid Isabel Jonah Kiran Lena Mekdes Noah Olivia Priya Quinn
Rosa Sami Tomas Uma Victor Wren Yusuf Zara Aiden Bianca Carlos Deepa Ethan Fatima Gabriel Hana Ivan Jasmine Kofi
Leila Marcus Nadia Omar Paolo Rania Sofia Tariq Ursula Valentina Wei Xavier Yara Zeke Abel Bethany Chidi Danielle
Emeka Fiona Gurpreet Helen Ibrahim Joy Khalid Lucia Mohammed Nkechi Owen Pita Rahel Simran Thandiwe Vikram
Winona Yohannes Aaliyah Brendan Cree Dakota Esi Felix Gwen Hiroshi Inés Jamal Kateri Liam Maya Nolan Ophelia""".split()
LAST = """Abebe Bergeron Chen Delorme Eze Fontaine Ghebre Haile Iyer Johnson Kaur Lavallee Mensah Nguyen Okafor
Patel Quintal Rossi Singh Tesfaye Umeh Vasquez Wong Yilma Zielinski Ahmed Bouchard Campbell Desjardins Ellis
Fitzgerald Gill Hassan Ibrahim Jensen Kowalski Lambert McKay Nwosu Osei Pereira Ramirez Sandhu Tremblay Usman
Villeneuve Whitehorse Yang Zhou Beardy Cook Flett Harper Spence Monias Mercredi""".split()

DEPARTMENTS = [
    "Sales",
    "Engineering",
    "Contact Centre",
    "Finance",
    "Information Technology",
    "People & Culture",
    "Operations",
    "Marketing",
]
DEPT_SPELLINGS = {
    "People & Culture": ["People & Culture", "people and culture", "HR / People & Culture"],
    "Information Technology": ["Information Technology", "IT", "I.T."],
    "Contact Centre": ["Contact Centre", "Contact Center", "contact centre"],
}
LOCATIONS = {
    "Winnipeg, MB": 0.7,
    "Brandon, MB": 0.1,
    "Selkirk, MB": 0.07,
    "Portage la Prairie, MB": 0.06,
    "Dauphin, MB": 0.04,
    "Remote (MB)": 0.03,
}

ROLES = [
    # title, department, type, salary range, skills, openings
    (
        "Sales Development Representative",
        "Sales",
        "full_time",
        (45000, 52000),
        ["Prospecting", "CRM", "Cold Outreach", "Communication"],
        4,
    ),
    (
        "Account Executive",
        "Sales",
        "full_time",
        (60000, 75000),
        ["B2B Sales", "Negotiation", "CRM", "Pipeline Management"],
        2,
    ),
    (
        "Customer Service Representative (Remote)",
        "Contact Centre",
        "full_time",
        (37000, 42000),
        ["Customer Service", "CRM", "Bilingual French", "Typing"],
        5,
    ),
    (
        "Live Chat Agent (Remote)",
        "Contact Centre",
        "casual",
        (35000, 39000),
        ["Live Chat", "Written Communication", "CRM", "Typing"],
        4,
    ),
    (
        "Team Lead, Contact Centre",
        "Contact Centre",
        "full_time",
        (47000, 54000),
        ["Leadership", "Customer Service", "Coaching", "Workforce Management"],
        1,
    ),
    ("Software Developer", "Engineering", "full_time", (75000, 95000), ["TypeScript", "React", "SQL", "Git"], 2),
    (
        "QA Analyst",
        "Engineering",
        "full_time",
        (58000, 68000),
        ["Test Automation", "Playwright", "SQL", "Bug Tracking"],
        1,
    ),
    (
        "Payroll Administrator",
        "Finance",
        "full_time",
        (50000, 58000),
        ["Payroll", "Payworks", "Excel", "Accounting"],
        1,
    ),
    ("Senior Accountant", "Finance", "full_time", (70000, 82000), ["Accounting", "CPA", "Excel", "Audit"], 1),
    (
        "IT Systems Analyst",
        "Information Technology",
        "full_time",
        (52000, 62000),
        ["Microsoft 365", "Help Desk", "Networking", "Intune"],
        1,
    ),
    ("Data Analyst", "Information Technology", "full_time", (65000, 78000), ["SQL", "Power BI", "Python", "Excel"], 1),
    (
        "Talent Acquisition Specialist",
        "People & Culture",
        "full_time",
        (55000, 64000),
        ["Full-Cycle Recruitment", "Sourcing", "ATS", "Interviewing"],
        1,
    ),
    (
        "HR Generalist",
        "People & Culture",
        "full_time",
        (56000, 66000),
        ["Employee Relations", "HRIS", "Policy", "Payroll"],
        1,
    ),
    (
        "Facilities Coordinator",
        "Operations",
        "full_time",
        (45000, 52000),
        ["Facilities", "Vendor Management", "Scheduling"],
        1,
    ),
    (
        "Office Administrator",
        "Operations",
        "part_time",
        (38000, 43000),
        ["Reception", "Scheduling", "Microsoft 365", "Customer Service"],
        1,
    ),
    (
        "Marketing Coordinator",
        "Marketing",
        "full_time",
        (50000, 58000),
        ["Content Writing", "Social Media", "Canva", "Analytics"],
        1,
    ),
    (
        "Digital Marketing Specialist",
        "Marketing",
        "full_time",
        (60000, 70000),
        ["Google Ads", "SEO", "HubSpot", "Analytics"],
        1,
    ),
]

SOURCES = {  # canonical name: (weight, spellings in the export)
    "Indeed": (0.34, ["Indeed", "indeed", "Indeed.com", "INDEED Apply", "indeed.ca"]),
    "LinkedIn": (0.14, ["LinkedIn", "Linkedin", "linkedin jobs", "LinkedIn Recruiter"]),
    "Company careers site": (0.15, ["Careers Page", "careers site", "Company Website", "website"]),
    "Employee referral": (0.09, ["Referral", "employee referral", "Referred by staff"]),
    "Job Bank": (0.08, ["Job Bank", "jobbank.gc.ca", "Government of Canada Job Bank"]),
    "Manitoba Start": (0.06, ["Manitoba Start", "MB Start"]),
    "Opportunities for Employment": (0.05, ["OFE", "Opportunities for Employment"]),
    "Staffing agency": (0.04, ["Agency", "Express Employment", "staffing agency"]),
    "Facebook": (0.05, ["Facebook", "FB Jobs", "facebook"]),
}

RECRUITERS = [
    ("Naod Tedros", "Talent Acquisition Lead"),
    ("Jordan Mireault", "Recruiter"),
    ("Simone Akande", "Recruitment Coordinator"),
]
MANAGERS = [
    ("Lori Desrosiers", "Director, Sales"),
    ("Kent Malcolm", "Engineering Manager"),
    ("Renee Bouchard", "Contact Centre Manager"),
    ("Luke Petrenko", "Controller"),
    ("Aisha Rahman", "IT Manager"),
    ("Marc Tétrault", "Director, People & Culture"),
    ("Darlene Spence", "Operations Manager"),
    ("Nadia Whitehorse", "Marketing Manager"),
]
INTERVIEWERS = [
    ("Tess Morin", "Senior Account Executive"),
    ("Arjun Mehta", "Sales Team Lead"),
    ("Grace Okonkwo", "HR Generalist"),
    ("Paul Fehr", "Senior Software Developer"),
]
MANAGER_FOR = {
    "Sales": 0,
    "Engineering": 1,
    "Contact Centre": 2,
    "Finance": 3,
    "Information Technology": 4,
    "People & Culture": 5,
    "Operations": 6,
    "Marketing": 7,
}

STAGES_EXPORT = {  # canonical stage: spellings the ATS export uses
    "applied": ["New", "Applied", "new applicant", "Application Review"],
    "screen": ["Phone Screen", "phone screen", "Screening"],
    "hm_review": ["HM Review", "Hiring Manager Review", "Manager Review"],
    "interview": ["Interview", "Interview Scheduled", "1st Interview", "Final Interview"],
    "offer": ["Offer", "Offer Extended", "Offer Sent"],
    "hired": ["Hired", "hired", "Hired - Onboarding"],
}
REJECT_REASONS = [
    "Not enough experience",
    "Missing required certification",
    "Salary expectations",
    "Better qualified candidate",
    "No response",
    "Failed reference check",
    "Not available for the required schedule",
]
WITHDRAW_REASONS = ["Accepted another offer", "Withdrew - relocation", "Withdrew - pay"]


@dataclass
class Person:
    first: str
    last: str
    email: str
    phone: str | None
    city: str
    title: str
    company: str
    years: float


def pick_weighted(rng: random.Random, weights: dict):
    keys = list(weights)
    return rng.choices(
        keys, weights=[weights[k] if not isinstance(weights[k], tuple) else weights[k][0] for k in keys]
    )[0]


def messy_date(rng: random.Random, d: date | datetime, clean_share: float = 0.8) -> str:
    """Most dates in ISO form, the rest in the formats people really type or export."""
    if rng.random() < clean_share:
        return (
            d.strftime("%Y-%m-%d")
            if isinstance(d, date) and not isinstance(d, datetime)
            else d.strftime("%Y-%m-%d %H:%M")
        )
    fmt = rng.choice(["%m/%d/%Y", "%d-%b-%Y", "%B %d, %Y", "%Y/%m/%d", "%d/%m/%Y %H:%M"])
    if fmt == "%d/%m/%Y %H:%M" and not isinstance(d, datetime):
        d = datetime.combine(d, datetime.min.time())
    return d.strftime(fmt)


def messy(rng: random.Random, text: str) -> str:
    r = rng.random()
    if r < 0.04:
        return f"  {text} "
    if r < 0.07:
        return text.upper()
    return text


def make_person(rng: random.Random, used: set[str]) -> Person:
    while True:
        first, last = rng.choice(FIRST), rng.choice(LAST)
        handle = f"{first}.{last}".lower().replace(" ", "")
        domain = rng.choice(["gmail.com", "outlook.com", "hotmail.com", "yahoo.ca", "shaw.ca", "icloud.com"])
        email = f"{handle}{rng.randint(1, 999) if rng.random() < 0.6 else ''}@{domain}"
        if email not in used:
            used.add(email)
            break
    phone = None if rng.random() < 0.08 else f"204{rng.randint(2000000, 9999999)}"
    city = pick_weighted(
        rng,
        {
            "Winnipeg": 0.72,
            "Brandon": 0.07,
            "Selkirk": 0.05,
            "Steinbach": 0.05,
            "Portage la Prairie": 0.05,
            "Dauphin": 0.03,
            "Thompson": 0.03,
        },
    )
    title = rng.choice(
        [
            "Sales Associate",
            "Student",
            "Customer Service Agent",
            "Retail Associate",
            "Cook",
            "Bank Teller",
            "Administrative Assistant",
            "Analyst",
            "Accountant",
            "Coordinator",
            "Team Lead",
            "Unemployed",
            "Marketing Assistant",
            "Security Guard",
        ]
    )
    company = rng.choice(
        [
            "",
            "Shoppers Drug Mart",
            "Manitoba Hydro",
            "Canada Life",
            "Wawanesa",
            "Red River College",
            "University of Manitoba",
            "Bell MTS",
            "Safeway",
            "Self-employed",
            "IntouchCX",
            "Skip",
        ]
    )
    return Person(first, last, email, phone, city, title, company, round(rng.uniform(0, 15), 1))


def fmt_phone(rng: random.Random, digits: str | None) -> str:
    if not digits:
        return ""
    a, b, c = digits[:3], digits[3:6], digits[6:]
    return rng.choice([f"({a}) {b}-{c}", f"{a}-{b}-{c}", f"{a}.{b}.{c}", digits, f"+1 {a} {b} {c}"])


def generate(out: Path, seed: int = 7, today: date | None = None) -> dict:
    rng = random.Random(seed)
    today = today or date.today()
    out.mkdir(parents=True, exist_ok=True)
    used_emails: set[str] = set()

    # ---------------- requisitions (Excel, like most HR teams keep them)
    reqs = []
    n = 0
    for title, dept, kind, (lo, hi), skills, openings in ROLES:
        for wave in range(rng.choice([1, 2, 2])):
            n += 1
            opened = today - timedelta(days=rng.randint(20, 330))
            status = "Open"
            if opened < today - timedelta(days=120):
                status = rng.choice(["Filled", "Filled", "Filled", "Closed", "On Hold"])
            reqs.append(
                {
                    "Req ID": f"REQ-{opened.year}-{n:03d}",
                    "Title": title if rng.random() > 0.05 else title.upper(),
                    "Dept": rng.choice(DEPT_SPELLINGS.get(dept, [dept])),
                    "Location": pick_weighted(rng, LOCATIONS),
                    "Employment Type": {"full_time": "Full-time", "part_time": "Part time", "casual": "Casual"}[kind],
                    "Openings": openings if wave == 0 else 1,
                    "Opened": messy_date(rng, opened),
                    "Target Fill": messy_date(rng, opened + timedelta(days=rng.choice([30, 45, 60]))),
                    "Status": status,
                    "Salary Range": rng.choice(
                        [
                            f"${lo:,} - ${hi:,}",
                            f"{lo / 1000:.0f}k-{hi / 1000:.0f}k",
                            f"${lo / 2080:.2f}/hr - ${hi / 2080:.2f}/hr",
                            f"{lo}-{hi}",
                        ]
                    ),
                    "Hiring Manager": MANAGERS[MANAGER_FOR[dept]][0],
                    "Recruiter": rng.choice(RECRUITERS)[0],
                    "Skills": "; ".join(skills),
                    "_opened": opened,
                    "_dept": dept,
                    "_status": status,
                    "_skills": skills,
                    "_openings": openings,
                }
            )
    wb = Workbook()
    ws = wb.active
    ws.title = "Requisitions"
    cols = [k for k in reqs[0] if not k.startswith("_")]
    ws.append(cols)
    for r in reqs:
        ws.append([r[c] for c in cols])
    # a requisition with an obviously bad row: no title
    ws.append(
        ["REQ-2026-999", "", "Operations", "Winnipeg, MB", "Full-time", 1, "not sure", "", "Open", "", "", "", ""]
    )
    wb.save(out / "requisitions.xlsx")

    # ---------------- applications
    apps, interviews, offers, employees = [], [], [], []
    people: list[Person] = []
    emp_no = 4100
    for req in reqs:
        n_apps = rng.randint(18, 70) if req["_status"] != "On Hold" else rng.randint(5, 15)
        hires_needed = (
            req["_openings"]
            if req["_status"] == "Filled"
            else (rng.randint(0, req["_openings"]) if req["_status"] == "Open" else 0)
        )
        hired = 0
        for _ in range(n_apps):
            if people and rng.random() < 0.08:
                p = rng.choice(people)  # someone applying to a second job
            else:
                p = make_person(rng, used_emails)
                people.append(p)
            applied = req["_opened"] + timedelta(days=rng.randint(0, 45), hours=rng.randint(7, 22))
            applied = datetime.combine(applied, datetime.min.time()) + timedelta(
                hours=rng.randint(7, 22), minutes=rng.randint(0, 59)
            )
            if applied.date() > today:
                continue
            fit = sum(s in req["_skills"] for s in rng.sample(req["_skills"], k=rng.randint(0, len(req["_skills"]))))
            score = max(5, min(98, int(rng.gauss(45 + 12 * fit, 14))))
            # how far did they get?
            r = rng.random() + (score - 50) / 120
            reached = "applied"
            for stage, cut in (("screen", 0.55), ("hm_review", 0.75), ("interview", 0.9), ("offer", 1.08)):
                if r > cut:
                    reached = stage
            status, reason = "active", ""
            if hired < hires_needed and reached in ("hm_review", "interview") and score > 55 and rng.random() < 0.35:
                reached = "offer"  # filled jobs did hire their strongest candidates
            if reached == "offer" and hired < hires_needed and rng.random() < 0.8:
                reached, status = "hired", "hired"
                hired += 1
            elif (req["_status"] in ("Filled", "Closed") or applied.date() < today - timedelta(days=40)) and (
                rng.random() < 0.9
            ):
                status = "rejected" if rng.random() < 0.85 else "withdrawn"
                reason = rng.choice(REJECT_REASONS if status == "rejected" else WITHDRAW_REASONS)
            days_in = {"applied": 0, "screen": 4, "hm_review": 9, "interview": 16, "offer": 24, "hired": 31}[reached]
            stage_updated = applied + timedelta(days=days_in + rng.randint(0, 4), hours=rng.randint(0, 6))
            if stage_updated.date() > today:
                stage_updated = datetime.combine(today, datetime.min.time()) + timedelta(hours=9)
            app = {
                "Candidate Name": messy(rng, f"{p.first} {p.last}"),
                "Email": p.email if rng.random() > 0.06 else p.email.upper(),
                "Phone": fmt_phone(rng, p.phone),
                "City": p.city,
                "Current Title": p.title,
                "Current Company": p.company,
                "Years Experience": p.years,
                "Job Req ID": req["Req ID"],
                "Job Title": req["Title"],
                "Source": rng.choice(SOURCES[pick_weighted(rng, SOURCES)][1]),
                "Applied On": messy_date(rng, applied),
                "Current Stage": rng.choice(STAGES_EXPORT[reached]),
                "Stage Updated": messy_date(rng, stage_updated),
                "Status": {"active": "Active", "hired": "Hired", "rejected": "Rejected", "withdrawn": "Withdrawn"}[
                    status
                ],
                "Rejection Reason": reason,
                "Recruiter": req["Recruiter"],
                "Score": score if rng.random() > 0.05 else "",
            }
            apps.append(app)

            # interviews for anyone who reached the interview stage
            if {"interview": 1, "offer": 1, "hired": 1}.get(reached):
                for k in range(rng.choice([1, 1, 2])):
                    when = applied + timedelta(days=12 + 5 * k + rng.randint(0, 3), hours=rng.randint(1, 5))
                    rec = rng.choices(
                        ["Strong Yes", "Yes", "No", "Strong No"],
                        weights=[3, 5, 2, 1] if reached != "interview" else [1, 3, 4, 2],
                    )[0]
                    interviews.append(
                        {
                            "Req": req["Req ID"],
                            "Candidate Email": p.email,
                            "Interviewer": rng.choice([MANAGERS[MANAGER_FOR[req["_dept"]]]] + INTERVIEWERS)[0],
                            "Type": rng.choice(["Video", "In person", "Panel", "Phone"]),
                            "Date": messy_date(rng, when),
                            "Duration": rng.choice([30, 45, 45, 60, 90]),
                            "Status": "Completed" if when.date() < today else "Scheduled",
                            "Score (1-4)": {"Strong Yes": 4, "Yes": 3, "No": 2, "Strong No": 1}[rec]
                            if when.date() < today
                            else "",
                            "Recommendation": rec if when.date() < today else "",
                        }
                    )
            if reached in ("offer", "hired"):
                lo, hi = next(r[3] for r in ROLES if r[0].lower() == req["Title"].lower())
                sent = applied + timedelta(days=24 + rng.randint(0, 4))
                ostatus = (
                    "Accepted"
                    if reached == "hired"
                    else (rng.choice(["Declined", "Sent", "Declined"]) if status != "withdrawn" else "Declined")
                )
                start = (sent + timedelta(days=rng.randint(10, 21))).date()
                offers.append(
                    {
                        "Req": req["Req ID"],
                        "Candidate Email": p.email,
                        "Salary": f"${rng.randrange(lo, hi, 500):,}",
                        "Status": ostatus,
                        "Sent": messy_date(rng, sent),
                        "Responded": messy_date(rng, sent + timedelta(days=rng.randint(1, 5)))
                        if ostatus != "Sent"
                        else "",
                        "Start Date": messy_date(rng, start),
                    }
                )
                if reached == "hired" and start <= today:
                    emp_no += rng.randint(1, 7)
                    term, term_reason = "", ""
                    if rng.random() < 0.18:
                        t = start + timedelta(days=rng.randint(14, 200))
                        if t <= today:
                            term = messy_date(rng, t)
                            term_reason = rng.choice(
                                ["Resigned", "Resigned - school", "Probation not passed", "Resigned - another job"]
                            )
                    employees.append(
                        {
                            "Emp #": f"E{emp_no}",
                            "Employee Name": f"{p.last}, {p.first}",
                            "Work Email": p.email if rng.random() > 0.15 else "",
                            "Personal Email": p.email,
                            "Department": rng.choice(DEPT_SPELLINGS.get(req["_dept"], [req["_dept"]])),
                            "Hire Date": messy_date(rng, start),
                            "Term Date": term,
                            "Term Reason": term_reason,
                        }
                    )

    # duplicates and broken rows, as real exports have
    for app in rng.sample(apps, k=max(1, len(apps) // 60)):
        dup = dict(app)
        dup["Email"] = dup["Email"].lower().strip() + " "
        apps.append(dup)
    apps.append({**apps[0], "Email": "", "Phone": "", "Candidate Name": "Test Applicant"})  # no contact info
    apps.append({**apps[1], "Job Req ID": "REQ-1999-404"})  # unknown job
    apps.append({**apps[2], "Applied On": "sometime last week", "Email": "late.date@example.com"})
    rng.shuffle(apps)

    def write(name: str, rows: list[dict]):
        with open(out / name, "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=list(rows[0]))
            w.writeheader()
            w.writerows(rows)

    write("ats_applications.csv", apps)
    write("ats_interviews.csv", interviews)
    write("ats_offers.csv", offers)
    write("hris_employees.csv", employees)
    team = (
        [{"Name": n, "Title": t, "Role": "recruiter"} for n, t in RECRUITERS]
        + [{"Name": n, "Title": t, "Role": "hiring_manager"} for n, t in MANAGERS]
        + [{"Name": n, "Title": t, "Role": "interviewer"} for n, t in INTERVIEWERS]
    )
    write("team.csv", team)
    return {
        "requisitions": len(reqs) + 1,
        "applications": len(apps),
        "interviews": len(interviews),
        "offers": len(offers),
        "employees": len(employees),
        "team": len(team),
    }
