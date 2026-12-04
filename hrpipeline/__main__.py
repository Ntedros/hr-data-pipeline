"""Command line.

python -m hrpipeline generate                       # make sample exports in data/raw
python -m hrpipeline run --dry-run                  # clean and check, write reports, no database
python -m hrpipeline run                            # ...and load into $DATABASE_URL
python -m hrpipeline run --db postgresql://...      # or a database you name
"""

from __future__ import annotations

import argparse
import os
import sys
from datetime import date
from pathlib import Path

from hrpipeline.generate import generate
from hrpipeline.report import write_reports
from hrpipeline.transform import transform


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="hrpipeline", description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    g = sub.add_parser("generate", help="make realistic, messy sample exports")
    g.add_argument("--out", type=Path, default=Path("data/raw"))
    g.add_argument("--seed", type=int, default=7)
    g.add_argument("--today", type=date.fromisoformat, default=None, help="pretend today is this date (YYYY-MM-DD)")
    r = sub.add_parser("run", help="clean, check and load the exports")
    r.add_argument("--raw", type=Path, default=Path("data/raw"))
    r.add_argument("--reports", type=Path, default=Path("reports"))
    r.add_argument("--db", default=os.environ.get("DATABASE_URL"), help="PostgreSQL connection string")
    r.add_argument("--dry-run", action="store_true", help="don't touch the database")
    r.add_argument(
        "--max-error-rate",
        type=float,
        default=0.05,
        help="stop before loading if more than this share of application rows are errors",
    )
    args = ap.parse_args(argv)

    if args.cmd == "generate":
        counts = generate(args.out, seed=args.seed, today=args.today)
        print("Wrote sample exports to", args.out, counts)
        return 0

    try:
        result = transform(args.raw)
    except FileNotFoundError as exc:
        print(f"Error: {exc}. Run `python -m hrpipeline generate` first, or point --raw at your exports.")
        return 2

    apps_in = max(result.rows_in.get("ats_applications.csv", 0), 1)
    app_errors = sum(1 for q in result.quarantined if q["file"] == "ats_applications.csv")
    rate = app_errors / apps_in
    loaded = None
    if rate > args.max_error_rate:
        write_reports(result, args.reports)
        print(
            f"Stopped: {rate:.1%} of application rows have errors (limit {args.max_error_rate:.0%}). "
            f"Nothing was loaded. See {args.reports}/data_quality.md"
        )
        return 1
    if not args.dry_run:
        if not args.db:
            print("Error: no database. Set DATABASE_URL, pass --db, or use --dry-run.")
            return 2
        from hrpipeline.load import load  # imported here so --dry-run works without a database driver

        loaded = load(result, args.db)
    summary = write_reports(result, args.reports, loaded)
    print(f"{summary['errors']} errors (set aside), {summary['warnings']} warnings (fixed or noted).")
    print("Loaded:" if loaded else "Clean (dry run, not loaded):", loaded or result.counts())
    print(f"Reports in {args.reports}/")
    return 0


if __name__ == "__main__":
    sys.exit(main())
