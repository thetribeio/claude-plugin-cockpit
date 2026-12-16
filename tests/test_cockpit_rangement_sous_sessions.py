"""Tests of the rangement of the sessions Claude starts itself (hooks/rangement.py, 0.3.35, PM, 2026-11-30):
python3 -m unittest discover -s tests

They go shortly after their work is done; the PM answers in the session that asks him; an open question always keeps
its session; the sessions he opened himself never move. Sessions, titles and folders are made up."""
import _isolation  # noqa: F401 (HOME and env point to a temp folder)
import importlib.util
import json
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import time
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'hooks'))


def charger(nom, chemin):
    spec = importlib.util.spec_from_file_location(nom, chemin)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


rg = charger('rangement_sous', ROOT / 'hooks' / 'rangement.py')
parc = charger('parc_sous', ROOT / 'skills' / 'mon-studio' / 'scripts' / 'parc.py')

NOW = 2_000_000_000.0
FILLE = 'local_00000000-0000-0000-0000-0000000000a1'
MERE = 'local_00000000-0000-0000-0000-0000000000f0'
ICI = 'local_00000000-0000-0000-0000-0000000000e1'
FINI = 'Le lien est vérifié : il ouvre la bonne page.'


def finie(**kw):
    f = {'id': FILLE, 'titre': 'Alpha · Vérifier un lien', 'parent': MERE, 'parent_titre': 'Alpha · Suivi',
         'jetable': False, 'detachee': False, 'epinglee': False, 'exemptee': False, 'humains': 0, 'repondu': True,
         'etat': 'attend', 'texte': FINI + '\n\nRien à faire de ton côté.', 'prio': None, 'carte': False,
         'encadre': False, 'besoin': False, 'au_tableau': False, 'activite': NOW - 3 * 3600, 'dossier_sale': False,
         'dossier_partage': False, 'filles_en_route': False}
    f.update(kw)
    return f


def juge(**kw):
    return rg.juger(finie(**kw), rg.HEURES_DEFAUT, NOW, parc)


class RienAFaire(unittest.TestCase):
    """1. The closing « Rien à faire de ton côté » prevails over the app's summary, the priority and the board line."""

    def test_the_closing_line_is_recognised(self):
        for t in (FINI + '\n\nRien à faire de ton côté.', FINI + "\n\nRien d'autre à faire de ton côté.",
                  FINI + '\n\n**Rien à faire de ton côté.**', FINI + " Rien d’autre à faire de ton côté pour l'instant.",
                  FINI + '\n\nRien de nouveau à faire de ton côté.',
                  FINI + '\n\nRien à faire de ton côté : tout est enregistré au Studio.',
                  'Done.\n\nNothing to do on your side.'):
            self.assertTrue(rg.finit_par_rien_a_faire(t), t)

    def test_not_under_a_condition_an_exception_or_in_the_middle(self):
        for t in (FINI + '\n\nSi le lien marche, rien à faire de ton côté.',
                  FINI + '\n\nRien à faire de ton côté, sauf Q22.',
                  FINI + '\n\nRien à faire de ton côté : sauf relire la note.',
                  'Rien à faire de ton côté.\n\nJe l’envoie ?', FINI, ''):
            self.assertFalse(rg.finit_par_rien_a_faire(t), t)

    def test_prevails_over_the_summary_the_priority_and_the_board(self):
        for kw in ({'besoin': True}, {'prio': 1}, {'au_tableau': True}, {'besoin': True, 'prio': 2, 'au_tableau': True}):
            self.assertTrue(juge(**kw)[0], kw)
            self.assertFalse(juge(texte=FINI, **kw)[0], kw)   # without the closing line they still keep it

    def test_an_open_question_still_keeps_the_session(self):
        for kw in ({'texte': FINI + '\n\n**À trancher**\n\nQ3 · Envoi : je propose lundi.\n\nRien à faire de ton côté.'},
                   {'texte': FINI + '\n\nEncore ouvert : Q3 · Envoi (lundi ou mardi).\n\nRien d’autre à faire de ton côté.'},
                   {'carte': True}, {'encadre': True}):
            ok, why = juge(**kw)
            self.assertFalse(ok, kw)
            self.assertIn('question', why)

    def test_a_session_the_pm_opened_is_judged_like_the_others(self):
        ok, why = juge(parent=None, parent_titre=None, jetable=False, humains=1, activite=NOW - 30 * 3600)
        self.assertTrue(ok)
        self.assertIn('ouverte par toi', why)


class RemonteeAuPremierNiveau(unittest.TestCase):
    """2. A daughter moved to the top level follows the same rule."""

    def test_finished_is_archived_open_question_is_kept(self):
        self.assertTrue(juge(detachee=True)[0])
        self.assertFalse(juge(detachee=True, besoin=True, texte=FINI)[0])
        self.assertFalse(juge(detachee=True, humains=2, repondu=False)[0])


