# -*- coding: utf-8 -*-
"""Clash - fenetres WPF partagees (detection + catalogue). IronPython 2.7, sans dependance."""
from __future__ import division
import os
import io

import clr
clr.AddReference('PresentationFramework')
clr.AddReference('PresentationCore')
clr.AddReference('WindowsBase')
clr.AddReference('System.Data')
import System
from System.Windows import Thickness, Visibility
from System.Windows.Controls import CheckBox, TextBlock, Expander, StackPanel, DataGridTextColumn
from System.Windows.Data import Binding, CollectionViewSource, PropertyGroupDescription
from System.Windows.Markup import XamlReader
from System.Windows.Interop import WindowInteropHelper
from System.Data import DataTable
from Autodesk.Revit import DB
from Autodesk.Revit.UI import IExternalEventHandler, ExternalEvent

import clashlib as cl


def load_window(xaml, uiapp=None):
    win = XamlReader.Parse(xaml)
    if uiapp is not None:
        try:
            WindowInteropHelper(win).Owner = uiapp.MainWindowHandle
        except Exception:
            pass
    return win


def _txt_cb(label, checked=False, enabled=True, tag=None):
    """CheckBox avec TextBlock (evite que '_' soit pris pour un raccourci clavier)."""
    cb = CheckBox()
    tb = TextBlock()
    tb.Text = label
    cb.Content = tb
    cb.IsChecked = checked
    cb.IsEnabled = enabled
    cb.Margin = Thickness(2, 1, 2, 1)
    cb.Tag = tag
    return cb


def _float(txt, default):
    try:
        return float(TEXTF(txt).replace(',', '.'))
    except Exception:
        return default


def TEXTF(x):
    return cl.TEXT(x if x is not None else u'')


# ==========================================================================
# FENETRE DE DETECTION
# ==========================================================================
DETECT_XAML = u'''
<Window xmlns="http://schemas.microsoft.com/winfx/2006/xaml/presentation"
        xmlns:x="http://schemas.microsoft.com/winfx/2006/xaml"
        Title="Clash - Détection" Width="1100" Height="900" WindowStartupLocation="CenterScreen">
  <Grid Margin="8">
    <Grid.RowDefinitions>
      <RowDefinition Height="Auto"/>
      <RowDefinition Height="*"/>
      <RowDefinition Height="2*"/>
      <RowDefinition Height="1.3*"/>
      <RowDefinition Height="Auto"/>
      <RowDefinition Height="Auto"/>
    </Grid.RowDefinitions>
    <Grid.ColumnDefinitions>
      <ColumnDefinition/>
      <ColumnDefinition/>
    </Grid.ColumnDefinitions>
    <TextBlock x:Name="lblHead" Grid.ColumnSpan="2" TextWrapping="Wrap" Margin="0,0,0,6"/>
    <GroupBox Grid.Row="1" Grid.Column="0" Header="Jeu A : modèles" Margin="0,0,4,4">
      <DockPanel>
        <StackPanel x:Name="pnlScope" DockPanel.Dock="Top" Orientation="Horizontal" Margin="2">
          <TextBlock Text="Portée de ma maquette : " VerticalAlignment="Center"/>
          <ComboBox x:Name="cbScope" Width="260"/>
        </StackPanel>
        <ScrollViewer VerticalScrollBarVisibility="Auto"><StackPanel x:Name="pnlLinksA"/></ScrollViewer>
      </DockPanel>
    </GroupBox>
    <GroupBox Grid.Row="1" Grid.Column="1" Header="Jeu B : liens" Margin="4,0,0,4">
      <ScrollViewer VerticalScrollBarVisibility="Auto"><StackPanel x:Name="pnlLinksB"/></ScrollViewer>
    </GroupBox>
    <GroupBox Grid.Row="2" Grid.Column="0" Header="Jeu A : catégories" Margin="0,0,4,4">
      <DockPanel>
        <StackPanel DockPanel.Dock="Top" Orientation="Horizontal">
          <Button x:Name="btnAllA" Content="Tout" Width="60" Margin="2"/>
          <Button x:Name="btnNoneA" Content="Aucun" Width="60" Margin="2"/>
        </StackPanel>
        <ScrollViewer VerticalScrollBarVisibility="Auto"><StackPanel x:Name="pnlCatsA"/></ScrollViewer>
      </DockPanel>
    </GroupBox>
    <GroupBox Grid.Row="2" Grid.Column="1" Header="Jeu B : catégories" Margin="4,0,0,4">
      <DockPanel>
        <StackPanel DockPanel.Dock="Top" Orientation="Horizontal">
          <Button x:Name="btnAllB" Content="Tout" Width="60" Margin="2"/>
          <Button x:Name="btnNoneB" Content="Aucun" Width="60" Margin="2"/>
        </StackPanel>
        <ScrollViewer VerticalScrollBarVisibility="Auto"><StackPanel x:Name="pnlCatsB"/></ScrollViewer>
      </DockPanel>
    </GroupBox>
    <GroupBox Grid.Row="3" Grid.ColumnSpan="2" Header="Sous-projets (décocher = exclu de la détection ; grisé = fermé dans le lien)" Margin="0,0,0,4">
      <ScrollViewer VerticalScrollBarVisibility="Auto"><StackPanel x:Name="pnlWs"/></ScrollViewer>
    </GroupBox>
    <WrapPanel Grid.Row="4" Grid.ColumnSpan="2" Margin="0,4">
      <TextBlock Text="Preset : " VerticalAlignment="Center"/>
      <ComboBox x:Name="cbPreset" Width="230"/>
      <Button x:Name="btnPreset" Content="Appliquer le preset" Margin="4,0" Padding="6,2"/>
      <TextBlock Text="   Tolérance (mm) : " VerticalAlignment="Center"/>
      <TextBox x:Name="txtTol" Width="50"/>
      <TextBlock Text="   Volume min (cm³) : " VerticalAlignment="Center"/>
      <TextBox x:Name="txtVol" Width="50"/>
    </WrapPanel>
    <DockPanel Grid.Row="5" Grid.ColumnSpan="2" Margin="0,4,0,0">
      <StackPanel DockPanel.Dock="Right" Orientation="Horizontal">
        <Button x:Name="btnRun" Content="Lancer la détection" Padding="12,4" Margin="4,0" IsDefault="True"/>
        <Button x:Name="btnCancel" Content="Annuler" Padding="12,4" IsCancel="True"/>
      </StackPanel>
      <TextBlock x:Name="lblInfo" Foreground="DarkRed" VerticalAlignment="Center" TextWrapping="Wrap"/>
    </DockPanel>
  </Grid>
</Window>'''

