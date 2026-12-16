"""Tests of hooks/rangement.py: only a finished one-action session is archived, never a dialogue, never on a doubt.
python3 -m unittest discover -s tests"""
import _isolation  # noqa: F401 (HOME and env point to a temp folder)
import importlib.util
import json
import os
import pathlib
import shutil
import subprocess
import tempfile
import time
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]


def charger(nom, chemin):
    spec = importlib.util.spec_from_file_location(nom, chemin)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


rg = charger('rangement', ROOT / 'hooks' / 'rangement.py')
parc = charger('parc', ROOT / 'skills' / 'mon-studio' / 'scripts' / 'parc.py')

NOW = 2_000_000_000.0
H = 24


def finie(**kw):
    """The facts of a session that passes every guard."""
    f = {'id': 'local_aaaa', 'titre': 'Alpha · Vérifier un lien', 'parent': 'local_mere', 'parent_titre': 'Alpha · Suivi',
         'jetable': False, 'detachee': False, 'epinglee': False, 'exemptee': False, 'humains': 0, 'repondu': True,
         'etat': 'attend',
         'texte': 'Le lien est vérifié : il ouvre la bonne page.\n\nRien à faire de ton côté.', 'prio': None,
         'carte': False, 'encadre': False, 'besoin': False, 'au_tableau': False, 'activite': NOW - 30 * 3600,
         'dossier_sale': False, 'dossier_partage': False, 'filles_en_route': False}
    f.update(kw)
    return f


