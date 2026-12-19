"""Extraction optionnelle de flux directs pour les hébergeurs pris en charge.

En cas d'échec, de blocage ou de timeout, l'URL embed d'origine reste intacte.
"""
from __future__ import annotations

import asyncio
import base64
import logging
import re
import time
from urllib.parse import parse_qs, urlsplit

import httpx

from services.hls_proxy import inherit_vidzy_signature

logger = logging.getLogger(__name__)

_SENDVID_HOST_RE = re.compile(r"(?:^|\.)sendvid\.com$", re.IGNORECASE)
_VIDMOLY_HOST_RE = re.compile(r"(?:^|\.)vidmoly\.[a-z]{2,6}$", re.IGNORECASE)
_UQLOAD_HOST_RE = re.compile(r"(?:^|\.)uqload\.[a-z]{2,6}$", re.IGNORECASE)
# voembed (et ses miroirs *.vmptp.online) sert un master HLS en clair dans le
# HTML de l'embed, avec CORS `*` et sans verrou d'origine : aucun proxy requis.
_VOEMBED_HOST_RE = re.compile(r"(?:^|\.)voembed\.[a-z]{2,6}$", re.IGNORECASE)
# vidzy.org : SRC HLS signé dans le HTML (URL parfois échappée en `https:\/\/`).
# Le player signe aussi chaque URI /hls/ enfant : le proxy doit propager s/e.
_VIDZY_HOST_RE = re.compile(r"(?:^|\.)vidzy\.[a-z]{2,6}$", re.IGNORECASE)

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
_VIDZY_PATTERNS = (
    re.compile(r'\bSRC\s*=\s*["\'](https?://[^"\']+\.m3u8[^"\']*)["\']', re.IGNORECASE),
    re.compile(r'var\s+RU\s*=\s*["\'](https?://[^"\']+\.m3u8[^"\']*)["\']', re.IGNORECASE),
    re.compile(r'["\'](https?://[^"\']+\.m3u8[^"\']*)["\']', re.IGNORECASE),
)
_VOEMBED_PATTERNS = (
    # master multi-débit directement dans le HTML de l'embed
    re.compile(r'["\'](https?://[^"\']+\.m3u8[^"\']*)["\']', re.IGNORECASE),
    # certaines pages imbriquent l'URL dans une chaîne échappée
    re.compile(r'(https?://[^\s"\'<>\\]+\.m3u8[^\s"\'<>\\]*)', re.IGNORECASE),
)
# Même validation pour chaque flux direct HLS/MP4 : la sonde totale est bornée à 4 s.
_PROBE_TIMEOUT = 4.0
# Budget global de /playback : aucun extracteur lent ne peut retarder la réponse.
ENRICH_BUDGET_SECONDS = 6.0
# Priorité de réponse et d'attente : ces sources doivent rester disponibles d'abord.
_RELIABLE_HOSTS = ("uqload", "voembed")
# Cache mémoire des extractions directes : évite de re-taper les pages d'embed
# (et de re-sonder uqload/voembed) à chaque ouverture de /regarder.
_DIRECT_CACHE_OK_TTL = 900.0
_DIRECT_CACHE_FAIL_TTL = 120.0
_DIRECT_CACHE_MAX = 500
_DIRECT_CACHE: dict[str, tuple[float, tuple[str, str] | None]] = {}


def clear_direct_cache() -> None:
    """Vide le cache mémoire des extractions directes."""
    _DIRECT_CACHE.clear()


def _cache_get(key: str) -> tuple[bool, tuple[str, str] | None]:
    entry = _DIRECT_CACHE.get(key)
    if entry is None:
        return False, None
    expires_at, value = entry
    if expires_at <= time.monotonic():
        _DIRECT_CACHE.pop(key, None)
        return False, None
    return True, value


def _cache_set(key: str, value: tuple[str, str] | None) -> None:
    if len(_DIRECT_CACHE) >= _DIRECT_CACHE_MAX and key not in _DIRECT_CACHE:
        _DIRECT_CACHE.pop(next(iter(_DIRECT_CACHE)), None)
    ttl = _DIRECT_CACHE_OK_TTL if value is not None else _DIRECT_CACHE_FAIL_TTL
    _DIRECT_CACHE[key] = (time.monotonic() + ttl, value)
_PROBE_RANGE = "bytes=0-1023"
_PROBE_MANIFEST_MAX_BYTES = 64 * 1024
_PROBE_MEDIA_MAX_BYTES = 2 * 1024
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


