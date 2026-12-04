from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase

from app import api_services
from app.models import MediaTypes

User = get_user_model()


class ApiServicesTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username="mcpuser",
            email="mcp@example.com",
            password="testpass123",
        )

    def test_user_from_token_invalid(self):
        with self.assertRaises(api_services.NotFoundError):
            api_services.user_from_token("not-a-token")

    def test_user_profile(self):
        profile = api_services.user_profile(self.user)
        self.assertEqual(profile["username"], "mcpuser")

    @patch("app.api_services.integration_tasks.import_steam.delay")
    def test_trigger_import_steam(self, mock_delay):
        mock_delay.return_value.id = "celery-1"
        result = api_services.trigger_import(
            self.user,
            "steam",
            mode="new",
            identifier="76561199063687351",
        )
        self.assertEqual(result["task_id"], "celery-1")
        mock_delay.assert_called_once_with(
            user_id=self.user.id,
            mode="new",
            username="76561199063687351",
        )

    def test_update_media_requires_fields(self):
        with self.assertRaises(api_services.ApiError):
            api_services.update_media(self.user, MediaTypes.MOVIE.value, 999, {})

    @patch("app.api_services.services.get_media_metadata")
    def test_create_media_requires_source_and_id(self, mock_metadata):
        mock_metadata.return_value = {"title": "x", "image": ""}
        with self.assertRaises(api_services.ApiError):
            api_services.create_media(self.user, MediaTypes.ANIME.value, {})
