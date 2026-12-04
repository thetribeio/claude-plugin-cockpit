"""Conflits à chaud, step 1: each case of the register attached to an epic (`Epic`) and to who it waits for (`Attend`),
and the PM's count that leaves out what waits for the client. python3 -m unittest discover -s tests

No real model call: `claude -p` is replaced by a fake that answers like `--output-format json`. Synthetic Studio
(tests/_studio_conflits.py) with a backlog of two epics."""
import _isolation  # noqa: F401 (HOME and env point to a temp folder)
import contextlib
import importlib.util
import io
import json
import os
import pathlib
import tempfile
import types
import unittest
import unittest.mock

import _studio_conflits as F

EP = 'EP'      # epic ids are built, not written: the confidentiality guard reads any XX-nnn as a ticket
ROOT = pathlib.Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / 'skills' / 'conflits' / 'scripts'


def charger(nom, chemin):
    spec = importlib.util.spec_from_file_location(nom, chemin)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


conflits = charger('conflits_a_chaud', SCRIPTS / 'conflits.py')
registre = conflits.registre
projets = charger('projets_a_chaud', ROOT / 'skills' / 'mon-studio' / 'scripts' / 'projets.py')

FICHE_ALARMES = "# Traiter les alarmes\n\n> panneau info\n### 1) Objectifs\nLe texte.\n"
FICHE_SITE = "# **Créer un site**\n\nLe texte.\n"
REPRISE_SITE = "# Reprise\n\n- **Clé Jira** : PRJ-27 (Epic) « Créer un site », statut « En attente client ».\n"


def avec_backlog(studio):
    """Two epics: one with a sheet (and a Jira key in its REPRISE.md), one with nothing but its folder name."""
    b = pathlib.Path(studio) / 'backlog'
    (b / f'{EP}-001-creer-site' / 'fiche-epic').mkdir(parents=True)
    (b / f'{EP}-001-creer-site' / 'fiche-epic' / 'fiche-epic.md').write_text(FICHE_SITE, encoding='utf-8')
    (b / f'{EP}-001-creer-site' / 'fiche-epic' / 'REPRISE.md').write_text(REPRISE_SITE, encoding='utf-8')
    (b / f'{EP}-002-alarmes-temperature').mkdir()
    (b / '_contexte').mkdir()
    (b / 'README.md').write_text('# Backlog\n', encoding='utf-8')
    return studio


def valeur(texte, source='sources/mail.md', date='05/11/2026'):
    return {'texte': texte, 'source': source, 'date': date}


# (title, old, new, recommendation, level)
CAS = [
    ('Création de site : écrans sondes supprimés', 'écrans des sondes à la création', 'écrans des sondes supprimés',
     'à confirmer avec le client', 'arbitrage'),
    ('Alarme de température : seuil critique par produit', 'un seul seuil par site', 'un seuil critique par produit',
     'remplacer', 'evident'),
    ('Date du comité de pilotage', 'premier mardi du mois', 'le jeudi', 'remplacer', 'arbitrage'),
    ('Création de site : déclaration avant plan', 'plan avant déclaration', 'déclaration avant plan',
     'à confirmer avec le client', 'arbitrage'),
]


def ecrire_registre(studio, tranche_le_dernier=False):
    chemin = registre.chemin_du_studio(studio)
    for i, (titre, ancien, nouveau, reco, niveau) in enumerate(CAS):
        registre.ajouter(chemin, titre, valeur(ancien, f'projet/a{i}.md'), valeur(nouveau, f'sources/n{i}.md'), False,
                         '2026-11-05', file={'niveau': niveau, 'recommande': reco, 'ajoute_par': 'ingestion auto'})
    if tranche_le_dernier:
        registre.changer_etat(chemin, 'C4', 'remplacer', 'Camille', '2026-11-06')
    return chemin


def reponse(objet, usd=0.02):
    sortie = {'type': 'result', 'is_error': False, 'result': json.dumps(objet, ensure_ascii=False), 'total_cost_usd': usd,
              'duration_ms': 800, 'usage': {'input_tokens': 900, 'output_tokens': 120}}
    return types.SimpleNamespace(returncode=0, stdout=json.dumps(sortie), stderr='')


class Faux:
    """Stands for `claude -p`: records each call, answers with `objet`."""
    def __init__(self, objet=None, panne=False):
        self.appels, self.objet, self.panne = [], objet, panne

    def __call__(self, cmd, entree, cwd, env):
        self.appels.append({'cmd': cmd, 'entree': entree})
        if self.panne:
            return types.SimpleNamespace(returncode=1, stdout='pas du json', stderr='boum')
        return reponse(self.objet)


