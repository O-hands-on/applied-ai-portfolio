from contextlib import contextmanager
import csv
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
import sqlite3
from typing import Callable, Iterator
from uuid import uuid4

from people_counter import Direction


@dataclass(frozen=True)
class Event:
    event_id: str
    timestamp: str
    camera: str
    direction: Direction
    track_id: int


@contextmanager
def open_events(path: Path) -> Iterator[sqlite3.Connection]:
    connection = sqlite3.connect(path)
    try:
        with connection:
            connection.execute("""
                CREATE TABLE IF NOT EXISTS events (
                    event_id TEXT PRIMARY KEY,
                    timestamp TEXT NOT NULL,
                    camera TEXT NOT NULL,
                    direction TEXT NOT NULL CHECK (direction IN ('in', 'out')),
                    track_id INTEGER NOT NULL,
                    sent INTEGER NOT NULL DEFAULT 0 CHECK (sent IN (0, 1))
                )
            """)
            yield connection
    finally:
        connection.close()


def record(connection: sqlite3.Connection, timestamp: datetime, camera: str, direction: Direction,
           track_id: int) -> None:
    if timestamp.utcoffset() is None:
        raise ValueError("タイムゾーン付きの時刻を指定してください")
    utc_time = timestamp.astimezone(timezone.utc).isoformat(timespec="microseconds")
    connection.execute(
        "INSERT INTO events(event_id, timestamp, camera, direction, track_id) VALUES (?, ?, ?, ?, ?)",
        (uuid4().hex, utc_time, camera, direction, track_id),
    )


def write_hourly(connection: sqlite3.Connection, destination: Path) -> None:
    rows = connection.execute("""
        SELECT substr(timestamp, 1, 13) || ':00:00+00:00' AS hour_utc, camera,
               SUM(direction = 'in'), SUM(direction = 'out')
        FROM events GROUP BY hour_utc, camera ORDER BY hour_utc, camera
    """)
    with destination.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.writer(stream)
        writer.writerow(("hour_utc", "camera", "in", "out"))
        writer.writerows(rows)


def sync_pending(connection: sqlite3.Connection, send: Callable[[tuple[Event, ...]], bool],
                 batch_size: int = 100) -> int:
    if batch_size <= 0:
        raise ValueError("送信件数は正にしてください")
    rows = connection.execute("""
        SELECT event_id, timestamp, camera, direction, track_id
        FROM events WHERE sent = 0 ORDER BY timestamp, event_id LIMIT ?
    """, (batch_size,))
    events = tuple(Event(*row) for row in rows)
    if not events or not send(events):
        return 0
    connection.executemany("UPDATE events SET sent = 1 WHERE event_id = ? AND sent = 0",
                           ((event.event_id,) for event in events))
    return len(events)
