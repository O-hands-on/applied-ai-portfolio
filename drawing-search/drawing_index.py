from dataclasses import dataclass
import hashlib
from io import BytesIO
import json
from pathlib import Path

import numpy as np

from drawing_features import Embedder, Vector, read_image, tokens, unit_vector


@dataclass(frozen=True)
class Drawing:
    path: Path
    words: set[str]


def build_index(source: Path, index: Path, embedder: Embedder) -> int:
    paths = sorted(path.resolve() for path in source.iterdir()
                   if path.is_file() and path.suffix.lower() in {".png", ".jpg", ".jpeg"})
    if not paths:
        raise ValueError("登録する画像がありません")
    vectors: list[Vector] = []
    records: list[dict[str, str | list[str]]] = []
    for path in paths:
        vectors.append(unit_vector(embedder.embed(read_image(path))))
        sidecar = path.with_suffix(".txt")
        words = tokens(sidecar.read_text(encoding="utf-8")) if sidecar.is_file() else set()
        records.append({"path": str(path), "words": sorted(words)})

    buffer = BytesIO()
    np.savez_compressed(buffer, vectors=np.stack(vectors))
    data = buffer.getvalue()
    metadata = {"embedder": embedder.key, "sha256": hashlib.sha256(data).hexdigest(), "drawings": records}
    index.mkdir(parents=True, exist_ok=True)
    (index / "vectors.npz").write_bytes(data)
    (index / "drawings.json").write_text(
        json.dumps(metadata, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return len(records)


def load_index(index: Path, embedder: Embedder) -> tuple[list[Drawing], Vector]:
    metadata = json.loads((index / "drawings.json").read_text(encoding="utf-8"))
    if metadata["embedder"] != embedder.key:
        raise ValueError("索引と問い合わせに同じ埋め込みを指定してください")
    data = (index / "vectors.npz").read_bytes()
    if hashlib.sha256(data).hexdigest() != metadata["sha256"]:
        raise ValueError("索引のファイルが一致しません。再取り込みしてください")
    drawings = [Drawing(Path(row["path"]), set(row["words"])) for row in metadata["drawings"]]
    with np.load(BytesIO(data), allow_pickle=False) as archive:
        vectors = archive["vectors"]
    if not drawings or vectors.ndim != 2 or len(vectors) != len(drawings):
        raise ValueError("索引の件数が一致しません。再取り込みしてください")
    return drawings, vectors
