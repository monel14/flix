import asyncio
import base64
from services.stream_extractor import (
    enrich_servers_with_direct,
    identify_host,
    parse_direct_stream,
    resolve_server_name,
    unwrap_embed_url,
)


def test_identify_host():
    assert identify_host("https://sendvid.com/embed/abc123") == "sendvid"
    assert identify_host("https://vidmoly.to/embed-xyz.html") == "vidmoly"
    assert identify_host("https://vidmoly.net/embed-xyz.html") == "vidmoly"
    assert identify_host("https://uqload.to/embed-123.html") == "uqload"
    assert identify_host("https://uqload.vc/embed-123.html") == "uqload"
    assert identify_host("https://streamtape.com/e/123") is None
    assert identify_host("javascript:alert(1)") is None

    # fsprotect encapsule les embeds du catalogue Coflix : on couvre les deux
    # hôtes réellement rencontrés (vidmoly et uqload).
    for target, expected in (
        ("https://vidmoly.to/embed-abc.html", "vidmoly"),
        ("https://uqload.vc/embed-abc.html", "uqload"),
    ):
        inner = base64.urlsafe_b64encode(target.encode()).decode().rstrip("=")
        outer = base64.urlsafe_b64encode(f"url:{inner}|c|123|sig".encode()).decode().rstrip("=")
        wrapped = f"https://fsprotect.link/protect/embed.php?t={outer}"
        assert unwrap_embed_url(wrapped) == target
        assert identify_host(wrapped) == expected


def test_identify_host_vidzy():
    assert identify_host("https://vidzy.org/embed-abc.html") == "vidzy"
    assert identify_host("https://www.vidzy.org/embed-abc.html") == "vidzy"
    assert identify_host("https://u14.vidzy.org/hls2/s/x/master.m3u8") == "vidzy"
    # pas de correspondance sur un domaine qui imite
    assert identify_host("https://vidzy.org.evil.com/x") is None


def test_parse_direct_stream_vidzy():
    # Ancien format : le master est dans `var RU`.
    ancien = '<script>(function(){var RU="https://u14.vidzy.org/hls2/s/otkceq7ytkeo_n/master.m3u8";})();</script>'
    assert parse_direct_stream("vidzy", ancien) == (
        "https://u14.vidzy.org/hls2/s/otkceq7ytkeo_n/master.m3u8",
        "hls",
    )
    # Format live : SRC est une chaîne JS avec slashs échappés et signature s/e.
    actuel = r'<script>var TOK="sig-test",EXP="1797656237",SRC="https:\/\/u14.vidzy.org\/hls\/otkceq7ytkeo\/master.m3u8?s=sig-test&e=1797656237";</script>'
    assert parse_direct_stream("vidzy", actuel) == (
        "https://u14.vidzy.org/hls/otkceq7ytkeo/master.m3u8?s=sig-test&e=1797656237",
        "hls",
    )
    # repli générique : toute URL .m3u8 entre guillemets
    secours = 'player.load({src: "https://cdn.vidzy.org/x/master.m3u8?t=1"});'
    assert parse_direct_stream("vidzy", secours) == (
        "https://cdn.vidzy.org/x/master.m3u8?t=1",
        "hls",
    )
    assert parse_direct_stream("vidzy", "<html>rien</html>") is None


def test_probe_lenient_accepte_un_flux_lent(monkeypatch):
    """Un 200 lent ne doit pas condamner le flux ; un 403 doit le condamner."""
    import services.stream_extractor as se

    class _Rep:
        def __init__(self, code):
            self.status_code = code

    class _Client:
        def __init__(self, code):
            self.code = code

        async def get(self, *a, **k):
            return _Rep(self.code)

    async def run(code):
        monkeypatch.setattr(se.httpx, "AsyncClient", lambda **k: _Client(code))
        return await se._probe_stream_lenient("https://u14.vidzy.org/x/master.m3u8", "hls")

    assert asyncio.run(run(200)) is True
    assert asyncio.run(run(206)) is True
    assert asyncio.run(run(403)) is False


def test_parse_direct_stream_sendvid_vidmoly_uqload():
    sendvid_html = '<video><source src="https://cdn.sendvid.com/video.mp4?token=1" type="video/mp4"></video>'
    assert parse_direct_stream("sendvid", sendvid_html) == (
        "https://cdn.sendvid.com/video.mp4?token=1",
        "mp4",
    )

    sendvid_var = '<script>var video_source = "https://cdn2.sendvid.com/clip.mp4";</script>'
    assert parse_direct_stream("sendvid", sendvid_var) == (
        "https://cdn2.sendvid.com/clip.mp4",
        "mp4",
    )

    vidmoly_html = 'player.setup({sources: [{file:"https://edge.vidmoly.to/hls/master.m3u8?t=9"}]});'
    assert parse_direct_stream("vidmoly", vidmoly_html) == (
        "https://edge.vidmoly.to/hls/master.m3u8?t=9",
        "hls",
    )

    uqload_html = 'new Clappr.Player({sources: ["https://m12.uqload.to/abc/v.mp4"]});'
    assert parse_direct_stream("uqload", uqload_html) == (
        "https://m12.uqload.to/abc/v.mp4",
        "mp4",
    )

    packed_uqload = (
        "eval(function(p,a,c,k,e,d){return p}"
        "('2.3({4:[{5:\"6://7.8.9/a/b.1\"}]});',11,11,"
        "'|m3u8|jwplayer|setup|sources|file|https|strm5|uqload|vc|hls'.split('|')))"
    )
    assert parse_direct_stream("uqload", packed_uqload) == (
        "https://strm5.uqload.vc/hls/b.m3u8",
        "hls",
    )


