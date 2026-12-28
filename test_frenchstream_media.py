"""Tests hors réseau pour la migration Films & Séries vers french-stream.net."""
from unittest.mock import AsyncMock

import pytest

from test_api_v1 import client, DETAIL
from services import api_catalog as c
from scraper import frenchstream_parser as fp

FS_LIST_HTML = """
<div id="dle-content">
  <div class="short"><div class="short-in nl">
    <div class="short-year"><a>2026</a></div>
    <span id="desc-15141436" style="display:none;">Un conte de Noël sombre.</span>
    <span class="film-version"><a href="/index.php?do=xfsearch&amp;xfname=version-film&amp;xf=VF%2BVOSTFR">VF+VOSTFR</a></span>
    <a alt="Scrooge" class="short-poster img-box" href="/index.php?newsid=15141436">
      <img src="https://image.tmdb.org/t/p/w300/scrooge.jpg" alt="Scrooge"/>
    </a>
    <div class="short-title">Scrooge</div>
  </div></div>
</div>
<nav class="bottom-nav"><div class="pagi-nav"><span class="navigation">
  <span>1</span>
  <a href="/index.php?cstart=2&amp;do=cat&amp;category=films">2</a>
  <a href="/index.php?cstart=5&amp;do=cat&amp;category=films">5</a>
</span></div></nav>
"""

FS_SERIES_LIST_HTML = """
<div id="dle-content">
  <div class="short"><div class="short-in nl">
    <div class="short-year">2026</div>
    <span id="desc-15127125" style="display:none;">Rebecca quitte Chicago.</span>
    <span class="film-version"><a href="/index.php?do=xfsearch&amp;xfname=version-serie&amp;xf=VF%2BVOSTFR">VF+VOSTFR</a></span>
    <a alt="Hope Valley: 1874 - Saison 1" class="short-poster img-box" href="/index.php?newsid=15127125">
      <img src="https://image.tmdb.org/t/p/w342/hv.jpg" alt="Hope Valley"/>
    </a>
    <div class="short-title">Hope Valley: 1874 - Saison 1</div>
  </div></div>
</div>
<nav class="bottom-nav"><div class="pagi-nav"><span class="navigation"><span>1</span></span></div></nav>
"""

FS_MOVIE_FICHE = """
<div data-affiche="https://image.tmdb.org/t/p/w300/scrooge.jpg">
  <h1 id="s-title">Scrooge - 2026</h1>
  <div class="genres"><a>Fantastique</a><a>Comédie</a></div>
  <div class="fdesc">Résumé du film Scrooge en streaming complet vf et vostfr hd vod gratuit sans limite et sans inscription Ebenezer Scrooge affronte ses fantômes.</div>
  <a href="/index.php?do=xfsearch&amp;xfname=version-film&amp;xf=VF2">VF2</a>
</div>
"""

FS_SERIES_FICHE = """
<div data-affiche="https://image.tmdb.org/t/p/w342/hv.jpg">
  <h1 id="s-title">Hope Valley: 1874 - Saison 1</h1>
  <div class="fdesc">Rebecca Clarke voyage vers l'Ouest canadien.</div>
</div>
"""

FS_FILM_API = {
    "players": {
        "vidzy": {"default": "https://vidzy.org/embed-abc.html"},
        "uqload": {
            "default": "https://uqload.vc/embed-1.html",
            "vostfr": "https://uqload.vc/embed-2.html",
            "vff": "https://uqload.vc/embed-1.html",
        },
        "bad": {"default": "javascript:alert(1)"},
    },
    "meta": {"affiche": "https://image.tmdb.org/t/p/w300/scrooge.jpg"},
}

FS_SERIES_EPS = {
    "vf": {"1": {"premium": "https://fsvid.lol/embed-vf1.html", "vidzy": "https://vidzy.org/embed-vf1.html"}},
    "vostfr": {"1": {"premium": "https://fsvid.lol/embed-vo1.html"}, "2": {"vidzy": "https://vidzy.org/embed-vo2.html"}},
    "vo": {},
}

