from __future__ import annotations

import argparse
import json
import random
import re
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Any

from openai import OpenAI
from yt_dlp import YoutubeDL
from yt_dlp.utils import DownloadError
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
CAPTION_LANGUAGE_PREFERENCE = ("en-orig", "en")


class YtDlpSilentLogger:
    def debug(self, message: str) -> None:
        return None

    def warning(self, message: str) -> None:
        return None

    def error(self, message: str) -> None:
        return None


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Fetch transcripts for video catalog.")
    parser.add_argument("--input", default="data/videos.jsonl", help="Input videos JSONL.")
    parser.add_argument("--output", default="data/transcripts.jsonl", help="Output transcripts JSONL.")
    parser.add_argument(
        "--reuse-from",
        default="",
        help="Optional existing transcripts JSONL to reuse by video_id before fetching again.",
    )
    parser.add_argument(
        "--refresh-existing",
        action="store_true",
        help="Ignore reusable rows and fetch transcripts again for all input videos.",
    )
    parser.add_argument(
        "--resume",
        action="store_true",
        help="Reuse status=ok rows from the existing output and retry all remaining videos.",
    )
    parser.add_argument(
        "--only-failed",
        action="store_true",
        help="Reuse existing ok rows and only retry videos with failed or missing transcript status.",
    )
    parser.add_argument("--languages", default="en,en-US,en-GB", help="Comma-separated preferred languages.")
    parser.add_argument("--max-attempts", type=int, default=3, help="Max retry attempts for transcript API.")
    parser.add_argument(
        "--fallback-mode",
        choices=("none", "openai-audio"),
        default="none",
        help="Fallback provider after free subtitle providers fail.",
    )
    parser.add_argument("--transcription-model", default="", help="Override transcription model.")
    parser.add_argument("--cookies-file", default="", help="Path to Netscape-format YouTube cookies.txt.")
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


def build_provider_attempt(provider: str, status: str, error: str | None, language: str | None) -> dict[str, Any]:
    return {
        "provider": provider,
        "status": status,
        "language": language,
        "error": error,
    }


def normalize_segments(segments: list[Any]) -> list[dict[str, Any]]:
    cleaned_segments: list[dict[str, Any]] = []
    for segment in segments:
        text = clean_text(object_get(segment, "text", ""))
        if not text:
            continue
        start = float(object_get(segment, "start", 0.0))
        end = float(object_get(segment, "end", start))
        duration = float(object_get(segment, "duration", max(0.0, end - start)))
        if duration <= 0.0 and end > start:
            duration = max(0.0, end - start)
        cleaned_segments.append(
            {
                "start": start,
                "duration": max(0.0, duration),
                "text": text,
            }
        )
    return cleaned_segments


def normalize_provider_error(provider: str, error: str | Exception | None, cookies_file: Path | None = None) -> str | None:
    if error is None:
        return None

    message = str(error).strip()
    if not message:
        return None

    lower = message.lower()
    if provider == "youtube_transcript_api" and "ipblocked" in lower:
        return "IpBlocked: YouTube is blocking transcript API requests from this IP."

    if "http error 429" in lower or "too many requests" in lower:
        hint = " Export a fresh browser cookies.txt and set YOUTUBE_COOKIES_FILE."
        if cookies_file is not None:
            hint = f" Refresh the cookies file at {cookies_file} after solving any YouTube CAPTCHA."
        return f"HTTP 429: YouTube rate-limited caption access.{hint}"

    if "missing or invalid cookies" in lower:
        return message

    if "cookie" in lower and ("does not exist" in lower or "not found" in lower or "invalid" in lower):
        return "Missing or invalid cookies.txt file for yt_dlp_captions."

    if "no english captions found" in lower or "missing captions" in lower:
        return "Missing captions: no English subtitle track was available for this video."

    return message


def resolve_cookies_file(cookies_file: str) -> Path | None:
    candidate = cookies_file.strip() or get_optional_env("YOUTUBE_COOKIES_FILE", "")
    if not candidate:
        return None
    return Path(candidate).expanduser().resolve()


def fetch_transcript_via_api(
    video_id: str, languages: list[str], max_attempts: int
) -> tuple[str, list[dict[str, Any]], str | None, str | None]:
    api = YouTubeTranscriptApi()
    for attempt in range(1, max_attempts + 1):
        try:
            segments = api.fetch(video_id, languages=languages)
            return "ok", normalize_segments(list(segments)), None, languages[0] if languages else None
        except (NoTranscriptFound, TranscriptsDisabled, VideoUnavailable) as exc:
            error = normalize_provider_error("youtube_transcript_api", f"{type(exc).__name__}: {exc}")
            return "missing", [], error, None
        except (IpBlocked, CouldNotRetrieveTranscript) as exc:
            if attempt >= max_attempts:
                error = normalize_provider_error("youtube_transcript_api", f"{type(exc).__name__}: {exc}")
                return "failed", [], error, None
        except Exception as exc:
            if attempt >= max_attempts:
                error = normalize_provider_error("youtube_transcript_api", f"{type(exc).__name__}: {exc}")
                return "failed", [], error, None

        sleep_seconds = min(8, (2 ** (attempt - 1)) + random.random())
        time.sleep(sleep_seconds)

    return "failed", [], "Unknown transcript API failure", None


