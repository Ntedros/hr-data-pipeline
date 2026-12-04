"""Small, tested functions that turn messy export values into clean ones.

Every function returns None when a value can't be understood, instead of guessing.
The validation step then decides whether that's an error or just a gap.
"""

from __future__ import annotations

import re
from datetime import date, datetime

DATE_FORMATS = [
    "%Y-%m-%d %H:%M",
    "%Y-%m-%d",
    "%m/%d/%Y",
    "%d-%b-%Y",
    "%B %d, %Y",
    "%Y/%m/%d",
    "%d/%m/%Y %H:%M",
    "%Y-%m-%dT%H:%M:%S",
    "%m/%d/%Y %H:%M",
]
EMAIL = re.compile(r"^[a-z0-9._%+'-]+@[a-z0-9.-]+\.[a-z]{2,}$")

# The same source, spelled the many ways people and job boards type it.
SOURCE_MAP = {
    "Indeed": ("job_board", ["indeed", "indeed.com", "indeed apply", "indeed.ca"]),
    "LinkedIn": ("social", ["linkedin", "linkedin jobs", "linkedin recruiter"]),
    "Company careers site": ("career_site", ["careers page", "careers site", "company website", "website"]),
    "Employee referral": ("referral", ["referral", "employee referral", "referred by staff"]),
    "Job Bank": ("job_board", ["job bank", "jobbank.gc.ca", "government of canada job bank"]),
    "Manitoba Start": ("community_partner", ["manitoba start", "mb start"]),
    "Opportunities for Employment": ("community_partner", ["ofe", "opportunities for employment"]),
    "Staffing agency": ("agency", ["agency", "express employment", "staffing agency"]),
    "Facebook": ("social", ["facebook", "fb jobs"]),
}
SOURCE_LOOKUP = {alias: name for name, (_, aliases) in SOURCE_MAP.items() for alias in aliases + [name.lower()]}

STAGE_MAP = {
    "applied": ["new", "applied", "new applicant", "application review"],
    "screen": ["phone screen", "screening"],
    "hm_review": ["hm review", "hiring manager review", "manager review"],
    "interview": ["interview", "interview scheduled", "1st interview", "final interview"],
    "offer": ["offer", "offer extended", "offer sent"],
    "hired": ["hired", "hired - onboarding"],
}
STAGE_LOOKUP = {alias: key for key, aliases in STAGE_MAP.items() for alias in aliases}
STAGE_ORDER = ["applied", "screen", "hm_review", "interview", "offer", "hired"]

DEPARTMENT_MAP = {
    "people and culture": "People & Culture",
    "hr / people & culture": "People & Culture",
    "it": "Information Technology",
    "i.t.": "Information Technology",
    "contact center": "Contact Centre",
}
EMPLOYMENT_TYPES = {
    "full-time": "full_time",
    "full time": "full_time",
    "part time": "part_time",
    "part-time": "part_time",
    "casual": "casual",
    "contract": "contract",
    "temporary": "temporary",
}
JOB_STATUS = {"open": "open", "filled": "filled", "closed": "closed", "on hold": "on_hold", "draft": "draft"}
APP_STATUS = {"active": "active", "hired": "hired", "rejected": "rejected", "withdrawn": "withdrawn"}
RECOMMENDATIONS = {"strong yes": "strong_yes", "yes": "yes", "no": "no", "strong no": "strong_no"}
INTERVIEW_KINDS = {
    "video": "video",
    "in person": "onsite",
    "onsite": "onsite",
    "panel": "panel",
    "phone": "phone_screen",
}
OFFER_STATUS = {
    "accepted": "accepted",
    "declined": "declined",
    "sent": "sent",
    "draft": "draft",
    "rescinded": "rescinded",
}
HOURS_PER_YEAR = 2080


def text(value) -> str:
    """Trim, collapse spaces, and treat NaN/None as empty."""
    if value is None:
        return ""
    s = str(value)
    if s.lower() in ("nan", "none", "nat"):
        return ""
    return re.sub(r"\s+", " ", s).strip()


def parse_datetime(value) -> datetime | None:
    s = text(value)
    if not s:
        return None
    if isinstance(value, datetime):
        return value
    if isinstance(value, date):
        return datetime.combine(value, datetime.min.time())
    for fmt in DATE_FORMATS:
        try:
            return datetime.strptime(s, fmt)
        except ValueError:
            continue
    return None


def parse_date(value) -> date | None:
    dt = parse_datetime(value)
    return dt.date() if dt else None


def email(value) -> str | None:
    s = text(value).lower()
    return s if EMAIL.match(s) else None


def phone(value) -> str | None:
    """North American numbers as (204) 555-0123. Anything else is dropped."""
    digits = re.sub(r"\D", "", text(value))
    if len(digits) == 11 and digits.startswith("1"):
        digits = digits[1:]
    if len(digits) != 10:
        return None
    return f"({digits[:3]}) {digits[3:6]}-{digits[6:]}"


def title_case_name(value: str) -> str:
    s = text(value)
    if s.isupper() or s.islower():
        s = " ".join(part[:1].upper() + part[1:].lower() for part in s.split(" "))
    return s


def split_name(value, last_first: bool = False) -> tuple[str, str] | None:
    s = title_case_name(value)
    if not s:
        return None
    if last_first or "," in s:
        last, _, first = s.partition(",")
        first, last = first.strip(), last.strip()
    else:
        first, _, last = s.partition(" ")
    if not first or not last:
        return None
    return first, last


def source(value) -> tuple[str, str] | None:
    """(canonical name, category), or None if unknown."""
    name = SOURCE_LOOKUP.get(text(value).lower())
    return (name, SOURCE_MAP[name][0]) if name else None


def stage(value) -> str | None:
    return STAGE_LOOKUP.get(text(value).lower())


def department(value) -> str | None:
    """Known variants mapped to one name; all-lower or all-caps names put in title case."""
    s = text(value)
    if not s:
        return None
    s = DEPARTMENT_MAP.get(s.lower(), s)
    if s.islower() or s.isupper():
        s = " ".join(w if w in ("&", "and") else w[:1].upper() + w[1:].lower() for w in s.split(" "))
    return s


def lookup(value, table: dict) -> str | None:
    return table.get(text(value).lower())


def money(value) -> float | None:
    s = text(value).lower().replace(",", "").replace("$", "")
    if not s:
        return None
    m = re.match(r"^(\d+(?:\.\d+)?)\s*(k)?\s*(/hr|/hour)?$", s)
    if not m:
        return None
    n = float(m.group(1)) * (1000 if m.group(2) else 1)
    return round(n * HOURS_PER_YEAR, 2) if m.group(3) else n


def salary_range(value) -> tuple[float, float] | None:
    """'$52,000 - $58,000', '52k-58k', '$25.00/hr - $27.88/hr' or '52000-58000' -> annual (min, max)."""
    s = text(value)
    if not s:
        return None
    parts = re.split(r"\s*[-–]\s*", s)
    if len(parts) != 2:
        return None
    lo, hi = money(parts[0]), money(parts[1])
    if lo is None or hi is None or lo > hi or lo < 10000:
        return None
    return lo, hi


def skills(value) -> list[str]:
    return [text(s) for s in re.split(r"[;,|]", text(value)) if text(s)]


def integer(value, lo: int | None = None, hi: int | None = None) -> int | None:
    try:
        n = int(float(text(value)))
    except ValueError:
        return None
    if (lo is not None and n < lo) or (hi is not None and n > hi):
        return None
    return n


def number(value) -> float | None:
    try:
        return float(text(value))
    except ValueError:
        return None