FS_AJAX_SEARCH = """
<div class='search-item' onclick="location.href='/15141436-scrooge.html'">
  <div class='search-poster'><img src='https://image.tmdb.org/t/p/w300/scrooge.jpg' alt='Scrooge'></div>
  <div class='search-info'><div class='search-title'>Scrooge (2026)</div></div>
</div>
<div class='search-item search-series' data-seasons='[{"n":1,"l":"/15127125-hope-valley-1874-saison-1.html","p":"https://image.tmdb.org/t/p/w342/hv.jpg"}]'>
  <div class='search-poster'><img src='https://image.tmdb.org/t/p/w342/hv.jpg' alt='Hope Valley'></div>
  <div class='search-info'><div class='search-title'>Hope Valley: 1874 - série</div></div>
</div>
"""


@pytest.fixture(autouse=True)
def mock_fs(monkeypatch):
    monkeypatch.setenv("MOVIES_SERIES_SOURCE", "frenchstream")
    async def fake_html(path, params=None):
        return FS_SERIES_LIST_HTML if (path.startswith("/s-tv/") or "-serie-" in path or "category=" in path) else FS_LIST_HTML
    monkeypatch.setattr(c.fc, "frenchstream_get_html", AsyncMock(side_effect=fake_html))
    monkeypatch.setattr(c.fc, "frenchstream_get_fiche", AsyncMock(side_effect=lambda nid: FS_MOVIE_FICHE if nid == 15141436 else FS_SERIES_FICHE))
    monkeypatch.setattr(c.fc, "frenchstream_get_film_api", AsyncMock(side_effect=lambda nid: FS_FILM_API if nid == 15141436 else {"players": {}, "meta": {"affiche": "https://image.tmdb.org/t/p/w342/hv.jpg"}}))
    monkeypatch.setattr(c.fc, "frenchstream_get_json", AsyncMock(side_effect=lambda nid: FS_SERIES_EPS if nid == 15127125 else {"vf": {}, "vostfr": {}, "vo": {}}))
    monkeypatch.setattr(c.fc, "frenchstream_search_ajax", AsyncMock(return_value=FS_AJAX_SEARCH))
    monkeypatch.setattr(c.dc, "voirdrama_get_html", AsyncMock(return_value='<main id="main"></main>'))
    monkeypatch.setattr(c.ac, "voiranime_get_html", AsyncMock(return_value=DETAIL))


def test_parsers_unit():
    assert fp.make_fs_slug("Scrooge", 15141436) == "scrooge-15141436"
    assert fp.extract_fs_newsid("scrooge-15141436") == 15141436
    assert fp.extract_fs_newsid("scrooge-vf2") is None

    movies = fp.parse_frenchstream_media_list(FS_LIST_HTML, "movie")
    assert len(movies) == 1
    assert movies[0]["slug"] == "scrooge-15141436"
    assert movies[0]["version"] == "VF / VOSTFR"
    assert movies[0]["synopsis"] == "Un conte de Noël sombre."
    assert fp.parse_frenchstream_last_page(FS_LIST_HTML) == 5

    srvs = fp.parse_frenchstream_film_servers(FS_FILM_API)
    urls = [s["server_link"] for s in srvs]
    assert urls.count("https://uqload.vc/embed-1.html") == 1
    assert "https://uqload.vc/embed-2.html" in urls

    s_items = fp.parse_frenchstream_ajax_search(FS_AJAX_SEARCH)
    assert len(s_items) == 2
    assert s_items[0]["type"] == "movie" and s_items[0]["newsid"] == 15141436
    assert s_items[1]["type"] == "series" and s_items[1]["newsid"] == 15127125

    detail = fp.parse_frenchstream_detail(FS_MOVIE_FICHE, 15141436, "scrooge-15141436", "movie", FS_FILM_API)
    assert detail["title"] == "Scrooge"
    assert detail["year"] == "2026"
    assert detail["genres"] == ["Fantastique", "Comédie"]
    assert detail["synopsis"] == "Ebenezer Scrooge affronte ses fantômes."


