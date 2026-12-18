"""Tests of what the rangement hands to a session (hooks/rangement.py, 0.2.1, PM, 2026-12-18):
python3 -m unittest discover -s tests

Nothing is ever listed in a working session any more (until 0.2.0, a numbered question once a day, one line per
session: intrusive). Under the standing agreement the finished precise work goes in a silent pass; what needs the PM's
opinion waits in the block of Mon Studio; at most every 14 days, when 10 sessions or more wait there, one line links
it. Sessions, titles and folders are made up."""
import _isolation  # noqa: F401 (HOME and env point to a temp folder)
import importlib.util
import json
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'hooks'))


def charger(nom, chemin):
    spec = importlib.util.spec_from_file_location(nom, chemin)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


rg = charger('rangement_propose', ROOT / 'hooks' / 'rangement.py')
fq = charger('format_questions_propose', ROOT / 'hooks' / 'format_questions.py')
parc = charger('parc_propose', ROOT / 'skills' / 'mon-studio' / 'scripts' / 'parc.py')

NOW = 2_000_000_000.0
ICI = 'local_00000000-0000-0000-0000-0000000000e1'
A = 'local_00000000-0000-0000-0000-0000000000a1'
B = 'local_00000000-0000-0000-0000-0000000000b2'
MERE = 'local_00000000-0000-0000-0000-0000000000f0'


class Base(unittest.TestCase):
    def setUp(self):
        self.d = pathlib.Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.d)
        parc_dir = self.d / 'parc'
        parc_dir.mkdir()
        self.cartes = self.d / 'app' / 'compte' / 'org'
        self.cartes.mkdir(parents=True)
        for nom, val in (('INTERNAL', parc_dir), ('STATE', parc_dir / 'cockpit.json'),
                         ('OUT', parc_dir / 'rangement.json'), ('PROPOSE', parc_dir / 'rangement-propose.json'),
                         ('RANGER_CLICS', parc_dir / 'ranger.json'), ('GARDEES', parc_dir / 'rangement-gardees.json'),
                         ('RAPPEL_MIN', 2)):
            ancien = getattr(rg, nom)
            setattr(rg, nom, val)
            self.addCleanup(setattr, rg, nom, ancien)
        self.parc_dir = parc_dir
        ancien_jour = rg.JOURNEE
        rg.JOURNEE = (0, 24)   # NOW falls at night in Paris: the hours of the day have their own tests
        self.addCleanup(setattr, rg, 'JOURNEE', ancien_jour)
        env = {'MON_STUDIO_APP_SESSIONS': str(self.d / 'app'), 'CLAUDE_CODE_HOST_SESSION_ID': ICI}
        anciens = {k: os.environ.get(k) for k in env}
        os.environ.update(env)
        self.addCleanup(self.restaurer, anciens)
        self.ecrire('cockpit.json', {})
        self.ecrire('rangement.json', {'calcule': NOW - 600, 'a_ranger': [
            {'id': A, 'titre': 'Alpha · Vérifier un lien',
             'raison': 'lancée par « Alpha · Suivi », rapport rendu, rien à trancher, inactive depuis 30 h'},
            {'id': B, 'titre': 'Beta · Relire une note',
             'raison': 'marquée [jetable], rapport rendu, rien à trancher, inactive depuis 50 h'}]})
        self.carte(ICI, title='Alpha · Fil rouge', lastActivityAt=NOW * 1000)
        self.carte(A, title='Alpha · Vérifier un lien', lastActivityAt=(NOW - 30 * 3600) * 1000,
                   spawnedFrom={'sessionId': MERE})
        self.carte(B, title='Beta · Relire une note', lastActivityAt=(NOW - 50 * 3600) * 1000)

    @staticmethod
    def restaurer(anciens):
        for k, v in anciens.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v

    def ecrire(self, nom, objet):
        (self.parc_dir / nom).write_text(json.dumps(objet), encoding='utf-8')

    def carte(self, sid, **kw):
        (self.cartes / f'{sid}.json').write_text(json.dumps(dict({'sessionId': sid}, **kw)), encoding='utf-8')

    def proposer(self, entree=None, maintenant=NOW):
        return rg.proposer(entree if entree is not None else {'prompt': 'Fais le point sur Alpha.'}, maintenant)


