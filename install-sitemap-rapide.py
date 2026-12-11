#!/usr/bin/env python3
# Pose PATCH-SITEMAP-RAPIDE sur ~/nokatv — sans git, sans copier de fichier.
# Usage :  cd ~/nokatv && python3 /chemin/install-sitemap-rapide.py
#          (ajouter --dry pour voir ce qui serait écrit)
#
# Le script refait le fichier cible à l'identique, puis affiche un diff.
import pathlib, sys, difflib, shutil, time

CIBLE = pathlib.Path('services/sitemap_cache.py')

NOUVEAU = r'''"""Cache-only discovery. Never invokes a network loader; inventory survives TTL cleanup.

L'inventaire du sitemap est reconstruit **une seule fois** puis servi depuis
`sitemap_inventory` tant que `cache.db` n'a pas bougé. Toute la reconstruction
tient dans une transaction unique : ouvrir une connexion (et refaire les
CREATE TABLE / PRAGMA) par clé du cache coûtait ~0,1 s par clé, soit plusieurs
minutes sur un cache de 110 Mo.
"""
import json
import re
import sqlite3
from urllib.parse import urlencode
from cache import _conn
from services.blocklist import is_blocked

KINDS = ('movie', 'series', 'anime', 'drama')

# Une reconstruction au plus toutes les 30 s, même si le cache a changé :
# le sitemap n'a pas besoin d'être à la seconde près.
FRAICHEUR = 30.0


def discover(key, data):
    if 'playback:' in key or not (key.startswith('api:v1:') or key == 'frenchstream:catalog'):
        return []
    kind = ('drama' if 'voirdrama:' in key or key == 'frenchstream:catalog' or ':drama:' in key else
            'anime' if 'voiranime:' in key else 'movie' if ':movie:' in key else 'series' if ':series:' in key else None)
    source = 'frenchstream' if key == 'frenchstream:catalog' else 'voirdrama'
    if isinstance(data, str) and kind == 'anime':
        from scraper.voiranime_parser import parse_voiranime_list
        data = [{'slug': i['slug'], 'type': 'anime'} for i in parse_voiranime_list(data) if isinstance(i, dict) and i.get('slug')]
    rows = []
    def walk(value):
        if isinstance(value, list):
            for i in value: walk(i)
        elif isinstance(value, dict):
            slug = value.get('slug', '')
            typ = value.get('type', kind)
            if typ in KINDS and isinstance(slug, str) and re.fullmatch(r'[A-Za-z0-9_-]{1,200}', slug) and not is_blocked(slug):
                prefix = {'movie':'film','series':'film','anime':'anime','drama':'drama'}[typ]
                path = '/' + prefix + '/' + slug
                if typ == 'drama':
                    src = value.get('_source', value.get('source', source))
                    if src not in ('voirdrama','frenchstream'): src = source
                    path += '?' + urlencode({'source':src})
                rows.append((typ, slug, path))
            for field in ('items', 'data'):
                if isinstance(value.get(field), (dict,list)): walk(value[field])
    walk(data)
    return rows


def remember(key, data):
    """Écrit les chemins d'une clé dans l'inventaire (API publique, tests).

    `cache.set()` ne l'appelle plus : `inventory()` sait reconstruire depuis le
    cache complet, donc payer une connexion SQLite à chaque écriture de cache
    n'apportait rien.
    """
    rows = discover(key, data)
    if not rows:
        return
    with _conn() as conn:
        conn.execute('CREATE TABLE IF NOT EXISTS sitemap_inventory '
                     '(kind TEXT, slug TEXT, path TEXT PRIMARY KEY)')
        conn.executemany('INSERT OR REPLACE INTO sitemap_inventory VALUES (?,?,?)', rows)


def _chemins(rows):
    return {kind: sorted({path for typ, slug, path in rows if typ == kind and not is_blocked(slug)}) for kind in KINDS}


def _drapeaux(conn):
    conn.execute('CREATE TABLE IF NOT EXISTS sitemap_inventory (kind TEXT, slug TEXT, path TEXT PRIMARY KEY)')
    conn.execute('CREATE TABLE IF NOT EXISTS sitemap_meta (k TEXT PRIMARY KEY, v REAL)')


def inventory(force=False):
    """Renvoie {kind: [chemins]}. Reconstruit au plus une fois par FRAICHEUR."""
    try:
        with _conn() as conn:
            _drapeaux(conn)
            derniere = conn.execute('SELECT MAX(updated_at) FROM cache').fetchone()[0] or 0.0
            vue = conn.execute("SELECT v FROM sitemap_meta WHERE k='passage'").fetchone()
            rows = conn.execute('SELECT kind,slug,path FROM sitemap_inventory').fetchall()
            # rien n'a bougé depuis la dernière reconstruction → on sert sans relire le cache
            if rows and not force and vue and vue[0] >= derniere:
                return _chemins(rows)
            # le cache a bougé, mais pas assez récemment pour justifier une nouvelle passe
            if rows and not force and vue and derniere - vue[0] < FRAICHEUR:
                return _chemins(rows)

            cached = conn.execute(
                "SELECT key,data FROM cache WHERE key LIKE 'api:v1:%' OR key='frenchstream:catalog'"
            ).fetchall()
            lignes = []
            for key, raw in cached:
                try:
                    lignes.extend(discover(key, json.loads(raw)))
                except (ValueError, TypeError):
                    continue
            if lignes:
                conn.executemany('INSERT OR REPLACE INTO sitemap_inventory VALUES (?,?,?)', lignes)
            conn.execute("INSERT OR REPLACE INTO sitemap_meta VALUES ('passage',?)", (derniere,))
            rows = conn.execute('SELECT kind,slug,path FROM sitemap_inventory').fetchall()
    except sqlite3.OperationalError:
        # base verrouillée ou absente : on répond avec ce qu'on a, jamais d'exception
        rows = []
    return _chemins(rows)
'''

