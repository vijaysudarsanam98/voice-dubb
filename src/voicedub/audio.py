"""ffmpeg/ffprobe helpers: extraction, cleanup, timing, mixing."""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path


class AudioError(RuntimeError):
    pass


def require_ffmpeg() -> None:
    for tool in ("ffmpeg", "ffprobe"):
        if not shutil.which(tool):
            raise AudioError(f"{tool} not found on PATH. On macOS: brew install ffmpeg")


def _run(cmd: list[str]) -> None:
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        raise AudioError(
            f"command failed: {' '.join(cmd[:6])}...\n{proc.stderr[-1200:]}"
        )


def duration_seconds(path: Path) -> float:
    proc = subprocess.run(
        [
            "ffprobe", "-v", "error", "-show_entries", "format=duration",
            "-of", "json", str(path),
        ],
        capture_output=True,
        text=True,
    )
    if proc.returncode != 0:
        raise AudioError(f"ffprobe failed on {path}:\n{proc.stderr[-600:]}")
    try:
        return float(json.loads(proc.stdout)["format"]["duration"])
    except (KeyError, ValueError, TypeError) as exc:
        raise AudioError(f"could not read duration of {path}") from exc


def extract_audio(src: Path, dest: Path, *, sample_rate: int = 16000) -> Path:
    """Extract mono audio for ASR. Sarvam works best at 16 kHz."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    _run([
        "ffmpeg", "-y", "-i", str(src),
        "-vn", "-ac", "1", "-ar", str(sample_rate),
        "-c:a", "pcm_s16le", str(dest),
    ])
    return dest


def make_clone_clip(
    src: Path,
    dest: Path,
    *,
    start: float = 0.0,
    duration: float = 60.0,
    denoise: bool = True,
) -> Path:
    """Cut a clone reference clip and clean it up.

    ElevenLabs asks for roughly -23 to -18 dB RMS with a -3 dB true peak, so we
    normalise to that rather than leaving raw levels. We also high-pass out
    rumble and low-pass off hiss, then optionally run ffmpeg's FFT denoiser.

    This is deliberately light-touch: ElevenLabs' own `remove_background_noise`
    on the clone call does the heavy lifting for music beds.
    """
    dest.parent.mkdir(parents=True, exist_ok=True)
    chain = ["highpass=f=80", "lowpass=f=11000"]
    if denoise:
        chain.append("afftdn=nf=-25")
    chain.append("loudnorm=I=-20:TP=-3:LRA=7")

    _run([
        "ffmpeg", "-y", "-ss", str(start), "-t", str(duration), "-i", str(src),
        "-vn", "-ac", "1", "-ar", "44100",
        "-af", ",".join(chain),
        "-c:a", "libmp3lame", "-b:a", "192k",  # docs recommend MP3 192kbps+
        str(dest),
    ])
    return dest


def split_audio(
    src: Path, out_dir: Path, *, chunk_seconds: float = 25.0
) -> list[tuple[Path, float, float]]:
    """Split audio into chunks, returning (path, start, duration) for each.

    Sarvam's REST /speech-to-text rejects anything over 30 seconds ("use the
    batch API"), so longer clips have to be transcribed in pieces. 25s leaves
    headroom under that limit.
    """
    out_dir.mkdir(parents=True, exist_ok=True)
    for stale in out_dir.glob("chunk_*.wav"):
        stale.unlink()

    _run([
        "ffmpeg", "-y", "-i", str(src),
        "-f", "segment", "-segment_time", str(chunk_seconds),
        "-c", "copy", "-reset_timestamps", "1",
        str(out_dir / "chunk_%03d.wav"),
    ])

    chunks: list[tuple[Path, float, float]] = []
    start = 0.0
    for path in sorted(out_dir.glob("chunk_*.wav")):
        length = duration_seconds(path)
        chunks.append((path, start, length))
        start += length
    if not chunks:
        raise AudioError(f"splitting {src} produced no chunks")
    return chunks


def _atempo_chain(ratio: float) -> str:
    """Build an atempo filter chain. A single atempo only accepts 0.5-2.0, so
    larger corrections have to be split across several stages."""
    stages: list[float] = []
    remaining = ratio
    while remaining > 2.0:
        stages.append(2.0)
        remaining /= 2.0
    while remaining < 0.5:
        stages.append(0.5)
        remaining /= 0.5
    stages.append(remaining)
    return ",".join(f"atempo={s:.6f}" for s in stages)


def fit_to_duration(
    src: Path,
    dest: Path,
    target_seconds: float,
    *,
    max_speedup: float = 1.15,
    min_slowdown: float = 0.97,
) -> tuple[Path, float]:
    """Fit `src` to `target_seconds`, preferring silence over time-stretching.

    Returns the output path and the tempo ratio applied.

    Two asymmetric limits, because the two directions fail differently:

    - Dub too LONG: speed up, but only to `max_speedup`. Past about 15% a sales
      pitch starts to gabble. Beyond that we let it overrun and warn.
    - Dub too SHORT: do NOT slow it down to fill the gap. Slowing an energetic
      wholesale pitch by 20% makes it sound drugged, which is the one thing we
      are trying to preserve. Pad with trailing silence instead.
    """
    actual = duration_seconds(src)
    if target_seconds <= 0 or actual <= 0:
        raise AudioError("cannot fit audio with non-positive duration")

    dest.parent.mkdir(parents=True, exist_ok=True)
    ratio = actual / target_seconds

    if ratio < min_slowdown:
        # Shorter than the video: keep the performance, pad the tail.
        pad = target_seconds - actual
        _run([
            "ffmpeg", "-y", "-i", str(src),
            "-af", f"apad=pad_dur={pad:.3f}",
            str(dest),
        ])
        return dest, 1.0

    tempo = min(max_speedup, ratio)
    if abs(tempo - 1.0) < 0.01:
        shutil.copyfile(src, dest)
        return dest, 1.0

    _run([
        "ffmpeg", "-y", "-i", str(src),
        "-af", _atempo_chain(tempo),
        str(dest),
    ])
    return dest, tempo


def mix_under(
    voice: Path,
    bed: Path,
    dest: Path,
    *,
    bed_gain_db: float = -12.0,
) -> Path:
    """Lay `voice` over a background `bed`, ducked by `bed_gain_db`."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    _run([
        "ffmpeg", "-y", "-i", str(voice), "-i", str(bed),
        "-filter_complex",
        f"[1:a]volume={bed_gain_db}dB[bed];"
        f"[0:a][bed]amix=inputs=2:duration=first:dropout_transition=0[out]",
        "-map", "[out]", str(dest),
    ])
    return dest


def remux_onto_video(video: Path, audio: Path, dest: Path) -> Path:
    """Replace a video's audio track, copying the video stream untouched."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    _run([
        "ffmpeg", "-y", "-i", str(video), "-i", str(audio),
        "-map", "0:v:0", "-map", "1:a:0",
        "-c:v", "copy", "-c:a", "aac", "-b:a", "192k",
        "-shortest", str(dest),
    ])
    return dest