class Seuil(unittest.TestCase):
    """4. A few hours of quiet, a setting, 2 by default."""

    def test_two_hours_by_default(self):
        self.assertEqual(rg.HEURES_DEFAUT, 2)
        self.assertTrue(juge(activite=NOW - 2 * 3600 - 60)[0])
        ok, why = juge(activite=NOW - 3600)
        self.assertFalse(ok)
        self.assertIn('seuil 2 h', why)

    def test_the_setting_takes_half_hours(self):
        d = pathlib.Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, d)
        ancien = rg.STATE
        rg.STATE = d / 'cockpit.json'
        self.addCleanup(setattr, rg, 'STATE', ancien)
        for val, attendu in ((0.5, 0.5), (6, 6), (0, 2), (-1, 2), (True, 2), ('3', 2)):
            rg.STATE.write_text(json.dumps({'rangement_heures': val}))
            self.assertEqual(rg.reglages(), (True, attendu), val)


def transcript(chemin, fin, age_s):
    """A brief from another session, then Claude's last message `fin`; the file is `age_s` old."""
    lignes = [{'type': 'user', 'message': {'role': 'user', 'content': 'Background: vérifie le lien.'}},
              {'type': 'assistant', 'message': {'id': 'm1', 'role': 'assistant', 'model': 'm', 'stop_reason': 'end_turn',
                                                'content': [{'type': 'text', 'text': fin}]}}]
    pathlib.Path(chemin).write_text('\n'.join(json.dumps(o) for o in lignes) + '\n', encoding='utf-8')
    os.utime(chemin, (NOW - age_s, NOW - age_s))


class FauxParc:
    """The real parc for reading a transcript; Mon Studio itself shows none of these sessions (a project hidden by the
    PM), as `construire` gives them to rangement."""

    def __init__(self, cartes, index):
        self.cartes, self.index = cartes, index

    def charger_cache(self):
        return {'transcripts': {}, 'fiches': {}}

    def construire(self, *_a):
        return {'_sessions': [], 'tableau': [], 'anciennes': []}

    def dossiers_app(self):
        return [self.cartes]

    def index_transcripts(self):
        return self.index

    def __getattr__(self, nom):
        return getattr(parc, nom)


class Releve(unittest.TestCase):
    """3. A session Mon Studio does not read is read here, not kept as a doubt; 5. a worktree whose branch is not in
    main is kept from the list itself, with the same check as `confirmer`."""

    def setUp(self):
        self.d = pathlib.Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.d)
        self.cartes = self.d / 'cartes'
        self.cartes.mkdir()
        self.index = {}
        ancien = rg.STATE
        rg.STATE = self.d / 'cockpit.json'   # absent: default settings
        self.addCleanup(setattr, rg, 'STATE', ancien)

    def session(self, sid, fin, age_s, **carte):
        t = self.d / f'{sid}.jsonl'
        transcript(t, fin, age_s)
        self.index['cli-' + sid] = str(t)
        (self.cartes / f'{sid}.json').write_text(json.dumps(dict({
            'sessionId': sid, 'cliSessionId': 'cli-' + sid, 'title': 'Alpha · ' + sid[-2:],
            'lastActivityAt': (NOW - age_s) * 1000, 'spawnedFrom': {'sessionId': MERE}}, **carte)))

    def releve(self):
        return {f['id']: (ok, why) for f, ok, why in rg.releve(NOW, FauxParc(self.cartes, self.index))}

    def test_an_old_session_mon_studio_does_not_read_is_judged(self):
        self.session(FILLE, FINI + '\n\nRien à faire de ton côté.', 20 * 86400)
        self.session(ICI, FINI + '\n\n**À trancher**\n\nQ3 · Envoi : je propose lundi ? 1) lundi 2) mardi', 20 * 86400)
        r = self.releve()
        self.assertTrue(r[FILLE][0], r[FILLE])
        self.assertTrue(r[ICI][0])      # 20 days without an answer: put to the PM, never archived alone (Q4, 2026-12-16)
        self.assertIn('sa question', r[ICI][1])

    def git(self, *a, cwd):
        subprocess.run(['git', '-C', str(cwd), '-c', 'user.name=t', '-c', 'user.email=t@t', *a], check=True,
                       capture_output=True)

    def test_a_worktree_whose_branch_is_not_in_main_is_not_listed(self):
        repo = self.d / 'depot'
        repo.mkdir()
        self.git('init', '-b', 'main', cwd=repo)
        (repo / 'a.md').write_text('un\n')
        self.git('add', '.', cwd=repo)
        self.git('commit', '-m', 'base', cwd=repo)
        wt = self.d / 'wt'
        self.git('worktree', 'add', '-b', 'essai', str(wt), cwd=repo)
        (wt / 'a.md').write_text('un\ndeux\n')
        self.git('commit', '-am', 'travail', cwd=wt)
        self.session(FILLE, FINI + '\n\nRien à faire de ton côté.', 5 * 3600, worktreePath=str(wt), cwd=str(wt))
        ok, why = self.releve()[FILLE]
        self.assertFalse(ok)
        self.assertIn('main', why)
        self.git('merge', 'essai', cwd=repo)
        self.assertTrue(self.releve()[FILLE][0])


