# 用途：离线检查最终素材包、周末跳过和定时提交分支，不调用任何外部 API。
import contextlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
import build_roundtable_packet as packet


class PacketIntegrationTests(unittest.TestCase):
    def test_end_to_end_metadata_pending_keeps_rss_and_reason_without_failed_cache(self):
        with tempfile.TemporaryDirectory() as f:
            root=Path(f)
            cfg={'cast':{'a':{}},'podcast':{},'upstreamRssFeeds':[{'id':'rss'}],
                 'seedYoutubeChannels':[{'id':'test','channelId':'UC8UCbiPrm2zN9nZHKdTevZA',
                  'feedUrl':'https://www.youtube.com/feeds/videos.xml?channel_id=UC8UCbiPrm2zN9nZHKdTevZA'}]}
            (root/'sources.json').write_text(json.dumps(cfg))
            rss={'fingerprint':'rss','sourceType':'upstream_rss','url':'https://example.org','summary':'原摘要'}
            video={'fingerprint':'yt','sourceType':'seed_youtube','sourceId':'test','title':'视频',
                   'url':'https://www.youtube.com/watch?v=abcdefghijk'}
            inspect=packet.inspect_youtube
            with patch.object(packet,'inspect_youtube',side_effect=lambda *a:inspect(*a,sleeper=lambda _:None)), patch.multiple(packet,SOURCES_PATH=root/'sources.json',LEDGER_PATH=root/'ledger.json',
                CACHE_PATH=root/'cache.json',PACKET_PATH=root/'packet.json'), \
                patch.object(packet,'collect_feeds',side_effect=[([rss],[]),([video],[])]), \
                patch.object(packet,'youtube_api_durations',return_value=({}, {'status':'ok','videoStates':{'abcdefghijk':'processing'}})), \
                patch.object(packet,'enrich_rss',side_effect=lambda x:x.update(contentExcerpt='正文直摘')), \
                patch.object(packet.time,'sleep'), patch.dict(os.environ,{'GEMINI_API_KEY':'fake','YOUTUBE_API_KEY':'fake'}), \
                patch.object(sys,'argv',['build_roundtable_packet.py']), contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(packet.main(),0)
            result=json.loads((root/'packet.json').read_text())
            cache=json.loads((root/'cache.json').read_text())
            self.assertEqual(result['slot'],'daily')
            self.assertEqual(result['candidates'][0]['contentExcerpt'],'正文直摘')
            self.assertEqual(result['candidates'][0]['summary'],'原摘要')
            self.assertEqual(result['candidates'][1]['extractStatus'],'skipped')
            self.assertTrue(result['stats']['collectionIncomplete'])
            self.assertTrue(result['stats']['incompleteReason'])
            self.assertEqual(result['stats']['youtubeExtraction']['apiCalls'],0)
            self.assertEqual(cache['entries'],{})
            self.assertEqual(result['stats']['youtubeDailyBudget']['videosUsed'],0)

    def test_weekday_shell_and_all_embedded_bash_parse(self):
        # 无需增加生产依赖，使用Python标准库提取工作流run块做bash语法检查。
        workflow=(Path(__file__).resolve().parents[1]/'.github/workflows/build-roundtable-packet.yml').read_text()
        self.assertNotIn('  schedule:',workflow)
        self.assertIn('workflow_dispatch:',workflow)
        self.assertIn('retry_failed:',workflow)
        self.assertIn('&& inputs.commit_results',workflow)
        blocks=[]; current=None
        for line in workflow.splitlines():
            if line.strip()=='run: |': current=[];blocks.append(current)
            elif current is not None:
                if line.startswith('          '): current.append(line[10:])
                else: current=None
        for block in blocks:
            result=subprocess.run(['bash','-n'],input='\n'.join(block),text=True,capture_output=True)
            self.assertEqual(result.returncode,0,result.stderr)
        for day,expected in [('5','true'),('6','false'),('7','false'),('1','true')]:
            with tempfile.NamedTemporaryFile() as output:
                env=dict(os.environ,GITHUB_OUTPUT=output.name)
                code='\n'.join(blocks[0]).replace('$(TZ=Asia/Shanghai date +%u)',day)
                result=subprocess.run(['bash','-c',code],env=env,capture_output=True,text=True)
                self.assertEqual(result.returncode,0,result.stderr)
                self.assertEqual(Path(output.name).read_text().strip(),'allowed='+expected)


if __name__=='__main__': unittest.main()
