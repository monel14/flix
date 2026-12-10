"""Extraction optionnelle de flux directs (.m3u8/.mp4) pour Vidmoly, Sendvid et Uqload.

En cas d'échec, de blocage ou de timeout, l'URL embed d'origine reste intacte.
"""
from __future__ import annotations

import asyncio
import base64
import logging
import re
from urllib.parse import parse_qs, urlsplit

import httpx

logger = logging.getLogger(__name__)

_SENDVID_HOST_RE = re.compile(r"(?:^|\.)sendvid\.com$", re.IGNORECASE)
_VIDMOLY_HOST_RE = re.compile(r"(?:^|\.)vidmoly\.[a-z]{2,6}$", re.IGNORECASE)
_UQLOAD_HOST_RE = re.compile(r"(?:^|\.)uqload\.[a-z]{2,6}$", re.IGNORECASE)
# voembed (et ses miroirs *.vmptp.online) sert un master HLS en clair dans le
# HTML de l'embed, avec CORS `*` et sans verrou d'origine : aucun proxy requis.
_VOEMBED_HOST_RE = re.compile(r"(?:^|\.)voembed\.[a-z]{2,6}$", re.IGNORECASE)

_SENDVID_PATTERNS = (
    re.compile(r'<source\b[^>]*\bsrc=["\'](https?://[^"\']+\.mp4[^"\']*)["\']', re.IGNORECASE),
    re.compile(r'var\s+video_source\s*=\s*["\'](https?://[^"\']+)["\']', re.IGNORECASE),
)
_VIDMOLY_PATTERNS = (
    re.compile(r'sources\s*:\s*\[\s*\{\s*file\s*:\s*["\'](https?://[^"\']+\.m3u8[^"\']*)["\']', re.IGNORECASE),
    re.compile(r'file\s*:\s*["\'](https?://[^"\']+\.m3u8[^"\']*)["\']', re.IGNORECASE),
)
_UQLOAD_PATTERNS = (
    re.compile(r'sources\s*:\s*\[\s*(?:\{\s*file\s*:\s*)?["\'](https?://[^"\']+\.(?:m3u8|mp4)[^"\']*)["\']', re.IGNORECASE),
    re.compile(r'file\s*:\s*["\'](https?://[^"\']+\.(?:m3u8|mp4)[^"\']*)["\']', re.IGNORECASE),
    re.compile(r'(https?://[^\s"\'<>]+/(?:v\.mp4|master\.m3u8)[^\s"\'<>]*)', re.IGNORECASE),
)
_VOEMBED_PATTERNS = (
    # master multi-débit directement dans le HTML de l'embed
    re.compile(r'["\'](https?://[^"\']+\.m3u8[^"\']*)["\']', re.IGNORECASE),
    # certaines pages imbriquent l'URL dans une chaîne échappée
    re.compile(r'(https?://[^\s"\'<>\\]+\.m3u8[^\s"\'<>\\]*)', re.IGNORECASE),
)
# Sonde de disponibilité : autant de serveurs CDN en panne que de serveurs sains.
# On ne sert un flux direct qu'après avoir touché le premier octet d'un segment.
_PROBE_TIMEOUT = 5.0
_PROBE_RANGE = "bytes=0-1023"
_PACKED_RE = re.compile(
    r"\}\('((?:\\'|[^'])+)',\s*(\d+),\s*(\d+),\s*'([^']+)'\.split\('\|'\)",
    re.DOTALL,
)


def _unpack_packed_js(html: str) -> str:
    """Dépaquette les scripts Dean Edwards p,a,c,k,e,d éventuels."""
    chunks = [html]
    for m in _PACKED_RE.finditer(html):
        payload, radix, count, words = m.group(1), int(m.group(2)), int(m.group(3)), m.group(4).split("|")
        if radix < 2 or radix > 62:
            continue
        def encode(n: int) -> str:
            head = "" if n < radix else encode(n // radix)
            rem = n % radix
            tail = chr(rem + 29) if rem > 35 else "0123456789abcdefghijklmnopqrstuvwxyz"[rem]
            return head + tail
        table = {encode(i): (words[i] or encode(i)) for i in range(min(count, len(words)))}
        unpacked = re.sub(r"\b\w+\b", lambda tok: table.get(tok.group(0), tok.group(0)), payload)
        chunks.append(unpacked.replace("\\'", "'"))
    return "\n".join(chunks)

_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
}


