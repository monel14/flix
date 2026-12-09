"""Préparation des liens de lecture : proxification des flux directs.

Problème résolu
---------------
Un lien `.m3u8` ne peut pas être mis dans une `<iframe>` : le navigateur ne
sait pas lire une playlist en navigation, il la télécharge (d'où le popup
« Télécharger ce fichier Vidéo »). Et même lu par `hls.js`, le CDN refuse la
requête si le Referer est étranger (anti-hotlink uqload → page premium).

On distingue donc deux familles de serveurs :

* flux direct (`type` = hls / mp4) → on pointe la balise `<video>` du site,
  via le proxy de notre domaine (`/hls/<token>/<sig>`) qui forge le Referer.
* embed (ifrare d'un hébergeur) → comportement historique inchangé.

Le helper ne modifie que les serveurs directs reconnus par `identify_host()`.
Tout le reste est renvoyé tel quel : aucune régression possible sur les
serveurs non supportés (Vidzy, VOE, Dood, Streamtape…).
"""
from __future__ import annotations

import logging

from services.hls_proxy import host_family, proxy_path
from services.player_policy import detect_stream_type
from services.stream_extractor import identify_host, unwrap_embed_url

logger = logging.getLogger(__name__)

DIRECT_TYPES = ("hls", "mp4")


def is_direct(server: dict) -> bool:
    """Vrai si le serveur pointe un flux lisible par <video> (pas une iframe)."""
    link = server.get("server_link") or server.get("url") or ""
    if not link.startswith(("http://", "https://")):
        return False
    kind = detect_stream_type(link, server.get("server_type") or server.get("type") or "")
    return kind in DIRECT_TYPES


def prepare_servers(servers: list) -> list:
    """Ajoute `player_src` et `is_direct` à chaque serveur, sans muter l'entrée.

    * `is_direct`   : le template choisit <video> (True) ou <iframe> (False).
    * `player_src`  : URL réellement consommée par le lecteur. Pour un flux
      direct dont le CDN est derrière un anti-hotlink connu, c'est une URL
      proxifiée signée ; sinon on garde l'URL d'origine.
    """
    prepared: list = []
    for server in servers:
        item = dict(server)
        link = item.get("server_link") or item.get("url") or ""
        direct = is_direct(item)

        if direct:
            # Flux déjà extrait d'un hébergeur supporté : on proxifie pour
            # forger le Referer. Sinon (CDN ouvert) on sert l'URL telle quelle.
            target = unwrap_embed_url(link)
            family = host_family(_hostname(target))
            if family == "uqload" or (family == "vidzy" and "/hls2/" in target):
                item["player_src"] = proxy_path(link)
            else:
                item["player_src"] = link
            item["server_type"] = "hls" if detect_stream_type(link) == "hls" else "mp4"
        else:
            item["player_src"] = link

        item["is_direct"] = direct
        prepared.append(item)

    return prepared


def direct_count(servers: list) -> int:
    """Nombre de serveurs directs (utile pour les tests et le diagnostic)."""
    return sum(1 for s in servers if is_direct(s))


def _hostname(url: str) -> str:
    from urllib.parse import urlsplit

    try:
        return urlsplit(url).hostname or ""
    except ValueError:
        return ""


def should_enrich(server: dict) -> bool:
    """Vrai si l'embed peut être converti en flux direct par l'extracteur."""
    link = server.get("server_link") or server.get("url") or ""
    return identify_host(link) is not None
