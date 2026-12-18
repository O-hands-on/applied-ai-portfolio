import argparse
from bisect import bisect_left, bisect_right
from dataclasses import dataclass, field
import json
from pathlib import Path
import re

import pdfplumber

from markdown_table import markdown_table

NUMBER = r"[0-9０-９〇零一二三四五六七八九十百千]+"
ARTICLE = re.compile(rf"^第[ \u3000]*(?P<number>{NUMBER})[ \u3000]*条"
                     r"(?:(?:[ \u3000]*(?P<label>（[^）]+）|\([^)]+\)))|(?=\s|$))"
                     r"(?P<body>.*)$")
COMMENT = re.compile(rf"^(?P<title>【第\s*{NUMBER}\s*条[^】]*】)(?P<body>.*)$")
APPENDIX = re.compile(r"^附\s*則(?:\s*[（(].*[）)])?$")
NUMERIC_CELL = re.compile(r"[+＋−－-]?[0-9０-９][0-9０-９,.，．]*"
                          r"(?:[%％円日件回人個枚]|時間)?$")


@dataclass(frozen=True)
class Cell:
    text: str
    left: float
    right: float


@dataclass(frozen=True)
class Line:
    text: str
    page: int
    top: float = 0
    cells: tuple[Cell, ...] = ()


@dataclass
class Chunk:
    title: str
    kind: str
    page: int
    body: list[Line] = field(default_factory=list)
    number: int | None = None


def article_number(value: str) -> int:
    if value.isdecimal():
        return int(value)
    digits = dict(zip("〇零一二三四五六七八九", (0, 0, *range(1, 10))))
    units = {"十": 10, "百": 100, "千": 1000}
    if not any(char in units for char in value):
        return int("".join(str(digits.get(char, char)) for char in value))
    total, digit = 0, None
    for char in value:
        if char in units:
            total += (1 if digit is None else digit) * units[char]
            digit = None
        else:
            digit = int(char) if char.isdecimal() else digits[char]
    return total + (digit or 0)


def split_cells(words: list[dict[str, str | float]]) -> tuple[Cell, ...]:
    cells: list[Cell] = []
    for word in words:
        cell = Cell(str(word["text"]), float(word["x0"]), float(word["x1"]))
        if cells and cell.left - cells[-1].right < 12:
            previous = cells.pop()
            cells.append(Cell(f"{previous.text} {cell.text}", previous.left, cell.right))
        else:
            cells.append(cell)
    return tuple(cells)


def pdf_lines(source: Path) -> list[Line]:
    lines = []
    with pdfplumber.open(source) as pdf:
        for page in pdf.pages:
            # 行の文字列は原文に使い、広い空白と表の列位置だけを座標から補う。
            words = sorted(page.extract_words(), key=lambda word: (word["top"] + word["bottom"]) / 2)
            centers = [(word["top"] + word["bottom"]) / 2 for word in words]
            for item in page.extract_text_lines(return_chars=False):
                start = bisect_left(centers, item["top"])
                end = bisect_right(centers, item["bottom"])
                row = [word for word in words[start:end]
                       if item["x0"] - 1 <= word["x0"] and word["x1"] <= item["x1"] + 1]
                cells = split_cells(sorted(row, key=lambda word: word["x0"]))
                text = item["text"] if len(cells) < 2 else "  ".join(cell.text for cell in cells)
                lines.append(Line(text, page.page_number, item["top"], cells))
    if not lines:
        raise ValueError("PDF に抽出できる文字がありません")
    return lines


def normalize_text(text: str) -> str:
    text = re.sub(r"(?<=[^\s\d])[ \u3000]{2,}(?=円|時間|日間|か月|％|%)", "［空欄］", text)
    # 広い空白は表や段組の区切りにもなるため、数字に接した狭い字間だけを詰める。
    return re.sub(r"(?<=\d)[ \u3000](?=[\d,.，．円条年月日時分秒件回人個枚%％])", "", text)


def table_candidate(line: Line) -> bool:
    return len(line.cells) >= 2 and all(
        len(cell.text) <= 16 and not re.search(r"[。！？]", cell.text) for cell in line.cells
    )


def render_table(lines: list[Line]) -> str | None:
    rows = [line.cells for line in lines]
    if len(rows) < 2 or not any(NUMERIC_CELL.fullmatch(cell.text) for row in rows for cell in row):
        return None
    if any(len(row) != len(rows[0]) for row in rows):
        return None
    for column in zip(*rows):
        left, right = [cell.left for cell in column], [cell.right for cell in column]
        if max(left) - min(left) > 4 and max(right) - min(right) > 4:
            return None
    values = [[normalize_text(cell.text) for cell in row] for row in rows]
    return markdown_table(values[0], values[1:])


