from __future__ import annotations

import argparse
import html
import logging
import re
import tempfile
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.constants import ChatAction, ParseMode
from telegram.ext import (
    Application,
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters,
)

from src.advisor_core import HormoziAdvisor, MODE_CONFIG, SourceRef
from src.settings import get_optional_env, get_required_env
from src.telegram_audio import (
    MAX_TRANSCRIPTION_BYTES,
    AudioTranscriptionError,
    TelegramAudioTranscriber,
)
from src.telegram_facts import FACT_LABELS, extract_memory_facts, normalize_fact_key
from src.telegram_memory import ChatSession, MemoryBundle, build_memory_store


logger = logging.getLogger(__name__)
TELEGRAM_TEXT_LIMIT = 3900
MODE_CALLBACK_PREFIX = "mode:"
MODE_LABELS = {
    "quick": "Быстрый",
    "standard": "Стандартный",
    "deep": "Глубокий",
}
GREETING_PATTERNS = (
    "привет",
    "здравствуй",
    "здравствуйте",
    "добрый день",
    "добрый вечер",
    "hi",
    "hello",
    "hey",
    "yo",
)
CAPABILITY_PATTERNS = (
    "что ты умеешь",
    "чем ты можешь помочь",
    "кто ты",
    "what can you do",
    "how can you help",
)
BUSINESS_HINTS = (
    "как",
    "почему",
    "стоит ли",
    "как мне",
    "выруч",
    "продаж",
    "маркет",
    "лид",
    "прибыл",
    "цена",
    "оффер",
    "клиент",
    "рост",
    "воронк",
    "конверс",
    "реклама",
    "бизнес",
    "денежн",
    "кэшфло",
    "how",
    "why",
    "should i",
    "business",
    "offer",
    "sales",
    "marketing",
    "funnel",
    "lead",
    "cash flow",
    "pricing",
    "price",
    "retention",
    "profit",
    "revenue",
    "acquisition",
    "traffic",
    "conversion",
    "closing",
    "service business",
    "agency",
    "customer",
    "growth",
)
DEFAULT_MEMORY_HISTORY_LIMIT = 6
DEFAULT_MEMORY_HISTORY_CHARS = 1200
DEFAULT_MEMORY_FACT_LIMIT = 8
DEFAULT_MEMORY_FACT_CHARS = 700


@dataclass(frozen=True)
class AudioPayload:
    file_id: str
    file_size: int
    suffix: str
    label: str


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Запуск Telegram-бота Hormozi Advisor.")
    parser.add_argument("--collection", default="hormozi", help="Имя коллекции Chroma.")
    parser.add_argument("--persist-dir", default=".chroma", help="Каталог хранения Chroma.")
    parser.add_argument("--poll-interval", type=float, default=1.0, help="Интервал long polling в секундах.")
    return parser.parse_args()


@lru_cache(maxsize=4)
def get_advisor(collection: str, persist_dir: str) -> HormoziAdvisor:
    return HormoziAdvisor(collection_name=collection, persist_dir=persist_dir)


@lru_cache(maxsize=1)
def get_audio_transcriber() -> TelegramAudioTranscriber:
    return TelegramAudioTranscriber()


def get_session(chat_id: int) -> ChatSession:
    return build_cached_memory_store().get_session(chat_id)


def escape(text: str) -> str:
    return html.escape(text, quote=False)


def render_mode(mode: str) -> str:
    return MODE_LABELS.get(mode, mode)


def get_env_int(name: str, default: int, minimum: int, maximum: int) -> int:
    raw_value = get_optional_env(name, str(default))
    try:
        parsed = int(raw_value)
    except ValueError:
        logger.warning("Invalid %s=%r, falling back to %s", name, raw_value, default)
        return default
    return max(minimum, min(maximum, parsed))


