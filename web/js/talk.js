// Talking Mochi: the same room, a separate Cadence 0.110.1 bound-record pack, and its own save.

import { World, DT, TICK_STEPS, ROOM } from "./world.js?v=9";
import { sense } from "./senses.js?v=10";
import { A, SPEC } from "./spec.js";
import { drawRoom } from "./render.js?v=11";
import { BrainLink, brainIndex } from "./brainlink.js";
import { Sound } from "./audio.js";
import { saveTalkLife, loadTalkLife, forgetTalkLife } from "./storage.js?v=2";
import { RATE, logMel, resample, makeVad, decodeWav, StreamResampler } from "./speech_front.js";

const $ = id => document.getElementById(id);
const canvas = $("room"), ctx = canvas.getContext("2d");
const VERSION = "mochi-talk/1";
const PACK = "mochi-talk-0.110.1";
const sound = new Sound();
const observation = new Float32Array(SPEC.inputs);
const view = { time: 0, emotes: [], look: [0, 0], alert: 0, blink: false, showSenses: false, rearrange: false, hideHand: false };

let world = new World({ seed: (Date.now() % 100000) + 1, tod: 0.02, daySeconds: 180, autoCare: true });
let brain = null, ready = false, inFlight = false, ticks = 0, latency = 0, paused = false;
let steps = TICK_STEPS, bank = 0, last = performance.now();
let page = { name: "Mochi", pack: PACK, heard: "", said: "", reward: "waiting" };
let pointer = { x: 480, y: 300, inside: false, down: false };
let askedFrames = null, earFrames = null, lastHeard = null;
const clips = new Map();

function toast(text) {
  const el = $("toast");
  el.textContent = text; el.classList.add("show");
  clearTimeout(toast.timer); toast.timer = setTimeout(() => el.classList.remove("show"), 2400);
}
function bootStatus(text, share) {
  $("bootText").textContent = text;
  if (share !== undefined) $("bootBar").style.width = `${Math.round(share * 100)}%`;
}
function setCoach(text) { $("coach").textContent = text; }
function chip(text) {
  const el = $("heardChip");
  el.hidden = !text; el.textContent = text || "";
}
function renderClips(list) {
  const book = $("clipBook");
  if (!list || !list.length) { book.textContent = "none yet"; return; }
  book.replaceChildren(...list.map(clip => {
    const span = document.createElement("span");
    span.textContent = clip.question ? `? ${clip.label}` : clip.label;
    return span;
  }));
}

function framesOf(audio) {
  return logMel(audio).map(row => Array.from(row));
}

async function playPcm(pcm, pitch = 1.38) {
  if (!pcm || !pcm.length) return;
  sound.enable(true);
  $("sound").textContent = "🔊";
  const ctxAudio = sound.ctx;
  const buffer = ctxAudio.createBuffer(1, pcm.length, RATE);
  buffer.getChannelData(0).set(Float32Array.from(pcm));
  const src = ctxAudio.createBufferSource();
  src.buffer = buffer;
  src.playbackRate.value = pitch;
  src.connect(sound.master);
  src.start();
}

async function playClip(id, fallbackLabel) {
  if (id) {
    const packed = await brain.call({ op: "clips", id });
    if (packed.pcm) { await playPcm(packed.pcm); return; }
  }
  if (fallbackLabel && clips.has(fallbackLabel)) {
    await playPcm(clips.get(fallbackLabel));
  }
}

function roomObs() {
  sense(world, observation);
  return [Array.from(observation, v => Math.round(v * 1e4) / 1e4)];
}

async function snapshot() {
  const saved = await brain.call({ op: "save" });
  return {
    version: VERSION, pack: PACK, at: Date.now(),
    world: world.snapshot(),
    page: { name: page.name, heard: page.heard, said: page.said },
    brain: saved.bytes,
  };
}
async function save(announce) {
  if (!ready) return;
  try {
    await saveTalkLife(await snapshot());
    $("saved").textContent = `saved ${new Date().toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })}`;
    if (announce) toast("Talking Mochi saved in this browser");
  } catch (error) {
    console.error(error);
    $("saved").textContent = "not saved";
  }
}

