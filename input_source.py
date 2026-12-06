"""Input abstraction.

The game never reads the mouse or the webcam directly. It only asks an input
source for an InputState each frame. MouseInput is a debug fallback; HandInput (webcam + MediaPipe) is the real
gameplay input. Both expose the SAME interface, so game.py does not care which is active.
"""
import time
from dataclasses import dataclass

import pygame


@dataclass
class InputState:
    aim: tuple = (0, 0)      # crosshair position in game pixels
    valid: bool = True       # True while the correct gesture (finger gun) is held
    fire: bool = False       # True for exactly one frame when a shot is registered
    pause: bool = False      # True for one frame when pause is requested
    tracking_ok: bool = True # False if the camera / hand is lost
    fire_pos: tuple = None   # where the shot lands (crosshair position just before the flick)


class MouseInput:
    """Temporary test controls: mouse moves crosshair, left click fires."""

    name = "mouse"
    dwell_mode = False       # menus use clicks (hand mode will use hover-to-select)

    def update(self, events):
        fire = pause = False
        for e in events:
            if e.type == pygame.MOUSEBUTTONDOWN and e.button == 1:
                fire = True
            elif e.type == pygame.KEYDOWN and e.key in (pygame.K_ESCAPE, pygame.K_p):
                pause = True
        return InputState(aim=pygame.mouse.get_pos(), valid=True, fire=fire, pause=pause)

    def close(self):
        pass


class HandInput:
    """Real gameplay input: webcam + MediaPipe. Same interface as MouseInput."""

    name = "hand"
    dwell_mode = True        # menus: hold the finger-gun over a button (or flick) to select

    def __init__(self, tracker):
        self.tracker = tracker

    def update(self, events):
        snap = self.tracker.snapshot()
        pause = any(e.type == pygame.KEYDOWN and e.key in (pygame.K_ESCAPE, pygame.K_p) for e in events)
        fire, fire_pos = False, None
        now = time.monotonic()
        for t, kind, payload in self.tracker.pop_events():
            if now - t > 0.35:                    # stale event
                continue
            if kind == "fire":
                fire, fire_pos = True, payload
            elif kind == "pause":
                pause = True
        return InputState(aim=(int(snap.aim[0]), int(snap.aim[1])),
                          valid=snap.gun_active and snap.hand_present, fire=fire, pause=pause,
                          tracking_ok=snap.hand_present, fire_pos=fire_pos)

    def close(self):
        self.tracker.stop()
