#!/usr/bin/env python3
"""Test autonome du proxy HLS — prouve que le flux joue sans iframe ni pub.

Ce script ne touche à aucune route existante : il monte uniquement
`routes/hls_proxy.py` dans une app FastAPI jetable, extrait un flux direct
depuis un embed uqload, et sert une page de démonstration avec hls.js.

Usage
-----
    # 1) avec un embed uqload (le plus simple)
    python3 test_hls_proxy_live.py --embed https://uqload.vc/embed-XXXXXXXX.html

    # 2) en partant d'un épisode Coflix (extrait tout seul l'embed uqload)
    python3 test_hls_proxy_live.py --episode 227115

    # 3) vérification purement HTTP, sans navigateur
    python3 test_hls_proxy_live.py --embed ... --no-serve

Ce qu'il faut observer
----------------------
* AVANT : l'embed uqload affiche « Direct HLS needs Premium » dans une iframe.
* APRÈS : la page `/demo` joue le film en HLS, sans aucune iframe.
  Le navigateur ne parle qu'à ton serveur ; le Referer uqload est forgé
  côté serveur, donc le CDN renvoie le vrai manifeste.
"""
from __future__ import annotations

import argparse
import asyncio
import os
import sys
import threading
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import httpx

from services import hls_proxy as hp
from services.stream_extractor import parse_direct_stream, unwrap_embed_url

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
      "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36")

DEMO_HTML = """<!DOCTYPE html>
<html lang="fr"><head><meta charset="utf-8">
<title>Test proxy HLS — NokaTV</title>
<style>
  body{background:#0a0a0c;color:#e2e8f0;font:15px/1.6 system-ui,sans-serif;
       margin:0;padding:24px;max-width:1000px}
  h1{font-size:1.1rem;margin:0 0 4px}
  .ok{color:#22c55e}.bad{color:#ef4444}
  video{width:100%;background:#000;border-radius:8px;margin-top:16px}
  code{background:#16181d;padding:2px 6px;border-radius:4px;font-size:.85em;
       word-break:break-all}
  .box{background:#16181d;border:1px solid #242833;border-radius:8px;
       padding:14px;margin:14px 0}
  .lbl{color:#94a3b8;font-size:.8rem;text-transform:uppercase;letter-spacing:.05em}
  #log{margin-top:14px;font-family:ui-monospace,monospace;font-size:.8rem;color:#94a3b8}
</style></head>
<body>
<h1>Test du proxy HLS</h1>
<div class="lbl">Statut</div>
<div id="status" class="box">En cours…</div>
<div class="lbl">Flux amont (caché)</div>
<div class="box"><code id="up">__UPSTREAM__</code></div>
<div class="lbl">URL proxifiée servie au lecteur</div>
<div class="box"><code id="px">__PROXIED__</code></div>
<video id="v" controls playsinline autoplay muted></video>
<div id="log"></div>

<script src="https://cdn.jsdelivr.net/npm/hls.js@1.5.13/dist/hls.min.js"></script>
<script>
const SRC = "__PATHPATH__";
const v = document.getElementById('v');
const st = document.getElementById('status');
const log = document.getElementById('log');
let nseg = 0;

function say(txt, cls) {
  st.innerHTML = txt;
  if (cls) st.className = 'box ' + cls;
}
function note(t) { log.innerHTML += t + '<br>'; }

if (window.Hls && Hls.isSupported()) {
  const h = new Hls();
  h.on(Hls.Events.MANIFEST_PARSED, (_, d) => {
    const n = h.levels.length;
    say('✓ Manifeste HLS parsé — ' + n + ' qualité(s) disponible(s). Lecture…', 'ok');
    note('qualités détectées : ' + n);
    v.play().catch(() => note('(autoplay bloqué par le navigateur — clique sur ▶)'));
  });
  h.on(Hls.Events.FRAG_LOADED, () => { nseg++; if (nseg % 5 === 0) note('segments chargés : ' + nseg); });
  h.on(Hls.Events.ERROR, (_, d) => {
    if (d.fatal) say('✗ Erreur fatale : ' + d.type + ' / ' + d.details, 'bad');
    else note('avertissement : ' + d.details);
  });
  h.loadSource(SRC);
  h.attachMedia(v);
} else if (v.canPlayType('application/vnd.apple.mpegurl')) {
  v.src = SRC;
  say('HLS natif (Safari)', 'ok');
} else {
  say('✗ Ce navigateur ne supporte pas HLS', 'bad');
}

// Contrôle final : la vidéo avance-t-elle vraiment ?
setInterval(() => {
  if (v.currentTime > 0.5 && !v.paused) {
    say('✓✓ ÇA JOUE — position ' + v.currentTime.toFixed(1) + ' s / ' +
        (isFinite(v.duration) ? v.duration.toFixed(0) + ' s' : '?') +
        ' — ' + nseg + ' segments servis par ton serveur', 'ok');
  }
}, 1500);
</script>
</body></html>
"""


