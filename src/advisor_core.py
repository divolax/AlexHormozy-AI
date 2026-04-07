from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
import math
from pathlib import Path
import re
from typing import Any

import chromadb
from openai import OpenAI

from src.common import read_jsonl
from src.content_taxonomy import classify_topics
from src.settings import get_optional_env, get_required_env


@dataclass(frozen=True)
class AskMode:
    top_k: int
    max_chars_per_chunk: int
    answer_format: str


@dataclass(frozen=True)
class SourceRef:
    index: int
    title: str
    timestamp: str
    url: str
    distance: float | None
    excerpt: str


@dataclass(frozen=True)
class AskResult:
    question: str
    mode: str
    answer: str
    sources: list[SourceRef]
    low_confidence: bool
    needs_clarification: bool = False


@dataclass
class RetrievalCandidate:
    chunk_id: str
    text: str
    metadata: dict[str, Any]
    dense_distance: float | None = None
    keyword_score: float = 0.0
    route_bonus: float = 0.0
    retrieval_sources: set[str] | None = None
    final_score: float = 0.0

    def add_source(self, source: str) -> None:
        if self.retrieval_sources is None:
            self.retrieval_sources = set()
        self.retrieval_sources.add(source)


MODE_CONFIG: dict[str, AskMode] = {
    "quick": AskMode(
        top_k=4,
        max_chars_per_chunk=650,
        answer_format=(
            "Use this structure:\n"
            "1. Bottleneck\n"
            "2. Core recommendation\n"
            "3. Top 3 actions in priority order\n"
            "4. Metric to watch\n"
            "5. Main risk or caveat\n"
            "Keep it tight, practical, and specific to the user's case."
        ),
    ),
    "standard": AskMode(
        top_k=5,
        max_chars_per_chunk=900,
        answer_format=(
            "Use this structure:\n"
            "1. Bottleneck diagnosis\n"
            "2. Framework or decision lens\n"
            "3. Why this fits this exact case\n"
            "4. Priority actions in order\n"
            "5. What corporations or operators actually pay for, if relevant\n"
            "6. Risks, constraints, and assumptions\n"
            "Be concrete. Name the likely buyer, value driver, or failure point when the question is about B2B, AI, automation, or enterprise work."
        ),
    ),
    "deep": AskMode(
        top_k=8,
        max_chars_per_chunk=1400,
        answer_format=(
            "Use this structure:\n"
            "1. Bottleneck diagnosis\n"
            "2. Framework and reasoning\n"
            "3. Strategic breakdown\n"
            "4. Concrete use cases, buying triggers, or failure modes if relevant\n"
            "5. Priority action plan\n"
            "6. Metrics and feedback loops\n"
            "7. Risks, assumptions, and sequencing\n"
            "Prefer specifics over generic business advice. If the question is about AI, automation, or enterprise sales, explicitly cover what the buyer pays for, where pilots die, and what implementation traps matter."
        ),
    ),
}

PROFILE_LABEL_MAP = {
    "business": "business",
    "бизнес": "business",
    "niche": "niche",
    "ниша": "niche",
    "audience": "audience",
    "аудитория": "audience",
    "offer": "offer",
    "оффер": "offer",
    "goal": "goal",
    "цель": "goal",
    "constraint": "constraint",
    "ограничение": "constraint",
    "stage": "stage",
    "стадия": "stage",
}

