# Résilience catalogues

Patch basé sur 5b23e06. Aucun déploiement automatique.

- Catalogues Coflix/Voirdrama, hero/top et listes anime : cache frais en priorité ; après erreur temporaire uniquement, repli borné à 86400 secondes depuis updated_at.
- CATALOG_STALE_MAX_SECONDS configurable, plafonné à 7 jours ; 0 désactive le repli.
- Pas de mise à jour de updated_at lors d'un repli. La purge actuelle conserve déjà ces entrées.
- Listes vides valides acceptées. Erreurs 404 et exceptions inattendues propagées. Filtrage blocklist conservé en aval.
- Verrous flock par clé, partagés entre processus du même hébergement Linux, pas entre plusieurs machines. Attente maximum 22 secondes ; un appel source maximum 20 secondes. Verrou libéré à la fermeture même sur annulation. Fichiers de verrou privés, hors frontend.
- Réponses dégradées : warning stale_cache. Pas de repli ajouté aux lecteurs, fiches, recherches ni au catalogue FrenchStream froid (son préchauffage reste nécessaire).
- PHP : logs statut, errno cURL et durée, sans clé ni corps. Pas de retry automatique ni de modification des timeouts PHP.

Déployer ensemble services/catalog_resilience.py, services/api_catalog.py et routes/api_v1.py, puis redémarrer Passenger. Déployer frontend/app/Api.php pour les logs côté PHP. Vérifier droits d'écriture tmp/catalog-locks.
Rollback : restaurer ces fichiers depuis 5b23e06 et redémarrer Passenger ; ne pas supprimer le cache.

Limites : pas de cache disponible => une panne source reste une erreur ; pas de correction du challenge InfinityFree. La cause de chaque ancien 503 nécessite les logs ; ce patch corrige une fragilité identifiée dans le code, pas toutes les causes possibles.