async function hearUtterance(audio, label = "", question = false) {
  const frames = framesOf(audio);
  const result = await brain.call({
    op: "hear", frames, pcm: Array.from(audio), label, question, obs: roomObs(), speak: true,
  });
  lastHeard = result.heard;
  page.heard = result.heard.label || label || "a sound";
  $("heardOut").textContent = `${page.heard}${result.heard.known ? "" : " (new)"}`;
  chip(`👂 “${page.heard}”`);
  if (result.heard.question) askedFrames = frames;
  else earFrames = frames;
  if (result.spoke) {
    page.said = result.spoke.label || "a sound";
    $("saidOut").textContent = `${page.said} · ${result.spoke.from || "?"}`;
    chip(`🗣 Mochi: “${page.said}”`);
    await playClip(result.spoke.clip, result.spoke.label);
    setCoach(result.spoke.from === "said"
      ? "Mochi answered from a paid memory. Teach a new word the same way: say it, then Good."
      : "If that was right, press Good or give a treat. If not, say the word again.");
  }
  renderClips(result.clips);
  return result;
}

async function boot() {
  $("name").value = page.name;
  try {
    const index = await brainIndex();
    const pack = index.packs.find(entry => entry.id === PACK);
    if (!pack) throw new Error("the Talking Mochi pack is not installed");
    let saved = null;
    try { saved = await loadTalkLife(); } catch (error) { console.warn(error); }
    if (saved && saved.version !== VERSION) saved = null;
    brain = new BrainLink(stage => bootStatus(stage, 0.55));
    const manifest = await brain.start(PACK, pack.url, { wasm: new URLSearchParams(location.search).get("wasm") !== "0" });
    page.pack = PACK;
    let report;
    if (saved) {
      bootStatus(`waking ${saved.page.name}`, 0.8);
      report = await brain.call({ op: "boot", bytes: saved.brain.slice(0) });
      world = World.restore(saved.world);
      page.name = saved.page.name || "Mochi";
      $("name").value = page.name;
    } else {
      bootStatus("waking a schooled Talking Mochi", 0.8);
      const bytes = await (await fetch(brain.asset(manifest.life))).arrayBuffer();
      report = await brain.call({ op: "boot", bytes }, [bytes]);
      world.spawnToy("ball", 300, 420);
    }
    const clipList = await (await fetch(brain.asset(manifest.clips || "clips.json"))).json();
    for (const clip of clipList) {
      const wav = decodeWav(new Uint8Array(await (await fetch(brain.asset(clip.file))).arrayBuffer()));
      clips.set(clip.label, wav.audio);
      await brain.call({ op: "hear", frames: framesOf(wav.audio), pcm: Array.from(wav.audio), label: clip.label, question: !!clip.question, speak: false, obs: roomObs() });
    }
    const listed = await brain.call({ op: "clips" });
    renderClips(listed.clips);
    const wasm = brain.wasm || {};
    $("kernelOut").textContent = wasm.loaded
      ? `Cadence ${manifest.cadence} kernel on · ${wasm.bytes} bytes · ${report.report.neurons} neurons`
      : `Cadence ${manifest.cadence} · kernel ${wasm.error || "off"} · ${report.report.neurons} neurons`;
    $("about").textContent = `${manifest.name}: ${report.report.neurons} neurons, ${report.report.records} paid records, ${report.report.clips} clips.`;
    ready = true;
    $("boot").classList.add("done");
    setCoach("Hold a cookie, say “cookie” or type a new word, then press Good.");
  } catch (error) {
    console.error(error);
    bootStatus(`Talking Mochi did not start: ${error.message}`, 1);
  }
}

