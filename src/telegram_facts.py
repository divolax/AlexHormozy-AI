from __future__ import annotations

import re

from src.telegram_memory import MemoryFact, clip_text


FACT_LABELS: dict[str, str] = {
    "business": "Бизнес",
    "niche": "Ниша",
    "audience": "Аудитория",
    "offer": "Оффер",
    "goal": "Цель",
    "constraint": "Ограничение",
    "stage": "Стадия",
}

FACT_ALIASES: dict[str, str] = {
    "business": "business",
    "biz": "business",
    "business_model": "business",
    "бизнес": "business",
    "ниша": "niche",
    "niche": "niche",
    "audience": "audience",
    "aud": "audience",
    "аудитория": "audience",
    "offer": "offer",
    "product": "offer",
    "service": "offer",
    "оффер": "offer",
    "услуга": "offer",
    "продукт": "offer",
    "goal": "goal",
    "цель": "goal",
    "constraint": "constraint",
    "pain": "constraint",
    "problem": "constraint",
    "ограничение": "constraint",
    "проблема": "constraint",
    "stage": "stage",
    "стадия": "stage",
}

FIRST_PERSON_HINTS = (
    "я ",
    "у меня",
    "мой ",
    "моя ",
    "моё ",
    "мои ",
    "i ",
    "my ",
    "we ",
    "our ",
)

FACT_PATTERNS: dict[str, list[tuple[re.Pattern[str], float]]] = {
    "business": [
        (re.compile(r"\b(?:у меня|мой бизнес|мы|i run|my business is)\s+([^.!?\n;]+)", re.IGNORECASE), 0.86),
        (
            re.compile(
                r"\b(агентств[ао]?\b[^.!?\n;]*|сервисн\w+\s+бизнес[^.!?\n;]*|saas[^.!?\n;]*|e-?commerce[^.!?\n;]*|консалт\w*[^.!?\n;]*)",
                re.IGNORECASE,
            ),
            0.72,
        ),
    ],
    "niche": [
        (re.compile(r"\b(?:в нише|ниша|niche(?: is)?)\s+([^.!?\n;]+)", re.IGNORECASE), 0.84),
        (
            re.compile(r"\b(?:работаю с|work with|serve)\s+([^.!?\n;]+)", re.IGNORECASE),
            0.7,
        ),
    ],
    "audience": [
        (
            re.compile(
                r"\b(?:мои клиенты|клиенты|целевая аудитория|target audience|customers|clients(?: are)?)\s+([^.!?\n;]+)",
                re.IGNORECASE,
            ),
            0.82,
        ),
        (
            re.compile(r"\b(?:для|for)\s+([^.!?\n;]{6,80})", re.IGNORECASE),
            0.62,
        ),
    ],
    "offer": [
        (
            re.compile(
                r"\b(?:продаю|offer(?: is)?|selling|sell|мы продаем|я продаю|предлагаю)\s+([^.!?\n;]+)",
                re.IGNORECASE,
            ),
            0.84,
        ),
    ],
    "goal": [
        (
            re.compile(
                r"\b(?:хочу|цель(?: у меня)?|моя цель|планирую|want to|goal is|trying to|need to)\s+([^.!?\n;]+)",
                re.IGNORECASE,
            ),
            0.88,
        ),
    ],
    "constraint": [
        (
            re.compile(
                r"\b(?:не могу|нет|без|ограничение|проблема|мешает|struggling with|can't|cannot|no)\s+([^.!?\n;]+)",
                re.IGNORECASE,
            ),
            0.8,
        ),
    ],
    "stage": [
        (
            re.compile(
                r"\b(?:я только запускаюсь|только запускаюсь|на старте|новый бизнес|early stage|just started|starting out)\b([^.!?\n;]*)",
                re.IGNORECASE,
            ),
            0.83,
        ),
        (
            re.compile(
                r"\b(?:выручка|revenue|команда из|team of)\s+([^.!?\n;]+)",
                re.IGNORECASE,
            ),
            0.68,
        ),
    ],
}


def normalize_fact_key(value: str) -> str | None:
    normalized = re.sub(r"\s+", "_", value.strip().lower())
    return FACT_ALIASES.get(normalized)


def extract_memory_facts(text: str) -> list[MemoryFact]:
    normalized = re.sub(r"\s+", " ", text.strip())
    if len(normalized) < 12:
        return []

    lowered = f" {normalized.lower()} "
    if not any(hint in lowered for hint in FIRST_PERSON_HINTS):
        return []

    facts: dict[str, MemoryFact] = {}

    for key, patterns in FACT_PATTERNS.items():
        for pattern, confidence in patterns:
            match = pattern.search(normalized)
            if match is None:
                continue

            value = sanitize_fact_value(match.group(1) if match.groups() else match.group(0))
            if not value:
                continue

            facts[key] = MemoryFact(
                key=key,
                value=clip_text(value, 140),
                confidence=confidence,
            )
            break

    return list(facts.values())


def sanitize_fact_value(value: str) -> str:
    cleaned = value.strip(" .,:;!?-")
    cleaned = re.sub(r"\s+", " ", cleaned)
    cleaned = re.sub(r"^(что|чтобы|is|are)\s+", "", cleaned, flags=re.IGNORECASE)
    for marker in (" and i ", " and we ", " but i ", " but we ", " и я ", " и мы ", " но "):
        marker_index = cleaned.lower().find(marker)
        if marker_index > 0:
            cleaned = cleaned[:marker_index].strip(" .,:;!?-")
            break
    if len(cleaned) < 4:
        return ""
    return cleaned
