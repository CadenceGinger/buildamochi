"""Talking Mochi host: the same JSON messages in Pyodide and in the native tests."""

from __future__ import annotations

import base64
import io
import json
import os
import tempfile
import zipfile
from typing import Any

import numpy as np

from .brain import TalkBrain
from .senses import EAR_WIDTH, SPEC
from .voice import logmel, synth

__all__ = ["Host"]


class Host:
    def __init__(self) -> None:
        self.creature: TalkBrain | None = None

    def handle(self, message: dict[str, Any]) -> dict[str, Any]:
        op = message.get("op")
        method = getattr(self, "op_" + str(op), None)
        if method is None:
            raise ValueError(f"unknown op {op!r}")
        if op != "boot" and self.creature is None:
            raise RuntimeError("boot first")
        return method(message)

    def handle_json(self, text: str) -> str:
        try:
            return json.dumps(self.handle(json.loads(text)))
        except Exception as error:  # noqa: BLE001
            return json.dumps({"error": f"{type(error).__name__}: {error}"})

    def op_boot(self, message: dict[str, Any]) -> dict[str, Any]:
        data = self._payload(message)
        if data is not None:
            self.creature = load_bytes(data)
            loaded = True
        else:
            self.creature = TalkBrain(seed=int(message.get("seed", 7)))
            loaded = False
        return {"report": self.creature.report(), "loaded": loaded, "spec": SPEC}

    def op_load(self, message: dict[str, Any]) -> dict[str, Any]:
        data = self._payload(message)
        if data is None:
            raise ValueError("load needs a path or bytes")
        self.creature = load_bytes(data)
        return {"report": self.creature.report()}

    def op_save(self, message: dict[str, Any]) -> dict[str, Any]:
        assert self.creature is not None
        data = save_bytes(self.creature)
        if message.get("path"):
            with open(message["path"], "wb") as stream:
                stream.write(data)
            return {"bytes": len(data), "path": message["path"]}
        return {"bytes": len(data), "npz": base64.b64encode(data).decode("ascii")}

    def op_live(self, message: dict[str, Any]) -> dict[str, Any]:
        assert self.creature is not None
        senses = {}
        if message.get("asked") is not None:
            senses["asked"] = message["asked"]
        if message.get("ear") is not None:
            senses["ear"] = message["ear"]
        reward = message.get("reward")
        if isinstance(reward, list):
            reward = reward[0]
        out = self.creature.live(message["obs"][0] if isinstance(message.get("obs"), list) else message["obs"],
                                 None if reward is None else float(reward), **senses)
        out["report"] = {"records": self.creature.record_count(), "clips": len(self.creature.clips)}
        return out

    def op_tick(self, message: dict[str, Any]) -> dict[str, Any]:
        """Classic tick shape so a mistaken caller still gets a body action."""
        return self.op_live(message)

    def op_hear(self, message: dict[str, Any]) -> dict[str, Any]:
        assert self.creature is not None
        frames = message.get("frames")
        pcm = message.get("pcm")
        if frames is None and pcm is not None:
            frames = logmel(pcm)
        if frames is None and message.get("text"):
            pcm = synth(str(message["text"]))
            frames = logmel(pcm)
        heard = self.creature.hear(frames, label=str(message.get("label") or message.get("text") or ""),
                                   pcm=pcm, question=bool(message.get("question")))
        spoken = None
        if message.get("speak", True) and message.get("obs") is not None and not heard.get("question"):
            spoken = self.creature.speak(message["obs"][0] if isinstance(message["obs"], list) else message["obs"])
            spoken["pcm"] = self._pcm_of(spoken.get("clip"))
        return {"heard": heard, "spoke": spoken, "clips": self._clip_index()}

    def op_speak(self, message: dict[str, Any]) -> dict[str, Any]:
        assert self.creature is not None
        spoken = self.creature.speak(message["obs"][0] if isinstance(message.get("obs"), list) else message["obs"])
        spoken["pcm"] = self._pcm_of(spoken.get("clip"))
        return spoken

    def op_pay(self, message: dict[str, Any]) -> dict[str, Any]:
        assert self.creature is not None
        room = message["obs"][0] if isinstance(message.get("obs"), list) else message["obs"]
        return self.creature.pay(room, float(message.get("amount", 1.0)))

    def op_teach(self, message: dict[str, Any]) -> dict[str, Any]:
        assert self.creature is not None
        frames = message.get("frames")
        pcm = message.get("pcm")
        text = message.get("text")
        if frames is None and pcm is not None:
            frames = logmel(pcm)
        if frames is None and text:
            pcm = synth(str(text))
            frames = logmel(pcm)
        room = message["obs"][0] if isinstance(message.get("obs"), list) else message["obs"]
        taught = self.creature.teach(room, frames, label=str(message.get("label") or text or ""),
                                     pcm=pcm, question_frames=message.get("asked"),
                                     pay=bool(message.get("pay", False)))
        if taught.get("spoke"):
            taught["spoke"]["pcm"] = self._pcm_of(taught["spoke"].get("clip"))
        taught["clips"] = self._clip_index()
        return taught

    def op_clips(self, message: dict[str, Any]) -> dict[str, Any]:
        assert self.creature is not None
        clip_id = message.get("id")
        if clip_id:
            return {"pcm": self._pcm_of(clip_id), "id": clip_id}
        return {"clips": self._clip_index()}

    def op_report(self, message: dict[str, Any]) -> dict[str, Any]:
        assert self.creature is not None
        return {"report": self.creature.report()}

    def op_atlas(self, message: dict[str, Any]) -> dict[str, Any]:
        assert self.creature is not None
        brain = self.creature.brain
        n = int(brain.connectome.n)
        return {"atlas": {"neurons": n, "synapses": int(brain.connectome.synapses), "nodes": [], "edges": []},
                "neurons": n, "synapses": int(brain.connectome.synapses)}

    def op_sleep(self, message: dict[str, Any]) -> dict[str, Any]:
        return {"held": {}}

    def op_probe(self, message: dict[str, Any]) -> dict[str, Any]:
        return {"answers": [{"qualified": True, "policy": [], "action": 0}]}

    def op_recall(self, message: dict[str, Any]) -> dict[str, Any]:
        return {"outcome": {"lasting": [[0.0] * 17], "fresh": [[0.0] * 17]}}

    @staticmethod
    def _payload(message: dict[str, Any]) -> bytes | None:
        if message.get("path"):
            with open(message["path"], "rb") as stream:
                return stream.read()
        if message.get("npz"):
            return base64.b64decode(message["npz"])
        return None

    def _clip_index(self) -> list[dict[str, Any]]:
        assert self.creature is not None
        return [{"id": clip["id"], "label": clip["label"], "question": bool(clip.get("question")),
                 "has_pcm": clip.get("pcm") is not None} for clip in self.creature.clips]

    def _pcm_of(self, clip_id: str | None) -> list[float] | None:
        if not clip_id or self.creature is None:
            return None
        for clip in self.creature.clips:
            if clip["id"] == clip_id and clip.get("pcm") is not None:
                return np.asarray(clip["pcm"], dtype=np.float32).reshape(-1).tolist()
        return None


