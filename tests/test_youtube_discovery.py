import unittest
from unittest.mock import patch

from scripts import update_youtube_discovery as mod


class YoutubeDiscoveryTests(unittest.TestCase):
    def test_parse_iso8601_duration(self):
        self.assertEqual(mod.parse_iso8601_duration("PT45S"), 45)
        self.assertEqual(mod.parse_iso8601_duration("PT2M35S"), 155)
        self.assertEqual(mod.parse_iso8601_duration("PT1H30M"), 5400)
        self.assertIsNone(mod.parse_iso8601_duration(""))

    def test_extract_youtube_video_id(self):
        self.assertEqual(
            mod.extract_youtube_video_id("https://www.youtube.com/watch?v=1Lka-hNXP74&t=12s"),
            "1Lka-hNXP74",
        )
        self.assertEqual(
            mod.extract_youtube_video_id("https://youtu.be/rytQgMhjh5I?si=abc"),
            "rytQgMhjh5I",
        )
        self.assertEqual(
            mod.extract_youtube_video_id("https://m.youtube.com/shorts/A2WoI4e50XU"),
            "A2WoI4e50XU",
        )
        self.assertIsNone(mod.extract_youtube_video_id("https://example.com/watch?v=1Lka-hNXP74"))
        self.assertIsNone(mod.extract_youtube_video_id("https://www.youtube.com/channel/UC123"))

    def test_collect_videos_drops_duration_limit_and_caps_channel(self):
        candidates = [
            {"id": "short111111", "hnPoints": 500, "hnTitle": "Short"},
            {"id": "long1111111", "hnPoints": 400, "hnTitle": "Long"},
            {"id": "third111111", "hnPoints": 300, "hnTitle": "Third from same ch"},
            {"id": "live1111111", "hnPoints": 200, "hnTitle": "Live"},
            {"id": "priv1111111", "hnPoints": 150, "hnTitle": "Private"},
        ]
        fake_meta = {
            "short111111": {
                "id": "short111111",
                "status": {"privacyStatus": "public"},
                "snippet": {"title": "Short Clip", "channelId": "chA", "channelTitle": "Ch A", "liveBroadcastContent": "none"},
                "contentDetails": {"duration": "PT40S"},
            },
            "long1111111": {
                "id": "long1111111",
                "status": {"privacyStatus": "public"},
                "snippet": {"title": "Long Doc", "channelId": "chA", "channelTitle": "Ch A", "liveBroadcastContent": "none"},
                "contentDetails": {"duration": "PT1H20M"},
            },
            "third111111": {
                "id": "third111111",
                "status": {"privacyStatus": "public"},
                "snippet": {"title": "Third", "channelId": "chA", "channelTitle": "Ch A", "liveBroadcastContent": "none"},
                "contentDetails": {"duration": "PT10M"},
            },
            "live1111111": {
                "id": "live1111111",
                "status": {"privacyStatus": "public"},
                "snippet": {"title": "Live", "channelId": "chB", "channelTitle": "Ch B", "liveBroadcastContent": "live"},
                "contentDetails": {"duration": "PT15M"},
            },
            "priv1111111": {
                "id": "priv1111111",
                "status": {"privacyStatus": "private"},
                "snippet": {"title": "Private", "channelId": "chC", "channelTitle": "Ch C", "liveBroadcastContent": "none"},
                "contentDetails": {"duration": "PT10M"},
            },
        }
        videos = mod.collect_videos(candidates, fake_meta, max_per_channel=2)
        self.assertEqual([v["id"] for v in videos], ["short111111", "long1111111"])
        self.assertEqual(videos[0]["durationSec"], 40)
        self.assertEqual(videos[1]["durationSec"], 4800)

    def test_enrich_chinese_metadata_uses_cache_and_falls_back(self):
        videos = [
            {"id": "cached11111", "title": "Old", "channel": "A", "durationSec": 60, "thumbnail": "u", "hnPoints": 200, "_desc": ""},
            {"id": "new11111111", "title": "New", "channel": "B", "durationSec": 90, "thumbnail": "u", "hnPoints": 150, "_desc": ""},
        ]
        cache = {"cached11111": ("旧中文标题", "旧中文看点")}
        with patch.object(mod, "translate_batch_gemini", return_value={"new11111111": ("新中文标题", "新中文看点")}) as mock_fn:
            out = mod.enrich_chinese_metadata(videos, cache, "dummy-gemini-key")

        self.assertEqual(mock_fn.call_count, 1)
        self.assertEqual(len(mock_fn.call_args[0][1]), 1)
        self.assertEqual(out[0]["titleZh"], "旧中文标题")
        self.assertEqual(out[1]["titleZh"], "新中文标题")
        self.assertNotIn("_desc", out[0])


if __name__ == "__main__":
    unittest.main()
