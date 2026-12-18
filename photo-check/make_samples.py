import argparse
import json
import os
from pathlib import Path

import cv2
import numpy as np
from PIL import Image as PillowImage, ImageDraw, ImageFont

from check import overall_status, png_bytes
from mark import Image, annotate, inspect_mark

PATTERNS = ("aligned", "shifted", "missing", "pink", "blue", "dark")


def sample_mark(pattern: str) -> Image:
    height, width = 260, 340
    y, x = np.mgrid[:height, :width]
    background = 75 + x * .13 + y * .06
    image = np.repeat(background.astype(np.uint8)[:, :, None], 3, axis=2)
    pipe = (x >= 89) & (x <= 251)
    metal = 105 + 89 * np.exp(-((x - 148) / 74) ** 2) + 6 * np.cos(y / 32)
    image[pipe] = metal[pipe, None].astype(np.uint8)
    nut = np.array([(72, 77), (98, 42), (242, 42), (268, 77), (249, 128), (91, 128)], np.int32)
    cv2.fillConvexPoly(image, nut, (153, 156, 159), cv2.LINE_AA)
    cv2.fillConvexPoly(image, np.array([(98, 42), (123, 58), (217, 58), (242, 42)], np.int32),
                       (191, 194, 197), cv2.LINE_AA)
    cv2.polylines(image, [nut], True, (104, 108, 111), 2, cv2.LINE_AA)
    cv2.line(image, (89, 130), (251, 130), (48, 48, 48), 4)
    cv2.line(image, (90, 137), (250, 137), (200, 202, 204), 2)

    if pattern != "missing":
        color = {"pink": (144, 55, 232), "blue": (235, 91, 34)}.get(pattern, (45, 43, 226))
        shift = 24 if pattern == "shifted" else 0
        cv2.line(image, (155, 83), (161, 127), color, 8, cv2.LINE_AA)
        cv2.line(image, (162 + shift, 133), (168 + shift, 176), color, 8, cv2.LINE_AA)
    noise = np.random.default_rng(12).integers(-3, 4, size=(height, width, 1))
    image = np.clip(image.astype(np.int16) + noise, 0, 255).astype(np.uint8)
    return image // 4 if pattern == "dark" else image


def generate(out: Path) -> None:
    out.mkdir(parents=True, exist_ok=True)
    for pattern in PATTERNS:
        (out / f"{pattern}.png").write_bytes(png_bytes(sample_mark(pattern)))
    overall = np.full((260, 460, 3), (188, 193, 200), np.uint8)
    points = np.array([(56, 64), (359, 64), (359, 199), (403, 199)], np.int32)
    cv2.polylines(overall, [points], False, (94, 100, 110), 38, cv2.LINE_AA)
    cv2.polylines(overall, [points], False, (151, 161, 170), 27, cv2.LINE_AA)
    for x in (112, 278):
        cv2.rectangle(overall, (x - 7, 37), (x + 7, 92), (69, 75, 86), -1)
        cv2.circle(overall, (x, 35), 5, (51, 58, 67), -1)
        cv2.circle(overall, (x, 93), 5, (51, 58, 67), -1)
    (out / "overall.png").write_bytes(png_bytes(overall))
    answers = {"部品の固定": {"result": "ok", "reason": "架空の回答では部品の固定を確認できました"},
               "外れや破損": {"result": "ok", "reason": "架空の回答では部品に外れや破損は見当たりませんでした"}}
    (out / "answers.json").write_text(json.dumps(answers, ensure_ascii=False, indent=2), encoding="utf-8")


def render_result(path: Path, font_path: str) -> None:
    try:
        title = ImageFont.truetype(font_path, 27)
        label = ImageFont.truetype(font_path, 19)
        small = ImageFont.truetype(font_path, 16)
    except OSError as error:
        raise SystemExit("日本語フォントを開けません。--font または JP_FONT を指定してください。") from error
    canvas = PillowImage.new("RGB", (1008, 415), "#eaf0f3")
    draw = ImageDraw.Draw(canvas)
    draw.text((24, 16), "合いマークの判定", font=title, fill="#142635")
    draw.text((24, 58), "緑：印の輪郭　青：継ぎ目　／　架空のサンプル", font=small, fill="#455d6b")
    for index, (pattern, name) in enumerate(zip(PATTERNS[:3], ("正しい位置", "線のずれ", "印なし"))):
        image = sample_mark(pattern)
        results, evidence = inspect_mark(image)
        x = 24 + index * 326
        draw.rounded_rectangle((x, 95, x + 308, 390), radius=10, fill="white")
        status = overall_status(results)
        draw.text((x + 12, 103), f"{name}  ／  {status}", font=label,
                  fill="#205441" if status == "OK" else "#872d39")
        annotated = PillowImage.fromarray(cv2.cvtColor(annotate(image, evidence), cv2.COLOR_BGR2RGB))
        canvas.paste(annotated.resize((284, 217)), (x + 12, 140))
        reason = results[2].reason if evidence.offset is not None else results[0].reason
        draw.text((x + 12, 364), reason, font=small, fill="#243948")
    path.parent.mkdir(parents=True, exist_ok=True)
    canvas.quantize(colors=192).save(path, optimize=True)


def main() -> None:
    parser = argparse.ArgumentParser(description="架空の点検写真を生成する")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--preview", type=Path)
    parser.add_argument("--font", default=os.environ.get(
        "JP_FONT", "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc"))
    args = parser.parse_args()
    generate(args.out)
    if args.preview:
        render_result(args.preview, args.font)


if __name__ == "__main__":
    main()
