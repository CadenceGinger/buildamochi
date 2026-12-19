"""Talking Mochi: one-shot teaching, recall, and a saved life that continues."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest

cadence = pytest.importorskip("cadence")
if cadence.__version__ != "0.110.1":
    pytest.skip("Talking Mochi tests need cadence-net 0.110.1", allow_module_level=True)

from talking.brain import TalkBrain
from talking.host import Host, load_bytes, save_bytes
from talking.school import LESSONS, _room_vector, context, frames_of
from talking.senses import zeros
from talking.voice import logmel, synth

ROOT = Path(__file__).resolve().parent.parent
PACK = ROOT / "web" / "brains" / "mochi-talk-0.110.1"


def banana_room():
    obs = zeros()
    obs["smell"][0, 9] = 0.7
    obs["vision.hue"][0, 48] = 0.95
    return _room_vector(obs)


def test_one_shot_teach_recall_and_reload():
    creature = TalkBrain(seed=7)
    room = banana_room()
    question = frames_of("what is this")
    frames = logmel(synth("banana"))
    before = creature.speak(room)
    taught = creature.teach(room, frames, label="banana", pcm=synth("banana"), question_frames=question, pay=True)
    after = creature.speak(room)
    assert taught["paid"]["records"] >= 1
    assert after["label"] == "banana"
    assert after["score"] > 0.9
    restored = load_bytes(save_bytes(creature))
    restored.asked = restored.observe(room, asked=question)["asked"]
    again = restored.speak(room)
    assert again["label"] == "banana"
    assert again["score"] > 0.9
    assert before["label"] != "banana"


def test_school_cookie_still_answers_after_a_new_word():
    host = Host()
    host.handle({"op": "boot"})
    cookie = _room_vector(context(LESSONS[0]))
    question = frames_of("what is this")
    host.creature.asked = host.creature.observe(cookie, asked=question)["asked"]
    host.creature.teach(cookie, logmel(synth("cookie")), label="cookie", pcm=synth("cookie"),
                        question_frames=question, pay=True)
    host.creature.teach(banana_room(), logmel(synth("banana")), label="banana", pcm=synth("banana"),
                        question_frames=question, pay=True)
    host.creature.asked = host.creature.observe(cookie, asked=question)["asked"]
    said = host.creature.speak(cookie)
    assert said["label"] == "cookie"


def test_pack_manifest_is_talking_mode():
    if not (PACK / "manifest.json").exists():
        pytest.skip("talk pack has not been built")
    manifest = json.loads((PACK / "manifest.json").read_text())
    assert manifest["mode"] == "talk"
    assert manifest["cadence"] == "0.110.1"
    assert manifest["kernel_sha256"].startswith("391527b2")
    index = json.loads((ROOT / "web" / "brains" / "index.json").read_text())
    assert index["default"] == "mochi-0.103.0-a"
    talk = next(pack for pack in index["packs"] if pack["id"] == "mochi-talk-0.110.1")
    assert talk["mode"] == "talk"
    classic = [pack for pack in index["packs"] if pack["id"].startswith("mochi-0.103")]
    assert classic and all(pack.get("mode") != "talk" for pack in classic)
