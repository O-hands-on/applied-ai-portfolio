import argparse
import json
import re
from functools import partial
from html import escape
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

from ledger import Ledger, Order
from orders import Fields, parse_json

STYLE = """
:root{font-family:system-ui,sans-serif;color:#172b3e;background:#edf2f6}
body{max-width:1440px;margin:0 auto;padding:20px clamp(12px,3vw,40px)}
nav{display:flex;gap:20px}a{color:#075482}main{margin-top:24px}
.review{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1fr);gap:20px}
.panel,li{background:white;border:1px solid #d1dde5;border-radius:10px;padding:16px}
h1,h2,h3{line-height:1.3}h2{margin:0 0 16px}img{display:block;width:100%;height:auto}
figure{margin:0 0 16px}figcaption{color:#415975;margin:0 0 8px}
label{display:grid;gap:4px;margin-bottom:8px}input,textarea,button{font:inherit;padding:6px 9px}
input,textarea{border:1px solid #9bafbf;border-radius:5px;width:100%;box-sizing:border-box}
textarea{resize:vertical}button{cursor:pointer;border:1px solid #839bad;border-radius:5px;background:white}
button[type=submit]{background:#12557b;color:white;border-color:#12557b}
#header{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:0 10px}
#candidates:not(:empty){margin:6px 0 16px;color:#12557b}
fieldset{border:1px solid #d1dde5;margin:12px 0;padding:10px;min-width:0;
display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:0 8px}
fieldset button{grid-column:1/-1;justify-self:start}
.flags,.flag,#message{color:#862e24}small{font-size:.82em}
ol{list-style:none;padding:0;display:grid;gap:8px}li{display:flex;justify-content:space-between}
.actions{display:flex;align-items:center;flex-wrap:wrap;gap:12px}
@media(max-width:760px){.review{grid-template-columns:1fr}}
@media(max-width:450px){fieldset{grid-template-columns:repeat(2,minmax(0,1fr))}}
"""

SCRIPT = """
const form = document.querySelector('#review-form');
const lines = document.querySelector('#lines');
const message = document.querySelector('#message');
const values = group => Object.fromEntries(
    Array.from(group.querySelectorAll('[name]'), input => [input.name, input.value])
);
document.querySelector('#add').addEventListener('click', () => {
    lines.append(document.querySelector('#line-template').content.cloneNode(true));
    lines.lastElementChild.querySelector('input').focus();
});
lines.addEventListener('click', event => {
    if (event.target.matches('[data-remove]')) event.target.closest('fieldset').remove();
});
document.querySelector('#candidates').addEventListener('click', event => {
    if (event.target.matches('[data-candidate]')) {
        const customer = document.querySelector('#header').querySelector('[name="customer"]');
        customer.value = event.target.dataset.candidate;
        customer.focus();
    }
});
form.addEventListener('submit', async event => {
    event.preventDefault();
    const submit = form.querySelector('button[type=submit]');
    submit.disabled = true;
    message.textContent = '';
    try {
        const response = await fetch(form.action, {
            method: 'POST',
            headers: {'Content-Type': 'application/json', 'X-Order-Review': '1'},
            body: JSON.stringify({
                header: values(document.querySelector('#header')),
                lines: Array.from(lines.querySelectorAll('fieldset'), values)
            })
        });
        if (response.ok) {
            location.search = '?saved=1';
        } else {
            message.textContent = (await response.json()).error;
        }
    } catch {
        message.textContent = '保存できませんでした。もう一度お試しください。';
    } finally {
        submit.disabled = false;
    }
});
"""


def page_html(title: str, content: str, *, script: bool = False) -> bytes:
    js = "<script src='/review.js' defer></script>" if script else ""
    return f"""<!doctype html><html lang="ja"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{escape(title)}</title><link rel="stylesheet" href="/style.css">{js}
<nav><a href="/">注文書一覧</a><a href="/orders.csv">確認済みCSVをダウンロード</a></nav>
<main>{content}</main></html>""".encode()


