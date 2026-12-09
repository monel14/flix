"""Politique de sandbox iframe et priorisation des serveurs pour les lecteurs.

Le mode sandbox a été retiré de l'ensemble des lecteurs vidéo pour garantir
la pleine compatibilité des flux HLS (blob workers JWPlayer, Vidmoly, VOE, etc.)
et éviter les erreurs de lecture ("Video playback error").

⚠️ Le sandbox n'est PAS la parade anti-pop-up : plusieurs hébergeurs
(vidzy.org notamment) désactivent la lecture si le sandbox bloque leurs
poignées de main. La vraie parade est de servir un flux direct lu par notre
propre lecteur (voir services/stream_extractor.py), pas de brider l'iframe.
"""
from __future__ import annotations

from urllib.parse import urlsplit

VIDZY_SANDBOX = ""
RESTRICTED_SANDBOX = ""
DEFAULT_SANDBOX = ""

# Ordre de préférence des sources. Un serveur listé ici passe devant les autres,
# car son flux direct est extractible et se lit donc sans iframe ni publicité.
#   uqload  : master HLS multi-débit, CORS `*`, sans verrou de licence.
#   vidmoly : HLS, dépend de la disponibilité du host miroir.
#   vidzy   : PAS extractible (poignée de main /hls2/key verrouillée par CORS).
_PREFERRED_SERVERS = ("uqload", "vidmoly")
# vidzy passe en dernier : c'est le seul hôte resté non contournable,
# donc le pire choix comme source par défaut (pub + anti-adblock).
_DEPRIORITIZED_SERVERS = ("vidzy",)

_STREAM_SUFFIXES = (".m3u8", ".mp4", ".webm", ".m4v")


def player_sandbox(server) -> str:
    """Retourne une chaîne vide : le mode sandbox est désactivé sur tous les lecteurs."""
    return ""


def detect_stream_type(link: str, declared: str = "") -> str:
    """Déduit le type de flux d'un lien : 'hls', 'mp4' ou 'embed'.

    Le type déclaré par la source n'est pas fiable (souvent 'embed' même pour
    un .m3u8). On se fie d'abord à l'extension réelle de l'URL.
    """
    try:
        path = urlsplit(link or "").path.lower()
    except (ValueError, AttributeError):
        path = ""
    if path.endswith(".m3u8"):
        return "hls"
    if path.endswith(_STREAM_SUFFIXES[1:]):
        return "mp4"
    declared = (declared or "").lower()
    if declared in ("hls", "m3u8"):
        return "hls"
    if declared in ("mp4", "video", "direct"):
        return "mp4"
    return declared or "embed"


def _server_rank(server: dict) -> tuple[int, int, str]:
    """Clé de tri : flux directs d'abord, puis hébergeurs contournables,
    puis le reste, puis les hôtes déproritisés. Stable et idempotent."""
    name = (server.get("name") or server.get("server_name") or "").lower()
    url = (server.get("url") or server.get("server_link") or "").lower()
    kind = detect_stream_type(url, server.get("type") or server.get("server_type") or "")

    # Un flux direct (hls/mp4) passe toujours devant une iframe embed.
    is_direct = 0 if kind in ("hls", "mp4") else 1
    # Parmi les embeds, l'hôte extractible est préférable.
    for i, host in enumerate(_PREFERRED_SERVERS):
        if host in name or host in url:
            return (is_direct, i, name)
    if any(host in name or host in url for host in _DEPRIORITIZED_SERVERS):
        return (is_direct, 90, name)
    return (is_direct, 50, name)


def prioritize_servers(servers: list) -> list:
    """Réordonne les serveurs : directs d'abord, hébergeurs sans licence
    verrouillée ensuite, vidzy en dernier. Ne modifie pas la liste d'entrée.
    """
    if not servers:
        return servers
    return sorted(servers, key=_server_rank)
