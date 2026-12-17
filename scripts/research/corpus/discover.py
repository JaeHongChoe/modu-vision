"""Search public repository metadata. Review provenance before creating a collection manifest."""

import argparse
from collections import Counter, defaultdict
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
import hashlib
import json
from pathlib import Path
import re
import time
from urllib.error import HTTPError, URLError
from urllib.parse import quote, unquote, urlencode, urljoin, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener
from urllib.robotparser import RobotFileParser

from collect import BROWSER_AGENT, check_space, download_slot, host_slot, write_json


TERMS = (
    'surface defect|industrial inspection|weld defect|casting defect|PCB defect|wafer defect|'
    'steel defect|fabric defect|textile defect|crack segmentation|corrosion detection|scratch detection|'
    'solar defect|electroluminescence|industrial X-ray|bottle defect|packaging defect|'
    'pharmaceutical inspection|tile defect|wood defect|leather defect|glass defect|'
    'bearing defect|gear defect|3D printing defect|additive manufacturing defect|'
    'injection moulding defect|quality control images|industrial anomaly|defect|anomaly|'
    'inspection|surface|weld|casting|PCB|wafer|steel|fabric|textile|crack|corrosion|scratch|solar|'
    'bottle|packaging|pharmaceutical|tile|wood|leather|glass|bearing|gear|3D printing|'
    'additive manufacturing|injection moulding|quality control|'
    '표면 결함|외관 검사|용접 결함|불량 이미지|表面缺陷|工业检测|焊缝缺陷|质量检测|'
    '外観検査|表面欠陥|溶接欠陥|品質検査|Oberflächenfehler|Sichtprüfung|Schweißnahtfehler|Qualitätskontrolle'
).split('|')
HOLDOUT = re.compile(
    r'mv[\W_]*tec|real[\W_]*iad|kolektor|colektor|\bksdd2?\b|\bmpdd\b|\bvisa\b|'
    r'cid[\W_]*20|defect[\W_]*spectrum|hss[\W_]*iad|'
    r'\bvision[-_ ](?:dataset|benchmark)\b', re.I)
RESTRICTED_ORIGINAL = re.compile(
    r'\b(?:severstal|deeppcb|pku[-_ ]market[-_ ]pcb|gdxray|deepcrack|crackforest|'
    r'crackseg9k|kaputt|elpv|insplad|isp[-_ ]ad|cableinspect[-_ ]ad)\b', re.I)
UNLICENSED_ORIGINAL = re.compile(
    r'\b(?:neu[-_ ](?:det|seg|cls)|gc10[-_ ]det|magnetic[-_ ]tile[-_ ]surface|'
    r'col?occurrence[-_ ]anomaly[-_ ]detection[-_ ]screw|mulsen[-_ ]ad)\b', re.I)
INSPECTION = re.compile(
    r'defect|anomal|inspect|quality control|fault detection|crack|corrosion|scratches|'
    r'결함|검사|불량|缺陷|检测|欠陥|検査|fehler|prüfung', re.I)
INDUSTRIAL = re.compile(
    r'industrial|manufactur|weld|casting|\bpcb\b|wafer|steel|metal|fabric|textile|'
    r'electroluminescence|photovoltaic|bottle|packaging|pharmaceutical|tile|wood|leather|'
    r'glass|bearing|gear|3d print|additive manufacturing|moulding|molding|'
    r'용접|외관|工业|焊缝|外観|溶接|Oberflächen|Schweiß', re.I)
LOWER = re.compile(r'concrete|pavement|bridge|asphalt|fruit|vegetable|medical|patient|clinical', re.I)
VISUAL = re.compile(r'image|vision|photo|visual|radiograph|x-ray|mask|bounding.box|rgb|'
                    r'object.detection|segmentation|이미지|영상|图像|画像|bild', re.I)
RESTRICTED = re.compile(
    r'by[- ]nc|by[- ]nd|non[- ]?commercial|no[- ]derivatives?|no derivative|all rights reserved|'
    r'(research|academic|educational) (purposes? |use )?only|only for (research|academic|educational)|'
    r'no commercial|commercial (use )?(is )?(prohibited|not allowed)|competition rules|'
    r'no (?:ai|machine learning) training|ai training (?:is )?prohibited|intel-research', re.I)
