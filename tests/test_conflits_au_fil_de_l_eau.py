"""Tests of the conflicts that move day by day (PM, 2026-11-27): python3 -m unittest discover -s tests

From 25/11 nothing reached the register: the morning task could not read the subjects (too long), the connector cannot
write the Drive, and the next mornings were « too large ». Now the morning point launches the pass in the background;
the script judges the subjects by headless calls and writes the register. When the Studio changed, an open case that a
later decision settles, or whose old value is gone, is written « tranché … par le Studio (<file>) » and can be reopened.
The tab: a case shown is no longer new, one number in the banner, the button never opens an archived session.
Synthetic data, temporary HOME, no real call to Claude."""
import _isolation  # noqa: F401 (HOME and env point to a temp folder)
import datetime as dt
import importlib.util
import json
import os
import pathlib
import re
import tempfile
import unittest
from unittest import mock

import _studio_conflits as F

ROOT = pathlib.Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / 'skills' / 'mon-studio' / 'scripts'
LUNDI = dt.datetime(2026, 11, 16, 7, 31).timestamp()
CAS_OUVERT = """
### C3 · Remise sur les grosses commandes
- **Détecté le** : 10/11/2026
- **Ancienne valeur** : Remise de 15 % au-delà de 50 pièces (source : projet/decisions-log.md, 02/09/2026)
- **Nouvelle valeur** : Pas de remise au-delà de 50 pièces (source : sources/2026-11-14-cr-atelier.md, 14/11/2026)
- **Déjà communiqué au client** : non
- **Options** : remplacer · à confirmer avec le client · simple discussion
- **État** : ouvert
"""
LIGNE_NOUVELLE = "Le client revient en arrière : la remise portée à 15 % des commandes de plus de 50 pièces est annulée."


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
        self.mon_studio = racine / 'Mon Studio'
        (self.mon_studio / '.parc').mkdir(parents=True)
        self.studio = F.make(racine / 'Studio - Projet Alpha')
        self.env = mock.patch.dict(os.environ, {'CONFLITS_AUJOURDHUI': '2026-11-16', 'MON_STUDIO': str(self.mon_studio),
                                                'CONFLITS_CLAUDE': '/bin/false'})
        self.env.start()
        self.addCleanup(self.env.stop)
        self.c = charger('conflits_au_fil', ROOT / 'skills' / 'conflits' / 'scripts' / 'conflits.py')
        self.registre = self.c.registre
        self.reg = self.studio / 'projet' / 'conflits.md'
        self.m = charger('matin_au_fil', SCRIPTS / 'matin.py')
        self.m.parc.SORTIE, self.m.parc.INTERNE = self.mon_studio, self.mon_studio / '.parc'
        self.m._charger_conflits = lambda: self.c
        self.appels = []

    def passe_complete(self):
        plan = self.c.releve(str(self.studio))
        self.registre.poser_dernier_passage(self.reg, '2026-11-10')
        self.assertTrue(self.c.ecrire_lignes_lues(plan))

    def ajouter(self, rel, ligne):
        p = self.studio / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        with open(p, 'a', encoding='utf-8') as f:
            f.write(ligne + '\n')

    def avec_cas_ouvert(self):
        with open(self.reg, 'a', encoding='utf-8') as f:
            f.write(CAS_OUVERT)

    def faux_claude(self, tranche=None):
        """A headless call that judges every subject « rien » and, for the open cases, settles `tranche` (an id) by its
        first passage."""
        def appel(cli, texte, executer=None, consigne=None):
            self.appels.append(consigne)
            if consigne == self.c.CONSIGNE_TRANCHES:
                ids = re.findall(r'^- Extrait (\S+) ·', texte, re.M)
                pris = [i for i in ids if tranche and i.startswith(tranche + '.')]
                return ([{'sujet': tranche, 'choix': 'remplacer', 'passage': pris[0]}] if pris else []), {'usd': 0.01}
            return [{'sujet': s, 'classe': 'rien'} for s in re.findall(r'^## (S\d+) ·', texte, re.M)], \
                {'usd': 0.02, 'entree': 1, 'cache_ecrit': 0, 'cache_lu': 0, 'sortie': 1, 'secondes': 1}
        return mock.patch.object(self.c, 'appel_tete', side_effect=appel)


