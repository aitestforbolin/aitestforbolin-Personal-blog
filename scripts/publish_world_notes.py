# 用途：校验世界切片的五条报道，将当期内容、日期归档和索引暂存为一次完整发布。
"""Validate a World Notes request and stage one atomic data publication."""
import json
import re
from datetime import date, datetime
from pathlib import Path
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / 'data'


# 检查当期五条报道的必填字段、类别和来源结构。
def validate(payload):
    if payload.get('schemaVersion') != 1:
        raise ValueError('unsupported schemaVersion')
    report_date = payload.get('reportDate', '')
    date.fromisoformat(report_date)
    if report_date != datetime.now(ZoneInfo('Asia/Shanghai')).date().isoformat():
        raise ValueError('reportDate must be today in Shanghai')
    items = payload.get('items')
    if not isinstance(items, list) or len(items) != 5:
        raise ValueError('publish exactly five items')
    ids = set()
    for item in items:
        for field in ('id', 'title', 'body', 'location', 'materialDate', 'evidenceType', 'category'):
            if not isinstance(item.get(field), str) or not item[field].strip():
                raise ValueError(f'missing {field}')
        if not re.fullmatch(r'[A-Za-z0-9._-]+', item['id']) or item['id'] in ids:
            raise ValueError('invalid or duplicate item ID')
        ids.add(item['id'])
        image = item.get('image')
        # A verified story remains publishable without a photo.
        if image is not None:
            if not isinstance(image, dict):
                raise ValueError('invalid image object')
            for field in ('url', 'sourceUrl', 'alt', 'credit', 'caption'):
                if not isinstance(image.get(field), str) or not image[field].strip():
                    raise ValueError(f'image {field} required')
            for field in ('url', 'sourceUrl'):
                url = urlsplit(image[field])
                if url.scheme != 'https' or not url.hostname or url.username or url.password:
                    raise ValueError(f'invalid image {field}')
        if item['category'] not in ('数据', '规则', '报道', '个体'):
            raise ValueError('unknown category')
        if not re.fullmatch(r'\d{4}-\d{2}(?:-\d{2})?', item['materialDate']):
            raise ValueError('invalid materialDate')
        date.fromisoformat(item['materialDate'] if len(item['materialDate']) == 10 else item['materialDate'] + '-01')
        if not isinstance(item.get('sources'), list) or not item['sources']:
            raise ValueError('source required')
        for source in item['sources']:
            for field in ('publisher', 'url', 'evidence'):
                if not isinstance(source.get(field), str) or not source[field].strip():
                    raise ValueError(f'source {field} required')
            url = urlsplit(source['url'])
            if url.scheme != 'https' or not url.hostname or url.username or url.password:
                raise ValueError('invalid source URL')
    return report_date


# 纯标准库解析国家笔记顶部的精简 YAML front matter（支持标量、行内数组与多行列表）。
def parse_front_matter(text):
    note = {}
    current_list_key = None
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith('#'):
            continue
        if current_list_key and line.startswith('- '):
            note[current_list_key].append(line[2:].strip().strip('\'"'))
            continue
        current_list_key = None
        if ':' not in line:
            continue
        key, val = line.split(':', 1)
        key = key.strip()
        val = val.strip()
        if not val:
            note[key] = []
            current_list_key = key
        elif val.startswith('[') and val.endswith(']'):
            inner = val[1:-1].strip()
            note[key] = [part.strip().strip('\'"') for part in inner.split(',') if part.strip()] if inner else []
        else:
            note[key] = val.strip('\'"')
    return note


# 按已存在的国家笔记为报道填写对应入口。
def resolve_country_links(items):
    candidates = []
    for path in sorted((ROOT / 'site' / 'countries').glob('*.md')):
        front_matter = re.match(r'\A---[ \t]*\n(.*?)\n---[ \t]*(?:\n|$)', path.read_text(encoding='utf-8'), re.S)
        if not front_matter:
            continue
        note = parse_front_matter(front_matter[1])
        permalink = re.fullmatch(r'/countries/([a-z0-9]+(?:-[a-z0-9]+)*)/', note.get('permalink') or '')
        if note.get('layout') != 'country' or not permalink:
            continue
        name = (note.get('country_name') or note['title']).split('（', 1)[0].strip()
        for prefix in [name, *(note.get('country_aliases') or [])]:
            candidates.append((prefix, permalink[1]))

    candidates.sort(key=lambda entry: -len(entry[0]))
    links = {}
    for item in items:
        place = item['location'].strip()
        match = next((entry for entry in candidates if place.startswith(entry[0])), None)
        if match and not re.match(r'\s*[—–-]', place[len(match[0]):]):
            links[item['id']] = match[1]
    return links


