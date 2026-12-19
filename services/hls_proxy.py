"""Proxy HLS côté serveur — la seule voie qui contourne l'anti-hotlink.

Pourquoi ce module existe
-------------------------
uqload protège ses flux par **referer**. Vidzy signe ses playlists et segments
avec les paramètres `s` et `e` présents dans l'URL du master : le proxy les
recopie sur les URI HLS enfants. Contrôle uqload du 2026-12-09 :

    GET master.m3u8   Referer: https://uqload.vc/   -> 200, vrai master
    GET master.m3u8   Referer: https://nokatv.xyz/  -> 302 /taunt/promo/master.m3u8
    GET master.m3u8   (sans Referer)                -> 403

Le navigateur d'un visiteur envoie donc *toujours* un référent étranger :
soit l'iframe (page premium « Direct HLS needs Premium »), soit `hls.js`
(302 vers une playlist leurre de 105 octets qui boucle sur elle-même).

La parade : le serveur applicatif récupère lui-même le manifeste et les
segments en forçant `Referer: https://<host>/`, puis les sert depuis notre
domaine. Le navigateur ne parle plus qu'à nous : aucun référent étranger ne
part, aucune page premium, aucune publicité — et surtout **aucune iframe**.

Ce que le module NE fait pas
----------------------------
* Il ne retire aucun DRM : un flux chiffré resterait illisible.
* Il ne devine pas les URLs : il ne relaie que des URLs déjà extraites par
  `services/stream_extractor.py`, et uniquement sur des hôtes autorisés.

Sécurité
--------
* Hôtes : liste blanche stricte (`allowed_host()`), impossible de viser un
  autre domaine, donc pas de SSRF ni de proxy ouvert.
* Signature HMAC : une URL proxifiée n'est servie que si elle a été émise par
  nous (`sign_path` / `verify_path`). Un tiers ne peut pas se servir de ton
  serveur comme CDN.
* Redirections : suivies à la main, revalidées à chaque saut contre la même
  liste blanche (une redirection ne peut pas faire sortir du périmètre).
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import os
import re
from urllib.parse import parse_qsl, quote, urlencode, urlsplit, urlunsplit

# Hôtes de diffusion autorisés (CDN des hébergeurs supportés).
_ALLOWED_PATTERNS = (
    re.compile(r"^(?:[a-z0-9-]+\.)*uqload\.[a-z]{2,6}$", re.IGNORECASE),
    re.compile(r"^(?:[a-z0-9-]+\.)*vidzy\.[a-z]{2,6}$", re.IGNORECASE),
    # voembed.net : page d'embed. Le flux vit sur son CDN (vmpx/vmptp.online),
    # dont les segments sont verrouillés sur l'IP qui a forgé le jeton.
    re.compile(r"^(?:[a-z0-9-]+\.)*voembed\.[a-z]{2,6}$", re.IGNORECASE),
    re.compile(r"^(?:[a-z0-9-]+\.)*(?:vmpx|vmptp)\.online$", re.IGNORECASE),
)

# Referer à forger, par famille d'hôte : c'est tout le secret du contournement.
_REFERERS = {
    "uqload": "https://uqload.vc/",
    "vidzy": "https://vidzy.org/",
    "voembed": "https://voembed.net/",
}

MAX_PLAYLIST_BYTES = 4 * 1024 * 1024
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
)


def _secret() -> bytes:
    """Clé HMAC : HLS_PROXY_SECRET si fourni, sinon dérivée de SITE_URL."""
    raw = os.getenv("HLS_PROXY_SECRET") or os.getenv("SITE_URL") or "nokatv-hls-proxy"
    return raw.encode("utf-8")


def allowed_host(hostname: str) -> bool:
    """Vrai si l'hôte fait partie du périmètre de diffusion autorisé."""
    host = (hostname or "").lower().rstrip(".")
    if not host:
        return False
    return any(p.match(host) for p in _ALLOWED_PATTERNS)


def host_family(hostname: str) -> str:
    """Famille d'hôte ('uqload', 'vidzy', 'voembed') — détermine le Referer."""
    host = (hostname or "").lower()
    if "uqload" in host:
        return "uqload"
    if "vidzy" in host:
        return "vidzy"
    if "voembed" in host or ".vmpx.online" in host or ".vmptp.online" in host:
        return "voembed"
    return ""


def referer_for(hostname: str) -> str:
    """Referer d'origine à envoyer au CDN pour obtenir le vrai manifeste."""
    return _REFERERS.get(host_family(hostname), "")


def sanitize_upstream(url: str) -> str | None:
    """Valide une URL amont : https, hôte autorisé, pas de credentials."""
    try:
        parts = urlsplit(url)
    except ValueError:
        return None
    if parts.scheme != "https" or not parts.hostname:
        return None
    if parts.username is not None or parts.password is not None:
        return None
    if not allowed_host(parts.hostname):
        return None
    return url


