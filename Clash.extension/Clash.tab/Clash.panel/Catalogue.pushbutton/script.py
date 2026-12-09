# -*- coding: utf-8 -*-
"""Catalogue / tri des clashs (fenêtre non modale)."""
__title__ = u'Catalogue\n/ Tri'
__doc__ = (u"Filtres, tri, groupes de doublons dépliables, actions en masse (statut, assignation, "
           u"commentaire), export CSV, zoom / isolement / entourage / tout afficher dans la vue "
           u"CLASH_VIEWER, vues figées CLASH_<id> et export PNG.")
__persistentengine__ = True     # fenêtre non modale + ExternalEvent

import os
from pyrevit import forms
import clashlib as cl
import clashui

doc = __revit__.ActiveUIDocument.Document
if not doc.PathName:
    forms.alert(u"Enregistrez d'abord la maquette.", exitscript=True)
if not os.path.exists(cl.results_path(doc)):
    forms.alert(u"Aucun résultat pour cette maquette : lancez d'abord « Détecter » ou « Mes clashs ».",
                exitscript=True)
try:
    clashui.CatalogueWindow(__revit__, doc).show()
except cl.ConfigError as e:
    forms.alert(u'Configuration invalide :\n%s' % e)