SYNTHETIC = re.compile(r'synthetic (image|dataset|render)|computer.generated|rendered (image|dataset)', re.I)
IMAGE = re.compile(r'\.(jpe?g|png|tiff?|bmp|pgm|webp)$', re.I)
ARCHIVE = re.compile(r'\.(zip|7z|rar|tar(?:\.(?:gz|xz|bz2|zst))?|tgz|parquet)$', re.I)
DATAVERSE = {
    'harvard': 'https://dataverse.harvard.edu',
    'borealis': 'https://borealisdata.ca',
    'dataverse-no': 'https://dataverse.no',
    'darus': 'https://darus.uni-stuttgart.de',
}
DOI_SOURCES = {
    '10.17632': 'mendeley', '10.4121': '4tu', '10.22000': 'radar',
    '10.25835': 'tib', '10.57760': 'sciencedb', '10.11922': 'sciencedb',
    '10.24406': 'fordatis', '10.18434': 'nist', '10.18419': 'darus', '10.5281': 'zenodo-doi',
}
SOURCES = (
    'huggingface', 'zenodo', 'figshare', 'dryad', 'osf', *DATAVERSE,
    'datacite', 'data.gov', 'eu', 'github', 'roboflow',
)


class Redirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise HTTPError(req.full_url, code, msg, headers, fp)


def robots_allows(parser, url):
    parsed = urlsplit(url)
    target = unquote(parsed.path or '/')
    if parsed.query:
        target += '?' + unquote(parsed.query)
    groups = [entry for entry in parser.entries if entry.applies_to(BROWSER_AGENT)]
    if not groups and parser.default_entry:
        groups = [parser.default_entry]
    matches = []
    for group in groups:
        for rule in group.rulelines:
            pattern = unquote(rule.path)
            if not pattern:
                continue
            expression = re.escape(pattern.rstrip('$')).replace(r'\*', '.*')
            if re.match(expression + ('$' if pattern.endswith('$') else ''), target):
                matches.append((len(pattern.replace('*', '').rstrip('$')), rule.allowance))
    return max(matches, default=(0, True))[1]


class Client:
    def __init__(self, root, cache, max_wait):
        self.root = root
        self.cache = cache
        self.max_wait = max_wait
        self.robots = {}
        self.next_request = {}
        self.opener = build_opener(Redirect())

    def request(self, url, body=None, robots=False, redirects=0):
        parsed = urlsplit(url)
        if parsed.scheme != 'https' or not parsed.hostname or parsed.username or parsed.password:
            raise ValueError('Only public HTTPS endpoints are supported')
        host = parsed.netloc
        if not robots:
            self.check_robots(url)
        for attempt in range(3):
            elapsed = self.next_request.get(host, 0) - time.monotonic()
            if elapsed > self.max_wait:
                raise RuntimeError('Retry-After exceeds configured wait')
            time.sleep(max(0, elapsed))
            try:
                with host_slot(self.root, url), download_slot(self.root):
                    self.next_request[host] = time.monotonic() + (7 if host == 'api.github.com' else 1)
                    request = Request(url, data=body, headers={
                        'User-Agent': BROWSER_AGENT,
                        'Accept': 'application/json, text/html;q=0.5',
                        'Content-Type': 'application/json',
                    })
                    with self.opener.open(request, timeout=18) as response:
                        data = response.read(16 * 1024 * 1024 + 1)
                        if len(data) > 16 * 1024 * 1024:
                            raise ValueError('Metadata response exceeds size limit')
                        return data.decode('utf-8'), dict(response.headers.items())
            except HTTPError as error:
                location = error.headers.get('Location')
                retry_after = error.headers.get('Retry-After')
                error.close()
                if error.code in {301, 302, 303, 307, 308} and location and redirects < 4:
                    return self.request(urljoin(url, location), body if error.code in {307, 308} else None,
                                        robots and urlsplit(urljoin(url, location)).netloc == host, redirects + 1)
                if error.code not in {429, 500, 502, 503, 504}:
                    raise
                wait = 2 ** (attempt + 1)
                if retry_after:
                    try:
                        wait = float(retry_after)
                    except ValueError:
                        wait = (parsedate_to_datetime(retry_after) - datetime.now(timezone.utc)).total_seconds()
                self.next_request[host] = max(self.next_request[host], time.monotonic() + wait)
                if attempt == 2 or wait > self.max_wait:
                    raise
            except (TimeoutError, URLError):
                if attempt == 2:
                    raise
                self.next_request[host] = time.monotonic() + 2 ** (attempt + 1)

    def check_robots(self, url):
        parsed = urlsplit(url)
        origin = f'{parsed.scheme}://{parsed.netloc}'
        if origin not in self.robots:
            parser = RobotFileParser()
            try:
                raw, _ = self.request(origin + '/robots.txt', robots=True)
                parser.parse(raw.splitlines())
            except HTTPError as error:
                if error.code not in {404, 410}:
                    self.robots[origin] = None
                    raise
                parser.parse([])
            self.robots[origin] = parser
        parser = self.robots[origin]
        if parser is None or not robots_allows(parser, url):
            raise PermissionError(f'robots prevented access to {parsed.netloc}{parsed.path}')
        delay = parser.crawl_delay(BROWSER_AGENT)
        if delay:
            self.next_request[parsed.netloc] = max(self.next_request.get(parsed.netloc, 0),
                                                   time.monotonic() + delay)

    def get(self, base, params=None, post=None, html=False):
        check_space(self.root)
        url = base + ('?' + urlencode(params) if params else '')
        body = json.dumps(post).encode() if post is not None else None
        key = hashlib.sha256(url.encode() + (body or b'')).hexdigest()
        path = self.cache / (key + '.json')
        if path.exists():
            value = json.loads(path.read_text(encoding="utf-8"))
            return value['result'], value['headers']
        raw, headers = self.request(url, body)
        result = raw if html else json.loads(raw)
        write_json(path, {'result': result, 'headers': headers, 'url': url, 'query': post})
        return result, headers