def listing_html(ledger: Ledger) -> bytes:
    entries = []
    for order_id, source, confirmed in ledger.listing():
        status = "確認済み" if confirmed else "未確認"
        entries.append(f'<li><a href="/orders/{order_id}">{escape(source)}</a><span>{status}</span></li>')
    content = "<ol>" + "".join(entries) + "</ol>" if entries else "<p>注文書はありません。</p>"
    return page_html("注文書一覧", "<h1>注文書一覧</h1>" + content)


def inputs(keys: dict[str, str], values: dict[str, str], prefix: str, flags: dict[str, str]) -> str:
    parts = []
    for key, label in keys.items():
        name, value = escape(key, quote=True), escape(values.get(key, ""), quote=True)
        field = (f'<textarea name="{name}" rows="2">{value}</textarea>' if key == "delivery_address"
                 else f'<input name="{name}" value="{value}">')
        reason = flags.get(f"{prefix}.{key}")
        hint = f'<small class="flag">要確認：{escape(reason)}</small>' if reason else ""
        parts.append(f"<label>{escape(label)}{field}{hint}</label>")
    return "".join(parts)


def line_html(fields: Fields, values: dict[str, str], index: int, flags: dict[str, str]) -> str:
    return ("<fieldset><legend>明細</legend>"
            + inputs(fields.lines, values, f"lines.{index}", flags)
            + '<button type="button" data-remove>この明細を削除</button></fieldset>')


def review_html(order: Order, pages: list[int], fields: Fields, *,
                reset: bool = False, saved: bool = False) -> bytes:
    values = order.ai_values if reset else (order.reviewed or order.draft)
    flags = order.flags if order.reviewed is None or reset else {}
    pictures = "".join(
        f'<figure><figcaption>{number}ページ</figcaption>'
        f'<img alt="原本の{number}ページ目" src="/orders/{order.id}/pages/{number}"></figure>'
        for number in pages)
    header = inputs(fields.header, values["header"], "header", flags)
    lines = "".join(line_html(fields, row, index, flags)
                    for index, row in enumerate(values["lines"] or [{}]))
    candidates = "".join(f'<button type="button" data-candidate="{escape(name, quote=True)}">'
                         f'{escape(name)}</button> ' for name in order.candidates)
    if candidates:
        candidates = "取引先の候補 " + candidates
    notices = "".join(f'<p class="flags">要確認：{escape(reason)}</p>'
                      for key, reason in flags.items()
                      if "." not in key or key.startswith("page.") or re.fullmatch(r"lines\.[0-9]+", key))
    status = "確認済み" if order.reviewed is not None else "未確認"
    action = f"/orders/{order.id}/save"
    return page_html("注文書の確認", f"""<h1>{escape(order.source)}</h1><p>{status}</p>
<div class="review">
<section class="panel"><h2>原本</h2>{pictures}</section>
<section class="panel"><h2>注文内容</h2>{notices}
<form id="review-form" action="{action}" method="post">
<div id="header">{header}</div><div id="candidates">{candidates}</div>
<div id="lines">{lines}</div>
<p><button type="button" id="add">明細を追加</button></p>
<div class="actions"><button type="submit">確認して保存</button>
<a href="/orders/{order.id}?ai=1">AI が読んだ値に戻す</a></div>
<p id="message" role="status">{"保存しました。" if saved else ""}</p></form>
<template id="line-template">{line_html(fields, {}, 0, {})}</template></section></div>""", script=True)


