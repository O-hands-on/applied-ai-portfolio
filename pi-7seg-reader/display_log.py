from collections import Counter, deque
import csv
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from shutil import rmtree
from typing import Literal
from uuid import uuid4

import cv2

from seven_segment import Image

EventKind = Literal["変化", "heartbeat"]
DOWNLOADED = "downloaded.ok"


class Majority:
    def __init__(self, size: int = 5) -> None:
        if size <= 0:
            raise ValueError("多数決の回数は正にしてください")
        self.values: deque[str | None] = deque(maxlen=size)
        self.size = size

    def update(self, value: str | None) -> str | None:
        self.values.append(value)
        if len(self.values) < self.size:
            return None
        for candidate, count in Counter(self.values).items():
            if candidate is not None and count > self.size // 2:
                return candidate
        return None


class DisplayLog:
    def __init__(self, root: Path, heartbeat: timedelta) -> None:
        if heartbeat <= timedelta(0):
            raise ValueError("heartbeat の間隔は正にしてください")
        self.root = root
        self.heartbeat = heartbeat
        self.last_input: datetime | None = None
        self.last_event: datetime | None = None
        self.last_value: str | None = None

    def observe(self, timestamp: datetime, value: str | None, image: Image) -> EventKind | None:
        if timestamp.utcoffset() is None:
            raise ValueError("タイムゾーン付きの時刻を指定してください")
        now = timestamp.astimezone(timezone.utc)
        if self.last_input is not None and now < self.last_input:
            raise ValueError("時刻順にフレームを渡してください")
        if value is None:
            self.last_input = now
            return None
        kind: EventKind
        if value != self.last_value:
            kind = "変化"
        elif self.last_event is not None and now - self.last_event >= self.heartbeat:
            kind = "heartbeat"
        else:
            self.last_input = now
            return None

        day = self.root / now.date().isoformat()
        day.mkdir(parents=True, exist_ok=True)
        # 再追記した日は、以前の取得済み印を無効にする。
        (day / DOWNLOADED).unlink(missing_ok=True)
        image_name = ""
        if kind == "変化":
            image_name = f"{now:%H%M%S_%f}-{uuid4().hex}.png"
            ok, encoded = cv2.imencode(".png", image)
            if not ok:
                raise ValueError("変化時の画像を保存できません")
            (day / image_name).write_bytes(encoded.tobytes())
        path = day / "events.csv"
        new_file = not path.exists() or path.stat().st_size == 0
        with path.open("a", newline="", encoding="utf-8") as stream:
            writer = csv.writer(stream)
            if new_file:
                writer.writerow(("timestamp_utc", "event", "value", "image"))
            writer.writerow((now.isoformat(), kind, value, image_name))
        self.last_input, self.last_event, self.last_value = now, now, value
        return kind


def prune_downloaded(root: Path, today: date, keep_days: int, *, dry_run: bool = True) -> list[Path]:
    if keep_days < 0:
        raise ValueError("保存日数は 0 以上にしてください")
    if not root.exists():
        return []
    removed = []
    for directory in sorted(root.iterdir()):
        if directory.is_symlink() or not directory.is_dir():
            continue
        try:
            day = date.fromisoformat(directory.name)
        except ValueError:
            continue
        if directory.name != day.isoformat() or (today - day).days <= keep_days:
            continue
        marker = directory / DOWNLOADED
        if marker.is_symlink() or not marker.is_file():
            continue
        if not dry_run:
            rmtree(directory)
        removed.append(directory)
    return removed