SCOPES = [u'Tout le modèle', u'Éléments visibles dans la vue active', u'Sélection courante']


class DetectionDialog(object):
    def __init__(self, uiapp, doc, cfg, links, host, last, sel_count=0):
        self.cfg = cfg
        self.links = [l for l in links]
        self.host = host
        self.last = last or {}
        self.result = None
        self.win = load_window(DETECT_XAML, uiapp)
        f = self.win.FindName
        for n in ('lblHead', 'pnlScope', 'cbScope', 'pnlLinksA', 'pnlLinksB', 'pnlCatsA', 'pnlCatsB',
                  'pnlWs', 'cbPreset', 'btnPreset', 'txtTol', 'txtVol', 'btnRun', 'btnCancel',
                  'lblInfo', 'btnAllA', 'btnNoneA', 'btnAllB', 'btnNoneB'):
            setattr(self, n, f(n))
        self.cats = cl.model_categories(doc, cfg)
        self.present = {}
        for lk in self.links + ([host] if host else []):
            if lk.doc is not None and lk.name not in self.present:
                self.present[lk.name] = cl.present_categories(lk.doc, self.cats)
        self.ws_rx = cl.compile_patterns(cfg.get('sous_projets_exclus'))
        self.ws_state = {}
        for lname, names in (self.last.get('ss_exclus') or {}).items():
            for n in names:
                self.ws_state[(lname, n)] = False
        self.link_cbs = {'A': [], 'B': []}
        self.cat_cbs = {'A': {}, 'B': {}}
        self._busy = False

        if host:
            self.lblHead.Text = (u'Mode projeteur : vos éléments (jeu A) contre les liens choisis '
                                 u'(jeu B). Astuce : sélectionnez les éléments que vous venez de '
                                 u'modéliser et choisissez la portée "Sélection courante".')
            for s in SCOPES:
                self.cbScope.Items.Add(s + (u' (%d)' % sel_count if s == SCOPES[2] else u''))
            self.cbScope.SelectedIndex = 2 if sel_count else int(self.last.get('portee', 0) or 0) % 2
            cb = _txt_cb(u'%s   —   %s   —   %s' % (host.label, host.discipline, host.projeteur or u'-'),
                         True, False, host)
            self.pnlLinksA.Children.Add(cb)
            self.link_cbs['A'].append(cb)
        else:
            self.lblHead.Text = (u'Cochez les liens du jeu A et du jeu B, puis les catégories. '
                                 u'Les catégories sont préremplies par les presets de clash_config.json.')
            self.pnlScope.Visibility = Visibility.Collapsed
        last_a, last_b = set(self.last.get('A', [])), set(self.last.get('B', []))
        sides = ('B',) if host else ('A', 'B')
        for side in sides:
            panel = self.pnlLinksA if side == 'A' else self.pnlLinksB
            last_side = last_a if side == 'A' else last_b
            for lk in self.links:
                lbl = u'%s   —   %s   —   %s   (%s)' % (lk.label, lk.discipline, lk.projeteur or u'-', lk.status)
                cb = _txt_cb(lbl, lk.doc is not None and lk.label in last_side, lk.doc is not None, lk)
                cb.Checked += self._on_links
                cb.Unchecked += self._on_links
                panel.Children.Add(cb)
                self.link_cbs[side].append(cb)

        self.cbPreset.Items.Add(u'(auto selon disciplines)')
        for p in cfg.get('presets', []):
            self.cbPreset.Items.Add(p.get('nom', u'?'))
        self.cbPreset.SelectedIndex = 0
        self.txtTol.Text = TEXTF(cfg.get('tolerance_mm', 10))
        self.txtVol.Text = TEXTF(cfg.get('volume_min_cm3', 10))

        self.btnPreset.Click += lambda s, e: self._apply_preset()
        self.btnAllA.Click += lambda s, e: self._check_all('A', True)
        self.btnNoneA.Click += lambda s, e: self._check_all('A', False)
        self.btnAllB.Click += lambda s, e: self._check_all('B', True)
        self.btnNoneB.Click += lambda s, e: self._check_all('B', False)
        self.btnRun.Click += self._on_run
        self.btnCancel.Click += lambda s, e: self.win.Close()

        self._refresh_all()
        if self.last.get('cats_A') or self.last.get('cats_B'):
            self._set_cats('A', cl.bic_ints(self.last.get('cats_A')))
            self._set_cats('B', cl.bic_ints(self.last.get('cats_B')))
        else:
            self._apply_preset()

    # --- outils -----------------------------------------------------------
    def checked_links(self, side):
        return [cb.Tag for cb in self.link_cbs[side] if cb.IsChecked]

    def _on_links(self, sender, args):
        if self._busy:
            return
        self._refresh_all()
        if self.cbPreset.SelectedIndex == 0:
            self._apply_preset()

    def _refresh_all(self):
        self._refresh_cats('A')
        self._refresh_cats('B')
        self._refresh_ws()

    def _refresh_cats(self, side):
        panel = self.pnlCatsA if side == 'A' else self.pnlCatsB
        avail = set()
        for lk in self.checked_links(side):
            avail |= self.present.get(lk.name, set())
        old = set(ci for ci, cb in self.cat_cbs[side].items() if cb.IsChecked)
        panel.Children.Clear()
        self.cat_cbs[side] = {}
        for ci, label, bicn, _cid in self.cats:
            if ci not in avail:
                continue
            cb = _txt_cb(u'%s  (%s)' % (label, bicn), ci in old, True, ci)
            panel.Children.Add(cb)
            self.cat_cbs[side][ci] = cb

    def _set_cats(self, side, ints):
        for ci, cb in self.cat_cbs[side].items():
            cb.IsChecked = ci in ints

    def _check_all(self, side, val):
        for cb in self.cat_cbs[side].values():
            cb.IsChecked = val

    def _apply_preset(self):
        da = set(l.discipline for l in self.checked_links('A'))
        db = set(l.discipline for l in self.checked_links('B'))
        i = self.cbPreset.SelectedIndex
        if i <= 0:
            ca, cb = cl.preset_categories(self.cfg, da, db)
        else:
            p = self.cfg['presets'][i - 1]
            ca, cb = p.get('categories_A', []), p.get('categories_B', [])
            d = p.get('disciplines', ['*', '*'])
            if d[0] in db and d[1] in da and d[0] not in da:
                ca, cb = cb, ca
        self._set_cats('A', cl.bic_ints(ca))
        self._set_cats('B', cl.bic_ints(cb))

    def _ws_default(self, lname, wsname):
        if (lname, wsname) in self.ws_state:
            return self.ws_state[(lname, wsname)]
        return not any(rx.search(wsname) for rx in self.ws_rx)

    def _refresh_ws(self):
        for child in list(self.pnlWs.Children):
            for cb in getattr(child, 'Tag', None) or []:
                self.ws_state[cb.Tag] = bool(cb.IsChecked)
        self.pnlWs.Children.Clear()
        seen = set()
        for lk in self.checked_links('A') + self.checked_links('B'):
            if lk.name in seen or lk.doc is None:
                continue
            seen.add(lk.name)
            wss = cl.list_worksets(lk.doc)
            if not wss:
                continue
            exp = Expander()
            exp.Header = u'%s  (%d sous-projets)' % (lk.name, len(wss))
            sp = StackPanel()
            cbs = []
            for _wid, wname, is_open in wss:
                cb = _txt_cb(wname + (u'   (fermé dans le lien)' if not is_open else u''),
                             is_open and self._ws_default(lk.name, wname), is_open, (lk.name, wname))
                sp.Children.Add(cb)
                cbs.append(cb)
            exp.Content = sp
            exp.Tag = cbs
            self.pnlWs.Children.Add(exp)

    def _excluded(self):
        """{nom_lien: set(id_sous_projet)} et {nom_lien: [noms]} pour la memoire."""
        ids, names = {}, {}
        for child in self.pnlWs.Children:
            for cb in child.Tag or []:
                self.ws_state[cb.Tag] = bool(cb.IsChecked)
        for lk in self.checked_links('A') + self.checked_links('B'):
            for wid, wname, is_open in cl.list_worksets(lk.doc):
                if is_open and not self.ws_state.get((lk.name, wname), True):
                    ids.setdefault(lk.name, set()).add(wid)
                    if wname not in names.setdefault(lk.name, []):
                        names[lk.name].append(wname)
        return ids, names

    def _on_run(self, sender, args):
        la, lb = self.checked_links('A'), self.checked_links('B')
        ca = set(ci for ci, cb in self.cat_cbs['A'].items() if cb.IsChecked)
        cb_ = set(ci for ci, cb in self.cat_cbs['B'].items() if cb.IsChecked)
        if not la or not lb:
            self.lblInfo.Text = u'Cochez au moins un modèle dans chaque jeu.'
            return
        if not ca or not cb_:
            self.lblInfo.Text = u'Cochez au moins une catégorie dans chaque jeu.'
            return
        ex_ids, ex_names = self._excluded()
        self.result = {
            'A': la, 'B': lb, 'cats_A': ca, 'cats_B': cb_, 'ws_ids': ex_ids, 'ws_names': ex_names,
            'portee': self.cbScope.SelectedIndex if self.host else 0,
            'tolerance_mm': _float(self.txtTol.Text, self.cfg.get('tolerance_mm', 10)),
            'volume_min_cm3': _float(self.txtVol.Text, self.cfg.get('volume_min_cm3', 10)),
        }
        self.win.Close()

    def show(self):
        self.win.ShowDialog()
        return self.result