def subtitle_language_candidates(languages: list[str]) -> list[str]:
    ordered = list(CAPTION_LANGUAGE_PREFERENCE)
    for language in languages:
        candidate = language.strip()
        if candidate and candidate not in ordered:
            ordered.append(candidate)
    return ordered


def has_caption_candidate(info: dict[str, Any], language_candidates: list[str]) -> bool:
    subtitles = info.get("subtitles") or {}
    automatic_captions = info.get("automatic_captions") or {}
    return any(language in subtitles or language in automatic_captions for language in language_candidates)


def parse_json3_transcript_file(path: Path) -> list[dict[str, Any]]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    events = payload.get("events") or []
    segments: list[dict[str, Any]] = []
    for event in events:
        segs = event.get("segs") or []
        text = clean_text("".join(str(segment.get("utf8", "")) for segment in segs))
        if not text:
            continue
        start_ms = int(event.get("tStartMs", 0) or 0)
        duration_ms = int(event.get("dDurationMs", 0) or 0)
        segments.append(
            {
                "start": max(0.0, start_ms / 1000.0),
                "duration": max(0.0, duration_ms / 1000.0),
                "text": text,
            }
        )
    return segments


def find_downloaded_subtitle_file(temp_dir: Path, video_id: str, language_candidates: list[str]) -> tuple[Path | None, str | None]:
    for language in language_candidates:
        preferred = temp_dir / f"{video_id}.{language}.json3"
        if preferred.exists():
            return preferred, language

    matches = sorted(temp_dir.glob(f"{video_id}.*.json3"))
    if not matches:
        return None, None

    first = matches[0]
    parts = first.name.split(".")
    language = parts[-2] if len(parts) >= 3 else None
    return first, language


def fetch_transcript_via_yt_dlp_captions(
    video: dict[str, Any],
    languages: list[str],
    cookies_file: Path | None,
) -> tuple[str, list[dict[str, Any]], str | None, str | None]:
    if cookies_file is not None and (not cookies_file.exists() or not cookies_file.is_file()):
        return "failed", [], "Missing or invalid cookies.txt file for yt_dlp_captions.", None

    video_id = str(video["video_id"])
    language_candidates = subtitle_language_candidates(languages)

    with tempfile.TemporaryDirectory(prefix="yt-captions-") as temp_dir_raw:
        temp_dir = Path(temp_dir_raw)
        options: dict[str, Any] = {
            "skip_download": True,
            "writesubtitles": True,
            "writeautomaticsub": True,
            "subtitleslangs": language_candidates,
            "subtitlesformat": "json3",
            "outtmpl": str(temp_dir / "%(id)s.%(ext)s"),
            "quiet": True,
            "no_warnings": True,
            "noprogress": True,
            "restrictfilenames": True,
            "logger": YtDlpSilentLogger(),
        }
        if cookies_file is not None:
            options["cookiefile"] = str(cookies_file)

        try:
            with YoutubeDL(options) as ydl:
                info = ydl.extract_info(video["url"], download=False)
                if not has_caption_candidate(info, language_candidates):
                    return "failed", [], "Missing captions: no English subtitle track was available for this video.", None
                ydl.download([video["url"]])
        except DownloadError as exc:
            error = normalize_provider_error("yt_dlp_captions", exc, cookies_file=cookies_file)
            return "failed", [], error, None
        except Exception as exc:
            error = normalize_provider_error("yt_dlp_captions", f"{type(exc).__name__}: {exc}", cookies_file=cookies_file)
            return "failed", [], error, None

        subtitle_path, language = find_downloaded_subtitle_file(temp_dir, video_id, language_candidates)
        if subtitle_path is None:
            return "failed", [], "Missing captions: yt-dlp did not produce a subtitle file.", None

        try:
            segments = parse_json3_transcript_file(subtitle_path)
        except Exception as exc:
            error = normalize_provider_error("yt_dlp_captions", f"{type(exc).__name__}: {exc}", cookies_file=cookies_file)
            return "failed", [], error, language

        if not segments:
            return "failed", [], "Missing captions: downloaded subtitle file contained no text.", language
        return "ok", segments, None, language


