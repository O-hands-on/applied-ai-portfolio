import argparse
import base64
import json
from dataclasses import dataclass
from html import escape
from pathlib import Path
from typing import Protocol
from urllib.request import Request, urlopen

import cv2
import numpy as np

from mark import Evidence, Image, Result, annotate, inspect_mark

LABELS = {"ok": "OK", "ng": "NG", "unsure": "要確認", "skip": "対象外"}
SCHEMA = {
    "type": "object",
    "properties": {"result": {"enum": ["ok", "ng", "unsure"]}, "reason": {"type": "string"}},
    "required": ["result", "reason"],
    "additionalProperties": False,
}


@dataclass(frozen=True)
class Item:
    name: str
    question: str
    excluded: bool = False


class Judge(Protocol):
    def judge(self, image: bytes, item: Item) -> str: ...


class FakeJudge:
    def __init__(self, answers: dict[str, object]) -> None:
        self.answers = answers

    def judge(self, image: bytes, item: Item) -> str:
        answer = self.answers[item.name]
        return answer if isinstance(answer, str) else json.dumps(answer, ensure_ascii=False)


@dataclass
class OllamaJudge:
    model: str
    url: str = "http://127.0.0.1:11434"
    timeout: float = 30

    def judge(self, image: bytes, item: Item) -> str:
        data = {
            "model": self.model, "stream": False, "format": SCHEMA,
            "messages": [{"role": "user",
                          "content": item.question + "\n画像で確かめられない場合は unsure としてください。",
                          "images": [base64.b64encode(image).decode("ascii")]}],
        }
        request = Request(self.url.rstrip("/") + "/api/chat", data=json.dumps(data).encode(),
                          headers={"Content-Type": "application/json"})
        with urlopen(request, timeout=self.timeout) as response:
            return json.load(response)["message"]["content"]


def unique_object(pairs: list[tuple[str, object]]) -> dict[str, object]:
    data = dict(pairs)
    if len(data) != len(pairs):
        raise ValueError("JSON に重複した項目があります")
    return data


def judge_item(judge: Judge, image: bytes, item: Item) -> Result:
    if item.excluded:
        return Result(item.name, "skip", "設定で対象外です")
    try:
        raw = judge.judge(image, item)
    except Exception:
        # 通信障害や判定役の失敗は、写真が不適合である根拠にしない。
        return Result(item.name, "unsure", "判定役から回答を取得できません")
    try:
        answer = json.loads(raw, object_pairs_hook=unique_object)
    except (ValueError, TypeError, RecursionError):
        answer = None
    if (isinstance(answer, dict) and answer.keys() == {"result", "reason"}
            and answer["result"] in ("ok", "ng", "unsure")
            and isinstance(answer["reason"], str) and answer["reason"].strip()
            and not any(0xD800 <= ord(char) <= 0xDFFF for char in answer["reason"])):
        return Result(item.name, answer["result"], answer["reason"])
    return Result(item.name, "unsure", "判定役の回答が指定の形式と一致しません")


def overall_status(results: list[Result]) -> str:
    statuses = {result.status for result in results} - {"skip"}
    if "ng" in statuses:
        return "撮り直し"
    return "OK" if statuses == {"ok"} else "要確認"


def load_image(path: Path) -> Image | None:
    try:
        data = path.read_bytes()
        return cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR) if data else None
    except (OSError, cv2.error):
        return None


def png_bytes(image: Image) -> bytes:
    ok, encoded = cv2.imencode(".png", image)
    if not ok:
        raise ValueError("PNG に変換できません")
    return encoded.tobytes()


def image_tag(image: Image | None, label: str) -> str:
    if image is None:
        return f"<p>{escape(label)}を表示できません</p>"
    data = base64.b64encode(png_bytes(image)).decode("ascii")
    return f'<img alt="{escape(label)}" src="data:image/png;base64,{data}">'


def write_report(path: Path, mark: Image | None, overall: Image | None,
                 evidence: Evidence, results: list[Result]) -> None:
    image = annotate(mark, evidence) if mark is not None else None
    rows = "".join(f"<tr><td>{escape(r.name)}</td><td>{LABELS[r.status]}</td>"
                   f"<td>{escape(r.reason)}</td></tr>" for r in results)
    distance = (f"／位置差 {evidence.offset:.1f} px・角度差 {evidence.angle:.1f}°"
                if evidence.offset is not None and evidence.angle is not None else "")
    path.write_text(f"""<!doctype html><html lang="ja"><meta charset="utf-8">
<title>点検写真の判定</title>
<style>body{{font:16px sans-serif;max-width:960px;margin:32px auto;padding:0 16px}}
section{{display:flex;gap:20px;flex-wrap:wrap}}figure{{margin:0;flex:1;min-width:260px}}
img{{max-width:100%;height:auto}}td,th{{text-align:left;padding:8px;border-bottom:1px solid #ddd}}</style>
<h1>点検写真の判定：{overall_status(results)}</h1>
<section><figure>{image_tag(image, "合いマーク写真")}
<figcaption>合いマーク写真（緑は印の輪郭、青の破線は継ぎ目、黄は位置差）{distance}</figcaption></figure>
<figure>{image_tag(overall, "全体写真")}<figcaption>全体写真</figcaption></figure></section>
<table><thead><tr><th>項目</th><th>判定</th><th>理由</th></tr></thead><tbody>{rows}</tbody></table>
</html>""", encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description="点検写真を判定する")
    for name in ("mark", "overall", "items"):
        parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument("--judge", choices=("fake", "ollama"), default="fake")
    parser.add_argument("--answers", type=Path)
    parser.add_argument("--model")
    parser.add_argument("--ollama-url", default="http://127.0.0.1:11434")
    parser.add_argument("--html", type=Path)
    args = parser.parse_args()
    if args.judge == "fake" and not args.answers:
        parser.error("fake には --answers が必要です")
    if args.judge == "ollama" and not args.model:
        parser.error("ollama には --model が必要です")
    try:
        entries = json.loads(args.items.read_text(encoding="utf-8"))
        items = [Item(**entry) for entry in entries]
        if any(not isinstance(i.name, str) or not i.name.strip()
               or not isinstance(i.question, str) or not i.question.strip()
               or type(i.excluded) is not bool for i in items):
            raise ValueError
        judge: Judge
        if args.judge == "fake":
            answers = json.loads(args.answers.read_text(encoding="utf-8"))
            if not isinstance(answers, dict):
                raise ValueError
            judge = FakeJudge(answers)
        else:
            judge = OllamaJudge(args.model, args.ollama_url)
    except (OSError, ValueError, TypeError):
        parser.error("項目設定または回答ファイルを読み取れません")
    mark, overall = load_image(args.mark), load_image(args.overall)
    results, evidence = inspect_mark(mark)
    if overall is None:
        results.append(Result("全体写真", "unsure", "画像を読み取れません"))
        results.extend(Result(i.name, "skip" if i.excluded else "unsure",
                              "設定で対象外です" if i.excluded else "全体写真を読み取れません")
                       for i in items)
    else:
        data = png_bytes(overall)
        results.extend(judge_item(judge, data, item) for item in items)
    print(f"総合判定：{overall_status(results)}\n項目\t判定\t理由")
    for result in results:
        print(f"{result.name}\t{LABELS[result.status]}\t{' '.join(result.reason.split())}")
    if args.html:
        write_report(args.html, mark, overall, evidence, results)


if __name__ == "__main__":
    main()
