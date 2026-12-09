# Clash.extension — détection de clashs entre liens Revit (pyRevit, sans admin)
**Installation** : copier le dossier `Clash.extension` dans `%APPDATA%\pyRevit\Extensions\`, puis pyRevit > Reload. Aucune DLL, aucun exe : IronPython 2.7 fourni par pyRevit. Testé pour Revit 2024 (compatible 2022-2025, voir LIMITES.md).
**Coordinateur (maquette d'assemblage)**
1. *Créer maquette d'assemblage* : choisir le .rvt de référence géoréférencé -> copie détachée vidée (niveaux, quadrillages, coordonnées conservés) + tableau de contrôle avant/après.
2. Ouvrir cette maquette et lier les maquettes **par coordonnées partagées** (à la main).
3. *Configurer* : édite `clash_config.json` (disciplines, projeteurs, presets, catégories ignorées, sous-projets exclus, seuils) et vérifie l'attribution de chaque lien.
4. *Détecter (liens)* : jeu A / jeu B, catégories (preset), sous-projets à exclure -> `clash_results.json` (relance = fusion : Nouveau / Toujours actif / Résolu, historique conservé).
5. *Catalogue / Tri* : filtres, groupes de doublons dépliables, statut / assignation / commentaire en masse, export CSV, figer `CLASH_<id>` + PNG.
**Projeteur (sa propre maquette)** : *Mes clashs* -> ses éléments (modèle, vue active ou sélection) contre les liens choisis, puis catalogue.
**Partout dans le catalogue** : clic = boîte de coupe + isolement dans `CLASH_VIEWER` ; *Afficher l'entourage* (garde la boîte) ; *Tout afficher* (retire la boîte).
Fichiers créés à côté de la maquette : `clash_config.json`, `clash_results.json` (+ `.bak`), `clash_log.txt`, `clash_images\`.
Les liens ne sont jamais modifiés ; seules les vues `CLASH_VIEWER` et `CLASH_<id>` sont créées dans la maquette active.
