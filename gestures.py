"""Hand-gesture logic: finger states, finger-gun mode, thumb-flick shooting, aim smoothing.

Pure Python + NumPy (no camera, no MediaPipe, no pygame) so every rule can be unit-tested.

Pipeline per camera frame
    21 landmarks + confidence
      -> hand scale (robust to tilt and distance)
      -> per-finger extension score (joint angles + reach) -> EMA -> hysteresis state
      -> finger-gun mode (time-based debounce)
      -> thumb span -> median filter -> ThumbShooter state machine -> at most ONE "fire" event
      -> index fingertip -> calibrated region -> One-Euro filter -> crosshair position
"""
import math
from collections import deque
from dataclasses import dataclass, field

import numpy as np

import settings as S
from settings import HEIGHT, WIDTH

EXT, PART, FOLD = "extended", "partial", "folded"
FINGER_NAMES = ("thumb", "index", "middle", "ring", "pinky")
INDEX_TIP, INDEX_MCP = 8, 5


# ======================================================================= geometry / metrics
def _angle(a, b, c):
    """Angle at joint b (degrees) between segments b->a and b->c, in 3D."""
    v1, v2 = a - b, c - b
    n = np.linalg.norm(v1) * np.linalg.norm(v2)
    if n < 1e-9:
        return 180.0
    return math.degrees(math.acos(float(np.clip(np.dot(v1, v2) / n, -1.0, 1.0))))


def _unit(x, lo, hi):
    return float(np.clip((x - lo) / (hi - lo), 0.0, 1.0))


def hand_scale(pts):
    """Hand size that does not collapse when the hand tilts: foreshortening only ever SHRINKS a
    length, so taking the max of two differently-oriented measurements is robust."""
    length = np.linalg.norm(pts[9] - pts[0])                       # wrist -> middle knuckle
    width = np.linalg.norm(pts[5] - pts[17]) * S.PALM_WIDTH_FACTOR  # index knuckle -> pinky knuckle
    return float(max(length, width)) + 1e-9


def compute_metrics(pts):
    """Stateless geometry. Returns (scores[5], thumb_span, scale).

    scores: 0..1 extension score for thumb, index, middle, ring, pinky."""
    scale = hand_scale(pts)
    wrist = pts[0]
    scores = []

    a_ip = _angle(pts[2], pts[3], pts[4])
    span = float(np.linalg.norm(pts[4] - pts[INDEX_MCP])) / scale
    scores.append(0.55 * _unit(span, *S.THUMB_SPAN_RANGE) + 0.45 * _unit(a_ip, *S.THUMB_ANGLE_RANGE))

    for first in (5, 9, 13, 17):
        mcp, pip, dip, tip = pts[first], pts[first + 1], pts[first + 2], pts[first + 3]
        pip_s = _unit(_angle(mcp, pip, dip), *S.PIP_ANGLE_RANGE)
        dip_s = _unit(_angle(pip, dip, tip), *S.DIP_ANGLE_RANGE)
        reach = float(np.linalg.norm(tip - wrist)) / (float(np.linalg.norm(mcp - wrist)) + 1e-9)
        scores.append(0.45 * pip_s + 0.20 * dip_s + 0.35 * _unit(reach, *S.REACH_RANGE))
    return scores, span, scale


class FingerStates:
    """Smooths each finger's score over time and applies hysteresis so states do not flicker."""

    def __init__(self):
        self.scores = [None] * 5
        self.states = [None] * 5

    def reset(self):
        self.__init__()

    def update(self, raw):
        a = S.FINGER_SCORE_SMOOTH
        for i, r in enumerate(raw):
            sc = r if self.scores[i] is None else a * r + (1 - a) * self.scores[i]
            self.scores[i] = sc
            st = self.states[i]
            if st is None:                                   # first frame: plain classification
                st = EXT if sc >= S.FINGER_EXT_ON else FOLD if sc <= S.FINGER_FOLD_ON else PART
            elif st == EXT:
                if sc <= S.FINGER_FOLD_ON:
                    st = FOLD
                elif sc < S.FINGER_EXT_OFF:
                    st = PART
            elif st == FOLD:
                if sc >= S.FINGER_EXT_ON:
                    st = EXT
                elif sc > S.FINGER_FOLD_OFF:
                    st = PART
            else:  # PART
                if sc >= S.FINGER_EXT_ON:
                    st = EXT
                elif sc <= S.FINGER_FOLD_ON:
                    st = FOLD
            self.states[i] = st
        return tuple(self.states)


