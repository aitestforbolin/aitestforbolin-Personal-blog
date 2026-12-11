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

    def test_max_zero_is_discovery_and_default_daily_limit_is_six(self):
        with tempfile.TemporaryDirectory() as folder:
            ex = self.make(folder, max_videos=0, generate=lambda *a: self.fail('discovery must not call API'))
            self.assertEqual(ex.extract({'fingerprint':'x','url':'https://example.org'})['extractStatus'], 'skipped')
            self.assertEqual(self.make(folder).max_videos, 6)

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

class DailyBudgetTests(unittest.TestCase):
    def make(self, folder, now=NOW, **kwargs):
        return yt.YoutubeExtractor(Path(folder)/'cache.json', now, 'fake-key', lambda _: '\"lengthSeconds\":\"960\"',
                                   generate=lambda *args: (dict(VALUE), {'prompt_token_count':10,'candidates_token_count':2}),
                                   clock=lambda:0, sleeper=lambda _:None, **kwargs)

    def test_daily_six_persists_across_processes_and_cache_is_free(self):
        with tempfile.TemporaryDirectory() as folder:
            ex=self.make(folder)
            for n in range(6):
                self.assertEqual(ex.extract({'fingerprint':str(n),'url':'https://example.org'})['extractStatus'], 'ok')
            ex2=self.make(folder, now=NOW+timedelta(minutes=10))
            self.assertTrue(ex2.extract({'fingerprint':'0','url':'https://example.org'})['cacheHit'])
            self.assertEqual(ex2.extract({'fingerprint':'7','url':'https://example.org'})['extractStatus'], 'skipped')
            self.assertEqual(ex2.stats['apiCalls'], 0)
            self.assertEqual(ex2.usage_summary()['videosUsed'], 6)
            ex3=self.make(folder, now=NOW+timedelta(days=1))
            self.assertEqual(ex3.extract({'fingerprint':'7','url':'https://example.org'})['extractStatus'], 'ok')
            self.assertEqual(ex3.usage_summary()['videosUsed'], 1)

    def test_beijing_midnight_not_utc_controls_reset(self):
        with tempfile.TemporaryDirectory() as folder:
            before=datetime(2026,12,10,15,59,tzinfo=timezone.utc)
            ex=self.make(folder, now=before, max_videos=1)
            ex.extract({'fingerprint':'x','url':'https://example.org'})
            ex2=self.make(folder, now=before+timedelta(minutes=2), max_videos=1)
            self.assertEqual(ex2.extract({'fingerprint':'y','url':'https://example.org'})['extractStatus'],'ok')
            self.assertEqual(ex2.usage_summary()['date'],'2026-12-11')

    def test_short_video_filtered_before_quota_or_api(self):
        with tempfile.TemporaryDirectory() as folder:
            ex=self.make(folder, max_videos=1)
            short={'fingerprint':'s','url':'https://example.org','durationSeconds':900}
            long={'fingerprint':'l','url':'https://example.org','durationSeconds':901}
            self.assertEqual(ex.extract(short)['extractStatus'],'skipped')
            self.assertEqual(ex.usage_summary()['videosUsed'],0)
            self.assertEqual(ex.extract(long)['extractStatus'],'ok')
            self.assertEqual(ex.usage_summary()['videosUsed'],1)

    def test_cached_short_video_is_filtered_before_cache_reuse(self):
        with tempfile.TemporaryDirectory() as folder:
            cached=dict(VALUE, durationSeconds=539, cachedAt=NOW.isoformat(), model=yt.MODEL, promptVersion=PROMPT_VERSION)
            (Path(folder)/'cache.json').write_text(json.dumps({'entries':{'short':cached}}))
            ex=self.make(folder)
            result=ex.extract({'fingerprint':'short','url':'https://example.org'})
            self.assertEqual(result['extractStatus'],'skipped')
            self.assertEqual(ex.stats['cacheHits'],0)
            self.assertEqual(ex.stats['apiCalls'],0)
            self.assertEqual(ex.usage_summary()['videosUsed'],0)

    def test_unknown_duration_is_not_mislabeled_short_or_charged(self):
        with tempfile.TemporaryDirectory() as folder:
            ex=self.make(folder)
            ex.fetch_page=lambda _: 'metadata unavailable'
            kept, excluded=packet.inspect_youtube([{'fingerprint':'u','url':'https://example.org'}],ex)
            self.assertEqual(excluded,[])
            self.assertEqual(ex.extract(kept[0])['extractStatus'],'skipped')
            self.assertEqual(ex.stats['apiCalls'],0)
            self.assertEqual(ex.usage_summary()['videosUsed'],0)

    def test_reservation_written_before_request_and_failure_not_retried(self):
        with tempfile.TemporaryDirectory() as folder:
            ex=self.make(folder, max_videos=1)
            def fail(*args):
                saved=json.loads((Path(folder)/'cache.json').read_text())
                self.assertEqual(saved['dailyUsage']['2026-12-10']['videoFingerprints'], ['x'])
                raise TimeoutError()
            ex.generate=fail
            self.assertEqual(ex.extract({'fingerprint':'x','url':'https://example.org'})['extractStatus'],'failed')
            again=self.make(folder, now=NOW+timedelta(minutes=10), max_videos=1)
            self.assertEqual(again.extract({'fingerprint':'x','url':'https://example.org'})['extractStatus'],'skipped')
            self.assertEqual(again.stats['apiCalls'],0)
            self.assertEqual(again.usage_summary()['videosUsed'],1)

    def test_round_robin_no_channel_occupies_all_six_slots(self):
        rows=[{'sourceId':s,'fingerprint':f'{s}{n}'} for s in ['a','b','c'] for n in range(10)]
        result=packet.round_robin(rows,[{'id':s} for s in ['a','b','c']])
        self.assertEqual([x['sourceId'] for x in result[:6]], ['a','b','c','a','b','c'])
        self.assertEqual(len(result),30)

    def test_official_api_duration_batch_and_sanitized_denial(self):
        from io import BytesIO
        import urllib.error
        row={'fingerprint':'x','url':'https://www.youtube.com/watch?v=abcdefghijk'}
        response=BytesIO(b'{"items":[{"id":"abcdefghijk","contentDetails":{"duration":"PT32M3S"}}]}')
        with patch.object(packet.urllib.request,'urlopen',return_value=response) as call:
            values,status=packet.youtube_api_durations([row],'fake-key')
            self.assertEqual(values,{'abcdefghijk':1923})
            self.assertEqual(status['status'],'ok')
            self.assertEqual(packet.urlsplit(call.call_args.args[0].full_url).netloc, 'www.googleapis.com')
            self.assertEqual(packet.parse_qs(packet.urlsplit(call.call_args.args[0].full_url).query)['key'], ['fake-key'])
        error=urllib.error.HTTPError('https://youtube.googleapis.com',403,'Denied',{},BytesIO(b'{"error":{"details":[{"reason":"SERVICE_DISABLED"}]}}'))
        with patch.object(packet.urllib.request,'urlopen',side_effect=error):
            values,status=packet.youtube_api_durations([row],'fake-key')
            self.assertEqual(status['reason'],'SERVICE_DISABLED')
            self.assertNotIn('fake-key',json.dumps(status))

    def test_public_duration_meta_and_embed_fallback(self):
        self.assertEqual(yt.duration_from_html('<meta content="PT1H2M3S" itemprop="duration">'),3723)
        with tempfile.TemporaryDirectory() as folder:
            ex=self.make(folder)
            requested=[]
            def fetch(url):
                requested.append(url)
                return 'title only' if '/watch?' in url else '<meta itemprop="duration" content="PT32M3S">'
            ex.fetch_page=fetch
            result=ex.inspect_duration({'fingerprint':'x','url':'https://www.youtube.com/watch?v=abcdefghijk'})
            self.assertEqual(result['durationSeconds'],1923)
            self.assertEqual(result['durationSource'],'embed')
            self.assertEqual(len(requested),2)
            self.assertEqual(ex.stats['apiCalls'],0)

    def test_sdk_request_has_offsets_single_attempt_and_no_continuation(self):
        from types import SimpleNamespace
        from google import genai
        response=SimpleNamespace(candidates=[SimpleNamespace(finish_reason='STOP')], usage_metadata=None,
                                 text=json.dumps(VALUE))
        with patch.object(genai,'Client') as client:
            client.return_value.__enter__.return_value.models.generate_content.return_value=response
            value,usage,debug=yt.YoutubeExtractor._generate('https://www.youtube.com/watch?v=abcdefghijk',961,1923,'fake-key')
            config=client.call_args.kwargs['http_options']
            self.assertEqual(config.retry_options.attempts,1)
            request=client.return_value.__enter__.return_value.models.generate_content.call_args.kwargs
            self.assertFalse(request['config'].automatic_continuation)
            metadata=request['contents'][0].parts[0].video_metadata
            self.assertEqual(metadata.start_offset,'961s')
            self.assertEqual(metadata.end_offset,'1923s')
            self.assertEqual(value,VALUE)