class Verdict(unittest.TestCase):
    def juge(self, **kw):
        return rg.juger(finie(**kw), H, NOW, parc)

    def test_finished_daughter_is_archived_with_its_reason(self):
        ok, why = self.juge()
        self.assertTrue(ok)
        self.assertIn('Alpha · Suivi', why)

    def test_marked_session_without_mother_is_archived(self):
        self.assertTrue(self.juge(parent=None, parent_titre=None, jetable=True)[0])

    def test_a_session_the_pm_opened_is_only_put_to_him(self):
        # PM, Q3, 2026-12-15: rangeable with the same guards, after 24 h, and only ever as a question.
        f = finie(parent=None, parent_titre=None, jetable=False, humains=1, repondu=True)
        ok, why = rg.juger(f, 2, NOW, parc)
        self.assertTrue(ok)
        self.assertIn('ouverte par toi', why)
        self.assertEqual(rg.motif_question(f), 'ouverte par toi')
        self.assertFalse(rg.juger(dict(f, activite=NOW - 10 * 3600), 2, NOW, parc)[0])   # 24 h for those

    def test_daughter_where_claude_answered_the_pm_last_is_archived(self):
        self.assertTrue(self.juge(humains=3, repondu=True)[0])

    def test_never_when_the_pm_last_message_is_unanswered(self):
        ok, why = self.juge(humains=1, repondu=False)
        self.assertFalse(ok)
        self.assertIn('attend la réponse', why)

    def test_daughter_answered_still_needs_every_other_guard(self):
        for kw in ({'texte': 'Fait.\n\nJe l’envoie ?'}, {'activite': NOW - 3600}, {'au_tableau': True, 'texte': 'Fait.'},
                   {'dossier_sale': True}, {'filles_en_route': True}, {'epinglee': True},
                   {'titre': '📬 Alpha'}, {'texte': 'Encore à faire : relire.'}, {'etat': 'main'}):
            self.assertFalse(self.juge(humains=2, repondu=True, **kw)[0], kw)

    def test_a_marked_session_the_pm_wrote_in_is_asked_like_his_own(self):
        f = finie(parent=None, parent_titre=None, jetable=True, humains=1, repondu=True)
        self.assertTrue(self.juge(parent=None, parent_titre=None, jetable=True, humains=1, repondu=True)[0])
        self.assertEqual(rg.motif_question(f), 'ouverte par toi')
        self.assertEqual(rg.motif_question(finie(parent=None, parent_titre=None, jetable=True)), '')

    def test_a_session_the_pm_opened_never_moves_while_his_message_waits(self):
        ok, why = self.juge(parent=None, parent_titre=None, humains=4, repondu=False)
        self.assertFalse(ok)
        self.assertIn('attend la réponse', why)

    def test_daughter_never_goes_without_asking(self):
        self.assertEqual(rg.motif_question(finie()), '')

    def test_never_a_mailbox_title(self):
        self.assertFalse(self.juge(titre='📬 Alpha · Boîte')[0])

    def test_never_pinned(self):
        self.assertFalse(self.juge(epinglee=True)[0])

    def test_never_exempted_in_the_app(self):
        self.assertFalse(self.juge(exemptee=True)[0])

    def test_moved_to_the_top_level_follows_the_same_rule(self):
        # PM, 2026-11-30: until 0.3.34 a daughter moved to the top level (« fil rouge ») was kept for that alone.
        self.assertTrue(self.juge(detachee=True)[0])
        self.assertFalse(self.juge(detachee=True, texte='Fait.\n\nJe l’envoie ?')[0])

    def test_never_while_working_or_stuck(self):
        for etat in ('travaille', 'suspens', 'erreur', 'main', None):
            self.assertFalse(self.juge(etat=etat)[0], etat)

    def test_never_with_a_numbered_question(self):
        self.assertFalse(self.juge(texte='Fait.\n\n**À trancher**\n\nQ3 · Envoi : je propose lundi.')[0])

    def test_never_with_still_open(self):
        self.assertFalse(self.juge(texte='Fait.\n\nEncore ouvert : Q3 · Envoi (lundi ou mardi).')[0])

    def test_never_with_a_final_question_mark(self):
        self.assertFalse(self.juge(texte='Le lien est vérifié.\n\nJe l’envoie à l’équipe ?')[0])

    def test_never_with_an_app_card_question_or_menu(self):
        self.assertFalse(self.juge(carte=True)[0])
        self.assertFalse(self.juge(encadre=True)[0])
        self.assertFalse(self.juge(besoin=True, texte='Le lien est vérifié.')[0])

    def test_never_when_an_action_is_awaited(self):
        self.assertFalse(self.juge(prio=2, texte='Le lien est vérifié.')[0])

    def test_never_when_gestures_are_handed_to_the_pm(self):
        self.assertFalse(self.juge(texte='Pilote poussé.\n\n**Tes gestes**\n- Faire relire les tickets par le lead dev.')[0])
        self.assertFalse(self.juge(texte='Brouillon prêt. À toi de jouer : l’envoyer lundi.')[0])

    def test_never_when_work_is_said_left(self):
        self.assertFalse(self.juge(texte='Vague faite. Encore à faire : réindexer 3 pages.')[0])

    def test_never_with_a_line_on_the_board(self):
        self.assertFalse(self.juge(au_tableau=True, texte='Le lien est vérifié.')[0])

    def test_never_before_the_quiet_hours(self):
        ok, why = self.juge(activite=NOW - 3 * 3600)
        self.assertFalse(ok)
        self.assertIn('seuil', why)

    def test_never_with_unsaved_files_or_an_unreadable_folder(self):
        self.assertFalse(self.juge(dossier_sale=True)[0])
        self.assertFalse(self.juge(dossier_sale=None)[0])

    def test_never_with_a_shared_folder(self):
        self.assertFalse(self.juge(dossier_partage=True)[0])

    def test_never_with_a_daughter_under_way(self):
        self.assertFalse(self.juge(filles_en_route=True)[0])

    def test_never_with_an_unreadable_transcript(self):
        self.assertFalse(self.juge(humains=None)[0])


def ligne(kind=None, texte='', meta=False, tool=False):
    contenu = [{'type': 'tool_result', 'content': 'x'}] if tool else texte
    o = {'type': 'user', 'message': {'role': 'user', 'content': contenu}}
    if kind:
        o['origin'] = {'kind': kind}
    if meta:
        o['isMeta'] = True
    return json.dumps(o)


def reponse(texte):
    contenu = [{'type': 'text', 'text': texte}] if texte else [{'type': 'tool_use', 'name': 'Bash', 'input': {}}]
    return json.dumps({'type': 'assistant', 'message': {'role': 'assistant', 'model': 'm', 'content': contenu}})


