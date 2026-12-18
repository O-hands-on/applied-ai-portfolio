import argparse
import json
from pathlib import Path

import pdfplumber

from markdown_table import markdown_table


def extract_table(source: Path, definition_path: Path) -> str:
    definition = json.loads(definition_path.read_text(encoding="utf-8"))
    if not isinstance(definition, dict) or definition.get("source") != source.name:
        raise ValueError("表定義の資料名と PDF のファイル名が一致しません")
    page = definition.get("page")
    token = definition.get("header_token")
    columns = definition.get("columns")
    if (type(page) is not int or page < 1 or not isinstance(token, str) or not token.strip()
            or not isinstance(columns, dict) or not columns
            or not all(key.strip() and isinstance(value, str) and value.strip()
                       for key, value in columns.items())):
        raise ValueError("表定義にページ番号、識別語、列名の対応が必要です")

    with pdfplumber.open(source) as pdf:
        if page > len(pdf.pages):
            raise ValueError(f"指定したページ {page} が存在しません")
        tables = pdf.pages[page - 1].extract_tables()
    matches = [table for table in tables if any(token in (cell or "") for row in table for cell in row)]
    if len(matches) != 1:
        raise ValueError(f"識別語に一致した表が {len(matches)} 個あります。1 個に絞ってください")

    table = [[(cell or "").strip() for cell in row] for row in matches[0]]
    headers = [index for index, row in enumerate(table)
               if all(row.count(name) == 1 for name in columns)]
    if len(headers) != 1:
        raise ValueError("表定義の列名を持つ見出し行を一意に特定できません")
    header_index = headers[0]
    header = table[header_index]
    rows = table[header_index + 1:]
    if any(len(row) != len(header) for row in rows):
        raise ValueError("見出し行とデータ行で列数が一致しません")
    names = [columns.get(name, name) for name in header]
    return f"# {token}\n\n出典: {source.name}（ページ {page}）\n\n{markdown_table(names, rows)}\n"


def main() -> None:
    parser = argparse.ArgumentParser(description="罫線付き PDF の指定表を Markdown に変換する")
    parser.add_argument("source", type=Path)
    parser.add_argument("--def", dest="definition", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    try:
        markdown = extract_table(args.source, args.definition)
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(markdown, encoding="utf-8")
    except (ValueError, OSError) as error:
        parser.exit(1, f"{error}\n")


if __name__ == "__main__":
    main()
