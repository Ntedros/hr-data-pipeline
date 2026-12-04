# Data quality report

Run 2026-12-04T05:31:36+00:00.

## Every application row accounted for

| | Rows |
|---|---:|
| Read from the ATS export | 958 |
| Loaded as applications | 931 |
| Duplicates merged | 23 |
| Set aside (errors) | 4 |
| **Check** | **✅ balanced** |

## Clean tables

| Table | Rows |
|---|---:|
| departments | 7 |
| locations | 4 |
| team | 14 |
| sources | 9 |
| jobs | 22 |
| candidates | 854 |
| applications | 931 |
| stage_events | 3028 |
| interviews | 333 |
| scorecards | 328 |
| offers | 123 |
| employees | 25 |

## Checks

| Severity | File | Check | Rows |
|---|---|---|---:|
| 🔴 error | ats_applications.csv | Application skipped | 4 |
| 🔴 error | ats_interviews.csv | Interview skipped | 3 |
| 🔴 error | ats_offers.csv | Offer skipped | 1 |
| 🔴 error | requisitions.xlsx | Requisition skipped | 1 |
| 🟡 warning | ats_applications.csv | Duplicate application for the same person and job, merged | 23 |
| 🟡 warning | ats_applications.csv | Email trimmed or lower-cased | 8 |
| 🟡 warning | ats_applications.csv | Stage date before application date, used application date | 15 |

Errors are set aside in `quarantined_rows.csv` with the reason. Warnings are kept and listed in `issues.csv`.
