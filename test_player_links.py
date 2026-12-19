"""Tests du routage des liens player et de l'enrichissement direct."""
import pytest

from services.player_links import direct_count, is_direct, prepare_servers


def test_is_direct_detects_streams():
    assert is_direct({"server_link": "https://cdn.uqload.to/hls2/x/master.m3u8"}) is True
    assert is_direct({"server_link": "https://cdn.sendvid.com/v.mp4"}) is True
    assert is_direct({"server_link": "https://vidzy.org/embed-a.html"}) is False
    assert is_direct({"server_link": ""}) is False


def test_prepare_servers_keeps_embed_untouched():
    servers = [{"server_name": "Vidzy", "server_link": "https://vidzy.org/embed-a.html", "server_type": "embed"}]
    out = prepare_servers(servers)
    assert out[0]["is_direct"] is False
    assert out[0]["player_src"] == "https://vidzy.org/embed-a.html"
    assert out[0]["server_link"] == "https://vidzy.org/embed-a.html"


def test_prepare_servers_proxifies_uqload_stream():
    """Un flux uqload doit passer par le proxy (Referer forgé)."""
    url = "https://strm15.uqload.vc/hls2/04/06454/abc_l/index-v1-a1.m3u8?t=X"
    out = prepare_servers([{"server_name": "Uqload (Direct)", "server_link": url, "server_type": "hls"}])
    assert out[0]["is_direct"] is True
    assert out[0]["player_src"].startswith("/hls/")
    assert out[0]["server_link"] == url   # l'URL brute reste disponible


def test_prepare_servers_proxifies_current_vidzy_hls():
    """Vidzy signe aussi les URI enfants de son nouveau chemin /hls/."""
    url = "https://u14.vidzy.org/hls/otkceq7ytkeo/master.m3u8?s=sig&e=1797656237"
    out = prepare_servers([{"server_name": "Vidzy (Direct)", "server_link": url, "server_type": "hls"}])
    assert out[0]["is_direct"] is True
    assert out[0]["player_src"].startswith("/hls/")
    assert out[0]["server_link"] == url


def test_prepare_servers_proxifies_vidzy_hls2():
    url = "https://u14.vidzy.org/hls2/otkceq7ytkeo/master.m3u8?s=sig&e=1797656237"
    out = prepare_servers([{"server_name": "Vidzy (Direct)", "server_link": url, "server_type": "hls"}])
    assert out[0]["player_src"].startswith("/hls/")
    assert out[0]["server_link"] == url


def test_prepare_servers_leaves_open_cdn_alone():
    url = "https://cdn.example.com/video/master.m3u8"
    out = prepare_servers([{"server_name": "CDN", "server_link": url, "server_type": "hls"}])
    assert out[0]["is_direct"] is True
    assert out[0]["player_src"] == url    # aucun anti-hotlink connu : pas de proxy


def test_prepare_servers_does_not_mutate_input():
    servers = [{"server_name": "X", "server_link": "https://vidzy.org/e.html", "server_type": "embed"}]
    before = [dict(s) for s in servers]
    prepare_servers(servers)
    assert servers == before


def test_direct_count():
    servers = [
        {"server_link": "https://cdn.uqload.to/x/master.m3u8"},
        {"server_link": "https://vidzy.org/embed-a.html"},
        {"server_link": "https://cdn.sendvid.com/v.mp4"},
    ]
    assert direct_count(servers) == 2
