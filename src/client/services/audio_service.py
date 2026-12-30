from __future__ import annotations

import logging
import math
from collections.abc import Sequence
from pathlib import Path

import arcade
from pyglet.media import Player

logger = logging.getLogger(__name__)


def _clamp_volume(value: float) -> float:
    parsed = float(value)
    return max(0.0, min(1.0, parsed)) if math.isfinite(parsed) else 0.0


class AudioService:
    """Manages global audio playback (adaptive music playlists & cached SFX).

    Persists across Views via MainWindow.
    """

    def __init__(self) -> None:
        self.current_player: arcade.Sound | None = None
        self.current_stream: Player | None = None
        self.current_track_path: str | None = None
        self.volume: float = 0.5
        self.sfx_volume: float = 0.7
        self._sfx_cache: dict[str, arcade.Sound] = {}
        self._playlist: tuple[Path, ...] = ()
        self._playlist_index: int = 0

    def play_music(self, file_path: Path, loop: bool = True) -> None:
        """Play a single music track; no-op if the same track is already playing."""
        self._playlist = ()
        self._playlist_index = 0
        self._start_track(file_path, loop=loop)

    def _start_track(self, file_path: Path, *, loop: bool) -> bool:
        path = Path(file_path)
        if not path.exists():
            logger.warning("Music track does not exist: %s", path)
            return False

        normalized_path = path.resolve()
        if self.current_track_path == str(normalized_path) and self.is_playing():
            return True

        self._stop_stream_only()
        try:
            player = arcade.load_sound(path)
            stream = arcade.play_sound(player, volume=self.volume, loop=loop)
            self.current_player = player
            self.current_stream = stream
            self.current_track_path = str(normalized_path)
            return True
        except (OSError, RuntimeError, ValueError) as exc:
            logger.warning("Music playback failed for %s: %s", path, exc)
            self.current_player = None
            self.current_stream = None
            self.current_track_path = None
            return False

    def play_playlist(self, tracks: Sequence[Path]) -> None:
        """Start an adaptive music playlist if it differs from the active playlist."""
        valid = tuple(Path(p).resolve() for p in tracks if Path(p).exists())
        if not valid:
            return
        if valid == self._playlist and self.is_playing():
            return
        self._playlist = valid
        self._playlist_index = 0
        self._start_track(valid[0], loop=(len(valid) == 1))

    def update_music(self) -> None:
        """Advance to the next track in an active multi-stem playlist when finished."""
        if len(self._playlist) <= 1 or self.is_playing():
            return
        self._playlist_index = (self._playlist_index + 1) % len(self._playlist)
        self._start_track(self._playlist[self._playlist_index], loop=False)

    def play_sfx(self, file_path: Path, volume_scale: float = 1.0) -> bool:
        """Play a one-shot sound effect using a cached Sound handle."""
        effective = self.sfx_volume * _clamp_volume(volume_scale)
        if effective <= 0.0:
            return False
        path = Path(file_path)
        if not path.exists():
            logger.debug("SFX file does not exist: %s", path)
            return False
        key = str(path.resolve())
        try:
            sound = self._sfx_cache.get(key)
            if sound is None:
                sound = arcade.load_sound(path)
                self._sfx_cache[key] = sound
            arcade.play_sound(sound, volume=effective, loop=False)
            return True
        except (OSError, RuntimeError, ValueError) as exc:
            logger.warning("SFX playback failed for %s: %s", path, exc)
            return False

    def _stop_stream_only(self) -> None:
        stream = self.current_stream
        if stream is not None:
            try:
                arcade.stop_sound(stream)
            except (OSError, RuntimeError, ValueError) as exc:
                logger.debug("Audio stream had already stopped: %s", exc)
        self.current_stream = None
        self.current_player = None
        self.current_track_path = None

    def stop_music(self) -> None:
        """Stop currently playing music and clear any active playlist."""
        self._playlist = ()
        self._playlist_index = 0
        self._stop_stream_only()

    def set_volume(self, volume: float) -> None:
        """Set music volume (0.0 to 1.0) and update the active stream."""
        self.volume = _clamp_volume(volume)
        if self.current_stream:
            self.current_stream.volume = self.volume

    def set_music_volume(self, volume: float) -> None:
        """Alias for set_volume() matching the separate music/SFX controls."""
        self.set_volume(volume)

    def set_sfx_volume(self, volume: float) -> None:
        """Set sound-effects volume (0.0 to 1.0)."""
        self.sfx_volume = _clamp_volume(volume)

    def is_playing(self) -> bool:
        return self.current_stream is not None and bool(
            getattr(self.current_stream, "playing", False)
        )