def save_bytes(creature: TalkBrain) -> bytes:
    handle, path = tempfile.mkstemp(suffix=".npz")
    os.close(handle)
    try:
        creature.brain.save(path)
        with open(path, "rb") as stream:
            brain = stream.read()
    finally:
        os.unlink(path)
    clips = io.BytesIO()
    arrays: dict[str, Any] = {}
    meta_clips = []
    for i, clip in enumerate(creature.clips):
        arrays[f"code_{i}"] = np.asarray(clip["code"], dtype=np.float64)
        if clip.get("pcm") is not None:
            arrays[f"pcm_{i}"] = np.asarray(clip["pcm"], dtype=np.float32)
        meta_clips.append({"id": clip["id"], "label": clip["label"], "question": bool(clip.get("question")),
                           "has_pcm": clip.get("pcm") is not None})
    np.savez(clips, **arrays)
    meta = {
        "format": "mochi-talk-life/1",
        "seed": creature.seed,
        "clips": meta_clips,
        "asked": creature.asked.reshape(-1).tolist(),
        "ear": creature.ear.reshape(-1).tolist(),
    }
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_STORED) as archive:
        archive.writestr("life.json", json.dumps(meta))
        archive.writestr("brain.npz", brain)
        archive.writestr("clips.npz", clips.getvalue())
    return out.getvalue()


def load_bytes(data: bytes) -> TalkBrain:
    from cadence import Brain

    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        meta = json.loads(archive.read("life.json"))
        if meta.get("format") != "mochi-talk-life/1":
            raise ValueError("not a mochi-talk-life/1 file")
        brain_bytes = archive.read("brain.npz")
        clip_bytes = archive.read("clips.npz")
    handle, path = tempfile.mkstemp(suffix=".npz")
    os.close(handle)
    try:
        with open(path, "wb") as stream:
            stream.write(brain_bytes)
        brain = Brain.load(path)
    finally:
        os.unlink(path)
    creature = TalkBrain(brain=brain, seed=int(meta.get("seed", 7)))
    with np.load(io.BytesIO(clip_bytes)) as stored:
        for i, info in enumerate(meta.get("clips") or []):
            clip = {
                "id": info["id"],
                "label": info["label"],
                "question": bool(info.get("question")),
                "code": np.asarray(stored[f"code_{i}"], dtype=np.float64),
                "pcm": np.asarray(stored[f"pcm_{i}"], dtype=np.float32) if info.get("has_pcm") and f"pcm_{i}" in stored.files else None,
            }
            creature.clips.append(clip)
    if "asked" in meta:
        creature.asked = np.asarray(meta["asked"], dtype=np.float64).reshape(1, EAR_WIDTH)
    if "ear" in meta:
        creature.ear = np.asarray(meta["ear"], dtype=np.float64).reshape(1, EAR_WIDTH)
    return creature