class DiagnosticTests(unittest.TestCase):
    def test_timestamp_error_is_specific_and_preserved_in_cache(self):
        with tempfile.TemporaryDirectory() as folder:
            ex=yt.YoutubeExtractor(Path(folder)/'cache.json', NOW, 'fake-key', lambda _: '\"lengthSeconds\":\"960\"',
                generate=lambda *a:(dict(VALUE, outline=['bad prefix']), {'prompt_token_count':10}, {'finishReasons':['STOP']}))
            result=ex.extract({'fingerprint':'bad','url':'https://example.org'})
            saved=json.loads((Path(folder)/'cache.json').read_text())['entries']['bad']['segments'][0]
            self.assertIn('outline[0]',saved['validationErrors'][0])
            self.assertEqual(saved['rawExtraction']['outline'],['bad prefix'])
            self.assertEqual(saved['finishReasons'],['STOP'])
            self.assertEqual(result['extractStatus'],'failed')
            self.assertNotIn('rawExtraction',result)

    def test_out_of_slice_and_invalid_json_are_distinct(self):
        errors=yt.validation_errors(VALUE,600,1200)
        self.assertTrue(any('outside slice' in x for x in errors))
        self.assertEqual(yt.validation_errors(None,0,600), ['response is not a JSON object'])