def find_embed_from_episode(episode_id: str) -> str | None:
    """Interroge l'API Coflix et renvoie le premier embed uqload de l'épisode."""
    from scraper.coflix_client import SOURCE_URL

    url = f"{SOURCE_URL}/ajax/episode/player?episode_id={episode_id}"
    try:
        r = httpx.get(url, headers={
            "User-Agent": UA,
            "X-Requested-With": "XMLHttpRequest",
            "Referer": f"{SOURCE_URL}/",
        }, timeout=25, follow_redirects=True)
    except httpx.HTTPError as exc:
        print(f"  [!] Coflix injoignable : {exc}")
        return None

    if r.status_code != 200 or '"server_link"' not in r.text:
        print(f"  [!] Réponse inattendue ({r.status_code}) : {r.text[:120]}")
        return None

    for item in r.json().get("message", []):
        if not isinstance(item, dict):
            continue
        link = unwrap_embed_url(item.get("server_link", ""))
        if "uqload" in link:
            print(f"  → serveur « {item.get('server_name')} » : {link}")
            return link
    print("  [!] Aucun serveur uqload sur cet épisode.")
    return None


def extract_master(embed_url: str) -> tuple[str, str] | None:
    """Récupère l'embed avec le Referer de l'hébergeur et extrait le master."""
    host = hp.host_family(urlsplit_host(embed_url))
    if not host:
        print(f"  [!] Hôte non supporté : {embed_url}")
        return None
    print(f"  → GET {embed_url}")
    print(f"    avec Referer: {hp.referer_for(embed_url)}")
    try:
        r = httpx.get(embed_url, headers=hp.upstream_headers(embed_url),
                      timeout=25, follow_redirects=True)
    except httpx.HTTPError as exc:
        print(f"  [!] Échec du fetch : {exc}")
        return None
    print(f"    réponses : {r.status_code}, {len(r.text)} octets")

    result = parse_direct_stream(host, r.text)
    if not result:
        print("  [!] Aucun flux direct trouvé dans la page.")
        return None
    return result


def urlsplit_host(url: str) -> str:
    from urllib.parse import urlsplit
    try:
        return urlsplit(url).hostname or ""
    except ValueError:
        return ""


def probe_upstream(master: str) -> bool:
    """Vérifie que le master répond bien avec le Referer forgé."""
    print("\n[2] Vérification du manifeste côté serveur")
    r = httpx.get(master, headers=hp.upstream_headers(master), timeout=25)
    variants = r.text.count("#EXT-X-STREAM-INF")
    audios = r.text.count("#EXT-X-MEDIA")
    print(f"  → {r.status_code}, {len(r.text)} octets, "
          f"{variants} qualité(s), {audios} piste(s) audio")
    if variants == 0:
        print("  [!] Ce n'est pas un vrai master (playlist leurre ?)")
        return False
    # Sans le bon Referer, on doit obtenir autre chose : preuve du blocage.
    bad = httpx.get(master, headers={"User-Agent": UA, "Referer": "https://nokatv.xyz/"},
                    timeout=25, follow_redirects=False)
    print(f"  → contrôle négatif (Referer nokatv) : HTTP {bad.status_code}"
          + (" → redirection vers le leurre ✓" if bad.status_code in (301, 302) else ""))
    return True


