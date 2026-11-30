"""Tests of the daily conflicts pass that really runs, and of one count of open conflicts (2026-11-27):
python3 -m unittest discover -s tests

A register stood still three days, then jumped: the morning task could not read the subjects, then could not write,
then the backlog was over the ceiling. Since 0.3.27 the script judges in the background; here, what is left:
- a working day without a complete pass shows in the « Conflits » tab, with the last complete pass and the reason
  (not launched, not finished, the Studio not re-read, too large, failed);
- the next morning takes the Studio left behind first (oldest « Dernier passage » first);
- a Studio alone over a morning's ceiling is said, with the full pass's button;
- the app closed in the morning: after 11 h on a working day, a session's hook launches the day's pass, once;
- the note says `sujets_relus` (never conflicts), `jugee`, `cas_ouverts` read in the register, `cas_inscrits`;
- `conflits.py compte` gives the register's number. Synthetic data, temporary HOME."""
import _isolation  # noqa: F401 (HOME and env point to a temp folder)
import datetime as dt
import importlib.util
import json
import os
import pathlib
import re
import shutil
import subprocess
import tempfile
import unittest
from unittest import mock

import _studio_conflits as F

ROOT = pathlib.Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / 'skills' / 'mon-studio' / 'scripts'
PAGE = ROOT / 'skills' / 'mon-studio' / 'assets' / 'page-servie.html'
RUNNER = ROOT / 'tests' / 'tester-epinglee.js'
HOOK = ROOT / 'hooks' / 'projets_instantane.py'


def t(jour, heure=7, minute=31):
    return dt.datetime.fromisoformat(f'{jour}T{heure:02d}:{minute:02d}').timestamp()


def charger(nom, chemin):
    spec = importlib.util.spec_from_file_location(nom, chemin)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        racine = pathlib.Path(self.tmp.name)
        self.racine = racine
        self.mon_studio = racine / 'Mon Studio'
        (self.mon_studio / '.parc').mkdir(parents=True)
        self.studio = F.make(racine / 'Studio - Projet Alpha')
        env = mock.patch.dict(os.environ, {'CONFLITS_AUJOURDHUI': '2026-11-16', 'MON_STUDIO': str(self.mon_studio)})
        env.start()
        self.addCleanup(env.stop)
        self.m = charger('matin_quotidienne', SCRIPTS / 'matin.py')
        self.p = charger('projets_quotidienne', SCRIPTS / 'projets.py')
        for module in (self.m, self.p):
            module.parc.SORTIE, module.parc.INTERNE = self.mon_studio, self.mon_studio / '.parc'
        self.c = self.m._charger_conflits()
        self.d = str(self.studio)

    def verifie(self, jour, studio=None):
        self.c.registre.poser_dernier_passage((studio or self.studio) / 'projet' / 'conflits.md', jour)

    def note(self, x):
        (self.mon_studio / '.parc' / 'conflits-semaine.json').write_text(json.dumps(x), encoding='utf-8')

    def lire_note(self):
        return json.loads((self.mon_studio / '.parc' / 'conflits-semaine.json').read_text(encoding='utf-8'))

    def relecture(self, maintenant, passage):
        return self.p.relecture_du_studio(self.d, passage, {}, maintenant)


