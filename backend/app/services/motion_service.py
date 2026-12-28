"""Decides from very small grey pictures whether something moves.

The camera picture is reduced to 64 x 36 points. That removes the noise of the camera
sensor, needs almost no computing time, and a person is still several points large.
"""

from dataclasses import dataclass

WIDTH = 64
HEIGHT = 36
FRAME_SIZE = WIDTH * HEIGHT
FRAMES_PER_SECOND = 4

# How different a point must be from the background, on a scale of 0 to 255.
POINT_THRESHOLD = 16
# More than this at once is not a person: a light was switched or the camera turned.
GLOBAL_CHANGE = 0.35
# The background follows slowly, so that clouds and shadows become part of it.
BACKGROUND_RATE = 0.04


@dataclass(frozen=True)
class Tuning:
    # Share of the picture that has to change.
    min_share: float = 0.003
    # For so long, so that a single bad frame does not count.
    min_seconds: float = 0.75
    # A movement is over after this time without changes.
    quiet_seconds: float = 8


class MotionDetector:
    def __init__(self, tuning: Tuning = Tuning()) -> None:
        self._tuning = tuning
        self._background: list[float] | None = None
        self._moving_frames = 0
        self._quiet_frames = 0
        self._active = False

    def reset(self) -> None:
        """Learn the background again, for example after the camera was turned."""
        self._background = None
        self._moving_frames = 0

    def feed(self, frame: bytes) -> bool:
        """Takes the next picture. Returns True once, when a movement begins."""
        if len(frame) != FRAME_SIZE:
            raise ValueError(f"expected {FRAME_SIZE} bytes, got {len(frame)}")
        if self._background is None:
            self._background = [float(point) for point in frame]
            return False

        background = self._background
        changed = sum(
            1 for point, normal in zip(frame, background) if abs(point - normal) > POINT_THRESHOLD
        )
        share = changed / FRAME_SIZE
        if share > GLOBAL_CHANGE:
            self.reset()
            return False
        self._background = [
            normal + (point - normal) * BACKGROUND_RATE for point, normal in zip(frame, background)
        ]

        if share >= self._tuning.min_share:
            self._moving_frames += 1
            self._quiet_frames = 0
        else:
            self._moving_frames = 0
            self._quiet_frames += 1

        if self._active:
            if self._quiet_frames >= self._tuning.quiet_seconds * FRAMES_PER_SECOND:
                self._active = False
            return False
        if self._moving_frames >= self._tuning.min_seconds * FRAMES_PER_SECOND:
            self._active = True
            return True
        return False
