"""Webcam + MediaPipe hand tracking on a background thread.

Why a thread: camera reads and neural-network inference take 20-40 ms. Doing that inside the
60 FPS game loop would make the game stutter. The worker thread captures, detects, runs the
gesture engine and publishes an immutable Snapshot; the game just reads the latest one.

macOS note: the camera is OPENED on the main thread (start()) because that is where macOS shows
the camera-permission prompt; frames are then read on the worker thread.
"""
import json
import os
import sys
import threading
import time
import urllib.request
from collections import deque
from dataclasses import dataclass, field, replace

from gestures import GestureEngine
from settings import (ASSET_DIR, CALIBRATION_FILE, CAM_W, CAM_H, DEFAULT_REGION, MP_DETECT_CONF,
                      MP_PRESENCE_CONF, MP_TRACK_CONF, PANEL_FRAME, THUMB_DEFAULT_RANGE)

try:
    import cv2
except ImportError:          # reported to the user in start()
    cv2 = None
try:
    import mediapipe as mp
except ImportError:
    mp = None

MODEL_URL = ("https://storage.googleapis.com/mediapipe-models/hand_landmarker/"
             "hand_landmarker/float16/1/hand_landmarker.task")
MODEL_PATH = os.path.join(ASSET_DIR, "models", "hand_landmarker.task")


# --------------------------------------------------------------------------- calibration file
def load_calibration():
    """Returns (region or None, thumb_range or None). Corrupt / missing files are ignored."""
    region = thumb = None
    try:
        with open(CALIBRATION_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return None, None
    try:
        r = [float(v) for v in data["region"]]
        if len(r) == 4 and r[2] > r[0] and r[3] > r[1]:
            region = tuple(r)
    except (KeyError, TypeError, ValueError):
        pass
    try:
        d, u = (float(v) for v in data["thumb"])
        if u - d >= 0.15:
            thumb = (d, u)
    except (KeyError, TypeError, ValueError):
        pass
    return region, thumb


def save_calibration(region=None, thumb=None):
    """Merges new values into the existing calibration file."""
    old_region, old_thumb = load_calibration()
    region, thumb = region or old_region, thumb or old_thumb
    data = {}
    if region:
        data["region"] = list(region)
    if thumb:
        data["thumb"] = list(thumb)
    try:
        with open(CALIBRATION_FILE, "w", encoding="utf-8") as f:
            json.dump(data, f)
    except OSError as exc:
        print(f"[tracker] could not save calibration: {exc}")


# --------------------------------------------------------------------------- detectors
class TasksDetector:
    """MediaPipe Hand Landmarker (Tasks API) - the modern, recommended API."""

    def __init__(self, model_path):
        from mediapipe.tasks import python as mp_python
        from mediapipe.tasks.python import vision
        options = vision.HandLandmarkerOptions(
            base_options=mp_python.BaseOptions(model_asset_path=model_path),
            running_mode=vision.RunningMode.VIDEO,
            num_hands=1,
            min_hand_detection_confidence=MP_DETECT_CONF,
            min_hand_presence_confidence=MP_PRESENCE_CONF,
            min_tracking_confidence=MP_TRACK_CONF)
        self.lm = vision.HandLandmarker.create_from_options(options)
        self.name = "HandLandmarker (Tasks)"

    def detect(self, rgb, ts_ms):
        image = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb)
        res = self.lm.detect_for_video(image, ts_ms)
        if res.hand_landmarks:
            conf = None
            if getattr(res, "handedness", None) and res.handedness[0]:
                conf = float(res.handedness[0][0].score)
            return [(p.x, p.y, p.z) for p in res.hand_landmarks[0]], conf
        return None, None

    def close(self):
        self.lm.close()


class LegacyDetector:
    """mp.solutions.hands fallback (model is bundled inside the package, no download)."""

    def __init__(self):
        self.hands = mp.solutions.hands.Hands(static_image_mode=False, max_num_hands=1,
                                              model_complexity=1,
                                              min_detection_confidence=MP_DETECT_CONF,
                                              min_tracking_confidence=MP_TRACK_CONF)
        self.name = "Hands (legacy solutions)"

    def detect(self, rgb, ts_ms):
        res = self.hands.process(rgb)
        if res.multi_hand_landmarks:
            conf = None
            if res.multi_handedness:
                conf = float(res.multi_handedness[0].classification[0].score)
            return [(p.x, p.y, p.z) for p in res.multi_hand_landmarks[0].landmark], conf
        return None, None

    def close(self):
        self.hands.close()


