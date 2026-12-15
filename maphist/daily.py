"""One run of the daily job.

1. Bring the history up to date. With no history, or one so far behind that Geofabrik has dropped the
   change files it needs, start again from the oldest full copy that can still be brought up to date.
2. Once a week, compare the history with Geofabrik's newest full copy.
3. Build the dbt models and run their tests.
4. Count the full copies of 1 January not counted yet: all of them on the first run, spread over the
   first few runs if Geofabrik is slow, then one a year.
5. Write the page's numbers, only if every test passed.

A failed step does not stop the ones that can go on without it: if Geofabrik is down, the page is still
built from the history as it was. The run reports a failure at the end.
"""

import logging
import time
import traceback
from datetime import UTC, datetime, timedelta

from maphist import build, export, pipeline, store, years

log = logging.getLogger("maphist")
CHECK_EVERY = timedelta(days=6)  # a week, give or take a late run
# No copy of 1 January is started after this long, so the first runs stay well inside the job's time limit.
YEARS_BUDGET = timedelta(minutes=15)


def bring_up_to_date() -> None:
    if pipeline.started():
        try:
            pipeline.update()
            return
        except store.GapError as error:
            log.warning("%s: starting again", error)
    # Also a start that broke off half way: it leaves a file with no full copy in it.
    pipeline.HISTORY.unlink(missing_ok=True)
    day = pipeline.first_copy()
    try:
        pipeline.start(day)
    finally:
        pipeline.drop_copy(day)
    pipeline.update()


def check_if_due() -> None:
    last = pipeline.last_check()
    if last and datetime.now(UTC) - last < CHECK_EVERY:
        log.info("last checked %s: not due", f"{last:%Y-%m-%d}")
        return
    day = pipeline.newest_copy_in_history()
    try:
        row = pipeline.check(day)
    finally:
        pipeline.drop_copy(day)
    if row["differences"]:
        raise RuntimeError(f"the history differs from the copy of {day} in {row['differences']} objects")


def run() -> int:
    """Returns 1 if a step failed, even when the page could be built."""
    failed = []

    def step(name, action) -> bool:
        began = time.monotonic()
        try:
            action()
        except Exception:
            log.error("%s failed:\n%s", name, traceback.format_exc())
            failed.append(name)
            return False
        log.info("%s done in %.0f s", name, time.monotonic() - began)
        return True

    step("update", bring_up_to_date)
    if pipeline.started():
        step("check", check_if_due)
        if step("build", lambda: build.build(pipeline.HISTORY)):
            step("years", lambda: years.count_missing(YEARS_BUDGET))
            step("export", lambda: export.export(pipeline.HISTORY, pipeline.PUBLISHED))
    if failed:
        log.error("failed: %s", ", ".join(failed))
    return 1 if failed else 0
