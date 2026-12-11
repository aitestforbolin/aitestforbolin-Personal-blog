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


URL = 'https://www.youtube.com/watch?v=abcdefghijk'
TOKENS = {'prompt_token_count': 5000, 'candidates_token_count': 300, 'thoughts_token_count': 200,
          'total_token_count': 5500, 'service_tier': 'flex'}


def row(fp='x', **kw):
    return {'fingerprint': fp, 'sourceId': 'test', 'sourceType': 'seed_youtube', 'title': fp,
            'url': URL, 'durationSeconds': 5045, 'metadataState': 'ready',
            'liveBroadcastContent': 'none', 'liveStreamingDetails': {'actualEndTime': NOW.isoformat()}, **kw}


class PaidExtractionTests(unittest.TestCase):
    def make(self, folder, **kw):
        return yt.YoutubeExtractor(Path(folder)/'cache.json', NOW, 'fake-key',
            clock=lambda: 0, sleeper=kw.pop('sleeper', lambda _: None),
            generate=kw.pop('generate', lambda *a, **k: (dict(VALUE), dict(TOKENS), {})), **kw)

    def test_full_84_minutes_and_exact_150_boundary(self):
        self.assertEqual(yt.plan_segments(5045), [(0,5045)])
        self.assertEqual(yt.plan_segments(9000), [(0,9000)])
        self.assertEqual(yt.plan_segments(9001), [(0,4500),(4500,9001)])
        with tempfile.TemporaryDirectory() as f:
            calls=[]
            def generate(*args, **kw):
                calls.append((args,kw))
                return dict(VALUE), dict(TOKENS), {}
            ex=self.make(f,generate=generate)
            self.assertEqual(ex.extract(row())['extractStatus'],'ok')
            self.assertEqual(len(calls),1)
            self.assertFalse(calls[0][1]['clipped'])
            self.assertEqual(ex.stats['total_token_count'],5500)  # includes thinking, not input+output only

    def test_very_long_video_fails_closed_if_second_half_missing(self):
        with tempfile.TemporaryDirectory() as f:
            calls=[]
            def generate(url,start,end,key,**kw):
                calls.append((start,end,kw['clipped']))
                if start:
                    return yt.empty('failed','无法读取后半段'), dict(TOKENS), {}
                return dict(VALUE),dict(TOKENS),{}
            ex=self.make(f,generate=generate)
            result=ex.extract(row(durationSeconds=10000))
            self.assertEqual(calls,[(0,5000,True),(5000,10000,True)])
            self.assertEqual(result['extractStatus'],'failed')
            self.assertEqual(result['outline'],[])
            self.assertIn('后半段',result['extractError'])

    def test_two_retry_limit_and_standard_final_attempt(self):
        class Busy(Exception): code=503
        with tempfile.TemporaryDirectory() as f:
            tiers=[]; pauses=[]
            def generate(*a,**kw):
                tiers.append(kw['tier'])
                if len(tiers)<3: raise Busy()
                return dict(VALUE),dict(TOKENS,service_tier='standard'),{}
            ex=self.make(f,generate=generate,sleeper=pauses.append)
            result=ex.extract(row())
            self.assertEqual(result['extractStatus'],'ok')
            self.assertEqual(tiers,['flex','flex','standard'])
            self.assertEqual(pauses,[15,30])
            self.assertEqual(ex.stats['apiCalls'],3)
            self.assertEqual(ex.stats['retryApiCalls'],2)
            self.assertEqual(result['service_tier'],['standard'])
            self.assertEqual(ex.stats['unknownUsageCalls'],2)

    def test_continuous_429_is_bounded_and_next_video_not_blocked(self):
        class Busy(Exception): code=429
        with tempfile.TemporaryDirectory() as f:
            def fail(*a,**kw): raise Busy()
            ex=self.make(f,generate=fail)
            self.assertEqual(ex.extract(row())['extractStatus'],'failed')
            self.assertEqual(ex.stats['apiCalls'],3)
            self.assertEqual(ex.extract(row('y'))['extractStatus'],'failed')
            self.assertEqual(ex.stats['apiCalls'],6)
            self.assertEqual(ex.usage_summary()['videosUsed'],2)

    def test_audio_silently_ignored_falls_back_and_counts_both_responses(self):
        with tempfile.TemporaryDirectory() as f:
            modes=[]
            def generate(*a,**kw):
                modes.append(kw['mode'])
                return dict(VALUE),dict(TOKENS,prompt_token_count=50,total_token_count=550) if kw['mode']!='low_fps' else dict(TOKENS),{}
            ex=self.make(f,generate=generate)
            result=ex.extract(row())
            self.assertEqual(modes,['transcript','audio_only','low_fps'])
            self.assertEqual(result['mode_used'],['low_fps'])
            self.assertEqual(ex.entries['x']['modes_attempted'],['transcript','audio_only','low_fps'])
            self.assertEqual(ex.stats['mode_used'],{'low_fps':1})
            self.assertEqual(result['total_token_count'],6600)
            self.assertEqual(ex.stats['promptTokens'],5100)
            self.assertEqual(ex.entries['x']['calls'][0]['fallbackReason'],'transcript_prompt_tokens_below_1000')
            self.assertEqual(ex.usage_summary()['videosUsed'],1)

    def test_explicit_audio_unsupported_falls_back_but_other_400_does_not(self):
        class BadRequest(Exception): code=400
        with tempfile.TemporaryDirectory() as f:
            modes=[]
            def generate(*a,**kw):
                modes.append(kw['mode'])
                if kw['mode']!='low_fps': raise BadRequest('contentLayers unsupported')
                return dict(VALUE),dict(TOKENS),{}
            ex=self.make(f,generate=generate)
            self.assertEqual(ex.extract(row())['extractStatus'],'ok')
            self.assertEqual(modes,['transcript','audio_only','low_fps'])
            ex.generate=lambda *a,**k: (_ for _ in ()).throw(BadRequest('video URL cannot be fetched'))
            self.assertEqual(ex.extract(row('y'))['extractStatus'],'failed')
            self.assertEqual(ex.stats['apiCalls'],4)

    def test_sdk_without_audio_field_is_detected_without_probe_http(self):
        from google.genai import types
        with tempfile.TemporaryDirectory() as f:
            calls=[]
            def generate(*a,**kw):
                calls.append(kw['mode']); return dict(VALUE),dict(TOKENS),{}
            ex=self.make(f,generate=generate)
            with patch.dict(types.VideoMetadata.model_fields,{},clear=True):
                self.assertEqual(ex.extract(row())['extractStatus'],'ok')
            self.assertEqual(calls,['low_fps'])
            self.assertEqual(ex.stats['apiCalls'],1)

    def test_metadata_failure_and_live_never_poison_retry_cache(self):
        with tempfile.TemporaryDirectory() as f:
            ex=self.make(f)
            for state in ('live','upcoming','processing','duration_pending','unavailable'):
                result=ex.extract(row(state,metadataState=state,durationSeconds=None))
                self.assertEqual(result['extractStatus'],'skipped')
                self.assertTrue(result['metadataRetryable'])
                self.assertNotIn(state,ex.entries)
            self.assertEqual(ex.usage_summary()['videosUsed'],0)
            self.assertEqual(ex.stats['apiCalls'],0)
            self.assertEqual(ex.extract(row('processing'))['extractStatus'],'ok')

    def test_success_cache_and_daily_quota_survive_reruns(self):
        with tempfile.TemporaryDirectory() as f:
            ex=self.make(f)
            for i in range(6): self.assertEqual(ex.extract(row(str(i)))['extractStatus'],'ok')
            again=self.make(f)
            self.assertTrue(again.extract(row('0'))['cacheHit'])
            self.assertEqual(again.extract(row('new'))['extractStatus'],'skipped')
            self.assertEqual(again.stats['apiCalls'],0)
            self.assertEqual(again.usage_summary()['videosUsed'],6)
            self.assertEqual(again.usage_summary()['total_token_count'],33000)

    def test_failed_today_requires_explicit_flag_and_keeps_slot(self):
        with tempfile.TemporaryDirectory() as f:
            ex=self.make(f,generate=lambda *a,**k:(None,dict(TOKENS),{}))
            self.assertEqual(ex.extract(row())['extractStatus'],'failed')
            again=self.make(f)
            self.assertEqual(again.extract(row())['extractStatus'],'skipped')
            self.assertEqual(again.stats['apiCalls'],0)
            retry=self.make(f,retry_failed=True)
            self.assertEqual(retry.extract(row())['extractStatus'],'ok')
            self.assertEqual(retry.stats['manualRetryVideos'],1)
            self.assertEqual(retry.usage_summary()['videosUsed'],1)
            self.assertEqual(retry.usage_summary()['requestsIssued'],2)

    def test_partial_or_old_model_cache_is_not_success(self):
        with tempfile.TemporaryDirectory() as f:
            ex=self.make(f)
            ex.entries['x']=dict(VALUE,extractStatus='partial',model='gemini-3.5-flash-lite',
                cachedAt=NOW.isoformat(),promptVersion='old',durationSeconds=5045)
            result=ex.extract(row())
            self.assertEqual(result['extractStatus'],'ok')
            self.assertEqual(ex.stats['apiCalls'],1)
            self.assertFalse(yt.validate(dict(VALUE,extractStatus='partial'),0,5045))

    def test_short_boundary_and_upper_safety_valve(self):
        with tempfile.TemporaryDirectory() as f:
            ex=self.make(f,max_videos=8)
            self.assertEqual(ex.extract(row(durationSeconds=900))['extractStatus'],'skipped')
            self.assertEqual(ex.usage_summary()['videosUsed'],0)
            self.assertEqual(ex.extract(row(durationSeconds=901))['extractStatus'],'ok')
            with self.assertRaises(ValueError): self.make(f,max_videos=9)

    def test_inter_video_pause_is_four_seconds(self):
        with tempfile.TemporaryDirectory() as f:
            pauses=[]; ex=self.make(f,sleeper=pauses.append)
            ex.extract(row()); ex.extract(row('y'))
            self.assertEqual(pauses,[4])

    def test_request_reservation_and_call_journal_exist_before_http(self):
        with tempfile.TemporaryDirectory() as f:
            def generate(*a,**kw):
                saved=json.loads((Path(f)/'cache.json').read_text())
                self.assertEqual(saved['dailyUsage']['2026-12-10']['videoFingerprints'],['x'])
                self.assertEqual(saved['entries']['x']['calls'][0]['requested_service_tier'],'flex')
                raise TimeoutError()
            ex=self.make(f,generate=generate)
            self.assertEqual(ex.extract(row())['extractStatus'],'failed')
            self.assertEqual(ex.stats['apiCalls'],1)

    def test_canonical_url_removes_seek_and_playlist(self):
        for original in (URL+'&t=20&list=abc','https://youtu.be/abcdefghijk?t=20',
                         'https://www.youtube.com/live/abcdefghijk?feature=share'):
            self.assertEqual(yt.canonical_url(original),URL)
        with self.assertRaises(ValueError): yt.canonical_url('https://evil.test/watch?v=abcdefghijk')
        with tempfile.TemporaryDirectory() as f:
            calls=[]
            def generate(url,*a,**kw):
                calls.append(url);return dict(VALUE),dict(TOKENS),{}
            self.make(f,generate=generate).extract(row(url=URL+'&t=20&list=abc'))
            self.assertEqual(calls,[URL])

    def test_real_sdk_request_configuration_without_network(self):
        from types import SimpleNamespace
        from google import genai
        response=SimpleNamespace(candidates=[SimpleNamespace(finish_reason='STOP')],usage_metadata=None,text=json.dumps(VALUE))
        for mode in ('transcript','audio_only','low_fps'):
            with patch.object(genai,'Client') as client:
                client.return_value.__enter__.return_value.models.generate_content.return_value=response
                value,usage,debug=yt.YoutubeExtractor._generate(URL+'&t=20',0,5045,'fake-key',mode=mode,tier='flex',clipped=False)
                http=client.call_args.kwargs['http_options']
                self.assertEqual(http.timeout,600000)
                self.assertEqual(http.retry_options.attempts,1)
                req=client.return_value.__enter__.return_value.models.generate_content.call_args.kwargs
                self.assertEqual(req['model'],'gemini-4-hydrogen')
                self.assertEqual(req['config'].service_tier.value,'flex')
                self.assertEqual(req['config'].thinking_config.thinking_level.value,'LOW')
                part=req['contents'][0].parts[0]
                self.assertEqual(part.file_data.file_uri,URL)
                self.assertIsNone(part.video_metadata.start_offset)
                if mode!='low_fps': self.assertEqual(part.video_metadata.content_layers[0].value,'TRANSCRIPT' if mode=='transcript' else 'AUDIO')
                else:
                    self.assertEqual(part.video_metadata.fps,0.1)
                    self.assertEqual(req['config'].media_resolution.value,'MEDIA_RESOLUTION_LOW')

    def test_auth_failure_stops_future_calls_without_retries(self):
        class Denied(Exception): code=403
        with tempfile.TemporaryDirectory() as f:
            def fail(*a,**kw): raise Denied()
            ex=self.make(f,generate=fail)
            self.assertEqual(ex.extract(row())['extractStatus'],'failed')
            self.assertEqual(ex.extract(row('y'))['extractStatus'],'skipped')
            self.assertEqual(ex.stats['apiCalls'],1)
            self.assertIn('403',ex.stop_reason)

    def test_cache_expiry_and_beijing_day_rollover_preserve_history(self):
        with tempfile.TemporaryDirectory() as f:
            before=datetime(2026,12,10,15,59,tzinfo=timezone.utc)
            ex=self.make(f,max_videos=1)
            ex.now=before
            ex.entries['expired']=dict(VALUE,cachedAt=(before-timedelta(days=11)).isoformat())
            ex.extract(row())
            again=self.make(f,max_videos=1)
            again.now=before+timedelta(minutes=2)
            self.assertNotIn('expired',again.entries)
            self.assertEqual(again.extract(row('next-day'))['extractStatus'],'ok')
            self.assertEqual(again.usage_summary()['date'],'2026-12-11')
            self.assertEqual(again.usage_summary()['videosUsed'],1)
            self.assertIn('2026-12-10',again.daily_usage)

    def test_transcript_success_needs_no_audio_request(self):
        with tempfile.TemporaryDirectory() as f:
            calls=[]
            def generate(*a,**kw):
                calls.append(kw['mode']); return dict(VALUE),dict(TOKENS),{}
            result=self.make(f,generate=generate).extract(row())
            self.assertEqual(calls,['transcript'])
            self.assertEqual(result['mode_used'],['transcript'])

    def test_missing_subtitles_fall_back_per_video_not_globally(self):
        with tempfile.TemporaryDirectory() as f:
            calls=[]
            def generate(*a,**kw):
                calls.append(kw['mode'])
                if len(calls)==1:
                    return yt.empty('failed','no transcript available'),dict(TOKENS),{}
                return dict(VALUE),dict(TOKENS),{}
            ex=self.make(f,generate=generate)
            self.assertEqual(ex.extract(row())['extractStatus'],'ok')
            self.assertEqual(ex.extract(row('next'))['extractStatus'],'ok')
            self.assertEqual(calls,['transcript','audio_only','transcript'])
            self.assertEqual(ex.stats['total_token_count'],16500)

    def test_missing_subtitle_http_error_falls_back_to_audio(self):
        class NoCaptions(Exception): code=400
        with tempfile.TemporaryDirectory() as f:
            calls=[]
            def generate(*a,**kw):
                calls.append(kw['mode'])
                if kw['mode']=='transcript': raise NoCaptions('No subtitles available')
                return dict(VALUE),dict(TOKENS),{}
            ex=self.make(f,generate=generate)
            self.assertEqual(ex.extract(row())['extractStatus'],'ok')
            self.assertEqual(calls,['transcript','audio_only'])
            self.assertEqual(ex.stats['unknownUsageCalls'],1)

    def test_finite_duration_and_ready_state_cannot_bypass_end_time_gate(self):
        with tempfile.TemporaryDirectory() as f:
            ex=self.make(f,generate=lambda *a,**kw:self.fail('not a completed live replay'))
            for details in ({},{'actualEndTime':''}):
                result=ex.extract(row(liveStreamingDetails=details))
                self.assertEqual(result['extractStatus'],'skipped')
                self.assertTrue(result['metadataRetryable'])
            self.assertEqual(ex.usage_summary()['videosUsed'],0)
            self.assertEqual(ex.entries,{})


