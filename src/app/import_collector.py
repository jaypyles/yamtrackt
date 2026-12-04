"""Collect per-title import changes during integration bulk writes."""

from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field

_active_collector: ContextVar[ImportChangeCollector | None] = ContextVar(
    "yamtrack_import_collector",
    default=None,
)


@dataclass
class ImportChangeCollector:
    """Records created/updated media rows while an import task runs."""

    source_label: str
    entries: list[dict[str, object]] = field(default_factory=list)

    def record(self, media_obj, media_type: str, action: str) -> None:
        """Append one imported or updated title."""
        item = media_obj.item
        title = str(item)
        progress = getattr(media_obj, "progress", None)
        detail = ""
        if progress not in (None, ""):
            detail = f" — {progress}"

        verb = "Imported" if action == "created" else "Updated"
        label = f"{verb} ({self.source_label} — {title}{detail})"
        self.entries.append(
            {
                "action": action,
                "source": item.source,
                "source_label": self.source_label,
                "media_type": media_type,
                "title": title,
                "progress": progress,
                "label": label,
            },
        )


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