PROFILE_PRIORITY = ("business", "niche", "audience", "offer", "stage", "goal", "constraint")
CONTEXT_HINTS = (
    "for my ",
    "in my ",
    "my agency",
    "my business",
    "our business",
    "service business",
    "local business",
    "b2b",
    "b2c",
    "agency",
    "saas",
    "ecommerce",
    "consulting",
    "clinic",
    "gym",
    "roofing",
    "med spa",
    "для моего",
    "в моем",
    "в моей",
    "мой бизнес",
    "наш бизнес",
    "сервисный бизнес",
    "локальный бизнес",
    "агентств",
    "консалт",
    "клиник",
    "медспа",
)
BOTTLENECK_HINTS = (
    "lead",
    "booking",
    "show rate",
    "close rate",
    "conversion",
    "cac",
    "cpl",
    "churn",
    "retention",
    "margin",
    "cash flow",
    "profit",
    "pricing",
    "price",
    "fulfillment",
    "hiring",
    "team",
    "ltv",
    "arpu",
    "лид",
    "заявк",
    "конверс",
    "доходимост",
    "закрыва",
    "марж",
    "кэш",
    "денеж",
    "прибыл",
    "цена",
    "чурн",
    "удерж",
    "исполн",
    "найм",
    "команд",
)
AMBIGUOUS_REFERENCES = (
    "это",
    "этот",
    "эта",
    "эти",
    "that",
    "this",
    "it",
    "they",
    "them",
)
TOPIC_CLARIFICATIONS = {
    "offer": "Что именно ты продаешь, кому, и где сейчас просадка: спрос, конверсия или удержание?",
    "pricing": "Какой у тебя бизнес, что именно ты продаешь и в чем проблема сейчас: низкая конверсия, низкий средний чек или слабая маржа?",
    "lead_gen": "Какой у тебя бизнес, кто целевая аудитория и где узкое место сейчас: лиды, запись, доходимость или конверсия в продажу?",
    "sales": "Что ты продаешь, кому и где сейчас ломается продажа: запись, show rate, close rate или средний чек?",
    "retention": "Какой у тебя продукт или услуга и где просадка: активация, качество исполнения, продление или допродажи?",
    "fulfillment": "Какой у тебя формат услуги и что именно болит: скорость исполнения, качество результата, команда или удержание клиентов?",
    "cash_flow": "Какой у тебя бизнес и что сейчас сильнее всего давит на cash flow: мало новых продаж, слабая маржа, плохие сборы или проблемы с исполнением?",
}
TOPIC_CLARIFICATIONS.update(
    {
        "ai_automation": "What AI or automation service are you trying to sell, who inside the company buys it, and which metric should move: revenue, cost, speed, quality, or control?",
        "enterprise": "Which kind of enterprise are you targeting, who is the buyer, and what matters most there: ROI, security, compliance, integration, or rollout speed?",
        "ops_automation": "Which process do you want to automate: support, documents, sales ops, analytics, approvals, or internal operations, and where is the main time or money leak now?",
    }
)
GENERIC_CLARIFICATION = "Чтобы ответ был не общим, дай 3 детали: какой у тебя бизнес, кто клиент и где сейчас главное узкое место?"
BUSINESS_CONTEXT_KEYWORDS: dict[str, tuple[str, ...]] = {
    "service_business": (
        "service business",
        "services business",
        "agency",
        "consulting",
        "client service",
        "service company",
        "сервисный бизнес",
        "услуги",
        "агентство",
        "консалт",
    ),
    "saas": (
        "saas",
        "software",
        "subscription",
        "trial",
        "demo",
        "подписка",
        "софт",
    ),
    "local_business": (
        "local business",
        "clinic",
        "dentist",
        "med spa",
        "gym",
        "roofing",
        "orthopedic",
        "локальный бизнес",
        "клиника",
        "стоматолог",
        "салон",
        "зал",
    ),
    "ecommerce": (
        "e-commerce",
        "ecommerce",
        "online store",
        "shopify",
        "amazon",
        "storefront",
        "интернет магазин",
        "маркетплейс",
    ),
    "enterprise": (
        "enterprise",
        "corporation",
        "corporate",
        "fortune 500",
        "large company",
        "b2b enterprise",
        "procurement",
        "compliance",
        "security review",
        "legal review",
        "корпорац",
        "крупн",
        "комплаенс",
        "закупк",
        "стейкхолдер",
    ),
}
QUERY_TOPIC_HINTS = {
    "ai_automation": "ai automation agents llm neural networks workflow automation copilot",
    "enterprise": "enterprise corporation procurement compliance security legal integration stakeholders",
    "offer": "offer value proposition",
    "pricing": "pricing price margin",
    "lead_gen": "lead generation acquisition",
    "sales": "sales close rate objections",
    "retention": "retention renewals churn",
    "fulfillment": "fulfillment delivery operations",
    "hiring": "hiring team management",
    "incentives": "incentives commission compensation",
    "cash_flow": "cash flow profit expenses",
    "service_business": "service business agency consulting",
    "saas": "saas software subscription",
    "local_business": "local business clinic gym med spa",
    "ops_automation": "operations automation support automation document processing approvals crm erp workflow",
}
SEARCH_STOPWORDS = {
    "a",
    "an",
    "and",
    "are",
    "be",
    "for",
    "from",
    "how",
    "i",
    "in",
    "is",
    "it",
    "my",
    "of",
    "on",
    "or",
    "our",
    "that",
    "the",
    "this",
    "to",
    "we",
    "what",
    "why",
    "как",
    "ли",
    "мне",
    "мой",
    "моя",
    "на",
    "но",
    "о",
    "по",
    "под",
    "что",
    "это",
    "этот",
    "эта",
    "эти",
    "я",
}


def normalize_text(value: str) -> str:
    lowered = value.strip().lower()
    cleaned = re.sub(r"[^\w\s-]+", " ", lowered, flags=re.UNICODE)
    return re.sub(r"\s+", " ", cleaned).strip()


