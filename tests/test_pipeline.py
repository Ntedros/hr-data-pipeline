"""Tests. Database tests run when TEST_DATABASE_URL points at an empty PostgreSQL database."""

import csv
import os
from datetime import date, datetime
from pathlib import Path

import psycopg
import pytest

from hrpipeline import clean
from hrpipeline.__main__ import main
from hrpipeline.generate import generate
from hrpipeline.report import write_reports
from hrpipeline.transform import Result, transform

TODAY = date(2026, 12, 4)


@pytest.fixture(scope="module")
def raw(tmp_path_factory):
    out = tmp_path_factory.mktemp("raw")
    generate(out, seed=7, today=TODAY)
    return out


@pytest.fixture(scope="module")
def result(raw):
    return transform(raw)


# ------------------------------------------------------------ cleaning rules
@pytest.mark.parametrize(
    "value,expected",
    [
        ("2026-03-04 09:41", datetime(2026, 3, 4, 9, 41)),
        ("03/04/2026", datetime(2026, 3, 4)),
        ("04-Mar-2026", datetime(2026, 3, 4)),
        ("March 04, 2026", datetime(2026, 3, 4)),
        ("2026/03/04", datetime(2026, 3, 4)),
        ("sometime last week", None),
        ("", None),
        ("nan", None),
    ],
)
def test_dates(value, expected):
    assert clean.parse_datetime(value) == expected


@pytest.mark.parametrize(
    "value,expected",
    [
        ("  Jane.Doe@Gmail.COM ", "jane.doe@gmail.com"),
        ("o'brien@shaw.ca", "o'brien@shaw.ca"),
        ("not-an-email", None),
        ("", None),
    ],
)
def test_emails(value, expected):
    assert clean.email(value) == expected


@pytest.mark.parametrize(
    "value,expected",
    [
        ("204.905.3727", "(204) 905-3727"),
        ("+1 204 905 3727", "(204) 905-3727"),
        ("2049053727", "(204) 905-3727"),
        ("905-3727", None),
    ],
)
def test_phones(value, expected):
    assert clean.phone(value) == expected


@pytest.mark.parametrize(
    "value,expected",
    [
        ("$52,000 - $58,000", (52000, 58000)),
        ("52k-58k", (52000, 58000)),
        ("$25.00/hr - $27.88/hr", (52000, 57990.4)),
        ("52000-58000", (52000, 58000)),
        ("58000-52000", None),
        ("competitive", None),
    ],
)
def test_salary_ranges(value, expected):
    assert clean.salary_range(value) == expected


def test_sources_stages_and_names():
    assert clean.source("INDEED Apply") == ("Indeed", "job_board")
    assert clean.source(" jobbank.gc.ca ") == ("Job Bank", "job_board")
    assert clean.source("carrier pigeon") is None
    assert clean.stage("Offer Extended") == "offer"
    assert clean.stage("Hired - Onboarding") == "hired"
    assert clean.split_name("Monias, Simran", last_first=True) == ("Simran", "Monias")
    assert clean.split_name("JANE DOE") == ("Jane", "Doe")
    assert clean.split_name("Cher") is None
    assert clean.department("contact centre") == "Contact Centre"
    assert clean.department("I.T.") == "Information Technology"


# ------------------------------------------------------------ transform
def test_every_application_row_is_accounted_for(result):
    rows_in = result.rows_in["ats_applications.csv"]
    merged = result.rows_in["merged_duplicates"]
    quarantined = sum(1 for q in result.quarantined if q["file"] == "ats_applications.csv")
    assert rows_in == len(result.applications) + merged + quarantined
    assert merged > 0 and quarantined > 0


def test_broken_rows_are_quarantined_with_reasons(result):
    reasons = " | ".join(q["reason"] for q in result.quarantined)
    assert "no usable email or phone" in reasons
    assert "not found in requisitions" in reasons
    assert "application date not readable" in reasons
    assert "missing title" in reasons


def test_candidates_are_deduplicated_by_email(result):
    emails = [c["email"] for c in result.candidates if c["email"]]
    assert len(emails) == len(set(emails))
    assert all(e == e.strip().lower() for e in emails)


def test_clean_values_are_canonical(result):
    assert {s["name"] for s in result.sources} <= set(clean.SOURCE_MAP) | {"Other"}
    assert {a["stage"] for a in result.applications} <= set(clean.STAGE_ORDER)
    assert all(a["status"] == "hired" for a in result.applications if a["stage"] == "hired")
    assert len({d["name"].lower() for d in result.departments}) == len(result.departments)


