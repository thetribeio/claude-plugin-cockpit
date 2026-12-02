"""The « Conflits » tab on a Studio the connector may not change (2026-12-02): python3 -m unittest discover -s tests

macOS refuses the connector (started by the app through its `disclaimer` helper) any change in Google Drive. Here the
Studio's `projet` folder and register are made read-only, as the connector sees the Drive: each click goes to
~/Mon Studio/.parc/conflits-file.json, the register stays byte for byte, and the tab, its counts and the global tab
show the decision as taken. « Revenir » takes a decision not written yet out of the queue. `conflits.py appliquer-file`
(run by the cockpit hook at each session's start and turn's end, and before any conflits.py command on the Studio)
writes the queue once the Studio can be written, through the same path as before. Synthetic data, temporary HOME."""
import _isolation  # noqa: F401 (HOME and env point to a temp folder)
import json
import os
import pathlib
import stat
import subprocess
import sys
import time
import unittest
from unittest import mock

import test_conflits_onglet_trancher as T

ROOT = pathlib.Path(__file__).resolve().parents[1]
HOOK = ROOT / 'hooks' / 'projets_instantane.py'


class SansDroit(T.Base):
    """A Studio this process may read but not change, as the connector sees one in Google Drive."""

    def setUp(self):
        super().setUp()
        (self.mon_studio / 'projets.json').write_text(json.dumps(
            {'studios': [{'nom': 'Projet Alpha', 'dossier': str(self.studio), 'role': 'pm'}]}), encoding='utf-8')
        self.mcp = T.charger('mcp_file', T.SCRIPTS / 'mcp_mon_studio.py')
        self.p = T.charger('projets_file', T.SCRIPTS / 'projets.py')
        self.verrouiller()
        self.addCleanup(self.deverrouiller)

    def verrouiller(self):
        self.avant = (self.reg.read_bytes(), self.reg.stat().st_mtime_ns)
        os.chmod(self.reg, stat.S_IRUSR | stat.S_IRGRP)
        os.chmod(self.reg.parent, stat.S_IRUSR | stat.S_IXUSR)

    def deverrouiller(self):
        os.chmod(self.reg.parent, stat.S_IRWXU)
        os.chmod(self.reg, stat.S_IRUSR | stat.S_IWUSR)

    def inchange(self):
        self.assertEqual((self.reg.read_bytes(), self.reg.stat().st_mtime_ns), self.avant)

    def outil(self, action, cas, **k):
        return self.mcp.conflits_trancher(dict({'dossier': str(self.studio), 'cas': cas, 'action': action}, **k))

    def file(self):
        return self.r.lire_file_onglet()

    def vue(self):
        return self.p.conflits_du_projet(str(self.studio), [], instantane={})

    def ouverts(self):
        return sorted(x['id'] for x in self.vue()['ouverts'])


