"""Collect per-title import changes during integration bulk writes."""

from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field

from app import helpers
from app.models import MediaTypes, Sources

_active_collector: ContextVar[ImportChangeCollector | None] = ContextVar(
    "yamtrack_import_collector",
    default=None,
)

_PROGRESS_UNITS = frozenset(
    {
        MediaTypes.ANIME.value,
        MediaTypes.MANGA.value,
        MediaTypes.TV.value,
        MediaTypes.SEASON.value,
        MediaTypes.EPISODE.value,
    },
)


@dataclass
class ImportChangeCollector:
    """Records created/updated media rows while an import task runs."""

    source_label: str
    entries: list[dict[str, object]] = field(default_factory=list)

    def record(self, media_obj, media_type: str, action: str) -> None:
        """Append one imported or updated title with display metadata."""
        item = media_obj.item
        title = str(item)
        progress_display = _format_progress(media_obj, media_type)
        score = getattr(media_obj, "score", None)
        status = getattr(media_obj, "status", "") or ""
        media_type_label = str(MediaTypes(media_type).label)
        metadata_source_label = _metadata_source_label(item.source)

        detail_parts: list[str] = [media_type_label]
        if progress_display:
            detail_parts.append(progress_display)
        if status:
            detail_parts.append(status)
        if score is not None:
            detail_parts.append(f"★{score:g}")

        verb = "Imported" if action == "created" else "Updated"
        detail = " · ".join(detail_parts)
        label = f"{verb} ({self.source_label} — {title} · {detail})"

        self.entries.append(
            {
                "action": action,
                "source": item.source,
                "source_label": self.source_label,
                "metadata_source_label": metadata_source_label,
                "media_type": media_type,
                "media_type_label": media_type_label,
                "title": title,
                "progress": getattr(media_obj, "progress", None),
                "progress_display": progress_display,
                "status": status,
                "score": float(score) if score is not None else None,
                "detail": detail,
                "label": label,
            },
        )


def _metadata_source_label(source: str) -> str:
    try:
        return Sources(source).label
    except ValueError:
        return source


def _format_progress(media_obj, media_type: str) -> str:
    progress = getattr(media_obj, "progress", None)
    if progress in (None, "", 0):
        return ""
    if media_type == MediaTypes.GAME.value:
        return helpers.minutes_to_hhmm(int(progress))
    if media_type in _PROGRESS_UNITS:
        return f"ep {progress}"
    return str(progress)


def active_import_collector() -> ImportChangeCollector | None:
    """Return the collector for the current import, if any."""
    return _active_collector.get()


@contextmanager
def import_collector_scope(source_label: str):
    """Enable per-title tracking for one integration import."""
    collector = ImportChangeCollector(source_label=source_label)
    token = _active_collector.set(collector)
    try:
        yield collector
    finally:
        _active_collector.reset(token)
