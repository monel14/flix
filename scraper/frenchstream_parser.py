from __future__ import annotations

import html as _html
import json
import logging
import re
import unicodedata
from typing import Any

from bs4 import BeautifulSoup

logger = logging.getLogger(__name__)

# Titre type « The First Jasmine - Saison 1 » -> « The First Jasmine »
_SAISON_SUFFIX = re.compile(
    r"[-–—]\s*Saison\s*\d+.*$|\s*Saison\s*\d+\s*$|\(\d{4}\)\s*$", re.IGNORECASE
)
# URL de fiche dans les résultats de recherche : /films/7795-slug-streaming-complet.html
_FICHE_URL = re.compile(r"/(?:films|serie)/(\d+)-([a-z0-9-]+)-streaming-complet\.html")
# Entrée de catégorie : <a ... href="/index.php?newsid=15128446" ... alt="Titre">
_CATEGORY_ENTRY = re.compile(r'newsid=(\d+)"[^>]*alt="([^"]+)"')
# URL de fiche dans le sitemap : /{id}-{slug}.html
_SITEMAP_URL = re.compile(r"/(\d+)-([a-z0-9-]+)\.html")
# Suffixes de saison/année dans un slug de série : "taxi-driver-saison-3-2021" -> "taxi-driver"
_SLUG_SAISON = re.compile(r"-saison-\d+(?:-\d{4})?$", re.IGNORECASE)


def normalize_title(raw: str) -> str:
    """Nettoie un titre FrenchStream : retire le suffixe saison et l'année."""
    return _SAISON_SUFFIX.sub("", raw.strip()).strip()


def slugify(title: str) -> str:
    """Normalise un titre en slug comparable (the-first-jasmine)."""
    t = unicodedata.normalize("NFKD", title.lower())
    t = "".join(c for c in t if not unicodedata.combining(c))
    t = re.sub(r"[^a-z0-9]+", "-", t).strip("-")
    return re.sub(r"-+", "-", t)


def parse_frenchstream_category(html: str) -> list[dict]:
    """Parse une page de catégorie K-Drama -> liste {newsid, title, slug}."""
    items: list[dict] = []
    for newsid, title in _CATEGORY_ENTRY.findall(html):
        clean = normalize_title(title)
        if not clean:
            continue
        items.append({
            "newsid": int(newsid),
            "title": clean,
            "slug": slugify(clean),
        })
    return items


def parse_frenchstream_search(html: str) -> list[dict]:
    """Parse les résultats de recherche DLE -> liste {newsid, title, slug}.

    La recherche interne renvoie du bruit SEO (contenus bourrés de mots-clés) :
    l'appelant doit filtrer par slug/mots-clés forts.
    """
    items: list[dict] = []
    seen: set[int] = set()
    for newsid_s, slug in _FICHE_URL.findall(html):
        newsid = int(newsid_s)
        if newsid in seen:
            continue
        seen.add(newsid)
        items.append({
            "newsid": newsid,
            "title": slug.replace("-", " ").title(),
            "slug": slug,
        })
    return items


def pick_best_match(candidates: list[dict], target_slug: str) -> dict | None:
    """Choisit le meilleur candidat parmi des résultats de recherche / un index.

    Règles strictes pour éviter les faux positifs (afficher les lecteurs FS d'un
    AUTRE drama serait pire que pas de match du tout) :
      1. slug exact
      2. préfixe (un slug est le début de l'autre, longueur >= 6)
      3. >= 2 tokens significatifs (>= 5 chars) partagés — un seul token partagé
         est TOUJOURS refusé : des mots courants (« world », « first »,
         « special »…) et même rares (« century ») créent des faux positifs.
    """
    if not candidates:
        return None

    # 1. Exact
    for c in candidates:
        if c["slug"] == target_slug:
            return c

    # 2. Préfixe (ex: « 6ixtynin9 » vs « 6ixtynin9-la-srie »)
    for c in candidates:
        a, b = c["slug"], target_slug
        if min(len(a), len(b)) >= 6 and (a.startswith(b) or b.startswith(a)):
            return c

    # 3. >= 2 tokens significatifs partagés
    target_tokens = {w for w in target_slug.split("-") if len(w) >= 5}
    if len(target_tokens) < 2:
        return None
    best: dict | None = None
    best_score = 0
    for c in candidates:
        c_tokens = {w for w in c["slug"].split("-") if len(w) >= 5}
        shared = target_tokens & c_tokens
        score = len(shared)
        if score >= 2 and score > best_score:
            best = c
            best_score = score
    return best


