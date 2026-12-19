"""Named senses of Talking Mochi: the room sheet, a question, and the ear.

The room senses are the same population codes the classic page already computes. Nothing here
names an object or a lesson's answer: a cookie is sweet smell and a hue, a ball is a moving
colour. The ear and the question are Cadence ``Ear`` codes of log-mel frames.
"""

from __future__ import annotations

from typing import Any

import numpy as np
from cadence.senses import Ear

# Copied from mochi/spec.json so the pack can boot in Pyodide without the classic host tree.
SPEC = {
    "schema": "mochi-spec/1",
    "actions": [
        "rest", "north", "northeast", "east", "southeast", "south", "southwest", "west", "northwest",
        "eat", "sleep", "pounce", "call", "sit", "spin", "jump", "paw",
    ],
    "senses": [
        {"name": "vision.hue", "size": 96, "area": "sight"},
        {"name": "vision.motion", "size": 8, "area": "sight"},
        {"name": "vision.hand", "size": 17, "area": "sight"},
        {"name": "smell", "size": 11, "area": "smell"},
        {"name": "mouth", "size": 4, "area": "smell"},
        {"name": "hearing", "size": 32, "area": "hearing"},
        {"name": "touch", "size": 10, "area": "touch"},
        {"name": "proprio", "size": 4, "area": "touch"},
        {"name": "needs", "size": 15, "area": "insula"},
        {"name": "light", "size": 2, "area": "insula"},
        {"name": "place", "size": 24, "area": "place"},
    ],
    "inputs": 223,
}

EAR = Ear(frames=16, bands=40)
EAR_WIDTH = int(EAR.width)
ROOM_SENSES = [(sense["name"], int(sense["size"])) for sense in SPEC["senses"]]
ROOM_INPUTS = int(SPEC["inputs"])
ACTIONS = list(SPEC["actions"])

# asked and ear sit beside the room sheet; voice is added by Brain.compose(voice="ear").
SENSES: dict[str, int] = {name: size for name, size in ROOM_SENSES}
SENSES["asked"] = EAR_WIDTH
SENSES["ear"] = EAR_WIDTH


def zeros() -> dict[str, np.ndarray]:
    return {name: np.zeros((1, size), dtype=np.float64) for name, size in SENSES.items()}


def from_room(obs: Any) -> dict[str, np.ndarray]:
    """Split a classic 223-vector (or a batch of one) into the named room senses."""
    row = np.asarray(obs, dtype=np.float64).reshape(-1)
    if row.size != ROOM_INPUTS:
        raise ValueError(f"room observation is {ROOM_INPUTS} values, got {row.size}")
    out = zeros()
    at = 0
    for name, size in ROOM_SENSES:
        out[name][0] = row[at:at + size]
        at += size
    return out


def code_frames(frames: Any) -> np.ndarray:
    """Ear code of one utterance, shape (1, EAR_WIDTH). Empty or silent frames read zeros."""
    if frames is None:
        return np.zeros((1, EAR_WIDTH), dtype=np.float64)
    array = np.asarray(frames, dtype=np.float64)
    if array.size == 0:
        return np.zeros((1, EAR_WIDTH), dtype=np.float64)
    if array.ndim == 1 and array.size == EAR_WIDTH:
        out = array.reshape(1, EAR_WIDTH)
        norm = float(np.linalg.norm(out))
        return out / norm if norm > 1e-9 else out
    if array.ndim == 2 and array.shape == (1, EAR_WIDTH):
        norm = float(np.linalg.norm(array))
        return array / norm if norm > 1e-9 else array
    if array.ndim == 1:
        raise ValueError("a flat ear vector must be the ear width")
    return np.asarray(EAR.code(array), dtype=np.float64)


def cosine(a: Any, b: Any) -> float:
    x = np.asarray(a, dtype=np.float64).reshape(-1)
    y = np.asarray(b, dtype=np.float64).reshape(-1)
    nx, ny = float(np.linalg.norm(x)), float(np.linalg.norm(y))
    if nx < 1e-9 or ny < 1e-9:
        return 0.0
    return float(x @ y / (nx * ny))
