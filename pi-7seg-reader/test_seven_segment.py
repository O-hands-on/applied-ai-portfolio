import csv
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
import subprocess
import sys

import cv2
import pytest

from display_log import DOWNLOADED, DisplayLog, Majority, prune_downloaded
from make_samples import CELL_WIDTH, DIGITS, SAMPLE_ROI, SAMPLE_VALUES, render
from seven_segment import read_display, read_image

HERE = Path(__file__).resolve().parent


def test_generated_sample_files_cover_all_digits(tmp_path: Path) -> None:
    subprocess.run([sys.executable, str(HERE / "make_samples.py"), "--out", str(tmp_path)], check=True)
    for index, expected in enumerate(SAMPLE_VALUES):
        image = read_image(tmp_path / f"display-{index:02}.png")
        assert read_display(image, SAMPLE_ROI, DIGITS) == expected.strip()


@pytest.mark.parametrize("value", ("-1.2", "0123", "9876", "42"))
@pytest.mark.parametrize("tilt", (-1.5, 1.5))
def test_noise_tilt_and_low_brightness(value: str, tilt: float) -> None:
    image = render(value, noise=10, tilt=tilt, brightness=0.58, seed=91)
    assert read_display(image, SAMPLE_ROI, DIGITS) == value


def test_unlit_and_invalid_patterns() -> None:
    assert read_display(render(""), SAMPLE_ROI, DIGITS) is None
    assert read_display(render("1 2"), SAMPLE_ROI, DIGITS) is None
    assert read_display(render("1.2.3"), SAMPLE_ROI, DIGITS) is None
    assert read_display(render("--1"), SAMPLE_ROI, DIGITS) is None
    image = render("1")
    x, y, _, height = SAMPLE_ROI
    x += 3 * CELL_WIDTH
    # 「1」に中央の横棒だけを加えると、どの数字にも対応しない。
    cv2.line(image, (x + 18, y + height // 2), (x + 38, y + height // 2), (235, 235, 235), 10)
    assert read_display(image, SAMPLE_ROI, DIGITS) is None


def test_majority_requires_full_window_and_more_than_half() -> None:
    majority = Majority()
    readings = ["12", "12", None, "13", "12", "13", None, "13"]
    assert [majority.update(value) for value in readings] == [None, None, None, None, "12", None, None, "13"]
    tied = Majority(4)
    assert [tied.update(value) for value in ("1", "2", "1", "2")] == [None] * 4
    assert majority.update(None) is None


def test_change_heartbeat_and_day_boundary(tmp_path: Path) -> None:
    start = datetime(2025, 1, 1, 23, 59, 56, tzinfo=timezone.utc)
    log = DisplayLog(tmp_path, heartbeat=timedelta(seconds=4))
    image = render("12")
    assert log.observe(start, None, image) is None
    assert log.observe(start, "12", image) == "変化"
    assert log.observe(start + timedelta(seconds=2), "12", image) is None
    assert log.observe(start + timedelta(seconds=3), None, image) is None
    assert log.observe(start + timedelta(seconds=4), "12", image) == "heartbeat"
    second_day = tmp_path / "2025-01-02"
    marker = second_day / DOWNLOADED
    marker.write_text("", encoding="utf-8")
    assert log.observe(start + timedelta(seconds=5), "13", render("13")) == "変化"
    assert not marker.exists()

    days = [tmp_path / "2025-01-01", second_day]
    rows = []
    for day in days:
        with (day / "events.csv").open(newline="", encoding="utf-8") as stream:
            rows.extend(list(csv.DictReader(stream)))
    assert [row["event"] for row in rows] == ["変化", "heartbeat", "変化"]
    assert rows[1]["image"] == ""
    assert read_display(read_image(days[0] / rows[0]["image"]), SAMPLE_ROI, DIGITS) == "12"
    assert read_display(read_image(days[1] / rows[2]["image"]), SAMPLE_ROI, DIGITS) == "13"
    assert len(list(second_day.glob("*.png"))) == 1


def test_retention_removes_only_downloaded_and_expired_days(tmp_path: Path) -> None:
    expired, pending, current, unrelated = (tmp_path / name for name in
                                           ("2025-01-01", "2025-01-02", "2025-01-03", "notes"))
    for directory in (expired, pending, current, unrelated):
        directory.mkdir()
        (directory / "events.csv").write_text("合成データ", encoding="utf-8")
    for directory in (expired, current, unrelated):
        (directory / DOWNLOADED).write_text("", encoding="utf-8")
    today = date(2025, 1, 10)
    assert prune_downloaded(tmp_path, today, 7) == [expired]
    assert expired.exists()
    assert prune_downloaded(tmp_path, today, 7, dry_run=False) == [expired]
    assert not expired.exists()
    assert all(directory.is_dir() for directory in (pending, current, unrelated))


def test_read_and_demo_clis(tmp_path: Path) -> None:
    subprocess.run([sys.executable, str(HERE / "make_samples.py"), "--out", str(tmp_path)], check=True)
    run = subprocess.run([
        sys.executable, str(HERE / "read.py"), str(tmp_path / "display-03.png"), "--roi",
        ",".join(map(str, SAMPLE_ROI)), "--digits", str(DIGITS),
    ], check=True, capture_output=True, text=True)
    assert run.stdout.strip() == "-1.2"
    events = tmp_path / "events"
    subprocess.run([sys.executable, str(HERE / "demo.py"), "--out", str(events)], check=True)
    day = events / "2025-01-01"
    with (day / "events.csv").open(newline="", encoding="utf-8") as stream:
        rows = list(csv.DictReader(stream))
    changes = [row for row in rows if row["event"] == "変化"]
    assert [row["value"] for row in changes] == ["12.3", "-4.2"]
    assert any(row["event"] == "heartbeat" for row in rows)
    for row in changes:
        assert read_display(read_image(day / row["image"]), SAMPLE_ROI, DIGITS) == row["value"]
