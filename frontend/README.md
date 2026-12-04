# NokaTV — frontend PHP complet (catalogue + lecteur)

## Installation déployée

Frontend de production : **https://nokatv.xyz/** (InfinityFree). Backend API : **https://noka-tv.xyz/** (PlanetHoster).

Les fichiers `.env` et `config.local.php`, les dépendances et les caches sont volontairement exclus de Git.

Cette livraison complète le portage des principales rubriques du catalogue vers PHP/Twig/Vue et l'API FastAPI v1. Les pages sont rendues en HTML côté PHP ; Vue ajoute la recherche instantanée, les favoris et le lecteur. Le CSS, les polices et les icônes NokaTV existants sont réutilisés.

## Correction de fidélité visuelle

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

PHP >= 8.2, cURL, mbstring ; Twig 3 ; phpdotenv ; Vue 3 ; TypeScript ; Vite. hls.js est un module séparé chargé à la demande, pas sur toutes les pages. Pas de Node.js nécessaire sur l'hébergement.

```bash
composer install --no-dev --prefer-dist
npm ci
npx tsc --noEmit
npm run build
php -S 0.0.0.0:8080 -t public router.php
```

Le serveur PHP intégré sert uniquement au développement. Les dépendances PHP et assets compilés sont fournis dans l'archive installable. Les sources TypeScript et fichiers lock sont aussi inclus.

## Configuration privée

Les paramètres peuvent provenir d'un `.env` hors dossier public ou d'un `config.local.php` privé qui retourne un tableau (prioritaire). L'archive contient uniquement des exemples, aucune clé réelle.

```dotenv
APP_ENV=production
APP_URL=https://adresse-du-frontend.example
NOKATV_API_BASE_URL=https://adresse-fastapi.example
NOKATV_API_KEY=cle_privee_du_serveur_php
CONTACT_EMAIL=contact@nokatv.xyz
```

`NOKATV_API_BASE_URL` est l'origine backend **sans `/api/v1`**. La clé est transmise uniquement par PHP à FastAPI dans `X-API-Key`. Aucun secret dans le navigateur, Vue ou les URL. `APP_URL`/`APP_ENV` restent indicatifs dans cette version ; les erreurs internes sont masquées en permanence et les liens internes sont relatifs. `LEGACY_SITE_URL`, s'il subsiste dans une ancienne configuration, n'est plus utilisé par les rubriques migrées.

**Avant une bascule du domaine principal**, prévoir une adresse backend dédiée : si `nokatv.xyz` pointe vers ce frontend alors que `NOKATV_API_BASE_URL` y pointe toujours aussi, les appels échoueront. Adapter également `NOKATV_API_PUBLIC_URL` sur FastAPI pour les affiches. Ne pas changer les DNS avant ce travail.

Toutes les pages de cette version de validation restent **noindex/nofollow** et sans canonical de test. Reprendre explicitement la politique SEO choisie lors d'une bascule ; ne pas ouvrir tout le catalogue à l'indexation par défaut.

## Organisation sécurisée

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

- Cache listes/recherche/accueil : 120 s ; genres : 30 min ; fiches : 5 min ; réponses de lecture : 60 s en plus du cache backend. Les liens de lecteurs peuvent expirer malgré ce cache.
- Clés distinctes par URL, backend et empreinte de clé ; aucun secret brut dans les noms/fichiers de réponse.
- Nettoyage opportuniste à l'écriture : ~20 Mo/300 réponses, ancienneté supérieure à une heure supprimée. Plafond approximatif en cas de concurrence. Pas de cron requis.
- Délais HTTPS : connexion 5 s, requête 25 s ; pas de redirection suivie avec la clé.
- Relais `/backend/search` fixé à l'API recherche, pas de proxy d'URL arbitraire. Limite simple 20/min par adresse TCP et 60/min globale ; derrière un proxy plusieurs visiteurs peuvent partager cette adresse. Ce n'est pas une protection DDoS complète.
- L'API peut renvoyer des résultats partiels ; un message de disponibilité des sources est alors affiché. FrenchStream dépend d'un catalogue chaud côté backend ; genre et VF ne sont pas disponibles pour sa sélection exclusive.
- La langue filtre la page source, pas un index global. Une page vide peut avoir une suivante. Les totaux inconnus ne sont pas inventés.
- La disponibilité de PlanetHoster reste nécessaire. Une clé partagée ne remplace pas l'authentification utilisateur et ne règle pas les obligations liées aux signalements de contenus.

## Tests et livraison

Recette locale puis production sur InfinityFree : **33 étapes navigateur validées**, sans erreur JavaScript détectée. Accueil, quatre catalogues, pages suivantes différentes, fiches, épisodes, pages lecteur, recherche, filtres, FrenchStream, favoris multi-catégories et retrait, pages légales, erreurs 422 et mobile 390 px sans débordement horizontal. Le changement de serveur est testé avec un iframe simulé.

Protection HTTP 403 de la configuration privée et présence du module HLS distant vérifiées après déploiement. Aucune configuration privée ni DNS n'ont changé pendant cette extension. Le déploiement ciblé compare les fichiers distants à la version précédente et garde une sauvegarde sans secrets pour retour arrière.

Tests développeur facultatifs : `tests/full_browser.py` (Python + Playwright), avec `FRONTEND_TEST_URL` et `FRONTEND_TEST_OUTPUT`. Les captures et rapports ne sont pas nécessaires au fonctionnement du site. Les tests de charge, les conditions de tous les lecteurs et tous les modèles de téléphone ne sont pas couverts.
