"""Developer overlay (F3 or --debug): shows WHY a gesture is accepted or rejected."""
import pygame

import settings as S
import ui
from gestures import EXT, FOLD, PART
from settings import COLORS

STATE_COL = {EXT: (90, 225, 130), PART: (255, 196, 60), FOLD: (235, 80, 90), None: (90, 100, 130)}
NAMES = ("THUMB", "INDEX", "MIDDLE", "RING", "PINKY")
FLICK_COL = {"UNARMED": (150, 160, 200), "ARMED": (90, 225, 130), "COOLDOWN": (255, 196, 60)}


def draw_debug(surf, snap, topleft=(20, 150), w=340):
    x, y = topleft
    h = 462
    ui.draw_panel(surf, (x, y, w, h), (8, 14, 40, 225), radius=14)
    cx, cy = x + 12, y + 10

    def line(text, color=COLORS["white"], size=15):
        nonlocal cy
        ui.draw_text(surf, text, size, (cx, cy), color, "topleft", shadow=False)
        cy += size + 5

    line("DEBUG  (F3 to hide)", COLORS["accent"], 16)
    ok = snap.status == "CONNECTED"
    if not (ok and snap.hand_present):
        line("NO HAND  - nothing is accepted", COLORS["red"])
        _log(surf, snap, cx, y + h - 118, w)
        return
    line(f"gesture {snap.gesture}   conf {snap.confidence:.2f}   "
         f"{'OK' if snap.confidence >= S.MIN_HAND_CONFIDENCE + 0.1 else 'LOW'}")
    line(f"hand scale {snap.scale:.3f}   speed {snap.hand_speed:.1f}/s  (limit {S.HAND_SPEED_LIMIT:.0f})",
         COLORS["text_dim"], 14)

    # finger extension scores with hysteresis markers
    bar_x, bar_w = cx + 62, w - 62 - 84
    for i, name in enumerate(NAMES):
        sc = snap.scores[i] if snap.scores else 0.0
        st = snap.fingers[i]
        ui.draw_text(surf, name, 13, (cx, cy + 6), STATE_COL[st], "midleft", shadow=False)
        bar = pygame.Rect(bar_x, cy, bar_w, 12)
        pygame.draw.rect(surf, (36, 48, 90), bar, border_radius=4)
        pygame.draw.rect(surf, STATE_COL[st], (bar.x, bar.y, int(bar.w * min(1, sc)), bar.h), border_radius=4)
        for thr in (S.FINGER_FOLD_ON, S.FINGER_EXT_ON):
            tx = bar.x + int(bar.w * thr)
            pygame.draw.line(surf, (255, 255, 255), (tx, bar.y - 2), (tx, bar.bottom + 2), 1)
        ui.draw_text(surf, f"{sc:.2f} {(st or '-')[:4]}", 13, (bar.right + 6, cy + 6), STATE_COL[st],
                     "midleft", shadow=False)
        cy += 18
    cy += 4

    # gun
    if snap.gun_active:
        line("GUN: ACTIVE", COLORS["green"])
    else:
        line("GUN: not active", COLORS["text_dim"])
    for r in (snap.gun_reasons or [])[:2]:
        line("  - " + r, (255, 160, 150), 13)

    # shooter
    col = FLICK_COL.get(snap.flick_state, COLORS["white"])
    line(f"SHOOTER: {snap.flick_state}", col)
    cd = min(1.0, snap.cooldown_left / max(1e-6, S.FIRE_COOLDOWN))
    bar = pygame.Rect(cx, cy, w - 24, 8)
    pygame.draw.rect(surf, (36, 48, 90), bar, border_radius=4)
    pygame.draw.rect(surf, (255, 196, 60), (bar.x, bar.y, int(bar.w * cd), bar.h), border_radius=4)
    cy += 14
    line("blocked: " + snap.block_reason if snap.block_reason else "blocked: no (shots allowed)",
         (255, 160, 150) if snap.block_reason else COLORS["text_dim"], 13)

    # thumb-span graph with thresholds
    g = pygame.Rect(cx, cy, w - 24, 70)
    pygame.draw.rect(surf, (20, 30, 66), g, border_radius=6)
    down, fire, arm = snap.thresholds
    lo, hi = 0.0, 1.0

    def gy(v):
        return int(g.bottom - (min(max(v, lo), hi) - lo) / (hi - lo) * g.h)

    for v, c in ((arm, (90, 225, 130)), (fire, (255, 120, 110)), (down, (110, 130, 190))):
        pygame.draw.line(surf, c, (g.x, gy(v)), (g.right, gy(v)), 1)
    if len(snap.span_hist) > 1:
        t_end = snap.span_hist[-1][0]
        pts = [(g.right - int((t_end - t) / 3.0 * g.w), gy(v)) for t, v in snap.span_hist]
        pts = [p for p in pts if p[0] >= g.x]
        if len(pts) > 1:
            pygame.draw.lines(surf, COLORS["accent"], False, pts, 2)
    ui.draw_text(surf, "thumb span (3 s)  green=arm  red=fire", 11, (g.x + 4, g.y + 2),
                 COLORS["text_dim"], "topleft", shadow=False)
    cy += g.h + 6
    _log(surf, snap, cx, cy, w)


def _log(surf, snap, cx, cy, w):
    for text in snap.log[-6:]:
        col = COLORS["gold"] if "FIRE" in text else (255, 160, 150) if "reject" in text or "glitch" in text \
            else COLORS["text_dim"]
        ui.draw_text(surf, text, 12, (cx, cy), col, "topleft", shadow=False)
        cy += 16
