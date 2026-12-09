# -*- coding: utf-8 -*-
"""Clash - bibliotheque commune (pyRevit, IronPython 2.7, sans dependance).

Sections :
  1. Utilitaires (ids, json, chemins, journal)
  2. Configuration (valeurs par defaut, lecture)
  3. Liens et maquette hote (disciplines, projeteurs, sous-projets)
  4. Geometrie et detection
  5. Resultats (fusion avec l'historique)
  6. Groupes de clashs (doublons)
  7. Vues (CLASH_VIEWER, isoler, entourage, tout afficher, figer, PNG)
  8. Nettoyage d'une maquette (bouton "Creer maquette d'assemblage")
"""
from __future__ import division
import os
import io
import re
import json
import math
import datetime
from collections import OrderedDict

import clr
clr.AddReference('RevitAPI')
clr.AddReference('RevitAPIUI')
import System
from System.Collections.Generic import List, HashSet
from Autodesk.Revit import DB

try:
    TEXT = unicode  # IronPython 2.7
except NameError:  # pragma: no cover (tests CPython)
    TEXT = str

# --------------------------------------------------------------------------
# 1. UTILITAIRES
# --------------------------------------------------------------------------
FT_M = 0.3048                 # pied -> metre
FT_MM = 304.8                 # pied -> mm
FT3_CM3 = 28316.846592        # pied cube -> cm3
EPS_VOL = 1e-9                # pied cube
CONFIG_NAME = 'clash_config.json'
RESULTS_NAME = 'clash_results.json'
LOG_NAME = 'clash_log.txt'
VIEWER_NAME = 'CLASH_VIEWER'
HOST_UID = 'HOTE'             # pseudo-identifiant de la maquette active
STATUTS = [u'Nouveau', u'Actif', u'Résolu', u'Ignoré', u'Approuvé']
ETATS = [u'Nouveau', u'Toujours actif', u'Résolu']
MASQUES = (u'Ignoré', u'Approuvé')


def eid_int(eid):
    """Valeur entiere d'un ElementId (Value en 2024+, IntegerValue avant)."""
    try:
        return int(eid.Value)
    except AttributeError:
        return int(eid.IntegerValue)


def now_str():
    return datetime.datetime.now().strftime('%Y-%m-%d %H:%M')


def elem_name(el):
    """Nom d'un element (contourne le bug IronPython sur ElementType.Name)."""
    if el is None:
        return u''
    try:
        return DB.Element.Name.__get__(el)
    except Exception:
        try:
            return el.Name
        except Exception:
            return u''


def _safe_name(txt):
    return re.sub(r'[^A-Za-z0-9_.-]+', '_', TEXT(txt or 'maquette'))


def model_dir(doc):
    """Dossier de la maquette (sinon Documents\\Clash\\<titre> pour un modele cloud)."""
    p = doc.PathName or ''
    d = os.path.dirname(p) if p else ''
    if d and os.path.isdir(d):
        return d
    d = os.path.join(os.path.expanduser('~'), 'Documents', 'Clash', _safe_name(doc.Title))
    if not os.path.isdir(d):
        os.makedirs(d)
    return d


def config_path(doc):
    return os.path.join(model_dir(doc), CONFIG_NAME)


def results_path(doc):
    return os.path.join(model_dir(doc), RESULTS_NAME)


def read_json(path, default=None, ordered=False):
    if not os.path.exists(path):
        return default
    with io.open(path, 'r', encoding='utf-8-sig') as f:
        txt = f.read()
    if ordered:
        return json.loads(txt, object_pairs_hook=OrderedDict)
    return json.loads(txt)


def write_json(path, data, sort_keys=False):
    """Ecriture sure : fichier .tmp puis remplacement, ancienne version en .bak."""
    txt = json.dumps(data, indent=1, ensure_ascii=False, sort_keys=sort_keys)
    tmp = path + '.tmp'
    with io.open(tmp, 'w', encoding='utf-8') as f:
        f.write(TEXT(txt))
    if os.path.exists(path):
        bak = path + '.bak'
        if os.path.exists(bak):
            os.remove(bak)
        os.rename(path, bak)
    os.rename(tmp, path)


class Journal(object):
    """Journal texte (clash_log.txt a cote de la maquette) + compteurs."""

    def __init__(self, path):
        self.path = path
        self.lines = []

    def __call__(self, msg):
        self.lines.append(u'[%s] %s' % (now_str(), msg))

    def flush(self):
        if not self.lines or not self.path:
            return
        try:
            with io.open(self.path, 'a', encoding='utf-8') as f:
                f.write(u'\n'.join(self.lines) + u'\n')
        except Exception:
            pass
        self.lines = []


def journal_for(doc):
    return Journal(os.path.join(model_dir(doc), LOG_NAME))


# --------------------------------------------------------------------------
# 2. CONFIGURATION
# --------------------------------------------------------------------------
_SEP = u'[^A-Za-z0-9]'


def _tok(*words):
    """Motif : un des mots, isole par des separateurs (_ - . espace) ou en bout."""
    return u'(^|%s)(%s)(%s|$)' % (_SEP, u'|'.join(words), _SEP)


_STR = ['OST_Walls', 'OST_StructuralColumns', 'OST_Floors', 'OST_StructuralFraming',
        'OST_StructuralFoundation']
_ARC = ['OST_Walls', 'OST_Floors', 'OST_Ceilings', 'OST_Roofs', 'OST_Doors', 'OST_Windows',
        'OST_Stairs', 'OST_Columns']
_ARC_VS_STR = ['OST_Doors', 'OST_Windows', 'OST_Stairs', 'OST_Ceilings', 'OST_CurtainWallPanels']
_CVC = ['OST_DuctCurves', 'OST_DuctFitting', 'OST_DuctAccessory', 'OST_FlexDuctCurves',
        'OST_MechanicalEquipment', 'OST_PipeCurves', 'OST_PipeFitting', 'OST_PipeAccessory']
_PLB = ['OST_PipeCurves', 'OST_PipeFitting', 'OST_PipeAccessory', 'OST_FlexPipeCurves',
        'OST_PlumbingFixtures', 'OST_MechanicalEquipment']
_ELEC = ['OST_CableTray', 'OST_CableTrayFitting', 'OST_Conduit', 'OST_ConduitFitting',
         'OST_ElectricalEquipment']
_SPK = ['OST_PipeCurves', 'OST_PipeFitting', 'OST_PipeAccessory', 'OST_Sprinklers']
_ARC_VS_MEP = ['OST_Walls', 'OST_Floors', 'OST_Ceilings', 'OST_Doors', 'OST_Windows',
               'OST_Stairs', 'OST_Roofs']


def _preset(nom, da, db, ca, cb):
    return OrderedDict([('nom', nom), ('disciplines', [da, db]),
                        ('categories_A', ca), ('categories_B', cb)])


