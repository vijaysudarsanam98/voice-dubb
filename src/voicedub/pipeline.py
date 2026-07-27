"""The three operations: enroll a supplier, dub a video, speak a fresh script.

Enrolling is once per supplier. Dubbing and speaking both reuse the stored
voice_id, which is why the clone is an asset rather than a per-video step.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

from . import audio, voices
from .config import CLONE_MAX_SECONDS, Settings
from .eleven import ElevenClient
from .prompts import (
    AD_COPY_SYSTEM,
    NATIVE_SCRIPT_SYSTEM,
    SCRIPT_TO_TARGET_SYSTEM,
    ad_copy_user_prompt,
    native_script_prompt,
    script_to_target_prompt,
)
from .sarvam import SarvamClient, SarvamError

DEFAULT_BRANDS = ["abco", "Rexine"]


class PipelineError(RuntimeError):
    pass


@dataclass
class DubResult:
    audio_path: Path
    video_path: Path | None
    transcript: str
    hindi_draft: str
    hindi_final: str
    source_seconds: float
    dub_seconds: float
    tempo_ratio: float
    provider: str
    voice_id: str
    warnings: list[str] = field(default_factory=list)

    def manifest(self) -> dict:
        return {
            "audio": str(self.audio_path),
            "video": str(self.video_path) if self.video_path else None,
            "transcript_source": self.transcript,
            "hindi_draft": self.hindi_draft,
            "hindi_final": self.hindi_final,
            "source_seconds": round(self.source_seconds, 2),
            "dub_seconds": round(self.dub_seconds, 2),
            "tempo_ratio": round(self.tempo_ratio, 4),
            "provider": self.provider,
            "voice_id": self.voice_id,
            "warnings": self.warnings,
            "approved": False,  # the supplier reviews before anything ships
        }


# --------------------------------------------------------------------- enroll
def enroll(
    media: Path,
    *,
    supplier_id: str,
    display_name: str,
    consent_by: str,
    settings: Settings,
    start: float = 0.0,
    duration: float = 60.0,
    consent_note: str = "",
    work_dir: Path | None = None,
) -> voices.VoiceRecord:
    """Clone a supplier's voice from one clean window of one video."""
    audio.require_ffmpeg()
    if not media.exists():
        raise PipelineError(f"no such file: {media}")
    if not consent_by.strip():
        raise PipelineError(
            "consent is required to clone a voice. Pass --consent-by with the "
            "name of the person who gave permission."
        )
    if duration > CLONE_MAX_SECONDS:
        raise PipelineError(
            f"{duration:.0f}s is too long. ElevenLabs' own guidance is 1-2 "
            f"minutes; past 2-3 minutes the clone gets LESS stable. "
            f"Cap is {CLONE_MAX_SECONDS}s."
        )

    work = work_dir or (media.parent / "work" / supplier_id)
    clip = audio.make_clone_clip(
        media, work / f"{supplier_id}_clone_ref.mp3", start=start, duration=duration
    )

    client = ElevenClient(_require_eleven(settings), model=settings.eleven_model)
    voice_id = client.clone_voice(
        name=f"{display_name} ({supplier_id})",
        clips=[clip],
        description=f"Factory Feed supplier voice, cloned from {media.name}",
        remove_background_noise=True,
    )

    record = voices.new_record(
        supplier_id=supplier_id,
        display_name=display_name,
        provider="elevenlabs",
        voice_id=voice_id,
        source_clip=clip,
        consent_by=consent_by,
        consent_note=consent_note,
    )
    voices.save_voice(record)
    return record


