import asyncio
import base64
from services.stream_extractor import (
    enrich_servers_with_direct,
    identify_host,
    parse_direct_stream,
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
        if "uqload.to" in url:
            return ("https://cdn.uqload.to/master.m3u8", "hls")
        return None

    monkeypatch.setattr("services.stream_extractor.extract_direct_stream", fake_extract)

    servers = [
        {"name": "Streamtape", "url": "https://streamtape.com/e/1", "type": "embed", "version": "VF"},
        {"name": "Sendvid", "url": "https://sendvid.com/embed/1", "type": "embed", "version": "VF"},
        {"name": "Uqload", "url": "https://uqload.to/embed-1.html", "type": "embed", "version": "VF"},
        {"name": "Vidmoly", "url": "https://vidmoly.to/embed-1.html", "type": "embed", "version": "VF"},
    ]

    enriched = asyncio.run(enrich_servers_with_direct(servers))
    assert [s["name"] for s in enriched] == [
        "Uqload (Direct)",
        "Vidmoly (Direct)",
        "Sendvid (Direct)",
        "Streamtape",
        "Sendvid",
        "Uqload",
        "Vidmoly",
    ]
    assert enriched[0]["type"] == "hls"
    assert enriched[1]["type"] == "hls"
    assert enriched[2]["type"] == "mp4"
