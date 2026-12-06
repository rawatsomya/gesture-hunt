# 🦆 GESTURE HUNT

**A webcam arcade game you play with your bare hand.** Aim with your index fingertip, shoot with a
thumb flick. No mouse, no keyboard, no controller during play.

Built with real-time computer vision: MediaPipe finds 21 landmarks on your hand, a custom gesture
engine turns them into a finger-gun, a crosshair and exactly-one-bullet-per-flick shooting, and
Pygame renders the game.

<!-- Add a demo GIF here:  ![GESTURE HUNT demo](docs/demo.gif) -->

## Features
- **Hand-tracked aiming**: the index fingertip drives a smoothed crosshair (One-Euro filter, mirrored, calibrated to your reach).
- **Finger-gun recognition**: per-finger extension scores from joint angles and reach ratios, with hysteresis, robust to hand rotation, tilt and distance.
- **Reliable shooting**: a thumb-flick state machine (armed -> fire -> cooldown -> must return up) gives one bullet per flick and ignores jitter, slow drift, low-confidence frames, fast sweeps and tracking loss.
- **Live webcam panel** with colour-coded hand skeleton, finger states, gesture name and status messages.
- **Developer overlay (F3)** that shows *why* a gesture was accepted or rejected.
- **Personal calibration**: thumb range and arm-reach area, saved between sessions.
- **Arcade game**: three duck types, combos, levels, feathers and particles, six polished screens, synthesised sound effects and music (drop your own files into `assets/sounds/`).
- **Graceful failures**: camera permission/disconnect handling, offline-safe audio, model download fallback.

## Tech stack
Python 3.12 · Pygame · OpenCV · MediaPipe Hand Landmarker · NumPy · `unittest`

## Requirements
- A computer with a webcam (developed on macOS), Python 3.10 - 3.12
- Good, even lighting; sit about 40 - 90 cm from the camera with your hand fully in frame

## Installation
```bash
git clone https://github.com/<your-username>/gesture-hunt.git
cd gesture-hunt

python3 -m venv venv
source venv/bin/activate          # Windows: venv\Scripts\activate
pip install --upgrade pip
pip install -r requirements.txt
```
On the first run the game downloads the ~8 MB MediaPipe model into `assets/models/` (internet needed once).
Offline? Download it manually:
```bash
curl -L -o assets/models/hand_landmarker.task https://storage.googleapis.com/mediapipe-models/hand_landmarker/hand_landmarker/float16/1/hand_landmarker.task
```
**macOS:** allow camera access for your terminal / editor in *System Settings > Privacy & Security > Camera*, then restart it.

## Run
```bash
python main.py
```
| Command | Purpose |
|---|---|
| `python main.py` | play with the webcam |
| `python main.py --debug` | start with the gesture debug overlay (toggle anytime with **F3**) |
| `python main.py --camera 1` | use another camera (index 0 may be an iPhone via Continuity Camera) |
| `python main.py --mouse` | debug only: mouse aim + click instead of the webcam |

## Controls
| Gesture | Action |
|---|---|
| **Finger gun**: index out, thumb up, other three fingers folded | enables aiming and shooting |
| Move your fingertip | move the crosshair |
| **Quick thumb drop** toward the index finger | fire exactly one bullet |
| Open palm held for 1 second | pause / resume |
| Hold the finger gun on a button for ~1 s (or flick) | select in menus |

Keyboard extras: `ESC`/`P` pause, `M` mute, `F3` debug overlay, `F11` fullscreen.

**First run:** the calibration screen asks you to hold the finger gun, then thumb up, thumb down, and the four
corners of your comfortable reach, then shoot three practice targets. Results are stored in `calibration.json`.

## Game rules
- **8 bullets** per magazine; an empty magazine refills automatically after a short (1.1 s) reload. Shots during the reload are ignored and cost nothing.
- **3 lives**: a duck that escapes costs one life. The round also ends after **75 seconds**.
- Hit streaks raise a score multiplier (up to x5); a miss resets the combo. Small golden ducks are worth the most.

## How recognition works
```
camera frame -> MediaPipe (21 landmarks + confidence)              hand_tracking.py (worker thread)
  -> hand scale (palm length / width, robust to tilt)              gestures.py
  -> per-finger extension score (joint angles + reach), EMA + hysteresis
  -> finger-gun mode (time-based debounce)
  -> thumb span -> median filter -> ThumbShooter (UNARMED -> ARMED -> FIRE -> COOLDOWN)
  -> index tip -> calibrated region -> One-Euro filter -> crosshair
```
A shot is blocked when the gun was raised < 0.3 s ago, MediaPipe confidence is low, the hand sweeps too fast,
tracking just glitched, or the hand was lost even briefly.

## Tuning (`settings.py`)
| Symptom | Setting |
|---|---|
| Shots do not register | re-run calibration; lower `THUMB_FIRE_FRAC` or `THUMB_MIN_DROP_FRAC` |
| Accidental shots | raise `THUMB_MIN_DROP_FRAC` / `FIRE_COOLDOWN`; lower `HAND_SPEED_LIMIT` |
| Gun pose rejected | open **F3**: it names the reason; adjust `GUN_OTHERS_MAX_ENTER` / `FINGER_EXT_ON` |
| Gun pose drops while aiming | raise `GUN_EXIT_TIME` |
| Game too short / long | `GAME_TIME`, `MAX_LIVES`, `RELOAD_TIME`, `MAGAZINE` |

## Tests
No camera or display needed (a fake camera and synthetic hand landmarks are used):
```bash
python -m unittest discover -s tests -v
```

## Project structure
```
main.py            entry point and command-line flags
game.py            game states, screens, HUD, round logic
gestures.py        finger states, finger-gun mode, thumb-flick state machine, aim smoothing
hand_tracking.py   webcam + MediaPipe worker thread, calibration file
input_source.py    input abstraction (HandInput for play, MouseInput for debugging)
camera_panel.py    in-game webcam panel with hand skeleton
debug_overlay.py   F3 gesture diagnostics
duck.py  effects.py  ui.py  audio.py   gameplay entities, particles, widgets, sound
settings.py        every tunable constant
assets/            optional images / sounds / downloaded model
tests/             unit tests (gestures, tracker thread, game logic, imports)
```

## Troubleshooting
- **"Camera problem" screen:** grant camera permission, close other apps using the camera, or try `--camera 1`.
- **Hand not detected:** improve lighting, keep your whole hand in frame, lower `MIN_HAND_CONFIDENCE` slightly.
- **No sound:** the game continues silently if no audio device is available.

## Known limitations
- One hand, one player. Recognition accuracy depends on lighting, camera quality and your hand, so calibrate and use the F3 overlay.
- The automated tests use synthetic landmarks and a fake camera; they verify the logic, not real-world accuracy.

## License
MIT, see [LICENSE](LICENSE).