class DansLaFile(SansDroit):
    def test_the_studio_cannot_be_changed_by_this_process(self):
        self.assertFalse(self.c.peut_ecrire(str(self.studio)))

    def test_a_choice_is_queued_shown_as_taken_and_the_register_is_untouched(self):
        r = self.outil('choisir', 'C1', choix='remplacer')
        self.assertTrue(r['ok'], r)
        self.assertTrue(r['en_file'])
        self.assertEqual((r['etat'], r['choix'], r['a_la_main']), ('tranché', 'remplacer', []))
        self.inchange()
        f = self.file()
        self.assertEqual([(e['action'], e['cas'], e['choix'], e['pm']) for e in f], [('choisir', 'C1', 'remplacer', 'Camille')])
        v = self.vue()
        self.assertEqual(sorted(x['id'] for x in v['ouverts']), ['C2', 'C3'])
        self.assertEqual(v['en_file'], 1)
        self.assertEqual([(x['choix'], x['par']) for x in v['journal']], [('remplacer', 'Camille')])

    def test_the_count_and_the_global_tab_follow_the_queue(self):
        avant = self.p.conflits_global([{'nom': 'Alpha', 'dossier': str(self.studio), 'role': 'pm'}], [], instantane={})
        self.outil('choisir', 'C3', choix='garder')
        self.outil('choisir', 'C2', choix='à confirmer avec le client')
        apres = self.p.conflits_global([{'nom': 'Alpha', 'dossier': str(self.studio), 'role': 'pm'}], [], instantane={})
        self.assertEqual((avant[0]['ouverts'], apres[0]['ouverts']), (3, 1))
        v = self.vue()
        self.assertEqual([x['id'] for x in v['attend_client']], ['C2'])
        self.assertEqual(v['pm'], 1)
        self.inchange()

    def test_a_case_waiting_for_the_client_is_settled_through_the_queue(self):
        # The client's block of the tab settles through the same queue (2026-12-02): the case leaves its list at once.
        self.outil('choisir', 'C2', choix='à confirmer avec le client')
        self.assertEqual([x['id'] for x in self.vue()['attend_client']], ['C2'])
        self.assertEqual(len(self.file()), 1)
        r = self.outil('choisir', 'C2', choix='remplacer')
        self.assertTrue(r['ok'], r)
        v = self.vue()
        self.assertEqual(v['attend_client'], [])
        self.assertNotIn('C2', [x['id'] for x in v['ouverts']])
        self.assertIn('remplacer', [x['choix'] for x in v['journal']])
        self.inchange()

    def test_the_same_choice_again_is_not_queued_twice_and_another_is_refused(self):
        self.outil('choisir', 'C1', choix='remplacer')
        r = self.outil('choisir', 'C1', choix='remplacer')
        self.assertTrue(r['ok'] and r['deja'])
        r = self.outil('choisir', 'C1', choix='simple discussion')
        self.assertFalse(r['ok'])
        self.assertIn('revenir', r['erreur'])
        self.assertEqual(len(self.file()), 1)

    def test_back_on_a_decision_not_written_yet_takes_it_out_of_the_queue(self):
        self.outil('choisir', 'C1', choix='remplacer')
        r = self.outil('revenir', 'C1')
        self.assertTrue(r['ok'], r)
        self.assertEqual(r['etat'], 'ouvert')
        self.assertIn("pas encore écrite", r['defait'][0])
        self.assertEqual(self.file(), [])
        self.assertEqual(self.ouverts(), ['C1', 'C2', 'C3'])
        self.outil('choisir', 'C2', choix='à confirmer avec le client')
        self.outil('revenir', 'C2')
        self.assertEqual(self.file(), [])
        self.assertEqual(self.vue()['attend_client'], [])
        self.inchange()

    def test_back_on_an_open_case_does_nothing(self):
        r = self.outil('revenir', 'C3')
        self.assertTrue(r['ok'] and r['deja'])
        self.assertEqual(self.file(), [])

    def test_the_evidents_at_once(self):
        r = self.outil('valider_evidents', ['C1', 'C2', 'C3'])
        self.assertFalse(r['ok'])
        self.assertEqual([x['ok'] for x in r['resultats']], [True, True, False])
        self.assertEqual([(e['cas'], e['choix']) for e in self.file()],
                         [('C1', 'remplacer'), ('C2', 'à confirmer avec le client')])
        self.assertEqual(self.ouverts(), ['C3'])
        self.inchange()

    def test_a_comment_is_shown_at_once_and_no_rewording_starts_from_here(self):
        with mock.patch('subprocess.Popen', side_effect=AssertionError('rien ne se lance depuis le connecteur')):
            r = self.outil('commenter', 'C3', texte='Quel format veut la comptabilité ?')
        self.assertTrue(r['ok'] and r['en_file'], r)
        c3 = next(x for x in self.vue()['ouverts'] if x['id'] == 'C3')
        self.assertEqual(c3['commentaires'], [{'date': '27/11/2026 14:32', 'texte': 'Quel format veut la comptabilité ?'}])
        self.assertEqual(c3['reprise'], 'en cours')
        r = self.outil('commenter', 'C1', texte=' ')
        self.assertFalse(r['ok'])
        self.inchange()

    def test_a_group_member_and_an_unknown_case_are_refused_before_the_queue(self):
        self.deverrouiller()
        (self.studio / 'projet' / '.conflits').mkdir(exist_ok=True)
        (self.studio / 'projet' / '.conflits' / 'groupes.json').write_text(json.dumps({'groupes': {'C1': ['C3']}}))
        self.verrouiller()
        r = self.outil('choisir', 'C3', choix='remplacer')
        self.assertFalse(r['ok'])
        self.assertIn('fait groupe', r['erreur'])
        r = self.outil('choisir', 'C9', choix='remplacer')
        self.assertFalse(r['ok'])
        self.assertEqual(self.file(), [])
        self.outil('choisir', 'C1', choix='simple discussion')
        self.assertEqual(self.ouverts(), ['C2'])   # the main case carries its attached case

    def test_the_register_from_the_snapshot_when_the_studio_cannot_be_read(self):
        (self.mon_studio / '.parc' / 'projets-sources.json').write_text(json.dumps(
            {'version': 1, 'ecrit': 0, 'dossiers': {str(self.studio): {'conflits': T.REGISTRE}}}), encoding='utf-8')
        os.chmod(self.reg, 0)
        try:
            r = self.outil('choisir', 'C1', choix='remplacer')
        finally:
            os.chmod(self.reg, stat.S_IRUSR)
        self.assertTrue(r['ok'] and r['en_file'], r)


