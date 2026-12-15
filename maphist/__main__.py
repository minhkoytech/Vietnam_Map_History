"""Build and check the history of the map of Vietnam.

    python -m maphist start 2026-10-01   start the history from Geofabrik's full copy of that day
    python -m maphist update             put in every change file published since, in order
    python -m maphist check 2026-11-01   compare the history with the full copy of that day
    python -m maphist build              build the dbt models on the history and run their tests
    python -m maphist years              count each full copy of 1 January since 2014 not counted yet
    python -m maphist export             write the page's numbers into site/data.json
    python -m maphist daily              all of it, as the daily job runs it: update, check once a week,
                                         build, years, export; starts the history if there is none

Change files are kept under data/raw/changes once read, because Geofabrik drops them after about four
months, and with them the history can be built again from its first full copy.
"""

import argparse
import logging
import sys
from datetime import date

from maphist import build, daily, export, pipeline, years


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m maphist", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("start").add_argument("day", type=date.fromisoformat)
    commands.add_parser("update").add_argument("--until", type=int)
    commands.add_parser("check").add_argument("day", type=date.fromisoformat)
    commands.add_parser("build")
    commands.add_parser("years")
    commands.add_parser("export")
    commands.add_parser("daily")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s", datefmt="%H:%M:%S")
    if args.command == "start":
        pipeline.start(args.day)
    elif args.command == "update":
        pipeline.update(args.until)
    elif args.command == "check":
        return 1 if pipeline.check(args.day)["differences"] else 0
    elif args.command == "build":
        build.build(pipeline.HISTORY)
    elif args.command == "years":
        years.count_missing()
    elif args.command == "export":
        export.export(pipeline.HISTORY, pipeline.PUBLISHED)
    else:
        return daily.run()
    return 0


if __name__ == "__main__":
    sys.exit(main())
