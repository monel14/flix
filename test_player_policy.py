from types import SimpleNamespace

import pytest

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from starlette.testclient import TestClient

from services.player_policy import VIDZY_SANDBOX, player_sandbox
from services.templates import TEMPLATES_DIR, static_url


def make_server(name: str, link: str):
    return SimpleNamespace(
        server_name=name,
        server_link=link,
        server_type="embed",
        version="",
    )


def test_player_sandbox_disabled():
    # Tous les lecteurs (Vidzy, MyTV, VOE, Vidmoly, etc.) n'ont plus de sandbox
    assert player_sandbox(make_server("Serveur #1", "https://vidzy.cc/embed-123.html")) == ""
    assert player_sandbox(make_server("Vidzy", "https://vidzy.cc/e/abc")) == ""
    assert player_sandbox(make_server("MyTV", "https://mytv.to/e/abc")) == ""
    assert player_sandbox(make_server("Serveur My TV", "https://example.com/embed")) == ""
    assert player_sandbox(make_server("Mail.ru", "https://my.mail.ru/video/embed/abc")) == ""
    assert player_sandbox(make_server("VOE", "https://voe.sx/e/abc")) == ""
    assert player_sandbox(make_server("Vidmoly", "https://vidmoly.to/e/abc")) == ""
    assert player_sandbox(make_server("Streamtape", "https://streamtape.com/e/abc")) == ""
    assert player_sandbox(make_server("Lecteur inconnu", "https://example.test/embed")) == ""


def test_player_templates_render_without_sandbox():
    app = FastAPI()
    app.mount("/static", StaticFiles(directory=str(TEMPLATES_DIR.parent / "static")), name="static")

    env = Jinja2Templates(directory=str(TEMPLATES_DIR))
    env.env.globals["str"] = str
    env.env.globals["player_sandbox"] = player_sandbox
    env.env.globals["static_url"] = static_url

    servers = [
        make_server("Vidzy", "https://vidzy.cc/embed-1"),
        make_server("VOE", "https://voe.sx/e/2"),
        make_server("MyTV", "https://my.mail.ru/video/embed/3"),
        make_server("Inconnu", "https://example.test/4"),
    ]

    @app.get("/player", response_class=HTMLResponse)
    async def player_page(request: Request):
        return env.TemplateResponse(request, "player.html", {
            "film": {"title": "Test", "image": ""},
            "slug": "test",
            "episode_id": "1",
            "servers": servers,
            "default_server": servers[0],
            "current_ep": None,
            "episodes": [],
            "prev_ep": None,
            "next_ep": None,
            "seo": None,
        })

    @app.get("/anime-player", response_class=HTMLResponse)
    async def anime_player_page(request: Request):
        return env.TemplateResponse(request, "anime_player.html", {
            "anime": {"title": "Test", "image": ""},
            "slug": "test",
            "episode_slug": "episode-1",
            "servers": servers,
            "default_server": servers[0],
            "current_ep": None,
            "episodes": [],
            "prev_ep": None,
            "next_ep": None,
            "seo": None,
        })

    @app.get("/drama-player", response_class=HTMLResponse)
    async def drama_player_page(request: Request):
        return env.TemplateResponse(request, "drama_player.html", {
            "drama": {"title": "Test", "image": ""},
            "slug": "test",
            "episode_slug": "episode-1",
            "servers": servers,
            "default_server": servers[0],
            "current_ep": None,
            "episodes": [],
            "prev_ep": None,
            "next_ep": None,
            "seo": None,
        })

    client = TestClient(app)
    for path in ("/player", "/anime-player", "/drama-player"):
        response = client.get(path)
        assert response.status_code == 200, response.text
        html = response.text
        assert 'data-link="https://vidzy.cc/embed-1"' in html
        assert 'data-sandbox' not in html
        assert 'sandbox="' not in html
        assert "frame.src = link;" in html
        assert "/static/flix-autoplay.js?v=" in html


def test_static_url_helper():
    url = static_url("flix-autoplay.js")
    assert url.startswith("/static/flix-autoplay.js?v=")
    assert len(url.split("?v=")[1]) >= 8


def test_service_worker_dynamic_generation():
    from services.sw import generate_service_worker, get_sw_assets, get_sw_cache_name
    assets = get_sw_assets()
    assert len(assets) >= 15
    assert all("?v=" in asset for asset in assets)
    cache_name = get_sw_cache_name(assets)
    assert cache_name.startswith("nokatv-shell-")
    content = generate_service_worker()
    assert f"const STATIC_CACHE = '{cache_name}';" in content
    assert "/static/style.css?v=" in content




