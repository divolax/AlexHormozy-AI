from __future__ import annotations

import re

TOPIC_KEYWORDS: dict[str, tuple[str, ...]] = {
    "ai_automation": (
        "ai",
        "artificial intelligence",
        "neural network",
        "neural networks",
        "llm",
        "gpt",
        "agent",
        "agents",
        "automation",
        "automate",
        "autonomous",
        "workflow automation",
        "copilot",
        "chatbot",
        "rag",
        "ai ads",
        "нейросет",
        "искусственн",
        "ии ",
        "ии,",
        "ии.",
        "агент",
        "агенты",
        "автоматизац",
        "автоматизир",
        "копилот",
    ),
    "enterprise": (
        "enterprise",
        "corporation",
        "corporate",
        "large company",
        "fortune 500",
        "procurement",
        "stakeholder",
        "security review",
        "legal review",
        "compliance",
        "governance",
        "legacy system",
        "integration",
        "integrations",
        "b2b enterprise",
        "corp",
        "корпорац",
        "крупн",
        "enterprise sales",
        "security",
        "risk",
        "регулятор",
        "комплаенс",
        "интеграц",
        "закупк",
        "стейкхолдер",
    ),
    "offer": (
        "offer",
        "value proposition",
        "guarantee",
        "grand slam",
        "niche",
        "оффер",
        "предложение",
        "ценностное предложение",
        "гарантия",
    ),
    "pricing": (
        "price",
        "pricing",
        "discount",
        "premium",
        "margin",
        "close rate",
        "цена",
        "ценообраз",
        "скидк",
        "маржа",
        "чек",
    ),
    "lead_gen": (
        "lead",
        "traffic",
        "ads",
        "advert",
        "acquisition",
        "audience",
        "marketing",
        "лид",
        "трафик",
        "реклам",
        "привлеч",
        "маркет",
        "заявк",
    ),
    "sales": (
        "sales",
        "closer",
        "closing",
        "objection",
        "appointment",
        "call",
        "setter",
        "продаж",
        "закрыти",
        "возраж",
        "созвон",
        "звонок",
        "запись",
    ),
    "retention": (
        "retain",
        "retention",
        "churn",
        "renewal",
        "lifetime value",
        "ltv",
        "удерж",
        "отток",
        "продлен",
        "повторн",
        "ltv",
    ),
    "fulfillment": (
        "fulfillment",
        "delivery",
        "customer success",
        "onboarding",
        "ops",
        "исполн",
        "оказани",
        "доставк",
        "результат клиент",
        "онборд",
        "операцион",
    ),
    "hiring": (
        "hire",
        "hiring",
        "recruit",
        "team",
        "manager",
        "employee",
        "найм",
        "наним",
        "команд",
        "менеджер",
        "сотрудник",
    ),
    "incentives": (
        "incentive",
        "commission",
        "bonus",
        "compensation",
        "pay plan",
        "мотивац",
        "комисси",
        "бонус",
        "компенсац",
        "оплата",
    ),
    "cash_flow": (
        "cash",
        "cash flow",
        "profit",
        "runway",
        "burn",
        "expense",
        "кэш",
        "денежн",
        "прибыл",
        "расход",
        "кассов",
    ),
    "service_business": (
        "agency",
        "service business",
        "consulting",
        "gym",
        "client service",
        "агентств",
        "сервисн",
        "услуг",
        "консалт",
        "студия",
    ),
    "saas": ("saas", "software", "subscription", "trial", "demo", "подписк", "софт", "демо"),
    "local_business": (
        "local business",
        "location",
        "dentist",
        "med spa",
        "clinic",
        "roofing",
        "локальн",
        "офлайн",
        "клиник",
        "стоматолог",
        "салон",
        "медспа",
    ),
    "ops_automation": (
        "process automation",
        "back office",
        "document processing",
        "ticket routing",
        "support automation",
        "knowledge base",
        "internal tools",
        "workflow",
        "operations automation",
        "manual task",
        "sop",
        "approve",
        "approval",
        "invoice processing",
        "crm automation",
        "erp",
        "операцион",
        "процесс",
        "документооборот",
        "внутренн",
        "маршрутизац",
        "тикет",
        "knowledge assistant",
        "support agent",
    ),
}

SOURCE_TYPE_KEYWORDS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("podcast", ("podcast",)),
    ("interview", ("interview",)),
    ("qa", ("q&a", "qa", "questions", "ask me anything", "ama")),
    ("keynote", ("keynote", "speech", "seminar", "lecture", "presentation")),
    ("workshop", ("workshop", "training", "masterclass", "breakdown")),
    ("clip", ("clip", "highlight", "short excerpt", "best of")),
)

SHORTS_MARKERS = ("#shorts", " shorts ", " youtube short ", " yt short ")
TEXT_NORMALIZE_RE = re.compile(r"[^a-z0-9\s]+")


def normalize_text(value: str) -> str:
    lowered = value.lower()
    cleaned = TEXT_NORMALIZE_RE.sub(" ", lowered)
    return re.sub(r"\s+", " ", cleaned).strip()


def _keyword_weight(keyword: str) -> float:
    words = keyword.split()
    return 1.0 + (0.35 * max(0, len(words) - 1)) + min(len(keyword), 14) / 20.0


def rank_topics(*parts: str, limit: int = 4, candidates: list[str] | None = None) -> list[str]:
    haystack = normalize_text(" ".join(part for part in parts if part))
    if not haystack:
        return []

    allowed = set(candidates) if candidates else None
    scored: list[tuple[str, float, int]] = []
    for order, (topic, keywords) in enumerate(TOPIC_KEYWORDS.items()):
        if allowed and topic not in allowed:
            continue
        score = sum(_keyword_weight(keyword) for keyword in keywords if keyword in haystack)
        if score > 0:
            scored.append((topic, score, order))

    ranked = sorted(scored, key=lambda item: (-item[1], item[2]))
    return [topic for topic, _, _ in ranked[:limit]]


def classify_topics(*parts: str, limit: int = 4) -> list[str]:
    haystack = normalize_text(" ".join(part for part in parts if part))
    matches: list[str] = []
    for topic, keywords in TOPIC_KEYWORDS.items():
        if any(keyword in haystack for keyword in keywords):
            matches.append(topic)
        if len(matches) >= limit:
            break
    return matches


def infer_source_type(title: str, description: str, duration_sec: int) -> str:
    haystack = f" {normalize_text(f'{title} {description}')} "

    if any(marker in haystack for marker in SHORTS_MARKERS) or duration_sec < 180:
        return "short"

    for source_type, keywords in SOURCE_TYPE_KEYWORDS:
        if any(keyword in haystack for keyword in keywords):
            return source_type

    if duration_sec >= 3600:
        return "long_form"
    if duration_sec >= 1200:
        return "lesson"
    return "video"


def duration_bucket(duration_sec: int) -> str:
    if duration_sec < 180:
        return "short"
    if duration_sec < 900:
        return "medium"
    if duration_sec < 2400:
        return "long"
    return "extended"
