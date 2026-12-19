"""Route de proxy HLS : sert manifestes et segments depuis notre domaine.

Voir services/hls_proxy.py pour le pourquoi (contournement de l'anti-hotlink
par Referer et suppression de toute iframe publicitaire).
"""
from __future__ import annotations

import logging
from urllib.parse import urlsplit

import httpx
from fastapi import APIRouter, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import Response, StreamingResponse

from services import hls_cache
from services import hls_proxy as hp

logger = logging.getLogger(__name__)
router = APIRouter()

TIMEOUT = httpx.Timeout(connect=6.0, read=20.0, write=20.0, pool=6.0)
# Les CDN vidzy (uXX.vidzy.org) mettent 20-45 s au premier octet.
VIDZY_TIMEOUT = httpx.Timeout(connect=6.0, read=45.0, write=20.0, pool=6.0)
_CHUNK = 64 * 1024

# En-têtes communs aux manifestes, segments et erreurs. Le joker couvre le cas
# du frontend déplacé (InfinityFree) sans avoir à énumérer les hôtes : l'accès
# est protégé par la signature HMAC du chemin, pas par un cookie de session.
_CORS = {
    "Access-Control-Allow-Origin": "*",
    "Access-Control-Allow-Methods": "GET, HEAD, OPTIONS",
    "Access-Control-Allow-Headers": "Range, Content-Type",
    "Access-Control-Expose-Headers": "Content-Length, Content-Range, Accept-Ranges",
}


def _cors_headers() -> dict:
    return dict(_CORS)


@router.api_route("/hls/{token}/{signature}", methods=["GET", "HEAD", "OPTIONS"])
async def hls_proxy(token: str, signature: str, request: Request):
    """Relaie un manifeste ou un segment HLS en forçant le bon Referer.

    Le frontend peut vivre sur un autre domaine que cette API : hls.js charge
    alors le manifeste en XHR cross-origin, ce qui exige un en-tête CORS et
    une réponse au preflight. Les quatre segments suivants ne demandent pas de
    préflight, mais `OPTIONS` doit tout de même être accepté par le routeur.
    """
    # Preflight : la signature n'est pas encore vérifiable (pas de corps).
    if request.method == "OPTIONS":
        return Response(status_code=204, headers=_cors_headers())

    if not hp.verify_path(token, signature):
        return Response("Signature invalide", status_code=403, headers=_cors_headers())

    upstream_url = hp.decode_url(token)
    if upstream_url is None:
        return Response("URL refusée", status_code=403, headers=_cors_headers())

    # Cache d'abord : un segment déjà mémorisé ne doit déclencher AUCUN appel
    # réseau vers l'hébergeur. La lecture Redis est bloquante et brève, on la
    # pousse dans le pool de threads pour ne pas figer la boucle asyncio.
    en_cache = await run_in_threadpool(hls_cache.get, upstream_url)
    if en_cache is not None:
        return Response(
            content=en_cache,
            media_type="video/mp2t",
            headers={
                "Cache-Control": "public, max-age=300",
                "X-Robots-Tag": "noindex, nofollow",
                "X-Cache": "HIT",
                **_CORS,
            },
        )

    req_timeout = VIDZY_TIMEOUT if hp.host_family(urlsplit(upstream_url).hostname or "") == "vidzy" else TIMEOUT
    try:
        async with httpx.AsyncClient(follow_redirects=False, timeout=req_timeout) as client:
            # Redirections suivies à la main, revalidées à chaque saut.
            for _ in range(4):
                upstream = await client.get(upstream_url, headers=hp.upstream_headers(upstream_url))
                if upstream.status_code not in (301, 302, 303, 307, 308):
                    break
                location = upstream.headers.get("location", "")
                nxt = str(httpx.URL(upstream_url).join(location)) if location else ""
                if not hp.sanitize_upstream(nxt):
                    logger.info("hls_proxy redirection refusée: %s", nxt[:120])
                    return Response("Redirection refusée", status_code=502, headers=_cors_headers())
                upstream_url = nxt
    except httpx.HTTPError as exc:
        logger.warning("hls_proxy amont KO %s : %s", upstream_url[:100], exc)
        return Response("Source indisponible", status_code=502, headers=_cors_headers())

    if upstream.status_code >= 400:
        return Response("Source indisponible", status_code=502, headers=_cors_headers())

    body = upstream.content
    content_type = upstream.headers.get("content-type", "application/octet-stream")

    if hp.is_playlist(content_type, upstream_url, body):
        if len(body) > hp.MAX_PLAYLIST_BYTES:
            return Response("Manifeste trop volumineux", status_code=502, headers=_cors_headers())
        rewritten = hp.rewrite_playlist(body.decode("utf-8", "replace"), upstream_url)
        return Response(
            content=rewritten,
            media_type="application/vnd.apple.mpegurl",
            headers={
                "Cache-Control": "no-store",
                "X-Robots-Tag": "noindex, nofollow",
                **_CORS,
            },
        )

    # Segment vidéo/audio : on sert depuis Redis s'il y est, sinon on le
    # mémorise. Le cache ne couvre que les segments — les manifestes portent
    # un jeton unique et ne bénéficieraient jamais d'une seconde lecture.
    await run_in_threadpool(hls_cache.set, upstream_url, body)
    return StreamingResponse(
        iter([body]),
        media_type=content_type,
        headers={
            "Cache-Control": "public, max-age=300",
            "X-Robots-Tag": "noindex, nofollow",
            "X-Cache": "MISS",
            **_CORS,
        },
    )