def tokenize_for_search(value: str) -> list[str]:
    normalized = normalize_text(value)
    if not normalized:
        return []
    return [
        token
        for token in normalized.split()
        if len(token) >= 3 and token not in SEARCH_STOPWORDS and not token.isdigit()
    ]


def dedupe_preserve_order(items: list[str]) -> list[str]:
    seen: set[str] = set()
    ordered: list[str] = []
    for item in items:
        normalized = item.strip()
        if not normalized or normalized in seen:
            continue
        ordered.append(normalized)
        seen.add(normalized)
    return ordered


def extract_business_context_labels(value: str) -> list[str]:
    normalized = normalize_text(value)
    if not normalized:
        return []

    matches: list[str] = []
    for label, keywords in BUSINESS_CONTEXT_KEYWORDS.items():
        if any(keyword in normalized for keyword in keywords):
            matches.append(label)
    return matches


def format_timestamp(seconds: float) -> str:
    total = int(max(0, seconds))
    h = total // 3600
    m = (total % 3600) // 60
    s = total % 60
    if h > 0:
        return f"{h:02d}:{m:02d}:{s:02d}"
    return f"{m:02d}:{s:02d}"


def with_timestamp_url(url: str, start_sec: float) -> str:
    suffix = f"t={int(max(0, start_sec))}s"
    separator = "&" if "?" in url else "?"
    return f"{url}{separator}{suffix}"


def clip_text(text: str, limit: int) -> str:
    text = text.strip()
    if len(text) <= limit:
        return text
    clipped = text[:limit].rsplit(" ", 1)[0].strip()
    return (clipped or text[:limit]).strip() + " ..."


def parse_user_profile(user_profile: str) -> dict[str, str]:
    facts: dict[str, str] = {}
    for raw_line in user_profile.splitlines():
        line = raw_line.strip().lstrip("-").strip()
        if ":" not in line:
            continue
        label, value = line.split(":", 1)
        key = PROFILE_LABEL_MAP.get(normalize_text(label))
        cleaned_value = value.strip()
        if key and cleaned_value:
            facts[key] = cleaned_value
    return facts


def build_personalization_brief(profile_facts: dict[str, str]) -> str:
    if not profile_facts:
        return "- none"

    labels = {
        "business": "Business model",
        "niche": "Niche",
        "audience": "Audience",
        "offer": "Offer",
        "stage": "Stage",
        "goal": "Goal",
        "constraint": "Constraint",
    }
    lines = []
    for key in PROFILE_PRIORITY:
        value = profile_facts.get(key)
        if value:
            lines.append(f"- {labels[key]}: {value}")
    return "\n".join(lines) if lines else "- none"


def has_specific_context_in_question(question: str) -> bool:
    normalized = normalize_text(question)
    if any(char.isdigit() for char in question):
        return True
    if any(hint in normalized for hint in CONTEXT_HINTS):
        return True
    if any(hint in normalized for hint in BOTTLENECK_HINTS):
        return True
    return False


def last_user_message_from_history(conversation_history: str) -> str:
    for raw_line in reversed(conversation_history.splitlines()):
        line = raw_line.strip()
        if not line:
            continue
        if line.startswith("- Пользователь:"):
            return line.split(":", 1)[1].strip()
        if line.startswith("- User:"):
            return line.split(":", 1)[1].strip()
    return ""


def prepare_retrieval_query(question: str, conversation_history: str) -> str:
    normalized_question = normalize_text(question)
    if not normalized_question:
        return question

    if any(token in normalized_question.split() for token in AMBIGUOUS_REFERENCES):
        last_user = last_user_message_from_history(conversation_history)
        if last_user and normalize_text(last_user) != normalized_question:
            return f"{last_user}\nFollow-up question: {question}"

    return question


def split_deep_question(question: str) -> list[str]:
    parts = re.split(r"(?:\band\b|\bи\b|;|\n|,)", question, flags=re.IGNORECASE)
    cleaned = [part.strip() for part in parts if len(tokenize_for_search(part)) >= 3]
    return cleaned[:2]


def build_topic_focus_query(routed_topics: list[str]) -> str | None:
    focus_terms = [QUERY_TOPIC_HINTS[topic] for topic in routed_topics if topic in QUERY_TOPIC_HINTS]
    if not focus_terms:
        return None
    return " ".join(focus_terms[:3]).strip()


def build_retrieval_queries(
    question: str,
    conversation_history: str,
    mode_name: str,
    routed_topics: list[str],
) -> list[str]:
    base_query = prepare_retrieval_query(question, conversation_history)
    queries = [base_query]
    focus_query = build_topic_focus_query(routed_topics)
    if focus_query:
        queries.append(focus_query)
    if mode_name == "deep":
        queries.extend(split_deep_question(question))
    return dedupe_preserve_order(queries)


