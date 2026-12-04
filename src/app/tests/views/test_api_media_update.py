"""Token-authenticated media PATCH API (no browser CSRF)."""

from django.contrib.auth import get_user_model
from django.test import Client, TestCase
from django.urls import reverse

from app.models import Anime, Item, MediaTypes, Sources, Status


class ApiMediaUpdateTests(TestCase):
    """Unsafe methods must not require a browser CSRF cookie."""

    def setUp(self):
        """User, token, and one anime row for PATCH tests."""
        credentials = {"username": "apiwriter", "password": "12345"}
        self.user = get_user_model().objects.create_user(**credentials)
        self.user.token = "write-token"  # noqa: S105
        self.user.save(update_fields=["token"])

        item = Item.objects.create(
            media_id="a1",
            source=Sources.MANUAL.value,
            media_type=MediaTypes.ANIME.value,
            title="Test Anime",
            image="https://example.com/anime.jpg",
        )
        self.anime = Anime.objects.create(
            item=item,
            user=self.user,
            status=Status.PAUSED.value,
            progress=1,
        )
        self.url = reverse(
            "api_media_update",
            args=[
                MediaTypes.ANIME.value,
                self.user.token,
                self.anime.id,
            ],
        )

    def test_patch_status_without_csrf_token(self):
        """PATCH with integration token succeeds without CSRF cookie."""
        client = Client(enforce_csrf_checks=True)
        response = client.patch(
            self.url,
            data='{"status": "Planning"}',
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 200)
        self.anime.refresh_from_db()
        self.assertEqual(self.anime.status, Status.PLANNING.value)
