"""MCP bearer authentication using Yamtrack user API tokens."""

from __future__ import annotations

import os

from asgiref.sync import sync_to_async
from mcp.server.auth.middleware.auth_context import get_access_token
from mcp.server.auth.provider import AccessToken

from users.models import User


class YamtrackTokenVerifier:
    """Validates Authorization Bearer tokens against User.token."""

    async def verify_token(self, token: str) -> AccessToken | None:
        user = await sync_to_async(User.objects.filter(token=token).first)()
        if user is None:
            return None
        return AccessToken(
            token=token,
            client_id="yamtrack-mcp",
            scopes=["yamtrack"],
            subject=str(user.id),
            claims={"username": user.username},
        )


def resolve_tool_token(explicit: str | None) -> str:
    """Use the authenticated HTTP user, or the stdio token configuration."""
    access_token = get_access_token()
    if access_token is not None:
        return access_token.token

    token = (explicit or "").strip() or os.environ.get("YAMTRACK_API_TOKEN", "").strip()
    if not token:
        msg = "API token required (tool argument or YAMTRACK_API_TOKEN env)"
        raise ValueError(msg)
    return token
