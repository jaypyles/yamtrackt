"""Yamtrack Model Context Protocol server (stdio and streamable HTTP)."""

from __future__ import annotations

from typing import Any

from django.conf import settings
from mcp.server.auth.settings import AuthSettings
from mcp.server.mcpserver.server import MCPServer

from app import api_services
from app import statistics as stats
from app.mcp_server.auth import YamtrackTokenVerifier, resolve_tool_token

mcp = MCPServer(
    "yamtrack",
    instructions=(
        "Track and query Yamtrack media libraries. HTTP tools use the "
        "authenticated bearer token; stdio uses tool `token` or "
        "YAMTRACK_API_TOKEN."
    ),
    auth=AuthSettings(
        issuer_url=settings.MCP_RESOURCE_URL,
        resource_server_url=settings.MCP_RESOURCE_URL,
        required_scopes=["yamtrack"],
        validate_token_resource=False,
    ),
    token_verifier=YamtrackTokenVerifier(),
)


def _user(token: str | None):
    try:
        return api_services.user_from_token(resolve_tool_token(token))
    except api_services.NotFoundError as error:
        raise ValueError(error.message) from error


def _api_call(fn, /, *args, **kwargs):
    try:
        return fn(*args, **kwargs)
    except api_services.ApiError as error:
        raise ValueError(error.message) from error


@mcp.tool(description="Basic user profile for the API token")
def yamtrack_profile(token: str | None = None) -> dict[str, Any]:
    return api_services.user_profile(_user(token))


@mcp.tool(description="Consumption statistics (optional ISO start_date / end_date)")
def yamtrack_statistics(
    token: str | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
) -> dict[str, Any]:
    user = _user(token)
    start, end = stats.parse_activity_date_strings(start_date, end_date)
    return api_services.statistics_payload(user, start_date=start, end_date=end)


@mcp.tool(description="List tracked media for a media type (tv, movie, anime, game, …)")
def yamtrack_list_media(
    media_type: str,
    token: str | None = None,
    status: str | None = None,
    sort: str | None = None,
    search: str | None = None,
    page: int = 1,
) -> dict[str, Any]:
    return _api_call(
        api_services.list_media_payload,
        _user(token),
        media_type,
        status_filter=status,
        sort_filter=sort,
        search=search,
        page=page,
    )


@mcp.tool(description="Search external metadata providers")
def yamtrack_search_catalog(
    media_type: str,
    query: str,
    token: str | None = None,
    page: int = 1,
    source: str | None = None,
) -> dict[str, Any]:
    return _api_call(
        api_services.search_catalog,
        _user(token),
        media_type=media_type,
        query=query,
        page=page,
        source=source,
    )


@mcp.tool(
    description=(
        "Track catalog media for the user (mal, tmdb, etc.). "
        "Requires source and media_id; optional status (default Planning)."
    )
)
def yamtrack_track_media(  # noqa: PLR0913
    media_type: str,
    source: str,
    media_id: str,
    token: str | None = None,
    status: str | None = None,
    progress: int | None = None,
    score: float | None = None,
    notes: str | None = None,
    season_number: int | None = None,
) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "source": source,
        "media_id": media_id,
    }
    if status is not None:
        payload["status"] = status
    if progress is not None:
        payload["progress"] = progress
    if score is not None:
        payload["score"] = score
    if notes is not None:
        payload["notes"] = notes
    if season_number is not None:
        payload["season_number"] = season_number
    return _api_call(
        api_services.create_media,
        _user(token),
        media_type,
        payload,
    )


@mcp.tool(
    description="Update status, progress, score, notes, or dates on tracked media"
)
def yamtrack_update_media(
    media_type: str,
    instance_id: int,
    token: str | None = None,
    status: str | None = None,
    progress: int | None = None,
    score: float | None = None,
    notes: str | None = None,
) -> dict[str, Any]:
    updates: dict[str, Any] = {}
    if status is not None:
        updates["status"] = status
    if progress is not None:
        updates["progress"] = progress
    if score is not None:
        updates["score"] = score
    if notes is not None:
        updates["notes"] = notes
    return _api_call(
        api_services.update_media,
        _user(token),
        media_type,
        instance_id,
        updates,
    )


@mcp.tool(
    description="Queue a one-shot import (steam, crunchyroll, trakt, mal, anilist, kitsu, simkl)"
)
def yamtrack_trigger_import(
    source: str,
    identifier: str,
    token: str | None = None,
    mode: str = "new",
) -> dict[str, Any]:
    return _api_call(
        api_services.trigger_import,
        _user(token),
        source,
        mode=mode,
        identifier=identifier,
    )


@mcp.tool(description="List periodic import schedules for this user")
def yamtrack_list_import_schedules(token: str | None = None) -> dict[str, Any]:
    return {"schedules": api_services.list_import_schedules(_user(token))}


@mcp.tool(description="Delete a periodic import schedule by task name")
def yamtrack_delete_import_schedule(
    task_name: str,
    token: str | None = None,
) -> dict[str, Any]:
    _api_call(api_services.delete_import_schedule, _user(token), task_name)
    return {"deleted": True, "task_name": task_name}