def default_config():
    c = OrderedDict()
    c['_aide'] = (u"Motifs = expressions régulières (insensibles à la casse) testées sur le nom "
                  u"du lien (ex. PRJ_CVC_R+1.rvt). Catégories = noms BuiltInCategory (OST_...). "
                  u"Une intersection est retenue si volume >= volume_min_cm3 ET pénétration "
                  u"(plus petite dimension de la boîte de l'intersection) >= tolerance_mm.")
    c['tolerance_mm'] = 10
    c['volume_min_cm3'] = 10
    c['distance_cluster_m'] = 5.0
    c['marge_vue_m'] = 1.5
    c['isoler_au_clic'] = True
    c['regles_groupes'] = OrderedDict([
        ('a_meme_element', True), ('b_cluster_types', True),
        ('c_multi_solides', True), ('d_masquer_ignores_approuves', True)])
    c['disciplines'] = [
        OrderedDict([('nom', 'SPK'), ('motifs', [_tok('SPK', 'SPRINK', 'SPRINKLER', 'SPR', 'SSI')])]),
        OrderedDict([('nom', 'CVC'), ('motifs', [_tok('CVC', 'HVAC', 'CLIM', 'VENT', 'CHAUF', 'MECA', 'MEC')])]),
        OrderedDict([('nom', 'PLB'), ('motifs', [_tok('PLB', 'PB', 'PLOMB', 'SAN', 'FLU'), 'PLOMBERIE'])]),
        OrderedDict([('nom', 'ELEC'), ('motifs', [_tok('ELEC', 'ELE', 'EL', 'CFO', 'CFA'), 'ELECTRI'])]),
        OrderedDict([('nom', 'STR'), ('motifs', [_tok('STR', 'STRU', 'GO', 'BA', 'BET', 'CHARP'), 'STRUCT'])]),
        OrderedDict([('nom', 'ARCHI'), ('motifs', [_tok('ARC', 'ARCH', 'AR'), 'ARCHI'])]),
    ]
    c['projeteurs'] = [
        OrderedDict([('nom', 'Boris'), ('perimetre', u'Fluides (CVC + PLB)'),
                     ('motifs', [_tok('CVC', 'PLB')]), ('liens', [])]),
        OrderedDict([('nom', 'Sirine'), ('perimetre', u'Électricité'),
                     ('motifs', [_tok('ELEC', 'CFO', 'CFA')]), ('liens', [])]),
    ]
    c['sous_projets_exclus'] = ['(?i)^z_', '(?i)archive']
    c['categories_ignorees'] = [
        'OST_Lines', 'OST_Rooms', 'OST_Areas', 'OST_MEPSpaces', 'OST_HVAC_Zones',
        'OST_DuctInsulations', 'OST_PipeInsulations', 'OST_DuctLinings', 'OST_RvtLinks',
        'OST_Cameras', 'OST_Levels', 'OST_Grids', 'OST_VolumeOfInterest', 'OST_SectionBox',
        'OST_Topography', 'OST_Toposolid', 'OST_Site', 'OST_Planting', 'OST_Entourage',
        'OST_Parking', 'OST_Mass', 'OST_DetailComponents', 'OST_GenericAnnotation',
        'OST_FabricationHangers', 'OST_Wire', 'OST_ElectricalCircuit', 'OST_RoomSeparationLines',
        'OST_MEPSpaceSeparationLines', 'OST_SketchLines', 'OST_CLines', 'OST_ReferenceLines',
        'OST_Rebar', 'OST_AreaRein', 'OST_PathRein', 'OST_FabricAreas',
        'OST_FabricReinforcement', 'OST_StructConnections', 'OST_Furniture',
        'OST_FurnitureSystems', 'OST_Casework']
    c['presets'] = [
        _preset(u'CVC vs STR', 'CVC', 'STR', _CVC, _STR),
        _preset(u'PLB vs STR', 'PLB', 'STR', _PLB, _STR),
        _preset(u'ELEC vs STR', 'ELEC', 'STR', _ELEC, _STR),
        _preset(u'SPK vs STR', 'SPK', 'STR', _SPK, _STR),
        _preset(u'CVC vs ARCHI', 'CVC', 'ARCHI', _CVC, _ARC_VS_MEP),
        _preset(u'PLB vs ARCHI', 'PLB', 'ARCHI', _PLB, _ARC_VS_MEP),
        _preset(u'ELEC vs ARCHI', 'ELEC', 'ARCHI', _ELEC, _ARC_VS_MEP),
        _preset(u'SPK vs ARCHI', 'SPK', 'ARCHI', _SPK, _ARC_VS_MEP),
        _preset(u'CVC vs PLB', 'CVC', 'PLB', _CVC, _PLB),
        _preset(u'CVC vs ELEC', 'CVC', 'ELEC', _CVC, _ELEC),
        _preset(u'PLB vs ELEC', 'PLB', 'ELEC', _PLB, _ELEC),
        _preset(u'SPK vs CVC', 'SPK', 'CVC', _SPK, _CVC),
        _preset(u'ARCHI vs STR', 'ARCHI', 'STR', _ARC_VS_STR, ['OST_StructuralColumns', 'OST_StructuralFraming', 'OST_Walls', 'OST_Floors']),
        _preset(u'Par défaut', '*', '*',
                ['OST_Walls', 'OST_Floors', 'OST_StructuralColumns', 'OST_StructuralFraming',
                 'OST_DuctCurves', 'OST_DuctFitting', 'OST_PipeCurves', 'OST_PipeFitting',
                 'OST_CableTray', 'OST_Conduit'],
                ['OST_Walls', 'OST_Floors', 'OST_StructuralColumns', 'OST_StructuralFraming',
                 'OST_DuctCurves', 'OST_DuctFitting', 'OST_PipeCurves', 'OST_PipeFitting',
                 'OST_CableTray', 'OST_Conduit']),
    ]
    return c


class ConfigError(Exception):
    pass


def write_default_config(folder, overwrite=False):
    path = os.path.join(folder, CONFIG_NAME)
    if overwrite or not os.path.exists(path):
        write_json(path, default_config())
    return path


def load_config(doc):
    """Lit clash_config.json (le cree s'il manque) et complete les cles absentes."""
    path = config_path(doc)
    if not os.path.exists(path):
        write_json(path, default_config())
    try:
        cfg = read_json(path, ordered=True)
    except ValueError as e:
        raise ConfigError(u'%s\n\nJSON invalide : %s' % (path, e))
    if not isinstance(cfg, dict):
        raise ConfigError(u'%s : le contenu doit être un objet JSON {...}' % path)
    for k, v in default_config().items():
        if k not in cfg:
            cfg[k] = v
    for k, v in default_config()['regles_groupes'].items():
        cfg['regles_groupes'].setdefault(k, v)
    return cfg


def compile_patterns(patterns, log=None):
    out = []
    for p in patterns or []:
        try:
            out.append(re.compile(p, re.IGNORECASE))
        except Exception as e:
            if log:
                log(u'Motif regex invalide ignoré : %s (%s)' % (p, e))
    return out


def match_discipline(name, cfg):
    for d in cfg.get('disciplines', []):
        for rx in compile_patterns(d.get('motifs')):
            if rx.search(name):
                return d.get('nom', u'?')
    return u'?'


def _base_name(name):
    n = (name or u'').strip().lower()
    return n[:-4] if n.endswith('.rvt') else n


def match_projeteurs(name, cfg):
    out = []
    for p in cfg.get('projeteurs', []):
        hit = _base_name(name) in [_base_name(x) for x in p.get('liens', [])]
        if not hit:
            hit = any(rx.search(name) for rx in compile_patterns(p.get('motifs')))
        if hit and p.get('nom') not in out:
            out.append(p.get('nom'))
    return out


def bic_from_name(name):
    try:
        return getattr(DB.BuiltInCategory, name)
    except Exception:
        return None