class Rappel(Base):
    """Without the standing agreement nothing is archived from a session: the sessions wait in the block of Mon
    Studio, and one line, at most every 14 days, says how many and links the block (PM, Q1, 2026-12-18)."""

    def test_one_line_never_the_list_nor_a_question(self):
        self.ecrire('cockpit.json', {'page': 'https://claude.ai/artifact/AbC-123'})
        t = self.proposer()
        self.assertIn('2 sessions pourraient être rangées : [les traiter dans Mon Studio]'
                      '(https://claude.ai/artifact/AbC-123).', t)
        for absent in (A, B, 'Alpha · Vérifier', 'Qn', 'archive_session', 'confirmer'):
            self.assertNotIn(absent, t)

    def test_the_line_is_no_numbered_question_and_asks_nothing(self):
        ligne = rg.ligne_rappel(12, 'https://claude.ai/artifact/AbC-123')
        self.assertNotIn('?', ligne)
        self.assertEqual(ligne.count('\n'), 0)
        msg = 'Fait.\n\n' + ligne + '\n\nRien à faire de ton côté.'
        self.assertEqual([it for it in parc.a_trancher(msg)[0] if it.get('num')], [])

    def test_without_a_known_page_the_words_alone(self):
        self.assertIn('2 sessions pourraient être rangées : les traiter dans Mon Studio.', self.proposer())

    def test_ten_sessions_at_least_by_default(self):
        rg.RAPPEL_MIN = 10
        self.assertEqual(self.proposer(), '')
        self.assertFalse((self.parc_dir / 'rangement-propose.json').exists())

    def test_every_two_weeks_at_most(self):
        self.assertTrue(self.proposer())
        for jours in (0.01, 1, 13):
            self.ecrire('rangement.json', dict(json.loads((self.parc_dir / 'rangement.json').read_text()),
                                               calcule=NOW + jours * 86400 - 60))
            self.assertEqual(self.proposer(maintenant=NOW + jours * 86400), '', jours)
        self.ecrire('rangement.json', dict(json.loads((self.parc_dir / 'rangement.json').read_text()),
                                           calcule=NOW + 14 * 86400 - 60))
        self.assertTrue(self.proposer(maintenant=NOW + 14 * 86400))

    def test_a_session_the_pm_kept_is_not_counted(self):
        self.ecrire('rangement-gardees.json', {A: {'titre': 'x', 'quand': NOW - 86400}})
        self.assertEqual(self.proposer(), '')   # one left, under the threshold of 2
        self.ecrire('rangement-gardees.json', {A: {'titre': 'x', 'quand': NOW - 31 * 86400}})
        self.assertTrue(self.proposer())        # kept 30 days only

    def test_nothing_at_night(self):
        rg.JOURNEE = (8, 20)
        nuit = 1_999_990_800.0   # 2033-05-18 00:00 in Paris
        self.ecrire('rangement.json', dict(json.loads((self.parc_dir / 'rangement.json').read_text()), calcule=nuit - 60))
        self.carte(A, title='x', lastActivityAt=(nuit - 30 * 3600) * 1000, spawnedFrom={'sessionId': MERE})
        self.carte(B, title='x', lastActivityAt=(nuit - 50 * 3600) * 1000)
        os.environ['TZ'] = 'Europe/Paris'
        self.addCleanup(os.environ.pop, 'TZ', None)
        import time as _t
        _t.tzset()
        self.addCleanup(_t.tzset)
        self.assertEqual(self.proposer(maintenant=nuit), '')

    def test_preview_notes_nothing(self):
        self.assertTrue(rg.proposer({}, NOW, apercu=True))
        self.assertFalse((self.parc_dir / 'rangement-propose.json').exists())

    def test_silent_outside_the_desktop_app(self):
        os.environ.pop('CLAUDE_CODE_HOST_SESSION_ID')
        self.assertEqual(self.proposer(), '')

    def test_silent_when_switched_off(self):
        for etat in ({'rangement_propose': False}, {'rangement_auto': False}, {'disabled': True}):
            self.ecrire('cockpit.json', etat)
            self.assertEqual(self.proposer(), '', etat)
        self.assertFalse((self.parc_dir / 'rangement-propose.json').exists())

    def test_silent_in_a_session_started_by_another(self):
        self.carte(ICI, title='x', lastActivityAt=NOW * 1000, spawnedFrom={'sessionId': MERE})
        self.assertEqual(self.proposer(), '')
        self.carte(ICI, title='x', lastActivityAt=NOW * 1000, spawnedFrom={'sessionId': MERE}, lineageDetached=True)
        self.assertTrue(self.proposer())

    def test_silent_on_a_message_from_another_session_or_the_app(self):
        for p in ('<cross-session-message from="x">fini</cross-session-message>', '<side-sessions-event>…',
                  '<task-notification>…'):
            self.assertEqual(self.proposer({'prompt': p}), '', p)

    def test_silent_in_a_scheduled_run_or_an_unknown_card(self):
        self.carte(ICI, title='x', scheduledTaskId='point-du-matin')
        self.assertEqual(self.proposer(), '')
        (self.cartes / f'{ICI}.json').unlink()
        self.assertEqual(self.proposer(), '')

    def test_archived_or_active_sessions_are_not_counted(self):
        self.carte(A, title='x', isArchived=True)
        self.carte(B, title='x', lastActivityAt=NOW * 1000)   # active since the list was computed
        self.assertEqual(self.proposer(), '')

    def test_this_session_is_not_counted(self):
        self.ecrire('rangement.json', {'calcule': NOW - 600, 'a_ranger': [{'id': ICI, 'titre': 'x', 'raison': 'r'},
                                                                         {'id': A, 'titre': 'x', 'raison': 'r'}]})
        self.assertEqual(self.proposer(), '')

    def test_old_list_is_not_used(self):
        self.ecrire('rangement.json', dict(json.loads((self.parc_dir / 'rangement.json').read_text()),
                                           calcule=NOW - 2 * 86400))
        self.assertEqual(self.proposer(), '')

    def test_hook_entry_point_prints_the_line(self):
        self.ecrire('rangement.json', dict(json.loads((self.parc_dir / 'rangement.json').read_text()),
                                           calcule=NOW - 60))
        self.assertIn('2 sessions pourraient être rangées',
                      rg.hook({'prompt': 'Bonjour', 'cwd': str(pathlib.Path.home() / 'Mon Studio')}, NOW))