class Transcript(unittest.TestCase):
    def ecrire(self, lignes):
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d)
        p = os.path.join(d, 't.jsonl')
        with open(p, 'w', encoding='utf-8') as f:
            f.write('\n'.join(lignes) + '\n')
        return p

    def test_brief_from_a_session_is_not_the_pm(self):
        p = self.ecrire([ligne(None, 'Background (from the session that started this one): vérifier'),
                         ligne(tool=True), ligne('peer', 'Another Claude session sent a message'),
                         ligne(None, 'skill', meta=True)])
        self.assertEqual(rg.humains_et_marqueur(p, parc), (0, False, True))

    def test_pm_message_counts_and_waits_for_claude(self):
        p = self.ecrire([ligne(None, 'Background: vérifier'), reponse('Vérifié.'), ligne('human', 'Et le second lien ?')])
        self.assertEqual(rg.humains_et_marqueur(p, parc), (1, False, False))

    def test_pm_message_answered_after_it(self):
        p = self.ecrire([ligne(None, 'Background: vérifier'), ligne('human', 'Et le second lien ?'),
                         reponse('Le second aussi.'), ligne('peer', 'Another Claude session sent a message')])
        self.assertEqual(rg.humains_et_marqueur(p, parc), (1, False, True))

    def test_tool_call_without_text_is_not_an_answer(self):
        p = self.ecrire([ligne(None, 'Background: vérifier'), ligne('human', 'Et le second ?'), reponse('')])
        self.assertEqual(rg.humains_et_marqueur(p, parc), (1, False, False))

    def test_pasted_brief_with_the_marker_is_not_a_dialogue(self):
        p = self.ecrire([ligne('human', '[jetable] Vérifie ce lien et rends le résultat.')])
        self.assertEqual(rg.humains_et_marqueur(p, parc), (0, True, True))

    def test_unreadable_transcript_is_a_doubt(self):
        self.assertEqual(rg.humains_et_marqueur('/nonexistent/t.jsonl', parc), (None, False, False))


def appel(entree):
    return json.dumps({'type': 'assistant', 'message': {'role': 'assistant', 'model': 'm', 'content': [
        {'type': 'tool_use', 'name': 'Read', 'input': entree}]}})


