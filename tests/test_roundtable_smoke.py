"""Offline production contract checks: no network, paid extraction or TTS."""
import contextlib
import io
import json
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
import build_roundtable_packet as packet
import roundtable_youtube as yt
import publish_roundtable_episode as pub


def extraction():
    return {'extractStatus': 'ok', 'extractError': '', 'items': [
        {'ts': '05:25', 'scope': 'china',
         'facts_and_details': '具体数字与案例', 'creator_take': '因果推理与判断'}]}


def video():
    return {'fingerprint': 'video', 'videoId': 'EF5lhbIMhGs',
            'sourceName': '频道', 'title': '原片', 'url': 'https://www.youtube.com/watch?v=EF5lhbIMhGs',
            'metadataState': 'ready', 'durationSeconds': 4500,
            'liveStreamingDetails': {'actualEndTime': '2026-12-17T08:00:00Z'}}


def sdk():
    class VideoMetadata:
        model_fields = {'content_layers': None}
        def __init__(self, **kw):
            self.__dict__.update(kw)
    genai = SimpleNamespace(types=SimpleNamespace(VideoMetadata=VideoMetadata))
    return {'google': SimpleNamespace(genai=genai), 'google.genai': genai}


class ExtractionTests(unittest.TestCase):
    def test_items_timestamp_tolerance_retains_content(self):
        value = extraction()
        value['items'][0]['ts'] = '【01：02：03】'
        normalized, notes = yt.normalize_timestamps(value, 0, 4500)
        self.assertEqual(normalized['items'][0]['ts'], '62:03')
        self.assertTrue(yt.validate(normalized, 0, 4500))
        value['items'][0]['ts'] = '99:99'
        normalized, notes = yt.normalize_timestamps(value, 0, 4500)
        self.assertEqual(normalized['items'][0]['ts'], '')
        self.assertEqual(normalized['items'][0]['facts_and_details'], '具体数字与案例')
        self.assertTrue(notes)
        self.assertTrue(yt.validate(normalized, 0, 4500))
        normalized['items'][0]['scope'] = 'unknown'
        self.assertFalse(yt.validate(normalized, 0, 4500))

    def test_503_standard_low_tokens_and_cache(self):
        class ServerError(Exception):
            code = 503
        generate = Mock(side_effect=[ServerError(), ServerError(), (extraction(),
            {'prompt_token_count': 2000, 'candidates_token_count': 1000,
             'thoughts_token_count': 321, 'total_token_count': 3321, 'service_tier': 'standard'},
            {'finishReasons': ['STOP']})])
        sleep = Mock()
        with tempfile.TemporaryDirectory() as folder, patch.dict(sys.modules, sdk()):
            engine = yt.YoutubeExtractor(Path(folder)/'cache.json', packet.stamp('2026-12-17T16:00:00+08:00'),
                                         'fake', generate=generate, sleeper=sleep)
            result = engine.extract(video())
            self.assertEqual(result['extractStatus'], 'ok')
            self.assertEqual([c.args[0] for c in sleep.call_args_list], [15, 30])
            self.assertEqual([c.kwargs['tier'] for c in generate.call_args_list], ['standard','standard','standard'])
            self.assertTrue(all(c.kwargs['thinking_level'] == 'LOW' for c in generate.call_args_list))
            audit = result['extractionTelemetry']
            self.assertEqual(audit['requestedTier'], 'standard')
            self.assertEqual(audit['tokens']['thoughts'], 321)
            self.assertEqual(audit['retryCount'], 2)
            self.assertEqual(audit['unknownUsageCalls'], 2)
            self.assertEqual(audit['modeUsed'], 'transcript')
            cached = engine.extract(video())['extractionTelemetry']
            self.assertTrue(cached['cacheHit'])
            self.assertEqual(cached['tokens']['total'], 3321)
            self.assertEqual(cached['currentRunTokens']['total'], 0)
            self.assertEqual(generate.call_count, 3)
            saved_cache = json.loads((Path(folder)/'cache.json').read_text(encoding='utf-8'))
            self.assertEqual(saved_cache['retentionDays'], 3)
            for entry in saved_cache['entries'].values():
                for call in entry.get('calls', []):
                    self.assertNotIn('extraction', call)
                    self.assertNotIn('rawExtraction', call)

    def test_actual_sdk_config_always_low(self):
        configs = []
        class Box:
            def __init__(self, **kw): self.__dict__.update(kw)
        class Part(Box):
            @staticmethod
            def from_text(**kw): return Box(**kw)
        class Config(Box):
            def __init__(self, **kw):
                super().__init__(**kw)
                configs.append(self)
        response = Box(candidates=[Box(finish_reason='STOP')], text=json.dumps(extraction()), usage_metadata=None)
        client = Mock()
        client.__enter__ = Mock(return_value=client)
        client.__exit__ = Mock(return_value=False)
        client.models.generate_content.return_value = response
        types = SimpleNamespace(**{k:Box for k in ('HttpOptions','HttpRetryOptions','ThinkingConfig',
            'AutomaticFunctionCallingConfig','FileData','VideoMetadata','Content')}, Part=Part, GenerateContentConfig=Config)
        genai = SimpleNamespace(types=types, Client=Mock(return_value=client))
        with patch.dict(sys.modules, {'google':SimpleNamespace(genai=genai), 'google.genai':genai}):
            for tier in ('flex', 'standard'):
                yt.YoutubeExtractor._generate(video()['url'], 0, 4500, 'fake', mode='transcript', tier=tier, clipped=False)
        self.assertEqual([c.thinking_config.thinking_level for c in configs], ['LOW','LOW'])
        self.assertEqual([c.service_tier for c in configs], ['flex','standard'])

    def test_all_attempt_usage_counted(self):
        calls = [dict(usageMetadata={'prompt_token_count': 100, 'total_token_count':100}, usageReported=True),
                 dict(usageMetadata={'prompt_token_count': 2000, 'candidates_token_count':900,
                                     'thoughts_token_count':50,'total_token_count':2950},
                      usageReported=True, extraction=extraction(), mode_used='audio_only', service_tier='flex')]
        audit=yt.extraction_telemetry(calls)
        self.assertEqual(audit['tokens']['total'],3050)
        self.assertEqual(audit['modeUsed'],'audio')