class AvecAccord(Base):
    """With the standing agreement the finished precise work goes in a pass, silent in the session (PM, Q3,
    2026-12-18: « seulement dans Mon Studio »); a session that carries `demander` never goes without asking."""

    def setUp(self):
        super().setUp()
        self.ecrire('cockpit.json', {'rangement_sans_demander': True})
        self.ecrire('rangement.json', {'calcule': NOW - 600, 'a_ranger': [
            {'id': A, 'titre': 'Alpha · Vérifier un lien',
             'raison': 'lancée par « Alpha · Suivi », rapport rendu, rien à trancher, inactive depuis 30 h'},
            {'id': B, 'titre': 'Beta · Relire une note', 'demander': 'fil rouge, tu y es revenu plusieurs jours',
             'raison': 'ouverte par toi, rapport rendu, rien à trancher, inactive depuis 50 h'}]})

    def test_silent_pass_of_the_finished_work_only(self):
        t = self.proposer()
        self.assertIn('accord permanent', t)
        self.assertIn(f'confirmer --ids {A}', t)
        self.assertIn("N'en dis rien dans ta réponse : ni ligne, ni liste, ni question", t)
        self.assertNotIn(B, t)
        for absent in ('Qn', 'Rangé :', 'pourraient être rangées'):
            self.assertNotIn(absent, t)
        etat = json.loads((self.parc_dir / 'rangement-propose.json').read_text())
        self.assertEqual(etat['ids'], [A])
        self.assertEqual(etat['quand'], NOW)

    def test_once_an_hour(self):
        self.assertTrue(self.proposer())
        self.assertEqual(self.proposer(maintenant=NOW + 600), '')
        self.assertIn(A, self.proposer(maintenant=NOW + 3601))

    def test_a_session_the_pm_kept_never_goes(self):
        self.ecrire('rangement-gardees.json', {A: {'titre': 'x', 'quand': NOW - 60}})
        self.assertEqual(self.proposer(), '')

    def test_the_reminder_counts_only_what_needs_the_pm(self):
        calcul = json.loads((self.parc_dir / 'rangement.json').read_text())
        calcul['a_ranger'].append({'id': MERE, 'titre': 'Gamma', 'demander': 'ouverte par toi', 'raison': 'r'})
        self.ecrire('rangement.json', calcul)
        self.carte(MERE, title='Gamma', lastActivityAt=(NOW - 50 * 3600) * 1000)
        t = self.proposer()
        silencieuse, _, rappel = t.partition('rappel de rangement')
        self.assertIn(f'confirmer --ids {A}', silencieuse)
        self.assertIn('2 sessions pourraient être rangées', rappel)
        self.assertNotIn(A, rappel)