def build_memory_bundle(chat_id: int) -> MemoryBundle:
    return build_cached_memory_store().build_context_bundle(
        chat_id=chat_id,
        history_limit=get_env_int("TELEGRAM_MEMORY_HISTORY_LIMIT", DEFAULT_MEMORY_HISTORY_LIMIT, 0, 20),
        history_chars=get_env_int("TELEGRAM_MEMORY_HISTORY_CHARS", DEFAULT_MEMORY_HISTORY_CHARS, 0, 4000),
        facts_limit=get_env_int("TELEGRAM_MEMORY_FACT_LIMIT", DEFAULT_MEMORY_FACT_LIMIT, 0, 20),
        facts_chars=get_env_int("TELEGRAM_MEMORY_FACT_CHARS", DEFAULT_MEMORY_FACT_CHARS, 0, 3000),
    )


def render_memory_summary(bundle: MemoryBundle) -> str:
    facts_text = bundle.render_facts(FACT_LABELS)
    if not facts_text:
        facts_text = "Пока нет сохраненных фактов."

    history_count = len(bundle.recent_messages)
    return (
        "<b>Что я помню о тебе в этом чате</b>\n\n"
        f"{facts_text}\n\n"
        f"Краткосрочный контекст: <b>{history_count}</b> последних сообщений используется автоматически.\n"
        "Чтобы очистить профиль, отправь <code>/forget</code>.\n"
        "Чтобы удалить только один факт, отправь, например, <code>/forget goal</code> или <code>/forget цель</code>."
    )


def render_forget_usage() -> str:
    available = ", ".join(sorted(FACT_LABELS))
    return (
        "Использование:\n"
        "<code>/forget</code> - очистить весь профиль\n"
        "<code>/forget goal</code> - удалить один факт\n\n"
        f"Доступные ключи: <code>{escape(available)}</code>"
    )


def build_mode_keyboard(current_mode: str) -> InlineKeyboardMarkup:
    row = []
    for mode in MODE_CONFIG:
        label = render_mode(mode)
        if mode == current_mode:
            label = f"• {label}"
        row.append(InlineKeyboardButton(label, callback_data=f"{MODE_CALLBACK_PREFIX}{mode}"))
    return InlineKeyboardMarkup([row])


def render_sources_html(sources: list[SourceRef]) -> str:
    if not sources:
        return "Пока нет сохраненных источников. Сначала задай вопрос."
    return "\n".join(
        f"{source.index}. <a href=\"{escape(source.url)}\">{escape(source.title)} @ {escape(source.timestamp)}</a>"
        for source in sources
    )


def render_help() -> str:
    mode_list = ", ".join(f"{render_mode(mode)} ({mode})" for mode in MODE_CONFIG)
    return (
        "Hormozi Advisor\n\n"
        "Команды:\n"
        "/start - приветствие и быстрый старт\n"
        "/help - список команд\n"
        "/mode - показать текущий режим и кнопки выбора\n"
        "/mode <quick|standard|deep> - переключить режим текстом\n"
        "/ask <вопрос> - задать вопрос явно\n"
        "/sources - показать источники из последнего ответа\n"
        "/memory - показать, какие факты о пользователе сохранены\n"
        "/forget - очистить сохраненный профиль\n"
        "/forget <key> - удалить один факт из профиля\n"
        "/reset - сбросить текущую сессию, не удаляя профиль\n\n"
        f"Режим по умолчанию: {render_mode('standard')} (standard)\n"
        f"Доступные режимы: {mode_list}\n\n"
        "Основной ответ строится по транскриптам и цитируется таймкодами. "
        "Если для пользы нужен общий рыночный контекст, я добавляю его отдельно и явно помечаю как общие знания модели.\n"
        "Я храню только компактную память по этому чату: последние сообщения и основные факты о бизнесе.\n"
        "Можно отправлять обычный текст, голосовые сообщения и аудиофайлы. "
        "Я расшифрую аудио и отвечу текстом."
    )


def normalize_text(text: str) -> str:
    return re.sub(r"\s+", " ", text.strip().lower())