# ----------------------------------------------------------------------- dub
def dub(
    media: Path,
    *,
    settings: Settings,
    supplier_id: str | None = None,
    out_dir: Path,
    source_language: str = "ta-IN",
    target_language: str = "hi-IN",
    brands: list[str] | None = None,
    provider: str = "elevenlabs",
    skip_cleanup: bool = False,
    write_video: bool = True,
    script: str | None = None,
    audio_format: str = "mp3",
    force_native_script: bool = True,
) -> DubResult:
    """Tamil video or audio in, target-language dub out, in the supplier's voice.

    Pass `script` to supply the ad copy yourself. That skips ASR and translation
    entirely: useful when you already have the copy written, and it sidesteps
    Sarvam's 30-second REST transcription cap.
    """
    audio.require_ffmpeg()
    if not media.exists():
        raise PipelineError(f"no such file: {media}")

    # Check the voice BEFORE spending anything. ASR, translation and the LLM pass
    # all cost credits and minutes, and it is maddening to pay for them only to
    # fail on a missing voice at the final step.
    _check_voice_available(provider, supplier_id, settings)

    warnings: list[str] = []
    brands = brands or DEFAULT_BRANDS
    out_dir.mkdir(parents=True, exist_ok=True)
    work = out_dir / "work"
    stem = media.stem

    sarvam = SarvamClient(settings.sarvam_key)
    source_seconds = audio.duration_seconds(media)

    if script:
        # Copy supplied by hand. One LLM pass does the language conversion and
        # the ad-copy polish together, because romanised Tanglish is not
        # something a translation API handles well.
        transcript = script.strip()
        hindi_draft = ""
        hindi_final = sarvam.chat(
            SCRIPT_TO_TARGET_SYSTEM,
            script_to_target_prompt(
                transcript,
                target_language=target_language,
                brand_names=brands,
                target_seconds=source_seconds,
            ),
            model=settings.chat_model,
        )
        if not hindi_final:
            raise PipelineError("script conversion returned nothing")
        hindi_final = _sanitize_for_speech(hindi_final)
        if force_native_script:
            hindi_final = _force_native_script(
                hindi_final, target_language, sarvam, warnings,
                chat_model=settings.chat_model,
            )
    else:
        # 1. audio for ASR, at the 16 kHz Sarvam prefers
        asr_wav = audio.extract_audio(media, work / f"{stem}_16k.wav")
        source_seconds = audio.duration_seconds(asr_wav)

        # 2. Tamil speech -> Tamil text. codemix keeps brands in Latin script.
        stt = sarvam.transcribe(
            asr_wav, language_code=source_language, mode="codemix"
        )
        transcript = (stt.get("transcript") or "").strip()
        if not transcript:
            raise PipelineError(
                "Sarvam returned an empty transcript. Is there actually speech "
                "in this clip, and is the language code right?"
            )

        # 3. Tamil text -> target language. code-mixed leaves English alone.
        hindi_draft = sarvam.translate(
            transcript,
            source_language_code=source_language,
            target_language_code=target_language,
            mode="code-mixed",
        )
        if not hindi_draft:
            raise PipelineError("translation came back empty")

        # 4. Machine translation reads like a document. Make it sell.
        if skip_cleanup:
            hindi_final = hindi_draft
        else:
            hindi_final = sarvam.chat(
                AD_COPY_SYSTEM,
                ad_copy_user_prompt(
                    hindi_draft,
                    source_transcript=transcript,
                    brand_names=brands,
                    target_seconds=source_seconds,
                ),
                model=settings.chat_model,
            )
            if not hindi_final:
                warnings.append(
                    "script cleanup returned nothing, using raw translation"
                )
                hindi_final = hindi_draft
            hindi_final = _sanitize_for_speech(hindi_final)

    (out_dir / f"{stem}_script.txt").write_text(hindi_final + "\n")

    # 5. Speak it in the supplier's own voice.
    raw_voice, voice_id = _synthesize(
        hindi_final,
        settings=settings,
        provider=provider,
        supplier_id=supplier_id,
        target_language=target_language,
        work=work,
        stem=stem,
    )

    # 6. Fit to the original timing.
    fitted, ratio = audio.fit_to_duration(
        raw_voice, out_dir / f"{stem}_dub.{audio_format}", source_seconds
    )
    dub_seconds = audio.duration_seconds(fitted)
    if abs(ratio - 1.0) >= 0.29:
        warnings.append(
            f"needed a {ratio:.2f}x tempo change to match the original, which "
            "was clamped. The dub will not line up exactly. Shorten the script."
        )

    # 7. Put it back on the video if there is one.
    video_out: Path | None = None
    if write_video and _has_video(media):
        video_out = audio.remux_onto_video(
            media, fitted, out_dir / f"{stem}_dubbed{media.suffix}"
        )

    result = DubResult(
        audio_path=fitted,
        video_path=video_out,
        transcript=transcript,
        hindi_draft=hindi_draft,
        hindi_final=hindi_final,
        source_seconds=source_seconds,
        dub_seconds=dub_seconds,
        tempo_ratio=ratio,
        provider=provider,
        voice_id=voice_id,
        warnings=warnings,
    )
    (out_dir / f"{stem}_manifest.json").write_text(
        json.dumps(result.manifest(), indent=2, ensure_ascii=False) + "\n"
    )
    return result


