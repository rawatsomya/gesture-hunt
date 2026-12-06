"""Unit tests for gesture classification and one-shot firing.   python -m unittest discover -s tests -v"""
import os
import sys
import unittest

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import settings as S  # noqa: E402
from gestures import EXT, FOLD, GestureEngine, ThumbShooter, analyze_fingers, classify  # noqa: E402
from synthetic import ALL4, make_hand  # noqa: E402

FPS = 30.0
GUN = make_hand(("index",), 1.0)


def feed(engine, hand, t, frames, conf=0.95):
    """Feed `hand` for `frames` frames. hand may be a list of hands (cycled by frame)."""
    events = []
    for k in range(frames):
        t += 1 / FPS
        h = hand[k % len(hand)] if isinstance(hand, list) and isinstance(hand[0], list) else hand
        _, ev = engine.process(h, t, conf=conf)
        events += ev
    return events, t


def fires(events):
    return sum(1 for k, _ in events if k == "fire")


def ready_engine(**kw):
    """Engine with the gun pose held long enough that shooting is allowed."""
    e = GestureEngine(**kw)
    _, t = feed(e, GUN, 0.0, 30)
    return e, t


FLICK = [make_hand(("index",), v) for v in (1.0, 0.7, 0.35, 0.1, 0.1)]


def flick(e, t, hands=FLICK):
    ev = []
    for h in hands:
        e_, t = feed(e, h, t, 1)
        ev += e_
    return ev, t


class FingerStateTests(unittest.TestCase):
    def test_gun_pose_states(self):
        st, _ = analyze_fingers(np.array(make_hand(("index",), 1.0)))
        self.assertEqual(st[0], EXT)
        self.assertEqual(st[1], EXT)
        self.assertTrue(all(s == FOLD for s in st[2:]))

    def test_fist_and_palm_and_peace(self):
        self.assertEqual(classify(analyze_fingers(np.array(make_hand((), 0.0)))[0]), "FIST")
        self.assertEqual(classify(analyze_fingers(np.array(make_hand(ALL4, 1.0)))[0]), "OPEN PALM")
        self.assertEqual(classify(analyze_fingers(np.array(make_hand(("index", "middle"), 0.0)))[0]), "PEACE")

    def test_pointing_vs_gun_depends_on_thumb(self):
        self.assertEqual(classify(analyze_fingers(np.array(make_hand(("index",), 0.0)))[0]), "POINTING")
        self.assertEqual(classify(analyze_fingers(np.array(make_hand(("index",), 1.0)))[0]), "FINGER GUN")

    def test_rotation_tilt_and_distance_do_not_change_states(self):
        for kw in (dict(rotate=-70), dict(rotate=45), dict(rotate=180), dict(tilt=40), dict(tilt=-40),
                   dict(zoom=0.5), dict(zoom=0.3), dict(rotate=30, tilt=30, zoom=0.6)):
            with self.subTest(**kw):
                st, span = analyze_fingers(np.array(make_hand(("index",), 1.0, **kw)))
                self.assertEqual(st[1], EXT)
                self.assertTrue(all(s == FOLD for s in st[2:]), st)
                self.assertGreater(span, 0.6)

    def test_thumb_span_is_stable_under_tilt(self):
        base = analyze_fingers(np.array(make_hand(("index",), 1.0)))[1]
        for tilt in (-45, 45):
            span = analyze_fingers(np.array(make_hand(("index",), 1.0, tilt=tilt)))[1]
            self.assertAlmostEqual(span, base, delta=0.05)


class GunModeTests(unittest.TestCase):
    def test_needs_consecutive_valid_frames(self):
        e = GestureEngine()
        feed(e, GUN, 0.0, 2)
        self.assertFalse(e.state.gun_active)
        feed(e, GUN, 0.1, 10)
        self.assertTrue(e.state.gun_active)
        self.assertEqual(e.state.gesture, "FINGER GUN")

    def test_flickering_pose_never_activates(self):
        e = GestureEngine()
        palm = make_hand(ALL4, 1.0)
        feed(e, [GUN, palm], 0.0, 60)        # alternating frames: never held long enough
        self.assertFalse(e.state.gun_active)

    def test_single_bad_frame_keeps_gun(self):
        e, t = ready_engine()
        feed(e, make_hand(ALL4, 1.0), t, 2)
        self.assertTrue(e.state.gun_active)

    def test_gun_drops_after_pose_broken(self):
        e, t = ready_engine()
        feed(e, make_hand((), 0.0), t, 15)
        self.assertFalse(e.state.gun_active)
        self.assertEqual(e.state.gesture, "FIST")

    def test_rejection_reasons_are_reported(self):
        e = GestureEngine()
        feed(e, make_hand(("index", "middle"), 1.0), 0.0, 10)
        self.assertFalse(e.state.gun_active)
        self.assertTrue(any("middle" in r for r in e.state.gun_reasons))


