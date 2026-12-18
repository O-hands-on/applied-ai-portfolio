from dataclasses import dataclass
from typing import Literal

import cv2
import numpy as np

Status = Literal["ok", "ng", "unsure", "skip"]
Image = np.ndarray


@dataclass(frozen=True)
class Result:
    name: str
    status: Status
    reason: str


@dataclass
class Evidence:
    seam: int | None = None
    contours: tuple[Image, ...] = ()
    offset: float | None = None
    angle: float | None = None
    seam_positions: tuple[float, float] | None = None


def mask_between(hsv: Image, low: int, high: int) -> Image:
    return cv2.inRange(hsv, (low, 85, 75), (high, 255, 255))


def red_mask(hsv: Image) -> Image:
    # OpenCV の色相は 0〜179。赤からピンクまでを色相の両端で拾う。
    return mask_between(hsv, 0, 10) | mask_between(hsv, 145, 179)


def find_seam(gray: Image) -> int | None:
    height, width = gray.shape
    # 色のついた印の影響を避け、中央の帯にある水平な暗い境界を探す。
    profile = np.median(gray[:, width // 3:2 * width // 3], axis=1)
    step = max(3, height // 45)
    start, end = round(height * .4), round(height * .6)
    rows = np.arange(start, end)
    contrast = np.minimum(profile[rows - step], profile[rows + step]) - profile[rows]
    best = int(np.argmax(contrast))
    if contrast[best] < 20:
        return None
    seam = int(rows[best])
    peaks = rows[contrast >= contrast[best] * .85]
    if np.any(np.abs(peaks - seam) > step):
        return None
    return int(round(float(np.mean(peaks))))


def fit_segment(mask: Image, seam: int, above: bool, minimum: int) -> tuple[float, float] | None:
    y, x = np.nonzero(mask)
    relative = y - seam
    selected = (relative < -2) if above else (relative > 2)
    x, relative = x[selected], relative[selected]
    if len(x) < minimum or np.ptp(relative) < mask.shape[0] * .09:
        return None
    if np.min(np.abs(relative)) > max(5, mask.shape[0] * .04):
        return None
    rows = np.unique(relative)
    if len(rows) / (int(np.ptp(relative)) + 1) < .8:
        return None
    # 分岐や太い色面に直線を当てても、1本の印として扱えない。
    for row in rows:
        columns = x[relative == row]
        if np.ptp(columns) + 1 != len(columns) or len(columns) > mask.shape[1] * .06:
            return None
    slope, position = np.polyfit(relative, x, 1)
    error = np.sqrt(np.mean((x - (relative * slope + position)) ** 2))
    if error > mask.shape[1] * .025 or abs(slope) > 1:
        return None
    return float(position), float(np.degrees(np.arctan(slope)))


def inspect_mark(image: Image | None) -> tuple[list[Result], Evidence]:
    evidence = Evidence()
    names = ("印の有無", "印の色", "継ぎ目のずれ")

    def undecided(reason: str) -> tuple[list[Result], Evidence]:
        return [Result(name, "unsure", reason) for name in names], evidence

    if image is None or min(image.shape[:2]) < 120:
        return undecided("画像を読めないか、解像度が不足しています")
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    height, width = gray.shape
    if np.median(gray) < 65 or np.percentile(gray, 98) - np.percentile(gray, 10) < 24:
        return undecided("明るさまたはコントラストが不足しています")
    evidence.seam = seam = find_seam(gray)
    if seam is None:
        return undecided("継ぎ目の位置を特定できません")
    hsv = cv2.cvtColor(image, cv2.COLOR_BGR2HSV)
    region = np.zeros_like(gray)
    region[seam - height // 4:seam + height // 4 + 1, width // 4:3 * width // 4] = 255
    red = red_mask(hsv) & region
    colored = mask_between(hsv, 0, 179) & region
    other = colored & ~red
    minimum = max(30, round(height * width * .00065))
    count, labels, stats, _ = cv2.connectedComponentsWithStats(colored)
    components = [i for i in range(1, count) if stats[i, cv2.CC_STAT_AREA] >= minimum]
    evidence.contours = tuple(cv2.findContours(colored, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)[0])
    if not np.any(colored):
        return [Result(names[0], "ng", "継ぎ目付近に印がありません"),
                Result(names[1], "unsure", "印がありません"),
                Result(names[2], "unsure", "印がありません")], evidence
    if not components:
        return undecided("印の画素が不足しています")
    if np.count_nonzero(other) >= minimum and np.count_nonzero(red) < minimum:
        return [Result(names[0], "ok", "色のついた印があります"),
                Result(names[1], "ng", "赤〜ピンクの印を確認できません"),
                Result(names[2], "unsure", "対象色の印がありません")], evidence
    if np.count_nonzero(other) >= minimum or np.count_nonzero(red) < minimum or len(components) > 2:
        return undecided("色または印の候補を絞り込めません")

    # 小さな色ノイズを回帰から除き、継ぎ目での外挿位置と角度を比べる。
    clean = np.where(np.isin(labels, components), red, 0)
    top = fit_segment(clean, seam, True, minimum)
    bottom = fit_segment(clean, seam, False, minimum)
    results = [Result(names[0], "ok", "印の画素の塊があります"),
               Result(names[1], "ok", "印は赤〜ピンクです")]
    if top is None or bottom is None:
        results.append(Result(names[2], "unsure", "継ぎ目の両側で線を特定できません"))
        return results, evidence
    evidence.offset = offset = abs(top[0] - bottom[0])
    evidence.angle = angle = abs(top[1] - bottom[1])
    evidence.seam_positions = (top[0], bottom[0])
    status = "ng" if offset > width * .025 or angle > 12 else "ok"
    results.append(Result(names[2], status, f"位置差 {offset:.1f} px／角度差 {angle:.1f}°"))
    return results, evidence


def annotate(image: Image, evidence: Evidence) -> Image:
    output = image.copy()
    if evidence.seam is not None:
        for x in range(0, output.shape[1], 14):
            cv2.line(output, (x, evidence.seam), (x + 7, evidence.seam), (245, 215, 85), 2)
    cv2.drawContours(output, list(evidence.contours), -1, (110, 244, 120), 2)
    if evidence.seam is not None and evidence.seam_positions is not None:
        start, end = sorted(round(x) for x in evidence.seam_positions)
        y = evidence.seam
        cv2.line(output, (start, y), (end, y), (65, 220, 255), 2)
        for x in (start, end):
            cv2.line(output, (x, y - 5), (x, y + 5), (65, 220, 255), 2)
    return output
