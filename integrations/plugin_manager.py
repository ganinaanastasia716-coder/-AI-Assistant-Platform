import hashlib
import hmac
import json
import logging
import os
import re
import secrets
import selectors
import sqlite3
import subprocess
import threading
import time
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional
from urllib.parse import parse_qsl, quote, urlencode, urlsplit, urlunsplit

import requests
from cryptography.fernet import Fernet, InvalidToken


logger = logging.getLogger(__name__)

AGENT_IDS = {
    "sales", "travel", "business", "job", "life", "logistics",
    "finance", "education", "health", "fitness_coach", "product_manager",
}
PLUGIN_ID_PATTERN = re.compile(r"^[a-z0-9][a-z0-9_-]{0,63}$")
SENSITIVE_KEY_PATTERN = re.compile(
    r"(api[_-]?key|access[_-]?token|refresh[_-]?token|authorization|"
    r"password|secret|credential)",
    re.IGNORECASE,
)
SENSITIVE_TEXT_PATTERN = re.compile(
    r"(?i)(api[_ -]?key|access[_ -]?token|refresh[_ -]?token|"
    r"authorization|password|client[_ -]?secret|bearer|token)\s*[:=]?\s*\S+"
)
ACTION_TOOL_PATTERN = re.compile(
    r"(book|booking|reserve|reservation|purchase|pay|payment|checkout|"
    r"order|submit|send|apply|delete|remove|cancel|create|update|write|"
    r"transfer|refund|charge|post|брони|заброн|резерв|плат|оплат|покуп|"
    r"заказ|отправ|заявк|удал|отмен|созда|измен|перевод|возврат|спис)",
    re.IGNORECASE,
)


class PluginError(RuntimeError):
    """A safe, user-facing plugin operation error."""


class ConfirmationRequired(PluginError):
    def __init__(self, tool: Dict[str, Any]):
        super().__init__("Для этого действия требуется подтверждение пользователя.")
        self.tool = tool


class MCPStdioClient:
    """Small synchronous MCP stdio client implementing the JSON-RPC lifecycle."""

    def __init__(
        self,
        command: str,
        args: List[str],
        env: Dict[str, str],
        timeout: float = 10.0,
    ):
        self.timeout = timeout
        self._counter = 0
        self._buffer = bytearray()
        self._lock = threading.Lock()
        try:
            self.process = subprocess.Popen(
                [command, *args],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                env=env,
                shell=False,
                bufsize=0,
            )
        except OSError as exc:
            raise PluginError(
                "Не удалось запустить MCP-сервер. Проверьте команду и права."
            ) from exc

        try:
            response = self._request(
                "initialize",
                {
                    "protocolVersion": "2025-06-18",
                    "capabilities": {},
                    "clientInfo": {"name": "agent-pulse", "version": "1.0.0"},
                },
            )
            if not isinstance(response, dict) or not response.get("protocolVersion"):
                raise PluginError("MCP-сервер вернул некорректный ответ инициализации.")
            self._notify("notifications/initialized")
        except Exception:
            self.close()
            raise

    def _ensure_running(self) -> None:
        if self.process.poll() is not None:
            raise PluginError(
                f"MCP-сервер завершился с кодом {self.process.returncode}."
            )
        if self.process.stdin is None or self.process.stdout is None:
            raise PluginError("Канал MCP-сервера недоступен.")

    def _send(self, message: Dict[str, Any]) -> None:
        self._ensure_running()
        encoded = json.dumps(message, ensure_ascii=False).encode("utf-8") + b"\n"
        try:
            self.process.stdin.write(encoded)
            self.process.stdin.flush()
        except (BrokenPipeError, OSError) as exc:
            raise PluginError("Соединение с MCP-сервером потеряно.") from exc

    def _read_message(self) -> Dict[str, Any]:
        self._ensure_running()
        stdout = self.process.stdout
        deadline = time.monotonic() + self.timeout
        while True:
            newline = self._buffer.find(b"\n")
            if newline >= 0:
                raw = bytes(self._buffer[:newline])
                del self._buffer[:newline + 1]
                try:
                    message = json.loads(raw.decode("utf-8"))
                except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                    raise PluginError("MCP-сервер прислал некорректный JSON-RPC.") from exc
                if not isinstance(message, dict):
                    raise PluginError("MCP-сервер прислал некорректное сообщение.")
                return message

            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise PluginError("Истекло время ожидания ответа MCP-сервера.")
            with selectors.DefaultSelector() as selector:
                selector.register(stdout.fileno(), selectors.EVENT_READ)
                if not selector.select(remaining):
                    raise PluginError("Истекло время ожидания ответа MCP-сервера.")
            try:
                chunk = os.read(stdout.fileno(), 4096)
            except OSError as exc:
                raise PluginError("Не удалось прочитать ответ MCP-сервера.") from exc
            if not chunk:
                raise PluginError("MCP-сервер закрыл соединение.")
            self._buffer.extend(chunk)

    def _request(self, method: str, params: Dict[str, Any]) -> Dict[str, Any]:
        with self._lock:
            self._counter += 1
            request_id = self._counter
            self._send({
                "jsonrpc": "2.0",
                "id": request_id,
                "method": method,
                "params": params,
            })
            while True:
                message = self._read_message()
                if message.get("id") != request_id:
                    continue
                if "error" in message:
                    raise PluginError(
                        f"MCP-сервер отклонил запрос {method}."
                    )
                result = message.get("result")
                if not isinstance(result, dict):
                    raise PluginError(f"MCP-сервер вернул пустой результат {method}.")
                return result

    def _notify(self, method: str) -> None:
        with self._lock:
            self._send({"jsonrpc": "2.0", "method": method})

    def list_tools(self) -> List[Dict[str, Any]]:
        result = self._request("tools/list", {})
        tools = result.get("tools", [])
        if not isinstance(tools, list):
            raise PluginError("MCP-сервер вернул некорректный список инструментов.")
        return [tool for tool in tools if isinstance(tool, dict)]

    def call_tool(self, name: str, arguments: Dict[str, Any]) -> Dict[str, Any]:
        return self._request(
            "tools/call",
            {"name": name, "arguments": arguments},
        )

    def close(self) -> None:
        process = getattr(self, "process", None)
        if process is None:
            return
        if process.poll() is None and process.stdin:
            try:
                process.stdin.close()
            except OSError:
                pass
        if process.poll() is None:
            try:
                process.wait(timeout=2)
            except subprocess.TimeoutExpired:
                process.terminate()
                try:
                    process.wait(timeout=2)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(timeout=2)
        if process.stdout:
            process.stdout.close()