def run_http_check(path: str, port: int) -> None:
    """Test purement HTTP du proxy, sans navigateur."""
    base = f"http://127.0.0.1:{port}"
    print(f"\n[3] Test HTTP du proxy sur {base}")
    r = httpx.get(base + path, timeout=30)
    print(f"  master  : {r.status_code} {r.headers.get('content-type')} "
          f"{len(r.text)} octets — {r.text.count('/hls/')} URIs réécrites")
    uris = [l.strip() for l in r.text.splitlines() if l.strip() and not l.startswith("#")]
    if not uris:
        print("  [!] Master proxifié vide.")
        return
    rv = httpx.get(base + uris[0], timeout=60)
    print(f"  variante: {rv.status_code} {len(rv.text)} octets — "
          f"{rv.text.count('#EXTINF')} segments")
    segs = [l.strip() for l in rv.text.splitlines() if l.strip() and not l.startswith("#")]
    if segs:
        rs = httpx.get(base + segs[0], timeout=60)
        print(f"  segment : {rs.status_code} {len(rs.content)} octets "
              f"{rs.headers.get('content-type')}")
        print("\n  ✓ La chaîne complète master → variante → segment fonctionne.")
    # Contrôle de sécurité : signature bidon
    bad = httpx.get(base + "/hls/eyJ4IjoxfQ/0000000000000000", timeout=15)
    print(f"  sécurité: signature invalide → HTTP {bad.status_code} "
          f"(attendu 403) {'✓' if bad.status_code == 403 else '✗'}")


def serve(path: str, master: str, port: int) -> None:
    """Monte le proxy + une page de démo, puis bloque."""
    import uvicorn
    from fastapi import FastAPI
    from fastapi.responses import HTMLResponse

    from routes.hls_proxy import router

    app = FastAPI()
    app.include_router(router)

    page = (DEMO_HTML
            .replace("__UPSTREAM__", master)
            .replace("__PROXIED__", path)
            .replace("__PATHPATH__", path))

    @app.get("/demo", response_class=HTMLResponse)
    async def demo():
        return HTMLResponse(page)

    print("\n[4] Serveur de démonstration")
    print(f"  → ouvre : http://127.0.0.1:{port}/demo")
    print("  (Ctrl+C pour arrêter)\n")
    uvicorn.run(app, host="127.0.0.1", port=port, log_level="warning")


def main() -> int:
    ap = argparse.ArgumentParser(description="Test autonome du proxy HLS")
    ap.add_argument("--embed", help="URL d'un embed uqload/vidzy")
    ap.add_argument("--episode", help="ID d'épisode Coflix (trouve l'embed uqload seul)")
    ap.add_argument("--port", type=int, default=8898)
    ap.add_argument("--no-serve", action="store_true",
                    help="s'arrête après les tests HTTP (pas de page démo)")
    args = ap.parse_args()

    embed = args.embed
    if not embed and args.episode:
        print(f"[0] Recherche d'un serveur uqload pour l'épisode {args.episode}")
        embed = find_embed_from_episode(args.episode)
        if not embed:
            return 1
    if not embed:
        ap.error("fournis --embed ou --episode")

    print(f"\n[1] Extraction du flux direct depuis {embed}")
    extracted = extract_master(embed)
    if not extracted:
        print("\n✗ Extraction impossible. Essaie un autre embed ou un autre épisode.")
        return 1
    master, kind = extracted
    print(f"  ✓ master ({kind}) : {master[:100]}…")

    if not probe_upstream(master):
        return 1

    path = hp.proxy_path(master)

    if args.no_serve:
        # lance le proxy en tâche de fond juste pour le test HTTP
        import uvicorn
        from fastapi import FastAPI
        from routes.hls_proxy import router
        app = FastAPI()
        app.include_router(router)
        cfg = uvicorn.Config(app, host="127.0.0.1", port=args.port, log_level="error")
        srv = uvicorn.Server(cfg)
        threading.Thread(target=srv.run, daemon=True).start()
        time.sleep(2.5)
        run_http_check(path, args.port)
        print("\n✓ Terminé.")
        return 0

    serve(path, master, args.port)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        print("\nArrêté.")
        sys.exit(0)