def analyze_fingers(pts):
    """Stateless helper (single frame, no smoothing). Returns (states, thumb_span)."""
    raw, span, _ = compute_metrics(pts)
    fs = FingerStates()
    return fs.update(raw), span


def classify(states):
    th, idx, mid, rng, pky = states
    others_not_ext = all(s != EXT for s in (mid, rng, pky))
    if all(s == EXT for s in states):
        return "OPEN PALM"
    if all(s == FOLD for s in (idx, mid, rng, pky)):
        return "THUMBS UP" if th == EXT else "FIST"
    if idx == EXT and mid == EXT and rng != EXT and pky != EXT:
        return "PEACE"
    if idx == EXT and others_not_ext:
        return "FINGER GUN" if th == EXT else "POINTING"
    return "HAND"


def gun_failures(states, scores, stay=False):
    """Why the finger-gun pose is NOT currently satisfied (empty list = pose OK)."""
    th, idx, mid, rng, pky = states
    why = []
    if stay:
        if idx == FOLD or scores[1] < S.FINGER_EXT_OFF - 0.1:
            why.append(f"index not extended ({scores[1]:.2f})")
    elif idx != EXT:
        why.append(f"index not extended ({scores[1]:.2f})")
    for name, st in zip(("middle", "ring", "pinky"), (mid, rng, pky)):
        if st == EXT:
            why.append(f"{name} extended")
    mean_others = sum(scores[2:]) / 3
    limit = S.GUN_OTHERS_MAX_STAY if stay else S.GUN_OTHERS_MAX_ENTER
    if mean_others > limit and not any("extended" in w for w in why):
        why.append(f"middle/ring/pinky not folded enough ({mean_others:.2f} > {limit:.2f})")
    if not stay and th != EXT:
        why.append(f"thumb not raised ({scores[0]:.2f})")
    return why


# ======================================================================= smoothing filters
class OneEuro:
    """One-Euro filter: heavy smoothing when still (no jitter), light when moving (no lag)."""

    def __init__(self, min_cutoff=1.5, beta=0.012, d_cutoff=1.0):
        self.min_cutoff, self.beta, self.d_cutoff = min_cutoff, beta, d_cutoff
        self.reset()

    def reset(self):
        self.x = self.dx = self.t = None

    @staticmethod
    def _alpha(cutoff, dt):
        tau = 1.0 / (2 * math.pi * cutoff)
        return 1.0 / (1.0 + tau / dt)

    def __call__(self, x, t):
        if self.x is None:
            self.x, self.dx, self.t = x, 0.0, t
            return x
        dt = max(t - self.t, 1e-3)
        dx = (x - self.x) / dt
        self.dx += self._alpha(self.d_cutoff, dt) * (dx - self.dx)
        cutoff = self.min_cutoff + self.beta * abs(self.dx)
        self.x += self._alpha(cutoff, dt) * (x - self.x)
        self.t = t
        return self.x


class MedianFilter:
    """Median of the last N samples: removes single-frame landmark spikes, keeps real edges."""

    def __init__(self, n=3):
        self.buf = deque(maxlen=n)

    def reset(self):
        self.buf.clear()

    def __call__(self, x):
        self.buf.append(x)
        return float(np.median(self.buf))


