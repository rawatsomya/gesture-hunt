"""Round / ammunition / game-over logic, driven by REAL gesture-engine events.

The Game window is never opened: Game.__new__ skips __init__ (no display, no audio, no camera).
If pygame is not installed the module is replaced by a stub so only the logic is exercised.
Run:  python -m unittest discover -s tests -v
"""
import os
import random
import sys
import tempfile
import types
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

try:
    import pygame  # noqa: F401  (real library: only importing, nothing is initialised)
except ImportError:
    sys.modules["pygame"] = mock.MagicMock()

import settings as S  # noqa: E402
from duck import Duck  # noqa: E402
from effects import Effects  # noqa: E402
import game as game_module  # noqa: E402
from game import GAMEOVER, PAUSED, PLAYING, Game  # noqa: E402
from gestures import GestureEngine  # noqa: E402
from input_source import InputState  # noqa: E402
from synthetic import make_hand  # noqa: E402

FPS = 30.0
DT = 1 / FPS
IDLE = InputState(aim=(640, 360), valid=True, fire=False)


class SilentAudio:
    def __init__(self):
        self.played = []

    def play(self, name):
        self.played.append(name)


def make_game():
    """A Game with every attribute update_playing()/shoot() needs, minus window/audio/camera."""
    g = Game.__new__(Game)
    g.audio = SilentAudio()
    g.effects = Effects()
    g.rng = random.Random(42)
    g.t = 0.0
    g.state = PLAYING
    g.fade = 0.0
    g.shake = g.damage_flash = g.kick = 0.0
    g.highscore = 0
    g._warn_t = -9.0
    g.go_score = 0.0
    g.reset_run()
    g.ducks = []                   # empty sky: every shot is a miss unless a test adds a duck
    g.spawn_timer = 1e9            # no random spawns -> deterministic
    return g


def fire_input(pos=(640, 360), valid=True):
    return InputState(aim=pos, valid=valid, fire=True, fire_pos=pos)


class GestureDriver:
    """Feeds synthetic hand frames to the real GestureEngine and forwards its events to the game,
    exactly like HandInput does in the real application."""

    def __init__(self, game):
        self.game, self.engine, self.t = game, GestureEngine(), 0.0
        self.fire_events = 0

    def frames(self, hand, n=1, conf=0.95):
        for _ in range(n):
            self.t += DT
            state, events = self.engine.process(hand, self.t, conf=conf)
            fire = [e for e in events if e[0] == "fire"]
            self.fire_events += len(fire)
            inp = InputState(aim=(int(state.aim[0]), int(state.aim[1])),
                             valid=state.gun_active and state.hand_present,
                             fire=bool(fire), fire_pos=fire[0][1] if fire else None)
            self.game.update_playing(DT, inp)

    def ready(self):
        self.frames(make_hand(("index",), 1.0), 30)

    def flick(self):
        for v in (1.0, 0.7, 0.35, 0.1, 0.1):
            self.frames(make_hand(("index",), v))


class AmmoTests(unittest.TestCase):
    def test_round_starts_with_8_bullets(self):
        g = make_game()
        self.assertEqual(S.MAGAZINE, 8)
        self.assertEqual(g.ammo, 8)

    def test_one_valid_gesture_uses_exactly_one_bullet(self):
        g = make_game()
        d = GestureDriver(g)
        d.ready()
        self.assertEqual(g.ammo, 8)              # steady gun: nothing spent
        d.flick()
        self.assertEqual(d.fire_events, 1)
        self.assertEqual(g.ammo, 7)
        self.assertEqual(g.shots, 1)
        d.frames(make_hand(("index",), 0.1), 60)  # thumb held down for 2 s: still one bullet
        self.assertEqual(g.ammo, 7)
        self.assertEqual(g.shots, 1)

    def test_each_of_8_gestures_costs_one_bullet(self):
        g = make_game()
        d = GestureDriver(g)
        d.ready()
        for n in range(1, 9):
            d.flick()
            self.assertEqual(g.shots, n)
            self.assertEqual(g.ammo, 8 - n)
            d.frames(make_hand(("index",), 1.0), 20)        # thumb back up: re-arm
            if n < 8:
                self.assertEqual(g.ammo, 8 - n)
        self.assertEqual(d.fire_events, 8)

    def test_invalid_gestures_do_not_consume_ammo(self):
        g = make_game()
        d = GestureDriver(g)
        # fist (no finger gun): thumb moves like a flick, nothing may fire
        d.frames(make_hand((), 0.0), 30)
        for v in (1.0, 0.7, 0.35, 0.1, 0.1):
            d.frames(make_hand((), v))
        # peace sign, open palm, low-confidence frames, lost hand
        d.frames(make_hand(("index", "middle"), 1.0), 20)
        d.frames(make_hand(("index", "middle", "ring", "pinky"), 1.0), 10)
        d.ready()
        for v in (1.0, 0.7, 0.35, 0.1):
            d.frames(make_hand(("index",), v), 1, conf=0.3)
        d.frames(None, 20)
        self.assertEqual(d.fire_events, 0)
        self.assertEqual(g.ammo, 8)
        self.assertEqual(g.shots, 0)

    def test_invalid_input_flags_never_shoot(self):
        g = make_game()
        g.update_playing(DT, fire_input(valid=False))      # fire flag without a valid gun
        self.assertEqual(g.ammo, 8)

    def test_hit_and_miss_both_cost_exactly_one_bullet(self):
        g = make_game()
        duck = Duck("mallard", 1, g.rng)
        duck.x, duck.y, duck.vx, duck.vy, duck.amp = 640, 360, 0, 0, 0
        g.ducks = [duck]
        g.update_playing(0.0, fire_input((640, 360)))      # hit
        self.assertEqual((g.ammo, g.hits), (7, 1))
        g.update_playing(0.0, fire_input((50, 50)))        # miss
        self.assertEqual((g.ammo, g.hits, g.score > 0), (6, 1, True))
        score = g.score
        g.update_playing(0.0, fire_input((50, 50)))        # another miss: no points
        self.assertEqual((g.ammo, g.score), (5, score))