def test_enrich_servers_with_direct_keeps_embed_fallback(monkeypatch):
    async def fake_extract(url, client=None):
        if "sendvid.com" in url:
            return ("https://cdn.sendvid.com/v.mp4", "mp4")
        if "vidmoly.to" in url:
            return ("https://cdn.vidmoly.to/master.m3u8", "hls")
        if "vidzy.org" in url:
            return ("https://u14.vidzy.org/hls2/s/x/master.m3u8", "hls")
        if "uqload.to" in url:
            return ("https://cdn.uqload.to/master.m3u8", "hls")
        return None

    monkeypatch.setattr("services.stream_extractor.extract_direct_stream", fake_extract)

    servers = [
        {"name": "Streamtape", "url": "https://streamtape.com/e/1", "type": "embed", "version": "VF"},
        {"name": "Sendvid", "url": "https://sendvid.com/embed/1", "type": "embed", "version": "VF"},
        {"name": "Vidzy", "url": "https://vidzy.org/embed-1.html", "type": "embed", "version": "VF"},
        {"name": "Uqload", "url": "https://uqload.to/embed-1.html", "type": "embed", "version": "VF"},
        {"name": "Vidmoly", "url": "https://vidmoly.to/embed-1.html", "type": "embed", "version": "VF"},
    ]

    enriched = asyncio.run(enrich_servers_with_direct(servers))
    assert [s["name"] for s in enriched] == [
        "Uqload (Direct)",
        "Vidzy (Direct)",
        "Vidmoly (Direct)",
        "Sendvid (Direct)",
        "Streamtape",
        "Sendvid",
        "Vidzy",
        "Uqload",
        "Vidmoly",
    ]
    assert enriched[0]["type"] == "hls"
    assert enriched[1]["type"] == "hls"
    assert enriched[2]["type"] == "hls"
    assert enriched[3]["type"] == "mp4"


def test_extract_direct_stream_vidzy_skips_blocking_probe(monkeypatch):
    import services.stream_extractor as se

    se.clear_direct_cache()
    html = r'<script>var TOK="sig-test",EXP="1797656237",SRC="https:\/\/u14.vidzy.org\/hls\/abc\/master.m3u8?s=sig-test&e=1797656237";</script>'

    class _Rep:
        status_code = 200
        text = html

    class _Client:
        async def get(self, *a, **k):
            return _Rep()

    async def boom(*a, **k):
        raise AssertionError("_probe_stream ne doit pas être appelé pour vidzy")

    monkeypatch.setattr(se, "_probe_stream", boom)
    res = asyncio.run(se.extract_direct_stream("https://vidzy.org/embed-abc.html", client=_Client()))
    assert res == ("https://u14.vidzy.org/hls/abc/master.m3u8?s=sig-test&e=1797656237", "hls")
    se.clear_direct_cache()


def test_extract_direct_stream_caches_results(monkeypatch):
    import services.stream_extractor as se

    se.clear_direct_cache()
    calls = {"n": 0}

    class _Rep:
        status_code = 200
        text = '<script>var RU="https://u14.vidzy.org/hls2/s/cache/master.m3u8";</script>'

    class _Client:
        async def get(self, *a, **k):
            calls["n"] += 1
            return _Rep()

    url = "https://vidzy.org/embed-cache.html"
    first = asyncio.run(se.extract_direct_stream(url, client=_Client()))
    second = asyncio.run(se.extract_direct_stream(url, client=_Client()))
    assert first == second == ("https://u14.vidzy.org/hls2/s/cache/master.m3u8", "hls")
    assert calls["n"] == 1

    se.clear_direct_cache()
    asyncio.run(se.extract_direct_stream(url, client=_Client()))
    assert calls["n"] == 2
    se.clear_direct_cache()


def test_resolve_server_name_replaces_generic_names():
    inner = base64.urlsafe_b64encode(b"https://uqload.vc/embed-abc.html").decode().rstrip("=")
    outer = base64.urlsafe_b64encode(f"url:{inner}|c|123|sig".encode()).decode().rstrip("=")
    wrapped_uqload = f"https://fsprotect.link/protect/embed.php?t={outer}"

    assert resolve_server_name("Serveur #1", "https://vidzy.org/embed-123.html") == "Vidzy"
    assert resolve_server_name("Server #2", wrapped_uqload) == "Uqload"
    assert resolve_server_name("", "https://voe.sx/e/abc") == "VOE"
    assert resolve_server_name("Serveur 3", "https://cdn.monhebergeur.xyz/e/1") == "Monhebergeur"
    assert resolve_server_name("LECTEUR myTV", "https://voembed.net/e/1") == "LECTEUR myTV"
