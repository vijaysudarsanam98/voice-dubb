"""Runtime configuration, loaded from .env / environment.

Model names and limits below were verified against the live docs (2026-07):
  docs.sarvam.ai/llms.txt  +  elevenlabs.io/docs/llms.txt
Notable gotchas that shaped this file:
  - Sarvam Saaras `mode="translate"` outputs ENGLISH only, so Tamil -> Hindi
    needs STT then a separate /translate call.
  - Sarvam has no public voice cloning and no SSML/emotion params, which is why
    the voice comes from ElevenLabs.
  - Sarvam-M is deprecated; the chat models are sarvam-105b / sarvam-30b.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

REPO_ROOT = Path(__file__).resolve().parents[2]
VOICES_DB = REPO_ROOT / "voices.json"

load_dotenv(REPO_ROOT / ".env")

# ---------------------------------------------------------------- Sarvam
SARVAM_BASE_URL = "https://api.sarvam.ai"
STT_MODEL = "saaras:v3"
TRANSLATE_MODEL = "mayura:v1"
CHAT_MODEL = "sarvam-105b"
TTS_MODEL = "bulbul:v3"

TTS_MAX_CHARS = 2500       # bulbul:v3
TRANSLATE_MAX_CHARS = 1000  # mayura:v1

# ---------------------------------------------------------------- ElevenLabs
ELEVEN_BASE_URL = "https://api.elevenlabs.io"
ELEVEN_TTS_MODEL = "eleven_multilingual_v2"

# Instant Voice Cloning guidance, straight from their docs: 1-2 min is ideal and
# going past 2-3 min can actively destabilise the clone.
CLONE_TARGET_SECONDS = 60
CLONE_MAX_SECONDS = 150

BULBUL_V3_SPEAKERS = (
    "shubh", "aditya", "ritu", "priya", "neha", "rahul", "pooja", "rohan",
    "simran", "kavya", "amit", "dev", "ishita", "shreya", "ratan", "varun",
    "manan", "sumit", "roopa", "kabir", "aayan", "ashutosh", "advait", "anand",
    "tanya", "tarun", "sunny", "mani", "gokul", "vijay", "shruti", "suhani",
    "mohit", "kavitha", "rehan", "soham", "rupali",
)


class ConfigError(RuntimeError):
    pass


@dataclass(frozen=True)
class Settings:
    sarvam_key: str
    eleven_key: str | None = None
    # Fallback stock voice, used by `--provider sarvam`.
    sarvam_speaker: str = "vijay"
    chat_model: str = CHAT_MODEL
    eleven_model: str = ELEVEN_TTS_MODEL
    dict_id: str | None = None

    @classmethod
    def load(cls, *, require_eleven: bool = False) -> "Settings":
        sarvam_key = os.getenv("SARVAM_API_KEY", "").strip()
        if not sarvam_key:
            raise ConfigError(
                "SARVAM_API_KEY is not set. Copy .env.example to .env and add your key."
            )

        eleven_key = os.getenv("ELEVENLABS_API_KEY", "").strip() or None
        if require_eleven and not eleven_key:
            raise ConfigError(
                "ELEVENLABS_API_KEY is not set. Voice cloning needs an ElevenLabs "
                "Starter plan or above (the free tier has no cloning). "
                "Set it in .env, or pass --provider sarvam to use a stock voice."
            )

        speaker = os.getenv("SARVAM_TTS_SPEAKER", "vijay").strip().lower()
        if speaker not in BULBUL_V3_SPEAKERS:
            raise ConfigError(
                f"{speaker!r} is not a bulbul:v3 speaker. "
                f"Valid: {', '.join(BULBUL_V3_SPEAKERS)}"
            )

        return cls(
            sarvam_key=sarvam_key,
            eleven_key=eleven_key,
            sarvam_speaker=speaker,
            chat_model=os.getenv("SARVAM_CHAT_MODEL", CHAT_MODEL).strip(),
            eleven_model=os.getenv("ELEVENLABS_MODEL", ELEVEN_TTS_MODEL).strip(),
            dict_id=os.getenv("SARVAM_PRON_DICT_ID", "").strip() or None,
        )