def classify_text(text: str) -> str:
    normalized = normalize_text(text)
    if not normalized:
        return "empty"

    if len(normalized.split()) <= 3 and any(pattern in normalized for pattern in GREETING_PATTERNS):
        return "greeting"

    if any(pattern in normalized for pattern in CAPABILITY_PATTERNS):
        return "capabilities"

    if any(pattern in normalized for pattern in GREETING_PATTERNS):
        return "greeting"

    if "?" in text or any(pattern in normalized for pattern in BUSINESS_HINTS):
        return "business"

    if len(normalized.split()) >= 6:
        return "business"

    return "casual"


def render_intro(session: ChatSession) -> str:
    return (
        "Hormozi Advisor готов.\n\n"
        f"Текущий режим: <b>{escape(render_mode(session.mode))}</b>\n"
        "Я отвечаю на бизнес-вопросы по транскриптам видео Alex Hormozi и прикладываю источники с таймкодами.\n"
        "Если нужно, могу добавить короткое практическое дополнение на основе общих знаний модели, но отдельно от source-grounded части.\n\n"
        "Я также запоминаю основные факты о твоем бизнесе в рамках этого чата, чтобы не приходилось повторять контекст каждый раз.\n\n"
        "Можно писать текстом, отправлять голосовые сообщения и обычные аудиофайлы.\n\n"
        "Примеры вопросов:\n"
        "- Как увеличить cash flow в сервисном бизнесе?\n"
        "- Как лучше упаковать и оценить оффер?\n"
        "- Почему у меня проседает воронка привлечения?\n\n"
        "Нажми /mode, чтобы выбрать режим кнопкой, /memory, чтобы посмотреть сохраненный профиль, или /help, чтобы увидеть все команды."
    )


def render_capabilities(session: ChatSession) -> str:
    return (
        "Я помогаю с бизнес-вопросами на основе материалов Hormozi.\n\n"
        "Основу ответа даю по цитируемым фрагментам. При необходимости могу отдельно добавить практический слой из общих знаний модели.\n\n"
        "Лучше всего подхожу для тем:\n"
        "- офферы и ценообразование\n"
        "- лидогенерация и продажи\n"
        "- удержание и монетизация\n"
        "- рост сервисного бизнеса\n"
        "- поиск узких мест в привлечении и исполнении\n\n"
        f"Текущий режим: <b>{escape(render_mode(session.mode))}</b>\n"
        "Можно задавать вопросы текстом, голосом или аудиофайлом. Я отвечу текстом с источниками и таймкодами."
    )


def render_casual_reply(session: ChatSession) -> str:
    return (
        "Отправь конкретный бизнес-вопрос, и я отвечу по базе знаний Hormozi.\n\n"
        f"Текущий режим: <b>{escape(render_mode(session.mode))}</b>\n"
        "Можно написать текстом или отправить голосовое.\n"
        "Пример: <i>Как увеличить cash flow в сервисном бизнесе?</i>"
    )


def render_mode_picker(session: ChatSession) -> str:
    return (
        f"Текущий режим: <b>{escape(render_mode(session.mode))}</b>\n\n"
        "Выбери режим кнопкой ниже или отправь одну из команд:\n"
        "<code>/mode quick</code>\n"
        "<code>/mode standard</code>\n"
        "<code>/mode deep</code>"
    )


def render_audio_too_large(payload: AudioPayload) -> str:
    current_mb = payload.file_size / (1024 * 1024)
    limit_mb = MAX_TRANSCRIPTION_BYTES / (1024 * 1024)
    return (
        f"{payload.label.capitalize()} слишком большое для распознавания.\n\n"
        f"Текущий размер: <b>{current_mb:.1f} MB</b>\n"
        f"Лимит: <b>{limit_mb:.0f} MB</b>\n\n"
        "Отправь более короткое аудио или задай вопрос текстом."
    )


async def reply_html(
    update: Update,
    text: str,
    reply_markup: InlineKeyboardMarkup | None = None,
) -> None:
    if update.effective_message is None:
        return
    chunks = split_text(text, TELEGRAM_TEXT_LIMIT)
    for index, chunk in enumerate(chunks):
        await update.effective_message.reply_text(
            chunk,
            parse_mode=ParseMode.HTML,
            disable_web_page_preview=True,
            reply_markup=reply_markup if index == 0 else None,
        )


