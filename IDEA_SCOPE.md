# IDEA_SCOPE.md

**Sarvam Epoch Buildathon · Team Factory Feed · voice-dubb**

> This file is the control plane for the build. Read it before proposing or making any change.
> It is written to be picked up cold by a human or an AI coding assistant with no prior conversation.

---

## 0. How to use this file

1. Read Section 1 (the product) and Section 3 (decisions already made). Do not relitigate Section 3.
2. Find the active milestone in Section 9. Work only on that milestone.
3. Every milestone has an acceptance test. Do not move on until it passes.
4. Anything not in Section 9 goes in the Parking Lot (Section 13). Do not pull it into the critical path without an explicit rescope from Vijay.
5. When blocked, simplify or route around it. Do not silently redesign the product.

---

## 1. The product in one sentence

**A Tamil supplier ad goes in, and the same video comes back with a Hindi and an English voice track where every line is rewritten to fit its own slot in the timeline, with a millisecond drift report proving it.**

The differentiator: everyone else makes dubbed audio fit by speeding it up. We make it fit by **rewriting the sentence shorter**, and we publish the number.

---

## 2. Idea Lock

| Decision | Locked answer |
| --- | --- |
| One-sentence product | Tamil wholesale ad in, same video out with Hindi and English tracks that land on the original timing, plus a measured drift report |
| User | A Chickpet / Bangalore wholesale supplier on Factory Feed whose Tamil ad never reaches Hindi-speaking or export buyers |
| Job completed | A publishable localised video file, not a transcript and not advice |
| Hard input | Real Instagram reel audio: market ambience, a music bed, rapid code-mixed Tamil-English delivery, a 6.3 second stretch with no pause at all |
| Final output / state change | Two playable `.mp4` files plus a three-number report (timing, terminology, render time) |
| **Sarvam parameter** | **Dubbing** |
| Additional capability | None. Everything else is ffmpeg, which is local tooling, not a competing capability |
| Exact Sarvam APIs | `saaras:v3` STT · `mayura:v1` translate · `sarvam-105b` fit-rewrite · `sarvam-105b` script pass · `bulbul:v3` TTS with pronunciation dictionary |
| Supported subset | Input Tamil (ta-IN). Output Hindi (hi-IN) and Indian English (en-IN). One fixed named Bulbul speaker |
| Team advantage | A working Sarvam dubbing pipeline already on disk, a live Factory Feed Instagram page full of real Tamil supplier footage, and a measured API-limits document most teams will not have |
| Creativity thesis | Rewriting the line to fit its slot instead of stretching the audio. A workflow choice, not a visual one |
| Delight thesis | The product names its own worst segment out loud instead of hiding it. Honest judgment at the point of friction |
| Memory boundary | A persisted per-supplier glossary. A term corrected once stays corrected on every later video for that supplier |
| Demo proof | Three tracks of the same 30 seconds, the drift table on screen, judge clicks the worst row and both players jump there |
| Non-goals | **Voice cloning of any kind · ElevenLabs or any non-Sarvam TTS** · four languages · eight-minute sources · upload UI · login · database · telephony · Instagram scraping |

---

## 3. Decisions already made. Do not relitigate.

These were settled with evidence. Reopening them costs build time and changes nothing.

| Question | Answer | Why |
| --- | --- | --- |
| Can we clone the supplier's voice with Sarvam? | **No, not in code** | Verified in the live docs: Sarvam Creative Dubbing and Voice Cloning are **dashboard only**. Cloned voices appear in the "My voices" tab and are selectable inside Studio's TTS and Dubbing tools. No voice ID is exposed and no API endpoint exists |
| Should we use ElevenLabs for the clone instead? | **No. Banned outright.** | Decided by Vijay. The scored parameter is Dubbing. If any voice a judge hears is not Sarvam, we invite "so what is Sarvam doing here". Every voice in this product comes from `bulbul:v3`. Not a parking-lot item, not a bonus track, not behind a flag |
| Is dropping voice identity a compromise? | **No, it is the sanctioned path** | The handbook: *"Use Sarvam Creative Dubbing if event access is provided; otherwise compose transcription, translation/adaptation, a stable named Bulbul voice and ffmpeg."* That sentence is a description of this build |
| Is the same voice even better for this product? | **Arguably worse** | The buyer is a Hindi-speaking wholesaler. A clear Hindi voice converts better than a Tamil speaker's cloned accent attempting Hindi. Line to use: *"What has to survive is the pricing, the product names and the timing, not the accent."* |
| Which Sarvam parameter? | **Dubbing** | The card says "Language and Media Quality". That branch does not exist. The three are Voice Experience, Document Intelligence, Dubbing |
| Telephony? | **Banned** | Handbook: do not start a new telephony route |
| Build an Instagram fetcher? | **No** | Auth and rate limits eat an hour and earn zero points. Download clips by hand |

