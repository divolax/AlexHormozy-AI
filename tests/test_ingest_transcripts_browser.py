from __future__ import annotations

import unittest

from src import ingest_transcripts_browser


class ParseYoutubeiTranscriptResponseTests(unittest.TestCase):
    def test_parse_youtubei_transcript_response_extracts_segments(self) -> None:
        payload = {
            "actions": [
                {
                    "updateEngagementPanelAction": {
                        "content": {
                            "transcriptRenderer": {
                                "body": {
                                    "transcriptBodyRenderer": {
                                        "cueGroups": [
                                            {
                                                "transcriptCueGroupRenderer": {
                                                    "cues": [
                                                        {
                                                            "transcriptCueRenderer": {
                                                                "formattedStartOffset": {"simpleText": "0:00"},
                                                                "startOffsetMs": "0",
                                                                "durationMs": "1200",
                                                                "cue": {"simpleText": "Hello world"},
                                                            }
                                                        },
                                                        {
                                                            "transcriptCueRenderer": {
                                                                "formattedStartOffset": {"simpleText": "0:02"},
                                                                "startOffsetMs": "2000",
                                                                "durationMs": "1500",
                                                                "cue": {"runs": [{"text": "Line 1"}, {"text": "Line 2"}]},
                                                            }
                                                        },
                                                    ]
                                                }
                                            }
                                        ]
                                    }
                                }
                            }
                        }
                    }
                }
            ]
        }

        self.assertEqual(
            ingest_transcripts_browser.parse_youtubei_transcript_response(payload),
            [
                {"start": 0.0, "duration": 1.2, "text": "Hello world"},
                {"start": 2.0, "duration": 1.5, "text": "Line 1 Line 2"},
            ],
        )

    def test_parse_youtubei_transcript_response_supports_segment_renderer_payload(self) -> None:
        payload = {
            "actions": [
                {
                    "updateEngagementPanelAction": {
                        "content": {
                            "transcriptRenderer": {
                                "content": {
                                    "transcriptSearchPanelRenderer": {
                                        "body": {
                                            "transcriptSegmentListRenderer": {
                                                "initialSegments": [
                                                    {
                                                        "transcriptSegmentRenderer": {
                                                            "startMs": "320",
                                                            "endMs": "4080",
                                                            "startTimeText": {"simpleText": "0:00"},
                                                            "snippet": {"runs": [{"text": "Wake up. AI is here."}]},
                                                        }
                                                    },
                                                    {
                                                        "transcriptSegmentRenderer": {
                                                            "startMs": "4080",
                                                            "endMs": "5680",
                                                            "startTimeText": {"simpleText": "0:04"},
                                                            "snippet": {"runs": [{"text": "Second line"}]},
                                                        }
                                                    },
                                                ]
                                            }
                                        }
                                    }
                                }
                            }
                        }
                    }
                }
            ]
        }

        actual = ingest_transcripts_browser.parse_youtubei_transcript_response(payload)
        self.assertEqual(len(actual), 2)
        self.assertEqual(actual[0]["text"], "Wake up. AI is here.")
        self.assertAlmostEqual(actual[0]["start"], 0.32, places=2)
        self.assertAlmostEqual(actual[0]["duration"], 3.76, places=2)
        self.assertEqual(actual[1]["text"], "Second line")
        self.assertAlmostEqual(actual[1]["start"], 4.08, places=2)
        self.assertAlmostEqual(actual[1]["duration"], 1.6, places=2)


