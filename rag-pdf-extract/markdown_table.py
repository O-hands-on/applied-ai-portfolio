from collections.abc import Sequence


def markdown_table(headers: Sequence[str], rows: Sequence[Sequence[str]]) -> str:
    def format_row(cells: Sequence[str]) -> str:
        values = (cell.replace("\\", "\\\\").replace("|", "\\|").replace("\n", "<br>") for cell in cells)
        return "| " + " | ".join(values) + " |"

    return "\n".join([
        format_row(headers),
        format_row(["---"] * len(headers)),
        *(format_row(row) for row in rows),
    ])