---

## 4. Verified capability matrix

Everything below is measured against the live APIs (from `docs/api-gotchas.md`, July 2026) or read from the live docs today. Do not assume anything not on this list.

| Capability | Product / model | Access | Limits | Safe to depend on? |
| --- | --- | --- | --- | --- |
| Tamil speech to text | `saaras:v3` via `/speech-to-text` | REST, API key | **30 second cap** on REST. Longer returns HTTP 400 | Yes. Our segments are 1.5 to 6s |
| Translate | `mayura:v1` via `/translate` | REST | **1000 chars** per request | Yes |
| Fit-rewrite and script pass | `sarvam-105b` chat completions | REST | Must send `reasoning_effort: null` explicitly. Omitting it burns the token budget and returns `content: null` | Yes, with that flag |
| Text to speech | `bulbul:v3` via `/text-to-speech` | REST | **2500 chars**. Has `pace` and `temperature` only. No pitch, no loudness, no SSML, no emotion | Yes |
| Pronunciation dictionary | `bulbul:v3` only | REST | **10 per account, 100 words each** | Yes |
| Creative Dubbing / Voice Cloning | Sarvam Studio | **Dashboard only, no API** | 2 GB file cap, 12 languages, 80 credits per dubbed minute, 10s of audio to clone | **No.** Cannot be automated. Manual side-quest only |
| Timestamps | None | n/a | **No word-level timestamps anywhere.** REST STT has no timestamp param. Batch API is chunk-level only | **No.** Use ffmpeg `silencedetect` instead |
| Transliteration | `/transliterate` | REST | HTTP 500 on ~950 chars, read timeouts on inputs as small as 100 chars. Flaky | **No.** Use the `sarvam-105b` script pass |
| Saaras `mode="translate"` | `saaras:v3` | REST | Outputs **English only**, whatever the input | **No** for Hindi |
| Sarvam-M | deprecated | n/a | n/a | **No** |

**Auth note:** bad keys return **403, not 401**. Do not chase a malformed request when it is a key problem.

---

## 5. Measured facts about the source material

Run today against `Affordable Belts, Wallets, Sunglasses & Perfumes Wholesaler from chickpet, bangalore.mp4`:

| Fact | Value |
| --- | --- |
| Duration | 39.36s |
| Format | h264 720x1280 vertical, AAC stereo 44.1kHz, 14 MB |
| Mean volume | -16.6 dB. Max 0.0 dB (clipped) |
| Silence at **-30dB** | **Zero gaps.** There is a music and market-ambience bed under the whole clip |
| Silence at -20dB / 0.25s | 5 gaps, all bunched in the first 14s. Unusable |
| Silence at -20dB / 0.15s | 12 gaps |
| **Silence at -20dB / 0.10s** | **22 gaps, spread across the whole clip. Use this** |
| Hardest stretch | **4.9s to 11.2s, 6.3 seconds with no pause at all.** This is the "fast delivery over a list" the card asks you to manufacture. We already have it |

**Consequences:**
- Silence threshold is `-20dB`, minimum duration `0.10`, then merge segments under 1.5s. Yields roughly 10 to 12 segments averaging 3 to 4 seconds.
- The music bed must be **kept**. The Dubbing rubric lists "music" as a scored item. Mix the original audio at low volume under the new voice. It sounds far more like real dubbing and it forgivingly masks small timing errors.

**Baseline already on disk.** `out/technosports_manifest.json` records `tempo_ratio: 0.7985` on the earlier 54s clip. That means the whole file was slowed by 20% to make the Hindi fit. That is the before-picture for the demo, and it is the exact mistake this build fixes.

