import argparse
import base64
from dataclasses import dataclass
from html import escape
from pathlib import Path
from typing import Sequence

import cv2
import numpy as np

from drawing_features import Embedder, Image, make_embedder, read_image, tokens, unit_vector
from drawing_index import load_index

ROTATIONS = (
    (0, None), (90, cv2.ROTATE_90_CLOCKWISE),
    (180, cv2.ROTATE_180), (270, cv2.ROTATE_90_COUNTERCLOCKWISE),
)
ROTATION_PENALTY = 0.01
VERY_CLOSE_Z = 3.0
CLOSE_Z = 1.5


@dataclass(frozen=True)
class Result:
    path: Path
    score: float
    angle: int
    matched: tuple[str, ...]
    tier: str


def tiers(scores: Sequence[float]) -> list[str]:
    reference = scores[5:50]
    if len(reference) < 2:
        return ["参考"] * len(scores)
    mean = float(np.mean(reference))
    deviation = float(np.std(reference))
    levels = []
    for score in scores:
        difference = score - mean
        if deviation <= 1e-6:
            distance = float("inf") if difference > 1e-6 else 0.0
        else:
            distance = difference / deviation
        if distance >= VERY_CLOSE_Z:
            levels.append("とても近い")
        elif distance >= CLOSE_Z:
            levels.append("近い")
        else:
            levels.append("参考")
    return levels


def search(index: Path, image: Image, text: str, shape_weight: float, embedder: Embedder) -> list[Result]:
    if not 0 <= shape_weight <= 1:
        raise ValueError("形の重みは 0 以上 1 以下で指定してください")
    drawings, vectors = load_index(index, embedder)
    query_words = tokens(text)
    matched = [tuple(sorted(query_words & drawing.words)) for drawing in drawings]
    coverage = np.array([len(words) / max(1, len(query_words)) for words in matched])

    all_scores = []
    for angle, rotation in ROTATIONS:
        oriented = image if rotation is None else cv2.rotate(image, rotation)
        vector = unit_vector(embedder.embed(oriented))
        shape = np.clip(vectors @ vector, 0, 1)
        weight = shape_weight if query_words else 1.0
        score = weight * shape + (1 - weight) * coverage
        all_scores.append(score - (ROTATION_PENALTY if angle else 0))

    scores = np.stack(all_scores)
    best = np.argmax(scores, axis=0)
    order = sorted(range(len(drawings)), key=lambda i: (-scores[best[i], i], drawings[i].path))
    ranked_scores = [float(scores[best[i], i]) for i in order]
    return [
        Result(drawings[i].path, score, ROTATIONS[best[i]][0], matched[i], tier)
        for i, score, tier in zip(order, ranked_scores, tiers(ranked_scores))
    ]


def write_html(path: Path, results: Sequence[Result]) -> None:
    rows = []
    for rank, result in enumerate(results, 1):
        image = read_image(result.path)
        height, width = image.shape[:2]
        scale = min(1.0, 160 / max(height, width))
        thumbnail = cv2.resize(image, (max(1, round(width * scale)), max(1, round(height * scale))),
                               interpolation=cv2.INTER_AREA)
        ok, encoded = cv2.imencode(".png", thumbnail)
        if not ok:
            raise ValueError(f"縮小画像を作れません: {result.path}")
        src = base64.b64encode(encoded.tobytes()).decode("ascii")
        rows.append(
            f'<tr><td>{rank}</td><td><img src="data:image/png;base64,{src}" alt=""> '
            f"{escape(result.path.name)}</td><td>{result.tier}</td><td>{result.score:.3f}</td>"
            f"<td>{result.angle}°</td><td>{escape('、'.join(result.matched))}</td></tr>"
        )
    path.write_text(
        '<!doctype html><html lang="ja"><meta charset="utf-8"><title>類似図面検索</title>'
        '<style>body{font-family:sans-serif;margin:2rem}table{border-collapse:collapse}'
        'td,th{padding:.5rem;border-bottom:1px solid #bbb;text-align:left}'
        'img{vertical-align:middle;border:1px solid #ddd}</style>'
        '<h1>類似図面検索</h1><table><thead><tr><th>順位</th><th>図面</th><th>段</th>'
        '<th>得点</th><th>問い合わせの回転</th><th>一致した語</th></tr></thead><tbody>'
        + "\n".join(rows) + "</tbody></table></html>\n",
        encoding="utf-8",
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="画像の形とキーワードから類似図面を探す")
    parser.add_argument("--index", type=Path, required=True)
    parser.add_argument("--image", type=Path, required=True)
    parser.add_argument("--text", default="")
    parser.add_argument("--shape-weight", type=float, default=0.8)
    parser.add_argument("--siglip-model", type=Path)
    parser.add_argument("--html", type=Path)
    args = parser.parse_args()
    try:
        results = search(args.index, read_image(args.image), args.text, args.shape_weight,
                         make_embedder(args.siglip_model))
        if args.html:
            write_html(args.html, results)
    except (OSError, ValueError) as error:
        parser.error(str(error))
    print("順位\t図面\t段\t得点\t問い合わせの回転\t一致した語")
    for rank, result in enumerate(results, 1):
        print(f"{rank}\t{result.path.name}\t{result.tier}\t{result.score:.3f}"
              f"\t{result.angle}°\t{'、'.join(result.matched)}")


if __name__ == "__main__":
    main()
