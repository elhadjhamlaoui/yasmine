# -*- coding: utf-8 -*-
"""Crée une copie VIDE de la maquette active, qui garde uniquement son géoréférencement.

Fonctionnement : le fichier de la maquette active est copié dans le dossier temporaire,
la copie est ouverte en arrière-plan (détachée, sous-projets abandonnés), vidée
(on garde niveaux, quadrillages, points de base, emplacements, site), purgée, puis
enregistrée sous le nom choisi. La maquette active n'est ni fermée ni modifiée.
Option : garder les liens Revit déjà présents.
"""
__title__ = u'Copie vide\ngéoréférencée'
__doc__ = (u"Crée une copie vide de la maquette active avec uniquement son géoréférencement "
           u"(coordonnées partagées, point de base projet, point d'arpentage, site, niveaux, "
           u"quadrillages). Option : garder les liens Revit existants. La maquette active "
           u"n'est ni fermée ni modifiée.")

import os
import datetime
import System
from pyrevit import forms, script
from Autodesk.Revit import DB
from System.Collections.Generic import HashSet
import clashlib as cl

uiapp = __revit__
app = uiapp.Application
doc = uiapp.ActiveUIDocument.Document

# --- 1. maquette source = maquette active ---------------------------------
src = doc.PathName
if not src or not os.path.isfile(src):
    forms.alert(u"La maquette active doit être enregistrée sur un disque local ou réseau "
                u"(les modèles cloud ne sont pas pris en charge).", exitscript=True)
if doc.IsFamilyDocument:
    forms.alert(u'Ouvrez un projet, pas une famille.', exitscript=True)
if doc.IsModified:
    if forms.alert(u"La maquette a des modifications non enregistrées : la copie part du fichier "
                   u"enregistré.\n\nEnregistrer maintenant ?", yes=True, no=True):
        try:
            doc.Save()
        except Exception as e:
            forms.alert(u'Enregistrement impossible : %s\nLa copie part du dernier enregistrement.' % e)

GARDER = u'Garder les liens Revit existants'
VIDER = u'Ne rien garder (géoréférencement seul)'
choix = forms.CommandSwitchWindow.show([GARDER, VIDER],
                                       message=u'Liens Revit de la maquette active :')
if not choix:
    script.exit()
keep_links = choix == GARDER

base = os.path.splitext(os.path.basename(src))[0]
dest = forms.save_file(file_ext='rvt', init_dir=os.path.dirname(src),
                       default_name=base + u'_VIDE.rvt')
if not dest:
    script.exit()
if not dest.lower().endswith('.rvt'):
    dest += '.rvt'
if os.path.abspath(dest).lower() == os.path.abspath(src).lower():
    forms.alert(u'Choisissez un autre nom que celui de la maquette active.', exitscript=True)
for d in app.Documents:
    if d.PathName and os.path.abspath(d.PathName).lower() == os.path.abspath(dest).lower():
        forms.alert(u'"%s" est ouvert dans Revit : fermez-le ou choisissez un autre nom.' % d.Title,
                    exitscript=True)
if os.path.exists(dest) and not forms.alert(u'%s existe déjà. Le remplacer ?' % dest, yes=True, no=True):
    script.exit()

log = cl.Journal(os.path.join(os.path.dirname(dest), cl.LOG_NAME))
log(u'Copie vide de %s -> %s (liens Revit gardés : %s)' % (src, dest, keep_links))

# --- 2. copie temporaire du fichier (la maquette active reste ouverte) ----
tmp_dir = os.path.join(System.IO.Path.GetTempPath(), u'clash_copie_' +
                       datetime.datetime.now().strftime('%Y%m%d_%H%M%S'))
os.makedirs(tmp_dir)
tmp = os.path.join(tmp_dir, os.path.basename(src))
try:
    System.IO.File.Copy(src, tmp, True)
except Exception as e:
    forms.alert(u'Copie du fichier impossible : %s' % e, exitscript=True)