class RetryControlTests(unittest.TestCase):
    def extractor(self, folder, **kwargs):
        return yt.YoutubeExtractor(Path(folder)/'cache.json', NOW, 'fake-key', lambda _: '\"lengthSeconds\":\"960\"',
                                   clock=lambda:0, sleeper=lambda _:None, **kwargs)

    def test_metadata_pending_retries_only_missing_ids(self):
        rows=[{'fingerprint':v,'sourceId':'x','title':v,'url':'https://www.youtube.com/watch?v='+v} for v in ['abcdefghijk','12345678901']]
        answers=[({'abcdefghijk':960},{'status':'ok','videoStates':{'abcdefghijk':'ready','12345678901':'duration_pending'}}),
                 ({},{'status':'ok','videoStates':{'12345678901':'processing'}}),
                 ({'12345678901':1800},{'status':'ok','videoStates':{'12345678901':'ready'}})]
        with tempfile.TemporaryDirectory() as folder, patch.object(packet,'youtube_api_durations',side_effect=answers) as call:
            ex=self.extractor(folder)
            pauses=[]
            kept,excluded=packet.inspect_youtube(rows,ex,'fake-key',sleeper=pauses.append)
            self.assertEqual(pauses,[30,60])
            self.assertEqual([len(c.args[0]) for c in call.call_args_list],[2,1,1])
            self.assertEqual([x['durationSeconds'] for x in kept],[960,1800])
            self.assertEqual(excluded,[])
            self.assertEqual(ex.stats['apiCalls'],0)

    def test_live_is_deferred_then_ready_on_next_run(self):
        row={'fingerprint':'live','sourceId':'x','title':'live','url':'https://www.youtube.com/watch?v=abcdefghijk'}
        with tempfile.TemporaryDirectory() as folder:
            ex=self.extractor(folder,generate=lambda *a:self.fail('live must not call model'))
            with patch.object(packet,'youtube_api_durations',return_value=({}, {'status':'ok','videoStates':{'abcdefghijk':'live'}})) as call:
                kept,_=packet.inspect_youtube([row],ex,'fake-key',sleeper=lambda _:self.fail('do not wait for a live broadcast'))
                result=ex.extract(kept[0])
                self.assertEqual(result['extractStatus'],'skipped')
                self.assertTrue(result['metadataRetryable'])
                self.assertEqual(call.call_count,1)
                self.assertEqual(ex.usage_summary()['videosUsed'],0)
            again=self.extractor(folder,generate=lambda *a:(dict(VALUE),{}))
            with patch.object(packet,'youtube_api_durations',return_value=({'abcdefghijk':960},{'status':'ok','videoStates':{'abcdefghijk':'ready'}})):
                kept,_=packet.inspect_youtube([row],again,'fake-key')
                self.assertEqual(again.extract(kept[0])['extractStatus'],'ok')

    def test_known_live_state_overrides_a_numeric_duration(self):
        with tempfile.TemporaryDirectory() as folder:
            ex=self.extractor(folder,generate=lambda *a:self.fail('still live'))
            result=ex.extract({'fingerprint':'live','url':'https://www.youtube.com/watch?v=abcdefghijk',
                               'metadataState':'live','durationSeconds':1800})
            self.assertEqual(result['extractStatus'],'skipped')
            self.assertTrue(result['metadataRetryable'])
            self.assertEqual(ex.usage_summary()['videosUsed'],0)

    def test_metadata_retries_obey_deadline_and_auth_errors(self):
        row={'fingerprint':'p','sourceId':'x','title':'p','url':'https://www.youtube.com/watch?v=abcdefghijk'}
        with tempfile.TemporaryDirectory() as folder:
            ex=self.extractor(folder,deadline=20)
            with patch.object(packet,'youtube_api_durations',return_value=({}, {'status':'ok','videoStates':{'abcdefghijk':'duration_pending'}})) as call:
                packet.inspect_youtube([row],ex,'fake-key',sleeper=lambda _:self.fail('deadline'))
                self.assertEqual(call.call_count,1)
            ex.entries.clear()
            with patch.object(packet,'youtube_api_durations',return_value=({}, {'status':'failed','httpStatus':403})) as call:
                packet.inspect_youtube([row],ex,'fake-key',sleeper=lambda _:self.fail('auth error'))
                self.assertEqual(call.call_count,1)

    def test_manual_failed_retry_preserves_daily_counter(self):
        row={'fingerprint':'x','url':'https://www.youtube.com/watch?v=abcdefghijk'}
        with tempfile.TemporaryDirectory() as folder:
            ex=self.extractor(folder,max_videos=1,generate=lambda *a:(dict(VALUE,outline=['bad']),{'prompt_token_count':10}))
            self.assertEqual(ex.extract(row)['extractStatus'],'failed')
            retry=self.extractor(folder,max_videos=1,retry_failed=True,retry_video_ids={'abcdefghijk'},
                                 generate=lambda *a:(dict(VALUE),{'prompt_token_count':10}))
            self.assertEqual(retry.extract(row)['extractStatus'],'ok')
            self.assertEqual(retry.stats['manualRetryVideos'],1)
            self.assertEqual(retry.stats['retryApiCalls'],1)
            self.assertEqual(retry.usage_summary()['videosUsed'],1)
            self.assertEqual(retry.usage_summary()['requestsIssued'],2)
            self.assertEqual(retry.usage_summary()['promptTokens'],20)

    def test_manual_retry_only_missing_partial_slices(self):
        row={'fingerprint':'x','url':'https://www.youtube.com/watch?v=abcdefghijk','durationSeconds':1923}
        initial=dict(VALUE, model=yt.MODEL,promptVersion=PROMPT_VERSION,cachedAt=NOW.isoformat(),durationSeconds=1923,
                     extractStatus='partial',extractError='missing second slice',
                     segments=[{'start':0,'end':961,'extraction':dict(VALUE)}, {'start':961,'end':1923,'errorType':'ValueError'}])
        with tempfile.TemporaryDirectory() as folder:
            (Path(folder)/'cache.json').write_text(json.dumps({'entries':{'x':initial}}))
            calls=[]
            def generate(url,start,end,key):
                calls.append((start,end))
                return dict(VALUE,outline=['[16:01] 作者判断'],evidence=[],timestamps=['16:01 - 作者判断']),{}
            ex=self.extractor(folder,retry_failed=True,retry_video_ids={'abcdefghijk'},generate=generate)
            self.assertEqual(ex.extract(row)['extractStatus'],'ok')
            self.assertEqual(calls,[(961,1923)])
            self.assertEqual(ex.entries['x']['segments'][0],initial['segments'][0])

    def test_manual_flag_never_discards_success_or_bypasses_short_filter(self):
        with tempfile.TemporaryDirectory() as folder:
            initial=dict(VALUE,model=yt.MODEL,promptVersion=PROMPT_VERSION,cachedAt=NOW.isoformat(),durationSeconds=960)
            (Path(folder)/'cache.json').write_text(json.dumps({'entries':{'ok':initial}}))
            ex=self.extractor(folder,retry_failed=True,generate=lambda *a:self.fail('success cache must survive'))
            self.assertTrue(ex.extract({'fingerprint':'ok','url':'https://www.youtube.com/watch?v=abcdefghijk'})['cacheHit'])
            self.assertEqual(ex.extract({'fingerprint':'short','url':'https://www.youtube.com/watch?v=12345678901','durationSeconds':900})['extractStatus'],'skipped')
            self.assertEqual(ex.stats['apiCalls'],0)

    def test_targeted_manual_run_does_not_call_other_videos_or_reset_full_quota(self):
        with tempfile.TemporaryDirectory() as folder:
            (Path(folder)/'cache.json').write_text(json.dumps({'entries':{},'dailyUsage':{'2026-12-10':{
                'videoFingerprints':['old'],'requestsIssued':1,'promptTokens':0,'outputTokens':0}}}))
            ex=self.extractor(folder,max_videos=1,retry_failed=True,retry_video_ids={'abcdefghijk'},generate=lambda *a:self.fail('full quota'))
            self.assertEqual(ex.extract({'fingerprint':'other','url':'https://www.youtube.com/watch?v=12345678901'})['extractStatus'],'skipped')
            self.assertEqual(ex.extract({'fingerprint':'new','url':'https://www.youtube.com/watch?v=abcdefghijk'})['extractStatus'],'skipped')
            self.assertEqual(ex.usage_summary()['videosUsed'],1)
            self.assertEqual(ex.stats['apiCalls'],0)

if __name__ == '__main__':
    unittest.main()