async def edit_message_html(
    update: Update,
    text: str,
    reply_markup: InlineKeyboardMarkup | None = None,
) -> None:
    query = update.callback_query
    if query is None or query.message is None:
        return
    await query.edit_message_text(
        text,
        parse_mode=ParseMode.HTML,
        disable_web_page_preview=True,
        reply_markup=reply_markup,
    )


def split_text(text: str, limit: int) -> list[str]:
    if len(text) <= limit:
        return [text]

    chunks: list[str] = []
    remaining = text
    while len(remaining) > limit:
        split_at = remaining.rfind("\n", 0, limit)
        if split_at <= 0:
            split_at = limit
        chunks.append(remaining[:split_at].strip())
        remaining = remaining[split_at:].strip()
    if remaining:
        chunks.append(remaining)
    return chunks


def extract_audio_payload(update: Update) -> AudioPayload | None:
    message = update.effective_message
    if message is None:
        return None

    if message.voice is not None:
        return AudioPayload(
            file_id=message.voice.file_id,
            file_size=message.voice.file_size or 0,
            suffix=".ogg",
            label="голосовое сообщение",
        )

    if message.audio is not None:
        suffix = Path(message.audio.file_name or "").suffix.lower()
        if not suffix:
            suffix = ".mp3"
        return AudioPayload(
            file_id=message.audio.file_id,
            file_size=message.audio.file_size or 0,
            suffix=suffix,
            label="аудиофайл",
        )

    return None


async def start_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    chat_id = update.effective_chat.id if update.effective_chat else 0
    remember_chat(update)
    session = get_session(chat_id)
    await reply_html(update, render_intro(session), reply_markup=build_mode_keyboard(session.mode))


async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await reply_html(update, f"<pre>{escape(render_help())}</pre>")


async def mode_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    chat_id = update.effective_chat.id if update.effective_chat else 0
    remember_chat(update)
    session = get_session(chat_id)

    if not context.args:
        await reply_html(update, render_mode_picker(session), reply_markup=build_mode_keyboard(session.mode))
        return

    requested_mode = context.args[0].strip().lower()
    if requested_mode not in MODE_CONFIG:
        await reply_html(
            update,
            "Неизвестный режим. Используй <code>quick</code>, <code>standard</code> или <code>deep</code>.",
            reply_markup=build_mode_keyboard(session.mode),
        )
        return

    build_cached_memory_store().set_mode(chat_id, requested_mode)
    session = get_session(chat_id)
    await reply_html(
        update,
        f"Режим переключен на <b>{escape(render_mode(session.mode))}</b>.",
        reply_markup=build_mode_keyboard(session.mode),
    )


async def mode_button_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    if query is None or update.effective_chat is None:
        return

    await query.answer()
    callback_data = query.data or ""
    if not callback_data.startswith(MODE_CALLBACK_PREFIX):
        return

    requested_mode = callback_data.removeprefix(MODE_CALLBACK_PREFIX)
    session = remember_chat(update) or get_session(update.effective_chat.id)
    if requested_mode not in MODE_CONFIG:
        await edit_message_html(
            update,
            "Не удалось распознать режим. Попробуй снова.",
            reply_markup=build_mode_keyboard(session.mode),
        )
        return

    build_cached_memory_store().set_mode(update.effective_chat.id, requested_mode)
    session = get_session(update.effective_chat.id)
    await edit_message_html(
        update,
        f"Режим переключен на <b>{escape(render_mode(session.mode))}</b>.\n\n"
        "Следующее сообщение я обработаю уже в этом режиме.",
        reply_markup=build_mode_keyboard(session.mode),
    )


async def reset_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    chat_id = update.effective_chat.id if update.effective_chat else 0
    build_cached_memory_store().reset_session(chat_id)
    await reply_html(
        update,
        "Сессия сброшена. Режим снова <b>Стандартный</b>.\n"
        "Сохраненные факты о профиле не удалены. Для этого используй <code>/forget</code>.",
    )


