import argparse
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Iterator

from event_store import open_events, record
from people_counter import Detection, LineCounter, Tracker


class SyntheticDetector:
    def detect(self, frame: object) -> list[Detection]:
        if frame is None:
            return []
        if not isinstance(frame, tuple) or len(frame) != 2:
            raise ValueError("合成フレームは重心座標の組で指定してください")
        x, y = frame
        return [Detection(x - 8, y - 16, 16, 32)]


def walk_paths() -> Iterator[tuple[float, list[float]]]:
    crossing = [74, 85, 94, 99, 100, 103, 112, 127]
    for index in range(36):
        x = 45 + index % 6 * 18
        yield x, crossing if index % 3 else list(reversed(crossing))
        if index % 9 == 0:
            yield x, [80, 93, 98, 100, 102, 99, 104, 96, 81]
            yield 230, crossing


def simulate(path: Path) -> int:
    if path.exists():
        raise FileExistsError(f"出力先がすでにあります。別のパスを指定してください: {path}")
    tracker = Tracker(max_distance=24, max_missing=3)
    counter = LineCounter((20, 100), (200, 100), margin=6, tracker=tracker)
    detector = SyntheticDetector()
    start = datetime(2025, 1, 1, 9, tzinfo=timezone.utc)
    count = 0
    with open_events(path) as connection:
        for index, (x, positions) in enumerate(walk_paths()):
            for frame, y in enumerate(positions):
                timestamp = start + timedelta(minutes=3 * index, milliseconds=100 * frame)
                for track_id, direction in counter.update(detector.detect((x, y))):
                    record(connection, timestamp, "entrance-demo", direction, track_id)
                    count += 1
            for _ in range(tracker.max_missing + 1):
                counter.update(detector.detect(None))
    return count


def main() -> None:
    parser = argparse.ArgumentParser(description="合成の歩行者から通過イベントを作る")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    try:
        count = simulate(args.out)
    except OSError as error:
        parser.error(str(error))
    print(f"{count} 件の通過を記録しました")


if __name__ == "__main__":
    main()
