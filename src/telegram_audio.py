from __future__ import annotations

import shutil
import subprocess
import tempfile
from pathlib import Path

from openai import OpenAI

from src.settings import get_optional_env, get_required_env


MAX_TRANSCRIPTION_BYTES = 25 * 1024 * 1024
SUPPORTED_SUFFIXES = {".mp3", ".mp4", ".mpeg", ".mpga", ".m4a", ".wav", ".webm"}
CONVERTIBLE_SUFFIXES = {".ogg", ".oga", ".opus"}


class AudioTranscriptionError(RuntimeError):
    pass


class TelegramAudioTranscriber:
    def __init__(self) -> None:
        self.client = OpenAI(api_key=get_required_env("OPENAI_API_KEY"))
        self.model = get_optional_env("TELEGRAM_AUDIO_TRANSCRIPTION_MODEL", "gpt-4o-mini-transcribe")
        self.prompt = (
            "Это вопрос о бизнесе, продажах, маркетинге, офферах, ценообразовании, "
            "cash flow и росте бизнеса. Аккуратно распознавай английские бизнес-термины, "
            "имя Alex Hormozi и смешанную русско-английскую речь."
        )

    def transcribe(self, source_path: str | Path) -> str:
        source = Path(source_path)
        if not source.is_file():
            raise AudioTranscriptionError("Аудиофайл не найден.")

        with tempfile.TemporaryDirectory(prefix="hormozi-transcribe-") as temp_dir:
            prepared = self._prepare_audio(source, Path(temp_dir))
            if prepared.stat().st_size > MAX_TRANSCRIPTION_BYTES:
                raise AudioTranscriptionError("После подготовки аудио оказалось слишком большим для распознавания.")

            with prepared.open("rb") as audio_file:
                result = self.client.audio.transcriptions.create(
                    model=self.model,
                    file=audio_file,
                    response_format="text",
                    prompt=self.prompt,
                )

        if isinstance(result, str):
            transcript = result.strip()
        else:
            transcript = (getattr(result, "text", "") or str(result)).strip()

        if not transcript:
            raise AudioTranscriptionError("Не удалось получить текст из аудио.")
        return transcript

    def _prepare_audio(self, source: Path, temp_dir: Path) -> Path:
        suffix = source.suffix.lower()
        if suffix in SUPPORTED_SUFFIXES:
            prepared = temp_dir / f"audio{suffix}"
            shutil.copy2(source, prepared)
            return prepared

        if suffix in CONVERTIBLE_SUFFIXES:
            return self._convert_with_ffmpeg(source, temp_dir / "audio.mp3")

        raise AudioTranscriptionError(
            f"Неподдерживаемый формат аудио: {suffix or 'без расширения'}. "
            "Поддерживаются mp3, mp4, mpeg, mpga, m4a, wav, webm и Telegram voice."
        )

    def _convert_with_ffmpeg(self, source: Path, target: Path) -> Path:
        ffmpeg_path = shutil.which("ffmpeg")
        if ffmpeg_path is None:
            raise AudioTranscriptionError("На сервере не найден ffmpeg для обработки голосовых сообщений.")

        command = [
            ffmpeg_path,
            "-y",
            "-i",
            str(source),
            "-vn",
            "-ac",
            "1",
            "-ar",
            "16000",
            "-b:a",
            "64k",
            str(target),
        ]
        result = subprocess.run(command, capture_output=True, text=True)
        if result.returncode != 0 or not target.exists():
            raise AudioTranscriptionError("Не удалось подготовить голосовое сообщение к распознаванию.")
        return target
