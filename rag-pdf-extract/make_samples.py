import argparse
from pathlib import Path

from reportlab.lib.pagesizes import A4
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.cidfonts import UnicodeCIDFont
from reportlab.pdfgen.canvas import Canvas

FONT = "HeiseiKakuGo-W5"
ARTICLES = (
    ("目的", "この規則は、作業場所と記録の取り扱いを定める。"),
    ("適用範囲", "この規則は、共同作業室を利用する者に適用する。"),
    ("利用申請", "利用を希望する者は、事前に利用票を提出する。"),
    ("開室時間", "開室時刻と閉室時刻は、受付に掲示する。"),
    ("入室", "入室時は受付の記録簿に利用目的を記入する。"),
    ("退室", "退室時は机上を片付け、退室時刻を記録する。"),
    ("備品", "備品を借りるときは、貸出表に記入する。"),
    ("利用枠", "利用枠は以下のとおりとする。"),
    ("利用票", "費用欄には月額　　　円と記載し、受付で金額を記入する。"),
    ("点検", "利用前に備品の状態を確認する。"),
    ("故障", "備品の故障に気づいたときは受付に伝える。"),
    ("連絡", "利用の変更は事前に受付へ伝える。"),
    ("資料", "資料は指定の棚に戻す。"),
    ("持出し", "持出しの際は事前に受付で届け出る。"),
    ("飲食", "飲食は指定の場所で行う。"),
    ("掲示", "掲示物は掲示期間を記入してから貼る。"),
    ("清掃", "利用後は作業場所を清掃する。"),
    ("忘れ物", "忘れ物は受付に届ける。"),
    ("記録", "受付は利用票を月ごとに整理する。"),
    ("見直し", "この規則の内容は必要に応じて見直す。"),
)


def make_rules(path: Path) -> None:
    pdf = Canvas(str(path), pagesize=A4)
    pdf.setFont(FONT, 19)
    pdf.drawString(48, 785, "共同作業室 利用規則（サンプル）")
    pdf.setFont(FONT, 12)
    pdf.drawString(48, 750, "目次")
    for number, (title, _) in enumerate(ARTICLES, 1):
        pdf.drawString(48, 750 - number * 23, f"第{number}条（{title}）")
    pdf.showPage()

    for start in range(0, len(ARTICLES), 5):
        pdf.setFont(FONT, 12)
        y = 785
        for number, (title, body) in enumerate(ARTICLES[start:start + 5], start + 1):
            pdf.drawString(48, y, f"第{number}条（{title}）")
            pdf.drawString(48, y - 22, body)
            y -= 57
            if number == 8:
                for row in (("区分", "午前", "午後"), ("平日", "6", "8"), ("休日", "3", "4")):
                    for x, cell in zip((48, 158, 248), row):
                        pdf.drawString(x, y + 12, cell)
                    y -= 20
                y -= 8
            if number == 9:
                pdf.drawString(48, y, "【第9条 利用票の解説】")
                pdf.drawString(48, y - 22, "記入欄を設ける考え方を示す。")
                pdf.drawString(48, y - 44, "（参考）架空の別規程 第3条（記録）")
                pdf.drawString(48, y - 66, "第3条（記録）")
                pdf.drawString(48, y - 88, "記録票を所定の棚に置く。")
                y -= 116
        if start + 5 == len(ARTICLES):
            pdf.drawString(48, y, "附則")
            pdf.drawString(48, y - 25, "第1条（施行）")
            pdf.drawString(48, y - 47, "このサンプル規則は作成日から施行する。")
        pdf.showPage()
    pdf.save()


def make_fees(path: Path) -> None:
    pdf = Canvas(str(path), pagesize=A4)
    pdf.setFont(FONT, 19)
    pdf.drawString(48, 785, "料金表（サンプル）")
    pdf.setFont(FONT, 12)
    for top, label, rows in (
        (725, "試算用", (("小型", "90"), ("大型", "160"))),
        (545, "正式区分", (("小型", "120"), ("大型", "200"))),
    ):
        left, width, height = 48, 340, 32
        data = [(label, ""), ("区分", "料金単位"), *rows]
        pdf.rect(left, top - height * len(data), width, height * len(data))
        for index, row in enumerate(data):
            y = top - height * index
            if index:
                pdf.line(left, y, left + width, y)
            for x, cell in zip((left + 10, left + width / 2 + 10), row):
                pdf.drawString(x, y - 21, cell)
        # 表の識別行を結合して、列見出しが同じ表を並べる。
        pdf.line(left + width / 2, top - height, left + width / 2, top - height * len(data))
    pdf.save()


def main() -> None:
    parser = argparse.ArgumentParser(description="架空の文字付き PDF を作る")
    parser.add_argument("--out", type=Path, required=True)
    output = parser.parse_args().out
    output.mkdir(parents=True, exist_ok=True)
    pdfmetrics.registerFont(UnicodeCIDFont(FONT))
    make_rules(output / "rules.pdf")
    make_fees(output / "fees.pdf")


if __name__ == "__main__":
    main()
