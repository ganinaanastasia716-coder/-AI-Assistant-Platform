import unittest

from services.ai import AIService


class GeminiError(Exception):
    code = 429


class FakeGeminiResponse:
    text = "Gemini mock response"


class FakeGeminiModels:
    def generate_content(self, model, contents, config=None):
        self.model = model
        self.contents = contents
        self.config = config
        return FakeGeminiResponse()


class FakeGeminiClient:
    def __init__(self):
        self.models = FakeGeminiModels()


class GeminiDeadlineError(Exception):
    code = 504
    status = "DEADLINE_EXCEEDED"


class DeadlineGeminiModels:
    def generate_content(self, model, contents, config=None):
        raise GeminiDeadlineError("deadline")


class DeadlineGeminiClient:
    def __init__(self):
        self.models = DeadlineGeminiModels()


class AIServiceTests(unittest.TestCase):
    def test_generate_text_keeps_existing_interface(self):
        service = AIService(api_key="test-key", model="test-model")
        service.client = FakeGeminiClient()

        result = service.generate_text(
            "Тестовый запрос",
            system_instruction="Отвечай кратко.",
        )

        self.assertEqual(result, "Gemini mock response")
        self.assertEqual(service.client.models.model, "test-model")
        self.assertEqual(
            service.client.models.contents,
            "Тестовый запрос",
        )
        self.assertEqual(
            service.client.models.config,
            {"system_instruction": "Отвечай кратко."},
        )

    def test_missing_api_key_error_has_safe_message(self):
        service = AIService(api_key="test-key", model="test-model")
        service.api_key = ""

        with self.assertRaisesRegex(RuntimeError, "GEMINI_API_KEY"):
            service.generate_text("Запрос")

    def test_deadline_error_has_safe_message(self):
        service = AIService(api_key="test-key", model="test-model")
        service.client = DeadlineGeminiClient()

        with self.assertRaisesRegex(RuntimeError, "временно недоступен"):
            service.generate_text("Запрос")

    def test_multimodal_context_is_applied_only_to_current_request(self):
        from google.genai import types

        service = AIService(api_key="test-key", model="test-model")
        service.client = FakeGeminiClient()
        media = [{
            "data": b"image-bytes",
            "mime_type": "image/png",
            "label": "scan.png",
        }]

        with service.with_media(media):
            self.assertEqual(service.generate_text("Опиши изображение."), "Gemini mock response")
            contents = service.client.models.contents
            self.assertEqual(contents[-1], "Опиши изображение.")
            image_part = contents[1]
            self.assertIsInstance(image_part, types.Part)
            self.assertEqual(image_part.inline_data.mime_type, "image/png")
            self.assertEqual(image_part.inline_data.data, b"image-bytes")

        service.generate_text("Обычный текст.")
        self.assertEqual(service.client.models.contents, "Обычный текст.")

    def test_multimodal_context_rejects_unsupported_media_type(self):
        service = AIService(api_key="test-key", model="test-model")
        with self.assertRaisesRegex(ValueError, "Unsupported multimodal"):
            with service.with_media([{
                "data": b"binary",
                "mime_type": "application/x-executable",
            }]):
                pass


if __name__ == "__main__":
    unittest.main()
