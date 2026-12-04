"""Questions for the client, step 1: the candidates (open questions the client can settle, conflicts waiting for the
client), duplicates grouped, what already left set aside, and what the Studio already settles (without the model, then
with a fake of `claude -p`). python3 -m unittest discover -s tests

Synthetic Studio (tests/_studio_conflits.py) with stakeholders, open questions in the real formats and a register."""
import _isolation  # noqa: F401 (HOME and env point to a temp folder)
import contextlib
import importlib.util
import io
import json
import os
import pathlib
import re
import tempfile
import types
import unittest
import unittest.mock

import _studio_conflits as F

EP = 'EP'      # epic ids are built, not written: the confidentiality guard reads any XX-nnn as a ticket
ROOT = pathlib.Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('questions_client_t',
                                              ROOT / 'skills' / 'questions-client' / 'scripts' / 'questions_client.py')
qc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(qc)
registre = qc.registre

PARTIES = """# Parties prenantes

| Nom | Rôle | Organisation | Contact | Notes |
|-----|------|-------------|---------|-------|
| Jeanne Durand | Dirigeante | Alpha Silos | — | Décide côté client. |
| Paul Lenoir | Technicien | Alpha Silos | — | — |
| Camille Martin | PM | theTribe | — | — |
| Hugo Petit | Développeur | theTribe | — | — |
"""

FICHE = "# Fiche Projet\n\n| Champ | Valeur |\n|-------|--------|\n| **Client** | Alpha Silos (Jeanne Durand) |\n"

QUESTIONS = """# Questions ouvertes

## ~~QO-001~~ — Couleur du bandeau — 🟢 Résolue (2026-10-02)

- **Question** : bleu ou vert ?
- **À trancher par** : Jeanne Durand.

## QO-002 : Fréquence des relevés gardés : 🟠 Ouverte

- **Source** : atelier du 2026-10-10
- **Question** : un relevé toutes les deux heures suffit-il ? Proposition : oui, le même pour tous les sites.
- **À trancher par** : Camille Martin, avec Jeanne Durand.
- **Recoupe** : PRJ-41, QO-005
- **Ajouté le** : 2026-10-10

## QO-003 : Bibliothèque de graphiques : 🟠 Ouverte

- **Question** : quelle bibliothèque pour les courbes ?
- **À trancher par** : Hugo Petit (équipe theTribe).
- **Ajouté le** : 2026-10-11

## QO-004 : Nombre de sites pilotes : 🟠 Ouverte

- **Question** : combien de sites pour le pilote ?
- **Ajouté le** : 2026-10-12

## QO-005 : Contact d'urgence à la création d'un site : 🟠 Ouverte

- **Question** : faut-il un contact d'urgence obligatoire à la création d'un site ?
- **À trancher par** : Jeanne Durand.
- **Ajouté le** : 2026-10-12

## QO-006 : Export des alarmes pour l'inspection : 🟠 Ouverte

- **Question** : quel format pour l'inspection ?
- **À trancher par** : Paul Lenoir.
- **Ajouté le** : 2026-10-13
- ➡️ **MAJ 2026-10-20 (point client)** : tranchée, un PDF récapitulatif suffit.

## QO-007 : Logo en vectoriel : 🟠 Ouverte

- **Question** : peux-tu nous envoyer le logo en vectoriel ?
- **À trancher par** : Jeanne Durand.
- **Ajouté le** : 2026-10-14

## QO-008 : Rappel des alarmes non traitées : 🟠 Ouverte

- **Question** : faut-il rappeler une alarme non traitée au bout d'une heure ?
- **À trancher par** : Jeanne Durand.
- **Ajouté le** : 2026-10-14

## QO-009 : Durée de garde de l'historique : sans objet

- **Question** : combien d'années ?
- **À trancher par** : Jeanne Durand.
"""

