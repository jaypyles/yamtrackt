"""Shared Yamtrack API logic for HTTP and MCP."""

from __future__ import annotations

import logging
from decimal import Decimal
from typing import Any

from django.apps import apps
from django.core.exceptions import ObjectDoesNotExist
from django.core.paginator import Paginator
from django.utils import timezone

from app import config as app_config
from app import statistics as stats
from app.forms import get_form_class
from app.models import BasicMedia, Item, MediaTypes, Status
from app.providers import services
from integrations import tasks as integration_tasks
from users.models import MediaSortChoices, MediaStatusChoices, User

logger = logging.getLogger(__name__)

MEDIA_LIST_PAGE_SIZE = 100

IMPORT_TASK_BY_SOURCE: dict[str, dict[str, Any]] = {
    "steam": {
        "task": integration_tasks.import_steam,
        "celery_name": "Import from Steam",
        "identifier_kw": "username",
    },
    "crunchyroll": {
        "task": integration_tasks.import_crunchyroll,
        "celery_name": "Import from Crunchyroll",
        "identifier_kw": "username",
    },
    "trakt": {
        "task": integration_tasks.import_trakt,
        "celery_name": "Import from Trakt",
        "identifier_kw": "username",
    },
    "mal": {
        "task": integration_tasks.import_mal,
        "celery_name": "Import from MyAnimeList",
        "identifier_kw": "username",
    },
    "anilist": {
        "task": integration_tasks.import_anilist,
        "celery_name": "Import from AniList",
        "identifier_kw": "username",
    },
    "kitsu": {
        "task": integration_tasks.import_kitsu,
        "celery_name": "Import from Kitsu",
        "identifier_kw": "username",
    },
    "simkl": {
        "task": integration_tasks.import_simkl,
        "celery_name": "Import from SIMKL",
        "identifier_kw": "token",
    },
}


class ApiError(Exception):
    """Raised for predictable API failures."""

    def __init__(self, message: str, *, status: int = 400) -> None:
        super().__init__(message)
        self.message = message
        self.status = status


class NotFoundError(ApiError):
    def __init__(self, message: str = "Not found") -> None:
        super().__init__(message, status=404)


def user_from_token(token: str) -> User:
    if not token:
        raise NotFoundError("Invalid API token")
    try:
        return User.objects.get(token=token)
    except User.DoesNotExist as error:
        raise NotFoundError("Invalid API token") from error


def serialize_datetime(value):
    if value is None:
        return None
    return value.isoformat()


def serialize_score(value):
    if value is None:
        return None
    if isinstance(value, Decimal):
        return float(value)
    return value


def serialize_media_entry(media, media_type: str) -> dict[str, Any]:
    item = media.item
    entry = {
        "id": media.id,
        "media_id": item.media_id,
        "source": item.source,
        "media_type": item.media_type,
        "title": item.title,
        "image": item.image,
        "season_number": item.season_number,
        "episode_number": item.episode_number,
        "status": media.status,
        "score": serialize_score(media.score),
        "progress": media.progress,
        "max_progress": getattr(media, "max_progress", None),
        "start_date": serialize_datetime(media.start_date),
        "end_date": serialize_datetime(media.end_date),
        "notes": media.notes,
        "created_at": serialize_datetime(media.created_at),
        "repeats": getattr(media, "repeats", 1),
    }
    if media_type == MediaTypes.TV.value:
        entry["last_watched"] = media.last_watched
    return entry


def parse_media_list_filters(
    *,
    status_filter: str | None,
    sort_filter: str | None,
    search: str | None,
) -> tuple[str, str | None, str | None]:
    status = status_filter or MediaStatusChoices.ALL
    if status not in MediaStatusChoices.values:
        status = MediaStatusChoices.ALL
    sort = sort_filter
    if sort and sort not in MediaSortChoices.values:
        sort = None
    return status, sort, search or None


