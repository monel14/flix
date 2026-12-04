"""Politique de sandbox iframe et priorisation des serveurs pour les lecteurs.

Le mode sandbox a été retiré de l'ensemble des lecteurs vidéo pour garantir
la pleine compatibilité des flux HLS (blob workers JWPlayer, Vidmoly, VOE, etc.)
et éviter les erreurs de lecture ("Video playback error").

La priorisation des serveurs place en tête les flux directs (.m3u8/.mp4/.webm),
puis les hébergeurs peu intrusifs, puis les lecteurs neutres, et relègue en fin
de liste les hébergeurs connus pour leurs pop-ups et redirections publicitaires.
"""
from __future__ import annotations

import re
from typing import Iterable, TypeVar
from urllib.parse import urlsplit

T = TypeVar("T")

VIDZY_SANDBOX = ""
RESTRICTED_SANDBOX = ""
DEFAULT_SANDBOX = ""

DIRECT_STREAM_TYPES = frozenset({"hls", "m3u8", "mp4", "video", "direct"})
_DIRECT_EXT_RE = re.compile(r"\.(m3u8|mp4|webm)$", re.IGNORECASE)

_CLEAN_HOST_RE = re.compile(
    r"(?:^|\.)(?:sibnet|sendvid|mail\.ru|mytv|ok\.ru|vk\.com|vkvideo|dailymotion|dai\.ly|vidmoly|uqload)(?:\.|$)",
    re.IGNORECASE,
)
_AD_HEAVY_HOST_RE = re.compile(
    r"(?:^|\.)(?:vidzy|voe|streamtape|shavetape|doodstream|dood|d000d|ds2play|mixdrop|filemoon|streamwish|wishembed|vidhidepro|vidhide|upstream|vidoza|hqq|waaw|netu)(?:\.|$)",
    re.IGNORECASE,
)
_CLEAN_NAME_RE = re.compile(
    r"\b(?:sibnet|sendvid|mail\.ru|mytv|my tv|ok\.ru|vk|dailymotion|vidmoly|uqload)\b",
    re.IGNORECASE,
)
_AD_HEAVY_NAME_RE = re.compile(
    r"\b(?:vidzy|voe|streamtape|doodstream|dood|mixdrop|filemoon|streamwish|vidhide|upstream|vidoza|netu)\b",
    re.IGNORECASE,
)


def _field(server, *names: str) -> str:
    for name in names:
        val = server.get(name) if isinstance(server, dict) else getattr(server, name, None)
        if isinstance(val, str) and val.strip():
            return val.strip()
    return ""


def detect_stream_type(url: str, server_type: str = "") -> str:
    """Normalise le type de flux ('hls', 'mp4', 'direct', ou 'embed')."""
    stype = (server_type or "").strip().lower()
    if stype in DIRECT_STREAM_TYPES:
        return stype
    path = urlsplit(url).path
    m = _DIRECT_EXT_RE.search(path)
    if m:
        ext = m.group(1).lower()
        return "hls" if ext == "m3u8" else "mp4" if ext == "mp4" else "direct"
    return stype or "embed"


def is_direct_stream(server) -> bool:
    """Retourne True si le serveur pointe vers un flux vidéo direct (.m3u8/.mp4/.webm)."""
    url = _field(server, "url", "server_link")
    stype = _field(server, "type", "server_type").lower()
    return stype in DIRECT_STREAM_TYPES or bool(_DIRECT_EXT_RE.search(urlsplit(url).path))


def server_priority_key(server) -> int:
    """Score de priorité (0 = flux direct, 1 = hébergeur propre, 2 = neutre, 3 = pop-up/pub)."""
    if is_direct_stream(server):
        return 0
    url = _field(server, "url", "server_link")
    netloc = urlsplit(url).netloc.lower().split(":")[0]
    name = _field(server, "name", "server_name")
    if netloc:
        if _AD_HEAVY_HOST_RE.search(netloc):
            return 3
        if _CLEAN_HOST_RE.search(netloc):
            return 1
    if name:
        if _AD_HEAVY_NAME_RE.search(name):
            return 3
        if _CLEAN_NAME_RE.search(name):
            return 1
    return 2


def prioritize_servers(servers: Iterable[T]) -> list[T]:
    """Trie les serveurs de lecture par propreté décroissante en conservant l'ordre relatif."""
    return sorted(servers, key=server_priority_key)


def player_sandbox(server) -> str:
    """Retourne une chaîne vide : le mode sandbox est désactivé sur tous les lecteurs."""
    return ""