DECISIONS = """# Journal des décisions

## PRJ-50 — Pas de contact d'urgence à la création

- **Date** : 2026-10-25
- **Statut** : `actif`
- **Décision** : pas de contact d'urgence à la création d'un site ; répond à QO-005, close.

## PRJ-51 — Logo et icônes

- **Date** : 2026-10-26
- **Statut** : `actif`
- **Décision** : les icônes reprennent la marque du client.
- **Conséquences** : le logo vectoriel reste à demander (QO-007, toujours ouverte).

## PRJ-52 — Rappels d'alarme

- **Date** : 2026-10-14
- **Statut** : `actif`
- **Décision** : rappel d'une alarme non traitée, réglé par site (QO-008).

## PRJ-53 — Garde des relevés

- **Date** : 2026-10-20
- **Statut** : `actif`
- **Décision** : les relevés sont gardés deux ans, un toutes les deux heures, le même intervalle pour tous les sites.
"""


def valeur(texte, source='sources/mail.md', date='05/11/2026'):
    return {'texte': texte, 'source': source, 'date': date}


def avec_projet(studio):
    s = pathlib.Path(studio)
    for rel, texte in {'projet/stakeholders.md': PARTIES, 'projet/fiche-projet.md': FICHE,
                       'projet/questions-ouvertes.md': QUESTIONS, 'projet/decisions-log.md': DECISIONS}.items():
        (s / rel).write_text(texte, encoding='utf-8')
    b = s / 'backlog' / f'{EP}-002-releves'
    (b / 'fiche-epic').mkdir(parents=True)
    (b / 'fiche-epic' / 'fiche-epic.md').write_text('# Garder les relevés\n\nTickets : PRJ-41.\n', encoding='utf-8')
    (b / 'fiche-epic' / 'REPRISE.md').write_text('- **Clé Jira** : PRJ-40 (Epic)\n', encoding='utf-8')
    chemin = registre.chemin_du_studio(s)
    cas = [  # sujet, ancienne, nouvelle, file
        ('Fréquence des relevés gardés', 'toutes les heures', 'toutes les deux heures (QO-002)',
         {'recommande': 'à confirmer avec le client', 'attend': 'client', 'epic_texte': f'{EP}-002 · Garder les relevés'}),
        ('Seuil critique par produit', 'un seuil par site', 'un seuil par produit',
         {'recommande': 'à confirmer avec le client'}),
        ('Date du comité de pilotage', 'le mardi', 'le jeudi', {'recommande': 'remplacer'}),
        ('Nom de la plateforme', 'Alpha Web', 'Alpha Supervision',
         {'recommande': 'à confirmer avec le client', 'epic_texte': 'transverse'}),
    ]
    for sujet, a, n, f in cas:
        registre.ajouter(chemin, sujet, valeur(a, 'projet/a.md', '01/10/2026'), valeur(n, 'sources/n.md', '20/10/2026'),
                         False, '2026-10-21', file=dict({'niveau': 'arbitrage', 'ajoute_par': 'ingestion auto'}, **f))
    return s


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.studio = avec_projet(F.make(pathlib.Path(self.tmp.name) / 'Studio - Projet Alpha'))
        env = unittest.mock.patch.dict(os.environ, {'CONFLITS_CLAUDE': '/faux/claude',
                                                    'MON_STUDIO': str(pathlib.Path(self.tmp.name) / 'pas-de-mon-studio')})
        env.start()
        self.addCleanup(env.stop)
        os.environ.pop('CONFLITS_JUGEMENT', None)

    def releve(self, avec_conflits=False):
        return qc.releve(self.studio, avec_conflits)      # since Q13 the list carries open questions only

    def ids(self, r=None):
        return [c['id'] for c in (r or self.releve())['candidates']]

    def une(self, cid, r=None):
        return next(c for c in (r or self.releve())['candidates'] if c['id'] == cid)


class LesQuestionsOuvertes(Base):
    def test_a_closed_struck_or_set_aside_question_is_not_a_candidate(self):
        ids = self.ids()
        self.assertNotIn('QO-001', ids)
        self.assertNotIn('QO-009', ids)

    def test_a_question_for_the_team_is_not_a_candidate(self):
        self.assertNotIn('QO-003', self.ids())

    def test_a_question_that_names_the_client_is_kept_even_with_the_pm(self):
        self.assertEqual(self.une('QO-002')['destinataire'], 'client')

    def test_a_question_without_recipient_is_kept_and_says_so(self):
        self.assertEqual(self.une('QO-004')['destinataire'], 'inconnu')

    def test_the_client_names_come_from_the_stakeholders_and_the_project_sheet(self):
        noms = qc.noms_du_client(self.studio)
        self.assertTrue({'jeanne', 'durand', 'paul', 'lenoir', 'alpha', 'silos'} <= noms)
        self.assertFalse({'camille', 'martin', 'hugo', 'petit', 'thetribe'} & noms)

    def test_question_proposition_date_sources_and_epic(self):
        c = self.une('QO-002')
        self.assertEqual(c['type'], 'question')
        self.assertEqual(c['titre'], 'Fréquence des relevés gardés')
        self.assertEqual(c['question'], 'un relevé toutes les deux heures suffit-il ?')
        self.assertEqual(c['proposition'], 'oui, le même pour tous les sites.')
        self.assertEqual(c['date'], '2026-10-10')
        self.assertEqual(c['epic'], f'{EP}-002')          # « Recoupe » cites a ticket only this epic's sheet cites
        self.assertIn('projet/questions-ouvertes.md:', ' '.join(c['sources']))


