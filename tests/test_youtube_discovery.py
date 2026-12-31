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

    def test_is_news_or_promo_video(self):
        self.assertTrue(mod.is_news_or_promo_video("Ending war with empathy - NHK WORLD-JAPAN NEWS"))
        self.assertTrue(mod.is_news_or_promo_video("New Year bonsai #shorts"))
        self.assertTrue(mod.is_news_or_promo_video("Official Trailer | FRONTLINE"))
        self.assertFalse(mod.is_news_or_promo_video("Japanology Plus - Permaculture"))
        self.assertFalse(mod.is_news_or_promo_video("Dresden's patisseries | DW Documentary"))

    def test_resolve_uploads_playlist_id_from_channel_id_and_playlist_id(self):
        self.assertEqual(
            mod.resolve_uploads_playlist_id("key", {"source": "WITNESS", "playlist_id": "PL6698BA1F3CDC7323"}),
            "PL6698BA1F3CDC7323",
        )
        self.assertEqual(
            mod.resolve_uploads_playlist_id("key", {"source": "DW", "channel_id": "UCW39zufHfsuGgpLviKh297Q"}),
            "UUW39zufHfsuGgpLviKh297Q",
        )

    def test_collect_tracks_merges_institutional_and_accent_tracks(self):
        fake_meta = {
            "nhkdoc11111": {
                "id": "nhkdoc11111",
                "status": {"privacyStatus": "public"},
                "snippet": {"title": "Japanology Plus - Sake", "channelId": "chNHK", "channelTitle": "NHK WORLD-JAPAN", "liveBroadcastContent": "none"},
                "contentDetails": {"duration": "PT28M"},
            },
            "nhkdoc22222": {
                "id": "nhkdoc22222",
                "status": {"privacyStatus": "public"},
                "snippet": {"title": "Trails to Oishii Tokyo", "channelId": "chNHK", "channelTitle": "NHK WORLD-JAPAN", "liveBroadcastContent": "none"},
                "contentDetails": {"duration": "PT28M"},
            },
            "nhkdoc33333": {
                "id": "nhkdoc33333",
                "status": {"privacyStatus": "public"},
                "snippet": {"title": "Core Kyoto - Bamboo", "channelId": "chNHK", "channelTitle": "NHK WORLD-JAPAN", "liveBroadcastContent": "none"},
                "contentDetails": {"duration": "PT28M"},
            },
            "nhknews1111": {
                "id": "nhknews1111",
                "status": {"privacyStatus": "public"},
                "snippet": {"title": "Daily briefing - NHK WORLD-JAPAN NEWS", "channelId": "chNHK", "channelTitle": "NHK WORLD-JAPAN", "liveBroadcastContent": "none"},
                "contentDetails": {"duration": "PT10M"},
            },
            "nhkshort111": {
                "id": "nhkshort111",
                "status": {"privacyStatus": "public"},
                "snippet": {"title": "Quick clip", "channelId": "chNHK", "channelTitle": "NHK WORLD-JAPAN", "liveBroadcastContent": "none"},
                "contentDetails": {"duration": "PT1M"},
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
                "snippet": {"title": "Handcrafted Japanese Bow", "channelId": "chC", "channelTitle": "Craft", "liveBroadcastContent": "none"},
                "contentDetails": {"duration": "PT12M"},
            },
            "hnlive11111": {
                "id": "hnlive11111",
                "status": {"privacyStatus": "public"},
                "snippet": {"title": "Live Cam", "channelId": "chD", "channelTitle": "Cam", "liveBroadcastContent": "live"},
                "contentDetails": {"duration": "PT15M"},
            },
        }
        tracks = [
            {
                "name": "NHK",
                "candidates": [
                    {"id": "nhkdoc11111", "source": "NHK", "hnPoints": 0, "fallbackTitle": "Sake"},
                    {"id": "nhkdoc22222", "source": "NHK", "hnPoints": 0, "fallbackTitle": "Oishii"},
                    {"id": "nhkdoc33333", "source": "NHK", "hnPoints": 0, "fallbackTitle": "Kyoto"},
                    {"id": "nhknews1111", "source": "NHK", "hnPoints": 0, "fallbackTitle": "News"},
                    {"id": "nhkshort111", "source": "NHK", "hnPoints": 0, "fallbackTitle": "Short"},
                ],
                "limit": 10,
                "max_per_channel": None,
                "exclude_news": True,
                "min_duration": 300,
            },
            {
                "name": "HN",
                "candidates": [
                    {"id": "hntech11111", "source": "HN", "hnPoints": 900, "fallbackTitle": "Rust"},
                    {"id": "hngood11111", "source": "HN", "hnPoints": 500, "fallbackTitle": "Bow"},
                    {"id": "hnlive11111", "source": "HN", "hnPoints": 400, "fallbackTitle": "Live"},
                ],
                "limit": 5,
                "max_per_channel": 2,
                "exclude_tech": True,
            },
        ]
        videos = mod.collect_tracks(tracks, fake_meta)
        self.assertEqual(
            [v["id"] for v in videos],
            ["nhkdoc11111", "nhkdoc22222", "nhkdoc33333", "hngood11111"],
        )
        self.assertEqual(videos[0]["source"], "NHK")
        self.assertEqual(videos[3]["source"], "HN")

    def test_enrich_chinese_metadata_uses_cache_and_falls_back(self):
        videos = [
            {"id": "cached11111", "title": "Old", "channel": "A", "durationSec": 60, "thumbnail": "u", "source": "DW", "hnPoints": 0, "_desc": ""},
            {"id": "new11111111", "title": "New", "channel": "B", "durationSec": 90, "thumbnail": "u", "source": "ARTE", "hnPoints": 0, "_desc": ""},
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