class EpicPasPousse(unittest.TestCase):
    """A session that worked on the ready-to-dev tickets of an epic stays until they are pushed to Jira."""
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.d)
        self.studio = os.path.join(self.d, 'Drive partagés', '3. Clients', 'ACME (Client)', 'Studio - Client')

    def epic(self, nom, pousse):
        e = os.path.join(self.studio, 'backlog', 'parcours', nom)
        os.makedirs(os.path.join(e, 'pret-a-dev', '05-jira', 'adf'))
        if pousse:
            pathlib.Path(e, 'pret-a-dev', '05-jira', 'cles-jira.json').write_text('{}')
        return e

    def transcript(self, *entrees):
        p = os.path.join(self.d, 't.jsonl')
        pathlib.Path(p).write_text('\n'.join(appel(e) for e in entrees) + '\n', encoding='utf-8')
        return p

    def test_not_pushed_keeps_the_session_with_the_epic_name(self):
        e = self.epic('EPS-002-choisir-son-parcours', False)
        t = self.transcript({'file_path': e + '/pret-a-dev/01-tickets/ticket-2.md'})
        nom = rg.epic_en_attente(t, self.studio)
        self.assertEqual(nom, 'EPS-002-choisir-son-parcours')
        ok, why = rg.juger(finie(epic_attente=nom), H, NOW, parc)
        self.assertFalse(ok)
        self.assertEqual(why, 'tickets de l\'epic EPS-002-choisir-son-parcours pas encore poussés dans Jira')

    def test_pushed_epic_is_archivable(self):
        e = self.epic('EPS-001-choisir-son-service', True)
        t = self.transcript({'file_path': e + '/pret-a-dev/01-tickets/ticket-1.md'})
        nom = rg.epic_en_attente(t, self.studio)
        self.assertEqual(nom, '')
        self.assertTrue(rg.juger(finie(epic_attente=nom), H, NOW, parc)[0])

    def test_path_with_spaces_and_parentheses_inside_a_bash_command(self):
        e = self.epic('EPS-003-x', False)
        t = self.transcript({'command': f'cd "{self.studio}" && cat "{e}/pret-a-dev/02/a.md" | head'},
                            {'command': 'ls ' + e.replace(' ', '\\ ') + '/pret-a-dev'})
        self.assertEqual(rg.epic_en_attente(t, None), 'EPS-003-x')

    def test_relative_path_resolves_against_the_session_folder(self):
        self.epic('EPS-004-y', False)
        t = self.transcript({'file_path': 'backlog/parcours/EPS-004-y/pret-a-dev/a.md'})
        self.assertEqual(rg.epic_en_attente(t, self.studio), 'EPS-004-y')
        self.assertEqual(rg.epic_en_attente(t, None), '')

    def test_epic_folder_gone_keeps_nothing(self):
        t = self.transcript({'file_path': self.studio + '/backlog/x/EPS-009-parti/pret-a-dev/a.md'})
        self.assertEqual(rg.epic_en_attente(t, self.studio), '')

    def test_backlog_plugin_without_epic_folder_keeps_the_session(self):
        """PM, 2026-11-25: an epic sheet written with the backlog plugin, waiting for its review, is never touched."""
        t = os.path.join(self.d, 'b.jsonl')
        skill = json.dumps({'type': 'assistant', 'message': {'role': 'assistant', 'model': 'm', 'content': [
            {'type': 'tool_use', 'name': 'Skill', 'input': {'skill': 'backlog:fiche-epic', 'args': 'epic-x'}}]}})
        pathlib.Path(t).write_text(skill + '\n', encoding='utf-8')
        nom = rg.epic_en_attente(t, self.studio)
        self.assertEqual(nom, rg.BACKLOG_SANS_EPIC)
        ok, why = rg.juger(finie(epic_attente=nom), H, NOW, parc)
        self.assertFalse(ok)
        self.assertIn('plugin backlog', why)
        for entree in ({'type': 'user', 'message': {'content': '<command-name>/backlog:rediger</command-name>'}},
                       {'type': 'assistant', 'message': {'content': [
                           {'type': 'tool_use', 'name': 'Agent', 'input': {'subagent_type': 'backlog:redacteur-po'}}]}}):
            pathlib.Path(t).write_text(json.dumps(entree) + '\n', encoding='utf-8')
            self.assertEqual(rg.epic_en_attente(t, self.studio), rg.BACKLOG_SANS_EPIC, entree)

    def test_epic_sheet_being_written_keeps_the_session_even_beside_a_pushed_epic(self):
        modele = self.epic('EPS-001-pousse', True)
        fiche = os.path.join(self.studio, 'backlog', 'parcours', 'EPS-007-en-cours')
        os.makedirs(os.path.join(fiche, 'fiche-epic'))
        t = self.transcript({'file_path': modele + '/pret-a-dev/01-tickets/t.md'},
                            {'file_path': fiche + '/fiche-epic/fiche.md'})
        self.assertEqual(rg.epic_en_attente(t, self.studio), 'EPS-007-en-cours')

    def test_backlog_mentioned_without_use_keeps_nothing(self):
        t = os.path.join(self.d, 'c.jsonl')
        pathlib.Path(t).write_text(json.dumps({'type': 'user', 'message': {
            'content': 'Le plugin backlog:fiche-epic est prêt, voir docs/backlog:notes.'}}) + '\n', encoding='utf-8')
        self.assertEqual(rg.epic_en_attente(t, self.studio), '')

    def test_backlog_with_pushed_epic_is_archivable(self):
        e = self.epic('EPS-008-pousse', True)
        t = os.path.join(self.d, 'd.jsonl')
        skill = json.dumps({'type': 'assistant', 'message': {'content': [
            {'type': 'tool_use', 'name': 'Skill', 'input': {'skill': 'backlog:pousser'}}]}})
        pathlib.Path(t).write_text(skill + '\n' + appel({'file_path': e + '/pret-a-dev/a.md'}) + '\n', encoding='utf-8')
        self.assertEqual(rg.epic_en_attente(t, self.studio), '')

    def test_other_paths_and_other_blocks_are_ignored(self):
        e = self.epic('EPS-005-z', False)
        t = os.path.join(self.d, 'u.jsonl')
        pathlib.Path(t).write_text(json.dumps({'type': 'user', 'message': {'content': e + '/pret-a-dev/a.md'}}) + '\n'
                                   + appel({'file_path': e + '/notes.md'}) + '\n')
        self.assertEqual(rg.epic_en_attente(t, self.studio), '')

    def test_unreadable_transcript_is_a_doubt(self):
        self.assertIsNone(rg.epic_en_attente('/nonexistent/t.jsonl', None))
        self.assertFalse(rg.juger(finie(epic_attente=None), H, NOW, parc)[0])


class Folder(unittest.TestCase):
    def test_no_folder_is_clean(self):
        self.assertFalse(rg.dossier_sale(None))
        self.assertFalse(rg.dossier_sale('/nonexistent/folder'))

    def test_uncommitted_file_is_unsaved(self):
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d)
        subprocess.run(['git', 'init', '-q', d], check=True)
        self.assertFalse(rg.dossier_sale(d))
        pathlib.Path(d, 'notes.md').write_text('x')
        self.assertTrue(rg.dossier_sale(d))

    def test_folder_that_is_not_a_repository_is_a_doubt(self):
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d)
        self.assertIsNone(rg.dossier_sale(d))


