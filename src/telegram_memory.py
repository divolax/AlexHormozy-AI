from __future__ import annotations

import json
import logging
from dataclasses import asdict, dataclass, field

from src.advisor_core import SourceRef
from src.db import has_database_config, postgres_connection
from src.settings import get_optional_env


logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class ChatMessage:
    role: str
    text: str


@dataclass(frozen=True)
class MemoryFact:
    key: str
    value: str
    confidence: float = 0.5


@dataclass(frozen=True)
class MemoryBundle:
    recent_messages: list[ChatMessage] = field(default_factory=list)
    facts: list[MemoryFact] = field(default_factory=list)

    def render_history(self) -> str:
        if not self.recent_messages:
            return ""
        role_labels = {
            "user": "Пользователь",
            "assistant": "Ассистент",
            "system": "Система",
        }
        return "\n".join(
            f"- {role_labels.get(message.role, message.role)}: {message.text}"
            for message in self.recent_messages
        )

    def render_facts(self, labels: dict[str, str] | None = None) -> str:
        if not self.facts:
            return ""
        fact_labels = labels or {}
        return "\n".join(
            f"- {fact_labels.get(fact.key, fact.key)}: {fact.value}"
            for fact in self.facts
        )


@dataclass
class ChatSession:
    mode: str = "standard"
    last_sources: list[SourceRef] = field(default_factory=list)
    last_question: str = ""


def clip_text(text: str, limit: int) -> str:
    normalized = " ".join(text.strip().split())
    if len(normalized) <= limit:
        return normalized
    clipped = normalized[:limit].rsplit(" ", 1)[0].strip()
    return (clipped or normalized[:limit]).strip() + " ..."


class InMemoryTelegramMemory:
    def __init__(self, history_limit: int = 100) -> None:
        self.history_limit = max(10, history_limit)
        self.sessions: dict[int, ChatSession] = {}
        self.messages: dict[int, list[ChatMessage]] = {}
        self.facts: dict[int, dict[str, MemoryFact]] = {}

    def get_session(self, chat_id: int) -> ChatSession:
        session = self.sessions.get(chat_id)
        if session is None:
            session = ChatSession()
            self.sessions[chat_id] = session
        return session

    def touch_chat(
        self,
        chat_id: int,
        user_id: int | None = None,
        username: str | None = None,
        first_name: str | None = None,
        last_name: str | None = None,
    ) -> ChatSession:
        return self.get_session(chat_id)

    def set_mode(self, chat_id: int, mode: str) -> ChatSession:
        session = self.get_session(chat_id)
        session.mode = mode
        return session

    def save_exchange(
        self,
        chat_id: int,
        question: str,
        answer_text: str,
        sources: list[SourceRef],
    ) -> ChatSession:
        session = self.get_session(chat_id)
        session.last_question = question
        session.last_sources = list(sources)

        history = self.messages.setdefault(chat_id, [])
        history.append(ChatMessage(role="user", text=question))
        history.append(ChatMessage(role="assistant", text=answer_text))
        if len(history) > self.history_limit:
            self.messages[chat_id] = history[-self.history_limit :]
        return session

    def get_recent_history(
        self,
        chat_id: int,
        limit: int = 6,
        max_chars: int = 1200,
    ) -> list[ChatMessage]:
        history = list(self.messages.get(chat_id, []))
        if limit > 0:
            history = history[-limit:]
        return self._trim_messages(history, max_chars=max_chars)

    def get_user_facts(
        self,
        chat_id: int,
        limit: int = 8,
        max_chars: int = 700,
    ) -> list[MemoryFact]:
        facts = list(self.facts.get(chat_id, {}).values())
        facts.sort(key=lambda fact: (-fact.confidence, fact.key))
        if limit > 0:
            facts = facts[:limit]
        return self._trim_facts(facts, max_chars=max_chars)

    def upsert_user_facts(self, chat_id: int, facts: list[MemoryFact]) -> None:
        if not facts:
            return
        current = self.facts.setdefault(chat_id, {})
        for fact in facts:
            current[fact.key] = fact

    def delete_user_facts(self, chat_id: int, keys: list[str] | None = None) -> int:
        current = self.facts.setdefault(chat_id, {})
        if keys is None:
            deleted = len(current)
            current.clear()
            return deleted

        deleted = 0
        for key in keys:
            if key in current:
                del current[key]
                deleted += 1
        return deleted

    def build_context_bundle(
        self,
        chat_id: int,
        history_limit: int = 6,
        history_chars: int = 1200,
        facts_limit: int = 8,
        facts_chars: int = 700,
    ) -> MemoryBundle:
        return MemoryBundle(
            recent_messages=self.get_recent_history(chat_id, limit=history_limit, max_chars=history_chars),
            facts=self.get_user_facts(chat_id, limit=facts_limit, max_chars=facts_chars),
        )

    def reset_session(self, chat_id: int) -> ChatSession:
        session = ChatSession()
        self.sessions[chat_id] = session
        self.messages[chat_id] = []
        return session

    @staticmethod
    def _trim_messages(messages: list[ChatMessage], max_chars: int) -> list[ChatMessage]:
        if max_chars <= 0:
            return messages
        total = 0
        selected: list[ChatMessage] = []
        for message in reversed(messages):
            clipped = clip_text(message.text, 400)
            projected = total + len(clipped)
            if selected and projected > max_chars:
                break
            selected.append(ChatMessage(role=message.role, text=clipped))
            total = projected
        return list(reversed(selected))

    @staticmethod
    def _trim_facts(facts: list[MemoryFact], max_chars: int) -> list[MemoryFact]:
        if max_chars <= 0:
            return facts
        total = 0
        selected: list[MemoryFact] = []
        for fact in facts:
            clipped = clip_text(fact.value, 220)
            projected = total + len(clipped)
            if selected and projected > max_chars:
                break
            selected.append(MemoryFact(key=fact.key, value=clipped, confidence=fact.confidence))
            total = projected
        return selected


