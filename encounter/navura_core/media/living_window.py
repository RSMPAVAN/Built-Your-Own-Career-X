"""Living window: traffic on the bridge and water shimmer over a still studio plate (owner note
2026-12-18: "the bridge is there but vehicles are not moving").

Procedural and deterministic (no model, no new dependency): the bridge deck is found as the brightest
warm (sodium/LED) line inside the window box, fitted with a straight line; small head- and tail-light
points travel along it both ways with a soft bloom, slower and smaller toward the far end. Below the
deck the river gets a faint horizontal shimmer. The same seed gives the same traffic in every shot of an
angle, so cuts stay continuous (§21.2).
"""
from __future__ import annotations

from dataclasses import dataclass

import cv2
import numpy as np


@dataclass
class Deck:
    x0: int
    x1: int
    slope: float
    icpt: float

    def y(self, x: np.ndarray | float) -> np.ndarray | float:
        return self.slope * x + self.icpt


def find_deck(plate: np.ndarray, box: tuple[int, int, int, int]) -> Deck:
    """box = (x0, y0, x1, y1) of the window. Brightest warm row per column, robust line fit."""
    x0, y0, x1, y1 = box
    roi = plate[y0:y1, x0:x1].astype(np.float32)
    b, g, r = roi[..., 0], roi[..., 1], roi[..., 2]
    warm = np.clip((r + g) / 2 - b, 0, None) * (r > 150)
    warm = cv2.GaussianBlur(warm, (0, 0), 2)
    # the deck is the straight, near-horizontal line with the most warm light along it: brute-force search
    # (reflections in the river and the cables are bright too, but not along one straight line)
    h, w = warm.shape
    xs = np.arange(0, w, 2)
    best = (-1.0, 0.0, 0.0)
    for slope in np.arange(-0.12, 0.1201, 0.004):
        for icpt in range(0, h):
            ys = (icpt + slope * xs).astype(int)
            ok = (ys >= 0) & (ys < h)
            if ok.sum() < 0.8 * len(xs):
                continue
            score = float(warm[ys[ok], xs[ok]].sum())
            if score > best[0]:
                best = (score, float(slope), float(icpt))
    if best[0] <= 0:
        raise ValueError("no bridge deck found in the window box")
    _, slope, icpt = best
    # the deck runs across the whole window; the fit only used the brightest columns
    return Deck(x0, x1, float(slope), float(y0 + icpt - slope * x0))


class LivingWindow:
    def __init__(self, plate: np.ndarray, box: tuple[int, int, int, int], *, fps: int = 25, seed: int = 7,
                 cars_per_lane: int = 9, far_side: str = "auto", shimmer: bool = True):
        self.plate = plate
        self.box = box
        self.fps = fps
        self.deck = find_deck(plate, box)
        rng = np.random.default_rng(seed)
        length = self.deck.x1 - self.deck.x0
        # far side of the bridge = the end closer to the frame edge away from the room (smaller, slower)
        self.far_left = (far_side == "left") or (far_side == "auto" and box[0] == 0)
        self.lanes = []
        for lane, (colour, direction, dy) in enumerate((((235, 245, 255), 1, 6.0), ((70, 80, 255), -1, 10.0))):  # road just under the railing lights
            pos = rng.uniform(0, length, cars_per_lane)
            speed = rng.uniform(18, 30, cars_per_lane) / fps  # px per frame at the near end
            self.lanes.append((np.array(colour, np.float32), direction, dy, pos, speed))
        self.length = length
        self.shimmer = shimmer
        x0, y0, x1, y1 = box
        self.water_top = int(max(y0, min(self.deck.y(np.array([x0, x1])))) + 18)
        self.water_bot = y1

    def _scale(self, x: np.ndarray) -> np.ndarray:
        t = (x - self.deck.x0) / max(1, self.length)
        return 0.45 + 0.55 * (t if self.far_left else 1 - t)  # 0.45 far .. 1.0 near

    def frame(self, i: int, base: np.ndarray | None = None) -> np.ndarray:
        img = (self.plate if base is None else base).copy()
        x0, y0, x1, y1 = self.box
        if self.shimmer and self.water_bot > self.water_top + 4:
            band = img[self.water_top:self.water_bot, x0:x1]
            h = band.shape[0]
            yy = np.arange(h, dtype=np.float32)[:, None].repeat(band.shape[1], 1)
            xx = np.arange(band.shape[1], dtype=np.float32)[None, :].repeat(h, 0)
            amp = 0.6 + 1.4 * yy / max(1, h)  # stronger near the viewer
            dx = amp * np.sin(yy * 0.9 + i * 0.35) * 0.8
            dy = 0.35 * np.sin(xx * 0.05 + i * 0.21)
            img[self.water_top:self.water_bot, x0:x1] = cv2.remap(band, xx + dx, yy + dy, cv2.INTER_LINEAR,
                                                                  borderMode=cv2.BORDER_REFLECT)
        glow = np.zeros((y1 - y0, x1 - x0, 3), np.float32)
        for colour, direction, dy, pos, speed in self.lanes:
            p = (pos + direction * speed * i * self._scale(self.deck.x0 + pos)) % self.length
            xs = self.deck.x0 + p
            ys = self.deck.y(xs) + dy * self._scale(xs)
            for x, y, s in zip(xs, ys, self._scale(xs)):
                cx, cy = int(round(x - x0)), int(round(y - y0))
                if 0 <= cx < glow.shape[1] and 0 <= cy < glow.shape[0]:
                    cv2.circle(glow, (cx, cy), max(2, int(round(3.4 * s))), colour.tolist(), -1, cv2.LINE_AA)
        if glow.any():
            bloom = cv2.GaussianBlur(glow, (0, 0), 4.5) * 1.3 + cv2.GaussianBlur(glow, (0, 0), 2) * 0.6  # match the bokeh blur of the plate
            roi = img[y0:y1, x0:x1].astype(np.float32)
            img[y0:y1, x0:x1] = np.clip(roi + bloom * 1.1, 0, 255).astype(np.uint8)
        return img
