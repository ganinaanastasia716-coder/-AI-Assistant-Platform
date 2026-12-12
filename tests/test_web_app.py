import unittest
import tempfile
import os
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient
from cryptography.fernet import Fernet

import web_app
import auth
from file_storage import FileManager
from integrations.plugin_manager import PluginManager
from learning.skills_manager import SkillsManager


class MockCoordinator:
    def __init__(self):
        self.last_request = None

    def list_agents(self):
        return ["sales", "travel", "general"]

    def detect_agent(self, message):
        return "sales" if "продаж" in message.lower() else None

    def process_request(
        self,
        message,
        user_id="default",
        file_context="",
        media_parts=None,
        agent_hint=None,
    ):
        self.last_request = {
            "message": message,
            "user_id": user_id,
            "file_context": file_context,
            "media_parts": media_parts or [],
            "agent_hint": agent_hint,
        }
        return {
            "success": True,
            "agent": "sales",
            "response": "mock-web-response",
            "error": None,
            "fallback_used": False,
        }


class WebAppTests(unittest.TestCase):
    def setUp(self):
        self.original_coordinator = web_app.coordinator
        self.original_file_manager = web_app.file_manager
        self.temp_dir = tempfile.TemporaryDirectory()
        self.auth_db_patch = patch.object(
            auth,
            "DB_PATH",
            Path(self.temp_dir.name) / "auth.sqlite3",
        )
        self.auth_db_patch.start()
        self.mock_coordinator = MockCoordinator()
        self.mock_coordinator.skills_manager = SkillsManager(self.temp_dir.name)
        self.mock_coordinator.plugin_manager = PluginManager(
            str(Path(self.temp_dir.name) / "plugins.sqlite3")
        )
        self.test_file_manager = FileManager(
            database_path=str(Path(self.temp_dir.name) / "files.sqlite3"),
            storage_root=str(Path(self.temp_dir.name) / "files"),
        )
        web_app.coordinator = self.mock_coordinator
        web_app.file_manager = self.test_file_manager
        self.client = TestClient(web_app.app)

    def tearDown(self):
        self.auth_db_patch.stop()
        self.mock_coordinator.plugin_manager.close()
        self.test_file_manager.close()
        web_app.coordinator = self.original_coordinator
        web_app.file_manager = self.original_file_manager
        self.temp_dir.cleanup()

    def register_auth_user(self, email="test@example.com"):
        response = self.client.post(
            "/api/auth/register",
            json={"email": email, "password": "test-password"},
        )
        self.assertEqual(response.status_code, 201)
        token = response.json()["token"]
        user_id = auth.current_user_id(f"Bearer {token}")
        return token, user_id

    def test_health_endpoint(self):
        response = self.client.get("/api/health")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["status"], "ok")
        self.assertEqual(response.json()["agents"], 3)

    def test_agents_endpoint(self):
        response = self.client.get("/api/agents")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.json()["agents"]), 3)

    def test_chat_endpoint(self):
        token, user_id = self.register_auth_user()
        response = self.client.post(
            "/api/chat",
            headers={"Authorization": f"Bearer {token}"},
            json={
                "message": "Помоги с продажами",
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.json()["response"],
            "mock-web-response",
        )
        self.assertEqual(
            self.mock_coordinator.last_request["user_id"],
            f"web:{user_id}",
        )

    def test_file_upload_preview_chat_and_delete(self):
        token, user_id = self.register_auth_user()
        uploaded = self.client.post(
            "/api/files",
            data={
                "user_id": user_id,
                "purpose": "chat",
                "chat_id": "chat-1",
            },
            files=[
                ("files", ("notes.txt", b"Follow up with the customer.", "text/plain"))
            ],
        )
        self.assertEqual(uploaded.status_code, 201)
        file_id = uploaded.json()["files"][0]["id"]

        preview = self.client.get(
            f"/api/files/{file_id}/preview",
            params={"user_id": user_id},
        )
        self.assertEqual(preview.status_code, 200)
        self.assertEqual(preview.text, "Follow up with the customer.")
        self.assertEqual(
            self.client.get(
                f"/api/files/{file_id}/preview",
                params={"user_id": "another-user"},
            ).status_code,
            404,
        )

        chat = self.client.post(
            "/api/chat",
            headers={"Authorization": f"Bearer {token}"},
            json={
                "message": "Помоги с продажами",
                "chat_id": "chat-1",
                "file_ids": [file_id],
            },
        )
        self.assertEqual(chat.status_code, 200)
        self.assertIn(
            "Follow up with the customer.",
            self.mock_coordinator.last_request["file_context"],
        )

        deleted = self.client.delete(
            f"/api/files/{file_id}",
            params={"user_id": user_id},
        )
        self.assertEqual(deleted.status_code, 200)
        self.assertEqual(
            self.client.get(
                f"/api/files/{file_id}/preview",
                params={"user_id": user_id},
            ).status_code,
            404,
        )

    def test_empty_chat_message(self):
        token, _ = self.register_auth_user()
        response = self.client.post(
            "/api/chat",
            headers={"Authorization": f"Bearer {token}"},
            json={"message": "   "},
        )
        self.assertEqual(response.status_code, 400)

    def test_index_page(self):
        response = self.client.get("/")
        self.assertEqual(response.status_code, 200)
        self.assertIn("АгентПульс", response.text)
        self.assertIn('id="page-skills"', response.text)
        self.assertIn('id="page-visualization"', response.text)

    def test_skills_api_create_list_edit_and_toggle(self):
        created_response = self.client.post(
            "/api/skills",
            json={
                "agent": "sales",
                "category": "pricing",
                "name": "Ценообразование",
                "description": "Подготовка цены.",
                "instruction": "Проверь данные о затратах.",
                "keywords": ["цена", "стоимость"],
            },
        )
        self.assertEqual(created_response.status_code, 201)
        created = created_response.json()["skill"]
        self.assertEqual(created["id"], "sales/pricing")

        updated_response = self.client.put(
            "/api/skills",
            json={
                "id": created["id"],
                "instruction": "Сравни три варианта цены.",
                "enabled": False,
            },
        )
        self.assertEqual(updated_response.status_code, 200)
        updated = updated_response.json()["skill"]
        self.assertFalse(updated["enabled"])
        self.assertEqual(updated["instruction"], "Сравни три варианта цены.")

        listed = self.client.get("/api/skills?agent=sales").json()["skills"]
        self.assertEqual(len(listed), 1)
        self.assertFalse(listed[0]["enabled"])

    def test_plugin_api_requires_admin_and_encrypts_api_key(self):
        admin_token = "test-admin-token-" + ("x" * 32)
        encryption_key = Fernet.generate_key().decode("ascii")
        ordinary_token, _ = self.register_auth_user("ordinary@example.com")
        plugin_payload = {
            "id": "test_weather",
            "name": "Weather API",
            "description": "Travel-only REST test integration.",
            "protocol": "rest",
            "auth_type": "api_key",
            "agents": ["travel"],
            "config": {
                "base_url": "https://example.test/api",
                "tools": [{
                    "name": "weather",
                    "description": "Get current weather.",
                    "method": "GET",
                    "path": "/weather",
                    "keywords": ["погод"],
                    "input_schema": {
                        "type": "object",
                        "properties": {},
                    },
                    "read_only": True,
                }],
            },
            "auth": {"header_name": "X-Api-Key", "prefix": ""},
        }
        with patch.dict(os.environ, {"PLUGIN_ADMIN_TOKEN": "short"}):
            misconfigured = self.client.post(
                "/api/plugins",
                json={
                    "id": "short_token_test",
                    "name": "Short token test",
                    "description": "Test configuration validation.",
                    "protocol": "mcp_stdio",
                    "auth_type": "none",
                    "agents": ["travel"],
                    "config": {"command": "python3", "args": []},
                },
            )
            self.assertEqual(misconfigured.status_code, 503)
        with patch.dict(os.environ, {
            "PLUGIN_ADMIN_TOKEN": admin_token,
            "PLUGIN_SECRET_KEY": encryption_key,
        }):
            unauthorized = self.client.post(
                "/api/plugins",
                json=plugin_payload,
            )
            self.assertEqual(unauthorized.status_code, 401)

            ordinary_user = self.client.post(
                "/api/plugins",
                headers={"Authorization": f"Bearer {ordinary_token}"},
                json=plugin_payload,
            )
            self.assertEqual(ordinary_user.status_code, 401)

            headers = {"X-Plugin-Admin-Token": admin_token}
            created = self.client.post(
                "/api/plugins",
                headers=headers,
                json=plugin_payload,
            )
            self.assertEqual(created.status_code, 201)

            self.assertEqual(created.json()["plugin"]["agents"], ["travel"])
            self.assertFalse(created.json()["plugin"]["authorized"])

            stored = self.client.put(
                "/api/plugins/test_weather/secret",
                headers=headers,
                json={"name": "api_key", "value": "test-secret-value"},
            )
            self.assertEqual(stored.status_code, 200)
            self.assertTrue(stored.json()["stored"])
            listed = self.client.get("/api/plugins").json()["plugins"]
            self.assertTrue(listed[0]["authorized"])
            self.assertNotIn("test-secret-value", str(listed))

    def test_plugin_confirmation_requires_authenticated_owner(self):
        owner_token, owner_id = self.register_auth_user("owner@example.com")
        other_token, _ = self.register_auth_user("other@example.com")
        pending = self.mock_coordinator.plugin_manager.create_pending_action(
            "travel",
            f"web:{owner_id}",
            {
                "plugin_id": "test_plugin",
                "name": "test_tool",
                "description": "Test action.",
            },
            {},
        )

        unauthorized = self.client.post(
            "/api/plugins/confirm",
            json={"pending_id": pending["id"], "approve": True},
        )
        self.assertEqual(unauthorized.status_code, 401)

        wrong_user = self.client.post(
            "/api/plugins/confirm",
            headers={"Authorization": f"Bearer {other_token}"},
            json={"pending_id": pending["id"], "approve": True},
        )
        self.assertEqual(wrong_user.status_code, 409)

        owner = self.client.post(
            "/api/plugins/confirm",
            headers={"Authorization": f"Bearer {owner_token}"},
            json={"pending_id": pending["id"], "approve": False},
        )
        self.assertEqual(owner.status_code, 200)
        self.assertFalse(owner.json()["approved"])


if __name__ == "__main__":
    unittest.main()
