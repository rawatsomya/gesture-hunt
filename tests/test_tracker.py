
"""Tests the camera worker thread with a fake camera + fake MediaPipe (no hardware needed)."""

import os
import sys
import time
import types
import unittest

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import hand_tracking as ht  # noqa: E402
from synthetic import make_hand  # noqa: E402


def fake_cv2(opened=True, frames_before_fail=None, delivers=True):
    cv2 = types.SimpleNamespace(
        CAP_AVFOUNDATION=0,
        CAP_ANY=0,
        CAP_PROP_FRAME_WIDTH=0,
        CAP_PROP_FRAME_HEIGHT=0,
        CAP_PROP_FPS=0,
        CAP_PROP_BUFFERSIZE=0,
        COLOR_BGR2RGB=0,
        INTER_AREA=0,
        setNumThreads=lambda n: None,
        flip=lambda f, c: f[:, ::-1],
        cvtColor=lambda f, c: np.ascontiguousarray(f[:, :, ::-1]),
        resize=lambda f, size, interpolation=0: np.zeros(
            (size[1], size[0], 3), np.uint8
        ),
    )

    class Cap:
        def __init__(self, *a):
            self.n = 0

        def isOpened(self):
            return opened

        def set(self, *a):
            pass

        def read(self):
            time.sleep(0.008)
            self.n += 1

            if not delivers or (
                frames_before_fail is not None
                and self.n > frames_before_fail
            ):
                return False, None

            return True, np.zeros((480, 640, 3), np.uint8)

        def release(self):
            pass

    cv2.VideoCapture = Cap
    return cv2


class Script:
    """Fake detector: holds the finger gun, then does one thumb flick, then holds it down."""

    name = "fake"

    def __init__(self, conf=0.95):
        self.i, self.conf = 0, conf

    def detect(self, rgb, ts):
        self.i += 1
        flick = (1.0, 0.7, 0.35, 0.1)
        v = (
            1.0
            if self.i < 90
            else flick[self.i - 90]
            if self.i - 90 < 4
            else 0.1
        )
        return make_hand(("index",), v), self.conf

    def close(self):
        pass


class TrackerTests(unittest.TestCase):

    def setUp(self):
        self._saved = (ht.cv2, ht.mp, ht.build_detector)
        ht.mp = types.SimpleNamespace()

    def tearDown(self):
        ht.cv2, ht.mp, ht.build_detector = self._saved

    def test_camera_cannot_be_opened_is_reported(self):
        ht.cv2 = fake_cv2(opened=False)
        tr = ht.HandTracker(0)

        self.assertFalse(tr.start())
        self.assertEqual(tr.snapshot().status, "ERROR")
        self.assertIn("camera", tr.snapshot().message.lower())

    def test_camera_without_frames_is_reported(self):
        ht.cv2 = fake_cv2(delivers=False)
        tr = ht.HandTracker(0)

        self.assertFalse(tr.start())
        self.assertIn("no frames", tr.snapshot().message)

    def test_missing_packages_are_reported(self):
        ht.cv2 = None
        tr = ht.HandTracker(0)

        self.assertFalse(tr.start())
        self.assertIn("pip install", tr.snapshot().message)

    def test_frames_become_snapshot_and_single_fire_event(self):
        ht.cv2 = fake_cv2()
        ht.build_detector = lambda: Script()
        tr = ht.HandTracker(0)

        try:
            self.assertTrue(tr.start())
            time.sleep(1.8)

            snap = tr.snapshot()
            events = [
                e for e in tr.pop_events()
                if e[1] == "fire"
            ]

            self.assertEqual(snap.status, "CONNECTED")
            self.assertTrue(snap.hand_present)
            self.assertEqual(len(snap.landmarks), 21)
            self.assertEqual(len(snap.frame), 320 * 240 * 3)
            self.assertAlmostEqual(snap.confidence, 0.95)
            self.assertEqual(len(events), 1)

        finally:
            tr.stop()

    def test_low_confidence_detector_never_fires(self):
        ht.cv2 = fake_cv2()
        ht.build_detector = lambda: Script(conf=0.3)
        tr = ht.HandTracker(0)

        try:
            self.assertTrue(tr.start())
            time.sleep(1.8)

            self.assertFalse(tr.snapshot().hand_present)
            self.assertEqual(
                [
                    e for e in tr.pop_events()
                    if e[1] == "fire"
                ],
                [],
            )

        finally:
            tr.stop()

    def test_camera_disconnect_is_detected(self):
        ht.cv2 = fake_cv2(frames_before_fail=10)
        ht.build_detector = lambda: Script()
        tr = ht.HandTracker(0)

        try:
            self.assertTrue(tr.start())
            time.sleep(1.5)

            snap = tr.snapshot()

            self.assertEqual(snap.status, "DISCONNECTED")
            self.assertFalse(snap.gun_active)

        finally:
            tr.stop()


if __name__ == "__main__":
    unittest.main()
