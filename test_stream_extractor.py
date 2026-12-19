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


def test_probe_hls_rejects_http_200_decoys_and_checks_segment(monkeypatch):
    import services.stream_extractor as se

    ts = b"".join(b"\x47" + bytes(187) for _ in range(5))

    class _Rep:
        def __init__(self, status, body, content_type="application/vnd.apple.mpegurl"):
            self.status_code = status
            self.text = body if isinstance(body, str) else ""
            self.content = body.encode() if isinstance(body, str) else body
            self.headers = {"content-type": content_type}

    class _Client:
        def __init__(self, bad_segment=False, bad_master=False):
            self.calls = []
            self.bad_segment = bad_segment
            self.bad_master = bad_master

        async def get(self, url, headers=None):
            self.calls.append((url, headers or {}))
            if url.endswith("master.m3u8"):
                body = "<html>fake master</html>" if self.bad_master else (
                    "#EXTM3U\n#EXT-X-STREAM-INF:BANDWIDTH=100000\nvariant.m3u8\n"
                )
                ctype = "text/html" if self.bad_master else "application/vnd.apple.mpegurl"
                return _Rep(200, body, ctype)
            if url.endswith("variant.m3u8"):
                return _Rep(200, "#EXTM3U\n#EXTINF:10,\nseg.ts\n")
            if self.bad_segment:
                return _Rep(200, "<html>fake segment</html>", "application/octet-stream")
            return _Rep(206, ts, "application/octet-stream")

    good = _Client()
    assert asyncio.run(se._probe_stream("https://cdn.example/master.m3u8", "hls", good)) is True
    assert len(good.calls) == 3
    assert good.calls[-1][1]["Range"] == "bytes=0-1023"

    fake_media = _Client(bad_segment=True)
    assert asyncio.run(se._probe_stream("https://cdn.example/master.m3u8", "hls", fake_media)) is False

    fake_master = _Client(bad_master=True)
    assert asyncio.run(se._probe_stream("https://cdn.example/master.m3u8", "hls", fake_master)) is False
    assert len(fake_master.calls) == 1


def test_probe_hls_streaming_client_follows_three_nested_variants():
    import httpx
    import services.stream_extractor as se

    ts = b"".join(b"\x47" + bytes(187) for _ in range(5))
    calls = []

    def respond(request):
        url = str(request.url)
        calls.append((url, request.headers))
        if url.endswith("master.m3u8"):
            body = "#EXTM3U\n#EXT-X-STREAM-INF:BANDWIDTH=1\nlevel1.m3u8\n"
            return httpx.Response(200, headers={"content-type": "application/vnd.apple.mpegurl"}, text=body)
        if url.endswith("level1.m3u8"):
            body = "#EXTM3U\n#EXT-X-STREAM-INF:BANDWIDTH=1\nlevel2.m3u8\n"
            return httpx.Response(200, headers={"content-type": "application/vnd.apple.mpegurl"}, text=body)
        if url.endswith("level2.m3u8"):
            body = "#EXTM3U\n#EXT-X-STREAM-INF:BANDWIDTH=1\nlevel3.m3u8\n"
            return httpx.Response(200, headers={"content-type": "application/vnd.apple.mpegurl"}, text=body)
        if url.endswith("level3.m3u8"):
            body = "#EXTM3U\n#EXTINF:10,\nsegment.ts\n"
            return httpx.Response(200, headers={"content-type": "application/vnd.apple.mpegurl"}, text=body)
        return httpx.Response(206, headers={"content-type": "application/octet-stream"}, content=ts)

    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
            return await se._probe_stream("https://cdn.example/master.m3u8", "hls", client)

    assert asyncio.run(run()) is True
    assert len(calls) == 5
    assert calls[-1][0] == "https://cdn.example/segment.ts"
    assert calls[-1][1]["range"] == "bytes=0-1023"


def test_probe_non_hls_stream_reads_only_a_bounded_prefix():
    import services.stream_extractor as se

    class _Response:
        status_code = 200
        headers = {"content-type": "video/mp4"}

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return None

        async def aiter_bytes(self, chunk_size=4096):
            yield b"x" * chunk_size  # server ignores Range and keeps sending data
            raise AssertionError("probe read beyond its prefix limit")

    class _Client:
        def __init__(self):
            self.calls = []

        def stream(self, method, url, headers=None):
            self.calls.append((method, url, headers or {}))
            return _Response()

    client = _Client()
    ok = asyncio.run(se._probe_stream("https://cdn.example/movie.mp4", "mp4", client))
    assert ok is True
    assert client.calls[0][0] == "GET"
    assert client.calls[0][2]["Range"] == "bytes=0-1023"


