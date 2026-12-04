"""Tests for POST /api/v1/media/<media_type>/<token>/ (track new media)."""

from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import Client, TestCase
from django.urls import reverse

from app.models import Anime, MediaTypes, Status


class ApiMediaCreateTests(TestCase):
    """POST creates tracked media without CSRF (token auth)."""

    def setUp(self):
        """Token user and collection URL."""
        credentials = {"username": "apicreate", "password": "12345"}
        self.user = get_user_model().objects.create_user(**credentials)
        self.user.token = "create-token"  # noqa: S105
        self.user.save(update_fields=["token"])
        self.url = reverse(
            "api_media_list",
            args=[MediaTypes.ANIME.value, self.user.token],
        )

    @patch("app.api_services.services.get_media_metadata")
    def test_post_tracks_new_media_without_csrf(self, mock_metadata):
        """POST with source + media_id returns 201."""
        mock_metadata.return_value = {
            "title": "Made in Abyss",
            "image": "https://example.com/a.jpg",
            "max_progress": 13,
        }
        client = Client(enforce_csrf_checks=True)
        response = client.post(
            self.url,
            data='{"source": "mal", "media_id": "34599", "status": "Planning"}',
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 201)
        data = response.json()
        self.assertEqual(data["media"]["title"], "Made in Abyss")
        self.assertEqual(data["media"]["status"], Status.PLANNING.value)
        self.assertEqual(
            Anime.objects.filter(user=self.user, item__media_id="34599").count(),
            1,
        )

    @patch("app.api_services.services.get_media_metadata")
    def test_post_conflict_when_already_tracked(self, mock_metadata):
        """Duplicate track returns 409."""
        mock_metadata.return_value = {
            "title": "Anime",
            "image": "https://example.com/a.jpg",
            "max_progress": 12,
        }
        client = Client()
        body = '{"source": "mal", "media_id": "1", "status": "Planning"}'
        client.post(self.url, data=body, content_type="application/json")
        response = client.post(self.url, data=body, content_type="application/json")
        self.assertEqual(response.status_code, 409)
