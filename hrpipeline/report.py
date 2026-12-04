"""Data quality report: what came in, what was loaded, what was fixed and what was set aside."""

from __future__ import annotations

import csv
import json
from collections import Counter
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path

from hrpipeline.transform import Result


def write_reports(result: Result, out: Path, loaded: dict | None = None) -> dict:
    out.mkdir(parents=True, exist_ok=True)
    errors = [i for i in result.issues if i.severity == "error"]
    warnings = [i for i in result.issues if i.severity == "warning"]
    by_check = Counter((i.severity, i.file, i.message.split(":")[0]) for i in result.issues)
    summary = {
        "run_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "rows_in": dict(result.rows_in),
        "clean": result.counts(),
        "loaded": loaded,
        "errors": len(errors),
        "warnings": len(warnings),
        "quarantined": len(result.quarantined),
    }
    (out / "summary.json").write_text(json.dumps(summary, indent=2, default=str) + "\n")

    with open(out / "issues.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["severity", "file", "row", "field", "message", "value"])
        w.writeheader()
        for i in sorted(result.issues, key=lambda x: (x.severity, x.file, x.row)):
            w.writerow({k: v for k, v in asdict(i).items()})

    if result.quarantined:
        keys = list(dict.fromkeys(k for row in result.quarantined for k in row))
        with open(out / "quarantined_rows.csv", "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=keys)
            w.writeheader()
            w.writerows(result.quarantined)

    apps_in = result.rows_in.get("ats_applications.csv", 0)
    merged = result.rows_in.get("merged_duplicates", 0)
    app_quarantined = sum(1 for q in result.quarantined if q["file"] == "ats_applications.csv")
    balanced = apps_in == len(result.applications) + merged + app_quarantined
    lines = [
        "# Data quality report",
        "",
        f"Run {summary['run_at']}.",
        "",
        "## Every application row accounted for",
        "",
        "| | Rows |",
        "|---|---:|",
        f"| Read from the ATS export | {apps_in} |",
        f"| Loaded as applications | {len(result.applications)} |",
        f"| Duplicates merged | {merged} |",
        f"| Set aside (errors) | {app_quarantined} |",
        f"| **Check** | **{'✅ balanced' if balanced else '❌ does not balance'}** |",
        "",
        "## Clean tables",
        "",
        "| Table | Rows |",
        "|---|---:|",
        *[f"| {k} | {v} |" for k, v in result.counts().items()],
        "",
        "## Checks",
        "",
        "| Severity | File | Check | Rows |",
        "|---|---|---|---:|",
        *[
            f"| {'🔴 error' if s == 'error' else '🟡 warning'} | {f} | {m} | {n} |"
            for (s, f, m), n in sorted(by_check.items())
        ],
        "",
        "Errors are set aside in `quarantined_rows.csv` with the reason. Warnings are kept and listed in `issues.csv`.",
        "",
    ]
    (out / "data_quality.md").write_text("\n".join(lines))
    return summary
