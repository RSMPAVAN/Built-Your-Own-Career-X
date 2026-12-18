"""Living window: finds a straight warm deck line and moves lights along it, deterministically."""
import cv2
import numpy as np

from navura_core.media.living_window import LivingWindow, find_deck


def plate():
    img = np.full((400, 600, 3), (60, 40, 30), np.uint8)
    cv2.line(img, (0, 200), (599, 230), (40, 180, 255), 3)  # warm deck lights (BGR)
    cv2.circle(img, (300, 320), 6, (40, 180, 255), -1)       # a reflection that is not on the line
    return img


def test_find_deck_line():
    d = find_deck(plate(), (0, 0, 600, 400))
    assert abs(d.y(0) - 200) <= 3 and abs(d.y(599) - 230) <= 3


def test_traffic_moves_and_is_repeatable():
    p = plate()
    a, b = LivingWindow(p, (0, 0, 600, 400), seed=3), LivingWindow(p, (0, 0, 600, 400), seed=3)
    assert np.array_equal(a.frame(10), b.frame(10))
    assert not np.array_equal(a.frame(0), a.frame(10))
    assert np.array_equal(a.frame(0)[:150], p[:150])  # sky untouched
