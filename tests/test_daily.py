"""What the daily job decides to do, with the slow steps replaced by stand-ins that write down their calls."""

from datetime import UTC, date, datetime, timedelta

import pytest

from maphist import build, daily, export, geofabrik, pipeline, store, years

NEWEST = (5000, datetime(2026, 12, 14, 21, 21, tzinfo=UTC))


@pytest.fixture
def calls(monkeypatch, tmp_path):
    done = []
    monkeypatch.setattr(pipeline, "HISTORY", tmp_path / "history.duckdb")
    monkeypatch.setattr(pipeline, "SNAPSHOTS", tmp_path / "snapshots")
    monkeypatch.setattr(pipeline, "first_copy", lambda: date(2026, 10, 1))
    monkeypatch.setattr(pipeline, "newest_copy_in_history", lambda: date(2026, 12, 14))
    monkeypatch.setattr(pipeline, "last_check", lambda: None)

    def start(day):
        done.append(("start", day))
        pipeline.HISTORY.touch()

    def stand_in(name, result=None):
        return lambda *args: done.append((name, *args)) or result

    monkeypatch.setattr(pipeline, "start", start)
    monkeypatch.setattr(pipeline, "started", lambda: pipeline.HISTORY.exists())
    monkeypatch.setattr(pipeline, "update", stand_in("update", 0))
    monkeypatch.setattr(pipeline, "check", stand_in("check", {"differences": 0}))
    monkeypatch.setattr(build, "build", stand_in("build"))
    monkeypatch.setattr(years, "count_missing", stand_in("years", []))
    monkeypatch.setattr(export, "export", stand_in("export"))
    return done


def names(calls):
    return [call[0] for call in calls]


def test_with_no_history_it_starts_from_the_first_copy_and_does_everything(calls):
    assert daily.run() == 0
    assert calls[0] == ("start", date(2026, 10, 1))
    assert names(calls) == ["start", "update", "check", "build", "years", "export"]
    assert calls[-2] == ("years", daily.YEARS_BUDGET)


def test_a_history_too_far_behind_is_started_again(calls, monkeypatch):
    pipeline.HISTORY.touch()
    answers = iter([store.GapError("Geofabrik no longer has change file 4927"), None])

    def update():
        calls.append(("update",))
        if error := next(answers):
            raise error

    monkeypatch.setattr(pipeline, "update", update)
    daily.bring_up_to_date()
    assert names(calls) == ["update", "start", "update"]


def test_the_check_runs_once_a_week(calls, monkeypatch):
    pipeline.HISTORY.touch()
    monkeypatch.setattr(pipeline, "last_check", lambda: datetime.now(UTC) - timedelta(days=2))
    daily.check_if_due()
    assert calls == []
    monkeypatch.setattr(pipeline, "last_check", lambda: datetime.now(UTC) - timedelta(days=7))
    daily.check_if_due()
    assert calls == [("check", date(2026, 12, 14))]


def test_a_history_that_differs_from_the_copy_turns_the_run_red(calls, monkeypatch):
    pipeline.HISTORY.touch()
    monkeypatch.setattr(pipeline, "check", lambda day: {"differences": 3})
    assert daily.run() == 1
    assert names(calls) == ["update", "build", "years", "export"]


def test_the_page_is_built_without_geofabrik_but_not_without_its_tests(calls, monkeypatch):
    pipeline.HISTORY.touch()

    def down():
        raise RuntimeError("GET https://download.geofabrik.de/... failed: timed out")

    def failing(*args):
        raise RuntimeError("dbt test failed")

    monkeypatch.setattr(pipeline, "update", down)
    monkeypatch.setattr(build, "build", failing)
    assert daily.run() == 1
    # Counting a copy of 1 January needs the provinces the build makes.
    assert names(calls) == ["check"]


def test_the_page_is_built_even_if_a_copy_of_1_january_cannot_be_counted(calls, monkeypatch):
    pipeline.HISTORY.touch()

    def slow(budget):
        raise RuntimeError("the download stopped at 120 of 303 MB; running again goes on")

    monkeypatch.setattr(years, "count_missing", slow)
    assert daily.run() == 1
    assert names(calls) == ["update", "check", "build", "export"]


def test_the_first_copy_is_the_oldest_one_its_change_files_follow(monkeypatch):
    monkeypatch.setattr(geofabrik, "latest", lambda: NEWEST)
    monkeypatch.setattr(geofabrik, "copies", lambda: [date(2014, 1, 1), date(2026, 10, 1), date(2026, 11, 1)])
    # Geofabrik keeps the change files from 4868 on.
    monkeypatch.setattr(pipeline, "has_change_file", lambda sequence: sequence >= 4868)
    assert pipeline.first_copy() == date(2026, 10, 1)