def encode_url(url: str) -> str:
    """Encode une URL amont en base64url compact (sans padding)."""
    return base64.urlsafe_b64encode(url.encode("utf-8")).decode("ascii").rstrip("=")


def decode_url(token: str) -> str | None:
    """Décode un jeton base64url et revalide l'URL obtenue."""
    if not token or len(token) > 4096:
        return None
    try:
        padded = token + "=" * (-len(token) % 4)
        url = base64.urlsafe_b64decode(padded.encode("ascii")).decode("utf-8")
    except (ValueError, UnicodeDecodeError):
        return None
    return sanitize_upstream(url)


def sign_path(token: str) -> str:
    """Signature courte (16 hex) du jeton, pour empêcher l'usage tiers."""
    return hmac.new(_secret(), token.encode("ascii", "ignore"), hashlib.sha256).hexdigest()[:16]


def verify_path(token: str, signature: str) -> bool:
    return hmac.compare_digest(sign_path(token), signature or "")


def proxy_path(url: str) -> str:
    """Construit l'URL proxifiée de notre domaine pour une URL amont."""
    token = encode_url(url)
    return f"/hls/{token}/{sign_path(token)}"


def inherit_vidzy_signature(url: str, base_url: str) -> str:
    """Recopie s/e du master sur les URI `/hls/` ou `/hls2/` enfant de Vidzy.

    Le player Vidzy utilise un hook XHR pour ajouter ces paramètres à chaque
    requête. Une fois les playlists servies par notre proxy, c'est à nous de
    conserver cette signature quand une URI relative est résolue.
    """
    try:
        base = urlsplit(base_url)
        target = urlsplit(url)
    except ValueError:
        return url

    if (
        host_family(base.hostname or "") != "vidzy"
        or host_family(target.hostname or "") != "vidzy"
    ):
        return url
    hls_paths = ("/hls/", "/hls2/")
    if not any(part in base.path.lower() for part in hls_paths):
        return url
    if not any(part in target.path.lower() for part in hls_paths):
        return url

    inherited = [
        (key, value)
        for key, value in parse_qsl(base.query, keep_blank_values=True)
        if key in {"s", "e"}
    ]
    if not inherited:
        return url

    pairs = parse_qsl(target.query, keep_blank_values=True)
    present = {key for key, _ in pairs}
    for key, value in inherited:
        if key not in present:
            pairs.append((key, value))
            present.add(key)
    return urlunsplit(
        (target.scheme, target.netloc, target.path, urlencode(pairs), target.fragment)
    )


def rewrite_playlist(playlist: str, base_url: str) -> str:
    """Réécrit un manifeste HLS : chaque URI autorisée pointe vers notre proxy.

    Les lignes `#EXT-X-MEDIA:...URI="..."` et les lignes d'URI nues sont
    traitées. Pour Vidzy, la signature `s/e` du master est propagée aux playlists
    et segments enfants sous `/hls/` ou `/hls2/`. Les autres balises restent inchangées.
    """
    from urllib.parse import urljoin

    out_lines: list[str] = []
    for line in playlist.splitlines():
        stripped = line.strip()
        if not stripped:
            out_lines.append(line)
            continue
        if stripped.startswith("#"):
            # URI= dans les balises #EXT-X-MEDIA / #EXT-X-MAP / #EXT-X-KEY
            def _sub(m: re.Match) -> str:
                absolute = urljoin(base_url, m.group(2))
                absolute = inherit_vidzy_signature(absolute, base_url)
                if not sanitize_upstream(absolute):
                    return m.group(0)
                return f'{m.group(1)}{proxy_path(absolute)}{m.group(3)}'

            line = re.sub(r'(URI=")([^"]+)(")', _sub, line)
            out_lines.append(line)
            continue
        absolute = urljoin(base_url, stripped)
        absolute = inherit_vidzy_signature(absolute, base_url)
        if not sanitize_upstream(absolute):
            out_lines.append(line)
            continue
        out_lines.append(proxy_path(absolute))
    return "\n".join(out_lines)


def upstream_headers(url: str) -> dict:
    """En-têtes à envoyer au CDN : UA navigateur + Referer de l'hébergeur."""
    headers = {
        "User-Agent": USER_AGENT,
        "Accept": "*/*",
        "Accept-Language": "fr-FR,fr;q=0.9,en;q=0.8",
    }
    referer = referer_for(urlsplit(url).hostname or "")
    if referer:
        headers["Referer"] = referer
        headers["Origin"] = referer.rstrip("/")
    return headers


def is_playlist(content_type: str, url: str, body: bytes) -> bool:
    """Détecte un manifeste HLS (par type, extension ou contenu)."""
    ct = (content_type or "").lower()
    if "mpegurl" in ct:
        return True
    if urlsplit(url).path.lower().endswith((".m3u8", ".m3u")):
        return True
    return body[:16].lstrip().startswith(b"#EXTM3U")
