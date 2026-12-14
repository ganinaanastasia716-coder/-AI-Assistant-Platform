import os
import uuid
import logging

from pathlib import Path
from elevenlabs.client import ElevenLabs


logger = logging.getLogger(__name__)


class VoiceService:

    def __init__(self):
        self.language = "ru"
        self.api_key = os.getenv("ELEVENLABS_API_KEY")
        self.voice_id = os.getenv(
            "ELEVENLABS_VOICE_ID",
            "YgmmbkawNYQtcjvCe8OM"
        )

        self.client = (
            ElevenLabs(api_key=self.api_key)
            if self.api_key else None
        )

        self.output_dir = Path("static/audio")
        self.output_dir.mkdir(parents=True, exist_ok=True)

    def speech_to_text(self, audio_file):

        if not self.client:
            return {
                "status": "error",
                "message": "ELEVENLABS_API_KEY не найден"
            }

        if not audio_file or not Path(audio_file).exists():
            return {
                "status": "error",
                "message": "Аудиофайл не найден"
            }

        try:
            with open(audio_file, "rb") as audio:
                result = self.client.speech_to_text.convert(
                    file=audio,
                    model_id="scribe_v2",
                    language_code="rus"
                )

            return {
                "status": "success",
                "text": result.text,
                "language": "ru"
            }

        except Exception as e:
            logger.exception("Speech-to-Text error")

            return {
                "status": "error",
                "message": str(e)
            }

    def text_to_speech(self, text):

        if not self.client:
            return {
                "status": "error",
                "message": "ELEVENLABS_API_KEY не найден"
            }

        if not isinstance(text, str) or not text.strip():
            return {
                "status": "error",
                "message": "Текст для озвучивания пуст"
            }

        try:
            audio = self.client.text_to_speech.convert(
                text=text,
                voice_id=self.voice_id,
                model_id="eleven_multilingual_v2",
                output_format="mp3_44100_128"
            )

            filename = f"{uuid.uuid4().hex}.mp3"
            output_file = self.output_dir / filename

            with open(output_file, "wb") as f:
                for chunk in audio:
                    f.write(chunk)

            return {
                "status": "success",
                "text": text,
                "audio_url": f"/static/audio/{filename}",
                "message": "Голос успешно создан"
            }

        except Exception as e:
            logger.exception("Text-to-Speech error")

            return {
                "status": "error",
                "message": str(e)
            }

    def process_voice(self, audio_file):

        result = self.speech_to_text(audio_file)

        if result.get("status") != "success":
            return result

        return {
            "status": "success",
            "input": result["text"],
            "waiting_for_ai": True
        }