def test_stage_history_is_in_order(result):
    for a in result.applications:
        times = [e["changed_at"] for e in a["events"]]
        assert times == sorted(times)
        assert a["events"][0]["to_stage"] == "applied"
        if a["status"] in ("rejected", "withdrawn"):
            assert a["events"][-1]["to_stage"] == a["status"]


def test_hires_link_to_employee_records(result):
    linked = [e for e in result.employees if e["candidate"]]
    assert len(linked) >= len(result.employees) * 0.9


def test_reports_are_written(result, tmp_path):
    summary = write_reports(result, tmp_path)
    assert (tmp_path / "data_quality.md").read_text().count("✅ balanced") == 1
    with open(tmp_path / "quarantined_rows.csv") as f:
        assert len(list(csv.DictReader(f))) == summary["quarantined"]


def test_missing_files_give_a_clear_message(tmp_path, capsys):
    assert main(["run", "--raw", str(tmp_path), "--dry-run", "--reports", str(tmp_path / "r")]) == 2
    assert "Missing input file" in capsys.readouterr().out


def test_too_many_errors_stops_before_loading(raw, tmp_path, capsys):
    bad = tmp_path / "raw"
    bad.mkdir()
    for f in raw.iterdir():
        (bad / f.name).write_bytes(f.read_bytes())
    lines = (bad / "ats_applications.csv").read_text().splitlines()
    header, rows = lines[0], lines[1:]
    broken = [r.replace("@", "#") for r in rows[:200]]  # break 200 emails and phones' partner
    (bad / "ats_applications.csv").write_text("\n".join([header, *broken, *rows[200:]]))
    code = main(
        [
            "run",
            "--raw",
            str(bad),
            "--db",
            "postgresql://nowhere",
            "--reports",
            str(tmp_path / "r"),
            "--max-error-rate",
            "0.0001",
        ]
    )
    assert code == 1
    assert "Nothing was loaded" in capsys.readouterr().out


# ------------------------------------------------------------ database
DSN = os.environ.get("TEST_DATABASE_URL")
needs_db = pytest.mark.skipif(not DSN, reason="set TEST_DATABASE_URL to run database tests")


@needs_db
def test_load_is_repeatable_and_views_work(result):
    from hrpipeline.load import load

    first = load(result, DSN)
    second = load(result, DSN)
    assert first == second
    assert first["applications"] == len(result.applications)
    with psycopg.connect(DSN) as conn:
        funnel = dict(conn.execute("select stage, sum(reached) from v_funnel group by stage").fetchall())
        assert funnel["applied"] == len(result.applications)
        assert funnel["applied"] >= funnel["screen"] >= funnel["interview"] >= funnel["offer"] >= funnel["hired"]
        assert conn.execute("select count(*) from v_time_to_fill where days_to_fill < 0").fetchone()[0] == 0
        assert conn.execute("select sum(applications) from v_source_quality").fetchone()[0] == len(result.applications)


@needs_db
def test_failed_load_leaves_database_unchanged(result):
    from hrpipeline.load import load

    load(result, DSN)
    with psycopg.connect(DSN) as conn:
        before = conn.execute("select count(*) from applications").fetchone()[0]
    broken = Result(
        **{
            **result.__dict__,
            "applications": result.applications[:5] + [{**result.applications[5], "stage": "not-a-stage"}],
        }
    )
    with pytest.raises(psycopg.Error):
        load(broken, DSN)
    with psycopg.connect(DSN) as conn:
        assert conn.execute("select count(*) from applications").fetchone()[0] == before


@needs_db
def test_sign_in_links_survive_a_refresh(result):
    from hrpipeline.load import load

    load(result, DSN)
    email = result.team[0]["email"]
    with psycopg.connect(DSN) as conn:
        conn.execute("update team_members set auth_user_id = gen_random_uuid() where email = %s", [email])
    load(result, DSN)
    with psycopg.connect(DSN) as conn:
        assert conn.execute("select auth_user_id from team_members where email = %s", [email]).fetchone()[0]


def test_cli_dry_run(raw, tmp_path):
    assert main(["run", "--raw", str(raw), "--dry-run", "--reports", str(tmp_path)]) == 0
    assert (tmp_path / "summary.json").exists()


def test_generated_files_exist(raw):
    names = {p.name for p in Path(raw).iterdir()}
    assert {
        "ats_applications.csv",
        "ats_interviews.csv",
        "ats_offers.csv",
        "hris_employees.csv",
        "requisitions.xlsx",
        "team.csv",
    } <= names