def download_model():
    os.makedirs(os.path.dirname(MODEL_PATH), exist_ok=True)
    print("[tracker] downloading hand_landmarker.task (~8 MB) ...")
    tmp = MODEL_PATH + ".part"
    urllib.request.urlretrieve(MODEL_URL, tmp)
    os.replace(tmp, MODEL_PATH)


def build_detector():
    """Tasks API (preferred) -> legacy API (fallback). Raises RuntimeError with help text."""
    problems = []
    if not os.path.isfile(MODEL_PATH):
        try:
            download_model()
        except Exception as exc:                       # no internet, SSL problem, ...
            problems.append(f"model download failed ({exc.__class__.__name__})")
    if os.path.isfile(MODEL_PATH):
        try:
            return TasksDetector(MODEL_PATH)
        except Exception as exc:
            problems.append(f"Tasks API failed: {exc}")
    if hasattr(mp, "solutions"):
        try:
            return LegacyDetector()
        except Exception as exc:
            problems.append(f"legacy API failed: {exc}")
    raise RuntimeError(
        "Could not start MediaPipe hand tracking (" + "; ".join(problems) + "). Download the model "
        f"manually:  curl -L -o {MODEL_PATH} {MODEL_URL}")


# --------------------------------------------------------------------------- snapshot
@dataclass
class Snapshot:
    status: str = "IDLE"            # IDLE | STARTING | CONNECTED | DISCONNECTED | ERROR
    message: str = ""
    seq: int = 0
    frame: bytes = None             # RGB bytes, mirrored, PANEL_FRAME size
    frame_w: int = PANEL_FRAME[0]
    frame_h: int = PANEL_FRAME[1]
    fps: float = 0.0
    connected_at: float = -9.0
    # gesture state (copied from GestureState)
    hand_present: bool = False
    gesture: str = "NO HAND"
    fingers: tuple = (None,) * 5
    gun_active: bool = False
    gun_since: float = -9.0
    aim: tuple = (640, 360)
    raw_tip: tuple = (0.5, 0.5)
    span: float = 0.0
    armed: bool = False
    last_shot_t: float = -9.0
    landmarks: list = field(default_factory=list)
    # debug / diagnostics (copied from GestureState)
    scores: tuple = (0.0,) * 5
    flick_state: str = "UNARMED"
    cooldown_left: float = 0.0
    thresholds: tuple = (0.0, 0.0, 0.0)
    confidence: float = 0.0
    scale: float = 0.0
    hand_speed: float = 0.0
    block_reason: str = ""
    gun_reasons: list = field(default_factory=list)
    log: list = field(default_factory=list)
    span_hist: list = field(default_factory=list)


