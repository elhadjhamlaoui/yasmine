# Limites de l'API Revit rencontrées (cible Revit 2024)

| Besoin | État dans l'API | Ce que fait l'extension |
|---|---|---|
| Sélectionner des éléments **liés** | `Selection.SetReferences` existe seulement depuis **Revit 2023** (corrigé en 2023.1.4 : avant, tout le lien était surligné) | En 2022 : message affiché, boîte de coupe seule (les éléments de la maquette active sont sélectionnés quand même) |
| Masquer / isoler **un** élément lié | **Impossible** : `IsolateElementsTemporary` / `HideElements` n'acceptent que des éléments de la maquette active ou une instance de lien entière | « Isoler » = isolement temporaire des **2 catégories** du clash (`IsolateCategoriesTemporary`) + boîte de coupe serrée. Le lien doit être affiché « Par vue hôte » (réglage par défaut) |
| Couleur de surbrillance par élément lié | `SetElementOverrides` : éléments de la maquette active seulement | Non fait (la sélection sert de surbrillance) |
| Purge automatique | `Document.GetUnusedElements` : **Revit 2024+** | En 2022-2023 : message dans `clash_log.txt`, purger à la main |
| `ElementId.Value` | Revit 2024+ (`IntegerValue` obsolète en 2024, supprimé en 2026) | `eid_int()` essaie `Value` puis `IntegerValue` |
| Booléen d'intersection | `BooleanOperationsUtils` lève une exception sur certaines géométries (surfaces quasi tangentes, maillages) | Repli sur `ElementIntersectsSolidFilter` : clash retenu avec volume « non calculable », méthode « filtre (booléen en échec) » |
| Éléments sur sous-projets **fermés** d'un lien | Non chargés, donc géométrie indisponible | Comptés et signalés ; jamais marqués « Résolu » à tort |
| Liens **imbriqués** (lien dans un lien) | Le document du lien parent ne donne pas leur position fiable | Ignorés (seuls les liens de 1er niveau). Liez-les directement dans l'assemblage |
| « Murs porteurs » | Pas de catégorie dédiée (paramètre `Structural`) | Les presets utilisent la catégorie Murs entière, côté maquette STR |
| Créer une maquette « vide » géoréférencée | Pas d'API de copie du géoréférencement complet vers un projet neuf (`AcquireCoordinates` ne reprend ni le point de base projet ni les niveaux) | Copie du fichier de la maquette active (dernier état enregistré), ouverture détachée en arrière-plan puis nettoyage. Modèles cloud non pris en charge |
| Modèles cloud (ACC / BIM 360) | `PathName` n'est pas un dossier local | Fichiers JSON rangés dans `Documents\Clash\<titre>` |
| Changement de vue active depuis la fenêtre non modale | Interdit hors contexte API | Passage par `ExternalEvent` (pyRevit `__persistentengine__`) |
| Point de clash en coordonnées partagées | Non affiché | X/Y/Z en mètres dans le repère interne de la maquette active |
| Jeux / tolérances de « clearance » (soft clash) | Pas de décalage de solide natif simple | Non fait : clash dur seulement (tolérance = pénétration minimale) |
| Liens gardés dans la copie vide | Les chemins relatifs des liens dépendent du dossier | Si la copie est enregistrée dans un autre dossier, recharger les liens « introuvables » via Gérer les liens |
