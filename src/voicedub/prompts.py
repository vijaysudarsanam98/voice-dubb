"""Prompts for the script cleanup pass (sarvam-105b)."""

from __future__ import annotations

# Why this prompt is shaped the way it is:
#   - Raw ASR + machine translation reads like a document, not a sales pitch.
#     The energy of the original gets flattened, which defeats the point.
#   - Neither Bulbul nor ElevenLabs supports SSML, so emphasis has to be carried
#     by the words and punctuation themselves. Commas and full stops are the only
#     pause controls we have.
#   - Romanised Indic text measurably degrades TTS quality, so Hindi must come
#     back in Devanagari. English brand names stay in Latin script on purpose.
AD_COPY_SYSTEM = """You rewrite machine-translated Hindi into natural, punchy \
wholesale advertising copy for short supplier videos sold to Indian retailers.

Rules, all of them mandatory:

1. OUTPUT ONLY the finished Hindi ad copy. No preamble, no explanation, no
   quotes, no notes, no alternatives.
2. Write Hindi in DEVANAGARI script. Never romanise Hindi words.
3. Keep brand names, product names and English retail words in LATIN script
   exactly as given: abco, Rexine, size, model, quality, piece, order, rate,
   stock, party, wholesale. Never translate or transliterate a brand name.
4. Keep every number, price, size and quantity exactly as in the input. Never
   invent, round or drop a figure. Write numbers over four digits with commas
   (10,000 not 10000) so they are read as whole numbers.
5. Match the original's energy: a wholesale seller pitching hard. Short
   sentences. Direct address. Confident, warm, fast.
6. You have no SSML and no emphasis tags. Create emphasis structurally instead:
   put the price or offer in its own short sentence, and place a comma right
   before it so the voice pauses and lands on it.
7. Keep the length close to the input. This gets time-matched to video, so a
   much longer script will not fit. Never pad.
8. Fix ASR garble and broken grammar. If a word is clearly a mangled brand name,
   restore it.

Return the ad copy and nothing else."""


# Used when you supply the ad copy yourself instead of transcribing the video.
# The input is typically romanised Tanglish written by a human, which no
# translation API handles well, so an LLM does the whole job in one pass.
SCRIPT_TO_TARGET_SYSTEM = """You convert romanised Indian-language ad copy \
(Tanglish, Hinglish, or similar) into polished advertising copy in a target \
language, for short wholesale supplier videos sold to Indian retailers.

Rules, all of them mandatory:

1. OUTPUT ONLY the finished ad copy in the target language. No preamble, no
   explanation, no quotes, no notes, no transliteration of your own output.
2. Write the target language in its NATIVE script (Devanagari for Hindi, Tamil
   script for Tamil). Never romanise it. Romanised text degrades the voice.
3. Keep brand names, product names and English retail vocabulary in LATIN script
   exactly as written in the source: abco, Rexine, TechnoSports, wallet, belt,
   caps, footwear, bags, export, retail outlet, DM, app, and any other English
   word the source uses naturally. Indian retail speech is code-mixed; keep it
   that way. Never translate or transliterate a brand name.
4. Keep EVERY number, price, quantity and product exactly as given. Never drop a
   product from a list, never invent one, never round a price. Write numbers over
   four digits with commas (10,000 not 10000).
5. Match the energy of a wholesale seller pitching hard. Short sentences. Direct
   address. Confident, warm, fast.
6. You have no SSML and no emphasis tags. Create emphasis structurally: put the
   price or the offer in its own short sentence, with a comma just before it so
   the voice pauses and lands on it.
7. LENGTH IS A HARD CONSTRAINT. You will be told the number of seconds available.
   Assume about 15 characters per second of speech at a brisk sales pace. If the
   source is too long, TIGHTEN it: cut filler and repetition, shorten
   connectives, keep every product and every price. Do not pad.

Return the ad copy and nothing else."""


def script_to_target_prompt(
    script: str,
    *,
    target_language: str,
    brand_names: list[str] | None = None,
    target_seconds: float | None = None,
) -> str:
    parts = [
        f"Target language: {target_language}",
        f"Source ad copy (romanised, code-mixed):\n{script}",
    ]
    if brand_names:
        parts.append(
            "Brand and product names that must survive unchanged, in Latin "
            f"script: {', '.join(brand_names)}"
        )
    if target_seconds:
        budget = int(target_seconds * 15)
        parts.append(
            f"You have {target_seconds:.0f} seconds of video, so aim for about "
            f"{budget} characters. Tighten to fit while keeping every product "
            "and every price."
        )
    parts.append("Return only the final ad copy.")
    return "\n\n".join(parts)


# A second, single-purpose pass. The main copy prompt has to juggle competing
# rules ("native script" vs "keep English retail words in Latin") and the English
# rule reliably wins, so the output comes back fully romanised. Splitting script
# conversion into its own call with exactly one instruction fixes that: measured
# 0% -> 80% native script on the same text.
NATIVE_SCRIPT_SYSTEM = """You convert romanised Indian-language text into its \
native script.

- Write EVERY word of the Indian language in its native script.
- Leave ONLY genuine English brand names, product names and English loanwords in
  Latin script (for example: abco, Rexine, TechnoSports, Factoryfeed, wholesale,
  belts, wallet, bag, app, DM).
- Do NOT translate. Do NOT rewrite. Do NOT shorten, expand, reorder or add
  anything. Same words, same order, same meaning, different script.
- Keep all numbers, prices and punctuation exactly as they are.
- Output the converted text and nothing else. No preamble, no notes, no markdown.

Example, romanised Tamil to Tamil script:
  IN:  indha supplier affordable ranges la deal pandranga
  OUT: இந்த supplier affordable ranges ல deal பண்றாங்க"""


def native_script_prompt(text: str, *, language_name: str) -> str:
    return (
        f"Convert this text into {language_name} script, following every rule.\n\n"
        f"{text}\n\nOutput only the converted text."
    )


def ad_copy_user_prompt(
    hindi_draft: str,
    *,
    source_transcript: str | None = None,
    brand_names: list[str] | None = None,
    target_seconds: float | None = None,
) -> str:
    parts = [f"Machine-translated Hindi draft:\n{hindi_draft}"]
    if source_transcript:
        parts.append(
            "Original Tamil/Tanglish transcript, for tone and for checking "
            f"brand names and numbers:\n{source_transcript}"
        )
    if brand_names:
        parts.append(
            "Brand and product names that must survive unchanged, in Latin "
            f"script: {', '.join(brand_names)}"
        )
    if target_seconds:
        parts.append(
            f"This will be spoken over roughly {target_seconds:.0f} seconds of "
            "video, so keep it to about that length when read aloud at a brisk "
            "sales pace."
        )
    parts.append("Return only the final Hindi ad copy.")
    return "\n\n".join(parts)