def parse_frenchstream_episodes(data: dict) -> dict:
    """Normalise le JSON d'épisodes FrenchStream.

    Entrée : {"vf": {"1": {...lecteurs...}}, "vostfr": {...}, "vo": {...}, "info": {...}}
    Sortie : {"vf": {1: [DramaServer-like]}, "vostfr": {...}, "vo": {...}}
    """
    versions: dict[str, dict[int, list[dict]]] = {}
    for version in ("vf", "vostfr", "vo"):
        raw = data.get(version) or {}
        episodes: dict[int, list[dict]] = {}
        for num_s, links in raw.items():
            if not isinstance(links, dict):
                continue
            try:
                num = int(num_s)
            except (TypeError, ValueError):
                continue
            servers = []
            for name, url in links.items():
                if not isinstance(url, str) or not url.strip():
                    continue
                servers.append({
                    "server_name": str(name).strip() or f"Serveur #{len(servers) + 1}",
                    "server_link": url.strip(),
                    "server_type": "embed",
                })
            if servers:
                episodes[num] = servers
        versions[version] = episodes
    return versions


# Affiche de série depuis la fiche : data-affiche="https://image.tmdb.org/t/p/w500/..."
_FICHE_AFFICHE = re.compile(r'data-affiche="([^"]+)"')
# Titre depuis la fiche : data-title="Comme un Rat - Saison 1"
_FICHE_TITLE = re.compile(r'data-title="([^"]+)"')


def parse_frenchstream_poster(html: str) -> str | None:
    """Extrait l'affiche (poster TMDB) d'une fiche FrenchStream."""
    m = _FICHE_AFFICHE.search(html)
    return m.group(1) if m else None


def parse_frenchstream_fiche_title(html: str) -> str | None:
    """Extrait le titre (ex: « Comme un Rat - Saison 1 ») d'une fiche FrenchStream."""
    m = _FICHE_TITLE.search(html)
    return m.group(1) if m else None


def parse_frenchstream_sitemap(xml: str) -> dict[str, int]:
    """Construit l'index {slug_série_normalisé: newsid} depuis le sitemap.

    Ne retient que les fiches de séries (slug contenant « saison ») pour éviter
    de matcher des films (ex: « taxi-driver-1976 » est le film de Scorsese,
    pas la série coréenne). Pour un même slug (plusieurs saisons), la première
    saison rencontrée est prioritaire : le JSON d'épisodes servira de garde-fou.
    """
    index: dict[str, int] = {}
    for newsid_s, slug in _SITEMAP_URL.findall(xml):
        if "saison" not in slug:
            continue
        newsid = int(newsid_s)
        base = _SLUG_SAISON.sub("", slug)
        if not base:
            continue
        # Priorité : première saison (saison-1) > autres saisons > rien
        current = index.get(base)
        if current is None:
            index[base] = newsid
        elif slug.endswith("saison-1") or "-saison-1-" in slug:
            index[base] = newsid
    return index


def episode_servers(parsed: dict, number: str, preferred: str = "vostfr") -> list[dict]:
    """Retourne les serveurs d'un épisode donné, VOSTFR d'abord, puis VF, puis VO.

    Note : les clés d'épisodes sont des int en mémoire mais des chaînes après un
    aller-retour JSON (cache) — on gère les deux formes.
    """
    try:
        num = int(number)
    except (TypeError, ValueError):
        return []
    for version in (preferred, "vostfr", "vf", "vo"):
        eps = parsed.get(version) or {}
        if num in eps:
            return [dict(s, version=version) for s in eps[num]]
        key = str(num)
        if key in eps:
            return [dict(s, version=version) for s in eps[key]]
    return []