---

## 6. Existing assets in this repo

| Path | State | Use |
| --- | --- | --- |
| `src/voicedub/pipeline.py` | Working, whole-file dubbing | Refactor to per-segment. Keep the old path as the demo baseline |
| `src/voicedub/sarvam.py` | Working | Extend with the fit-rewrite call |
| `src/voicedub/audio.py` | Working ffmpeg wrappers | Extend with `silencedetect` and absolute placement |
| `src/voicedub/eleven.py` | Working, unused | **Dead code. Not imported by any path in this build.** Delete it or leave it orphaned, but never call it |
| `src/voicedub/cli.py` | `enroll`, `dub`, `speak`, `check` | Add a `localise` command |
| `brands.json` | Has hi-IN and ta-IN pronunciations for abco, Rexine, MRP, GST | Becomes the per-supplier glossary. Add Factoryfeed |
| `docs/api-gotchas.md` | Measured API limits | **High-value submission asset.** Reference it in the one-pager |
| `out/technosports_manifest.json` | `tempo_ratio: 0.7985` | The baseline number for the demo |
| `voices.json` | ElevenLabs clone, consent flagged `PROTOTYPE TEST ONLY` | **Unused. Delete the entry.** No cloned voice appears anywhere in this build, so the consent problem disappears with it. Say this out loud in the one-pager: no voice was cloned and no consent was required |

---

## 7. Architecture

Four layers, per the handbook. Keep one golden path in one process.

```
Interface   One static HTML page: two <video> tags scrubbing together + drift table
Backend     python -m voicedub localise <clip> --to hi-IN,en-IN   (a local script, not a web request)
Data        Local filesystem + one JSON manifest per video. No database.
Output      Two .mp4 files + report.json + a public static URL
```

### Pipeline, step by step

```
1. SEGMENT     ffmpeg silencedetect -20dB d=0.10
               → cut at silence midpoints
               → merge anything < 1500ms into its neighbour
               → segments.json: [{i, start_ms, end_ms, dur_ms}]

2. TRANSCRIBE  saaras:v3 /speech-to-text per segment  (each well under the 30s cap)
               → segments[i].text_src

3. CALIBRATE   (once per target language, cached)
               synthesize a known 200-char string with the chosen bulbul:v3 speaker at pace=1.0
               ffprobe the result → chars_per_second

4. TRANSLATE   mayura:v1 → segments[i].text_draft

5. FIT         sarvam-105b, reasoning_effort: null
               budget_chars = dur_ms / 1000 * chars_per_second
               "Rewrite in at most {budget_chars} characters.
                Preserve every number, price, brand and product name exactly."

6. SCRIPT      sarvam-105b, second single-purpose call
               native script only, forbidden to translate or rewrite
               (combined prompt gives 0% native script, dedicated pass gives ~80%)

7. SPEAK       bulbul:v3, fixed speaker, pronunciation dictionary loaded from brands.json

8. MEASURE     ffprobe the rendered segment
               over budget by more than 8%?  → back to step 5 with the measured overshoot:
                                                "came out 4.9s, target 4.14s, cut roughly 16%"
               max 2 retries, then fall through to the ladder below

9. RECONCILE   in strict order:
               a. rewrite to budget          (primary, does the real work)
               b. bulbul pace 0.95 to 1.05   (secondary)
               c. ffmpeg atempo 0.95 to 1.05 (residual trim only)
               d. still out of band? pad with silence if short.
                  If long, FLAG IT IN THE REPORT. Do not distort it.

10. ASSEMBLE   build a silent bed exactly as long as the source
               place each segment at its absolute start_ms via adelay + amix
               (absolute placement ⇒ cumulative drift is structurally ZERO;
                only intra-segment error remains. Never concat.)
               mix the ORIGINAL audio underneath at ~0.15 volume to keep the music bed

11. REMUX      ffmpeg -c:v copy, new audio track → out/<clip>_<lang>.mp4

12. REPORT     report.json + the HTML page
```

### Data shape