# ======================================================================= shooting
class ThumbShooter:
    """Thumb-flick state machine. One flick -> exactly one shot.

        UNARMED --(thumb above ARM level for ARM_HOLD)--> ARMED
        ARMED   --(quick drop below FIRE level)---------> COOLDOWN  + fire event
        COOLDOWN--(FIRE_COOLDOWN elapsed)---------------> UNARMED   (thumb must come back up)

    A slow drift of the thumb, jitter, or a blocked frame (low confidence, fast hand, glitch,
    gun not held long enough) never fires; it just returns to UNARMED."""

    UNARMED, ARMED, COOLDOWN = "UNARMED", "ARMED", "COOLDOWN"

    def __init__(self, thumb_range=S.THUMB_DEFAULT_RANGE):
        self.set_range(*thumb_range)
        self.state = self.UNARMED
        self.hist = deque()
        self.above_since = None
        self.cooldown_until = -9.0

    def set_range(self, down, up):
        self.down, self.up = float(down), float(up)
        rng = self.up - self.down
        self.arm_thr = self.down + S.THUMB_REARM_FRAC * rng
        self.fire_thr = self.down + S.THUMB_FIRE_FRAC * rng
        self.min_drop = S.THUMB_MIN_DROP_FRAC * rng

    def reset(self):
        if self.state != self.COOLDOWN:
            self.state = self.UNARMED
        self.hist.clear()
        self.above_since = None

    @property
    def cooldown_left(self):
        return max(0.0, self.cooldown_until - self._last_t) if hasattr(self, "_last_t") else 0.0

    def update(self, t, span, block=None):
        """Returns (fired, note). `block` is a reason string when shooting is not allowed."""
        self._last_t = t
        self.hist.append((t, span))
        while self.hist and t - self.hist[0][0] > S.FLICK_WINDOW:
            self.hist.popleft()
        peak_t, peak = max(self.hist, key=lambda h: h[1])
        flick_like = span <= self.fire_thr and peak - span >= self.min_drop

        if self.state == self.COOLDOWN:
            if t >= self.cooldown_until:
                self.state = self.UNARMED
                self.above_since = None
            return False, None

        if block:
            note = None
            if self.state == self.ARMED and flick_like:
                note = f"flick rejected: {block}"
            self.state = self.UNARMED
            self.above_since = None
            return False, note

        if self.state == self.UNARMED:
            if span >= self.arm_thr:
                self.above_since = t if self.above_since is None else self.above_since
                if t - self.above_since >= S.ARM_HOLD:
                    self.state = self.ARMED
                    return False, "armed"
            else:
                self.above_since = None
            return False, None

        # ARMED
        if flick_like:
            self.state = self.COOLDOWN
            self.cooldown_until = t + S.FIRE_COOLDOWN
            self.hist.clear()
            return True, f"FIRE span {peak:.2f}->{span:.2f} in {t - peak_t:.2f}s"
        if span < self.fire_thr:               # fell below the fire level too slowly: not a flick
            self.state = self.UNARMED
            self.above_since = None
            return False, "slow thumb drop ignored"
        return False, None