def render_body(lines: list[Line]) -> str:
    parts: list[str] = []
    block: list[Line] = []
    for line in lines:
        if block:
            previous = block[-1]
            nearby = line.page == previous.page and line.top - previous.top <= 35
            # 1 セルだけの短い行も列位置に沿う場合は検査に含める。
            # 欠けた行を境に表を分けると、その欠けを見逃してしまう。
            partial = len(line.cells) == 1 and len(line.text) <= 16 and not re.search(r"[。！？]", line.text)
            aligned = partial and any(abs(line.cells[0].left - cell.left) <= 4 for cell in block[0].cells)
            if not nearby or not (table_candidate(line) or aligned):
                parts.append(render_block(block))
                block = []
        if block or table_candidate(line):
            block.append(line)
        else:
            parts.append(normalize_text(line.text))
    if block:
        parts.append(render_block(block))
    return "\n".join(parts)


def render_block(lines: list[Line]) -> str:
    table = render_table(lines)
    if table:
        return f"\n{table}\n"
    return "\n".join(normalize_text(line.text) for line in lines)


def split_articles(lines: list[Line]) -> list[Chunk]:
    chunks: list[Chunk] = []
    current: Chunk | None = None
    appendix = False
    in_contents = False
    last_number = 0

    def finish_chunk() -> None:
        nonlocal last_number
        if current is not None and current.body:
            chunks.append(current)
            if current.number is not None:
                last_number = current.number

    for line in lines:
        text = line.text.strip()
        if not text:
            continue
        if text == "目次":
            in_contents = True
            continue
        if APPENDIX.fullmatch(text):
            if in_contents:
                continue
            finish_chunk()
            appendix, last_number = True, 0
            current = Chunk(text, "appendix", line.page)
            continue
        comment = COMMENT.fullmatch(text)
        if comment:
            finish_chunk()
            current = Chunk(comment["title"], "commentary", line.page)
            if comment["body"].strip():
                current.body.append(Line(comment["body"].strip(), line.page, line.top))
                in_contents = False
            continue
        article = ARTICLE.fullmatch(text)
        if article:
            number = article_number(article["number"])
            previous = current.number if current and current.body and current.number is not None else last_number
            if number >= previous:
                # 本文のない見出しは、目次のページ位置に関係なく出力しない。
                finish_chunk()
                kind, prefix = ("appendix", "附則 ") if appendix else ("article", "")
                current = Chunk(f'{prefix}第{article["number"]}条{article["label"] or ""}',
                                kind, line.page, number=number)
                if article["body"].strip():
                    current.body.append(Line(article["body"].strip(), line.page, line.top))
                    in_contents = False
                continue
        if current is not None:
            current.body.append(line)
            in_contents = False

    finish_chunk()
    return chunks


def write_chunks(source: Path, output: Path) -> None:
    chunks = split_articles(pdf_lines(source))
    if not chunks:
        raise ValueError("本文のある条文や解説が見つかりません")
    output.mkdir(parents=True, exist_ok=True)
    if any(int(match[1]) > len(chunks) for path in output.glob("chunk-*.md")
           if (match := re.fullmatch(r"chunk-(\d+)\.md", path.name))):
        raise ValueError("前回のチャンクが残ります。新しい出力フォルダを指定してください")
    with (output / "chunks.jsonl").open("w", encoding="utf-8") as index:
        for position, chunk in enumerate(chunks, 1):
            chunk_id = f"chunk-{position:03}"
            pages = sorted({chunk.page, *(line.page for line in chunk.body)})
            page_label = "、".join(map(str, pages))
            body = render_body(chunk.body).strip("\n")
            markdown = f"# {chunk.title}\n\n出典: {source.name}（ページ {page_label}）\n\n{body}\n"
            (output / f"{chunk_id}.md").write_text(markdown, encoding="utf-8")
            record = {"id": chunk_id, "title": chunk.title, "kind": chunk.kind,
                      "source": source.name, "pages": pages, "markdown": markdown}
            index.write(json.dumps(record, ensure_ascii=False) + "\n")


def main() -> None:
    parser = argparse.ArgumentParser(description="PDF の条文を Markdown と JSONL に分割する")
    parser.add_argument("source", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    try:
        write_chunks(args.source, args.out)
    except (ValueError, OSError) as error:
        parser.exit(1, f"{error}\n")


if __name__ == "__main__":
    main()