# ---------------------------------------------------------------------------
# Films & Séries (migration depuis coflix.gold -> french-stream.net)
# ---------------------------------------------------------------------------

FS_GENRE_MAP: dict[str, str] = {
    "action": "Action",
    "animation": "Animation",
    "aventure": "Aventure",
    "comedie": "Comédie",
    "crime": "Crime",
    "documentaire": "Documentaire",
    "drame": "Drame",
    "famille": "Famille",
    "fantastique": "Fantastique",
    "guerre": "Guerre",
    "histoire": "Histoire",
    "horreur": "Horreur",
    "musique": "Musique",
    "mystere": "Mystère",
    "romance": "Romance",
    "science-fiction": "Science-Fiction",
    "thriller": "Thriller",
    "western": "Western",
}

FS_SERIES_GENRE_MAP: dict[str, str] = {
    "action": "action-serie-",
    "animation": "animation-serie-",
    "biopic": "serie-biopic-",
    "comedie": "comedie-serie-",
    "documentaire": "documentaire-serie-",
    "drame": "drame-serie-",
    "histoire": "serie-historiques-",
    "horreur": "horreur-serie-",
}

FS_SERIES_GENRES: list[dict[str, str]] = [
    {"slug": "action", "label": "Action"},
    {"slug": "animation", "label": "Animation"},
    {"slug": "biopic", "label": "Biopic"},
    {"slug": "comedie", "label": "Comédie"},
    {"slug": "documentaire", "label": "Documentaire"},
    {"slug": "drame", "label": "Drame"},
    {"slug": "histoire", "label": "Histoire"},
    {"slug": "horreur", "label": "Horreur"},
]

_FS_NEWSID_IN_HREF = re.compile(r"newsid=(\d+)")
_FS_NEWSID_IN_PATH = re.compile(r"/(\d+)-[^/?#]+\.html")
_FS_NEWSID_SUFFIX = re.compile(r"-(\d{4,})$")
_FS_CSTART = re.compile(r"cstart=(\d+)")
_FS_PAGE = re.compile(r"/page/(\d+)/")
_FS_CLEAN_DESC = re.compile(
    r"^R[ée]sum[ée]\s+du\s+film\b.{0,140}?\bsans\s+inscription\b[\s:\-–—.]*",
    re.IGNORECASE,
)


def make_fs_slug(title: str, newsid: int) -> str:
    """Construit un slug SEO stable se terminant par -{newsid}."""
    base = slugify(title) or "titre"
    suffix = f"-{newsid}"
    if base.endswith(suffix):
        return base
    return f"{base}{suffix}"


def extract_fs_newsid(slug: str) -> int | None:
    """Extrait le newsid d'un slug FrenchStream (ex: 'scrooge-15141436' -> 15141436)."""
    m = _FS_NEWSID_SUFFIX.search(slug or "")
    return int(m.group(1)) if m else None


def _clean_version(raw: str) -> str:
    val = (raw or "").strip().upper().replace("+", " / ")
    return re.sub(r"\s+", " ", val)