def statistics_payload(user: User, *, start_date=None, end_date=None) -> dict[str, Any]:
    user_media, media_count = stats.get_user_media(user, start_date, end_date)
    status_distribution = stats.get_status_distribution(user_media)
    consumption_stats = stats.get_consumption_stats(user_media, media_count)
    consumption = [
        {
            "media_type": entry["media_type"],
            "value": entry["value"],
            "descriptor": str(entry["descriptor"]),
        }
        for entry in consumption_stats
    ]
    return {
        "start_date": serialize_datetime(start_date),
        "end_date": serialize_datetime(end_date),
        "media_count": media_count,
        "in_progress": stats.get_status_total(
            status_distribution,
            Status.IN_PROGRESS.value,
        ),
        "consumption": consumption,
    }


def list_media_payload(
    user: User,
    media_type: str,
    *,
    status_filter: str | None = None,
    sort_filter: str | None = None,
    search: str | None = None,
    page: int = 1,
) -> dict[str, Any]:
    if media_type == MediaTypes.EPISODE.value:
        raise NotFoundError

    status, sort, search_text = parse_media_list_filters(
        status_filter=status_filter,
        sort_filter=sort_filter,
        search=search,
    )
    media_queryset = BasicMedia.objects.get_media_list(
        user=user,
        media_type=media_type,
        status_filter=status,
        sort_filter=sort,
        search=search_text,
    )
    paginator = Paginator(media_queryset, MEDIA_LIST_PAGE_SIZE)
    media_page = paginator.get_page(page)
    BasicMedia.objects.annotate_max_progress(media_page.object_list, media_type)
    return {
        "media_type": media_type,
        "count": paginator.count,
        "page": media_page.number,
        "num_pages": paginator.num_pages,
        "results": [
            serialize_media_entry(media, media_type) for media in media_page.object_list
        ],
    }


def search_catalog(
    user: User,
    *,
    media_type: str,
    query: str,
    page: int = 1,
    source: str | None = None,
) -> dict[str, Any]:
    if not query.strip():
        raise ApiError("query is required")
    if source is None:
        source = app_config.get_default_source_name(media_type).value
    return services.search(
        media_type,
        query,
        page,
        source,
        show_adult_titles=user.show_adult_titles,
    )


def get_user_media_instance(user: User, media_type: str, instance_id: int):
    try:
        return BasicMedia.objects.get_media(user, media_type, instance_id)
    except ObjectDoesNotExist as error:
        raise NotFoundError("Media not found") from error


_UPDATABLE_FIELDS = frozenset(
    {"status", "progress", "score", "notes", "start_date", "end_date"},
)


def update_media(
    user: User,
    media_type: str,
    instance_id: int,
    updates: dict[str, Any],
) -> dict[str, Any]:
    if not updates:
        raise ApiError("No fields to update")
    unknown = set(updates) - _UPDATABLE_FIELDS
    if unknown:
        raise ApiError(f"Unknown fields: {', '.join(sorted(unknown))}")

    if media_type == MediaTypes.EPISODE.value:
        raise ApiError("Updating episodes via API is not supported")

    media = get_user_media_instance(user, media_type, instance_id)

    if "status" in updates:
        status = updates["status"]
        if status not in Status.values:
            raise ApiError("Invalid status")
        media.status = status

    if "progress" in updates:
        progress = updates["progress"]
        if not isinstance(progress, int) or progress < 0:
            raise ApiError("progress must be a non-negative integer")
        media.progress = progress

    if "score" in updates:
        score = updates["score"]
        if score is None:
            media.score = None
        else:
            media.score = score

    if "notes" in updates:
        media.notes = str(updates["notes"] or "")

    for date_field in ("start_date", "end_date"):
        if date_field in updates:
            setattr(media, date_field, updates[date_field])

    media.save()
    BasicMedia.objects.annotate_max_progress([media], media_type)
    return serialize_media_entry(media, media_type)


def _normalize_status_value(raw: Any) -> str:
    if isinstance(raw, str) and raw in Status.values:
        return raw
    valid = ", ".join(Status.values)
    raise ApiError(f"Invalid status '{raw}'. Use one of: {valid}")


