import argparse
from pathlib import Path

import cv2
import numpy as np

from drawing_features import Image

Point = tuple[int, int]


def draw_part(kind: str, variant: int, revised: bool, label: str, material: str, thickness: str) -> Image:
    image = np.full((340, 480, 3), 255, dtype=np.uint8)
    left, top = 76, 52
    width = 192 + variant * 28 + 6 * revised
    height = 145 + variant * 13
    right, bottom = left + width, top + height
    holes: list[Point]
    if kind == "bracket":
        outline = [(left, top), (left + 72, top), (left + 72, bottom - 49),
                   (right, bottom - 49), (right, bottom), (left, bottom)]
        cv2.polylines(image, [np.array(outline, dtype=np.int32)], True, (0, 0, 0), 3)
        holes = [(left + 32, top + 33), (right - 30 - 4 * revised, bottom - 24)]
    elif kind == "plate":
        cv2.rectangle(image, (left, top), (right, bottom), (0, 0, 0), 3)
        holes = [(x, y) for x in (left + 24, right - 24) for y in (top + 24, bottom - 24)]
        cv2.rectangle(image, (left + 72, top + 48), (right - 65, bottom - 45), (0, 0, 0), 2)
    else:
        center = (left + width // 2, top + height // 2)
        radius = height // 2
        cv2.circle(image, center, radius, (0, 0, 0), 3)
        cv2.circle(image, center, radius // 2, (0, 0, 0), 3)
        holes = [(center[0] + x, center[1] + y)
                 for x in (-radius // 2, radius // 2) for y in (-radius // 2, radius // 2)]
        left, right = center[0] - radius, center[0] + radius
    for x, y in holes:
        cv2.circle(image, (x, y), 7 + variant % 3, (0, 0, 0), 2)

    line_y = bottom + 21
    for x in (left, right):
        cv2.line(image, (x, bottom + 4), (x, line_y + 6), (40, 40, 40), 1)
    cv2.arrowedLine(image, (left, line_y), (right, line_y), (40, 40, 40), 1, tipLength=0.04)
    cv2.arrowedLine(image, (right, line_y), (left, line_y), (40, 40, 40), 1, tipLength=0.04)
    cv2.putText(image, str(right - left), ((left + right) // 2 - 13, line_y - 5),
                cv2.FONT_HERSHEY_SIMPLEX, 0.4, (0, 0, 0), 1)
    cv2.putText(image, f"{label}   {material}   {thickness}", (82, 302),
                cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 0, 0), 1)
    return image


def write_sample(out: Path, filename: str, image: Image, text: str) -> None:
    ok, encoded = cv2.imencode(Path(filename).suffix, image)
    if not ok:
        raise ValueError(f"サンプルを画像化できません: {filename}")
    (out / filename).write_bytes(encoded.tobytes())
    (out / filename).with_suffix(".txt").write_text(text + "\n", encoding="utf-8")


def generate(out: Path) -> None:
    out.mkdir(parents=True, exist_ok=True)
    for kind, prefix, material in (("bracket", "BR", "SPCC"), ("plate", "PL", "SUS304"),
                                   ("flange", "FL", "SPHC")):
        for variant in range(4):
            label = f"{prefix}-{variant + 1:02}"
            thickness = ("t1.2", "t0.9", "t1.6", "t2.0")[variant]
            for revised in (False, True):
                revision = "B" if revised else "A"
                image = draw_part(kind, variant, revised, f"{label}-{revision}", material, thickness)
                diameter = 2 * (7 + variant % 3)
                width = 2 * ((145 + variant * 13) // 2) if kind == "flange" else 192 + variant * 28 + 6 * revised
                sidecar = f"{label} {label}-{revision} {material} {thickness} φ{diameter} {width}"
                write_sample(out, f"{kind}-{variant + 1:02}-{revision}.png", image, sidecar)
                if variant == 0 and not revised:
                    rotated = cv2.rotate(image, cv2.ROTATE_90_CLOCKWISE)
                    write_sample(out, f"{kind}-01-rotated.jpg", rotated, sidecar)


def main() -> None:
    parser = argparse.ArgumentParser(description="架空の板金図面を生成する")
    parser.add_argument("--out", type=Path, required=True)
    generate(parser.parse_args().out)


if __name__ == "__main__":
    main()
