"""Cache des segments HLS dans Redis, sans dépendance externe.

Le serveur PlanetHoster expose une instance Redis dédiée par socket Unix
(`~/.redis/redis.sock`, 64 Mio, `allkeys-lru`). Le client Python officiel
exige Python ≥ 3.11 alors que le compte tourne en 3.10 : ce module parle
donc le protocole RESP directement, ce qui n'a rien d'aventureux pour les
quatre commandes dont nous avons besoin (GET, SET, DEL, INFO).

Règle d'or : **le cache ne doit jamais pouvoir casser une lecture.**
Toutes les opérations sont enveloppées, le timeout est très court, et
toute erreur se traduit par « pas de cache » plutôt que par une exception.
"""
from __future__ import annotations

import logging
import os
import socket
import threading

logger = logging.getLogger(__name__)

# Chemin par défaut du socket dédié au compte. `NOKATV_REDIS_SOCKET` permet
# de le surcharger (tests locaux) ; on le relit à chaque connexion pour que la
# surcharge soit prise en compte même si l'environnement change après import.
DEFAULT_SOCKET = "/home/wtzjscfs/.redis/redis.sock"


def redis_socket() -> str:
    return os.getenv("NOKATV_REDIS_SOCKET", DEFAULT_SOCKET)

PREFIX = "nokatv:hls:"
# Un objet plus gros que ça n'est pas mis en cache : certains CDN servent des
# segments de plusieurs Mio (voembed jusqu'à 3,5 Mio) qui videraient les 64 Mio.
MAX_ENTRY_BYTES = 2 * 1024 * 1024
# Une variante de 1 500 segments pèse ~300 Kio de manifeste ; au-delà, on
# préfère ne rien garder (ce n'est pas là que le gain se trouve).
MAX_PLAYLIST_BYTES = 512 * 1024

TTL_SECONDS = 300
# Connexion et petite réponse (GET manqué, SET, DEL) : très court, pour ne
# jamais ralentir un segment. Envoi d'un corps volumineux : plus large, un
# segment de 700 Kio a besoin de temps pour traverser le socket.
CONNECT_TIMEOUT = 0.3
READ_TIMEOUT = 0.5
WRITE_TIMEOUT = 3.0

# Interrupteur global : désactivé au premier échec de connexion pour éviter
# de payer 0,5 s de timeout à chaque segment si Redis est arrêté.
_enabled = True
_lock = threading.Lock()
_stats = {"hit": 0, "miss": 0, "set": 0, "error": 0, "skip": 0}


class RedisError(Exception):
    """Erreur de dialogue avec Redis (réseau, protocole, timeout)."""


def _encode(*parts: str) -> bytes:
    """Encode une commande RESP (tableau de chaînes binaires)."""
    out = [b"*%d\r\n" % len(parts)]
    for part in parts:
        raw = part.encode("utf-8") if isinstance(part, str) else part
        out.append(b"$%d\r\n%s\r\n" % (len(raw), raw))
    return b"".join(out)


def _read_reply(sock: socket.socket, limit: int) -> bytes | None:
    """Lit une réponse RESP et renvoie le corps d'un bulk string, ou None.

    On ne gère que les types que ces commandes peuvent renvoyer :
    `+` (statut), `:` (entier), `$` (bulk) et `-` (erreur).
    """
    buffer = b""
    while b"\r\n" not in buffer:
        chunk = sock.recv(65536)
        if not chunk:
            raise RedisError("connexion fermée")
        buffer += chunk
        if len(buffer) > limit + 1024:
            raise RedisError("réponse trop volumineuse")

    ligne, reste = buffer.split(b"\r\n", 1)
    if not ligne:
        raise RedisError("réponse vide")
    tete, valeur = ligne[:1], ligne[1:]

    if tete == b"-":
        raise RedisError(valeur.decode("utf-8", "replace"))
    if tete in (b"+", b":"):
        return None
    if tete != b"$":
        raise RedisError("type de réponse inattendu: %r" % tete)
    if valeur == b"-1":
        return None

    taille = int(valeur)
    if taille > limit:
        raise RedisError("objet trop gros (%d o)" % taille)

    corps = reste
    while len(corps) < taille + 2:
        chunk = sock.recv(min(65536, taille + 2 - len(corps)))
        if not chunk:
            raise RedisError("connexion fermée pendant la lecture")
        corps += chunk
    return corps[:taille]


def _call(commande: bytes, limit: int) -> bytes | None:
    """Ouvre une connexion, envoie une commande, renvoie la réponse."""
    global _enabled
    if not _enabled:
        return None
    sock = None
    try:
        sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        sock.settimeout(CONNECT_TIMEOUT)
        sock.connect(redis_socket())
        sock.settimeout(WRITE_TIMEOUT if len(commande) > 65536 else READ_TIMEOUT)
        sock.sendall(commande)
        sock.settimeout(READ_TIMEOUT)
        return _read_reply(sock, limit)
    except (OSError, RedisError, ValueError) as exc:
        # Une seule coupure suffit : on n'insiste pas, le service continue
        # comme si le cache n'existait pas.
        with _lock:
            _stats["error"] += 1
            _enabled = False
        logger.warning("Cache Redis indisponible sur %s (%s) — cache désactivé",
                       redis_socket(), exc)
        return None
    finally:
        if sock is not None:
            try:
                sock.close()
            except OSError:
                pass


def _key(url: str) -> str:
    return PREFIX + url


def get(url: str) -> bytes | None:
    """Renvoie le corps en cache, ou None. Ne lève jamais."""
    global _enabled
    if not _enabled:
        return None
    try:
        valeur = _call(_encode("GET", _key(url)), MAX_ENTRY_BYTES)
    except Exception:  # garde-fou : jamais d'exception vers la route
        return None
    with _lock:
        _stats["hit" if valeur is not None else "miss"] += 1
    return valeur


def set(url: str, body: bytes) -> None:
    """Met un corps en cache. Ne lève jamais, n'échoue jamais bruyamment."""
    if len(body) > MAX_ENTRY_BYTES:
        with _lock:
            _stats["skip"] += 1
        return
    try:
        _call(_encode("SET", _key(url), body, "EX", str(TTL_SECONDS)), 1024)
        with _lock:
            _stats["set"] += 1
    except Exception:
        pass


def invalidate(url: str) -> None:
    """Retire une entrée (utile pour les tests et le diagnostic)."""
    try:
        _call(_encode("DEL", _key(url)), 1024)
    except Exception:
        pass


def stats() -> dict:
    """Compteurs internes, exposés par l'en-tête `X-Cache` et `/health`."""
    with _lock:
        total = _stats["hit"] + _stats["miss"]
        taux = (100.0 * _stats["hit"] / total) if total else 0.0
        return {**_stats, "enabled": _enabled, "hit_rate": round(taux, 1)}


def reset_for_tests() -> None:
    """Réactive le cache et remet les compteurs à zéro (tests uniquement)."""
    global _enabled
    with _lock:
        _enabled = True
        for k in _stats:
            _stats[k] = 0
