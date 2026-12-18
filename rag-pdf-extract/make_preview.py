import argparse
from io import BytesIO
import json
import os
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont
import pypdfium2

DEFAULT_FONT = "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc"


def pdf_preview(source: Path, page_number: int) -> Image.Image:
    with pypdfium2.PdfDocument(source) as pdf:
        page = pdf[page_number - 1]
        bitmap = page.render(scale=1.5)
        try:
            return bitmap.to_pil().convert("RGB")
        finally:
            bitmap.close()
            page.close()


def make_preview(source: Path, index: Path, output: Path, font_path: Path) -> None:
    records = [json.loads(line) for line in index.read_text(encoding="utf-8").splitlines()]
    selected = [record for record in records if record["title"] in ("第8条（利用枠）", "第9条（利用票）")]
    if len(selected) != 2 or any(record["source"] != source.name for record in selected):
        raise ValueError("サンプル PDF の第8条と第9条のチャンクを指定してください")
    try:
        title_font = ImageFont.truetype(str(font_path), 24)
        text_font = ImageFont.truetype(str(font_path), 16)
    except OSError as error:
        raise ValueError(f"日本語フォントを開けません（{font_path}）。--font または JP_FONT を指定してください") from error

    rendered = pdf_preview(source, selected[0]["pages"][0])
    # サンプルの表と記入欄が載っている箇所を切り出す。
    excerpt = rendered.crop((54, 219, 655, 510))
    excerpt.thumbnail((473, 310), Image.Resampling.LANCZOS)
    image = Image.new("RGB", (1056, 455), "#eaf0f5")
    draw = ImageDraw.Draw(image)
    draw.rounded_rectangle((18, 18, 513, 437), radius=12, fill="white", outline="#ccd6df")
    draw.rounded_rectangle((529, 18, 1038, 437), radius=12, fill="#162739", outline="#162739")
    draw.text((35, 35), f"PDF 原文 · {selected[0]['pages'][0]}ページ", font=title_font, fill="#15263a")
    draw.text((548, 35), "抽出した Markdown", font=title_font, fill="white")
    draw.line((35, 80, 496, 80), fill="#ccd6df")
    draw.line((548, 80, 1019, 80), fill="#4c657d")
    image.paste(excerpt, (34, 98))
    y = 92
    for line in "\n".join(record["markdown"] for record in selected).splitlines():
        # 長い原文も画像の右端で切れないよう文字幅を見て折り返す。
        color = "#9cd9fa" if line.startswith("# ") else "#e0edf7"
        rest = line
        while text_font.getlength(rest) > 472:
            end = len(rest) - 1
            while text_font.getlength(rest[:end]) > 472:
                end -= 1
            draw.text((548, y), rest[:end], font=text_font, fill=color)
            rest, y = rest[end:], y + 23
        draw.text((548, y), rest, font=text_font, fill=color)
        y += 23 if line else 10

    buffer = BytesIO()
    image.quantize(colors=128).save(buffer, format="PNG", optimize=True)
    if buffer.tell() > 300_000:
        raise ValueError("プレビューが 300 KB を超えています")
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_bytes(buffer.getvalue())


def main() -> None:
    parser = argparse.ArgumentParser(description="サンプルの PDF 原文と Markdown を比較する画像を作る")
    parser.add_argument("source", type=Path)
    parser.add_argument("--chunks", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--font", type=Path, default=Path(os.environ.get("JP_FONT", DEFAULT_FONT)))
    args = parser.parse_args()
    try:
        make_preview(args.source, args.chunks, args.out, args.font)
    except (ValueError, OSError) as error:
        parser.exit(1, f"{error}\n")


if __name__ == "__main__":
    main()
