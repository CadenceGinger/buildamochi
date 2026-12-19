"""Starter sounds and a tiny log-mel front end for Talking Mochi.

School words are synthesised here so the pack stays small: no speech model, no webcam weights.
The page uses the same 16 kHz / 40-band front end as ``web/js/speech_front.js``. A taught
user recording is stored as PCM and played back pitched up, the way the parrot demo mimics.
"""

from __future__ import annotations

import hashlib
import io
import math
import wave
from typing import Any

import numpy as np

RATE = 16000
FRAME = 400
HOP = 160
FFT = 512
MELS = 40


def _seed(text: str) -> int:
    digest = hashlib.sha256(text.strip().lower().encode("utf-8")).digest()
    return int.from_bytes(digest[:8], "little")


def synth(text: str, seconds: float | None = None) -> np.ndarray:
    """A cute, word-specific clip: one pitched syllable per letter, so two words stay apart
    in the ear code. Same text always gives the same clip."""
    key = " ".join(str(text).strip().lower().split()) or "sound"
    rng = np.random.default_rng(_seed(key))
    letters = [ch for ch in key if ch.isalnum()] or ["a"]
    syllable = 0.09
    gap = 0.025
    parts = []
    for i, ch in enumerate(letters):
        n = int(RATE * syllable)
        t = np.arange(n) / RATE
        f0 = 280 + (ord(ch) % 32) * 18 + (i % 3) * 12
        env = np.minimum(1.0, t / 0.012) * np.minimum(1.0, (syllable - t) / 0.02)
        phase = 2 * math.pi * f0 * t
        tone = 0.58 * np.sin(phase) + 0.2 * np.sin(2 * phase) + 0.07 * np.sin(3.01 * phase)
        parts.append((tone * env).astype(np.float64))
        parts.append(np.zeros(int(RATE * gap)))
    pcm = np.concatenate(parts) if parts else synth("a")
    if seconds is not None and pcm.size < int(RATE * seconds):
        pcm = np.pad(pcm, (0, int(RATE * seconds) - pcm.size))
    # a little breath so silence is not digital zero
    pcm = pcm + 0.004 * rng.normal(size=pcm.size)
    peak = float(np.max(np.abs(pcm))) or 1.0
    return np.clip(pcm / peak * 0.9, -1.0, 1.0)


def _hanning(n: int) -> np.ndarray:
    if n == 1:
        return np.ones(1)
    return 0.5 - 0.5 * np.cos(2 * math.pi * np.arange(n) / (n - 1))


def _mel_bank() -> np.ndarray:
    def mel_hz(hz: float) -> float:
        return 2595 * math.log10(1 + hz / 700)

    def hz_mel(m: float) -> float:
        return 700 * (10 ** (m / 2595) - 1)

    bins = FFT // 2 + 1
    freqs = np.arange(bins) * RATE / FFT
    lo, hi = mel_hz(0), mel_hz(RATE / 2)
    edges = np.array([hz_mel(lo + (hi - lo) * i / (MELS + 1)) for i in range(MELS + 2)])
    bank = np.zeros((MELS, bins))
    for m in range(MELS):
        low, mid, high = edges[m], edges[m + 1], edges[m + 2]
        rise = (freqs - low) / max(mid - low, 1e-9)
        fall = (high - freqs) / max(high - mid, 1e-9)
        bank[m] = np.clip(np.minimum(rise, fall), 0, None)
    return bank


_HANN = _hanning(FRAME)
_BANK = _mel_bank()


def logmel(pcm: Any) -> np.ndarray:
    samples = np.asarray(pcm, dtype=np.float64).reshape(-1)
    if samples.size < FRAME:
        samples = np.pad(samples, (0, FRAME - samples.size))
    count = 1 + (samples.size - FRAME) // HOP
    out = np.zeros((count, MELS), dtype=np.float64)
    window = np.zeros(FFT)
    for t in range(count):
        window[:] = 0
        window[:FRAME] = samples[t * HOP:t * HOP + FRAME] * _HANN
        spec = np.fft.rfft(window)
        power = spec.real ** 2 + spec.imag ** 2
        out[t] = np.log(_BANK @ power + 1e-6)
    return out


def wav_bytes(pcm: Any, rate: int = RATE) -> bytes:
    samples = np.clip(np.asarray(pcm, dtype=np.float64).reshape(-1), -1, 1)
    data = (samples * 32767).astype(np.int16)
    buf = io.BytesIO()
    with wave.open(buf, "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(rate)
        handle.writeframes(data.tobytes())
    return buf.getvalue()


def read_wav(data: bytes) -> np.ndarray:
    with wave.open(io.BytesIO(data), "rb") as handle:
        rate = handle.getframerate()
        channels = handle.getnchannels()
        width = handle.getsampwidth()
        frames = handle.readframes(handle.getnframes())
    if width != 2:
        raise ValueError("starter clips are 16-bit WAV")
    pcm = np.frombuffer(frames, dtype=np.int16).astype(np.float64) / 32768.0
    if channels > 1:
        pcm = pcm.reshape(-1, channels).mean(axis=1)
    if rate != RATE:
        n = int(round(pcm.size * RATE / rate))
        x = np.linspace(0, pcm.size - 1, n)
        pcm = np.interp(x, np.arange(pcm.size), pcm)
    return pcm