AVIS = {'C1': f'{EP}-001', 'C2': f'{EP}-002', 'C3': 'transverse', 'C4': f'{EP}-001'}


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.studio = avec_backlog(F.make(pathlib.Path(self.tmp.name) / 'Studio - Projet Alpha'))
        self.chemin = ecrire_registre(self.studio)
        env = unittest.mock.patch.dict(os.environ, {'CONFLITS_AUJOURDHUI': '2026-11-10', 'CONFLITS_CLAUDE': '/faux/claude'})
        env.start()
        self.addCleanup(env.stop)
        os.environ.pop('CONFLITS_JUGEMENT', None)

    def cas(self, cid):
        return next(c for c in registre.lire_fichier(self.chemin)['cas'] if c['id'] == cid)

    def rattacher_et_envoyer(self, ids=('C1', 'C4')):
        """Attach the cases, then the PM sends `ids` to the client (« À confirmer avec le client »): since Q13 (2026-12-03)
        the attachment never does it by itself."""
        conflits.rattacher(self.studio, executer=Faux(AVIS))
        registre.rattacher_cas(self.chemin, {i: {'attend': 'client'} for i in ids})

    def cli(self, *args, faux=None):
        """conflits.main with the model call answered by `faux` (a fake of `claude -p`)."""
        vrai = conflits.appel_tete
        sortie = io.StringIO()
        with contextlib.redirect_stdout(sortie), unittest.mock.patch.object(
                conflits, 'appel_tete', lambda cli, texte, executer=None, consigne=None, lire=None:
                vrai(cli, texte, faux or executer, consigne, lire)):
            code = conflits.main([str(a) for a in args])
        return code, sortie.getvalue()


class LesChamps(Base):
    def test_epic_and_attend_are_optional_fields_of_the_shared_format(self):
        self.assertIn('Epic', registre.FACULTATIFS)
        self.assertIn('Attend', registre.FACULTATIFS)
        c = self.cas('C1')
        self.assertEqual((c['file']['epic'], c['file']['attend']), (None, None))
        texte = registre.chemin_du_studio(self.studio).read_text(encoding='utf-8')
        self.assertNotIn('**Epic**', texte)

    def test_round_trip_through_the_block_writer(self):
        file = {'niveau': 'arbitrage', 'recommande': 'à confirmer avec le client', 'epic_texte': f'{EP}-006 · Créer un site',
                'attend': 'client'}
        lignes = registre.bloc_du_cas('C1', 'Remise', valeur('a'), valeur('b'), False, '2026-11-10', file=file)
        self.assertEqual(lignes[-3:], [f'- **Epic** : {EP}-006 · Créer un site', '- **Attend** : client', '- **État** : ouvert'])
        c = registre.lire('\n'.join(lignes) + '\n')['cas'][0]
        self.assertEqual((c['file']['epic'], c['file']['epic_texte'], c['file']['attend']),
                         (f'{EP}-006', f'{EP}-006 · Créer un site', 'client'))
        autre = registre.bloc_du_cas('C2', 'Remise', valeur('a'), valeur('b'), False, '2026-11-10',
                                     file={'epic_texte': 'transverse'})
        self.assertEqual(registre.lire('\n'.join(autre) + '\n')['cas'][0]['file']['epic'], 'transverse')

    def test_a_reader_that_does_not_know_the_fields_still_reads_the_case(self):
        registre.rattacher_cas(self.chemin, {'C1': {'epic': f'{EP}-001 · Créer un site', 'attend': 'client'}})
        r = registre.lire(self.chemin.read_text(encoding='utf-8'))
        self.assertEqual((len(r['cas']), r['illisibles']), (4, []))


class LEcritureDesDeuxLignes(Base):
    def lignes(self):
        return self.chemin.read_text(encoding='utf-8').splitlines()

    def test_the_two_lines_go_right_before_etat_and_nothing_else_changes(self):
        avant = self.lignes()
        ecrits = registre.rattacher_cas(self.chemin, {'C2': {'epic': f'{EP}-002 · alarmes temperature'},
                                                      'C1': {'epic': f'{EP}-001 · Créer un site', 'attend': 'client'}})
        self.assertEqual(sorted(ecrits), ['C1', 'C2'])
        apres = self.lignes()
        ajoutees = [l for l in apres if l not in avant]
        self.assertEqual(ajoutees, [f'- **Epic** : {EP}-001 · Créer un site', '- **Attend** : client',
                                    f'- **Epic** : {EP}-002 · alarmes temperature'])
        self.assertEqual([l for l in apres if l in avant], avant)          # every other line, in the same order
        i = apres.index(f'- **Epic** : {EP}-001 · Créer un site')
        self.assertEqual(apres[i + 2], '- **État** : ouvert')
        # the cases not named are byte for byte the same
        self.assertEqual(self.cas('C3')['file']['epic'], None)

    def test_a_line_already_there_is_replaced_where_it_stands_and_attend_can_go(self):
        registre.rattacher_cas(self.chemin, {'C1': {'epic': f'{EP}-001 · Créer un site', 'attend': 'client'}})
        avant = self.lignes()
        registre.rattacher_cas(self.chemin, {'C1': {'epic': 'transverse'}})
        apres = self.lignes()
        self.assertEqual(len(apres), len(avant))
        self.assertEqual(self.cas('C1')['file']['epic'], 'transverse')
        self.assertEqual(self.cas('C1')['file']['attend'], 'client')        # not asked: left as it is
        registre.rattacher_cas(self.chemin, {'C1': {'attend': None}})
        self.assertEqual(len(self.lignes()), len(avant) - 1)
        self.assertIsNone(self.cas('C1')['file']['attend'])
        self.assertEqual(self.cas('C1')['file']['epic'], 'transverse')

    def test_same_request_twice_writes_nothing_the_second_time(self):
        registre.rattacher_cas(self.chemin, {'C1': {'epic': 'transverse'}})
        octets = self.chemin.read_bytes()
        self.assertEqual(registre.rattacher_cas(self.chemin, {'C1': {'epic': 'transverse'}}), [])
        self.assertEqual(self.chemin.read_bytes(), octets)

    def test_a_settled_case_keeps_its_lines_when_reopened(self):
        registre.rattacher_cas(self.chemin, {'C1': {'epic': f'{EP}-001 · Créer un site', 'attend': 'client'}})
        registre.changer_etat(self.chemin, 'C1', 'remplacer', 'Camille', '2026-11-11')
        registre.changer_etat(self.chemin, 'C1')
        f = self.cas('C1')['file']
        self.assertEqual((f['epic'], f['attend']), (f'{EP}-001', 'client'))

    def test_bad_values_and_unknown_cases_write_nothing(self):
        octets = self.chemin.read_bytes()
        with self.assertRaises(ValueError):
            registre.rattacher_cas(self.chemin, {'C1': {'attend': 'bientôt'}})
        with self.assertRaises(ValueError):
            registre.rattacher_cas(self.chemin, {'C1': {'epic': 'peut-être'}})
        with self.assertRaises(KeyError):
            registre.rattacher_cas(self.chemin, {'C1': {'epic': 'transverse'}, 'C99': {'epic': 'transverse'}})
        self.assertEqual(self.chemin.read_bytes(), octets)

    def test_windows_line_endings_are_kept(self):
        self.chemin.write_bytes(self.chemin.read_bytes().replace(b'\n', b'\r\n'))
        registre.rattacher_cas(self.chemin, {'C1': {'epic': 'transverse'}})
        brut = self.chemin.read_bytes()
        self.assertNotIn(b'\n', brut.replace(b'\r\n', b''))
        self.assertEqual(self.cas('C1')['file']['epic'], 'transverse')


