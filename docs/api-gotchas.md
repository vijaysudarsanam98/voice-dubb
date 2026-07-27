# API gotchas found the hard way

Things the docs do not tell you, discovered by running against the live APIs
(July 2026). Each one cost a failed run, so they are recorded here.

## Sarvam

### sarvam-105b is a reasoning model, and reasoning must be OFF

This was the worst one. Reasoning output goes into a separate `reasoning_content`
field but still spends your `max_tokens`. A bare "say only: hello" burned **404
completion tokens**.

Measured on our own ad-copy prompt at `max_tokens=3000`:

| `reasoning_effort` | tokens | reasoning chars | content chars | native script |
| --- | --- | --- | --- | --- |
| omitted (default `medium`) | 3000 | 10,588 | **0** | - |
| `"low"` | 2562 | 9,263 | 927 | **0%** (romanised) |
| explicit `null` | **327** | 0 | 1,169 | **80%** (correct) |

Two distinct failures with reasoning on:

1. It spends the entire budget thinking, hits `finish_reason: "length"`, and
   returns `content: null`. Not an error, not an empty string, `null`. Naive
   `["content"].strip()` throws `AttributeError` on `NoneType`.
2. Even when it does answer, it **talks itself out of instructions**. The
   "write in native script" rule was obeyed with reasoning off and ignored at
   both `medium` and `low`.

Disabling it is 8x cheaper, much faster, and more obedient. Send an explicit JSON
`null` (not an omitted key) via `reasoning_effort`.

### REST /speech-to-text caps at 30 seconds

Undocumented in the endpoint schema. A 54s clip returns HTTP 400:

> Audio duration exceeds the maximum limit of 30 seconds. Please use the batch
> API for longer audio files.

Anything longer must be chunked, or run through the Batch API.

### Saaras cannot translate into Hindi

`mode="translate"` outputs **English only**, whatever the input language. Tamil to
Hindi needs `/speech-to-text` then a separate `/translate` call. The model page
says this plainly; the product name does not.

### /transliterate is unreliable

Seen returning HTTP 500 on ~950 characters of romanised Tamil with heavy English,
then read-timing-out after 45s on inputs as small as **100 characters**. So it is
not a length problem, the endpoint is simply flaky.

Treat it as best-effort, never let it fail a run that already has usable copy, and
do not make it the primary path for anything.

### Competing rules in one prompt: the English rule beats the script rule

Our ad-copy prompt asks for two things at once: write the target language in its
native script, *and* keep English retail vocabulary in Latin. The English rule
wins, comprehensively, and output comes back 0% native script.

The fix is not a firmer prompt, it is a **second single-purpose call** that only
converts script and is forbidden from translating or rewriting. Same text, same
model: 0% native in the combined prompt, ~80% native in the dedicated pass.

General lesson: when a prompt has two rules that can be read as conflicting, split
it into two calls rather than escalating the wording.

### Other limits

- `mayura:v1` translate: 1000 characters per request.
- `bulbul:v3` TTS: 2500 characters.
- Pronunciation dictionaries: 10 per account, 100 words each, bulbul:v3 only.
- Auth failures return **403**, not 401.
- No word-level timestamps anywhere. REST STT has no timestamp parameter at all;
  the Batch API gives chunk-level only.
- No SSML, no emotion parameter. `bulbul:v3` has `pace` and `temperature`;
  `pitch` and `loudness` are v2-only.
- Sarvam-M is deprecated. Use `sarvam-105b` or `sarvam-30b`.
- **No public voice cloning.** `speaker` is a closed enum of 37 stock voices and
  the word "clone" appears nowhere in the docs corpus. Their consent-based
  cloning is an enterprise sales conversation, which is the only reason
  ElevenLabs is in this stack.

## ElevenLabs

- Instant Voice Cloning needs a **paid plan** (Starter, $6/mo). A free-tier key
  authenticates fine and then fails at cloning with a 403.
- `remove_background_noise=true` on `/v1/voices/add` is worth using on real
  footage. An instant clone otherwise reproduces the market ambience and music
  bed permanently.
- Their guidance is 1 to 2 minutes of reference audio, and **more is worse**:
  past 2 to 3 minutes the clone gets less stable.
- Professional Voice Cloning needs 30 to 180 minutes per person and PVC slots are
  capped per plan (Creator 1, Scale 3, Business 10), so it cannot scale to
  one-voice-per-supplier no matter how much audio you have.

## ffmpeg

- A single `atempo` only accepts 0.5 to 2.0. Larger corrections must be chained.
- This ffmpeg build has no `rubberband`, so `atempo` is the only pitch-preserving
  stretch available.