class Hook(unittest.TestCase):
    """Since 0.3.10 (PM, Q5, 2026-11-18) the hook never hands an order to archive to a session: the app refuses it in
    auto mode. It only keeps the list fresh, in the background."""
    def setUp(self):
        self.ms = pathlib.Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.ms)
        (self.ms / '.parc').mkdir()
        self.anciens = {k: getattr(rg, k) for k in ('MON_STUDIO', 'INTERNAL', 'STATE', 'OUT', 'LOCK', 'RANGER_CLICS',
                                                    'lancer_calcul_detache', 'charger_parc')}
        rg.MON_STUDIO, rg.INTERNAL = self.ms, self.ms / '.parc'
        rg.STATE, rg.OUT, rg.LOCK = rg.INTERNAL / 'cockpit.json', rg.INTERNAL / 'rangement.json', rg.INTERNAL / 'r.lock'
        rg.RANGER_CLICS = rg.INTERNAL / 'ranger.json'
        self.lancements = []
        rg.lancer_calcul_detache = lambda: self.lancements.append(1)
        self.etat({})
        self.liste([{'id': 'local_x', 'titre': 'Alpha · Essai', 'raison': 'r'}])

    def tearDown(self):
        for k, v in self.anciens.items():
            setattr(rg, k, v)

    def etat(self, d):
        rg.STATE.write_text(json.dumps(d))

    def liste(self, a_ranger, **kw):
        rg.OUT.write_text(json.dumps(dict({'calcule': NOW, 'a_ranger': a_ranger, 'rangees': []}, **kw)))

    def test_never_hands_an_order_to_a_session(self):
        # Outside the desktop app nothing at all; inside, since 0.3.19, a question to ask, never an order to archive
        # (test_cockpit_rangement_propose.py).
        ancien = os.environ.pop('CLAUDE_CODE_HOST_SESSION_ID', None)
        if ancien is not None:
            self.addCleanup(os.environ.__setitem__, 'CLAUDE_CODE_HOST_SESSION_ID', ancien)
        for cli in ('cli-pm', 'cli-fille', None):
            self.assertEqual(rg.hook({'session_id': cli}, NOW), '')
            self.assertEqual(rg.hook({'session_id': cli}, NOW + 7 * 3600 + 60), '')
        self.assertNotIn('confiees', json.loads(rg.OUT.read_text()))
        src = (ROOT / 'hooks' / 'rangement.py').read_text(encoding='utf-8')
        self.assertNotIn('archive-les', src)
        self.assertIn("N'archive ", src)

    def test_switch_off_and_disabled_say_nothing(self):
        self.liste([], calcule=NOW - 2 * 3600)
        self.etat({'rangement_auto': False})
        self.assertEqual(rg.hook({'session_id': 'cli-pm'}, NOW), '')
        self.etat({'disabled': True})
        self.assertEqual(rg.hook({'session_id': 'cli-pm'}, NOW), '')
        self.assertEqual(self.lancements, [])

    def test_not_installed_says_nothing(self):
        rg.STATE.unlink()
        self.assertEqual(rg.hook({'session_id': 'cli-pm'}, NOW), '')
        self.assertEqual(self.lancements, [])

    def test_stale_list_starts_a_background_computation(self):
        self.assertEqual(rg.hook({'session_id': 'cli-pm'}, NOW + 60), '')
        self.assertEqual(self.lancements, [])
        self.liste([], calcule=NOW - 2 * 3600)
        self.assertEqual(rg.hook({'session_id': 'cli-pm'}, NOW), '')
        self.assertEqual(self.lancements, [1])

    def test_quiet_hours_threshold_is_a_setting(self):
        self.etat({'rangement_heures': 6})
        self.assertEqual(rg.reglages(), (True, 6))
        self.etat({})
        self.assertEqual(rg.reglages(), (True, 2))   # 24 until 0.3.34 (PM, 2026-11-30: « peu après »)

    def calculer_avec(self, archivees):
        class Parc:
            @staticmethod
            def fiches(_cache):
                return [{'id': sid, 'titre': 'Alpha · ' + sid, 'archivee': True} for sid in archivees]
        rg.charger_parc = lambda: Parc
        self.etat({'rangement_auto': False})   # no reading of the app: the bookkeeping alone
        rg.calculer(NOW)
        return json.loads(rg.OUT.read_text())

    def test_a_clicked_session_once_archived_is_put_away_once(self):
        rg.RANGER_CLICS.write_text(json.dumps({'local_x': {'titre': 'Alpha · Essai', 'quand': NOW - 600},
                                               'local_y': {'titre': 'Alpha · Autre', 'quand': NOW - 600}}))
        r = self.calculer_avec(['local_x'])
        self.assertEqual([x['id'] for x in r['rangees']], ['local_x'])
        self.assertIn('Ranger', r['rangees'][0]['raison'])
        r = self.calculer_avec(['local_x'])
        self.assertEqual([x['id'] for x in r['rangees']], ['local_x'])   # once

    def test_an_old_click_or_hand_off_is_forgotten(self):
        rg.RANGER_CLICS.write_text(json.dumps({'local_x': {'titre': 'Alpha · Essai', 'quand': NOW - 8 * 86400}}))
        self.liste([], confiees={'local_y': {'quand': NOW - 3600, 'titre': 'Alpha · Remise'}})
        r = self.calculer_avec(['local_x', 'local_y'])
        self.assertEqual([x['id'] for x in r['rangees']], ['local_y'])   # a hand-off of 0.3.9 still counts once
        self.assertNotIn('confiees', r)


