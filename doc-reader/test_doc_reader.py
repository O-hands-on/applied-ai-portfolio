import csv
import json
import subprocess
import sys
from copy import deepcopy
from http.server import BaseHTTPRequestHandler, HTTPServer
from io import BytesIO, StringIO
from pathlib import Path
from threading import Thread

import pytest
from PIL import Image

from ledger import Ledger
from measure import count_changes
from orders import Fields, Reading, Values, customer_candidates, inspect, merge_pages, numeric
from read import page_images
from web import ReviewHandler

ROOT = Path(__file__).parent
FIELDS = Fields.load(ROOT / "fields.json")
HOST = "127.0.0.1:8000"
SOURCE = '<注文書 "見本">.pdf'


def order() -> Values:
    return {
        "header": {"customer": "あおば見本部材", "order_number": "=1+2", "order_date": "2035-04-02",
                   "delivery_date": "2035-04-12", "delivery_address": "架空区 1号棟"},
        "lines": [{"name": "+見本", "code": " -部材", "quantity": "47 x 120 x 448 -1",
                   "unit_price": "-5"}],
    }


@pytest.fixture
def record(tmp_path: Path) -> tuple[Ledger, int, Reading]:
    ledger = Ledger(tmp_path / "reader.db")
    reading = inspect(json.dumps(order()), FIELDS)
    order_id = ledger.add(SOURCE, [b"sample-png"], reading, ['"><候補>'], [reading])
    return ledger, order_id, reading


@pytest.mark.parametrize("raw", ['{', 'null', '[]', '{"header":{},"header":{}}',
                                  '{"header":{},"lines":[{"quantity":NaN}]}'])
def test_broken_output(raw: str) -> None:
    result = inspect(raw, FIELDS)
    assert "document" in result.flags
    assert all(not value for value in result.draft["header"].values())


def test_unknown_and_bad_fields() -> None:
    result = inspect(
        '{"header":{"customer":false,"other":"不要"},"lines":[{"name":"見本","quantity":true,'
        '"unit_price":1e999999999,"code":"\\ud800","extra":"不要"}]}', FIELDS)
    assert result.draft["lines"] == [{"name": "見本", "code": "", "quantity": "", "unit_price": ""}]
    assert result.draft["header"]["customer"] == ""
    assert {"header", "header.customer", "lines.0", "lines.0.quantity", "lines.0.unit_price",
            "lines.0.code"} <= result.flags.keys()


@pytest.mark.parametrize(("original", "expected"), [
    ("47 x 120 x 448 -1", "1"), ("４７×１２０×４４８－１２", "12"), ("-5", "-5"),
    ("1,240.500", "1240.5"), ("1,2", None), ("47 x 120 x 448", None),
])
def test_numeric(original: str, expected: str | None) -> None:
    assert numeric(original, dimensions=True) == expected


def test_own_values_and_candidate() -> None:
    data = order()
    data["header"]["customer"] = FIELDS.own["customer"]
    data["header"]["delivery_address"] = "\n".join(
        (FIELDS.own["address"], FIELDS.own["phone"], "架空区 2号棟"))
    result = inspect(json.dumps(data), FIELDS)
    assert result.ai_values["header"]["customer"] == FIELDS.own["customer"]
    assert result.draft["header"]["customer"] == ""
    assert result.draft["header"]["delivery_address"] == "架空区 2号棟"
    assert "header.delivery_address" in result.flags
    assert customer_candidates("あおば 見本部材", ["あおば見本部材室", "こもれび架空工房"]) == ["あおば見本部材室"]
    assert customer_candidates("", ["あおば見本部材室"]) == []


def test_page_merge_flags_conflicting_header() -> None:
    first = inspect(json.dumps(order()), FIELDS)
    data = order()
    data["header"]["customer"] = "別の見本"
    data["lines"][0]["quantity"] = "不明"
    second = inspect(json.dumps(data), FIELDS)
    merged = merge_pages([first, second], FIELDS)
    assert merged.draft["header"]["customer"] == "あおば見本部材"
    assert merged.flags["header.customer"] == "ページ間で値が異なります"
    assert len(merged.draft["lines"]) == 2
    assert "lines.1.quantity" in merged.flags
    assert merged.ai_values["lines"][1]["quantity"] == "不明"
    assert merged.draft["lines"][1]["quantity"] == ""


def test_ledger_review_export_and_measure(record: tuple[Ledger, int, Reading]) -> None:
    ledger, order_id, reading = record
    ledger.add("未確認.pdf", [b"other"], reading, [], [reading])
    assert len(list(csv.reader(StringIO(ledger.export(FIELDS).decode("utf-8-sig"))))) == 1
    reviewed = deepcopy(reading.draft)
    reviewed["header"]["customer"] = "@取引先"
    assert ledger.save(order_id, reviewed, FIELDS)
    stored = ledger.get(order_id)
    assert stored is not None and stored.reviewed == reviewed
    assert stored.ai_values["lines"][0]["quantity"] == "47 x 120 x 448 -1"
    assert stored.ai_values["header"]["customer"] == "あおば見本部材"
    assert count_changes(*ledger.reviewed_orders()[0]) == (1, 9)
    exported = ledger.export(FIELDS)
    assert exported.startswith(b"\xef\xbb\xbf")
    rows = list(csv.reader(StringIO(exported.decode("utf-8-sig"))))
    assert len(rows) == 2
    assert rows[1][0:2] == ["'@取引先", "'=1+2"]
    assert rows[1][-4:] == ["'+見本", "'-部材", "1", "-5"]