# ======================================================================= engine
@dataclass
class GestureState:
    hand_present: bool = False
    gesture: str = "NO HAND"
    fingers: tuple = (None,) * 5
    scores: tuple = (0.0,) * 5
    gun_active: bool = False
    gun_since: float = -9.0
    aim: tuple = (WIDTH // 2, HEIGHT // 2)
    raw_tip: tuple = (0.5, 0.5)
    span: float = 0.0
    armed: bool = False
    flick_state: str = "UNARMED"
    cooldown_left: float = 0.0
    thresholds: tuple = (0.0, 0.0, 0.0)      # (down, fire, arm) of the thumb meter
    last_shot_t: float = -9.0
    confidence: float = 0.0
    scale: float = 0.0
    hand_speed: float = 0.0
    block_reason: str = ""
    gun_reasons: list = field(default_factory=list)
    log: list = field(default_factory=list)
    span_hist: list = field(default_factory=list)
    landmarks: list = field(default_factory=list)


class GestureEngine:
    def __init__(self, region=S.DEFAULT_REGION, thumb_range=S.THUMB_DEFAULT_RANGE):
        self.region = tuple(region)
        self.fx, self.fy = OneEuro(), OneEuro()
        self.shooter = ThumbShooter(thumb_range)
        self.fingers = FingerStates()
        self.span_filter = MedianFilter(3)
        self.state = GestureState()
        self.aim_hist = deque()
        self.span_hist = deque()
        self.log = deque(maxlen=9)
        self.enter_start = None
        self.enter_frames = 0
        self.exit_start = None
        self.last_seen = -9.0
        self.last_aim_t = -9.0
        self.palm_start = None
        self.palm_fired = False
        self.prev = None                 # (t, wrist xy in scale units, scale)
        self.hand_speed = 0.0
        self.glitch_until = -9.0
        self._last_gun_log = ""

    # -- configuration -----------------------------------------------------------
    def set_thumb_range(self, down, up):
        self.shooter.set_range(down, up)

    def _log(self, t, text):
        self.log.append(f"{t % 1000:7.2f}  {text}")

    # -- helpers ----------------------------------------------------------------------
    def _drop_hand(self, t, why):
        s = self.state
        if s.gun_active:
            self._log(t, f"GUN OFF ({why})")
        self.state = GestureState(aim=s.aim, raw_tip=s.raw_tip, last_shot_t=s.last_shot_t,
                                  thresholds=s.thresholds, log=list(self.log))
        self.enter_start, self.enter_frames, self.exit_start = None, 0, None
        self.shooter.reset()
        self.fingers.reset()
        self.span_filter.reset()
        self.palm_start, self.palm_fired = None, False
        self.prev = None
        self.span_hist.clear()

    def map_to_screen(self, nx, ny):
        x0, y0, x1, y1 = self.region
        sx = (nx - x0) / max(1e-6, x1 - x0) * WIDTH
        sy = (ny - y0) / max(1e-6, y1 - y0) * HEIGHT
        return min(max(sx, 0), WIDTH - 1), min(max(sy, 0), HEIGHT - 1)

    # -- main entry ---------------------------------------------------------------------
    def process(self, lm, t, w=1.0, h=1.0, conf=None):
        """lm: 21 (x,y,z) normalised landmarks (already mirrored) or None.
        w,h: image size so x/y/z become isotropic. conf: MediaPipe hand score or None.
        Returns (GestureState, events) where events are ("fire", (x, y)) / ("pause", None)."""
        events = []
        low_conf = conf is not None and conf < S.MIN_HAND_CONFIDENCE
        if lm is None or low_conf:
            if self.state.hand_present and t - self.last_seen > S.HAND_LOST_GRACE:
                self._drop_hand(t, "tracking lost" if lm is None else f"low confidence {conf:.2f}")
            elif self.state.hand_present:
                self.shooter.reset()                       # never fire across a tracking blink
                self.state.block_reason = "tracking blink" if lm is None else "low confidence"
            self.state.confidence = conf or 0.0
            self.state.log = list(self.log)
            return self.state, events

        self.last_seen = t
        arr = np.asarray(lm, dtype=np.float64)
        pts = arr * np.array([w, h, w])
        raw_scores, span_raw, scale = compute_metrics(pts)
        states = self.fingers.update(raw_scores)
        scores = tuple(self.fingers.scores)
        span = self.span_filter(span_raw)
        s = self.state

        # -- tracking-glitch / hand-speed guard (wrist motion in hand scales per second)
        wrist = pts[0][:2] / scale
        block = None
        if self.prev is not None:
            pt, pw, ps = self.prev
            dt = max(t - pt, 1e-3)
            speed = float(np.linalg.norm(wrist - pw)) / dt
            self.hand_speed = 0.6 * self.hand_speed + 0.4 * speed
            if speed > S.GLITCH_SPEED or abs(scale - ps) / ps > S.GLITCH_SCALE_JUMP:
                self.glitch_until = t + S.GLITCH_BLOCK_TIME
                self._log(t, f"tracking glitch (speed {speed:.1f}/s) - shooting blocked")
        self.prev = (t, wrist, scale)

        # -- finger-gun mode (time-based debounce)
        if not s.gun_active:
            why = gun_failures(states, scores, stay=False)
            if not why:
                if self.enter_start is None:
                    self.enter_start, self.enter_frames = t, 0
                self.enter_frames += 1
                if t - self.enter_start >= S.GUN_ENTER_TIME and self.enter_frames >= 3:
                    s.gun_active, s.gun_since = True, t
                    self.exit_start = None
                    self.shooter.reset()
                    self._log(t, "GUN ON")
                    why = []
            else:
                self.enter_start, self.enter_frames = None, 0
            s.gun_reasons = why
        else:
            why = gun_failures(states, scores, stay=True)
            if why:
                self.exit_start = t if self.exit_start is None else self.exit_start
                if t - self.exit_start >= S.GUN_EXIT_TIME:
                    s.gun_active = False
                    self.enter_start, self.enter_frames = None, 0
                    self.shooter.reset()
                    self._log(t, f"GUN OFF ({why[0]})")
            else:
                self.exit_start = None
            s.gun_reasons = why

        # -- aim: index fingertip -> calibrated region -> screen -> One-Euro smoothing
        tip = (float(arr[INDEX_TIP][0]), float(arr[INDEX_TIP][1]))
        sx, sy = self.map_to_screen(*tip)
        if t - self.last_aim_t > 0.5:
            self.fx.reset()
            self.fy.reset()
            self.aim_hist.clear()
        self.last_aim_t = t
        ax, ay = self.fx(sx, t), self.fy(sy, t)
        self.aim_hist.append((t, ax, ay))
        while self.aim_hist and t - self.aim_hist[0][0] > 0.6:
            self.aim_hist.popleft()

        # -- shooting (every gate must pass; otherwise the state machine is held UNARMED)
        if not s.gun_active:
            block = "gun not active"
        elif t - s.gun_since < S.GUN_ARM_DELAY:
            block = "gun just raised"
        elif t < self.glitch_until:
            block = "tracking glitch"
        elif self.hand_speed > S.HAND_SPEED_LIMIT:
            block = f"hand moving fast ({self.hand_speed:.1f}/s)"
        elif conf is not None and conf < S.MIN_HAND_CONFIDENCE + 0.1:
            block = f"confidence marginal ({conf:.2f})"
        fired, note = self.shooter.update(t, span, block)
        if note and note != "armed":
            self._log(t, note)
        elif note == "armed":
            self._log(t, "ARMED (thumb up)")
        if fired:
            target = t - S.FIRE_LOOKBACK
            pos = (self.aim_hist[0][1], self.aim_hist[0][2])
            for ht, hx, hy in reversed(self.aim_hist):
                if ht <= target:
                    pos = (hx, hy)
                    break
            s.last_shot_t = t
            events.append(("fire", (int(pos[0]), int(pos[1]))))

        # -- gesture name
        name = "FINGER GUN" if s.gun_active else classify(states)
        if name == "FINGER GUN" and not s.gun_active:
            name = "POINTING"

        # -- open palm held = pause
        if name == "OPEN PALM":
            if self.palm_start is None:
                self.palm_start = t
            elif not self.palm_fired and t - self.palm_start >= S.PALM_HOLD:
                self.palm_fired = True
                events.append(("pause", None))
        else:
            self.palm_start, self.palm_fired = None, False

        self.span_hist.append((t, span))
        while self.span_hist and t - self.span_hist[0][0] > 3.0:
            self.span_hist.popleft()

        sh = self.shooter
        s.hand_present = True
        s.gesture = name
        s.fingers = states
        s.scores = scores
        s.aim = (ax, ay)
        s.raw_tip = tip
        s.span = span
        s.armed = sh.state == sh.ARMED
        s.flick_state = sh.state
        s.cooldown_left = sh.cooldown_left
        s.thresholds = (sh.down, sh.fire_thr, sh.arm_thr)
        s.confidence = conf if conf is not None else 1.0
        s.scale = scale
        s.hand_speed = self.hand_speed
        s.block_reason = block or ""
        s.log = list(self.log)
        s.span_hist = list(self.span_hist)
        s.landmarks = [(float(p[0]), float(p[1])) for p in arr]
        return s, events
