# 用途：离线验证24小时边界、观点缓存、限流与正文回退，禁止测试触发真实API。
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import build_roundtable_packet as packet
import roundtable_youtube as yt
from roundtable_youtube_prompt import PROMPT_VERSION

NOW = datetime(2026, 12, 10, 8, tzinfo=timezone.utc)
META = {'id': 'test', 'name': '测试'}
VALUE = {'extractStatus': 'ok', 'extractError': '', 'outline': ['[00:00] 作者认为A导致B'],
         'evidence': ['[00:01] 【作者引用，未独立核实】例子'], 'timestamps': ['00:00 - 作者认为A导致B']}


class PacketTests(unittest.TestCase):
    def test_exact_24_hour_window_and_future(self):
        self.assertTrue(packet.in_window((NOW-timedelta(hours=24)).isoformat(), NOW))
        self.assertFalse(packet.in_window((NOW-timedelta(hours=24, seconds=1)).isoformat(), NOW))
        self.assertFalse(packet.in_window((NOW+timedelta(seconds=1)).isoformat(), NOW))
        self.assertFalse(packet.in_window('2026-12-10', NOW))

    def test_atom_uses_published_not_updated(self):
        xml = b'''<feed xmlns="http://www.w3.org/2005/Atom" xmlns:yt="http://www.youtube.com/xml/schemas/2015"><entry><yt:videoId>abcdefghijk</yt:videoId><title>old</title><published>2026-12-01T00:00:00Z</published><updated>2026-12-10T07:00:00Z</updated></entry><entry><yt:videoId>12345678901</yt:videoId><title>new</title><published>2026-12-10T07:00:00Z</published></entry></feed>'''
        rows = packet.parse_youtube_atom(xml, META, NOW)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]['title'], 'new')
        self.assertEqual(rows[0]['sourceRole'], 'opinion_only')

    def test_ledger_topics_unique_by_episode_and_topic(self):
        row = {'episodeId': 'a', 'topic': '债务', 'coveredAt': NOW.isoformat()}
        ledger = packet.prune_ledger({'coveredTopics': [row, row, dict(row, episodeId='b')]}, NOW)
        self.assertEqual(len(ledger['coveredTopics']), 2)

    def test_no_editorial_title_merging_or_ranking(self):
        rows = [{'fingerprint': str(i), 'titleHash': 'same', 'slotAffinity': 'morning'} for i in range(60)]
        self.assertEqual(packet.fresh_candidates(rows + rows, {}), rows)

    def test_excerpt_is_direct_text_and_summary_preserved(self):
        row = {'url': 'https://example.org', 'summary': '原摘要'}
        with patch.object(packet, 'fetch_bytes', return_value=b'html'), patch('trafilatura.extract', return_value='原文'*1000):
            self.assertEqual(len(packet.enrich_rss(row)['contentExcerpt']), 1500)
        with patch.object(packet, 'fetch_bytes', side_effect=TimeoutError):
            self.assertEqual(packet.enrich_rss(row)['contentExcerpt'], '')
            self.assertEqual(row['summary'], '原摘要')


class YoutubeTests(unittest.TestCase):
    def make(self, folder, **kwargs):
        return yt.YoutubeExtractor(Path(folder)/'cache.json', NOW, 'fake-key', lambda _: '"lengthSeconds":"1923"', **kwargs)

    def test_balanced_slices_and_absolute_time_validation(self):
        windows = yt.plan_segments(1923)
        self.assertEqual(windows, [(0, 961), (961, 1923)])
        self.assertTrue(all(900 <= end-start <= 1200 for start,end in windows))
        self.assertFalse(yt.validate(VALUE, 961, 1923))

    def test_cache_hit_and_ten_day_expiry(self):
        with tempfile.TemporaryDirectory() as folder:
            p = Path(folder)/'cache.json'
            entry = dict(VALUE, cachedAt=NOW.isoformat(), model=yt.MODEL, promptVersion=PROMPT_VERSION)
            p.write_text(json.dumps({'entries': {'x': entry, 'expired': dict(entry, cachedAt=(NOW-timedelta(days=11)).isoformat())}}))
            ex = self.make(folder, generate=lambda *a: self.fail('cached video must not call API'))
            self.assertTrue(ex.extract({'fingerprint':'x','url':'https://example.org'})['cacheHit'])
            self.assertNotIn('expired', ex.entries)

    def test_max_zero_is_explicit_discovery_and_default_is_unlimited(self):
        with tempfile.TemporaryDirectory() as folder:
            ex = self.make(folder, max_videos=0, generate=lambda *a: self.fail('discovery must not call API'))
            self.assertEqual(ex.extract({'fingerprint':'x','url':'https://example.org'})['extractStatus'], 'skipped')
            self.assertIsNone(self.make(folder).max_videos)

    def test_rate_pause_persist_and_cache_reuse(self):
        def generate(url, start, end, key):
            value = dict(VALUE, outline=[f'[{start//60:02d}:{start%60:02d}] 作者认为A导致B'],
                         evidence=[], timestamps=[f'{start//60:02d}:{start%60:02d} - 作者认为A导致B'])
            return value, {'prompt_token_count':10, 'candidates_token_count':2}
        with tempfile.TemporaryDirectory() as folder:
            pauses = []
            ex = self.make(folder, generate=generate, sleeper=pauses.append, clock=lambda: 0)
            row = {'fingerprint':'x', 'url':'https://example.org'}
            self.assertEqual(ex.extract(row)['extractStatus'], 'ok')
            self.assertEqual(pauses, [65])
            self.assertEqual(ex.stats['apiCalls'], 2)
            self.assertEqual(ex.stats['promptTokens'], 20)
            self.assertTrue(ex.extract(row)['cacheHit'])
            self.assertEqual(ex.stats['apiCalls'], 2)

    def test_429_stops_all_further_requests_without_retry(self):
        class QuotaError(Exception):
            code = 429
        calls=[]
        def generate(*args):
            calls.append(1)
            raise QuotaError()
        with tempfile.TemporaryDirectory() as folder:
            ex=self.make(folder, generate=generate)
            self.assertEqual(ex.extract({'fingerprint':'x','url':'https://example.org'})['extractStatus'], 'failed')
            self.assertEqual(ex.extract({'fingerprint':'y','url':'https://example.org'})['extractStatus'], 'skipped')
            self.assertEqual(len(calls), 1)
            self.assertTrue((Path(folder)/'cache.json').exists())

    def test_time_budget_stops_without_api(self):
        with tempfile.TemporaryDirectory() as folder:
            ex=self.make(folder, deadline=100, clock=lambda:0, generate=lambda *a:self.fail('deadline'))
            result=ex.extract({'fingerprint':'x','url':'https://example.org'})
            self.assertEqual(result['extractStatus'], 'skipped')
            self.assertTrue(ex.stop_reason)
            self.assertEqual(ex.stats['apiCalls'], 0)

    def test_duration_metadata_fallback_and_no_guess(self):
        self.assertEqual(yt.duration_from_html('{"duration":"PT1H2M3S"}'), 3723)
        with self.assertRaises(ValueError):
            yt.duration_from_html('title only')

if __name__ == '__main__':
    unittest.main()
