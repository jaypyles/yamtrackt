"""JSON API views for dashboards, MCP, and external integrations."""

import json
import logging

from django.contrib.auth.decorators import login_not_required
from django.http import Http404, JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET, require_http_methods

from app import api_services
from app import statistics as stats
from app.models import MediaTypes

logger = logging.getLogger(__name__)


def _api_error_response(error: api_services.ApiError) -> JsonResponse:
    return JsonResponse({"error": error.message}, status=error.status)


def _api_user(token: str):
    try:
        return api_services.user_from_token(token)
    except api_services.NotFoundError as error:
        raise Http404(error.message) from error


def _json_body(request) -> dict:
    if not request.body:
        return {}
    try:
        return json.loads(request.body.decode("utf-8"))
    except json.JSONDecodeError as error:
        message = "Invalid JSON body"
        raise api_services.ApiError(message) from error


@login_not_required
@require_GET
def api_statistics(request, token):
    """Return consumption statistics for the user identified by token."""
    user = _api_user(token)
    start_date, end_date = stats.parse_activity_date_range(request)
    return JsonResponse(
        api_services.statistics_payload(user, start_date=start_date, end_date=end_date),
    )


@login_not_required
def _api_media_list(request, media_type, token):
    """Return tracked media for the user identified by token."""
    user = _api_user(token)
    try:
        page = int(request.GET.get("page", 1))
    except ValueError as error:
        raise Http404 from error
    try:
        payload = api_services.list_media_payload(
            user,
            media_type,
            status_filter=request.GET.get("status"),
            sort_filter=request.GET.get("sort"),
            search=request.GET.get("search"),
            page=page,
        )
    except api_services.NotFoundError as error:
        raise Http404(error.message) from error
    return JsonResponse(payload)


@csrf_exempt
@login_not_required
@require_http_methods(["POST"])
def _api_media_create(request, media_type, token):
    """Track new media from a provider (source + media_id)."""
    user = _api_user(token)
    try:
        body = _json_body(request)
        entry = api_services.create_media(user, media_type, body)
    except api_services.ApiError as error:
        return _api_error_response(error)
    return JsonResponse({"media": entry}, status=201)


@csrf_exempt
@login_not_required
@require_http_methods(["GET", "POST"])
def api_media_collection(request, media_type, token):
    """List (GET) or track new (POST) media for the token owner."""
    if request.method == "GET":
        return _api_media_list(request, media_type, token)
    return _api_media_create(request, media_type, token)


@login_not_required
@require_GET
def api_search(request, token):
    """Search external catalogs (TMDB, IGDB, …) for the token's user."""
    user = _api_user(token)
    media_type = request.GET.get("media_type", MediaTypes.MOVIE.value)
    query = request.GET.get("q", "")
    try:
        page = int(request.GET.get("page", 1))
    except ValueError as error:
        raise Http404 from error
    try:
        payload = api_services.search_catalog(
            user,
            media_type=media_type,
            query=query,
            page=page,
            source=request.GET.get("source"),
        )
    except api_services.ApiError as error:
        return _api_error_response(error)
    return JsonResponse(payload)


@csrf_exempt
@login_not_required
@require_http_methods(["PATCH", "PUT"])
def api_media_update(request, media_type, token, instance_id):
    """Update tracked media fields (status, progress, score, notes, dates)."""
    user = _api_user(token)
    try:
        body = _json_body(request)
        entry = api_services.update_media(user, media_type, int(instance_id), body)
    except api_services.ApiError as error:
        return _api_error_response(error)
    except api_services.NotFoundError as error:
        raise Http404(error.message) from error
    return JsonResponse({"media": entry})


@login_not_required
@require_GET
def api_import_schedules(_request, token):
    """List enabled periodic import tasks for the token's user."""
    user = _api_user(token)
    return JsonResponse({"schedules": api_services.list_import_schedules(user)})


@csrf_exempt
@login_not_required
@require_http_methods(["DELETE"])
def api_import_schedule_delete(request, token):
    """Delete one periodic import schedule owned by the token's user."""
    user = _api_user(token)
    try:
        body = _json_body(request)
        task_name = body.get("task_name") or request.GET.get("task_name")
        if not task_name:
            message = "task_name is required"
            raise api_services.ApiError(message)
        api_services.delete_import_schedule(user, str(task_name))
    except api_services.ApiError as error:
        return _api_error_response(error)
    return JsonResponse({"deleted": True, "task_name": task_name})


@csrf_exempt
@login_not_required
@require_http_methods(["POST"])
def api_trigger_import(request, source, token):
    """Queue a one-shot integration import Celery task."""
    user = _api_user(token)
    try:
        body = _json_body(request)
        result = api_services.trigger_import(
            user,
            source,
            mode=str(body.get("mode", "new")),
            identifier=body.get("identifier"),
        )
    except api_services.ApiError as error:
        return _api_error_response(error)
    return JsonResponse(result, status=202)


@login_not_required
@require_GET
def api_profile(_request, token):
    """Return basic profile info for the token's user."""
    user = _api_user(token)
    return JsonResponse(api_services.user_profile(user))