async def memory_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    chat_id = update.effective_chat.id if update.effective_chat else 0
    remember_chat(update)
    bundle = build_memory_bundle(chat_id)
    await reply_html(update, render_memory_summary(bundle))


async def forget_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    chat_id = update.effective_chat.id if update.effective_chat else 0
    remember_chat(update)
    store = build_cached_memory_store()

    if not context.args:
        deleted = store.delete_user_facts(chat_id)
        if deleted == 0:
            await reply_html(update, "Сохраненных фактов пока нет.")
            return
        await reply_html(update, "Профиль очищен. Краткосрочная история текущей сессии при этом не тронута.")
        return

    normalized_keys: list[str] = []
    invalid_keys: list[str] = []
    for raw_key in context.args:
        normalized = normalize_fact_key(raw_key)
        if normalized is None:
            invalid_keys.append(raw_key)
            continue
        if normalized not in normalized_keys:
            normalized_keys.append(normalized)

    if not normalized_keys:
        invalid_text = ", ".join(escape(value) for value in invalid_keys)
        await reply_html(update, f"Не удалось распознать ключи: <code>{invalid_text}</code>\n\n{render_forget_usage()}")
        return

    deleted = store.delete_user_facts(chat_id, normalized_keys)
    if deleted == 0:
        await reply_html(update, f"Подходящие факты не найдены.\n\n{render_forget_usage()}")
        return

    deleted_labels = ", ".join(FACT_LABELS.get(key, key) for key in normalized_keys)
    await reply_html(update, f"Удалены факты: <b>{escape(deleted_labels)}</b>.")


async def sources_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    chat_id = update.effective_chat.id if update.effective_chat else 0
    remember_chat(update)
    session = get_session(chat_id)
    await reply_html(update, render_sources_html(session.last_sources))


@lru_cache(maxsize=1)
def build_cached_memory_store():
    return build_memory_store()


def remember_chat(update: Update) -> ChatSession | None:
    if update.effective_chat is None:
        return None
    user = update.effective_user
    return build_cached_memory_store().touch_chat(
        chat_id=update.effective_chat.id,
        user_id=user.id if user else None,
        username=user.username if user else None,
        first_name=user.first_name if user else None,
        last_name=user.last_name if user else None,
    )


async def answer_question(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
    question: str,
    recognized_question: str | None = None,
) -> None:
    if update.effective_message is None or update.effective_chat is None:
        return

    question = question.strip()
    if not question:
        await reply_html(update, "Отправь непустой вопрос.")
        return

    session = remember_chat(update) or get_session(update.effective_chat.id)
    store = build_cached_memory_store()
    memory_bundle = build_memory_bundle(update.effective_chat.id)
    advisor = get_advisor(
        str(context.bot_data["collection"]),
        str(context.bot_data["persist_dir"]),
    )

    await context.bot.send_chat_action(chat_id=update.effective_chat.id, action=ChatAction.TYPING)

    try:
        result = advisor.ask(
            question=question,
            mode_name=session.mode,
            conversation_history=memory_bundle.render_history(),
            user_profile=memory_bundle.render_facts(FACT_LABELS),
        )
    except Exception as exc:
        logger.exception("Advisor ask failed")
        await reply_html(update, f"Не удалось обработать запрос: <code>{escape(str(exc))}</code>")
        return

    store.save_exchange(
        chat_id=update.effective_chat.id,
        question=question,
        answer_text=result.answer,
        sources=result.sources,
    )
    extracted_facts = extract_memory_facts(question)
    if extracted_facts:
        store.upsert_user_facts(update.effective_chat.id, extracted_facts)

    parts: list[str] = []
    if recognized_question is not None:
        parts.append(f"<b>Распознанный вопрос</b>\n{escape(recognized_question)}")

    if result.needs_clarification:
        parts.append(
            f"{escape(result.answer)}\n\n"
            f"Режим: <b>{escape(render_mode(result.mode))}</b>\n"
            "Сначала дай одно уточнение, и я соберу источники по существу."
        )
    else:
        parts.append(
            f"{escape(result.answer)}\n\n"
            f"Режим: <b>{escape(render_mode(result.mode))}</b>\n"
            f"Низкая уверенность: <b>{'да' if result.low_confidence else 'нет'}</b>\n\n"
            f"<b>Источники</b>\n{render_sources_html(result.sources)}"
        )
    await reply_html(update, "\n\n".join(parts))


