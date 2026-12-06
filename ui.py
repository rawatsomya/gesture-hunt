"""UI helpers: fonts, text, panels, buttons, crosshair, icons."""
import math

import pygame

from settings import COLORS, DWELL_TIME

_font_cache = {}


def get_font(size, bold=True):
    key = (size, bold)
    if key not in _font_cache:
        font = None
        for name in ("arialroundedmtbold", "trebuchetms", "verdana", "arial", "helvetica"):
            path = pygame.font.match_font(name, bold=bold)
            if path:
                font = pygame.font.Font(path, size)
                break
        if font is None:
            font = pygame.font.Font(None, int(size * 1.25))
        _font_cache[key] = font
    return _font_cache[key]


def mix(c1, c2, t):
    return tuple(int(a + (b - a) * t) for a, b in zip(c1[:3], c2[:3]))


def draw_text(surf, text, size, pos, color=(255, 255, 255), anchor="center",
              shadow=True, outline=0, outline_color=None, alpha=255, bold=True):
    font = get_font(size, bold)
    img = font.render(text, True, color)
    rect = img.get_rect()
    setattr(rect, anchor, (int(pos[0]), int(pos[1])))
    if outline:
        oc = outline_color or COLORS["navy"]
        o = font.render(text, True, oc)
        if alpha < 255:
            o.set_alpha(alpha)
        for dx, dy in ((-1, -1), (1, -1), (-1, 1), (1, 1), (0, -1), (0, 1), (-1, 0), (1, 0)):
            surf.blit(o, rect.move(dx * outline, dy * outline))
        surf.blit(o, rect.move(0, outline + 2))
    elif shadow:
        s = font.render(text, True, (0, 0, 0))
        s.set_alpha(int(90 * alpha / 255))
        surf.blit(s, rect.move(2, 3))
    if alpha < 255:
        img.set_alpha(alpha)
    surf.blit(img, rect)
    return rect


def draw_wave_text(surf, text, size, center, color, t, amp=8, outline=5, speed=3.0, spacing=2):
    """Title text where each letter bobs up and down."""
    font = get_font(size)
    widths = [font.size(ch)[0] for ch in text]
    total = sum(widths) + spacing * (len(text) - 1)
    x = center[0] - total / 2
    for i, ch in enumerate(text):
        y = center[1] + math.sin(t * speed + i * 0.6) * amp
        draw_text(surf, ch, size, (x + widths[i] / 2, y), color, "center", outline=outline)
        x += widths[i] + spacing


def vertical_gradient(w, h, top, bottom):
    surf = pygame.Surface((w, h))
    for y in range(h):
        pygame.draw.line(surf, mix(top, bottom, y / max(1, h - 1)), (0, y), (w, y))
    return surf


def draw_panel(surf, rect, color=None, radius=20, border=(255, 255, 255, 70)):
    color = color or COLORS["panel"]
    rect = pygame.Rect(rect)
    layer = pygame.Surface(rect.size, pygame.SRCALPHA)
    pygame.draw.rect(layer, color, layer.get_rect(), border_radius=radius)
    if border:
        pygame.draw.rect(layer, border, layer.get_rect(), 2, border_radius=radius)
    surf.blit(layer, rect)


def draw_heart(surf, center, size, color):
    x, y = center
    r = size * 0.28
    pygame.draw.circle(surf, color, (x - r, y - r * 0.4), r)
    pygame.draw.circle(surf, color, (x + r, y - r * 0.4), r)
    pygame.draw.polygon(surf, color, [(x - r * 2, y - r * 0.1), (x + r * 2, y - r * 0.1),
                                      (x, y + size * 0.55)])