class LesEpics(Base):
    def test_title_from_the_sheet_else_the_slug_and_the_jira_key(self):
        epics = conflits.epics_du_studio(self.studio)
        self.assertEqual([e['id'] for e in epics], [f'{EP}-001', f'{EP}-002'])
        self.assertEqual(epics[0]['titre'], 'Créer un site')
        self.assertEqual(epics[0]['jira'], 'PRJ-27')
        self.assertEqual(epics[1]['titre'], 'alarmes temperature')
        self.assertIsNone(epics[1]['jira'])

    def test_no_backlog_no_epic(self):
        self.assertEqual(conflits.epics_du_studio(self.tmp.name), [])


class LeRattachement(Base):
    def test_the_model_call_carries_the_epics_and_the_cases_and_nothing_else(self):
        faux = Faux(AVIS)
        r = conflits.rattacher(self.studio, executer=faux)
        self.assertEqual(r['methode'], 'modèle')
        self.assertEqual(len(faux.appels), 1)                               # one call for every case
        cmd = faux.appels[0]['cmd']
        self.assertEqual(cmd[cmd.index('--model') + 1], 'sonnet')
        self.assertEqual(cmd[cmd.index('--tools') + 1], '')
        self.assertEqual(cmd[cmd.index('--setting-sources') + 1], '')
        entree = faux.appels[0]['entree']
        self.assertIn(f'{EP}-001 · Créer un site', entree)
        for cid in ('C1', 'C2', 'C3', 'C4'):
            self.assertIn(f'## {cid} ·', entree)
        self.assertEqual(r['usd'], 0.02)

    def test_it_writes_the_epic_and_never_the_client_wait_of_the_cases_to_confirm(self):
        r = conflits.rattacher(self.studio, executer=Faux(AVIS))
        self.assertEqual(r['client'], ['C1', 'C4'])                        # proposed for the client, nothing written
        self.assertEqual([self.cas(c)['file']['epic'] for c in ('C1', 'C2', 'C3', 'C4')],
                         [f'{EP}-001', f'{EP}-002', 'transverse', f'{EP}-001'])
        self.assertEqual([self.cas(c)['file']['attend'] for c in ('C1', 'C2', 'C3', 'C4')],
                         [None, None, None, None])        # Q13 (2026-12-03): the PM decides alone
        self.assertEqual(self.cas('C1')['file']['epic_texte'], f'{EP}-001 · Créer un site')

    def test_an_unknown_epic_in_the_answer_becomes_transverse(self):
        conflits.rattacher(self.studio, executer=Faux({'C1': f'{EP}-099', 'C2': 'n importe quoi', 'C3': None}))
        self.assertEqual([self.cas(c)['file']['epic'] for c in ('C1', 'C2', 'C3', 'C4')], ['transverse'] * 4)

    def test_cases_already_attached_are_not_sent_again(self):
        conflits.rattacher(self.studio, executer=Faux(AVIS))
        faux = Faux(AVIS)
        r = conflits.rattacher(self.studio, executer=faux)
        self.assertEqual((faux.appels, r['methode'], r['usd']), ([], 'rien', 0.0))

    def test_a_case_the_client_answered_is_not_put_back_on_his_list(self):
        conflits.rattacher(self.studio, executer=Faux(AVIS))
        registre.rattacher_cas(self.chemin, {'C1': {'attend': None}})
        conflits.rattacher(self.studio, executer=Faux(AVIS))
        self.assertIsNone(self.cas('C1')['file']['attend'])

    def test_a_settled_case_is_left_alone(self):
        os.remove(self.chemin)
        ecrire_registre(self.studio, tranche_le_dernier=True)
        r = conflits.rattacher(self.studio, executer=Faux(AVIS))
        self.assertNotIn('C4', r['attribution'])
        self.assertIsNone(self.cas('C4')['file']['epic'])

    def test_the_rehearsal_writes_nothing(self):
        octets = F.snapshot(self.studio)
        faux = Faux(AVIS)
        code, out = self.cli('rattacher', self.studio, '--essai', faux=faux)
        self.assertEqual(code, 0, out)
        self.assertEqual(F.snapshot(self.studio), octets)
        self.assertIn('Essai : rien', out)
        self.assertIn(f'{EP}-001 · Créer un site : 2 cas', out)

    def test_without_claude_the_keywords_do_it_and_it_is_said(self):
        os.environ['CONFLITS_JUGEMENT'] = 'sous-agents'
        code, out = self.cli('rattacher', self.studio)
        self.assertEqual(code, 0, out)
        self.assertIn('par mots-clés', out)
        self.assertIn('claude', out)
        self.assertEqual([self.cas(c)['file']['epic'] for c in ('C1', 'C2', 'C3', 'C4')],
                         [f'{EP}-001', f'{EP}-002', 'transverse', f'{EP}-001'])
        self.assertIn('Coût : aucun', out)

    def test_a_failed_call_falls_back_to_keywords(self):
        r = conflits.rattacher(self.studio, executer=Faux(panne=True))
        self.assertEqual(r['methode'], 'mots-clés')
        self.assertIn("n'a pas répondu", r['raison'])
        self.assertEqual(self.cas('C1')['file']['epic'], f'{EP}-001')

    def test_a_studio_without_epics_attaches_nothing(self):
        autre = F.make(pathlib.Path(self.tmp.name) / 'Studio - Sans backlog')
        ecrire_registre(autre)
        faux = Faux(AVIS)
        r = conflits.rattacher(autre, executer=faux)
        self.assertEqual((r['methode'], faux.appels), ('rien', []))
        self.assertIn("pas d'epic", r['raison'])

    def test_the_cases_go_in_batches_over_the_limit(self):
        epics = conflits.epics_du_studio(self.studio)
        cas = registre.lire_fichier(self.chemin)['cas']
        lots = conflits.lots_de_rattachement(epics, cas, limite=600)
        self.assertGreater(len(lots), 1)
        self.assertEqual(sorted(i for _, ids in lots for i in ids), ['C1', 'C2', 'C3', 'C4'])
        long = dict(cas[0], nouvelle=dict(cas[0]['nouvelle'], texte='x ' * 500))
        self.assertLess(len(conflits.texte_cas_pour_le_modele(long)), 800)   # a value is cut

    def test_the_output_is_one_line_per_epic_then_the_count_then_the_cost(self):
        code, out = self.cli('rattacher', self.studio, faux=Faux(AVIS))
        self.assertEqual(code, 0, out)
        lignes = out.splitlines()
        self.assertIn('Rattachement fait par le modèle', lignes[0])
        self.assertIn(f'{EP}-001 · Créer un site : 2 cas', lignes)
        self.assertIn(f'{EP}-002 · alarmes temperature : 1 cas', lignes)
        self.assertIn('Transverse : 1 cas', lignes)
        self.assertIn("4 conflits attendent ta décision (1 évident, 3 à trancher un par un), dont 2 que je propose d'envoyer au client si tu es d'accord.", lignes)
        self.assertTrue(any(l.startswith('Coût de la lecture : ') and '% de ta semaine' in l for l in lignes), out)

