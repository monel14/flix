import json
import cache as module
from services.sitemap_cache import inventory, remember

def test_cache_only_and_persistent(tmp_path, monkeypatch):
    monkeypatch.setattr(module, 'DB_PATH', tmp_path/'cache.db')
    module.cache.set('api:v1:catalog:coflix:https://example:list:movie:None:1', {'items':[{'slug':'test-film','type':'movie'}]}, -1)
    module.cache.set('frenchstream:catalog', [{'slug':'test-drama'}], -1)
    data=inventory()
    assert data['movie']==['/film/test-film']
    assert data['drama']==['/drama/test-drama?source=frenchstream']
    module.cache.purge_expired()
    assert inventory()==data

def test_invalid_blocked_and_dedup(tmp_path, monkeypatch):
    monkeypatch.setattr(module,'DB_PATH',tmp_path/'cache.db')
    monkeypatch.setattr('services.sitemap_cache.is_blocked', lambda slug: slug=='blocked')
    key='api:v1:catalog:voirdrama:https://example:list:None:latest:1'
    remember(key,{'items':[{'slug':'ok'},{'slug':'ok'},{'slug':'../bad'},{'slug':'blocked'}]})
    assert inventory()['drama']==['/drama/ok?source=voirdrama']

def test_voiranime_html_dict_items_and_cache_set_isolation(tmp_path, monkeypatch):
    monkeypatch.setattr(module, 'DB_PATH', tmp_path/'cache.db')
    monkeypatch.setattr('scraper.voiranime_parser.parse_voiranime_list', lambda html: [{'slug': 'solo-leveling'}])
    module.cache.set('api:v1:voiranime:list:1', '<html></html>', 60)
    assert inventory()['anime'] == ['/anime/solo-leveling']

    def boom(key, data):
        raise RuntimeError('sitemap boom')
    monkeypatch.setattr('services.sitemap_cache.remember', boom)
    module.cache.set('api:v1:home', {'ok': True}, 60)
    assert module.cache.get('api:v1:home') == {'ok': True}
