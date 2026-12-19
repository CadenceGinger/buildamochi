"""Compose and teach the Talking Mochi bound-record brain.

Cadence 0.110.1 takes ``bound`` as a record count. The recipe is the parrot's:
``voice="ear"``, ``question="asked"``, ``learned_code=256``, ``recall=True``, ``arousal=True``.
A telling writes a record; Good / a treat pays it; the next matching moment says the paid sound.
"""

from __future__ import annotations

from typing import Any

import numpy as np
from cadence import Brain

from .senses import ACTIONS, EAR_WIDTH, SENSES, code_frames, cosine, from_room, zeros

RECORDS = 512
CODE = 256
MODULES = (128,)
SEED = 7
MATCH = 0.93


def compose(seed: int = SEED) -> Brain:
    return Brain.compose(
        senses=SENSES,
        actions=len(ACTIONS),
        modules=MODULES,
        learned_code=CODE,
        bound=RECORDS,
        voice="ear",
        question="asked",
        recall=True,
        arousal=True,
        seed=int(seed),
    )


class TalkBrain:
    """One continuing talking brain plus the clips its ear codes stand for."""

    def __init__(self, brain: Brain | None = None, seed: int = SEED) -> None:
        self.brain = brain if brain is not None else compose(seed)
        self.seed = int(seed)
        self.clips: list[dict[str, Any]] = []
        self.last_said: dict[str, Any] | None = None
        self.last_heard: dict[str, Any] | None = None
        self.asked = np.zeros((1, EAR_WIDTH), dtype=np.float64)
        self.ear = np.zeros((1, EAR_WIDTH), dtype=np.float64)
        self.voice = np.zeros((1, EAR_WIDTH), dtype=np.float64)

    def observe(self, room: Any, *, asked: Any = None, ear: Any = None, voice: Any = None,
                clear_ear: bool = False) -> dict[str, np.ndarray]:
        obs = from_room(room) if not isinstance(room, dict) else {**zeros(), **{k: np.asarray(v, dtype=np.float64).reshape(1, -1) for k, v in room.items() if k in SENSES}}
        if asked is not None:
            self.asked = code_frames(asked)
        if clear_ear:
            self.ear = np.zeros((1, EAR_WIDTH), dtype=np.float64)
        elif ear is not None:
            self.ear = code_frames(ear)
        if voice is not None:
            self.voice = code_frames(voice)
        obs["asked"] = self.asked
        obs["ear"] = self.ear
        if np.any(self.voice):
            obs["voice"] = self.voice
        return obs

    def live(self, room: Any, reward: float | None = None, **senses: Any) -> dict[str, Any]:
        obs = self.observe(room, **senses)
        kwargs: dict[str, Any] = {}
        if reward is not None:
            kwargs["reward"] = [float(reward)]
        action = np.asarray(self.brain.live(obs, **kwargs)).reshape(-1)
        if reward is not None:
            self.voice = np.zeros((1, EAR_WIDTH), dtype=np.float64)
            self.ear = np.zeros((1, EAR_WIDTH), dtype=np.float64)
        return {"action": [int(action[0])], "mode": "live"}

    def hear(self, frames: Any, *, label: str = "", pcm: Any = None, question: bool = False) -> dict[str, Any]:
        code = code_frames(frames)
        match = self.match(code)
        known = bool(match and match["score"] >= MATCH)
        if known:
            clip_id, clip_label = match["id"], match["label"] or label
            self._touch(clip_id, pcm)
            question = bool(question or match.get("question"))
        else:
            clip_id = f"clip-{len(self.clips) + 1}"
            clip_label = label or f"sound {len(self.clips) + 1}"
            self.clips.append({
                "id": clip_id, "label": clip_label, "code": code,
                "pcm": None if pcm is None else np.asarray(pcm, dtype=np.float32).reshape(-1),
                "question": bool(question),
            })
        heard = {"id": clip_id, "label": clip_label, "score": 1.0 if not match else float(match["score"]),
                 "known": known, "question": bool(question)}
        self.last_heard = heard
        if heard["question"]:
            self.asked = code
            self.ear = np.zeros((1, EAR_WIDTH), dtype=np.float64)
        else:
            self.ear = code
        return heard

    def speak(self, room: Any, *, hear_self: bool = True) -> dict[str, Any]:
        obs = self.observe(room)
        obs.pop("voice", None)
        said = np.asarray(self.brain.say(obs), dtype=np.float64)
        source = list(self.brain.bound.said_from or []) if getattr(self.brain, "bound", None) is not None else []
        match = self.match(said)
        self.voice = said
        payload = {
            "code": said.reshape(-1).tolist(),
            "from": source[0] if source else None,
            "clip": None if match is None or match["score"] < MATCH else match["id"],
            "label": None if match is None or match["score"] < MATCH else match["label"],
            "score": 0.0 if match is None else float(match["score"]),
        }
        self.last_said = payload
        if hear_self:
            self.brain.live({**obs, "voice": said})
        return payload

    def pay(self, room: Any, amount: float = 1.0) -> dict[str, Any]:
        obs = self.observe(room, clear_ear=True)
        obs.pop("voice", None)
        self.brain.live(obs, reward=[float(amount)])
        self.voice = np.zeros((1, EAR_WIDTH), dtype=np.float64)
        return {"paid": float(amount), "records": self.record_count()}

    def teach(self, room: Any, frames: Any, *, label: str = "", pcm: Any = None,
              question_frames: Any = None, pay: bool = True) -> dict[str, Any]:
        """One telling: the sound is heard with the room, said back, and optionally paid."""
        if question_frames is not None:
            self.asked = code_frames(question_frames)
        heard = self.hear(frames, label=label, pcm=pcm, question=False)
        code = code_frames(frames)
        # The documented bound-record lesson: the asked moment carries the said sound.
        obs = self.observe(room, ear=code, voice=code)
        self.brain.live(obs)
        spoken = {"code": code.reshape(-1).tolist(), "from": "taught", "clip": heard["id"],
                  "label": heard["label"], "score": 1.0}
        self.last_said = spoken
        self.voice = code
        paid = self.pay(room, 1.0) if pay else None
        asked = None
        if pay:
            asked = self.speak(room)
        return {"heard": heard, "spoke": asked or spoken, "paid": paid}

    def match(self, code: Any) -> dict[str, Any] | None:
        best = None
        for clip in self.clips:
            score = cosine(code, clip["code"])
            if best is None or score > best["score"]:
                best = {"id": clip["id"], "label": clip["label"], "score": score,
                        "question": clip.get("question", False)}
        return best

    def record_count(self) -> int:
        bound = getattr(self.brain, "bound", None)
        if bound is None:
            return 0
        paid = getattr(bound, "paid", None)
        return 0 if paid is None else int(np.count_nonzero(np.asarray(paid) > 0))

    def report(self) -> dict[str, Any]:
        desc = self.brain.describe()
        layout = desc.get("layout") or {}
        return {
            "neurons": int(layout.get("neurons") or self.brain.connectome.n),
            "synapses": int(layout.get("synapses") or self.brain.connectome.synapses),
            "regions": {name: len(members) for name, members in self.brain.connectome.populations.items() if "/" not in name},
            "records": self.record_count(),
            "clips": len(self.clips),
            "cadence": __import__("cadence").__version__,
            "genes": {"bound": RECORDS, "learned_code": CODE, "voice": "ear", "question": "asked",
                      "recall": True, "arousal": True, "modules": list(MODULES)},
        }

    def _touch(self, clip_id: str, pcm: Any) -> None:
        if pcm is None:
            return
        for clip in self.clips:
            if clip["id"] == clip_id and clip.get("pcm") is None:
                clip["pcm"] = np.asarray(pcm, dtype=np.float32).reshape(-1)
                return
