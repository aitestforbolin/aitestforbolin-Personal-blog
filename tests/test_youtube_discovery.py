import unittest
from unittest.mock import patch

from scripts import update_youtube_discovery as mod


class YoutubeDiscoveryTests(unittest.TestCase):
    def test_parse_iso8601_duration(self):
        self.assertEqual(mod.parse_iso8601_duration("PT45S"), 45)
        self.assertEqual(mod.parse_iso8601_duration("PT2M35S"), 155)
        self.assertEqual(mod.parse_iso8601_duration("PT30M"), 1800)
        self.assertIsNone(mod.parse_iso8601_duration(""))

    def test_channel_to_uploads_playlist(self):
        self.assertEqual(
            mod.channel_to_uploads_playlist("UCT5C7yaO3RVuOgwP8JVAujQ"),
            "UUT5C7yaO3RVuOgwP8JVAujQ",
        )

    def test_collect_videos_filters_duration_and_live(self):
        config = {
            "minDurationSec": 150,
            "maxDurationSec": 1800,
            "perChannel": 5,
            "channels": [{"name": "TestCh", "channelId": "UCT5C7yaO3RVuOgwP8JVAujQ"}],
        }
        fake_meta = {
            "short1": {
                "id": "short1",
                "status": {"privacyStatus": "public"},
                "snippet": {"title": "Short", "liveBroadcastContent": "none"},
                "contentDetails": {"duration": "PT55S"},
            },
            "good1": {
                "id": "good1",
                "status": {"privacyStatus": "public"},
                "snippet": {"title": "Good 3m", "liveBroadcastContent": "none"},
                "contentDetails": {"duration": "PT3M10S"},
            },
            "long1": {
                "id": "long1",
                "status": {"privacyStatus": "public"},
                "snippet": {"title": "Too long", "liveBroadcastContent": "none"},
                "contentDetails": {"duration": "PT45M"},
            },
            "live1": {
                "id": "live1",
                "status": {"privacyStatus": "public"},
                "snippet": {"title": "Live", "liveBroadcastContent": "live"},
                "contentDetails": {"duration": "PT15M"},
            },
        }
        with patch.object(mod, "fetch_channel_video_ids", return_value=["short1", "good1", "long1", "live1"]), \
             patch.object(mod, "fetch_videos_meta", return_value=fake_meta):
            videos = mod.collect_videos(config, "dummy-key")

        self.assertEqual([v["id"] for v in videos], ["good1"])
        self.assertEqual(videos[0]["durationSec"], 190)


if __name__ == "__main__":
    unittest.main()