class PostgresTelegramMemory:
    def __init__(self, history_limit: int = 100) -> None:
        self.history_limit = max(10, history_limit)
        self._initialize_schema()

    def _initialize_schema(self) -> None:
        statements = [
            """
            CREATE TABLE IF NOT EXISTS telegram_chats (
                chat_id BIGINT PRIMARY KEY,
                user_id BIGINT NULL,
                username TEXT NULL,
                first_name TEXT NULL,
                last_name TEXT NULL,
                current_mode TEXT NOT NULL DEFAULT 'standard',
                created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                CHECK (current_mode IN ('quick', 'standard', 'deep'))
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS telegram_messages (
                id BIGSERIAL PRIMARY KEY,
                chat_id BIGINT NOT NULL REFERENCES telegram_chats(chat_id) ON DELETE CASCADE,
                role TEXT NOT NULL,
                message_text TEXT NOT NULL,
                sources_json JSONB NULL,
                created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                CHECK (role IN ('user', 'assistant', 'system'))
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS telegram_chat_state (
                chat_id BIGINT PRIMARY KEY REFERENCES telegram_chats(chat_id) ON DELETE CASCADE,
                last_question TEXT NOT NULL DEFAULT '',
                last_answer_text TEXT NOT NULL DEFAULT '',
                last_sources_json JSONB NOT NULL DEFAULT '[]'::jsonb,
                context_summary TEXT NOT NULL DEFAULT '',
                updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS telegram_chat_facts (
                id BIGSERIAL PRIMARY KEY,
                chat_id BIGINT NOT NULL REFERENCES telegram_chats(chat_id) ON DELETE CASCADE,
                fact_key TEXT NOT NULL,
                fact_value TEXT NOT NULL,
                confidence REAL NOT NULL DEFAULT 0.5,
                created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                UNIQUE (chat_id, fact_key)
            )
            """,
            "CREATE INDEX IF NOT EXISTS idx_telegram_messages_chat_id_id ON telegram_messages (chat_id, id DESC)",
            "CREATE INDEX IF NOT EXISTS idx_telegram_chat_facts_chat_id_updated_at ON telegram_chat_facts (chat_id, updated_at DESC)",
        ]
        with postgres_connection() as connection:
            with connection.cursor() as cursor:
                for statement in statements:
                    cursor.execute(statement)
            connection.commit()

    def _ensure_chat(
        self,
        cursor: object,
        chat_id: int,
        user_id: int | None = None,
        username: str | None = None,
        first_name: str | None = None,
        last_name: str | None = None,
    ) -> None:
        cursor.execute(
            """
            INSERT INTO telegram_chats (
                chat_id,
                user_id,
                username,
                first_name,
                last_name
            )
            VALUES (%s, %s, %s, %s, %s)
            ON CONFLICT (chat_id) DO UPDATE
            SET user_id = COALESCE(EXCLUDED.user_id, telegram_chats.user_id),
                username = COALESCE(EXCLUDED.username, telegram_chats.username),
                first_name = COALESCE(EXCLUDED.first_name, telegram_chats.first_name),
                last_name = COALESCE(EXCLUDED.last_name, telegram_chats.last_name),
                updated_at = NOW()
            """,
            (chat_id, user_id, username, first_name, last_name),
        )
        cursor.execute(
            """
            INSERT INTO telegram_chat_state (chat_id)
            VALUES (%s)
            ON CONFLICT (chat_id) DO NOTHING
            """,
            (chat_id,),
        )

    def _row_to_session(self, row: tuple[str, str, str]) -> ChatSession:
        mode, last_question, last_sources_json = row
        parsed_sources = json.loads(last_sources_json or "[]")
        sources = [SourceRef(**source) for source in parsed_sources]
        return ChatSession(mode=mode, last_question=last_question, last_sources=sources)

    def get_session(self, chat_id: int) -> ChatSession:
        with postgres_connection() as connection:
            with connection.cursor() as cursor:
                self._ensure_chat(cursor, chat_id)
                cursor.execute(
                    """
                    SELECT chats.current_mode, state.last_question, state.last_sources_json::text
                    FROM telegram_chats AS chats
                    JOIN telegram_chat_state AS state ON state.chat_id = chats.chat_id
                    WHERE chats.chat_id = %s
                    """,
                    (chat_id,),
                )
                row = cursor.fetchone()
            connection.commit()
        if row is None:
            return ChatSession()
        return self._row_to_session(row)

    def touch_chat(
        self,
        chat_id: int,
        user_id: int | None = None,
        username: str | None = None,
        first_name: str | None = None,
        last_name: str | None = None,
    ) -> ChatSession:
        with postgres_connection() as connection:
            with connection.cursor() as cursor:
                self._ensure_chat(cursor, chat_id, user_id, username, first_name, last_name)
            connection.commit()
        return self.get_session(chat_id)

    def set_mode(self, chat_id: int, mode: str) -> ChatSession:
        with postgres_connection() as connection:
            with connection.cursor() as cursor:
                self._ensure_chat(cursor, chat_id)
                cursor.execute(
                    """
                    UPDATE telegram_chats
                    SET current_mode = %s, updated_at = NOW()
                    WHERE chat_id = %s
                    """,
                    (mode, chat_id),
                )
            connection.commit()
        return self.get_session(chat_id)

    def save_exchange(
        self,
        chat_id: int,
        question: str,
        answer_text: str,
        sources: list[SourceRef],
    ) -> ChatSession:
        sources_json = json.dumps([asdict(source) for source in sources], ensure_ascii=False)
        with postgres_connection() as connection:
            with connection.cursor() as cursor:
                self._ensure_chat(cursor, chat_id)
                cursor.execute(
                    """
                    UPDATE telegram_chat_state
                    SET last_question = %s,
                        last_answer_text = %s,
                        last_sources_json = %s::jsonb,
                        updated_at = NOW()
                    WHERE chat_id = %s
                    """,
                    (question, answer_text, sources_json, chat_id),
                )
                cursor.execute(
                    """
                    INSERT INTO telegram_messages (chat_id, role, message_text)
                    VALUES (%s, 'user', %s)
                    """,
                    (chat_id, question),
                )
                cursor.execute(
                    """
                    INSERT INTO telegram_messages (chat_id, role, message_text, sources_json)
                    VALUES (%s, 'assistant', %s, %s::jsonb)
                    """,
                    (chat_id, answer_text, sources_json),
                )
                cursor.execute(
                    """
                    DELETE FROM telegram_messages
                    WHERE chat_id = %s
                      AND id NOT IN (
                          SELECT id
                          FROM telegram_messages
                          WHERE chat_id = %s
                          ORDER BY id DESC
                          LIMIT %s
                      )
                    """,
                    (chat_id, chat_id, self.history_limit),
                )
            connection.commit()
        return self.get_session(chat_id)

    def get_recent_history(
        self,
        chat_id: int,
        limit: int = 6,
        max_chars: int = 1200,
    ) -> list[ChatMessage]:
        with postgres_connection() as connection:
            with connection.cursor() as cursor:
                self._ensure_chat(cursor, chat_id)
                cursor.execute(
                    """
                    SELECT role, message_text
                    FROM telegram_messages
                    WHERE chat_id = %s
                    ORDER BY id DESC
                    LIMIT %s
                    """,
                    (chat_id, max(1, limit)),
                )
                rows = cursor.fetchall()
            connection.commit()
        messages = [ChatMessage(role=row[0], text=row[1]) for row in reversed(rows)]
        return InMemoryTelegramMemory._trim_messages(messages, max_chars=max_chars)

    def get_user_facts(
        self,
        chat_id: int,
        limit: int = 8,
        max_chars: int = 700,
    ) -> list[MemoryFact]:
        with postgres_connection() as connection:
            with connection.cursor() as cursor:
                self._ensure_chat(cursor, chat_id)
                cursor.execute(
                    """
                    SELECT fact_key, fact_value, confidence
                    FROM telegram_chat_facts
                    WHERE chat_id = %s
                    ORDER BY confidence DESC, updated_at DESC
                    LIMIT %s
                    """,
                    (chat_id, max(1, limit)),
                )
                rows = cursor.fetchall()
            connection.commit()
        facts = [MemoryFact(key=row[0], value=row[1], confidence=float(row[2])) for row in rows]
        return InMemoryTelegramMemory._trim_facts(facts, max_chars=max_chars)

    def upsert_user_facts(self, chat_id: int, facts: list[MemoryFact]) -> None:
        if not facts:
            return
        with postgres_connection() as connection:
            with connection.cursor() as cursor:
                self._ensure_chat(cursor, chat_id)
                for fact in facts:
                    cursor.execute(
                        """
                        INSERT INTO telegram_chat_facts (chat_id, fact_key, fact_value, confidence)
                        VALUES (%s, %s, %s, %s)
                        ON CONFLICT (chat_id, fact_key) DO UPDATE
                        SET fact_value = EXCLUDED.fact_value,
                            confidence = EXCLUDED.confidence,
                            updated_at = NOW()
                        """,
                        (chat_id, fact.key, fact.value, fact.confidence),
                    )
            connection.commit()

    def delete_user_facts(self, chat_id: int, keys: list[str] | None = None) -> int:
        with postgres_connection() as connection:
            with connection.cursor() as cursor:
                self._ensure_chat(cursor, chat_id)
                if keys is None:
                    cursor.execute("DELETE FROM telegram_chat_facts WHERE chat_id = %s", (chat_id,))
                else:
                    cursor.execute(
                        """
                        DELETE FROM telegram_chat_facts
                        WHERE chat_id = %s AND fact_key = ANY(%s)
                        """,
                        (chat_id, keys),
                    )
                deleted = cursor.rowcount or 0
            connection.commit()
        return deleted

    def build_context_bundle(
        self,
        chat_id: int,
        history_limit: int = 6,
        history_chars: int = 1200,
        facts_limit: int = 8,
        facts_chars: int = 700,
    ) -> MemoryBundle:
        return MemoryBundle(
            recent_messages=self.get_recent_history(chat_id, limit=history_limit, max_chars=history_chars),
            facts=self.get_user_facts(chat_id, limit=facts_limit, max_chars=facts_chars),
        )

    def reset_session(self, chat_id: int) -> ChatSession:
        with postgres_connection() as connection:
            with connection.cursor() as cursor:
                self._ensure_chat(cursor, chat_id)
                cursor.execute(
                    """
                    UPDATE telegram_chats
                    SET current_mode = 'standard', updated_at = NOW()
                    WHERE chat_id = %s
                    """,
                    (chat_id,),
                )
                cursor.execute(
                    """
                    UPDATE telegram_chat_state
                    SET last_question = '',
                        last_answer_text = '',
                        last_sources_json = '[]'::jsonb,
                        context_summary = '',
                        updated_at = NOW()
                    WHERE chat_id = %s
                    """,
                    (chat_id,),
                )
                cursor.execute("DELETE FROM telegram_messages WHERE chat_id = %s", (chat_id,))
            connection.commit()
        return self.get_session(chat_id)


def build_memory_store() -> InMemoryTelegramMemory | PostgresTelegramMemory:
    history_limit_raw = get_optional_env("TELEGRAM_HISTORY_LIMIT", "100")
    try:
        history_limit = int(history_limit_raw)
    except ValueError:
        logger.warning(
            "Invalid TELEGRAM_HISTORY_LIMIT=%r, falling back to 100",
            history_limit_raw,
        )
        history_limit = 100

    if not has_database_config():
        logger.warning("Telegram memory backend: in-memory (Postgres env not configured)")
        return InMemoryTelegramMemory(history_limit=history_limit)

    logger.info("Telegram memory backend: postgres")
    return PostgresTelegramMemory(history_limit=history_limit)