class LeMatinLanceLaPasse(Base):
    def test_once_a_day_in_the_background_and_nothing_for_the_task(self):
        lances = []
        studios = [{'nom': 'Projet Alpha', 'dossier': str(self.studio), 'role': 'pm'},
                   {'nom': 'Projet Beta', 'dossier': '/ailleurs', 'role': 'membre'}]
        self.assertEqual(self.m.passes_du_jour(studios, LUNDI, lances.append), [])
        self.assertEqual(lances, [[str(self.studio)]])
        self.assertEqual(self.m.passes_du_jour(studios, LUNDI + 600, lances.append), [])
        self.assertEqual(len(lances), 1)
        self.m.passes_du_jour(studios, LUNDI + 86400, lances.append)
        self.assertEqual(len(lances), 2)

    def test_a_launch_that_failed_is_tried_again_the_same_day(self):
        studios = [{'nom': 'Projet Alpha', 'dossier': str(self.studio), 'role': 'pm'}]
        def refuse(dossiers):
            raise OSError('refusé')
        self.assertEqual(self.m.passes_du_jour(studios, LUNDI, refuse), [])
        lances = []
        self.m.passes_du_jour(studios, LUNDI + 600, lances.append)
        self.assertEqual(lances, [[str(self.studio)]])

    def test_a_failed_settle_check_never_keeps_the_subjects_from_being_judged(self):
        self.avec_cas_ouvert()
        self.passe_complete()
        self.ajouter('sources/2026-11-14-cr-atelier.md', LIGNE_NOUVELLE)
        os.environ['CONFLITS_AUJOURDHUI'] = '2026-11-17'
        with self.faux_claude(), mock.patch.object(self.c, 'cas_tranches_par_le_studio', side_effect=TypeError('x')):
            x = self.c.passe_auto(str(self.studio))
        self.assertEqual(x['etat'], 'jugee')
        self.assertEqual(x['cas_inscrits'], 0)
        self.assertIn('cas_ouverts', x)
        self.assertEqual(self.registre.lire_fichier(self.reg)['dernier_passage'], '17/11/2026')

    def test_preparer_hands_no_conflicts_to_the_task(self):
        consigne = (ROOT / 'skills' / 'mon-studio' / 'assets' / 'consigne-point-du-matin.md').read_text(encoding='utf-8')
        self.assertIn('lance seul la passe des conflits', consigne)
        self.assertNotIn('conflits_consigne', consigne)

    def test_the_script_judges_and_writes_the_register(self):
        self.passe_complete()
        self.ajouter('sources/2026-11-14-cr-atelier.md', LIGNE_NOUVELLE)
        os.environ['CONFLITS_AUJOURDHUI'] = '2026-11-17'
        with self.faux_claude():
            faits = self.m.conflits_du_jour([str(self.studio)], LUNDI + 86400)
        self.assertEqual(faits[str(self.studio)]['etat'], 'jugee')
        self.assertEqual(self.registre.lire_fichier(self.reg)['dernier_passage'], '17/11/2026')
        note = json.loads((self.mon_studio / '.parc' / 'conflits-semaine.json').read_text(encoding='utf-8'))
        self.assertEqual(note['jour'], '2026-11-17')
        self.assertIn(str(self.studio), note['studios'])

    def test_without_claude_the_tab_says_the_pass_failed(self):
        self.passe_complete()
        with mock.patch.object(self.c, 'claude_cli', return_value=None):
            faits = self.m.conflits_du_jour([str(self.studio)], LUNDI)
        self.assertEqual(faits[str(self.studio)]['etat'], 'erreur')
        self.assertEqual(self.registre.lire_fichier(self.reg)['dernier_passage'], '10/11/2026')

    def test_over_the_ceiling_the_studio_waits(self):
        self.passe_complete()
        self.ajouter('sources/2026-11-14-cr-atelier.md', LIGNE_NOUVELLE)
        with self.faux_claude():
            x = self.c.passe_auto(str(self.studio), reste=10)
        self.assertEqual(x['etat'], 'trop')
        self.assertEqual(self.appels, [])

    def test_the_morning_ceiling_is_half_a_percent_of_the_week(self):
        self.assertLessEqual(self.c.PASSE_MATIN_CARACTERES, 2000000)


