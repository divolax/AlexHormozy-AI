from __future__ import annotations

import unittest

from src.advisor_core import (
    RetrievalCandidate,
    build_clarification_question,
    build_system_prompt,
    build_user_prompt,
    build_retrieval_queries,
    extract_routing_topics,
    routing_bonus,
    select_diverse_candidates,
)
from src.content_taxonomy import rank_topics


class ClarificationTests(unittest.TestCase):
    def test_short_pricing_question_requests_targeted_clarification(self) -> None:
        clarification = build_clarification_question(
            question="pricing?",
            profile_facts={},
            conversation_history="",
        )

        self.assertEqual(
            clarification,
            "Какой у тебя бизнес, что именно ты продаешь и в чем проблема сейчас: низкая конверсия, низкий средний чек или слабая маржа?",
        )

    def test_contextual_cash_flow_question_does_not_clarify(self) -> None:
        clarification = build_clarification_question(
            question="How do I increase cash flow in a service business?",
            profile_facts={},
            conversation_history="",
        )

        self.assertIsNone(clarification)


class RetrievalHelperTests(unittest.TestCase):
    def test_extract_routing_topics_keeps_cash_flow_and_service_business(self) -> None:
        topics = extract_routing_topics("How do I increase cash flow in a service business?", {})

        self.assertIn("cash_flow", topics)
        self.assertIn("service_business", topics)

    def test_build_retrieval_queries_adds_focus_query_for_routed_topics(self) -> None:
        queries = build_retrieval_queries(
            question="How do I increase cash flow in a service business?",
            conversation_history="",
            mode_name="standard",
            routed_topics=["cash_flow", "service_business"],
        )

        self.assertEqual(
            queries,
            [
                "How do I increase cash flow in a service business?",
                "cash flow profit expenses service business agency consulting",
            ],
        )

    def test_build_retrieval_queries_adds_ai_enterprise_focus_terms(self) -> None:
        queries = build_retrieval_queries(
            question="I want to sell AI automation to large corporations.",
            conversation_history="",
            mode_name="standard",
            routed_topics=["ai_automation", "enterprise"],
        )

        self.assertEqual(
            queries,
            [
                "I want to sell AI automation to large corporations.",
                "ai automation agents llm neural networks workflow automation copilot enterprise corporation procurement compliance security legal integration stakeholders",
            ],
        )

    def test_routing_bonus_penalizes_business_model_mismatch(self) -> None:
        routed_topics = ["cash_flow", "service_business"]
        service_bonus = routing_bonus(
            {
                "title": "Agency profit and cash flow breakdown",
                "topic_primary": "cash_flow",
                "topic_labels": "cash_flow,service_business",
                "source_type": "short",
            },
            routed_topics,
        )
        ecommerce_bonus = routing_bonus(
            {
                "title": "Helping E-Commerce Business Owners Scale",
                "topic_primary": "cash_flow",
                "topic_labels": "cash_flow,service_business",
                "source_type": "short",
            },
            routed_topics,
        )

        self.assertGreater(service_bonus, ecommerce_bonus)

    def test_select_diverse_candidates_prefers_unique_titles_first(self) -> None:
        ranked = [
            RetrievalCandidate("a", "text", {"title": "Same", "topic_primary": "cash_flow"}, final_score=0.9),
            RetrievalCandidate("b", "text", {"title": "Same", "topic_primary": "cash_flow"}, final_score=0.8),
            RetrievalCandidate("c", "text", {"title": "Different", "topic_primary": "service_business"}, final_score=0.7),
        ]

        selected = select_diverse_candidates(ranked, limit=2)

        self.assertEqual([candidate.chunk_id for candidate in selected], ["a", "c"])


class PromptBuilderTests(unittest.TestCase):
    def test_system_prompt_allows_general_model_knowledge_with_guardrails(self) -> None:
        prompt = build_system_prompt()

        self.assertIn("Treat the supplied source context as the primary evidence base.", prompt)
        self.assertIn("You may use general business knowledge and baseline model knowledge", prompt)
        self.assertIn("Do not attach [1], [2] citations to general model knowledge.", prompt)
        self.assertIn("Do not present exact vendor, pricing, or market-adoption claims as source-grounded", prompt)

    def test_user_prompt_requires_labeling_model_based_market_examples(self) -> None:
        prompt = build_user_prompt(
            question="Какие AI-системы бизнес покупает за $5k+?",
            retrieval_queries=["Какие AI-системы бизнес покупает за $5k+?"],
            routed_topics=["ai_automation", "enterprise"],
            personalization_brief="- none",
            history_block="- none",
            confidence_instruction="Retrieval confidence is acceptable. Be direct and decisive.",
            answer_format="Use this structure:\n1. Bottleneck diagnosis",
            context_blocks=["[1] Title: Example\nExcerpt: Example context"],
        )

        self.assertIn("Build the answer in two layers when helpful", prompt)
        self.assertIn("Практическое дополнение (общие знания модели)", prompt)
        self.assertIn("Do not name specific vendors or products in the main source-grounded section", prompt)
        self.assertIn("Do not state exact pricing, budget thresholds", prompt)


class TaxonomyRankingTests(unittest.TestCase):
    def test_rank_topics_prioritizes_cash_flow_when_text_is_explicit(self) -> None:
        topics = rank_topics(
            "We need to improve cash flow, lower expenses, and make this service business more profitable.",
            limit=3,
        )

        self.assertGreaterEqual(len(topics), 2)
        self.assertEqual(topics[0], "cash_flow")
        self.assertIn("service_business", topics)

    def test_rank_topics_detects_ai_automation_and_enterprise(self) -> None:
        topics = rank_topics(
            "We sell AI automation agents to enterprise corporations and need better workflow automation offers.",
            limit=4,
        )

        self.assertIn("ai_automation", topics)
        self.assertIn("enterprise", topics)


if __name__ == "__main__":
    unittest.main()
