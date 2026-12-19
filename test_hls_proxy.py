"""Tests du proxy HLS : anti-hotlink, signature, réécriture, sécurité."""
import base64
import re
from urllib.parse import parse_qs, urlsplit

import pytest

from services import hls_proxy as hp

MASTER = ("https://strm15.uqload.vc/hls2/04/06454/abc_,l,n,h,.urlset/master.m3u8"
          "?t=XXX&s=1796785468&e=14400&fr=abc")
VARIANT = "https://strm15.uqload.vc/hls2/04/06454/abc_l/index-v1-a1.m3u8?t=XXX"
SEGMENT = "https://strm15.uqload.vc/hls2/04/06454/abc_l/seg-1-v1-a1.ts?t=XXX"

PLAYLIST = f"""#EXTM3U
#EXT-X-MEDIA:TYPE=AUDIO,GROUP-ID="audio0",NAME="Français",URI="{VARIANT}"
#EXT-X-STREAM-INF:BANDWIDTH=685194,RESOLUTION=640x360,AUDIO="audio0"
{VARIANT}
#EXTINF:9.0,
{SEGMENT}
"""


# ---------------------------------------------------------------------------
# Liste blanche d'hôtes
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("host", [
    "strm15.uqload.vc", "uqload.vc", "uqload.to",
    "u14.vidzy.org", "vidzy.org", "v6.vidzy.cc",
])
def test_allowed_host_accepts_cdn(host):
    assert hp.allowed_host(host) is True


@pytest.mark.parametrize("host", [
    "evil.com", "uqload.vc.evil.com", "127.0.0.1", "localhost",
    "169.254.169.254", "", None, "vidzy.org.attacker.net",
])
def test_allowed_host_rejects_others(host):
    assert hp.allowed_host(host) is False


# ---------------------------------------------------------------------------
# Referer forgé : le cœur du contournement
# ---------------------------------------------------------------------------

def test_referer_for_uqload():
    assert hp.referer_for("strm15.uqload.vc") == "https://uqload.vc/"


def test_referer_for_vidzy():
    assert hp.referer_for("u14.vidzy.org") == "https://vidzy.org/"


def test_upstream_headers_always_carry_referer():
    """Sans ce Referer, uqload renvoie 302 /taunt/promo -> flux leurre."""
    h = hp.upstream_headers(MASTER)
    assert h["Referer"] == "https://uqload.vc/"
    assert h["Origin"] == "https://uqload.vc"
    assert "Chrome" in h["User-Agent"]


# ---------------------------------------------------------------------------
# Validation / signature
# ---------------------------------------------------------------------------

def test_sanitize_upstream_accepts_valid():
    assert hp.sanitize_upstream(MASTER) == MASTER


@pytest.mark.parametrize("url", [
    "http://strm15.uqload.vc/x.m3u8",          # pas https
    "https://evil.com/x.m3u8",                  # hôte non autorisé
    "https://user:pass@strm15.uqload.vc/x",     # credentials
    "file:///etc/passwd",
    "javascript:alert(1)",
    "",
])
def test_sanitize_upstream_rejects(url):
    assert hp.sanitize_upstream(url) is None


def test_encode_decode_roundtrip():
    token = hp.encode_url(MASTER)
    assert hp.decode_url(token) == MASTER
    assert "/" not in token and "+" not in token


def test_decode_rejects_garbage():
    assert hp.decode_url("!!!") is None
    assert hp.decode_url("") is None
    # base64 valide mais URL interdite
    bad = base64.urlsafe_b64encode("https://evil.com/x".encode()).decode().rstrip("=")
    assert hp.decode_url(bad) is None


def test_signature_required():
    token = hp.encode_url(MASTER)
    sig = hp.sign_path(token)
    assert hp.verify_path(token, sig) is True
    assert hp.verify_path(token, "0" * 16) is False
    assert hp.verify_path(token, "") is False


def test_signature_differs_per_url():
    a, b = hp.sign_path(hp.encode_url(MASTER)), hp.sign_path(hp.encode_url(VARIANT))
    assert a != b


def test_proxy_path_shape():
    path = hp.proxy_path(MASTER)
    assert path.startswith("/hls/")
    token, sig = path[len("/hls/"):].split("/")
    assert hp.verify_path(token, sig)


# ---------------------------------------------------------------------------
# Réécriture de playlist
# ---------------------------------------------------------------------------

