"""Shared playback clock, independent of plotting or acquisition."""
import time
import math

class Playback:
    """One wall-clock timeline shared by both figures; never interpolates data."""

    def __init__(self, recording, speed=1.0, now=None):
        self.recording = recording
        self.speed = self._speed(speed)
        self.position = 0.0
        self.index = 0
        self.playing = False
        self._anchor_position = 0.0
        self._anchor_wall = time.perf_counter() if now is None else now

    @staticmethod
    def _speed(value):
        value = float(value)
        if not math.isfinite(value) or value <= 0:
            raise ValueError("播放速度必须大于零且有限")
        return value

    def tick(self, now=None):
        now = time.perf_counter() if now is None else now
        if self.playing:
            self.position = min(self.recording.duration,
                                self._anchor_position + max(0, now - self._anchor_wall) * self.speed)
            self.index = self.recording.index_at(self.position)
            if self.position >= self.recording.duration:
                self.playing = False
        return self.index

    def pause(self, now=None):
        self.tick(now)
        self.playing = False

    def play(self, now=None):
        if self.position >= self.recording.duration:
            self.position, self.index = 0.0, 0
        self._anchor_position = self.position
        self._anchor_wall = time.perf_counter() if now is None else now
        self.playing = self.recording.duration > 0

    def seek(self, seconds, now=None):
        if not math.isfinite(float(seconds)):
            raise ValueError("回放时间必须有限")
        self.position = max(0.0, min(self.recording.duration, float(seconds)))
        self.index = self.recording.index_at(self.position)
        self.playing = False

    def step(self, offset, now=None):
        self.pause(now)
        self.index = max(0, min(len(self.recording.frames) - 1, self.index + offset))
        self.position = float(self.recording.times[self.index])

    def set_speed(self, speed, now=None):
        value = self._speed(speed)
        self.tick(now)
        self._anchor_position = self.position
        self._anchor_wall = time.perf_counter() if now is None else now
        self.speed = value