class PacketTests(unittest.TestCase):
    def collect(self, videos, errors=()):
        with tempfile.TemporaryDirectory() as folder:
            d=Path(folder)
            (d/'sources.json').write_text(json.dumps({'seedYoutubeChannels':[]}))
            with patch.multiple(packet, SOURCES_PATH=d/'sources.json', LEDGER_PATH=d/'ledger.json',
                PACKET_PATH=d/'packet.json',CACHE_PATH=d/'cache.json'), patch.object(packet,'collect_feeds',return_value=(videos,list(errors))), patch.object(packet,'filter_youtube',side_effect=lambda v,k:v), patch.object(packet.YoutubeExtractor,'extract',return_value=extraction()|{'extractionTelemetry':yt.extraction_telemetry([])}), patch.object(sys,'argv',['collector']), contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(packet.main(),0)
            return json.loads((d/'packet.json').read_text())

    def test_dynamic_lengths_slim_packet_and_empty_skip(self):
        one=self.collect([video()])
        self.assertEqual(one['sourceMode'],'youtube_only')
        self.assertEqual(one['targetCharRange'],[2850,3300])
        self.assertEqual(one['hardMaxChars'],15000)
        self.assertEqual(len(one['videos']),1)
        self.assertNotIn('candidates',one)
        self.assertNotIn('recentlyCoveredTopicsDoNotRepeat',one)
        self.assertNotIn('rssErrors',one['stats'])
        for call in one['stats']['youtubeExtraction']['calls']:
            self.assertNotIn('extraction',call)
            self.assertNotIn('rawExtraction',call)
        empty=self.collect([])
        self.assertTrue(empty['skipGeneration'])
        self.assertFalse(empty['stats']['collectionIncomplete'])
        failed=self.collect([],['timeout'])
        self.assertTrue(failed['skipGeneration'])
        self.assertTrue(failed['stats']['collectionIncomplete'])

    def test_video_dedup_permanent_no_topic_dedup(self):
        now=packet.stamp('2026-12-17T16:00:00+08:00')
        ledger=packet.prune_ledger({'seenItems':[{'fingerprint':'old','videoId':video()['videoId'],'seenAt':'2025-01-01T00:00:00+08:00'}],
            'coveredTopics':[{'topic':'recent','coveredAt':'2026-12-15T16:00:00+08:00'}]},now)
        self.assertEqual(packet.dedupe([video()],ledger),[])
        self.assertNotIn('coveredTopics',ledger)
        self.assertEqual(len(ledger['seenItems']),1)

    def test_scope_enum_validated(self):
        for scope in ('china', 'overseas'):
            val = extraction()
            val['items'][0]['scope'] = scope
            self.assertTrue(yt.validate(val, 0, 4500), scope)
        bad = extraction()
        bad['items'][0]['scope'] = 'tech_global'
        self.assertFalse(yt.validate(bad, 0, 4500))

    def test_rss_failure_falls_back_to_playlist_api(self):
        now = packet.stamp('2026-12-26T12:00:00+08:00')
        src = [{'id': 'wongkim728', 'name': '王剑', 'channelId': 'UC8UCbiPrm2zN9nZHKdTevZA', 'feedUrl': 'https://www.youtube.com/feeds/videos.xml?channel_id=UC8UCbiPrm2zN9nZHKdTevZA'}]
        api_payload = json.dumps({'items': [{'snippet': {
            'resourceId': {'videoId': 'EF5lhbIMhGs'},
            'title': '今日直播',
            'publishedAt': '2026-12-26T02:00:00Z',
        }}]}).encode('utf-8')
        def fake_fetch(url, *a, **kw):
            if 'feeds/videos.xml' in url:
                raise RuntimeError('404 throttled')
            assert 'playlistId=UU8UCbiPrm2zN9nZHKdTevZA' in url
            return api_payload
        with patch.object(packet, 'fetch_bytes', side_effect=fake_fetch):
            rows, errs = packet.collect_feeds(src, packet.parse_youtube, now, 'feedUrl', api_key='fake-key')
        self.assertEqual(errs, [])
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]['videoId'], 'EF5lhbIMhGs')