class Button:
    def __init__(self, label, center, size=(280, 64), color=None, font_size=30):
        self.label = label
        self.base = pygame.Rect(0, 0, *size)
        self.base.center = center
        self.color = color or COLORS["accent"]
        self.font_size = font_size
        self.hover = False
        self.just_hovered = False
        self.hover_t = 0.0
        self.dwell = 0.0

    def update(self, aim, dt, pressed, dwell_enabled=False):
        """Returns True when the button is activated this frame."""
        was = self.hover
        self.hover = self.base.collidepoint(aim)
        self.just_hovered = self.hover and not was
        target = 1.0 if self.hover else 0.0
        self.hover_t += (target - self.hover_t) * min(1.0, dt * 14)
        if self.hover and dwell_enabled:
            self.dwell += dt
        else:
            self.dwell = 0.0
        if self.hover and pressed:
            self.dwell = 0.0
            return True
        if dwell_enabled and self.dwell >= DWELL_TIME:
            self.dwell = 0.0
            return True
        return False

    def draw(self, surf):
        k = 1 + 0.07 * self.hover_t
        rect = self.base.inflate(self.base.w * (k - 1), self.base.h * (k - 1))
        shadow = pygame.Surface(rect.size, pygame.SRCALPHA)
        pygame.draw.rect(shadow, (0, 0, 0, 80), shadow.get_rect(), border_radius=22)
        surf.blit(shadow, rect.move(0, 7))
        body = mix(self.color, (255, 255, 255), 0.25 * self.hover_t)
        pygame.draw.rect(surf, mix(body, (0, 0, 0), 0.25), rect.move(0, 4), border_radius=22)
        pygame.draw.rect(surf, body, rect, border_radius=22)
        hi = pygame.Surface((rect.w - 16, rect.h // 2 - 6), pygame.SRCALPHA)
        pygame.draw.rect(hi, (255, 255, 255, 60), hi.get_rect(), border_radius=16)
        surf.blit(hi, (rect.x + 8, rect.y + 6))
        pygame.draw.rect(surf, (255, 255, 255), rect, 3, border_radius=22)
        draw_text(surf, self.label, self.font_size, rect.center, COLORS["navy"], shadow=False)
        if self.dwell > 0:
            frac = min(1.0, self.dwell / DWELL_TIME)
            pygame.draw.arc(surf, (255, 255, 255), rect.inflate(18, 18),
                            math.pi / 2, math.pi / 2 + frac * math.tau, 5)


def draw_crosshair(surf, pos, t, valid=True, kick=0.0):
    x, y = int(pos[0]), int(pos[1])
    col = COLORS["crosshair"] if valid else (170, 182, 205)
    r = 26 + kick * 14
    pygame.draw.circle(surf, COLORS["navy"], (x, y), int(r) + 2, 6)
    pygame.draw.circle(surf, col, (x, y), int(r), 3)
    spin = t * 0.8 if valid else 0
    for i in range(4):
        a = spin + i * math.pi / 2
        c, s = math.cos(a), math.sin(a)
        p1 = (x + c * (r - 9), y + s * (r - 9))
        p2 = (x + c * (r + 11), y + s * (r + 11))
        pygame.draw.line(surf, COLORS["navy"], p1, p2, 7)
        pygame.draw.line(surf, col, p1, p2, 3)
    pygame.draw.circle(surf, COLORS["navy"], (x, y), 5)
    pygame.draw.circle(surf, (255, 255, 255) if valid else (200, 208, 225), (x, y), 3)


def draw_hand_icon(surf, cx, cy, index=True, thumb="up", scale=1.0):
    """Cartoon hand used on the instructions cards. thumb: 'up' | 'down' | 'none'."""
    skin, line = (255, 208, 166), (140, 86, 56)

    def rr(x, y, w, h, r=8):
        rect = pygame.Rect(cx + x * scale, cy + y * scale, w * scale, h * scale)
        pygame.draw.rect(surf, skin, rect, border_radius=int(r * scale))
        pygame.draw.rect(surf, line, rect, 3, border_radius=int(r * scale))

    rr(-40, -20, 62, 60, 14)                  # palm
    for i in range(3):
        rr(10, -4 + i * 16, 26, 16, 8)        # folded fingers
    if index:
        rr(8, -28, 78, 18, 9)                 # extended index (the "barrel")
    else:
        rr(10, -24, 26, 16, 8)
    if thumb == "up":
        rr(-30, -70, 20, 56, 10)
    elif thumb == "down":
        rr(-30, -36, 20, 30, 10)
    else:
        rr(-26, -8, 28, 16, 8)


def draw_star(surf, center, r_out, color, points=8, inner=0.45, rot=0.0):
    pts = []
    for i in range(points * 2):
        r = r_out if i % 2 == 0 else r_out * inner
        a = rot + i * math.pi / points
        pts.append((center[0] + math.cos(a) * r, center[1] + math.sin(a) * r))
    pygame.draw.polygon(surf, color, pts)