# ---------------------------------------------------------------------------
# Priorisation des serveurs et détection de type de flux
#
# Régression : le commit 43d97c6 (« revert ad-mitigation ») a supprimé
# `prioritize_servers` et `detect_stream_type` de services/player_policy.py
# tout en laissant leurs appels dans routes/player.py (lignes 81 et 129) et
# services/api_catalog.py. Résultat : NameError à chaque ouverture de lecteur
# et à chaque appel /api/servers. Ces tests verrouillent les deux fonctions.
# ---------------------------------------------------------------------------

from services.player_policy import detect_stream_type, prioritize_servers


def test_prioritize_servers_is_bound_in_player_module():
    """routes/player.py appelle prioritize_servers : le nom doit être lié.

    L'import du module réussit même quand le nom est absent (le NameError
    n'arrive qu'à l'appel, la référence étant dans un corps de fonction).
    On vérifie donc l'attribut du module, pas seulement l'import.
    """
    import routes.player
    assert hasattr(routes.player, "prioritize_servers"), (
        "prioritize_servers appelé par routes/player.py mais non défini/importé "
        "-> NameError sur /regarder/... et /api/servers/..."
    )


def test_detect_stream_type_is_bound_in_api_catalog():
    import services.api_catalog
    for name in ("detect_stream_type", "prioritize_servers"):
        assert hasattr(services.api_catalog, name), f"{name} non lié"


def test_prioritize_servers_callable_from_player():
    """Reproduit l'appel exact de routes/player.py:81 avec la clé server_link."""
    import routes.player
    servers = [{"server_name": "Vidzy", "server_link": "https://vidzy.org/e.html", "server_type": "embed"}]
    assert routes.player.prioritize_servers(servers) == servers


@pytest.mark.parametrize("link,declared,expected", [
    ("https://cdn.uqload.to/hls2/x/master.m3u8?t=1", "", "hls"),
    ("https://cdn.vidmoly.to/master.m3u8", "embed", "hls"),
    ("https://cdn.sendvid.com/v.mp4", "", "mp4"),
    ("https://x.example/clip.webm", "", "mp4"),
    ("https://vidzy.org/embed-abc.html", "embed", "embed"),
    ("https://x.example/page", "hls", "hls"),
    ("https://x.example/page", "", "embed"),
    ("", "", "embed"),
    ("javascript:alert(1)", "", "embed"),
])
def test_detect_stream_type(link, declared, expected):
    assert detect_stream_type(link, declared) == expected


def test_direct_streams_come_first():
    servers = [
        {"name": "Vidzy", "url": "https://vidzy.org/embed-a.html", "type": "embed"},
        {"name": "Uqload (Direct)", "url": "https://cdn.uqload.to/master.m3u8", "type": "hls"},
        {"name": "Sendvid", "url": "https://sendvid.com/embed/b", "type": "embed"},
    ]
    assert prioritize_servers(servers)[0]["name"] == "Uqload (Direct)"


def test_uqload_beats_vidzy_for_embeds():
    """uqload est extractible, vidzy est verrouillé par licence : uqload d'abord."""
    servers = [
        {"name": "Vidzy", "url": "https://vidzy.org/embed-a.html", "type": "embed"},
        {"name": "Uqload", "url": "https://uqload.vc/embed-b.html", "type": "embed"},
    ]
    assert [s["name"] for s in prioritize_servers(servers)] == ["Uqload", "Vidzy"]


def test_vidzy_is_last_among_embeds():
    servers = [
        {"name": "Vidzy", "url": "https://vidzy.org/embed-a.html", "type": "embed"},
        {"name": "Streamtape", "url": "https://streamtape.com/e/x", "type": "embed"},
        {"name": "Vidmoly", "url": "https://vidmoly.to/embed-c.html", "type": "embed"},
    ]
    assert prioritize_servers(servers)[-1]["name"] == "Vidzy"


def test_prioritize_is_idempotent_and_non_mutating():
    servers = [
        {"name": "Vidzy", "url": "https://vidzy.org/embed-a.html", "type": "embed"},
        {"name": "Uqload", "url": "https://uqload.vc/embed-b.html", "type": "embed"},
    ]
    before = [dict(s) for s in servers]
    once = prioritize_servers(servers)
    twice = prioritize_servers(once)
    assert [s["name"] for s in once] == [s["name"] for s in twice]
    assert servers == before, "la liste d'entrée ne doit pas être modifiée"


def test_prioritize_handles_empty_and_server_key_shape():
    assert prioritize_servers([]) == []
    servers = [
        {"server_name": "Vidzy", "server_link": "https://vidzy.org/embed-a.html", "type": "embed"},
        {"server_name": "Uqload", "server_link": "https://uqload.vc/embed-b.html", "type": "embed"},
    ]
    assert prioritize_servers(servers)[0]["server_name"] == "Uqload"
