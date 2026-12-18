# NokaTV — frontend (catalogue + lecteur)

## Installation déployée

Frontend de production : **https://nokatv.xyz/**, servi par le projet Vercel **`nokatv-web`** (répertoire racine `frontend`). Backend API : **https://noka-tv.xyz/** (FastAPI sur PlanetHoster).

Le frontend existe en deux exécutions qui partagent les mêmes templates Twig (`templates/`), assets Vue/Vite (`public/assets/`) et CSS (`public/static/`) :

| Exécution | Point d'entrée | Statut |
|---|---|---|
| **Vercel (Node.js 22)** | `api/index.mjs` — rendu Twig via [Twing](https://www.npmjs.com/package/twing) | **Production** sur `nokatv.xyz` |
| PHP 8.2 | `public/index.php` + `app/` | Alternative conservée (hébergement mutualisé type InfinityFree, développement local) |

Les deux points d'entrée implémentent les mêmes routes, la même validation des paramètres et la même politique SEO. Toute modification de comportement doit être reportée dans les deux tant que le chemin PHP est maintenu.

Les fichiers `.env` et `config.local.php`, les dépendances et les caches sont volontairement exclus de Git.

Les pages sont rendues en HTML côté serveur ; Vue ajoute la recherche instantanée, les favoris et le lecteur. Le CSS, les polices et les icônes NokaTV existants sont réutilisés.

## Déploiement Vercel (production)

Configuration dans `vercel.json` :

- `buildCommand` : `npm run build && rm -f public/index.php public/.htaccess`. Vite compile `public/assets/`, puis le point d'entrée PHP et son `.htaccess` sont retirés **de la sortie de build uniquement** : ils restent dans le dépôt pour le chemin PHP, mais ne sont jamais publiés comme fichiers statiques sur Vercel.
- `outputDirectory` : `public`. Les fichiers existants (`/static/…`, `/assets/…`, `robots.txt`) sont servis directement en statique.
- Toute autre requête est réécrite vers la fonction `api/index.mjs` (`/api/index?__path=/…`), qui reconstitue le chemin d'origine.
- La fonction embarque `templates/**` et `public/assets/app.js` (`includeFiles`) ; l'empreinte de `app.js` sert de `asset_version` pour le cache-busting.

Le déploiement se fait par Git : un push sur la branche de production du dépôt connecté déclenche un build du projet `nokatv-web`. Aucun `composer install` ni PHP n'est nécessaire sur Vercel.

### Variables d'environnement Vercel

À définir dans les réglages du projet `nokatv-web` (Production et, si besoin, Preview). Elles ne sont jamais exposées au navigateur.

| Variable | Obligatoire | Rôle |
|---|---|---|
| `NOKATV_API_BASE_URL` | Oui | Origine FastAPI **sans `/api/v1`**, en **HTTPS** (ex. `https://noka-tv.xyz`). Sinon toutes les pages dépendant de l'API répondent 503. |
| `NOKATV_API_KEY` | Oui | Clé transmise uniquement côté serveur dans l'en-tête `X-API-Key`. Absente : 503. |
| `APP_URL` | Recommandée | Origine publique utilisée dans les URL du sitemap (défaut `https://nokatv.xyz`). Doit être de la forme `https://hôte` sans chemin, sinon le défaut est utilisé. |
| `CONTACT_EMAIL` | Recommandée | Adresse affichée sur Contact, DMCA et Mentions légales (défaut `contact@nokatv.xyz`). |

`APP_ENV`, `config.local.php` et `.env` ne sont pas lus par la fonction Vercel. Les pages Contact, DMCA, Mentions légales et Ma liste restent disponibles même sans configuration API.

### Différences d'exécution par rapport au PHP

- Cache API **en mémoire, par instance** de fonction (300 entrées max, éviction de la plus ancienne), perdu à chaque démarrage à froid. Mêmes durées que la version PHP (voir plus bas) ; pas de cache disque.
- Limite du relais `/backend/search` (20/min par adresse, 60/min globale) également **par instance** : plusieurs instances simultanées multiplient le plafond effectif. L'adresse est lue depuis `x-real-ip` puis `x-forwarded-for` et n'est conservée que hachée.
- Sitemap construit à partir de `/api/v1/sitemap-inventory` (cache 5 min, délai 60 s), **sans** instantané disque de secours : si l'API est indisponible, le sitemap répond en erreur.
- En-têtes posés sur toutes les réponses : `X-Content-Type-Options: nosniff`, `Referrer-Policy: strict-origin-when-cross-origin`, `Cache-Control: private, no-store` (sauf sitemaps : `public, max-age=300`). Seules les méthodes `GET` et `HEAD` sont acceptées (405 sinon).

## Politique SEO effective

Identique sur Vercel et en PHP :

- **Indexables** (`X-Robots-Tag: index, follow`, `<meta name="robots" content="index,follow">` et `<link rel="canonical">`) : `/`, `/films`, `/series`, `/animes`, `/dramas`, `/contact`, `/dmca`, `/mentions-legales` et les fiches `/film/{slug}`, `/serie/{slug}`, `/anime/{slug}`, `/drama/{slug}`.
- **Non indexables** (`noindex, nofollow`, pas de canonical) : recherche, Ma liste, lecteurs `/regarder…`, relais `/backend/search`, et **toute réponse d'erreur** (404, 422, 429, 503), quel que soit le chemin. Google Analytics n'est pas chargé sur les pages d'erreur.
- Canonical : chemin sans paramètres de requête (pagination et filtres inclus), sauf `?source=voirdrama|frenchstream` conservé sur les fiches drama. L'origine du canonical est **codée en dur à `https://nokatv.xyz`** dans `templates/base.twig` ; elle ne suit pas `APP_URL`.
- Sitemaps : `/sitemap.xml` (index) et `/sitemap-{movie|series|anime|drama}-{n}.xml` (10 000 URL max par fichier), contenant les pages statiques indexables et les fiches de l'inventaire backend. `public/sitemap-index.xml` et `public/sitemap_index.xml` sont des alias statiques renvoyant vers `/sitemap.xml`. Seule différence entre les deux exécutions : PHP retire `X-Robots-Tag` des réponses sitemap, alors que la fonction Vercel y laisse `noindex, nofollow` (cela n'empêche pas l'exploration des URL listées).
- `public/robots.txt` (statique) interdit `/backend/`, `/recherche`, `/ma-liste` et `/_nokatv/` (propre au chemin PHP), et déclare `Sitemap: https://nokatv.xyz/sitemap.xml` (également en dur).

En cas de changement de domaine public, mettre à jour ensemble `APP_URL`, `templates/base.twig` et `public/robots.txt`.

## Correction de fidélité visuelle

> Contrôles historiques réalisés sur le déploiement PHP (InfinityFree), avant le passage sur Vercel. Les templates et le CSS étant partagés, ils restent indicatifs pour la version Vercel, mais n'y ont pas été rejoués à l'identique.

Les structures originales ont été portées en Twig : header et navigation mobile, carrousel complet, Top 10 numéroté, rails dans l’ordre d’origine, toolbar à segments, grilles, fiches avec épisodes à vignettes et saisons, lecteur et favoris filtrables. Les anciens ajouts de validation et styles de réinterprétation ont été retirés. `style.css` est identique au CSS de référence. L’historique local alimente « Reprendre la lecture » après lancement effectif d’un serveur.

Contrôle en production face à `nokatv.xyz` : accueil et Films en 1440 × 1000 et 390 × 844. Aucun écart supérieur à 1 px sur les blocs mesurés (header, logo, recherche, conteneur, hero, titre hero, Top 10, rails, grille/affiches, toolbar, footer, barre mobile). Les catalogues restent dynamiques : les titres, classements et images peuvent évoluer selon les sources et caches. Cela n’est pas une garantie d’identité pixel par pixel de toutes les pages et tous leurs états.

Recette locale et production : 33 étapes validées, aucune erreur JavaScript, pas de débordement mobile. Le test iframe utilise un document simulé ; la lecture des vidéos tierces n’est pas certifiée.

## Fonctionnalités

- Accueil alimenté par `/api/v1/home` : mise en avant, tendances jour/semaine/mois, films, séries, dramas, animés, animation.
- `/films`, `/series`, `/dramas`, `/animes` : genres, langues, pagination ; tri A–Z pour animés et dramas ; source drama conservée dans les liens.
- `/recherche` : recherche multisource avec filtre de catégorie et suggestions instantanées. Pas de correction orthographique ajoutée dans cette livraison.
- Fiches `/film/{slug}`, `/anime/{slug}`, `/drama/{slug}`. Films et séries gardent les URLs historiques partagées sous `/film` ; résolution du type réel avec repli sur le second type si la première fiche renvoie 404.
- Lecteurs `/regarder/{slug}/ep-{id}`, `/regarder-anime/{slug}/{id}`, `/regarder-drama/{slug}/{id}`. Les liens FrenchStream conservent `source=frenchstream`.
- Choix du serveur, lecture déclenchée par l'utilisateur, épisodes précédent/suivant et liste des épisodes. Iframes tiers sans attribut sandbox ; vidéo HTML native pour MP4/WebM ; HLS natif ou hls.js chargé uniquement à la demande.
- Favoris multi-catégories dans le stockage local, ajout et retrait, maximum 200. Les anciens favoris du prototype animés sont interprétés comme des animés et conservés.
- Contact, DMCA et mentions légales repris des templates du site existant. Ces textes restent sous la responsabilité de l'éditeur et ne constituent pas une validation juridique.
- Affiches indisponibles : image de remplacement locale, sans dépendance externe.

Aucun compte, favoris synchronisé, téléchargement vidéo, proxy média ou contournement de DRM n'est ajouté. Les pages alternatives/observatoire restent sur `noka-tv.xyz` ; les fonctionnalités spécifiques telles que Secret Story et PWA/installation ne font pas partie de ce portage catalogue.

## Lecture : garanties et limites

Le frontend fournit une interface de lecture. Il ne garantit pas que chaque hébergeur vidéo accepte l'intégration, le domaine, le référent ou le navigateur. Les liens peuvent expirer et certains lecteurs peuvent exiger des cookies, bloquer le sandbox ou être indisponibles.

Le sandbox des iframes a été retiré à la demande de l’éditeur. Les restrictions correspondantes sur les popups et la navigation ne sont donc plus garanties par cet attribut.

Les URL de lecture sont limitées à HTTP/HTTPS. Un média HTTP peut être bloqué sur une page HTTPS ; un avertissement le signale. HLS peut nécessiter une configuration CORS correcte chez le fournisseur. Aucun déchiffrement DRM ou contournement de contrôle d'accès n'est effectué.

Les tests navigateur valident l'interface, les routes et les changements de serveur avec un **iframe simulé**. Ils ne constituent pas une preuve de lecture effective d'un film/épisode tiers. Le MP4/HLS et la lecture réelle sur Android/iPhone restent à tester sur des contenus autorisés appropriés.

## Stack et développement

Commun : Vue 3 ; TypeScript ; Vite ; templates Twig partagés. hls.js est un module séparé chargé à la demande, pas sur toutes les pages.

- Vercel : Node.js 22, Twing 7 (moteur Twig en JavaScript), `fetch` natif.
- PHP (alternative) : PHP >= 8.2, cURL, mbstring ; Twig 3 ; phpdotenv. Pas de Node.js nécessaire sur l'hébergement PHP, les assets étant compilés à l'avance.

Développement local avec le serveur PHP intégré :

```bash
composer install --no-dev --prefer-dist
npm ci
npx tsc --noEmit
npm run build
php -S 0.0.0.0:8080 -t public router.php
```

Le serveur PHP intégré sert uniquement au développement. Les dépendances PHP et assets compilés sont fournis dans l'archive installable. Les sources TypeScript et fichiers lock sont aussi inclus.

Aucun script npm de développement n'est défini pour la fonction Node : pour l'exécuter localement, utiliser la CLI Vercel (`vercel dev` depuis `frontend/`) avec les variables d'environnement ci-dessus.

## Configuration privée (chemin PHP)

Sur Vercel, la configuration passe exclusivement par les variables d'environnement du projet (voir plus haut). Pour le chemin PHP, les paramètres peuvent provenir d'un `.env` hors dossier public ou d'un `config.local.php` privé qui retourne un tableau (prioritaire). L'archive contient uniquement des exemples, aucune clé réelle.

```dotenv
APP_ENV=production
APP_URL=https://adresse-du-frontend.example
NOKATV_API_BASE_URL=https://adresse-fastapi.example
NOKATV_API_KEY=cle_privee_du_serveur_php
CONTACT_EMAIL=contact@nokatv.xyz
```

`NOKATV_API_BASE_URL` est l'origine backend **sans `/api/v1`**. La clé est transmise uniquement par PHP à FastAPI dans `X-API-Key`. Aucun secret dans le navigateur, Vue ou les URL. `APP_URL` sert d'origine aux URL du sitemap (comme sur Vercel) ; `APP_ENV` reste indicatif. Les erreurs internes sont masquées en permanence et les liens internes sont relatifs. `LEGACY_SITE_URL`, s'il subsiste dans une ancienne configuration, n'est plus utilisé par les rubriques migrées.

**Séparation des domaines** : le frontend (`nokatv.xyz`) et le backend (`noka-tv.xyz`) doivent rester sur des origines distinctes. `NOKATV_API_BASE_URL` ne doit jamais pointer vers le domaine du frontend, sinon les appels échouent. `NOKATV_API_PUBLIC_URL`, côté FastAPI, détermine l'origine des affiches.

## Organisation sécurisée (chemin PHP)

Cette section ne concerne pas Vercel, où `app/`, `templates/` et la configuration ne sont pas publiés dans la sortie statique.

Configuration recommandée : `public/` seul est la racine web ; `app/`, `templates/`, `vendor/`, `storage/` et configuration sont à côté, hors accès HTTP.

Sur le compte InfinityFree testé, organisation adaptée :

```text
htdocs/
  index.php
  .htaccess                   # interdit aussi les chemins _nokatv/
  assets/                     # app.js ET sous-dossier assets contenant HLS
  static/
  _nokatv/
    .htaccess                 # Require all denied
    config.local.php          # clé privée, jamais fournie dans l'archive
    app/
    templates/
    vendor/
    storage/cache/
```

Le bootstrap détecte automatiquement `_nokatv`. Ce dossier est dans la racine web et dépend donc de règles Apache : tester un fichier témoin existant qui doit renvoyer **403 avant de déposer un secret**. Le nom du dossier seul ne le protège pas. Les tests de production ont confirmé 403 sur la configuration et les fichiers PHP privés.

Pour une installation neuve : conserver cette protection, configurer la clé privée existante, et autoriser PHP à écrire dans `storage/cache` avec les permissions minimales nécessaires. Ne pas utiliser 777 par défaut. Ne jamais envoyer l'ensemble du projet non protégé dans `htdocs`.

## API, cache et restrictions

- Cache listes/recherche/accueil : 120 s ; genres : 30 min ; fiches : 5 min ; réponses de lecture : 60 s en plus du cache backend. Les liens de lecteurs peuvent expirer malgré ce cache. Sur Vercel, ce cache est en mémoire et par instance ; les points suivants sur le nettoyage disque et le cron ne concernent que PHP.
- Clés distinctes par URL, backend et empreinte de clé ; aucun secret brut dans les noms/fichiers de réponse.
- Nettoyage opportuniste à l'écriture : ~20 Mo/300 réponses, ancienneté supérieure à une heure supprimée. Plafond approximatif en cas de concurrence. Pas de cron requis.
- Délais HTTPS : connexion 5 s, requête 25 s ; pas de redirection suivie avec la clé.
- Relais `/backend/search` fixé à l'API recherche, pas de proxy d'URL arbitraire. Limite simple 20/min par adresse TCP et 60/min globale ; derrière un proxy plusieurs visiteurs peuvent partager cette adresse. Ce n'est pas une protection DDoS complète.
- L'API peut renvoyer des résultats partiels ; un message de disponibilité des sources est alors affiché. FrenchStream dépend d'un catalogue chaud côté backend ; genre et VF ne sont pas disponibles pour sa sélection exclusive.
- La langue filtre la page source, pas un index global. Une page vide peut avoir une suivante. Les totaux inconnus ne sont pas inventés.
- La disponibilité de PlanetHoster reste nécessaire. Une clé partagée ne remplace pas l'authentification utilisateur et ne règle pas les obligations liées aux signalements de contenus.

## Tests et livraison

> Recette historique du chemin PHP, réalisée sur InfinityFree avant la mise en production sur Vercel.

Recette locale puis production sur InfinityFree : **33 étapes navigateur validées**, sans erreur JavaScript détectée. Accueil, quatre catalogues, pages suivantes différentes, fiches, épisodes, pages lecteur, recherche, filtres, FrenchStream, favoris multi-catégories et retrait, pages légales, erreurs 422 et mobile 390 px sans débordement horizontal. Le changement de serveur est testé avec un iframe simulé.

Protection HTTP 403 de la configuration privée et présence du module HLS distant vérifiées après déploiement. Aucune configuration privée ni DNS n'ont changé pendant cette extension. Le déploiement ciblé compare les fichiers distants à la version précédente et garde une sauvegarde sans secrets pour retour arrière.

Tests développeur facultatifs : `tests/full_browser.py` (Python + Playwright), avec `FRONTEND_TEST_URL` et `FRONTEND_TEST_OUTPUT`. Les captures et rapports ne sont pas nécessaires au fonctionnement du site. Les tests de charge, les conditions de tous les lecteurs et tous les modèles de téléphone ne sont pas couverts.