# --------------------------------------------------------------------------- tracker
class HandTracker:
    def __init__(self, camera_index=0):
        self.camera_index = camera_index
        region, thumb = load_calibration()
        self.engine = GestureEngine(region or DEFAULT_REGION, thumb or THUMB_DEFAULT_RANGE)
        self.has_thumb_calibration = thumb is not None
        self.events = deque(maxlen=64)
        self._snap = Snapshot()
        self._thread = None
        self._stop = threading.Event()
        self.cap = None
        self.detector = None

    # -- public ---------------------------------------------------------------------
    def snapshot(self):
        return self._snap

    def pop_events(self):
        out = []
        while self.events:
            try:
                out.append(self.events.popleft())
            except IndexError:
                break
        return out

    def set_region(self, region):
        self.engine.region = tuple(region)

    def set_thumb_range(self, down, up):
        self.engine.set_thumb_range(down, up)
        self.has_thumb_calibration = True

    def start(self):
        """Open camera + model, start the worker thread. Returns True on success."""
        self.stop()
        self._stop = threading.Event()
        if cv2 is None or mp is None:
            missing = " ".join(n for n, m in (("opencv-python", cv2), ("mediapipe", mp)) if m is None)
            return self._fail(f"Missing package(s): {missing}. Run: pip install -r requirements.txt")
        self._set(status="STARTING", message="Opening camera...")
        cv2.setNumThreads(2)
        err = self._open_camera()
        if err:
            return self._fail(err)
        self._set(status="STARTING", message="Loading hand model...")
        try:
            self.detector = build_detector()
        except Exception as exc:
            self._release_camera()
            return self._fail(str(exc))
        print(f"[tracker] camera {self.camera_index} OK, detector: {self.detector.name}")
        self._set(status="CONNECTED", message="Camera connected", connected_at=time.monotonic())
        self._thread = threading.Thread(target=self._run, name="hand-tracker", daemon=True)
        self._thread.start()
        return True

    def stop(self):
        self._stop.set()
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=1.5)
        self._thread = None
        self._release_camera()
        if self.detector:
            try:
                self.detector.close()
            except Exception:
                pass
            self.detector = None

    # -- internals ------------------------------------------------------------------
    def _set(self, **kw):
        self._snap = replace(self._snap, **kw)

    def _fail(self, msg):
        print(f"[tracker] ERROR: {msg}")
        self._set(status="ERROR", message=msg)
        return False

    def _release_camera(self):
        if self.cap is not None:
            try:
                self.cap.release()
            except Exception:
                pass
            self.cap = None

    def _open_camera(self):
        """Returns None on success or a human-readable error string."""
        backend = cv2.CAP_AVFOUNDATION if sys.platform == "darwin" else cv2.CAP_ANY
        cap = cv2.VideoCapture(self.camera_index, backend)
        if not cap.isOpened():
            cap.release()
            hint = ""
            if sys.platform == "darwin":
                hint = (" On macOS open System Settings > Privacy & Security > Camera, enable your "
                        "Terminal (or editor), then restart the game.")
            return (f"Could not open camera {self.camera_index}. Close other apps using the camera "
                    f"(Zoom, FaceTime...). If you have several cameras (e.g. an iPhone), try "
                    f"'python main.py --camera 1'.{hint}")
        cap.set(cv2.CAP_PROP_FRAME_WIDTH, CAM_W)
        cap.set(cv2.CAP_PROP_FRAME_HEIGHT, CAM_H)
        cap.set(cv2.CAP_PROP_FPS, 30)
        cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
        for _ in range(60):                  # cameras need a moment to deliver the first frame
            ok, frame = cap.read()
            if ok and frame is not None:
                self.cap = cap
                return None
            time.sleep(0.05)
        cap.release()
        return ("The camera opened but delivers no frames. Check camera permission for your "
                "Terminal / editor and make sure no other app is using it.")

    def _run(self):
        fails = 0
        last_ts = 0
        last_t = time.monotonic()
        fps = 0.0
        next_retry = 0.0
        seq = 0
        while not self._stop.is_set():
            if self.cap is None:                              # disconnected: try to come back
                now = time.monotonic()
                if now >= next_retry:
                    next_retry = now + 2.0
                    if self._open_camera() is None:
                        fails = 0
                        self._set(status="CONNECTED", message="Camera reconnected",
                                  connected_at=time.monotonic())
                time.sleep(0.05)
                continue
            try:
                ok, frame = self.cap.read()
            except Exception:
                ok, frame = False, None
            if not ok or frame is None:
                fails += 1
                if fails > 30:
                    next_retry = time.monotonic() + 2.0       # wait before trying to reconnect
                    self._release_camera()
                    self.engine.process(None, time.monotonic() + 10)   # drop hand state
                    self._set(status="DISCONNECTED", message="Camera disconnected - reconnecting...",
                              hand_present=False, gun_active=False, gesture="NO HAND")
                time.sleep(0.01)
                continue
            fails = 0
            try:
                t = time.monotonic()
                frame = cv2.flip(frame, 1)                    # mirror: move right -> go right
                rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
                ts = max(int(t * 1000), last_ts + 1)
                last_ts = ts
                pts, conf = self.detector.detect(rgb, ts)
                gs, events = self.engine.process(pts, t, rgb.shape[1], rgb.shape[0], conf)
                small = cv2.resize(rgb, PANEL_FRAME, interpolation=cv2.INTER_AREA)
            except Exception as exc:
                self._set(status="ERROR", message=f"Hand tracking crashed: {exc}")
                self._release_camera()
                return
            dt = t - last_t
            last_t = t
            if dt > 0:
                fps = fps * 0.9 + (1.0 / dt) * 0.1 if fps else 1.0 / dt
            seq += 1
            for ev in events:
                self.events.append((t, ev[0], ev[1]))
            self._snap = replace(
                self._snap, seq=seq, frame=small.tobytes(), fps=fps, status="CONNECTED",
                hand_present=gs.hand_present, gesture=gs.gesture, fingers=gs.fingers,
                gun_active=gs.gun_active, gun_since=gs.gun_since, aim=gs.aim, raw_tip=gs.raw_tip,
                span=gs.span, armed=gs.armed, last_shot_t=gs.last_shot_t,
                landmarks=list(gs.landmarks), scores=gs.scores, flick_state=gs.flick_state,
                cooldown_left=gs.cooldown_left, thresholds=gs.thresholds,
                confidence=gs.confidence, scale=gs.scale, hand_speed=gs.hand_speed,
                block_reason=gs.block_reason, gun_reasons=list(gs.gun_reasons),
                log=list(gs.log), span_hist=list(gs.span_hist))
