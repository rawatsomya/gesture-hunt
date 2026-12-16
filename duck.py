"""Duck entity + procedurally drawn duck sprites (no image files needed)."""
import math

import pygame

from settings import (DUCK_KINDS, HEIGHT, HIT_TOLERANCE, SWIFT_RAMP_SCORE, SWIFT_UNLOCK_SCORE,
                      WIDTH)

WING_FRAMES = [1.0, 0.4, -0.5, -1.0, -0.5, 0.4]   # one flap cycle
_cache = {}


def lighten(c, a):
    return tuple(min(255, int(v + (255 - v) * a)) for v in c)


def darken(c, a):
    return tuple(int(v * (1 - a)) for v in c)


def _render(kind, wing, dead):
    """Draw one duck facing right on a 240x180 canvas (downscaled later = smooth edges)."""
    spec = DUCK_KINDS[kind]
    body, head = spec["body"], spec["head"]
    outline = darken(body, 0.55)
    s = pygame.Surface((240, 180), pygame.SRCALPHA)

    pygame.draw.polygon(s, darken(body, 0.2), [(50, 92), (6, 66), (16, 104), (50, 118)])
    pygame.draw.ellipse(s, body, (36, 74, 138, 84))
    pygame.draw.ellipse(s, lighten(body, 0.35), (60, 112, 100, 40))
    pygame.draw.ellipse(s, outline, (36, 74, 138, 84), 4)
    pygame.draw.circle(s, head, (168, 66), 32)
    pygame.draw.circle(s, outline, (168, 66), 32, 4)
    pygame.draw.ellipse(s, (250, 250, 250), (142, 92, 40, 14))
    beak = [(194, 60), (234, 72), (194, 84)]
    pygame.draw.polygon(s, (255, 168, 32), beak)
    pygame.draw.polygon(s, (170, 100, 10), beak, 3)

    if dead:
        for a, b in (((172, 50), (188, 66)), ((188, 50), (172, 66))):
            pygame.draw.line(s, (20, 20, 20), a, b, 5)
    else:
        pygame.draw.circle(s, (255, 255, 255), (180, 58), 9)
        pygame.draw.circle(s, (15, 15, 25), (183, 58), 5)

    # wing: a polygon rotated around a pivot on the body
    pivot = (104, 104)
    ang = math.radians(-10 + wing * 55)
    d = (-math.cos(ang), -math.sin(ang))
    n = (d[1], -d[0])
    L = 88
    mid = (pivot[0] + d[0] * L * 0.55, pivot[1] + d[1] * L * 0.55)
    pts = [(pivot[0] + n[0] * 20, pivot[1] + n[1] * 20),
           (mid[0] + n[0] * 24, mid[1] + n[1] * 24),
           (pivot[0] + d[0] * L, pivot[1] + d[1] * L),
           (mid[0] - n[0] * 14, mid[1] - n[1] * 14),
           (pivot[0] - n[0] * 16, pivot[1] - n[1] * 16)]
    wing_col = darken(body, 0.12)
    pygame.draw.polygon(s, wing_col, pts)
    pygame.draw.polygon(s, outline, pts, 4)
    return s


def get_sprite(kind, frame, dead, flip):
    key = (kind, frame, dead, flip)
    if key not in _cache:
        wing = 0.9 if dead else WING_FRAMES[frame]
        big = _render(kind, wing, dead)
        sc = DUCK_KINDS[kind]["scale"]
        img = pygame.transform.smoothscale(big, (int(120 * sc), int(90 * sc)))
        if flip:
            img = pygame.transform.flip(img, True, False)
        _cache[key] = img.convert_alpha()
    return _cache[key]


def swift_unlocked(score):
    """Swift ducks are unlocked by the player's actual score only."""
    return score >= SWIFT_UNLOCK_SCORE


def swift_ramp(score):
    """0.5 right at the unlock, rising to 1.0 over SWIFT_RAMP_SCORE points (0 while locked)."""
    if not swift_unlocked(score):
        return 0.0
    return 0.5 + 0.5 * min(1.0, (score - SWIFT_UNLOCK_SCORE) / SWIFT_RAMP_SCORE)


def pick_kind(level, rng, score=0):
    """Choose a duck kind. Below SWIFT_UNLOCK_SCORE only Heavy and Mallard can appear."""
    kinds = ["mallard", "heavy"]
    weights = [60, 16]
    if swift_unlocked(score):
        kinds.append("swift")
        weights.append((18 + 6 * level) * swift_ramp(score))
    return rng.choices(kinds, weights)[0]


class Duck:
    def __init__(self, kind, level, rng, speed_scale=1.0):
        spec = DUCK_KINDS[kind]
        self.kind = kind
        self.spec = spec
        self.w = 120 * spec["scale"]
        self.h = 90 * spec["scale"]
        self.dir = rng.choice((-1, 1))
        self.x = -self.w if self.dir == 1 else WIDTH + self.w
        self.base_y = rng.uniform(110, HEIGHT - 300)
        speed = rng.uniform(150, 210) * spec["speed"] * (1 + 0.07 * (level - 1)) * speed_scale
        self.vx = self.dir * speed
        self.vy = rng.uniform(-45, 45)
        self.amp = rng.uniform(8, 40)
        self.freq = rng.uniform(1.4, 3.2)
        self.phase = rng.uniform(0, math.tau)
        self.y = self.base_y
        self.age = 0.0
        self.state = "fly"       # fly -> hit -> fall -> removed
        self.timer = 0.0
        self.escaped = False
        self.removed = False
        self.fall_vy = 0.0
        self.angle = 0.0
        self.spin = rng.choice((-1, 1)) * rng.uniform(200, 420)

    @property
    def points(self):
        return self.spec["points"]

    def update(self, dt):
        self.age += dt
        if self.state == "fly":
            self.x += self.vx * dt
            self.base_y += self.vy * dt
            if self.base_y < 100:
                self.base_y, self.vy = 100, abs(self.vy)
            elif self.base_y > HEIGHT - 280:
                self.base_y, self.vy = HEIGHT - 280, -abs(self.vy)
            self.y = self.base_y + math.sin(self.age * self.freq + self.phase) * self.amp
            if (self.dir == 1 and self.x > WIDTH + self.w) or (self.dir == -1 and self.x < -self.w):
                self.escaped = True
                self.removed = True
        elif self.state == "hit":
            self.timer -= dt
            if self.timer <= 0:
                self.state = "fall"
        else:  # fall
            self.fall_vy += 1500 * dt
            self.y += self.fall_vy * dt
            self.x += self.vx * 0.25 * dt
            self.angle += self.spin * dt
            if self.y > HEIGHT + self.h:
                self.removed = True

    def contains(self, pos, tol=HIT_TOLERANCE):
        rx = self.w * 0.48 + tol
        ry = self.h * 0.45 + tol
        dx = (pos[0] - self.x) / rx
        dy = (pos[1] - self.y) / ry
        return dx * dx + dy * dy <= 1.0

    def hit(self):
        self.state = "hit"
        self.timer = 0.18

    def draw(self, surf):
        flip = self.dir == -1
        if self.state == "fly":
            img = get_sprite(self.kind, int(self.age * 14) % len(WING_FRAMES), False, flip)
        else:
            img = get_sprite(self.kind, 0, True, flip)
            if self.state == "hit":
                img = img.copy()
                img.fill((90, 90, 90), special_flags=pygame.BLEND_RGB_ADD)
            else:
                img = pygame.transform.rotate(img, self.angle)
        surf.blit(img, img.get_rect(center=(int(self.x), int(self.y))))