class Trace(unittest.TestCase):
    def test_today_archived_sessions_reach_the_page(self):
        ms = pathlib.Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, ms)
        (ms / '.parc').mkdir()
        ancien = parc.INTERNE
        parc.INTERNE = ms / '.parc'
        self.addCleanup(setattr, parc, 'INTERNE', ancien)
        maintenant = time.time()
        (ms / '.parc' / 'rangement.json').write_text(json.dumps({'rangees': [
            {'id': 'local_a', 'titre': 'Alpha · Essai', 'quand': maintenant - 60},
            {'id': 'local_b', 'titre': 'Alpha · Vieux', 'quand': maintenant - 3 * 86400}]}))
        r = parc.rangees_du_jour(maintenant)
        self.assertEqual([x['id'] for x in r], ['local_a'])
        self.assertEqual(r[0]['titre'], 'Alpha · Essai')

    def test_a_clicked_session_shows_as_soon_as_its_card_says_archived(self):
        ms = pathlib.Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, ms)
        (ms / '.parc').mkdir()
        ancien = parc.INTERNE
        parc.INTERNE = ms / '.parc'
        self.addCleanup(setattr, parc, 'INTERNE', ancien)
        maintenant = time.time()
        (ms / '.parc' / 'ranger.json').write_text(json.dumps({
            'local_a': {'titre': 'Alpha · Essai', 'quand': maintenant - 60},
            'local_b': {'titre': 'Alpha · Ouverte', 'quand': maintenant - 60}}))
        metas = [{'id': 'local_a', 'archivee': True}, {'id': 'local_b', 'archivee': False}]
        self.assertEqual([x['id'] for x in parc.rangees_du_jour(maintenant, metas)], ['local_a'])
        self.assertEqual(parc.rangees_du_jour(maintenant), [])

    def test_page_has_the_block(self):
        page = (ROOT / 'skills' / 'mon-studio' / 'assets' / 'page-servie.html').read_text(encoding='utf-8')
        self.assertIn('id="bloc-rangees"', page)
        self.assertIn('d.rangees', page)


class Wiring(unittest.TestCase):
    def test_hook_is_declared_and_silent_once_disabled(self):
        hooks = json.loads((ROOT / 'hooks' / 'hooks.json').read_text(encoding='utf-8'))
        cmds = [h['command'] for g in hooks['hooks']['UserPromptSubmit'] for h in g['hooks']]
        cmd = next(c for c in cmds if 'rangement.py' in c)
        self.assertIn('"disabled": true', cmd)

    def test_switch_is_known(self):
        install = (ROOT / 'skills' / 'mon-studio' / 'scripts' / 'install.py').read_text(encoding='utf-8')
        self.assertIn("'rangement': 'rangement_auto'", install)

    def test_never_writes_claude_settings(self):
        src = (ROOT / 'hooks' / 'rangement.py').read_text(encoding='utf-8')
        self.assertNotIn("'settings.json'", src)
        self.assertNotIn('CLAUDE_SETTINGS', src)


PASSE = ("J'ai fait tout ce qui se joue seul sur le Mac, et le plan de ta passe manuelle est écrit. La suppression de "
        "compte reste à jouer avec toi.\n\n**Ton plan, en quatre blocs :**\n- **C, comptes jetables à créer ensemble :** "
        "envoi du signalement (lundi 14 après 8h).\n\nRien à faire de ton côté.")