class DetailDuBloc(unittest.TestCase):
    """What a line of the block unfolds (PM, Q2, 2026-12-18): why it is there, what it asked, the suite announced."""

    def test_the_questions_it_left_and_why_it_is_there(self):
        texte = ("Fait.\n\nÀ trancher\n\nQ4 · Envoyer le mail ? : Tu l'envoies depuis Gmail.\n\n"
                 "Q5 · Garder la ligne ? : Elle reste au tableau.\n")
        f = {'texte': texte, 'activite': NOW - 20 * 86400, 'parent': None, 'humains': 2, 'jours_pm': 1}
        d = rg.detail_du_bloc(f, 'ouverte par toi, sa question est restée sans réponse', 'sa question est restée '
                              'sans réponse (« Q4 · Envoyer le mail »)', NOW, parc)
        self.assertEqual(d['attend'], ['Q4 · Envoyer le mail ?', 'Q5 · Garder la ligne ?'])
        self.assertIn('sans activité depuis 20 jours', d['clair'])
        self.assertFalse(d['sous'])
        self.assertNotIn('suite', d)

    def test_a_suite_and_a_main_thread(self):
        f = {'texte': 'Rapport rendu. La passe reste à jouer avec toi lundi.\n\nRien à faire de ton côté.',
             'activite': NOW - 9 * 86400, 'parent': 'local_x', 'humains': 0, 'jours_pm': 5}
        d = rg.detail_du_bloc(f, 'lancée par « Alpha », rapport rendu', 'son dernier message annonçait une suite',
                              NOW, parc)
        self.assertIn('reste à jouer avec toi', d['suite'])
        self.assertTrue(d['sous'])
        self.assertNotIn('attend', d)


class Confirmer(Base):
    def test_notes_the_sessions_in_ranger_json_like_the_button(self):
        r = rg.confirmer(NOW)
        self.assertEqual([x['id'] for x in r['a_archiver']], [A, B])
        clics = json.loads((self.parc_dir / 'ranger.json').read_text())
        self.assertEqual(set(clics), {A, B})
        self.assertEqual(clics[A]['quand'], NOW)

    def test_a_session_active_again_leaves_the_list(self):
        self.carte(A, title='x', lastActivityAt=NOW * 1000)
        r = rg.confirmer(NOW)
        self.assertEqual([x['id'] for x in r['a_archiver']], [B])
        self.assertIn('redevenue active', r['gardees'][0]['raison'])

    def test_only_the_named_sessions(self):
        self.assertEqual([x['id'] for x in rg.confirmer(NOW, ids=[B])['a_archiver']], [B])

    def test_maximum_one_for_the_trial(self):
        self.assertEqual(len(rg.confirmer(NOW, maximum=1)['a_archiver']), 1)

    def test_a_worktree_with_unmerged_work_is_kept(self):
        repo = self.d / 'depot'
        repo.mkdir()

        def git(*a, cwd=repo):
            subprocess.run(['git', '-C', str(cwd), '-c', 'user.name=t', '-c', 'user.email=t@t', *a],
                           check=True, capture_output=True)
        git('init', '-b', 'main')
        (repo / 'a.md').write_text('un\n')
        git('add', '.')
        git('commit', '-m', 'base')
        wt = self.d / 'wt'
        git('worktree', 'add', '-b', 'essai', str(wt))
        (wt / 'a.md').write_text('un\ndeux\n')
        git('commit', '-am', 'travail', cwd=wt)
        self.carte(A, title='x', lastActivityAt=(NOW - 30 * 3600) * 1000, worktreePath=str(wt))
        r = rg.confirmer(NOW)
        self.assertEqual([x['id'] for x in r['a_archiver']], [B])
        self.assertIn('main', r['gardees'][0]['raison'])
        git('merge', 'essai')
        self.assertEqual([x['id'] for x in rg.confirmer(NOW)['a_archiver']], [A, B])

    def test_unknown_card_is_kept(self):
        (self.cartes / f'{A}.json').unlink()
        r = rg.confirmer(NOW)
        self.assertEqual([x['id'] for x in r['a_archiver']], [B])
        self.assertIn('doute', r['gardees'][0]['raison'])


class Interrupteurs(unittest.TestCase):
    def test_install_switches(self):
        src = (ROOT / 'skills' / 'mon-studio' / 'scripts' / 'install.py').read_text(encoding='utf-8')
        self.assertIn("'rangement-propose': 'rangement_propose'", src)
        self.assertIn("'rangement-sans-demander': 'rangement_sans_demander'", src)


if __name__ == '__main__':
    unittest.main()