class Passe(unittest.TestCase):
    """4. With the standing agreement, a pass at the PM's message, at most once an hour, in the day; a question
    (without the agreement) stays once a day."""

    def setUp(self):
        self.d = pathlib.Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.d)
        p = self.d / 'parc'
        p.mkdir()
        self.cartes = self.d / 'app' / 'compte' / 'org'
        self.cartes.mkdir(parents=True)
        for nom, val in (('INTERNAL', p), ('STATE', p / 'cockpit.json'), ('OUT', p / 'rangement.json'),
                         ('PROPOSE', p / 'rangement-propose.json'), ('RANGER_CLICS', p / 'ranger.json')):
            ancien = getattr(rg, nom)
            setattr(rg, nom, val)
            self.addCleanup(setattr, rg, nom, ancien)
        self.p = p
        env = {'MON_STUDIO_APP_SESSIONS': str(self.d / 'app'), 'CLAUDE_CODE_HOST_SESSION_ID': ICI}
        anciens = {k: os.environ.get(k) for k in env}
        os.environ.update(env)
        self.addCleanup(lambda: [os.environ.pop(k, None) if v is None else os.environ.__setitem__(k, v)
                                 for k, v in anciens.items()])
        self.matin = time.mktime((2033, 5, 18, 10, 0, 0, 0, 0, -1))   # 10 h, local time
        (p / 'cockpit.json').write_text(json.dumps({'rangement_sans_demander': True}))
        self.carte(ICI, title='Alpha · Fil rouge', lastActivityAt=self.matin * 1000)
        self.carte(FILLE, title='Alpha · Vérifier un lien', lastActivityAt=(self.matin - 4 * 3600) * 1000,
                   spawnedFrom={'sessionId': MERE})
        self.liste(self.matin - 600)

    def carte(self, sid, **kw):
        (self.cartes / f'{sid}.json').write_text(json.dumps(dict({'sessionId': sid}, **kw)))

    def liste(self, quand):
        (self.p / 'rangement.json').write_text(json.dumps({'calcule': quand, 'a_ranger': [
            {'id': FILLE, 'titre': 'Alpha · Vérifier un lien',
             'raison': 'lancée par « Alpha · Suivi », rapport rendu, rien à trancher, inactive depuis 4 h'}]}))

    def proposer(self, quand):
        return rg.proposer({'prompt': 'Fais le point.'}, quand)

    def test_at_most_once_an_hour_in_the_day(self):
        t = self.proposer(self.matin)
        self.assertIn('accord permanent', t)
        self.assertIn(f'#{FILLE}', t)
        self.assertIn('Rangé :', t)
        self.assertEqual(self.proposer(self.matin + 1800), '')          # within the hour
        self.liste(self.matin + 3600)
        self.assertTrue(self.proposer(self.matin + 3700))               # the next hour, same day
        self.liste(self.matin + 11 * 3600)
        self.assertEqual(self.proposer(self.matin + 11 * 3600 + 60), '')   # 21 h: nothing at night
        self.liste(self.matin - 3 * 3600)
        self.assertEqual(self.proposer(self.matin - 3 * 3600 + 60), '')    # 7 h

    def test_a_question_stays_once_a_day(self):
        (self.p / 'cockpit.json').write_text(json.dumps({}))
        self.assertIn('Qn · Ranger 1 session finie ?', self.proposer(self.matin))
        self.liste(self.matin + 2 * 3600)
        self.assertEqual(self.proposer(self.matin + 2 * 3600 + 60), '')

    def test_the_pm_kept_one_it_is_not_archived_without_asking(self):
        (self.p / 'cockpit.json').write_text(json.dumps({}))
        self.assertTrue(self.proposer(self.matin))                      # put to the PM as a question, he keeps it
        (self.p / 'cockpit.json').write_text(json.dumps({'rangement_sans_demander': True}))
        self.liste(self.matin + 2 * 3600)
        self.assertEqual(self.proposer(self.matin + 2 * 3600 + 60), '')


class Description(unittest.TestCase):
    def test_hooks_json_and_changelog_say_it(self):
        desc = json.loads((ROOT / 'hooks' / 'hooks.json').read_text(encoding='utf-8'))['description']
        self.assertIn('une fois par heure', desc)
        log = (ROOT / 'CHANGELOG.md').read_text(encoding='utf-8')
        self.assertIn('Rien à faire de ton côté', log)


if __name__ == '__main__':
    unittest.main()