class PublishTests(unittest.TestCase):
    def fixture(self):
        v=video()|extraction()|{'extractionTelemetry':yt.extraction_telemetry([])}
        pack={'schemaVersion':3,'sourceMode':'youtube_only','episodeId':'2026-12-17-daily',
              'date':'2026-12-17','videos':[v]}
        req={'schemaVersion':1,'editorialVersion':'3.0','episodeId':pack['episodeId'],'date':pack['date'],
             'slot':'daily','title':'内参','usedFingerprints':['video'],
             'dialogue':[{'speaker':'AB'[i%2],'text':'新信息。'*50} for i in range(14)],
             'coverageGroups':[{'itemRefs':['video:0'],'status':'covered','turnIndices':[0]}]}
        return pack,req

    def test_bottom_line_validation_only(self):
        pack,req=self.fixture()
        self.assertEqual(pub.validate_v3_request(req,pack),[])
        # Short episode, >240-char turn, and omitted/partial coverage no longer hard-reject.
        req['dialogue']=[{'speaker':'A','text':'新信息。'*70}]
        req['coverageGroups'][0].update(status='omitted',reason='略过')
        self.assertEqual(pub.validate_v3_request(req,pack),[])
        # Runaway >20000 chars, mismatched episodeId, bad speaker, and out-of-range turnIndices still fail.
        pack,req=self.fixture();req['dialogue']=[{'speaker':'A','text':'字'*20001}]
        self.assertTrue(any('20000' in e for e in pub.validate_v3_request(req,pack)))
        pack,req=self.fixture();req['episodeId']='2026-12-18-daily'
        self.assertTrue(pub.validate_v3_request(req,pack))
        pack,req=self.fixture();req['dialogue'][0]['speaker']='C'
        self.assertTrue(pub.validate_v3_request(req,pack))
        pack,req=self.fixture();req['coverageGroups'][0]['turnIndices']=[999]
        self.assertTrue(pub.validate_v3_request(req,pack))

    def test_audit_ignores_model_values_and_old_episodes(self):
        pack,req=self.fixture()
        req['extractionAudit']={'totals':{'totalTokens':999999}}
        audit=pub.build_extraction_audit(pack,req,600)
        self.assertEqual(audit['compressionRatio'],7.5)
        self.assertEqual(audit['totals']['totalTokens'],0)
        self.assertEqual(audit['videos'][0]['fingerprint'],'video')
        self.assertIsNone(pub.build_extraction_audit({},req,600))
        old={'schemaVersion':1,'episodeId':'old','slot':'pilot','title':'旧节目',
             'dialogue':[{'speaker':s,'text':'旧稿'} for s in 'ABCABC']}
        self.assertEqual(pub.validate_publish_request(old,{s:{} for s in 'ABC'}),[])


