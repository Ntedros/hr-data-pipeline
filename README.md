# HR Data Pipeline

Cleans the messy exports that applicant tracking systems (ATS) and HR systems (HRIS) really produce, checks every row, and loads a clean hiring database with the recruiting metrics HR teams report on: funnel, time to fill, source quality and 90-day retention.

It feeds the database behind my [hiring app](https://github.com/Ntedros/hiring-app).

```mermaid
flowchart LR
  A[ATS export<br/>applications, interviews, offers] --> C
  B[Requisitions<br/>Excel] --> C
  H[HRIS export<br/>employees] --> C
  C[Clean<br/>dates, emails, phones,<br/>sources, stages, salaries] --> V{Validate}
  V -->|errors| Q[Quarantine<br/>with the reason]
  V -->|clean rows| L[Load<br/>one transaction]
  L --> P[(PostgreSQL / Supabase)]
  P --> M[Metric views<br/>funnel, time to fill,<br/>source quality, retention]
  V --> R[Data quality report]
```

## Why

Every HR team that changes systems, or tries to report across two of them, hits the same problems. Dates come in five formats. "Indeed", "indeed.com" and "INDEED Apply" are the same source. The same candidate is in the export twice with different capitalisation. The HRIS writes names as "Last, First". Hires can't be matched back to where they came from, so nobody knows which sources produce people who stay.

This pipeline fixes those problems in a way you can audit: **every input row is either loaded, merged as a duplicate, or set aside with a reason**, and the report proves the numbers balance.

## Results on the sample data

| | Rows |
|---|---:|
| Application rows in the ATS export | 958 |
| Loaded as applications | 931 |
| Duplicates merged | 23 |
| Set aside with a reason | 4 |
| **Check** | **✅ balanced** |

From those rows it builds 854 unique candidates, 22 jobs, 3,028 stage changes, 333 interviews with scorecards, 123 offers and 25 employee records linked back to the application they came from.

What the metric views show:

| Source | Applications | Hire rate | Stayed 90 days |
|---|---:|---:|---:|
| Indeed | 329 | 2.7% | 67% |
| Company careers site | 139 | 3.6% | 100% |
| Employee referral | 82 | 4.9% | 67% |
| Manitoba Start | 52 | **5.8%** | 50% |

Average time to fill: **47 days.** Funnel: 931 applied, 553 screened, 242 interviewed, 121 offered, 26 hired.

## What it checks

| Check | What happens |
|---|---|
| No email and no phone | Set aside: the person can't be contacted or matched |
| Job not in the requisitions file | Set aside: the application can't be linked |
| Date can't be read | Set aside for required dates, left blank for optional ones |
| Same person applied to the same job twice | Merged into one application |
| Email with spaces or capitals | Fixed and noted |
| Phone that isn't 10 digits | Left blank and noted |
| Source or stage spelled differently | Mapped to one name |
| Stage date before the application date | Fixed and noted |
| Salary typed as "52k-58k" or "$25/hr" | Converted to an annual range |
| Hire with no matching candidate | Linked by name if unique, otherwise kept unlinked and noted |
| More than 5% of application rows broken | **Stops before loading anything** |

## How the load works

- **One transaction.** If anything fails, the database is left exactly as it was. A test proves it.
- **Repeatable.** Running it twice gives the same result.
- **Sign-ins survive a refresh.** Team members who've logged in to the hiring app keep their link.
- **Metrics are SQL views** (`sql/views.sql`), so the app, Power BI or any SQL tool reads the same numbers.

## Run it

With Docker (starts Postgres too):

```bash
docker compose up --build
```

Or with your own database:

```bash
pip install -r requirements.txt
python -m hrpipeline generate                 # sample exports in data/raw
python -m hrpipeline run --dry-run            # clean and check only, reports in reports/
export DATABASE_URL=postgresql://user:pass@host:5432/db
python -m hrpipeline run                      # clean, check and load
```

To load into Supabase, use the project's connection string from **Project Settings → Database**. Keep it in an environment variable, never in code.

## Tests

```bash
pytest                                          # 37 tests
TEST_DATABASE_URL=postgresql://... pytest       # includes the real-database tests
```

GitHub Actions runs lint, all tests against a real Postgres 16 service, and a full pipeline run on every push, and attaches the data quality report to each run.

## Project structure

```
hrpipeline/generate.py   realistic, messy sample exports (all made up)
hrpipeline/clean.py      small rules for dates, emails, phones, names, sources, stages, salaries
hrpipeline/transform.py  links everything, rebuilds stage history, logs every issue
hrpipeline/load.py       one-transaction load into PostgreSQL
hrpipeline/report.py     data quality report, issues and quarantined rows
sql/schema.sql           the hiring database
sql/views.sql            recruiting metrics
tests/                   37 tests
```

## Notes

- **All data is made up.** Names, emails and phone numbers are generated.
- Built by Naod Tedros, a recruiter who has lived these exports.

`Python` `pandas` `PostgreSQL` `SQL` `Supabase` `ETL` `data quality` `Docker` `GitHub Actions` `pytest`
