import argparse
import base64
import json
from dataclasses import dataclass
from io import BytesIO
from pathlib import Path
from typing import Iterator, Protocol
from urllib.request import Request, urlopen

import pypdfium2 as pdfium
from PIL import Image, ImageOps

from ledger import Ledger
from orders import Fields, Reading, customer_candidates, inspect, load_customers, merge_pages


class Engine(Protocol):
    def read(self, image: bytes, source: str, page: int, fields: Fields) -> str: ...


@dataclass
class FakeEngine:
    answers: dict[str, list[object]]

    def read(self, image: bytes, source: str, page: int, fields: Fields) -> str:
        value = self.answers[Path(source).stem][page - 1]
        return value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)


def output_schema(fields: Fields) -> dict[str, object]:
    def row_schema(keys: dict[str, str]) -> dict[str, object]:
        properties = {key: {"type": ["string", "null"], "description": label}
                      for key, label in keys.items()}
        return {"type": "object", "properties": properties, "required": list(keys),
                "additionalProperties": False}
    return {
        "type": "object",
        "properties": {"header": row_schema(fields.header),
                       "lines": {"type": "array", "items": row_schema(fields.lines)}},
        "required": ["header", "lines"], "additionalProperties": False,
    }


@dataclass
class OllamaEngine:
    model: str
    url: str = "http://127.0.0.1:11434"
    timeout: float = 60

    def read(self, image: bytes, source: str, page: int, fields: Fields) -> str:
        schema = output_schema(fields)
        data = {
            "model": self.model, "stream": False, "format": schema,
            "messages": [{"role": "user", "images": [base64.b64encode(image).decode("ascii")],
                          "content": "この注文書の1ページから項目を読み取ってください。"
                          "読めない値は null とし、見える明細を上から順に転記してください。"
                          "数量や単価も表記を変えずに転記してください。\n"
                          + json.dumps(schema, ensure_ascii=False)}],
        }
        request = Request(self.url.rstrip("/") + "/api/chat", data=json.dumps(data).encode(),
                          headers={"Content-Type": "application/json"})
        with urlopen(request, timeout=self.timeout) as response:
            return json.load(response)["message"]["content"]


def to_png(image: Image.Image) -> bytes:
    with BytesIO() as buffer:
        image.convert("RGB").save(buffer, format="PNG")
        return buffer.getvalue()


def page_images(path: Path) -> Iterator[bytes]:
    if path.suffix.lower() == ".pdf":
        with pdfium.PdfDocument(path) as pdf:
            for page in pdf:
                try:
                    bitmap = page.render(scale=1.5)
                    try:
                        image = to_png(bitmap.to_pil())
                    finally:
                        bitmap.close()
                finally:
                    page.close()
                yield image
    else:
        with Image.open(path) as image:
            # FAX 画像の複数フレームも原本の順で残す。
            for frame in range(getattr(image, "n_frames", 1)):
                image.seek(frame)
                yield to_png(ImageOps.exif_transpose(image))


def import_order(path: Path, ledger: Ledger, engine: Engine,
                 fields: Fields, customers: list[str]) -> int:
    images: list[bytes] = []
    pages: list[Reading] = []
    for number, image in enumerate(page_images(path), 1):
        images.append(image)
        try:
            answer = engine.read(image, path.name, number, fields)
        except Exception:
            reading = inspect("", fields)
            reading.flags["document"] = "読み取り役から回答を取得できません"
        else:
            reading = inspect(answer, fields)
        pages.append(reading)
    if not images:
        raise ValueError("原本のページがありません")
    reading = merge_pages(pages, fields)
    candidates = customer_candidates(reading.draft["header"]["customer"], customers)
    return ledger.add(path.name, images, reading, candidates, pages)


def main() -> None:
    parser = argparse.ArgumentParser(description="注文書を読み取り台帳に登録する")
    parser.add_argument("files", nargs="+", type=Path)
    parser.add_argument("--db", type=Path, required=True)
    parser.add_argument("--fields", type=Path, default=Path(__file__).with_name("fields.json"))
    parser.add_argument("--customers", type=Path)
    parser.add_argument("--engine", choices=("fake", "ollama"), default="fake")
    parser.add_argument("--answers", type=Path)
    parser.add_argument("--model")
    parser.add_argument("--ollama-url", default="http://127.0.0.1:11434")
    args = parser.parse_args()
    engine: Engine
    if args.engine == "fake":
        if args.answers is None:
            parser.error("fake には --answers が必要です")
        engine = FakeEngine(json.loads(args.answers.read_text(encoding="utf-8")))
    else:
        if not args.model:
            parser.error("ollama には --model が必要です")
        engine = OllamaEngine(args.model, args.ollama_url)
    fields = Fields.load(args.fields)
    master = args.customers
    if master is None and args.answers is not None:
        sibling = args.answers.with_name("customers.csv")
        if sibling.is_file():
            master = sibling
    customers = load_customers(master) if master is not None else []
    ledger = Ledger(args.db)
    for path in args.files:
        try:
            order_id = import_order(path, ledger, engine, fields, customers)
        except (OSError, ValueError, pdfium.PdfiumError) as error:
            parser.exit(1, f"{path.name} を取り込めません。{error}\n")
        print(f"{order_id}\t{path.name}\t未確認")


if __name__ == "__main__":
    main()