class SuiteAnnoncee(unittest.TestCase):
    """PM, Q1, 2026-12-15: « travail fini », not « tour fini ». Made-up texts shaped like the real ones."""

    def test_the_recette_pass_is_kept_despite_rien_a_faire(self):
        ok, why = rg.juger(finie(texte=PASSE), H, NOW, parc)
        self.assertFalse(ok)
        self.assertIn('annonce une suite', why)
        self.assertIn('7 jours', why)

    def test_after_seven_days_it_is_only_put_to_the_pm(self):
        f = finie(texte=PASSE, activite=NOW - 8 * 86400)
        self.assertTrue(rg.juger(f, H, NOW, parc)[0])
        self.assertIn('annonçait une suite', rg.motif_question(f))

    def test_announced_suites_seen_on_real_messages(self):
        for t in ('Si elle confirme 252 €, je la reporte dans la FSP.\n\nRien à faire de ton côté.',
                  'Les trois doublons restent à trancher.\n\nRien à faire de ton côté.',
                  'Dis-moi « vérifie l\'ingestion » après le prochain passage.\n\nRien à faire de ton côté.',
                  'Les prochains relevés sont prévus mi-février.\n\nRien à faire de ton côté.',
                  'À la clôture, je le ferai à la prochaine passe.',
                  'Cette dernière question reste à poser au client.',
                  'Android : pas encore commencé.\n\nRien à faire de ton côté.'):
            self.assertTrue(rg.suite_annoncee(t), t)

    def test_the_suite_is_quoted_readably(self):
        self.assertEqual(rg.suite_annoncee('Fait. Dis-moi « vérifie l\'ingestion » après le passage.'),
                         "Dis-moi vérifie l'ingestion après le passage")
        self.assertEqual(rg.suite_annoncee('Trois doublons restent à trancher.'), 'restent à trancher')

    def test_finished_messages_are_not_suites(self):
        for t in ('C\'est transmis à la session des conflits. Rien d\'autre à faire de ton côté.',
                  'La trame est prête pour lundi à 10 h 30.\n\nRien à faire de ton côté.',
                  'On l\'ajustera dans l\'ensemble du lot.\n\nRien à faire de ton côté.',
                  'Cette session a fini son rôle. Je peux l\'archiver quand tu veux.\n\nRien à faire de ton côté.',
                  'Possible ensuite : relever la coupe des libellés.\n\nRien à faire de ton côté.'):
            self.assertEqual(rg.suite_annoncee(t), '', t)

    def test_a_daughter_with_a_suite_keeps_her_mother(self):
        fille = finie(texte=PASSE)
        self.assertFalse(rg.juger_sans_dossier(fille, H, NOW, parc))
        fille_vieille = finie(texte=PASSE, activite=NOW - 8 * 86400)
        self.assertFalse(rg.juger_sans_dossier(fille_vieille, H, NOW, parc))   # asked, not gone: mother waits
        self.assertTrue(rg.juger_sans_dossier(finie(), H, NOW, parc))

AUTRE = 'local_00000000-0000-0000-0000-0000000000c3'


class QuestionPoseeAilleurs(unittest.TestCase):
    """PM, 2026-12-16: a session that only sends him to another open session to answer has nothing left itself."""

    def juge(self, texte, **kw):
        return rg.juger(finie(texte=texte, ouvertes={AUTRE, 'local_aaaa'}, **kw), H, NOW, parc)[0]

    def test_a_relay_is_finished(self):
        for t in (f'Fait.\n\n**À trancher**\n- Q22 · Valider les tickets : à lire et à répondre dans [Alpha · Pilote](#{AUTRE}).',
                  f"Fait.\n\n**Encore ouvert** dans [Alpha · Plan](#{AUTRE}) : Q56 et Q58. C'est là qu'il faut répondre.",
                  f'Fait.\n\nEncore ouvert : Q13 · Documents partis (posée dans [Alpha · Plan](#{AUTRE})).'):
            self.assertTrue(self.juge(t, besoin=True, prio=1, au_tableau=True), t)

    def test_any_question_of_its_own_keeps_it(self):
        lien = f'[Alpha · Plan](#{AUTRE})'
        for t in (f'À trancher\n- Q1 · Envoyer le mail : tu le relis.\n- Q2 · Plan : réponds dans {lien}.',
                  f'À trancher\n\nQ7 · Valider ? : réponds dans {lien}.\n1) **Là-bas** : oui.\n2) **Ici** : dis-moi ok.',
                  f'À trancher\n- Q2 · Plan : réponds dans {lien}. Tu valides ?',
                  f'À trancher\n- Q2 · Plan : voir {lien}.',
                  'À trancher\n- Q2 · Plan : réponds dans [Beta](#local_fermee).',
                  f'À trancher\n- Q2 · Plan : réponds dans {lien}.\n\n**Tes gestes**\n- Appeler Alpha.'):
            self.assertFalse(self.juge(t), t)

    def test_a_card_still_keeps_a_relay(self):
        t = f'À trancher\n- Q2 · Plan : réponds dans [Alpha · Plan](#{AUTRE}).'
        self.assertFalse(self.juge(t, carte=True))