opts = DB.OpenOptions()
try:
    if DB.BasicFileInfo.Extract(tmp).IsWorkshared:
        opts.DetachFromCentralOption = DB.DetachFromCentralOption.DetachAndDiscardWorksets
        opts.SetOpenWorksetsConfiguration(
            DB.WorksetConfiguration(DB.WorksetConfigurationOption.OpenAllWorksets))
except Exception as e:
    log(u'BasicFileInfo illisible (%s) : ouverture standard' % e)

# --- 3. règles de nettoyage ------------------------------------------------
KEEP_CLASSES = set(['Level', 'Grid', 'MultiSegmentGrid', 'BasePoint', 'InternalOrigin', 'ProjectInfo',
                    'ProjectLocation', 'SiteLocation', 'Phase', 'PhaseFilter', 'DesignOption',
                    'Material', 'GraphicsStyle', 'FillPatternElement', 'LinePatternElement',
                    'SunAndShadowSettings', 'Revision', 'ParameterElement', 'SharedParameterElement',
                    'GlobalParameter', 'Sketch', 'SketchPlane', 'Workset'])
KEEP_BICS = cl.bic_ints(['OST_Levels', 'OST_Grids', 'OST_GridChains', 'OST_ProjectBasePoint',
                         'OST_SharedBasePoint', 'OST_ProjectInformation', 'OST_VolumeOfInterest',
                         'OST_Revisions', 'OST_Viewers', 'OST_Cameras', 'OST_Views', 'OST_Sheets',
                         'OST_SketchLines', 'OST_IOSSketchGrid'])
if keep_links:
    KEEP_CLASSES.update(['RevitLinkInstance', 'RevitLinkType'])
    KEEP_BICS |= cl.bic_ints(['OST_RvtLinks'])
SUB_BICS = cl.bic_ints(['OST_CurtainWallPanels', 'OST_CurtainWallMullions', 'OST_StairsRuns',
                        'OST_StairsLandings', 'OST_StairsSupports', 'OST_StairsRailingBaluster'])
SKIP_VT = (DB.ViewType.ProjectBrowser, DB.ViewType.SystemBrowser, DB.ViewType.Internal,
           DB.ViewType.Undefined)
INV = DB.ElementId.InvalidElementId
avant = apres = None
rdoc = None
ok = False
n_liens = 0

