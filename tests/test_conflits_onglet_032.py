"""The « Conflits » tab carried onto 0.3.32 (conflicts handled where their subject is worked):
python3 -m unittest discover -s tests -p test_conflits_onglet_032.py

- The tab lists only what waits for the PM himself, its count the register's one (registre.compter): never a case that
  waits for the client, a mechanical one, nor a duplicate attached to a group. Each row says its epic's title (or
  « transverse »); a group is one row, and its answer settles the group (registre.changer_etat carries it); a case
  attached to a group is never settled apart. The cases that wait for the client are given apart, folded in the page.
- « À confirmer avec le client » from the tab does not settle: the case waits for the client (« Attend : client », as
  `conflits.py attente-client`); « Revenir » gives it back to the PM.
- Safety (2026-11-27, a trial on a copy wrote the real Studio): every write of the tab goes to the Studio the page names.
  A plan copied from another Studio (its `studio` still naming it, accents NFD) is set aside; applied directly with a
  target, it is refused before any write. The real Studio is never written.
Synthetic Studios, temporary HOME, no real `claude` call."""
import _isolation  # noqa: F401 (HOME and env point to a temp folder)
import hashlib
import importlib.util
import json
import os
import pathlib
import shutil
import tempfile
import unicodedata
import unittest
from unittest import mock

import _studio_conflits as F
from test_conflits_onglet_trancher import REGISTRE, Base, charger, SCRIPTS
from test_conflits_parcours import JUGEMENTS, conflits as conflits_parcours, registre as registre_parcours


EP = 'E' + 'P'      # an epic key built here, never written whole (test_cockpit_confidentiality)


def empreintes(dossier):
    out = {}
    for racine, _, fichiers in os.walk(dossier):
        for f in fichiers:
            p = os.path.join(racine, f)
            with open(p, 'rb') as h:
                out[os.path.relpath(p, dossier)] = (hashlib.sha256(h.read()).hexdigest(), os.stat(p).st_mtime_ns)
    return out


def avec_lignes(texte, cid, lignes):
    """The register with `lignes` inserted right before the État line of case `cid`."""
    debut = texte.index(f'### {cid} · ')
    etat = texte.index('- **État** :', debut)
    return texte[:etat] + ''.join(l + '\n' for l in lignes) + texte[etat:]


C4 = """
### C4 · Comité de pilotage un jeudi sur deux
- **Détecté le** : 12/11/2026
- **Ancienne valeur** : le comité de pilotage du premier mardi du mois (source : 2-cadrage/roadmap.md, 02/09/2026)
- **Nouvelle valeur** : comité le jeudi (source : sources/2026-10-20-mail-atelier.md, 20/10/2026)
- **Déjà communiqué au client** : non
- **Options** : remplacer · à confirmer avec le client · simple discussion
- **État** : ouvert
"""


