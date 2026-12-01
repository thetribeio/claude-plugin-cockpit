"""Conflits à chaud, steps 2 and 3: the hot question (PostToolUse, hooks/conflits_chaud.py) and the stop before writing
outside (PreToolUse, hooks/conflits_arret.py). python3 -m unittest discover -s tests

Both run through the real command line of hooks/hooks.json (`bash -c`, CLAUDE_PLUGIN_ROOT, a fake HOME), on the
synthetic Studio of tests/_studio_conflits.py with a backlog of two epics. Epic ids are built, not written (the
confidentiality guard reads any XX-nnn as a ticket)."""
import _isolation  # noqa: F401 (HOME and env point to a temp folder)
import importlib.util
import json
import os
import pathlib
import re
import resource
import subprocess
import tempfile
import time
import unittest

import _studio_conflits as F

EP = 'EP'
ROOT = pathlib.Path(__file__).resolve().parents[1]
HOOKS = json.loads((ROOT / 'hooks' / 'hooks.json').read_text(encoding='utf-8'))['hooks']
FIGMA = 'mcp__aaaa0000-0000-0000-0000-000000000000__'
ATLASSIAN = 'mcp__bbbb0000-0000-0000-0000-000000000000__'
LOCAL = 'local_00000000-0000-0000-0000-0000000000a1'


def charger(nom, chemin):
    spec = importlib.util.spec_from_file_location(nom, chemin)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


registre = charger('registre_hooks_chaud', ROOT / 'skills' / 'conflits' / 'scripts' / 'registre.py')


def commande_du_hook(evenement, script):
    """The command line and the matcher of the hook that runs `script`, as hooks.json states them."""
    for bloc in HOOKS[evenement]:
        for h in bloc['hooks']:
            if script in h['command']:
                return h['command'], bloc.get('matcher', '')
    raise AssertionError(f'{script} is not registered under {evenement}')


def valeur(texte, source, date='05/11/2026'):
    return {'texte': texte, 'source': source, 'date': date}


# (title, old, new, epic, detected, recommendation, waits for the client)
CAS = [
    ('Remise sur les grosses commandes',                                          # C1
     'la remise plafonnée reste à dix pourcents pour chaque commande',
     'la remise plafonnée atteint quinze pourcents pour les grosses commandes',
     1, '2026-11-05', 'remplacer', False),
    ('Archivage des dossiers',                                                    # C2: waits for the client
     'archivage des dossiers sous trois années',
     'archivage des dossiers sous sept années',
     1, '2026-11-02', 'à confirmer avec le client', True),
    ('Export hebdomadaire des factures',                                          # C3: the oldest of the epic
     'export des factures mensuel vers la comptabilité',
     'export hebdomadaire des factures vers la comptabilité chaque lundi matin',
     1, '2026-11-03', 'remplacer', False),
    ('Délai de rappel des fournisseurs',                                          # C4
     'rappel des fournisseurs après huit jours ouvrés',
     'rappel des fournisseurs après trois jours ouvrés seulement',
     1, '2026-11-07', 'simple discussion', False),
    ('Palette de couleurs du tableau',                                            # C5: the other epic
     'palette sobre grise pour le tableau',
     'palette colorée turquoise pour le tableau',
     2, '2026-11-04', 'remplacer', False),
    ('Date du comité de pilotage',                                                # C6: no epic
     'premier mardi du mois', 'le jeudi', 0, '2026-11-06', 'remplacer', False),
]
EPICS = {1: f'{EP}-001 · Créer un site', 2: f'{EP}-002 · Alarmes'}

TICKET_REMISE = ("# Ticket\n\nLa remise plafonnée est portée à quinze pourcents pour les grosses commandes "
                 "passées en ligne.\n")
TICKET_SANS_RAPPORT = "# Ticket\n\nLe bouton d'enregistrement devient bleu et la liste se trie par nom.\n"