def run_detection(uiapp, host_mode):
    """Fenetre + detection + fusion + sauvegarde. Retourne True si des resultats ont ete enregistres."""
    from pyrevit import forms, script
    uidoc = uiapp.ActiveUIDocument
    doc = uidoc.Document
    try:
        cfg = cl.load_config(doc)
    except cl.ConfigError as e:
        forms.alert(u'Configuration invalide :\n%s' % e, title=u'Clash')
        return False
    log = cl.journal_for(doc)
    links = cl.get_links(doc, cfg, log)
    if not [l for l in links if l.doc is not None]:
        forms.alert(u'Aucun lien Revit chargé dans cette maquette.', title=u'Clash')
        log.flush()
        return False
    host = cl.host_link(doc, cfg) if host_mode else None
    rpath = cl.results_path(doc)
    try:
        data = cl.load_results(rpath)
    except Exception as e:
        forms.alert(u'clash_results.json illisible (corrigez-le ou restaurez le .bak) :\n%s' % e,
                    title=u'Clash')
        return False
    sel_ids = list(uidoc.Selection.GetElementIds()) if host_mode else []
    dlg = DetectionDialog(uiapp, doc, cfg, links, host, data.get('derniere_selection'), len(sel_ids))
    res = dlg.show()
    if not res:
        return False
    run_cfg = dict(cfg)
    run_cfg['tolerance_mm'] = res['tolerance_mm']
    run_cfg['volume_min_cm3'] = res['volume_min_cm3']
    host_ids = sel_ids if (host_mode and res['portee'] == 2) else None
    host_view = doc.ActiveView.Id if (host_mode and res['portee'] == 1) else None

    stats = cl.new_stats()
    clashes = []
    with forms.ProgressBar(title=u'Clash : {value} / {max_value} éléments A analysés',
                           cancellable=True) as pb:
        pb.update_progress(0, 1)
        items_a = cl.collect_items(res['A'], res['cats_A'], res['ws_ids'], log, stats, host_ids, host_view)
        items_b = cl.collect_items(res['B'], res['cats_B'], res['ws_ids'], log, stats)

        def progress(i, n):
            pb.update_progress(i, max(n, 1))
            return not pb.cancelled
        clashes = cl.detect(doc, items_a, items_b, run_cfg, log, stats, progress)

    if stats.get('annule'):
        log(u'Détection annulée par l\'utilisateur : rien n\'est enregistré.')
        log.flush()
        forms.alert(u'Détection annulée : les résultats précédents sont conservés intacts.', title=u'Clash')
        return False

    user = doc.Application.Username
    tested_a = set(it.skey for it in items_a)
    tested_b = set(it.skey for it in items_b)
    missing = cl.missing_element_keys(data, links + ([host] if host else []))
    run_info = {
        'mode': u'projeteur' if host_mode else u'assemblage',
        'liens_A': [l.label for l in res['A']], 'liens_B': [l.label for l in res['B']],
        'categories_A': sorted(cl.bic_name_from_int(c) for c in res['cats_A']),
        'categories_B': sorted(cl.bic_name_from_int(c) for c in res['cats_B']),
        'sous_projets_exclus': res['ws_names'], 'portee': SCOPES[res['portee']],
        'tolerance_mm': res['tolerance_mm'], 'volume_min_cm3': res['volume_min_cm3'],
        'stats': dict((k, v) for k, v in stats.items() if k != 'annule'),
    }
    cnt = cl.merge_results(data, clashes, tested_a, tested_b, missing, run_info, user)
    data['derniere_selection'] = {
        'A': [l.label for l in res['A'] if not l.is_host], 'B': [l.label for l in res['B']],
        'cats_A': run_info['categories_A'], 'cats_B': run_info['categories_B'],
        'ss_exclus': res['ws_names'], 'portee': res['portee']}
    cl.save_results(rpath, data)
    log(u'Détection : %s' % run_info['stats'])
    log.flush()

    out = script.get_output()
    out.print_md(u'## Clash - détection terminée')
    out.print_md(u'Résultats : `%s`' % rpath)
    rows = [[u'Éléments A / B testés', u'%d / %d' % (stats['elements_A'], stats['elements_B'])],
            [u'Paires dont les boîtes se touchent', stats['paires_boites']],
            [u'Clashs trouvés', stats['clashs']],
            [u'Nouveaux', cnt['nouveaux']], [u'Toujours actifs', cnt['toujours_actifs']],
            [u'Résolus (disparus)', cnt['resolus']], [u'Réapparus', cnt['reapparus']],
            [u'Sous le seuil (tolérance / volume)', stats['sous_seuil']],
            [u'Échecs booléens (filtre de secours utilisé)', stats['echecs_booleens']],
            [u'Erreurs de géométrie (voir clash_log.txt)', stats['erreurs_geometrie']],
            [u'Éléments exclus (sous-projets décochés)', stats['exclus_sous_projet']],
            [u'Éléments ignorés (sous-projets fermés)', stats['sous_projet_ferme']]]
    out.print_table(table_data=rows, columns=[u'Indicateur', u'Valeur'])
    closed = [l for l in res['A'] + res['B'] if l.closed_ws]
    if closed:
        out.print_md(u'**Attention** : sous-projets fermés, non testés et jamais marqués résolus : '
                     + u' ; '.join(u'%s (%s)' % (l.name, u', '.join(l.closed_ws)) for l in closed))
    return True


