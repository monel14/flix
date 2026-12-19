"""Préparation des liens de lecture : proxification des flux directs.

Deux lecteurs consomment ces liens :

* le **frontend Vue/PHP** (`frontend/`), via `GET /api/v1/playback/...`. Il lit
  les champs `url` et `type` (`frontend/public/index.php` exige une URL absolue
  valide, `app.ts` cherche le préfixe `/hls/`).
* les **routes HTML Jinja** (`routes/player.py`, `anime.py`, `drama.py` via
  `services/player_media.py`), qui lisent `player_src` et `is_direct`.

`prepare_servers` renseigne donc les deux jeux de champs : les templates
continuent de fonctionner sans modification, et l'API sert au frontend une URL
directement exploitable par sa balise `<video>`.

Deux problèmes réglés ici
-------------------------
1. **Anti-hotlink.** Un flux uqload extrait porte une URL CDN qui exige un
   Referer uqload. Le navigateur d'un visiteur envoie forcément un référent
   étranger (la page elle-même), donc le CDN renvoie 302 vers une playlist
   leurre. On remplace ces URLs par `/hls/<token>/<sig>` : c'est notre serveur
   qui parle au CDN avec le bon Referer.

2. **Filtre du frontend.** `app.ts` écarte toute source dont l'origine est
   celle de la page (`u.origin !== location.origin`) et rejette ce que
   `new URL()` ne sait pas parser. Une URL relative `/hls/...` serait donc
   supprimée deux fois. On émet des URLs **absolues** vers notre domaine.

Aucun autre serveur n'est touché : les embeds (Vidzy, VOE, Dood…) restent
strictement inchangés.
"""
from __future__ import annotations

import logging
import os
from urllib.parse import urlsplit

from services.hls_proxy import host_family, proxy_path
from services.player_policy import detect_stream_type
from services.stream_extractor import identify_host, unwrap_embed_url

logger = logging.getLogger(__name__)

DIRECT_TYPES = ("hls", "mp4")


def api_origin() -> str:
    """Origine publique de l'API, qui sert aussi le proxy `/hls/`.

    Utilise `NOKATV_API_PUBLIC_URL`, la même variable que `routes/api_v1.py`
    emploie pour les affiches : la documentation la définit comme l'origine de
    l'application FastAPI, « pas celle du frontend s'il est déplacé ». C'est
    décisif ici, le frontend vit sur un hébergement distinct (InfinityFree) :
    une URL bâtie sur `SITE_URL` pointerait vers l'hébergeur PHP, qui ne sait
    pas relayer le flux et n'a pas la clé HMAC.
    """
    configured = (
        os.getenv("NOKATV_API_PUBLIC_URL")
        or os.getenv("SITE_URL")
        or "https://nokatv.xyz"
    )
    return configured.rstrip("/")


def _hostname(url: str) -> str:
    try:
        return urlsplit(url).hostname or ""
    except ValueError:
        return ""


def is_direct(server: dict) -> bool:
    """Vrai si le serveur pointe un flux lisible par <video> (pas une iframe)."""
    link = server.get("url") or server.get("server_link") or ""
    if not link.startswith(("http://", "https://")):
        return False
    declared = server.get("type") or server.get("server_type") or ""
    return detect_stream_type(link, declared) in DIRECT_TYPES


def absolute(src: str) -> str:
    """Rend absolue une URL de notre propre domaine."""
    if src.startswith(("/", "")) and not src.startswith("//") and not src.startswith("http"):
        return api_origin() + src
    return src


def proxy_target(server: dict) -> str | None:
    """Chemin `/hls/...` si le flux est derrière un anti-hotlink connu, sinon None.

    Le chemin est **relatif**, comme l'attendent les routes HTML qui le lisent
    depuis `data-src` sur le domaine de l'API. L'API v1, elle, le rend absolu :
    son frontend peut vivre sur un autre domaine.
    """
    link = server.get("url") or server.get("server_link") or ""
    declared = server.get("type") or server.get("server_type") or ""
    if detect_stream_type(link, declared) not in DIRECT_TYPES:
        return None
    target = unwrap_embed_url(link)
    target_parts = urlsplit(target)
    family = host_family(target_parts.hostname or "")
    path = target_parts.path.lower()
    vidzy_hls_path = family == "vidzy" and ("/hls/" in path or "/hls2/" in path)
    if family == "uqload" or vidzy_hls_path:
        return proxy_path(link)
    # voembed : le CDN verrouille les segments sur l'IP qui a forgé le jeton.
    # L'extracteur forge depuis le serveur, donc le navigateur doit repasser
    # par nous — sinon 403. On proxifie dès que le flux est extrait.
    if family == "voembed":
        return proxy_path(link)
    return None


def playback_url(server: dict) -> tuple[str, str]:
    """Retourne (url absolue à servir, type) pour le frontend de l'API.

    * flux direct derrière un anti-hotlink connu → URL absolue `/hls/...`
    * flux direct sur CDN ouvert               → URL d'origine, inchangée
    * embed                                    → URL d'origine, inchangée
    """
    link = server.get("url") or server.get("server_link") or ""
    declared = server.get("type") or server.get("server_type") or ""
    kind = detect_stream_type(link, declared)

    if kind not in DIRECT_TYPES:
        return link, declared or "embed"

    proxied = proxy_target(server)
    return (absolute(proxied), kind) if proxied else (link, kind)


def prepare_servers(servers: list) -> list:
    """Renseigne `url`/`type` (API) et `player_src`/`is_direct` (Jinja).

    Ne mute jamais l'entrée. Les deux contrats sont écrits ensemble pour que
    le frontend Vue et les routes HTML lisent la même source de vérité.
    """
    prepared: list = []
    for server in servers:
        item = dict(server)
        # Lire l'URL d'origine AVANT toute réécriture : proxy_target analyse
        # l'hôte amont (uqload/vidzy), qu'une URL déjà proxifiée masquerait.
        proxied = proxy_target(item)
        url, kind = playback_url(item)
        direct = kind in DIRECT_TYPES and is_direct(item)

        # Contrat de l'API v1 (frontend PHP/Vue) : URL absolue.
        item["url"] = url
        item["type"] = kind

        # Contrat des routes HTML (templates Jinja) : chemin relatif, consommé
        # par `data-src` depuis le domaine qui sert l'API.
        item["player_src"] = proxied or url
        item["is_direct"] = direct
        if direct:
            item["server_type"] = kind
        elif not item.get("server_type"):
            item["server_type"] = kind

        prepared.append(item)

    return prepared


def direct_count(servers: list) -> int:
    """Nombre de serveurs directs (utile pour les tests et le diagnostic)."""
    return sum(1 for s in servers if is_direct(s))


def should_enrich(server: dict) -> bool:
    """Vrai si l'embed peut être converti en flux direct par l'extracteur."""
    link = server.get("url") or server.get("server_link") or ""
    return identify_host(link) is not None
