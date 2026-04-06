from __future__ import annotations

import argparse
import random
import re
import subprocess
import time
from pathlib import Path
from typing import Any

from openai import OpenAI
from yt_dlp import YoutubeDL
from youtube_transcript_api import YouTubeTranscriptApi

from src.common import read_jsonl, write_jsonl
from src.settings import get_optional_env, get_required_env

try:
    from youtube_transcript_api._errors import (
        CouldNotRetrieveTranscript,
        IpBlocked,
        NoTranscriptFound,
        TranscriptsDisabled,
        VideoUnavailable,
    )
except Exception:  # pragma: no cover
    CouldNotRetrieveTranscript = Exception  # type: ignore
    IpBlocked = Exception  # type: ignore
    NoTranscriptFound = Exception  # type: ignore
    TranscriptsDisabled = Exception  # type: ignore
    VideoUnavailable = Exception  # type: ignore

NOISE_RE = re.compile(r"\[[^\]]+\]")
WS_RE = re.compile(r"\s+")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Fetch transcripts for video catalog.")
    parser.add_argument("--input", default="data/videos.jsonl", help="Input videos JSONL.")
    parser.add_argument("--output", default="data/transcripts.jsonl", help="Output transcripts JSONL.")
    parser.add_argument("--languages", default="en,en-US,en-GB", help="Comma-separated preferred languages.")
    parser.add_argument("--max-attempts", type=int, default=3, help="Max retry attempts for transcript API.")
    parser.add_argument(
        "--fallback-mode",
        choices=("none", "openai-audio"),
        default="openai-audio",
        help="Fallback provider when YouTube subtitles are missing or blocked.",
    )
    parser.add_argument("--transcription-model", default="", help="Override transcription model.")
    parser.add_argument("--audio-dir", default="data/audio", help="Temporary audio download directory.")
    parser.add_argument("--keep-audio", action="store_true", help="Keep downloaded audio files after transcription.")
    parser.add_argument("--limit", type=int, default=0, help="Optional number of videos to process.")
    return parser.parse_args()


def clean_text(text: str) -> str:
    text = NOISE_RE.sub(" ", text)
    text = WS_RE.sub(" ", text)
    return text.strip()


def object_get(value: Any, key: str, default: Any = None) -> Any:
    if isinstance(value, dict):
        return value.get(key, default)
    return getattr(value, key, default)


def fetch_transcript_via_api(video_id: str, languages: list[str], max_attempts: int) -> tuple[str, list[dict[str, Any]], str | None]:
    api = YouTubeTranscriptApi()
    for attempt in range(1, max_attempts + 1):
        try:
            segments = api.fetch(video_id, languages=languages)
            cleaned_segments: list[dict[str, Any]] = []
            for segment in segments:
                text = clean_text(object_get(segment, "text", ""))
                if not text:
                    continue
                start = float(object_get(segment, "start", 0.0))
                end = float(object_get(segment, "end", start))
                cleaned_segments.append(
                    {
                        "start": start,
                        "duration": max(0.0, end - start),
                        "text": text,
                    }
                )
            return "ok", cleaned_segments, None
        except (NoTranscriptFound, TranscriptsDisabled, VideoUnavailable) as exc:
            return "missing", [], f"{type(exc).__name__}: {exc}"
        except (IpBlocked, CouldNotRetrieveTranscript) as exc:
            if attempt >= max_attempts:
                return "failed", [], f"{type(exc).__name__}: {exc}"
        except Exception as exc:
            if attempt >= max_attempts:
                return "failed", [], f"{type(exc).__name__}: {exc}"

        sleep_seconds = min(8, (2 ** (attempt - 1)) + random.random())
        time.sleep(sleep_seconds)

    return "failed", [], "Unknown transcript API failure"


def download_audio(video_url: str, video_id: str, audio_dir: Path) -> Path:
    audio_dir.mkdir(parents=True, exist_ok=True)
    output_template = str(audio_dir / f"{video_id}.%(ext)s")
    options = {
        "format": "worstaudio[ext=m4a]/worstaudio[ext=webm]/worstaudio[acodec!=none]/bestaudio[ext=m4a]/bestaudio[ext=webm]/bestaudio/best",
        "outtmpl": {"default": output_template},
        "quiet": True,
        "no_warnings": True,
        "noprogress": True,
        "restrictfilenames": True,
        "concurrent_fragment_downloads": 1,
    }

    with YoutubeDL(options) as ydl:
        info = ydl.extract_info(video_url, download=True)
        prepared = Path(ydl.prepare_filename(info))

    if prepared.exists():
        return prepared

    candidates = sorted(audio_dir.glob(f"{video_id}.*"), key=lambda item: item.stat().st_mtime, reverse=True)
    if candidates:
        return candidates[0]
    raise FileNotFoundError(f"Audio download missing for {video_id}")