def download_audio(video_url: str, video_id: str, audio_dir: Path, cookies_file: Path | None = None) -> Path:
    audio_dir.mkdir(parents=True, exist_ok=True)
    output_template = str(audio_dir / f"{video_id}.%(ext)s")
    options: dict[str, Any] = {
        "format": "worstaudio[ext=m4a]/worstaudio[ext=webm]/worstaudio[acodec!=none]/bestaudio[ext=m4a]/bestaudio[ext=webm]/bestaudio/best",
        "outtmpl": {"default": output_template},
        "quiet": True,
        "no_warnings": True,
        "noprogress": True,
        "restrictfilenames": True,
        "concurrent_fragment_downloads": 1,
        "logger": YtDlpSilentLogger(),
    }
    if cookies_file is not None and cookies_file.exists():
        options["cookiefile"] = str(cookies_file)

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
    cleaned_segments = normalize_segments(list(segments_raw))
    if cleaned_segments:
        return cleaned_segments

    fallback_text = clean_text(object_get(transcript, "text", ""))
    if fallback_text:
        return [{"start": 0.0, "duration": 0.0, "text": fallback_text}]
    return []


def fetch_transcript_via_openai_audio(
    video: dict[str, Any],
    transcription_model: str,
    audio_dir: Path,
    keep_audio: bool,
    cookies_file: Path | None,
) -> tuple[str, list[dict[str, Any]], str | None, str | None]:
    audio_path: Path | None = None
    try:
        audio_path = download_audio(video["url"], video["video_id"], audio_dir, cookies_file=cookies_file)
        fallback_segments = transcribe_audio_file(audio_path, transcription_model)
        if not fallback_segments:
            return "failed", [], "OpenAI audio transcription returned no text.", None
        return "ok", fallback_segments, None, None
    except Exception as exc:
        error = normalize_provider_error("openai_audio", f"{type(exc).__name__}: {exc}", cookies_file=cookies_file)
        return "failed", [], error, None
    finally:
        if audio_path is not None and audio_path.exists() and not keep_audio:
            audio_path.unlink()


def fetch_transcript_with_fallback(
    video: dict[str, Any],
    languages: list[str],
    max_attempts: int,
    fallback_mode: str,
    transcription_model: str,
    audio_dir: Path,
    keep_audio: bool,
    cookies_file: Path | None,
) -> tuple[str, list[dict[str, Any]], str | None, str, str | None, list[dict[str, Any]], str | None, str | None, bool]:
    provider_attempts: list[dict[str, Any]] = []
    initial_error: str | None = None
    final_error: str | None = None

    status, segments, error, language = fetch_transcript_via_api(video["video_id"], languages, max_attempts)
    provider_attempts.append(build_provider_attempt("youtube_transcript_api", status, error, language))
    if status == "ok":
        return status, segments, None, "youtube_transcript_api", language, provider_attempts, None, None, False
    initial_error = error
    final_error = error

    status, segments, error, language = fetch_transcript_via_yt_dlp_captions(video, languages, cookies_file)
    provider_attempts.append(build_provider_attempt("yt_dlp_captions", status, error, language))
    if status == "ok":
        return status, segments, None, "yt_dlp_captions", language, provider_attempts, initial_error, None, False
    if initial_error is None:
        initial_error = error
    final_error = error

    if fallback_mode == "openai-audio":
        status, segments, error, language = fetch_transcript_via_openai_audio(
            video=video,
            transcription_model=transcription_model,
            audio_dir=audio_dir,
            keep_audio=keep_audio,
            cookies_file=cookies_file,
        )
        provider_attempts.append(build_provider_attempt("openai_audio", status, error, language))
        if status == "ok":
            return status, segments, None, "openai_audio", language, provider_attempts, initial_error, None, True
        if initial_error is None:
            initial_error = error
        final_error = error

    return "failed", [], final_error, provider_attempts[-1]["provider"], None, provider_attempts, initial_error, final_error, False


def build_transcript_row(
    video: dict[str, Any],
    status: str,
    segments: list[dict[str, Any]],
    error: str | None,
    provider: str,
    language: str | None,
    provider_attempts: list[dict[str, Any]] | None = None,
    initial_error: str | None = None,
    final_error: str | None = None,
    paid_fallback_used: bool = False,
) -> dict[str, Any]:
    combined_text = " ".join(segment["text"] for segment in segments)
    safe_attempts = provider_attempts or [build_provider_attempt(provider, status, error, language)]
    resolved_initial_error = initial_error if initial_error is not None else (error if status != "ok" else None)
    resolved_final_error = final_error if final_error is not None else error
    return {
        "video_id": video["video_id"],
        "title": video.get("title", ""),
        "description": video.get("description", ""),
        "url": video.get("url", ""),
        "published_at": video.get("published_at", ""),
        "channel_title": video.get("channel_title", ""),
        "duration_sec": video.get("duration_sec", 0),
        "duration_bucket": video.get("duration_bucket", ""),
        "source_type": video.get("source_type", ""),
        "topic_labels": video.get("topic_labels", []),
        "status": status,
        "language": language,
        "provider": provider,
        "segments": segments,
        "text": combined_text,
        "error": resolved_final_error,
        "provider_attempts": safe_attempts,
        "initial_error": resolved_initial_error,
        "final_error": resolved_final_error,
        "paid_fallback_used": paid_fallback_used,
    }


