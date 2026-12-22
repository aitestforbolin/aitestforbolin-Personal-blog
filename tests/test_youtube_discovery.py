import unittest
from unittest.mock import patch

from scripts import update_youtube_discovery as mod


class YoutubeDiscoveryTests(unittest.TestCase):
    def test_parse_iso8601_duration(self):
        self.assertEqual(mod.parse_iso8601_duration("PT45S"), 45)
        self.assertEqual(mod.parse_iso8601_duration("PT12M8S"), 728)
        self.assertEqual(mod.parse_iso8601_duration("PT1H2M3S"), 3723)
        self.assertEqual(mod.parse_iso8601_duration("PT30M"), 1800)
        self.assertIsNone(mod.parse_iso8601_duration("P0D"))
        self.assertIsNone(mod.parse_iso8601_duration(""))

    def test_channel_to_uploads_playlist(self):
        self.assertEqual(
            mod.channel_to_uploads_playlist("UCT5C7yaO3RVuOgwP8JVAujQ"),
            "UUT5C7yaO3RVuOgwP8JVAujQ",
        )
        self.assertEqual(mod.channel_to_uploads_playlist("PL123"), "PL123")

    def test_fetch_via_api_filters_duration_shorts_and_live(self):
        config = {
            "minDurationSec": 240,
            "maxDurationSec": 1800,
            "maxPerChannel": 10,
            "maxPerWindowChannel": 10,
            "channels": [
                {"name": "TestCh", "channelId": "UCT5C7yaO3RVuOgwP8JVAujQ", "category": "laugh"}
            ],
            "customPlaylists": [],
        }
        fake_meta = {
            "short1": {
                "id": "short1",
                "status": {"privacyStatus": "public"},
                "snippet": {"title": "Short", "publishedAt": "2026-01-01T00:00:00Z", "liveBroadcastContent": "none"},
                "contentDetails": {"duration": "PT55S"},
            },
            "good1": {
                "id": "good1",
                "status": {"privacyStatus": "public"},
                "snippet": {"title": "Good 10m", "publishedAt": "2026-01-02T00:00:00Z", "liveBroadcastContent": "none"},
                "contentDetails": {"duration": "PT10M5S"},
            },
            "long1": {
                "id": "long1",
                "status": {"privacyStatus": "public"},
                "snippet": {"title": "Too long", "publishedAt": "2026-01-03T00:00:00Z", "liveBroadcastContent": "none"},
                "contentDetails": {"duration": "PT45M"},
            },
            "live1": {
                "id": "live1",
                "status": {"privacyStatus": "public"},
                "snippet": {"title": "Live now", "publishedAt": "2026-01-04T00:00:00Z", "liveBroadcastContent": "live"},
                "contentDetails": {"duration": "PT15M"},
            },
        }
        with patch.object(mod, "fetch_playlist_video_ids_api", return_value=["short1", "good1", "long1", "live1"]), \
             patch.object(mod, "fetch_videos_metadata_api", return_value=fake_meta):
            videos, warnings = mod.fetch_via_api(config, "dummy-key", {})

        self.assertEqual(warnings, [])
        self.assertEqual([v["id"] for v in videos], ["good1"])
        self.assertEqual(videos[0]["durationSec"], 605)


if __name__ == "__main__":
    unittest.main()