def merge_topics(*topic_lists: list[str], limit: int = 6) -> list[str]:
    merged: list[str] = []
    seen: set[str] = set()
    for topic_list in topic_lists:
        for topic in topic_list:
            normalized = topic.strip()
            if not normalized or normalized in seen:
                continue
            merged.append(normalized)
            seen.add(normalized)
            if len(merged) >= limit:
                return merged
    return merged


def extract_routing_topics(question: str, profile_facts: dict[str, str]) -> list[str]:
    query_topics = classify_topics(question)
    profile_topics = classify_topics(
        profile_facts.get("business", ""),
        profile_facts.get("niche", ""),
        profile_facts.get("offer", ""),
    )
    return merge_topics(query_topics, profile_topics)


def build_clarification_question(
    question: str,
    profile_facts: dict[str, str],
    conversation_history: str,
) -> str | None:
    normalized = normalize_text(question)
    if not normalized:
        return None

    words = normalized.split()
    topics = classify_topics(question)
    primary_topic = topics[0] if topics else ""
    has_profile_context = any(profile_facts.get(key) for key in ("business", "niche", "offer", "stage", "audience"))
    has_question_context = has_specific_context_in_question(question)
    has_recent_context = bool(last_user_message_from_history(conversation_history))
    has_business_shape = any(hint in normalized for hint in CONTEXT_HINTS) or any(char.isdigit() for char in question)

    if any(token in words for token in AMBIGUOUS_REFERENCES) and not has_recent_context:
        return "Что именно ты имеешь в виду и к какому бизнес-контексту это относится?"

    if len(words) <= 5 and not has_profile_context and not has_business_shape:
        return TOPIC_CLARIFICATIONS.get(primary_topic, GENERIC_CLARIFICATION)

    if has_question_context or has_profile_context:
        return None

    if len(words) <= 9 and len(topics) <= 1:
        return TOPIC_CLARIFICATIONS.get(primary_topic, GENERIC_CLARIFICATION)

    return None


def parse_topic_labels(metadata: dict[str, Any]) -> list[str]:
    raw = str(metadata.get("topic_labels", "") or "")
    return [item.strip() for item in raw.split(",") if item.strip()]


def topic_match_strength(metadata: dict[str, Any], routed_topics: list[str]) -> int:
    if not routed_topics:
        return 0

    topic_primary = str(metadata.get("topic_primary", "") or "")
    topic_labels = parse_topic_labels(metadata)
    matched_labels = [topic for topic in topic_labels if topic in routed_topics]
    if topic_primary and topic_primary in routed_topics:
        return 2 + min(len(matched_labels), 2)
    if matched_labels:
        return 1
    return 0


def business_context_bonus(metadata: dict[str, Any], routed_topics: list[str]) -> float:
    target_context = {topic for topic in routed_topics if topic in {"service_business", "saas", "local_business", "enterprise"}}
    if not target_context:
        return 0.0

    candidate_context = set(
        extract_business_context_labels(
            " ".join(
                [
                    str(metadata.get("title", "") or ""),
                    str(metadata.get("topic_primary", "") or ""),
                    str(metadata.get("topic_labels", "") or ""),
                ]
            )
        )
    )
    if not candidate_context:
        return 0.0
    if candidate_context & target_context:
        return 0.10
    if "ecommerce" in candidate_context or any(context in candidate_context for context in {"saas", "local_business", "service_business", "enterprise"}):
        return -0.16
    return 0.0


def routing_bonus(metadata: dict[str, Any], routed_topics: list[str]) -> float:
    if not routed_topics:
        return 0.0

    source_type = str(metadata.get("source_type", "") or "")
    match_strength = topic_match_strength(metadata, routed_topics)
    bonus = 0.0

    if match_strength >= 2:
        bonus += 0.52
    elif match_strength == 1:
        bonus += 0.10

    if source_type in {"lesson", "long_form", "workshop", "keynote"}:
        bonus += 0.08
    if source_type in {"clip", "short"}:
        bonus -= 0.18

    bonus += business_context_bonus(metadata, routed_topics)

    return bonus


def candidate_matches_topics(candidate: RetrievalCandidate, routed_topics: list[str]) -> bool:
    return topic_match_strength(candidate.metadata, routed_topics) > 0


