"""Local registry of enrolled supplier voices, with consent records.

A cloned voice is a reusable asset: you enroll a supplier once and then every
future ad, in any language, is a single TTS call against the stored voice_id.
That makes this file the important one operationally, so it also carries the
consent record. Cloning someone's voice without recorded permission is not
something to leave implicit.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path

from .config import VOICES_DB


@dataclass
class VoiceRecord:
    supplier_id: str
    display_name: str
    provider: str  # "elevenlabs" | "sarvam"
    voice_id: str
    source_clip: str
    consent_by: str
    consent_note: str
    created_at: str

    @property
    def consented(self) -> bool:
        return bool(self.consent_by.strip())


def _load_raw(db_path: Path = VOICES_DB) -> dict[str, dict]:
    if not db_path.exists():
        return {}
    try:
        return json.loads(db_path.read_text())
    except json.JSONDecodeError as exc:
        raise RuntimeError(f"{db_path} is corrupt: {exc}") from exc


def save_voice(record: VoiceRecord, db_path: Path = VOICES_DB) -> None:
    data = _load_raw(db_path)
    data[record.supplier_id] = asdict(record)
    db_path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n")


def get_voice(supplier_id: str, db_path: Path = VOICES_DB) -> VoiceRecord | None:
    raw = _load_raw(db_path).get(supplier_id)
    return VoiceRecord(**raw) if raw else None


def list_voices(db_path: Path = VOICES_DB) -> list[VoiceRecord]:
    return [VoiceRecord(**v) for v in _load_raw(db_path).values()]


def remove_voice(supplier_id: str, db_path: Path = VOICES_DB) -> bool:
    data = _load_raw(db_path)
    if supplier_id not in data:
        return False
    del data[supplier_id]
    db_path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n")
    return True


def new_record(
    *,
    supplier_id: str,
    display_name: str,
    provider: str,
    voice_id: str,
    source_clip: Path,
    consent_by: str,
    consent_note: str = "",
) -> VoiceRecord:
    return VoiceRecord(
        supplier_id=supplier_id,
        display_name=display_name,
        provider=provider,
        voice_id=voice_id,
        source_clip=str(source_clip),
        consent_by=consent_by,
        consent_note=consent_note,
        created_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
    )
