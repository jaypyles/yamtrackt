"""Tests for integration import change collector."""

from django.test import SimpleTestCase

from app.import_collector import ImportChangeCollector


class _ItemStub:
    def __init__(self, title: str, source: str = "steam") -> None:
        self.title = title
        self.source = source
        self.media_id = "1"

    def __str__(self) -> str:
        return self.title


class _MediaStub:
    def __init__(
        self,
        title: str,
        progress: int | None = None,
        *,
        status: str = "Completed",
        score: float | None = None,
    ) -> None:
        self.item = _ItemStub(title)
        self.progress = progress or 0
        self.status = status
        self.score = score


class ImportCollectorTests(SimpleTestCase):
    """Collector builds human labels for Discord."""

    def test_record_created_game(self):
        """Steam-style game import label."""
        collector = ImportChangeCollector(source_label="Steam")
        collector.record(_MediaStub("Half-Life 2"), "game", "created")
        entry = collector.entries[0]
        self.assertIn("Half-Life 2", entry["label"])
        self.assertIn("Game", entry["detail"])
        self.assertEqual(entry["media_type_label"], "Game")

    def test_record_updated_anime_with_progress(self):
        """Crunchyroll-style anime with episode progress."""
        collector = ImportChangeCollector(source_label="Crunchyroll")
        collector.record(_MediaStub("Jujutsu Kaisen", 31), "anime", "updated")
        self.assertIn("Crunchyroll", collector.entries[0]["label"])
        self.assertIn("31", collector.entries[0]["label"])