def normalize_reused_row(video: dict[str, Any], existing: dict[str, Any]) -> dict[str, Any]:
    segments = existing.get("segments", [])
    safe_segments = segments if isinstance(segments, list) else []
    status = str(existing.get("status", "failed") or "failed")
    language = existing.get("language")
    if status != "ok":
        language = None

    provider = str(existing.get("provider", "reused") or "reused")
    provider_attempts = existing.get("provider_attempts")
    if not isinstance(provider_attempts, list) or not provider_attempts:
        provider_attempts = [build_provider_attempt(provider, status, existing.get("error"), language)]

    return build_transcript_row(
        video=video,
        status=status,
        segments=safe_segments,
        error=existing.get("error"),
        provider=provider,
        language=language,
        provider_attempts=provider_attempts,
        initial_error=existing.get("initial_error"),
        final_error=existing.get("final_error"),
        paid_fallback_used=bool(existing.get("paid_fallback_used", provider == "openai_audio")),
    )


def should_fetch_video(existing: dict[str, Any] | None, *, refresh_existing: bool, resume: bool, only_failed: bool) -> bool:
    if refresh_existing or existing is None:
        return True

    status = str(existing.get("status", "") or "")
    if only_failed:
        return status in {"failed", "missing"}
    if resume:
        return status != "ok"
    return False


def main() -> None:
    args = parse_args()
    videos = read_jsonl(args.input)
    if args.limit > 0:
        videos = videos[: args.limit]

    languages = [lang.strip() for lang in args.languages.split(",") if lang.strip()]
    transcription_model = args.transcription_model or get_optional_env("TRANSCRIPTION_MODEL", "whisper-1")
    cookies_file = resolve_cookies_file(args.cookies_file)
    audio_dir = Path(args.audio_dir)
    reuse_source = args.reuse_from.strip() or args.output
    existing_rows = read_jsonl(reuse_source) if Path(reuse_source).exists() else []
    reusable_by_video_id = {str(row.get("video_id", "")).strip(): row for row in existing_rows if row.get("video_id")}

    results: list[dict[str, Any]] = []
    total = len(videos)
    reused_count = 0

    for index, video in enumerate(videos, start=1):
        video_id = str(video.get("video_id", "")).strip()
        existing = reusable_by_video_id.get(video_id)

        if not should_fetch_video(
            existing,
            refresh_existing=args.refresh_existing,
            resume=args.resume,
            only_failed=args.only_failed,
        ):
            if existing is not None:
                row = normalize_reused_row(video, existing)
                results.append(row)
                reused_count += 1
                print(f"[{index}/{total}] {video['video_id']} -> reused via {row['provider']}")
                continue

        status, segments, error, provider, language, provider_attempts, initial_error, final_error, paid_fallback_used = (
            fetch_transcript_with_fallback(
                video=video,
                languages=languages,
                max_attempts=args.max_attempts,
                fallback_mode=args.fallback_mode,
                transcription_model=transcription_model,
                audio_dir=audio_dir,
                keep_audio=args.keep_audio,
                cookies_file=cookies_file,
            )
        )

        row = build_transcript_row(
            video=video,
            status=status,
            segments=segments,
            error=error,
            provider=provider,
            language=language,
            provider_attempts=provider_attempts,
            initial_error=initial_error,
            final_error=final_error,
            paid_fallback_used=paid_fallback_used,
        )
        results.append(row)

        print(f"[{index}/{total}] {video['video_id']} -> {status} via {provider}")

    processed_video_ids = {
        str(item.get("video_id", "")).strip()
        for item in results
        if str(item.get("video_id", "")).strip()
    }
    preserved_rows = [
        row
        for row in existing_rows
        if str(row.get("video_id", "")).strip() not in processed_video_ids
    ]
    final_rows = results + preserved_rows

    write_jsonl(args.output, final_rows)

    ok_count = sum(1 for item in final_rows if item["status"] == "ok")
    missing_count = sum(1 for item in final_rows if item["status"] == "missing")
    failed_count = sum(1 for item in final_rows if item["status"] == "failed")

    print(f"Saved to: {args.output}")
    print(f"reused={reused_count}")
    print(f"ok={ok_count}, missing={missing_count}, failed={failed_count}")


if __name__ == "__main__":
    main()
