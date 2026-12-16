"""Main game controller: state machine, update loop and all screens."""
import json
import math
import random
import statistics
import textwrap
import time

import pygame

import ui
from audio import Audio
from duck import Duck, pick_kind, swift_ramp, swift_unlocked
from camera_panel import CameraPanel
from effects import Background, Effects
from debug_overlay import draw_debug
from hand_tracking import HandTracker, save_calibration
from input_source import HandInput, MouseInput
from settings import *
from ui import Button, draw_crosshair, draw_hand_icon, draw_panel, draw_star, draw_text

WELCOME, INSTRUCTIONS, CALIBRATION, PLAYING, PAUSED, GAMEOVER, CAMERA_ERROR = range(7)
C = COLORS
CORNER_NAMES = ["TOP-LEFT", "TOP-RIGHT", "BOTTOM-RIGHT", "BOTTOM-LEFT"]
CORNER_POS = [(70, 100), (WIDTH - 70, 100), (WIDTH - 70, HEIGHT - 70), (70, HEIGHT - 70)]
PANEL_W, BIG_PANEL_W = 216, 380


class Game:
    def __init__(self, use_mouse=False, camera_index=0, debug=False):
        pygame.mixer.pre_init(44100, -16, 2, 512)
        pygame.init()
        try:
            self.screen = pygame.display.set_mode((WIDTH, HEIGHT), pygame.SCALED, vsync=1)
        except (pygame.error, TypeError):
            self.screen = pygame.display.set_mode((WIDTH, HEIGHT))
        pygame.display.set_caption(TITLE)
        pygame.mouse.set_visible(False)       # we draw our own crosshair everywhere

        self.clock = pygame.time.Clock()
        self.canvas = pygame.Surface((WIDTH, HEIGHT))
        self.overlay = pygame.Surface((WIDTH, HEIGHT), pygame.SRCALPHA)
        self.bg = Background()
        self.effects = Effects()
        self.audio = Audio()
        self.mouse = MouseInput()              # debug / fallback input only
        self.tracker = None
        self.hand = None
        self.force_mouse = use_mouse
        self.debug = debug
        self._warn_t = -9.0
        self.camera_index = camera_index
        self.cur_input = self.mouse
        self.panel = CameraPanel()
        self.rng = random.Random()

        self.t = 0.0
        self.running = True
        self.state = WELCOME
        self.fade = 1.0
        self.shake = 0.0
        self.damage_flash = 0.0
        self.kick = 0.0
        self.highscore = self.load_highscore()
        self.menu_ducks = []
        self.menu_spawn = 0.4
        self.go_score = 0.0
        self.new_best = False
        self.go_reason = ""
        self.calib_index = 0
        self.calib_targets = [(WIDTH // 2, 380), (230, 260), (WIDTH - 230, 260)]
        self.calib_phase = "test"
        self.calib_step = 0
        self.calib_hold = 0.0
        self.calib_points = []
        self.calib_samples = []
        self.calib_msg = ""
        self.calib_thumb_up = 0.0
        self.reset_run()
        self.build_buttons()
        self.audio.play_music()

    # ------------------------------------------------------------------ setup
    def build_buttons(self):
        cx = WIDTH // 2
        red = (255, 120, 110)
        blue = (140, 200, 255)
        self.buttons = {
            WELCOME: [(Button("PLAY", (cx, 470)), lambda: self.change_state(INSTRUCTIONS)),
                      (Button("QUIT", (cx, 560), color=red), self.quit)],
            INSTRUCTIONS: [(Button("BACK", (cx - 190, 655), (250, 60), blue, 28),
                            lambda: self.change_state(WELCOME)),
                           (Button("CONTINUE", (cx + 190, 655), (250, 60), font_size=28),
                            self.begin_calibration)],
            PAUSED: [(Button("RESUME", (cx, 330)), lambda: self.change_state(PLAYING)),
                     (Button("RESTART", (cx, 415), color=blue), self.start_game),
                     (Button("MENU", (cx, 500), color=red), lambda: self.change_state(WELCOME))],
            GAMEOVER: [(Button("PLAY AGAIN", (cx - 170, 545), (300, 64)), self.start_game),
                       (Button("MENU", (cx + 170, 545), (240, 64), red),
                        lambda: self.change_state(WELCOME))],
            CAMERA_ERROR: [(Button("RETRY CAMERA", (cx, 500), (360, 64)), self.retry_camera),
                           (Button("USE MOUSE (DEBUG)", (cx, 585), (360, 60), blue, 26),
                            self.use_mouse_mode)],
        }
        self.calib_start = (Button("START GAME", (cx, 640), (340, 70)), self.start_game)
        self.calib_skip = (Button("SKIP", (cx, 668), (190, 48), blue, 24), self.start_game)

    def reset_run(self):
        self.score = 0
        self.display_score = 0.0
        self.score_pop = 0.0
        self.lives = MAX_LIVES
        self.ammo = MAGAZINE
        self.reload_timer = 0.0
        self.time_left = GAME_TIME
        self.elapsed = 0.0
        self.level = 1
        self.combo = 0
        self.best_combo = 0
        self.shots = 0
        self.hits = 0
        self.ducks = []
        self.spawn_timer = 0.8
        self.effects.clear()

    # ------------------------------------------------------------------ state changes
    def change_state(self, new_state):
        self.state = new_state
        self.fade = 1.0

    def begin_calibration(self):
        self.calib_index = 0
        self.calib_step = 0
        self.calib_hold = 0.0
        self.calib_points = []
        self.calib_samples = []
        self.calib_msg = ""
        self.calib_thumb_up = 0.0
        self.calib_phase = "test" if self.cur_input is self.mouse else "show"
        self.change_state(CALIBRATION)

    # -- webcam control ------------------------------------------------------------
    def draw_loading(self, text):
        self.screen.blit(self.bg.sky, (0, 0))
        draw_text(self.screen, TITLE, 90, (WIDTH // 2, 280), C["white"], outline=6)
        draw_text(self.screen, text, 28, (WIDTH // 2, 380), C["white"], outline=3)
        draw_text(self.screen, "macOS may ask for camera permission - click Allow",
                  20, (WIDTH // 2, 430), C["navy"], shadow=False)
        pygame.display.flip()
        pygame.event.pump()

    def start_tracking(self):
        if self.force_mouse:
            return True
        self.draw_loading("Starting camera and hand tracking...")
        if self.tracker is None:
            self.tracker = HandTracker(self.camera_index)
            self.hand = HandInput(self.tracker)
        ok = self.tracker.start()
        if not ok:
            self.change_state(CAMERA_ERROR)
        return ok

    def retry_camera(self):
        if self.start_tracking():
            self.change_state(WELCOME)

    def use_mouse_mode(self):
        self.force_mouse = True
        self.change_state(WELCOME)

    def pick_input(self):
        """Hand tracking is the real input. Mouse is used only in --mouse debug mode, on the
        camera-error screen, or while the camera is unavailable (so menus stay usable)."""
        if self.force_mouse or self.tracker is None or self.state == CAMERA_ERROR:
            return self.mouse
        if self.tracker.snapshot().status == "CONNECTED":
            return self.hand
        return self.mouse

    @property
    def hand_mode(self):
        return self.cur_input is self.hand

    def start_game(self):
        self.reset_run()
        self.change_state(PLAYING)

    def end_game(self, reason):
        self.go_reason = reason
        self.new_best = self.score > self.highscore
        if self.new_best:
            self.highscore = self.score
            self.save_highscore()
        self.go_score = 0.0
        self.audio.play("gameover")
        self.change_state(GAMEOVER)

    def quit(self):
        self.running = False

    def shutdown(self):
        if getattr(self, "_closed", False):
            return
        self._closed = True
        try:
            if self.tracker:
                self.tracker.stop()
        finally:
            pygame.quit()

    # ------------------------------------------------------------------ persistence
    def load_highscore(self):
        try:
            with open(HIGHSCORE_FILE, "r", encoding="utf-8") as f:
                return int(json.load(f).get("best", 0))
        except (OSError, ValueError, AttributeError):
            return 0

    def save_highscore(self):
        try:
            with open(HIGHSCORE_FILE, "w", encoding="utf-8") as f:
                json.dump({"best": self.highscore}, f)
        except OSError as exc:
            print(f"[game] could not save highscore: {exc}")

    # ------------------------------------------------------------------ main loop
    def run(self):
        self.start_tracking()
        while self.running:
            dt = min(self.clock.tick(FPS) / 1000.0, 0.05)
            self.t += dt
            events = pygame.event.get()
            for e in events:
                if e.type == pygame.QUIT:
                    self.running = False
                elif e.type == pygame.KEYDOWN:
                    if e.key == pygame.K_F11:
                        pygame.display.toggle_fullscreen()
                    elif e.key == pygame.K_m:
                        self.audio.toggle_mute()
                    elif e.key == pygame.K_F3:
                        self.debug = not self.debug
            self.cur_input = self.pick_input()
            inp = self.cur_input.update(events)
            self.update(dt, inp)
            self.draw(inp)
            pygame.display.flip()
        self.shutdown()

    # ------------------------------------------------------------------ update
    def update(self, dt, inp):
        self.bg.update(dt)
        self.effects.update(dt)
        self.fade = max(0.0, self.fade - dt * 2.5)
        self.shake = max(0.0, self.shake - 60 * dt)
        self.damage_flash = max(0.0, self.damage_flash - dt * 1.5)
        self.kick = max(0.0, self.kick - dt * 6)
        self.score_pop = max(0.0, self.score_pop - dt * 4)
        self.display_score += (self.score - self.display_score) * min(1.0, dt * 8)

        if self.state in (WELCOME, INSTRUCTIONS, GAMEOVER, CAMERA_ERROR):
            self.update_menu_ducks(dt)
        if (self.state == PLAYING and self.tracker and not self.force_mouse
                and self.tracker.snapshot().status in ("DISCONNECTED", "ERROR")):
            self.change_state(PAUSED)            # camera lost mid-game: pause, keep reconnecting

        if self.state == PLAYING:
            self.update_playing(dt, inp)
        elif self.state == PAUSED:
            if inp.pause:
                self.change_state(PLAYING)
            else:
                self.handle_buttons(self.buttons[PAUSED], inp, dt)
        elif self.state == CALIBRATION:
            self.update_calibration(dt, inp)
        elif self.state == GAMEOVER:
            self.go_score += (self.score - self.go_score) * min(1.0, dt * 3)
            self.handle_buttons(self.buttons[GAMEOVER], inp, dt)
        elif self.state == CAMERA_ERROR:
            self.handle_buttons(self.buttons[CAMERA_ERROR], inp, dt)
        else:
            self.handle_buttons(self.buttons[self.state], inp, dt)

    def handle_buttons(self, pairs, inp, dt):
        pressed = inp.fire and inp.valid
        for button, action in pairs:
            clicked = button.update(inp.aim, dt, pressed, self.cur_input.dwell_mode and inp.valid)
            if button.just_hovered:
                self.audio.play("hover")
            if clicked:
                self.audio.play("click")
                action()
                break

    def update_menu_ducks(self, dt):
        self.menu_spawn -= dt
        if self.menu_spawn <= 0 and len(self.menu_ducks) < 4:
            # attract mode showcases every duck type, so it ignores the score gate
            self.menu_ducks.append(Duck(pick_kind(1, self.rng, SWIFT_UNLOCK_SCORE + SWIFT_RAMP_SCORE),
                                        1, self.rng))
            self.menu_spawn = self.rng.uniform(1.2, 2.6)
        for d in self.menu_ducks:
            d.update(dt)
        self.menu_ducks = [d for d in self.menu_ducks if not d.removed]

    # -- calibration ------------------------------------------------------------------
    # phases: show (wait for finger gun) -> corners (4 reach points) -> test (3 targets) -> done
    def update_calibration(self, dt, inp):
        done = self.calib_phase == "test" and self.calib_index >= len(self.calib_targets)
        pairs = [self.calib_skip] + ([self.calib_start] if done else [])
        before = self.state
        self.handle_buttons(pairs, inp, dt)
        if self.state != before:
            return
        snap = self.tracker.snapshot() if self.hand_mode else None

        if self.calib_phase == "show":
            self.calib_hold = self.calib_hold + dt if inp.valid else 0.0
            if self.calib_hold >= 0.8:
                self.calib_phase, self.calib_hold = "thumb_up", 0.0
                self.calib_points, self.calib_samples = [], []
                self.audio.play("click")
        elif self.calib_phase in ("thumb_up", "thumb_down"):
            if inp.valid and snap and snap.hand_present:
                self.calib_hold += dt
                self.calib_samples.append((self.t, snap.span))
            else:
                self.calib_hold = 0.0
                self.calib_samples = []
            self.calib_samples = [(t, v) for t, v in self.calib_samples if self.t - t < 0.6]
            if self.calib_hold >= CALIB_THUMB_HOLD and self.calib_samples:
                value = statistics.median(v for _, v in self.calib_samples)
                self.audio.play("hit")
                self.calib_hold, self.calib_samples = 0.0, []
                if self.calib_phase == "thumb_up":
                    self.calib_thumb_up, self.calib_phase, self.calib_msg = value, "thumb_down", ""
                else:
                    self.finish_thumb(value)
        elif self.calib_phase == "corners":
            if inp.valid and snap and snap.hand_present:
                self.calib_hold += dt
                self.calib_samples.append((self.t, snap.raw_tip))
            else:
                self.calib_hold = 0.0
                self.calib_samples = []
            self.calib_samples = [(t, p) for t, p in self.calib_samples if self.t - t < 0.5]
            if self.calib_hold >= CALIB_HOLD and self.calib_samples:
                xs = [p[0] for _, p in self.calib_samples]
                ys = [p[1] for _, p in self.calib_samples]
                self.calib_points.append((sum(xs) / len(xs), sum(ys) / len(ys)))
                px, py = CORNER_POS[self.calib_step]
                self.effects.ring((px, py), C["green"], 90)
                self.audio.play("hit")
                self.calib_step += 1
                self.calib_hold, self.calib_samples = 0.0, []
                if self.calib_step >= 4:
                    self.finish_corners()
        else:
            if done:
                return
            if inp.fire and inp.valid:
                pos = inp.fire_pos or inp.aim
                self.audio.play("shoot")
                self.effects.flash(pos)
                self.effects.tracer((WIDTH // 2, HEIGHT), pos)
                self.kick = 1.0
                tx, ty = self.calib_targets[self.calib_index]
                if math.hypot(pos[0] - tx, pos[1] - ty) <= 56:
                    self.calib_index += 1
                    self.audio.play("hit")
                    self.effects.ring((tx, ty), C["green"], 80)
                    self.effects.popup("NICE!", (tx, ty - 50), C["gold"])
                else:
                    self.effects.ring(pos, (255, 255, 255), 40)

    def finish_thumb(self, down):
        up = self.calib_thumb_up
        if up - down < 0.20:
            self.calib_msg = "Thumb range too small - raise it higher and drop it fully onto your index finger"
            self.calib_phase = "thumb_up"
            return
        self.tracker.set_thumb_range(down, up)
        save_calibration(thumb=(down, up))
        self.calib_msg = ""
        self.calib_phase, self.calib_step, self.calib_points = "corners", 0, []
        self.effects.popup("THUMB SAVED", (WIDTH // 2, 330), C["gold"], 44)

    def finish_corners(self):
        tl, tr, br, bl = self.calib_points
        x0, x1 = (tl[0] + bl[0]) / 2, (tr[0] + br[0]) / 2
        y0, y1 = (tl[1] + tr[1]) / 2, (bl[1] + br[1]) / 2
        w, h = x1 - x0, y1 - y0
        if w < 0.12 or h < 0.08:
            self.calib_msg = "Reach was too small - spread your hand movement wider and retry"
            self.calib_step, self.calib_points = 0, []
            return
        inset_x, inset_y = w * 0.04, h * 0.04          # make the screen edges easy to reach
        region = (x0 + inset_x, y0 + inset_y, x1 - inset_x, y1 - inset_y)
        self.tracker.set_region(region)
        save_calibration(region=region)
        self.calib_msg = ""
        self.calib_phase, self.calib_index = "test", 0
        self.effects.popup("REACH SAVED", (WIDTH // 2, 330), C["gold"], 44)

    # -- gameplay -----------------------------------------------------------
    def difficulty_level(self):
        """Level used for spawn pace and duck speed. The clock level is only an upper bound:
        the SCORE decides how far difficulty may go (capped before the Swift unlock, then it
        climbs one step per PHASE2_SCORE_PER_LEVEL points)."""
        if not swift_unlocked(self.score):
            return min(self.level, PHASE1_MAX_LEVEL)
        steps = (self.score - SWIFT_UNLOCK_SCORE) // PHASE2_SCORE_PER_LEVEL
        return min(self.level, PHASE1_MAX_LEVEL + 1 + steps)

    def duck_speed_scale(self):
        """Gentle speed before the unlock, easing up to normal speed after it."""
        if not swift_unlocked(self.score):
            return PHASE1_SPEED_SCALE
        return PHASE1_SPEED_SCALE + (1.0 - PHASE1_SPEED_SCALE) * (swift_ramp(self.score) - 0.5) * 2

    def spawn_duck(self):
        lvl = self.difficulty_level()
        kind = pick_kind(lvl, self.rng, self.score)
        self.ducks.append(Duck(kind, lvl, self.rng, self.duck_speed_scale()))

    def multiplier(self):
        return min(MAX_MULTIPLIER, 1 + max(0, self.combo - 1) // COMBO_STEP)

    def update_playing(self, dt, inp):
        if inp.pause:
            self.change_state(PAUSED)
            return

        self.elapsed += dt
        self.time_left -= dt
        self.level = 1 + int(self.elapsed // LEVEL_DURATION)

        if self.reload_timer > 0:
            self.reload_timer -= dt
            if self.reload_timer <= 0:
                self.reload_timer = 0.0
                self.ammo = MAGAZINE

        self.spawn_timer -= dt
        if self.spawn_timer <= 0 and len(self.ducks) < MAX_DUCKS:
            lvl = self.difficulty_level()
            for _ in range(2 if lvl >= 3 and self.rng.random() < 0.25 else 1):
                self.spawn_duck()
            interval = max(MIN_SPAWN_INTERVAL, BASE_SPAWN_INTERVAL - (lvl - 1) * 0.14)
            self.spawn_timer = interval * self.rng.uniform(0.7, 1.3)

        if inp.fire and inp.valid:
            self.shoot(inp.fire_pos or inp.aim)

        for d in self.ducks:
            d.update(dt)
            if d.escaped:
                self.lose_life(d)
        self.ducks = [d for d in self.ducks if not d.removed]

        if self.lives <= 0:
            self.end_game("OUT OF LIVES")
        elif self.time_left <= 0:
            self.time_left = 0.0
            self.end_game("TIME'S UP")

    def lose_life(self, duck):
        self.lives -= 1
        self.combo = 0
        self.damage_flash = 0.5
        self.shake = 10
        x = min(max(duck.x, 80), WIDTH - 80)
        self.effects.popup("ESCAPED!", (x, min(max(duck.y, 120), HEIGHT - 200)), C["red"], 30)

    def shoot(self, pos):
        if self.reload_timer > 0 or self.ammo <= 0:
            if self.ammo <= 0 and self.reload_timer <= 0:
                self.reload_timer = RELOAD_TIME
            if self.t - self._warn_t > 0.6:                 # explain the ignored shot, cost nothing
                self._warn_t = self.t
                self.effects.popup("RELOADING", (int(pos[0]), int(pos[1]) - 40), C["accent"], 24)
            return
        self.ammo -= 1
        self.shots += 1
        self.kick = 1.0
        self.audio.play("shoot")
        self.effects.flash(pos)
        self.effects.tracer((WIDTH // 2, HEIGHT), pos)

        target, best = None, 1e9
        for d in self.ducks:
            if d.state == "fly" and d.contains(pos):
                dist = math.hypot(pos[0] - d.x, pos[1] - d.y)
                if dist < best:
                    target, best = d, dist
        if target:
            self.register_hit(target)
        else:
            self.combo = 0
            self.effects.ring(pos, (255, 255, 255), 40)

        if self.ammo <= 0:
            self.reload_timer = RELOAD_TIME
            self.audio.play("reload")

    def register_hit(self, duck):
        old_mult = self.multiplier()
        duck.hit()
        self.hits += 1
        self.combo += 1
        self.best_combo = max(self.best_combo, self.combo)
        mult = self.multiplier()
        pts = duck.points * mult
        self.score += pts
        self.score_pop = 1.0
        self.shake = 7
        self.audio.play("hit")
        pos = (int(duck.x), int(duck.y))
        self.effects.feathers(pos, [duck.spec["body"], duck.spec["head"], (255, 255, 255)], 24)
        self.effects.ring(pos, C["gold"], 70)
        self.effects.popup(f"+{pts}", pos, C["gold"], 38)
        if mult > old_mult:
            self.effects.popup(f"COMBO x{mult}!", (pos[0], pos[1] + 40), C["accent2"], 28)

    # ------------------------------------------------------------------ drawing
    def draw(self, inp):
        s = self.canvas
        self.bg.draw(s)

        if self.state in (PLAYING, PAUSED):
            self.draw_world(s)
            if self.state == PAUSED:
                self.dim(150)
                draw_text(s, "PAUSED", 90, (WIDTH // 2, 200), C["white"], outline=6)
                draw_text(s, "Press ESC to resume", 22, (WIDTH // 2, 262), C["text_dim"])
                for b, _ in self.buttons[PAUSED]:
                    b.draw(s)
        else:
            for d in self.menu_ducks:
                d.draw(s)
            if self.state == WELCOME:
                self.draw_welcome(s)
            elif self.state == INSTRUCTIONS:
                self.draw_instructions(s)
            elif self.state == CALIBRATION:
                self.draw_calibration(s)
            elif self.state == GAMEOVER:
                self.draw_gameover(s)
            elif self.state == CAMERA_ERROR:
                self.draw_camera_error(s)
            self.effects.draw(s)

        if self.damage_flash > 0:
            self.overlay.fill((235, 64, 72, int(110 * self.damage_flash)))
            s.blit(self.overlay, (0, 0))

        self.screen.fill((0, 0, 0))
        ox = int(self.rng.uniform(-1, 1) * self.shake)
        oy = int(self.rng.uniform(-1, 1) * self.shake)
        self.screen.blit(s, (ox, oy))

        self.draw_camera_ui()
        draw_crosshair(self.screen, inp.aim, self.t, inp.valid, self.kick)
        if self.hand_mode and self.state != CAMERA_ERROR:
            snap = self.tracker.snapshot()
            if inp.valid and time.monotonic() - snap.gun_since < 0.9:
                draw_text(self.screen, "GUN DETECTED", 22, (inp.aim[0], inp.aim[1] - 52), C["green"], outline=3)
            elif not inp.valid:
                msg = "WAITING FOR FINGER GUN..." if inp.tracking_ok else "SHOW YOUR HAND TO THE CAMERA"
                draw_text(self.screen, msg, 20, (inp.aim[0], inp.aim[1] + 52), C["text_dim"])
        if self.fade > 0:
            self.overlay.fill((0, 0, 0, int(255 * self.fade)))
            self.screen.blit(self.overlay, (0, 0))

    def draw_camera_ui(self):
        if self.force_mouse or self.tracker is None or self.state == CAMERA_ERROR:
            return
        snap = self.tracker.snapshot()
        big_phase = self.state == CALIBRATION and self.calib_phase in ("show", "thumb_up", "thumb_down", "corners")
        if big_phase:
            self.panel.draw(self.screen, snap, ((WIDTH - BIG_PANEL_W) // 2, 135), BIG_PANEL_W, True, self.debug)
        elif self.debug:
            self.panel.draw(self.screen, snap, (WIDTH - 316, 100), 300, True, True)
        else:
            h = self.panel.measure(PANEL_W)
            self.panel.draw(self.screen, snap, (WIDTH - PANEL_W - 16, HEIGHT - h - 16), PANEL_W, False)
        if self.debug:
            draw_debug(self.screen, snap)
        if snap.status in ("DISCONNECTED", "ERROR"):
            draw_panel(self.screen, (WIDTH // 2 - 330, 200, 660, 64), (120, 20, 30, 225))
            draw_text(self.screen, "CAMERA DISCONNECTED - RECONNECTING...", 28,
                      (WIDTH // 2, 232), C["white"])

    def draw_camera_error(self, s):
        cx = WIDTH // 2
        draw_panel(s, (cx - 430, 90, 860, 560), radius=30, border=(255, 255, 255, 110))
        draw_text(s, "CAMERA PROBLEM", 64, (cx, 150), C["accent2"], outline=5)
        msg = self.tracker.snapshot().message if self.tracker else "Camera unavailable."
        for i, line in enumerate(textwrap.wrap(msg, 62)[:7]):
            draw_text(s, line, 22, (cx, 225 + i * 32), C["white"], shadow=False)
        draw_text(s, "Fix it and press RETRY, or use the mouse (debug mode only).", 20,
                  (cx, 455), C["text_dim"], shadow=False)
        for b, _ in self.buttons[CAMERA_ERROR]:
            b.draw(s)

    def dim(self, alpha):
        self.overlay.fill((8, 16, 48, alpha))
        self.canvas.blit(self.overlay, (0, 0))

    def draw_world(self, s):
        for d in self.ducks:
            d.draw(s)
        self.effects.draw(s)
        self.draw_hud(s)

    def draw_hud(self, s):
        # score
        draw_panel(s, (20, 16, 290, 124))
        draw_text(s, "SCORE", 18, (40, 26), C["text_dim"], "topleft", shadow=False)
        draw_text(s, f"{int(self.display_score + 0.5):,}", int(46 + 10 * self.score_pop),
                  (40, 40), C["white"], "topleft")
        if self.combo >= 2:
            draw_text(s, f"COMBO {self.combo}   x{self.multiplier()}", 22, (40, 98),
                      C["accent"], "topleft")
        # timer + level
        low = self.time_left <= 10
        draw_panel(s, (WIDTH // 2 - 95, 16, 190, 86))
        draw_text(s, "TIME", 16, (WIDTH // 2, 28), C["text_dim"], shadow=False)
        secs = max(0, math.ceil(self.time_left))
        tcol = C["red"] if low and int(self.t * 3) % 2 == 0 else C["white"]
        draw_text(s, f"{secs // 60}:{secs % 60:02d}", 48, (WIDTH // 2, 66), tcol)
        draw_text(s, f"LEVEL {self.level}", 22, (WIDTH // 2, 124), C["white"], outline=3)
        # lives
        draw_panel(s, (WIDTH - 250, 16, 230, 74))
        for i in range(MAX_LIVES):
            alive = i < self.lives
            col = C["red"] if alive else (90, 100, 130)
            ui.draw_heart(s, (WIDTH - 205 + i * 68, 46), 50, col)
        # ammo: numeric read-out + one icon per bullet (an empty magazine reloads automatically)
        draw_panel(s, (20, HEIGHT - 100, 330, 84))
        if self.reload_timer > 0:
            draw_text(s, "RELOADING...", 20, (38, HEIGHT - 86), C["accent"], "midleft", outline=3)
        else:
            draw_text(s, "AMMO", 16, (38, HEIGHT - 86), C["text_dim"], "midleft", shadow=False)
        ammo_low = self.ammo <= 2 and self.reload_timer <= 0
        draw_text(s, f"{self.ammo} / {MAGAZINE}", 26, (334, HEIGHT - 86), C["red"] if ammo_low else C["white"],
                  "midright")
        for i in range(MAGAZINE):
            r = pygame.Rect(36 + i * 36, HEIGHT - 66, 20, 38)
            full = i < self.ammo
            pygame.draw.rect(s, C["gold"] if full else (70, 82, 120), r, border_radius=6)
            pygame.draw.rect(s, C["white"] if full else (110, 122, 160), r, 2, border_radius=6)
        if self.reload_timer > 0:
            frac = 1 - self.reload_timer / RELOAD_TIME
            pygame.draw.rect(s, C["accent"], (36, HEIGHT - 22, int(290 * frac), 5), border_radius=3)

    # -- screens ---------------------------------------------------------------
    def draw_welcome(self, s):
        cx = WIDTH // 2
        ui.draw_wave_text(s, "GESTURE", 128, (cx, 170), C["white"], self.t, 8, 6)
        ui.draw_wave_text(s, "HUNT", 150, (cx, 305), C["accent"], self.t + 1.0, 10, 7, spacing=6)
        draw_text(s, "Aim with your hand.  Fire with your thumb.", 26, (cx, 394), C["white"], outline=3)
        for b, _ in self.buttons[WELCOME]:
            b.draw(s)
        draw_text(s, f"BEST SCORE  {self.highscore:,}", 22, (cx, 630), C["white"], outline=3)
        if self.hand_mode:
            hint = "Finger-gun over a button for 1 second, or flick your thumb to click.   M = mute"
        else:
            hint = "MOUSE DEBUG MODE  (click = fire, ESC = pause, M = mute)"
        draw_text(s, hint, 18, (cx, HEIGHT - 26), C["navy"], shadow=False)

    def draw_instructions(self, s):
        cx = WIDTH // 2
        draw_text(s, "HOW TO PLAY", 58, (cx, 58), C["white"], outline=5)
        cards = [
            ("1  AIM", ["Index finger out, thumb up,", "other fingers curled in.", "Your fingertip steers",
                        "the crosshair."], dict(index=True, thumb="up")),
            ("2  FIRE", ["Flick your thumb down while", "keeping the gun shape.", "One flick = one shot."],
             dict(index=True, thumb="down")),
            ("3  KEEP THE SHAPE", ["Lose the finger-gun shape", "and shooting switches off.", "The crosshair dims until",
                                   "you aim again."], dict(index=False, thumb="none")),
        ]
        x0 = (WIDTH - (3 * 360 + 2 * 30)) // 2
        for i, (title, lines, icon) in enumerate(cards):
            r = pygame.Rect(x0 + i * 390, 105, 360, 335)
            draw_panel(s, r)
            icx, icy = r.centerx - 14, r.y + 118
            draw_hand_icon(s, icx, icy, scale=1.15, **icon)
            if i == 1:
                draw_star(s, (icx + 118, icy - 24), 26, C["gold"], 8, 0.4, self.t * 2)
                draw_star(s, (icx + 118, icy - 24), 12, C["white"], 8, 0.4, self.t * 2)
            if i == 2:
                pygame.draw.line(s, C["red"], (icx - 60, icy - 62), (icx + 70, icy + 56), 10)
                pygame.draw.line(s, C["red"], (icx + 70, icy - 62), (icx - 60, icy + 56), 10)
            draw_text(s, title, 28, (r.centerx, r.y + 212), C["accent"])
            for j, line in enumerate(lines):
                draw_text(s, line, 19, (r.centerx, r.y + 252 + j * 25), C["white"], shadow=False)
        draw_panel(s, (cx - 390, 462, 780, 138))
        for j, (line, col) in enumerate([
                (f"{MAX_LIVES} lives  -  a duck that escapes costs you one", C["white"]),
                (f"{MAGAZINE} bullets, refilled by a quick auto-reload  -  every miss resets your combo", C["white"]),
                ("Hit streaks multiply your score  -  small golden ducks are worth the most", C["gold"]),
                (("Open palm held for 1 second = pause   -   menus: hold finger-gun on a button"
                  if self.hand_mode else "Mouse debug: mouse = aim, click = fire, ESC = pause"), C["text_dim"])]):
            draw_text(s, line, 19, (cx, 487 + j * 31), col, shadow=False)
        for b, _ in self.buttons[INSTRUCTIONS]:
            b.draw(s)

    def draw_calibration(self, s):
        cx = WIDTH // 2
        draw_text(s, "HAND CALIBRATION", 56, (cx, 52), C["white"], outline=5)
        ph = self.calib_phase
        if ph == "show":
            sub = "Show your hand and make a FINGER GUN: index out, thumb up, other fingers folded"
        elif ph == "thumb_up":
            sub = "Step 1/2: hold your thumb RAISED (the ready position) and keep still"
        elif ph == "thumb_down":
            sub = "Step 2/2: drop your thumb onto your index finger (the shot position) and hold"
        elif ph == "corners":
            name = CORNER_NAMES[min(self.calib_step, 3)]
            sub = f"Aim your finger-gun at the {name} of your comfortable reach and hold still"
        else:
            sub = "Aim with your fingertip and flick your thumb to shoot each target"
        draw_text(s, sub, 22, (cx, 104), C["white"], outline=3)

        if ph in ("show", "thumb_up", "thumb_down", "corners"):
            need = 0.8 if ph == "show" else CALIB_THUMB_HOLD if ph.startswith("thumb") else CALIB_HOLD
            frac = min(1.0, self.calib_hold / need)
            bar = pygame.Rect(cx - 200, 628, 400, 16)
            pygame.draw.rect(s, (30, 44, 90), bar, border_radius=8)
            pygame.draw.rect(s, C["green"], (bar.x, bar.y, int(bar.w * frac), bar.h), border_radius=8)
            pygame.draw.rect(s, C["white"], bar, 2, border_radius=8)
            tip = "HOLD THE FINGER GUN..." if self.calib_hold > 0 else "WAITING FOR FINGER GUN"
            if self.calib_msg:
                tip = self.calib_msg
            draw_text(s, tip, 22, (cx, 600), C["gold"] if self.calib_msg else C["white"], outline=3)
        if ph == "corners":
            for i, (px, py) in enumerate(CORNER_POS):
                if i < self.calib_step:
                    pygame.draw.circle(s, C["green"], (px, py), 30)
                    pygame.draw.circle(s, C["white"], (px, py), 30, 4)
                    pygame.draw.lines(s, C["white"], False, [(px - 12, py), (px - 3, py + 10), (px + 14, py - 10)], 6)
                elif i == self.calib_step:
                    pulse = 1 + 0.12 * math.sin(self.t * 6)
                    for r, col in ((46, C["red"]), (32, C["white"]), (18, C["red"]), (7, C["white"])):
                        pygame.draw.circle(s, col, (px, py), int(r * pulse))
                    frac = min(1.0, self.calib_hold / CALIB_HOLD)
                    pygame.draw.arc(s, C["green"], (px - 58, py - 58, 116, 116), math.pi / 2,
                                    math.pi / 2 + frac * math.tau, 8)
                    ly = py + 80 if py < HEIGHT // 2 else py - 80
                    draw_text(s, CORNER_NAMES[i], 22, (px, ly), C["white"], outline=3)
                else:
                    pygame.draw.circle(s, (255, 255, 255), (px, py), 28, 3)
        elif ph == "test":
            done = self.calib_index >= len(self.calib_targets)
            for i, (tx, ty) in enumerate(self.calib_targets):
                if i < self.calib_index:
                    pygame.draw.circle(s, C["green"], (tx, ty), 30)
                    pygame.draw.circle(s, C["white"], (tx, ty), 30, 4)
                    pygame.draw.lines(s, C["white"], False, [(tx - 12, ty), (tx - 3, ty + 10), (tx + 14, ty - 10)], 6)
                elif i == self.calib_index:
                    pulse = 1 + 0.12 * math.sin(self.t * 6)
                    for r, col in ((46, C["red"]), (32, C["white"]), (18, C["red"]), (7, C["white"])):
                        pygame.draw.circle(s, col, (tx, ty), int(r * pulse))
                    pygame.draw.circle(s, C["navy"], (tx, ty), int(46 * pulse), 4)
                else:
                    pygame.draw.circle(s, (255, 255, 255), (tx, ty), 28, 3)
            if done:
                draw_text(s, "CALIBRATED!", 84, (cx, 220), C["gold"], outline=6)
                self.calib_start[0].draw(s)
            else:
                draw_text(s, f"TARGET {self.calib_index + 1} / {len(self.calib_targets)}", 30,
                          (cx, 170), C["white"], outline=4)
        if not (ph == "test" and self.calib_index >= len(self.calib_targets)):
            self.calib_skip[0].draw(s)

    def draw_gameover(self, s):
        cx = WIDTH // 2
        self.dim(110)
        draw_panel(s, (cx - 350, 70, 700, 540), radius=30, border=(255, 255, 255, 110))
        draw_text(s, "GAME OVER", 86, (cx, 140), C["accent2"], outline=6)
        draw_text(s, self.go_reason, 26, (cx, 205), C["text_dim"])
        draw_text(s, "FINAL SCORE", 22, (cx, 255), C["text_dim"], shadow=False)
        draw_text(s, f"{int(self.go_score + 0.5):,}", 92, (cx, 322), C["gold"], outline=5)
        if self.new_best:
            k = 1 + 0.06 * math.sin(self.t * 8)
            draw_text(s, "NEW HIGH SCORE!", int(34 * k), (cx, 392), C["accent"], outline=4)
        else:
            draw_text(s, f"BEST  {self.highscore:,}", 28, (cx, 392), C["white"])
        acc = int(100 * self.hits / self.shots) if self.shots else 0
        stats = [("ACCURACY", f"{acc}%"), ("DUCKS HIT", str(self.hits)),
                 ("BEST COMBO", str(self.best_combo)), ("LEVEL", str(self.level))]
        for i, (label, value) in enumerate(stats):
            x = cx - 255 + i * 170
            draw_text(s, label, 17, (x, 442), C["text_dim"], shadow=False)
            draw_text(s, value, 40, (x, 480), C["white"])
        for b, _ in self.buttons[GAMEOVER]:
            b.draw(s)
