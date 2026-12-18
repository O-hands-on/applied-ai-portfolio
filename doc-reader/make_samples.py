import argparse
import csv
import json
import os
from io import BytesIO
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont
from reportlab.lib.colors import Color
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.cidfonts import UnicodeCIDFont
from reportlab.pdfgen import canvas

from orders import Fields, Values, inspect
from read import page_images

CID_FONT = "HeiseiKakuGo-W5"
NAMES = ("あおば見本部材室", "みずとり試作便", "こもれび架空工房")
ACCENTS = ("#225b78", "#386753", "#795449")


def sample_values(index: int) -> Values:
    return {
        "header": {"customer": NAMES[index], "order_number": f"DEMO-0{index + 1}",
                   "order_date": "2035-04-02", "delivery_date": f"2035-04-{12 + index}",
                   "delivery_address": f"見本区 {index + 1} 号棟"},
        "lines": [
            {"name": ("角材サンプル", "小径カラー", "平板見本")[index],
             "code": f"PT-{index + 1:02}", "quantity": "47 x 120 x 448 -1" if index == 0 else "2",
             "unit_price": "8.5"},
            {"name": ("取付座サンプル", "丸座見本", "押さえ板見本")[index],
             "code": f"PT-{index + 4:02}", "quantity": "3", "unit_price": "4"},
        ],
    }


def write_pdf(path: Path, index: int, values: Values, fields: Fields) -> None:
    pdf = canvas.Canvas(str(path), pagesize=(440, 530), invariant=1)
    pdf.setFillColor(Color(.12, .24, .36))
    title = ("注文書", "部材 注文のご案内", "注文票")[index]
    pdf.setFont(CID_FONT, 26)
    pdf.drawString(28 if index != 1 else 190, 477, title)
    pdf.setFont(CID_FONT, 10)
    pdf.drawString(28, 450, fields.own["customer"] + " 御中")
    pdf.drawString(28, 433, fields.own["address"] + "　電話 " + fields.own["phone"])
    pdf.setStrokeColor(Color(.52, .62, .69))
    pdf.line(28, 413, 412, 413)

    # 見出しの並びと配置を変え、欄の座標を共有しないサンプルにする。
    keys = list(fields.header)
    positions = [(30, 388), (30, 364), (30, 340), (30, 316), (30, 292)]
    if index == 1:
        keys = ["order_number", "order_date", "customer", "delivery_address", "delivery_date"]
        positions = [(218, 389), (218, 366), (30, 389), (30, 349), (218, 343)]
    elif index == 2:
        keys.reverse()
        positions = [(46, 380), (46, 355), (46, 330), (46, 305), (46, 280)]
        pdf.rect(28, 266, 384, 134)
    for key, (x, y) in zip(keys, positions):
        pdf.drawString(x, y, f"{fields.header[key]}　{values['header'][key]}")

    y = (255, 302, 232)[index]
    keys = list(fields.lines)
    if index == 1:
        keys = ["code", "name", "unit_price", "quantity"]
    elif index == 2:
        keys = ["quantity", "name", "code", "unit_price"]
    positions_x = (36, 143, 222, 350)
    pdf.setFillColor(Color(.88, .93, .96))
    pdf.rect(28, y - 9, 384, 24, stroke=0, fill=1)
    pdf.setFillColor(Color(.12, .24, .36))
    for x, key in zip(positions_x, keys):
        pdf.drawString(x, y, fields.lines[key])
    for line in values["lines"]:
        y -= 32
        for x, key in zip(positions_x, keys):
            pdf.drawString(x, y, line[key])
        pdf.line(28, y - 10, 412, y - 10)
    pdf.drawString(28, 52, "架空の注文書サンプル")
    pdf.save()