```json
{
  "clip": "chickpet_belts",
  "source_ms": 39356,
  "lang": "hi-IN",
  "speaker": "<fixed bulbul:v3 speaker name>",
  "chars_per_second": 14.2,
  "render_seconds": 71.4,
  "segments": [
    {
      "i": 4,
      "start_ms": 4870,
      "end_ms": 11220,
      "dur_ms": 6350,
      "budget_chars": 90,
      "text_src": "...",
      "text_draft": "...",
      "text_final": "...",
      "rendered_ms": 6480,
      "drift_ms": 130,
      "attempts": 2,
      "lever": "rewrite",
      "flagged": false
    }
  ],
  "timing": { "p50_ms": 80, "p95_ms": 210, "worst_segment": 4, "worst_ms": 130, "flagged_count": 0 },
  "terminology": { "expected": ["abco","Rexine","Factoryfeed","40rs"], "survived": 4, "total": 4 }
}
```

---

## 8. Rubric target vector

L1 to L5 are scored **independently per parameter**. There is no overall level. No single piece of evidence may raise two parameters.

| Parameter | Current evidence | Target | Next distinct proof |
| --- | --- | --- | --- |
| **Job-to-be-done** | L2. A whole-file dub exists but the timing is wrong | **L5** | Three different Tamil clips, end to end, no intervention, all producing a playable file |
| **Memory and Context** | L1. `brands.json` is static config, not governed continuity | **L3** | A term corrected on clip 1 persists and is applied automatically on clip 3, same supplier |
| **Creativity** | L3. Rewrite-to-fit is a non-obvious workflow choice | **L4** | Second reinforcing choice: the product refuses to distort and flags the segment instead |
| **Impact** | L2 | **L4** | ₹10,000 to 25,000 per video on screen, times the count of Tamil-only clips on the Factory Feed page |
| **Delight** | L2 | **L4** | It names its own worst segment. Honest judgment, not basic dubbing competence |
| **Dubbing (Sarvam)** | L2 | **L4/L5** | The three measured numbers the handbook names: **render time, terminology, timing** |

**Evidence assignment, no double counting:**

- The dub sounding correct → **Dubbing**, not Delight.
- Naming the worst segment → **Delight**, not Dubbing.
- Working three times on unseen clips → **JTBD**, not Dubbing.
- The glossary persisting across clips → **Memory**, not Creativity.
- Rewriting instead of stretching → **Creativity**, not Dubbing.

---

## 9. Milestones

Event window: **10:30 start · commit by 11:30 · running by 12:15 · 16:30 submission lock.**
If starting later, compress M2 to M4 and never compress M6.

### M1 · 10:30 to 11:30 · One ugly end-to-end job

De-risk the hardest dependency first. Hardcode everything. Ugly is correct at this stage.

**Tasks, in order**
1. Copy 4 clips into `samples/` with short ASCII filenames. No spaces, no emoji, they fight with ffmpeg.
2. `ffmpeg silencedetect -20dB d=0.10` → segment list → merge under 1500ms. Write `segments.json`.
3. One `saaras:v3` call per segment. Fill `text_src`.
4. Calibrate `chars_per_second`: synthesize a known 200-char Hindi string, ffprobe it.
5. One `mayura:v1` call per segment.
6. One `sarvam-105b` fit call per segment with `reasoning_effort: null`. No retry loop yet.
7. `bulbul:v3` per segment. Assemble with absolute placement. Remux.

**Acceptance test:** `out/chickpet_belts_hi-IN.mp4` plays, is 39.4s, and speaks Hindi.

**Rubric evidence:** JTBD L3. One real usable artifact.

**Largest risk after this:** the fit-rewrite ignoring the character budget.

**If behind, cut to:** 5 segments instead of 12. Hindi only. Skip the script pass.

---

### M2 · 11:30 to 12:30 · Make the timing real

**Tasks**
1. Add the retry loop: render, ffprobe, if over budget by >8% re-ask 105b with the **measured** overshoot. Cap at 2 retries.
2. Add the reconciliation ladder: rewrite → pace → atempo, both clamped 0.95 to 1.05 → flag.
3. Compute `drift_ms` per segment, plus p50, p95, worst.
4. Mix the original audio underneath at ~0.15 to keep the music bed.
5. Write `report.json`.

**Acceptance test:** p95 drift under 250ms, and the worst segment is named in `report.json`. If any segment is out of band it is `flagged: true`, not silently stretched.

