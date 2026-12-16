"""Global constants for GESTURE HUNT. Tweak values here to change game feel."""
import os

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
ASSET_DIR = os.path.join(BASE_DIR, "assets")
IMAGE_DIR = os.path.join(ASSET_DIR, "images")
SOUND_DIR = os.path.join(ASSET_DIR, "sounds")
HIGHSCORE_FILE = os.path.join(BASE_DIR, "highscore.json")

# --- Window -----------------------------------------------------------------
WIDTH, HEIGHT = 1280, 720
FPS = 60
TITLE = "GESTURE HUNT"

# --- Rules ------------------------------------------------------------------
GAME_TIME = 75.0          # seconds per round (8 shots need ~5 s; the rest is time to aim)
MAX_LIVES = 3             # a duck escaping costs one life
MAGAZINE = 8              # bullets at the start of a round; refilled by the automatic reload
RELOAD_TIME = 1.1         # seconds of automatic reload when the magazine is empty
LEVEL_DURATION = 12.0     # difficulty goes up every N seconds
BASE_SPAWN_INTERVAL = 1.5
MIN_SPAWN_INTERVAL = 0.5
MAX_DUCKS = 7
COMBO_STEP = 3            # every N consecutive hits raises the multiplier
MAX_MULTIPLIER = 5
# Progressive duck difficulty (driven by the player's SCORE, not by time or level)
SWIFT_UNLOCK_SCORE = 2000   # Swift ducks never spawn below this score
SWIFT_RAMP_SCORE = 1500     # points after the unlock over which Swift frequency/speed ramp to full
PHASE1_SPEED_SCALE = 0.85   # Heavy/Mallard speed multiplier before the unlock (slow and comfortable)
PHASE1_MAX_LEVEL = 2        # difficulty level is capped here before the unlock
PHASE2_SCORE_PER_LEVEL = 600  # after the unlock, +1 difficulty level per this many extra points
HIT_TOLERANCE = 14        # extra pixels of forgiveness around a duck
DWELL_TIME = 1.2          # seconds to hover on a button in hand mode

# --- Colours ----------------------------------------------------------------
COLORS = {
    "sky_top": (36, 124, 235),
    "sky_bottom": (156, 222, 255),
    "navy": (18, 30, 72),
    "white": (255, 255, 255),
    "accent": (255, 176, 38),
    "accent2": (255, 92, 120),
    "green": (70, 200, 120),
    "red": (235, 64, 72),
    "gold": (255, 214, 64),
    "crosshair": (255, 70, 90),
    "text_dim": (190, 205, 235),
    "panel": (14, 26, 66, 185),
}

# --- Duck types -------------------------------------------------------------
DUCK_KINDS = {
    "mallard": dict(body=(158, 108, 66), head=(34, 150, 84), scale=1.0, speed=1.0, points=100),
    "swift":   dict(body=(246, 196, 56), head=(255, 130, 40), scale=0.72, speed=1.7, points=250),
    "heavy":   dict(body=(112, 134, 168), head=(52, 70, 110), scale=1.5, speed=0.65, points=60),
}

# --- Hand tracking ------------------------------------------------------------------
CAMERA_INDEX = 0
CAM_W, CAM_H = 640, 480
PANEL_FRAME = (320, 240)             # size of the frame copy shown in the game panel
CALIBRATION_FILE = os.path.join(BASE_DIR, "calibration.json")
DEFAULT_REGION = (0.20, 0.12, 0.80, 0.70)   # part of the camera image mapped to the whole screen
CALIB_HOLD = 1.4                     # seconds to hold each calibration corner
CALIB_THUMB_HOLD = 1.2               # seconds to hold the thumb-up / thumb-down calibration poses

# MediaPipe confidence settings (raise them for fewer false detections, lower for more sensitivity)
MP_DETECT_CONF = 0.6
MP_PRESENCE_CONF = 0.5
MP_TRACK_CONF = 0.6
MIN_HAND_CONFIDENCE = 0.60           # frames below this handedness score are treated as "no hand"

# --- Finger-state recognition ---------------------------------------------------------
# Each finger gets a continuous extension score 0..1 (1 = straight, 0 = tightly curled).
# Schmitt-trigger (hysteresis) thresholds stop a finger flickering between states.
FINGER_EXT_ON = 0.72                 # score needed to become EXTENDED
FINGER_EXT_OFF = 0.55                # an extended finger only leaves EXTENDED below this
FINGER_FOLD_ON = 0.32                # score needed to become FOLDED
FINGER_FOLD_OFF = 0.45               # a folded finger only leaves FOLDED above this
FINGER_SCORE_SMOOTH = 0.55           # EMA weight of the newest frame (1 = no smoothing)
PIP_ANGLE_RANGE = (80.0, 165.0)      # joint angle (deg) mapped to score 0..1
DIP_ANGLE_RANGE = (100.0, 170.0)
REACH_RANGE = (0.85, 1.65)           # fingertip-to-wrist / knuckle-to-wrist ratio mapped to 0..1
THUMB_SPAN_RANGE = (0.25, 0.80)      # thumb tip <-> index knuckle distance (hand scales)
THUMB_ANGLE_RANGE = (110.0, 170.0)
PALM_WIDTH_FACTOR = 1.30             # hand scale = max(wrist-knuckle, palm width * factor)

# --- Finger-gun mode ---------------------------------------------------------------------
GUN_ENTER_TIME = 0.15                # pose must hold this long (seconds, and >= 3 frames) to enable
GUN_EXIT_TIME = 0.25                 # pose must be broken this long to disable
GUN_OTHERS_MAX_ENTER = 0.45          # mean extension score of middle/ring/pinky allowed on entry
GUN_OTHERS_MAX_STAY = 0.62           # ... and while holding the gun
HAND_LOST_GRACE = 0.25               # keep the crosshair alive this long when tracking blinks
PALM_HOLD = 1.0                      # open palm held this long = pause

# --- Thumb-flick shooting -----------------------------------------------------------------
# "thumb span" = distance thumb tip <-> index knuckle in hand scales. Calibration measures the
# user's own UP (resting) and DOWN (shot) values; thresholds are fractions of that range.
THUMB_DEFAULT_RANGE = (0.25, 0.80)   # (down, up) used until the user calibrates
THUMB_REARM_FRAC = 0.70              # thumb must climb above down + 70 % of range to ARM
THUMB_FIRE_FRAC = 0.40               # thumb must fall below down + 40 % of range to FIRE
THUMB_MIN_DROP_FRAC = 0.35           # ...and have dropped at least 35 % of the range
FLICK_WINDOW = 0.30                  # the drop must happen within this many seconds (quick flick)
ARM_HOLD = 0.08                      # thumb must stay up this long to arm (rejects jitter spikes)
FIRE_COOLDOWN = 0.40                 # minimum seconds between two shots
GUN_ARM_DELAY = 0.30                 # no shooting until the gun has been held this long
FIRE_LOOKBACK = 0.08                 # shot lands where the crosshair was this long ago

# --- Safety gates ------------------------------------------------------------------------------
HAND_SPEED_LIMIT = 6.0               # wrist speed (hand scales / s) above which shooting is blocked
GLITCH_SPEED = 14.0                  # wrist "teleport" speed treated as a tracking glitch
GLITCH_SCALE_JUMP = 0.45             # sudden hand-size change (fraction) treated as a glitch
GLITCH_BLOCK_TIME = 0.35             # seconds shooting stays blocked after a glitch