# ==========================================================================
# CATALOGUE (FENETRE NON MODALE)
# ==========================================================================
class RevitAction(IExternalEventHandler):
    """Execute une fonction dans le contexte API de Revit (fenetre non modale)."""

    def __init__(self):
        self.action = None
        self.on_error = None

    def Execute(self, uiapp):
        act, self.action = self.action, None
        if act is None:
            return
        try:
            act(uiapp)
        except Exception as e:
            if self.on_error:
                self.on_error(e)

    def GetName(self):
        return 'Clash - action'


CATALOGUE_XAML = u'''
<Window xmlns="http://schemas.microsoft.com/winfx/2006/xaml/presentation"
        xmlns:x="http://schemas.microsoft.com/winfx/2006/xaml"
        Title="Clash - Catalogue / Tri" Width="1500" Height="850" WindowStartupLocation="CenterScreen">
  <DockPanel Margin="6">
    <WrapPanel DockPanel.Dock="Top">
      <TextBlock Text="Disciplines " VerticalAlignment="Center"/><ComboBox x:Name="fPaire" Width="130" Margin="0,2,8,2"/>
      <TextBlock Text="Cat. A " VerticalAlignment="Center"/><ComboBox x:Name="fCatA" Width="150" Margin="0,2,8,2"/>
      <TextBlock Text="Cat. B " VerticalAlignment="Center"/><ComboBox x:Name="fCatB" Width="150" Margin="0,2,8,2"/>
      <TextBlock Text="Niveau " VerticalAlignment="Center"/><ComboBox x:Name="fNiveau" Width="120" Margin="0,2,8,2"/>
      <TextBlock Text="Projeteur " VerticalAlignment="Center"/><ComboBox x:Name="fProj" Width="110" Margin="0,2,8,2"/>
      <TextBlock Text="Statut " VerticalAlignment="Center"/><ComboBox x:Name="fStatut" Width="130" Margin="0,2,8,2"/>
      <TextBlock Text="Assigné " VerticalAlignment="Center"/><ComboBox x:Name="fAssigne" Width="110" Margin="0,2,8,2"/>
      <TextBlock Text="Texte (Entrée) " VerticalAlignment="Center"/><TextBox x:Name="fTexte" Width="150" Margin="0,2,8,2"/>
      <Button x:Name="btnReset" Content="Réinitialiser" Padding="6,1" Margin="2"/>
    </WrapPanel>
    <WrapPanel DockPanel.Dock="Top" Margin="0,2">
      <TextBlock Text="Doublons : " FontWeight="Bold" VerticalAlignment="Center"/>
      <CheckBox x:Name="rA" Content="a) même élément / même type / même niveau" Margin="4,0" VerticalAlignment="Center"/>
      <CheckBox x:Name="rB" Content="b) même couple de types à moins de" Margin="4,0" VerticalAlignment="Center"/>
      <TextBox x:Name="txtDist" Width="40" VerticalAlignment="Center"/><TextBlock Text=" m" VerticalAlignment="Center"/>
      <CheckBox x:Name="rC" Content="c) élément multi-solides / imbriqué = 1" Margin="8,0" VerticalAlignment="Center"/>
      <CheckBox x:Name="rD" Content="d) masquer Ignoré / Approuvé" Margin="4,0" VerticalAlignment="Center"/>
      <TextBlock Text="   Regrouper par " VerticalAlignment="Center"/><ComboBox x:Name="cbGroupBy" Width="170"/>
      <Button x:Name="btnReload" Content="Recharger" Padding="6,1" Margin="8,0"/>
      <TextBlock x:Name="lblCount" FontWeight="Bold" VerticalAlignment="Center" Margin="8,0"/>
    </WrapPanel>
    <WrapPanel DockPanel.Dock="Bottom" Margin="0,4,0,0">
      <TextBlock Text="Vue : " FontWeight="Bold" VerticalAlignment="Center"/>
      <CheckBox x:Name="chkAuto" Content="Afficher au clic" IsChecked="True" Margin="2,0" VerticalAlignment="Center"/>
      <CheckBox x:Name="chkIso" Content="Isoler au clic" Margin="6,0" VerticalAlignment="Center"/>
      <Button x:Name="btnZoom" Content="Zoom (boîte)" Padding="6,1" Margin="2"/>
      <Button x:Name="btnIso" Content="Isoler" Padding="6,1" Margin="2"/>
      <Button x:Name="btnEnv" Content="Afficher l'entourage" Padding="6,1" Margin="2"/>
      <Button x:Name="btnAll" Content="Tout afficher (sans boîte)" Padding="6,1" Margin="2"/>
      <Button x:Name="btnFreeze" Content="Figer ce clash" Padding="6,1" Margin="10,2,2,2"/>
      <CheckBox x:Name="chkPng" Content="+ PNG" Margin="2,0" VerticalAlignment="Center"/>
      <Button x:Name="btnCsv" Content="Export CSV (vue filtrée)" Padding="6,1" Margin="10,2,2,2"/>
    </WrapPanel>
    <WrapPanel DockPanel.Dock="Bottom" Margin="0,4,0,0">
      <TextBlock Text="Sélection : " FontWeight="Bold" VerticalAlignment="Center"/>
      <ComboBox x:Name="cbSetStatut" Width="110"/>
      <Button x:Name="btnSetStatut" Content="Appliquer le statut" Padding="6,1" Margin="2,2,10,2"/>
      <ComboBox x:Name="cbSetAssigne" Width="130" IsEditable="True"/>
      <Button x:Name="btnSetAssigne" Content="Assigner" Padding="6,1" Margin="2,2,10,2"/>
      <TextBox x:Name="txtComment" Width="260"/>
      <Button x:Name="btnComment" Content="Commenter" Padding="6,1" Margin="2,2,10,2"/>
      <CheckBox x:Name="chkExtend" Content="Étendre aux groupes de clashs" IsChecked="True" VerticalAlignment="Center"/>
    </WrapPanel>
    <TextBlock x:Name="lblStatus" DockPanel.Dock="Bottom" Foreground="DarkBlue" TextWrapping="Wrap" Margin="0,4,0,0"/>
    <DataGrid x:Name="grid" AutoGenerateColumns="False" IsReadOnly="True" SelectionMode="Extended"
              CanUserSortColumns="True" HeadersVisibility="Column" GridLinesVisibility="Horizontal"
              EnableRowVirtualization="True" VirtualizingPanel.IsVirtualizingWhenGrouping="True"
              VirtualizingPanel.VirtualizationMode="Recycling">
      <DataGrid.GroupStyle>
        <GroupStyle>
          <GroupStyle.ContainerStyle>
            <Style TargetType="{x:Type GroupItem}">
              <Setter Property="Template">
                <Setter.Value>
                  <ControlTemplate TargetType="{x:Type GroupItem}">
                    <Expander IsExpanded="False" BorderThickness="0,0,0,1" BorderBrush="LightGray">
                      <Expander.Header>
                        <StackPanel Orientation="Horizontal">
                          <TextBlock Text="{Binding Name}" FontWeight="Bold"/>
                          <TextBlock Text="{Binding ItemCount, StringFormat='   ({0} affiché(s))'}" Foreground="Gray"/>
                        </StackPanel>
                      </Expander.Header>
                      <ItemsPresenter/>
                    </Expander>
                  </ControlTemplate>
                </Setter.Value>
              </Setter>
            </Style>
          </GroupStyle.ContainerStyle>
        </GroupStyle>
      </DataGrid.GroupStyle>
    </DataGrid>
  </DockPanel>
</Window>'''