_GENERIC_SERVER_NAME_RE = re.compile(r"^(?:serveur|server)\s*#?\s*\d*$", re.IGNORECASE)
_KNOWN_HOST_LABELS = (
    ("uqload", "Uqload"),
    ("vidmoly", "Vidmoly"),
    ("sendvid", "Sendvid"),
    ("voembed", "Voembed"),
    ("vidzy", "Vidzy"),
    ("voe", "VOE"),
    ("streamtape", "Streamtape"),
    ("shavetape", "Streamtape"),
    ("dood", "Doodstream"),
    ("d000d", "Doodstream"),
    ("ds2play", "Doodstream"),
    ("filemoon", "Filemoon"),
    ("filelions", "Filelions"),
    ("fsvid", "Fsvid"),
    ("streamwish", "Streamwish"),
    ("wishembed", "Streamwish"),
    ("vidhide", "Vidhide"),
    ("mixdrop", "Mixdrop"),
    ("upstream", "Upstream"),
    ("vidoza", "Vidoza"),
    ("netu", "Netu"),
    ("hqq", "Netu"),
    ("waaw", "Netu"),
    ("sibnet", "Sibnet"),
    ("ok.ru", "OK.ru"),
    ("vkvideo", "VK"),
    ("vk.com", "VK"),
    ("dailymotion", "Dailymotion"),
    ("dai.ly", "Dailymotion"),
)


def resolve_server_name(raw_name: str, url: str) -> str:
    """Remplace les noms génériques (« Serveur #1 », « Server #2 ») par le vrai nom d'hébergeur."""
    name = (raw_name or "").strip()
    if name and not _GENERIC_SERVER_NAME_RE.match(name):
        return name
    host = (urlsplit(unwrap_embed_url(url)).hostname or "").lower()
    if host:
        for needle, label in _KNOWN_HOST_LABELS:
            if needle in host:
                return label
        parts = [p for p in host.split(".") if p and p != "www"]
        if len(parts) >= 2:
            return parts[-2].capitalize()
        if parts:
            return parts[0].capitalize()
    return name or "Serveur"


def identify_host(url: str) -> str | None:
    """Retourne le type d'un hébergeur pris en charge, ou None si inconnu.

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
    if _VIDZY_HOST_RE.search(host):
        return "vidzy"
    if _VOEMBED_HOST_RE.search(host):
        return "voembed"
    return None


def parse_direct_stream(host_kind: str, html: str) -> tuple[str, str] | None:
    """Extrait (url_directe, type_flux) depuis le HTML d'un embed supporté."""
    if not html:
        return None
    if host_kind == "vidzy":
        # Le lecteur actuel stocke l'URL dans `SRC` sous forme JS/JSON échappée.
        # Normaliser les slashs avant l'extraction, sans toucher aux autres hôtes.
        html = html.replace("\\/", "/")
    if host_kind in ("vidmoly", "uqload") and "split('|')" in html:
        html = _unpack_packed_js(html)
    if host_kind == "sendvid":
        patterns, default_type = _SENDVID_PATTERNS, "mp4"
    elif host_kind == "vidmoly":
        patterns, default_type = _VIDMOLY_PATTERNS, "hls"
    elif host_kind == "uqload":
        patterns, default_type = _UQLOAD_PATTERNS, "mp4"
    elif host_kind == "vidzy":
        patterns, default_type = _VIDZY_PATTERNS, "hls"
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


def _is_hls_manifest(response: httpx.Response | None) -> bool:
    if response is None:
        return False
    body = response.text.lstrip("\ufeff \t\r\n")
    first_line = body.splitlines()[0].strip() if body else ""
    return first_line == "#EXTM3U"


