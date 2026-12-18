from pathlib import Path
import re
from typing import Protocol
import unicodedata

import cv2
import numpy as np
from numpy.typing import NDArray

Image = NDArray[np.uint8]
Vector = NDArray[np.float32]


class Embedder(Protocol):
    @property
    def key(self) -> str: ...

    def embed(self, image: Image) -> Vector: ...


def read_image(path: Path) -> Image:
    image = cv2.imdecode(np.frombuffer(path.read_bytes(), dtype=np.uint8), cv2.IMREAD_COLOR)
    if image is None:
        raise ValueError(f"画像を読み込めません: {path}")
    return image


def tokens(text: str) -> set[str]:
    text = unicodedata.normalize("NFKC", text).casefold().replace("∅", "φ")
    text = re.sub(r"(?<=\d),(?=\d{3}(?!\d))", "", text)
    text = re.sub(r"(?<![a-z0-9])t\s*=?\s*(\d+(?:\.\d+)?)", r"t\1", text)
    text = re.sub(r"φ\s*=?\s*(?=\d)", "φ", text)
    return set(re.findall(r"φ(?:\d+(?:\.\d+)?)?|[a-z0-9]+(?:[.-][a-z0-9]+)*|[^\W\d_a-zφ]+", text))


def rotate(image: Image, angle: float, background: int) -> Image:
    height, width = image.shape[:2]
    matrix = cv2.getRotationMatrix2D((width / 2, height / 2), angle, 1)
    cosine, sine = abs(matrix[0, 0]), abs(matrix[0, 1])
    new_width = int(np.ceil(width * cosine + height * sine))
    new_height = int(np.ceil(width * sine + height * cosine))
    matrix[:, 2] += ((new_width - width) / 2, (new_height - height) / 2)
    border = (background,) * 3 if image.ndim == 3 else background
    return cv2.warpAffine(image, matrix, (new_width, new_height), borderValue=border)


def normalize_drawing(image: Image) -> Image:
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    _, ink = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY_INV | cv2.THRESH_OTSU)
    border = np.concatenate((ink[0], ink[-1], ink[:, 0], ink[:, -1]))
    if np.count_nonzero(border) > border.size / 2:
        ink = cv2.bitwise_not(ink)

    minimum = max(12, min(ink.shape) // 5)
    lines = cv2.HoughLinesP(ink, 1, np.pi / 180, 35, minLineLength=minimum, maxLineGap=6)
    if lines is not None:
        segments = lines.reshape(-1, 4)
        delta = segments[:, 2:] - segments[:, :2]
        angles = (np.degrees(np.arctan2(delta[:, 1], delta[:, 0])) + 45) % 90 - 45
        aligned = np.abs(angles) <= 12
        lengths = np.linalg.norm(delta, axis=1)
        if np.count_nonzero(aligned) >= 2 and lengths[aligned].sum() > lengths.sum() / 2:
            angle = float(np.median(angles[aligned]))
            if abs(angle) >= 0.5:
                ink = rotate(ink, angle, 0)
                _, ink = cv2.threshold(ink, 127, 255, cv2.THRESH_BINARY)

    x, y, width, height = cv2.boundingRect(ink)
    if width == 0:
        raise ValueError("図面に線が見つかりません")
    side = max(width, height)
    padding = max(1, side // 12)
    square = np.zeros((side + 2 * padding, side + 2 * padding), dtype=np.uint8)
    left, top = padding + (side - width) // 2, padding + (side - height) // 2
    square[top:top + height, left:left + width] = ink[y:y + height, x:x + width]
    return cv2.resize(square, (128, 128), interpolation=cv2.INTER_AREA)


class GradientEmbedder:
    key = "gradient-v1"

    def embed(self, image: Image) -> Vector:
        ink = normalize_drawing(image).astype(np.float32) / 255
        dx = cv2.Sobel(ink, cv2.CV_32F, 1, 0)
        dy = cv2.Sobel(ink, cv2.CV_32F, 0, 1)
        magnitude, angle = cv2.cartToPolar(dx, dy, angleInDegrees=True)
        bins = ((angle % 180) / 20).astype(np.int32)
        features: list[float] = []
        # 方向だけでなく、穴や切り欠きがある位置も残す。
        for size in (64, 32):
            for y in range(0, 128, size):
                for x in range(0, 128, size):
                    cell = np.s_[y:y + size, x:x + size]
                    histogram = np.bincount(bins[cell].ravel(), magnitude[cell].ravel(), minlength=9)
                    features.extend(np.sqrt(histogram / (size * size)))
        occupancy = cv2.resize(ink, (16, 16), interpolation=cv2.INTER_AREA)
        features.extend(np.sqrt(occupancy).ravel())
        return np.asarray(features, dtype=np.float32)


class SiglipEmbedder:
    def __init__(self, model_dir: Path) -> None:
        if not model_dir.is_dir():
            raise ValueError("展開済みのローカルモデルのフォルダを指定してください")
        try:
            import torch
            from transformers import AutoImageProcessor, SiglipVisionModel
        except ImportError as error:
            raise ValueError("SigLIP には transformers と torch が必要です") from error

        self.key = f"siglip:{model_dir.resolve()}"
        self._torch = torch
        self._processor = AutoImageProcessor.from_pretrained(model_dir, local_files_only=True)
        self._model = SiglipVisionModel.from_pretrained(model_dir, local_files_only=True).eval()

    def embed(self, image: Image) -> Vector:
        normalized = normalize_drawing(image)
        rgb = cv2.cvtColor(cv2.bitwise_not(normalized), cv2.COLOR_GRAY2RGB)
        inputs = self._processor(images=rgb, return_tensors="pt")
        with self._torch.inference_mode():
            output = self._model(**inputs).pooler_output
        return output[0].cpu().numpy().astype(np.float32)


def unit_vector(vector: Vector) -> Vector:
    norm = float(np.linalg.norm(vector))
    if not np.isfinite(norm) or norm == 0:
        raise ValueError("画像の特徴を正規化できません")
    return vector / norm


def make_embedder(model_dir: Path | None) -> Embedder:
    return GradientEmbedder() if model_dir is None else SiglipEmbedder(model_dir)