class Sujets(Base):
    """Epic, waiting for the client, groups of duplicates: what the tab shows and what its gestures do."""

    def setUp(self):
        super().setUp()
        texte = REGISTRE + C4
        texte = avec_lignes(texte, 'C1', ['- **Epic** : ' + EP + '-012 · Gouvernance du projet'])
        texte = avec_lignes(texte, 'C2', ['- **Epic** : transverse', '- **Attend** : client'])
        texte = avec_lignes(texte, 'C3', ['- **Epic** : transverse'])
        self.reg.write_text(texte, encoding='utf-8')
        d = self.studio / 'projet' / '.conflits'
        d.mkdir(parents=True, exist_ok=True)
        (d / 'groupes.json').write_text(json.dumps({'groupes': {'C1': ['C4']}, 'le': '2026-11-29', 'par': 'Camille'}),
                                        encoding='utf-8')
        self.p = charger('projets_onglet_032', SCRIPTS / 'projets.py')

    def tab(self):
        return self.p.conflits_du_registre(str(self.studio), [], instantane={})

    def test_the_tab_lists_what_waits_for_the_pm_with_the_registers_count(self):
        s = self.tab()
        par = {x['cas']: x for x in s['ouverts']}
        self.assertEqual(sorted(par), ['C1', 'C3'])       # not C2 (client), not C4 (attached to C1)
        n = self.r.compter(self.r.lire_fichier(self.reg)['cas'], self.r.lire_accord_mecaniques(str(self.studio)),
                           self.r.groupes(str(self.studio)))
        self.assertEqual(len(s['ouverts']), n['pm'])
        self.assertEqual((s['pm'], s['client']), (n['pm'], n['client']))
        self.assertEqual(par['C1']['epic'], 'Gouvernance du projet')
        self.assertEqual(par['C3']['epic'], 'transverse')
        self.assertEqual((par['C1']['groupe'], par['C3']['groupe']), (1, 0))
        # The client's cases carry what an open row carries (values, epic, options), so the PM can settle them (2026-12-02).
        self.assertEqual([x['id'] for x in s['attend_client']], ['C2'])
        c2 = s['attend_client'][0]
        self.assertEqual((c2['sujet'], c2['epic'], c2['attend']), ('Plafond de remise', 'transverse', 'client'))
        for champ in ('ancienne', 'nouvelle', 'cas', 'options', 'recommande', 'communique'):
            self.assertIn(champ, c2)
        self.assertTrue(c2['ancienne']['texte'] and c2['nouvelle']['texte'])
        self.assertEqual(c2['questionnaire'], 'pas encore posé')     # no .questions-client folder
        # Where it stands in the client's questionnaires (written by /cockpit:questions-client, read here).
        qc = self.studio / 'projet' / '.questions-client'
        qc.mkdir(parents=True)
        (qc / '2026-12-05.json').write_text(json.dumps({'version': 1, 'questionnaire': '2026-12-05', 'date': '2026-12-05',
            'questions': [{'id': 'C2', 'sortie': 'client'}, {'id': 'C3', 'sortie': 'seance', 'seance': 'copil'}]}), encoding='utf-8')
        (qc / 'abime.json').write_text('{', encoding='utf-8')
        self.assertEqual(self.tab()['attend_client'][0]['questionnaire'], 'dans le questionnaire du 05/12')
        (qc / '2026-12-05.json').write_text(json.dumps({'questions': [{'id': 'C2', 'sortie': 'seance', 'seance': 'copil'}]}), encoding='utf-8')
        self.assertEqual(self.tab()['attend_client'][0]['questionnaire'], 'gardé pour une séance (COPIL)')

    def test_a_case_waiting_for_the_client_is_settled_from_the_tab_and_leaves_both_lists(self):
        # The client answered: the PM settles from the folded block (2026-12-02). The verdict is written and the case
        # leaves « En attente du client » without coming back as a PM case; the PM's count does not move.
        pm = self.tab()['pm']
        r = self.onglet('choisir', 'C2', choix='remplacer')
        self.assertTrue(r['ok'], r)
        self.assertEqual(r['etat'], 'tranché')
        self.assertEqual(self.cas('C2')['tranche']['choix'], 'remplacer')
        s = self.tab()
        self.assertEqual([x['id'] for x in s['attend_client']], [])
        self.assertNotIn('C2', [x['id'] for x in s['ouverts']])
        self.assertEqual((s['pm'], s['client']), (pm, 0))
        self.assertIn('Plafond de remise', [x['sujet'] for x in s['journal']])
        # « Revenir » after that reopens it.
        self.assertTrue(self.onglet('revenir', 'C2')['ok'])
        self.assertEqual(self.cas('C2')['etat'], 'ouvert')
        # Known limit: trancher does not clear « Attend : client » (harmless while settled), so the reopened case goes
        # back to « En attente du client », not to the PM's list (changing that is conflits.py's, not the tab's).
        self.assertEqual(self.cas('C2')['file']['attend'], 'client')

    def test_a_case_waiting_for_the_client_goes_back_to_the_pm_with_revenir(self):
        r = self.onglet('revenir', 'C2')
        self.assertTrue(r['ok'] and not r['deja'], r)
        self.assertIsNone(self.cas('C2')['file']['attend'])
        s = self.tab()
        self.assertEqual(sorted(x['id'] for x in s['ouverts']), ['C1', 'C2', 'C3'])
        self.assertEqual(s['attend_client'], [])

    def test_an_answer_on_the_groups_main_case_settles_the_group_and_revenir_reopens_it(self):
        r = self.onglet('choisir', 'C1', choix='garder')
        self.assertTrue(r['ok'], r)
        self.assertEqual(r['groupe'], 1)
        self.assertEqual(self.cas('C1')['tranche']['choix'], 'simple discussion')
        self.assertEqual(self.cas('C4')['tranche']['choix'], 'simple discussion')
        self.assertTrue(self.onglet('revenir', 'C1')['ok'])
        self.assertEqual((self.cas('C1')['etat'], self.cas('C4')['etat']), ('ouvert', 'ouvert'))

    def test_a_case_attached_to_a_group_is_never_settled_apart(self):
        avant = self.reg.read_bytes()
        r = self.onglet('choisir', 'C4', choix='remplacer')
        self.assertFalse(r['ok'])
        self.assertIn('Comité de pilotage le jeudi', r['erreur'])
        self.assertNotIn('C1', r['erreur'])
        self.assertEqual(self.reg.read_bytes(), avant)

    def test_a_confirmer_waits_for_the_client_and_revenir_gives_it_back(self):
        r = self.onglet('choisir', 'C3', choix='à confirmer avec le client')
        self.assertTrue(r['ok'], r)
        self.assertEqual(r['etat'], 'attend le client')
        c3 = self.cas('C3')
        self.assertEqual((c3['etat'], c3['file']['attend'], c3['file']['epic']), ('ouvert', 'client', 'transverse'))
        s = self.tab()
        self.assertEqual([x['cas'] for x in s['ouverts']], ['C1'])
        self.assertEqual([x['id'] for x in s['attend_client']], ['C2', 'C3'])
        self.assertTrue(self.onglet('choisir', 'C3', choix='à confirmer avec le client')['deja'])
        r = self.onglet('revenir', 'C3')
        self.assertTrue(r['ok'] and not r['deja'], r)
        self.assertIsNone(self.cas('C3')['file']['attend'])
        self.assertEqual(sorted(x['cas'] for x in self.tab()['ouverts']), ['C1', 'C3'])

    def test_a_passs_cost_file_is_not_taken_for_a_plan(self):
        # A real Studio keeps passe-*.couts.json (a list) next to its plans: the tab failed on « revenir » (2026-12-01).
        (self.studio / 'projet' / '.conflits' / 'passe-2026-11-30.couts.json').write_text('[{"usd": 0.1}]', encoding='utf-8')
        self.assertTrue(self.onglet('choisir', 'C3', choix='garder')['ok'])
        self.assertTrue(self.onglet('revenir', 'C3')['ok'])
        self.assertEqual(self.cas('C3')['etat'], 'ouvert')