FICHE_COMPLETE = ("# Créer un site\n\n> panneau info\n### 1) Objectifs\n**Objectif principal**\nPermettre à l'opérateur de "
                  "déclarer un site et ses cellules.\n### 2) Périmètre\n**Inclus**\n- La création guidée du site.\n"
                  "### 3) Pré-requis\nTexte hors périmètre qui ne doit pas partir.\n")


class LesCasQuiAttendentLeClient(Base):
    """Step 2 fixes: what waits for the client is never asked of the PM again, and the attachment reads the sheets."""

    def plan(self):
        return str(pathlib.Path(self.tmp.name) / 'plan-essai.json')

    def test_forms_and_the_obvious_list_leave_out_the_cases_that_wait_for_the_client(self):
        self.rattacher_et_envoyer()                 # C1 and C4 wait for the client
        registre.rattacher_cas(self.chemin, {'C2': {'attend': 'client'}})    # and the obvious one too
        code, out = self.cli('formulaires', self.plan(), '--studio', self.studio)
        self.assertEqual(code, 0, out)
        formulaires = json.loads(out)['formulaires']
        textes = json.dumps(formulaires, ensure_ascii=False)
        self.assertIn('Date du comité de pilotage', textes)                   # C3, the only real decision left
        self.assertNotIn('écrans des sondes', textes)
        self.assertNotIn('déclaration avant plan', textes)
        code, out = self.cli('evidents', self.plan(), '--studio', self.studio)
        self.assertEqual(json.loads(out)['liste'], [])

    def test_valider_does_not_answer_a_case_that_waits_for_the_client(self):
        registre.rattacher_cas(self.chemin, {'C2': {'attend': 'client'}})
        code, out = self.cli('valider', self.plan(), '--studio', self.studio, '--pm', 'Camille')
        self.assertEqual(self.cas('C2')['etat'], 'ouvert')
        # the same case, no longer waiting: it is the obvious list's again
        registre.rattacher_cas(self.chemin, {'C2': {'attend': None}})
        code, out = self.cli('valider', self.plan(), '--studio', self.studio, '--pm', 'Camille')
        self.assertEqual(self.cas('C2')['etat'], 'tranché')

    def test_the_model_is_given_the_start_of_each_epic_sheet(self):
        (pathlib.Path(self.studio) / 'backlog' / f'{EP}-001-creer-site' / 'fiche-epic' / 'fiche-epic.md').write_text(
            FICHE_COMPLETE, encoding='utf-8')
        epics = conflits.epics_du_studio(self.studio)
        self.assertIn('Permettre à l\'opérateur de déclarer un site', epics[0]['resume'])
        self.assertIn('La création guidée du site', epics[0]['resume'])
        self.assertLessEqual(len(epics[0]['resume']), 620)
        self.assertEqual(epics[1]['resume'], '')                              # a folder without a sheet: its title only
        faux = Faux(AVIS)
        conflits.rattacher(self.studio, executer=faux)
        self.assertEqual(len(faux.appels), 1)
        entree = faux.appels[0]['entree']
        self.assertIn(f'{EP}-001 · Créer un site', entree)
        self.assertIn('Objectifs et périmètre : Objectif principal Permettre à l\'opérateur de déclarer un site', entree)
        self.assertNotIn('ne doit pas partir', entree)

    def test_tout_attaches_every_open_case_again_and_keeps_the_client_wait(self):
        self.rattacher_et_envoyer()
        registre.rattacher_cas(self.chemin, {'C1': {'attend': None}})         # the client answered C1
        faux = Faux({'C1': f'{EP}-002', 'C2': f'{EP}-001', 'C3': f'{EP}-002', 'C4': 'transverse'})
        r = conflits.rattacher(self.studio, executer=faux, tout=True)
        self.assertEqual(len(faux.appels), 1)
        self.assertEqual([self.cas(c)['file']['epic'] for c in ('C1', 'C2', 'C3', 'C4')],
                         [f'{EP}-002', f'{EP}-001', f'{EP}-002', 'transverse'])
        self.assertIsNone(self.cas('C1')['file']['attend'])                   # not put back on the client's list
        self.assertEqual(self.cas('C4')['file']['attend'], 'client')          # still waiting
        self.assertEqual(r['client'], ['C1'])                                 # proposed again, not written
        # without --tout the same call does nothing
        faux2 = Faux(AVIS)
        self.assertEqual(conflits.rattacher(self.studio, executer=faux2)['methode'], 'rien')
        self.assertEqual(faux2.appels, [])

    def test_tout_on_the_command_line(self):
        self.rattacher_et_envoyer()
        faux = Faux({'C1': 'transverse', 'C2': 'transverse', 'C3': 'transverse', 'C4': 'transverse'})
        code, out = self.cli('rattacher', self.studio, '--tout', faux=faux)
        self.assertEqual(code, 0, out)
        self.assertIn('Transverse : 4 cas', out)


