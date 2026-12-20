"""Bound local TTS audio, measure playback and retain private delivery copies."""

from __future__ import annotations

import asyncio
import io
import os
import re
import stat
import time
from contextlib import suppress
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import url2pathname
from uuid import uuid4

_MAX_BYTES = 12 * 1024 * 1024
_MAX_TOTAL = 128 * 1024 * 1024
_GRACE = 60
_OWNED = re.compile(r"yunqi-[0-9a-f]{32}\.(?:wav|mp3|ogg|aac|flac)")
_FORMATS = {
    "WAV": ("wav", "audio/wav"),
    "WAVEX": ("wav", "audio/wav"),
    "MP3": ("mp3", "audio/mpeg"),
    "OGG": ("ogg", "audio/ogg"),
    "FLAC": ("flac", "audio/flac"),
}
_AAC_RATES = (
    96000,
    88200,
    64000,
    48000,
    44100,
    32000,
    24000,
    22050,
    16000,
    12000,
    11025,
    8000,
    7350,
)


@dataclass(frozen=True, slots=True, eq=False)
class AudioClip:
    """A private file lease with a byte-derived type and measured playback time."""

    path: Path
    duration_ms: int
    mime: str
    _stamp: os.stat_result = field(repr=False)


def _same(left: os.stat_result, right: os.stat_result) -> bool:
    return (
        os.path.samestat(left, right)
        and left.st_size == right.st_size
        and left.st_mtime_ns == right.st_mtime_ns
    )


def _read(value: bytes | str | Path, expected: os.stat_result | None = None) -> bytes:
    if isinstance(value, bytes):
        if 0 < len(value) <= _MAX_BYTES:
            return value
        raise ValueError("Audio payload exceeds size limits")
    if not isinstance(value, (str, Path)):
        raise ValueError("Expected audio bytes or a local file")
    raw = str(value)
    if raw.lower().startswith("file:"):
        uri = urlsplit(raw)
        if uri.netloc not in ("", "localhost") or uri.query or uri.fragment:
            raise ValueError("Expected a local audio file")
        raw = url2pathname(uri.path)
    path = Path(raw)
    if (
        not path.is_absolute()
        or raw.replace("\\", "/").startswith("//")
        or ":" in raw[len(path.drive) :]
        or ".." in path.parts
    ):
        raise ValueError("Expected an absolute local audio file")
    before = path.lstat()
    if (
        not stat.S_ISREG(before.st_mode)
        or not 0 < before.st_size <= _MAX_BYTES
        or (expected is not None and not _same(before, expected))
    ):
        raise ValueError("Invalid audio file or size")
    with path.open("rb") as source:
        if not _same(before, os.fstat(source.fileno())):
            raise ValueError("Audio file was replaced")
        data = source.read(before.st_size + 1)
        if len(data) != before.st_size or not _same(before, os.fstat(source.fileno())):
            raise ValueError("Audio file changed during read")
    return data


def _adts(data: bytes, seconds: int) -> int:
    """Count complete ADTS raw data blocks, including variable bitrate streams."""
    offset = samples = rate = channels = 0
    while offset < len(data):
        header = data[offset : offset + 7]
        if len(header) != 7 or header[0] != 0xFF or header[1] & 0xF6 != 0xF0:
            raise ValueError("Invalid AAC frame")
        index = (header[2] >> 2) & 15
        count = ((header[2] & 1) << 2) | (header[3] >> 6)
        size = ((header[3] & 3) << 11) | (header[4] << 3) | (header[5] >> 5)
        if (
            index >= len(_AAC_RATES)
            or count not in (1, 2)
            or header[2] >> 6 == 3
            or size <= (7 if header[1] & 1 else 9)
            or offset + size > len(data)
            or (offset and (rate != _AAC_RATES[index] or channels != count))
        ):
            raise ValueError("Unsupported or truncated AAC stream")
        rate, channels = _AAC_RATES[index], count
        samples += 1024 * ((header[6] & 3) + 1)
        if samples > rate * seconds:
            raise ValueError("Audio duration exceeds limit")
        offset += size
    return (samples * 1000 + rate - 1) // rate


