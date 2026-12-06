"""Synthetic 21-landmark hands for unit tests (no camera needed)."""
import numpy as np

MCPS = {"index": (0.43, 0.62), "middle": (0.50, 0.60), "ring": (0.57, 0.62), "pinky": (0.63, 0.66)}
LENS = {"index": (0.07, 0.045, 0.04), "middle": (0.08, 0.05, 0.04),
        "ring": (0.074, 0.047, 0.04), "pinky": (0.06, 0.038, 0.035)}
FIRST = {"index": 5, "middle": 9, "ring": 13, "pinky": 17}
ALL4 = ("index", "middle", "ring", "pinky")


def make_hand(ext=("index",), thumb=1.0, shift=(0.0, 0.0), rotate=0.0, tilt=0.0, zoom=1.0,
              noise=0.0, rng=None):
    """thumb: 1.0 = thumb raised far out, 0.0 = thumb dropped onto the index base.
    rotate: in-plane degrees. tilt: degrees about the x axis (hand leaning toward the camera).
    zoom: <1 = hand further from the camera. noise: gaussian landmark jitter (normalised units)."""
    p = np.zeros((21, 3))
    p[0] = (0.5, 0.85, 0)
    for name, (mx, my) in MCPS.items():
        i = FIRST[name]
        l1, l2, l3 = LENS[name]
        p[i] = (mx, my, 0)
        if name in ext:
            p[i + 1] = (mx, my - l1, 0)
            p[i + 2] = (mx, my - l1 - l2, 0)
            p[i + 3] = (mx, my - l1 - l2 - l3, 0)
        else:   # curled: up, then folds back over the palm
            p[i + 1] = (mx, my - l1, 0)
            p[i + 2] = (mx, my - l1 + 0.01, 0.03)
            p[i + 3] = (mx, my - l1 + 0.03, 0.05)
    t = thumb
    p[1] = (0.40, 0.78, 0)
    p[2] = (0.34, 0.72, 0)
    p[3] = (0.34 - 0.06 * t, 0.66 + 0.04 * (1 - t), 0)
    p[4] = (0.40 - 0.18 * t, 0.64 - 0.02 * t, 0)
    if t < 0.3:                       # dropped: thumb bends onto the index base
        p[3] = (0.37, 0.68, 0)
        p[4] = (0.40, 0.65, 0.02)
    c = np.array([0.5, 0.7, 0.0])
    p = (p - c) * zoom
    if tilt:
        a = np.radians(tilt)
        p = p @ np.array([[1, 0, 0], [0, np.cos(a), -np.sin(a)], [0, np.sin(a), np.cos(a)]]).T
    if rotate:
        a = np.radians(rotate)
        p = p @ np.array([[np.cos(a), -np.sin(a), 0], [np.sin(a), np.cos(a), 0], [0, 0, 1]]).T
    p = p + c
    p[:, 0] += shift[0]
    p[:, 1] += shift[1]
    if noise:
        p = p + (rng or np.random.default_rng(1)).normal(0, noise, p.shape)
    return [tuple(r) for r in p]
