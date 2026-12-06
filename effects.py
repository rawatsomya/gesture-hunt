"""Background scenery and particle effects."""
import math
import random

import pygame

from settings import COLORS, HEIGHT, WIDTH
from ui import draw_star, draw_text, vertical_gradient


# --------------------------------------------------------------------------- background
class Cloud:
    def __init__(self, rng):
        self.w = rng.randint(170, 320)
        self.h = int(self.w * 0.45)
        self.speed = rng.uniform(8, 30)
        self.x = rng.uniform(-self.w, WIDTH)
        self.y = rng.uniform(30, 300)
        self.img = pygame.Surface((self.w, self.h), pygame.SRCALPHA)
        for _ in range(7):
            r = rng.randint(int(self.h * 0.22), int(self.h * 0.42))
            cx = rng.randint(r, self.w - r)
            cy = rng.randint(int(self.h * 0.45), self.h - r)
            pygame.draw.circle(self.img, (255, 255, 255, 235), (cx, cy), r)
        pygame.draw.ellipse(self.img, (255, 255, 255, 235),
                            (self.w * 0.05, self.h * 0.5, self.w * 0.9, self.h * 0.45))

    def update(self, dt):
        self.x += self.speed * dt
        if self.x > WIDTH:
            self.x = -self.w

    def draw(self, surf):
        surf.blit(self.img, (int(self.x), int(self.y)))


class Background:
    def __init__(self):
        rng = random.Random(7)
        self.sky = self._build_sky()
        self.hills = self._build_hills(rng)
        self.clouds = [Cloud(rng) for _ in range(7)]

    def _build_sky(self):
        sky = vertical_gradient(WIDTH, HEIGHT, COLORS["sky_top"], COLORS["sky_bottom"])
        glow = pygame.Surface((520, 520), pygame.SRCALPHA)
        for r in range(250, 40, -6):
            pygame.draw.circle(glow, (255, 244, 180, int(70 * (1 - r / 250) + 6)), (260, 260), r)
        sky.blit(glow, (1080 - 260, 120 - 260))
        pygame.draw.circle(sky, (255, 244, 190), (1080, 120), 52)
        pygame.draw.circle(sky, (255, 255, 235), (1080, 120), 42)
        return sky

    def _build_hills(self, rng):
        layer = pygame.Surface((WIDTH, HEIGHT), pygame.SRCALPHA)
        for color, base, amp, freq, phase in (((118, 196, 178), HEIGHT - 235, 30, 0.006, 0.5),
                                              ((76, 176, 116), HEIGHT - 175, 26, 0.009, 2.0),
                                              ((48, 148, 84), HEIGHT - 95, 14, 0.013, 4.0)):
            pts = [(x, base + amp * math.sin(x * freq + phase)) for x in range(0, WIDTH + 20, 20)]
            pts += [(WIDTH, HEIGHT), (0, HEIGHT)]
            pygame.draw.polygon(layer, color, pts)
        for _ in range(260):                      # grass tufts
            x = rng.randint(0, WIDTH)
            y = rng.randint(HEIGHT - 85, HEIGHT)
            h = rng.randint(8, 22)
            col = rng.choice(((34, 120, 68), (66, 168, 92), (28, 104, 60)))
            pygame.draw.line(layer, col, (x, y), (x + rng.randint(-5, 5), y - h), 3)
        for _ in range(9):                        # bushes
            x = rng.randint(0, WIDTH)
            y = HEIGHT - rng.randint(60, 110)
            for k in range(4):
                pygame.draw.circle(layer, (30, 110, 62), (x + k * 18, y + (k % 2) * 6), rng.randint(16, 26))
        return layer

    def update(self, dt):
        for c in self.clouds:
            c.update(dt)

    def draw(self, surf):
        surf.blit(self.sky, (0, 0))
        for c in self.clouds:
            c.draw(surf)
        surf.blit(self.hills, (0, 0))


