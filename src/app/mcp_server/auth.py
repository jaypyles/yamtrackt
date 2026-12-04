"""MCP bearer authentication using Yamtrack user API tokens."""

from __future__ import annotations

import os

from asgiref.sync import sync_to_async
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
    """Resolve API token from tool argument or YAMTRACK_API_TOKEN env."""
    token = (explicit or "").strip() or os.environ.get("YAMTRACK_API_TOKEN", "").strip()
    if not token:
        msg = "API token required (tool argument or YAMTRACK_API_TOKEN env)"
        raise ValueError(msg)
    return token