def _is_media_response(
    response: httpx.Response | None, *, transport_stream: bool = False
) -> bool:
    """Écarte les pages/erreurs HTML renvoyées en 200 à la place d'un segment."""
    if response is None or not response.content:
        return False
    content_type = response.headers.get("content-type", "").lower()
    if any(marker in content_type for marker in (
        "text/html", "application/xhtml+xml", "application/json", "text/json",
        "application/vnd.apple.mpegurl", "application/x-mpegurl",
    )):
        return False
    prefix = response.content[:64].lstrip(b"\xef\xbb\xbf \t\r\n").lower()
    if prefix.startswith((b"<", b"{", b"[")):
        return False
    if transport_stream or "mp2t" in content_type:
        body = response.content
        if len(body) < 188:
            return False
        checks = min(5, len(body) // 188)
        return all(body[n * 188] == 0x47 for n in range(checks))
    return True


async def _probe_stream(
    stream_url: str,
    stream_type: str,
    client: httpx.AsyncClient,
    *,
    referer: str = "",
) -> bool:
    """Valide un flux en amont : manifeste HLS → playlist média → premier segment.

    Un HTTP 200 seul ne suffit pas : les hébergeurs renvoient parfois une page
    leurre/erreur avec ce statut. Chaque manifeste doit commencer par #EXTM3U,
    et le premier segment ne doit pas être du HTML/JSON.
    """
    base_headers = dict(_HEADERS)
    if referer:
        base_headers["Referer"] = referer
        parts = urlsplit(referer)
        if parts.scheme and parts.netloc:
            base_headers["Origin"] = f"{parts.scheme}://{parts.netloc}"

    async def _get(url: str, *, ranged: bool = False) -> httpx.Response | None:
        headers = dict(base_headers)
        if ranged:
            headers["Range"] = _PROBE_RANGE
        limit = _PROBE_MEDIA_MAX_BYTES if ranged else _PROBE_MANIFEST_MAX_BYTES
        try:
            # Stream and stop reading after a small prefix. Some origins ignore
            # Range, so `client.get()` could otherwise download a whole movie.
            stream_request = getattr(client, "stream", None)
            if not callable(stream_request):
                response = await client.get(url, headers=headers)
                return response if response.status_code in (200, 206) else None

            async with stream_request("GET", url, headers=headers) as upstream:
                if upstream.status_code not in (200, 206):
                    return None
                body = bytearray()
                async for chunk in upstream.aiter_bytes(chunk_size=4096):
                    if not chunk:
                        continue
                    body.extend(chunk[:limit - len(body)])
                    if len(body) >= limit:
                        break
                # `aiter_bytes()` returns decoded content. Drop transport
                # headers that describe the original compressed/wire body, or
                # consumers may try to decompress the prefix a second time.
                response_headers = {
                    name: value
                    for name, value in upstream.headers.items()
                    if name.lower() not in {"content-encoding", "content-length", "transfer-encoding"}
                }
                return httpx.Response(
                    status_code=upstream.status_code,
                    headers=response_headers,
                    content=bytes(body),
                )
        except (httpx.HTTPError, TimeoutError, asyncio.TimeoutError):
            return None

    if stream_type != "hls":
        return _is_media_response(await _get(stream_url, ranged=True))

    manifest_url = stream_url
    manifest = await _get(manifest_url)
    if not _is_hls_manifest(manifest):
        return False

    # Certains fournisseurs imbriquent plusieurs manifests multi-débit.
    for _ in range(4):
        assert manifest is not None
        if "#EXT-X-STREAM-INF:" not in manifest.text:
            break
        variant = _first_uri(manifest.text, manifest_url)
        if variant is None:
            return False
        variant = inherit_vidzy_signature(variant, manifest_url)
        manifest = await _get(variant)
        if not _is_hls_manifest(manifest):
            return False
        manifest_url = variant
    else:
        # Trop de manifests imbriqués : ne pas déclarer ce flux valide.
        return False

    assert manifest is not None
    if not any(tag in manifest.text for tag in ("#EXTINF:", "#EXT-X-PART:")):
        return False
    segment = _first_media_uri(manifest.text, manifest_url)
    if segment is None:
        return False
    segment = inherit_vidzy_signature(segment, manifest_url)
    segment_path = urlsplit(segment).path.lower()
    is_transport_stream = segment_path.endswith((".ts", ".m2ts"))
    return _is_media_response(
        await _get(segment, ranged=True), transport_stream=is_transport_stream
    )


def _first_uri(playlist: str, base: str) -> str | None:
    """Première URI non commentée d'un manifeste, résolue en absolu."""
    from urllib.parse import urljoin

    for line in playlist.splitlines():
        stripped = line.strip()
        if stripped and not stripped.startswith("#"):
            return urljoin(base, stripped)
    return None


def _first_media_uri(playlist: str, base: str) -> str | None:
    """Première URI de segment, y compris les parts LL-HLS, résolue en absolu."""
    from urllib.parse import urljoin

    for line in playlist.splitlines():
        stripped = line.strip()
        if stripped.startswith("#EXT-X-PART:"):
            match = re.search(r'\bURI="([^"]+)"', stripped)
            if match:
                return urljoin(base, match.group(1))
        elif stripped and not stripped.startswith("#"):
            return urljoin(base, stripped)
    return None


async def extract_direct_stream(embed_url: str, client: httpx.AsyncClient | None = None) -> tuple[str, str] | None:
    """Récupère un flux direct pris en charge, ou None si l'extraction échoue."""
    target_url = unwrap_embed_url(embed_url)
    host_kind = identify_host(target_url)
    if host_kind is None:
        return None

    hit, cached = _cache_get(target_url)
    if hit:
        return cached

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
            # La page d'embed a une borne propre de 10 s ; la sonde directe est
            # limitée séparément à _PROBE_TIMEOUT juste après l'extraction.
            async with httpx.AsyncClient(timeout=10.0, follow_redirects=True) as own_client:
                html = await _fetch(own_client)
    except (httpx.HTTPError, TimeoutError, asyncio.TimeoutError):
        _cache_set(target_url, None)
        return None
    except Exception:
        logger.debug("Extraction directe échouée pour %s", embed_url, exc_info=True)
        _cache_set(target_url, None)
        return None

    parsed = parse_direct_stream(host_kind, html or "")
    if parsed is None:
        _cache_set(target_url, None)
        return None

    # Même verrou pour chaque hébergeur : un HLS n'est mis en cache « valide »
    # qu'après lecture du master, d'une playlist média et d'un segment binaire.
    stream_url, stream_type = parsed
    try:
        probe_client = client or httpx.AsyncClient(
            timeout=_PROBE_TIMEOUT, follow_redirects=True
        )
        try:
            ok = await asyncio.wait_for(
                _probe_stream(stream_url, stream_type, probe_client, referer=referer),
                timeout=_PROBE_TIMEOUT,
            )
        finally:
            if client is None and hasattr(probe_client, "aclose"):
                await probe_client.aclose()
    except Exception:
        _cache_set(target_url, None)
        return None
    result = parsed if ok else None
    _cache_set(target_url, result)
    return result


async def enrich_servers_with_direct(servers: list[dict]) -> list[dict]:
    """Ajoute les flux directs extraits en tête de chaque serveur compatible, en conservant l'embed en secours."""
    targets = [(idx, s) for idx, s in enumerate(servers) if identify_host(s.get("url", "")) is not None]
    if not targets:
        return servers

    # Tous démarrent en parallèle, mais on collecte d'abord les hôtes fiables.
    # Le budget global de 6 s est suivi d'une annulation des tâches restantes.
    async with httpx.AsyncClient(timeout=25.0, follow_redirects=True) as client:
        tasks: list[tuple[int, str, asyncio.Task]] = []
        for idx, server in targets:
            host_kind = identify_host(server.get("url", "")) or ""
            task = asyncio.create_task(extract_direct_stream(server["url"], client=client))
            tasks.append((idx, host_kind, task))

        reliable = [item for item in tasks if item[1] in _RELIABLE_HOSTS]
        others = [item for item in tasks if item[1] not in _RELIABLE_HOSTS]
        extraction: dict[int, tuple[str, str]] = {}
        deadline = asyncio.get_running_loop().time() + ENRICH_BUDGET_SECONDS

        for group in (reliable, others):
            waiting = [task for _, _, task in group if not task.done()]
            remaining = max(0.0, deadline - asyncio.get_running_loop().time())
            if waiting and remaining > 0:
                await asyncio.wait(waiting, timeout=remaining)
            for idx, _, task in group:
                if not task.done() or task.cancelled():
                    continue
                try:
                    result = task.result()
                except Exception:
                    continue
                if isinstance(result, tuple):
                    extraction[idx] = result

        pending = [task for _, _, task in tasks if not task.done()]
        for task in pending:
            task.cancel()
        if pending:
            await asyncio.gather(*pending, return_exceptions=True)

    extracted = [extraction.get(idx) for idx, _ in targets]

    by_idx: dict[int, tuple[str, str, str]] = {}
    for (idx, s), res in zip(targets, extracted):
        if isinstance(res, tuple):
            host_kind = identify_host(s.get("url", "")) or ""
            by_idx[idx] = (res[0], res[1], host_kind)

    if not by_idx:
        return servers

    _host_priority = {"voembed": 0, "uqload": 1, "vidzy": 2, "vidmoly": 3, "sendvid": 4}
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
