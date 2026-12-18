import argparse
from collections import deque
from datetime import datetime, timedelta, timezone
from pathlib import Path

from display_log import DisplayLog, Majority
from make_samples import DIGITS, SAMPLE_ROI, render
from seven_segment import Image, read_display


def run_demo(out: Path) -> None:
    majority = Majority()
    log = DisplayLog(out, heartbeat=timedelta(seconds=5))
    start = datetime(2025, 1, 1, 9, tzinfo=timezone.utc)
    sequence = ["12.3"] * 12 + ["-4.2"] * 12
    recent: deque[tuple[str | None, Image]] = deque(maxlen=majority.size)
    for index, value in enumerate(sequence):
        if index in {6, 17}:
            value = ""
        image = render(value, noise=8, tilt=0.8, brightness=0.8, seed=index)
        reading = read_display(image, SAMPLE_ROI, DIGITS)
        recent.append((reading, image))
        stable = majority.update(reading)
        evidence = next((frame for candidate, frame in reversed(recent) if candidate == stable), image)
        log.observe(start + timedelta(seconds=index), stable, evidence)


def main() -> None:
    parser = argparse.ArgumentParser(description="架空の表示画像列から日別の記録を作る")
    parser.add_argument("--out", type=Path, default=Path("events"))
    args = parser.parse_args()
    run_demo(args.out)
    print(f"{args.out} に日別の記録を保存しました")


if __name__ == "__main__":
    main()
