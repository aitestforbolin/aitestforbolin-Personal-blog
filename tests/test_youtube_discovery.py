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

    def test_is_hn_tech_video(self):
        self.assertTrue(mod.is_hn_tech_video("Linux in the Land of LLMs", "TechConf"))
        self.assertTrue(mod.is_hn_tech_video("TypeScript types can run DOOM", "Michigan TypeScript"))
        self.assertFalse(mod.is_hn_tech_video("Why aren't mammals green?", "MinuteEarth"))
        self.assertFalse(mod.is_hn_tech_video("Leonard Bernstein - What is a Melody?", "Archive"))

    def test_collect_videos_merges_tksst_and_non_cs_hn_without_duration_limit(self):
        tksst = [
            {"id": "tkshort1111", "source": "TKSST", "hnPoints": 0, "fallbackTitle": "Short"},
            {"id": "tklong11111", "source": "TKSST", "hnPoints": 0, "fallbackTitle": "Long"},
            {"id": "tkthird1111", "source": "TKSST", "hnPoints": 0, "fallbackTitle": "Third same ch"},
        ]
        hn = [
            {"id": "hntech11111", "source": "HN", "hnPoints": 900, "fallbackTitle": "Rust compiler internals"},
            {"id": "hngood11111", "source": "HN", "hnPoints": 500, "fallbackTitle": "Volcano lava fountain"},
            {"id": "hnlive11111", "source": "HN", "hnPoints": 400, "fallbackTitle": "Live"},
        ]
        fake_meta = {
            "tkshort1111": {
                "id": "tkshort1111",
                "status": {"privacyStatus": "public"},
                "snippet": {"title": "Baby Okapi", "channelId": "chA", "channelTitle": "Zoo", "liveBroadcastContent": "none"},
                "contentDetails": {"duration": "PT40S"},
            },
            "tklong11111": {
                "id": "tklong11111",
                "status": {"privacyStatus": "public"},
                "snippet": {"title": "Antarctica Sun", "channelId": "chA", "channelTitle": "Zoo", "liveBroadcastContent": "none"},
                "contentDetails": {"duration": "PT1H20M"},
            },
            "tkthird1111": {
                "id": "tkthird1111",
                "status": {"privacyStatus": "public"},
                "snippet": {"title": "Third", "channelId": "chA", "channelTitle": "Zoo", "liveBroadcastContent": "none"},
                "contentDetails": {"duration": "PT10M"},
            },
            "hntech11111": {
                "id": "hntech11111",
                "status": {"privacyStatus": "public"},
                "snippet": {"title": "Rust compiler internals", "channelId": "chB", "channelTitle": "CodeConf", "liveBroadcastContent": "none"},
                "contentDetails": {"duration": "PT25M"},
            },
            "hngood11111": {
                "id": "hngood11111",
                "status": {"privacyStatus": "public"},
                "snippet": {"title": "Kilauea volcano lava fountain", "channelId": "chC", "channelTitle": "Island News", "liveBroadcastContent": "none"},
                "contentDetails": {"duration": "PT5M"},
            },
            "hnlive11111": {
                "id": "hnlive11111",
                "status": {"privacyStatus": "public"},
                "snippet": {"title": "Live Cam", "channelId": "chD", "channelTitle": "Cam", "liveBroadcastContent": "live"},
                "contentDetails": {"duration": "PT15M"},
            },
        }
        videos = mod.collect_videos(tksst, hn, fake_meta, max_per_channel=2)
        self.assertEqual([v["id"] for v in videos], ["tkshort1111", "tklong11111", "hngood11111"])
        self.assertEqual(videos[0]["source"], "TKSST")
        self.assertEqual(videos[2]["source"], "HN")

    def test_enrich_chinese_metadata_uses_cache_and_falls_back(self):
        videos = [
            {"id": "cached11111", "title": "Old", "channel": "A", "durationSec": 60, "thumbnail": "u", "source": "HN", "hnPoints": 200, "_desc": ""},
            {"id": "new11111111", "title": "New", "channel": "B", "durationSec": 90, "thumbnail": "u", "source": "TKSST", "hnPoints": 0, "_desc": ""},
        ]
        cache = {"cached11111": ("旧中文标题", "旧中文看点")}
        with patch.object(mod, "translate_batch_gemini", return_value=({"new11111111": ("新中文标题", "新中文看点")}, {})) as mock_fn:
            out = mod.enrich_chinese_metadata(videos, cache, "dummy-gemini-key")

        self.assertEqual(mock_fn.call_count, 1)
        self.assertEqual(len(mock_fn.call_args[0][1]), 1)
        self.assertEqual(out[0]["titleZh"], "旧中文标题")
        self.assertEqual(out[1]["titleZh"], "新中文标题")
        self.assertNotIn("_desc", out[0])


if __name__ == "__main__":
    unittest.main()