class ParseTranscriptPanelTextTests(unittest.TestCase):
    def test_parse_transcript_panel_text_skips_labels_and_parses_cues(self) -> None:
        panel_text = "\n".join(
            [
                "Show transcript",
                "0:00",
                "First line",
                "0:07",
                "Second line",
                "More context",
            ]
        )

        self.assertEqual(
            ingest_transcripts_browser.parse_transcript_panel_text(panel_text),
            [
                {"start": 0.0, "duration": 0.0, "text": "First line"},
                {"start": 7.0, "duration": 0.0, "text": "Second line More context"},
            ],
        )

    def test_parse_transcript_panel_text_skips_duration_rows_from_modern_panel(self) -> None:
        panel_text = "\n".join(
            [
                "Transcript",
                "0:00",
                "First line",
                "8 seconds",
                "0:08",
                "Second line",
                "1 minute, 2 seconds",
                "1:02",
                "Third line",
            ]
        )

        self.assertEqual(
            ingest_transcripts_browser.parse_transcript_panel_text(panel_text),
            [
                {"start": 0.0, "duration": 0.0, "text": "First line"},
                {"start": 8.0, "duration": 0.0, "text": "Second line"},
                {"start": 62.0, "duration": 0.0, "text": "Third line"},
            ],
        )

    def test_plausibility_filter_rejects_page_noise(self) -> None:
        noisy_segments = [
            {"start": 0.0, "duration": 0.0, "text": "Home Flipping Education"},
            {"start": 19.0, "duration": 0.0, "text": "Motocross Training Camps"},
            {"start": 421.0, "duration": 0.0, "text": "Real Estate Agent Coach"},
            {"start": 764.0, "duration": 0.0, "text": "Sales Coaching & Lead Gen for Financial Advisers"},
            {"start": 1100.0, "duration": 0.0, "text": "Add a comment Sort by Reply Related videos subscribers"},
        ]

        self.assertFalse(ingest_transcripts_browser.is_plausible_transcript_segments(noisy_segments))

    def test_plausibility_filter_accepts_realistic_transcript(self) -> None:
        transcript_segments = [
            {"start": 0.0, "duration": 3.0, "text": "The first thing I would do is improve the offer."},
            {"start": 4.0, "duration": 3.0, "text": "If the offer converts better you need less traffic."},
            {"start": 9.0, "duration": 4.0, "text": "That makes acquisition cheaper and fulfillment easier."},
            {"start": 14.0, "duration": 4.0, "text": "Most businesses try to scale broken unit economics."},
            {"start": 19.0, "duration": 4.0, "text": "Fix the economics first and scale second."},
        ]

        self.assertTrue(ingest_transcripts_browser.is_plausible_transcript_segments(transcript_segments))

    def test_plausibility_filter_accepts_long_modern_panel_segments(self) -> None:
        transcript_segments = [
            {"start": 0.0, "duration": 0.0, "text": "I've put together the most valuable lessons that have helped me achieve more out of my life. Hopefully, they're useful for you, too. Enjoy. This is brutally honest advice for poor people."},
            {"start": 8.0, "duration": 0.0, "text": "I've been there. I had to pay rent."},
            {"start": 10.0, "duration": 0.0, "text": "Every night, I would think if I didn't wake up tomorrow, I would be okay with it. And I don't want that for anybody. I get it."},
            {"start": 20.0, "duration": 0.0, "text": "I was just going through all these old files yesterday and I saw a goal that I had written, which was to make ten thousand dollars a month income."},
            {"start": 29.0, "duration": 0.0, "text": "That was years ago, and I viscerally remember what that felt like."},
        ]

        self.assertTrue(ingest_transcripts_browser.is_plausible_transcript_segments(transcript_segments))


class LongFormSelectionTests(unittest.TestCase):
    def test_is_long_form_video_rejects_shorts(self) -> None:
        self.assertFalse(
            ingest_transcripts_browser.is_long_form_video(
                {
                    "video_id": "short123",
                    "source_type": "short",
                    "duration_bucket": "short",
                    "duration_sec": 59,
                }
            )
        )

    def test_is_long_form_video_accepts_curated_long_form(self) -> None:
        self.assertTrue(
            ingest_transcripts_browser.is_long_form_video(
                {
                    "video_id": "long123",
                    "source_type": "full_video",
                    "duration_bucket": "long",
                    "duration_sec": 1800,
                }
            )
        )


class ResumeSelectionTests(unittest.TestCase):
    def test_resume_skips_existing_ok_rows(self) -> None:
        self.assertFalse(
            ingest_transcripts_browser.should_fetch_video(
                {"status": "ok"},
                refresh_existing=False,
                resume=True,
                only_failed=False,
            )
        )

    def test_only_failed_refetches_failed_rows(self) -> None:
        self.assertTrue(
            ingest_transcripts_browser.should_fetch_video(
                {"status": "failed"},
                refresh_existing=False,
                resume=False,
                only_failed=True,
            )
        )

    def test_missing_existing_row_is_fetched(self) -> None:
        self.assertTrue(
            ingest_transcripts_browser.should_fetch_video(
                None,
                refresh_existing=False,
                resume=False,
                only_failed=True,
            )
        )


class TranscriptRowTests(unittest.TestCase):
    def test_build_transcript_row_keeps_kb_ready_shape(self) -> None:
        video = {
            "video_id": "abc123",
            "title": "Example",
            "description": "Desc",
            "url": "https://www.youtube.com/watch?v=abc123",
            "published_at": "2025-01-01T00:00:00Z",
            "channel_title": "Alex Hormozi",
            "duration_sec": 600,
            "duration_bucket": "medium",
            "source_type": "full_video",
            "topic_labels": ["sales"],
        }
        row = ingest_transcripts_browser.build_transcript_row(
            video=video,
            status="ok",
            segments=[{"start": 0.0, "duration": 1.0, "text": "Hello world"}],
            error=None,
            transcript_source="youtubei_get_transcript",
            attempt_count=2,
            browser_profile=".browser-profiles/youtube-harvester",
        )

        self.assertEqual(row["provider"], "youtube_browser")
        self.assertEqual(row["text"], "Hello world")
        self.assertEqual(row["transcript_source"], "youtubei_get_transcript")
        self.assertEqual(row["attempt_count"], 2)


if __name__ == "__main__":
    unittest.main()
