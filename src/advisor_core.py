from __future__ import annotations

from dataclasses import dataclass

import chromadb
from openai import OpenAI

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


MODE_CONFIG: dict[str, AskMode] = {
    "quick": AskMode(
        top_k=4,
        max_chars_per_chunk=650,
        answer_format=(
            "Формат ответа:\n"
            "1) Прямой ответ в 2-4 предложениях\n"
            "2) 3 приоритетных действия\n"
            "3) Главный риск"
        ),
    ),
    "standard": AskMode(
        top_k=5,
        max_chars_per_chunk=900,
        answer_format=(
            "Формат ответа:\n"
            "1) Короткий ответ\n"
            "2) 3-5 шагов действий\n"
            "3) Риски и допущения"
        ),
    ),
    "deep": AskMode(
        top_k=8,
        max_chars_per_chunk=1400,
        answer_format=(
            "Формат ответа:\n"
            "1) Короткий ответ\n"
            "2) Стратегический разбор\n"
            "3) 5-7 шагов действий в порядке приоритета\n"
            "4) Риски и допущения"
        ),
    ),
}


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


class HormoziAdvisor:
    def __init__(
        self,
        collection_name: str = "hormozi",
        persist_dir: str = ".chroma",
        max_distance: float = 1.25,
    ) -> None:
        self.collection_name = collection_name
        self.persist_dir = persist_dir
        self.max_distance = max_distance
        self.embedding_model = get_optional_env("EMBEDDING_MODEL", "text-embedding-3-small")
        self.chat_model = get_optional_env("CHAT_MODEL", "gpt-4.1-mini")
        self.openai_client = OpenAI(api_key=get_required_env("OPENAI_API_KEY"))
        self.chroma_client = chromadb.PersistentClient(path=self.persist_dir)
        self.collection = self.chroma_client.get_collection(self.collection_name)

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

        mode = MODE_CONFIG[mode_name]
        final_top_k = top_k or mode.top_k
        final_max_chars = max_chars_per_chunk or mode.max_chars_per_chunk

        query_embedding = self.openai_client.embeddings.create(
            model=self.embedding_model,
            input=[normalized_question],
        ).data[0].embedding

        result = self.collection.query(
            query_embeddings=[query_embedding],
            n_results=final_top_k,
            include=["documents", "metadatas", "distances"],
        )

        documents = (result.get("documents") or [[]])[0]
        metadatas = (result.get("metadatas") or [[]])[0]
        distances = (result.get("distances") or [[]])[0]

        if not documents:
            raise RuntimeError("No evidence found in the index. Ask after running ingest and build_index.")

        low_confidence = all(
            distance is not None and float(distance) > self.max_distance for distance in distances
        )

        context_blocks: list[str] = []
        sources: list[SourceRef] = []

        for idx, (doc, meta, distance) in enumerate(zip(documents, metadatas, distances), start=1):
            if not meta:
                continue

            title = str(meta.get("title", "Unknown title"))
            url = str(meta.get("url", ""))
            start_sec = float(meta.get("start_sec", 0.0))
            timestamp = format_timestamp(start_sec)
            timestamp_url = with_timestamp_url(url, start_sec)
            excerpt = clip_text(str(doc), final_max_chars)
            safe_distance = float(distance) if distance is not None else None
            distance_text = f"{safe_distance:.4f}" if safe_distance is not None else "n/a"

            context_blocks.append(
                f"[{idx}] Заголовок: {title}\n"
                f"Таймкод: {timestamp}\n"
                f"Дистанция: {distance_text}\n"
                f"Фрагмент: {excerpt}"
            )
            sources.append(
                SourceRef(
                    index=idx,
                    title=title,
                    timestamp=timestamp,
                    url=timestamp_url,
                    distance=safe_distance,
                    excerpt=excerpt,
                )
            )

        safety_prefix = (
            "Уверенность в контексте низкая. Сначала явно обозначь неопределенность, потом давай рекомендации."
            if low_confidence
            else ""
        )

        system_prompt = (
            "Ты бизнес-советник, вдохновленный стилем коммуникации Alex Hormozi. "
            "Не называй себя Alex Hormozi и не создавай впечатление прямой идентичности. "
            "Пиши прямо, практично и с упором на метрики. "
            "Используй только предоставленный контекст как источник истины для рекомендаций. "
            "Память о пользователе и истории диалога нужна только для персонализации и связности разговора. "
            "Если память противоречит текущему сообщению пользователя, доверяй текущему сообщению. "
            "Если данных недостаточно, скажи об этом прямо. "
            "Избегай воды и гиперболы. Ссылайся на источники в тексте как [1], [2] и так далее."
        )

        memory_sections: list[str] = []
        if user_profile.strip():
            memory_sections.append(f"Профиль пользователя:\n{user_profile.strip()}")
        if conversation_history.strip():
            memory_sections.append(f"Недавний контекст диалога:\n{conversation_history.strip()}")

        memory_block = ""
        if memory_sections:
            memory_block = "\n\nПамять для персонализации:\n" + "\n\n".join(memory_sections)

        user_prompt = (
            f"{safety_prefix}\n\n"
            "Отвечай на русском языке, если пользователь явно не попросил другой язык.\n"
            "Ответ должен быть плотным, конкретным и полезным.\n"
            f"{mode.answer_format}\n\n"
            f"Вопрос:\n{normalized_question}\n\n"
            f"{memory_block}\n\n"
            "Контекст:\n"
            + "\n\n".join(context_blocks)
        )

        response = self.openai_client.chat.completions.create(
            model=self.chat_model,
            temperature=0.2,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
        )

        answer = response.choices[0].message.content or ""
        return AskResult(
            question=normalized_question,
            mode=mode_name,
            answer=answer,
            sources=sources,
            low_confidence=low_confidence,
        )


def render_sources_text(sources: list[SourceRef]) -> list[str]:
    return [f"[{source.index}] {source.title} | {source.timestamp} | {source.url}" for source in sources]
