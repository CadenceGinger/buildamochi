"""School a Talking Mochi brain and write its pack beside the classic packs.

  python tools/school_talk.py
  python tools/school_talk.py --rounds 2 --seed 7

The default pack stays the classic 0.103.0 brain. This tool never edits a published pack.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BRAINS = ROOT / "web" / "brains"
PACK_ID = "mochi-talk-0.110.1"
WHEEL = ROOT / "web" / "vendor" / "cadence_net-0.110.1-py3-none-any.whl"
KERNEL_SRC = Path("/tmp/cadence-110-assets/cadence_kernel.wasm")
SOURCES = ["__init__.py", "senses.py", "voice.py", "brain.py", "school.py", "host.py"]


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write_index() -> dict:
    index_path = BRAINS / "index.json"
    index = json.loads(index_path.read_text()) if index_path.exists() else {"default": "mochi-0.103.0-a", "packs": []}
    previous = [pack["id"] for pack in index.get("packs", []) if pack.get("id") != PACK_ID]
    packs = []
    seen = set()
    for pack_id in previous + [PACK_ID]:
        manifest_path = BRAINS / pack_id / "manifest.json"
        if not manifest_path.exists() or pack_id in seen:
            continue
        manifest = json.loads(manifest_path.read_text())
        entry = {key: manifest[key] for key in ("id", "name", "cadence", "created", "neurons", "synapses", "raised")}
        if manifest.get("mode"):
            entry["mode"] = manifest["mode"]
        packs.append(entry)
        seen.add(pack_id)
    for manifest_path in sorted(BRAINS.glob("*/manifest.json")):
        pack_id = manifest_path.parent.name
        if pack_id in seen:
            continue
        manifest = json.loads(manifest_path.read_text())
        entry = {key: manifest[key] for key in ("id", "name", "cadence", "created", "neurons", "synapses", "raised")}
        if manifest.get("mode"):
            entry["mode"] = manifest["mode"]
        packs.append(entry)
    index["packs"] = packs
    index["default"] = "mochi-0.103.0-a"
    index_path.write_text(json.dumps(index, indent=1) + "\n")
    return index


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--seed", type=int, default=7)
    parser.add_argument("--rounds", type=int, default=2)
    parser.add_argument("--wheel", default="")
    parser.add_argument("--kernel", default="")
    args = parser.parse_args()

    import cadence
    from talking.host import save_bytes
    from talking.school import school
    from talking.voice import wav_bytes

    if cadence.__version__ != "0.110.1":
        raise SystemExit(f"school needs cadence-net 0.110.1, found {cadence.__version__}")

    wheel = Path(args.wheel) if args.wheel else WHEEL
    if not wheel.exists():
        wheel.parent.mkdir(parents=True, exist_ok=True)
        import urllib.request
        urllib.request.urlretrieve(
            "https://github.com/muellerberndt/cadence/releases/download/v0.110.1/cadence_net-0.110.1-py3-none-any.whl",
            wheel,
        )
    kernel = Path(args.kernel) if args.kernel else KERNEL_SRC
    if not kernel.exists():
        kernel = wheel.parent / "cadence_kernel.wasm"
        if not kernel.exists():
            import urllib.request
            urllib.request.urlretrieve(
                "https://github.com/muellerberndt/cadence/releases/download/v0.110.1/cadence_kernel.wasm",
                kernel,
            )

    creature, packed = school(seed=args.seed, rounds=args.rounds)
    folder = BRAINS / PACK_ID
    if folder.exists():
        shutil.rmtree(folder)
    (folder / "py").mkdir(parents=True)
    (folder / "clips").mkdir()
    for name in SOURCES:
        shutil.copy2(ROOT / "talking" / name, folder / "py" / name)
    shutil.copy2(wheel, folder / wheel.name)
    shutil.copy2(kernel, folder / "cadence_kernel.wasm")

    clip_index = []
    for label, clip in packed["clips"].items():
        path = folder / "clips" / f"{label.replace(' ', '_')}.wav"
        path.write_bytes(wav_bytes(clip["pcm"]))
        clip_index.append({"label": label, "file": f"clips/{path.name}", "question": bool(clip["question"])})
    (folder / "clips.json").write_text(json.dumps(clip_index, indent=1) + "\n")

    life = save_bytes(creature)
    (folder / "talk.life").write_bytes(life)
    report = creature.report()
    atlas = {"neurons": report["neurons"], "synapses": report["synapses"], "nodes": [], "edges": []}
    (folder / "atlas.json").write_text(json.dumps(atlas))
    receipt = packed["receipt"]
    manifest = {
        "schema": "mochi-brain-pack/1",
        "id": PACK_ID,
        "name": "Talking Mochi (Cadence 0.110.1, experimental)",
        "created": time.strftime("%Y-%m-%d", time.gmtime()),
        "protocol": 1,
        "mode": "talk",
        "package": "talking",
        "cadence": "0.110.1",
        "wheel": wheel.name,
        "wheel_sha256": sha256(folder / wheel.name),
        "kernel": "cadence_kernel.wasm",
        "kernel_sha256": sha256(folder / "cadence_kernel.wasm"),
        "pyodide": "314.0.7",
        "sources": SOURCES,
        "sources_sha256": {name: sha256(folder / "py" / name) for name in SOURCES},
        "life": "talk.life",
        "life_sha256": hashlib.sha256(life).hexdigest(),
        "atlas": "atlas.json",
        "clips": "clips.json",
        "spec": json.loads((ROOT / "mochi" / "spec.json").read_text()),
        "genes": report["genes"],
        "neurons": report["neurons"],
        "synapses": report["synapses"],
        "regions": report["regions"],
        "raised": receipt,
        "notes": (
            "Opt-in Talking Mochi on Cadence 0.110.1 bound records. "
            "Classic packs and saves are unchanged. Kernel ABI 3 hash 391527b2."
        ),
    }
    (folder / "manifest.json").write_text(json.dumps(manifest, indent=1) + "\n")
    index = write_index()
    size = sum(path.stat().st_size for path in folder.rglob("*") if path.is_file())
    print(json.dumps({
        "packed": PACK_ID,
        "default": index["default"],
        "neurons": report["neurons"],
        "synapses": report["synapses"],
        "school_right": f"{receipt['right']} of {receipt['of']}",
        "bytes": size,
        "life_bytes": len(life),
        "kernel": manifest["kernel_sha256"],
    }, indent=1))


if __name__ == "__main__":
    main()