def test_movies_and_series_listings(client):
    rm = client.get("/api/v1/movies?page=1")
    assert rm.status_code == 200
    dm = rm.json()
    assert dm["items"][0]["source"] == "frenchstream"
    assert dm["items"][0]["slug"] == "scrooge-15141436"
    assert dm["pagination"] == {"page": 1, "has_next": True, "total_pages": 5}

    rs = client.get("/api/v1/series?page=1")
    assert rs.status_code == 200
    ds = rs.json()
    assert ds["items"][0]["source"] == "frenchstream"
    assert ds["items"][0]["slug"] == "hope-valley-1874-saison-1-15127125"


def test_movie_detail_and_playback(client):
    rd = client.get("/api/v1/titles/movie/scrooge-15141436")
    assert rd.status_code == 200
    d = rd.json()
    assert d["source"] == "frenchstream"
    assert d["first_episode_id"] == "15141436"

    rp = client.get("/api/v1/playback/movie/scrooge-15141436/15141436")
    assert rp.status_code == 200
    srvs = rp.json()["servers"]
    assert len(srvs) == 3
    assert all(s["url"].startswith("https://") for s in srvs)


def test_legacy_coflix_slug_resolves(client):
    rd = client.get("/api/v1/titles/movie/scrooge-vf2")
    assert rd.status_code == 200
    assert rd.json()["title"] == "Scrooge"
    assert rd.json()["first_episode_id"] == "15141436"


def test_series_detail_and_merged_playback(client):
    rd = client.get("/api/v1/titles/series/hope-valley-1874-saison-1-15127125")
    assert rd.status_code == 200
    d = rd.json()
    assert d["source"] == "frenchstream"
    assert [e["id"] for e in d["episodes"]] == ["1", "2"]
    assert d["episodes"][0]["version"] == "VF / VOSTFR"

    rp = client.get("/api/v1/playback/series/hope-valley-1874-saison-1-15127125/1")
    assert rp.status_code == 200
    srvs = rp.json()["servers"]
    assert len(srvs) == 3
    assert {s["version"] for s in srvs} == {"VF", "VOSTFR"}


def test_search_uses_frenchstream_ajax(client):
    r = client.get("/api/v1/search?q=scrooge&type=movie")
    assert r.status_code == 200
    items = r.json()["items"]
    assert len(items) == 1 and items[0]["slug"] == "scrooge-15141436"


def test_home_hero_and_top_use_frenchstream(client):
    r = client.get("/api/v1/home?top=day")
    assert r.status_code == 200
    sec = r.json()["sections"]
    assert sec["hero"]["status"] == "ok" and sec["hero"]["items"][0]["slug"] == "scrooge-15141436"
    assert sec["movies"]["status"] == "ok"
    assert sec["series"]["status"] == "ok"
    assert sec["top"]["status"] == "ok"


def test_series_genres_use_frenchstream_categories(client):
    rg = client.get("/api/v1/genres?type=series")
    assert rg.status_code == 200
    slugs = [g["slug"] for g in rg.json()["items"]]
    assert "action" in slugs and "biopic" in slugs and "western" not in slugs

    rs = client.get("/api/v1/series?genre=action&page=1")
    assert rs.status_code == 200
    assert rs.json()["items"][0]["type"] == "series"
    c.fc.frenchstream_get_html.assert_awaited_with("/action-serie-/")

    assert client.get("/api/v1/series?genre=western").status_code == 422

    # Page 2 uses DLE cstart URL format
    FS_SERIES_MULTI = FS_SERIES_LIST_HTML.replace("<span>1</span>", "<span>1</span><a href=\"/index.php?cstart=2&amp;do=cat&amp;category=action-serie-\">2</a>")
    c.fc.frenchstream_get_html.side_effect = AsyncMock(return_value=FS_SERIES_MULTI)
    rs2 = client.get("/api/v1/series?genre=action&page=2")
    assert rs2.status_code == 200
    c.fc.frenchstream_get_html.assert_awaited_with("/index.php?cstart=2&do=cat&category=action-serie-")