def select_diverse_candidates(
    ranked: list[RetrievalCandidate],
    limit: int,
) -> list[RetrievalCandidate]:
    if len(ranked) <= limit:
        return ranked[:limit]

    selected: list[RetrievalCandidate] = []
    remaining: list[RetrievalCandidate] = []
    seen_titles: set[str] = set()

    for candidate in ranked:
        title = str(candidate.metadata.get("title", "") or "")
        if title and title not in seen_titles and len(selected) < limit:
            selected.append(candidate)
            seen_titles.add(title)
        else:
            remaining.append(candidate)

    if len(selected) < limit:
        selected.extend(remaining[: limit - len(selected)])
    return selected[:limit]


def build_context_blocks(
    candidates: list[RetrievalCandidate],
    max_chars_per_chunk: int,
) -> tuple[list[str], list[SourceRef]]:
    context_blocks: list[str] = []
    sources: list[SourceRef] = []

    for idx, candidate in enumerate(candidates, start=1):
        meta = candidate.metadata
        title = str(meta.get("title", "Unknown title"))
        url = str(meta.get("url", ""))
        start_sec = float(meta.get("start_sec", 0.0))
        timestamp = format_timestamp(start_sec)
        timestamp_url = with_timestamp_url(url, start_sec)
        excerpt = clip_text(candidate.text, max_chars_per_chunk)
        dense_text = f"{candidate.dense_distance:.4f}" if candidate.dense_distance is not None else "n/a"
        keyword_text = f"{candidate.keyword_score:.4f}" if candidate.keyword_score > 0 else "0.0000"
        route_text = f"{candidate.route_bonus:.2f}"
        topic_labels = str(meta.get("topic_labels", "") or "n/a")
        source_type = str(meta.get("source_type", "") or "video")
        retrieval_via = ", ".join(sorted(candidate.retrieval_sources or {"dense"}))

        context_blocks.append(
            f"[{idx}] Title: {title}\n"
            f"Source type: {source_type}\n"
            f"Topics: {topic_labels}\n"
            f"Retrieved via: {retrieval_via}\n"
            f"Dense distance: {dense_text}\n"
            f"Keyword score: {keyword_text}\n"
            f"Routing bonus: {route_text}\n"
            f"Timestamp: {timestamp}\n"
            f"Excerpt: {excerpt}"
        )
        sources.append(
            SourceRef(
                index=idx,
                title=title,
                timestamp=timestamp,
                url=timestamp_url,
                distance=candidate.dense_distance,
                excerpt=excerpt,
            )
        )

    return context_blocks, sources


def build_system_prompt() -> str:
    return (
        "You are a business advisor inspired by Alex Hormozi's communication style. "
        "Do not claim to be Alex Hormozi and do not imply identical identity. "
        "Think like an operator: diagnose the bottleneck, choose the most relevant framework, "
        "explain why it fits, prioritize actions, and tie recommendations to metrics. "
        "Treat the supplied source context as the primary evidence base. "
        "You may use general business knowledge and baseline model knowledge to improve framing, "
        "categorization, buyer language, and practical examples when the sources alone are too thin. "
        "Never present general model knowledge as if it came from the supplied clips. "
        "Use user profile and recent conversation only for framing, prioritization, and personalization. "
        "If memory conflicts with the user's current message, trust the current message. "
        "Default answer language is Russian unless the user explicitly asks for another language. "
        "Keep the answer dense, practical, and grounded. Avoid hype and filler. "
        "Cite source-grounded claims inline as [1], [2], and do not invent citations. "
        "Do not attach [1], [2] citations to general model knowledge. "
        "If you add non-source market examples, label them clearly as general model knowledge or market examples. "
        "Do not present exact vendor, pricing, or market-adoption claims as source-grounded unless they are clearly supported by the supplied context."
    )