class VieilleQuestionEtFilRouge(unittest.TestCase):
    """PM, Q4 and Q5, 2026-12-16."""

    Q = 'Fait.\n\n## À trancher\n\nQ3 · Valider la note ? : tu la relis.\n1) **Oui** (recommandé) : telle quelle.\n2) **Non** : je reprends.'

    def test_a_question_is_put_to_the_pm_after_14_days(self):
        jeune = finie(texte=self.Q, activite=NOW - 13 * 86400)
        self.assertFalse(rg.juger(jeune, H, NOW, parc)[0])
        vieille = dict(jeune, activite=NOW - 15 * 86400, au_tableau=True)
        self.assertTrue(rg.juger(vieille, H, NOW, parc)[0])
        motif = rg.motif_question(vieille, NOW, parc)
        self.assertTrue(motif.startswith('sa question'))
        self.assertIn('Valider la note', motif)

    def test_a_daughter_with_an_old_question_still_keeps_its_mother(self):
        f = finie(texte=self.Q, activite=NOW - 15 * 86400)
        self.assertFalse(rg.juger_sans_dossier(f, H, NOW, parc))

    def test_the_question_says_an_answer_is_awaited(self):
        f = finie(texte=self.Q, activite=NOW - 15 * 86400)
        _, raison = rg.juger(f, H, NOW, parc)
        s = {'id': 'local_aaaa', 'titre': 'Alpha', 'raison': raison, 'inactif': 15 * 86400,
             'demander': rg.motif_question(f, NOW, parc)}
        for liste in ([s], [s, dict(s, id='local_bbbb')]):
            t = rg.question(liste)
            self.assertNotIn("n'attend pas de réponse", t)
            self.assertNotIn("aucune n'attend", t)
            self.assertEqual(t.count('Valider la note'), len(liste))

    def test_an_unnumbered_question_is_recalled_too(self):
        f = finie(texte='La note est prête.\n\nTu veux que je la range au Studio ?', activite=NOW - 15 * 86400)
        self.assertIn('Tu veux que je la range au Studio ?', rg.motif_question(f, NOW, parc))

    def pm(self, jours, age, **kw):
        return finie(parent=None, parent_titre=None, humains=6, jours_pm=jours, activite=NOW - age * 86400, **kw)

    def test_a_precise_task_of_the_pm_goes_alone_after_7_days(self):
        self.assertFalse(rg.juger(self.pm(3, 6), H, NOW, parc)[0])
        f = self.pm(3, 8)
        self.assertTrue(rg.juger(f, H, NOW, parc)[0])
        self.assertEqual(rg.motif_question(f, NOW, parc), '')

    def test_a_main_thread_is_only_put_to_him(self):
        for f in (self.pm(4, 8), self.pm(1, 8, fil_rouge=True), finie(jours_pm=5, humains=9)):
            self.assertTrue(rg.juger(f, H, NOW, parc)[0])
            self.assertTrue(rg.motif_question(f, NOW, parc).startswith('fil rouge'))

    def test_unknown_days_are_a_doubt(self):
        self.assertEqual(rg.motif_question(self.pm(None, 8), NOW, parc), 'ouverte par toi')

    def test_the_days_the_pm_wrote_on_are_counted_once_each(self):
        def m(t):
            return {'type': 'user', 'origin': {'kind': 'human'}, 'timestamp': t, 'message': {'content': 'ok'}}
        with tempfile.TemporaryDirectory() as d:
            p = pathlib.Path(d) / 't.jsonl'
            p.write_text('\n'.join(json.dumps(m(t)) for t in (
                '2026-12-01T10:00:00Z', '2026-12-01T12:00:00Z', '2026-12-03T12:00:00Z')))
            jours = set()
            self.assertEqual(rg.humains_et_marqueur(str(p), parc, jours)[0], 3)
            self.assertEqual(len(jours), 2)


if __name__ == '__main__':
    unittest.main()
