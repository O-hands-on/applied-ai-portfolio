import argparse
import os
from pathlib import Path
from tempfile import TemporaryDirectory

import cv2
from PIL import Image, ImageDraw, ImageFont

from drawing_features import make_embedder, read_image
from drawing_index import build_index
from make_samples import generate
from search import search

FONT_PATH = "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc"


def paste_drawing(canvas: Image.Image, path: Path, left: int, top: int) -> None:
    pixels = cv2.cvtColor(read_image(path), cv2.COLOR_BGR2RGB)
    image = Image.fromarray(pixels)
    image.thumbnail((316, 144))
    canvas.paste(image, (left + (316 - image.width) // 2, top + (144 - image.height) // 2))


def make_figure(out: Path, font_path: str) -> None:
    title_font = ImageFont.truetype(font_path, 32)
    label_font = ImageFont.truetype(font_path, 18)
    canvas = Image.new("RGB", (1064, 640), "#eaf0f4")
    draw = ImageDraw.Draw(canvas)
    draw.text((24, 18), "類似図面検索", font=title_font, fill="#142d42")
    draw.text((24, 62), "架空の板金図面  /  形 0.8・文字 0.2  /  上位5件", font=label_font, fill="#38566a")

    # 索引を毎回新しく組み立て、検索結果と画像の対応を保つ。
    with TemporaryDirectory() as directory:
        root = Path(directory)
        source = root / "samples"
        index = root / "index"
        generate(source)
        embedder = make_embedder(None)
        build_index(source, index, embedder)
        query = source / "bracket-01-rotated.jpg"
        results = search(index, read_image(query), "t1.2 SPCC", 0.8, embedder)
        tiles = [(query, "問い合わせ", "指定した語   t1.2、SPCC")]
        for rank, result in enumerate(results[:5], 1):
            tiles.append((result.path, f"{rank}位   {result.path.stem}",
                          f"{result.tier}   {result.score:.3f}   一致: {'、'.join(result.matched) or 'なし'}"))
        for index, (path, label, detail) in enumerate(tiles):
            left, top = 24 + index % 3 * 344, 102 + index // 3 * 262
            draw.rounded_rectangle((left, top, left + 328, top + 248), radius=12,
                                   fill="#d3e9f7" if index == 0 else "white")
            draw.text((left + 14, top + 12), label, font=label_font, fill="#142d42")
            paste_drawing(canvas, path, left + 6, top + 48)
            draw.text((left + 14, top + 203), detail, font=label_font, fill="#264e67")
    out.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(out, optimize=True)


def main() -> None:
    parser = argparse.ArgumentParser(description="架空の図面から README 用の検索結果を作る")
    parser.add_argument("--out", type=Path, default=Path(__file__).parent / "docs/result.png")
    parser.add_argument("--font", default=os.environ.get("JP_FONT", FONT_PATH))
    args = parser.parse_args()
    try:
        make_figure(args.out, args.font)
    except OSError as error:
        parser.error(f"画像を作れません。フォントの指定と出力先を確認してください: {error}")


if __name__ == "__main__":
    main()