async function decide() {
  const outcome = world.takeOutcome();
  sense(world, observation);
  const reward = outcome.reward;
  inFlight = true;
  const started = performance.now();
  try {
    const answer = await brain.call({
      op: "live", obs: roomObs(), reward,
      asked: askedFrames, ear: earFrames,
    });
    world.setAction(answer.action[0] ?? A.rest);
    if (reward > 0.4) {
      page.reward = `paid ${reward.toFixed(2)}`;
      $("rewardOut").textContent = page.reward;
    }
  } catch (error) {
    console.error(error);
  }
  inFlight = false;
  latency += 0.1 * (performance.now() - started - latency);
  ticks += 1;
  earFrames = null;
}

function setTool(tool) {
  page.tool = tool;
  for (const button of document.querySelectorAll(".tool")) button.classList.toggle("on", button.dataset.tool === tool);
}
for (const button of document.querySelectorAll(".tool")) button.onclick = () => setTool(button.dataset.tool);
$("addBall").onclick = () => world.spawnToy("ball", 200 + Math.random() * 560, 150 + Math.random() * 300);
$("sound").onclick = () => { sound.enable(!sound.on); $("sound").textContent = sound.on ? "🔊" : "🔈"; };
$("save").onclick = () => save(true);
$("name").oninput = event => { page.name = event.target.value || "Mochi"; };
$("newTalk").onclick = async () => {
  if (!confirm("Hatch a new Talking Mochi? Classic Mochi stays saved.")) return;
  await forgetTalkLife();
  location.reload();
};
$("good").onclick = async () => {
  world.praise(); sound.good();
  const paid = await brain.call({ op: "pay", obs: roomObs(), amount: 1 });
  page.reward = "Good! memory paid";
  $("rewardOut").textContent = page.reward;
  $("about").textContent = `paid records: ${paid.records}`;
  setCoach("Paid. Ask “What is this?” or say the word again and listen.");
  toast("Good! Mochi keeps that telling");
  save(false);
};
$("no").onclick = async () => {
  world.scold(); sound.no();
  await brain.call({ op: "pay", obs: roomObs(), amount: 0 });
  page.reward = "No — that telling was refused";
  $("rewardOut").textContent = page.reward;
};
$("askWhat").onclick = async () => {
  const audio = clips.get("what is this");
  if (!audio) return;
  askedFrames = framesOf(audio);
  await hearUtterance(audio, "what is this", true);
};
$("sayPhrase").onclick = async () => {
  const text = $("phrase").value.trim();
  if (!text) return;
  const known = clips.get(text.toLowerCase());
  if (known) { await hearUtterance(known, text.toLowerCase(), /^(what is this|hello)$/i.test(text)); return; }
  const taught = await brain.call({ op: "teach", text, label: text.toLowerCase(), obs: roomObs(), asked: askedFrames, pay: false });
  page.heard = text.toLowerCase();
  $("heardOut").textContent = `${page.heard} (new)`;
  if (taught.spoke) {
    page.said = taught.spoke.label || text;
    $("saidOut").textContent = page.said;
    await playClip(taught.spoke.clip, taught.spoke.label);
  }
  renderClips(taught.clips);
  setCoach(`Heard “${text}”. Press Good to keep it, then ask again.`);
};

canvas.addEventListener("pointerdown", event => {
  if (!ready) return;
  const rect = canvas.getBoundingClientRect();
  const p = { x: (event.clientX - rect.left) / rect.width * ROOM.w, y: (event.clientY - rect.top) / rect.height * ROOM.h };
  pointer = { ...pointer, ...p, down: true };
  world.moveHand(p.x, p.y, true);
  if (page.tool === "cookie" || page.tool === "fish" || page.tool === "lemon") world.holdTreat(page.tool);
  else if (world.handOver()) world.setPetting(true);
});
canvas.addEventListener("pointerup", () => {
  pointer.down = false;
  if (world.hand.holding) { world.holdNothing(); world.dropTreat(pointer.x, pointer.y, page.tool); }
  world.setPetting(false);
});
canvas.addEventListener("pointermove", event => {
  const rect = canvas.getBoundingClientRect();
  pointer.x = (event.clientX - rect.left) / rect.width * ROOM.w;
  pointer.y = (event.clientY - rect.top) / rect.height * ROOM.h;
  if (ready) world.moveHand(pointer.x, pointer.y, pointer.inside);
});