def bic_name_from_int(cat_int):
    try:
        n = System.Enum.GetName(clr.GetClrType(DB.BuiltInCategory), cat_int)
        return n or u''
    except Exception:
        return u''


def bic_ints(names, log=None):
    out = set()
    for n in names or []:
        b = bic_from_name(n)
        if b is None:
            if log:
                log(u'Catégorie inconnue dans cette version de Revit : %s' % n)
            continue
        out.add(int(b))
    return out


def preset_categories(cfg, discs_a, discs_b):
    """Categories A/B a pre-cocher selon les disciplines presentes de chaque cote."""
    ca, cb, found = set(), set(), False
    presets = cfg.get('presets', [])
    for da in discs_a:
        for db in discs_b:
            for p in presets:
                d = p.get('disciplines', ['*', '*'])
                if '*' in d:
                    continue
                if d[0] == da and d[1] == db:
                    ca.update(p.get('categories_A', []))
                    cb.update(p.get('categories_B', []))
                    found = True
                elif d[0] == db and d[1] == da:
                    ca.update(p.get('categories_B', []))
                    cb.update(p.get('categories_A', []))
                    found = True
    if not found:
        for p in presets:
            if '*' in p.get('disciplines', []):
                ca.update(p.get('categories_A', []))
                cb.update(p.get('categories_B', []))
                break
    return ca, cb


# --------------------------------------------------------------------------
# 3. LIENS ET MAQUETTE HOTE
# --------------------------------------------------------------------------
class LinkInfo(object):
    """Un 'modele' participant : instance de lien Revit, ou la maquette active (hote)."""

    def __init__(self):
        self.inst = None
        self.inst_uid = u''
        self.name = u''
        self.label = u''
        self.doc = None
        self.transform = None
        self.discipline = u'?'
        self.projeteurs = []
        self.multi = False
        self.is_host = False
        self.status = u''
        self.closed_ws = []

    @property
    def projeteur(self):
        return u', '.join(self.projeteurs)


def closed_worksets(ldoc):
    try:
        if not ldoc.IsWorkshared:
            return []
        return [ws.Name for ws in DB.FilteredWorksetCollector(ldoc).OfKind(DB.WorksetKind.UserWorkset)
                if not ws.IsOpen]
    except Exception:
        return []


def list_worksets(ldoc):
    """[(id_int, nom, ouvert)] des sous-projets utilisateur d'un document."""
    try:
        if ldoc is None or not ldoc.IsWorkshared:
            return []
        return sorted([(ws.Id.IntegerValue, ws.Name, ws.IsOpen) for ws in
                       DB.FilteredWorksetCollector(ldoc).OfKind(DB.WorksetKind.UserWorkset)],
                      key=lambda t: t[1].lower())
    except Exception:
        return []


def get_links(doc, cfg, log=None):
    """Instances de liens Revit de 1er niveau, avec etat, discipline et projeteurs."""
    insts = list(DB.FilteredElementCollector(doc).OfClass(DB.RevitLinkInstance))
    per_type = {}
    for i in insts:
        per_type.setdefault(eid_int(i.GetTypeId()), []).append(i)
    out = []
    for inst in insts:
        lt = doc.GetElement(inst.GetTypeId())
        try:
            if lt.IsNestedLink:
                continue
        except Exception:
            pass
        lk = LinkInfo()
        lk.inst = inst
        lk.inst_uid = inst.UniqueId
        lk.name = elem_name(lt)
        siblings = per_type.get(eid_int(inst.GetTypeId()), [])
        lk.multi = len(siblings) > 1
        lk.label = lk.name + (u' [instance %d]' % (siblings.index(inst) + 1) if lk.multi else u'')
        lk.doc = inst.GetLinkDocument()
        lk.discipline = match_discipline(lk.name, cfg)
        lk.projeteurs = match_projeteurs(lk.name, cfg)
        if lk.doc is None:
            try:
                lk.status = u'non chargé (%s)' % lt.GetLinkedFileStatus()
            except Exception:
                lk.status = u'non chargé'
            if log:
                log(u'Lien non chargé ignoré : %s' % lk.label)
        else:
            lk.transform = inst.GetTotalTransform()
            lk.closed_ws = closed_worksets(lk.doc)
            lk.status = u'chargé' + (u' - %d sous-projet(s) fermé(s)' % len(lk.closed_ws)
                                      if lk.closed_ws else u'')
        out.append(lk)
    out.sort(key=lambda l: l.label.lower())
    return out


def host_link(doc, cfg):
    """La maquette active vue comme un 'lien' a transformation identite."""
    lk = LinkInfo()
    lk.is_host = True
    lk.inst_uid = HOST_UID
    lk.name = doc.Title if doc.Title.lower().endswith('.rvt') else doc.Title + u'.rvt'
    lk.label = u'[Ma maquette] ' + lk.name
    lk.doc = doc
    lk.transform = DB.Transform.Identity
    lk.discipline = match_discipline(lk.name, cfg)
    lk.projeteurs = match_projeteurs(lk.name, cfg)
    lk.status = u'active'
    return lk


def model_categories(doc, cfg):
    """[(cat_int, libelle, nom_bic, ElementId)] des categories modele non ignorees."""
    ignored = bic_ints(cfg.get('categories_ignorees'))
    out = []
    for c in doc.Settings.Categories:
        try:
            if c.CategoryType != DB.CategoryType.Model:
                continue
            ci = eid_int(c.Id)
            if ci in ignored:
                continue
            out.append((ci, c.Name, bic_name_from_int(ci), c.Id))
        except Exception:
            continue
    out.sort(key=lambda t: t[1].lower())
    return out


def present_categories(ldoc, cats):
    """Categories reellement presentes dans un document (requete rapide par categorie)."""
    out = set()
    for ci, _lbl, _n, cid in cats:
        try:
            if DB.FilteredElementCollector(ldoc).OfCategoryId(cid) \
                    .WhereElementIsNotElementType().FirstElementId() != DB.ElementId.InvalidElementId:
                out.add(ci)
        except Exception:
            pass
    return out


# --------------------------------------------------------------------------
# 4. GEOMETRIE ET DETECTION
# --------------------------------------------------------------------------
class Item(object):
    __slots__ = ('link', 'el', 'eid', 'bb', 'solids', 'skey')


def _aabb_bbox(bb, T):
    """Boite englobante -> AABB (xmin,ymin,zmin,xmax,ymax,zmax) dans le repere de l'hote."""
    tf = bb.Transform
    if tf is not None and not tf.IsIdentity:
        T = T.Multiply(tf) if T is not None else tf
    mn, mx = bb.Min, bb.Max
    xs, ys, zs = [], [], []
    for x in (mn.X, mx.X):
        for y in (mn.Y, mx.Y):
            for z in (mn.Z, mx.Z):
                p = DB.XYZ(x, y, z)
                if T is not None and not T.IsIdentity:
                    p = T.OfPoint(p)
                xs.append(p.X)
                ys.append(p.Y)
                zs.append(p.Z)
    return (min(xs), min(ys), min(zs), max(xs), max(ys), max(zs))


def _overlap(a, b, eps=1e-6):
    return (a[0] < b[3] - eps and b[0] < a[3] - eps and a[1] < b[4] - eps and
            b[1] < a[4] - eps and a[2] < b[5] - eps and b[2] < a[5] - eps)


