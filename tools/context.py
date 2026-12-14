"""Кто сейчас делает запрос. Нужно, чтобы инструменты работали с данными нужного аккаунта."""
from contextvars import ContextVar

ACTIVE_USER: ContextVar[str] = ContextVar("active_user", default="")


def run_as_user(account_id: str, fn, *args, **kwargs):
    """Выполнить функцию от имени аккаунта (в том же потоке)."""
    token = ACTIVE_USER.set(account_id or "")
    try:
        return fn(*args, **kwargs)
    finally:
        ACTIVE_USER.reset(token)
