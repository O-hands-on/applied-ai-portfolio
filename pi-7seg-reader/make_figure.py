import argparse
import os
from pathlib import Path
from tempfile import TemporaryDirectory

import cv2
from PIL import Image, ImageDraw, ImageFont

from make_samples import DIGITS, SAMPLE_ROI, generate
from seven_segment import Image as DisplayImage
from seven_segment import REGIONS, fraction_lit, read_display, read_image

FONT_PATH = "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc"
ROI_COLOR = "#58d9ff"
CELL_COLOR = "#ffdc87"
LIT_COLOR = "#7af6bc"


def annotate(canvas: Image.Image, sample: DisplayImage, origin: tuple[int, int], scale: int) -> None:
    draw = ImageDraw.Draw(canvas)
    ox, oy = origin
    x, y, width, height = SAMPLE_ROI
    draw.rectangle((ox + x * scale, oy + y * scale, ox + (x + width) * scale,
                    oy + (y + height) * scale), outline=ROI_COLOR, width=3)

    # 読み取りと同じ二値化と判定領域を使い、入力画像に判定箇所を重ねる。
    gray = cv2.cvtColor(sample[y:y + height, x:x + width], cv2.COLOR_BGR2GRAY)
    window = max(11, (height // 3) | 1)
    binary = cv2.adaptiveThreshold(gray, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
                                   cv2.THRESH_BINARY, window, -12)
    for index in range(DIGITS):
        left, right = round(index * width / DIGITS), round((index + 1) * width / DIGITS)
        cell = binary[:, left:right]
        cell_x = ox + (x + left) * scale
        if index:
            draw.line((cell_x, oy + y * scale, cell_x, oy + (y + height) * scale), fill=CELL_COLOR, width=2)
        for region in REGIONS.values():
            if fraction_lit(cell, region) >= 0.5:
                l, t, r, b = region
                draw.rectangle((cell_x + round(l * cell.shape[1]) * scale, oy + (y + round(t * height)) * scale,
                                cell_x + round(r * cell.shape[1]) * scale, oy + (y + round(b * height)) * scale),
                               outline=LIT_COLOR, width=3)


def make_figure(out: Path, font_path: str) -> None:
    title_font = ImageFont.truetype(font_path, 32)
    label_font = ImageFont.truetype(font_path, 19)
    with TemporaryDirectory() as directory:
        source = Path(directory)
        generate(source)
        sample = read_image(source / "display-03.png")
    value = read_display(sample, SAMPLE_ROI, DIGITS)
    canvas = Image.new("RGB", (874, 556), "#142532")
    draw = ImageDraw.Draw(canvas)
    draw.text((29, 14), "7セグ表示の読み取り", font=title_font, fill="white")
    draw.text((29, 61), f"架空のサンプル画像   /   読み取り値   {value if value is not None else '判定不能'}",
              font=label_font, fill="#d1dee6")
    scale, origin = 3, (29, 102)
    image = Image.fromarray(cv2.cvtColor(sample, cv2.COLOR_BGR2RGB))
    canvas.paste(image.resize((image.width * scale, image.height * scale), Image.Resampling.NEAREST), origin)
    annotate(canvas, sample, origin, scale)
    for left, color, label in ((29, ROI_COLOR, "ROI（表示枠）"), (258, CELL_COLOR, "桁の区切り"),
                               (478, LIT_COLOR, "点灯と判定した領域")):
        draw.line((left, 516, left + 22, 516), fill=color, width=4)
        draw.text((left + 32, 502), label, font=label_font, fill="#e4edf3")
    out.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(out, optimize=True)


def main() -> None:
    parser = argparse.ArgumentParser(description="7セグ表示の判定箇所を README 用の画像にする")
    parser.add_argument("--out", type=Path, default=Path(__file__).parent / "docs/reading.png")
    parser.add_argument("--font", default=os.environ.get("JP_FONT", FONT_PATH))
    args = parser.parse_args()
    try:
        make_figure(args.out, args.font)
    except OSError as error:
        parser.error(f"画像を作れません。フォントの指定と出力先を確認してください: {error}")


if __name__ == "__main__":
    main()