def parse_frenchstream_media_list(html: str, default_type: str = "movie") -> list[dict]:
    """Parse les cartes .short dans #dle-content (/films/, /s-tv/, xfsearch)."""
    soup = BeautifulSoup(html, "html.parser")
    container = soup.select_one("#dle-content") or soup
    items: list[dict] = []
    seen: set[int] = set()
    for card in container.select(".short"):
        link = card.select_one("a.short-poster[href]")
        if not link:
            continue
        href = str(link.get("href") or "")
        m = _FS_NEWSID_IN_HREF.search(href) or _FS_NEWSID_IN_PATH.search(href)
        if not m:
            continue
        newsid = int(m.group(1))
        if newsid in seen:
            continue
        seen.add(newsid)
        title = str(link.get("alt") or "").strip()
        if not title:
            t_el = card.select_one(".short-title")
            title = t_el.get_text(" ", strip=True) if t_el else ""
        if not title:
            continue
        img = link.select_one("img")
        image = str(img.get("src") or img.get("data-src") or "").strip() if img else ""
        ver_el = card.select_one(".film-version a, .film-version")
        version = _clean_version(ver_el.get_text(" ", strip=True) if ver_el else "")
        ver_href = str((ver_el.get("href") if ver_el else "") or "")
        kind = default_type
        if "version-serie" in ver_href:
            kind = "series"
        elif "version-film" in ver_href:
            kind = "movie"
        year_el = card.select_one(".short-year")
        year = year_el.get_text(" ", strip=True) if year_el else ""
        desc_el = card.select_one(f"#desc-{newsid}")
        synopsis = desc_el.get_text(" ", strip=True) if desc_el else ""
        items.append({
            "newsid": newsid,
            "slug": make_fs_slug(title, newsid),
            "title": title,
            "url": href,
            "image": image,
            "version": version,
            "year": year,
            "synopsis": synopsis,
            "type": kind,
        })
    return items


def parse_frenchstream_last_page(html: str, current_page: int = 1) -> int:
    """Extrait le numéro de la dernière page depuis .pagi-nav .navigation."""
    soup = BeautifulSoup(html, "html.parser")
    nav = soup.select_one(".pagi-nav .navigation, .navigation")
    if not nav:
        return current_page
    last = current_page
    for el in nav.select("a[href], span"):
        text = el.get_text(strip=True)
        if text.isdigit():
            last = max(last, int(text))
        href = str(el.get("href") or "")
        for pat in (_FS_CSTART, _FS_PAGE):
            m = pat.search(href)
            if m:
                last = max(last, int(m.group(1)))
    return last


def parse_frenchstream_ajax_search(html: str) -> list[dict]:
    """Parse le HTML retourné par POST /engine/ajax/search.php."""
    soup = BeautifulSoup(html, "html.parser")
    items: list[dict] = []
    seen: set[int] = set()
    for node in soup.select(".search-item"):
        title_el = node.select_one(".search-title")
        raw_title = title_el.get_text(" ", strip=True) if title_el else ""
        img_el = node.select_one(".search-poster img")
        poster = str(img_el.get("src") or "").strip() if img_el else ""
        seasons_raw = node.get("data-seasons")
        if seasons_raw:
            try:
                seasons = json.loads(_html.unescape(str(seasons_raw)))
            except (ValueError, TypeError):
                seasons = []
            base_title = re.sub(r"\s*[-–—]\s*s[ée]rie\s*$", "", raw_title, flags=re.I).strip() or raw_title
            for s in seasons:
                if not isinstance(s, dict):
                    continue
                link = str(s.get("l") or "")
                m = _FS_NEWSID_IN_PATH.search(link) or _FS_NEWSID_IN_HREF.search(link)
                if not m:
                    continue
                newsid = int(m.group(1))
                if newsid in seen:
                    continue
                seen.add(newsid)
                n = s.get("n")
                s_title = f"{base_title} - Saison {n}" if n else base_title
                items.append({
                    "newsid": newsid,
                    "slug": make_fs_slug(s_title, newsid),
                    "title": s_title,
                    "image": str(s.get("p") or poster).strip(),
                    "version": "",
                    "type": "series",
                })
            continue
        onclick = str(node.get("onclick") or "")
        m = _FS_NEWSID_IN_PATH.search(onclick) or _FS_NEWSID_IN_HREF.search(onclick)
        if not m:
            continue
        newsid = int(m.group(1))
        if newsid in seen:
            continue
        seen.add(newsid)
        clean_title = re.sub(r"\s*\(\d{4}\)\s*$", "", raw_title).strip() or raw_title
        is_series = bool(re.search(r"(?:saison|season)[ -]?\d+", onclick + " " + clean_title, re.I))
        items.append({
            "newsid": newsid,
            "slug": make_fs_slug(clean_title, newsid),
            "title": clean_title,
            "image": poster,
            "version": "",
            "type": "series" if is_series else "movie",
        })
    return items