def compress_audio_for_upload(audio_path: Path, max_bytes: int = 24 * 1024 * 1024) -> tuple[Path, bool]:
    if audio_path.stat().st_size <= max_bytes:
        return audio_path, False

    compressed_path = audio_path.with_suffix(".transcribe.mp3")
    command = [
        "ffmpeg",
        "-y",
        "-i",
        str(audio_path),
        "-vn",
        "-ac",
        "1",
        "-ar",
        "16000",
        "-b:a",
        "32k",
        str(compressed_path),
    ]
    subprocess.run(command, check=True, capture_output=True)

    if compressed_path.stat().st_size > max_bytes:
        raise ValueError(f"Compressed audio still exceeds upload limit: {compressed_path.stat().st_size} bytes")

    return compressed_path, True


def transcribe_audio_file(audio_path: Path, model: str) -> list[dict[str, Any]]:
    client = OpenAI(api_key=get_required_env("OPENAI_API_KEY"))
    prepared_path, created_temp = compress_audio_for_upload(audio_path)
    try:
        with prepared_path.open("rb") as handle:
            transcript = client.audio.transcriptions.create(
                model=model,
                file=handle,
                response_format="verbose_json",
                timestamp_granularities=["segment"],
            )
    finally:
        if created_temp and prepared_path.exists():
            prepared_path.unlink()

    segments_raw = object_get(transcript, "segments", []) or []
    cleaned_segments: list[dict[str, Any]] = []
    for segment in segments_raw:
        text = clean_text(object_get(segment, "text", ""))
        if not text:
            continue
        start = float(object_get(segment, "start", 0.0))
        end = float(object_get(segment, "end", start))
        cleaned_segments.append(
            {
                "start": start,
                "duration": max(0.0, end - start),
                "text": text,
            }
        )

    if cleaned_segments:
        return cleaned_segments

    fallback_text = clean_text(object_get(transcript, "text", ""))
    if fallback_text:
        return [{"start": 0.0, "duration": 0.0, "text": fallback_text}]
    return []


def fetch_transcript_with_fallback(
    video: dict[str, Any],
    languages: list[str],
    max_attempts: int,
    fallback_mode: str,
    transcription_model: str,
    audio_dir: Path,
    keep_audio: bool,
) -> tuple[str, list[dict[str, Any]], str | None, str]:
    status, segments, error = fetch_transcript_via_api(video["video_id"], languages, max_attempts)
    if status == "ok":
        return status, segments, error, "youtube_transcript_api"

    if fallback_mode != "openai-audio":
        return status, segments, error, "youtube_transcript_api"

    audio_path: Path | None = None
    try:
        audio_path = download_audio(video["url"], video["video_id"], audio_dir)
        fallback_segments = transcribe_audio_file(audio_path, transcription_model)
        if not fallback_segments:
            return "failed", [], "OpenAI audio transcription returned no text", "openai_audio"
        return "ok", fallback_segments, None, "openai_audio"
    except Exception as exc:
        return "failed", [], f"{type(exc).__name__}: {exc}", "openai_audio"
    finally:
        if audio_path is not None and audio_path.exists() and not keep_audio:
            audio_path.unlink()


def main() -> None:
    args = parse_args()
    videos = read_jsonl(args.input)
    if args.limit > 0:
        videos = videos[: args.limit]

    languages = [lang.strip() for lang in args.languages.split(",") if lang.strip()]
    transcription_model = args.transcription_model or get_optional_env("TRANSCRIPTION_MODEL", "whisper-1")
    audio_dir = Path(args.audio_dir)

    results: list[dict[str, Any]] = []
    total = len(videos)

    for index, video in enumerate(videos, start=1):
        status, segments, error, provider = fetch_transcript_with_fallback(
            video=video,
            languages=languages,
            max_attempts=args.max_attempts,
            fallback_mode=args.fallback_mode,
            transcription_model=transcription_model,
            audio_dir=audio_dir,
            keep_audio=args.keep_audio,
        )
        combined_text = " ".join(segment["text"] for segment in segments)

        row: dict[str, Any] = {
            "video_id": video["video_id"],
            "title": video.get("title", ""),
            "url": video.get("url", ""),
            "published_at": video.get("published_at", ""),
            "status": status,
            "language": languages[0] if status == "ok" else None,
            "provider": provider,
            "segments": segments,
            "text": combined_text,
            "error": error,
        }
        results.append(row)

        print(f"[{index}/{total}] {video['video_id']} -> {status} via {provider}")

    write_jsonl(args.output, results)

    ok_count = sum(1 for item in results if item["status"] == "ok")
    missing_count = sum(1 for item in results if item["status"] == "missing")
    failed_count = sum(1 for item in results if item["status"] == "failed")

    print(f"Saved to: {args.output}")
    print(f"ok={ok_count}, missing={missing_count}, failed={failed_count}")


if __name__ == "__main__":
    main()