class TrancheParLeStudio(Base):
    def test_a_case_the_studio_settled_is_closed_with_its_source_and_can_reopen(self):
        self.avec_cas_ouvert()
        self.passe_complete()
        self.ajouter('2-cadrage/perimetre.md', "Décision du 15/11 : La remise de 15 % au-delà de 50 pièces est supprimée, confirmé par le client le 15/11.")
        os.environ['CONFLITS_AUJOURDHUI'] = '2026-11-17'
        with self.faux_claude(tranche='C3'):
            x = self.c.passe_auto(str(self.studio))
        self.assertEqual([t[0] for t in x['tranches']], ['C3'])
        c3 = next(c for c in self.registre.lire_fichier(self.reg)['cas'] if c['id'] == 'C3')
        self.assertEqual(c3['etat'], 'tranché')
        self.assertTrue(c3['tranche']['par'].startswith('le Studio ('), c3['tranche'])
        self.assertEqual(c3['tranche']['choix'], 'remplacer')
        journal = (self.studio / 'projet' / 'changelog.md').read_text(encoding='utf-8')
        self.assertIn('Conflit C3', journal)
        self.registre.changer_etat(self.reg, 'C3')          # what `conflits.py rouvrir` does
        self.assertEqual(next(c for c in self.registre.lire_fichier(self.reg)['cas'] if c['id'] == 'C3')['etat'], 'ouvert')

    def test_in_doubt_the_case_stays_open(self):
        self.avec_cas_ouvert()
        self.passe_complete()
        self.ajouter('2-cadrage/perimetre.md', "Décision du 15/11 : la remise de 15 % au-delà de 50 pièces reste à discuter.")
        with self.faux_claude(tranche=None):
            x = self.c.passe_auto(str(self.studio))
        self.assertEqual(x['tranches'], [])
        self.assertEqual(next(c for c in self.registre.lire_fichier(self.reg)['cas'] if c['id'] == 'C3')['etat'], 'ouvert')

    def test_nothing_new_in_the_studio_no_call(self):
        self.avec_cas_ouvert()
        self.passe_complete()
        with self.faux_claude(tranche='C3'):
            x = self.c.passe_auto(str(self.studio))
        self.assertEqual(x['etat'], 'rien')
        self.assertEqual(self.appels, [])

    def test_a_wrong_passage_or_choice_settles_nothing(self):
        self.avec_cas_ouvert()
        self.passe_complete()
        self.ajouter('2-cadrage/perimetre.md', "Décision du 15/11 : La remise de 15 % au-delà de 50 pièces est supprimée.")
        plan = self.c.releve(str(self.studio), None, True)
        for reponse in ([{'sujet': 'C3', 'choix': 'remplacer', 'passage': 'C9.1'}],
                        [{'sujet': 'C3', 'choix': 'à confirmer avec le client', 'passage': 'C3.1'}],
                        [{'sujet': 'C1', 'choix': 'remplacer', 'passage': 'C3.1'}],
                        [{'sujet': ['C3'], 'choix': 'remplacer', 'passage': 'C3.1'}]):
            with mock.patch.object(self.c, 'appel_tete', return_value=(reponse, {'usd': 0.0})):
                self.assertEqual(self.c.cas_tranches_par_le_studio(plan, '/bin/false')[0], [])


class Onglet(Base):
    def setUp(self):
        super().setUp()
        self.p = charger('projets_au_fil', SCRIPTS / 'projets.py')
        self.p.parc.SORTIE, self.p.parc.INTERNE = self.mon_studio, self.mon_studio / '.parc'
        self.avec_cas_ouvert()

    def test_a_case_shown_in_the_tab_is_no_longer_new(self):
        x = self.p.conflits_du_registre(str(self.studio))
        self.assertEqual(x['nouveaux'], 1)
        self.p.noter_vus_onglet(str(self.studio), x['max_id'])
        self.assertEqual(self.p.conflits_du_registre(str(self.studio))['nouveaux'], 0)
        self.p.noter_vus_onglet(str(self.studio), 1)        # never back
        self.assertEqual(self.p.conflits_du_registre(str(self.studio))['nouveaux'], 0)

    def test_never_an_archived_or_scheduled_session(self):
        titre = f"{self.p.parc.nom_projet(str(self.studio))} · Conflits Studio (rattrapage)"
        metas = [{'id': 'local_a', 'titre': titre, 'cwd': str(self.studio), 'archivee': True, 'activite': 9},
                 {'id': 'local_t', 'titre': titre, 'cwd': str(self.studio), 'tache': 'ingestion', 'activite': 8},
                 {'id': 'local_h', 'titre': 'Fiche epic', 'cwd': str(self.studio), 'activite': 5}]
        x = self.p.conflits_du_registre(str(self.studio), metas)
        self.assertIsNone(x['session'])
        self.assertEqual(x['session_studio'], 'local_h')
        metas.append({'id': 'local_v', 'titre': titre, 'cwd': str(self.studio), 'activite': 1})
        self.assertEqual(self.p.conflits_du_registre(str(self.studio), metas)['session']['sessionId'], 'local_v')

    def test_one_number_in_the_banner(self):
        page = (ROOT / 'skills' / 'mon-studio' / 'assets' / 'page-servie.html').read_text(encoding='utf-8')
        debut = page.index('$("projet-ligne-conflits").innerHTML')
        ligne = page[debut:page.index(';', debut)]
        self.assertNotIn('dans le registre du Studio', ligne)
        self.assertNotIn('nouveaux', ligne)
        self.assertNotIn('à relancer', ligne)
        self.assertIn('conflits_vus', page)
        self.assertIn('Trancher dans une session', page)

    def test_the_connector_notes_the_cases_shown(self):
        mcp = (SCRIPTS / 'mcp_mon_studio.py').read_text(encoding='utf-8')
        self.assertIn("'conflits_vus': {'type': 'integer'", mcp)
        self.assertIn('noter_vus_onglet(dossier, vus)', mcp)