# (colonne, type s/i/d, entete, fonction de valeur)
COLS = [
    ('Groupe', 's', u'Groupe', None),
    ('Id', 'i', u'Id', lambda c: c['id']),
    ('Statut', 's', u'Statut', lambda c: c.get('statut', u'')),
    ('Etat', 's', u'État détection', lambda c: c.get('etat', u'')),
    ('Assigne', 's', u'Assigné à', lambda c: c.get('assigne', u'')),
    ('Paire', 's', u'Disciplines', cl.pair_label),
    ('Niveau', 's', u'Niveau', lambda c: c.get('niveau', u'')),
    ('LienA', 's', u'Lien A', lambda c: c['A'].get('lien_label', u'')),
    ('CatA', 's', u'Catégorie A', lambda c: c['A'].get('categorie', u'')),
    ('FamA', 's', u'Famille A', lambda c: c['A'].get('famille', u'')),
    ('TypeA', 's', u'Type A', lambda c: c['A'].get('type', u'')),
    ('DiscA', 's', u'Discipline A', lambda c: c['A'].get('discipline', u'')),
    ('ProjA', 's', u'Projeteur A', lambda c: c['A'].get('projeteur', u'')),
    ('NivA', 's', u'Niveau élém. A', lambda c: c['A'].get('niveau_elem', u'')),
    ('IdA', 'i', u'Id A', lambda c: c['A'].get('elem_id', 0)),
    ('LienB', 's', u'Lien B', lambda c: c['B'].get('lien_label', u'')),
    ('CatB', 's', u'Catégorie B', lambda c: c['B'].get('categorie', u'')),
    ('FamB', 's', u'Famille B', lambda c: c['B'].get('famille', u'')),
    ('TypeB', 's', u'Type B', lambda c: c['B'].get('type', u'')),
    ('DiscB', 's', u'Discipline B', lambda c: c['B'].get('discipline', u'')),
    ('ProjB', 's', u'Projeteur B', lambda c: c['B'].get('projeteur', u'')),
    ('NivB', 's', u'Niveau élém. B', lambda c: c['B'].get('niveau_elem', u'')),
    ('IdB', 'i', u'Id B', lambda c: c['B'].get('elem_id', 0)),
    ('Volume', 'd', u'Volume (cm³)', lambda c: c.get('volume_cm3')),
    ('Penetration', 'd', u'Pénétration (mm)', lambda c: c.get('penetration_mm')),
    ('X', 'd', u'X (m)', lambda c: round(c['point'][0] * cl.FT_M, 3)),
    ('Y', 'd', u'Y (m)', lambda c: round(c['point'][1] * cl.FT_M, 3)),
    ('Z', 'd', u'Z (m)', lambda c: round(c['point'][2] * cl.FT_M, 3)),
    ('Methode', 's', u'Méthode', lambda c: c.get('methode', u'')),
    ('Commentaire', 's', u'Commentaire', lambda c: c.get('commentaire', u'')),
    ('Date', 's', u'Détecté le', lambda c: c.get('date_detection', u'')),
    ('DateMaj', 's', u'Mis à jour le', lambda c: c.get('date_maj', u'')),
    ('Vue', 's', u'Vue figée', lambda c: c.get('vue_figee', u'')),
]
ALL = u'(Tous)'
A_TRAITER = u'(À traiter : Nouveau + Actif)'
NON_ASSIGNE = u'(non assigné)'
ISOLES = u'~ Clashs isolés'


