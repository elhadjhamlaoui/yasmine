# -*- coding: utf-8 -*-
"""Ouvre / crée clash_config.json à côté de la maquette et vérifie les correspondances."""
__title__ = u'Configurer'
__doc__ = (u"Ouvre ou crée clash_config.json à côté de la maquette (disciplines, projeteurs, "
           u"presets, catégories ignorées, sous-projets exclus, tolérances) et vérifie "
           u"l'attribution discipline / projeteur de chaque lien.")

import os
import System
from pyrevit import forms, script
import clashlib as cl

doc = __revit__.ActiveUIDocument.Document
if not doc.PathName:
    forms.alert(u"Enregistrez d'abord la maquette.", exitscript=True)

path = cl.config_path(doc)
created = not os.path.exists(path)
if created:
    cl.write_default_config(os.path.dirname(path))

OUVRIR = u'Ouvrir clash_config.json dans l\'éditeur'
VERIFIER = u'Vérifier : liens -> discipline / projeteur / sous-projets'
RESET = u'Réinitialiser aux valeurs par défaut (ancienne version en .bak)'
choix = forms.CommandSwitchWindow.show(
    [OUVRIR, VERIFIER, RESET],
    message=(u'Fichier %s : %s' % (u'créé' if created else u'existant', path)))


def ouvrir(p):
    try:
        psi = System.Diagnostics.ProcessStartInfo(p)
        psi.UseShellExecute = True          # nécessaire en .NET 8 (Revit 2025+)
        System.Diagnostics.Process.Start(psi)
    except Exception:
        System.Diagnostics.Process.Start('notepad.exe', '"%s"' % p)


if choix == OUVRIR:
    ouvrir(path)
elif choix == RESET:
    if forms.alert(u'Remplacer la configuration par les valeurs par défaut ?', yes=True, no=True):
        cl.write_default_config(os.path.dirname(path), overwrite=True)
        ouvrir(path)
elif choix == VERIFIER:
    out = script.get_output()
    try:
        cfg = cl.load_config(doc)
    except cl.ConfigError as e:
        forms.alert(u'Configuration invalide :\n%s' % e, exitscript=True)
    log = cl.journal_for(doc)
    links = cl.get_links(doc, cfg, log)
    out.print_md(u'## Clash - vérification de la configuration')
    out.print_md(u'`%s`' % path)
    rows = []
    rx_ws = cl.compile_patterns(cfg.get('sous_projets_exclus'), log)
    host = cl.host_link(doc, cfg)
    for lk in [host] + links:
        excl = [n for _i, n, _o in cl.list_worksets(lk.doc) if any(r.search(n) for r in rx_ws)]
        rows.append([lk.label, lk.discipline, lk.projeteur or u'-', lk.status,
                     u', '.join(lk.closed_ws) or u'-', u', '.join(excl) or u'-'])
    out.print_table(table_data=rows, columns=[u'Modèle', u'Discipline', u'Projeteur(s)', u'État',
                                              u'Sous-projets fermés', u'Exclus par motif'])
    inconnues = []
    for key in ('categories_ignorees',):
        inconnues += [n for n in cfg.get(key, []) if cl.bic_from_name(n) is None]
    for p in cfg.get('presets', []):
        inconnues += [n for n in p.get('categories_A', []) + p.get('categories_B', [])
                      if cl.bic_from_name(n) is None]
    if inconnues:
        out.print_md(u'**Catégories inconnues dans cette version de Revit (ignorées)** : '
                     + u', '.join(sorted(set(inconnues))))
    sans = [lk.label for lk in links if lk.discipline == u'?']
    if sans:
        out.print_md(u'**Liens sans discipline** (ajoutez un motif) : ' + u' ; '.join(sans))
    for m in log.lines:
        out.print_md(u'- ' + m)
    log.flush()
