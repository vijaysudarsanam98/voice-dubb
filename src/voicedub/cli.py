"""Command line entry point.

    python -m voicedub enroll  clip.mp4 --supplier s001 --name "Murugan" --consent-by "Murugan"
    python -m voicedub dub     clip.mp4 --supplier s001
    python -m voicedub speak   "…"      --supplier s001 --out out/promo.mp3
    python -m voicedub voices
    python -m voicedub check
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from . import pipeline, voices
from .audio import AudioError, require_ffmpeg
from .config import BULBUL_V3_SPEAKERS, ConfigError, Settings
from .eleven import ElevenError
from .sarvam import SarvamError


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="voicedub",
        description="Dub Indian-language supplier videos into other languages "
        "in the supplier's own voice.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    # ---------------------------------------------------------------- enroll
    p_enroll = sub.add_parser(
        "enroll",
        help="clone a supplier's voice from one clean 60s window (once per supplier)",
    )
    p_enroll.add_argument("media", type=Path, help="source video or audio file")
    p_enroll.add_argument("--supplier", required=True, help="stable supplier id")
    p_enroll.add_argument("--name", required=True, help="display name")
    p_enroll.add_argument(
        "--consent-by",
        required=True,
        help="who gave permission to clone this voice (recorded, required)",
    )
    p_enroll.add_argument("--consent-note", default="", help="how consent was given")
    p_enroll.add_argument(
        "--start", type=float, default=0.0,
        help="seconds into the file to start the reference clip. Pick his most "
             "energetic clean stretch: the clone copies the manner of this clip.",
    )
    p_enroll.add_argument(
        "--duration", type=float, default=60.0,
        help="reference clip length in seconds (default 60; over 150 is refused)",
    )

    # ------------------------------------------------------------------- dub
    p_dub = sub.add_parser("dub", help="dub a video into the target language")
    p_dub.add_argument("media", type=Path)
    p_dub.add_argument("--supplier", help="enrolled supplier id (cloned voice)")
    p_dub.add_argument("--out", type=Path, default=Path("out"))
    p_dub.add_argument("--from-lang", default="ta-IN", dest="source_language")
    p_dub.add_argument("--to-lang", default="hi-IN", dest="target_language")
    p_dub.add_argument(
        "--provider", choices=("elevenlabs", "sarvam"), default="elevenlabs",
        help="elevenlabs = the supplier's cloned voice; sarvam = stock voice",
    )
    p_dub.add_argument(
        "--brands", default=",".join(pipeline.DEFAULT_BRANDS),
        help="comma-separated names that must survive translation untouched",
    )
    p_dub.add_argument(
        "--raw-translation", action="store_true", dest="skip_cleanup",
        help="skip the LLM ad-copy pass and speak the raw translation",
    )
    p_dub.add_argument("--no-video", action="store_true", help="write audio only")
    p_dub.add_argument(
        "--format", choices=("mp3", "wav"), default="mp3", dest="audio_format",
        help="output audio format (default mp3)",
    )
    p_dub.add_argument(
        "--allow-romanised", action="store_true", dest="allow_romanised",
        help="skip the transliteration guard and speak romanised text as-is",
    )
    p_dub.add_argument(
        "--script-file", type=Path,
        help="use this ad copy instead of transcribing the video. Romanised "
             "Tanglish is fine. Skips ASR and translation entirely.",
    )
    p_dub.add_argument(
        "--script", help="same as --script-file but inline, or - for stdin"
    )

    # ----------------------------------------------------------------- speak
    p_speak = sub.add_parser(
        "speak", help="speak a fresh script in an enrolled supplier's voice"
    )
    p_speak.add_argument("text", help="the script, or - to read stdin")
    p_speak.add_argument("--supplier")
    p_speak.add_argument("--out", type=Path, required=True)
    p_speak.add_argument("--lang", default="hi-IN", dest="target_language")
    p_speak.add_argument(
        "--provider", choices=("elevenlabs", "sarvam"), default="elevenlabs"
    )

    # ---------------------------------------------------------------- voices
    sub.add_parser("voices", help="list enrolled supplier voices")

    p_forget = sub.add_parser(
        "forget", help="delete an enrolled voice locally and at the provider"
    )
    p_forget.add_argument("supplier")
    p_forget.add_argument(
        "--keep-remote", action="store_true",
        help="only remove the local record, leave the provider's voice in place",
    )

    # ----------------------------------------------------------------- check
    sub.add_parser("check", help="verify ffmpeg, keys and stock speaker config")

    return parser


def _cmd_enroll(args, settings: Settings) -> int:
    record = pipeline.enroll(
        args.media,
        supplier_id=args.supplier,
        display_name=args.name,
        consent_by=args.consent_by,
        consent_note=args.consent_note,
        settings=settings,
        start=args.start,
        duration=args.duration,
    )
    print(f"cloned {record.display_name}")
    print(f"  voice_id     {record.voice_id}")
    print(f"  reference    {record.source_clip}")
    print(f"  consent      {record.consent_by}")
    print(f"\nNext: python -m voicedub dub <video> --supplier {record.supplier_id}")
    return 0


def _cmd_dub(args, settings: Settings) -> int:
    script: str | None = None
    if args.script_file:
        if not args.script_file.exists():
            print(f"error: no such script file: {args.script_file}", file=sys.stderr)
            return 2
        script = args.script_file.read_text().strip()
    elif args.script:
        script = sys.stdin.read().strip() if args.script == "-" else args.script
    if script is not None and not script:
        print("error: the script is empty", file=sys.stderr)
        return 2

    result = pipeline.dub(
        args.media,
        settings=settings,
        supplier_id=args.supplier,
        out_dir=args.out,
        source_language=args.source_language,
        target_language=args.target_language,
        brands=[b.strip() for b in args.brands.split(",") if b.strip()],
        provider=args.provider,
        skip_cleanup=args.skip_cleanup,
        write_video=not args.no_video,
        script=script,
        audio_format=args.audio_format,
        force_native_script=not args.allow_romanised,
    )
    label = "supplied script" if script else f"source transcript ({args.source_language})"
    print(f"\n{label}:\n  {result.transcript}")
    print(f"\nfinal script ({args.target_language}):\n  {result.hindi_final}")
    print(
        f"\ntiming: source {result.source_seconds:.1f}s -> dub "
        f"{result.dub_seconds:.1f}s (tempo {result.tempo_ratio:.2f}x)"
    )
    print(f"\naudio  {result.audio_path}")
    if result.video_path:
        print(f"video  {result.video_path}")
    for warning in result.warnings:
        print(f"\nwarning: {warning}")
    print("\nHave the supplier approve this before it ships.")
    return 0


def _cmd_speak(args, settings: Settings) -> int:
    text = sys.stdin.read().strip() if args.text == "-" else args.text
    if not text:
        print("error: empty script", file=sys.stderr)
        return 2
    out = pipeline.speak(
        text,
        settings=settings,
        out_path=args.out,
        supplier_id=args.supplier,
        provider=args.provider,
        target_language=args.target_language,
    )
    print(f"wrote {out}")
    return 0


def _cmd_voices() -> int:
    records = voices.list_voices()
    if not records:
        print("no enrolled voices yet. Start with `voicedub enroll`.")
        return 0
    for record in records:
        flag = "" if record.consented else "  [NO CONSENT ON RECORD]"
        print(
            f"{record.supplier_id:<12} {record.display_name:<22} "
            f"{record.provider:<11} {record.voice_id}{flag}"
        )
    return 0


def _cmd_forget(args, settings: Settings) -> int:
    record = voices.get_voice(args.supplier)
    if not record:
        print(f"no such supplier: {args.supplier}", file=sys.stderr)
        return 1
    if not args.keep_remote and record.provider == "elevenlabs":
        if settings.eleven_key:
            from .eleven import ElevenClient

            ElevenClient(settings.eleven_key).delete_voice(record.voice_id)
            print(f"deleted remote voice {record.voice_id}")
        else:
            print("no ELEVENLABS_API_KEY, leaving the remote voice in place")
    voices.remove_voice(args.supplier)
    print(f"forgot {args.supplier}")
    return 0


def _cmd_check() -> int:
    ok = True
    try:
        require_ffmpeg()
        print("ok    ffmpeg and ffprobe found")
    except AudioError as exc:
        ok = False
        print(f"FAIL  {exc}")

    try:
        settings = Settings.load()
        print(f"ok    SARVAM_API_KEY set ({len(settings.sarvam_key)} chars)")
        print(f"ok    stock speaker {settings.sarvam_speaker!r} is a valid bulbul:v3 voice")
        if settings.eleven_key:
            print(f"ok    ELEVENLABS_API_KEY set ({len(settings.eleven_key)} chars)")
        else:
            ok = False
            print(
                "FAIL  ELEVENLABS_API_KEY not set. Cloned voices need it "
                "(Starter plan or above). Stock voices still work with "
                "--provider sarvam."
            )
    except ConfigError as exc:
        ok = False
        print(f"FAIL  {exc}")

    print(f"\n      {len(BULBUL_V3_SPEAKERS)} stock bulbul:v3 voices available")
    print(f"      {len(voices.list_voices())} supplier voice(s) enrolled")
    return 0 if ok else 1


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)

    if args.command == "check":
        return _cmd_check()
    if args.command == "voices":
        return _cmd_voices()

    try:
        settings = Settings.load(
            require_eleven=getattr(args, "provider", None) == "elevenlabs"
            or args.command == "enroll"
        )
    except ConfigError as exc:
        print(f"config error: {exc}", file=sys.stderr)
        return 2

    handlers = {
        "enroll": lambda: _cmd_enroll(args, settings),
        "dub": lambda: _cmd_dub(args, settings),
        "speak": lambda: _cmd_speak(args, settings),
        "forget": lambda: _cmd_forget(args, settings),
    }
    try:
        return handlers[args.command]()
    except (pipeline.PipelineError, SarvamError, ElevenError, AudioError) as exc:
        print(f"\nerror: {exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("\ninterrupted", file=sys.stderr)
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
