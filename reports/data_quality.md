# Data quality report

Run 2026-12-06T20:43:09+00:00.

## Every application row accounted for

| | Rows |
|---|---:|
| Read from the ATS export | 989 |
| Loaded as applications | 964 |
| Duplicates merged | 22 |
| Set aside (errors) | 3 |
| **Check** | **✅ balanced** |

## Clean tables

| Table | Rows |
|---|---:|
| departments | 8 |
| locations | 4 |
| team | 15 |
| sources | 9 |
| jobs | 25 |
| candidates | 900 |
| applications | 964 |
| stage_events | 3076 |
| interviews | 328 |
| scorecards | 324 |
| offers | 104 |
| employees | 17 |

## Checks

| Severity | File | Check | Rows |
|---|---|---|---:|
| 🔴 error | ats_applications.csv | Application skipped | 3 |
| 🔴 error | ats_interviews.csv | Interview skipped | 4 |
| 🔴 error | ats_offers.csv | Offer skipped | 2 |
| 🔴 error | requisitions.xlsx | Requisition skipped | 1 |
| 🟡 warning | ats_applications.csv | Duplicate application for the same person and job, merged | 22 |
| 🟡 warning | ats_applications.csv | Email trimmed or lower-cased | 14 |
| 🟡 warning | ats_applications.csv | Stage date before application date, used application date | 10 |

Errors are set aside in `quarantined_rows.csv` with the reason. Warnings are kept and listed in `issues.csv`.