# --------------------------------------------------------------------------- particles
class Feather:
    def __init__(self, pos, color):
        a = random.uniform(0, math.tau)
        sp = random.uniform(80, 380)
        self.x, self.y = pos
        self.vx = math.cos(a) * sp
        self.vy = math.sin(a) * sp - 120
        self.rot = random.uniform(0, 360)
        self.vr = random.uniform(-360, 360)
        self.life = self.max = random.uniform(0.8, 1.6)
        self.size = random.uniform(9, 17)
        self.color = color

    def update(self, dt):
        self.vy += 320 * dt
        self.vx *= 1 - min(1, 1.6 * dt)
        self.vx += math.sin(self.life * 12) * 90 * dt
        self.x += self.vx * dt
        self.y += self.vy * dt
        self.rot += self.vr * dt
        self.life -= dt

    def draw(self, surf):
        s = int(self.size)
        img = pygame.Surface((s * 2, s), pygame.SRCALPHA)
        pygame.draw.ellipse(img, self.color, img.get_rect())
        pygame.draw.line(img, (255, 255, 255), (2, s // 2), (s * 2 - 2, s // 2), 1)
        img = pygame.transform.rotate(img, self.rot)
        img.set_alpha(int(255 * min(1, self.life / (self.max * 0.5))))
        surf.blit(img, img.get_rect(center=(int(self.x), int(self.y))))


class Ring:
    def __init__(self, pos, color, r0=8, r1=50, life=0.35):
        self.pos, self.color, self.r0, self.r1 = pos, color, r0, r1
        self.life = self.max = life

    def update(self, dt):
        self.life -= dt

    def draw(self, surf):
        k = 1 - self.life / self.max
        r = int(self.r0 + (self.r1 - self.r0) * k)
        layer = pygame.Surface((r * 2 + 8, r * 2 + 8), pygame.SRCALPHA)
        pygame.draw.circle(layer, (*self.color, int(220 * (1 - k))), (r + 4, r + 4), r, 4)
        surf.blit(layer, (self.pos[0] - r - 4, self.pos[1] - r - 4))


class Flash:
    """Muzzle flash: a quick starburst at the crosshair."""

    def __init__(self, pos):
        self.pos = pos
        self.life = self.max = 0.11
        self.rot = random.uniform(0, 1)

    def update(self, dt):
        self.life -= dt

    def draw(self, surf):
        k = max(0, self.life / self.max)
        r = 16 + 34 * (1 - k)
        draw_star(surf, self.pos, r, (255, 214, 90), 8, 0.4, self.rot)
        draw_star(surf, self.pos, r * 0.55, (255, 255, 235), 8, 0.4, self.rot)


class Tracer:
    """Bullet streak from the bottom of the screen to the shot position."""

    def __init__(self, start, end):
        self.start, self.end = start, end
        self.life = self.max = 0.14

    def update(self, dt):
        self.life -= dt

    def draw(self, surf):
        k = self.life / self.max
        head = (self.start[0] + (self.end[0] - self.start[0]) * (1 - k * 0.35),
                self.start[1] + (self.end[1] - self.start[1]) * (1 - k * 0.35))
        tail = (self.start[0] + (self.end[0] - self.start[0]) * (1 - k),
                self.start[1] + (self.end[1] - self.start[1]) * (1 - k))
        pygame.draw.line(surf, (255, 240, 170), tail, head, 5)
        pygame.draw.line(surf, (255, 255, 255), tail, head, 2)


class Popup:
    def __init__(self, text, pos, color, size=34):
        self.text, self.color, self.size = text, color, size
        self.x, self.y = pos
        self.life = self.max = 0.9

    def update(self, dt):
        self.y -= 70 * dt
        self.life -= dt

    def draw(self, surf):
        k = self.life / self.max
        pop = 1 + 0.35 * max(0, (k - 0.8) / 0.2)
        draw_text(surf, self.text, int(self.size * pop), (self.x, self.y), self.color,
                  outline=3, alpha=int(255 * min(1, k * 2.5)))


class Effects:
    def __init__(self):
        self.items = []

    def clear(self):
        self.items = []

    def update(self, dt):
        for i in self.items:
            i.update(dt)
        self.items = [i for i in self.items if i.life > 0]

    def draw(self, surf):
        for i in self.items:
            i.draw(surf)

    def feathers(self, pos, colors, n=22):
        for _ in range(n):
            self.items.append(Feather(pos, random.choice(colors)))

    def ring(self, pos, color=(255, 255, 255), r1=50):
        self.items.append(Ring(pos, color, 8, r1))

    def tracer(self, start, end):
        self.items.append(Tracer(start, end))

    def flash(self, pos):
        self.items.append(Flash(pos))

    def popup(self, text, pos, color=(255, 255, 255), size=34):
        self.items.append(Popup(text, pos, color, size))