def parse_frenchstream_detail(
    html: str,
    newsid: int,
    slug: str,
    kind: str,
    film_api: dict | None = None,
) -> dict:
    """Parse les métadonnées d'une fiche film ou série FrenchStream."""
    soup = BeautifulSoup(html, "html.parser")
    h1 = soup.select_one("h1#s-title, h1")
    raw_title = h1.get_text(" ", strip=True) if h1 else ""
    year_match = re.search(r"\b(19|20)\d{2}\b", raw_title)
    year = year_match.group(0) if year_match else ""
    title = re.sub(r"\s*[-–—]\s*(?:19|20)\d{2}\s*$", "", raw_title).strip() or raw_title or slug
    if not year:
        y_el = soup.select_one(".release_date a, .release_date")
        if y_el:
            ym = re.search(r"\b(19|20)\d{2}\b", y_el.get_text(" ", strip=True))
            if ym:
                year = ym.group(0)
    desc_el = soup.select_one(".fdesc, #s-desc")
    synopsis = desc_el.get_text(" ", strip=True) if desc_el else ""
    synopsis = _FS_CLEAN_DESC.sub("", synopsis).strip()
    genres = [g.get_text(" ", strip=True) for g in soup.select(".genres a") if g.get_text(strip=True)]
    ver_el = soup.select_one('a[href*="xfname=version-"]')
    version = _clean_version(ver_el.get_text(" ", strip=True) if ver_el else "")
    meta = (film_api or {}).get("meta") if isinstance(film_api, dict) else {}
    image = str((meta or {}).get("affiche") or "").strip() if isinstance(meta, dict) else ""
    if not image:
        image = parse_frenchstream_poster(html) or ""
    if not image:
        img_el = soup.select_one(".fposter img, .poster img")
        image = str(img_el.get("src") or "").strip() if img_el else ""
    return {
        "slug": slug,
        "title": title,
        "type": kind,
        "version": version,
        "image": image,
        "synopsis": synopsis,
        "genres": genres,
        "year": year,
        "status": "",
        "frenchstream_newsid": newsid,
    }


def parse_frenchstream_film_servers(film_api: dict) -> list[dict]:
    """Aplatit film_api['players'] en liste de serveurs normalisés."""
    players = film_api.get("players") if isinstance(film_api, dict) else None
    if not isinstance(players, dict):
        return []
    servers: list[dict] = []
    seen: set[str] = set()
    version_order = ("default", "vff", "vf", "vfq", "vostfr", "vo")
    for host_name, variants in players.items():
        if not isinstance(variants, dict):
            continue
        ordered_keys = [k for k in version_order if k in variants] + [
            k for k in variants if k not in version_order
        ]
        for ver_key in ordered_keys:
            url = variants.get(ver_key)
            if not isinstance(url, str):
                continue
            clean = url.strip()
            if not clean or clean in seen:
                continue
            seen.add(clean)
            ver_label = "VF" if ver_key in ("default", "vff", "vf") else ver_key.upper()
            servers.append({
                "server_name": str(host_name).strip() or f"Serveur #{len(servers) + 1}",
                "server_link": clean,
                "server_type": "embed",
                "version": ver_label,
            })
    return servers


def all_episode_servers(parsed: dict, number: str) -> list[dict]:
    """Retourne tous les serveurs (VF, VOSTFR, VO) pour un épisode donné."""
    try:
        num = int(number)
    except (TypeError, ValueError):
        return []
    servers: list[dict] = []
    seen: set[str] = set()
    for version in ("vf", "vostfr", "vo"):
        eps = parsed.get(version) or {}
        entries = eps.get(num) if num in eps else eps.get(str(num))
        if not entries:
            continue
        ver_label = version.upper()
        for s in entries:
            link = str(s.get("server_link") or "").strip()
            if not link or link in seen:
                continue
            seen.add(link)
            servers.append({**s, "version": ver_label})
    return servers
