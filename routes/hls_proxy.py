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


async def _close_upstream(stream_cm, client: httpx.AsyncClient | None) -> None:
    if stream_cm is not None:
        try:
            await stream_cm.__aexit__(None, None, None)
        except Exception:
            pass
    if client is not None:
        try:
            await client.aclose()
        except Exception:
            pass


def _looks_like_playlist_meta(content_type: str, url: str) -> bool:
    ct = (content_type or "").lower()
    if "mpegurl" in ct:
        return True
    return urlsplit(url).path.lower().endswith((".m3u8", ".m3u"))


async def _read_playlist_body(head: bytes, chunk_iter) -> bytes | None:
    """Lit un manifeste jusqu'à MAX_PLAYLIST_BYTES, sinon renvoie None."""
    total = bytearray(head)
    if len(total) > hp.MAX_PLAYLIST_BYTES:
        return None
    async for chunk in chunk_iter:
        if not chunk:
            continue
        if len(total) + len(chunk) > hp.MAX_PLAYLIST_BYTES:
            return None
        total.extend(chunk)
    return bytes(total)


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
        headers = {
            "Cache-Control": "public, max-age=300",
            "X-Robots-Tag": "noindex, nofollow",
            "X-Cache": "HIT",
            **_CORS,
        }
        if request.method == "HEAD":
            headers["Content-Length"] = str(len(en_cache))
            return Response(status_code=200, media_type="video/mp2t", headers=headers)
        return Response(content=en_cache, media_type="video/mp2t", headers=headers)

    req_timeout = VIDZY_TIMEOUT if hp.host_family(urlsplit(upstream_url).hostname or "") == "vidzy" else TIMEOUT
    client = httpx.AsyncClient(follow_redirects=False, timeout=req_timeout)
    stream_cm = None
    upstream = None
    try:
        # Redirections suivies à la main, revalidées à chaque saut.
        for _ in range(4):
            stream_cm = client.stream("GET", upstream_url, headers=hp.upstream_headers(upstream_url))
            upstream = await stream_cm.__aenter__()
            if upstream.status_code not in (301, 302, 303, 307, 308):
                break
            location = upstream.headers.get("location", "")
            await stream_cm.__aexit__(None, None, None)
            stream_cm = None
            nxt = str(httpx.URL(upstream_url).join(location)) if location else ""
            if not hp.sanitize_upstream(nxt):
                logger.info("hls_proxy redirection refusée: %s", nxt[:120])
                await client.aclose()
                return Response("Redirection refusée", status_code=502, headers=_cors_headers())
            upstream_url = nxt
        else:
            await client.aclose()
            return Response("Trop de redirections", status_code=502, headers=_cors_headers())
    except httpx.HTTPError as exc:
        logger.warning("hls_proxy amont KO %s : %s", upstream_url[:100], exc)
        await _close_upstream(stream_cm, client)
        return Response("Source indisponible", status_code=502, headers=_cors_headers())
    except BaseException:
        await _close_upstream(stream_cm, client)
        raise

    if upstream.status_code >= 400:
        await _close_upstream(stream_cm, client)
        return Response("Source indisponible", status_code=502, headers=_cors_headers())

    content_type = upstream.headers.get("content-type", "application/octet-stream")

    if request.method == "HEAD":
        is_pl = _looks_like_playlist_meta(content_type, upstream_url)
        await _close_upstream(stream_cm, client)
        return Response(
            status_code=200,
            media_type="application/vnd.apple.mpegurl" if is_pl else content_type,
            headers={
                "Cache-Control": "no-store" if is_pl else "public, max-age=300",
                "X-Robots-Tag": "noindex, nofollow",
                "X-Cache": "MISS",
                **_CORS,
            },
        )

    chunk_iter = upstream.aiter_bytes(_CHUNK)

    # Manifeste reconnu par type MIME ou extension : lecture bornée + réécriture.
    if _looks_like_playlist_meta(content_type, upstream_url):
        try:
            body = await _read_playlist_body(b"", chunk_iter)
        except httpx.HTTPError as exc:
            logger.warning("hls_proxy lecture manifeste KO %s : %s", upstream_url[:100], exc)
            await _close_upstream(stream_cm, client)
            return Response("Source indisponible", status_code=502, headers=_cors_headers())
        await _close_upstream(stream_cm, client)
        if body is None:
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

    # Reniflage des premiers octets (16 o minimum si disponibles) pour détecter
    # un manifeste `#EXTM3U` servi avec un content-type générique.
    head = bytearray()
    try:
        while len(head) < 16:
            try:
                piece = await chunk_iter.__anext__()
            except StopAsyncIteration:
                break
            if piece:
                head.extend(piece)
    except httpx.HTTPError as exc:
        logger.warning("hls_proxy début flux KO %s : %s", upstream_url[:100], exc)
        await _close_upstream(stream_cm, client)
        return Response("Source indisponible", status_code=502, headers=_cors_headers())

    if hp.is_playlist(content_type, upstream_url, bytes(head)):
        try:
            body = await _read_playlist_body(bytes(head), chunk_iter)
        except httpx.HTTPError as exc:
            logger.warning("hls_proxy lecture manifeste KO %s : %s", upstream_url[:100], exc)
            await _close_upstream(stream_cm, client)
            return Response("Source indisponible", status_code=502, headers=_cors_headers())
        await _close_upstream(stream_cm, client)
        if body is None:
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

    # Segment vidéo/audio : streaming direct au fil de l'eau (64 Kio) vers le
    # client. On ne mémorise en Redis que si le flux se termine proprement et
    # reste <= MAX_ENTRY_BYTES (au-delà, on libère immédiatement le tampon RAM).
    async def _stream_segment():
        buf: bytearray | None = bytearray()
        completed = False
        try:
            if head:
                if len(head) <= hls_cache.MAX_ENTRY_BYTES:
                    buf.extend(head)
                else:
                    buf = None
                yield bytes(head)
            async for chunk in chunk_iter:
                if not chunk:
                    continue
                if buf is not None:
                    if len(buf) + len(chunk) <= hls_cache.MAX_ENTRY_BYTES:
                        buf.extend(chunk)
                    else:
                        buf = None
                yield chunk
            completed = True
        except httpx.HTTPError as exc:
            logger.warning("hls_proxy flux interrompu %s : %s", upstream_url[:100], exc)
        finally:
            await _close_upstream(stream_cm, client)
        if completed and buf:
            await run_in_threadpool(hls_cache.set, upstream_url, bytes(buf))

    return StreamingResponse(
        _stream_segment(),
        media_type=content_type,
        headers={
            "Cache-Control": "public, max-age=300",
            "X-Robots-Tag": "noindex, nofollow",
            "X-Cache": "MISS",
            **_CORS,
        },
    )
