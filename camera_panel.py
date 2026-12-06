"""In-game webcam panel: live feed + MediaPipe-style hand skeleton + status read-outs."""
import time

import pygame

import ui
from settings import COLORS
from gestures import EXT, FOLD, PART

FINGER_COLORS = {"thumb": (255, 176, 38), "index": (255, 80, 100), "middle": (90, 225, 130),
                 "ring": (90, 175, 255), "pinky": (205, 120, 255)}
FINGER_EDGES = {"thumb": [(0, 1), (1, 2), (2, 3), (3, 4)],
                "index": [(0, 5), (5, 6), (6, 7), (7, 8)],
                "middle": [(9, 10), (10, 11), (11, 12)],
                "ring": [(13, 14), (14, 15), (15, 16)],
                "pinky": [(0, 17), (17, 18), (18, 19), (19, 20)]}
FINGER_JOINTS = {"thumb": (1, 2, 3, 4), "index": (5, 6, 7, 8), "middle": (9, 10, 11, 12),
                 "ring": (13, 14, 15, 16), "pinky": (17, 18, 19, 20)}
PALM_EDGES = [(5, 9), (9, 13), (13, 17)]
STATE_COLORS = {EXT: (90, 225, 130), PART: (255, 196, 60), FOLD: (235, 80, 90), None: (90, 100, 130)}
LETTERS = ("T", "I", "M", "R", "P")
FINGERS = ("thumb", "index", "middle", "ring", "pinky")