class LaCorrection(Base):
    def test_corriger_sets_the_epic_of_named_cases_without_any_model_call(self):
        self.rattacher_et_envoyer()
        faux = Faux(AVIS)
        code, out = self.cli('rattacher', self.studio, '--corriger',
                             json.dumps({'C3': f'{EP}-002', 'sondes supprimés': 'transverse'}), faux=faux)
        self.assertEqual(code, 0, out)
        self.assertEqual(faux.appels, [])
        self.assertEqual((self.cas('C3')['file']['epic'], self.cas('C1')['file']['epic']), (f'{EP}-002', 'transverse'))
        self.assertEqual(self.cas('C1')['file']['attend'], 'client')        # only the epic moved
        self.assertIn('Rattachement corrigé, sans modèle.', out)

    def test_an_epic_can_be_named_by_its_title(self):
        code, out = self.cli('rattacher', self.studio, '--corriger', json.dumps({'C3': 'créer un site'}))
        self.assertEqual(code, 0, out)
        self.assertEqual(self.cas('C3')['file']['epic'], f'{EP}-001')

    def test_an_unknown_case_or_epic_changes_nothing(self):
        octets = self.chemin.read_bytes()
        for corriger in ({'C3': f'{EP}-099'}, {'C77': f'{EP}-001'}, {'C3': f'{EP}-001', 'C2': 'rien de connu'}):
            code, out = self.cli('rattacher', self.studio, '--corriger', json.dumps(corriger))
            self.assertEqual(code, 2, out)
            self.assertIn('Rien changé', out)
            self.assertEqual(self.chemin.read_bytes(), octets)


class LAttenteDuClient(Base):
    def test_attente_client_sets_and_ends_the_wait(self):
        code, out = self.cli('attente-client', self.studio, 'C3')
        self.assertEqual(code, 0, out)
        self.assertEqual(self.cas('C3')['file']['attend'], 'client')
        self.assertIn('attend le client', out)
        code, out = self.cli('attente-client', self.studio, 'comité pilotage', '--fin')
        self.assertEqual(code, 0, out)
        self.assertIsNone(self.cas('C3')['file']['attend'])
        self.assertIn('de nouveau ta décision', out)

    def test_trancher_and_rouvrir_keep_the_lines(self):
        self.rattacher_et_envoyer()
        self.cli('trancher', self.studio, 'C1', 'remplacer', '--pm', 'Camille')
        self.assertEqual(self.cas('C1')['etat'], 'tranché')
        self.cli('rouvrir', self.studio, 'C1')
        f = self.cas('C1')['file']
        self.assertEqual((self.cas('C1')['etat'], f['epic'], f['attend']), ('ouvert', f'{EP}-001', 'client'))