def build_user_prompt(
    *,
    question: str,
    retrieval_queries: list[str],
    routed_topics: list[str],
    personalization_brief: str,
    history_block: str,
    confidence_instruction: str,
    answer_format: str,
    context_blocks: list[str],
) -> str:
    retrieval_queries_text = "\n".join(f"- {query}" for query in retrieval_queries)
    question_topics_text = ", ".join(routed_topics) if routed_topics else "general"

    return (
        f"Question:\n{question}\n\n"
        f"Retrieval queries used:\n{retrieval_queries_text}\n\n"
        f"Routed topics:\n- {question_topics_text}\n\n"
        f"Personalization facts:\n{personalization_brief}\n\n"
        f"Recent conversation for continuity:\n{history_block}\n\n"
        f"{confidence_instruction}\n\n"
        "Answer protocol:\n"
        f"{answer_format}\n\n"
        "Additional rules:\n"
        "- Explicitly identify the current bottleneck before giving tactics.\n"
        "- Choose one primary framework, not a grab-bag of generic tips.\n"
        "- Make actions ordered by priority.\n"
        "- Define what to watch in numbers or operational signals.\n"
        "- State assumptions or uncertainty when evidence is incomplete.\n"
        "- If multiple sources disagree, say what is most likely and why.\n"
        "- Build the answer in two layers when helpful: first the source-grounded conclusion, then a brief practical extension from general model knowledge.\n"
        "- If you use general model knowledge, label it explicitly in natural Russian, for example: 'Практическое дополнение (общие знания модели)'.\n"
        "- Use inline citations only for claims supported by the supplied source context.\n"
        "- The main answer body must stay source-grounded. If the sources mostly support categories rather than named tools, say that directly.\n"
        "- Do not name specific vendors or products in the main source-grounded section unless those names are clearly present in the supplied source context.\n"
        "- If the user asks for concrete systems and the sources mostly support categories, present categories in the main answer and move named tools to the labeled model-knowledge section only.\n"
        "- Do not state exact pricing, budget thresholds, or 'businesses pay $X for this' as a proven fact unless the supplied context supports that specific claim.\n"
        "- If you mention pricing without direct support in the supplied context, frame it as a market-oriented estimate or implementation-dependent range in the labeled model-knowledge section.\n"
        "- Do not imply that named products, prices, or market facts came from Hormozi clips unless the source context actually shows that.\n"
        "- Do not ask another clarifying question here. Use the best bounded assumption and say what that assumption is.\n\n"
        "Source context:\n"
        + "\n\n".join(context_blocks)
    )