class ShootingTests(unittest.TestCase):
    def test_flick_fires_exactly_one_shot(self):
        e, t = ready_engine()
        feed(e, GUN, t, 6)                              # settle armed
        ev, t = flick(e, t)
        self.assertEqual(fires(ev), 1)

    def test_holding_thumb_down_does_not_repeat(self):
        e, t = ready_engine()
        feed(e, GUN, t, 6)
        ev, t = flick(e, t)
        ev2, t = feed(e, make_hand(("index",), 0.1), t, 60)
        self.assertEqual(fires(ev) + fires(ev2), 1)

    def test_thumb_must_return_up_before_next_shot(self):
        e, t = ready_engine()
        feed(e, GUN, t, 6)
        ev1, t = flick(e, t)
        # thumb half-way back (below the arm level) then dropping again must NOT fire
        half = [make_hand(("index",), v) for v in (0.1, 0.3, 0.45, 0.45, 0.1, 0.1)]
        ev2, t = flick(e, t + 1.0, half)
        self.assertEqual(fires(ev1), 1)
        self.assertEqual(fires(ev2), 0)
        # fully raising the thumb re-arms, then the second flick fires
        _, t = feed(e, GUN, t, 8)
        ev3, t = flick(e, t)
        self.assertEqual(fires(ev3), 1)

    def test_cooldown_limits_fire_rate(self):
        e, t = ready_engine()
        feed(e, GUN, t, 6)
        ev, t = flick(e, t)
        # very fast second flick inside the cooldown window must not fire
        fast = [make_hand(("index",), v) for v in (1.0, 1.0, 1.0, 0.1)]
        ev2, t = flick(e, t, fast)
        self.assertEqual(fires(ev + ev2), 1)
        self.assertGreaterEqual(S.FIRE_COOLDOWN, 0.2)

    def test_slow_thumb_drift_never_fires(self):
        e, t = ready_engine()
        ev = []
        for v in np.linspace(1.0, 0.1, 45):
            e_, t = feed(e, make_hand(("index",), float(v)), t, 1)
            ev += e_
        self.assertEqual(fires(ev), 0)

    def test_no_shot_without_finger_gun(self):
        e = GestureEngine()
        _, t = feed(e, make_hand((), 0.0), 0.0, 20)
        ev, t = flick(e, t, [make_hand((), v) for v in (1.0, 0.7, 0.35, 0.1)])
        self.assertEqual(fires(ev), 0)

    def test_no_shot_right_after_raising_the_gun(self):
        e = GestureEngine()
        feed(e, GUN, 0.0, 8)                           # gun just became active
        ev, _ = flick(e, 0.3)
        self.assertEqual(fires(ev), 0)

    def test_steady_hold_with_landmark_jitter_never_fires(self):
        rng = np.random.default_rng(3)
        for zoom in (1.0, 0.5):                         # near and far from the camera
            with self.subTest(zoom=zoom):
                e = GestureEngine()
                hands = [make_hand(("index",), 1.0, zoom=zoom, noise=0.004, rng=rng) for _ in range(400)]
                ev, _ = feed(e, hands, 0.0, 400)
                self.assertEqual(fires(ev), 0)
                self.assertTrue(e.state.gun_active)

    def test_flick_still_fires_with_jitter(self):
        rng = np.random.default_rng(5)
        e = GestureEngine()
        _, t = feed(e, [make_hand(("index",), 1.0, noise=0.003, rng=rng) for _ in range(40)], 0.0, 40)
        ev, t = flick(e, t, [make_hand(("index",), v, noise=0.003, rng=rng) for v in (1.0, 0.7, 0.35, 0.1, 0.1)])
        self.assertEqual(fires(ev), 1)

    def test_flick_works_for_rotated_hand(self):
        for rot in (-35, 30):
            with self.subTest(rot=rot):
                e = GestureEngine()
                _, t = feed(e, make_hand(("index",), 1.0, rotate=rot), 0.0, 30)
                ev, t = flick(e, t, [make_hand(("index",), v, rotate=rot) for v in (1.0, 0.7, 0.35, 0.1, 0.1)])
                self.assertEqual(fires(ev), 1)

    def test_calibrated_small_thumb_range(self):
        e = GestureEngine(thumb_range=(0.45, 0.70))      # user with a small thumb range
        _, t = feed(e, make_hand(("index",), 0.85), 0.0, 30)
        small = [make_hand(("index",), v) for v in (0.85, 0.7, 0.5, 0.3, 0.3)]
        ev, _ = flick(e, t, small)
        self.assertEqual(fires(ev), 1)