# 只有明确授权且目标日期匹配时，才允许替换已有一期。
def validate_replacement(request, existing):
    """Allow an explicitly authorised replacement of exactly one known edition."""
    expected = request.get('replaceRequestId')
    if not isinstance(expected, str) or not expected or expected != existing.get('requestId'):
        raise ValueError('daily archive already exists; matching replaceRequestId required')


# 汇总全部历史归档，生成按国家笔记 slug 倒序排列的世界切片索引，供国家笔记页底部展示。
def build_country_index(archive_dir):
    legacy_path = ROOT / 'site/_data/world_notes_country_links.json'
    legacy_links = json.loads(legacy_path.read_text(encoding='utf-8')) if legacy_path.exists() else {}
    by_country = {}
    for path in sorted(archive_dir.glob('*.json'), reverse=True):
        edition = json.loads(path.read_text(encoding='utf-8'))
        report_date = edition.get('reportDate') or path.stem
        links = edition.get('countryLinks')
        if links is None:
            links = legacy_links
        for item in edition.get('items') or []:
            slug = links.get(item.get('id'))
            if not slug:
                continue
            by_country.setdefault(slug, []).append({
                'date': report_date,
                'id': item['id'],
                'title': item['title'],
            })
    return {slug: by_country[slug] for slug in sorted(by_country)}


# 读取发布请求，校验后保存当期、日期归档与历史索引。
def main():
    request = json.loads((DATA / 'world-notes-publish-request.json').read_text())
    request_id = request.get('requestId', '')
    if not isinstance(request_id, str) or not re.fullmatch(r'[A-Za-z0-9._-]+', request_id):
        raise ValueError('invalid requestId')
    payload = request['payload']
    report_date = payload.get('reportDate', '')
    date.fromisoformat(report_date)
    archive = DATA / 'world-notes/archive' / f'{report_date}.json'
    if archive.exists():
        existing = json.loads(archive.read_text())
        if existing.get('requestId') == request_id and existing.get('items') == payload['items']:
            print('Already published this request')
            return
        validate_replacement(request, existing)
    elif request.get('replaceRequestId'):
        raise ValueError('cannot replace an archive that does not exist')
    validate(payload)
    current_path = DATA / 'world-notes.json'
    if current_path.exists() and json.loads(current_path.read_text())['reportDate'] > report_date:
        raise ValueError('cannot replace newer edition')
    # Catch repeated stories even when a new item ID was assigned.
    for path in (DATA / 'world-notes/archive').glob('*.json'):
        if path == archive:
            continue  # The explicitly authorised edition being replaced.
        previous = json.loads(path.read_text())
        if (date.fromisoformat(report_date) - date.fromisoformat(previous['reportDate'])).days > 14:
            continue
        for old in previous['items']:
            for item in payload['items']:
                if old['id'] == item['id'] or old['title'] == item['title']:
                    raise ValueError('recent item already published')
    payload['countryLinks'] = resolve_country_links(payload['items'])
    payload['requestId'] = request_id
    payload['publishedAt'] = datetime.now(ZoneInfo('Asia/Shanghai')).isoformat()
    if request.get('replaceRequestId'):
        payload['supersedesRequestId'] = request['replaceRequestId']
    payload.pop('initialEdition', None)
    archive.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(payload, ensure_ascii=False, indent=2) + '\n'
    archive.write_text(text)
    current_path.write_text(text)
    dates = sorted((path.stem for path in archive.parent.glob('*.json')), reverse=True)
    (DATA / 'world-notes/index.json').write_text(json.dumps({'dates': dates}, indent=2) + '\n')
    by_country = build_country_index(archive.parent)
    (DATA / 'world-notes/by-country.json').write_text(
        json.dumps(by_country, ensure_ascii=False, indent=2) + '\n', encoding='utf-8'
    )
    print(f'Published {report_date} / {request_id}')


if __name__ == '__main__':
    main()
