"""Entry point.

    python main.py              # real game: webcam + hand tracking
    python main.py --camera 1   # use another camera (e.g. if index 0 is an iPhone)
    python main.py --debug      # developer overlay (also toggled with F3)
    python main.py --mouse      # optional DEBUG mode: mouse instead of webcam
"""
import argparse

from game import Game
from settings import CAMERA_INDEX


def main():
    parser = argparse.ArgumentParser(description="GESTURE HUNT")
    parser.add_argument("--camera", type=int, default=CAMERA_INDEX, help="camera index (default 0)")
    parser.add_argument("--debug", action="store_true", help="show the gesture debug overlay (F3)")
    parser.add_argument("--mouse", action="store_true", help="debug: use mouse instead of webcam")
    args = parser.parse_args()

    game = Game(use_mouse=args.mouse, camera_index=args.camera, debug=args.debug)
    try:
        game.run()
    except KeyboardInterrupt:
        pass
    finally:
        game.shutdown()


if __name__ == "__main__":
    main()