class HormoziAdvisor:
    def __init__(
        self,
        collection_name: str = "hormozi",
        persist_dir: str = ".chroma",
        max_distance: float = 1.25,
        chunks_path: str | None = None,
    ) -> None:
        self.collection_name = collection_name
        self.persist_dir = persist_dir
        self.max_distance = max_distance
        self.embedding_model = get_optional_env("EMBEDDING_MODEL", "text-embedding-3-small")
        self.chat_model = get_optional_env("CHAT_MODEL", "gpt-4.1-mini")
        self.chunks_path = chunks_path or get_optional_env("CHUNKS_PATH", "data/chunks.jsonl")
        self.openai_client = OpenAI(api_key=get_required_env("OPENAI_API_KEY"))
        self.chroma_client = chromadb.PersistentClient(path=self.persist_dir)
        self.collection = self.chroma_client.get_collection(self.collection_name)

        self._chunk_records_by_id: dict[str, dict[str, Any]] = {}
        self._keyword_index: dict[str, list[str]] = {}
        self._keyword_ready = False

    def _ensure_keyword_index(self) -> None:
        if self._keyword_ready:
            return

        path = Path(self.chunks_path)
        if not path.exists():
            self._keyword_ready = True
            return

        keyword_index: dict[str, list[str]] = defaultdict(list)
        chunk_records_by_id: dict[str, dict[str, Any]] = {}

        for row in read_jsonl(path):
            chunk_id = str(row.get("id", "") or row.get("chunk_id", "")).strip()
            text = str(row.get("text", "")).strip()
            if not chunk_id or not text:
                continue

            chunk_records_by_id[chunk_id] = row
            searchable = " ".join(
                [
                    str(row.get("title", "")),
                    text,
                    str(row.get("topic_labels", "")),
                    str(row.get("topic_primary", "")),
                    str(row.get("source_type", "")),
                ]
            )
            for token in set(tokenize_for_search(searchable)):
                keyword_index[token].append(chunk_id)

        self._chunk_records_by_id = chunk_records_by_id
        self._keyword_index = dict(keyword_index)
        self._keyword_ready = True

    def _dense_query(
        self,
        query_embeddings: list[list[float]],
        candidate_limit: int,
    ) -> list[RetrievalCandidate]:
        result = self.collection.query(
            query_embeddings=query_embeddings,
            n_results=candidate_limit,
            include=["documents", "metadatas", "distances"],
        )
        return self._candidates_from_query_result(result, source="dense")

    def _dense_query_with_route(
        self,
        query_embedding: list[float],
        routed_topics: list[str],
        candidate_limit: int,
    ) -> list[RetrievalCandidate]:
        if not routed_topics:
            return []

        routed_candidates: list[RetrievalCandidate] = []
        for topic in routed_topics[:2]:
            result = self.collection.query(
                query_embeddings=[query_embedding],
                n_results=max(4, candidate_limit // 2),
                where={"topic_primary": topic},
                include=["documents", "metadatas", "distances"],
            )
            routed_candidates.extend(self._candidates_from_query_result(result, source=f"route:{topic}"))
        return routed_candidates

    def _candidates_from_query_result(
        self,
        result: dict[str, Any],
        source: str,
    ) -> list[RetrievalCandidate]:
        documents = result.get("documents") or []
        metadatas = result.get("metadatas") or []
        distances = result.get("distances") or []
        ids = result.get("ids") or [[None for _ in docs_row] for docs_row in documents]

        candidates: list[RetrievalCandidate] = []
        for docs_row, metas_row, distances_row, ids_row in zip(documents, metadatas, distances, ids):
            for doc, meta, distance, raw_id in zip(docs_row, metas_row, distances_row, ids_row):
                if not meta:
                    continue
                chunk_id = str(meta.get("chunk_id", raw_id or ""))
                if not chunk_id:
                    continue
                candidate = RetrievalCandidate(
                    chunk_id=chunk_id,
                    text=str(doc),
                    metadata=dict(meta),
                    dense_distance=float(distance) if distance is not None else None,
                )
                candidate.add_source(source)
                candidates.append(candidate)
        return candidates

    def _keyword_candidates(
        self,
        query_text: str,
        routed_topics: list[str],
        limit: int,
    ) -> list[RetrievalCandidate]:
        self._ensure_keyword_index()
        if not self._keyword_index or not self._chunk_records_by_id:
            return []

        query_tokens = tokenize_for_search(query_text)
        if not query_tokens:
            return []

        keyword_scores: dict[str, float] = defaultdict(float)
        for token in query_tokens:
            postings = self._keyword_index.get(token)
            if not postings:
                continue
            idf = 1.0 / (1.0 + math.log(1.0 + len(postings)))
            for chunk_id in postings:
                keyword_scores[chunk_id] += idf

        if not keyword_scores:
            return []

        ranked = sorted(keyword_scores.items(), key=lambda item: item[1], reverse=True)[:limit]
        candidates: list[RetrievalCandidate] = []
        for chunk_id, score in ranked:
            row = self._chunk_records_by_id.get(chunk_id)
            if not row:
                continue
            metadata = {key: value for key, value in row.items() if key not in {"id", "text"}}
            metadata["chunk_id"] = chunk_id
            candidate = RetrievalCandidate(
                chunk_id=chunk_id,
                text=str(row.get("text", "")),
                metadata=metadata,
                keyword_score=score,
            )
            candidate.route_bonus = routing_bonus(metadata, routed_topics)
            candidate.add_source("keyword")
            candidates.append(candidate)
        return candidates

    def _merge_candidates(
        self,
        dense_candidates: list[RetrievalCandidate],
        keyword_candidates: list[RetrievalCandidate],
        routed_topics: list[str],
    ) -> list[RetrievalCandidate]:
        merged: dict[str, RetrievalCandidate] = {}

        for candidate in dense_candidates + keyword_candidates:
            existing = merged.get(candidate.chunk_id)
            if existing is None:
                candidate.route_bonus = routing_bonus(candidate.metadata, routed_topics)
                merged[candidate.chunk_id] = candidate
                continue

            if candidate.dense_distance is not None:
                if existing.dense_distance is None or candidate.dense_distance < existing.dense_distance:
                    existing.dense_distance = candidate.dense_distance
                    existing.text = candidate.text
                    existing.metadata = candidate.metadata
            existing.keyword_score = max(existing.keyword_score, candidate.keyword_score)
            existing.route_bonus = max(existing.route_bonus, candidate.route_bonus or routing_bonus(existing.metadata, routed_topics))
            if candidate.retrieval_sources:
                for source in candidate.retrieval_sources:
                    existing.add_source(source)

        return list(merged.values())

    def _rerank_candidates(
        self,
        candidates: list[RetrievalCandidate],
        routed_topics: list[str],
        limit: int,
    ) -> list[RetrievalCandidate]:
        if not candidates:
            return []

        max_keyword = max((candidate.keyword_score for candidate in candidates), default=0.0)
        for candidate in candidates:
            dense_component = 0.0
            if candidate.dense_distance is not None:
                dense_component = 1.0 / (1.0 + candidate.dense_distance)
            keyword_component = 0.0
            if max_keyword > 0:
                keyword_component = candidate.keyword_score / max_keyword

            candidate.route_bonus = max(candidate.route_bonus, routing_bonus(candidate.metadata, routed_topics))
            candidate.final_score = (dense_component * 0.68) + (keyword_component * 0.18) + candidate.route_bonus

        ranked = sorted(
            candidates,
            key=lambda candidate: (
                candidate.final_score,
                topic_match_strength(candidate.metadata, routed_topics),
                -(candidate.dense_distance or 99.0),
                candidate.keyword_score,
            ),
            reverse=True,
        )

        if not routed_topics:
            return select_diverse_candidates(ranked, limit)

        matched = [candidate for candidate in ranked if candidate_matches_topics(candidate, routed_topics)]
        unmatched = [candidate for candidate in ranked if not candidate_matches_topics(candidate, routed_topics)]
        prioritized = select_diverse_candidates(matched, limit)
        if len(prioritized) < limit:
            prioritized.extend(select_diverse_candidates(unmatched, limit - len(prioritized)))
        return prioritized

    def _retrieve_candidates(
        self,
        retrieval_queries: list[str],
        routed_topics: list[str],
        final_top_k: int,
    ) -> list[RetrievalCandidate]:
        query_embeddings = self.openai_client.embeddings.create(
            model=self.embedding_model,
            input=retrieval_queries,
        ).data
        embedding_vectors = [item.embedding for item in query_embeddings]

        candidate_limit = max(final_top_k * 4, 16)
        dense_candidates = self._dense_query(embedding_vectors, candidate_limit=candidate_limit)
        if embedding_vectors:
            dense_candidates.extend(
                self._dense_query_with_route(
                    query_embedding=embedding_vectors[0],
                    routed_topics=routed_topics,
                    candidate_limit=candidate_limit,
                )
            )

        keyword_candidates: list[RetrievalCandidate] = []
        for query in retrieval_queries:
            keyword_candidates.extend(
                self._keyword_candidates(
                    query_text=query,
                    routed_topics=routed_topics,
                    limit=max(final_top_k * 6, 20),
                )
            )

        merged = self._merge_candidates(dense_candidates, keyword_candidates, routed_topics)
        return self._rerank_candidates(merged, routed_topics, limit=final_top_k)

    def ask(
        self,
        question: str,
        mode_name: str = "standard",
        top_k: int = 0,
        max_chars_per_chunk: int = 0,
        conversation_history: str = "",
        user_profile: str = "",
    ) -> AskResult:
        normalized_question = question.strip()
        if not normalized_question:
            raise ValueError("Question must not be empty.")
        if mode_name not in MODE_CONFIG:
            raise ValueError(f"Unsupported mode: {mode_name}")

        profile_facts = parse_user_profile(user_profile)
        clarification = build_clarification_question(
            question=normalized_question,
            profile_facts=profile_facts,
            conversation_history=conversation_history,
        )
        if clarification:
            return AskResult(
                question=normalized_question,
                mode=mode_name,
                answer=clarification,
                sources=[],
                low_confidence=False,
                needs_clarification=True,
            )

        mode = MODE_CONFIG[mode_name]
        final_top_k = top_k or mode.top_k
        final_max_chars = max_chars_per_chunk or mode.max_chars_per_chunk
        routed_topics = extract_routing_topics(normalized_question, profile_facts)
        retrieval_queries = build_retrieval_queries(normalized_question, conversation_history, mode_name, routed_topics)
        selected_candidates = self._retrieve_candidates(
            retrieval_queries=retrieval_queries,
            routed_topics=routed_topics,
            final_top_k=final_top_k,
        )
        if not selected_candidates:
            raise RuntimeError("No evidence found in the index. Ask after running ingest and build_index.")

        low_confidence = not any(
            candidate.dense_distance is not None and candidate.dense_distance <= self.max_distance
            for candidate in selected_candidates
        )

        context_blocks, sources = build_context_blocks(
            candidates=selected_candidates,
            max_chars_per_chunk=final_max_chars,
        )

        confidence_instruction = (
            "Retrieval confidence is low. Start by clearly stating uncertainty, then give only bounded recommendations."
            if low_confidence
            else "Retrieval confidence is acceptable. Be direct and decisive."
        )
        personalization_brief = build_personalization_brief(profile_facts)
        history_block = conversation_history.strip() or "- none"
        system_prompt = build_system_prompt()
        user_prompt = build_user_prompt(
            question=normalized_question,
            retrieval_queries=retrieval_queries,
            routed_topics=routed_topics,
            personalization_brief=personalization_brief,
            history_block=history_block,
            confidence_instruction=confidence_instruction,
            answer_format=mode.answer_format,
            context_blocks=context_blocks,
        )

        response = self.openai_client.chat.completions.create(
            model=self.chat_model,
            temperature=0.2,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
        )

        answer = (response.choices[0].message.content or "").strip()
        return AskResult(
            question=normalized_question,
            mode=mode_name,
            answer=answer,
            sources=sources,
            low_confidence=low_confidence,
            needs_clarification=False,
        )


def render_sources_text(sources: list[SourceRef]) -> list[str]:
    return [f"[{source.index}] {source.title} | {source.timestamp} | {source.url}" for source in sources]