def license_class(licence, description):
    value = str(licence).lower()
    if RESTRICTED.search(value) or RESTRICTED.search(description):
        return 'C'
    if re.search(r'by[- /]sa|share.?alike|\b[al]?gpl\b|\bodbl\b', value):
        return 'B'
    if re.search(r'cc0|zero/1|public domain|public-domain|\bmit\b|apache|\bbsd\b|\bcc[- ]by\b|'
                 r'creativecommons.org/licenses/by/|creative commons attribution(?: 4\.0| 3\.0)', value):
        return 'A'
    return 'D'


def file_info(name, size=None, url='', checksum=''):
    return dict(name=name, bytes=size, url=url, checksum=checksum)


def record(source, key, title, url, licence='', description='', files=None, gated=False):
    description = re.sub('<[^>]+>', ' ', str(description or ''))
    text = f'{key} {title} {description}'
    files = files or []
    payload = [f for f in files if IMAGE.search(f['name']) or ARCHIVE.search(f['name'])]
    image_files = sum(bool(IMAGE.search(f['name'])) for f in payload)
    num_images = re.search(r'(?<![.\d])([1-9]\d{0,2}(?:,\d{3})+|[1-9]\d*)\s+(?:rgb |real |annotated |high-resolution )?(?:images|photographs)\b', description, re.I)
    visual = payload or VISUAL.search(text)
    relevant = visual and INSPECTION.search(text)
    score = 3 if relevant and INDUSTRIAL.search(text) else 1 if relevant and LOWER.search(text) else 0
    labels = [label for label, pattern in (
        ('boxes', r'bounding.box|\bcoco\b|pascal voc'),
        ('masks', r'\bmasks?\b|pixel.level|semantic segmentation|instance segmentation'),
        ('image_class', r'classification|class folders|train/good'),
    ) if re.search(pattern, text, re.I)]
    original = RESTRICTED_ORIGINAL.search(text)
    unlicensed = UNLICENSED_ORIGINAL.search(text)
    bucket = 'C' if original else license_class(licence, description)
    if unlicensed and bucket == 'A':
        bucket = 'D'
    capture = ('production' if re.search(r'production line|factory floor|industrial camera|in-line inspection',
                                         description, re.I) else
               'laboratory' if re.search(r'laborator|test rig|controlled experiment', description, re.I) else
               'unconfirmed')
    return dict(source=source, id=str(key), title=title, url=url, licence=licence,
                licence_class=bucket, relevance=score,
                restricted_original=original[0] if original else '', capture=capture,
                unlicensed_original=unlicensed[0] if unlicensed else '',
                holdout=bool(HOLDOUT.search(text)), synthetic=bool(SYNTHETIC.search(text)), gated=bool(gated),
                labels=labels, image_files=image_files if files else None,
                archives=len(payload) - image_files if files else None,
                payload_bytes=(sum(f['bytes'] for f in payload) if payload
                               and all(isinstance(f['bytes'], int) for f in payload) else None),
                reported_images=int(num_images[1].replace(',', '')) if num_images else None,
                description=description, files=files)


