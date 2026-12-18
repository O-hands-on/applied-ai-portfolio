import csv
from datetime import datetime, timedelta, timezone
from pathlib import Path
import subprocess
import sys

import pytest

from event_store import Event, open_events, record, sync_pending, write_hourly
from people_counter import Detection, Direction, LineCounter, Tracker

HERE = Path(__file__).resolve().parent


def box(x: float, y: float) -> Detection:
    return Detection(x - 2, y - 3, 4, 6)


def follow(xs: list[float], ys: list[float], margin: float = 5) -> list[tuple[int, Direction]]:
    counter = LineCounter((0, 0), (100, 0), margin, Tracker(max_distance=35))
    return [event for x, y in zip(xs, ys) for event in counter.update([box(x, y)])]


def test_direction_and_consecutive_crossings() -> None:
    assert follow([50] * 9, [-15, -4, 0, 3, 9, 12, 3, -4, -9]) == [(1, "in"), (1, "out")]


def test_margin_and_exact_line_points() -> None:
    assert follow([40] * 7, [-12, -2, 0, 2, -3, 4, -11]) == []
    assert follow([40] * 6, [-12, 0, 0, 0, 0, -12], margin=0) == []
    assert follow([40] * 6, [0, 0, 8, 0, 0, -9], margin=0) == [(1, "out")]
    assert follow([40] * 3, [-12, 0, 0], margin=0) == []


def test_crossing_beyond_endpoint_even_if_later_inside() -> None:
    assert follow([110, 110, 115, 95], [-12, -2, 2, 14]) == []
    assert follow([100, 100, 100], [-12, 0, 12]) == [(1, "in")]


def test_tracker_keeps_identity_then_assigns_new_id() -> None:
    tracker = Tracker(max_distance=12, max_missing=1)
    assert tracker.update([box(0, 0), box(20, 0)]) == {1: (0, 0), 2: (20, 0)}
    assert tracker.update([box(19, 0), box(1, 0)]) == {1: (1, 0), 2: (19, 0)}
    assert tracker.update([box(20, 0)]) == {2: (20, 0)}
    assert tracker.update([box(2, 0)]) == {1: (2, 0)}
    tracker.update([])
    tracker.update([])
    assert tracker.update([box(2, 0)]) == {3: (2, 0)}


def test_new_track_does_not_inherit_crossing_state() -> None:
    counter = LineCounter((0, 0), (100, 0), 5, Tracker(max_missing=0))
    assert counter.update([box(50, -10)]) == []
    assert counter.update([]) == []
    assert counter.update([box(50, 10)]) == []


def test_hourly_csv_uses_utc_and_keeps_cameras_separate(tmp_path: Path) -> None:
    timestamp = datetime(2025, 1, 1, 9, 59, tzinfo=timezone(timedelta(hours=9)))
    csv_path = tmp_path / "hourly.csv"
    with open_events(tmp_path / "events.db") as db:
        record(db, timestamp, "door-a", "in", 1)
        record(db, timestamp, "door-a", "out", 2)
        record(db, timestamp, "door-b", "out", 1)
        record(db, timestamp + timedelta(minutes=1), "door-a", "in", 3)
        write_hourly(db, csv_path)
    with csv_path.open(newline="", encoding="utf-8") as stream:
        assert list(csv.reader(stream)) == [
            ["hour_utc", "camera", "in", "out"],
            ["2025-01-01T00:00:00+00:00", "door-a", "1", "1"],
            ["2025-01-01T00:00:00+00:00", "door-b", "0", "1"],
            ["2025-01-01T01:00:00+00:00", "door-a", "1", "0"],
        ]


def test_sync_retries_same_event_ids_after_failure(tmp_path: Path) -> None:
    database = tmp_path / "events.db"
    calls: list[tuple[Event, ...]] = []

    def rejected(batch: tuple[Event, ...]) -> bool:
        calls.append(batch)
        return False

    def offline(batch: tuple[Event, ...]) -> bool:
        calls.append(batch)
        raise ConnectionError("送信先に接続できません")

    def accepted(batch: tuple[Event, ...]) -> bool:
        calls.append(batch)
        return True

    with open_events(database) as db:
        record(db, datetime(2025, 1, 1, tzinfo=timezone.utc), "door", "in", 1)
    with open_events(database) as db:
        assert sync_pending(db, rejected) == 0
        with pytest.raises(ConnectionError):
            sync_pending(db, offline)
    with open_events(database) as db:
        assert sync_pending(db, accepted) == 1
    with open_events(database) as db:
        assert sync_pending(db, accepted) == 0
    assert len(calls) == 3
    assert calls[0] == calls[1] == calls[2]


def test_demo_cli(tmp_path: Path) -> None:
    database, report = tmp_path / "demo.db", tmp_path / "hourly.csv"
    subprocess.run([sys.executable, str(HERE / "simulate.py"), "--out", str(database)], check=True)
    subprocess.run([sys.executable, str(HERE / "report.py"), str(database), "--csv", str(report)], check=True)
    with report.open(newline="", encoding="utf-8") as stream:
        rows = list(csv.DictReader(stream))
    assert len(rows) >= 2
    assert sum(int(row["in"]) for row in rows) == 24
    assert sum(int(row["out"]) for row in rows) == 12