def create_media(
    user: User,
    media_type: str,
    payload: dict[str, Any],
) -> dict[str, Any]:
    """Track new catalog media (same flow as UI media_save, no instance_id)."""
    source = payload.get("source")
    media_id = str(payload.get("media_id", "")).strip()
    if not source or not media_id:
        raise ApiError("source and media_id are required")

    if media_type == MediaTypes.EPISODE.value:
        raise ApiError("Tracking episodes via API is not supported")

    season_number = payload.get("season_number")
    if season_number is not None and season_number != "":
        season_number = int(season_number)

    existing = BasicMedia.objects.filter_media(
        user,
        media_id,
        media_type,
        source,
        season_number=season_number,
    ).first()
    if existing:
        raise ApiError("Media already tracked", status=409)

    season_args = [season_number] if season_number is not None else None
    metadata = services.get_media_metadata(media_type, media_id, source, season_args)

    item, _created = Item.objects.get_or_create(
        media_id=media_id,
        source=source,
        media_type=media_type,
        season_number=season_number,
        defaults={
            "title": metadata["title"],
            "image": metadata.get("image", ""),
        },
    )

    model = apps.get_model(app_label="app", model_name=media_type)
    instance = model(item=item, user=user)

    form_data: dict[str, Any] = {
        "media_id": media_id,
        "source": source,
        "media_type": media_type,
        "instance_id": "",
    }
    if season_number is not None:
        form_data["season_number"] = season_number

    if "status" in payload:
        form_data["status"] = _normalize_status_value(payload["status"])
    else:
        form_data["status"] = Status.PLANNING.value

    for field in _UPDATABLE_FIELDS:
        if field == "status":
            continue
        if field in payload:
            form_data[field] = payload[field]

    if "progress" not in form_data:
        form_data["progress"] = 0

    form_class = get_form_class(media_type)
    if form_class is None:
        raise ApiError(f"Unsupported media_type '{media_type}'")

    form = form_class(form_data, instance=instance)
    if not form.is_valid():
        raise ApiError(f"Invalid media data: {form.errors.as_json()}")

    saved = form.save()
    BasicMedia.objects.annotate_max_progress([saved], media_type)
    return serialize_media_entry(saved, media_type)


def list_import_schedules(user: User) -> list[dict[str, Any]]:
    data = user.get_import_tasks()
    schedules = []
    for entry in data["schedules"]:
        task = entry["task"]
        schedules.append(
            {
                "name": task.name,
                "source": entry["source"],
                "username": entry["username"],
                "mode": entry["mode"],
                "schedule": entry["schedule"],
                "last_run": serialize_datetime(entry["last_run"]),
                "next_run": serialize_datetime(entry["next_run"]),
                "enabled": task.enabled,
            },
        )
    return schedules


def delete_import_schedule(user: User, task_name: str) -> None:
    from django_celery_beat.models import PeriodicTask

    try:
        task = PeriodicTask.objects.get(
            name=task_name,
            kwargs__contains=f'"user_id": {user.id}',
        )
    except PeriodicTask.DoesNotExist as error:
        raise NotFoundError("Import schedule not found") from error
    task.delete()


def trigger_import(
    user: User,
    source: str,
    *,
    mode: str,
    identifier: str | None = None,
) -> dict[str, Any]:
    source_key = source.lower().replace(" ", "_").replace("-", "_")
    mapping = IMPORT_TASK_BY_SOURCE.get(source_key)
    if mapping is None:
        allowed = ", ".join(sorted(IMPORT_TASK_BY_SOURCE))
        raise ApiError(
            f"Unsupported import source '{source}'. Supported: {allowed}",
        )
    if mode not in ("new", "overwrite"):
        raise ApiError("mode must be 'new' or 'overwrite'")

    task = mapping["task"]
    identifier_kw = mapping["identifier_kw"]
    if not identifier:
        raise ApiError(f"identifier is required for {source_key} imports")

    kwargs: dict[str, Any] = {"user_id": user.id, "mode": mode}
    if source_key in {"trakt", "anilist"}:
        kwargs["username"] = identifier
    else:
        kwargs[identifier_kw] = identifier
    async_result = task.delay(**kwargs)
    return {
        "source": source_key,
        "task_id": async_result.id,
        "celery_task": mapping["celery_name"],
        "queued_at": timezone.now().isoformat(),
    }


def user_profile(user: User) -> dict[str, Any]:
    return {
        "id": user.id,
        "username": user.username,
        "language": user.language,
    }