class ReviewHandler(BaseHTTPRequestHandler):
    def __init__(self, *args: object, ledger: Ledger, fields: Fields, host: str) -> None:
        self.ledger = ledger
        self.fields = fields
        self.host = host
        super().__init__(*args)

    def send_bytes(self, content: bytes, kind: str, status: int = 200,
                   download: bool = False) -> None:
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(content)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy",
                         "default-src 'self'; frame-ancestors 'none'; form-action 'self'")
        if download:
            self.send_header("Content-Disposition", 'attachment; filename="orders.csv"')
        self.end_headers()
        self.wfile.write(content)

    def error(self, status: int, message: str) -> None:
        self.send_bytes(json.dumps({"error": message}, ensure_ascii=False).encode(),
                        "application/json; charset=utf-8", status)

    def handle_host(self) -> bool:
        # ローカルの台帳を別のホスト名から参照できないようにする。
        if self.headers.get_all("Host") == [self.host]:
            return True
        self.error(403, "表示先のホストが一致しません")
        return False

    def do_GET(self) -> None:
        if not self.handle_host():
            return
        target = urlsplit(self.path)
        path = target.path
        if path == "/":
            self.send_bytes(listing_html(self.ledger), "text/html; charset=utf-8")
        elif path == "/style.css":
            self.send_bytes(STYLE.encode(), "text/css; charset=utf-8")
        elif path == "/review.js":
            self.send_bytes(SCRIPT.encode(), "text/javascript; charset=utf-8")
        elif path == "/orders.csv":
            self.send_bytes(self.ledger.export(self.fields), "text/csv; charset=utf-8", download=True)
        else:
            self.get_order_page(path, target.query)

    def get_order_page(self, path: str, query: str) -> None:
        page = re.fullmatch(r"/orders/([0-9]{1,18})/pages/([0-9]{1,9})", path)
        if page:
            image = self.ledger.page(int(page[1]), int(page[2]))
            if image is not None:
                self.send_bytes(image, "image/png")
                return
        order_path = re.fullmatch(r"/orders/([0-9]{1,18})", path)
        if order_path:
            order = self.ledger.get(int(order_path[1]))
            if order is not None:
                content = review_html(order, self.ledger.page_numbers(order.id), self.fields,
                                      reset=query == "ai=1", saved=query == "saved=1")
                self.send_bytes(content, "text/html; charset=utf-8")
                return
        if re.fullmatch(r"/orders/[0-9]{1,18}/save", path):
            self.reject_method()
            return
        self.error(404, "対象が見つかりません")

    def reject_method(self) -> None:
        self.error(405, "保存には POST を使ってください")

    do_PUT = do_PATCH = do_DELETE = do_HEAD = do_OPTIONS = reject_method

    def do_POST(self) -> None:
        if not self.handle_host():
            return
        path = re.fullmatch(r"/orders/([0-9]{1,18})/save", self.path)
        if not path:
            self.error(404, "保存先が見つかりません")
            return
        if (self.headers.get_all("X-Order-Review") != ["1"]
                or self.headers.get_content_type() != "application/json"):
            self.error(403, "注文書の確認画面から保存してください")
            return
        length = self.headers.get("Content-Length", "")
        if not re.fullmatch(r"[0-9]{1,7}", length) or not 0 < int(length) <= 1024 * 1024:
            self.error(400, "保存内容の大きさが不正です")
            return
        try:
            data = parse_json(self.rfile.read(int(length)).decode("utf-8"))
        except (ValueError, RecursionError):
            self.error(400, "保存内容を読み取れません")
            return
        try:
            saved = self.ledger.save(int(path[1]), data, self.fields)
        except ValueError as error:
            self.error(400, str(error))
            return
        if not saved:
            self.error(404, "対象が見つかりません")
            return
        self.send_bytes(b'{"saved":true}', "application/json")


def main() -> None:
    parser = argparse.ArgumentParser(description="注文書の確認画面を立ち上げる")
    parser.add_argument("--db", type=Path, required=True)
    parser.add_argument("--fields", type=Path, default=Path(__file__).with_name("fields.json"))
    parser.add_argument("--port", type=int, default=8000, choices=range(1, 65536),
                        metavar="PORT")
    args = parser.parse_args()
    ledger = Ledger(args.db)
    fields = Fields.load(args.fields)
    host = f"127.0.0.1:{args.port}"
    handler = partial(ReviewHandler, ledger=ledger, fields=fields, host=host)
    with ThreadingHTTPServer(("127.0.0.1", args.port), handler) as server:
        print(f"http://{host}/", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            return


if __name__ == "__main__":
    main()