class SafetyTests(unittest.TestCase):
    def test_tracking_loss_never_fires_and_needs_rearm(self):
        e, t = ready_engine()
        feed(e, GUN, t, 6)
        _, t = feed(e, None, t, 40)                       # hand disappears for >1 s
        self.assertFalse(e.state.hand_present)
        self.assertFalse(e.state.gun_active)
        ev, t = feed(e, make_hand(("index",), 0.1), t, 30)   # reappears with thumb already down
        self.assertEqual(fires(ev), 0)

    def test_short_tracking_blink_cannot_fire(self):
        e, t = ready_engine()
        feed(e, GUN, t, 6)
        _, t = feed(e, None, t, 3)                        # 0.1 s blink
        ev, t = feed(e, make_hand(("index",), 0.1), t, 10)
        self.assertEqual(fires(ev), 0)

    def test_low_confidence_frames_never_fire(self):
        e, t = ready_engine()
        feed(e, GUN, t, 6)
        ev = []
        for h in FLICK:
            e_, t = feed(e, h, t, 1, conf=0.3)
            ev += e_
        self.assertEqual(fires(ev), 0)

    def test_marginal_confidence_blocks_shot(self):
        e, t = ready_engine()
        feed(e, GUN, t, 6)
        ev = []
        for h in FLICK:
            e_, t = feed(e, h, t, 1, conf=S.MIN_HAND_CONFIDENCE + 0.02)
            ev += e_
        self.assertEqual(fires(ev), 0)

    def test_tracking_glitch_blocks_shot(self):
        e, t = ready_engine()
        feed(e, GUN, t, 6)
        jump = make_hand(("index",), 1.0, shift=(0.5, 0.0))     # wrist teleports
        _, t = feed(e, jump, t, 1)
        ev, t = flick(e, t, [make_hand(("index",), v, shift=(0.5, 0)) for v in (1.0, 0.7, 0.35, 0.1)])
        self.assertEqual(fires(ev), 0)

    def test_fast_hand_motion_blocks_shot(self):
        e, t = ready_engine()
        feed(e, GUN, t, 6)
        ev = []
        for i, v in enumerate((1.0, 0.7, 0.35, 0.1, 0.1)):
            e_, t = feed(e, make_hand(("index",), v, shift=(0.10 * i, 0)), t, 1)  # fast sweeping hand
            ev += e_
        self.assertEqual(fires(ev), 0)


class AimTests(unittest.TestCase):
    def test_mirrored_direction(self):
        e = GestureEngine()
        feed(e, make_hand(("index",), 1.0, shift=(-0.1, 0)), 0.0, 20)
        left = e.state.aim[0]
        feed(e, make_hand(("index",), 1.0, shift=(0.1, 0)), 1.0, 40)
        right = e.state.aim[0]
        feed(e, make_hand(("index",), 1.0, shift=(0, -0.1)), 2.0, 40)
        up = e.state.aim[1]
        feed(e, make_hand(("index",), 1.0, shift=(0, 0.1)), 3.0, 40)
        down = e.state.aim[1]
        self.assertGreater(right, left)
        self.assertGreater(down, up)

    def test_smoothing_reduces_jitter(self):
        rng = np.random.default_rng(9)
        e = GestureEngine()
        xs = []
        for k in range(150):
            e.process(make_hand(("index",), 1.0, noise=0.004, rng=rng), (k + 1) / FPS, conf=0.95)
            xs.append(e.state.aim[0])
        raw_px = 0.004 * S.WIDTH / (e.region[2] - e.region[0])
        self.assertLess(np.std(xs[30:]), raw_px)


class PauseTests(unittest.TestCase):
    def test_open_palm_hold_pauses_once(self):
        e = GestureEngine()
        palm = make_hand(ALL4, 1.0)
        ev, t = feed(e, palm, 0.0, 20)
        self.assertFalse(ev)
        ev, t = feed(e, palm, t, 20)
        self.assertEqual([k for k, _ in ev], ["pause"])


class ShooterUnitTests(unittest.TestCase):
    def test_state_machine_direct(self):
        s = ThumbShooter((0.2, 0.8))
        t, fired = 0.0, 0
        for v in [0.8] * 6 + [0.7, 0.5, 0.3, 0.25, 0.25]:
            t += 1 / FPS
            f, _ = s.update(t, v)
            fired += f
        self.assertEqual(fired, 1)
        self.assertEqual(s.state, s.COOLDOWN)

    def test_block_reason_resets_to_unarmed(self):
        s = ThumbShooter((0.2, 0.8))
        t = 0.0
        for _ in range(6):
            t += 1 / FPS
            s.update(t, 0.8)
        self.assertEqual(s.state, s.ARMED)
        s.update(t + 0.03, 0.8, block="test")
        self.assertEqual(s.state, s.UNARMED)


if __name__ == "__main__":
    unittest.main()
