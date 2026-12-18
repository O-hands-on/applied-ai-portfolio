import csv
import io
import json
import re
import sqlite3
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path

from orders import Fields, Reading, Values, validate_review

SCHEMA = """
CREATE TABLE IF NOT EXISTS orders (
    id INTEGER PRIMARY KEY,
    source TEXT NOT NULL,
    ai_values TEXT NOT NULL,
    draft_values TEXT NOT NULL,
    flags TEXT NOT NULL,
    candidates TEXT NOT NULL,
    reviewed_values TEXT
);
CREATE TABLE IF NOT EXISTS pages (
    order_id INTEGER NOT NULL REFERENCES orders(id),
    number INTEGER NOT NULL,
    image BLOB NOT NULL,
    ai_values TEXT NOT NULL,
    PRIMARY KEY (order_id, number)
);
"""


@dataclass
class Order:
    id: int
    source: str
    ai_values: Values
    draft: Values
    flags: dict[str, str]
    candidates: list[str]
    reviewed: Values | None


def encode(data: object) -> str:
    return json.dumps(data, ensure_ascii=False)


def csv_safe(value: str) -> str:
    # 空白や制御文字の後ろに数式の開始文字がある場合も文字列にする。
    stripped = value.lstrip()
    if stripped.startswith(("=", "+", "-", "@")) and not re.fullmatch(
            r"[+-]?[0-9]+(?:\.[0-9]+)?", value):
        return "'" + value
    return value


class Ledger:
    def __init__(self, path: Path) -> None:
        self.path = path
        with closing(self.connect()) as db:
            db.executescript(SCHEMA)

    def connect(self) -> sqlite3.Connection:
        db = sqlite3.connect(self.path)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys = ON")
        return db

    def add(self, source: str, images: list[bytes], reading: Reading,
            candidates: list[str], pages: list[Reading]) -> int:
        with closing(self.connect()) as db, db:
            cursor = db.execute(
                "INSERT INTO orders(source, ai_values, draft_values, flags, candidates) VALUES (?, ?, ?, ?, ?)",
                (source, encode(reading.ai_values), encode(reading.draft),
                 encode(reading.flags), encode(candidates)))
            order_id = int(cursor.lastrowid)
            db.executemany("INSERT INTO pages VALUES (?, ?, ?, ?)",
                           [(order_id, number, png, encode(page.ai_values))
                            for number, (png, page) in enumerate(zip(images, pages, strict=True), 1)])
        return order_id

    def listing(self) -> list[tuple[int, str, bool]]:
        with closing(self.connect()) as db:
            return [(row["id"], row["source"], bool(row["reviewed"]))
                    for row in db.execute("SELECT id, source, reviewed_values IS NOT NULL AS reviewed "
                                          "FROM orders ORDER BY id DESC")]

    def get(self, order_id: int) -> Order | None:
        with closing(self.connect()) as db:
            row = db.execute("SELECT * FROM orders WHERE id = ?", (order_id,)).fetchone()
        if row is None:
            return None
        return Order(row["id"], row["source"], json.loads(row["ai_values"]),
                     json.loads(row["draft_values"]), json.loads(row["flags"]),
                     json.loads(row["candidates"]),
                     json.loads(row["reviewed_values"]) if row["reviewed_values"] is not None else None)

    def page_numbers(self, order_id: int) -> list[int]:
        with closing(self.connect()) as db:
            return [row["number"] for row in db.execute(
                "SELECT number FROM pages WHERE order_id = ? ORDER BY number", (order_id,))]

    def page(self, order_id: int, number: int) -> bytes | None:
        with closing(self.connect()) as db:
            row = db.execute("SELECT image FROM pages WHERE order_id = ? AND number = ?",
                             (order_id, number)).fetchone()
        return row["image"] if row is not None else None

    def save(self, order_id: int, data: object, fields: Fields) -> bool:
        reviewed = validate_review(data, fields)
        with closing(self.connect()) as db, db:
            cursor = db.execute("UPDATE orders SET reviewed_values = ? WHERE id = ?",
                                (encode(reviewed), order_id))
            return cursor.rowcount == 1

    def reviewed_orders(self) -> list[tuple[Values, Values]]:
        with closing(self.connect()) as db:
            return [(json.loads(row["draft_values"]), json.loads(row["reviewed_values"]))
                    for row in db.execute("SELECT draft_values, reviewed_values FROM orders "
                                          "WHERE reviewed_values IS NOT NULL ORDER BY id")]

    def export(self, fields: Fields) -> bytes:
        output = io.StringIO(newline="")
        writer = csv.writer(output)
        writer.writerow([*map(csv_safe, fields.header.values()), *map(csv_safe, fields.lines.values())])
        for _, order in self.reviewed_orders():
            header = [csv_safe(order["header"].get(key, "")) for key in fields.header]
            for line in order["lines"]:
                writer.writerow(header + [csv_safe(line.get(key, "")) for key in fields.lines])
        return output.getvalue().encode("utf-8-sig")