class OuvertsEnDeuxGroupes(Base):
    """`ouverts`: « À trancher par toi » (the PM's, as `compte` counts them) then « En attente du client », optionally
    for one epic; and `trancher` on a case that waits for the client (PM, 2026-12-02)."""

    def groupes(self, out):
        tete = [i for i, l in enumerate(out.splitlines()) if l.startswith(('À trancher par toi', 'En attente du client'))]
        lignes = out.splitlines()
        return lignes[tete[0]], lignes[tete[0] + 1:tete[1]], lignes[tete[1]], lignes[tete[1] + 1:]

    def test_two_groups_and_the_same_count_as_compte(self):
        self.rattacher_et_envoyer()               # C1 and C4 wait for the client
        code, out = self.cli('ouverts', self.studio)
        self.assertEqual(code, 0, out)
        h1, pm, h2, client = self.groupes(out)
        self.assertEqual(h1, 'À trancher par toi (2) :')
        self.assertTrue(h2.startswith('En attente du client (2) : ne bloquent pas une fiche ni un push'), h2)
        self.assertIn('« à confirmer par le client »', h2)
        self.assertEqual(len(pm), conflits.compte(self.studio)['pm'])
        self.assertTrue(any('Date du comité' in l for l in pm), out)
        self.assertTrue(any('écrans des sondes' in l for l in client), out)
        self.assertFalse(any('attend le client' in l for l in out.splitlines()), out)   # no trailing mark any more
        self.assertNotIn('C1', out)

    def test_nothing_waits_for_the_client(self):
        code, out = self.cli('ouverts', self.studio)
        h1, pm, h2, client = self.groupes(out)
        self.assertEqual((h1, len(pm), client), ('À trancher par toi (4) :', 4, []))
        self.assertIn('En attente du client (0)', h2)

    def test_epic_filter_lists_one_epic_and_counts_the_others_apart(self):
        self.rattacher_et_envoyer()
        code, out = self.cli('ouverts', self.studio, '--epic', f'{EP}-001')
        self.assertEqual(code, 0, out)
        h1, pm, h2, client = self.groupes(out)
        self.assertEqual((h1.split(' : ')[0], pm), (f"À trancher par toi (0) de l'epic {EP}-001", []))
        self.assertIn('(2)', h2)
        self.assertEqual(len([l for l in client if l.startswith('«')]), 2)
        self.assertIn('transverse : 1 à trancher par toi, 0 en attente du client', out)
        self.assertNotIn('Date du comité', '\n'.join(client))               # the transverse case is not listed
        code, out = self.cli('ouverts', self.studio, '--epic', f'{EP}-002')
        h1, pm, h2, client = self.groupes(out)
        self.assertEqual((len([l for l in pm if l.startswith('«')]), [l for l in client if l.startswith('«')]), (1, []))
        self.assertIn('Alarme de température', '\n'.join(pm))
        self.assertTrue(h2.startswith('En attente du client (0)'), h2)
        code, out = self.cli('ouverts', self.studio, '--epic', f'{EP}-003')    # an epic no case belongs to
        self.assertIn('À trancher par toi (0)', out)

    def test_epic_filter_is_read_as_an_epic_number(self):
        code, out = self.cli('ouverts', self.studio, '--epic', 'ep-001 · Créer un site')
        self.assertEqual(code, 0, out)
        code, out = self.cli('ouverts', self.studio, '--epic', 'créer un site')
        self.assertEqual(code, 2)
        self.assertIn('EP-nnn', out)

    def test_a_group_of_duplicates_counts_once_as_compte_does(self):
        self.rattacher_et_envoyer()
        registre.ecrire_groupes(self.studio, {'C1': ['C4']}, 'test')        # C4 attached to C1: both wait for the client
        code, out = self.cli('ouverts', self.studio)
        h1, pm, h2, client = self.groupes(out)
        self.assertEqual(h2.split(' : ')[0], 'En attente du client (1)')
        self.assertEqual(len([l for l in client if l.startswith('«')]), 1)
        self.assertEqual(conflits.compte(self.studio)['client'], 1)

    def test_each_client_case_says_where_it_stands(self):
        self.rattacher_et_envoyer()               # C1 and C4 wait for the client
        code, out = self.cli('ouverts', self.studio)                       # no .questions-client folder: tolerated
        self.assertEqual(len([l for l in out.splitlines() if l.endswith('pas encore posé')]), 2, out)
        self.assertIn('Pour les poser au client : /cockpit:questions-client', out)
        d = pathlib.Path(self.studio) / 'projet' / '.questions-client'
        d.mkdir(parents=True)
        (d / '2026-12-02.json').write_text(json.dumps({'version': 1, 'questionnaire': '2026-12-02', 'date': '2026-12-02',
            'questions': [{'id': 'C1', 'sortie': 'client', 'doublons': []},
                          {'id': 'C4', 'sortie': 'seance', 'seance': 'affinage', 'doublons': []}]}), encoding='utf-8')
        (d / 'casse.json').write_text('{pas du json', encoding='utf-8')
        code, out = self.cli('ouverts', self.studio)
        self.assertTrue(any('écrans des sondes' in l and l.endswith('dans le questionnaire du 02/12') for l in out.splitlines()), out)
        self.assertTrue(any('déclaration avant plan' in l and l.endswith('gardé pour une séance (affinage)')
                            for l in out.splitlines()), out)
        self.assertNotIn('questions-client', out)                          # nothing left to ask: no suggestion

    def test_trancher_a_case_that_waits_for_the_client(self):
        self.rattacher_et_envoyer()
        self.assertEqual(self.cas('C1')['file']['attend'], 'client')
        code, out = self.cli('trancher', self.studio, 'C1', 'remplacer', '--pm', 'Camille')
        self.assertEqual(code, 0, out)
        c = self.cas('C1')
        self.assertEqual((c['etat'], c['tranche']['choix']), ('tranché', 'remplacer'))
        # the leftover `Attend` line is inert: a settled case is in neither group nor in any count
        code, out = self.cli('ouverts', self.studio)
        self.assertNotIn('écrans des sondes', out)
        h1, pm, h2, client = self.groupes(out)
        self.assertEqual(h2.split(' : ')[0], 'En attente du client (1)')
        k = conflits.compte(self.studio)
        self.assertEqual((k['ouverts'], k['pm'], k['client']), (3, 2, 1))
        self.assertNotIn('écrans des sondes', json.dumps(registre.etat_du_registre(
            self.chemin.read_text(encoding='utf-8'))['ouverts']))
        # and the answer can be taken back as for any case
        self.cli('rouvrir', self.studio, 'C1')
        self.assertEqual(self.cas('C1')['etat'], 'ouvert')

    def test_trancher_the_same_case_by_its_title_words(self):
        self.rattacher_et_envoyer()
        code, out = self.cli('trancher', self.studio, 'déclaration avant plan', 'à confirmer avec le client', '--pm', 'Camille')
        self.assertEqual(code, 0, out)
        self.assertEqual(self.cas('C4')['etat'], 'tranché')