def generate(out: Path) -> None:
    out.mkdir(parents=True, exist_ok=True)
    fields = Fields.load(Path(__file__).with_name("fields.json"))
    pdfmetrics.registerFont(UnicodeCIDFont(CID_FONT))
    answers = {}
    for index in range(len(NAMES)):
        name = f"order-{index + 1:02}"
        pdf_path = out / f"{name}.pdf"
        values = sample_values(index)
        write_pdf(pdf_path, index, values, fields)
        (out / f"{name}.png").write_bytes(next(page_images(pdf_path)))
        # 架空の読み違いを混ぜ、補正と人の確認を画面で確かめられるようにする。
        if index == 0:
            values["header"]["customer"] = "あおば見本部材"
            values["lines"][1]["quantity"] = "不鮮明"
        elif index == 1:
            values["header"]["delivery_address"] = fields.own["address"]
        else:
            values["header"]["customer"] = fields.own["customer"]
        answers[name] = [values]
    (out / "answers.json").write_text(json.dumps(answers, indent=2, ensure_ascii=False), encoding="utf-8")
    with (out / "customers.csv").open("w", encoding="utf-8", newline="") as target:
        writer = csv.writer(target)
        writer.writerow(["customer"])
        writer.writerows((name,) for name in NAMES)


def render_review(samples: Path, path: Path, font_path: str) -> None:
    try:
        heading = ImageFont.truetype(font_path, 29)
        body = ImageFont.truetype(font_path, 18)
        small = ImageFont.truetype(font_path, 15)
    except OSError as error:
        raise SystemExit("日本語フォントを開けません。--font または JP_FONT を指定してください。") from error
    fields = Fields.load(Path(__file__).with_name("fields.json"))
    answers = json.loads((samples / "answers.json").read_text(encoding="utf-8"))
    draft = inspect(json.dumps(answers["order-01"][0], ensure_ascii=False), fields).draft
    screen = Image.new("RGB", (1000, 691), "#edf2f6")
    draw = ImageDraw.Draw(screen)
    ink, blue = "#162939", ACCENTS[0]
    draw.text((28, 18), "注文書の確認", font=heading, fill=ink)
    draw.text((28, 58), "order-01.pdf　／　未確認", font=body, fill=blue)
    for x in (28, 502):
        draw.rounded_rectangle((x, 101, x + 470, 663), radius=12, fill="white", outline="#d1dde5")
    draw.text((46, 115), "原本　1ページ", font=body, fill=ink)
    with Image.open(BytesIO((samples / "order-01.png").read_bytes())) as image:
        image.thumbnail((432, 504))
        left = 28 + (470 - image.width) // 2
        draw.rectangle((left - 1, 148, left + image.width, 149 + image.height), outline="#d1dde5")
        screen.paste(image, (left, 149))

    draw.text((521, 115), "注文内容", font=body, fill=ink)

    def field(x: int, y: int, width: int, label: str, value: str) -> None:
        draw.text((x, y), label, font=small, fill=ink)
        draw.rounded_rectangle((x, y + 22, x + width, y + 53),
                               radius=5, outline="#9bafbf", fill="white")
        draw.text((x + 8, y + 26), value, font=small, fill=ink)

    for index, (key, label) in enumerate(fields.header.items()):
        x = 521 + (index % 2) * 218
        y = 149 + (index // 2) * 62
        field(x, y, 209, label, draft["header"][key])
    draw.text((521, 340), "取引先の候補　" + NAMES[0], font=small, fill=blue)
    draw.text((521, 378), "明細", font=body, fill=ink)
    for index, row in enumerate(draft["lines"]):
        x = 521
        for key, width in (("name", 137), ("code", 88), ("quantity", 81), ("unit_price", 84)):
            field(x, 413 + index * 72, width, fields.lines[key], row[key])
            x += width + 10
    draw.text((761, 543), "要確認", font=small, fill="#862e24")
    draw.rounded_rectangle((521, 593, 670, 631), radius=6, fill=blue)
    draw.text((537, 601), "確認して保存", font=body, fill="white")
    draw.text((688, 602), "AI が読んだ値に戻す", font=small, fill=blue)
    path.parent.mkdir(parents=True, exist_ok=True)
    screen.quantize(colors=192).save(path, optimize=True)


def main() -> None:
    parser = argparse.ArgumentParser(description="架空の注文書と回答を生成する")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--preview", type=Path)
    parser.add_argument("--font", default=os.environ.get(
        "JP_FONT", "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc"))
    args = parser.parse_args()
    generate(args.out)
    if args.preview:
        render_review(args.out, args.preview, args.font)


if __name__ == "__main__":
    main()