def side_key(lk, el):
    """Cle d'un cote : UniqueId (+ instance de lien si le lien est place plusieurs fois)."""
    return el.UniqueId + (u'@' + lk.inst_uid if lk.multi else u'')


def pair_key(ka, kb):
    """Cle unique d'un clash, insensible a l'ordre (A,B) = (B,A)."""
    return u'||'.join(sorted([ka, kb]))


def collect_items(links, bic_set, excluded_ws, log, stats, host_ids=None, host_view_id=None):
    """Elements candidats d'un jeu. excluded_ws = {nom_lien: set(id_sous_projet)}.
    host_ids / host_view_id : restreint la maquette hote a une selection / a la vue active."""
    items = []
    if not bic_set:
        return items
    bics = List[DB.BuiltInCategory]()
    for n in bic_set:
        b = bic_from_name(bic_name_from_int(n))
        if b is not None:
            bics.Add(b)
    flt = DB.ElementMulticategoryFilter(bics)
    for lk in links:
        if lk.doc is None:
            continue
        d = lk.doc
        if lk.is_host and host_ids is not None:
            ids = List[DB.ElementId]()
            for i in host_ids:
                ids.Add(i)
            if ids.Count == 0:
                continue
            coll = DB.FilteredElementCollector(d, ids)
        elif lk.is_host and host_view_id is not None:
            coll = DB.FilteredElementCollector(d, host_view_id)
        else:
            coll = DB.FilteredElementCollector(d)
        coll = coll.WherePasses(flt).WhereElementIsNotElementType().WhereElementIsViewIndependent()
        excl = excluded_ws.get(lk.name, set())
        ws_open = {}
        table = d.GetWorksetTable() if d.IsWorkshared else None
        for el in coll:
            try:
                if table is not None:
                    wid = el.WorksetId.IntegerValue
                    if wid in excl:
                        stats['exclus_sous_projet'] += 1
                        continue
                    if wid not in ws_open:
                        ws_open[wid] = table.GetWorkset(el.WorksetId).IsOpen
                    if not ws_open[wid]:
                        stats['sous_projet_ferme'] += 1
                        continue
                dopt = el.DesignOption
                if dopt is not None and not dopt.IsPrimary:
                    continue
                bb = el.get_BoundingBox(None)
                if bb is None:
                    continue
                it = Item()
                it.link = lk
                it.el = el
                it.eid = eid_int(el.Id)
                it.bb = _aabb_bbox(bb, lk.transform)
                it.solids = None
                it.skey = side_key(lk, el)
                items.append(it)
            except Exception as e:
                stats['erreurs_geometrie'] += 1
                log(u'Élément ignoré (%s #%s) : %s' % (lk.name, eid_int(el.Id), e))
    return items


def _collect_solids(geom, out):
    if geom is None:
        return
    for g in geom:
        if isinstance(g, DB.Solid):
            if g.Volume > EPS_VOL and g.Faces.Size > 0:
                out.append(g)
        elif isinstance(g, DB.GeometryInstance):
            # familles imbriquees : la geometrie d'instance est deja dans le repere du document
            _collect_solids(g.GetInstanceGeometry(), out)
        elif isinstance(g, DB.GeometryElement):
            _collect_solids(g, out)


def _solid_aabb(s):
    return _aabb_bbox(s.GetBoundingBox(), None)


def get_solids(it, opt, log, stats):
    if it.solids is not None:
        return it.solids
    it.solids = []
    try:
        raw = []
        _collect_solids(it.el.get_Geometry(opt), raw)
        T = it.link.transform
        for s in raw:
            try:
                sh = s if (T is None or T.IsIdentity) else DB.SolidUtils.CreateTransformed(s, T)
                it.solids.append((sh, _solid_aabb(sh)))
            except Exception as e:
                stats['erreurs_geometrie'] += 1
                log(u'Solide non transformable (%s #%s) : %s' % (it.link.name, it.eid, e))
    except Exception as e:
        stats['erreurs_geometrie'] += 1
        log(u'Géométrie illisible (%s #%s) : %s' % (it.link.name, it.eid, e))
    return it.solids


class SpatialGrid(object):
    """Grille spatiale (hachage) : evite le test naif O(n*m) des boites."""
    MAX_CELLS = 4000

    def __init__(self, cell):
        self.c = float(cell)
        self.cells = {}
        self.big = []

    def _rng(self, bb):
        c = self.c
        return (int(math.floor(bb[0] / c)), int(math.floor(bb[1] / c)), int(math.floor(bb[2] / c)),
                int(math.floor(bb[3] / c)), int(math.floor(bb[4] / c)), int(math.floor(bb[5] / c)))

    @staticmethod
    def _count(r):
        return (r[3] - r[0] + 1) * (r[4] - r[1] + 1) * (r[5] - r[2] + 1)

    def insert(self, idx, bb):
        r = self._rng(bb)
        if self._count(r) > self.MAX_CELLS:
            self.big.append(idx)
            return
        for i in range(r[0], r[3] + 1):
            for j in range(r[1], r[4] + 1):
                for k in range(r[2], r[5] + 1):
                    self.cells.setdefault((i, j, k), []).append(idx)

    def query(self, bb):
        r = self._rng(bb)
        out = set(self.big)
        if self._count(r) > len(self.cells):
            for key, lst in self.cells.items():
                if r[0] <= key[0] <= r[3] and r[1] <= key[1] <= r[4] and r[2] <= key[2] <= r[5]:
                    out.update(lst)
            return out
        for i in range(r[0], r[3] + 1):
            for j in range(r[1], r[4] + 1):
                for k in range(r[2], r[5] + 1):
                    lst = self.cells.get((i, j, k))
                    if lst:
                        out.update(lst)
        return out