# --------------------------------------------------------------------- speak
def speak(
    text: str,
    *,
    settings: Settings,
    out_path: Path,
    supplier_id: str | None = None,
    provider: str = "elevenlabs",
    target_language: str = "hi-IN",
) -> Path:
    """Fresh script, no video, straight to the supplier's voice.

    This is the cheap high-value path: one API call, no ASR, no translation, no
    timing work. New stock or a new offer becomes a new ad without a reshoot.
    """
    audio_bytes, _ = _synthesize(
        text,
        settings=settings,
        provider=provider,
        supplier_id=supplier_id,
        target_language=target_language,
        work=out_path.parent,
        stem=out_path.stem,
        as_path=False,
    )
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_bytes(audio_bytes)
    return out_path


# -------------------------------------------------------------------- shared
# Unicode blocks for the scripts we synthesise into.
_NATIVE_BLOCKS = {
    "hi": (0x0900, 0x097F),  # Devanagari
    "mr": (0x0900, 0x097F),
    "bn": (0x0980, 0x09FF),
    "pa": (0x0A00, 0x0A7F),
    "gu": (0x0A80, 0x0AFF),
    "od": (0x0B00, 0x0B7F),
    "ta": (0x0B80, 0x0BFF),
    "te": (0x0C00, 0x0C7F),
    "kn": (0x0C80, 0x0CFF),
    "ml": (0x0D00, 0x0D7F),
}


def native_script_ratio(text: str, language: str) -> float:
    """Fraction of letters already in the target's native script."""
    block = _NATIVE_BLOCKS.get(language.split("-")[0])
    if not block:
        return 1.0
    lo, hi = block
    native = sum(lo <= ord(c) <= hi for c in text)
    latin = sum(c.isascii() and c.isalpha() for c in text)
    total = native + latin
    return native / total if total else 1.0


_LANGUAGE_NAMES = {
    "hi": "Devanagari (Hindi)", "ta": "Tamil", "te": "Telugu", "kn": "Kannada",
    "ml": "Malayalam", "bn": "Bengali", "gu": "Gujarati", "mr": "Devanagari (Marathi)",
    "pa": "Gurmukhi (Punjabi)", "od": "Odia",
}


def _force_native_script(
    text: str,
    target_language: str,
    sarvam: SarvamClient,
    warnings: list[str],
    *,
    chat_model: str = "sarvam-105b",
) -> str:
    """Guarantee native script, transliterating if the LLM ignored the rule.

    sarvam-105b reliably returns romanised Tanglish/Hinglish no matter how firmly
    the prompt asks for Devanagari or Tamil script, and romanised input measurably
    degrades synthesis. So we measure the output and fix it deterministically
    instead of trusting the model.
    """
    lang = target_language.split("-")[0]
    if lang not in _NATIVE_BLOCKS or lang == "en":
        return text

    ratio = native_script_ratio(text, lang)
    if ratio >= 0.30:
        return text

    language_name = _LANGUAGE_NAMES.get(lang, lang)

    # Two rescues, tried in order. Both are best-effort: a rescue step must never
    # take down a run that already has usable copy, since romanised audio beats
    # no audio at all.
    #
    # 1. A dedicated LLM call. The main copy prompt juggles "native script"
    #    against "keep English retail words in Latin" and the English rule wins,
    #    so a single-purpose call does much better (measured 0% -> 80%).
    # 2. /transliterate, which is deterministic but 500s on long code-mixed input.
    attempts: list[tuple[str, str]] = []
    try:
        attempts.append((
            "a dedicated script-conversion pass",
            sarvam.chat(
                NATIVE_SCRIPT_SYSTEM,
                native_script_prompt(text, language_name=language_name),
                model=chat_model,
                temperature=0.2,
            ),
        ))
    except SarvamError as exc:
        warnings.append(f"script-conversion pass failed: {exc}")

    if not attempts or native_script_ratio(attempts[-1][1], lang) < 0.30:
        try:
            attempts.append((
                "Sarvam transliteration",
                sarvam.transliterate(text, target_language_code=target_language),
            ))
        except SarvamError as exc:
            warnings.append(f"transliteration failed: {exc}")

    best_label, best_text, best_ratio = None, text, ratio
    for label, candidate in attempts:
        if not candidate:
            continue
        candidate_ratio = native_script_ratio(candidate, lang)
        if candidate_ratio > best_ratio:
            best_label, best_text, best_ratio = label, candidate, candidate_ratio

    if best_label is None:
        warnings.append(
            f"the script is only {ratio:.0%} {language_name} and every attempt to "
            "convert it failed. Speaking it romanised, which will hurt "
            "pronunciation."
        )
        return text

    warnings.append(
        f"the LLM returned romanised text ({ratio:.0%} {language_name}), fixed by "
        f"{best_label} ({best_ratio:.0%})"
    )
    return _sanitize_for_speech(best_text)