class CameraPanel:
    def __init__(self):
        self._cache_key = None
        self._cache_img = None
        self._masks = {}
        self._frame = None
        self._frame_seq = -1

    # -- layout -----------------------------------------------------------------------
    @staticmethod
    def _fs(big):
        return 1.4 if big else 1.0

    def measure(self, w, big=False):
        fs = self._fs(big)
        pad = int(8 * fs)
        fh = int((w - 2 * pad) * 0.75)
        return int(pad + 20 * fs + 2 * fs + fh + 5 * fs + 16 * fs + 5 * fs + 8 * fs + 5 * fs
                   + 22 * fs + 3 * fs + 18 * fs + pad)

    # -- status text --------------------------------------------------------------------
    @staticmethod
    def status_line(snap):
        now = time.monotonic()
        if snap.status == "ERROR":
            return "CAMERA ERROR", COLORS["red"]
        if snap.status == "DISCONNECTED":
            return "CAMERA LOST", COLORS["red"]
        if snap.status != "CONNECTED":
            return "STARTING CAMERA...", COLORS["text_dim"]
        if now - snap.last_shot_t < 0.5:
            return "SHOT FIRED", COLORS["gold"]
        if snap.gun_active:
            if now - snap.gun_since < 0.9:
                return "GUN DETECTED", COLORS["green"]
            return "AIMING", COLORS["accent"]
        if snap.hand_present:
            return "HAND DETECTED", COLORS["white"]
        if now - snap.connected_at < 2.5:
            return "CAMERA CONNECTED", COLORS["green"]
        return "SHOW YOUR HAND", COLORS["text_dim"]

    # -- drawing --------------------------------------------------------------------------
    def draw(self, surf, snap, topleft, w, big=False, debug=False):
        fs = self._fs(big)
        pad = int(8 * fs)
        x, y = topleft
        rect = pygame.Rect(x, y, w, self.measure(w, big))
        ui.draw_panel(surf, rect, (10, 18, 50, 220), radius=int(16 * fs))
        cy = y + pad

        # header
        head = int(20 * fs)
        ui.draw_text(surf, "HAND CAM", int(14 * fs), (x + pad + 2, cy + head // 2),
                     COLORS["text_dim"], "midleft", shadow=False)
        ok = snap.status == "CONNECTED"
        pygame.draw.circle(surf, COLORS["green"] if ok else COLORS["red"],
                           (x + w - pad - int(6 * fs), cy + head // 2), int(5 * fs))
        if ok:
            ui.draw_text(surf, f"{snap.fps:.0f} FPS", int(12 * fs),
                         (x + w - pad - int(16 * fs), cy + head // 2), COLORS["text_dim"],
                         "midright", shadow=False)
        cy += head + int(2 * fs)

        # camera frame + skeleton
        fw = w - 2 * pad
        fh = int(fw * 0.75)
        fr = pygame.Rect(x + pad, cy, fw, fh)
        self._draw_frame(surf, snap, fr, fs)
        if snap.landmarks and ok:
            self._draw_skeleton(surf, snap, fr, fs, debug)
        cy += fh + int(5 * fs)

        # per-finger state dots
        cell = fw / 5
        row = int(16 * fs)
        for i, name in enumerate(FINGERS):
            cx = fr.x + cell * i + cell / 2
            col = STATE_COLORS[snap.fingers[i] if snap.hand_present else None]
            pygame.draw.circle(surf, col, (int(cx - 7 * fs), cy + row // 2), int(5 * fs))
            ui.draw_text(surf, LETTERS[i], int(14 * fs), (int(cx + 4 * fs), cy + row // 2),
                         FINGER_COLORS[name], "midleft", shadow=False)
        cy += row + int(5 * fs)

        # thumb-flick meter (distance thumb tip <-> index base, in palm lengths)
        bar = pygame.Rect(fr.x, cy, fw, int(8 * fs))
        pygame.draw.rect(surf, (40, 52, 96), bar, border_radius=4)
        if snap.hand_present:
            fillw = int(bar.w * min(1.0, snap.span / 1.0))
            col = COLORS["accent"] if snap.armed else (110, 130, 190)
            pygame.draw.rect(surf, col, (bar.x, bar.y, fillw, bar.h), border_radius=4)
        for thr in snap.thresholds[1:]:                       # fire level and arm level
            mx = bar.x + int(bar.w * min(1.0, max(0.0, thr)))
            pygame.draw.line(surf, (255, 255, 255), (mx, bar.y - 2), (mx, bar.bottom + 2), 2)
        cy += bar.h + int(5 * fs)

        # status line
        text, col = self.status_line(snap)
        ui.draw_text(surf, text, int(20 * fs), (x + w // 2, cy + int(11 * fs)), col)
        cy += int(22 * fs) + int(3 * fs)

        # pills
        pills = [("CAM", ok), ("HAND", ok and snap.hand_present), ("GUN", ok and snap.gun_active)]
        pw = (fw - 2 * int(4 * fs)) / 3
        for i, (label, on) in enumerate(pills):
            pr = pygame.Rect(int(fr.x + i * (pw + 4 * fs)), cy, int(pw), int(18 * fs))
            pygame.draw.rect(surf, (60, 190, 110) if on else (46, 58, 100), pr, border_radius=9)
            ui.draw_text(surf, label, int(12 * fs), pr.center,
                         (255, 255, 255) if on else (140, 152, 190), shadow=False)

    def _mask(self, size, radius):
        key = (size, radius)
        if key not in self._masks:
            m = pygame.Surface(size, pygame.SRCALPHA)
            pygame.draw.rect(m, (255, 255, 255, 255), m.get_rect(), border_radius=radius)
            self._masks[key] = m
        return self._masks[key]

    def _draw_frame(self, surf, snap, fr, fs):
        if snap.frame is None or snap.status != "CONNECTED":
            pygame.draw.rect(surf, (8, 14, 36), fr, border_radius=int(10 * fs))
            msg = "NO SIGNAL" if snap.status != "STARTING" else "STARTING..."
            ui.draw_text(surf, msg, int(18 * fs), fr.center, COLORS["text_dim"], shadow=False)
            return
        key = (snap.seq, fr.size)
        if key != self._cache_key:
            if snap.seq != self._frame_seq:
                self._frame = pygame.image.frombuffer(snap.frame, (snap.frame_w, snap.frame_h), "RGB")
                self._frame_seq = snap.seq
            img = pygame.Surface(fr.size, pygame.SRCALPHA)
            img.blit(pygame.transform.smoothscale(self._frame, fr.size), (0, 0))
            img.fill((150, 150, 160, 255), special_flags=pygame.BLEND_RGBA_MULT)   # darken a little
            img.blit(self._mask(fr.size, int(10 * fs)), (0, 0), special_flags=pygame.BLEND_RGBA_MULT)
            self._cache_key, self._cache_img = key, img
        surf.blit(self._cache_img, fr)

    def _draw_skeleton(self, surf, snap, fr, fs, debug=False):
        pts = [(fr.x + x * fr.w, fr.y + y * fr.h) for x, y in snap.landmarks]
        ipts = [(int(px), int(py)) for px, py in pts]
        lw = max(2, int(3 * fs))

        # bounding brackets
        xs = [p[0] for p in ipts]
        ys = [p[1] for p in ipts]
        box = pygame.Rect(min(xs), min(ys), max(xs) - min(xs), max(ys) - min(ys)).inflate(int(24 * fs), int(24 * fs))
        box = box.clip(fr)
        bc = COLORS["green"] if snap.gun_active else (230, 235, 255)
        L = int(14 * fs)
        for (px, py, dx, dy) in ((box.left, box.top, 1, 1), (box.right, box.top, -1, 1),
                                 (box.left, box.bottom, 1, -1), (box.right, box.bottom, -1, -1)):
            pygame.draw.line(surf, bc, (px, py), (px + dx * L, py), 2)
            pygame.draw.line(surf, bc, (px, py), (px, py + dy * L), 2)

        # bones
        for a, b in PALM_EDGES + [(0, 5), (0, 17)]:
            pygame.draw.line(surf, (235, 240, 255), ipts[a], ipts[b], max(1, lw - 1))
        for name in FINGERS:
            col = FINGER_COLORS[name]
            for a, b in FINGER_EDGES[name]:
                pygame.draw.line(surf, col, ipts[a], ipts[b], lw)
        # joints
        pygame.draw.circle(surf, (255, 255, 255), ipts[0], int(5 * fs))
        for name in FINGERS:
            col = FINGER_COLORS[name]
            for j in FINGER_JOINTS[name]:
                tip = j == FINGER_JOINTS[name][-1]
                r = int((6 if tip else 4) * fs)
                pygame.draw.circle(surf, (255, 255, 255), ipts[j], r)
                pygame.draw.circle(surf, col, ipts[j], max(1, r - 2))
        if debug:                                   # landmark indices 0..20
            for j, (px, py) in enumerate(ipts):
                ui.draw_text(surf, str(j), 11, (px + 9, py - 8), (255, 255, 255), shadow=False)
        # aiming ring on the index tip
        tip = ipts[8]
        ring = COLORS["crosshair"] if snap.gun_active else (200, 205, 225)
        pygame.draw.circle(surf, ring, tip, int(12 * fs), 2)

        # gesture chip
        label = snap.gesture
        font = ui.get_font(int(14 * fs))
        tw, th = font.size(label)
        chip = pygame.Rect(fr.x + 6, fr.y + 6, tw + 14, th + 6)
        pygame.draw.rect(surf, (10, 18, 50), chip, border_radius=8)
        pygame.draw.rect(surf, bc, chip, 2, border_radius=8)
        ui.draw_text(surf, label, int(14 * fs), chip.center, bc, shadow=False)