class MetadataTests(unittest.TestCase):
    def test_cached_duration_does_not_hide_current_live_state(self):
        with tempfile.TemporaryDirectory() as f:
            ex=yt.YoutubeExtractor(Path(f)/'cache.json',NOW,'fake-key')
            ex.entries['x']=dict(VALUE,durationSeconds=5045)
            with patch.object(packet,'youtube_api_durations',return_value=({}, {'status':'ok','videoStates':{'abcdefghijk':'live'}})) as call:
                kept,excluded=packet.inspect_youtube([row()],ex,'key')
            self.assertEqual(call.call_count,1)
            self.assertNotIn('durationSeconds',kept[0])
            self.assertEqual(ex.extract(kept[0])['extractStatus'],'skipped')
            self.assertEqual(ex.stats['apiCalls'],0)

    def test_metadata_count_accumulates_all_retry_batches(self):
        rows=[row(),row('y',url='https://www.youtube.com/watch?v=12345678901')]
        answers=[({'abcdefghijk':5045},{'status':'ok','videoStates':{'abcdefghijk':'ready','12345678901':'processing'},'videoMetadata':{'abcdefghijk':{'liveStreamingDetails':{'actualEndTime':NOW.isoformat()},'liveBroadcastContent':'none'}}}),
                 ({'12345678901':1800},{'status':'ok','videoStates':{'12345678901':'ready'},'videoMetadata':{'12345678901':{'liveStreamingDetails':{'actualEndTime':NOW.isoformat()},'liveBroadcastContent':'none'}}})]
        with tempfile.TemporaryDirectory() as f:
            ex=yt.YoutubeExtractor(Path(f)/'cache.json',NOW,'fake-key')
            with patch.object(packet,'youtube_api_durations',side_effect=answers) as call:
                kept,excluded=packet.inspect_youtube(rows,ex,'key',sleeper=lambda _:None)
            self.assertEqual(ex.metadata_api_status['videosWithDuration'],2)
            self.assertEqual([len(c.args[0]) for c in call.call_args_list],[2,1])
            self.assertEqual([x['durationSeconds'] for x in kept],[5045,1800])

    def test_api_filters_live_and_parses_duration(self):
        from io import BytesIO
        response=BytesIO(json.dumps({'items':[
            {'id':'abcdefghijk','snippet':{'liveBroadcastContent':'live'},'contentDetails':{'duration':'PT1H'}},
            {'id':'12345678901','snippet':{'liveBroadcastContent':'none'},'liveStreamingDetails':{'actualEndTime':NOW.isoformat()},'contentDetails':{'duration':'PT32M3S'}}]}).encode())
        with patch.object(packet.urllib.request,'urlopen',return_value=response):
            values,diagnostic=packet.youtube_api_durations([row(),row('y',url='https://www.youtube.com/watch?v=12345678901')],'key')
        self.assertEqual(values,{'12345678901':1923})
        self.assertEqual(diagnostic['videoStates']['abcdefghijk'],'live')

    def test_incomplete_reason_populated_for_each_deferred_or_failed_video(self):
        candidates=[row(extractStatus='skipped',extractError='时长未就绪'),row('y',extractStatus='failed',extractError='HTTP 503')]
        reason=packet.incomplete_reasons(candidates)
        self.assertIn('时长未就绪',reason)
        self.assertIn('HTTP 503',reason)
        self.assertEqual(packet.incomplete_reasons([row(extractStatus='ok')]),'')

    def test_unknown_duration_is_rechecked_next_run_without_model_budget(self):
        with tempfile.TemporaryDirectory() as f:
            ex=yt.YoutubeExtractor(Path(f)/'cache.json',NOW,'fake-key')
            with patch.object(packet,'youtube_api_durations',return_value=({}, {'status':'ok','videoStates':{'abcdefghijk':'processing'}})):
                kept,_=packet.inspect_youtube([row()],ex,'key',sleeper=lambda _:None)
            self.assertEqual(ex.extract(kept[0])['extractStatus'],'skipped')
            self.assertNotIn('x',ex.entries)
            with patch.object(packet,'youtube_api_durations',return_value=({'abcdefghijk':5045},{'status':'ok','videoStates':{'abcdefghijk':'ready'}})) as call:
                kept,_=packet.inspect_youtube([row()],ex,'key')
            self.assertEqual(call.call_count,1)
            self.assertEqual(ex.metadata_api_status['videosWithDuration'],1)

    def test_only_completed_replay_passes_real_api_gate(self):
        from io import BytesIO
        videos=[
            {'id':'abcdefghijk','snippet':{'liveBroadcastContent':'none'},'contentDetails':{'duration':'PT1H'}},
            {'id':'12345678901','snippet':{'liveBroadcastContent':'none'},'contentDetails':{'duration':'PT1H'},'liveStreamingDetails':{}},
            {'id':'12345678902','snippet':{'liveBroadcastContent':'live'},'contentDetails':{'duration':'PT1H'},'liveStreamingDetails':{'actualEndTime':NOW.isoformat()}},
            {'id':'12345678903','snippet':{'liveBroadcastContent':'none'},'contentDetails':{'duration':'PT1H'},'liveStreamingDetails':{'actualEndTime':NOW.isoformat()}},
            {'id':'12345678904','snippet':{'liveBroadcastContent':'none'},'contentDetails':{'duration':'PT15M'},'liveStreamingDetails':{'actualEndTime':NOW.isoformat()}},
        ]
        rows=[row(x['id'],url='https://www.youtube.com/watch?v='+x['id']) for x in videos]
        with tempfile.TemporaryDirectory() as f:
            ex=yt.YoutubeExtractor(Path(f)/'cache.json',NOW,'fake-key',generate=lambda *a,**kw:(dict(VALUE),dict(TOKENS),{}))
            with patch.object(packet.urllib.request,'urlopen',return_value=BytesIO(json.dumps({'items':videos}).encode())) as call:
                kept,excluded=packet.inspect_youtube(rows,ex,'key',sleeper=lambda _:self.fail('known non-ready states should not wait'))
            self.assertEqual(call.call_count,1)
            self.assertEqual(packet.parse_qs(packet.urlsplit(call.call_args.args[0].full_url).query)['part'],['snippet,contentDetails,liveStreamingDetails'])
            self.assertEqual(ex.metadata_api_status['videosWithDuration'],4)
            self.assertEqual({x['reason'] for x in excluded},{'not_completed_live_replay','duration_le_900'})
            statuses={x['fingerprint']:ex.extract(x)['extractStatus'] for x in kept}
            self.assertEqual(statuses,{'12345678901':'skipped','12345678902':'skipped','12345678903':'ok'})
            self.assertEqual(ex.stats['apiCalls'],1)
            self.assertEqual(ex.usage_summary()['videosUsed'],1)
            self.assertNotIn('12345678901',ex.entries)
            self.assertNotIn('12345678902',ex.entries)

    def test_ready_replay_after_processing_needs_no_retry_flag(self):
        from io import BytesIO
        video={'id':'abcdefghijk','snippet':{'liveBroadcastContent':'none'},'liveStreamingDetails':{'actualEndTime':NOW.isoformat()},'contentDetails':{'duration':'P0D'}}
        with tempfile.TemporaryDirectory() as f:
            ex=yt.YoutubeExtractor(Path(f)/'cache.json',NOW,'fake-key',generate=lambda *a,**kw:(dict(VALUE),dict(TOKENS),{}))
            with patch.object(packet.urllib.request,'urlopen',side_effect=lambda *a,**kw:BytesIO(json.dumps({'items':[video]}).encode())):
                kept,_=packet.inspect_youtube([row()],ex,'key',sleeper=lambda _:None)
            self.assertEqual(ex.extract(kept[0])['extractStatus'],'skipped')
            self.assertNotIn('x',ex.entries)
            video['contentDetails']['duration']='PT1H'
            with patch.object(packet.urllib.request,'urlopen',return_value=BytesIO(json.dumps({'items':[video]}).encode())):
                kept,_=packet.inspect_youtube([row()],ex,'key')
            self.assertEqual(ex.extract(kept[0])['extractStatus'],'ok')
            self.assertEqual(ex.usage_summary()['videosUsed'],1)


if __name__ == '__main__':
    unittest.main()
