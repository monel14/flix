"""Enrichissement des serveurs du player HTML avec les flux directs.

Différence avec `services/api_catalog.py` : celui-ci sert l'API JSON, tandis
que les routes `/regarder/...`, `/regarder-anime/...` et
`/regarder-drama/...` construisent leur liste elles-mêmes et n'appelaient
jusqu'ici aucun extracteur. Résultat : le lecteur du site n'a jamais vu de
flux direct, seulement des iframes.

Politique de repli : toute erreur (réseau, extraction, proxy) laisse la
liste d'origine intacte. Mieux vaut une iframe avec publicité qu'un écran
noir ; l'extraction est un bonus, jamais un prérequis.
"""
from __future__ import annotations

import logging

from services.player_links import prepare_servers
from services.stream_extractor import enrich_servers_with_direct

logger = logging.getLogger(__name__)


def _adapt(servers: list) -> list:
    """Convertit la forme `server_link` (routes) vers la forme `url` (extracteur)."""
    adapted = []
    for server in servers:
        item = dict(server)
        item["url"] = item.get("server_link") or ""
        item["name"] = item.get("server_name") or "Serveur"
        item["type"] = item.get("server_type") or "embed"
        adapted.append(item)
    return adapted


def _restore(adapted: list) -> list:
    """Reconvertit vers la forme attendue par les templates."""
    restored = []
    for item in adapted:
        server = dict(item)
        server["server_link"] = item.get("url") or ""
        server["server_name"] = item.get("name") or "Serveur"
        restored.append(server)
    return restored


async def with_direct_streams(servers: list) -> list:
    """Renvoie les serveurs enrichis de flux directs, prêts pour le template.

    Ne lève jamais : en cas d'échec, renvoie `servers` tel quel.
    """
    if not servers:
        return servers
    try:
        enriched = await enrich_servers_with_direct(_adapt(servers))
    except Exception as exc:  # extraction = bonus, jamais bloquant
        logger.warning("Enrichissement direct ignoré : %s", exc)
        enriched = servers
    try:
        return prepare_servers(_restore(enriched) if enriched is not servers else enriched)
    except Exception as exc:
        logger.warning("Préparation des liens ignorée : %s", exc)
        return servers