def unwrap_embed_url(url: str) -> str:
    """Déballe les URLs encapsulées (ex: fsprotect.link/protect/embed.php?t=...)."""
    parts = urlsplit(url)
    host = parts.netloc.lower().split(":")[0]
    if host == "fsprotect.link" or host.endswith(".fsprotect.link"):
        token = parse_qs(parts.query).get("t", [""])[0]
        if token:
            try:
                padded = token + "=" * (-len(token) % 4)
                outer = base64.urlsafe_b64decode(padded.encode("ascii")).decode("utf-8", "ignore")
                if outer.startswith("url:"):
                    inner_b64 = outer[4:].split("|", 1)[0]
                    inner_padded = inner_b64 + "=" * (-len(inner_b64) % 4)
                    inner = base64.urlsafe_b64decode(inner_padded.encode("ascii")).decode("utf-8", "ignore").strip()
                    inner_parts = urlsplit(inner)
                    if inner_parts.scheme in ("http", "https") and inner_parts.netloc:
                        return inner
            except Exception:
                pass
    return url


def identify_host(url: str) -> str | None:
    """Retourne 'sendvid', 'vidmoly', 'uqload' ou None si l'hôte n'est pas géré.

    Note : uqload a été réactivé. Le flux renvoyé par parse_direct_stream est
    un master HLS multi-débit SANS verrou d'origine : CORS `*`, lisible sans
    Referer, master stable au-delà de 60 s. Le "placeholder anti-hotlink 30s"
    invoqué par le commit d28881a n'a pas pu être reproduit.
    """
    unwrapped = unwrap_embed_url(url)
    parts = urlsplit(unwrapped)
    if parts.scheme not in ("http", "https") or not parts.netloc:
        return None
    host = parts.netloc.lower().split(":")[0]
    if _SENDVID_HOST_RE.search(host):
        return "sendvid"
    if _VIDMOLY_HOST_RE.search(host):
        return "vidmoly"
    if _UQLOAD_HOST_RE.search(host):
        return "uqload"
    if _VOEMBED_HOST_RE.search(host):
        return "voembed"
    return None


def parse_direct_stream(host_kind: str, html: str) -> tuple[str, str] | None:
    """Extrait (url_directe, type_flux) depuis le HTML d'un embed supporté."""
    if not html:
        return None
    if host_kind in ("vidmoly", "uqload") and "split('|')" in html:
        html = _unpack_packed_js(html)
    if host_kind == "sendvid":
        patterns, default_type = _SENDVID_PATTERNS, "mp4"
    elif host_kind == "vidmoly":
        patterns, default_type = _VIDMOLY_PATTERNS, "hls"
    elif host_kind == "uqload":
        patterns, default_type = _UQLOAD_PATTERNS, "mp4"
    elif host_kind == "voembed":
        patterns, default_type = _VOEMBED_PATTERNS, "hls"
    else:
        return None

    for pat in patterns:
        m = pat.search(html)
        if not m:
            continue
        candidate = m.group(1).strip()
        parts = urlsplit(candidate)
        if parts.scheme in ("http", "https") and parts.netloc:
            stream_type = "hls" if ".m3u8" in parts.path.lower() else default_type
            return candidate, stream_type
    return None


async def _probe_stream(stream_url: str, stream_type: str, client: httpx.AsyncClient) -> bool:
    """Vrai si le flux répond réellement (segment joignable), faux sinon.

    Extrait du seul manifeste n'est pas une preuve : certains nœuds CDN
    renvoient 403 alors que l'URL a bien été extraite. On demande 1 Ko du
    premier segment (`Range`), ce qui autorise un 206 sans coût notable.
    """

    async def _ok(url: str, headers: dict) -> httpx.Response | None:
        try:
            resp = await client.get(url, headers=headers)
        except (httpx.HTTPError, TimeoutError, asyncio.TimeoutError):
            return None
        return resp if resp.status_code in (200, 206) else None

    if stream_type != "hls":
        return await _ok(stream_url, {**_HEADERS, "Range": _PROBE_RANGE}) is not None

    master = await _ok(stream_url, dict(_HEADERS))
    if master is None:
        return False
    try:
        variant = _first_uri(master.text, stream_url)
        if variant is None:
            return False
        playlist = await _ok(variant, dict(_HEADERS))
        if playlist is None:
            return False
        segment = _first_uri(playlist.text, variant)
        if segment is None:
            return False
        return await _ok(segment, {**_HEADERS, "Range": _PROBE_RANGE}) is not None
    except Exception:
        logger.debug("Sonde de flux échouée pour %s", stream_url, exc_info=True)
        return False