class UnJourOuvreSansPasse(Base):
    """Every working day without a complete pass is said, with the date of the last one and the reason."""

    def test_no_morning_point_yesterday(self):
        self.note({'jour': '2026-11-16', 'le': '2026-11-16T07:40:00', 'studios': {self.d: {'etat': 'rien'}}})
        r = self.relecture(t('2026-11-18', 9), '16/11/2026')
        self.assertEqual((r['etat'], r['a_jour'], r['jours_sans_passe']), ('manquee', False, 1))
        self.assertTrue(r['texte'].startswith('Aucune passe lancée depuis le 16/11 : le point du matin ne tourne que si '
                                              "l'application est ouverte"), r['texte'])
        self.assertIn('Dernier passage complet : le 16/11.', r['texte'])
        self.assertIn('1 jour ouvré sans passe complète ; le prochain matin rattrape tout.', r['texte'])

    def test_the_weekend_is_no_missed_day(self):
        self.note({'jour': '2026-11-13', 'le': '2026-11-13T07:40:00', 'studios': {self.d: {'etat': 'rien'}}})
        r = self.relecture(t('2026-11-16', 7), '13/11/2026')        # Monday, before its pass
        self.assertEqual((r['etat'], r['a_jour'], r['jours_sans_passe']), ('rien', True, 0))
        self.assertEqual(r['texte'], 'Relu le 13/11 : rien de nouveau depuis le passage complet du 13/11.')

    def test_a_pass_that_died_and_one_still_running(self):
        self.note({'jour': '2026-11-16', 'le': '2026-11-16T07:31:00'})   # launched, no result written
        r = self.relecture(t('2026-11-16', 8), '13/11/2026')
        self.assertEqual((r['etat'], r['jours_sans_passe'], r['texte']), ('aucune', 0, ''))   # still running
        r = self.relecture(t('2026-11-16', 12), '13/11/2026')
        self.assertEqual((r['etat'], r['a_jour'], r['jours_sans_passe']), ('manquee', False, 1))
        self.assertIn("La passe lancée le 16/11 à 07:31 ne s'est pas terminée.", r['texte'])
        self.note({'jour': '2026-11-17', 'le': '2026-11-17T08:50:00'})
        r = self.relecture(t('2026-11-17', 9), '12/11/2026')          # running today, two days missed before
        self.assertIn('Passe du jour en cours', r['texte'])
        self.assertIn('2 jours ouvrés sans passe complète ; la passe en cours rattrape tout.', r['texte'])

    def test_a_studio_where_the_person_is_not_pm_never_counts_missed_days(self):
        (self.mon_studio / 'projets.json').write_text(json.dumps({'studios': [
            {'nom': 'Projet Alpha', 'dossier': self.d, 'role': 'membre'}]}), encoding='utf-8')
        r = self.relecture(t('2026-11-18', 9), '10/11/2026')
        self.assertEqual((r['etat'], r['jours_sans_passe'], r['texte']), ('aucune', 0, ''))

    def test_a_studio_the_pass_did_not_re_read(self):
        self.note({'jour': '2026-11-16', 'le': '2026-11-16T07:40:00', 'studios': {}})
        r = self.relecture(t('2026-11-16', 10), '13/11/2026')
        self.assertEqual(r['etat'], 'manquee')
        self.assertIn("La passe du 16/11 n'a pas relu ce Studio.", r['texte'])

    def test_too_large_and_failed_keep_their_reason_and_count_the_days(self):
        self.note({'jour': '2026-11-17', 'le': '2026-11-17T07:40:00',
                   'studios': {self.d: {'etat': 'trop', 'sujets_relus': 40}}})
        r = self.relecture(t('2026-11-17', 10), '13/11/2026')
        self.assertEqual((r['etat'], r['jours_sans_passe'], r['rattrapage']), ('trop', 2, False))
        self.assertIn('Relecture du 17/11 pas faite : 40 sujets nouveaux', r['texte'])
        self.assertIn('2 jours ouvrés sans passe complète ; le prochain matin rattrape tout.', r['texte'])
        self.note({'jour': '2026-11-17', 'le': '2026-11-17T07:40:00', 'studios': {self.d: {'etat': 'erreur'}}})
        self.assertIn('en échec', self.relecture(t('2026-11-17', 10), '13/11/2026')['texte'])

    def test_a_studio_alone_over_the_ceiling_asks_for_the_full_pass(self):
        self.note({'jour': '2026-11-17', 'le': '2026-11-17T07:40:00',
                   'studios': {self.d: {'etat': 'trop', 'sujets_relus': 900, 'bloque': True}}})
        r = self.relecture(t('2026-11-17', 10), '16/11/2026')
        self.assertTrue(r['rattrapage'])
        self.assertIn('une passe complète, coût annoncé avant, le remet à jour', r['texte'])
        self.assertTrue(r['texte'].endswith('1 jour ouvré sans passe complète.'), r['texte'])

    def test_the_older_note_is_still_read(self):
        self.note({'jour': '2026-11-16', 'le': '2026-11-16T07:40:00',
                   'studios': {self.d: {'etat': 'ouverte', 'sujets': 119}}})
        r = self.relecture(t('2026-11-16', 10), '13/11/2026')
        self.assertEqual((r['etat'], r['sujets_relus']), ('remise', 119))
        r = self.relecture(t('2026-11-16', 10), '16/11/2026')
        self.assertEqual((r['etat'], r['a_jour']), ('faite', True))