def test_probe_vidzy_propagates_signature_to_child_and_segment():
    import services.stream_extractor as se

    master = "https://u14.vidzy.org/hls/episode/master.m3u8?s=tok123&e=1797656237"
    ts = b"".join(b"\x47" + bytes(187) for _ in range(5))

    class _Rep:
        def __init__(self, body, content_type="application/vnd.apple.mpegurl", status=200):
            self.status_code = status
            self.text = body if isinstance(body, str) else ""
            self.content = body.encode() if isinstance(body, str) else body
            self.headers = {"content-type": content_type}

    class _Client:
        def __init__(self):
            self.calls = []

        async def get(self, url, headers=None):
            self.calls.append((url, headers or {}))
            if url == master:
                return _Rep("#EXTM3U\n#EXT-X-STREAM-INF:BANDWIDTH=100000\nv_hd/index.m3u8\n")
            if "index.m3u8" in url:
                return _Rep("#EXTM3U\n#EXTINF:10,\nseg0000.ts\n")
            return _Rep(ts, "application/octet-stream", 206)

    client = _Client()
    ok = asyncio.run(se._probe_stream(master, "hls", client, referer="https://vidzy.org/"))
    assert ok is True
    assert len(client.calls) == 3
    for url, headers in client.calls[1:]:
        assert "s=tok123&e=1797656237" in url
    assert all(headers.get("Referer") == "https://vidzy.org/" for _, headers in client.calls)
    assert all(headers.get("Origin") == "https://vidzy.org" for _, headers in client.calls)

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


def test_extract_direct_stream_vidzy_runs_the_validator(monkeypatch):
    import services.stream_extractor as se

    se.clear_direct_cache()
    html = r'<script>var TOK="sig-test",EXP="1797656237",SRC="https:\/\/u14.vidzy.org\/hls\/abc\/master.m3u8?s=sig-test&e=1797656237";</script>'
    calls = []

    class _Rep:
        status_code = 200
        text = html

    class _Client:
        async def get(self, *a, **k):
            return _Rep()

    async def valid(url, stream_type, client, *, referer=""):
        calls.append((url, stream_type, referer))
        return True

    monkeypatch.setattr(se, "_probe_stream", valid)
    res = asyncio.run(se.extract_direct_stream("https://vidzy.org/embed-abc.html", client=_Client()))
    assert res == ("https://u14.vidzy.org/hls/abc/master.m3u8?s=sig-test&e=1797656237", "hls")
    assert calls == [(res[0], "hls", "https://vidzy.org/")]
    se.clear_direct_cache()

def test_extract_direct_stream_non_vidzy_hls_uses_shared_validator(monkeypatch):
    import services.stream_extractor as se

    se.clear_direct_cache()
    html = 'player.setup({sources: [{file:"https://edge.vidmoly.to/hls/master.m3u8"}]});'
    calls = []

    class _Rep:
        status_code = 200
        text = html

    class _Client:
        async def get(self, *a, **k):
            return _Rep()

    async def valid(url, stream_type, client, *, referer=""):
        calls.append((url, stream_type, referer))
        return True

    monkeypatch.setattr(se, "_probe_stream", valid)
    res = asyncio.run(se.extract_direct_stream("https://vidmoly.to/embed-abc.html", client=_Client()))
    assert res == ("https://edge.vidmoly.to/hls/master.m3u8", "hls")
    assert calls == [(res[0], "hls", "https://vidmoly.to/")]
    se.clear_direct_cache()


def test_extract_direct_stream_caches_only_validated_results(monkeypatch):
    import services.stream_extractor as se

    se.clear_direct_cache()
    calls = {"fetch": 0, "probe": 0}
    html = r'<script>var TOK="sig-test",EXP="1797656237",SRC="https:\/\/u14.vidzy.org\/hls\/cache\/master.m3u8?s=sig-test&e=1797656237";</script>'

    class _Rep:
        status_code = 200
        text = html

    class _Client:
        async def get(self, *a, **k):
            calls["fetch"] += 1
            return _Rep()

    async def valid(*a, **k):
        calls["probe"] += 1
        return True

    monkeypatch.setattr(se, "_probe_stream", valid)
    url = "https://vidzy.org/embed-cache.html"
    expected = ("https://u14.vidzy.org/hls/cache/master.m3u8?s=sig-test&e=1797656237", "hls")
    first = asyncio.run(se.extract_direct_stream(url, client=_Client()))
    second = asyncio.run(se.extract_direct_stream(url, client=_Client()))
    assert first == second == expected
    assert calls == {"fetch": 1, "probe": 1}

    se.clear_direct_cache()
    asyncio.run(se.extract_direct_stream(url, client=_Client()))
    assert calls == {"fetch": 2, "probe": 2}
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