class LesConflits(Base):
    def test_the_list_carries_no_conflict_since_q13(self):
        r = self.releve()
        self.assertEqual({c['type'] for c in r['candidates']}, {'question'})
        self.assertEqual(r['compte']['conflits'], 0)
        self.assertEqual(self.une('QO-002', r)['doublons'], [])
        self.assertNotIn('conflit', qc.texte(r, self.studio))

    def test_a_case_waiting_for_the_client_is_kept_with_its_epic(self):
        r = self.releve(True)       # the list as it was before Q13
        tous = {c['id']: c for c in r['candidates']}
        groupe = [d['id'] for c in tous.values() for d in c['doublons']]
        self.assertIn('C1', groupe)            # same subject as QO-002: under it
        self.assertEqual(self.une('QO-002', r)['doublons'][0]['raison'], 'C1 cite QO-002')

    def test_a_case_only_recommended_for_the_client_stays_the_pms_first(self):
        # Q13 (2026-12-03): C2 is recommended « à confirmer avec le client » but nobody sent it: not the client's.
        self.assertEqual([c['id'] for c in qc.conflits_client(self.studio)], ['C1'])

    def test_a_case_to_confirm_with_the_client_not_yet_attached_is_kept_in_the_old_list(self):
        c = self.une('C2', self.releve(True))
        self.assertEqual((c['type'], c['proposition'], c['epic']), ('conflit', 'un seuil par produit', ''))
        self.assertIn('Avant : un seuil par site', c['question'])

    def test_a_case_the_pm_settles_or_took_off_the_client_list_is_not_a_candidate(self):
        ids = self.ids(self.releve(True))
        self.assertNotIn('C3', ids)           # « remplacer »: the PM's
        self.assertNotIn('C4', ids)           # attached, recommended for the client, no « Attend »: the PM took it off


class LesDoublons(Base):
    def test_two_close_titles_are_grouped_once_without_chains(self):
        a = {'id': 'QO-010', 'type': 'question', 'titre': 'Rappel des alarmes non traitées', 'recoupe': ''}
        b = {'id': 'QO-011', 'type': 'question', 'titre': 'Alarmes non traitées : quel rappel', 'recoupe': ''}
        c = {'id': 'QO-012', 'type': 'question', 'titre': 'Couleur des alarmes', 'recoupe': 'QO-011'}
        g = qc.regrouper([dict(x) for x in (a, b, c)])
        self.assertEqual([x['id'] for x in g], ['QO-010', 'QO-012'])
        self.assertEqual([d['id'] for d in g[0]['doublons']], ['QO-011'])

    def test_a_citation_without_any_common_word_does_not_group(self):
        a = {'id': 'QO-020', 'type': 'question', 'titre': 'Logo du client', 'recoupe': ''}
        b = {'id': 'QO-021', 'type': 'question', 'titre': 'Parcours d’inscription', 'recoupe': 'QO-020'}
        self.assertEqual(len(qc.regrouper([a, b])), 2)


