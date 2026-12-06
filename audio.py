"""Sound manager.

Looks for real files in assets/sounds/ first (shoot.wav, hit.wav, gameover.wav,
click.wav, hover.wav, reload.wav, music.ogg/.mp3/.wav). If a file is missing the
sound is synthesised with NumPy, so the game always has audio and never crashes.
If no audio device exists at all, every call silently does nothing.
"""
import os

import numpy as np
import pygame

from settings import SOUND_DIR


class Audio:
    def __init__(self):
        self.enabled = False
        self.muted = False
        self.sounds = {}
        self.music_channel = None
        self.music_sound = None
        self.music_file = None
        try:
            if not pygame.mixer.get_init():
                pygame.mixer.init()
            self.rate, _, self.channels = pygame.mixer.get_init()
            self.enabled = True
        except pygame.error as exc:
            print(f"[audio] disabled (no audio device): {exc}")
            return

        self._register("shoot", "shoot.wav", self._synth_shoot, 0.6)
        self._register("hit", "hit.wav", self._synth_hit, 0.7)
        self._register("gameover", "gameover.wav", self._synth_gameover, 0.7)
        self._register("click", "click.wav", self._synth_click, 0.6)
        self._register("hover", "hover.wav", self._synth_hover, 0.25)
        self._register("reload", "reload.wav", self._synth_reload, 0.5)
        self._prepare_music()

    # -- loading --------------------------------------------------------------
    def _register(self, name, filename, synth, volume):
        path = os.path.join(SOUND_DIR, filename)
        snd = None
        if os.path.isfile(path):
            try:
                snd = pygame.mixer.Sound(path)
            except pygame.error as exc:
                print(f"[audio] could not load {filename}: {exc}")
        if snd is None:
            snd = self._to_sound(synth())
        snd.set_volume(volume)
        self.sounds[name] = snd

    def _prepare_music(self):
        for ext in ("ogg", "mp3", "wav"):
            path = os.path.join(SOUND_DIR, f"music.{ext}")
            if os.path.isfile(path):
                self.music_file = path
                return
        self.music_sound = self._to_sound(self._synth_music())
        self.music_sound.set_volume(0.22)

    def _to_sound(self, wave):
        data = (np.clip(wave, -1, 1) * 32767).astype(np.int16)
        if self.channels == 2:
            data = np.column_stack((data, data))
        return pygame.sndarray.make_sound(np.ascontiguousarray(data))

    # -- public API -----------------------------------------------------------
    def play(self, name):
        if self.enabled and not self.muted and name in self.sounds:
            self.sounds[name].play()

    def play_music(self):
        if not self.enabled:
            return
        try:
            if self.music_file:
                pygame.mixer.music.load(self.music_file)
                pygame.mixer.music.set_volume(0.0 if self.muted else 0.4)
                pygame.mixer.music.play(-1)
            elif self.music_sound:
                self.music_channel = self.music_sound.play(loops=-1)
                if self.music_channel and self.muted:
                    self.music_channel.pause()
        except pygame.error as exc:
            print(f"[audio] music failed: {exc}")

    def stop_music(self):
        if not self.enabled:
            return
        pygame.mixer.music.stop()
        if self.music_sound:
            self.music_sound.stop()

    def toggle_mute(self):
        if not self.enabled:
            return
        self.muted = not self.muted
        if self.music_file:
            pygame.mixer.music.set_volume(0.0 if self.muted else 0.4)
        elif self.music_channel:
            (self.music_channel.pause if self.muted else self.music_channel.unpause)()

    # -- synthesis ------------------------------------------------------------
    def _t(self, d):
        return np.linspace(0, d, int(self.rate * d), endpoint=False)

    def _synth_shoot(self):
        t = self._t(0.25)
        noise = np.random.uniform(-1, 1, t.size) * np.exp(-t * 28)
        thump = np.sin(2 * np.pi * 130 * t) * np.exp(-t * 22)
        return 0.7 * noise + 0.6 * thump

    def _synth_hit(self):
        t = self._t(0.28)
        f0, f1, d = 380, 980, 0.28
        phase = 2 * np.pi * (f0 * t + (f1 - f0) * t ** 2 / (2 * d))
        return 0.6 * np.sin(phase) * np.exp(-t * 9) + 0.3 * np.sin(2 * np.pi * 90 * t) * np.exp(-t * 20)

    def _synth_gameover(self):
        out = []
        for f in (440, 370, 311, 247):
            t = self._t(0.3)
            note = (np.sin(2 * np.pi * f * t) + 0.4 * np.sin(2 * np.pi * 2 * f * t)) * np.exp(-t * 5)
            out.append(note * 0.5)
        return np.concatenate(out)

    def _synth_click(self):
        t = self._t(0.07)
        return 0.6 * np.sin(2 * np.pi * 880 * t) * np.exp(-t * 45)

    def _synth_hover(self):
        t = self._t(0.04)
        return 0.5 * np.sin(2 * np.pi * 1250 * t) * np.exp(-t * 60)

    def _synth_reload(self):
        out = np.zeros(int(self.rate * 0.3))
        for start in (0.0, 0.14):
            t = self._t(0.05)
            click = np.random.uniform(-1, 1, t.size) * np.exp(-t * 90)
            i = int(start * self.rate)
            out[i:i + click.size] += click * 0.6
        return out

    def _synth_music(self):
        bpm = 112
        step = 60 / bpm / 2
        chords = [(261.6, 329.6, 392.0, 130.8), (220.0, 261.6, 329.6, 110.0),
                  (174.6, 220.0, 261.6, 87.3), (196.0, 246.9, 293.7, 98.0)]
        pattern = [0, 1, 2, 1, 0, 1, 2, 1]
        total = int(self.rate * step * 8 * len(chords))
        out = np.zeros(total)

        def tri(freq, d, decay):
            t = self._t(d)
            wave = 2 * np.abs(2 * ((freq * t) % 1) - 1) - 1
            return wave * np.exp(-t * decay)

        for ci, ch in enumerate(chords):
            base = ci * 8
            for i, p in enumerate(pattern):
                note = tri(ch[p] * 2, 0.45, 5) * 0.35
                s = int((base + i) * step * self.rate)
                e = min(total, s + note.size)
                out[s:e] += note[:e - s]
            bass = tri(ch[3], step * 4, 2.0) * 0.5
            for half in (0, 4):
                s = int((base + half) * step * self.rate)
                e = min(total, s + bass.size)
                out[s:e] += bass[:e - s]
        fade = int(self.rate * 0.03)
        out[-fade:] *= np.linspace(1, 0, fade)
        return out / max(1.0, np.max(np.abs(out)) * 1.2)