with forms.ProgressBar(title=u'Copie vide : étape {value} / {max_value}', cancellable=False) as pb:
    try:
        pb.update_progress(1, 6)
        rdoc = app.OpenDocumentFile(DB.ModelPathUtils.ConvertUserVisiblePathToModelPath(tmp), opts)
        avant = cl.geo_summary(rdoc)

        # vue CLASH_VIEWER (garantit une vue 3D et son type avant la purge)
        t = DB.Transaction(rdoc, u'Clash - vue')
        t.Start()
        viewer = cl.get_or_create_3d(rdoc, cl.VIEWER_NAME)
        t.Commit()

        # vues : on garde un plan d'étage par niveau
        pb.update_progress(2, 6)
        plans, to_del = {}, []
        for v in DB.FilteredElementCollector(rdoc).OfClass(DB.View):
            if v.ViewType in SKIP_VT or v.Id == viewer.Id:
                continue
            if getattr(v, 'IsTitleblockRevisionSchedule', False):
                continue
            if (not v.IsTemplate and v.ViewType == DB.ViewType.FloorPlan and
                    v.GetPrimaryViewId() == INV and v.GenLevel is not None):
                k = cl.eid_int(v.GenLevel.Id)
                if k not in plans:
                    plans[k] = v
                    continue
            to_del.append(v.Id)
        n_views = cl.delete_ids(rdoc, to_del, log)

        # liens CAD, imports, groupes (+ liens Revit si non gardés)
        pb.update_progress(3, 6)
        classes = [DB.CADLinkType, DB.ImportInstance, DB.Group]
        if not keep_links:
            classes.insert(0, DB.RevitLinkType)
        ids = []
        for cls in classes:
            ids += list(DB.FilteredElementCollector(rdoc).OfClass(cls).ToElementIds())
        n_links = cl.delete_ids(rdoc, ids, log)

        # tous les autres éléments modèle / annotation / analytiques
        pb.update_progress(4, 6)
        cat_types = (DB.CategoryType.Model, DB.CategoryType.Annotation, DB.CategoryType.AnalyticalModel)
        ids = []
        for el in DB.FilteredElementCollector(rdoc).WhereElementIsNotElementType():
            try:
                if isinstance(el, DB.View) or el.GetType().Name in KEEP_CLASSES:
                    continue
                cat = el.Category
                if cat is None or cat.CategoryType not in cat_types:
                    continue
                ci = cl.eid_int(cat.Id)
                if ci in KEEP_BICS or ci in SUB_BICS:
                    continue
                if el.GroupId != INV:
                    continue
                if isinstance(el, DB.FamilyInstance) and el.SuperComponent is not None:
                    continue
                ids.append(el.Id)
            except Exception as e:
                log(u'Élément ignoré au nettoyage : %s' % e)
        n_elems = cl.delete_ids(rdoc, ids, log, chunk=2000)

        # purge (Document.GetUnusedElements : Revit 2024+), sans toucher aux liens gardés
        pb.update_progress(5, 6)
        garde = set()
        if keep_links:
            garde = set(cl.eid_int(i) for i in
                        DB.FilteredElementCollector(rdoc).OfClass(DB.RevitLinkType).ToElementIds())
        n_purge = 0
        for _passe in range(3):
            try:
                unused = rdoc.GetUnusedElements(HashSet[DB.ElementId]())
            except AttributeError:
                log(u'Purge automatique indisponible (Revit < 2024) : faites "Purger" à la main.')
                break
            except Exception as e:
                log(u'Purge interrompue : %s' % e)
                break
            lst = [i for i in unused if cl.eid_int(i) not in garde]
            if not lst:
                break
            n = cl.delete_ids(rdoc, lst, log)
            n_purge += n
            if n == 0:
                break

        n_liens = DB.FilteredElementCollector(rdoc).OfClass(DB.RevitLinkInstance).GetElementCount()
        apres = cl.geo_summary(rdoc)
        pb.update_progress(6, 6)
        sao = DB.SaveAsOptions()
        sao.OverwriteExistingFile = True
        sao.Compact = True
        rdoc.SaveAs(dest, sao)
        ok = True
        log(u'Supprimés : %d vues, %d liens/imports/groupes, %d éléments, %d purgés ; %d lien(s) gardé(s)'
            % (n_views, n_links, n_elems, n_purge, n_liens))
    except Exception as e:
        log(u'ÉCHEC : %s' % e)
        forms.alert(u'Échec de la création :\n%s\n\nVoir %s' % (e, log.path))
    finally:
        if rdoc is not None:
            try:
                rdoc.Close(False)
            except Exception:
                pass
        try:
            System.IO.Directory.Delete(tmp_dir, True)
        except Exception:
            pass
log.flush()

if ok:
    cl.write_default_config(os.path.dirname(dest))
    out = script.get_output()
    out.print_md(u'## Copie vide créée')
    out.print_md(u'`%s`' % dest)
    rows = []
    for k in avant:
        a, b = avant.get(k), apres.get(k)
        rows.append([k, a, b, u'OK' if a == b else u'DIFFÉRENT'])
    out.print_table(table_data=rows, columns=[u'Géoréférencement', u'Maquette active', u'Copie vide',
                                              u'Contrôle'])
    if keep_links:
        out.print_md(u'**%d lien(s) Revit gardé(s).** Si un lien apparaît « introuvable » à '
                     u"l'ouverture (chemin relatif et dossier différent), rechargez-le depuis "
                     u'Gérer les liens.' % n_liens)
    if forms.alert(u'Copie vide créée. L\'ouvrir maintenant ?\n(la maquette active reste ouverte)',
                   yes=True, no=True):
        uiapp.OpenAndActivateDocument(dest)