class ReplayTests(unittest.TestCase):
    def test_replay_is_explicit_and_does_not_replace_latest(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            latest = root / 'latest.json'
            latest.write_text('{"schemaVersion":2,"date":"2026-12-16"}')
            path = root / 'data/roundtable/replays/2026-12-16-input.json'
            path.parent.mkdir(parents=True)
            path.write_text(json.dumps({'schemaVersion':3,'sourceSchemaVersion':2,'inputOrigin':'legacy_input_replay'}))
            with patch.multiple(pub, ROOT=root, PACKET_PATH=latest):
                self.assertEqual(pub.load_request_packet({})['schemaVersion'],2)
                req={'editorialVersion':'3.0','date':'2026-12-16','inputPacketPath':'data/roundtable/replays/2026-12-16-input.json'}
                self.assertEqual(pub.load_request_packet(req)['inputOrigin'],'legacy_input_replay')
                self.assertEqual(json.loads(latest.read_text())['schemaVersion'],2)
                req['inputPacketPath']='../../other.json'
                with self.assertRaises(ValueError): pub.load_request_packet(req)

    def test_legacy_audit_carries_provenance_and_zero_new_usage(self):
        pack,req=PublishTests().fixture()
        pack.update(inputOrigin='legacy_input_replay',sourceSchemaVersion=2,contentLimitations=['old extraction gaps'])
        audit=pub.build_extraction_audit(pack,req,600)
        self.assertEqual(audit['sourceSchemaVersion'],2)
        self.assertEqual(audit['inputOrigin'],'legacy_input_replay')
        self.assertEqual(audit['totals']['currentRunTotalTokens'],0)



class TopicNavigationTests(unittest.TestCase):
    def test_native_item_timestamps_labels_sorting_and_validation(self):
        v = video()
        v['items'] = [
            {'ts':'27:32','creator_take':'旧长文本'},
            {'ts':'01:02:03','facts_and_details':'小时格式'},
            {'ts':'99:99','facts_and_details':'非法秒数'},
            {'ts':'','facts_and_details':'缺少定位'},
            {'ts':'75:00','facts_and_details':'恰好原片结尾'},
            {'ts':'00:30','creator_take':'新闻。多余句子'},
        ]
        rows = pub.build_topic_navigation(v, [{'itemRefs':['video:0'],'topic':'百元命案与代际剥夺'}])
        self.assertEqual([r['seconds'] for r in rows], [30,1652,3723])
        self.assertEqual(rows[1]['topic'],'百元命案与代际剥夺')
        self.assertTrue(rows[1]['url'].endswith('&t=1652s'))
        self.assertEqual(rows[2]['ts'],'62:03')
        self.assertEqual(rows[0]['topic'],'新闻')

    def test_legacy_navigation_preserves_separate_positions(self):
        v = video()
        v['sourceTimestamps']=['53:24 - 养老责任','27:32 - 百元命案','27:32 - 百元命案','99:99 - 错误']
        rows = pub.build_topic_navigation(v, [])
        self.assertEqual([(r['ts'],r['topic']) for r in rows],[('27:32','百元命案'),('53:24','养老责任')])


class CostEstimateTests(unittest.TestCase):
    def test_mixed_tiers_thinking_and_local_cache(self):
        telemetry={'cacheHit': True, 'calls': [
            {'service_tier':'flex','usageMetadata':{'prompt_token_count':1000,'candidates_token_count':100,'thoughts_token_count':200}},
            {'service_tier':'standard','usageMetadata':{'prompt_token_count':2000,'candidates_token_count':200,'thoughts_token_count':300}},
            {'httpStatus':503},
        ]}
        cost=pub.estimate_extraction_cost(telemetry)
        self.assertAlmostEqual(cost['estimatedUsd'],0.008625)
        self.assertAlmostEqual(cost['estimatedHkd'],0.067275)
        self.assertEqual(cost['currentRunEstimatedHkd'],0)
        self.assertEqual(cost['unpricedCalls'],1)

    def test_provider_cache_discount_and_unknown_prices(self):
        cost=pub.estimate_extraction_cost({'calls':[{'service_tier':'flex','usageMetadata':{
            'prompt_token_count':1000,'cached_content_token_count':500,
            'candidates_token_count':100,'thoughts_token_count':0}}]})
        self.assertAlmostEqual(cost['estimatedUsd'],0.00076875)
        missing=pub.estimate_extraction_cost({'calls':[{'service_tier':'unknown','usageMetadata':{'prompt_token_count':1000}}]})
        self.assertIsNone(missing['estimatedHkd'])
        self.assertEqual(missing['unpricedCalls'],1)
        with patch.object(pub,'MODEL','future-model'):
            self.assertIsNone(pub.estimate_extraction_cost({'calls':[{'service_tier':'flex','usageMetadata':{'prompt_token_count':1000}}]})['estimatedHkd'])

class AudioGapTests(unittest.TestCase):
    def test_three_tier_dynamic_gaps_and_legacy_fallback(self):
        dialogue = [
            {'speaker': 'A', 'section': '国内深度主轴', 'text': '大题上段'},
            {'speaker': 'B', 'section': '国内深度主轴', 'text': '大题下段'},
            {'speaker': 'A', 'section': '国内深度主轴', 'text': '同板块新题'},
            {'speaker': 'B', 'section': '国际速览', 'text': '跨板块首条'},
        ]
        groups = [
            {'itemRefs': ['v:0'], 'status': 'covered', 'turnIndices': [0, 1]},
            {'itemRefs': ['v:1'], 'status': 'covered', 'turnIndices': [2]},
            {'itemRefs': ['v:2'], 'status': 'covered', 'turnIndices': [3]},
        ]
        tmap = pub.build_turn_group_map(groups)
        self.assertEqual(pub.compute_turn_gap_seconds(dialogue, 0, tmap), pub.GAP_SAME_TOPIC_SEC)
        self.assertEqual(pub.compute_turn_gap_seconds(dialogue, 1, tmap), pub.GAP_NEW_TOPIC_SEC)
        self.assertEqual(pub.compute_turn_gap_seconds(dialogue, 2, tmap), pub.GAP_NEW_SECTION_SEC)
        self.assertEqual(pub.compute_turn_gap_seconds(dialogue, 3, tmap), 0.0)
        # Legacy episodes without coverageGroups still pause longer across sections.
        self.assertEqual(pub.compute_turn_gap_seconds(dialogue, 1, None), pub.GAP_SAME_TOPIC_SEC)
        self.assertEqual(pub.compute_turn_gap_seconds(dialogue, 2, None), pub.GAP_NEW_SECTION_SEC)

if __name__=='__main__': unittest.main()
