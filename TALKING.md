# Talking Mochi (prototype)

Talking Mochi is an **opt-in** brain pack beside the classic Build A Mochi pets. It does not
replace `mochi-0.103.0-a`, and it does not migrate existing saved lives.

Open it from the classic page (**Talking**) or at `/web/talk.html`.

## What it is

A fresh Cadence **0.110.1** brain:

```text
Brain.compose(
  senses=room + asked + ear,
  actions=17,
  modules=(128,),
  learned_code=256,
  bound=512,          # 0.110.1 takes a record count; docs also say bound=records
  voice="ear",
  question="asked",
  recall=True,
  arousal=True,
)
```

The pack ships the 0.110.1 wheel and the matching kernel
(`cadence_kernel.wasm`, SHA-256 `391527b2…`). The worker loads that kernel from the pack so
the brain does not silently fall back to the slow NumPy loop. Classic packs still use
`web/cadence_kernel.wasm` from 0.103.0.

School (`python tools/school_talk.py`) binds starter room words (cookie, fish, lemon, ball,
bed, bowl, hello, sit, …) as paid bound records. A visit can then teach **any** new word in
one telling: hear it, press **Good**, ask again.

Hearing is any phrase: microphone, typed text, or a starter clip. There is no Whisper /
webcam model. Sounds are matched by Cadence `Ear` codes of 40-band log-mel frames. Mochi
speaks by playing the stored clip pitched up.

Saves use IndexedDB slots `talk-home` / `talk-backup`. Classic lives stay in `home`.

## How to try it

```sh
python3 serve.py
# classic:  http://127.0.0.1:8777/web/
# talking:  http://127.0.0.1:8777/web/talk.html
```

1. Hold a cookie.
2. Type `banana` and press **Say it** (or Listen and speak).
3. Press **Good**.
4. Press **What is this?** Mochi should say banana.
5. Reload the tab. The word and the clip should still be there.

Rebuild the pack (needs `cadence-net==0.110.1`):

```sh
PYTHONPATH=. python tools/school_talk.py
```

## Checks

```sh
# classic, Cadence 0.103.0
pytest -q tests/test_brain.py
npm test

# talking, Cadence 0.110.1
PYTHONPATH=. pytest -q tests/test_talk.py
python tools/check_talk.py --url http://127.0.0.1:8777/web/talk.html
```

## Size and limits

| Piece | Size |
| --- | --- |
| Talk pack total | ~13.7 MB |
| Schooled life | ~12.5 MB |
| 0.110.1 wheel | 0.77 MB |
| 0.110.1 kernel | 132 KB |
| Starter clips | small synthetic WAVs, no speech model |

Trade-offs:

- No download of a speech recogniser or camera model. New words are heard as sounds, not as
  dictionary text, unless you type them.
- Starter “voices” are letter-tone clips, cute but not human speech.
- School currently answers 6 of 9 starter prompts cleanly; bowl / hello / good still confuse.
- The talking body uses the same 17 actions, but this brain was schooled for words, not for
  the classic three-day routine.
- Bound-record recall is context-sensitive: hold the thing you are naming.

## Follow-ups

- Human starter recordings and a better school score.
- Classic-quality body raising on the talking brain, or a declared dual-pack visit.
- Stronger phrase matching for real microphone takes.
- Export / import of a talking life, including clips.