class MemeDonnee(Base):
    """A subject about a fact already open joins its case (PM, Q53, 2026-11-27: « capteur en défaut » three times)."""
    def ouvrir(self):
        self.avec_cas_ouvert()
        self.registre.poser_dernier_passage(self.reg, '2026-11-10')
        self.ajouter('sources/2026-11-14-cr-atelier.md', LIGNE_NOUVELLE)
        self.ajouter('sources/2026-11-15-cr-point.md',
                     "Point du 15/11 : la remise de 15 % des commandes de plus de 50 pièces est bien supprimée.")
        plan = self.c.releve(str(self.studio), None, True)
        plan['cas_ouverts'] = [(c['id'], c['sujet']) for c in self.registre.ouverts(str(self.studio))['ouverts']]
        r = self.c.ouvrir_passe(str(self.studio), plan)
        return r['chemin'], [s['id'] for s in r['plan']['sujets']]

    def jugement(self, sid, meme_que=None):
        return {'sujet': sid, 'classe': 'PM', 'titre': 'Remise sur les grosses commandes supprimée',
                'contexte': "Le client a annulé la remise en atelier.", 'passages': [], 'recommande': 'remplacer',
                'pourquoi': 'Plus récent.', 'meme_que': meme_que}

    def cas(self):
        return [c['id'] for c in self.registre.lire_fichier(self.reg)['cas']]

    def test_the_open_cases_are_listed_for_the_judge(self):
        chemin, _ = self.ouvrir()
        texte = self.c.texte_lot(self.c.charger_plan(chemin), 1)
        self.assertIn('## Conflits déjà ouverts au registre', texte)
        self.assertIn('- C3 · Remise sur les grosses commandes', texte)
        self.assertIn('`meme_que`', self.c.CONSIGNE_JUGEMENT)

    def test_a_subject_about_an_open_case_adds_no_case(self):
        chemin, sujets = self.ouvrir()
        avant = self.cas()
        self.c.cloturer(chemin, [self.jugement(s, 'C3') for s in sujets])
        self.assertEqual(self.cas(), avant)

    def test_two_subjects_about_one_fact_make_one_decision(self):
        plan = {'cas_ouverts': [['C3', 'Remise']], 'decisions': [
            {'sujet': 'S1', 'meme_que': None}, {'sujet': 'S2', 'meme_que': 'S1'}, {'sujet': 'S3', 'meme_que': 'C3'},
            {'sujet': 'S4', 'meme_que': 'S5'}, {'sujet': 'S5', 'meme_que': 'S4'},
            {'sujet': 'S6', 'meme_que': 'S7'}, {'sujet': 'S7', 'meme_que': 'S8'}, {'sujet': 'S8', 'meme_que': 'S6'}]}
        self.c.sans_doublon(plan)
        self.assertEqual([d['sujet'] for d in plan['decisions']], ['S1', 'S4', 'S6', 'S7'])

    def test_an_unknown_id_is_ignored(self):
        chemin, sujets = self.ouvrir()
        avant = self.cas()
        self.c.cloturer(chemin, [self.jugement(sujets[0], 'C99')])
        self.assertEqual(len(self.cas()), len(avant) + 1)


if __name__ == '__main__':
    unittest.main()
