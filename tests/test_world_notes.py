# 用途：验证世界切片每期五条报道的完整校验、图片规则和整体发布行为。
"""World Notes editions must publish five verified items atomically."""
import copy
import importlib.util
import json
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import patch
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('world_notes', ROOT / 'scripts/publish_world_notes.py')
publisher = importlib.util.module_from_spec(spec)
spec.loader.exec_module(publisher)


class WorldNotesPublicationTests(unittest.TestCase):
    def setUp(self):
        today = datetime.now(ZoneInfo('Asia/Shanghai')).date().isoformat()
        self.payload = {
            'schemaVersion': 1, 'reportDate': today,
            'items': [dict(id=f'item-{i}', title=f'Title {i}', body='Body', location='Place',
                           materialDate=today, evidenceType='Interview', category='报道',
                           image=dict(url='https://example.com/photo.jpg', sourceUrl='https://example.com/article',
                                      alt='Photo description', credit='Photographer', caption='Photo caption'),
                           sources=[dict(publisher='Publisher', url='https://example.com/article',
                                         evidence='Verified paragraph')]) for i in range(5)],
        }

    def test_accepts_five_and_rejects_partial_or_oversized_editions(self):
        self.assertEqual(publisher.validate(self.payload), self.payload['reportDate'])
        for count in (0, 1, 2, 3, 4, 6):
            payload = copy.deepcopy(self.payload)
            payload['items'] = (payload['items'] * 2)[:count]
            with self.subTest(count=count), self.assertRaisesRegex(ValueError, 'exactly five'):
                publisher.validate(payload)

    def test_partial_request_preserves_current_archive_and_index(self):
        with tempfile.TemporaryDirectory() as directory:
            data = Path(directory)
            (data / 'world-notes/archive').mkdir(parents=True)
            files = {
                'world-notes.json': '{"reportDate":"2026-01-01","items":[]}',
                'world-notes/index.json': '{"dates":["2026-01-01"]}',
                'world-notes/archive/2026-01-01.json': '{"reportDate":"2026-01-01","items":[]}',
            }
            for name, content in files.items():
                (data / name).write_text(content)
            self.payload['items'] = self.payload['items'][:2]
            (data / 'world-notes-publish-request.json').write_text(json.dumps({
                'requestId': 'partial-request', 'payload': self.payload}))
            with patch.object(publisher, 'DATA', data), self.assertRaisesRegex(ValueError, 'exactly five'):
                publisher.main()
            for name, content in files.items():
                self.assertEqual((data / name).read_text(), content)
            self.assertEqual(len(list((data / 'world-notes/archive').glob('*.json'))), 1)

    def test_rejects_incomplete_images_and_unsafe_image_links(self):
        for field in ('url', 'sourceUrl', 'alt', 'credit', 'caption'):
            payload = copy.deepcopy(self.payload)
            del payload['items'][0]['image'][field]
            with self.subTest(field=field), self.assertRaises(ValueError):
                publisher.validate(payload)
        for field in ('url', 'sourceUrl'):
            for url in ('javascript:alert(1)', 'http://example.com/p.jpg', 'https://user:pass@example.com/p.jpg'):
                payload = copy.deepcopy(self.payload)
                payload['items'][0]['image'][field] = url
                with self.subTest(field=field, url=url), self.assertRaises(ValueError):
                    publisher.validate(payload)

    def test_accepts_missing_and_null_images(self):
        del self.payload['items'][0]['image']
        self.payload['items'][1]['image'] = None
        self.assertEqual(publisher.validate(self.payload), self.payload['reportDate'])
        for item in self.payload['items']:
            item.pop('image', None)
        self.assertEqual(publisher.validate(self.payload), self.payload['reportDate'])

    def test_later_country_note_does_not_change_an_existing_edition(self):
        self.payload['items'][0]['location'] = '臺灣台北'
        self.payload['items'][1]['location'] = '芬兰拉赫蒂'
        self.payload['items'][2]['location'] = '台湾—日本比较'
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            data = root / 'data'
            notes = root / 'site' / 'countries'
            notes.mkdir(parents=True)
            (data / 'world-notes/archive').mkdir(parents=True)
            (notes / 'taiwan.md').write_text(
                '---\nlayout: country\ntitle: 台湾\npermalink: /countries/taiwan/\n'
                'country_aliases: [臺灣]\n---\n', encoding='utf-8'
            )
            (data / 'world-notes-publish-request.json').write_text(json.dumps({
                'requestId': 'frozen-country-links', 'payload': self.payload}))
            with patch.object(publisher, 'ROOT', root), patch.object(publisher, 'DATA', data):
                publisher.main()
                current = data / 'world-notes.json'
                published = current.read_text()
                self.assertEqual(json.loads(published)['countryLinks'], {'item-0': 'taiwan'})
                by_country = json.loads((data / 'world-notes/by-country.json').read_text(encoding='utf-8'))
                self.assertEqual(by_country, {
                    'taiwan': [{'date': self.payload['reportDate'], 'id': 'item-0', 'title': 'Title 0'}]
                })
                (notes / 'finland.md').write_text(
                    '---\nlayout: country\ntitle: 芬兰\npermalink: /countries/finland/\n---\n',
                    encoding='utf-8'
                )
                publisher.main()
                self.assertEqual(current.read_text(), published)
                self.assertEqual(publisher.resolve_country_links(self.payload['items']),
                                 {'item-0': 'taiwan', 'item-1': 'finland'})

    def test_full_edition_is_atomic_and_repeat_is_idempotent(self):
        del self.payload['items'][0]['image']
        self.payload['items'][1]['image'] = None
        with tempfile.TemporaryDirectory() as directory:
            data = Path(directory)
            (data / 'world-notes/archive').mkdir(parents=True)
            (data / 'world-notes-publish-request.json').write_text(json.dumps({
                'requestId': 'five-items-request', 'payload': self.payload}))
            with patch.object(publisher, 'DATA', data):
                publisher.main()
                current = (data / 'world-notes.json').read_text()
                archive = data / 'world-notes/archive' / f'{self.payload["reportDate"]}.json'
                self.assertEqual(current, archive.read_text())
                self.assertEqual(len(json.loads(current)['items']), 5)
                publisher.main()
                self.assertEqual(current, (data / 'world-notes.json').read_text())
                self.assertEqual(json.loads((data / 'world-notes/index.json').read_text())['dates'],
                                 [self.payload['reportDate']])


if __name__ == '__main__':
    unittest.main()