def _cell_size(items):
    dims = sorted(max(b[3] - b[0], b[4] - b[1], b[5] - b[2]) for b in (it.bb for it in items))
    if not dims:
        return 10.0
    med = dims[len(dims) // 2]
    return min(max(med, 1.5), 33.0)


def _fallback_intersects(sa_host, b):
    """Si le booleen echoue : ElementIntersectsSolidFilter dans le document de B."""
    T = b.link.transform
    s = sa_host if (T is None or T.IsIdentity) else DB.SolidUtils.CreateTransformed(sa_host, T.Inverse)
    ids = List[DB.ElementId]()
    ids.Add(b.el.Id)
    f = DB.ElementIntersectsSolidFilter(s)
    return DB.FilteredElementCollector(b.link.doc, ids).WherePasses(f).GetElementCount() > 0


def _clash_pair(a, b, opt, tol_ft, vmin_ft3, log, stats):
    sa_list = get_solids(a, opt, log, stats)
    sb_list = get_solids(b, opt, log, stats)
    if not sa_list or not sb_list:
        stats['sans_solide'] += 1
        return None
    vol = cx = cy = cz = pen = 0.0
    approx = None
    for sa, abb in sa_list:
        for sb, bbb in sb_list:
            if not _overlap(abb, bbb):
                continue
            try:
                r = DB.BooleanOperationsUtils.ExecuteBooleanOperation(
                    sa, sb, DB.BooleanOperationsType.Intersect)
            except Exception:
                stats['echecs_booleens'] += 1
                try:
                    if approx is None and _fallback_intersects(sa, b):
                        approx = ((max(abb[0], bbb[0]) + min(abb[3], bbb[3])) / 2.0,
                                  (max(abb[1], bbb[1]) + min(abb[4], bbb[4])) / 2.0,
                                  (max(abb[2], bbb[2]) + min(abb[5], bbb[5])) / 2.0)
                except Exception as e:
                    log(u'Échec booléen + filtre (%s #%s / %s #%s) : %s'
                        % (a.link.name, a.eid, b.link.name, b.eid, e))
                continue
            if r is None:
                continue
            v = r.Volume
            if v <= EPS_VOL:
                continue
            rb = _solid_aabb(r)
            try:
                c = r.ComputeCentroid()
                px, py, pz = c.X, c.Y, c.Z
            except Exception:
                px, py, pz = (rb[0] + rb[3]) / 2.0, (rb[1] + rb[4]) / 2.0, (rb[2] + rb[5]) / 2.0
            vol += v
            cx += px * v
            cy += py * v
            cz += pz * v
            pen = max(pen, min(rb[3] - rb[0], rb[4] - rb[1], rb[5] - rb[2]))
    if vol > EPS_VOL:
        if vol < vmin_ft3 or pen < tol_ft:
            stats['sous_seuil'] += 1
            return None
        return {'pt': (cx / vol, cy / vol, cz / vol), 'vol': vol, 'pen': pen, 'methode': u'booléen'}
    if approx is not None:
        return {'pt': approx, 'vol': None, 'pen': None, 'methode': u'filtre (booléen en échec)'}
    return None


_LEVEL_BIPS = ['FAMILY_LEVEL_PARAM', 'INSTANCE_REFERENCE_LEVEL_PARAM', 'RBS_START_LEVEL_PARAM',
               'SCHEDULE_LEVEL_PARAM', 'WALL_BASE_CONSTRAINT', 'LEVEL_PARAM',
               'STAIRS_BASE_LEVEL_PARAM', 'ROOF_BASE_LEVEL_PARAM', 'FAMILY_BASE_LEVEL_PARAM']


def element_level_name(el, d):
    inv = DB.ElementId.InvalidElementId
    lid = inv
    try:
        lid = el.LevelId
    except Exception:
        pass
    if lid == inv:
        try:
            lid = el.ReferenceLevel.Id  # MEPCurve
        except Exception:
            lid = inv
    if lid == inv:
        for n in _LEVEL_BIPS:
            bip = getattr(DB.BuiltInParameter, n, None)
            if bip is None:
                continue
            p = el.get_Parameter(bip)
            if p is not None and p.StorageType == DB.StorageType.ElementId:
                lid = p.AsElementId()
                if lid != inv:
                    break
    lv = d.GetElement(lid) if lid != inv else None
    return elem_name(lv) if lv is not None else u''


def root_element(el, d):
    """Element 'racine' : famille parente (imbriquee partagee), mur empile, mur-rideau."""
    cur = el
    for _ in range(10):
        nxt = None
        try:
            if isinstance(cur, (DB.Panel, DB.Mullion)):
                nxt = cur.Host
            elif isinstance(cur, DB.FamilyInstance) and cur.SuperComponent is not None:
                nxt = cur.SuperComponent
            elif isinstance(cur, DB.Wall) and cur.IsStackedWallMember:
                nxt = d.GetElement(cur.StackedWallOwnerId)
        except Exception:
            nxt = None
        if nxt is None:
            break
        cur = nxt
    return cur


def type_names(el, d):
    t = d.GetElement(el.GetTypeId())
    if t is None:
        return u'', elem_name(el)
    fam = u''
    try:
        fam = t.FamilyName
    except Exception:
        pass
    return fam or u'', elem_name(t)


def host_levels(doc):
    lv = [(l.ProjectElevation, elem_name(l)) for l in DB.FilteredElementCollector(doc).OfClass(DB.Level)]
    lv.sort(key=lambda t: t[0])
    return lv


def level_for_z(levels, z):
    """Niveau de la maquette active le plus proche EN DESSOUS de z (tolerance 3 mm)."""
    best = None
    for elev, name in levels:
        if elev <= z + 0.01:
            best = name
        else:
            break
    if best is None and levels:
        return u'Sous ' + levels[0][1]
    return best or u''


def _side_info(it):
    el, lk, d = it.el, it.link, it.link.doc
    cat = el.Category
    ci = eid_int(cat.Id) if cat is not None else 0
    fam, typ = type_names(el, d)
    root = root_element(el, d)
    return {
        'lien': lk.name, 'lien_label': lk.label, 'lien_uid': lk.inst_uid, 'hote': lk.is_host,
        'elem_id': it.eid, 'uid': el.UniqueId, 'cle': it.skey,
        'categorie': cat.Name if cat is not None else u'', 'cat_id': ci, 'bic': bic_name_from_int(ci),
        'famille': fam, 'type': typ, 'discipline': lk.discipline, 'projeteur': lk.projeteur,
        'niveau_elem': element_level_name(el, d),
        'racine': side_key(lk, root),
    }


def new_stats():
    return dict.fromkeys(['elements_A', 'elements_B', 'paires_boites', 'clashs', 'sous_seuil',
                          'sans_solide', 'echecs_booleens', 'erreurs_geometrie',
                          'sous_projet_ferme', 'exclus_sous_projet'], 0)


def detect(doc, items_a, items_b, cfg, log, stats, progress=None):
    """Detection : grille spatiale sur B, boites, puis intersection reelle des solides.
    progress(i, n) -> False pour annuler. Retourne la liste des clashs (sans statut)."""
    tol_ft = float(cfg.get('tolerance_mm', 0)) / FT_MM
    vmin_ft3 = float(cfg.get('volume_min_cm3', 0)) / FT3_CM3
    stats['elements_A'], stats['elements_B'] = len(items_a), len(items_b)
    grid = SpatialGrid(_cell_size(items_b))
    for i, it in enumerate(items_b):
        grid.insert(i, it.bb)
    opt = DB.Options()
    opt.DetailLevel = DB.ViewDetailLevel.Fine
    opt.IncludeNonVisibleObjects = False
    opt.ComputeReferences = False
    levels = host_levels(doc)
    seen = set()
    out = []
    n = len(items_a)
    for ia, a in enumerate(items_a):
        if progress is not None and ia % 10 == 0 and not progress(ia, n):
            stats['annule'] = True
            return out
        for ib in grid.query(a.bb):
            b = items_b[ib]
            if a.skey == b.skey or not _overlap(a.bb, b.bb):
                continue
            pk = pair_key(a.skey, b.skey)
            if pk in seen:
                continue
            seen.add(pk)
            stats['paires_boites'] += 1
            try:
                res = _clash_pair(a, b, opt, tol_ft, vmin_ft3, log, stats)
            except Exception as e:
                stats['erreurs_geometrie'] += 1
                log(u'Paire ignorée (%s #%s / %s #%s) : %s' % (a.link.name, a.eid, b.link.name, b.eid, e))
                continue
            if res is None:
                continue
            pt = res['pt']
            out.append({
                'cle': pk, 'A': _side_info(a), 'B': _side_info(b),
                'point': [round(pt[0], 4), round(pt[1], 4), round(pt[2], 4)],
                'volume_cm3': round(res['vol'] * FT3_CM3, 1) if res['vol'] is not None else None,
                'penetration_mm': round(res['pen'] * FT_MM, 1) if res['pen'] is not None else None,
                'methode': res['methode'],
                'niveau': level_for_z(levels, pt[2]),
            })
    stats['clashs'] = len(out)
    if progress is not None:
        progress(n, n)
    return out


# --------------------------------------------------------------------------
# 5. RESULTATS
# --------------------------------------------------------------------------
def empty_results():
    return {'version': 1, 'next_id': 1, 'runs': [], 'clashs': [], 'derniere_selection': {}}


def load_results(path):
    data = read_json(path, None)
    if not data:
        return empty_results()
    for k, v in empty_results().items():
        data.setdefault(k, v)
    return data


def save_results(path, data):
    write_json(path, data, sort_keys=True)


def _hist(c, txt, user=u''):
    c.setdefault('historique', []).append({'date': now_str(), 'par': user, 'action': txt})


def merge_results(data, new_clashes, tested_a, tested_b, missing_keys, run_info, user=u''):
    """Rapproche les nouveaux clashs des anciens (cle = UniqueId A + UniqueId B, sans ordre).
    tested_a/tested_b : cles des elements reellement testes de chaque cote.
    missing_keys : cles d'elements supprimes de leur modele (=> clash resolu).
    Ne supprime jamais rien : les disparus passent a l'etat 'Résolu'."""
    now = now_str()
    by_key = dict((c['cle'], c) for c in data['clashs'])
    found = set()
    cnt = {'nouveaux': 0, 'toujours_actifs': 0, 'resolus': 0, 'reapparus': 0}
    for nc in new_clashes:
        k = nc['cle']
        if k in found:
            continue
        found.add(k)
        oc = by_key.get(k)
        if oc is None:
            nc['id'] = data['next_id']
            data['next_id'] += 1
            nc.update({'statut': u'Nouveau', 'etat': u'Nouveau', 'assigne': u'', 'commentaire': u'',
                       'date_detection': now, 'date_maj': now, 'vue_figee': u'', 'image': u''})
            _hist(nc, u'Détecté', user)
            data['clashs'].append(nc)
            by_key[k] = nc
            cnt['nouveaux'] += 1
            continue
        if oc['A']['cle'] != nc['A']['cle']:      # orientation inversee : on garde l'ancienne
            nc['A'], nc['B'] = nc['B'], nc['A']
        for f in ('A', 'B', 'point', 'volume_cm3', 'penetration_mm', 'methode', 'niveau'):
            oc[f] = nc[f]
        oc['date_maj'] = now
        if oc.get('etat') == u'Résolu' or oc.get('statut') == u'Résolu':
            cnt['reapparus'] += 1
            _hist(oc, u'Réapparu', user)
            if oc.get('statut') == u'Résolu':
                oc['statut'] = u'Actif'
        elif oc.get('statut') == u'Nouveau':
            oc['statut'] = u'Actif'
        oc['etat'] = u'Toujours actif'
        cnt['toujours_actifs'] += 1
    for oc in data['clashs']:
        k = oc['cle']
        if k in found or oc.get('etat') == u'Résolu':
            continue
        ka, kb = oc['A']['cle'], oc['B']['cle']
        tested = (ka in tested_a and kb in tested_b) or (ka in tested_b and kb in tested_a)
        if not tested and not (ka in missing_keys or kb in missing_keys):
            continue                      # hors perimetre (lien, categorie, sous-projet, vue...)
        oc['etat'] = u'Résolu'
        oc['date_maj'] = now
        if oc.get('statut') in (u'Nouveau', u'Actif'):
            oc['statut'] = u'Résolu'
        _hist(oc, u'Résolu (disparu)' if tested else u'Résolu (élément supprimé)', user)
        cnt['resolus'] += 1
    run_info = dict(run_info)
    run_info.update(cnt)
    run_info['date'] = now
    run_info['par'] = user
    data['runs'].append(run_info)
    return cnt


def missing_element_keys(data, links):
    """Cles des elements d'anciens clashs supprimes de leur modele (lien charge et teste)."""
    by_uid = dict((l.inst_uid, l) for l in links if l.doc is not None)
    out = set()
    for c in data['clashs']:
        if c.get('etat') == u'Résolu':
            continue
        for s in ('A', 'B'):
            side = c[s]
            lk = by_uid.get(side.get('lien_uid'))
            if lk is not None:
                try:
                    if lk.doc.GetElement(side['uid']) is None:
                        out.add(side['cle'])
                except Exception:
                    pass
    return out


def pair_label(c):
    return u'%s vs %s' % tuple(sorted([c['A'].get('discipline', u'?'), c['B'].get('discipline', u'?')]))


def set_statut(c, statut, user):
    old = c.get('statut', u'')
    if old != statut:
        c['statut'] = statut
        _hist(c, u'Statut : %s -> %s' % (old, statut), user)


def set_assigne(c, nom, user):
    old = c.get('assigne', u'')
    if old != nom:
        c['assigne'] = nom
        _hist(c, u'Assigné : %s -> %s' % (old or u'-', nom or u'-'), user)


def add_comment(c, txt, user):
    line = u'[%s %s] %s' % (now_str(), user, txt)
    c['commentaire'] = (c.get('commentaire') + u' | ' + line) if c.get('commentaire') else line
    _hist(c, u'Commentaire : ' + txt, user)


# --------------------------------------------------------------------------
# 6. GROUPES DE CLASHS (DOUBLONS)
# --------------------------------------------------------------------------
def compute_groups(clashes, rules, dist_m):
    """Union-find. Retourne {id_clash: id_groupe} ; id_groupe = plus petit id du groupe.
    a) meme element contre plusieurs elements de meme categorie/type sur le meme niveau
    b) meme couple de types a moins de dist_m (chainage)
    c) meme element racine (familles imbriquees, murs empiles, murs-rideaux)."""
    parent = dict((c['id'], c['id']) for c in clashes)

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(x, y):
        rx, ry = find(x), find(y)
        if rx != ry:
            if rx < ry:
                parent[ry] = rx
            else:
                parent[rx] = ry

    def by_keys(keyfun):
        first = {}
        for c in clashes:
            for k in keyfun(c):
                if k in first:
                    union(first[k], c['id'])
                else:
                    first[k] = c['id']

    if rules.get('c_multi_solides', True):
        by_keys(lambda c: [tuple(sorted([c['A'].get('racine', c['A']['cle']),
                                         c['B'].get('racine', c['B']['cle'])]))])
    if rules.get('a_meme_element', True):
        def ka(c):
            A, B, n = c['A'], c['B'], c.get('niveau', u'')
            return [('a', A['cle'], B['cat_id'], B['famille'], B['type'], n),
                    ('a', B['cle'], A['cat_id'], A['famille'], A['type'], n)]
        by_keys(ka)
    if rules.get('b_cluster_types', True) and dist_m > 0:
        d = float(dist_m) / FT_M
        cells = {}
        for c in clashes:
            tc = tuple(sorted([u'%s:%s' % (c['A']['famille'], c['A']['type']),
                               u'%s:%s' % (c['B']['famille'], c['B']['type'])]))
            p = c['point']
            ci = (int(math.floor(p[0] / d)), int(math.floor(p[1] / d)), int(math.floor(p[2] / d)))
            for dx in (-1, 0, 1):
                for dy in (-1, 0, 1):
                    for dz in (-1, 0, 1):
                        for o in cells.get((tc, ci[0] + dx, ci[1] + dy, ci[2] + dz), []):
                            q = o['point']
                            if (p[0] - q[0]) ** 2 + (p[1] - q[1]) ** 2 + (p[2] - q[2]) ** 2 <= d * d:
                                union(o['id'], c['id'])
            cells.setdefault((tc, ci[0], ci[1], ci[2]), []).append(c)
    return dict((cid, find(cid)) for cid in parent)


def group_labels(clashes, groups):
    """{id_groupe: libelle} pour les groupes de plus d'un clash."""
    members = {}
    for c in clashes:
        members.setdefault(groups[c['id']], []).append(c)
    out = {}
    for gid, lst in members.items():
        if len(lst) < 2:
            continue
        c0 = min(lst, key=lambda c: c['id'])
        niv = set(c.get('niveau', u'') for c in lst)
        out[gid] = u'G%05d | %s | %s x %s | %s | %d clashs' % (
            gid, pair_label(c0), c0['A']['categorie'], c0['B']['categorie'],
            niv.pop() if len(niv) == 1 else u'multi-niveaux', len(lst))
    return out


# --------------------------------------------------------------------------
# 7. VUES
# --------------------------------------------------------------------------
def _vft_3d(doc):
    for v in DB.FilteredElementCollector(doc).OfClass(DB.ViewFamilyType):
        if v.ViewFamily == DB.ViewFamily.ThreeDimensional:
            return v
    return None


def find_3d(doc, name):
    for v in DB.FilteredElementCollector(doc).OfClass(DB.View3D):
        if not v.IsTemplate and elem_name(v) == name:
            return v
    return None


def get_or_create_3d(doc, name):
    """A appeler dans une transaction."""
    v = find_3d(doc, name)
    if v is None:
        vft = _vft_3d(doc)
        if vft is None:
            raise Exception(u'Aucun type de vue 3D dans la maquette.')
        v = DB.View3D.CreateIsometric(doc, vft.Id)
        v.Name = name
    return v


def _box(pt, m):
    bb = DB.BoundingBoxXYZ()
    bb.Min = DB.XYZ(pt.X - m, pt.Y - m, pt.Z - m)
    bb.Max = DB.XYZ(pt.X + m, pt.Y + m, pt.Z + m)
    return bb


def configure_view(v, pt, m):
    """Boite de coupe autour du point, orientation isometrique sur le point. Dans une transaction."""
    if v.ViewTemplateId != DB.ElementId.InvalidElementId:
        v.ViewTemplateId = DB.ElementId.InvalidElementId
    v.IsSectionBoxActive = True
    v.SetSectionBox(_box(pt, m))
    for attr, val in (('DetailLevel', DB.ViewDetailLevel.Fine),
                      ('DisplayStyle', DB.DisplayStyle.ShadingWithEdges)):
        try:
            setattr(v, attr, val)
        except Exception:
            pass
    if not v.IsLocked:
        fwd = DB.XYZ(1, 1, -1).Normalize()
        eye = pt.Subtract(fwd.Multiply(m * 4.0))
        up = DB.XYZ.BasisZ.Subtract(fwd.Multiply(fwd.DotProduct(DB.XYZ.BasisZ))).Normalize()
        v.SetOrientation(DB.ViewOrientation3D(eye, up, fwd))


def _resolve_side(doc, side):
    """(element, instance_de_lien_ou_None) ; element None si introuvable."""
    if side.get('lien_uid') == HOST_UID:
        return doc.GetElement(side['uid']), None
    inst = doc.GetElement(side.get('lien_uid', u''))
    if not isinstance(inst, DB.RevitLinkInstance):
        return None, None
    ldoc = inst.GetLinkDocument()
    if ldoc is None:
        return None, inst
    return ldoc.GetElement(side['uid']), inst


def select_clash(uidoc, c):
    """Selection des 2 elements (liens compris via Selection.SetReferences, Revit 2023+)."""
    doc = uidoc.Document
    refs = List[DB.Reference]()
    host_ids = List[DB.ElementId]()
    for s in ('A', 'B'):
        el, inst = _resolve_side(doc, c[s])
        if el is None:
            continue
        if inst is None:
            host_ids.Add(el.Id)
            refs.Add(DB.Reference(el))
        else:
            refs.Add(DB.Reference(el).CreateLinkReference(inst))
    if refs.Count == 0:
        return u'Éléments introuvables (lien déchargé ou élément supprimé).'
    try:
        uidoc.Selection.SetReferences(refs)
        return u'Éléments sélectionnés.'
    except AttributeError:
        if host_ids.Count:
            uidoc.Selection.SetElementIds(host_ids)
        return u'Sélection des éléments liés indisponible (Revit < 2023) : boîte de coupe seule.'
    except Exception as e:
        return u'Sélection impossible (%s) : boîte de coupe seule.' % e


def _tx(doc, name, fn):
    t = DB.Transaction(doc, name)
    t.Start()
    try:
        r = fn()
        t.Commit()
        return r
    except Exception:
        if t.HasStarted() and not t.HasEnded():
            t.RollBack()
        raise


def _activate_and_zoom(uidoc, v, pt, m):
    if uidoc.ActiveView.Id != v.Id:
        uidoc.ActiveView = v
    for uv in uidoc.GetOpenUIViews():
        if uv.ViewId == v.Id:
            uv.ZoomAndCenterRectangle(DB.XYZ(pt.X - m, pt.Y - m, pt.Z - m),
                                      DB.XYZ(pt.X + m, pt.Y + m, pt.Z + m))


def _isolate_categories(v, c):
    ids = List[DB.ElementId]()
    for s in ('A', 'B'):
        b = bic_from_name(c[s].get('bic', ''))
        if b is not None:
            eid = DB.ElementId(b)
            if not ids.Contains(eid):
                ids.Add(eid)
    if v.IsInTemporaryViewMode(DB.TemporaryViewMode.TemporaryHideIsolate):
        v.DisableTemporaryViewMode(DB.TemporaryViewMode.TemporaryHideIsolate)
    if ids.Count:
        v.IsolateCategoriesTemporary(ids)


def show_clash(uidoc, c, marge_m, isoler=True):
    """Met a jour CLASH_VIEWER : boite autour du clash, orientation, zoom, isolement, selection."""
    doc = uidoc.Document
    pt = DB.XYZ(*c['point'])
    m = float(marge_m) / FT_M

    def work():
        v = get_or_create_3d(doc, VIEWER_NAME)
        configure_view(v, pt, m)
        if isoler:
            _isolate_categories(v, c)
        elif v.IsInTemporaryViewMode(DB.TemporaryViewMode.TemporaryHideIsolate):
            v.DisableTemporaryViewMode(DB.TemporaryViewMode.TemporaryHideIsolate)
        return v
    v = _tx(doc, u'Clash - afficher le clash', work)
    _activate_and_zoom(uidoc, v, pt, m)
    msg = select_clash(uidoc, c)
    if isoler:
        msg += u' Catégories des 2 éléments isolées dans la boîte.'
    return msg


def _viewer(uidoc):
    v = uidoc.ActiveView
    if isinstance(v, DB.View3D) and not v.IsTemplate:
        return v
    return find_3d(uidoc.Document, VIEWER_NAME)


def show_surroundings(uidoc):
    """Annule l'isolement temporaire : tout ce qui est dans la boite redevient visible."""
    v = _viewer(uidoc)
    if v is None:
        return u'Aucune vue 3D active.'

    def work():
        if v.IsInTemporaryViewMode(DB.TemporaryViewMode.TemporaryHideIsolate):
            v.DisableTemporaryViewMode(DB.TemporaryViewMode.TemporaryHideIsolate)
    _tx(uidoc.Document, u'Clash - entourage', work)
    return u'Entourage affiché (boîte de coupe conservée).'


def show_all(uidoc):
    """Retire la boite de coupe et l'isolement : toute la maquette."""
    v = _viewer(uidoc)
    if v is None:
        return u'Aucune vue 3D active.'

    def work():
        if v.IsInTemporaryViewMode(DB.TemporaryViewMode.TemporaryHideIsolate):
            v.DisableTemporaryViewMode(DB.TemporaryViewMode.TemporaryHideIsolate)
        v.IsSectionBoxActive = False
    _tx(uidoc.Document, u'Clash - tout afficher', work)
    for uv in uidoc.GetOpenUIViews():
        if uv.ViewId == v.Id:
            uv.ZoomToFit()
    return u'Boîte de coupe retirée, tout est affiché.'


def frozen_view_name(c):
    return u'CLASH_%05d' % c['id']


def freeze_clash(uidoc, c, marge_m, png_folder=None):
    """Cree/maj la vue 3D CLASH_<id> ; export PNG optionnel. Retourne (vue, png, message)."""
    doc = uidoc.Document
    pt = DB.XYZ(*c['point'])
    m = float(marge_m) / FT_M
    name = frozen_view_name(c)

    def work():
        v = get_or_create_3d(doc, name)
        configure_view(v, pt, m)
        return v
    v = _tx(doc, u'Clash - figer ' + name, work)
    png = u''
    msg = u'Vue %s créée.' % name
    if png_folder:
        try:
            png = export_png(doc, v, png_folder, name)
            msg += u' Image : %s' % png
        except Exception as e:
            msg += u' Export PNG impossible : %s' % e
    return name, png, msg


def export_png(doc, v, folder, name):
    if not os.path.isdir(folder):
        os.makedirs(folder)
    before = set(os.listdir(folder))
    o = DB.ImageExportOptions()
    o.ExportRange = DB.ExportRange.SetOfViews
    ids = List[DB.ElementId]()
    ids.Add(v.Id)
    o.SetViewsAndSheets(ids)
    o.FilePath = os.path.join(folder, name)
    o.HLRandWFViewsFileType = DB.ImageFileType.PNG
    o.ShadowViewsFileType = DB.ImageFileType.PNG
    o.ImageResolution = DB.ImageResolution.DPI_150
    o.ZoomType = DB.ZoomFitType.FitToPage
    o.FitDirection = DB.FitDirectionType.Horizontal
    o.PixelSize = 1600
    doc.ExportImage(o)
    new = [f for f in os.listdir(folder) if f not in before and f.lower().endswith('.png')]
    target = os.path.join(folder, name + '.png')
    if new:
        src = os.path.join(folder, new[0])
        if os.path.abspath(src) != os.path.abspath(target):
            if os.path.exists(target):
                os.remove(target)
            os.rename(src, target)
    return target


# --------------------------------------------------------------------------
# 8. NETTOYAGE (CREATION DE LA MAQUETTE D'ASSEMBLAGE)
# --------------------------------------------------------------------------
class SwallowFailures(DB.IFailuresPreprocessor):
    """Supprime les avertissements, applique la resolution par defaut des erreurs."""

    def __init__(self):
        self.calls = 0

    def PreprocessFailures(self, fa):
        self.calls += 1
        resolved = False
        for f in list(fa.GetFailureMessages()):
            if f.GetSeverity() == DB.FailureSeverity.Warning:
                fa.DeleteWarning(f)
            elif f.HasResolutions() and self.calls < 4:
                try:
                    fa.ResolveFailure(f)
                    resolved = True
                except Exception:
                    pass
        if resolved:
            return DB.FailureProcessingResult.ProceedWithCommit
        return DB.FailureProcessingResult.Continue


def delete_ids(doc, ids, log, chunk=1000, progress=None):
    """Suppression par lots ; un lot qui echoue est coupe en deux (recherche du fautif)."""
    fails = [0]

    def rec(batch):
        batch = [i for i in batch if doc.GetElement(i) is not None]
        if not batch:
            return 0
        t = DB.Transaction(doc, u'Clash - nettoyage')
        t.Start()
        fho = t.GetFailureHandlingOptions()
        fho.SetFailuresPreprocessor(SwallowFailures())
        fho.SetClearAfterRollback(True)
        t.SetFailureHandlingOptions(fho)
        ok = False
        err = u''
        try:
            doc.Delete(List[DB.ElementId](batch))
            ok = t.Commit() == DB.TransactionStatus.Committed
        except Exception as e:
            err = TEXT(e)
        finally:
            if t.HasStarted() and not t.HasEnded():
                t.RollBack()
        if ok:
            return len(batch)
        if len(batch) == 1:
            fails[0] += 1
            if fails[0] <= 50:
                log(u'Suppression impossible #%s %s' % (eid_int(batch[0]), err))
            return 0
        mid = len(batch) // 2
        return rec(batch[:mid]) + rec(batch[mid:])

    ids = list(ids)
    total = 0
    for k in range(0, len(ids), chunk):
        total += rec(ids[k:k + chunk])
        if progress is not None:
            progress(min(k + chunk, len(ids)), len(ids))
    if fails[0]:
        log(u'%d élément(s) non supprimé(s)' % fails[0])
    return total


def geo_summary(doc):
    """Resume du geo-referencement, pour verifier avant/apres."""
    out = OrderedDict()
    try:
        loc = doc.ActiveProjectLocation
        pp = loc.GetProjectPosition(DB.XYZ.Zero)
        out[u'Emplacement actif'] = elem_name(loc)
        out[u'Est/Ouest (m)'] = round(pp.EastWest * FT_M, 4)
        out[u'Nord/Sud (m)'] = round(pp.NorthSouth * FT_M, 4)
        out[u'Élévation (m)'] = round(pp.Elevation * FT_M, 4)
        out[u'Angle nord géographique (°)'] = round(math.degrees(pp.Angle), 6)
    except Exception as e:
        out[u'Coordonnées partagées'] = u'illisibles : %s' % e
    try:
        sl = doc.SiteLocation
        out[u'Latitude (°)'] = round(math.degrees(sl.Latitude), 6)
        out[u'Longitude (°)'] = round(math.degrees(sl.Longitude), 6)
        out[u'Lieu'] = sl.PlaceName
    except Exception:
        pass
    for label, getter in ((u'Point de base projet', 'GetProjectBasePoint'),
                          (u"Point d'arpentage", 'GetSurveyPoint')):
        try:
            bp = getattr(DB.BasePoint, getter)(doc)
            p, sp = bp.Position, bp.SharedPosition
            out[label + u' interne (m)'] = u'%.3f ; %.3f ; %.3f' % (p.X * FT_M, p.Y * FT_M, p.Z * FT_M)
            out[label + u' partagé (m)'] = u'%.3f ; %.3f ; %.3f' % (sp.X * FT_M, sp.Y * FT_M, sp.Z * FT_M)
        except Exception:
            pass
    out[u'Niveaux'] = DB.FilteredElementCollector(doc).OfClass(DB.Level).GetElementCount()
    out[u'Quadrillages'] = DB.FilteredElementCollector(doc).OfClass(DB.Grid).GetElementCount()
    return out
