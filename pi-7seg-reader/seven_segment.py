from pathlib import Path

import cv2
import numpy as np
from numpy.typing import NDArray

Image = NDArray[np.uint8]
ROI = tuple[int, int, int, int]
Region = tuple[float, float, float, float]

# 桁の左上を原点とする比率。各領域は点灯部の中心を測る。
REGIONS: dict[str, Region] = {
    "a": (0.30, 0.13, 0.59, 0.19),
    "b": (0.65, 0.25, 0.75, 0.39),
    "c": (0.65, 0.59, 0.75, 0.73),
    "d": (0.30, 0.81, 0.59, 0.87),
    "e": (0.14, 0.59, 0.24, 0.73),
    "f": (0.14, 0.25, 0.24, 0.39),
    "g": (0.30, 0.47, 0.59, 0.53),
    "dot": (0.82, 0.82, 0.94, 0.89),
}
PATTERNS = {
    "0": "abcdef", "1": "bc", "2": "abdeg", "3": "abcdg", "4": "bcfg",
    "5": "acdfg", "6": "acdefg", "7": "abc", "8": "abcdefg", "9": "abcdfg",
    "-": "g", " ": "",
}
CHARACTERS = {frozenset(pattern): character for character, pattern in PATTERNS.items()}


def read_image(path: Path) -> Image:
    image = cv2.imdecode(np.frombuffer(path.read_bytes(), dtype=np.uint8), cv2.IMREAD_COLOR)
    if image is None:
        raise ValueError(f"画像を読み込めません: {path}")
    return image


def fraction_lit(cell: Image, region: Region) -> float:
    height, width = cell.shape
    left, top, right, bottom = region
    area = cell[round(top * height):round(bottom * height), round(left * width):round(right * width)]
    return cv2.countNonZero(area) / area.size


def read_display(image: Image, roi: ROI, digits: int) -> str | None:
    x, y, width, height = roi
    if (digits < 1 or x < 0 or y < 0 or height < 24 or width < 16 * digits
            or x + width > image.shape[1] or y + height > image.shape[0]):
        raise ValueError("画像内の ROI と、1 桁あたり幅 16・高さ 24 画素以上を指定してください")

    crop = image[y:y + height, x:x + width]
    gray = cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY) if crop.ndim == 3 else crop
    window = max(11, (height // 3) | 1)
    binary = cv2.adaptiveThreshold(gray, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
                                   cv2.THRESH_BINARY, window, -12)
    readings = []
    for index in range(digits):
        left, right = round(index * width / digits), round((index + 1) * width / digits)
        cell = binary[:, left:right]
        lit = {name for name, region in REGIONS.items() if fraction_lit(cell, region) >= 0.5}
        dot = "dot" in lit
        lit.discard("dot")
        character = CHARACTERS.get(frozenset(lit))
        if character is None or (dot and character in {" ", "-"}):
            return None
        readings.append(character + ("." if dot else ""))

    value = "".join(readings).strip()
    unsigned = value.removeprefix("-")
    if unsigned.count(".") > 1 or not unsigned.replace(".", "").isdigit():
        return None
    return value