class PlanDuVraiStudio(unittest.TestCase):
    """The tab on a copy of a Studio whose plans still name the real one (its accents in NFD, as the Drive gives them)."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        env = mock.patch.dict(os.environ, {'CONFLITS_AUJOURDHUI': '2026-11-10', 'COCKPIT_IDENTITE': 'Camille'})
        env.start()
        self.addCleanup(env.stop)
        self.c, self.r = conflits_parcours, registre_parcours
        base = pathlib.Path(os.path.realpath(self.tmp.name))
        self.reel = F.make(base / unicodedata.normalize('NFD', 'Studio - Équipe Été'))
        plan = self.c.releve(self.reel)
        self.assertEqual(self.c.juger(plan, JUGEMENTS), [])
        self.c.ecrire(plan, 'Camille')
        plan['studio'] = unicodedata.normalize('NFD', str(self.reel))    # as a plan written on the Drive keeps it
        self.c.sauver_plan(self.c.chemin_plan_defaut(self.reel), plan)
        self.copie = base / 'verif' / 'Studio - Equipe Ete (copie)'
        shutil.copytree(self.reel, self.copie)
        self.plan_copie = self.copie / self.c.chemin_plan_defaut(self.reel).relative_to(self.reel)
        self.assertIn('Studio - E', json.loads(self.plan_copie.read_text(encoding='utf-8'))['studio'])
        self.reel_avant = empreintes(self.reel)

    def test_the_tab_on_the_copy_writes_the_copy_only(self):
        r = self.c.onglet(str(self.copie), 'choisir', 'C1', 'remplacer', None, 'Camille', lancer=lambda *a, **k: None)
        self.assertTrue(r['ok'], r)
        self.assertEqual(self.r.lire_fichier(self.r.chemin_du_studio(self.copie))['cas'][0]['tranche']['choix'], 'remplacer')
        self.assertEqual(self.r.lire_fichier(self.r.chemin_du_studio(self.reel))['cas'][0]['etat'], 'ouvert')
        self.assertTrue(self.c.onglet(str(self.copie), 'revenir', 'C1', None, None, 'Camille')['ok'])
        self.assertEqual(empreintes(self.reel), self.reel_avant, 'le vrai Studio a changé')

    def test_a_copied_plan_applied_with_its_target_is_refused_before_any_write(self):
        brut = json.loads(self.plan_copie.read_text(encoding='utf-8'))    # read raw: no check on the way in
        d = next(x for x in brut['decisions'] if x.get('cas') == 'C1')
        copie_avant = empreintes(self.copie)
        with self.assertRaises(self.c.PlanDUnAutreStudio):
            self.c.appliquer_reponse(brut, d, 'remplacer', 'Camille', studio=str(self.copie))
        with self.assertRaises(self.c.PlanDUnAutreStudio):
            self.c.repondre(brut, [{'cas': 'C1', 'choix': 'remplacer'}], 'Camille', studio=str(self.copie))
        cas = self.r.lire_fichier(self.r.chemin_du_studio(self.copie))['cas'][0]
        with self.assertRaises(self.c.PlanDUnAutreStudio):
            self.c.trancher_cas(str(self.copie), cas, 'remplacer', 'Camille', plans=[(self.plan_copie, brut)])
        self.assertEqual(empreintes(self.copie), copie_avant, 'la copie a changé')
        self.assertEqual(empreintes(self.reel), self.reel_avant, 'le vrai Studio a changé')

    def test_the_same_folder_in_nfc_or_nfd_is_the_same_studio(self):
        brut = json.loads(self.c.chemin_plan_defaut(self.reel).read_text(encoding='utf-8'))
        cible = unicodedata.normalize('NFC', str(self.reel))
        self.assertIs(self.c.verifier_plan(brut, cible), brut)
        self.assertEqual(self.c.cible_du_plan(brut, cible)['studio'], str(pathlib.Path(cible).resolve()))


if __name__ == '__main__':
    unittest.main()