**Rubric evidence:** Dubbing (timing measured). Creativity (rewrite over stretch).

**Largest risk after this:** nothing visible to a judge yet.

**If behind, cut to:** 1 retry instead of 2. Skip the music bed.

---

### M3 · 12:30 to 13:30 · Terminology and the second language

**Tasks**
1. Load `brands.json` into a `bulbul:v3` pronunciation dictionary. Add "Factoryfeed".
2. Add terminology checking: for each expected term, did it survive into `text_final`? Count it.
3. Add the `sarvam-105b` script normalisation pass, single-purpose, forbidden to translate.
4. Add **en-IN** as target 2. Test one real Bulbul request first and confirm it speaks and the script is right.
5. Add render-time instrumentation, wall clock start to finished file.

**Acceptance test:** all four expected terms survive in both languages, and `report.json` carries all three numbers (timing, terminology, render time).

**Rubric evidence:** Dubbing, all three handbook-named measurables.

**If behind, cut to:** Hindi only. Terminology check on 2 terms.

---

### M4 · 13:30 to 14:30 · The page and the memory

**Tasks**
1. One static HTML page. Two `<video>` tags, one shared `timeupdate` listener so they scrub together.
2. Drift table below. Row per segment. Out-of-band rows tinted.
3. **Click a row → both players seek to that segment's start.** This is the interaction that lets a judge verify personally. Do not skip it.
4. Show the three numbers at the top.
5. Persist the glossary per supplier: a correction made on clip 1 is applied automatically on clip 3.

**Acceptance test:** open the page, click the worst row, both videos jump to the same moment. Correct a term on clip 1, run clip 3, the correction is applied without being re-entered.

**Rubric evidence:** Delight (worst segment visible). Memory (glossary persists across runs).

**If behind, cut to:** static table, no click-to-seek. Glossary as a flat JSON file with no UI.

---

### M5 · 14:30 to 15:30 · Repeat, deploy, verify

**Tasks**
1. Run clips 2, 3 and 4 end to end. Record success or failure honestly.
2. Fix whatever breaks on the unseen clips. This is where the JTBD score is won.
3. Deploy. The output is static (2 mp4s + 1 html + json), so a static host is enough. Push to Vercel, Netlify or GitHub Pages.
4. **Test the public URL from a different device on mobile data, not the venue wifi.**
5. Add the cost line to the page: ₹10,000 to 25,000 per video, times the count of Tamil-only clips on the Factory Feed page.

**Acceptance test:** 3 of 4 clips complete without intervention, and the public URL loads and plays on a phone that has never touched this network.

**Rubric evidence:** JTBD L5 (repeated cases). Impact (the cost figure).

**If behind, cut to:** 2 clips. Tunnel with cloudflared instead of deploying.

---

### M6 · 15:30 to 16:30 · Harden. No new features.

Nothing new gets built in this hour. Protect it.

**Tasks**
1. Reset state so the demo can be run twice cleanly.
2. Pre-render every demo asset. Have the finished files on disk as the fallback if a live run fails.
3. **Record a screen capture of a successful run.** This is the fallback if the network dies.
4. Write the one-pager: the workflow, the integration surface, the fact that no voice was cloned and no consent was required, a deploy-or-pilot verdict, and why Dubbing rather than Voice Experience. Reference `docs/api-gotchas.md`.
5. Two timed rehearsals against a clock.

**Acceptance test:** two rehearsals inside three minutes, and the demo survives with the laptop's wifi turned off.

**If behind, cut to:** the recording plus the pre-rendered files. Skip the live run entirely.

---

## 10. Test inputs

| Clip | Chosen for | Status |
| --- | --- | --- |
| `chickpet_belts` (39s) | 6.3s of unbroken rapid delivery, heavy English mixing, music bed | Downloaded, measured |
| Clip 2 | Prices and numbers: "40rs", "minimum 1 piece", quantities | To download |
| Clip 3 | Different speaker, different pace. Proves the budget adapts rather than being tuned to one clip | To download |
| Clip 4 | Spare. Something always breaks | To download |

All four are Factory Feed's own content. Provenance is clean. Cut each to 30 to 60 seconds before touching code.