def search(client, source, term, page, size):
    get = client.get
    offset = (page - 1) * size
    if source == 'huggingface':
        url = 'https://huggingface.co/api/datasets'
        params = {'filter': term[4:]} if term.startswith('tag:') else {'search': term}
        rows, headers = get(url, {**params, 'limit': size, 'full': 'true'})
        for index in range(1, page):
            next_url = re.search(r'<([^>]+)>;\s*rel="next"', headers.get('Link', headers.get('link', '')))
            if not next_url:
                return [], False
            rows, headers = get(next_url[1])
        result = []
        for row in rows:
            key = row['id']
            tags = row.get('tags', [])
            licences = [tag[8:] for tag in tags if tag.startswith('license:')]
            result.append(record(source, key, key, f'https://huggingface.co/datasets/{key}',
                                 '; '.join(licences), ' '.join(tags),
                                 [file_info(f['rfilename'], f.get('size')) for f in row.get('siblings', [])],
                                 row.get('gated')))
        return result, 'rel="next"' in headers.get('Link', headers.get('link', ''))
    if source == 'zenodo':
        data, _ = get('https://zenodo.org/api/records', {
            'q': f'resource_type.type:dataset AND "{term}"', 'page': page, 'size': size})
        rows = data['hits']['hits']
        result = []
        for row in rows:
            meta = row['metadata']
            files = [file_info(f['key'], f['size'], f['links'].get('content') or f['links'].get('self'),
                               f.get('checksum', '')) for f in row.get('files', [])]
            result.append(record(source, row['id'], meta['title'], row['links']['html'],
                                 meta.get('license', {}).get('id', ''), meta.get('description'), files,
                                 meta.get('access_right') not in {None, 'open'}))
        return result, bool(data.get('links', {}).get('next'))
    if source == 'figshare':
        rows, _ = get('https://api.figshare.com/v2/articles/search', post={
            'search_for': term, 'limit': size, 'offset': offset, 'item_type': 3})
        return [record(source, row['id'], row['title'], row['url_public_html'],
                       description=' '.join(row.get('tags', []))) for row in rows], len(rows) == size
    if source == 'dryad':
        data, _ = get('https://datadryad.org/api/v2/search', {'q': term, 'page': page, 'per_page': size})
        rows = data['_embedded']['stash:datasets']
        return [record(source, row['identifier'], row['title'], 'https://doi.org/' + row['identifier'].removeprefix('doi:'),
                       row.get('license', ''), row.get('abstract')) for row in rows], bool(data.get('_links', {}).get('next'))
    if source == 'osf':
        data, _ = get('https://api.osf.io/v2/registrations/', {'filter[title]': term, 'page': page, 'page[size]': size})
        return [record(source, row['id'], row['attributes']['title'], row['links']['html'],
                       description=row['attributes'].get('description')) for row in data['data']], bool(data['links'].get('next'))
    if source in DATAVERSE:
        data, _ = get(DATAVERSE[source] + '/api/search', {'q': term, 'type': 'dataset', 'per_page': size, 'start': offset})
        data = data['data']
        return [record(source, row['global_id'], row['name'], row['url'], description=row.get('description'))
                for row in data['items']], offset + size < data['total_count']
    if source == 'datacite':
        prefixes = ' OR '.join(DOI_SOURCES)
        data, _ = get('https://api.datacite.org/dois', {
            'query': f'prefix:({prefixes}) AND types.resourceTypeGeneral:Dataset AND "{term}"',
            'page[number]': page, 'page[size]': size})
        result = []
        for item in data['data']:
            row = item['attributes']
            licence = '; '.join(x.get('rightsIdentifier') or x.get('rightsUri') or x.get('rights', '') for x in row.get('rightsList', []))
            prefix = item['id'].split('/', 1)[0]
            if prefix not in DOI_SOURCES or not row.get('titles'):
                continue
            result.append(record(DOI_SOURCES[prefix], item['id'], row['titles'][0]['title'], row['url'],
                                 licence, ' '.join(x['description'] for x in row.get('descriptions', []))))
        return result, bool(data['links'].get('next'))
    if source == 'github':
        data, _ = get('https://api.github.com/search/repositories', {
            'q': f'"{term}" dataset in:name,description', 'page': page, 'per_page': size})
        return [record(source, row['full_name'], row['name'], row['html_url'],
                       (row.get('license') or {}).get('spdx_id', ''), row.get('description'))
                for row in data['items'] if row.get('license')], offset + size < min(data['total_count'], 1000)
    if source == 'roboflow':
        raw, _ = get('https://universe.roboflow.com/search', {'q': term, 'p': page - 1}, html=True)
        paths = set(re.findall(r'(?:href="|https://universe\.roboflow\.com)/([\w-]+/[\w-]+)(?:["/])', raw))
        paths = {path for path in paths if not path.startswith(('static/', 'fonts/', 'assets/', 'search/'))}
        return [record(source, path, path, 'https://universe.roboflow.com/' + path)
                for path in sorted(paths)], len(paths) >= size
    if source == 'data.gov':
        # The current API requires an API key. The public catalogue still provides record links.
        raw, _ = get('https://catalog.data.gov/', {'q': term, 'page': page}, html=True)
        links = dict(re.findall(r'href="/dataset/([\w-]+)"[^>]*>\s*([^<]+)', raw))
        return [record(source, key, title.strip(), 'https://catalog.data.gov/dataset/' + key)
                for key, title in links.items()], bool(links) and 'rel="next"' in raw
    data, _ = get('https://data.europa.eu/api/hub/search/search',
                  {'q': term, 'filters': 'dataset', 'limit': size, 'page': page - 1})
    rows = data['result']['results']
    return [record(source, row['id'], row['title'].get('en') or next(iter(row['title'].values()), ''),
                   'https://data.europa.eu/data/datasets/' + row['id'],
                   description=' '.join((row.get('description') or {}).values())) for row in rows], len(rows) == size