class Application(SansDroit):
    def appliquer(self):
        self.deverrouiller()
        return self.c.appliquer_file(lancer=self.popen)

    def test_the_queue_is_written_through_the_same_path_once_the_studio_can_be(self):
        self.outil('choisir', 'C1', choix='remplacer')
        self.outil('choisir', 'C2', choix='à confirmer avec le client')
        self.outil('commenter', 'C3', texte='Quel format ?')
        vue_avant = self.ouverts()
        faits = self.appliquer()
        self.assertEqual(len(faits), 3)
        self.assertTrue(all(r['ok'] for r in faits.values()), faits)
        self.assertEqual(self.file(), [])
        c1 = self.cas('C1')
        self.assertEqual((c1['tranche']['choix'], c1['tranche']['par']), ('remplacer', 'Camille'))
        self.assertIn('**Tranché dans** : onglet Conflits', self.reg.read_text(encoding='utf-8'))
        self.assertEqual(self.cas('C2')['file']['attend'], 'client')
        self.assertEqual(self.cas('C3')['file']['commentaires'][0]['texte'], 'Quel format ?')
        self.assertEqual(len(self.lances), 1)              # the rewording starts from the process that has the Drive
        self.assertEqual(self.ouverts(), vue_avant)        # the tab shows the same once written
        self.assertEqual(len(json.loads((self.studio / 'projet' / '.conflits' / 'tickets-a-corriger.json')
                                        .read_text(encoding='utf-8'))['cas']), 1)
        log = (self.mon_studio / '.parc' / 'conflits-file.log').read_text(encoding='utf-8')
        self.assertEqual(log.count('écrit'), 3)

    def test_back_after_the_write_is_queued_then_reopens(self):
        self.outil('choisir', 'C1', choix='remplacer')
        self.appliquer()
        self.verrouiller()
        r = self.outil('revenir', 'C1')
        self.assertTrue(r['ok'] and r['en_file'], r)
        self.assertEqual([e['action'] for e in self.file()], ['revenir'])
        self.assertIn('C1', self.ouverts())
        self.inchange()
        self.appliquer()
        self.assertEqual(self.cas('C1')['etat'], 'ouvert')
        self.assertEqual(self.file(), [])

    def test_a_decision_the_register_refuses_meanwhile_leaves_the_queue_and_is_noted(self):
        self.outil('choisir', 'C1', choix='remplacer')
        self.deverrouiller()
        self.c.onglet(str(self.studio), 'choisir', 'C1', 'simple discussion', None, 'Camille', lancer=self.popen)
        faits = self.appliquer()
        self.assertFalse(list(faits.values())[0]['ok'])
        self.assertEqual(self.file(), [])
        self.assertEqual(self.cas('C1')['tranche']['choix'], 'simple discussion')
        self.assertIn('refusé', (self.mon_studio / '.parc' / 'conflits-file.log').read_text(encoding='utf-8'))

    def test_a_studio_still_locked_keeps_its_entries(self):
        self.outil('choisir', 'C1', choix='remplacer')
        self.assertEqual(self.c.appliquer_file(lancer=self.popen), {})
        self.assertEqual(len(self.file()), 1)
        self.inchange()

    def test_the_command_line_and_any_command_on_the_studio_write_the_queue_first(self):
        self.outil('choisir', 'C1', choix='remplacer')
        self.deverrouiller()
        env = dict(os.environ)
        r = subprocess.run([sys.executable, str(T.CONFLITS_PY), 'compte', str(self.studio)], capture_output=True,
                           text=True, env=env)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.file(), [])
        self.assertEqual(self.cas('C1')['etat'], 'tranché')
        self.verrouiller()
        self.outil('choisir', 'C3', choix='garder')
        self.deverrouiller()
        r = subprocess.run([sys.executable, str(T.CONFLITS_PY), 'appliquer-file'], capture_output=True, text=True, env=env)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn('écrites : 1', r.stdout)
        self.assertEqual(self.cas('C3')['tranche']['choix'], 'simple discussion')

    def test_on_a_writable_studio_the_tool_writes_at_once(self):
        self.deverrouiller()
        r = self.outil('choisir', 'C1', choix='remplacer')
        self.assertFalse(r['en_file'])
        self.assertEqual(self.cas('C1')['etat'], 'tranché')
        self.assertEqual(self.file(), [])


class Relais(unittest.TestCase):
    """The cockpit hook, at each session's start and turn's end, launches `conflits.py appliquer-file` while entries
    wait, once a minute at most."""

    def setUp(self):
        import tempfile
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.base = pathlib.Path(self.tmp.name)
        (self.base / 'conflits.py').write_text('', encoding='utf-8')
        self.h = T.charger('hook_file', HOOK)
        self.lances = []

    def lancer(self):
        return self.h.appliquer_la_file(self.base, time.time(), lancer=lambda: self.lances.append(1))

    def test_nothing_waits_nothing_is_launched(self):
        self.assertFalse(self.lancer())
        (self.base / 'conflits-file.json').write_text('{"version": 1, "entrees": []}', encoding='utf-8')
        self.assertFalse(self.lancer())
        self.assertEqual(self.lances, [])

    def test_entries_wait_launched_once_a_minute(self):
        (self.base / 'conflits-file.json').write_text(json.dumps({'version': 1, 'entrees': [
            {'id': 'a', 'studio': '/x', 'action': 'choisir', 'cas': 'C1', 'choix': 'remplacer'}]}), encoding='utf-8')
        self.assertTrue(self.lancer())
        self.assertFalse(self.lancer())
        os.utime(self.base / 'conflits-file.lance', (time.time() - 120, time.time() - 120))
        self.assertTrue(self.lancer())
        self.assertEqual(len(self.lances), 2)


if __name__ == '__main__':
    unittest.main()
