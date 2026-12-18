from dataclasses import dataclass
from math import dist, hypot
from typing import Literal, Protocol, Sequence

Point = tuple[float, float]
Direction = Literal["in", "out"]


@dataclass(frozen=True)
class Detection:
    x: float
    y: float
    width: float
    height: float

    @property
    def center(self) -> Point:
        return self.x + self.width / 2, self.y + self.height / 2


class Detector(Protocol):
    def detect(self, frame: object) -> Sequence[Detection]: ...


class HailoDetector:
    def detect(self, frame: object) -> Sequence[Detection]:
        raise NotImplementedError("実機の推論結果を Detection に変換するための雛形です")


@dataclass
class Track:
    center: Point
    missing: int = 0


class Tracker:
    def __init__(self, max_distance: float = 30, max_missing: int = 3) -> None:
        if max_distance <= 0 or max_missing < 0:
            raise ValueError("追跡距離は正、消失を許すフレーム数は 0 以上にしてください")
        self.max_distance = max_distance
        self.max_missing = max_missing
        self.tracks: dict[int, Track] = {}
        self.next_id = 1

    def update(self, detections: Sequence[Detection]) -> dict[int, Point]:
        centers = [detection.center for detection in detections]
        candidates = sorted((dist(track.center, point), track_id, index)
                            for track_id, track in self.tracks.items()
                            for index, point in enumerate(centers))
        visible: dict[int, Point] = {}
        used: set[int] = set()
        for distance, track_id, index in candidates:
            if distance > self.max_distance:
                break
            if track_id not in visible and index not in used:
                visible[track_id] = centers[index]
                used.add(index)

        for track_id, track in list(self.tracks.items()):
            if track_id in visible:
                self.tracks[track_id] = Track(visible[track_id])
            else:
                track.missing += 1
                if track.missing > self.max_missing:
                    del self.tracks[track_id]

        for index, point in enumerate(centers):
            if index not in used:
                self.tracks[self.next_id] = Track(point)
                visible[self.next_id] = point
                self.next_id += 1
        return visible


@dataclass
class CrossingState:
    point: Point
    last_side: int = 0
    stable_side: int = 0
    crossed_segment: bool = False


class LineCounter:
    def __init__(self, start: Point, end: Point, margin: float, tracker: Tracker) -> None:
        self.start = start
        self.dx, self.dy = end[0] - start[0], end[1] - start[1]
        self.length = hypot(self.dx, self.dy)
        if self.length == 0 or margin < 0:
            raise ValueError("異なる端点と 0 以上の帯の幅を指定してください")
        self.margin = margin
        self.tracker = tracker
        self.states: dict[int, CrossingState] = {}

    def signed_distance(self, point: Point) -> float:
        x, y = point[0] - self.start[0], point[1] - self.start[1]
        return (self.dx * y - self.dy * x) / self.length

    def intersects_segment(self, previous: Point, point: Point, distance: float) -> bool:
        before = self.signed_distance(previous)
        fraction = before / (before - distance)
        x = previous[0] + fraction * (point[0] - previous[0]) - self.start[0]
        y = previous[1] + fraction * (point[1] - previous[1]) - self.start[1]
        projection = (x * self.dx + y * self.dy) / self.length
        return 0 <= projection <= self.length

    def update(self, detections: Sequence[Detection]) -> list[tuple[int, Direction]]:
        visible = self.tracker.update(detections)
        self.states = {track_id: state for track_id, state in self.states.items()
                       if track_id in self.tracker.tracks}
        events: list[tuple[int, Direction]] = []
        for track_id, point in visible.items():
            state = self.states.setdefault(track_id, CrossingState(point))
            distance = self.signed_distance(point)
            if distance != 0:
                side = 1 if distance > 0 else -1
                if state.last_side and side != state.last_side:
                    state.crossed_segment = self.intersects_segment(state.point, point, distance)
                state.last_side = side
                if abs(distance) > self.margin and side != state.stable_side:
                    if state.stable_side and state.crossed_segment:
                        direction: Direction = "in" if side > 0 else "out"
                        events.append((track_id, direction))
                    state.stable_side = side
                    state.crossed_segment = False
            # ライン上では側を更新せず、次の移動の交点にはこの点を使う。
            state.point = point
        return events