async def ask_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await answer_question(update, context, " ".join(context.args))


async def audio_message(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if update.effective_message is None or update.effective_chat is None:
        return

    payload = extract_audio_payload(update)
    if payload is None:
        await reply_html(update, "Не удалось определить аудио. Попробуй отправить его еще раз.")
        return

    if payload.file_size > MAX_TRANSCRIPTION_BYTES:
        await reply_html(update, render_audio_too_large(payload))
        return

    await context.bot.send_chat_action(chat_id=update.effective_chat.id, action=ChatAction.TYPING)

    try:
        telegram_file = await context.bot.get_file(payload.file_id)
        with tempfile.TemporaryDirectory(prefix="hormozi-telegram-audio-") as temp_dir:
            input_path = Path(temp_dir) / f"input{payload.suffix}"
            await telegram_file.download_to_drive(custom_path=str(input_path))
            transcript = get_audio_transcriber().transcribe(input_path)
    except AudioTranscriptionError as exc:
        await reply_html(update, f"Не удалось распознать аудио: <code>{escape(str(exc))}</code>")
        return
    except Exception as exc:
        logger.exception("Audio transcription failed")
        await reply_html(update, f"Ошибка при обработке аудио: <code>{escape(str(exc))}</code>")
        return

    await answer_question(update, context, transcript, recognized_question=transcript)


async def text_message(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    message_text = update.effective_message.text if update.effective_message else ""
    if update.effective_chat is None:
        return

    session = remember_chat(update) or get_session(update.effective_chat.id)
    message_kind = classify_text(message_text)

    if message_kind == "empty":
        await reply_html(update, "Отправь непустое сообщение.")
        return
    if message_kind == "greeting":
        await reply_html(update, render_intro(session), reply_markup=build_mode_keyboard(session.mode))
        return
    if message_kind == "capabilities":
        await reply_html(update, render_capabilities(session))
        return
    if message_kind == "casual":
        await reply_html(update, render_casual_reply(session))
        return

    await answer_question(update, context, message_text)


def build_application(collection: str, persist_dir: str) -> Application:
    token = get_required_env("TELEGRAM_BOT_TOKEN")
    application = (
        Application.builder()
        .token(token)
        .connect_timeout(20.0)
        .read_timeout(30.0)
        .write_timeout(30.0)
        .pool_timeout(30.0)
        .get_updates_connect_timeout(20.0)
        .get_updates_read_timeout(30.0)
        .get_updates_write_timeout(30.0)
        .get_updates_pool_timeout(30.0)
        .build()
    )
    application.bot_data["collection"] = collection
    application.bot_data["persist_dir"] = persist_dir

    application.add_handler(CommandHandler("start", start_command))
    application.add_handler(CommandHandler("help", help_command))
    application.add_handler(CommandHandler("mode", mode_command))
    application.add_handler(CommandHandler("memory", memory_command))
    application.add_handler(CommandHandler("forget", forget_command))
    application.add_handler(CommandHandler("reset", reset_command))
    application.add_handler(CommandHandler("sources", sources_command))
    application.add_handler(CommandHandler("ask", ask_command))
    application.add_handler(CallbackQueryHandler(mode_button_callback, pattern=f"^{MODE_CALLBACK_PREFIX}"))
    application.add_handler(MessageHandler(filters.VOICE | filters.AUDIO, audio_message))
    application.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, text_message))

    return application


def main() -> None:
    logging.basicConfig(
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        level=logging.INFO,
    )
    args = parse_args()
    application = build_application(collection=args.collection, persist_dir=args.persist_dir)
    application.run_polling(
        poll_interval=args.poll_interval,
        timeout=20,
        bootstrap_retries=3,
        allowed_updates=Update.ALL_TYPES,
    )


if __name__ == "__main__":
    main()
