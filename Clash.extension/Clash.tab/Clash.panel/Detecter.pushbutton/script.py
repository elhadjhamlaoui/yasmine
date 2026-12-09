# -*- coding: utf-8 -*-
"""Détection de clashs ENTRE LIENS dans la maquette d'assemblage."""
__title__ = u'Détecter\n(liens)'
__doc__ = (u"Maquette d'assemblage : choisit les liens du jeu A et du jeu B, les catégories "
           u"(préremplies par preset) et les sous-projets exclus, puis détecte les clashs. "
           u"Résultats fusionnés dans clash_results.json (historique conservé).")

from pyrevit import forms
import clashui

doc = __revit__.ActiveUIDocument.Document
if not doc.PathName:
    forms.alert(u"Enregistrez d'abord la maquette d'assemblage.", exitscript=True)
clashui.run_detection(__revit__, host_mode=False)
