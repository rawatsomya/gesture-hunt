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
from duck import Duck, pick_kind  # noqa: E402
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


class ProgressiveDifficultyTests(unittest.TestCase):
    """Swift ducks unlock at S.SWIFT_UNLOCK_SCORE (2,000) points - by score only."""

    def kinds_spawned(self, g, n=400):
        g.ducks = []
        for _ in range(n):
            g.spawn_duck()
        return {d.kind for d in g.ducks}

    def test_unlock_threshold_is_2000(self):
        self.assertEqual(S.SWIFT_UNLOCK_SCORE, 2000)

    def test_pick_kind_never_returns_swift_below_2000(self):
        rng = random.Random(1)
        for score in (0, 500, 1999):
            for level in (1, 4, 7):
                kinds = {pick_kind(level, rng, score) for _ in range(500)}
                self.assertEqual(kinds, {"mallard", "heavy"})

    def test_pick_kind_default_score_is_locked(self):
        rng = random.Random(2)
        self.assertNotIn("swift", {pick_kind(3, rng) for _ in range(500)})

    def test_pick_kind_allows_swift_at_exactly_2000(self):
        rng = random.Random(3)
        self.assertEqual({pick_kind(1, rng, 2000) for _ in range(800)}, {"mallard", "heavy", "swift"})

    def test_game_spawns_only_heavy_and_mallard_at_1999(self):
        g = make_game()
        g.score = 1999
        self.assertEqual(self.kinds_spawned(g), {"mallard", "heavy"})

    def test_game_spawns_swift_alongside_others_at_2000(self):
        g = make_game()
        g.score = 2000
        self.assertEqual(self.kinds_spawned(g), {"mallard", "heavy", "swift"})

    def test_unlock_ignores_elapsed_time_and_level(self):
        late = make_game()
        late.score, late.elapsed = 1999, 10 * S.LEVEL_DURATION     # late in the round, still locked
        late.update_playing(0.0, IDLE)
        self.assertGreaterEqual(late.level, 5)
        self.assertEqual(self.kinds_spawned(late), {"mallard", "heavy"})
        early = make_game()
        early.score, early.elapsed = 2000, 0.0                      # first second, already unlocked
        early.update_playing(0.0, IDLE)
        self.assertEqual(early.level, 1)
        self.assertIn("swift", self.kinds_spawned(early))

    def test_update_playing_spawn_path_respects_the_gate(self):
        g = make_game()
        g.score = 1500
        seen = set()
        for _ in range(3000):
            g.spawn_timer = 0.0
            g.ducks = []
            g.update_playing(0.0, IDLE)
            seen |= {d.kind for d in g.ducks}
        self.assertEqual(seen, {"mallard", "heavy"})

    def test_hit_that_crosses_2000_unlocks_swift(self):
        g = make_game()
        g.score = 1950
        self.assertNotIn("swift", self.kinds_spawned(g))
        duck = Duck("mallard", 1, g.rng)
        duck.x, duck.y, duck.vx, duck.vy, duck.amp = 640, 360, 0, 0, 0
        g.ducks = [duck]
        g.update_playing(0.0, fire_input((640, 360)))
        self.assertGreaterEqual(g.score, 2000)
        self.assertIn("swift", self.kinds_spawned(g))

    def test_new_round_relocks_swift(self):
        g = make_game()
        g.score = 2500
        g.start_game()
        self.assertEqual(g.score, 0)
        self.assertNotIn("swift", self.kinds_spawned(g))

    def test_swift_ramps_in_gradually(self):
        rng = random.Random(4)
        def swift_share(score):
            return sum(pick_kind(3, rng, score) == "swift" for _ in range(6000)) / 6000
        self.assertLess(swift_share(2000), swift_share(2000 + S.SWIFT_RAMP_SCORE))

    def test_phase1_ducks_are_slower_than_unscaled(self):
        g = make_game()
        g.score = 0
        self.assertLess(g.duck_speed_scale(), 1.0)
        for _ in range(200):
            g.spawn_duck()
        # fastest possible Mallard speed in phase 1 stays under the old unscaled maximum
        mallards = [abs(d.vx) for d in g.ducks if d.kind == "mallard"]
        self.assertLess(max(mallards), 210 * (1 + 0.07 * (S.PHASE1_MAX_LEVEL - 1)))

    def test_swift_stays_clearly_faster_than_the_other_ducks(self):
        g = make_game()
        for score in (2000, 3500, 6000):
            g.score = score
            g.ducks = []
            for _ in range(400):
                g.spawn_duck()
            speeds = {k: [abs(d.vx) for d in g.ducks if d.kind == k] for k in ("swift", "mallard", "heavy")}
            self.assertGreater(min(speeds["swift"]), max(speeds["mallard"]))
            self.assertGreater(min(speeds["swift"]), max(speeds["heavy"]))

    def test_difficulty_rises_gradually_and_never_exceeds_clock_level(self):
        g = make_game()
        g.elapsed = 10 * S.LEVEL_DURATION
        g.level = 11
        prev = g.difficulty_level()
        for score in range(0, 8000, 100):
            g.score = score
            lvl = g.difficulty_level()
            self.assertGreaterEqual(lvl, prev)
            self.assertLessEqual(lvl, g.level)
            self.assertLessEqual(lvl - prev, 1)       # no sudden jumps
            prev = lvl
        g.score = 1999
        self.assertEqual(g.difficulty_level(), S.PHASE1_MAX_LEVEL)

    def test_existing_duck_types_are_unchanged(self):
        self.assertEqual(set(S.DUCK_KINDS), {"mallard", "swift", "heavy"})
        self.assertEqual((S.DUCK_KINDS["heavy"]["speed"], S.DUCK_KINDS["mallard"]["speed"],
                          S.DUCK_KINDS["swift"]["speed"]), (0.65, 1.0, 1.7))


if __name__ == "__main__":
    unittest.main()