def ecrire_registre(studio, cas=CAS):
    chemin = registre.chemin_du_studio(studio)
    for titre, ancien, nouveau, epic, jour, reco, client in cas:
        file = {'niveau': 'arbitrage', 'recommande': reco, 'ajoute_par': 'ingestion auto'}
        if epic:
            file['epic_texte'] = EPICS[epic]
        else:
            file['epic_texte'] = 'transverse'
        if client:
            file['attend'] = 'client'
        registre.ajouter(chemin, titre, valeur(ancien, 'projet/ancien.md', '01/11/2026'),
                         valeur(nouveau, 'sources/mail.md', '04/11/2026'), False, jour, file=file)
    return chemin


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.racine = pathlib.Path(self.tmp.name)
        self.home = self.racine / 'home'
        self.parc = self.home / 'Mon Studio' / '.parc'
        self.parc.mkdir(parents=True)
        (self.parc / 'cockpit.json').write_text('{}', encoding='utf-8')
        self.cartes = self.racine / 'cartes'
        self.cartes.mkdir()
        self.studio = F.make(self.racine / 'Studio - Projet Alpha')
        b = pathlib.Path(self.studio) / 'backlog'
        self.dossier1 = b / f'{EP}-001-creer-site'
        self.dossier2 = b / f'{EP}-002-alarmes'
        for d in (self.dossier1, self.dossier2):
            (d / 'fiche-epic').mkdir(parents=True)
            (d / 'fiche-epic' / 'fiche-epic.md').write_text('# Fiche\n', encoding='utf-8')
        self.lot = self.dossier1 / 'pret-a-dev' / '03-redaction' / 'lot-a'
        self.lot.mkdir(parents=True)
        self.ticket = self.lot / 'ticket-US-A.md'
        self.chemin = ecrire_registre(self.studio)
        self.transcript = self.racine / 't.jsonl'
        self.tours(2)

    def tours(self, n):
        lignes = [{'type': 'user', 'isMeta': True, 'message': {'content': '<system-reminder>x</system-reminder>'}}]
        for i in range(n):
            lignes.append({'type': 'user', 'message': {'content': f'message {i}'}})
            lignes.append({'type': 'assistant', 'message': {'content': 'ok'}})
            lignes.append({'type': 'user', 'message': {'content': [{'type': 'tool_result', 'content': 'r'}]}})
        self.transcript.write_text('\n'.join(json.dumps(x) for x in lignes) + '\n', encoding='utf-8')

    def env(self, **plus):
        env = {k: v for k, v in os.environ.items() if not k.startswith(('MON_STUDIO', 'CLAUDE_CODE_HOST_SESSION_ID'))}
        env.update(HOME=str(self.home), CLAUDE_PLUGIN_ROOT=str(ROOT), MON_STUDIO_APP_SESSIONS=str(self.cartes))
        env.update(plus)
        return env

    def lancer(self, evenement, script, outil, entree, session='s1', cwd=None, env=None, duree=False):
        cmd, matcher = commande_du_hook(evenement, script)
        self.assertRegex(outil, f'^(?:{matcher})$', 'the hook is not registered for this tool')
        payload = {'session_id': session, 'cwd': str(cwd or self.studio), 'hook_event_name': evenement,
                   'transcript_path': str(self.transcript), 'tool_name': outil, 'tool_input': entree}
        avant = resource.getrusage(resource.RUSAGE_CHILDREN)
        r = subprocess.run(['bash', '-c', cmd], env=env or self.env(), input=json.dumps(payload), capture_output=True,
                           text=True, timeout=20)
        apres = resource.getrusage(resource.RUSAGE_CHILDREN)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(r.stderr, '')
        # duree = CPU time of the hook (user + system), not the wall clock: a loaded Mac stretches the wall clock by 3 to
        # 10 times without the hook doing more work, and this test only guards against the hook getting heavier.
        cpu = (apres.ru_utime - avant.ru_utime) + (apres.ru_stime - avant.ru_stime)
        return (r.stdout, cpu) if duree else r.stdout

    def etat(self, session='s1'):
        p = self.parc / 'conflits-chaud' / f'{session}.json'
        return json.loads(p.read_text(encoding='utf-8')) if p.exists() else None

    def cas(self, cid):
        return next(c for c in registre.lire_fichier(self.chemin)['cas'] if c['id'] == cid)