class MCPHttpClient:
    """MCP Streamable HTTP client for remote servers using JSON or SSE replies."""

    def __init__(
        self,
        endpoint: str,
        headers: Dict[str, str],
        timeout: float = 15.0,
    ):
        self.endpoint = endpoint
        self.timeout = timeout
        self.session = requests.Session()
        self.headers = {
            "Accept": "application/json, text/event-stream",
            "Content-Type": "application/json",
            **headers,
        }
        self.session_id = None
        self.protocol_version = None
        self._counter = 0
        self._lock = threading.Lock()
        try:
            response = self._request(
                "initialize",
                {
                    "protocolVersion": "2025-06-18",
                    "capabilities": {},
                    "clientInfo": {"name": "agent-pulse", "version": "1.0.0"},
                },
            )
            self.protocol_version = response.get("protocolVersion")
            if not self.protocol_version:
                raise PluginError(
                    "MCP-сервер вернул некорректный ответ инициализации."
                )
            self._notify("notifications/initialized")
        except Exception:
            self.close()
            raise

    def _headers(self) -> Dict[str, str]:
        headers = dict(self.headers)
        if self.session_id:
            headers["MCP-Session-Id"] = self.session_id
        if self.protocol_version:
            headers["MCP-Protocol-Version"] = self.protocol_version
        return headers

    def _post(
        self,
        message: Dict[str, Any],
        expected_id: Optional[int],
    ) -> Optional[Dict[str, Any]]:
        try:
            response = self.session.post(
                self.endpoint,
                json=message,
                headers=self._headers(),
                timeout=self.timeout,
                stream=True,
            )
        except requests.RequestException as exc:
            raise PluginError("Не удалось связаться с MCP HTTP-сервером.") from exc
        if response.status_code >= 400:
            response.close()
            raise PluginError(
                f"MCP HTTP-сервер вернул HTTP {response.status_code}."
            )
        received_session = response.headers.get("MCP-Session-Id")
        if received_session:
            self.session_id = received_session
        content_type = response.headers.get("Content-Type", "").casefold()
        if expected_id is None:
            if response.status_code != 202:
                response.close()
                raise PluginError(
                    "MCP HTTP-сервер не подтвердил уведомление initialized."
                )
            response.close()
            return None

        try:
            if "application/json" in content_type:
                try:
                    body = response.json()
                except ValueError as exc:
                    raise PluginError(
                        "MCP HTTP-сервер вернул некорректный JSON."
                    ) from exc
                response.close()
                return body if isinstance(body, dict) else None
            if "text/event-stream" in content_type:
                for line in response.iter_lines(decode_unicode=True):
                    if not line or not line.startswith("data:"):
                        continue
                    raw = line[5:].strip()
                    if raw == "[DONE]":
                        break
                    try:
                        body = json.loads(raw)
                    except json.JSONDecodeError:
                        continue
                    if isinstance(body, dict) and body.get("id") == expected_id:
                        return body
                raise PluginError("MCP HTTP-сервер закрыл поток без ответа.")
            if response.status_code == 202:
                return None
            raise PluginError(
                "MCP HTTP-сервер вернул неподдерживаемый тип ответа."
            )
        finally:
            response.close()

    def _request(self, method: str, params: Dict[str, Any]) -> Dict[str, Any]:
        with self._lock:
            self._counter += 1
            request_id = self._counter
            message = {
                "jsonrpc": "2.0",
                "id": request_id,
                "method": method,
                "params": params,
            }
            response = self._post(message, request_id)
        if not isinstance(response, dict) or response.get("id") != request_id:
            raise PluginError(f"MCP HTTP-сервер не ответил на запрос {method}.")
        if "error" in response:
            raise PluginError(f"MCP HTTP-сервер отклонил запрос {method}.")
        result = response.get("result")
        if not isinstance(result, dict):
            raise PluginError(f"MCP HTTP-сервер вернул пустой результат {method}.")
        return result

    def _notify(self, method: str) -> None:
        self._post(
            {"jsonrpc": "2.0", "method": method},
            expected_id=None,
        )

    def list_tools(self) -> List[Dict[str, Any]]:
        result = self._request("tools/list", {})
        tools = result.get("tools", [])
        if not isinstance(tools, list):
            raise PluginError("MCP-сервер вернул некорректный список инструментов.")
        return [tool for tool in tools if isinstance(tool, dict)]

    def call_tool(self, name: str, arguments: Dict[str, Any]) -> Dict[str, Any]:
        return self._request(
            "tools/call",
            {"name": name, "arguments": arguments},
        )

    def close(self) -> None:
        self.session.close()