def _first_uri(playlist: str, base: str) -> str | None:
    """Première URI non commentée d'un manifeste, résolue en absolu."""
    from urllib.parse import urljoin

    for line in playlist.splitlines():
        stripped = line.strip()
        if stripped and not stripped.startswith("#"):
            return urljoin(base, stripped)
    return None


async def extract_direct_stream(embed_url: str, client: httpx.AsyncClient | None = None) -> tuple[str, str] | None:
    """Récupère l'URL directe (.mp4/.m3u8) pour Sendvid, Vidmoly ou Uqload, ou None."""
    target_url = unwrap_embed_url(embed_url)
    host_kind = identify_host(target_url)
    if host_kind is None:
        return None

    parts = urlsplit(target_url)
    referer = f"{parts.scheme}://{parts.netloc}/"
    headers = {**_HEADERS, "Referer": referer}

    async def _fetch(c: httpx.AsyncClient) -> str | None:
        resp = await c.get(target_url, headers=headers)
        if resp.status_code != 200:
            return None
        return resp.text

    try:
        if client is not None:
            html = await _fetch(client)
        else:
            async with httpx.AsyncClient(timeout=4.0, follow_redirects=True) as own_client:
                html = await _fetch(own_client)
    except (httpx.HTTPError, TimeoutError, asyncio.TimeoutError):
        return None
    except Exception:
        logger.debug("Extraction directe échouée pour %s", embed_url, exc_info=True)
        return None

    parsed = parse_direct_stream(host_kind, html or "")
    if parsed is None:
        return None

    # Dernier verrou : le flux doit répondre maintenant, pas seulement exister.
    stream_url, stream_type = parsed
    try:
        probe_client = client or httpx.AsyncClient(
            timeout=_PROBE_TIMEOUT, follow_redirects=True
        )
        try:
            ok = await asyncio.wait_for(
                _probe_stream(stream_url, stream_type, probe_client), timeout=_PROBE_TIMEOUT
            )
        finally:
            if client is None and hasattr(probe_client, "aclose"):
                await probe_client.aclose()
    except Exception:
        return None
    return parsed if ok else None


async def enrich_servers_with_direct(servers: list[dict]) -> list[dict]:
    """Ajoute les flux directs extraits en tête de chaque serveur compatible, en conservant l'embed en secours."""
    targets = [(idx, s) for idx, s in enumerate(servers) if identify_host(s.get("url", "")) is not None]
    if not targets:
        return servers

    async with httpx.AsyncClient(timeout=4.0, follow_redirects=True) as client:
        extracted = await asyncio.gather(
            *(extract_direct_stream(s["url"], client=client) for _, s in targets),
            return_exceptions=True,
        )

    by_idx: dict[int, tuple[str, str, str]] = {}
    for (idx, s), res in zip(targets, extracted):
        if isinstance(res, tuple):
            host_kind = identify_host(s.get("url", "")) or ""
            by_idx[idx] = (res[0], res[1], host_kind)

    if not by_idx:
        return servers

    _host_priority = {"voembed": 0, "vidmoly": 1, "uqload": 2, "sendvid": 3}
    direct_items: list[tuple[int, dict]] = []
    embed_items: list[dict] = []
    seen_urls: set[str] = set()

    for idx, s in enumerate(servers):
        res = by_idx.get(idx)
        if res is not None:
            direct_url, stream_type, host_kind = res
            if direct_url not in seen_urls:
                seen_urls.add(direct_url)
                direct_items.append((
                    _host_priority.get(host_kind, 3),
                    {
                        "name": f"{s['name']} (Direct)",
                        "url": direct_url,
                        "type": stream_type,
                        "version": s.get("version", ""),
                    },
                ))
        if s["url"] not in seen_urls:
            seen_urls.add(s["url"])
            embed_items.append(s)

    direct_items.sort(key=lambda pair: pair[0])
    return [item for _, item in direct_items] + embed_items