def request(ledger: Ledger, method: str, path: str, body: bytes = b"",
            *, review_header: bool = False, host: str = HOST) -> tuple[int, bytes]:
    # TCP サーバーを立てず、実際の HTTP リクエスト解析と応答を通す。
    headers = f"{method} {path} HTTP/1.1\r\nHost: {host}\r\n"
    headers += f"Content-Type: application/json\r\nContent-Length: {len(body)}\r\n"
    if review_header:
        headers += "X-Order-Review: 1\r\n"
    incoming = BytesIO(headers.encode() + b"\r\n" + body)
    outgoing = BytesIO()

    class Handler(ReviewHandler):
        def setup(self) -> None:
            self.rfile = incoming
            self.wfile = outgoing

        def finish(self) -> None:
            pass

        def log_message(self, format: str, *args: object) -> None:
            pass

    Handler(None, ("127.0.0.1", 8000), None, ledger=ledger, fields=FIELDS, host=HOST)
    response = outgoing.getvalue()
    return int(response.split(b" ", 2)[1]), response.split(b"\r\n\r\n", 1)[1]


def test_web_review_and_escaping(record: tuple[Ledger, int, Reading]) -> None:
    ledger, order_id, reading = record
    path = f"/orders/{order_id}"
    code, html = request(ledger, "GET", "/")
    assert code == 200 and "未確認".encode() in html
    assert b'&lt;' in html and SOURCE.encode() not in html
    code, html = request(ledger, "GET", path)
    assert code == 200 and b'&quot;&gt;&lt;' in html
    assert f'{path}/pages/1'.encode() in html
    assert request(ledger, "GET", path + "/pages/1") == (200, b"sample-png")

    reviewed = deepcopy(reading.draft)
    reviewed["header"]["customer"] = '"><script>見本</script>'
    body = json.dumps(reviewed).encode()
    save = path + "/save"
    for method in ("GET", "PUT", "DELETE"):
        assert request(ledger, method, save, body, review_header=True)[0] == 405
    assert request(ledger, "POST", save, body)[0] == 403
    assert request(ledger, "POST", save, body, review_header=True, host="other.test")[0] == 403
    assert request(ledger, "POST", save, b"{}", review_header=True)[0] == 400
    assert ledger.get(order_id).reviewed is None
    assert request(ledger, "POST", save, body, review_header=True)[0] == 200
    assert b"<script>" not in request(ledger, "GET", path)[1]
    assert b"&lt;script&gt;" in request(ledger, "GET", path)[1]
    assert b"47 x 120 x 448 -1" in request(ledger, "GET", path + "?ai=1")[1]
    assert ledger.get(order_id).reviewed == reviewed
    assert "確認済み".encode() in request(ledger, "GET", "/")[1]
    assert request(ledger, "GET", "/orders.csv")[1].startswith(b"\xef\xbb\xbf")


def test_sample_import_pdf_and_image(tmp_path: Path) -> None:
    samples = tmp_path / "samples"
    db = tmp_path / "ledger.db"
    subprocess.run([sys.executable, str(ROOT / "make_samples.py"), "--out", str(samples)], check=True)
    pdf = samples / "order-01.pdf"
    png = samples / "order-02.png"
    for file in (pdf, png):
        assert list(page_images(file))[0].startswith(b"\x89PNG")
    subprocess.run([sys.executable, str(ROOT / "read.py"), str(pdf), str(png),
                    "--db", str(db), "--engine", "fake",
                    "--answers", str(samples / "answers.json")], check=True)
    ledger = Ledger(db)
    assert len(ledger.listing()) == 2
    assert ledger.get(1).candidates == ["あおば見本部材室"]
    assert ledger.get(2).draft["header"]["delivery_address"] == ""


def record_chat_requests() -> tuple[HTTPServer, list[dict[str, object]]]:
    received: list[dict[str, object]] = []

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self) -> None:
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            received.append({"path": self.path, "model": body["model"]})
            self.send_response(503)
            self.end_headers()

        def log_message(self, *args: object) -> None:
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    Thread(target=server.serve_forever, daemon=True).start()
    return server, received


def test_cli_sends_to_given_ollama_url(tmp_path: Path) -> None:
    image = tmp_path / "order.png"
    Image.new("RGB", (64, 64), "white").save(image)
    server, received = record_chat_requests()
    try:
        subprocess.run([sys.executable, str(ROOT / "read.py"), str(image), "--db", str(tmp_path / "ledger.db"),
                        "--engine", "ollama", "--model", "test-model",
                        "--ollama-url", f"http://127.0.0.1:{server.server_port}"], check=True)
    finally:
        server.shutdown()
        server.server_close()
    assert received == [{"path": "/api/chat", "model": "test-model"}]
    assert len(Ledger(tmp_path / "ledger.db").listing()) == 1