def test_rewrite_playlist_points_everything_at_proxy():
    out = hp.rewrite_playlist(PLAYLIST, MASTER)
    assert out.count("/hls/") == 3          # audio + variante + segment
    assert "strm15.uqload.vc" not in out    # plus aucune URL directe


def test_rewrite_playlist_keeps_tags_and_extension():
    out = hp.rewrite_playlist(PLAYLIST, MASTER)
    assert "#EXTM3U" in out
    assert "#EXT-X-STREAM-INF:BANDWIDTH=685194" in out
    assert "#EXTINF:9.0," in out
    assert 'NAME="Français"' in out


def test_rewrite_playlist_handles_relative_uris():
    pl = "#EXTM3U\n#EXTINF:6,\nseg-1-v1-a1.ts\n"
    out = hp.rewrite_playlist(pl, MASTER)
    assert "/hls/" in out
    token = out.split("/hls/")[1].split("/")[0]
    assert hp.decode_url(token) == (
        "https://strm15.uqload.vc/hls2/04/06454/abc_,l,n,h,.urlset/seg-1-v1-a1.ts"
    )


def test_rewrite_vidzy_propagates_signature_to_playlist_and_segments():
    master_url = "https://u14.vidzy.org/hls/otkceq7ytkeo/master.m3u8?s=token123&e=1797656237"
    master = (
        '#EXTM3U\n'
        '#EXT-X-MEDIA:TYPE=AUDIO,GROUP-ID="audio0",NAME="Français",URI="audio/index.m3u8"\n'
        '#EXT-X-STREAM-INF:BANDWIDTH=123000\n'
        'v_hd/index.m3u8\n'
    )
    rewritten = hp.rewrite_playlist(master, master_url)
    refs = re.findall(r"/hls/([A-Za-z0-9_-]+)/([0-9a-f]{16})", rewritten)
    targets = [hp.decode_url(token) for token, _ in refs]
    assert len(targets) == 2
    for target in targets:
        assert parse_qs(urlsplit(target).query) == {"s": ["token123"], "e": ["1797656237"]}

    variant = next(target for target in targets if target.endswith("v_hd/index.m3u8?s=token123&e=1797656237"))
    child_playlist = "#EXTM3U\n#EXTINF:10,\nseg-0001.ts\n"
    rewritten_child = hp.rewrite_playlist(child_playlist, variant)
    child_ref = re.search(r"/hls/([A-Za-z0-9_-]+)/([0-9a-f]{16})", rewritten_child)
    assert child_ref is not None
    segment_url = hp.decode_url(child_ref.group(1))
    assert urlsplit(segment_url).path.endswith("/v_hd/seg-0001.ts")
    assert parse_qs(urlsplit(segment_url).query) == {"s": ["token123"], "e": ["1797656237"]}


def test_rewrite_vidzy_hls2_propagates_signature():
    master_url = "https://u14.vidzy.org/hls2/episode/master.m3u8?s=token456&e=1797656237"
    rewritten = hp.rewrite_playlist("#EXTM3U\nchild/segment.ts\n", master_url)
    ref = re.search(r"/hls/([A-Za-z0-9_-]+)/([0-9a-f]{16})", rewritten)
    assert ref is not None
    target = hp.decode_url(ref.group(1))
    assert target == "https://u14.vidzy.org/hls2/episode/child/segment.ts?s=token456&e=1797656237"


def test_vidzy_signature_is_not_leaked_to_foreign_hosts():
    master_url = "https://u14.vidzy.org/hls/otkceq7ytkeo/master.m3u8?s=secret-token&e=1797656237"
    foreign = "https://evil.example/hls/segment.ts"
    out = hp.rewrite_playlist(f"#EXTM3U\n{foreign}\n", master_url)
    assert foreign in out
    assert "secret-token" not in out
    assert "1797656237" not in out


def test_rewrite_playlist_leaves_foreign_uris_untouched():
    pl = f'#EXTM3U\n#EXT-X-KEY:METHOD=AES-128,URI="https://evil.example/key.bin"\n'
    out = hp.rewrite_playlist(pl, MASTER)
    assert "https://evil.example/key.bin" in out


def test_is_playlist_detection():
    assert hp.is_playlist("application/vnd.apple.mpegurl", "x", b"") is True
    assert hp.is_playlist("", "https://x/y.m3u8", b"") is True
    assert hp.is_playlist("video/mp2t", "https://x/y.ts", b"\x47\x40\x00") is False
    assert hp.is_playlist("text/plain", "https://x/y", b"#EXTM3U\n...") is True
