"""School Talking Mochi: bind starter room words, then leave one-shot teaching to the visit.

The school is disclosed privileged structure, like the classic mother. It never runs on the
page. Each lesson holds a room-like sense pattern, plays a starter sound, lets the brain say
that sound, and pays the record. After school, a new word in a new context is one telling.
"""

from __future__ import annotations

from typing import Any

import numpy as np

from .brain import TalkBrain
from .senses import code_frames, zeros
from .voice import logmel, synth

# Room-like patterns: smell quality and hue, never an object name.
LESSONS: list[dict[str, Any]] = [
    {"word": "cookie", "smell": 9, "hue": 2, "question": "what is this"},
    {"word": "fish", "smell": 8, "hue": 4, "question": "what is this"},
    {"word": "lemon", "smell": 10, "hue": 2, "question": "what is this"},
    {"word": "ball", "motion": 2, "hue": 0, "question": "what is this"},
    {"word": "bed", "touch": 8, "question": "what is this"},
    {"word": "bowl", "place": 3, "touch": 7, "question": "what is this"},
    {"word": "hello", "imitate": True},
    {"word": "good", "imitate": True},
    {"word": "sit", "imitate": True},
]

QUESTIONS = ("what is this", "hello")


def context(lesson: dict[str, Any]) -> dict[str, np.ndarray]:
    obs = zeros()
    if "smell" in lesson:
        obs["smell"][0, int(lesson["smell"])] = 1.0
        obs["smell"][0, 0] = 0.4
    if "hue" in lesson:
        hue = int(lesson["hue"])
        obs["vision.hue"][0, hue * 16] = 0.9
    if "motion" in lesson:
        obs["vision.motion"][0, int(lesson["motion"])] = 0.8
    if "touch" in lesson:
        obs["touch"][0, int(lesson["touch"])] = 1.0
    if "place" in lesson:
        obs["place"][0, int(lesson["place"])] = 1.0
    return obs


def frames_of(word: str) -> np.ndarray:
    return logmel(synth(word))


def school(seed: int = 7, rounds: int = 2) -> tuple[TalkBrain, dict[str, Any]]:
    creature = TalkBrain(seed=seed)
    clips: dict[str, Any] = {}
    for question in QUESTIONS:
        pcm = synth(question)
        frames = logmel(pcm)
        heard = creature.hear(frames, label=question, pcm=pcm, question=True)
        clips[question] = {"id": heard["id"], "label": question, "question": True, "pcm": pcm, "frames": frames}

    taught = []
    for lesson in LESSONS:
        word = lesson["word"]
        pcm = synth(word)
        frames = logmel(pcm)
        clips[word] = {"label": word, "question": False, "pcm": pcm, "frames": frames}
        room = context(lesson)
        vec = _room_vector(room)
        q = None if lesson.get("imitate") else frames_of(lesson["question"])
        for _ in range(rounds):
            if lesson.get("imitate"):
                creature.asked[:] = 0
                creature.hear(frames, label=word, pcm=pcm, question=False)
                obs = creature.observe(vec, ear=frames, voice=frames)
                creature.brain.live(obs)
                creature.pay(vec, 1.0)
            else:
                creature.teach(vec, frames, label=word, pcm=pcm, question_frames=q, pay=True)
        if q is not None:
            creature.asked = code_frames(q)
        else:
            creature.asked[:] = 0
            creature.ear = creature.observe(vec, ear=frames)["ear"]
        said = creature.speak(vec)
        taught.append({"word": word, "from": said["from"], "label": said["label"], "score": said["score"]})

    receipt = {
        "seed": seed,
        "rounds": rounds,
        "lessons": taught,
        "clips": sorted(clips),
        "report": creature.report(),
        "right": sum(1 for row in taught if row["label"] == row["word"]),
        "of": len(taught),
    }
    return creature, {"clips": clips, "receipt": receipt}


def _room_vector(named: dict[str, np.ndarray]) -> np.ndarray:
    from .senses import ROOM_SENSES

    parts = [named[name][0] for name, _ in ROOM_SENSES]
    return np.concatenate(parts)
