# Yamtrack MCP

Yamtrack exposes a [Model Context Protocol](https://modelcontextprotocol.io) server for agents and automations.

## Authentication

Use the per-user API token from **Settings → Integrations** (same token as `/api/v1/...`).

| Transport | Auth |
|-----------|------|
| **stdio** | `YAMTRACK_API_TOKEN` env or `token` argument on each tool |
| **HTTP** (`/mcp`) | `Authorization: Bearer <token>` |

HTTP tools use the authenticated bearer token's user. A `token` tool argument
or `YAMTRACK_API_TOKEN` cannot override that identity.

## stdio (local / Cursor)

```bash
cd src
export YAMTRACK_API_TOKEN='your-token'
export DJANGO_SETTINGS_MODULE=config.settings
python -m app.mcp_server
```

Cursor `mcp.json` example:

```json
{
  "mcpServers": {
    "yamtrack": {
      "command": "docker",
      "args": [
        "exec",
        "-i",
        "-e",
        "YAMTRACK_API_TOKEN",
        "yamtrackt",
        "python",
        "-m",
        "app.mcp_server"
      ],
      "env": {
        "YAMTRACK_API_TOKEN": "your-token"
      }
    }
  }
}
```

## HTTP (in-container)

Default: streamable HTTP on `127.0.0.1:23848/mcp`, proxied by nginx at **`/mcp`** on the main Yamtrack port.

Nginx sets `Host: 127.0.0.1:23848` when proxying to MCP (the Python server only accepts localhost Host headers). Docker clients can also send that `Host` when calling `http://yamtrackt:<port>/mcp`.

Set `MCP_RESOURCE_URL` to the public URL (e.g. `https://track.example.com/mcp`) for OAuth metadata.

Environment:

| Variable | Default |
|----------|---------|
| `YAMTRACK_MCP_ENABLED` | `True` |
| `YAMTRACK_MCP_HOST` | `127.0.0.1` |
| `YAMTRACK_MCP_PORT` | `23848` |
| `YAMTRACK_MCP_PATH` | `/mcp` |
| `MCP_RESOURCE_URL` | first `URLS` entry + `/mcp` |

## Writes (MCP vs REST)

- **MCP** (`yamtrack_update_media`, `yamtrack_trigger_import`, …) calls the same Python services as the JSON API **in process** — no Django CSRF layer.
- **REST** (`PATCH`/`PUT`/`POST`/`DELETE` on `/api/v1/...`) is token-authenticated and **csrf-exempt** so bots and scripts can write without session cookies.

Updatable fields via API/MCP: `status`, `progress`, `score`, `notes`, `start_date`, `end_date`. Status values: `Completed`, `In progress`, `Planning`, `Paused`, `Dropped` (strings — not numeric codes).

**Track new titles:** `POST /api/v1/media/<type>/<token>/` with JSON `{"source":"mal","media_id":"34599","status":"Planning"}` or MCP `yamtrack_track_media`. Listing endpoint was GET-only before; POST returned CSRF 403, not a missing permission.

## Tools

- `yamtrack_profile`
- `yamtrack_statistics`
- `yamtrack_list_media`
- `yamtrack_search_catalog`
- `yamtrack_track_media`
- `yamtrack_update_media`
- `yamtrack_trigger_import`
- `yamtrack_list_import_schedules`
- `yamtrack_delete_import_schedule`

## REST API (same backend)

| Method | Path |
|--------|------|
| GET | `/api/v1/profile/<token>/` |
| GET | `/api/v1/statistics/<token>/` |
| GET | `/api/v1/media/<type>/<token>/` |
| POST | `/api/v1/media/<type>/<token>/` (`source`, `media_id`, optional `status`, …) |
| PATCH | `/api/v1/media/<type>/<token>/<id>/` |
| GET | `/api/v1/search/<token>/` |
| GET | `/api/v1/import-schedules/<token>/` |
| DELETE | `/api/v1/import-schedules/<token>/delete/` |
| POST | `/api/v1/import/<source>/<token>/` |