class CatalogueWindow(object):
    def __init__(self, uiapp, doc):
        self.doc_path = doc.PathName
        self.doc_title = doc.Title
        self.folder = cl.model_dir(doc)
        self.rpath = cl.results_path(doc)
        self.user = doc.Application.Username
        self.cfg = cl.load_config(doc)
        self.handler = RevitAction()
        self.handler.on_error = lambda e: self.status(u'Erreur Revit : %s' % e)
        self.ext = ExternalEvent.Create(self.handler)
        self.data = cl.load_results(self.rpath)
        self.visible = []
        self.groups = {}
        self.labels = {}
        self._loading = False

        self.win = load_window(CATALOGUE_XAML, uiapp)
        self.win.Title = u'Clash - Catalogue / Tri - %s' % self.doc_title
        f = self.win.FindName
        for n in ('fPaire', 'fCatA', 'fCatB', 'fNiveau', 'fProj', 'fStatut', 'fAssigne', 'fTexte',
                  'btnReset', 'rA', 'rB', 'rC', 'rD', 'txtDist', 'cbGroupBy', 'btnReload', 'lblCount',
                  'chkAuto', 'chkIso', 'btnZoom', 'btnIso', 'btnEnv', 'btnAll', 'btnFreeze', 'chkPng',
                  'btnCsv', 'cbSetStatut', 'btnSetStatut', 'cbSetAssigne', 'btnSetAssigne',
                  'txtComment', 'btnComment', 'chkExtend', 'lblStatus', 'grid'):
            setattr(self, n, f(n))

        rules = self.cfg.get('regles_groupes', {})
        self.rA.IsChecked = rules.get('a_meme_element', True)
        self.rB.IsChecked = rules.get('b_cluster_types', True)
        self.rC.IsChecked = rules.get('c_multi_solides', True)
        self.rD.IsChecked = rules.get('d_masquer_ignores_approuves', True)
        self.txtDist.Text = TEXTF(self.cfg.get('distance_cluster_m', 5.0))
        self.chkIso.IsChecked = bool(self.cfg.get('isoler_au_clic', True))
        self.group_opts = [(u'Groupes de clashs', 'Groupe'), (u'Aucun', None)] + \
            [(h, n) for n, t, h, _f in COLS[2:] if t == 's' and n not in ('Commentaire',)]
        for lbl, _n in self.group_opts:
            self.cbGroupBy.Items.Add(lbl)
        self.cbGroupBy.SelectedIndex = 0
        for s in cl.STATUTS:
            self.cbSetStatut.Items.Add(s)
        self.cbSetStatut.SelectedIndex = 1
        self.cbSetAssigne.Items.Add(u'')
        for p in self.cfg.get('projeteurs', []):
            self.cbSetAssigne.Items.Add(p.get('nom', u''))
        for n, t, h, _f in COLS:
            col = DataGridTextColumn()
            col.Header = h
            b = Binding(n)
            if t == 'd':
                b.StringFormat = '0.###'
            col.Binding = b
            self.grid.Columns.Add(col)

        for cb in (self.fPaire, self.fCatA, self.fCatB, self.fNiveau, self.fProj, self.fStatut,
                   self.fAssigne, self.cbGroupBy):
            cb.SelectionChanged += self._on_filter
        for cb in (self.rA, self.rB, self.rC, self.rD):
            cb.Checked += self._on_filter
            cb.Unchecked += self._on_filter
        self.fTexte.KeyDown += self._on_key
        self.txtDist.KeyDown += self._on_key
        self.btnReset.Click += self._on_reset
        self.btnReload.Click += lambda s, e: self.reload()
        self.grid.SelectionChanged += self._on_select
        self.grid.MouseDoubleClick += lambda s, e: self._view_action('zoom')
        self.btnZoom.Click += lambda s, e: self._view_action('zoom')
        self.btnIso.Click += lambda s, e: self._view_action('iso')
        self.btnEnv.Click += lambda s, e: self._view_action('env')
        self.btnAll.Click += lambda s, e: self._view_action('all')
        self.btnFreeze.Click += lambda s, e: self._view_action('freeze')
        self.btnCsv.Click += self._on_csv
        self.btnSetStatut.Click += lambda s, e: self._mass(
            lambda c, v: cl.set_statut(c, v, self.user), self.cbSetStatut.SelectedItem)
        self.btnSetAssigne.Click += lambda s, e: self._mass(
            lambda c, v: cl.set_assigne(c, v, self.user), TEXTF(self.cbSetAssigne.Text).strip())
        self.btnComment.Click += self._on_comment
        self._fill_filters()
        self.refresh()

    # --- utilitaires --------------------------------------------------------
    def status(self, msg):
        self.lblStatus.Text = msg

    def show(self):
        self.win.Show()

    def reload(self):
        try:
            self.data = cl.load_results(self.rpath)
        except Exception as e:
            self.status(u'Lecture impossible de %s : %s' % (self.rpath, e))
            return
        self._fill_filters()
        self.refresh()
        self.status(u'Résultats rechargés.')

    def _set_items(self, combo, values, first):
        cur = combo.SelectedItem
        combo.Items.Clear()
        for v in first + sorted(set(values)):
            combo.Items.Add(v)
        combo.SelectedItem = cur if cur in first + sorted(set(values)) else first[0]

    def _fill_filters(self):
        self._loading = True
        cs = self.data['clashs']
        self._set_items(self.fPaire, [cl.pair_label(c) for c in cs], [ALL])
        self._set_items(self.fCatA, [c['A']['categorie'] for c in cs], [ALL])
        self._set_items(self.fCatB, [c['B']['categorie'] for c in cs], [ALL])
        self._set_items(self.fNiveau, [c.get('niveau', u'') for c in cs], [ALL])
        projs = set()
        for c in cs:
            for s in ('A', 'B'):
                for p in (c[s].get('projeteur') or u'').split(u','):
                    if p.strip():
                        projs.add(p.strip())
        self._set_items(self.fProj, projs, [ALL])
        self._set_items(self.fStatut, cl.STATUTS, [A_TRAITER, ALL])
        self._set_items(self.fAssigne, [c.get('assigne') for c in cs if c.get('assigne')],
                        [ALL, NON_ASSIGNE])
        self._loading = False

    def _rules(self):
        return {'a_meme_element': bool(self.rA.IsChecked), 'b_cluster_types': bool(self.rB.IsChecked),
                'c_multi_solides': bool(self.rC.IsChecked)}

    def _passes(self, c, flt):
        if flt['paire'] != ALL and cl.pair_label(c) != flt['paire']:
            return False
        if flt['catA'] != ALL and c['A']['categorie'] != flt['catA']:
            return False
        if flt['catB'] != ALL and c['B']['categorie'] != flt['catB']:
            return False
        if flt['niveau'] != ALL and c.get('niveau', u'') != flt['niveau']:
            return False
        if flt['proj'] != ALL and flt['proj'] not in (c['A'].get('projeteur', u'') + u',' +
                                                      c['B'].get('projeteur', u'')):
            return False
        st = c.get('statut', u'')
        if flt['statut'] == A_TRAITER and st not in (u'Nouveau', u'Actif'):
            return False
        if flt['statut'] not in (ALL, A_TRAITER) and st != flt['statut']:
            return False
        if flt['assigne'] == NON_ASSIGNE and c.get('assigne'):
            return False
        if flt['assigne'] not in (ALL, NON_ASSIGNE) and c.get('assigne') != flt['assigne']:
            return False
        if flt['texte']:
            blob = u' '.join(TEXTF(f(c)) for n, t, h, f in COLS[1:]).lower()
            if flt['texte'] not in blob:
                return False
        return True

    def refresh(self):
        if self._loading:
            return
        self._loading = True
        try:
            pool = self.data['clashs']
            if self.rD.IsChecked:
                pool = [c for c in pool if c.get('statut') not in cl.MASQUES]
            self.groups = cl.compute_groups(pool, self._rules(), _float(self.txtDist.Text, 0))
            labels = cl.group_labels(pool, self.groups)
            flt = {'paire': self.fPaire.SelectedItem or ALL, 'catA': self.fCatA.SelectedItem or ALL,
                   'catB': self.fCatB.SelectedItem or ALL, 'niveau': self.fNiveau.SelectedItem or ALL,
                   'proj': self.fProj.SelectedItem or ALL, 'statut': self.fStatut.SelectedItem or ALL,
                   'assigne': self.fAssigne.SelectedItem or ALL,
                   'texte': TEXTF(self.fTexte.Text).strip().lower()}
            self.visible = [c for c in pool if self._passes(c, flt)]
            self.labels = dict((c['id'], labels.get(self.groups[c['id']], ISOLES)) for c in self.visible)
            gcol = self.group_opts[max(self.cbGroupBy.SelectedIndex, 0)][1]
            getters = dict((n, f) for n, t, h, f in COLS)
            getters['Groupe'] = lambda c: self.labels[c['id']]
            if gcol:
                self.visible.sort(key=lambda c: (TEXTF(getters[gcol](c)), c['id']))
            else:
                self.visible.sort(key=lambda c: c['id'])
            dt = DataTable('clashs')
            types = {'s': System.String, 'i': System.Int32, 'd': System.Double}
            for n, t, h, f in COLS:
                dt.Columns.Add(n, clr.GetClrType(types[t]))
            for c in self.visible:
                r = dt.NewRow()
                for n, t, h, f in COLS:
                    v = getters[n](c)
                    r[n] = System.DBNull.Value if v is None else v
                dt.Rows.Add(r)
            self.grid.ItemsSource = dt.DefaultView
            view = CollectionViewSource.GetDefaultView(self.grid.ItemsSource)
            view.GroupDescriptions.Clear()
            if gcol and view.CanGroup:
                view.GroupDescriptions.Add(PropertyGroupDescription(gcol))
            ngroups = len(set(self.groups[c['id']] for c in self.visible if self.labels[c['id']] != ISOLES))
            self.lblCount.Text = u'%d clash(s) affiché(s) / %d — %d groupe(s)' % (
                len(self.visible), len(self.data['clashs']), ngroups)
        finally:
            self._loading = False

    # --- evenements -----------------------------------------------------------
    def _on_filter(self, sender, args):
        self.refresh()

    def _on_key(self, sender, args):
        if TEXTF(args.Key) == 'Return' or TEXTF(args.Key) == 'Enter':
            self.refresh()

    def _on_reset(self, sender, args):
        self._loading = True
        for cb in (self.fPaire, self.fCatA, self.fCatB, self.fNiveau, self.fProj, self.fAssigne):
            cb.SelectedIndex = 0
        self.fStatut.SelectedIndex = 0
        self.fTexte.Text = u''
        self._loading = False
        self.refresh()

    def _selected(self, extend=None):
        ids = []
        for drv in self.grid.SelectedItems:
            try:
                ids.append(int(drv['Id']))
            except Exception:
                pass
        if extend is None:
            extend = bool(self.chkExtend.IsChecked)
        if extend and ids:
            gids = set(self.groups.get(i) for i in ids)
            ids = [c['id'] for c in self.data['clashs'] if self.groups.get(c['id']) in gids]
        return ids

    def _current(self):
        ids = self._selected(extend=False)
        if not ids:
            return None
        by_id = dict((c['id'], c) for c in self.data['clashs'])
        return by_id.get(ids[0])

    def _on_select(self, sender, args):
        if self._loading or not self.chkAuto.IsChecked or self.grid.SelectedItems.Count != 1:
            return
        self._view_action('iso' if self.chkIso.IsChecked else 'zoom')

    def _view_action(self, kind):
        c = self._current()
        if c is None and kind not in ('env', 'all'):
            self.status(u'Sélectionnez une ligne.')
            return
        marge = float(self.cfg.get('marge_vue_m', 1.5))
        png_dir = os.path.join(self.folder, 'clash_images') if self.chkPng.IsChecked else None

        def act(uiapp):
            uidoc = uiapp.ActiveUIDocument
            if uidoc is None or uidoc.Document.PathName != self.doc_path or \
                    uidoc.Document.Title != self.doc_title:
                self.status(u'La maquette active n\'est pas "%s" : activez-la.' % self.doc_title)
                return
            if kind == 'zoom':
                self.status(u'Clash %d : ' % c['id'] + cl.show_clash(uidoc, c, marge, False))
            elif kind == 'iso':
                self.status(u'Clash %d : ' % c['id'] + cl.show_clash(uidoc, c, marge, True))
            elif kind == 'env':
                self.status(cl.show_surroundings(uidoc))
            elif kind == 'all':
                self.status(cl.show_all(uidoc))
            elif kind == 'freeze':
                name, png, msg = cl.freeze_clash(uidoc, c, marge, png_dir)
                def mark(x):
                    x['vue_figee'] = name
                    if png:
                        x['image'] = png
                self._update([c['id']], mark)
                self.status(msg)
        self.handler.action = act
        self.ext.Raise()

    def _update(self, ids, fn):
        """Relit le fichier, applique fn aux clashs, sauvegarde (pas de perte en cas de relance)."""
        try:
            data = cl.load_results(self.rpath)
            ids = set(ids)
            for c in data['clashs']:
                if c['id'] in ids:
                    fn(c)
            cl.save_results(self.rpath, data)
            self.data = data
        except Exception as e:
            self.status(u'Enregistrement impossible : %s' % e)
            return False
        self._fill_filters()
        self.refresh()
        return True

    def _mass(self, fn, value):
        ids = self._selected()
        if not ids:
            self.status(u'Aucune ligne sélectionnée.')
            return
        if value is None:
            return
        if self._update(ids, lambda c: fn(c, value)):
            self.status(u'%d clash(s) mis à jour.' % len(ids))

    def _on_comment(self, sender, args):
        txt = TEXTF(self.txtComment.Text).strip()
        if not txt:
            self.status(u'Commentaire vide.')
            return
        self._mass(lambda c, v: cl.add_comment(c, v, self.user), txt)
        self.txtComment.Text = u''

    def _on_csv(self, sender, args):
        from Microsoft.Win32 import SaveFileDialog
        dlg = SaveFileDialog()
        dlg.Filter = u'CSV (*.csv)|*.csv'
        dlg.InitialDirectory = self.folder
        dlg.FileName = u'clashs_%s.csv' % cl.now_str().replace(':', '').replace(' ', '_')
        if not dlg.ShowDialog():
            return
        try:
            write_csv(dlg.FileName, self.visible, self.labels)
            self.status(u'Export CSV : %s (%d lignes)' % (dlg.FileName, len(self.visible)))
        except Exception as e:
            self.status(u'Export CSV impossible : %s' % e)


def _csv_cell(v):
    if v is None:
        return u''
    if isinstance(v, float):
        return (u'%g' % v).replace(u'.', u',')
    s = TEXTF(v)
    if any(ch in s for ch in (u';', u'"', u'\n', u'\r')):
        s = u'"' + s.replace(u'"', u'""') + u'"'
    return s


def write_csv(path, clashes, labels):
    """CSV utf-8-sig, separateur ';', decimales a virgule (Excel FR)."""
    extra = [('UidA', u'UniqueId A', lambda c: c['A'].get('uid', u'')),
             ('UidB', u'UniqueId B', lambda c: c['B'].get('uid', u'')),
             ('Image', u'Image', lambda c: c.get('image', u''))]
    cols = [(n, h, f) for n, t, h, f in COLS] + extra
    lines = [u';'.join(_csv_cell(h) for n, h, f in cols)]
    for c in clashes:
        row = []
        for n, h, f in cols:
            row.append(_csv_cell(labels.get(c['id'], ISOLES) if n == 'Groupe' else f(c)))
        lines.append(u';'.join(row))
    with io.open(path, 'w', encoding='utf-8-sig', newline=u'') as fh:
        fh.write(u'\r\n'.join(lines) + u'\r\n')
