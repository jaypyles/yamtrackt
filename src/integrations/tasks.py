import logging
import time
from datetime import UTC, datetime

from celery import shared_task
from django.contrib.auth import get_user_model
from django.utils import translation
from django.utils.translation import gettext as _

import events
from app.import_collector import import_collector_scope
from app.mixins import disable_fetch_releases
from app.models import MediaTypes
from app.sync_hooks import (
    MAX_IMPORT_ENTRIES,
    MAX_IMPORT_WARNINGS_CHARS,
    ItemSyncJobContext,
    on_item_sync_job_complete,
)
from app.templatetags import app_tags
from integrations.imports import (
    anilist,
    crunchyroll,
    goodreads,
    google_takeout,
    helpers,
    hltb,
    imdb,
    kitsu,
    mal,
    simkl,
    steam,
    trakt,
    yamtrack,
)

logger = logging.getLogger(__name__)
ERROR_TITLE = "\n\n\n Couldn't import the following media: \n\n"


def format_media_type_display(count, media_type):
    """Format media type display with proper pluralization."""
    if count == 0:
        return None
    if count == 1:
        return f"{count} {dict(MediaTypes.choices).get(media_type, media_type)}"
    return f"{count} {app_tags.media_type_readable_plural(media_type)}"


def format_import_message(imported_counts, warning_messages=None):
    """Format the import result message based on counts and warnings."""
    parts = [
        format_media_type_display(count, media_type)
        for media_type, count in imported_counts.items()
    ]
    parts = [p for p in parts if p is not None]

    if not parts:
        info_message = _("No media was imported.")
    else:
        info_message = _("Imported %(media_list)s.") % {
            "media_list": helpers.join_with_commas_and(parts)
        }

    if warning_messages:
        return f"{info_message} {ERROR_TITLE} {warning_messages}"
    return info_message


def import_media(
    importer_func,
    identifier,
    user_id,
    mode,
    oauth_username=None,
    *,
    source_label: str,
    **kwargs,
):
    """Handle the import process for different media services."""
    user = get_user_model().objects.get(id=user_id)
    started_at = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    job_start = time.monotonic()

    # Celery tasks run outside a request, so build the warnings, errors and
    # summary in the user's language instead of LANGUAGE_CODE
    with (
        translation.override(user.language),
        import_collector_scope(source_label) as collector,
        disable_fetch_releases(),
    ):
        if oauth_username is None:
            imported_counts, warnings = importer_func(
                identifier,
                user,
                mode,
                **kwargs,
            )
        else:
            imported_counts, warnings = importer_func(
                identifier,
                user,
                mode,
                username=oauth_username,
                **kwargs,
            )

        events.tasks.reload_calendar.delay()

        message = format_import_message(imported_counts, warnings)
        total = sum(imported_counts.values())
        truncated = len(collector.entries) > MAX_IMPORT_ENTRIES
        created_count = sum(
            1 for entry in collector.entries if entry.get("action") == "created"
        )
        updated_count = sum(
            1 for entry in collector.entries if entry.get("action") == "updated"
        )
        counts_by_type = {
            str(MediaTypes(media_type).label): count
            for media_type, count in imported_counts.items()
            if count
        }
        warning_text = (warnings or "").strip()
        if len(warning_text) > MAX_IMPORT_WARNINGS_CHARS:
            warning_text = f"{warning_text[: MAX_IMPORT_WARNINGS_CHARS - 3]}…"

        on_item_sync_job_complete(
            context=ItemSyncJobContext(
                job_type="import",
                import_source_label=source_label,
                status="completed" if total else "no_items",
                result_message=message,
                processed_count=total,
                user_id=user_id,
                username=user.username,
                import_mode=mode,
                started_at=started_at,
                duration_seconds=round(time.monotonic() - job_start, 2),
                import_created_count=created_count,
                import_updated_count=updated_count,
                import_counts_by_type=counts_by_type,
                import_warnings=warning_text,
                import_entries=collector.entries[:MAX_IMPORT_ENTRIES],
                import_entries_truncated=truncated,
            ),
        )
        return message


@shared_task(name="Import from Trakt")
def import_trakt(
    user_id, mode, token=None, file=None, username=None, redirect_uri=None
):
    """Celery task for importing media data from Trakt.

    Can import using OAuth (token provided), public username, or the contents of
    an export archive downloaded from the Trakt website.
    """
    return import_media(
        trakt.importer,
        token,
        user_id,
        mode,
        username,
        source_label="Trakt",
        redirect_uri=redirect_uri,
        file=file,
    )


@shared_task(name="Import from SIMKL")
def import_simkl(token, user_id, mode, username=None):  # noqa: ARG001
    """Celery task for importing media data from SIMKL."""
    return import_media(simkl.importer, token, user_id, mode, source_label="SIMKL")


@shared_task(name="Import from MyAnimeList")
def import_mal(username, user_id, mode):
    """Celery task for importing anime and manga data from MyAnimeList."""
    return import_media(
        mal.importer,
        username,
        user_id,
        mode,
        source_label="MyAnimeList",
    )


@shared_task(name="Import from AniList")
def import_anilist(user_id, mode, token=None, username=None):
    """Celery task for importing media data from AniList."""
    return import_media(
        anilist.importer,
        token,
        user_id,
        mode,
        username,
        source_label="AniList",
    )


@shared_task(name="Import from Kitsu")
def import_kitsu(username, user_id, mode):
    """Celery task for importing anime and manga data from Kitsu."""
    return import_media(kitsu.importer, username, user_id, mode, source_label="Kitsu")


@shared_task(name="Import from Yamtrack")
def import_yamtrack(file, user_id, mode):
    """Celery task for importing media data from Yamtrack."""
    return import_media(
        yamtrack.importer,
        file,
        user_id,
        mode,
        source_label="Yamtrack",
    )


@shared_task(name="Import from HowLongToBeat")
def import_hltb(file, user_id, mode):
    """Celery task for importing media data from HowLongToBeat."""
    return import_media(
        hltb.importer,
        file,
        user_id,
        mode,
        source_label="HowLongToBeat",
    )


@shared_task(name="Import from Steam")
def import_steam(username, user_id, mode):
    """Celery task for importing game data from Steam."""
    return import_media(steam.importer, username, user_id, mode, source_label="Steam")


@shared_task(name="Import from IMDB")
def import_imdb(file, user_id, mode):
    """Celery task for importing media data from IMDB."""
    return import_media(imdb.importer, file, user_id, mode, source_label="IMDB")


@shared_task(name="Import from GoodReads")
def import_goodreads(file, user_id, mode):
    """Celery task for importing media data from GoodReads."""
    return import_media(
        goodreads.importer,
        file,
        user_id,
        mode,
        source_label="GoodReads",
    )


@shared_task(name="Import from Google Takeout")
def import_google_takeout(file, user_id, mode):
    """Celery task for importing YouTube listens/watches from Google Takeout."""
    return import_media(
        google_takeout.importer,
        file,
        user_id,
        mode,
        source_label="Google Takeout",
    )


@shared_task(name="Import from Crunchyroll")
def import_crunchyroll(username, user_id, mode):
    """Celery task for importing anime watch history from Crunchyroll.

    ``username`` carries an encrypted etp_rt cookie so periodic schedules can
    reuse the shared create_import_schedule helper.
    """
    etp_rt = helpers.decrypt(username)
    return import_media(
        crunchyroll.importer,
        etp_rt,
        user_id,
        mode,
        source_label="Crunchyroll",
    )
