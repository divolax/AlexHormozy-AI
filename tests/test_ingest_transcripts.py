from __future__ import annotations

import unittest
from pathlib import Path
from unittest.mock import patch

from src import ingest_transcripts


FIXTURES_DIR = Path(__file__).parent / "fixtures"


class ParseJson3TranscriptFileTests(unittest.TestCase):
    def test_parse_json3_transcript_file_normalizes_segments(self) -> None:
        segments = ingest_transcripts.parse_json3_transcript_file(FIXTURES_DIR / "sample_caption.json3")

        self.assertEqual(
            segments,
            [
                {"start": 0.0, "duration": 1.2, "text": "Hello"},
                {"start": 2.0, "duration": 1.5, "text": "Line 1 Line 2"},
            ],
        )


class TranscriptFallbackFlowTests(unittest.TestCase):
    def setUp(self) -> None:
        self.video = {
            "video_id": "abc123",
            "title": "Example",
            "url": "https://www.youtube.com/watch?v=abc123",
        }

    def test_fallback_none_does_not_call_openai_audio(self) -> None:
        with (
            patch.object(
                ingest_transcripts,
                "fetch_transcript_via_api",
                return_value=("failed", [], "IpBlocked: blocked", None),
            ),
            patch.object(
                ingest_transcripts,
                "fetch_transcript_via_yt_dlp_captions",
                return_value=("failed", [], "HTTP 429: rate limited", None),
            ),
            patch.object(
                ingest_transcripts,
                "fetch_transcript_via_openai_audio",
                side_effect=AssertionError("openai fallback should not run"),
            ),
        ):
            result = ingest_transcripts.fetch_transcript_with_fallback(
                video=self.video,
                languages=["en"],
                max_attempts=1,
                fallback_mode="none",
                transcription_model="whisper-1",
                audio_dir=Path("data/audio"),
                keep_audio=False,
                cookies_file=None,
            )

        self.assertEqual(result[0], "failed")
        self.assertEqual(result[3], "yt_dlp_captions")
        self.assertEqual(result[6], "IpBlocked: blocked")
        self.assertEqual(result[7], "HTTP 429: rate limited")
        self.assertFalse(result[8])
        self.assertEqual([attempt["provider"] for attempt in result[5]], ["youtube_transcript_api", "yt_dlp_captions"])

    def test_paid_fallback_records_attempt_history(self) -> None:
        with (
            patch.object(
                ingest_transcripts,
                "fetch_transcript_via_api",
                return_value=("failed", [], "IpBlocked: blocked", None),
            ),
            patch.object(
                ingest_transcripts,
                "fetch_transcript_via_yt_dlp_captions",
                return_value=("failed", [], "HTTP 429: rate limited", None),
            ),
            patch.object(
                ingest_transcripts,
                "fetch_transcript_via_openai_audio",
                return_value=("ok", [{"start": 0.0, "duration": 1.0, "text": "Hi"}], None, None),
            ),
        ):
            result = ingest_transcripts.fetch_transcript_with_fallback(
                video=self.video,
                languages=["en"],
                max_attempts=1,
                fallback_mode="openai-audio",
                transcription_model="whisper-1",
                audio_dir=Path("data/audio"),
                keep_audio=False,
                cookies_file=None,
            )

        row = ingest_transcripts.build_transcript_row(
            video=self.video,
            status=result[0],
            segments=result[1],
            error=result[2],
            provider=result[3],
            language=result[4],
            provider_attempts=result[5],
            initial_error=result[6],
            final_error=result[7],
            paid_fallback_used=result[8],
        )

        self.assertEqual(result[0], "ok")
        self.assertEqual(result[3], "openai_audio")
        self.assertTrue(result[8])
        self.assertEqual(row["initial_error"], "IpBlocked: blocked")
        self.assertIsNone(row["final_error"])
        self.assertEqual(
            [attempt["provider"] for attempt in row["provider_attempts"]],
            ["youtube_transcript_api", "yt_dlp_captions", "openai_audio"],
        )


class ResumeSelectionTests(unittest.TestCase):
    def test_resume_skips_existing_ok_rows(self) -> None:
        should_fetch = ingest_transcripts.should_fetch_video(
            {"status": "ok"},
            refresh_existing=False,
            resume=True,
            only_failed=False,
        )
        self.assertFalse(should_fetch)

    def test_only_failed_retries_failed_rows(self) -> None:
        should_fetch = ingest_transcripts.should_fetch_video(
            {"status": "failed"},
            refresh_existing=False,
            resume=False,
            only_failed=True,
        )
        self.assertTrue(should_fetch)

    def test_only_failed_still_fetches_missing_existing_row(self) -> None:
        should_fetch = ingest_transcripts.should_fetch_video(
            None,
            refresh_existing=False,
            resume=False,
            only_failed=True,
        )
        self.assertTrue(should_fetch)


if __name__ == "__main__":
    unittest.main()
