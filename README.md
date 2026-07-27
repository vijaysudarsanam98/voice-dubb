# voice-dubb

Dub a supplier's Tamil ad video into Hindi (or any Indic language) **in the
supplier's own voice**, keeping their accent and selling energy.

Built for Factory Feed: shoot a wholesale supplier once, ship the ad in every
language you sell into.

## How it works

Cloning happens **once per supplier**, not once per video. You enroll them from
one clean minute of speech and get a reusable `voice_id`. After that:

- **`dub`** takes an existing Tamil video and re-voices it in the target language
- **`speak`** takes a brand new script and speaks it in their voice, no reshoot

| Step | Job | Who does it |
| --- | --- | --- |
| 1 | Extract and clean audio | ffmpeg |
| 2 | Tamil speech to Tamil text | Sarvam `saaras:v3` |
| 3 | Tamil to Hindi, brand names intact | Sarvam `mayura:v1` |
| 4 | Rewrite as punchy ad copy | Sarvam `sarvam-105b` |
| 5 | Speak it in the supplier's voice | ElevenLabs IVC |
| 6 | Time-stretch to original timing | ffmpeg `atempo` |
| 7 | Remux onto the video | ffmpeg |

Sarvam does the listening and the writing. ElevenLabs does the speaking.

## Setup

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
cp .env.example .env      # add your two keys
export PYTHONPATH=src
python -m voicedub check
```

You need ffmpeg (`brew install ffmpeg`) and two keys:

- `SARVAM_API_KEY`
- `ELEVENLABS_API_KEY`, on a **Starter plan ($6/mo) or above**. The free tier has
  no voice cloning and no commercial licence.

## Usage

### 1. Enroll a supplier (once)

```bash
python -m voicedub enroll samples/murugan.mp4 \
  --supplier s001 --name "Murugan" \
  --consent-by "Murugan" --consent-note "verbal consent on video, 2026-07-25" \
  --start 34 --duration 60
```

**`--start` is the most important argument here.** The clone copies the *manner*
of the reference clip, so point it at their most energetic clean stretch of
selling, not the calm intro. That single choice sets the tone of every ad you
generate afterwards.

### 2. Dub an existing video

```bash
python -m voicedub dub samples/murugan.mp4 --supplier s001 --to-lang hi-IN
```

Writes to `out/`: the dubbed audio (mp3 by default, `--format wav`), the dubbed
video, the final script, and a manifest with `"approved": false`.

**Already have the ad copy written?** Skip transcription and translation entirely:

```bash
python -m voicedub dub clip.mp4 --supplier s001 --to-lang ta-IN \
  --script-file samples/technosports_script.txt
```

Romanised Tanglish input is fine, that is what the LLM pass is for. This also
sidesteps Sarvam's undocumented 30-second REST transcription limit.

**Same-language control.** Dubbing with `--to-lang ta-IN` from a Tamil source is
the fastest way to judge a clone: same language as the original, so you can A/B it
against the real voice and answer "does this actually sound like him" before
worrying about translation quality.

### 3. Speak a fresh script (no shoot)

```bash
python -m voicedub speak "आज का rate सिर्फ 40 रुपये।" \
  --supplier s001 --out out/promo.mp3
```

One API call. This is the cheap, high-volume path: new stock, new price, new
offer, new ad, without getting the supplier back on camera.

### Other commands

```bash
python -m voicedub voices              # list enrolled suppliers
python -m voicedub forget s001         # delete the voice locally and remotely
python -m voicedub dub clip.mp4 --provider sarvam   # stock voice, as a control
```

## Getting good results

**Pick the reference clip carefully.** One minute, one speaker, full energy.
ElevenLabs' own docs warn that going past 2 to 3 minutes makes the clone *less*
stable, so do not feed it every video you have. `enroll` refuses over 150s.

**Noise is the enemy.** An instant clone reproduces whatever it hears, including
market ambience and music beds, permanently. `enroll` high-passes, low-passes,
denoises and normalises to ElevenLabs' target (-20 dB RMS, -3 dB peak), then asks
them to strip background noise server-side too. Even so, a window with a second
person talking will poison the clone. Demucs would separate a stubborn music bed
better, but it needs a ~2 GB torch install, so it is deliberately not a
dependency.

**Watch the tempo warning.** Hindi rarely comes out the same length as Tamil. The
dub is stretched to fit, but stretching past 1.3x sounds bad, so it clamps and
warns instead. If you see that warning, shorten the script rather than accept it.

**Brand names.** `--brands abco,Rexine` keeps them out of the translator's hands.
For pronunciation, upload [brands.json](brands.json) as a Sarvam pronunciation
dictionary and set `SARVAM_PRON_DICT_ID` (bulbul:v3 only, so it applies to
`--provider sarvam`).

## Consent

`enroll` will not run without `--consent-by`, and `dub`/`speak` refuse to
generate for a supplier with no consent on record. Every manifest ships with
`"approved": false`, on the assumption that the supplier reviews the dub before
it is published. Please keep it that way.

## What the APIs will and will not do

See [docs/api-gotchas.md](docs/api-gotchas.md) for the things we learned by
breaking them, including the reasoning-model trap that silently returns no content
and the undocumented 30-second transcription cap.

Verified against live docs, July 2026. These shaped the design:

- **Sarvam has no public voice cloning.** Bulbul v3's `speaker` is a fixed enum
  of 37 stock voices, and there is no clone endpoint. Their consent-based cloning
  is an enterprise sales conversation. That is the only reason ElevenLabs is in
  this stack; if Sarvam opens cloning up, only `pipeline._synthesize` changes.
- **Saaras cannot do Tamil to Hindi.** `mode="translate"` outputs English only,
  regardless of input, so steps 2 and 3 have to be separate calls.
- **No SSML anywhere.** Bulbul v3 offers `pace` and `temperature` only, with no
  emotion parameter and no emphasis tags. Emphasis is created structurally, in
  the prompt: short sentences, and a comma before the price so the voice lands on
  it.
- **No word-level timestamps on any Sarvam endpoint.** The REST STT has no
  timestamp option at all; the Batch API gives chunk-level only. Timing is
  handled by stretching whole segments.
- **Romanised Indic degrades TTS quality**, per Sarvam's own docs, so the script
  pass forces Devanagari for Hindi while keeping brand names in Latin.
- **Sarvam-M is deprecated.** The chat models are `sarvam-105b` and `sarvam-30b`.

## Not built yet

- Lip sync. `speak` audio over existing talking-head footage will not match his
  mouth. Shoot plenty of product b-roll so `speak` has somewhere to live.
- Music bed preservation. Needs Demucs to separate voice from music first.
- Speech-to-speech. If you ever need the *exact* intonation of the original line
  copied rather than re-performed, that is the tool for it.
- The port to the `wa-queue-processor` Node worker.