class EmptyMagazineTests(unittest.TestCase):
    def test_empty_magazine_reloads_and_never_ends_the_round(self):
        g = make_game()
        for _ in range(8):
            g.update_playing(0.0, fire_input())
        self.assertEqual(g.ammo, 0)
        self.assertGreater(g.reload_timer, 0)
        self.assertEqual(g.state, PLAYING)                 # graceful: no game over
        g.update_playing(0.0, fire_input())                # shot while reloading is ignored
        self.assertEqual((g.ammo, g.shots), (0, 8))
        for _ in range(int(S.RELOAD_TIME / DT) + 2):
            g.update_playing(DT, IDLE)
        self.assertEqual(g.ammo, 8)
        self.assertEqual(g.reload_timer, 0)
        self.assertEqual(g.state, PLAYING)

    def test_ignored_shot_while_reloading_has_visible_feedback(self):
        g = make_game()
        for _ in range(8):
            g.update_playing(0.0, fire_input())
        g.t = 5.0
        g.update_playing(0.0, fire_input())
        self.assertTrue(any(getattr(i, "text", "") == "RELOADING" for i in g.effects.items))


class RoundEndTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self._patch = mock.patch.object(game_module, "HIGHSCORE_FILE", os.path.join(self._tmp.name, "hs.json"))
        self._patch.start()

    def tearDown(self):
        self._patch.stop()
        self._tmp.cleanup()

    def test_round_is_long_enough_for_all_bullets(self):
        # 8 bullets at the fastest legal rate (one per cooldown) must fit comfortably in a round
        self.assertGreater(S.GAME_TIME, 8 * S.FIRE_COOLDOWN * 5)

    def test_round_ends_when_time_runs_out(self):
        g = make_game()
        g.time_left = 0.05
        g.update_playing(0.1, IDLE)
        self.assertEqual(g.state, GAMEOVER)
        self.assertEqual(g.go_reason, "TIME'S UP")
        self.assertIn("gameover", g.audio.played)

    def test_round_ends_when_lives_run_out(self):
        g = make_game()
        g.lives = 1
        duck = Duck("mallard", 1, g.rng)
        duck.escaped = duck.removed = True
        g.ducks = [duck]
        g.update_playing(DT, IDLE)
        self.assertEqual((g.lives, g.state, g.go_reason), (0, GAMEOVER, "OUT OF LIVES"))

    def test_pause_does_not_spend_ammo_or_time(self):
        g = make_game()
        before = g.time_left
        g.update_playing(DT, InputState(aim=(0, 0), valid=True, fire=True, pause=True))
        self.assertEqual((g.state, g.ammo, g.time_left), (PAUSED, 8, before))

    def test_restart_gives_a_fresh_round_with_8_bullets(self):
        g = make_game()
        for _ in range(5):
            g.update_playing(0.0, fire_input())
        g.score, g.lives, g.combo, g.time_left = 900, 1, 4, 3.0
        g.time_left = 0.0
        g.update_playing(DT, IDLE)
        self.assertEqual(g.state, GAMEOVER)
        g.start_game()
        self.assertEqual(g.state, PLAYING)
        self.assertEqual((g.ammo, g.shots, g.hits, g.score, g.combo), (8, 0, 0, 0, 0))
        self.assertEqual((g.lives, g.reload_timer, g.time_left), (S.MAX_LIVES, 0, S.GAME_TIME))
        self.assertEqual(g.ducks, [])

    def test_high_score_saved_between_rounds(self):
        g = make_game()
        g.score = 500
        g.time_left = 0.0
        g.update_playing(DT, IDLE)
        self.assertTrue(g.new_best)
        self.assertEqual(g.load_highscore(), 500)


if __name__ == "__main__":
    unittest.main()
