
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Dict, Iterator, List, Optional, Sequence

from config import GEMINI_API_KEY, GEMINI_MODEL


_ACTIVE_MEDIA: ContextVar[tuple] = ContextVar("active_gemini_media", default=())


class AIService:
    """Единый Google Gemini-сервис для всех AI-агентов."""

    def __init__(self, api_key: Optional[str] = None, model: Optional[str] = None):
        self.api_key = api_key or GEMINI_API_KEY
        self.model = model or GEMINI_MODEL
        self.client = None

        if self.api_key:
            try:
                from google import genai

                self.client = genai.Client(
                    api_key=self.api_key,
                    http_options={"timeout": 30000},
                )
            except ImportError as exc:
                raise RuntimeError(
                    "Пакет google-genai не установлен."
                ) from exc
            except Exception as exc:
                raise RuntimeError(
                    "Не удалось инициализировать Gemini-клиент."
                ) from exc

    @contextmanager
    def with_media(
        self,
        media_parts: Sequence[Dict[str, object]],
    ) -> Iterator[None]:
        normalized = []
        total_size = 0
        for item in media_parts:
            data = item.get("data")
            mime_type = item.get("mime_type")
            if not isinstance(data, bytes) or not isinstance(mime_type, str):
                raise ValueError("Invalid multimodal attachment.")
            if not (
                mime_type == "application/pdf"
                or mime_type.startswith("image/")
                or mime_type.startswith("audio/")
            ):
                raise ValueError("Unsupported multimodal attachment type.")
            total_size += len(data)
            if total_size > 20 * 1024 * 1024:
                raise ValueError("Multimodal attachments exceed the request limit.")
            normalized.append({
                "data": data,
                "mime_type": mime_type,
                "label": str(item.get("label") or "attached file")[:180],
            })

        token = _ACTIVE_MEDIA.set(tuple(normalized))
        try:
            yield
        finally:
            _ACTIVE_MEDIA.reset(token)

    def generate_text(self, prompt: str, system_instruction: Optional[str] = None) -> str:
        if not self.api_key:
            raise RuntimeError("GEMINI_API_KEY не найден в переменных окружения.")

        if self.client is None:
            raise RuntimeError("Gemini-клиент не инициализирован.")

        try:
            media_parts = _ACTIVE_MEDIA.get()
            contents = prompt
            if media_parts:
                from google.genai import types

                contents = []
                for item in media_parts:
                    contents.append(
                        f"Прикреплённый файл: {item['label']}"
                    )
                    contents.append(
                        types.Part.from_bytes(
                            data=item["data"],
                            mime_type=item["mime_type"],
                        )
                    )
                contents.append(prompt)
            config = (
                {"system_instruction": system_instruction}
                if system_instruction
                else None
            )
            candidate_models = [self.model]
            if self.model != "gemini-flash-latest":
                candidate_models.append("gemini-flash-latest")
            if "gemini-3.5-flash-lite" not in candidate_models:
                candidate_models.append("gemini-3.5-flash-lite")

            last_exception = None
            for candidate_model in candidate_models:
                try:
                    response = self.client.models.generate_content(
                        model=candidate_model,
                        contents=contents,
                        config=config,
                    )
                    content = getattr(response, "text", None)
                    if not content:
                        raise RuntimeError("Gemini вернул пустой ответ.")
                    return content
                except Exception as exc:
                    last_exception = exc
                    code = getattr(exc, "code", None)
                    status = getattr(exc, "status", None)
                    normalized_code = code or status
                    if (
                        normalized_code != 404
                        and "404" not in str(exc)
                        and "NOT_FOUND" not in str(exc).upper()
                        and normalized_code not in (500, 502, 503, 504)
                        and "504" not in str(exc)
                        and "DEADLINE_EXCEEDED" not in str(exc).upper()
                    ):
                        raise

            if last_exception is not None:
                raise last_exception
            raise RuntimeError("Gemini не удалось найти доступную модель.")
        except Exception as exc:
            code = getattr(exc, "code", None)
            status = getattr(exc, "status", None)
            normalized_code = code or status

            if (
                normalized_code == 429
                or "429" in str(exc)
                or "RESOURCE_EXHAUSTED" in str(exc).upper()
            ):
                raise RuntimeError(
                    "Превышен лимит Gemini API или квота. Повторите позже."
                ) from exc
            if (
                normalized_code == 404
                or "404" in str(exc)
                or "NOT_FOUND" in str(exc).upper()
            ):
                raise RuntimeError(
                    "Модель Gemini недоступна. Проверьте GEMINI_MODEL."
                ) from exc
            if normalized_code in (401, 403) or "401" in str(exc) or "403" in str(exc):
                raise RuntimeError(
                    "Gemini отклонил ключ доступа или права API."
                ) from exc
            if normalized_code == 400 or "400" in str(exc):
                raise RuntimeError(
                    "Gemini отклонил некорректный запрос."
                ) from exc
            if normalized_code in (500, 502, 503, 504):
                raise RuntimeError(
                    "Gemini временно недоступен. Повторите позже."
                ) from exc

            raise RuntimeError(
                "Ошибка Gemini API."
            ) from exc