def _inspect(data: bytes, seconds: int) -> tuple[str, str, int]:
    if len(data) < 12:
        raise ValueError("Audio data is incomplete")
    if data[0] == 0xFF and data[1] & 0xF6 == 0xF0:
        return "aac", "audio/aac", _adts(data, seconds)
    if data.startswith(b"RIFF"):
        size = int.from_bytes(data[4:8], "little")
        if data[8:12] != b"WAVE" or (size != 0xFFFFFFFF and size + 8 > len(data)):
            raise ValueError("Invalid WAV container")
    elif not data.startswith((b"ID3", b"OggS", b"fLaC", b"\xff")):
        raise ValueError("Unsupported audio container")

    # Defer native library loading to the media worker. Never invoke ffprobe.
    import soundfile

    with soundfile.SoundFile(io.BytesIO(data)) as stream:
        if (
            stream.format not in _FORMATS
            or stream.channels not in (1, 2)
            or not 7350 <= stream.samplerate <= 192000
            or (stream.format == "MP3" and stream.subtype != "MPEG_LAYER_III")
            or (stream.format == "OGG" and stream.subtype not in ("VORBIS", "OPUS"))
        ):
            raise ValueError("Unsupported audio stream")
        ext, mime = _FORMATS[stream.format]
        rate = stream.samplerate
        frames = 0
        while chunk := stream.buffer_read(16384, dtype="int16"):
            frames += len(chunk) // (2 * stream.channels)
            if frames > rate * seconds:
                raise ValueError("Audio duration exceeds limit")
        if not frames:
            raise ValueError("Empty audio stream")
        return ext, mime, (frames * 1000 + rate - 1) // rate


