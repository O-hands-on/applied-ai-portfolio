import argparse
from pathlib import Path

from drawing_features import make_embedder
from drawing_index import build_index


def main() -> None:
    parser = argparse.ArgumentParser(description="図面画像と付随するテキストを索引に登録する")
    parser.add_argument("source", type=Path)
    parser.add_argument("--index", type=Path, required=True)
    parser.add_argument("--siglip-model", type=Path)
    args = parser.parse_args()
    try:
        count = build_index(args.source, args.index, make_embedder(args.siglip_model))
    except (OSError, ValueError) as error:
        parser.error(str(error))
    print(f"{count} 件を登録しました")


if __name__ == "__main__":
    main()
