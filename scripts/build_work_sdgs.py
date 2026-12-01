"""Classify publications into the 17 UN Sustainable Development Goals (SDG page).

Run once after upgrading; harvests keep it up to date afterwards:

    python scripts/build_work_sdgs.py --fetch-openalex   # first add OpenAlex SDG labels, then classify
    python scripts/build_work_sdgs.py                    # classify only (no OpenAlex calls)

--fetch-openalex looks up OpenAlex's SDG labels for works harvested before the harvester
kept them (50 works per request, roughly 1,000 requests for 50,000 works).
"""
from __future__ import annotations

import argparse
from pathlib import Path
import sys
import time

from sqlalchemy import func, select

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from app.database import SessionLocal, engine
from app.models import WorkSdg
from app.services.sdgs import SDG_BY_NUMBER, ensure_work_sdgs_table, fetch_openalex_sdg_labels, refresh_work_sdgs


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--fetch-openalex", action="store_true", help="Fetch OpenAlex SDG labels first.")
    parser.add_argument("--limit", type=int, default=0, help="Fetch labels for at most N records (testing).")
    args = parser.parse_args()

    ensure_work_sdgs_table(engine)
    session = SessionLocal()
    try:
        started = time.monotonic()
        if args.fetch_openalex:
            print("Fetching OpenAlex SDG labels for earlier-harvested works...")
            print("  ", fetch_openalex_sdg_labels(session, limit=args.limit or None))
        print("Classifying publications into SDGs...")
        counts = refresh_work_sdgs(session)
        print(
            f"  works: {counts['works']}, with at least one SDG: {counts['with_sdg']}\n"
            f"  goal assignments from OpenAlex labels: {counts['openalex']}, explicit 'SDG n' mentions: "
            f"{counts['explicit']}, keyword fallback: {counts['keywords']}"
        )
        print("\nPublications per goal:")
        rows = dict(
            session.execute(
                select(WorkSdg.sdg, func.count(func.distinct(WorkSdg.work_id))).group_by(WorkSdg.sdg)
            ).all()
        )
        for number, (title, _) in SDG_BY_NUMBER.items():
            print(f"  SDG {number:>2} {title:<42} {rows.get(number, 0):>7}")
        print(f"\nDone in {time.monotonic() - started:.0f}s. The SDG page reads these results straight away.")
    finally:
        session.close()


if __name__ == "__main__":
    main()
