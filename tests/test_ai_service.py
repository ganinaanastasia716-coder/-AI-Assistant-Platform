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


if __name__ == "__main__":
    unittest.main()