def enrich(client, row):
    source = row['source']
    key = row['id']
    title, licence, description, gated = (row[field] for field in ('title', 'licence', 'description', 'gated'))
    files = row['files']
    if source == 'figshare':
        detail, _ = client.get(f'https://api.figshare.com/v2/articles/{key}')
        licence = (detail.get('license') or {}).get('name', '')
        description = detail.get('description', '')
        files = [file_info(f['name'], f.get('size'), f.get('downloadUrl', ''),
                           f.get('supplied_md5', '')) for f in detail.get('files', [])]
        gated = detail.get('is_metadata_record') or detail.get('is_embargoed')
    elif source == 'mendeley':
        versioned_id = key.split('/', 1)[1]
        if '.' not in versioned_id:
            return row
        dataset, version = versioned_id.rsplit('.', 1)
        detail, _ = client.get(f'https://data.mendeley.com/public-api/datasets/{dataset}/files',
                               {'folder_id': 'root', 'version': version})
        files = [file_info(f['filename'], f.get('size'), f['content_details'].get('download_url', ''),
                           f['content_details'].get('sha256_hash', ''))
                 for f in detail if f.get('content_details')]
    elif source in DATAVERSE:
        detail, _ = client.get(DATAVERSE[source] + '/api/datasets/:persistentId/',
                               {'persistentId': key})
        version = detail['data']['latestVersion']
        licence = (version.get('license') or {}).get('name', '')
        description += ' ' + (version.get('termsOfUse') or '')
        for item in version.get('files', []):
            f = item['dataFile']
            gated = gated or item.get('restricted', False)
            files.append(file_info(f['filename'], f.get('filesize'),
                                   f'{DATAVERSE[source]}/api/access/datafile/{f["id"]}',
                                   f.get('checksum', {}).get('value', '')))
    elif source == 'huggingface':
        detail, _ = client.get(f'https://huggingface.co/api/datasets/{quote(key)}', {'blobs': 'true'})
        card = detail.get('cardData') or {}
        licence = card.get('license') or licence
        description += ' ' + str(card.get('pretty_name') or '')
        revision = detail.get('sha', 'main')
        raw, _ = client.get(f'https://huggingface.co/datasets/{quote(key)}/raw/{revision}/README.md', html=True)
        description += ' ' + raw
        files = [file_info(f['rfilename'], f.get('size'),
                           f'https://huggingface.co/datasets/{quote(key)}/resolve/{revision}/{quote(f["rfilename"])}',
                           (f.get('lfs') or {}).get('sha256', '')) for f in detail.get('siblings', [])]
        gated = detail.get('gated') or gated
    elif source == 'github':
        detail, _ = client.get(f'https://api.github.com/repos/{quote(key)}/git/trees/HEAD',
                               {'recursive': 1})
        files = [file_info(f['path'], f.get('size')) for f in detail['tree']
                 if f['type'] == 'blob' and (ARCHIVE.search(f['path']) or IMAGE.search(f['path'])
                                             or Path(f['path']).stem.lower() in {'license', 'licence'})]
    elif source == 'roboflow':
        raw, _ = client.get(row['url'], html=True)
        clean = re.sub(r'<[^>]+>', ' ', raw)
        licence_match = re.search(r'\b(?:CC\s?BY(?:[- ]NC)?(?:[- ]SA|[- ]ND)?\s?[34]\.0|CC0|Public Domain)\b',
                                  clean, re.I)
        licence = licence_match[0] if licence_match else ''
        description = clean[:20000]
    else:
        return row
    detail = record(source, key, title, row['url'], licence, description, files, gated)
    detail['detail_checked'] = True
    return detail


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', required=True, type=Path)
    parser.add_argument('--output', required=True, type=Path)
    parser.add_argument('--source', nargs='+', choices=SOURCES, default=SOURCES)
    parser.add_argument('--term', nargs='+', default=TERMS)
    parser.add_argument('--pages', type=int, default=3, help='Page cap per term and source')
    parser.add_argument('--max-wait', type=int, default=60)
    parser.add_argument('--details', type=int, default=0, help='Enrich this many screened records per source')
    options = parser.parse_args()
    options.output.mkdir(parents=True, exist_ok=True)
    cache = options.output / 'responses'
    cache.mkdir(exist_ok=True)
    client = Client(options.root, cache, options.max_wait)
    records = {}
    queries = []
    for source in options.source:
        terms = options.term
        if source == 'huggingface':
            terms = [*terms, 'tag:anomaly-detection', 'tag:defect-detection', 'tag:industrial']
        for term in terms:
            for page in range(1, options.pages + 1):
                status = dict(source=source, term=term, page=page)
                stop_source = False
                try:
                    rows, more = search(client, source, term, page, 50)
                    status.update(found=len(rows), capped=more and (page == options.pages))
                    for row in rows:
                        records[(row['source'], row['id'])] = row
                    if source == 'roboflow' and not rows:
                        status['note'] = 'No public project links in the returned search HTML'
                except (ValueError, KeyError, TypeError, OSError, RuntimeError) as error:
                    status['error'] = str(error)
                    more = False
                    stop_source = isinstance(error, PermissionError) or (
                        isinstance(error, HTTPError) and error.code in {401, 403, 429})
                queries.append(status)
                print(json.dumps(status, ensure_ascii=False), flush=True)
                if not more:
                    break
            if stop_source:
                break
        publishers = sorted(set(DOI_SOURCES.values())) if source == 'datacite' else (source,)
        for publisher in publishers:
            candidates = [row for row in records.values() if row['source'] == publisher
                          and (row['relevance'] or publisher == 'roboflow')
                          and not row['holdout'] and not row.get('detail_checked')]
            candidates.sort(key=lambda row: (-row['relevance'], row['id']))
            for row in candidates[:options.details]:
                try:
                    records[(publisher, row['id'])] = enrich(client, row)
                except (ValueError, KeyError, TypeError, OSError, RuntimeError) as error:
                    print(json.dumps(dict(source=publisher, id=row['id'], detail_error=str(error))), flush=True)
        counts = defaultdict(Counter)
        for row in records.values():
            tally = counts[row['source']]
            tally['found'] += 1
            if row['relevance']:
                tally['relevant'] += 1
                tally[row['licence_class']] += 1
                tally['candidate_images'] += row['reported_images'] or row['image_files'] or 0
                tally['unknown_image_count'] += not (row['reported_images'] or row['image_files'])
        ranked = sorted(records.values(), key=lambda row: (
            row['holdout'] or row['licence_class'] == 'C' or row['synthetic'],
            -row['relevance'], row['capture'] == 'laboratory',
            -bool(set(row['labels']) & {'boxes', 'masks'}), -bool(row['labels']),
            row['capture'] != 'production', -(row['reported_images'] or row['image_files'] or 0),
            row['source'], row['id']))
        write_json(options.output / 'records.json', ranked)
        write_json(options.output / 'discovery-summary.json', {'sources': counts, 'queries': queries})


if __name__ == '__main__':
    main()
