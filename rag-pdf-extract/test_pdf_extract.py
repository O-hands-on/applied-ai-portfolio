import json
from pathlib import Path
import subprocess
import sys

import pytest
from reportlab.lib.pagesizes import A4
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.cidfonts import UnicodeCIDFont
from reportlab.pdfgen.canvas import Canvas

from extract_table import extract_table
from make_samples import FONT
from split_articles import normalize_text, write_chunks

HERE = Path(__file__).resolve().parent


@pytest.fixture(scope="module")
def samples(tmp_path_factory: pytest.TempPathFactory) -> Path:
    folder = tmp_path_factory.mktemp("samples")
    subprocess.run([sys.executable, str(HERE / "make_samples.py"), "--out", str(folder)], check=True)
    return folder


def read_records(folder: Path) -> list[dict]:
    return [json.loads(line) for line in (folder / "chunks.jsonl").read_text(encoding="utf-8").splitlines()]


@pytest.fixture
def records(samples: Path, tmp_path: Path) -> list[dict]:
    write_chunks(samples / "rules.pdf", tmp_path)
    return read_records(tmp_path)


def test_contents_commentary_appendix_and_quotation(records: list[dict]) -> None:
    articles = [record for record in records if record["kind"] == "article"]
    assert len(articles) == 20
    assert articles[0]["title"] == "第1条（目的）"
    assert not any(1 in record["pages"] for record in records)

    explanation, = (record for record in records if record["kind"] == "commentary")
    assert explanation["title"] == "【第9条 利用票の解説】"
    assert "第3条（記録）" in explanation["markdown"]
    assert "記録票を所定の棚に置く。" in explanation["markdown"]
    rule = next(record for record in articles if record["title"].startswith("第9条"))
    assert "記入欄を設ける考え方" not in rule["markdown"]

    appendix, = (record for record in records if record["kind"] == "appendix")
    assert appendix["title"] == "附則 第1条（施行）"
    assert appendix["pages"] == [5]


def test_spaced_table_and_empty_field(records: list[dict]) -> None:
    table = next(record["markdown"] for record in records if record["title"].startswith("第8条"))
    assert "| 区分 | 午前 | 午後 |\n| --- | --- | --- |" in table
    assert "| 平日 | 6 | 8 |" in table
    form = next(record["markdown"] for record in records if record["title"].startswith("第9条"))
    assert "月額［空欄］円" in form
    assert normalize_text("1 0 0 円と2 回") == "100円と2回"


@pytest.mark.parametrize("bad_row", [
    ((48, "平日"), (158, "6")),
    ((48, "平日"), (179, "6"), (248, "8")),
    ((48, "平日"),),
])
def test_misaligned_table_stays_text(tmp_path: Path, bad_row: tuple[tuple[int, str], ...]) -> None:
    source = tmp_path / "uneven.pdf"
    pdfmetrics.registerFont(UnicodeCIDFont(FONT))
    pdf = Canvas(str(source), pagesize=A4)
    pdf.setFont(FONT, 12)
    pdf.drawString(48, 780, "第1条（利用枠）")
    pdf.drawString(48, 755, "利用枠は以下のとおりとする。")
    for y, row in (
        (730, ((48, "区分"), (158, "午前"), (248, "午後"))),
        (710, bad_row),
        (690, ((48, "休日"), (158, "3"), (248, "4"))),
    ):
        for x, cell in row:
            pdf.drawString(x, y, cell)
    pdf.save()
    output = tmp_path / "out"
    write_chunks(source, output)
    record, = read_records(output)
    assert "| --- |" not in record["markdown"]
    assert "区分  午前  午後" in record["markdown"]
    assert "\n" + "  ".join(cell for _, cell in bad_row) + "\n" in record["markdown"]
    assert "休日  3  4" in record["markdown"]


def test_contents_on_same_page_as_text_and_page_range(tmp_path: Path) -> None:
    source = tmp_path / "same-page.pdf"
    pdfmetrics.registerFont(UnicodeCIDFont(FONT))
    pdf = Canvas(str(source), pagesize=A4)
    pdf.setFont(FONT, 12)
    for y, text in (
        (800, "目次"), (780, "第１条（対象）"), (760, "第２条（時間）"),
        (740, "附則"), (720, "第１条（開始）"), (680, "第１条（対象）"),
        (660, "作業室を対象とする。"),
    ):
        pdf.drawString(48, y, text)
    pdf.showPage()
    pdf.setFont(FONT, 12)
    pdf.drawString(48, 800, "第１条の対象には受付を含む。")
    pdf.drawString(48, 780, "第二条（時間） 受付時間は掲示する。")
    pdf.save()
    output = tmp_path / "out"
    write_chunks(source, output)
    first, second = read_records(output)
    assert first["kind"] == "article"
    assert first["pages"] == [1, 2]
    assert "第１条の対象には受付を含む。" in first["markdown"]
    assert second["title"] == "第二条（時間）"


def test_jsonl_matches_markdown_files(samples: Path, tmp_path: Path) -> None:
    subprocess.run([
        sys.executable, str(HERE / "split_articles.py"), str(samples / "rules.pdf"), "--out", str(tmp_path),
    ], check=True)
    records = read_records(tmp_path)
    assert len(records) == len(list(tmp_path.glob("*.md"))) == 22
    for record in records:
        assert set(record) == {"id", "title", "kind", "source", "pages", "markdown"}
        assert record["source"] == "rules.pdf"
        assert all(isinstance(page, int) and page > 0 for page in record["pages"])
        text = (tmp_path / f'{record["id"]}.md').read_text(encoding="utf-8")
        assert text == record["markdown"]
        assert text.startswith(f'# {record["title"]}\n\n出典: rules.pdf')


def test_selects_only_the_table_with_header_token(samples: Path, tmp_path: Path) -> None:
    out = tmp_path / "fees.md"
    subprocess.run([
        sys.executable, str(HERE / "extract_table.py"), str(samples / "fees.pdf"),
        "--def", str(HERE / "tables/fees.json"), "--out", str(out),
    ], check=True)
    result = out.read_text(encoding="utf-8")
    assert "| 利用区分 | 料金（単位） |" in result
    assert "| 小型 | 120 |" in result
    assert "| 小型 | 90 |" not in result


@pytest.mark.parametrize(("token", "count"), [("存在しない識別語", 0), ("料金単位", 2)])
def test_rejects_missing_or_ambiguous_table(samples: Path, tmp_path: Path, token: str, count: int) -> None:
    definition = json.loads((HERE / "tables/fees.json").read_text(encoding="utf-8"))
    definition["header_token"] = token
    path = tmp_path / "definition.json"
    path.write_text(json.dumps(definition, ensure_ascii=False), encoding="utf-8")
    with pytest.raises(ValueError, match=rf"{count} 個"):
        extract_table(samples / "fees.pdf", path)
