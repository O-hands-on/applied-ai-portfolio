import argparse
from pathlib import Path

from event_store import open_events, write_hourly


def main() -> None:
    parser = argparse.ArgumentParser(description="カメラ別の時間集計を CSV に出す")
    parser.add_argument("database", type=Path)
    parser.add_argument("--csv", type=Path, required=True)
    args = parser.parse_args()
    if not args.database.is_file():
        parser.error("入力のデータベースが見つかりません")
    if args.database.resolve() == args.csv.resolve():
        parser.error("データベースとは別の CSV 出力先を指定してください")
    with open_events(args.database) as connection:
        write_hourly(connection, args.csv)


if __name__ == "__main__":
    main()
