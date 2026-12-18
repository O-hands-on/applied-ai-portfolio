import argparse
from itertools import zip_longest
from pathlib import Path

from ledger import Ledger
from orders import Values


def count_row(before: dict[str, str], after: dict[str, str]) -> tuple[int, int]:
    keys = before.keys() | after.keys()
    return sum(before.get(key, "") != after.get(key, "") for key in keys), len(keys)


def count_changes(before: Values, after: Values) -> tuple[int, int]:
    changed, total = count_row(before["header"], after["header"])
    for first, second in zip_longest(before["lines"], after["lines"]):
        # 追加・削除した行は行内の全欄を数え、削除前後で位置が変わる欄も比較する。
        if first is None or second is None:
            count = len(first or second or {})
            changed += count
            total += count
        else:
            differences, count = count_row(first, second)
            changed += differences
            total += count
    return changed, total


def main() -> None:
    parser = argparse.ArgumentParser(description="人が直した項目の割合を数える")
    parser.add_argument("db", type=Path)
    args = parser.parse_args()
    if not args.db.is_file():
        parser.error("台帳が見つかりません")
    counts = [count_changes(before, after) for before, after in Ledger(args.db).reviewed_orders()]
    changed = sum(count[0] for count in counts)
    total = sum(count[1] for count in counts)
    ratio = f"{changed / total:.1%}" if total else "対象なし"
    print(f"人が直した項目の割合：{changed}/{total}（{ratio}）")


if __name__ == "__main__":
    main()
