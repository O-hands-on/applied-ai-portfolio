import csv
import json
import re
import unicodedata
from dataclasses import dataclass
from decimal import Decimal
from difflib import SequenceMatcher
from pathlib import Path
from typing import TypedDict

NUMBER = r"[+-]?(?:[0-9]+|[0-9]{1,3}(?:,[0-9]{3})+)(?:\.[0-9]+)?"
DIMENSIONS = re.compile(r"(?:[0-9]+(?:\.[0-9]+)?\s*[xX×]\s*){1,3}"
                        r"[0-9]+(?:\.[0-9]+)?\s*-\s*([0-9]+)")


class Values(TypedDict):
    header: dict[str, str]
    lines: list[dict[str, str]]


@dataclass(frozen=True)
class Fields:
    header: dict[str, str]
    lines: dict[str, str]
    own: dict[str, str]

    @classmethod
    def load(cls, path: Path) -> "Fields":
        return cls(**json.loads(path.read_text(encoding="utf-8")))


@dataclass
class Reading:
    ai_values: Values
    draft: Values
    flags: dict[str, str]


def normalize(text: str) -> str:
    return unicodedata.normalize("NFKC", text).strip()


def numeric(text: str, *, dimensions: bool = False) -> str | None:
    text = normalize(text)
    match = DIMENSIONS.fullmatch(text) if dimensions else None
    if match:
        text = match[1]
    if not re.fullmatch(NUMBER, text):
        return None
    # Decimal の固定小数点表記で桁を保ち、通貨の浮動小数点誤差を避ける。
    number = Decimal(text.replace(",", ""))
    value = format(number, "f")
    return value.rstrip("0").rstrip(".") if "." in value else value


def valid_text(value: object) -> bool:
    return isinstance(value, str) and not any(0xD800 <= ord(char) <= 0xDFFF or char == "\x00"
                                               for char in value)


def blank(fields: Fields) -> Values:
    return {"header": dict.fromkeys(fields.header, ""), "lines": []}