class DejaParties(Base):
    def ecrire(self, nom, contenu):
        d = pathlib.Path(self.studio) / qc.DOSSIER
        d.mkdir(parents=True, exist_ok=True)
        (d / nom).write_text(contenu if isinstance(contenu, str) else json.dumps(contenu), encoding='utf-8')

    def test_the_folder_is_empty_at_first(self):
        r = self.releve()
        self.assertEqual((r['compte']['exclues'], r['illisibles']), (0, []))

    def test_what_left_or_is_kept_for_a_session_is_left_out_with_its_group(self):
        self.ecrire('2026-11-02.json', {'version': 1, 'questionnaire': '2026-11-02', 'questions': [
            {'id': 'C1', 'sortie': 'client'}, {'id': 'QO-007', 'sortie': 'seance', 'seance': 'affinage'},
            {'id': 'QO-008', 'sortie': 'pm'}, {'id': 'QO-004', 'sortie': 'ecartee'}]})
        r = self.releve(True)      # a list made before Q13: the group holds the conflict
        ids = self.ids(r)
        self.assertNotIn('QO-002', ids)       # its group holds C1, sent
        self.assertNotIn('QO-007', ids)
        self.assertNotIn('QO-008', ids)       # any of the four sorties leaves the list
        self.assertNotIn('QO-004', ids)
        self.assertEqual(r['compte']['exclues'], 4)

    def test_an_unreadable_file_is_reported_not_fatal(self):
        self.ecrire('casse.json', '{pas du json')
        r = self.releve()
        self.assertEqual(r['illisibles'], ['casse.json'])
        self.assertIn('QO-002', self.ids(r))


class DejaTrancheSansModele(Base):
    def test_a_question_cited_as_closed_by_a_later_decision_is_flagged_not_removed(self):
        d = self.une('QO-005')['deja_tranchee']
        self.assertEqual((d['tranchee'], d['ref'], d['par']), (True, 'PRJ-50', 'script'))

    def test_a_decision_that_says_the_question_stays_open_does_not_flag_it(self):
        self.assertIsNone(self.une('QO-007')['deja_tranchee'])

    def test_a_decision_of_the_same_day_raised_the_question_it_does_not_settle_it(self):
        self.assertIsNone(self.une('QO-008')['deja_tranchee'])

    def test_an_update_line_that_says_settled_flags_it(self):
        d = self.une('QO-006')['deja_tranchee']
        self.assertTrue(d['tranchee'])
        self.assertIn('mise à jour', d['motif'])

    def test_nothing_is_written_in_the_studio(self):
        avant = F.snapshot(self.studio)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(qc.main(['candidates', str(self.studio)]), 0)
        self.assertEqual(F.snapshot(self.studio), avant)
        texte = out.getvalue()
        self.assertIn('questions pour le client', texte)
        self.assertIn('Déjà tranchée ? Oui (PRJ-50)', texte)
        self.assertIn('destinataire inconnu', texte)


def reponse(objet, usd=0.03):
    sortie = {'type': 'result', 'is_error': False, 'result': json.dumps(objet, ensure_ascii=False), 'total_cost_usd': usd,
              'duration_ms': 900, 'usage': {'input_tokens': 4000, 'output_tokens': 300}}
    return types.SimpleNamespace(returncode=0, stdout=json.dumps(sortie), stderr='')


class Faux:
    """Stands for `claude -p`: answers « oui » with PRJ-53 for QO-002 (and a reference it was not given for QO-004),
    « non » for the rest; `oublie`: ids left out of the answer; `panne`: every call fails."""
    def __init__(self, panne=False, oublie=()):
        self.appels, self.panne, self.oublie = [], panne, set(oublie)

    def __call__(self, cmd, entree, cwd, env):
        self.appels.append({'cmd': cmd, 'entree': entree})
        if self.panne:
            return types.SimpleNamespace(returncode=1, stdout='pas du json', stderr='boum')
        ids = re.findall(r'^## (\S+) · ', entree, re.M)
        objet = {}
        for i in ids:
            if i in self.oublie:
                continue
            if i == 'QO-002':
                objet[i] = {'tranchee': 'oui', 'motif': 'un relevé toutes les deux heures, pour tous les sites', 'ref': 'PRJ-53'}
            elif i == 'QO-004':
                objet[i] = {'tranchee': 'en partie', 'motif': 'deux sites', 'ref': 'PRJ-999'}
            else:
                objet[i] = {'tranchee': 'non', 'motif': 'rien ne le dit', 'ref': ''}
        self.oublie = set()
        return reponse(objet)


