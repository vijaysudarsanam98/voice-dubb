"""Sarvam AI client: ASR, translation, and LLM script cleanup.

Endpoints verified against docs.sarvam.ai (2026-07). Auth is the
`api-subscription-key` header, and auth failures come back as 403, not 401.
"""

from __future__ import annotations

from pathlib import Path

import requests

from .config import (
    SARVAM_BASE_URL,
    STT_MODEL,
    TRANSLATE_MODEL,
    TRANSLATE_MAX_CHARS,
    TTS_MAX_CHARS,
    TTS_MODEL,
)

TIMEOUT = 180


class SarvamError(RuntimeError):
    pass


def _check(resp: requests.Response, what: str) -> dict:
    if resp.status_code >= 400:
        detail = resp.text[:600]
        hint = ""
        if resp.status_code == 403:
            hint = " (Sarvam returns 403 for a bad or unauthorised API key)"
        elif resp.status_code == 429:
            hint = " (quota exceeded or rate limited)"
        raise SarvamError(f"{what} failed: HTTP {resp.status_code}{hint}\n{detail}")
    try:
        return resp.json()
    except ValueError as exc:
        raise SarvamError(f"{what} returned non-JSON: {resp.text[:300]}") from exc


class SarvamClient:
    def __init__(self, api_key: str):
        self._session = requests.Session()
        self._session.headers["api-subscription-key"] = api_key

    # ------------------------------------------------------------ ASR
    def transcribe(
        self,
        audio_path: Path,
        *,
        language_code: str = "ta-IN",
        mode: str = "codemix",
        model: str = STT_MODEL,
    ) -> dict:
        """POST /speech-to-text.

        `mode="codemix"` keeps English words (brand names like abco, Rexine) in
        Latin script and Tamil in Tamil script, which is what we want before
        translating. Note `mode="translate"` would give ENGLISH, not Hindi.

        The REST endpoint has no timestamp option; word-level timing does not
        exist on any Sarvam endpoint, and the Batch API only gives chunk-level.
        """
        with audio_path.open("rb") as fh:
            resp = self._session.post(
                f"{SARVAM_BASE_URL}/speech-to-text",
                files={"file": (audio_path.name, fh, "audio/wav")},
                data={"model": model, "mode": mode, "language_code": language_code},
                timeout=TIMEOUT,
            )
        return _check(resp, "speech-to-text")

    # ------------------------------------------------------------ Translation
    def translate(
        self,
        text: str,
        *,
        source_language_code: str = "ta-IN",
        target_language_code: str = "hi-IN",
        mode: str = "code-mixed",
        speaker_gender: str = "Male",
        model: str = TRANSLATE_MODEL,
    ) -> str:
        """POST /translate, chunked to mayura:v1's 1000 character limit.

        `mode="code-mixed"` leaves English brand and product words alone instead
        of translating "Rexine" into something unrecognisable.
        """
        out: list[str] = []
        for chunk in _split_for_limit(text, TRANSLATE_MAX_CHARS):
            resp = self._session.post(
                f"{SARVAM_BASE_URL}/translate",
                json={
                    "input": chunk,
                    "source_language_code": source_language_code,
                    "target_language_code": target_language_code,
                    "model": model,
                    "mode": mode,
                    "speaker_gender": speaker_gender,
                },
                timeout=TIMEOUT,
            )
            payload = _check(resp, "translate")
            out.append(payload.get("translated_text", ""))
        return " ".join(p for p in out if p).strip()

    def transliterate(
        self,
        text: str,
        *,
        target_language_code: str,
        source_language_code: str = "en-IN",
        numerals_format: str = "international",
    ) -> str:
        """POST /transliterate: romanised text -> native script, same sounds.

        This exists because sarvam-105b ignores instructions to write in native
        script and keeps returning romanised Tanglish/Hinglish. Rather than trust
        the prompt, we convert deterministically afterwards.

        Note this also transliterates genuine English words, so "wholesale"
        becomes native-script "wholesale". For TTS that is usually an
        improvement: it is how the speaker would actually pronounce it.
        """
        out: list[str] = []
        for chunk in _split_for_limit(text, TRANSLATE_MAX_CHARS):
            resp = self._session.post(
                f"{SARVAM_BASE_URL}/transliterate",
                json={
                    "input": chunk,
                    "source_language_code": source_language_code,
                    "target_language_code": target_language_code,
                    "numerals_format": numerals_format,
                },
                timeout=TIMEOUT,
            )
            payload = _check(resp, "transliterate")
            out.append(payload.get("transliterated_text", ""))
        return " ".join(p for p in out if p).strip()

    # ------------------------------------------------------------ LLM
    def chat(
        self,
        system: str,
        user: str,
        *,
        model: str,
        temperature: float = 0.4,
        max_tokens: int = 4000,
        reasoning_effort: str | None = None,
    ) -> str:
        """POST /v1/chat/completions (OpenAI-compatible).

        sarvam-105b is a REASONING model, and reasoning must be switched OFF for
        this job. Measured on our own ad-copy prompt:

          effort          tokens  reasoning  content  native script
          default/medium    3000   10.5k ch      0    -
          "low"             2562    9.3k ch    927    0%   (romanised)
          null (disabled)    327       0 ch   1169   80%   (correct)

        Two separate failures with reasoning on. It spends the whole token budget
        thinking and returns `content: null`, and when it does answer it talks
        itself out of the native-script instruction. Disabled it is 8x cheaper
        and actually follows the prompt.

        `reasoning_effort=None` sends an explicit JSON null, which is how the API
        spells "disabled". Pass "low"/"medium"/"high" only if you want it back.
        """
        body: dict = {
            "model": model,
            "temperature": temperature,
            "max_tokens": max_tokens,
            "reasoning_effort": reasoning_effort,  # None -> JSON null -> off
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
        }

        resp = self._session.post(
            f"{SARVAM_BASE_URL}/v1/chat/completions", json=body, timeout=TIMEOUT
        )
        payload = _check(resp, "chat completion")
        try:
            choice = payload["choices"][0]
        except (KeyError, IndexError) as exc:
            raise SarvamError(f"unexpected chat response shape: {payload}") from exc

        content = (choice.get("message") or {}).get("content")
        if content:
            return content.strip()

        finish = choice.get("finish_reason")
        usage = payload.get("usage") or {}
        raise SarvamError(
            f"{model} returned no content (finish_reason={finish!r}, "
            f"completion_tokens={usage.get('completion_tokens')}). "
            "This usually means reasoning consumed the whole token budget: "
            "raise max_tokens or lower reasoning_effort."
        )

    # ------------------------------------------------------------ TTS (fallback)
    def text_to_speech(
        self,
        text: str,
        *,
        speaker: str,
        target_language_code: str = "hi-IN",
        pace: float = 1.0,
        temperature: float = 0.6,
        sample_rate: int = 24000,
        dict_id: str | None = None,
    ) -> bytes:
        """POST /text-to-speech with bulbul:v3. Stock voices only.

        bulbul:v3 supports pace + temperature. It does NOT support pitch,
        loudness, SSML, or any emotion parameter.
        """
        if len(text) > TTS_MAX_CHARS:
            raise SarvamError(
                f"text is {len(text)} chars, bulbul:v3 caps at {TTS_MAX_CHARS}"
            )
        body: dict = {
            "text": text,
            "target_language_code": target_language_code,
            "model": TTS_MODEL,
            "speaker": speaker,
            "pace": pace,
            "temperature": temperature,
            "speech_sample_rate": str(sample_rate),
            "output_audio_codec": "wav",
        }
        if dict_id:
            body["dict_id"] = dict_id
        resp = self._session.post(
            f"{SARVAM_BASE_URL}/text-to-speech", json=body, timeout=TIMEOUT
        )
        payload = _check(resp, "text-to-speech")
        audios = payload.get("audios") or []
        if not audios:
            raise SarvamError(f"no audio returned: {payload}")
        import base64

        return b"".join(base64.b64decode(a) for a in audios)

    # ------------------------------------------------- Pronunciation dictionary
    def create_pronunciation_dictionary(self, json_path: Path) -> str:
        """POST /text-to-speech/pronunciation-dictionary -> dictionary_id.

        Limits: 10 dictionaries per account, 100 words each. bulbul:v3 only.
        """
        with json_path.open("rb") as fh:
            resp = self._session.post(
                f"{SARVAM_BASE_URL}/text-to-speech/pronunciation-dictionary",
                files={"file": (json_path.name, fh, "application/json")},
                timeout=TIMEOUT,
            )
        payload = _check(resp, "create pronunciation dictionary")
        dict_id = payload.get("dictionary_id")
        if not dict_id:
            raise SarvamError(f"no dictionary_id in response: {payload}")
        return dict_id


def _split_for_limit(text: str, limit: int) -> list[str]:
    """Split on sentence boundaries, packing up to `limit` characters."""
    text = text.strip()
    if len(text) <= limit:
        return [text] if text else []

    import re

    pieces = re.split(r"(?<=[।.!?])\s+", text)
    chunks: list[str] = []
    buf = ""
    for piece in pieces:
        # A single sentence longer than the limit has to be hard-split.
        while len(piece) > limit:
            if buf:
                chunks.append(buf)
                buf = ""
            cut = piece.rfind(" ", 0, limit)
            cut = cut if cut > 0 else limit
            chunks.append(piece[:cut].strip())
            piece = piece[cut:].strip()
        if not buf:
            buf = piece
        elif len(buf) + 1 + len(piece) <= limit:
            buf = f"{buf} {piece}"
        else:
            chunks.append(buf)
            buf = piece
    if buf:
        chunks.append(buf)
    return [c for c in chunks if c]
