import argparse
import os
from collections import Counter
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from people_counter import LineCounter, Tracker
from simulate import SyntheticDetector, walk_paths

FONT_PATH = "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc"
COLORS = {"in": "#05715f", "out": "#225eb2", "帯の中でふらつく": "#a85608", "線分の端の外を通る": "#8c3e84"}
PathByKind = dict[str, list[tuple[float, list[float]]]]


def classify_paths() -> tuple[PathByKind, Counter[str]]:
    tracker = Tracker(max_distance=24, max_missing=3)
    counter = LineCounter((20, 100), (200, 100), margin=6, tracker=tracker)
    detector = SyntheticDetector()
    paths: PathByKind = {kind: [] for kind in COLORS}
    counts: Counter[str] = Counter()
    for x, positions in walk_paths():
        events = [direction for y in positions for _, direction in counter.update(detector.detect((x, y)))]
        counts.update(events)
        if events:
            kind = events[0]
        else:
            kind = "帯の中でふらつく" if x <= 200 else "線分の端の外を通る"
        paths[kind].append((x, positions))
        for _ in range(tracker.max_missing + 1):
            counter.update(detector.detect(None))
    return paths, counts


def plot_point(x: float, y: float) -> tuple[float, float]:
    return 30 + x * 3.7, 144 + (y - 70) * 5


def draw_path(draw: ImageDraw.ImageDraw, x: float, positions: list[float], color: str) -> None:
    points = [plot_point(x, y) for y in positions]
    draw.line(points, fill=color, width=4)
    for px, py in points[:-1]:
        draw.ellipse((px - 4, py - 4, px + 4, py + 4), fill=color, outline="white")
    px, py = points[-1]
    dy = -12 if points[-2][1] < py else 12
    draw.polygon(((px, py), (px - 9, py + dy), (px + 9, py + dy)), fill=color)


def make_figure(out: Path, font_path: str) -> None:
    title_font = ImageFont.truetype(font_path, 33)
    label_font = ImageFont.truetype(font_path, 19)
    canvas = Image.new("RGB", (960, 536), "#f3f6fa")
    draw = ImageDraw.Draw(canvas)
    paths, counts = classify_paths()
    draw.text((28, 18), "入口ラインの通過判定", font=title_font, fill="#1b3042")
    draw.text((28, 68), "合成デモ全体の集計   " + f"in  {counts['in']} 件    out  {counts['out']} 件",
              font=label_font, fill="#314b61")
    draw.rounded_rectangle((28, 118, 932, 452), radius=14, fill="white", outline="#d5dfe9")
    draw.rectangle((*plot_point(20, 94), *plot_point(200, 106)), fill="#e0ebf3")
    draw.line((plot_point(20, 100), plot_point(200, 100)), fill="#293f51", width=4)
    for x in (20, 200):
        px, py = plot_point(x, 100)
        draw.ellipse((px - 5, py - 5, px + 5, py + 5), fill="#293f51")
    draw.text((485, 294), "入口ライン", font=label_font, fill="#293f51")
    draw.text((485, 245), "判定を保留する帯（±6）", font=label_font, fill="#314b61")

    # 元の座標を保ったまま重なりを避け、各判定から1軌跡を表示する。
    used: set[float] = set()
    for kind, color in COLORS.items():
        x, positions = next(path for path in paths[kind] if path[0] not in used)
        used.add(x)
        draw_path(draw, x, positions, color)
    for left, (kind, color) in zip((28, 174, 325, 602), COLORS.items()):
        draw.line((left, 491, left + 22, 491), fill=color, width=5)
        label = f"{kind} に計上" if kind in ("in", "out") else kind
        draw.text((left + 30, 478), label, font=label_font, fill="#1b3042")
    out.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(out, optimize=True)


def main() -> None:
    parser = argparse.ArgumentParser(description="合成デモの通過判定を README 用の画像にする")
    parser.add_argument("--out", type=Path, default=Path(__file__).parent / "docs/tracks.png")
    parser.add_argument("--font", default=os.environ.get("JP_FONT", FONT_PATH))
    args = parser.parse_args()
    try:
        make_figure(args.out, args.font)
    except OSError as error:
        parser.error(f"画像を作れません。フォントの指定と出力先を確認してください: {error}")


if __name__ == "__main__":
    main()
