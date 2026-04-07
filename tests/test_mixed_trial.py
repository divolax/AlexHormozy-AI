from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from src.build_index import build_chunk_metadata
from src.mixed_trial import (
    CANONICAL_POLICY_FREE_FIRST,
    choose_canonical_row,
    load_benchmark_questions,
    merge_corpora,
    summarize_report,
)


class MixedCorpusMergeTests(unittest.TestCase):
    def test_choose_canonical_row_prefers_free_when_free_is_usable(self) -> None:
        paid_row = {"video_id": "vid-1", "status": "ok", "segments": [{"text": "paid"}], "provider": "openai_audio"}
        free_row = {"video_id": "vid-1", "status": "ok", "segments": [{"text": "free"}], "provider": "youtube_browser"}

        merged = choose_canonical_row(paid_row, free_row, policy=CANONICAL_POLICY_FREE_FIRST)

        self.assertEqual(merged["corpus_source"], "free")
        self.assertTrue(merged["merge_overlap"])
        self.assertEqual(merged["merge_reason"], "free_preferred_usable")
        self.assertEqual(merged["segments"][0]["text"], "free")

    def test_choose_canonical_row_falls_back_to_paid_when_free_is_unusable(self) -> None:
        paid_row = {"video_id": "vid-1", "status": "ok", "segments": [{"text": "paid"}], "provider": "openai_audio"}
        free_row = {"video_id": "vid-1", "status": "failed", "segments": [], "provider": "youtube_browser"}

        merged = choose_canonical_row(paid_row, free_row, policy=CANONICAL_POLICY_FREE_FIRST)

        self.assertEqual(merged["corpus_source"], "paid")
        self.assertEqual(merged["merge_reason"], "paid_fallback_free_unusable")

    def test_merge_corpora_dedupes_overlap_and_appends_free_only_rows(self) -> None:
        paid_rows = [
            {"video_id": "paid-only", "status": "ok", "segments": [{"text": "paid-only"}]},
            {"video_id": "shared", "status": "ok", "segments": [{"text": "paid-shared"}]},
        ]
        free_rows = [
            {"video_id": "shared", "status": "ok", "segments": [{"text": "free-shared"}]},
            {"video_id": "free-only", "status": "ok", "segments": [{"text": "free-only"}]},
        ]

        merged = merge_corpora(paid_rows, free_rows)

        self.assertEqual([row["video_id"] for row in merged], ["paid-only", "shared", "free-only"])
        self.assertEqual(merged[1]["corpus_source"], "free")
        self.assertEqual(merged[2]["merge_reason"], "free_only")


class BenchmarkLoaderTests(unittest.TestCase):
    def test_load_benchmark_questions_supports_plain_text(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir_raw:
            benchmark_path = Path(temp_dir_raw) / "questions.txt"
            benchmark_path.write_text("Question one?\n\nQuestion two?\n", encoding="utf-8")

            questions = load_benchmark_questions(benchmark_path)

            self.assertEqual(
                questions,
                [
                    {"id": "q01", "question": "Question one?", "topic": ""},
                    {"id": "q02", "question": "Question two?", "topic": ""},
                ],
            )


class EvaluationSummaryTests(unittest.TestCase):
    def test_summarize_report_passes_when_delta_and_citation_guardrail_clear(self) -> None:
        questions = [
            {
                "manual_review": {
                    "baseline": {"acceptable": False, "citation_accuracy": True},
                    "mixed": {"acceptable": True, "citation_accuracy": True},
                }
            },
            {
                "manual_review": {
                    "baseline": {"acceptable": False, "citation_accuracy": True},
                    "mixed": {"acceptable": True, "citation_accuracy": True},
                }
            },
        ]

        summary = summarize_report(questions, promotion_threshold_pp=10.0)

        self.assertEqual(summary["promotion_gate"]["status"], "pass")
        self.assertEqual(summary["delta_acceptable_percentage_points"], 100.0)

    def test_summarize_report_fails_when_citation_accuracy_drops(self) -> None:
        questions = [
            {
                "manual_review": {
                    "baseline": {"acceptable": True, "citation_accuracy": True},
                    "mixed": {"acceptable": True, "citation_accuracy": False},
                }
            }
        ]

        summary = summarize_report(questions, promotion_threshold_pp=10.0)

        self.assertEqual(summary["promotion_gate"]["status"], "fail")


class BuildIndexMetadataTests(unittest.TestCase):
    def test_build_chunk_metadata_keeps_merge_provenance_fields(self) -> None:
        record = {
            "video_id": "vid-1",
            "title": "Cash flow",
            "description": "Service business cash flow",
            "url": "https://example.com",
            "published_at": "2024-01-01",
            "channel_title": "Channel",
            "duration_sec": 600,
            "provider": "youtube_browser",
            "transcript_source": "dom_panel",
            "corpus_source": "free",
            "merge_policy": "free_first",
            "merge_overlap": True,
            "merge_reason": "free_preferred_usable",
            "text": "Improve cash flow in a service business.",
        }
        selected = [
            {"start": 0.0, "duration": 5.0, "text": "Improve cash flow."},
            {"start": 5.0, "duration": 5.0, "text": "Service business example."},
        ]

        metadata = build_chunk_metadata(record, selected, "vid-1:00000", 0, "Improve cash flow. Service business example.", 12)

        self.assertEqual(metadata["transcript_source"], "dom_panel")
        self.assertEqual(metadata["corpus_source"], "free")
        self.assertTrue(metadata["merge_overlap"])
        self.assertEqual(metadata["merge_reason"], "free_preferred_usable")


if __name__ == "__main__":
    unittest.main()