def _sanitize_for_speech(text: str) -> str:
    """Strip markdown the LLM adds unbidden.

    sarvam-105b likes to wrap brand names in backticks. TTS reads the text
    verbatim, so a stray backtick or asterisk becomes an audible artefact.
    """
    import re

    text = re.sub(r"[`*_#]+", "", text)
    text = re.sub(r"^\s*(?:here'?s|final|output)\b.*?:\s*", "", text, flags=re.I)
    text = re.sub(r"[ \t]+", " ", text)
    return text.strip().strip('"').strip()


def _check_voice_available(
    provider: str, supplier_id: str | None, settings: Settings
) -> None:
    """Fail fast on voice problems, before any billable work happens."""
    if provider == "sarvam":
        return
    if provider != "elevenlabs":
        raise PipelineError(f"unknown provider {provider!r}, use elevenlabs or sarvam")

    _require_eleven(settings)
    if not supplier_id:
        raise PipelineError(
            "--supplier is required with the elevenlabs provider, so we know "
            "whose cloned voice to use. Run `enroll` first, or pass "
            "--provider sarvam to use a stock voice."
        )
    record = voices.get_voice(supplier_id)
    if not record:
        raise PipelineError(
            f"no enrolled voice for {supplier_id!r}. Run: "
            f"voicedub enroll <video> --supplier {supplier_id} "
            f"--name <name> --consent-by <name>"
        )
    if not record.consented:
        raise PipelineError(
            f"{supplier_id!r} has no consent recorded. Refusing to generate."
        )


def _synthesize(
    text: str,
    *,
    settings: Settings,
    provider: str,
    supplier_id: str | None,
    target_language: str,
    work: Path,
    stem: str,
    as_path: bool = True,
):
    """Render `text` to audio. Returns (path, voice_id) or (bytes, voice_id)."""
    work.mkdir(parents=True, exist_ok=True)

    if provider == "elevenlabs":
        if not supplier_id:
            raise PipelineError(
                "--supplier is required with the elevenlabs provider, so we know "
                "whose cloned voice to use. Run `enroll` first."
            )
        record = voices.get_voice(supplier_id)
        if not record:
            raise PipelineError(
                f"no enrolled voice for {supplier_id!r}. Run: "
                f"voicedub enroll <video> --supplier {supplier_id} ..."
            )
        if not record.consented:
            raise PipelineError(
                f"{supplier_id!r} has no consent recorded. Refusing to generate."
            )
        client = ElevenClient(_require_eleven(settings), model=settings.eleven_model)
        data = client.text_to_speech(
            text, record.voice_id, language_code=target_language.split("-")[0]
        )
        path = work / f"{stem}_raw.mp3"
        voice_id = record.voice_id

    elif provider == "sarvam":
        # Stock voice fallback. Useful as a control to hear what cloning buys
        # you, and as a way to run with no ElevenLabs key at all.
        client = SarvamClient(settings.sarvam_key)
        data = client.text_to_speech(
            text,
            speaker=settings.sarvam_speaker,
            target_language_code=target_language,
            dict_id=settings.dict_id,
        )
        path = work / f"{stem}_raw.wav"
        voice_id = f"sarvam:{settings.sarvam_speaker}"

    else:
        raise PipelineError(f"unknown provider {provider!r}, use elevenlabs or sarvam")

    if not as_path:
        return data, voice_id
    path.write_bytes(data)
    return path, voice_id


def _require_eleven(settings: Settings) -> str:
    if not settings.eleven_key:
        raise PipelineError(
            "ELEVENLABS_API_KEY is not set. Cloning needs an ElevenLabs Starter "
            "plan or above. Or pass --provider sarvam for a stock voice."
        )
    return settings.eleven_key


def _has_video(path: Path) -> bool:
    import subprocess

    proc = subprocess.run(
        [
            "ffprobe", "-v", "error", "-select_streams", "v:0",
            "-show_entries", "stream=codec_type", "-of", "csv=p=0", str(path),
        ],
        capture_output=True,
        text=True,
    )
    return "video" in proc.stdout