// microphone: opt-in, same VAD as the classic listener
const mic = { on: false, audio: null, stream: null, vad: null, resampler: null };
$("listenBtn").onclick = async () => {
  if (mic.on) {
    mic.on = false; $("listenBtn").classList.remove("on"); $("listenStatus").textContent = "mic off";
    if (mic.stream) mic.stream.getTracks().forEach(t => t.stop());
    if (mic.audio) mic.audio.close();
    return;
  }
  try {
    const AC = window.AudioContext || window.webkitAudioContext;
    mic.audio = new AC();
    mic.stream = await navigator.mediaDevices.getUserMedia({ audio: true });
    mic.resampler = new StreamResampler(mic.audio.sampleRate, RATE);
    mic.vad = makeVad();
    const source = mic.audio.createMediaStreamSource(mic.stream);
    const node = mic.audio.createScriptProcessor(4096, 1, 1);
    node.onaudioprocess = event => {
      if (!mic.on) return;
      const audio = mic.resampler.push(event.inputBuffer.getChannelData(0));
      for (const utt of mic.vad.push(audio)) hearUtterance(utt);
    };
    source.connect(node); node.connect(mic.audio.destination);
    mic.on = true; $("listenBtn").classList.add("on"); $("listenStatus").textContent = "listening…";
  } catch (error) {
    $("listenStatus").textContent = "mic blocked";
    console.warn(error);
  }
};

function frame(now) {
  const real = Math.min(0.1, (now - last) / 1000); last = now;
  view.time += real;
  if (ready && !paused) {
    bank = Math.min(bank + real, 0.4);
    let guard = 0;
    while (bank >= DT && guard++ < 80) {
      if (steps >= TICK_STEPS) {
        if (inFlight) break;
        steps = 0;
        decide();
      }
      world.step(); steps += 1; bank -= DT;
    }
    world.events.length = 0;
  }
  drawRoom(ctx, world, view);
  $("clock").textContent = `day ${world.day + 1} · ${world.clock()}`;
  $("mood").textContent = world.m.asleep ? "asleep" : "listening";
  requestAnimationFrame(frame);
}

window.talking = {
  get ready() { return ready; },
  get world() { return world; },
  pause(on = true) { paused = !!on; },
  hold(flavor) { world.holdTreat(flavor); },
  get page() { return page; },
  get wasm() { return brain && brain.wasm; },
  get ticks() { return ticks; },
    hearText: async (text, question = false) => {
    const known = clips.get(String(text).toLowerCase());
    if (known) return hearUtterance(known, String(text).toLowerCase(), question);
    if (!askedFrames && clips.has("what is this")) askedFrames = framesOf(clips.get("what is this"));
    const taught = await brain.call({ op: "teach", text, label: String(text).toLowerCase(), obs: roomObs(), asked: askedFrames, pay: false });
    page.heard = String(text).toLowerCase();
    $("heardOut").textContent = `${page.heard} (new)`;
    if (taught.spoke) {
      page.said = taught.spoke.label || page.heard;
      $("saidOut").textContent = `${page.said} · ${taught.spoke.from || "taught"}`;
      await playClip(taught.spoke.clip, taught.spoke.label);
    }
    renderClips(taught.clips);
    setCoach(`Heard “${page.heard}”. Press Good to keep it, then ask again.`);
    return taught;
  },
  pay: () => $("good").click(),
  ask: () => $("askWhat").click(),
  save: () => save(true),
  speak: async () => {
    const spoken = await brain.call({ op: "speak", obs: roomObs() });
    if (spoken.label) {
      page.said = spoken.label;
      $("saidOut").textContent = `${spoken.label} · ${spoken.from || "?"}`;
    }
    return spoken;
  },
  report: async () => brain.call({ op: "report" }),
};

boot();
requestAnimationFrame(frame);
document.addEventListener("visibilitychange", () => { if (document.hidden && ticks > 8) save(false); });