class DejaTrancheAvecModele(Base):
    def test_one_call_for_the_candidates_left_and_nothing_removed(self):
        faux = Faux()
        avant = F.snapshot(self.studio)
        r = qc.deja_tranche(self.studio, executer=faux)
        self.assertEqual(len(faux.appels), 1)
        envoyes = re.findall(r'^## (\S+) · ', faux.appels[0]['entree'], re.M)
        self.assertNotIn('QO-005', envoyes)   # already flagged by the script
        self.assertIn('QO-002', envoyes)
        self.assertEqual(faux.appels[0]['cmd'][faux.appels[0]['cmd'].index('--model') + 1], 'sonnet')
        c = self.une('QO-002', r)
        self.assertEqual((c['deja_tranchee']['tranchee'], c['deja_tranchee']['ref'], c['deja_tranchee']['par']),
                         (True, 'PRJ-53', 'modèle'))
        d = self.une('QO-004', r)['deja_tranchee']
        self.assertEqual((d['tranchee'], d['partielle'], d['ref']), (True, True, ''))   # a reference not given: cleared
        self.assertEqual(len(r['candidates']), len(self.releve()['candidates']))
        self.assertEqual(r['modele']['appels'], 1)
        self.assertAlmostEqual(r['modele']['usd'], 0.03)
        self.assertEqual(F.snapshot(self.studio), avant)

    def test_batches_of_ten(self):
        cs = [{'id': f'Q{i}', 'type': 'liste', 'titre': f'Question {i} sur les relevés', 'question': 'relevés gardés ?',
               'majs': []} for i in range(23)]
        self.assertEqual([len(ids) for _, ids, _ in qc.lots(cs, qc.references(self.studio))], [10, 10, 3])

    def test_a_candidate_left_out_of_the_answer_is_asked_again_once(self):
        faux = Faux(oublie={'QO-002'})
        r = qc.deja_tranche(self.studio, executer=faux)
        self.assertEqual(len(faux.appels), 2)
        self.assertEqual(re.findall(r'^## (\S+) · ', faux.appels[1]['entree'], re.M), ['QO-002'])
        self.assertTrue(self.une('QO-002', r)['deja_tranchee']['tranchee'])

    def test_a_failed_call_keeps_every_candidate_unverified(self):
        r = qc.deja_tranche(self.studio, executer=Faux(panne=True))
        self.assertEqual(r['modele']['methode'], 'sans modèle')
        self.assertIsNone(self.une('QO-002', r)['deja_tranchee'])
        self.assertEqual(self.une('QO-005', r)['deja_tranchee']['par'], 'script')
        self.assertIn('impossible', qc.texte(r, self.studio))

    def test_a_conflict_is_judged_only_against_entries_after_both_its_values(self):
        refs = qc.references(self.studio)
        c = dict(self.une('C2', self.releve(True)), titre='Garde des relevés', question='relevés gardés deux ans ?')
        self.assertEqual(c['apres'], '2026-10-20')
        self.assertNotIn('PRJ-53', [e['ref'] for e in qc.entrees_voisines(c, refs)])   # dated 2026-10-20: not after

    def test_a_hand_list_replayed_at_a_past_date(self):
        liste = pathlib.Path(self.tmp.name) / 'liste.json'
        liste.write_text(json.dumps([{'id': 'Q1', 'titre': 'Contact d’urgence',
                                      'question': 'un contact d’urgence obligatoire à la création ?',
                                      'date': '2026-10-12'}]), encoding='utf-8')
        faux = Faux()
        r = qc.deja_tranche(self.studio, fichier=str(liste), au='2026-10-25', executer=faux)
        self.assertEqual([c['id'] for c in r['candidates']], ['Q1'])
        self.assertNotIn('PRJ-50', faux.appels[0]['entree'])     # dated 2026-10-25: ignored by --au
        self.assertNotIn('Q1', [c['id'] for c in r['candidates'] if (c.get('deja_tranchee') or {}).get('par') == 'script'])


class LeSkill(unittest.TestCase):
    def test_the_skill_says_only_the_survey_exists(self):
        texte = (ROOT / 'skills' / 'questions-client' / 'SKILL.md').read_text(encoding='utf-8')
        self.assertIn('disable-model-invocation: true', texte)
        self.assertRegex(texte, r'questions_client\.py"? candidates')
        self.assertIn('deja-tranche', texte)


if __name__ == '__main__':
    unittest.main()