class LaQuestionAChaud(Base):
    def lire(self, dossier=None, **kw):
        d = dossier or self.dossier1
        return self.lancer('PostToolUse', 'conflits_chaud.py', 'Read', {'file_path': str(d / 'fiche-epic' / 'fiche-epic.md')}, **kw)

    def contexte(self, sortie):
        self.assertTrue(sortie, 'no proposal')
        o = json.loads(sortie)['hookSpecificOutput']
        self.assertEqual(o['hookEventName'], 'PostToolUse')
        return o['additionalContext']

    def test_a_file_of_the_epic_gives_its_oldest_cases_for_the_pm_in_one_block(self):
        c = self.contexte(self.lire())
        self.assertIn(f"l'epic {EP}-001 · Créer un site", c)
        # the two oldest of the epic that wait for the PM: C3 (03/11) then C1 (05/11); not C2 (client), C4 (third), C5, C6
        self.assertLess(c.index('Export hebdomadaire des factures'), c.index('Remise sur les grosses commandes'))
        self.assertNotIn('Archivage des dossiers', c)
        self.assertNotIn('Délai de rappel', c)
        self.assertNotIn('Palette', c)
        self.assertIn('Ancienne valeur : export des factures mensuel vers la comptabilité (projet › ancien, 01/11/2026)', c)
        self.assertIn('Nouvelle valeur : export hebdomadaire des factures vers la comptabilité chaque lundi matin '
                      '(sources › mail, 04/11/2026)', c)
        self.assertIn('Recommandé : remplacer', c)
        self.assertIn('question numérotée', c)
        self.assertIn('attends la fin du lot', c)
        self.assertIn('conflits.py" trancher', c)
        self.assertIn(str(self.studio), c)
        self.assertIn('ne les repose pas', c)
        self.assertNotRegex(c, r'\bC[1-9]\b.*«')       # the register id is in the command only, never in the sentences
        self.assertEqual([p['cas'] for p in self.etat()['propose']], ['C3', 'C1'])

    def test_edit_write_and_a_bash_path_trigger_the_same_epic(self):
        f = str(self.dossier2 / 'fiche-epic' / 'fiche-epic.md')
        self.assertIn('Palette de couleurs du tableau', self.contexte(self.lancer(
            'PostToolUse', 'conflits_chaud.py', 'Edit', {'file_path': f, 'old_string': 'a', 'new_string': 'b'})))
        self.assertIn('Palette de couleurs du tableau', self.contexte(self.lancer(
            'PostToolUse', 'conflits_chaud.py', 'Write', {'file_path': f, 'content': 'x'}, session='s2')))
        self.assertIn('Palette de couleurs du tableau', self.contexte(self.lancer(
            'PostToolUse', 'conflits_chaud.py', 'Bash', {'command': f'cat "{self.dossier2}/fiche-epic/fiche-epic.md" | head'},
            session='s3')))
        self.assertIn('Palette de couleurs du tableau', self.contexte(self.lancer(
            'PostToolUse', 'conflits_chaud.py', 'Bash', {'command': f'ls backlog/{EP}-002-alarmes/fiche-epic'}, session='s4')))

    def test_one_case_alone_reads_in_the_singular(self):
        c = self.contexte(self.lire(self.dossier2))
        self.assertIn("Conflit ouvert sur l'epic", c)
        self.assertIn('Pose-le au PM', c)
        self.assertIn("ne le repose pas", c)

    def test_no_trigger_outside_the_backlog_nor_outside_a_studio(self):
        self.assertEqual(self.lancer('PostToolUse', 'conflits_chaud.py', 'Read',
                                     {'file_path': str(pathlib.Path(self.studio) / 'projet' / 'decisions-log.md')}), '')
        self.assertEqual(self.lancer('PostToolUse', 'conflits_chaud.py', 'Bash', {'command': 'git status'}), '')
        ailleurs = self.racine / 'Dossier ordinaire' / 'backlog' / f'{EP}-001-x'
        ailleurs.mkdir(parents=True)
        self.assertEqual(self.lancer('PostToolUse', 'conflits_chaud.py', 'Read', {'file_path': str(ailleurs / 'a.md')},
                                     cwd=ailleurs), '')
        self.assertIsNone(self.etat())

    def test_never_in_the_first_turn_and_it_fires_later(self):
        self.tours(1)
        self.assertEqual(self.lire(), '')
        self.assertEqual([p for p in (self.etat() or {}).get('propose', [])], [])   # nothing proposed, nothing recorded
        self.tours(2)
        self.assertIn('Export hebdomadaire des factures', self.contexte(self.lire()))

    def test_tool_results_and_system_messages_are_not_turns_of_the_pm(self):
        lignes = [{'type': 'user', 'message': {'content': 'seul message du PM'}},
                  {'type': 'user', 'message': {'content': '<system-reminder>rappel</system-reminder>'}},
                  {'type': 'user', 'message': {'content': '<task-notification>fin</task-notification>'}},
                  {'type': 'user', 'message': {'content': [{'type': 'tool_result', 'content': 'x'}]}}]
        self.transcript.write_text('\n'.join(json.dumps(x) for x in lignes), encoding='utf-8')
        self.assertEqual(self.lire(), '')

    def test_two_per_rolling_hour_and_never_again_the_same_case(self):
        self.assertIn('Export hebdomadaire', self.contexte(self.lire()))               # C3 and C1
        self.assertEqual(self.lire(), '')                                              # the cap: two within the hour
        etat = self.etat()
        for p in etat['propose']:
            p['ts'] -= 3700
        (self.parc / 'conflits-chaud' / 's1.json').write_text(json.dumps(etat), encoding='utf-8')
        c = self.contexte(self.lire())                                                 # an hour later: the third
        self.assertIn('Délai de rappel des fournisseurs', c)
        self.assertNotIn('Export hebdomadaire', c)
        etat = self.etat()
        for p in etat['propose']:
            p['ts'] -= 3700
        (self.parc / 'conflits-chaud' / 's1.json').write_text(json.dumps(etat), encoding='utf-8')
        self.assertEqual(self.lire(), '')                                              # nothing left to propose

    def test_each_session_has_its_own_quota(self):
        self.lire(session='s1')
        self.assertIn('Export hebdomadaire', self.contexte(self.lire(session='s2')))

    def test_a_case_that_waits_for_the_client_is_never_proposed(self):
        for cid in ('C1', 'C3', 'C4'):
            registre.rattacher_cas(self.chemin, {cid: {'attend': 'client'}})
        self.assertEqual(self.lire(), '')
        registre.rattacher_cas(self.chemin, {'C3': {'attend': None}})                  # the client answered: it comes back
        self.assertIn('Export hebdomadaire', self.contexte(self.lire()))

    def test_a_settled_case_is_not_proposed(self):
        registre.changer_etat(self.chemin, 'C3', 'remplacer', 'Camille', '2026-11-08')
        c = self.contexte(self.lire())
        self.assertNotIn('Export hebdomadaire', c)
        self.assertIn('Remise sur les grosses commandes', c)

    def test_the_session_of_the_conflicts_and_a_scheduled_task_get_nothing(self):
        carte = self.cartes / 'a' / 'b'
        carte.mkdir(parents=True)
        (carte / f'{LOCAL}.json').write_text(json.dumps({'sessionId': 'x', 'title': 'Projet Alpha · Conflits Studio'}))
        env = self.env(CLAUDE_CODE_HOST_SESSION_ID=LOCAL)
        self.assertEqual(self.lire(env=env), '')
        (carte / f'{LOCAL}.json').write_text(json.dumps({'sessionId': 'x', 'title': 'Autre', 'scheduledTaskId': 't1'}))
        self.assertEqual(self.lire(env=env), '')
        (carte / f'{LOCAL}.json').write_text(json.dumps({'sessionId': 'x', 'title': 'Rédiger la fiche'}))
        self.assertIn('Export hebdomadaire', self.contexte(self.lire(env=env)))

    def test_a_scheduled_task_by_its_first_message(self):
        self.transcript.write_text(json.dumps({'type': 'user', 'message': {'content': '<scheduled-task name="x">go'}}) + '\n'
                                   + json.dumps({'type': 'user', 'message': {'content': 'deux'}}) + '\n'
                                   + json.dumps({'type': 'user', 'message': {'content': 'trois'}}) + '\n')
        self.assertEqual(self.lire(), '')

    def test_a_figma_tool_gives_the_epic_the_session_worked_last(self):
        figma = {'fileKey': 'AbC', 'nodeId': '1:2'}
        self.assertEqual(self.lancer('PostToolUse', 'conflits_chaud.py', FIGMA + 'get_screenshot', figma), '')   # no epic yet
        self.lire(self.dossier2)                                                                                 # worked: the second epic
        etat = self.etat()
        etat['propose'] = []
        (self.parc / 'conflits-chaud' / 's1.json').write_text(json.dumps(etat))
        c = self.contexte(self.lancer('PostToolUse', 'conflits_chaud.py', FIGMA + 'use_figma', figma))
        self.assertIn(f'{EP}-002', c)
        # a tool of another server (no fileKey nor nodeId) is not Figma
        etat['propose'] = []
        (self.parc / 'conflits-chaud' / 's1.json').write_text(json.dumps(etat))
        self.assertEqual(self.lancer('PostToolUse', 'conflits_chaud.py', FIGMA + 'get_metadata', {'query': 'x'}), '')

    def test_silent_without_mon_studio_when_disabled_or_switched_off(self):
        (self.parc / 'cockpit.json').write_text('{"disabled": true}')
        self.assertEqual(self.lire(), '')
        (self.parc / 'cockpit.json').write_text('{"conflits_a_chaud": false}')
        self.assertEqual(self.lire(), '')
        (self.parc / 'cockpit.json').unlink()
        self.assertEqual(self.lire(), '')
        self.assertIsNone(self.etat())

    def test_a_broken_register_or_input_is_silent(self):
        self.chemin.write_text('### C1 · cassé\n- **Détecté le** : pas une date\n')
        self.assertEqual(self.lire(), '')
        cmd, _ = commande_du_hook('PostToolUse', 'conflits_chaud.py')
        for entree in ('', 'pas du json', '[]', '{"tool_name": 3}'):
            r = subprocess.run(['bash', '-c', cmd], env=self.env(), input=entree, capture_output=True, text=True, timeout=20)
            self.assertEqual((r.returncode, r.stdout, r.stderr), (0, '', ''))

    def test_old_state_files_are_removed(self):
        d = self.parc / 'conflits-chaud'
        d.mkdir()
        vieux = d / 'vieux.json'
        vieux.write_text('{}')
        t = time.time() - 8 * 86400
        os.utime(vieux, (t, t))
        recent = d / 'recent.json'
        recent.write_text('{}')
        self.lire()
        self.assertFalse(vieux.exists())
        self.assertTrue(recent.exists())

    def test_it_writes_nothing_in_the_studio(self):
        avant = F.snapshot(self.studio)
        self.lire()
        self.assertEqual(F.snapshot(self.studio), avant)