class LaPasseDuJour(Base):
    def setUp(self):
        super().setUp()
        self.beta = F.make(self.racine / 'Studio - Projet Beta')

    def test_the_studio_left_behind_goes_first_and_the_note_says_subjects_not_conflicts(self):
        self.verifie('2026-11-13')
        self.verifie('2026-11-10', self.beta)
        vus = []
        def passe(d, reste):
            vus.append(d)
            return {'etat': 'ouverte', 'sujets': 119, 'caracteres': 10, 'usd': 0.6, 'cas_inscrits': 8,
                    'cas_ouverts': 99}
        with mock.patch.object(self.c, 'passe_auto', side_effect=passe), \
                mock.patch.object(self.m, '_charger_conflits', return_value=self.c):
            faits = self.m.conflits_du_jour([self.d, str(self.beta)], t('2026-11-16'))
        self.assertEqual(vus, [str(self.beta), self.d])
        x = self.lire_note()['studios'][self.d]
        self.assertEqual(x['etat'], 'jugee')
        self.assertEqual((x['sujets_relus'], x['cas_inscrits']), (119, 8))
        self.assertNotIn('sujets', x)
        # The number of open cases is the register's own, read after the pass: never the pass's word for it.
        self.assertEqual(x['cas_ouverts'], self.c.compte(self.d)['pm'])
        self.assertEqual(faits[self.d], x)

    def test_alone_over_a_morning_s_ceiling_is_marked(self):
        self.verifie('2026-11-13')
        trop = {'etat': 'trop', 'sujets': 900, 'caracteres': self.c.PASSE_MATIN_CARACTERES + 1}
        with mock.patch.object(self.c, 'passe_auto', return_value=trop), \
                mock.patch.object(self.m, '_charger_conflits', return_value=self.c):
            self.m.conflits_du_jour([self.d], t('2026-11-16'))
        self.assertTrue(self.lire_note()['studios'][self.d]['bloque'])

    def test_over_today_s_rest_only_is_not_marked(self):
        self.verifie('2026-11-13')
        with mock.patch.object(self.c, 'passe_auto', return_value={'etat': 'trop', 'sujets': 9, 'caracteres': 10}), \
                mock.patch.object(self.m, '_charger_conflits', return_value=self.c):
            self.m.conflits_du_jour([self.d], t('2026-11-16'))
        self.assertNotIn('bloque', self.lire_note()['studios'][self.d])

    def test_a_never_checked_studio_is_left_to_its_first_check(self):
        with mock.patch.object(self.c, 'passe_auto') as passe, \
                mock.patch.object(self.m, '_charger_conflits', return_value=self.c):
            self.assertEqual(self.m.conflits_du_jour([self.d], t('2026-11-16')), {})
        passe.assert_not_called()