def main() -> int:
    essai = '--dry' in sys.argv

    if not CIBLE.is_file():
        print(f"✗ {CIBLE} introuvable — lance ce script depuis ~/nokatv")
        return 1

    actuel = CIBLE.read_text(encoding='utf-8')
    if actuel == NOUVEAU:
        print("✓ déjà à jour, rien à faire")
        return 0

    ligne = difflib.unified_diff(
        actuel.splitlines(True), NOUVEAU.splitlines(True),
        fromfile='services/sitemap_cache.py (actuel)',
        tofile='services/sitemap_cache.py (après patch)',
    )
    print(''.join(ligne))

    if essai:
        print("\n--dry : rien n'a été écrit.")
        return 0

    sauvegarde = CIBLE.with_suffix(f'.py.bak-{time.strftime("%Y%m%d-%H%M")}')
    shutil.copy2(CIBLE, sauvegarde)
    CIBLE.write_text(NOUVEAU, encoding='utf-8')
    print(f"\n✓ écrit : {CIBLE} ({len(NOUVEAU)} o)")
    print(f"✓ sauvegarde : {sauvegarde}")

    # cache.py : on retire l'appel à remember() dans set(), s'il est encore là
    cache_py = pathlib.Path('cache.py')
    if cache_py.is_file():
        c = cache_py.read_text(encoding='utf-8')
        ancien_bloc = """    def set(self, key: str, data: Any, ttl: int) -> None:
        \"\"\"Enregistre une valeur avec un TTL.\"\"\"
        try:
            from services.sitemap_cache import remember
            remember(key, data)
        except Exception:
            pass
        now = time.time()"""
        if ancien_bloc in c:
            shutil.copy2(cache_py, cache_py.with_suffix('.py.bak-' + time.strftime("%Y%m%d-%H%M")))
            c = c.replace(ancien_bloc, """    def set(self, key: str, data: Any, ttl: int) -> None:
        \"\"\"Enregistre une valeur avec un TTL.\"\"\"
        # L'inventaire du sitemap n'est plus mis à jour ici : sitemap_cache.inventory()
        # relit le cache complet quand il a changé. Chaque écriture y gagnait une
        # connexion SQLite inutile.
        now = time.time()""", 1)
            cache_py.write_text(c, encoding='utf-8')
            print("✓ cache.py allégé (appel à remember() retiré de set())")
        else:
            print("· cache.py : rien à changer (bloc déjà absent ou modifié)")

    print("\nÉtape suivante :  touch tmp/restart.txt   puis relance le curl de mesure.")
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