class LArretAvantDEcrireDehors(Base):
    def pousser(self, args='', **kw):
        return self.lancer('PreToolUse', 'conflits_arret.py', 'Bash', {
            'command': f'python3 /plugin/scripts/creer_lot.py "{self.dossier1}/pret-a-dev" lot-a {args}'.strip()}, **kw)

    def refus(self, sortie):
        self.assertTrue(sortie, 'allowed, a refusal was expected')
        o = json.loads(sortie)['hookSpecificOutput']
        self.assertEqual((o['hookEventName'], o['permissionDecision']), ('PreToolUse', 'deny'))
        return o['permissionDecisionReason']

    def test_a_push_that_carries_a_value_in_conflict_is_refused_with_the_way_out(self):
        self.ticket.write_text(TICKET_REMISE, encoding='utf-8')
        r = self.refus(self.pousser())
        self.assertIn('Remise sur les grosses commandes', r)
        self.assertIn('Ancienne valeur : la remise plafonnée reste à dix pourcents pour chaque commande', r)
        self.assertIn('Nouvelle valeur : la remise plafonnée atteint quinze pourcents pour les grosses commandes', r)
        self.assertIn('Recommandé : remplacer', r)
        self.assertIn('Pose-le', r)
        self.assertIn('puis relance', r)
        self.assertIn('conflits.py" trancher', r)
        self.assertIn(' C1 ', r)
        self.assertNotIn('Archivage', r)          # the other cases of the epic did not hit

    def test_a_push_without_a_matching_value_goes_through(self):
        self.ticket.write_text(TICKET_SANS_RAPPORT, encoding='utf-8')
        self.assertEqual(self.pousser(), '')

    def test_the_rehearsal_and_the_closing_go_through(self):
        self.ticket.write_text(TICKET_REMISE, encoding='utf-8')
        self.assertEqual(self.pousser('--essai'), '')
        self.assertEqual(self.pousser('--fermer'), '')

    def test_the_case_goes_through_once_the_pm_settled_it(self):
        self.ticket.write_text(TICKET_REMISE, encoding='utf-8')
        self.refus(self.pousser())
        registre.changer_etat(self.chemin, 'C1', 'remplacer', 'Camille', '2026-11-08')
        self.assertEqual(self.pousser(), '')

    def test_only_the_epic_of_the_push_counts(self):
        # the ticket of epic 2 carries the value of a case of epic 1: no stop
        lot2 = self.dossier2 / 'pret-a-dev' / '03-redaction' / 'lot-b'
        lot2.mkdir(parents=True)
        (lot2 / 'ticket-US-B.md').write_text(TICKET_REMISE, encoding='utf-8')
        out = self.lancer('PreToolUse', 'conflits_arret.py', 'Bash',
                          {'command': f'python3 creer_lot.py {self.dossier2}/pret-a-dev lot-b'})
        self.assertEqual(out, '')

    def test_a_value_that_waits_for_the_client_never_stops_but_warns(self):
        self.ticket.write_text("# Ticket\n\nArchivage des dossiers sous sept années, puis suppression.\n", encoding='utf-8')
        o = json.loads(self.pousser())['hookSpecificOutput']
        self.assertNotIn('permissionDecision', o)
        self.assertIn('en attente du client', o['additionalContext'])
        self.assertIn('Archivage des dossiers', o['additionalContext'])

    def test_a_pm_case_and_a_client_case_together_refuse_for_the_pm_one(self):
        self.ticket.write_text(TICKET_REMISE + "Archivage des dossiers sous sept années.\n", encoding='utf-8')
        r = self.refus(self.pousser())
        self.assertIn('Remise sur les grosses commandes', r)
        self.assertNotIn('Archivage', r)

    def test_the_epic_sheet_push(self):
        fiche = self.dossier1 / 'fiche-epic' / 'fiche-epic.md'
        fiche.write_text("# Fiche\n\nLa remise plafonnée atteint quinze pourcents pour les grosses commandes.\n")
        cmd = f'python3 /plugin/pousser_fiche.py "{self.dossier1}" PRJ-1'
        r = self.refus(self.lancer('PreToolUse', 'conflits_arret.py', 'Bash', {'command': cmd}))
        self.assertIn('Remise sur les grosses commandes', r)
        self.assertEqual(self.lancer('PreToolUse', 'conflits_arret.py', 'Bash', {'command': cmd + ' --lire'}), '')
        # the kit's dry run of the sheet writes nothing outside: never stopped
        self.assertEqual(self.lancer('PreToolUse', 'conflits_arret.py', 'Bash', {'command': cmd + ' --essai'}), '')

    def test_jira_through_acli_and_the_connector_use_the_epic_the_session_worked(self):
        fichier = self.racine / 'ticket.json'
        fichier.write_text(json.dumps({'summary': 'Remise', 'description': 'remise plafonnée quinze pourcents grosses commandes'}))
        cmd = f'acli jira workitem create --from-json "{fichier}"'
        # no epic worked yet: every epic of the Studio is looked at
        self.assertIn('Remise sur les grosses commandes',
                      self.refus(self.lancer('PreToolUse', 'conflits_arret.py', 'Bash', {'command': cmd})))
        entree = {'projectKey': 'PRJ', 'summary': 'Remise',
                  'description': 'La remise plafonnée atteint quinze pourcents pour les grosses commandes'}
        self.assertIn('Remise sur les grosses commandes', self.refus(self.lancer(
            'PreToolUse', 'conflits_arret.py', ATLASSIAN + 'createJiraIssue', entree)))
        self.assertIn('Remise sur les grosses commandes', self.refus(self.lancer(
            'PreToolUse', 'conflits_arret.py', ATLASSIAN + 'editJiraIssue', entree)))
        # the session worked epic 2 (the hot hook noted it): epic 1's cases are not looked at any more
        self.lancer('PostToolUse', 'conflits_chaud.py', 'Read', {'file_path': str(self.dossier2 / 'fiche-epic' / 'fiche-epic.md')})
        self.assertEqual(self.lancer('PreToolUse', 'conflits_arret.py', ATLASSIAN + 'createJiraIssue', entree), '')

    def test_a_figma_write_needs_the_epic_the_session_worked(self):
        contenu = {'fileKey': 'AbC', 'code': 'palette colorée turquoise pour le tableau'}
        self.assertEqual(self.lancer('PreToolUse', 'conflits_arret.py', FIGMA + 'use_figma', contenu), '')   # no epic worked
        self.lancer('PostToolUse', 'conflits_chaud.py', 'Read', {'file_path': str(self.dossier2 / 'fiche-epic' / 'fiche-epic.md')})
        r = self.refus(self.lancer('PreToolUse', 'conflits_arret.py', FIGMA + 'use_figma', contenu))
        self.assertIn('Palette de couleurs du tableau', r)
        self.assertEqual(self.lancer('PreToolUse', 'conflits_arret.py', FIGMA + 'use_figma',
                                     {'fileKey': 'AbC', 'code': 'un rectangle bleu'}), '')

    def test_a_number_next_to_a_word_of_the_value_is_enough(self):
        registre.ajouter(self.chemin, 'Plafond de la caution', valeur('caution de 500 euros par site', 'projet/a.md'),
                         valeur('caution de 800 euros par site', 'sources/b.md'), False, '2026-11-09',
                         file={'niveau': 'arbitrage', 'recommande': 'remplacer', 'epic_texte': EPICS[1]})
        self.ticket.write_text("# Ticket\n\nLa caution passe à 800 euros.\n", encoding='utf-8')
        self.assertIn('Plafond de la caution', self.refus(self.pousser()))
        self.ticket.write_text("# Ticket\n\nL'écran liste 800 lignes que l'opérateur parcourt de haut en bas sans jamais quitter la page, la caution reste libre.\n", encoding='utf-8')
        self.assertEqual(self.pousser(), '')

    def test_words_frequent_across_the_register_do_not_count(self):
        # « commande » and « plafonnée » turn up in many cases: a ticket that only has them is not a hit
        for i in range(4):
            registre.ajouter(self.chemin, f'Autre cas {i}', valeur('remise plafonnée par commande', f'projet/a{i}.md'),
                             valeur('remise plafonnée sur commande', f'sources/b{i}.md'), False, '2026-11-09',
                             file={'niveau': 'arbitrage', 'epic_texte': EPICS[2]})
        self.ticket.write_text("# Ticket\n\nRemise plafonnée par commande, grosses.\n", encoding='utf-8')
        self.assertEqual(self.pousser(), '')

    def test_a_broken_register_lets_everything_through(self):
        self.ticket.write_text(TICKET_REMISE, encoding='utf-8')
        self.chemin.write_text('### C1 · cassé\n- **Détecté le** : pas une date\n\x00\x01')
        self.assertEqual(self.pousser(), '')
        self.chemin.unlink()
        self.assertEqual(self.pousser(), '')

    def test_other_commands_and_tools_are_left_alone(self):
        self.ticket.write_text(TICKET_REMISE, encoding='utf-8')
        self.assertEqual(self.lancer('PreToolUse', 'conflits_arret.py', 'Bash', {'command': 'ls -la'}), '')
        self.assertEqual(self.lancer('PreToolUse', 'conflits_arret.py', 'Bash',
                                     {'command': f'cat {self.ticket}'}), '')
        self.assertEqual(self.lancer('PreToolUse', 'conflits_arret.py', ATLASSIAN + 'createJiraIssue', {}), '')

    def test_silent_when_disabled_or_switched_off(self):
        self.ticket.write_text(TICKET_REMISE, encoding='utf-8')
        (self.parc / 'cockpit.json').write_text('{"conflits_arret": false}')
        self.assertEqual(self.pousser(), '')
        (self.parc / 'cockpit.json').write_text('{"disabled": true}')
        self.assertEqual(self.pousser(), '')

    def test_it_stays_fast_on_a_big_register(self):
        bloc = """### C{n} · Cas numéro {n} du relevé automatique
- **Détecté le** : 10/11/2026
- **Ancienne valeur** : valeur ancienne {n} avec plusieurs mots variés autour du sujet {n} et de sa règle {n} pour le site (source : projet/regles-metier.md, 01/11/2026)
- **Nouvelle valeur** : valeur nouvelle {n} avec plusieurs mots différents autour du sujet {n} et de sa règle {n} pour le site (source : sources/2026-11-09-mail.md, 09/11/2026)
- **Déjà communiqué au client** : non
- **Options** : remplacer · à confirmer avec le client · simple discussion
- **Niveau** : arbitrage
- **Recommandé** : remplacer
- **Pourquoi** : la nouvelle valeur vient du dernier échange avec le client, plus récent que la règle écrite au Studio depuis le début
- **Epic** : {epic}
- **État** : ouvert
"""
        texte = '# Registre des conflits\n\n' + '\n'.join(bloc.format(n=n + 100, epic=EPICS[1 + n % 2]) for n in range(1500))
        self.assertGreater(len(texte), 650_000)
        self.chemin.write_text(texte, encoding='utf-8')
        self.ticket.write_text(TICKET_REMISE * 40, encoding='utf-8')
        # CPU time of the hook, median of 3 runs: about 0.34 s (stop before writing) and 0.21 s (hot question) on an idle
        # Mac, about twice that on a loaded one. A hook that rescans the register for each case would be far above 2.0 s.
        lire = {'file_path': str(self.dossier1 / 'fiche-epic' / 'fiche-epic.md')}
        essais = [self.pousser(duree=True)[1] for _ in range(3)]
        self.assertLess(sorted(essais)[1], 2.0, essais)
        essais = [self.lancer('PostToolUse', 'conflits_chaud.py', 'Read', lire, duree=True)[1] for _ in range(3)]
        self.assertLess(sorted(essais)[1], 2.0, essais)


if __name__ == '__main__':
    unittest.main()
