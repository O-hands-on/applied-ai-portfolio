import json
import subprocess
import sys
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from threading import Thread

import cv2
import numpy as np
import pytest

from check import FakeJudge, Item, judge_item, load_image, overall_status
from mark import Result, inspect_mark, red_mask

ROOT = Path(__file__).parent


@pytest.fixture(scope="module")
def samples(tmp_path_factory: pytest.TempPathFactory) -> Path:
    out = tmp_path_factory.mktemp("photo-samples")
    subprocess.run([sys.executable, str(ROOT / "make_samples.py"), "--out", str(out)], check=True)
    return out


@pytest.mark.parametrize(("pattern", "statuses", "overall"), [
    ("aligned", ["ok", "ok", "ok"], "OK"),
    ("shifted", ["ok", "ok", "ng"], "撮り直し"),
    ("missing", ["ng", "unsure", "unsure"], "撮り直し"),
    ("pink", ["ok", "ok", "ok"], "OK"),
    ("blue", ["ok", "ng", "unsure"], "撮り直し"),
    ("dark", ["unsure", "unsure", "unsure"], "要確認"),
])
def test_sample_patterns(samples: Path, pattern: str, statuses: list[str], overall: str) -> None:
    results, evidence = inspect_mark(load_image(samples / f"{pattern}.png"))
    assert [result.status for result in results] == statuses
    assert overall_status(results) == overall
    if pattern == "shifted":
        assert evidence.offset is not None and evidence.offset > 20


def test_red_wrap_and_pink() -> None:
    pixels = np.array([[[0, 200, 200], [179, 200, 200], [155, 200, 200],
                        [112, 200, 200], [179, 24, 200]]], dtype=np.uint8)
    assert red_mask(pixels).tolist() == [[255, 255, 255, 0, 0]]


def test_angle_mismatch_with_small_position_difference(samples: Path) -> None:
    image = load_image(samples / "missing.png")
    assert image is not None
    cv2.line(image, (155, 83), (161, 127), (45, 43, 226), 8)
    cv2.line(image, (160, 133), (132, 176), (45, 43, 226), 8)
    results, evidence = inspect_mark(image)
    assert evidence.offset is not None and evidence.offset < 4
    assert evidence.angle is not None and evidence.angle > 12
    assert overall_status(results) == "撮り直し"


def test_small_faint_and_single_sided(samples: Path) -> None:
    blank = load_image(samples / "missing.png")
    assert blank is not None
    cv2.circle(blank, (155, 120), 2, (30, 40, 220), -1)
    assert overall_status(inspect_mark(blank)[0]) == "要確認"
    assert overall_status(inspect_mark(blank[:60, :100])[0]) == "要確認"
    aligned = load_image(samples / "aligned.png")
    assert aligned is not None
    aligned[132:] = blank[132:]
    assert overall_status(inspect_mark(aligned)[0]) == "要確認"
    assert overall_status(inspect_mark(None)[0]) == "要確認"


@pytest.mark.parametrize("answer", [
    "{", "[]", '{"result":"yes","reason":"読めました"}', '{"result":"ok","reason":false}',
    '{"result":"ng","result":"ok","reason":"重複"}',
    '{"result":"ok","reason":"理由","other":"項目"}',
])
def test_bad_answer(answer: str) -> None:
    item = Item("部品の固定", "部品が固定されていますか？")
    assert judge_item(FakeJudge({item.name: answer}), b"", item).status == "unsure"


def test_failed_judge_and_excluded_item() -> None:
    class FailingJudge:
        def judge(self, image: bytes, item: Item) -> str:
            raise TimeoutError

    assert judge_item(FailingJudge(), b"", Item("部品", "質問")).status == "unsure"
    assert judge_item(FailingJudge(), b"", Item("部品", "質問", True)).status == "skip"


def test_overall_precedence() -> None:
    ok = Result("印", "ok", "")
    skip = Result("図面", "skip", "")
    pending = Result("部品", "unsure", "")
    failed = Result("色", "ng", "")
    assert overall_status([ok, skip]) == "OK"
    assert overall_status([ok, skip, pending]) == "要確認"
    assert overall_status([ok, pending, failed]) == "撮り直し"
    assert overall_status([skip]) == "要確認"


def test_cli_escapes_report_and_keeps_unsure(samples: Path, tmp_path: Path) -> None:
    report = tmp_path / "report.html"
    answers = tmp_path / "answers.json"
    answers.write_text(json.dumps({
        "部品の固定": {"result": "ok", "reason": '<script>alert(1)</script>'},
        "外れや破損": {"result": "unsure", "reason": "判断できません"},
    }), encoding="utf-8")
    command = [sys.executable, str(ROOT / "check.py"), "--mark", str(samples / "aligned.png"),
               "--overall", str(samples / "overall.png"), "--items", str(ROOT / "items.json"),
               "--judge", "fake", "--answers", str(answers), "--html", str(report)]
    run = subprocess.run(command, check=True, capture_output=True, text=True)
    assert "総合判定：要確認" in run.stdout
    html = report.read_text(encoding="utf-8")
    assert "<script>" not in html
    assert "&lt;script&gt;" in html
    assert html.count("data:image/png;base64,") == 2
    assert "位置差" in html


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


def test_cli_sends_to_given_ollama_url(samples: Path) -> None:
    server, received = record_chat_requests()
    try:
        command = [sys.executable, str(ROOT / "check.py"), "--mark", str(samples / "aligned.png"),
                   "--overall", str(samples / "overall.png"), "--items", str(ROOT / "items.json"),
                   "--judge", "ollama", "--model", "test-model",
                   "--ollama-url", f"http://127.0.0.1:{server.server_port}/"]
        run = subprocess.run(command, check=True, capture_output=True, text=True)
    finally:
        server.shutdown()
        server.server_close()
    assert received and all(r == {"path": "/api/chat", "model": "test-model"} for r in received)
    assert "総合判定：要確認" in run.stdout
