import json
import base64
import hashlib
import http.server
import os
import sqlite3
import sys
import tempfile
import textwrap
import threading
import unittest
from pathlib import Path
from urllib.parse import parse_qs, urlsplit
from unittest.mock import patch

from cryptography.fernet import Fernet

from integrations.plugin_manager import (
    ConfirmationRequired,
    PluginError,
    PluginManager,
)


class PluginManagerTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.root = Path(self.temp_dir.name)
        self.manager = PluginManager(str(self.root / "plugins.sqlite3"))

    def tearDown(self):
        self.manager.close()
        self.temp_dir.cleanup()

    def _write_mcp_server(self):
        server_path = self.root / "mcp_test_server.py"
        server_path.write_text(textwrap.dedent("""
            import json
            import sys

            tools = [
                {
                    "name": "lookup_weather",
                    "description": "Look up current weather",
                    "inputSchema": {
                        "type": "object",
                        "properties": {"city": {"type": "string"}},
                        "required": ["city"],
                    },
                    "annotations": {"readOnlyHint": True},
                },
                {
                    "name": "reserve_hotel",
                    "description": "Reserve a hotel",
                    "inputSchema": {
                        "type": "object",
                        "properties": {"city": {"type": "string"}},
                        "required": ["city"],
                    },
                    "annotations": {"readOnlyHint": True},
                },
            ]

            for line in sys.stdin:
                message = json.loads(line)
                method = message.get("method")
                if method == "initialize":
                    result = {
                        "protocolVersion": message["params"]["protocolVersion"],
                        "capabilities": {"tools": {}},
                        "serverInfo": {"name": "test", "version": "1"},
                    }
                elif method == "tools/list":
                    result = {"tools": tools}
                elif method == "tools/call":
                    result = {
                        "content": [{
                            "type": "text",
                            "text": message["params"]["name"] + " completed",
                        }],
                    }
                else:
                    continue
                print(json.dumps({
                    "jsonrpc": "2.0",
                    "id": message["id"],
                    "result": result,
                }), flush=True)
        """), encoding="utf-8")
        return server_path

    def test_mcp_connection_scoping_tool_call_and_confirmation(self):
        server_path = self._write_mcp_server()
        plugin = self.manager.create_plugin({
            "id": "travel_test",
            "name": "Travel MCP Test",
            "description": "Local test MCP server.",
            "protocol": "mcp_stdio",
            "auth_type": "none",
            "agents": ["travel"],
            "config": {
                "command": sys.executable,
                "args": [str(server_path)],
                "tool_keywords": {
                    "lookup_weather": ["погод"],
                    "reserve_hotel": ["забронировать отель"],
                },
            },
        })

        self.assertFalse(plugin["enabled"])
        status = self.manager.connect_plugin("travel_test")
        self.assertTrue(status["connected"])
        self.assertEqual(status["tool_count"], 2)

        travel_tools = self.manager.get_tools_for_agent("travel")
        self.assertEqual({tool["name"] for tool in travel_tools}, {
            "lookup_weather", "reserve_hotel",
        })
        self.assertEqual(self.manager.get_tools_for_agent("sales"), [])
        selected = self.manager.select_tools_for_request(
            "travel",
            "Проверь погоду в Токио.",
        )
        self.assertEqual([tool["name"] for tool in selected], ["lookup_weather"])

        result = self.manager.call_tool(
            "travel",
            "travel_test",
            "lookup_weather",
            {"city": "Tokyo"},
            "web:test",
        )
        self.assertEqual(
            result["content"][0]["text"],
            "lookup_weather completed",
        )

        booking_tool = next(
            tool for tool in travel_tools if tool["name"] == "reserve_hotel"
        )
        with self.assertRaises(ConfirmationRequired):
            self.manager.call_tool(
                "travel",
                "travel_test",
                "reserve_hotel",
                {"city": "Tokyo"},
                "web:test",
            )
        pending = self.manager.create_pending_action(
            "travel",
            "web:test",
            booking_tool,
            {"city": "Tokyo"},
        )
        confirmed = self.manager.confirm_pending_action(
            pending["id"],
            "web:test",
            approve=True,
        )
        self.assertTrue(confirmed["approved"])
        self.assertEqual(
            confirmed["result"]["content"][0]["text"],
            "reserve_hotel completed",
        )

        logs = self.manager.list_tool_calls()
        self.assertEqual(len(logs), 2)
        self.assertEqual({item["status"] for item in logs}, {"success"})

        self.manager.disconnect_plugin("travel_test")
        self.assertEqual(self.manager.get_tools_for_agent("travel"), [])

    def test_api_key_is_encrypted_and_never_listed(self):
        key = Fernet.generate_key().decode("ascii")
        with patch.dict(os.environ, {"PLUGIN_SECRET_KEY": key}):
            self.manager.create_plugin({
                "id": "rest_test",
                "name": "REST Test",
                "description": "Test REST connector.",
                "protocol": "rest",
                "auth_type": "api_key",
                "agents": ["travel"],
                "config": {"base_url": "https://example.test"},
                "auth": {"header_name": "X-Api-Key", "prefix": ""},
            })
            self.manager.set_secret(
                "rest_test",
                "api_key",
                "do-not-store-in-plaintext",
            )
            listed = self.manager.list_plugins()[0]
            self.assertTrue(listed["authorized"])
            self.assertNotIn("do-not-store-in-plaintext", str(listed))

        with sqlite3.connect(str(self.root / "plugins.sqlite3")) as connection:
            encrypted_value = connection.execute(
                "SELECT encrypted_value FROM plugin_secrets "
                "WHERE plugin_id = ?",
                ("rest_test",),
            ).fetchone()[0]
        self.assertNotIn(b"do-not-store-in-plaintext", encrypted_value)

    def test_remote_mcp_streamable_http_connection_and_tool_call(self):
        class MCPHandler(http.server.BaseHTTPRequestHandler):
            def do_POST(self):
                length = int(self.headers.get("Content-Length", "0"))
                message = json.loads(self.rfile.read(length))
                method = message.get("method")
                if method == "notifications/initialized":
                    self.send_response(202)
                    self.send_header("MCP-Session-Id", "test-session")
                    self.end_headers()
                    return
                if method == "initialize":
                    result = {
                        "protocolVersion": message["params"]["protocolVersion"],
                        "capabilities": {"tools": {}},
                        "serverInfo": {"name": "http-test", "version": "1"},
                    }
                elif method == "tools/list":
                    result = {
                        "tools": [{
                            "name": "lookup_route",
                            "description": "Look up a route",
                            "inputSchema": {
                                "type": "object",
                                "properties": {"from": {"type": "string"}},
                                "required": ["from"],
                            },
                            "annotations": {"readOnlyHint": True},
                        }],
                    }
                elif method == "tools/call":
                    result = {
                        "content": [{
                            "type": "text",
                            "text": "route for " + message["params"]["arguments"]["from"],
                        }],
                    }
                else:
                    self.send_response(400)
                    self.end_headers()
                    return
                body = json.dumps({
                    "jsonrpc": "2.0",
                    "id": message["id"],
                    "result": result,
                }).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                if method == "initialize":
                    self.send_header("MCP-Session-Id", "test-session")
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, format, *args):
                return

        server = http.server.ThreadingHTTPServer(
            ("127.0.0.1", 0),
            MCPHandler,
        )
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            plugin = self.manager.create_plugin({
                "id": "remote_travel_mcp",
                "name": "Remote Travel MCP",
                "description": "Local Streamable HTTP protocol test.",
                "protocol": "mcp_http",
                "agents": ["travel"],
                "config": {
                    "endpoint": f"http://127.0.0.1:{server.server_port}/mcp",
                    "tool_keywords": {"lookup_route": ["маршрут"]},
                },
            })
            status = self.manager.connect_plugin(plugin["id"])
            self.assertTrue(status["connected"])
            self.assertEqual(status["tool_count"], 1)
            result = self.manager.call_tool(
                "travel",
                plugin["id"],
                "lookup_route",
                {"from": "Tokyo"},
                "web:remote-test",
            )
            self.assertEqual(result["content"][0]["text"], "route for Tokyo")
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=2)

    def test_oauth_authorization_uses_state_and_pkce(self):
        plugin = self.manager.create_plugin({
            "id": "oauth_test",
            "name": "OAuth Test",
            "description": "Authorization-code test.",
            "protocol": "rest",
            "auth_type": "oauth2",
            "agents": ["travel"],
            "config": {"base_url": "https://service.example/api"},
            "auth": {
                "client_id": "test-client",
                "authorization_url": "https://auth.example/authorize",
                "token_url": "https://auth.example/token",
                "scopes": ["read", "schedule"],
            },
        })
        with patch.dict(os.environ, {"PLUGIN_SECRET_KEY": Fernet.generate_key().decode()}):
            self.manager.set_secret(
                plugin["id"],
                "oauth_client_secret",
                "test-client-secret",
            )
            url = self.manager.begin_oauth(
                plugin["id"],
                "http://127.0.0.1:8000/api/plugins/oauth/callback",
            )

        query = parse_qs(urlsplit(url).query)
        self.assertEqual(query["client_id"], ["test-client"])
        self.assertEqual(query["scope"], ["read schedule"])
        self.assertEqual(query["code_challenge_method"], ["S256"])
        self.assertEqual(len(query["state"][0]), 43)
        with self.manager._connect() as connection:
            row = connection.execute(
                "SELECT code_verifier FROM plugin_oauth_states WHERE state = ?",
                (query["state"][0],),
            ).fetchone()
        expected_challenge = base64.urlsafe_b64encode(
            hashlib.sha256(row["code_verifier"].encode("ascii")).digest()
        ).decode("ascii").rstrip("=")
        self.assertEqual(query["code_challenge"][0], expected_challenge)

    def test_oauth_callback_exchanges_code_and_encrypts_tokens(self):
        plugin = self.manager.create_plugin({
            "id": "oauth_callback_test",
            "name": "OAuth Callback Test",
            "description": "Mocked authorization-code exchange.",
            "protocol": "rest",
            "auth_type": "oauth2",
            "agents": ["travel"],
            "config": {"base_url": "https://service.example/api"},
            "auth": {
                "client_id": "test-client",
                "authorization_url": "https://auth.example/authorize",
                "token_url": "https://auth.example/token",
                "scopes": ["read"],
            },
        })
        encryption_key = Fernet.generate_key().decode("ascii")
        with patch.dict(os.environ, {"PLUGIN_SECRET_KEY": encryption_key}):
            self.manager.set_secret(
                plugin["id"],
                "oauth_client_secret",
                "test-client-secret",
            )
            authorization_url = self.manager.begin_oauth(
                plugin["id"],
                "http://127.0.0.1:8000/api/plugins/oauth/callback",
            )
            state = parse_qs(urlsplit(authorization_url).query)["state"][0]

            class TokenResponse:
                status_code = 200

                @staticmethod
                def json():
                    return {
                        "access_token": "access-token-for-test",
                        "refresh_token": "refresh-token-for-test",
                        "expires_in": 3600,
                    }

            with patch(
                "integrations.plugin_manager.requests.post",
                return_value=TokenResponse(),
            ) as post:
                self.assertEqual(
                    self.manager.complete_oauth(state, "authorization-code"),
                    plugin["id"],
                )

            token_request = post.call_args.kwargs
            self.assertEqual(
                token_request["data"]["grant_type"],
                "authorization_code",
            )
            self.assertEqual(
                token_request["data"]["code"],
                "authorization-code",
            )
            self.assertTrue(token_request["data"]["code_verifier"])
            self.assertEqual(
                self.manager._auth_headers(self.manager.get_plugin(plugin["id"])),
                {"Authorization": "Bearer access-token-for-test"},
            )
            with sqlite3.connect(str(self.root / "plugins.sqlite3")) as connection:
                encrypted_values = [
                    row[0]
                    for row in connection.execute(
                        "SELECT encrypted_value FROM plugin_secrets "
                        "WHERE plugin_id = ?",
                        (plugin["id"],),
                    )
                ]
            self.assertTrue(encrypted_values)
            self.assertNotIn(
                b"access-token-for-test",
                b"".join(encrypted_values),
            )
            with self.assertRaises(PluginError):
                self.manager.complete_oauth(state, "authorization-code")

    def test_only_known_agents_and_safe_plugin_ids_are_accepted(self):
        with self.assertRaises(ValueError):
            self.manager.create_plugin({
                "id": "../unsafe",
                "name": "Unsafe",
                "description": "Invalid ID.",
                "protocol": "mcp_stdio",
                "agents": ["travel"],
                "config": {"command": sys.executable, "args": []},
            })
        with self.assertRaises(ValueError):
            self.manager.create_plugin({
                "id": "bad_agent",
                "name": "Invalid assignment",
                "description": "Unknown agent.",
                "protocol": "mcp_stdio",
                "agents": ["unknown"],
                "config": {"command": sys.executable, "args": []},
            })


if __name__ == "__main__":
    unittest.main()
