from pathlib import Path
import subprocess
import sys

import cv2
import numpy as np
import pytest

from drawing_features import GradientEmbedder, read_image, rotate, tokens
from drawing_index import build_index
from search import search, tiers

HERE = Path(__file__).resolve().parent


@pytest.fixture(scope="module")
def catalog(tmp_path_factory: pytest.TempPathFactory) -> tuple[Path, Path]:
    root = tmp_path_factory.mktemp("catalog")
    samples, index = root / "samples", root / "index"
    subprocess.run([sys.executable, str(HERE / "make_samples.py"), "--out", str(samples)], check=True)
    subprocess.run([sys.executable, str(HERE / "ingest.py"), str(samples), "--index", str(index)], check=True)
    return samples, index


@pytest.mark.parametrize("kind", ("bracket", "plate", "flange"))
def test_revisions_and_rotated_drawings_rank_near_original(catalog: tuple[Path, Path], kind: str) -> None:
    samples, index = catalog
    original = read_image(samples / f"{kind}-01-A.png")
    results = search(index, original, "", 0.8, GradientEmbedder())
    top = {result.path.name for result in results[:5]}
    assert f"{kind}-01-B.png" in top
    assert f"{kind}-01-rotated.jpg" in top


@pytest.mark.parametrize("angle,rotation,expected", (
    (0, None, 0), (90, cv2.ROTATE_90_CLOCKWISE, 270),
    (180, cv2.ROTATE_180, 180), (270, cv2.ROTATE_90_COUNTERCLOCKWISE, 90),
))
def test_four_orientations(tmp_path: Path, catalog: tuple[Path, Path], angle: int,
                           rotation: int | None, expected: int) -> None:
    samples, _ = catalog
    path = samples / "bracket-01-A.png"
    source = tmp_path / "single"
    source.mkdir()
    (source / path.name).write_bytes(path.read_bytes())
    embedder = GradientEmbedder()
    index = tmp_path / "index"
    build_index(source, index, embedder)
    image = read_image(path)
    query = image if rotation is None else cv2.rotate(image, rotation)
    result, = search(index, query, "", 0.8, embedder)
    assert result.angle == expected
    assert result.score == pytest.approx(0.99 if angle else 1, abs=1e-5)


def test_inverted_and_skewed_scan(catalog: tuple[Path, Path]) -> None:
    samples, index = catalog
    image = read_image(samples / "plate-01-A.png")
    skewed = 255 - rotate(image, 6, 255)
    results = search(index, skewed, "", 0.8, GradientEmbedder())
    assert "plate-01-A.png" in {result.path.name for result in results[:3]}


def test_tokens() -> None:
    assert tokens("ｔ０．９ t=0.9 t 0.9 １，２００ 1,234,567 φ 12 Φ12 ∅１２ ＳＰＣＣ ＢＲ－０１") == {
        "t0.9", "1200", "1234567", "φ12", "spcc", "br-01",
    }
    assert tokens("穴径Φ＝１２") == {"穴径", "φ12"}


def test_text_weight_and_matches(catalog: tuple[Path, Path]) -> None:
    samples, index = catalog
    query = read_image(samples / "flange-01-A.png")
    result = search(index, query, "BR-01 t 1.2 SPCC", 0, GradientEmbedder())[0]
    assert result.path.name.startswith("bracket-01")
    assert result.matched == ("br-01", "spcc", "t1.2")
    assert result.score == pytest.approx(1)


def test_tiers_use_ranks_six_to_fifty() -> None:
    scores = [0.99, 0.74, 0.66, 0.64, 0.63, *np.linspace(0.6, 0.4, 45), 0.0, 0.0]
    assert tiers(scores)[:3] == ["とても近い", "とても近い", "近い"]
    assert tiers(scores)[-1] == "参考"
    assert tiers([1.0] + [0.4] * 8) == ["とても近い"] + ["参考"] * 8
    assert tiers([1.0] * 6) == ["参考"] * 6
    assert tiers([0.8, 0.63, 0.58, 0.57, 0.56, 0.55, 0.45])[:3] == ["とても近い", "近い", "近い"]


def test_search_cli_writes_self_contained_html(tmp_path: Path, catalog: tuple[Path, Path]) -> None:
    samples, index = catalog
    html = tmp_path / "result.html"
    run = subprocess.run([
        sys.executable, str(HERE / "search.py"), "--index", str(index),
        "--image", str(samples / "bracket-01-A.png"), "--text", "t1.2 SPCC", "--html", str(html),
    ], check=True, capture_output=True, text=True)
    assert "一致した語" in run.stdout
    assert "data:image/png;base64," in html.read_text(encoding="utf-8")
