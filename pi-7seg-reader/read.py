import argparse
from pathlib import Path

from seven_segment import ROI, read_display, read_image


def parse_roi(text: str) -> ROI:
    try:
        x, y, width, height = map(int, text.split(","))
    except ValueError as error:
        raise argparse.ArgumentTypeError("ROI は x,y,w,h の整数で指定してください") from error
    return x, y, width, height


def main() -> None:
    parser = argparse.ArgumentParser(description="画像内の7セグ表示を読む")
    parser.add_argument("image", type=Path)
    parser.add_argument("--roi", type=parse_roi, required=True)
    parser.add_argument("--digits", type=int, required=True)
    args = parser.parse_args()
    try:
        value = read_display(read_image(args.image), args.roi, args.digits)
    except (OSError, ValueError) as error:
        parser.error(str(error))
    if value is None:
        parser.exit(1, "読み取れませんでした\n")
    print(value)


if __name__ == "__main__":
    main()