class LeFiletApres11h(Base):
    """The app closed in the morning: no morning point, no pass. A session after 11 h launches it, once a day."""

    def setUp(self):
        super().setUp()
        (self.mon_studio / 'projets.json').write_text(json.dumps({'studios': [
            {'nom': 'Projet Alpha', 'dossier': self.d, 'role': 'pm'},
            {'nom': 'Projet Beta', 'dossier': '/ailleurs', 'role': 'membre'}]}), encoding='utf-8')
        self.lances = []

    def test_after_11_on_a_working_day_once(self):
        self.assertFalse(self.m.rattraper(t('2026-11-16', 10, 59), self.lances.append))
        self.assertFalse(self.m.rattraper(t('2026-11-14', 12), self.lances.append))       # Saturday
        self.assertTrue(self.m.rattraper(t('2026-11-16', 11, 5), self.lances.append))
        self.assertEqual(self.lances, [[self.d]])
        self.assertFalse(self.m.rattraper(t('2026-11-16', 13), self.lances.append))
        self.assertEqual(len(self.lances), 1)

    def test_nothing_when_the_morning_point_launched_it_unless_it_died(self):
        self.m.passes_du_jour([{'dossier': self.d, 'role': 'pm'}], t('2026-11-16', 9), self.lances.append)
        self.assertFalse(self.m.rattraper(t('2026-11-16', 11, 30), self.lances.append))     # still running
        self.assertEqual(len(self.lances), 1)
        self.assertTrue(self.m.rattraper(t('2026-11-16', 13), self.lances.append))          # no result after 3 h
        self.assertEqual(len(self.lances), 2)
        self.note({'jour': '2026-11-16', 'le': '2026-11-16T12:40:00', 'studios': {}})
        self.assertFalse(self.m.rattraper(t('2026-11-16', 17), self.lances.append))         # ended

    def test_no_marker_without_a_studio_to_re_read(self):
        (self.mon_studio / 'projets.json').write_text(json.dumps({'studios': []}), encoding='utf-8')
        self.assertFalse(self.m.rattraper(t('2026-11-16', 12), self.lances.append))
        self.assertFalse((self.mon_studio / '.parc' / 'conflits-semaine.json').exists())

    def test_the_died_delay_is_the_tab_s(self):
        self.assertEqual(self.m.PASSE_INACHEVEE_S, self.p.PASSE_INACHEVEE_S)

    def test_the_hook_launches_it_only_when_due(self):
        hook = charger('hook_quotidienne', HOOK)
        parc = self.mon_studio / '.parc'
        lances = []
        lancer = lambda: lances.append(1)
        self.assertFalse(hook.rattrapage_des_conflits(parc, t('2026-11-16', 12), lancer))   # no matin.py copy
        (parc / 'matin.py').write_text('', encoding='utf-8')
        self.assertFalse(hook.rattrapage_des_conflits(parc, t('2026-11-16', 10), lancer))
        self.assertFalse(hook.rattrapage_des_conflits(parc, t('2026-11-15', 12), lancer))   # Sunday
        self.assertTrue(hook.rattrapage_des_conflits(parc, t('2026-11-16', 12), lancer))
        self.m.passes_du_jour([{'dossier': self.d, 'role': 'pm'}], t('2026-11-16', 12), lambda d: None)
        self.assertTrue(hook.rattrapage_des_conflits(parc, t('2026-11-16', 13), lancer))   # launched: matin.py decides
        self.note({'jour': '2026-11-16', 'le': '2026-11-16T12:40:00', 'studios': {}})
        self.assertFalse(hook.rattrapage_des_conflits(parc, t('2026-11-16', 14), lancer))  # ended: nothing launched
        self.assertEqual(lances, [1, 1])
        self.assertIn('rattrapage_des_conflits(base, maintenant)', HOOK.read_text(encoding='utf-8'))


CAS_OUVERT = """
### C3 · Remise sur les grosses commandes
- **Détecté le** : 10/11/2026
- **Ancienne valeur** : Remise de 15 % au-delà de 50 pièces (source : projet/decisions-log.md, 02/09/2026)
- **Nouvelle valeur** : Pas de remise au-delà de 50 pièces (source : sources/2026-11-14-cr-atelier.md, 14/11/2026)
- **Déjà communiqué au client** : non
- **Options** : remplacer · à confirmer avec le client · simple discussion
- **État** : ouvert
"""