class LeRetourAuPM(Base):
    def test_only_the_cases_the_pm_never_chose_go_back(self):
        # C1 was set by the old automatism, C4 by the PM from the tab (a journal line), nothing else changes
        registre.rattacher_cas(self.chemin, {'C1': {'attend': 'client'}, 'C4': {'attend': 'client'}})
        conflits.journal(self.studio, 'Conflit C4 · Création de site : déclaration avant plan : à confirmer avec le client, attend sa réponse')
        octets = F.snapshot(self.studio)
        code, out = self.cli('rendre-au-pm', self.studio, '--essai')
        self.assertEqual(code, 0, out)
        self.assertIn('1 conflit que tu n\'avais pas choisi reviendraient', out)
        self.assertEqual(F.snapshot(self.studio), octets)
        code, out = self.cli('rendre-au-pm', self.studio)
        self.assertEqual((self.cas('C1')['file']['attend'], self.cas('C4')['file']['attend']), (None, 'client'))
        self.assertIn('3 conflits attendent ta décision', out)
        self.assertEqual(conflits.rendre_au_pm(self.studio)['rendus'], [])      # second run: nothing left


class LeCompte(Base):
    def test_the_headline_is_what_waits_for_the_pm(self):
        self.assertIn('4 conflits attendent ta décision (1 évident, 3 à trancher un par un)', conflits.texte_compte(self.studio))
        self.rattacher_et_envoyer()
        ligne = conflits.texte_compte(self.studio)
        self.assertTrue(ligne.startswith('2 conflits attendent ta décision (1 évident, 1 à trancher un par un), '
                                         '2 attendent le client, relu le '), ligne)
        c = conflits.compte(self.studio)
        self.assertEqual((c['ouverts'], c['pm'], c['client'], c['a_traiter']),
                         (4, 2, 2, {'evident': 1, 'arbitrage': 1}))

    def test_cases_judged_for_the_client_stay_the_pms_and_are_counted_as_proposals(self):
        # Q13 (2026-12-03): the tab and the count agree, no case left for the client without the PM's word.
        conflits.rattacher(self.studio, executer=Faux(AVIS))
        c = conflits.compte(self.studio)
        self.assertEqual((c['pm'], c['client'], c['propose_client']), (4, 0, 2))
        self.assertIn("4 conflits attendent ta décision (1 évident, 3 à trancher un par un), dont 2 que je propose "
                      "d'envoyer au client si tu es d'accord", conflits.texte_compte(self.studio))
        vue = projets.conflits_du_registre(str(self.studio))
        self.assertEqual((vue['pm'], vue['client'], vue['propose_client']), (4, 0, 2))
        self.assertEqual(len(vue['ouverts']), 4)
        # the PM sends one: it leaves his count and his proposals, and is counted as waiting for the client
        registre.rattacher_cas(self.chemin, {'C1': {'attend': 'client'}})
        c = conflits.compte(self.studio)
        self.assertEqual((c['pm'], c['client'], c['propose_client']), (3, 1, 1))
        # the list the PM reads marks the proposal
        self.assertIn('proposé pour le client', conflits.texte_ouverts(self.studio))

    def test_the_reminder_counts_the_pm_cases_only(self):
        texte = self.chemin.read_text(encoding='utf-8')
        c = registre.etat_du_registre(texte, reglages={'relance_cas': 3, 'relance_jours': 99999})
        self.assertTrue(c['relance'])
        self.rattacher_et_envoyer()
        c = registre.etat_du_registre(self.chemin.read_text(encoding='utf-8'), reglages={'relance_cas': 3, 'relance_jours': 99999})
        self.assertFalse(c['relance'])

    def test_mon_studio_shows_the_same_number(self):
        self.rattacher_et_envoyer()
        vue = projets.conflits_du_registre(str(self.studio))
        c = conflits.compte(self.studio)
        self.assertEqual((len(vue['ouverts']), vue['pm'], vue['client']), (c['pm'], c['pm'], c['client']))
        self.assertEqual(vue['a_traiter'], c['a_traiter'])
        self.assertEqual({x['id'] for x in vue['ouverts']}, {'C2', 'C3'})       # what waits for the client is not listed

    def test_the_global_row_carries_the_client_count(self):
        self.rattacher_et_envoyer()
        lignes = projets.conflits_global([{'role': 'pm', 'nom': 'Alpha', 'dossier': str(self.studio)}], [])
        self.assertEqual((lignes[0]['ouverts'], lignes[0]['client']), (2, 2))

    def test_the_status_line_says_what_waits_for_the_client(self):
        self.rattacher_et_envoyer()
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            conflits.main(['attente', str(self.studio)])
        self.assertIn('En attente du client : 2', out.getvalue())