def unique_object(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result: dict[str, object] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("JSON に重複した項目があります")
        result[key] = value
    return result


def reject_constant(value: str) -> None:
    raise ValueError(f"JSON に無効な数値があります: {value}")


def parse_json(raw: str) -> object:
    return json.loads(raw, object_pairs_hook=unique_object,
                      parse_float=Decimal, parse_constant=reject_constant)


def read_fields(source: object, keys: dict[str, str], prefix: str,
                flags: dict[str, str]) -> tuple[dict[str, str], dict[str, str]]:
    raw_values = dict.fromkeys(keys, "")
    corrected = raw_values.copy()
    if not isinstance(source, dict):
        source = {}
        flags[prefix] = "項目のまとまりを読み取れません"
    if source.keys() - keys.keys():
        flags[prefix] = "設定にない項目を除きました"
    for key in keys:
        value = source.get(key)
        if key in ("quantity", "unit_price"):
            if type(value) is int:
                value = str(value)
            elif isinstance(value, Decimal) and abs(value.as_tuple().exponent) <= 1000:
                # 指数だけが大きな入力から大量の文字列を作らない。
                value = format(value, "f")
        if not isinstance(value, str) or not valid_text(value) or not value.strip():
            flags[f"{prefix}.{key}"] = "空欄または形式不明"
            continue
        raw_values[key] = value
        if key in ("quantity", "unit_price"):
            converted = numeric(value, dimensions=key == "quantity")
            if converted is None:
                flags[f"{prefix}.{key}"] = "数に変換できません"
                continue
            corrected[key] = converted
        else:
            corrected[key] = value.strip()
    return raw_values, corrected


def remove_own(value: str, own: dict[str, str]) -> str:
    # 文中の部分一致では納品先まで消えるため、値全体と改行単位だけを照合する。
    normalized_own = {normalize(entry).casefold() for entry in own.values() if entry.strip()}
    return "\n".join(line for line in value.splitlines()
                     if normalize(line).casefold() not in normalized_own).strip()


def inspect(raw: str, fields: Fields) -> Reading:
    try:
        data = parse_json(raw)
    except (ValueError, TypeError, RecursionError):
        data = None
    if not isinstance(data, dict):
        return Reading(blank(fields), blank(fields), {"document": "応答を JSON として読み取れません"})
    flags = {}
    if data.keys() - {"header", "lines"}:
        flags["document"] = "設定にない項目を除きました"
    original, header = read_fields(data.get("header"), fields.header, "header", flags)
    for key in ("customer", "delivery_address"):
        clean = remove_own(header[key], fields.own)
        if clean != header[key]:
            header[key] = clean
            flags[f"header.{key}"] = "自社の値を除きました"
    ai_rows, rows = [], []
    if not isinstance(data.get("lines"), list) or not data["lines"]:
        flags["lines"] = "明細を読み取れません"
    else:
        for index, row in enumerate(data["lines"]):
            ai_row, clean_row = read_fields(row, fields.lines, f"lines.{index}", flags)
            ai_rows.append(ai_row)
            rows.append(clean_row)
    return Reading({"header": original, "lines": ai_rows}, {"header": header, "lines": rows}, flags)


def merge_pages(pages: list[Reading], fields: Fields) -> Reading:
    merged = Reading(blank(fields), blank(fields), {})
    for page_number, page in enumerate(pages, 1):
        offset = len(merged.draft["lines"])
        for key, reason in page.flags.items():
            match = re.match(r"lines\.([0-9]+)(.*)", key)
            if match:
                key = f"lines.{offset + int(match[1])}{match[2]}"
            elif key in ("document", "lines") or (key.startswith("header") and page_number > 1):
                key = f"page.{page_number}.{key}"
            merged.flags[key] = reason
        for key in fields.header:
            current = merged.draft["header"][key]
            next_value = page.draft["header"][key]
            if not merged.ai_values["header"][key] or (next_value and not current):
                merged.ai_values["header"][key] = page.ai_values["header"][key]
            if not current:
                merged.draft["header"][key] = next_value
            elif next_value and current != next_value:
                merged.flags[f"header.{key}"] = "ページ間で値が異なります"
        merged.ai_values["lines"].extend(page.ai_values["lines"])
        merged.draft["lines"].extend(page.draft["lines"])
    return merged


def load_customers(path: Path) -> list[str]:
    with path.open(encoding="utf-8-sig", newline="") as source:
        return [row["customer"] for row in csv.DictReader(source)]


def customer_candidates(value: str, customers: list[str]) -> list[str]:
    key = "".join(normalize(value).casefold().split())
    if not key:
        return []
    scores = [(SequenceMatcher(None, key, "".join(normalize(name).casefold().split()),
                               autojunk=False).ratio(), name) for name in set(customers)]
    return [name for score, name in sorted(scores, key=lambda row: (-row[0], row[1]))
            if score >= .55][:3]


def validate_review(data: object, fields: Fields) -> Values:
    if (not isinstance(data, dict) or data.keys() != {"header", "lines"}
            or not isinstance(data["lines"], list) or not data["lines"]):
        raise ValueError("確認済みにするには明細が1行以上必要です")
    header = review_row(data["header"], fields.header)
    lines = [review_row(row, fields.lines) for row in data["lines"]]
    return {"header": header, "lines": lines}


def review_row(value: object, keys: dict[str, str]) -> dict[str, str]:
    if not isinstance(value, dict) or value.keys() != keys.keys():
        raise ValueError("画面の項目を確認してください")
    result = {}
    for key, label in keys.items():
        text = value[key]
        if not isinstance(text, str) or not valid_text(text):
            raise ValueError(f"{label}の形式を確認してください")
        text = text.strip()
        if text and key in ("quantity", "unit_price"):
            converted = numeric(text, dimensions=key == "quantity")
            if converted is None:
                raise ValueError(f"{label}を数で入力してください")
            text = converted
        result[key] = text
    return result
