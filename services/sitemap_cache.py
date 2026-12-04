"""Cache-only discovery. Never invokes a network loader; inventory survives TTL cleanup."""
import json
import re
from urllib.parse import urlencode
from cache import _conn
from services.blocklist import is_blocked

KINDS = ('movie', 'series', 'anime', 'drama')

def discover(key, data):
    if 'playback:' in key or not (key.startswith('api:v1:') or key == 'frenchstream:catalog'):
        return []
    kind = ('drama' if 'voirdrama:' in key or key == 'frenchstream:catalog' or ':drama:' in key else
            'anime' if 'voiranime:' in key else 'movie' if ':movie:' in key else 'series' if ':series:' in key else None)
    source = 'frenchstream' if key == 'frenchstream:catalog' else 'voirdrama'
    if isinstance(data, str) and kind == 'anime':
        from scraper.voiranime_parser import parse_voiranime_list
        data = [{'slug': i['slug'], 'type': 'anime'} for i in parse_voiranime_list(data) if isinstance(i, dict) and i.get('slug')]
    rows = []
    def walk(value):
        if isinstance(value, list):
            for i in value: walk(i)
        elif isinstance(value, dict):
            slug = value.get('slug', '')
            typ = value.get('type', kind)
            if typ in KINDS and isinstance(slug, str) and re.fullmatch(r'[A-Za-z0-9_-]{1,200}', slug) and not is_blocked(slug):
                prefix = {'movie':'film','series':'film','anime':'anime','drama':'drama'}[typ]
                path = '/' + prefix + '/' + slug
                if typ == 'drama':
                    src = value.get('_source', value.get('source', source))
                    if src not in ('voirdrama','frenchstream'): src = source
                    path += '?' + urlencode({'source':src})
                rows.append((typ, slug, path))
            for field in ('items', 'data'):
                if isinstance(value.get(field), (dict,list)): walk(value[field])
    walk(data)
    return rows

def remember(key, data):
    rows = discover(key, data)
    if rows:
        with _conn() as conn:
            conn.execute('CREATE TABLE IF NOT EXISTS sitemap_inventory (kind TEXT, slug TEXT, path TEXT PRIMARY KEY)')
            conn.executemany('INSERT OR REPLACE INTO sitemap_inventory VALUES (?,?,?)', rows)

def inventory():
    with _conn() as conn:
        cached = conn.execute("SELECT key,data FROM cache WHERE key LIKE 'api:v1:%' OR key='frenchstream:catalog'").fetchall()
    for key, raw in cached:
        try: remember(key, json.loads(raw))
        except (ValueError, TypeError): continue
    with _conn() as conn:
        conn.execute('CREATE TABLE IF NOT EXISTS sitemap_inventory (kind TEXT, slug TEXT, path TEXT PRIMARY KEY)')
        rows = conn.execute('SELECT kind,slug,path FROM sitemap_inventory ORDER BY path').fetchall()
    return {kind: sorted({path for typ,slug,path in rows if typ == kind and not is_blocked(slug)}) for kind in KINDS}
