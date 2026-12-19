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
# Sonde de disponibilité : autant de serveurs CDN en panne que de serveurs sains.
# On ne sert un flux direct qu'après avoir touché le premier octet d'un segment.
_PROBE_TIMEOUT = 5.0
# vidzy (uXX.vidzy.org) répond en 20-45 s au premier octet : la sonde standard
# le déclarait indisponible alors que le flux était sain. Budget dédié, plus large,
# tout en restant borné pour ne pas bloquer la réponse de /playback.
_PROBE_TIMEOUT_SLOW_HOSTS = {"vidzy": 30.0}
# Budget TOTAL de l'enrichissement synchrone. `asyncio.gather` attend le plus
# lent : sans plafond, un seul CDN lent (vidzy : 26-45 s) fait dépasser le
# timeout de 25 s du client PHP et /regarder bascule en 503 une fois sur deux.
ENRICH_BUDGET_SECONDS = 6.0
# Hôtes servis EN PRIORITÉ sur le chemin critique : ils aboutissent en ~1,5 s
# et ne doivent jamais être sacrifiés au profit d'un CDN lent. Mesuré : 3/3.
_RELIABLE_HOSTS = ("uqload", "voembed")
# Hôtes pour lesquels la sonde est ignorée : la page d'embed répond en ~1 s
# mais le CDN (uXX.vidzy.org) met 20-45 s au premier octet. Le flux est servi
# en secours derrière uqload ; le lecteur (loader + fallback auto) gère l'échec.
_SKIP_PROBE_HOSTS = {"vidzy"}
# Hôtes pour lesquels la sonde ne doit pas condamner sur une lenteur.
_LENIENT_PROBE_HOSTS = {"vidzy"}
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
_LENIENT_ATTEMPT_TIMEOUT = 8.0
_LENIENT_ATTEMPTS = 3
_LENIENT_BACKOFF = 0.4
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


async def _probe_stream(
    stream_url: str,
    stream_type: str,
    client: httpx.AsyncClient,
    *,
    lenient: bool = False,
) -> bool:
    """Vrai si le flux répond réellement (segment joignable), faux sinon.

    Extrait du seul manifeste n'est pas une preuve : certains nœuds CDN
    renvoient 403 alors que l'URL a bien été extraite. On demande 1 Ko du
    premier segment (`Range`), ce qui autorise un 206 sans coût notable.

    `lenient` (hôtes notoirement lents, cf. _LENIENT_PROBE_HOSTS) : une lenteur
    ne condamne plus le flux. Seul un refus explicite (4xx) ou cinq échecs
    consécutifs le font. Un flux lent mais sain était jusqu'ici écarté, alors
    qu'un flux mort renvoyait de toute façon une erreur : la distinction ne
    coûte rien et évite de jeter des sources valides.
    """
    if lenient:
        return await _probe_stream_lenient(stream_url, stream_type)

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


async def _probe_stream_lenient(stream_url: str, stream_type: str) -> bool:
    """Sonde tolérante pour les CDN lents (20-45 s au premier octet).

    Politique : un refus explicite (4xx) sur le manifeste condamne le flux ;
    une lenteur, une coupure ou un 5xx ne le font pas. Cinq tentatives
    consécutives vers le manifeste avant de rendre un verdict négatif.
    """
    headers = {**_HEADERS, "Accept": "*/*", "Range": _PROBE_RANGE}
    last_err: str | None = None
    for _ in range(_LENIENT_ATTEMPTS):
        probe_client = httpx.AsyncClient(timeout=_LENIENT_ATTEMPT_TIMEOUT, follow_redirects=True)
        try:
            resp = await asyncio.wait_for(
                probe_client.get(stream_url, headers=headers),
                timeout=_LENIENT_ATTEMPT_TIMEOUT,
            )
        except (httpx.HTTPError, TimeoutError, asyncio.TimeoutError) as exc:
            last_err = type(exc).__name__
            await asyncio.sleep(_LENIENT_BACKOFF)
            continue
        finally:
            if hasattr(probe_client, "aclose"):
                await probe_client.aclose()
        if 400 <= resp.status_code < 500:
            logger.debug("Sonde stricte : %s refuse la requête (%d)", stream_url, resp.status_code)
            return False
        if resp.status_code in (200, 206):
            # Le manifeste répond : le CDN est simplement lent, pas mort.
            return True
        last_err = f"HTTP {resp.status_code}"
        await asyncio.sleep(_LENIENT_BACKOFF)
    logger.debug("Sonde tolérante : %s reste muet (%s)", stream_url, last_err)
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
            # 4 s suffit pour la page d'embed elle-même (réponse en ~1,5 s) ;
            # c'est la sonde qui a besoin de marge sur les CDN lents.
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

    # Hôtes à CDN trop lent pour une sonde synchrone (vidzy) : on retourne
    # l'URL extraite dès la lecture du HTML ; le lecteur gère le secours.
    if host_kind in _SKIP_PROBE_HOSTS:
        _cache_set(target_url, parsed)
        return parsed

    # Dernier verrou : le flux doit répondre maintenant, pas seulement exister.
    stream_url, stream_type = parsed
    try:
        _budget = _PROBE_TIMEOUT_SLOW_HOSTS.get(host_kind, _PROBE_TIMEOUT)
        probe_client = client or httpx.AsyncClient(
            timeout=_budget, follow_redirects=True
        )
        try:
            ok = await asyncio.wait_for(
                _probe_stream(
                    stream_url, stream_type, probe_client,
                    lenient=host_kind in _LENIENT_PROBE_HOSTS,
                ),
                timeout=_budget,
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

    # 4 s serait trop court pour vidzy (cf. _PROBE_TIMEOUT_SLOW_HOSTS) ; la borne
    # réelle reste le wait_for de _probe_stream, par hôte.
    # Deux vagues, pas une : les hôtes fiables (uqload, voembed — ~1,5 s) d'abord,
    # les autres ensuite avec le temps restant. `gather` seul attendait le plus
    # lent et faisait perdre les flux rapides au passage.
    async with httpx.AsyncClient(timeout=25.0, follow_redirects=True) as client:
        extract_taches: list[tuple[int, asyncio.Task]] = []
        for idx, s in targets:
            extract_taches.append((idx, asyncio.ensure_future(extract_direct_stream(s["url"], client=client))))

        fiables = [(i, tk) for i, tk in extract_taches
                   if (identify_host(next(s["url"] for j, s in targets if j == i)) or "") in _RELIABLE_HOSTS]
        autres = [(i, tk) for i, tk in extract_taches if (i, tk) not in fiables]

        extraction: dict[int, tuple[str, str]] = {}
        if fiables:
            finis, _ = await asyncio.wait([tk for _, tk in fiables], timeout=ENRICH_BUDGET_SECONDS)
            for i, tk in fiables:
                if tk in finis and not tk.cancelled() and tk.exception() is None and tk.result():
                    extraction[i] = tk.result()
        if autres:
            restant = max(1.0, ENRICH_BUDGET_SECONDS - 2.0)
            finis, en_cours = await asyncio.wait([tk for _, tk in autres], timeout=restant)
            for i, tk in autres:
                if tk in finis and not tk.cancelled() and tk.exception() is None and tk.result():
                    extraction[i] = tk.result()
            for _, tk in autres:
                if not tk.done():
                    tk.cancel()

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
