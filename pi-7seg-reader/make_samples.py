import argparse
from pathlib import Path

import cv2
import numpy as np

from seven_segment import Image, PATTERNS, ROI

DIGITS = 4
CELL_WIDTH = 62
CELL_HEIGHT = 104
SAMPLE_ROI: ROI = (12, 12, DIGITS * CELL_WIDTH, CELL_HEIGHT)
SAMPLE_VALUES = ("0123", "4567", "8901", "-1.2", " 7.5", "42", "99.99")
SEGMENTS = {
    "a": ((0.28, 0.16), (0.61, 0.16)),
    "b": ((0.70, 0.23), (0.70, 0.41)),
    "c": ((0.70, 0.57), (0.70, 0.75)),
    "d": ((0.28, 0.84), (0.61, 0.84)),
    "e": ((0.19, 0.57), (0.19, 0.75)),
    "f": ((0.19, 0.23), (0.19, 0.41)),
    "g": ((0.28, 0.50), (0.61, 0.50)),
}


def render(value: str, *, noise: float = 0, tilt: float = 0,
           brightness: float = 1, seed: int = 0) -> Image:
    cells: list[str] = []
    for character in value:
        if character == "." and cells and cells[-1].isdigit():
            cells[-1] += "."
        elif character in PATTERNS:
            cells.append(character)
        else:
            raise ValueError(f"描画できない文字です: {character}")
    if len(cells) > DIGITS:
        raise ValueError("サンプルは 4 桁までです")
    cells = [" "] * (DIGITS - len(cells)) + cells

    x, y, width, height = SAMPLE_ROI
    gray = np.full((height + y * 2, width + x * 2), 16, dtype=np.uint8)
    for index, cell in enumerate(cells):
        offset = x + index * CELL_WIDTH
        for segment in PATTERNS[cell[0]]:
            start, end = SEGMENTS[segment]
            cv2.line(gray, (offset + round(start[0] * CELL_WIDTH), y + round(start[1] * height)),
                     (offset + round(end[0] * CELL_WIDTH), y + round(end[1] * height)), 232, 10,
                     cv2.LINE_AA)
        if cell.endswith("."):
            cv2.circle(gray, (offset + round(0.88 * CELL_WIDTH), y + round(0.855 * height)),
                       6, 232, -1, cv2.LINE_AA)

    if tilt:
        center = (gray.shape[1] / 2, gray.shape[0] / 2)
        matrix = cv2.getRotationMatrix2D(center, tilt, 1)
        gray = cv2.warpAffine(gray, matrix, (gray.shape[1], gray.shape[0]), borderValue=16)
    rng = np.random.default_rng(seed)
    gradient = np.linspace(0, 22, gray.shape[1])
    pixels = (gray.astype(np.float32) + gradient) * brightness
    pixels += rng.normal(0, noise, gray.shape)
    return cv2.cvtColor(np.clip(pixels, 0, 255).astype(np.uint8), cv2.COLOR_GRAY2BGR)


def generate(out: Path) -> None:
    out.mkdir(parents=True, exist_ok=True)
    for index, value in enumerate(SAMPLE_VALUES):
        image = render(value, noise=5 + index, tilt=(index % 3 - 1) * 1.2,
                       brightness=0.65 + index * 0.07, seed=index)
        ok, encoded = cv2.imencode(".png", image)
        if not ok:
            raise ValueError("サンプルを画像化できません")
        (out / f"display-{index:02}.png").write_bytes(encoded.tobytes())


def main() -> None:
    parser = argparse.ArgumentParser(description="架空の7セグ表示画像を生成する")
    parser.add_argument("--out", type=Path, required=True)
    generate(parser.parse_args().out)


if __name__ == "__main__":
    main()