class PluginManager:
    """Persistent registry, encrypted credentials and MCP/REST tool execution."""

    def __init__(self, database_path: Optional[str] = None):
        self.database_path = Path(database_path) if database_path else (
            Path(__file__).resolve().parents[1]
            / "database"
            / "plugins.sqlite3"
        )
        self.database_path.parent.mkdir(parents=True, exist_ok=True)
        self._clients: Dict[str, Any] = {}
        self._runtime_tools: Dict[str, List[Dict[str, Any]]] = {}
        self._lock = threading.RLock()
        self._initialize()

    @contextmanager
    def _connect(self):
        connection = sqlite3.connect(str(self.database_path), timeout=10)
        connection.row_factory = sqlite3.Row
        try:
            yield connection
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    def _initialize(self) -> None:
        with self._connect() as connection:
            connection.executescript(
                """
                CREATE TABLE IF NOT EXISTS plugins (
                    id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    description TEXT NOT NULL,
                    protocol TEXT NOT NULL,
                    auth_type TEXT NOT NULL,
                    config_json TEXT NOT NULL,
                    agents_json TEXT NOT NULL,
                    enabled INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS plugin_secrets (
                    plugin_id TEXT NOT NULL,
                    secret_name TEXT NOT NULL,
                    encrypted_value BLOB NOT NULL,
                    PRIMARY KEY (plugin_id, secret_name),
                    FOREIGN KEY (plugin_id) REFERENCES plugins(id) ON DELETE CASCADE
                );
                CREATE TABLE IF NOT EXISTS plugin_tool_calls (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    plugin_id TEXT NOT NULL,
                    agent TEXT NOT NULL,
                    tool_name TEXT NOT NULL,
                    user_ref TEXT NOT NULL,
                    status TEXT NOT NULL,
                    input_json TEXT NOT NULL,
                    result_json TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS plugin_pending_actions (
                    id TEXT PRIMARY KEY,
                    plugin_id TEXT NOT NULL,
                    agent TEXT NOT NULL,
                    tool_name TEXT NOT NULL,
                    user_ref TEXT NOT NULL,
                    arguments_json TEXT NOT NULL,
                    expires_at REAL NOT NULL,
                    created_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS plugin_oauth_states (
                    state TEXT PRIMARY KEY,
                    plugin_id TEXT NOT NULL,
                    code_verifier TEXT NOT NULL,
                    redirect_uri TEXT NOT NULL,
                    expires_at REAL NOT NULL
                );
                """
            )
            connection.execute("PRAGMA foreign_keys = ON")

    @staticmethod
    def _timestamp() -> str:
        return datetime.now(timezone.utc).isoformat()

    @staticmethod
    def _validate_plugin_id(plugin_id: str) -> str:
        normalized = str(plugin_id).strip().lower()
        if not PLUGIN_ID_PATTERN.fullmatch(normalized):
            raise ValueError(
                "ID плагина должен содержать латинские буквы, цифры, дефис или подчёркивание."
            )
        return normalized

    @staticmethod
    def _validate_url(
        url: str,
        label: str,
        require_secure: bool = False,
    ) -> str:
        parsed = urlsplit(str(url).strip())
        if parsed.scheme not in {"http", "https"} or not parsed.hostname:
            raise ValueError(f"{label}: укажите полный URL с http или https.")
        if parsed.username or parsed.password:
            raise ValueError(f"{label}: учётные данные нельзя помещать в URL.")
        if require_secure and parsed.scheme != "https" and parsed.hostname not in {
            "localhost", "127.0.0.1", "::1",
        }:
            raise ValueError(f"{label}: для передачи секретов требуется HTTPS.")
        return urlunsplit(parsed)

    @staticmethod
    def _validate_agents(agents: List[str]) -> List[str]:
        normalized = list(dict.fromkeys(str(agent).strip() for agent in agents))
        unknown = set(normalized) - AGENT_IDS
        if unknown:
            raise ValueError(f"Неизвестные агенты: {', '.join(sorted(unknown))}.")
        return normalized

    def _fernet(self) -> Fernet:
        key = os.getenv("PLUGIN_SECRET_KEY", "").strip()
        if not key:
            raise PluginError(
                "Безопасное хранилище выключено: задайте PLUGIN_SECRET_KEY."
            )
        try:
            return Fernet(key.encode("ascii"))
        except (ValueError, UnicodeEncodeError) as exc:
            raise PluginError("PLUGIN_SECRET_KEY имеет неверный формат Fernet.") from exc

    def set_secret(self, plugin_id: str, secret_name: str, value: str) -> None:
        self.get_plugin(plugin_id)
        secret_name = str(secret_name).strip()
        value = str(value)
        if not re.fullmatch(r"[a-zA-Z0-9_-]{1,64}", secret_name):
            raise ValueError("Недопустимое имя секрета.")
        if not value:
            raise ValueError("Секрет не может быть пустым.")
        encrypted = self._fernet().encrypt(value.encode("utf-8"))
        with self._connect() as connection:
            connection.execute(
                """
                INSERT INTO plugin_secrets(plugin_id, secret_name, encrypted_value)
                VALUES (?, ?, ?)
                ON CONFLICT(plugin_id, secret_name)
                DO UPDATE SET encrypted_value = excluded.encrypted_value
                """,
                (plugin_id, secret_name, encrypted),
            )

    def _get_secret(self, plugin_id: str, secret_name: str) -> Optional[str]:
        with self._connect() as connection:
            row = connection.execute(
                """
                SELECT encrypted_value FROM plugin_secrets
                WHERE plugin_id = ? AND secret_name = ?
                """,
                (plugin_id, secret_name),
            ).fetchone()
        if not row:
            return None
        try:
            value = self._fernet().decrypt(row["encrypted_value"])
            return value.decode("utf-8")
        except (InvalidToken, UnicodeDecodeError) as exc:
            raise PluginError(
                "Не удалось расшифровать секрет. Проверьте PLUGIN_SECRET_KEY."
            ) from exc

    def _has_secret(self, plugin_id: str, secret_name: str) -> bool:
        with self._connect() as connection:
            row = connection.execute(
                """
                SELECT 1 FROM plugin_secrets
                WHERE plugin_id = ? AND secret_name = ?
                """,
                (plugin_id, secret_name),
            ).fetchone()
        return row is not None

    def create_plugin(self, data: Dict[str, Any]) -> Dict[str, Any]:
        plugin_id = self._validate_plugin_id(data.get("id", ""))
        protocol = str(data.get("protocol", "")).strip().lower()
        auth_type = str(data.get("auth_type", "none")).strip().lower()
        if protocol not in {"mcp_stdio", "mcp_http", "rest"}:
            raise ValueError("Поддерживаются протоколы mcp_stdio, mcp_http и rest.")
        if auth_type not in {"none", "api_key", "oauth2"}:
            raise ValueError("Поддерживаются способы авторизации none, api_key и oauth2.")

        name = str(data.get("name", "")).strip()
        description = str(data.get("description", "")).strip()
        if not name or not description:
            raise ValueError("Укажите название и описание плагина.")
        agents = self._validate_agents(data.get("agents", []))
        config = dict(data.get("config") or {})
        auth = dict(data.get("auth") or {})

        if protocol == "mcp_stdio":
            command = str(config.get("command", "")).strip()
            args = config.get("args", [])
            if not command or not isinstance(args, list) or not all(
                isinstance(arg, str) for arg in args
            ):
                raise ValueError("MCP stdio требует command и список строк args.")
            config = {
                "command": command,
                "args": args,
                "api_key_env_var": str(
                    config.get("api_key_env_var", "PLUGIN_API_KEY")
                ).strip(),
                "tool_keywords": self._validate_tool_keywords(
                    config.get("tool_keywords", {})
                ),
            }
        elif protocol == "mcp_http":
            config = {
                "endpoint": self._validate_url(
                    config.get("endpoint", ""),
                    "MCP endpoint",
                    require_secure=auth_type != "none",
                ),
                "tool_keywords": self._validate_tool_keywords(
                    config.get("tool_keywords", {})
                ),
            }
        else:
            config = {
                "base_url": self._validate_url(
                    config.get("base_url", ""),
                    "REST base_url",
                    require_secure=auth_type != "none",
                ).rstrip("/"),
                "health_path": str(config.get("health_path", "")).strip(),
                "tools": self._validate_rest_tools(config.get("tools", [])),
            }

        if auth_type == "oauth2":
            auth = {
                "client_id": str(auth.get("client_id", "")).strip(),
                "authorization_url": self._validate_url(
                    auth.get("authorization_url", ""),
                    "OAuth authorization_url",
                    require_secure=True,
                ),
                "token_url": self._validate_url(
                    auth.get("token_url", ""),
                    "OAuth token_url",
                    require_secure=True,
                ),
                "scopes": self._validate_scopes(auth.get("scopes", [])),
            }
            if not auth["client_id"]:
                raise ValueError("OAuth требует client_id.")
        else:
            auth = {
                "header_name": str(auth.get("header_name", "Authorization")).strip(),
                "prefix": str(auth.get("prefix", "Bearer ")),
            }
            if not re.fullmatch(r"[A-Za-z0-9-]{1,64}", auth["header_name"]):
                raise ValueError("Недопустимое имя заголовка API Key.")

        now = self._timestamp()
        with self._connect() as connection:
            try:
                connection.execute(
                    """
                    INSERT INTO plugins(
                        id, name, description, protocol, auth_type, config_json,
                        agents_json, enabled, created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, 0, ?, ?)
                    """,
                    (
                        plugin_id,
                        name,
                        description,
                        protocol,
                        auth_type,
                        json.dumps(
                            {"config": config, "auth": auth},
                            ensure_ascii=False,
                        ),
                        json.dumps(agents),
                        now,
                        now,
                    ),
                )
            except sqlite3.IntegrityError as exc:
                raise ValueError("Плагин с таким ID уже зарегистрирован.") from exc
        return self.get_plugin(plugin_id)

    @staticmethod
    def _validate_tool_keywords(value: Any) -> Dict[str, List[str]]:
        if not isinstance(value, dict):
            raise ValueError("tool_keywords должен быть JSON-объектом.")
        result = {}
        for name, keywords in value.items():
            if not isinstance(keywords, list) or not all(
                isinstance(keyword, str) for keyword in keywords
            ):
                raise ValueError("Для каждого MCP-инструмента keywords должен быть списком.")
            result[str(name)] = [
                keyword.casefold().strip()
                for keyword in keywords
                if keyword.strip()
            ]
        return result

    @staticmethod
    def _validate_scopes(value: Any) -> List[str]:
        if not isinstance(value, list) or not all(
            isinstance(scope, str) for scope in value
        ):
            raise ValueError("OAuth scopes должен быть списком строк.")
        return [scope.strip() for scope in value if scope.strip()]

    @staticmethod
    def _validate_rest_tools(tools: Any) -> List[Dict[str, Any]]:
        if not isinstance(tools, list):
            raise ValueError("REST tools должен быть списком.")
        validated = []
        seen = set()
        for item in tools:
            if not isinstance(item, dict):
                raise ValueError("Описание REST-инструмента должно быть объектом.")
            name = str(item.get("name", "")).strip()
            method = str(item.get("method", "GET")).upper()
            path = str(item.get("path", "")).strip()
            if not re.fullmatch(r"[a-zA-Z0-9_-]{1,64}", name) or name in seen:
                raise ValueError("Укажите уникальное допустимое имя REST-инструмента.")
            if method not in {"GET", "POST", "PUT", "PATCH", "DELETE"}:
                raise ValueError(f"Метод {method} не поддерживается.")
            if not path.startswith("/") or "://" in path:
                raise ValueError("Путь REST-инструмента должен быть относительным.")
            schema = item.get("input_schema") or {
                "type": "object",
                "properties": {},
            }
            if not isinstance(schema, dict) or schema.get("type") != "object":
                raise ValueError("input_schema инструмента должен быть JSON object.")
            keywords = item.get("keywords", [])
            if not isinstance(keywords, list) or not all(
                isinstance(keyword, str) for keyword in keywords
            ):
                raise ValueError("keywords REST-инструмента должен быть списком строк.")
            validated.append({
                "name": name,
                "description": str(item.get("description", "")),
                "method": method,
                "path": path,
                "keywords": [value.casefold().strip() for value in keywords if value.strip()],
                "input_schema": schema,
                "read_only": bool(item.get("read_only", False)) and method == "GET",
            })
            seen.add(name)
        return validated

    def _plugin_row(self, plugin_id: str):
        with self._connect() as connection:
            row = connection.execute(
                "SELECT * FROM plugins WHERE id = ?",
                (plugin_id,),
            ).fetchone()
        if row is None:
            raise KeyError(f"Плагин не найден: {plugin_id}")
        return row

    def get_plugin(self, plugin_id: str) -> Dict[str, Any]:
        row = self._plugin_row(plugin_id)
        saved = json.loads(row["config_json"])
        return {
            "id": row["id"],
            "name": row["name"],
            "description": row["description"],
            "protocol": row["protocol"],
            "auth_type": row["auth_type"],
            "config": saved["config"],
            "auth": saved["auth"],
            "agents": json.loads(row["agents_json"]),
            "enabled": bool(row["enabled"]),
        }

    def list_plugins(self) -> List[Dict[str, Any]]:
        with self._connect() as connection:
            rows = connection.execute(
                "SELECT id, name, description, protocol, auth_type, agents_json, "
                "enabled FROM plugins ORDER BY name"
            ).fetchall()
        result = []
        for row in rows:
            plugin_id = row["id"]
            connected = (
                self._is_connected(plugin_id)
                if row["protocol"] in {"mcp_stdio", "mcp_http"}
                else plugin_id in self._runtime_tools
            )
            secret_name = (
                "api_key" if row["auth_type"] == "api_key"
                else "oauth_access_token"
            )
            try:
                authorized = (
                    row["auth_type"] == "none"
                    or bool(self._get_secret(plugin_id, secret_name))
                )
            except PluginError:
                authorized = False
            result.append({
                "id": plugin_id,
                "name": row["name"],
                "description": row["description"],
                "protocol": row["protocol"],
                "auth_type": row["auth_type"],
                "agents": json.loads(row["agents_json"]),
                "enabled": bool(row["enabled"]),
                "connected": connected,
                "authorized": authorized,
            })
        return result

    def update_plugin(
        self,
        plugin_id: str,
        agents: Optional[List[str]] = None,
        enabled: Optional[bool] = None,
    ) -> Dict[str, Any]:
        current = self.get_plugin(plugin_id)
        assigned_agents = (
            current["agents"]
            if agents is None
            else self._validate_agents(agents)
        )
        new_enabled = current["enabled"] if enabled is None else bool(enabled)
        with self._connect() as connection:
            connection.execute(
                """
                UPDATE plugins SET agents_json = ?, enabled = ?, updated_at = ?
                WHERE id = ?
                """,
                (
                    json.dumps(assigned_agents),
                    int(new_enabled),
                    self._timestamp(),
                    plugin_id,
                ),
            )
        if not new_enabled:
            self._close_client(plugin_id)
        return self.get_plugin(plugin_id)

    def delete_plugin(self, plugin_id: str) -> None:
        self._plugin_row(plugin_id)
        self._close_client(plugin_id)
        with self._connect() as connection:
            connection.execute("PRAGMA foreign_keys = ON")
            connection.execute("DELETE FROM plugins WHERE id = ?", (plugin_id,))

    def _build_child_env(self, plugin: Dict[str, Any]) -> Dict[str, str]:
        source = plugin["config"]
        env = {
            "PATH": os.getenv("PATH", ""),
            "HOME": os.getenv("HOME", ""),
            "LANG": os.getenv("LANG", "C.UTF-8"),
        }
        if plugin["auth_type"] == "api_key":
            value = self._get_secret(plugin["id"], "api_key")
            if not value:
                raise PluginError("Для MCP-плагина сначала задайте API Key.")
            env_name = source.get("api_key_env_var", "PLUGIN_API_KEY")
            if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]{0,63}", env_name):
                raise PluginError("Недопустимое имя переменной API Key для MCP.")
            env[env_name] = value
        elif plugin["auth_type"] == "oauth2":
            value = self._oauth_access_token(plugin)
            env_name = source.get("api_key_env_var", "PLUGIN_ACCESS_TOKEN")
            if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]{0,63}", env_name):
                raise PluginError("Недопустимое имя переменной OAuth token для MCP.")
            env[env_name] = value
        return env

    def connect_plugin(self, plugin_id: str) -> Dict[str, Any]:
        plugin = self.get_plugin(plugin_id)
        if plugin["auth_type"] == "api_key" and not self._has_secret(
            plugin_id, "api_key"
        ):
            raise PluginError("Для плагина не задан API Key.")
        if plugin["auth_type"] == "oauth2" and not self._has_secret(
            plugin_id, "oauth_access_token"
        ):
            raise PluginError("Сначала завершите OAuth-подключение.")

        if plugin["protocol"] == "mcp_stdio":
            self._close_client(plugin_id)
            client = MCPStdioClient(
                plugin["config"]["command"],
                plugin["config"]["args"],
                self._build_child_env(plugin),
            )
            try:
                tools = client.list_tools()
            except Exception:
                client.close()
                raise
            with self._lock:
                self._clients[plugin_id] = client
                self._runtime_tools[plugin_id] = tools
        elif plugin["protocol"] == "mcp_http":
            self._close_client(plugin_id)
            client = MCPHttpClient(
                plugin["config"]["endpoint"],
                self._auth_headers(plugin),
            )
            try:
                tools = client.list_tools()
            except Exception:
                client.close()
                raise
            with self._lock:
                self._clients[plugin_id] = client
                self._runtime_tools[plugin_id] = tools
        else:
            response = self._rest_request(plugin, "GET", self._health_url(plugin))
            if response.status_code >= 400:
                raise PluginError(
                    f"REST-проверка вернула HTTP {response.status_code}."
                )
            with self._lock:
                self._runtime_tools[plugin_id] = plugin["config"]["tools"]

        self.update_plugin(plugin_id, enabled=True)
        return self.plugin_status(plugin_id)

    def _health_url(self, plugin: Dict[str, Any]) -> str:
        base_url = plugin["config"]["base_url"]
        path = plugin["config"].get("health_path", "")
        if not path:
            return base_url
        if not path.startswith("/") or "://" in path:
            raise PluginError("health_path должен быть относительным.")
        return base_url + path

    def check_plugin(self, plugin_id: str) -> Dict[str, Any]:
        plugin = self.get_plugin(plugin_id)
        if plugin["protocol"] in {"mcp_stdio", "mcp_http"}:
            if not self._is_connected(plugin_id):
                return self.connect_plugin(plugin_id)
            try:
                tools = self._clients[plugin_id].list_tools()
            except PluginError:
                self._close_client(plugin_id)
                raise
            self._runtime_tools[plugin_id] = tools
            return self.plugin_status(plugin_id)
        return self.connect_plugin(plugin_id)

    def _is_connected(self, plugin_id: str) -> bool:
        client = self._clients.get(plugin_id)
        if client is None:
            return False
        if isinstance(client, MCPStdioClient):
            return client.process.poll() is None
        return True

    def disconnect_plugin(self, plugin_id: str) -> Dict[str, Any]:
        self._plugin_row(plugin_id)
        self._close_client(plugin_id)
        with self._lock:
            self._runtime_tools.pop(plugin_id, None)
        return self.update_plugin(plugin_id, enabled=False)

    def _close_client(self, plugin_id: str) -> None:
        with self._lock:
            client = self._clients.pop(plugin_id, None)
            self._runtime_tools.pop(plugin_id, None)
        if client:
            client.close()

    def plugin_status(self, plugin_id: str) -> Dict[str, Any]:
        plugin = self.get_plugin(plugin_id)
        connected = (
            self._is_connected(plugin_id)
            if plugin["protocol"] in {"mcp_stdio", "mcp_http"}
            else plugin_id in self._runtime_tools
        )
        tools = self.get_tools_for_agent(plugin["agents"][0]) if (
            connected and plugin["agents"]
        ) else []
        return {
            "id": plugin_id,
            "enabled": plugin["enabled"],
            "connected": connected,
            "tool_count": len([item for item in tools if item["plugin_id"] == plugin_id]),
            "message": "Плагин подключён и проверен." if connected else "Плагин не подключён.",
        }

    def _tool_records(self, plugin: Dict[str, Any]) -> List[Dict[str, Any]]:
        if plugin["protocol"] == "rest":
            raw_tools = plugin["config"]["tools"]
        else:
            raw_tools = self._runtime_tools.get(plugin["id"], [])
        custom_keywords = plugin["config"].get("tool_keywords", {})
        records = []
        for raw in raw_tools:
            name = str(raw.get("name", "")).strip()
            if not name:
                continue
            annotations = raw.get("annotations") or {}
            schema = raw.get("inputSchema") or raw.get("input_schema") or {
                "type": "object",
                "properties": {},
            }
            read_only_claim = (
                bool(raw.get("read_only", False))
                if plugin["protocol"] == "rest"
                else annotations.get("readOnlyHint") is True
            )
            has_action_intent = bool(ACTION_TOOL_PATTERN.search(
                f"{name} {raw.get('description', '')}"
            ))
            records.append({
                "plugin_id": plugin["id"],
                "plugin_name": plugin["name"],
                "name": name,
                "description": str(raw.get("description", "")),
                "input_schema": schema,
                "keywords": (
                    raw.get("keywords")
                    or custom_keywords.get(name)
                    or []
                ),
                "read_only": read_only_claim and not has_action_intent,
                "protocol": plugin["protocol"],
            })
        return records

    def get_tools_for_agent(self, agent: str) -> List[Dict[str, Any]]:
        if agent not in AGENT_IDS:
            return []
        with self._connect() as connection:
            rows = connection.execute(
                "SELECT id FROM plugins WHERE enabled = 1"
            ).fetchall()
        tools = []
        for row in rows:
            plugin = self.get_plugin(row["id"])
            if agent not in plugin["agents"]:
                continue
            if (
                plugin["protocol"] in {"mcp_stdio", "mcp_http"}
                and not self._is_connected(plugin["id"])
            ):
                continue
            if plugin["protocol"] == "rest" and plugin["id"] not in self._runtime_tools:
                continue
            tools.extend(self._tool_records(plugin))
        return tools

    def select_tools_for_request(
        self,
        agent: str,
        request: str,
        limit: int = 3,
    ) -> List[Dict[str, Any]]:
        request_text = str(request).casefold()
        matched = []
        for tool in self.get_tools_for_agent(agent):
            keywords = tool["keywords"]
            if not keywords:
                words = re.findall(r"[a-z0-9а-яё]{4,}", tool["name"].casefold())
                keywords = words
            score = sum(
                1 for keyword in keywords
                if keyword and str(keyword).casefold() in request_text
            )
            if score:
                matched.append((score, tool))
        matched.sort(key=lambda item: (-item[0], item[1]["plugin_id"], item[1]["name"]))
        return [tool for _, tool in matched[:max(1, limit)]]

    @staticmethod
    def build_tool_instructions(tools: List[Dict[str, Any]]) -> str:
        if not tools:
            return ""
        visible = [{
            "plugin_id": tool["plugin_id"],
            "tool_name": tool["name"],
            "description": tool["description"],
            "input_schema": tool["input_schema"],
            "read_only": tool["read_only"],
        } for tool in tools]
        return (
            "Доступны только перечисленные внешние инструменты. Не утверждай, "
            "что выполнил действие, пока не получил его результат. Если запрос "
            "требует одного из инструментов, верни только JSON между маркерами "
            "<PLUGIN_CALL> и </PLUGIN_CALL> в формате "
            '{"plugin_id":"...","tool_name":"...","arguments":{...}}. '
            "Используй только точные plugin_id/tool_name из списка и передавай "
            "аргументы, соответствующие схеме. Не вызывай инструмент, если не "
            "хватает важных данных: задай уточняющий вопрос. Действия, которые "
            "не помечены как read_only, потребуют отдельного подтверждения "
            "пользователя.\nДоступные инструменты:\n"
            + json.dumps(visible, ensure_ascii=False)
        )

    @staticmethod
    def parse_tool_call(response: str) -> Optional[Dict[str, Any]]:
        match = re.fullmatch(
            r"\s*<PLUGIN_CALL>\s*(\{.*\})\s*</PLUGIN_CALL>\s*",
            str(response),
            flags=re.DOTALL,
        )
        if not match:
            return None
        try:
            call = json.loads(match.group(1))
        except json.JSONDecodeError as exc:
            raise PluginError("Агент сформировал некорректный запрос инструмента.") from exc
        if not isinstance(call, dict) or not isinstance(
            call.get("arguments", {}),
            dict,
        ):
            raise PluginError("Запрос инструмента имеет некорректный формат.")
        if not call.get("plugin_id") or not call.get("tool_name"):
            raise PluginError("Запрос инструмента не содержит его идентификатор.")
        call["arguments"] = call.get("arguments", {})
        return call

    @staticmethod
    def _validate_arguments(tool: Dict[str, Any], arguments: Dict[str, Any]) -> None:
        schema = tool["input_schema"]
        required = schema.get("required", [])
        missing = [key for key in required if key not in arguments]
        if missing:
            raise PluginError(
                f"Для инструмента не хватает параметров: {', '.join(missing)}."
            )
        properties = schema.get("properties", {})
        if schema.get("additionalProperties") is False:
            extras = set(arguments) - set(properties)
            if extras:
                raise PluginError(
                    f"Инструмент не принимает параметры: {', '.join(sorted(extras))}."
                )

    def create_pending_action(
        self,
        agent: str,
        user_id: str,
        tool: Dict[str, Any],
        arguments: Dict[str, Any],
    ) -> Dict[str, Any]:
        pending_id = secrets.token_urlsafe(32)
        with self._connect() as connection:
            connection.execute(
                """
                INSERT INTO plugin_pending_actions(
                    id, plugin_id, agent, tool_name, user_ref, arguments_json,
                    expires_at, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    pending_id,
                    tool["plugin_id"],
                    agent,
                    tool["name"],
                    self._user_ref(user_id),
                    json.dumps(arguments, ensure_ascii=False),
                    time.time() + 600,
                    self._timestamp(),
                ),
            )
        return {
            "id": pending_id,
            "plugin_id": tool["plugin_id"],
            "tool_name": tool["name"],
            "description": tool["description"],
            "arguments": self._redact(arguments),
        }

    def confirm_pending_action(
        self,
        pending_id: str,
        user_id: str,
        approve: bool,
    ) -> Dict[str, Any]:
        with self._connect() as connection:
            row = connection.execute(
                "SELECT * FROM plugin_pending_actions WHERE id = ?",
                (pending_id,),
            ).fetchone()
            if row is None:
                raise KeyError("Запрос подтверждения не найден или уже обработан.")
            if not hmac.compare_digest(row["user_ref"], self._user_ref(user_id)):
                raise PluginError("Запрос подтверждения принадлежит другому пользователю.")
            if row["expires_at"] < time.time():
                connection.execute(
                    "DELETE FROM plugin_pending_actions WHERE id = ?",
                    (pending_id,),
                )
                raise PluginError("Срок подтверждения истёк. Запросите действие повторно.")
            connection.execute(
                "DELETE FROM plugin_pending_actions WHERE id = ?",
                (pending_id,),
            )

        if not approve:
            return {"approved": False, "result": "Пользователь отклонил действие."}

        plugin = self.get_plugin(row["plugin_id"])
        tool = next(
            (
                item for item in self.get_tools_for_agent(row["agent"])
                if item["plugin_id"] == row["plugin_id"]
                and item["name"] == row["tool_name"]
            ),
            None,
        )
        if tool is None:
            raise PluginError("Инструмент больше не подключён или не разрешён агенту.")
        result = self.call_tool(
            row["agent"],
            plugin["id"],
            row["tool_name"],
            json.loads(row["arguments_json"]),
            user_id,
            confirmed=True,
        )
        return {"approved": True, "result": result}

    @staticmethod
    def _user_ref(user_id: str) -> str:
        return hashlib.sha256(str(user_id).encode("utf-8")).hexdigest()[:24]

    def call_tool(
        self,
        agent: str,
        plugin_id: str,
        tool_name: str,
        arguments: Dict[str, Any],
        user_id: str,
        confirmed: bool = False,
    ) -> Any:
        plugin = self.get_plugin(plugin_id)
        if not plugin["enabled"] or agent not in plugin["agents"]:
            raise PluginError("Этот плагин не разрешён выбранному агенту.")
        tool = next(
            (
                item for item in self._tool_records(plugin)
                if item["name"] == tool_name
            ),
            None,
        )
        if tool is None:
            raise PluginError("Инструмент не найден в подключённом плагине.")
        self._validate_arguments(tool, arguments)
        if not tool["read_only"] and not confirmed:
            raise ConfirmationRequired(tool)

        try:
            if plugin["protocol"] in {"mcp_stdio", "mcp_http"}:
                client = self._clients.get(plugin_id)
                if client is None:
                    raise PluginError("MCP-плагин не подключён.")
                result = client.call_tool(tool_name, arguments)
            else:
                result = self._call_rest_tool(plugin, tool, arguments)
            safe_result = self._redact(result)
            self._log_call(
                plugin_id,
                agent,
                tool_name,
                user_id,
                "success",
                arguments,
                safe_result,
            )
            return safe_result
        except Exception as exc:
            self._log_call(
                plugin_id,
                agent,
                tool_name,
                user_id,
                "failed",
                arguments,
                {"error": "External tool call failed."},
            )
            if isinstance(exc, PluginError):
                raise
            logger.warning(
                "Плагин %s: инструмент %s завершился ошибкой (%s).",
                plugin_id, tool_name, type(exc).__name__,
            )
            raise PluginError("Внешний инструмент завершился ошибкой.") from exc

    def _call_rest_tool(
        self,
        plugin: Dict[str, Any],
        tool: Dict[str, Any],
        arguments: Dict[str, Any],
    ) -> Any:
        definitions = plugin["config"]["tools"]
        definition = next(
            item for item in definitions if item["name"] == tool["name"]
        )
        path = definition["path"]
        for key, value in arguments.items():
            path = path.replace("{" + key + "}", quote(str(value), safe=""))
        url = plugin["config"]["base_url"] + path
        headers = self._auth_headers(plugin)
        method = definition["method"]
        try:
            response = requests.request(
                method,
                url,
                headers=headers,
                params=arguments if method == "GET" else None,
                json=arguments if method != "GET" else None,
                timeout=15,
            )
        except requests.RequestException as exc:
            raise PluginError("Не удалось выполнить REST-вызов.") from exc
        if response.status_code >= 400:
            raise PluginError(f"REST-инструмент вернул HTTP {response.status_code}.")
        try:
            return response.json()
        except ValueError:
            return response.text[:10000]

    def _rest_request(self, plugin: Dict[str, Any], method: str, url: str):
        try:
            return requests.request(
                method,
                url,
                headers=self._auth_headers(plugin),
                timeout=10,
            )
        except requests.RequestException as exc:
            raise PluginError("Не удалось связаться с REST-сервисом.") from exc

    def _auth_headers(self, plugin: Dict[str, Any]) -> Dict[str, str]:
        headers = {
            "User-Agent": "AgentPulse/1.0 (personal assistant; contact: owner)",
            "Accept": "application/json",
        }
        if plugin["auth_type"] == "none":
            return headers
        if plugin["auth_type"] == "api_key":
            secret = self._get_secret(plugin["id"], "api_key")
            if not secret:
                raise PluginError("Для плагина не задан API Key.")
            headers[plugin["auth"]["header_name"]] = plugin["auth"].get("prefix", "") + secret
            return headers
        headers["Authorization"] = "Bearer " + self._oauth_access_token(plugin)
        return headers

    def _oauth_access_token(self, plugin: Dict[str, Any]) -> str:
        token = self._get_secret(plugin["id"], "oauth_access_token")
        if not token:
            raise PluginError("OAuth-плагин не авторизован.")
        expires_at = self._get_secret(plugin["id"], "oauth_expires_at")
        if expires_at and float(expires_at) <= time.time() + 30:
            refresh_token = self._get_secret(plugin["id"], "oauth_refresh_token")
            if not refresh_token:
                raise PluginError("OAuth-токен истёк; подключите плагин повторно.")
            self._refresh_oauth_token(plugin, refresh_token)
            token = self._get_secret(plugin["id"], "oauth_access_token")
        return token

    def _refresh_oauth_token(self, plugin: Dict[str, Any], refresh_token: str) -> None:
        client_secret = self._get_secret(plugin["id"], "oauth_client_secret")
        data = {
            "grant_type": "refresh_token",
            "refresh_token": refresh_token,
            "client_id": plugin["auth"]["client_id"],
        }
        if client_secret:
            data["client_secret"] = client_secret
        try:
            response = requests.post(
                plugin["auth"]["token_url"],
                data=data,
                timeout=15,
            )
        except requests.RequestException as exc:
            raise PluginError("Не удалось обновить OAuth-токен.") from exc
        if response.status_code >= 400:
            raise PluginError("OAuth-провайдер отклонил обновление токена.")
        self._store_oauth_tokens(plugin["id"], response.json())

    def begin_oauth(self, plugin_id: str, redirect_uri: str) -> str:
        plugin = self.get_plugin(plugin_id)
        if plugin["auth_type"] != "oauth2":
            raise PluginError("Для этого плагина OAuth не настроен.")
        redirect_uri = self._validate_url(redirect_uri, "OAuth redirect_uri")
        state = secrets.token_urlsafe(32)
        verifier = secrets.token_urlsafe(48)
        challenge = __import__("base64").urlsafe_b64encode(
            hashlib.sha256(verifier.encode("ascii")).digest()
        ).decode("ascii").rstrip("=")
        with self._connect() as connection:
            connection.execute(
                "DELETE FROM plugin_oauth_states WHERE expires_at < ?",
                (time.time(),),
            )
            connection.execute(
                """
                INSERT INTO plugin_oauth_states(
                    state, plugin_id, code_verifier, redirect_uri, expires_at
                ) VALUES (?, ?, ?, ?, ?)
                """,
                (state, plugin_id, verifier, redirect_uri, time.time() + 600),
            )
        auth = plugin["auth"]
        params = {
            "response_type": "code",
            "client_id": auth["client_id"],
            "redirect_uri": redirect_uri,
            "state": state,
            "code_challenge": challenge,
            "code_challenge_method": "S256",
        }
        if auth["scopes"]:
            params["scope"] = " ".join(auth["scopes"])
        parsed = urlsplit(auth["authorization_url"])
        query = dict(parse_qsl(parsed.query, keep_blank_values=True))
        query.update(params)
        return urlunsplit((
            parsed.scheme,
            parsed.netloc,
            parsed.path,
            urlencode(query),
            parsed.fragment,
        ))

    def complete_oauth(self, state: str, code: str) -> str:
        with self._connect() as connection:
            row = connection.execute(
                "SELECT * FROM plugin_oauth_states WHERE state = ?",
                (state,),
            ).fetchone()
            if row is None:
                raise PluginError("OAuth state не найден или уже использован.")
            connection.execute(
                "DELETE FROM plugin_oauth_states WHERE state = ?",
                (state,),
            )
        if row["expires_at"] < time.time():
            raise PluginError("Время OAuth-подключения истекло.")
        plugin = self.get_plugin(row["plugin_id"])
        client_secret = self._get_secret(plugin["id"], "oauth_client_secret")
        data = {
            "grant_type": "authorization_code",
            "code": code,
            "redirect_uri": row["redirect_uri"],
            "client_id": plugin["auth"]["client_id"],
            "code_verifier": row["code_verifier"],
        }
        if client_secret:
            data["client_secret"] = client_secret
        try:
            response = requests.post(
                plugin["auth"]["token_url"],
                data=data,
                timeout=15,
            )
        except requests.RequestException as exc:
            raise PluginError("Не удалось связаться с OAuth-провайдером.") from exc
        if response.status_code >= 400:
            raise PluginError("OAuth-провайдер отклонил авторизацию.")
        try:
            token_data = response.json()
        except ValueError as exc:
            raise PluginError("OAuth-провайдер вернул некорректный ответ.") from exc
        self._store_oauth_tokens(plugin["id"], token_data)
        return plugin["id"]

    def _store_oauth_tokens(self, plugin_id: str, token_data: Dict[str, Any]) -> None:
        access_token = token_data.get("access_token")
        if not access_token:
            raise PluginError("OAuth-провайдер не вернул access_token.")
        self.set_secret(plugin_id, "oauth_access_token", str(access_token))
        refresh_token = token_data.get("refresh_token")
        if refresh_token:
            self.set_secret(plugin_id, "oauth_refresh_token", str(refresh_token))
        expires_in = token_data.get("expires_in")
        if expires_in is not None:
            self.set_secret(
                plugin_id,
                "oauth_expires_at",
                str(time.time() + max(0, float(expires_in))),
            )

    def _log_call(
        self,
        plugin_id: str,
        agent: str,
        tool_name: str,
        user_id: str,
        status: str,
        arguments: Any,
        result: Any,
    ) -> None:
        with self._connect() as connection:
            connection.execute(
                """
                INSERT INTO plugin_tool_calls(
                    plugin_id, agent, tool_name, user_ref, status,
                    input_json, result_json, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    plugin_id,
                    agent,
                    tool_name,
                    self._user_ref(user_id),
                    status,
                    json.dumps(self._redact(arguments), ensure_ascii=False)[:10000],
                    json.dumps(self._redact(result), ensure_ascii=False)[:10000],
                    self._timestamp(),
                ),
            )

    @classmethod
    def _redact(cls, value: Any) -> Any:
        if isinstance(value, dict):
            return {
                key: (
                    "[REDACTED]"
                    if SENSITIVE_KEY_PATTERN.search(str(key))
                    else cls._redact(item)
                )
                for key, item in value.items()
            }
        if isinstance(value, list):
            return [cls._redact(item) for item in value]
        if isinstance(value, str):
            return SENSITIVE_TEXT_PATTERN.sub(r"\1=[REDACTED]", value)[:5000]
        if value is None or isinstance(value, (bool, int, float)):
            return value
        return str(value)[:1000]

    def list_tool_calls(self, limit: int = 50) -> List[Dict[str, Any]]:
        with self._connect() as connection:
            rows = connection.execute(
                """
                SELECT plugin_id, agent, tool_name, user_ref, status,
                       input_json, result_json, created_at
                FROM plugin_tool_calls ORDER BY id DESC LIMIT ?
                """,
                (min(max(int(limit), 1), 200),),
            ).fetchall()
        return [{
            "plugin_id": row["plugin_id"],
            "agent": row["agent"],
            "tool_name": row["tool_name"],
            "user_ref": row["user_ref"],
            "status": row["status"],
            "input": json.loads(row["input_json"]),
            "result": json.loads(row["result_json"]),
            "created_at": row["created_at"],
        } for row in rows]

    def close(self) -> None:
        for plugin_id in list(self._clients):
            self._close_client(plugin_id)
