# -*- coding: utf-8 -*-
"""Crée une maquette d'assemblage vide qui hérite du géoréférencement d'une référence.

Approche retenue (a) : ouverture DÉTACHÉE de la référence, suppression de tout sauf
niveaux / quadrillages / points de base / emplacements / site, purge, puis Enregistrer sous.
Le fichier de référence n'est jamais enregistré (copie détachée, sous-projets abandonnés).
"""
__title__ = u"Créer maquette\nd'assemblage"
__doc__ = (u"Choisissez un .rvt de RÉFÉRENCE géoréférencé : une copie détachée est vidée "
           u"(niveaux, quadrillages, coordonnées partagées, point de base, point d'arpentage, "
           u"site conservés), purgée et enregistrée sous un nouveau nom. Liez ensuite vos "
           u"maquettes à la main.")

import os
from pyrevit import forms, script
from Autodesk.Revit import DB
from System.Collections.Generic import HashSet
import clashlib as cl

uiapp = __revit__
app = uiapp.Application

ref = forms.pick_file(file_ext='rvt')
if not ref:
    script.exit()
dest = forms.save_file(file_ext='rvt', init_dir=os.path.dirname(ref),
                       default_name=u'ASSEMBLAGE_CLASH.rvt')
if not dest:
    script.exit()
if not dest.lower().endswith('.rvt'):
    dest += '.rvt'
if os.path.abspath(dest).lower() == os.path.abspath(ref).lower():
    forms.alert(u'Le fichier de sortie doit être différent de la référence.', exitscript=True)
for d in app.Documents:
    if d.PathName and os.path.abspath(d.PathName).lower() in (os.path.abspath(ref).lower(),
                                                              os.path.abspath(dest).lower()):
        forms.alert(u'Fermez d\'abord "%s" (déjà ouvert dans Revit).' % d.Title, exitscript=True)
if os.path.exists(dest) and not forms.alert(u'%s existe déjà. Le remplacer ?' % dest, yes=True, no=True):
    script.exit()

log = cl.Journal(os.path.join(os.path.dirname(dest), cl.LOG_NAME))
log(u'Création maquette d\'assemblage depuis %s -> %s' % (ref, dest))

opts = DB.OpenOptions()
try:
    info = DB.BasicFileInfo.Extract(ref)
    if info.IsWorkshared:
        opts.DetachFromCentralOption = DB.DetachFromCentralOption.DetachAndDiscardWorksets
        opts.SetOpenWorksetsConfiguration(
            DB.WorksetConfiguration(DB.WorksetConfigurationOption.OpenAllWorksets))
except Exception as e:
    log(u'BasicFileInfo illisible (%s) : ouverture standard' % e)

KEEP_CLASSES = set(['Level', 'Grid', 'MultiSegmentGrid', 'BasePoint', 'InternalOrigin', 'ProjectInfo',
                    'ProjectLocation', 'SiteLocation', 'Phase', 'PhaseFilter', 'DesignOption',
                    'Material', 'GraphicsStyle', 'FillPatternElement', 'LinePatternElement',
                    'SunAndShadowSettings', 'Revision', 'ParameterElement', 'SharedParameterElement',
                    'GlobalParameter', 'Sketch', 'SketchPlane', 'Workset'])
KEEP_BICS = cl.bic_ints(['OST_Levels', 'OST_Grids', 'OST_GridChains', 'OST_ProjectBasePoint',
                         'OST_SharedBasePoint', 'OST_ProjectInformation', 'OST_VolumeOfInterest',
                         'OST_Revisions', 'OST_Viewers', 'OST_Cameras', 'OST_Views', 'OST_Sheets',
                         'OST_SketchLines', 'OST_IOSSketchGrid'])
SUB_BICS = cl.bic_ints(['OST_CurtainWallPanels', 'OST_CurtainWallMullions', 'OST_StairsRuns',
                        'OST_StairsLandings', 'OST_StairsSupports', 'OST_StairsRailingBaluster'])
SKIP_VT = (DB.ViewType.ProjectBrowser, DB.ViewType.SystemBrowser, DB.ViewType.Internal,
           DB.ViewType.Undefined)
INV = DB.ElementId.InvalidElementId
avant = apres = None
rdoc = None
ok = False

with forms.ProgressBar(title=u'Maquette d\'assemblage : {value} / {max_value}', cancellable=False) as pb:
    try:
        pb.update_progress(1, 6)
        rdoc = app.OpenDocumentFile(DB.ModelPathUtils.ConvertUserVisiblePathToModelPath(ref), opts)
        avant = cl.geo_summary(rdoc)

        # 1. vue CLASH_VIEWER (garantit une vue 3D et son type avant la purge)
        t = DB.Transaction(rdoc, u'Clash - vue')
        t.Start()
        viewer = cl.get_or_create_3d(rdoc, cl.VIEWER_NAME)
        t.Commit()

        # 2. vues : on garde un plan d'étage par niveau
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

        # 3. liens, imports, groupes
        pb.update_progress(3, 6)
        ids = []
        for cls in (DB.RevitLinkType, DB.CADLinkType, DB.ImportInstance, DB.Group):
            ids += list(DB.FilteredElementCollector(rdoc).OfClass(cls).ToElementIds())
        n_links = cl.delete_ids(rdoc, ids, log)

        # 4. tous les autres éléments modèle / annotation / analytiques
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

        # 5. purge (Document.GetUnusedElements : Revit 2024+)
        pb.update_progress(5, 6)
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
            lst = list(unused)
            if not lst:
                break
            n = cl.delete_ids(rdoc, lst, log)
            n_purge += n
            if n == 0:
                break

        apres = cl.geo_summary(rdoc)
        pb.update_progress(6, 6)
        sao = DB.SaveAsOptions()
        sao.OverwriteExistingFile = True
        sao.Compact = True
        rdoc.SaveAs(dest, sao)
        ok = True
        log(u'Supprimés : %d vues, %d liens/imports/groupes, %d éléments, %d purgés'
            % (n_views, n_links, n_elems, n_purge))
    except Exception as e:
        log(u'ÉCHEC : %s' % e)
        forms.alert(u'Échec de la création :\n%s\n\nVoir %s' % (e, log.path))
    finally:
        if rdoc is not None:
            try:
                rdoc.Close(False)
            except Exception:
                pass
log.flush()

if ok:
    cl.write_default_config(os.path.dirname(dest))
    out = script.get_output()
    out.print_md(u"## Maquette d'assemblage créée")
    out.print_md(u'`%s`' % dest)
    rows = []
    for k in avant:
        a, b = avant.get(k), apres.get(k)
        rows.append([k, a, b, u'OK' if a == b else u'DIFFÉRENT'])
    out.print_table(table_data=rows, columns=[u'Géoréférencement', u'Référence', u'Assemblage',
                                              u'Contrôle'])
    out.print_md(u'Étape suivante : ouvrez la maquette, liez vos maquettes **par coordonnées '
                 u'partagées**, puis Configurer -> Détecter.')
    if forms.alert(u'Maquette créée. L\'ouvrir maintenant ?', yes=True, no=True):
        uiapp.OpenAndActivateDocument(dest)