class UnSeulChiffre(Base):
    def test_compte_reads_the_register(self):
        c = self.c
        reg = self.studio / 'projet' / 'conflits.md'
        self.assertIn("Aucun conflit n'attend ta décision", c.texte_compte(self.d))
        self.assertIn('/cockpit:conflits-rattrapage', c.texte_compte(self.d))      # never checked yet
        texte = reg.read_text(encoding='utf-8') if reg.exists() else '# Conflits\n'
        reg.write_text(texte + CAS_OUVERT, encoding='utf-8')
        self.verifie('2026-11-16')
        attendu = c.registre.etat_du_registre(reg.read_text(encoding='utf-8'))['ouverts']
        self.assertEqual(c.compte(self.d)['ouverts'], attendu)
        ligne = c.texte_compte(self.d)
        self.assertEqual(attendu, 1)
        self.assertTrue(ligne.startswith('1 conflit attend ta décision (0 évident, 1 à trancher un par un)'), ligne)
        self.assertNotIn('rattrapage', ligne)
        r = subprocess.run(['python3', str(ROOT / 'skills' / 'conflits' / 'scripts' / 'conflits.py'), 'compte', self.d],
                           capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(r.stdout.strip()[:30], ligne[:30])
        self.assertIsNone(re.search(r'\bC\d+\b', r.stdout))                        # no code before the PM


class LesCommandes(unittest.TestCase):
    def test_the_connector_copies_both_commands_and_nothing_after(self):
        mcp = charger('mcp_quotidienne', SCRIPTS / 'mcp_mon_studio.py')
        for texte in ('/cockpit:conflits', '/cockpit:conflits-rattrapage', '/cockpit:conflits-rattrapage préparer'):
            self.assertTrue(re.fullmatch(mcp.COPIE_MOTIF, texte), texte)
        for texte in ('/cockpit:conflits rattrapage', '/cockpit:conflits préparer', '/cockpit:conflits; rm -rf'):
            self.assertFalse(re.fullmatch(mcp.COPIE_MOTIF, texte), texte)
        page = PAGE.read_text(encoding='utf-8')
        self.assertNotIn('"/cockpit:conflits rattrapage"', page)
        self.assertNotIn('"/cockpit:conflits préparer"', page)
        self.assertIn('r && r.rattrapage', page)

    def test_only_the_paid_survey_is_locked(self):
        allow = (ROOT / '.github' / 'auto-invocable-skills').read_text(encoding='utf-8')
        self.assertTrue(re.search(r'^conflits\s+#', allow, re.M))
        self.assertFalse(re.search(r'^conflits-rattrapage\b', allow, re.M))


@unittest.skipUnless(shutil.which('node'), 'node absent')
class Page(unittest.TestCase):
    A = '/studios/Projet Alpha'

    def run_page(self, **k):
        c = {'ouverts': [], 'illisibles': 0, 'session': None, 'titre_session': 'Projet Alpha · Conflits Studio',
             'commande': '/cockpit:conflits', 'lu': True, 'nouveaux': 0, 'relance': False, 'raison': '',
             'a_traiter': {'evident': 0, 'arbitrage': 0}, 'jours': 0, 'dernier_passage': '16/11/2026', 'journal': [],
             'tranches': 0, 'verification': 'verifie', 'session_studio': 'local_' + '0' * 8 + '-0000-0000-0000-' + '0' * 12}
        c.update(k)
        vue = {'dossier': self.A, 'nom': 'Projet Alpha', 'genere': 0, 'questions': [], 'anciennes': [], 'sujets': [],
               'tiers': [], 'journal': [], 'conflits': c}
        payload = {'lignes': [], 'projets': [{'studio': 'Projet Alpha', 'dossier': self.A, 'nom': 'Projet Alpha'}],
                   'projet': vue, 'cliquer': [['data-projet', self.A], ['data-vue-conflits', 'conflits']]}
        with tempfile.TemporaryDirectory() as d:
            data = pathlib.Path(d) / 'payload.json'
            data.write_text(json.dumps(payload, ensure_ascii=False))
            r = subprocess.run([shutil.which('node'), str(RUNNER), str(PAGE), str(data)], capture_output=True, text=True,
                               timeout=60, stdin=subprocess.DEVNULL)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        return json.loads(r.stdout)['projetConflits']

    def test_a_missed_day_is_said_and_never_up_to_date(self):
        texte = ("Aucune passe lancée depuis le 16/11 : le point du matin ne tourne que si l'application est ouverte ; "
                 "après 11 h, la prochaine session la lance. Dernier passage complet : le 16/11. 1 jour ouvré sans "
                 "passe complète ; le prochain matin rattrape tout.")
        html = self.run_page(relecture={'etat': 'manquee', 'a_jour': False, 'le': '', 'sujets_relus': 0, 'texte': texte,
                                        'jours_sans_passe': 1, 'rattrapage': False})
        self.assertIn('Aucune passe lancée depuis le 16/11', html)
        self.assertNotIn('Studio à jour', html)


if __name__ == '__main__':
    unittest.main()