class AudioFiles:
    """Manage bounded local copies without taking ownership of provider files."""

    def __init__(self, root: Path) -> None:
        self._dir = root.absolute() / "voice_tmp"
        self._gate = asyncio.Semaphore(2)
        self._lifecycle = asyncio.Lock()
        self._pending: set[asyncio.Task[AudioClip]] = set()
        self._clips: dict[AudioClip, float] = {}
        self._stop = asyncio.Event()
        self._cleaner: asyncio.Task[None] | None = None

    def _start(self) -> None:
        self._dir.mkdir(mode=0o700, parents=True, exist_ok=True)
        if self._dir.is_symlink() or self._dir.is_junction():
            raise ValueError("Invalid audio directory")
        self._directory = self._dir.stat()
        cutoff = time.time() - 900
        for path in self._dir.iterdir():
            if _OWNED.fullmatch(path.name):
                try:
                    entry = path.lstat()
                    if stat.S_ISREG(entry.st_mode) and entry.st_mtime < cutoff:
                        path.unlink()
                except OSError:
                    continue

    async def open(self) -> None:
        """Clean abandoned delivery files and start one shared expiration worker."""
        async with self._lifecycle:
            if self._cleaner is None:
                await asyncio.to_thread(self._start)
                self._stop.clear()
                self._cleaner = asyncio.create_task(self._sweep(), name="yunqi-audio")

    def _write(self, value: bytes | str | Path, seconds: int) -> AudioClip:
        data = _read(value)
        ext, mime, duration = _inspect(data, seconds)
        if not os.path.samestat(self._directory, self._dir.lstat()):
            raise ValueError("Audio directory was replaced")
        path = self._dir / f"yunqi-{uuid4().hex}.{ext}"
        created = None
        try:
            with path.open("xb") as target:
                created = os.fstat(target.fileno())
                target.write(data)
            stamp = path.lstat()
            if not os.path.samestat(created, stamp) or stamp.st_size != len(data):
                raise OSError("Audio copy was replaced or truncated")
            return AudioClip(path, duration, mime, stamp)
        except OSError:
            # A failed exclusive open must never remove a pre-existing file.
            with suppress(OSError):
                if created is not None and os.path.samestat(created, path.lstat()):
                    path.unlink()
            raise

    def _settled(self, task: asyncio.Task[AudioClip]) -> None:
        self._pending.discard(task)
        self._gate.release()
        if not task.cancelled() and task.exception() is None:
            # A cancelled caller may never receive the copy made by its worker.
            self._clips.setdefault(task.result(), time.monotonic() + _GRACE)

    async def prepare(
        self, value: bytes | str | Path, *, maximum_seconds: int
    ) -> AudioClip:
        """Validate a local provider result and reserve an independent delivery copy.

        Args:
            value: Encoded audio bytes or an absolute local provider path.
            maximum_seconds: Maximum permitted playback duration for this turn.

        Returns:
            The lease to release once submission or preview has finished.

        Raises:
            ValueError: The input is unsupported, too large or outside the duration limit.
            RuntimeError: The service is closed or local storage is at capacity.
        """
        if type(maximum_seconds) is not int or not 1 <= maximum_seconds <= 600:
            raise ValueError("Invalid playback duration limit")
        owner = self._cleaner
        await self._gate.acquire()
        used = sum(clip._stamp.st_size for clip in self._clips)
        if (
            owner is None
            or owner is not self._cleaner
            or self._stop.is_set()
            or used + (len(self._pending) + 1) * _MAX_BYTES > _MAX_TOTAL
            or len(self._clips) + len(self._pending) >= 128
        ):
            self._gate.release()
            raise RuntimeError("Audio storage is unavailable")
        task = asyncio.create_task(asyncio.to_thread(self._write, value, maximum_seconds))
        self._pending.add(task)
        task.add_done_callback(self._settled)
        try:
            clip = await asyncio.shield(task)
        except (OSError, RuntimeError, ImportError) as exc:
            raise ValueError("Unable to read audio") from exc
        if self._stop.is_set() or owner is not self._cleaner:
            raise RuntimeError("Audio storage is closing")
        self._clips[clip] = float("inf")
        return clip

    async def preview(self, clip: AudioClip) -> bytes:
        """Read the unchanged bytes of a currently held preview.

        Args:
            clip: A live lease from this instance.

        Returns:
            Encoded audio for a response with the clip's MIME type.

        Raises:
            ValueError: The lease was released or the underlying file was replaced.
        """
        if self._clips.get(clip) != float("inf"):
            raise ValueError("Audio preview is no longer active")
        return await asyncio.to_thread(_read, clip.path, clip._stamp)

    async def release(self, clip: AudioClip) -> None:
        """Allow adapters time to read a submitted file before expiring its lease.

        Args:
            clip: Lease returned by this instance. Repeated releases have no effect.
        """
        if self._clips.get(clip) == float("inf"):
            self._clips[clip] = time.monotonic() + _GRACE

    def _remove(self, clips: list[AudioClip]) -> list[AudioClip]:
        removed = []
        for clip in clips:
            try:
                if os.path.samestat(self._directory, self._dir.lstat()) and _same(
                    clip._stamp, clip.path.lstat()
                ):
                    clip.path.unlink()
            except FileNotFoundError:
                pass
            except OSError:
                continue
            removed.append(clip)
        return removed

    async def _sweep(self) -> None:
        while not self._stop.is_set():
            try:
                await asyncio.wait_for(self._stop.wait(), 15)
            except TimeoutError:
                now = time.monotonic()
                due = [clip for clip, deadline in self._clips.items() if deadline <= now]
                if due:
                    for clip in await asyncio.to_thread(self._remove, due):
                        self._clips.pop(clip, None)

    async def close(self) -> None:
        """Drain outstanding writes and reclaim only unchanged copies from this run."""
        async with self._lifecycle:
            self._stop.set()
            if self._cleaner is not None:
                await asyncio.shield(self._cleaner)
                if self._pending:
                    await asyncio.shield(
                        asyncio.gather(*self._pending, return_exceptions=True)
                    )
                await asyncio.to_thread(self._remove, list(self._clips))
                self._clips.clear()
                self._cleaner = None