---

## 11. Failure handling

| Failure | Response |
| --- | --- |
| `sarvam-105b` returns `content: null` | You omitted `reasoning_effort: null`. It hit `finish_reason: "length"`. Naive `["content"].strip()` throws `AttributeError` on `NoneType`. Guard it |
| STT returns HTTP 400 | Segment exceeded 30s. Split it at its longest internal silence |
| HTTP 403 | Bad key, not a bad request |
| `/transliterate` hangs or 500s | Never use it. Use the 105b script pass |
| A segment will not fit after 2 retries | Flag it in the report. **Do not distort it.** This is the Delight behaviour, not a bug |
| Whole clip fails live | Play the pre-rendered file from M6 |
| Network dies | Play the M6 screen recording |
| Judge hands you an unseen clip | Run it. If it fails, say so plainly and show the three that worked. Honest beats hidden |

---

## 12. Demo script, three minutes

| Time | Beat | Evidence for |
| --- | --- | --- |
| 0:00 to 0:20 | "This is a Chickpet supplier's Tamil ad. Hindi buyers scroll past it. A studio quotes ₹10,000 to 25,000 to dub it." Show the count of Tamil-only clips on the page | **Impact** |
| 0:20 to 0:45 | Play the naive version: whole file stretched by 20%, `tempo_ratio 0.7985`. Sluggish, nothing lands | sets up Creativity |
| 0:45 to 1:20 | Play ours. Same 30 seconds, Hindi. Each line rewritten to fit its own slot. Point out the 6.3 second no-pause stretch surviving | **Dubbing** |
| 1:20 to 1:40 | Play the English track. "You may not speak Hindi. You can check this one yourself." Point at "abco", "Rexine", "Factoryfeed" surviving intact | **Dubbing** (terminology) |
| 1:40 to 2:10 | Show the three numbers. "Our worst segment is number 4, off by 130ms. We are telling you that, not hiding it." Click the row, both players jump there. Hand the mouse over | **Delight** |
| 2:10 to 2:35 | Run an unseen clip live. It completes | **JTBD** |
| 2:35 to 3:00 | "Fix a term once for this supplier and every future video for them inherits it." Show the glossary carrying over | **Memory** |

**Likely judge question:** *"Why not use Sarvam's Creative Dubbing? It preserves the speaker's voice."*

**Answer:** "We checked. Creative Dubbing is dashboard only, there is no API and no voice ID is exposed, so it cannot run unattended and we could not have handed you a clip to try. Its editor also has no duration or alignment control, which is the exact gap we built. The handbook's fallback path is transcription, translation, a stable named Bulbul voice and ffmpeg, and that is what we shipped."

**Second likely question:** *"Why a stock voice and not the supplier's own?"*

**Answer:** "Two reasons. Every voice in this product comes from Sarvam, end to end, with no third-party TTS anywhere. And the buyer here is a Hindi-speaking wholesaler. What has to survive the trip is the pricing, the product names and the timing, not the accent. Nothing was cloned, so no consent was needed from anyone in these videos."

---

## 13. Parking lot

Do not pull these into the critical path without an explicit rescope.

**ElevenLabs is not on this list. It is banned, see Section 3.**

- A manual Sarvam Studio dub of one clip as a comparison track
- A third or fourth target language
- Web upload UI
- Any database
- Speaker diarization for multi-speaker clips
- On-screen text detection or OCR
- Slack, Resend or ntfy notifications
- Full-length renders beyond 60 seconds

---

## 14. Stop conditions

| Trigger | Cut |
| --- | --- |
| No end-to-end `.mp4` by **12:15** | Drop to 5 segments, Hindi only, no retry loop |
| No drift number by **13:30** | Ship whole-file `atempo` and pivot the pitch to terminology survival |
| No public URL by **15:30** | Switch to a cloudflared tunnel immediately |
| Anything unbuilt at **15:30** | It is Parking Lot. M6 is untouchable |

---

## 15. Next single action

Copy the four Tamil clips into `samples/` with short ASCII filenames, then run:

```bash
ffmpeg -i samples/chickpet_belts.mp4 -af silencedetect=noise=-20dB:d=0.10 -f null - 2> segments_raw.txt
```

That starts M1.