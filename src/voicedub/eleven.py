"""ElevenLabs client: Instant Voice Cloning + cross-lingual TTS.

This is the piece Sarvam cannot do. Cloning is what makes the dub come out in
the supplier's own voice rather than a stock speaker.

Endpoints verified against elevenlabs.io/docs (2026-07). Auth is `xi-api-key`.
"""

from __future__ import annotations

from pathlib import Path

import requests

from .config import ELEVEN_BASE_URL, ELEVEN_TTS_MODEL

TIMEOUT = 300


class ElevenError(RuntimeError):
    pass


def _raise(resp: requests.Response, what: str) -> None:
    detail = resp.text[:600]
    hint = ""
    if resp.status_code == 401:
        hint = " (bad ELEVENLABS_API_KEY)"
    elif resp.status_code == 403:
        hint = (
            " (your plan may not include voice cloning; Instant Voice Cloning "
            "needs Starter or above)"
        )
    elif resp.status_code == 422:
        hint = " (validation error, check the audio file and field names)"
    elif resp.status_code == 429:
        hint = " (rate limited or out of credits)"
    raise ElevenError(f"{what} failed: HTTP {resp.status_code}{hint}\n{detail}")


class ElevenClient:
    def __init__(self, api_key: str, *, model: str = ELEVEN_TTS_MODEL):
        self._session = requests.Session()
        self._session.headers["xi-api-key"] = api_key
        self.model = model

    # ------------------------------------------------------------ cloning
    def clone_voice(
        self,
        name: str,
        clips: list[Path],
        *,
        description: str | None = None,
        remove_background_noise: bool = True,
    ) -> str:
        """POST /v1/voices/add -> voice_id.

        `remove_background_noise` is doing real work for us here: market footage
        has ambience and a music bed, and an IVC clone reproduces whatever noise
        it hears, permanently. Letting ElevenLabs strip it server-side saves a
        local Demucs install.

        Their guidance: 1-2 minutes of clean, consistent, single-speaker audio.
        More than 2-3 minutes can make the clone LESS stable, so do not pile on
        every video you have of the supplier.
        """
        if not clips:
            raise ElevenError("no audio clips given to clone from")

        files = []
        handles = []
        try:
            for clip in clips:
                fh = clip.open("rb")
                handles.append(fh)
                files.append(("files", (clip.name, fh, "audio/mpeg")))
            data: dict[str, str] = {
                "name": name,
                "remove_background_noise": str(remove_background_noise).lower(),
            }
            if description:
                data["description"] = description
            resp = self._session.post(
                f"{ELEVEN_BASE_URL}/v1/voices/add",
                files=files,
                data=data,
                timeout=TIMEOUT,
            )
        finally:
            for fh in handles:
                fh.close()

        if resp.status_code >= 400:
            _raise(resp, "voice clone")
        payload = resp.json()
        voice_id = payload.get("voice_id")
        if not voice_id:
            raise ElevenError(f"no voice_id in response: {payload}")
        return voice_id

    def delete_voice(self, voice_id: str) -> None:
        """DELETE /v1/voices/{voice_id}. Custom voice slots are capped per plan,
        so retiring a supplier's voice after their ads ship is a real need."""
        resp = self._session.delete(
            f"{ELEVEN_BASE_URL}/v1/voices/{voice_id}", timeout=TIMEOUT
        )
        if resp.status_code >= 400:
            _raise(resp, "delete voice")

    # ------------------------------------------------------------ synthesis
    def text_to_speech(
        self,
        text: str,
        voice_id: str,
        *,
        language_code: str | None = "hi",
        stability: float = 0.35,
        similarity_boost: float = 0.85,
        style: float = 0.45,
        speed: float = 1.0,
        use_speaker_boost: bool = True,
        output_format: str = "mp3_44100_128",
        previous_text: str | None = None,
        next_text: str | None = None,
    ) -> bytes:
        """POST /v1/text-to-speech/{voice_id} -> audio bytes.

        Settings tuned for wholesale ad energy rather than audiobook calm:
          stability low  -> more expressive and variable delivery
          similarity high-> stays close to the cloned voice
          style up       -> exaggerates the speaker's own manner

        `previous_text` / `next_text` give the model surrounding context so
        prosody flows across segment boundaries instead of resetting flat.
        """
        body: dict = {
            "text": text,
            "model_id": self.model,
            "voice_settings": {
                "stability": stability,
                "similarity_boost": similarity_boost,
                "style": style,
                "speed": speed,
                "use_speaker_boost": use_speaker_boost,
            },
        }
        if language_code:
            body["language_code"] = language_code
        if previous_text:
            body["previous_text"] = previous_text
        if next_text:
            body["next_text"] = next_text

        resp = self._session.post(
            f"{ELEVEN_BASE_URL}/v1/text-to-speech/{voice_id}",
            params={"output_format": output_format},
            json=body,
            timeout=TIMEOUT,
        )
        if resp.status_code >= 400:
            _raise(resp, "text-to-speech")
        if not resp.content:
            raise ElevenError("text-to-speech returned empty audio")
        return resp.content
