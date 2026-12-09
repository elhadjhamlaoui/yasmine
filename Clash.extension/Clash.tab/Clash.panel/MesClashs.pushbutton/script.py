# -*- coding: utf-8 -*-
"""Mode projeteur : mes éléments contre les maquettes en lien, puis catalogue."""
__title__ = u'Mes\nclashs'
__doc__ = (u"Pour le projeteur, dans SA maquette : teste ses éléments (tout le modèle, la vue "
           u"active ou la sélection courante) contre les liens choisis, puis ouvre le catalogue : "
           u"clic = boîte de coupe + isolement, boutons Entourage / Tout afficher.")
__persistentengine__ = True     # fenêtre non modale

from pyrevit import forms
import clashui

doc = __revit__.ActiveUIDocument.Document
if not doc.PathName:
    forms.alert(u"Enregistrez d'abord votre maquette (les résultats sont rangés à côté).",
                exitscript=True)
if clashui.run_detection(__revit__, host_mode=True):
    clashui.CatalogueWindow(__revit__, doc).show()
