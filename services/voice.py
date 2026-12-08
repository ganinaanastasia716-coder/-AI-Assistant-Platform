
class VoiceService:

    def __init__(self):
        self.language = "ru-RU"

    def speech_to_text(self, audio_file):
        """
        Преобразование аудио в текст.
        """
        return {
            "status": "not_connected",
            "audio_file": audio_file,
            "message": "Speech-to-Text API ещё не подключён"
        }

    def text_to_speech(self, text):
        """
        Преобразование текста в голос.
        """
        return {
            "status": "not_connected",
            "text": text,
            "language": self.language,
            "message": "Text-to-Speech API ещё не подключён"
        }

    def process_voice(self, audio_file):
        """
        Обработка голосового сообщения.
        """
        result = self.speech_to_text(audio_file)

        return {
            "input": result,
            "status": "waiting_for_ai"
        }
