import os
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TransactionTestCase
from starlette.testclient import TestClient

from app.mcp_server.auth import resolve_tool_token
from app.mcp_server.server import mcp, yamtrack_profile

User = get_user_model()


class McpAuthenticationTests(TransactionTestCase):
    """Verify tool identity over HTTP and stdio."""

    def setUp(self):
        """Create distinct users for identity checks."""
        self.user = User.objects.create_user(username="mcp-user")
        self.other = User.objects.create_user(username="other-user")

    def test_http_tools_use_authenticated_user(self):
        """A bearer token determines identity despite other token sources."""
        app = mcp.streamable_http_app(json_response=True)
        headers = {
            "Authorization": f"Bearer {self.user.token}",
            "Accept": "application/json, text/event-stream",
        }
        with (
            patch.dict(os.environ, {"YAMTRACK_API_TOKEN": self.other.token}),
            TestClient(app, base_url="http://127.0.0.1:23848") as client,
        ):
            init = client.post(
                "/mcp",
                headers=headers,
                json={
                    "jsonrpc": "2.0",
                    "id": 1,
                    "method": "initialize",
                    "params": {
                        "protocolVersion": "2025-03-26",
                        "capabilities": {},
                        "clientInfo": {"name": "test", "version": "1"},
                    },
                },
            )
            self.assertEqual(init.status_code, 200)
            headers["Mcp-Session-Id"] = init.headers["Mcp-Session-Id"]
            headers["MCP-Protocol-Version"] = "2025-03-26"
            for arguments in ({}, {"token": self.other.token}):
                with self.subTest(arguments=bool(arguments)):
                    response = client.post(
                        "/mcp",
                        headers=headers,
                        json={
                            "jsonrpc": "2.0",
                            "id": 2,
                            "method": "tools/call",
                            "params": {
                                "name": "yamtrack_profile",
                                "arguments": arguments,
                            },
                        },
                    )
                    self.assertEqual(response.status_code, 200)
                    result = response.json()["result"]
                    self.assertFalse(result.get("isError", False), result)
                    self.assertEqual(
                        result["structuredContent"]["username"],
                        self.user.username,
                    )

    def test_stdio_token_argument_and_environment(self):
        """Stdio retains argument and environment token support."""
        with patch.dict(os.environ, {"YAMTRACK_API_TOKEN": self.other.token}):
            self.assertEqual(yamtrack_profile()["username"], self.other.username)
            self.assertEqual(
                yamtrack_profile(token=self.user.token)["username"],
                self.user.username,
            )

    def test_stdio_requires_token(self):
        """Stdio rejects calls without a configured token."""
        with (
            patch.dict(os.environ, {}, clear=True),
            self.assertRaisesRegex(ValueError, "API token required"),
        ):
            resolve_tool_token(None)