class ALInscription(Base):
    """A judged case is written with its epic, and « Attend : client » when its recommendation says so."""

    def setUp(self):
        super().setUp()
        os.remove(self.chemin)
        plan = conflits.releve(self.studio)
        self.plan = plan

    def test_the_judgment_brief_asks_for_the_epic_and_lists_them(self):
        self.assertIn('`epic`', conflits.CONSIGNE_JUGEMENT)
        sujets = self.plan['sujets']
        self.assertTrue(sujets)
        texte = conflits.texte_lot(self.plan, 1)
        self.assertIn('## Epics du Studio', texte)
        self.assertIn(f'- {EP}-001 · Créer un site (epic Jira PRJ-27)', texte)

    def test_valider_jugement_checks_the_epic_against_the_list(self):
        s = self.plan['sujets'][0]
        base = {'sujet': s['id'], 'classe': 'PM', 'titre': 'Un titre en clair', 'recommande': 'remplacer'}
        self.assertEqual(conflits.valider_jugement(self.plan, dict(base, epic=f'{EP}-002'))['epic'], f'{EP}-002')
        self.assertEqual(conflits.valider_jugement(self.plan, dict(base, epic=f'{EP}-042'))['epic'], 'transverse')
        self.assertEqual(conflits.valider_jugement(self.plan, base)['epic'], 'transverse')

    def test_a_studio_without_epics_asks_nothing_and_writes_no_epic(self):
        autre = F.make(pathlib.Path(self.tmp.name) / 'Studio - Sans backlog')
        plan = conflits.releve(autre)
        self.assertNotIn('## Epics du Studio', conflits.texte_lot(plan, 1))
        s = plan['sujets'][0]
        v = conflits.valider_jugement(plan, {'sujet': s['id'], 'classe': 'PM', 'titre': 'Un titre', 'epic': f'{EP}-001'})
        self.assertIsNone(v['epic'])

    def test_the_case_is_written_with_its_epic_and_never_with_a_client_wait(self):
        jugements = []
        for k, (s, (epic, reco)) in enumerate(zip(self.plan['sujets'][:2], ((f'{EP}-001', 'à confirmer avec le client'), (f'{EP}-002', 'remplacer')))):
            jugements.append({'sujet': s['id'], 'classe': 'PM', 'titre': f"Titre de la décision {k} en clair", 'epic': epic,
                              'recommande': reco, 'pourquoi': 'Parce que.'})
        self.assertEqual(conflits.juger(self.plan, jugements), [])
        conflits.ecrire(self.plan, 'Camille', decisions_seules=True)
        cas = registre.lire_fichier(self.chemin)['cas']
        self.assertEqual(len(cas), 2)
        par_epic = {c['file']['epic']: c['file']['attend'] for c in cas}
        self.assertEqual(par_epic, {f'{EP}-001': None, f'{EP}-002': None})     # Q13: « for the client » is no departure
        c1 = next(c for c in cas if c['file']['epic'] == f'{EP}-001')
        self.assertEqual(c1['file']['epic_texte'], f'{EP}-001 · Créer un site')


class LaPasseDuMatin(Base):
    def test_the_morning_pass_attaches_the_cases_the_ingestion_wrote_and_costs_nothing_when_none(self):
        faux = Faux(AVIS)
        with unittest.mock.patch.object(conflits, 'releve', return_value={'depuis': '2026-11-09', 'sujets': [], 'lots': [],
                                                                          'studio': str(self.studio), 'date': '2026-11-10'}),\
                unittest.mock.patch.object(conflits, 'cloturer_sans_sujet'),\
                unittest.mock.patch.object(conflits, 'cas_tranches_par_le_studio', return_value=([], 0.0)):
            x = conflits.passe_auto(self.studio, executer=faux)
            self.assertEqual(len(faux.appels), 1)
            self.assertEqual(x['cas_rattaches'], 4)
            self.assertEqual((x['cas_ouverts'], x['cas_client']), (4, 0))      # nothing leaves the PM's list alone
            self.assertEqual(x['usd'], 0.02)
            x = conflits.passe_auto(self.studio, executer=faux)
            self.assertEqual(len(faux.appels), 1)                         # nothing left to attach: no call, no cost
            self.assertEqual((x['cas_rattaches'], x['usd']), (0, 0.0))


if __name__ == '__main__':
    unittest.main()
