"""The same fact registered twice (PM, 2026-11-29): python3 -m unittest discover -s tests

The register's identity of a case was where its two values come from, never the fact they speak of: one fact seen
from other documents, or worded another way, became a second case and the PM was asked again (a real Studio:
« capteur en défaut » in five cases, a question settled on 11/11 asked again on 27/11). Now a new case about the same
fact is attached to the open one (or left out when the fact is settled and nothing is newer), and one gesture gathers
the duplicates already there: a main case, the others attached, one answer settles the group, the count shows a group
once, no line of the register is deleted. Synthetic, neutral data, temporary HOME."""
import _isolation  # noqa: F401 (HOME and env point to a temp folder)
import importlib.util
import json
import pathlib
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / 'skills' / 'conflits' / 'scripts'


def charger(nom, chemin):
    spec = importlib.util.spec_from_file_location(nom, chemin)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


registre = charger('registre_doublons', SCRIPTS / 'registre.py')
conflits = charger('conflits_doublons', SCRIPTS / 'conflits.py')


def cas(n, sujet, ancienne, nouvelle, dates=('01/11/2026', '05/11/2026'), etat='ouvert', niveau=None):
    return (f"### C{n} · {sujet}\n- **Détecté le** : 20/11/2026\n"
            f"- **Ancienne valeur** : {ancienne} (source : projet/a{n}.md, {dates[0]})\n"
            f"- **Nouvelle valeur** : {nouvelle} (source : projet/b{n}.md, {dates[1]})\n"
            "- **Déjà communiqué au client** : non\n- **Options** : remplacer · à confirmer avec le client · simple discussion\n"
            + (f"- **Niveau** : {niveau}\n" if niveau else '') + f"- **État** : {etat}\n")


REGISTRE = '# Registre des conflits\n\n' + '\n'.join([
    cas(1, 'Capteur en défaut: alerte technique ou non', 'alerte technique (PRJ-93)', 'aucune alerte (PRJ-111)'),
    cas(2, 'Capteur en défaut: alerte ou pas', 'une alerte part', 'rien ne part'),
    cas(3, 'Mode clair: maintenu ou non', 'le mode clair est demandé', 'le mode clair est retiré',
        dates=('01/11/2026', '09/11/2026')),
    cas(4, 'Mode clair maintenu malgré le mode sombre', 'produit sombre', 'mode clair au choix',
        dates=('01/11/2026', '09/11/2026'), etat='tranché le 11/11/2026 par Eric : remplacer'),
    cas(5, 'Taille de la story map dans la restitution', 'vingt cartes', 'trente cartes'),
    cas(6, 'Notes périmées de la story map', 'notes anciennes', 'notes à jour'),
    cas(7, 'Historique: intervalle réglable', 'quinze minutes (PRJ-122)', 'deux heures (PRJ-122)'),
    cas(8, "Intervalle de l'historique: 15 minutes ou 2 heures", 'quinze minutes (PRJ-122)', 'deux heures (PRJ-122)'),
    cas(9, 'Date de retour de Julie', 'lundi', 'mardi'),
])


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.studio = pathlib.Path(self.tmp.name) / 'Studio - Test'
        (self.studio / 'projet').mkdir(parents=True)
        (self.studio / '.claude').mkdir()
        (self.studio / '.claude' / '.studio-manifest.json').write_text('{}')
        self.chemin = self.studio / 'projet' / 'conflits.md'
        self.chemin.write_text(REGISTRE, encoding='utf-8')

    def lire(self):
        return registre.lire_fichier(self.chemin)

    def etats(self):
        return {c['id']: c['etat'] for c in self.lire()['cas']}


class MemeFait(Base):
    def test_titles_with_common_words_are_the_same_fact_but_one_shared_noun_is_not(self):
        e = {c['id']: registre._empreinte_fait(c) for c in self.lire()['cas']}
        self.assertEqual(registre.meme_fait(e['C1'], e['C2']), 'titres voisins')
        self.assertEqual(registre.meme_fait(e['C3'], e['C4']), 'titres voisins')
        self.assertIsNone(registre.meme_fait(e['C5'], e['C6']))           # « story map » alone
        self.assertIsNone(registre.meme_fait(e['C1'], e['C9']))

    def test_the_same_studio_references_make_one_fact_with_one_word_in_common(self):
        e = {c['id']: registre._empreinte_fait(c) for c in self.lire()['cas']}
        self.assertEqual(registre.meme_fait(e['C7'], e['C8']), 'mêmes références du Studio')

    def test_a_shared_reference_alone_is_not_enough(self):
        a = {'mots': {'colonne', 'capteur'}, 'codes': {'PRJ-1', 'PRJ-2'}}
        b = {'mots': {'alerte', 'reglage'}, 'codes': {'PRJ-1'}}
        c = {'mots': {'alerte', 'capteur'}, 'codes': {'PRJ-1', 'PRJ-2', 'PRJ-3', 'PRJ-4'}}
        self.assertIsNone(registre.meme_fait(a, b))
        self.assertIsNone(registre.meme_fait(a, c))                       # half the references but one word


class Regroupement(Base):
    def test_without_applying_nothing_is_written(self):
        avant = self.chemin.read_text(encoding='utf-8')
        r = registre.regrouper(self.studio, 'Eric')
        self.assertEqual(self.chemin.read_text(encoding='utf-8'), avant)
        self.assertFalse(registre.chemin_groupes(self.studio).exists())
        self.assertEqual({g['principal']: g['rattaches'] for g in r['groupes']},
                         {'C1': ['C2'], 'C4': ['C3'], 'C7': ['C8']})

    def test_applying_groups_without_losing_a_line_and_counts_a_group_once(self):
        avant = self.chemin.read_text(encoding='utf-8')
        n_avant = len(registre.ouverts(self.studio)['ouverts'])
        r = registre.regrouper(self.studio, 'Eric', appliquer=True)
        apres = self.chemin.read_text(encoding='utf-8')
        self.assertEqual(r['avant'], n_avant)
        self.assertEqual(r['apres'], len(registre.ouverts(self.studio)['ouverts']))
        self.assertEqual((n_avant, r['apres']), (8, 5))                   # C2 and C8 attached, C3 settled with C4
        # the register keeps every line: only the État line of C3 (settled with C4) changed
        self.assertEqual(len(self.lire()['cas']), 9)
        a, b = avant.splitlines(), apres.splitlines()
        self.assertEqual(len(a), len(b))
        self.assertEqual([(x, y) for x, y in zip(a, b) if x != y],
                         [('- **État** : ouvert', '- **État** : tranché le 11/11/2026 par Eric : remplacer')])
        self.assertEqual(self.etats()['C3'], 'tranché')
        self.assertEqual(self.lire()['cas'][2]['tranche']['par'], 'Eric')
        self.assertEqual(json.loads(registre.chemin_groupes(self.studio).read_text())['groupes'],
                         {'C1': ['C2'], 'C4': ['C3'], 'C7': ['C8']})

    def test_a_second_run_changes_nothing(self):
        registre.regrouper(self.studio, 'Eric', appliquer=True)
        texte = self.chemin.read_text(encoding='utf-8')
        groupes = registre.chemin_groupes(self.studio).read_text()
        r = registre.regrouper(self.studio, 'Eric', appliquer=True)
        self.assertEqual(r['groupes'], [])
        self.assertEqual(self.chemin.read_text(encoding='utf-8'), texte)
        self.assertEqual(registre.chemin_groupes(self.studio).read_text(), groupes)

    def test_an_open_case_newer_than_the_decision_stays_apart(self):
        texte = REGISTRE.replace('mode clair est retiré (source : projet/b3.md, 09/11/2026)',
                                 'mode clair est retiré (source : projet/b3.md, 20/11/2026)')
        self.chemin.write_text(texte, encoding='utf-8')
        r = registre.regrouper(self.studio, 'Eric', appliquer=True)
        self.assertEqual(self.etats()['C3'], 'ouvert')
        self.assertEqual([x['id'] for x in r['a_part']], ['C3'])
        self.assertNotIn('C3', registre.rattaches(registre.groupes(self.studio)))

    def test_one_answer_settles_the_group_and_reopening_reopens_it(self):
        registre.regrouper(self.studio, 'Eric', appliquer=True)
        registre.changer_etat(self.chemin, 'C1', 'remplacer', 'Eric', '29/11/2026')
        self.assertEqual((self.etats()['C1'], self.etats()['C2']), ('tranché', 'tranché'))
        self.assertEqual(self.lire()['cas'][1]['tranche']['choix'], 'remplacer')
        registre.changer_etat(self.chemin, 'C1')
        self.assertEqual((self.etats()['C1'], self.etats()['C2']), ('ouvert', 'ouvert'))

    def test_an_attached_case_settled_on_its_own_keeps_its_answer(self):
        registre.regrouper(self.studio, 'Eric', appliquer=True)
        registre.changer_etat(self.chemin, 'C2', 'simple discussion', 'Eric', '28/11/2026')
        registre.changer_etat(self.chemin, 'C1', 'remplacer', 'Eric', '29/11/2026')
        self.assertEqual(self.lire()['cas'][1]['tranche']['choix'], 'simple discussion')
        registre.changer_etat(self.chemin, 'C1')
        self.assertEqual(self.etats()['C2'], 'tranché')

    def test_detaching_a_wrong_link_counts_the_case_again(self):
        registre.regrouper(self.studio, 'Eric', appliquer=True)
        self.assertTrue(registre.detacher(self.studio, 'C8', 'Eric'))
        self.assertFalse(registre.detacher(self.studio, 'C8', 'Eric'))
        self.assertIn('C8', [c['id'] for c in registre.ouverts(self.studio)['ouverts']])

    def test_the_count_mon_studio_shows_counts_a_group_once(self):
        registre.regrouper(self.studio, 'Eric', appliquer=True)
        texte = self.chemin.read_text(encoding='utf-8')
        g = registre.groupes(self.studio)
        self.assertEqual(registre.etat_du_registre(texte, 0, None, groupes=g)['ouverts'], 5)
        self.assertEqual(registre.etat_du_registre(texte)['ouverts'], 7)   # a reader without the groups

    def test_a_group_file_that_makes_no_sense_is_ignored(self):
        g = registre._nettoyer_groupes({'groupes': {'C1': ['C2', 'C1', 'x'], 'C2': ['C5'], 'C3': ['C2'], 'zz': ['C9']}})
        self.assertEqual(g, {'C1': ['C2']})
        self.assertEqual(registre._nettoyer_groupes('n importe quoi'), {})


class Inscription(Base):
    """A new case about the fact of an existing one, through the way a relevé writes it (`enregistrer_decision`)."""

    def decision(self, titre, ancienne, nouvelle, dates=('15/11/2026', '25/11/2026'), sources=('x', 'y')):
        v = lambda t, d, s: {'texte': t, 'source': f'projet/{s}.md', 'date': d, 'document': None}
        return {'titre': titre, 'ancienne': v(ancienne, dates[0], sources[0]), 'nouvelle': v(nouvelle, dates[1], sources[1]),
                'communique': False, 'niveau': 'arbitrage', 'recommande': None, 'pourquoi': '', 'contexte': '',
                'raisons': []}

    def plan(self):
        p = conflits.plan_vide(str(self.studio))
        p['mode'] = 'passe'
        return p

    def enregistrer(self, **kw):
        d = self.decision(**kw)
        return conflits.enregistrer_decision(self.plan(), d)

    def test_a_new_case_on_an_open_fact_is_attached_to_it_and_not_counted(self):
        cid = self.enregistrer(titre='Capteur en défaut: alerte technique ou non', ancienne='avant', nouvelle='après',
                               sources=('autre1', 'autre2'))
        self.assertEqual(cid, 'C10')                                     # written: the register loses nothing
        self.assertEqual(registre.groupes(self.studio), {'C1': ['C10']})
        self.assertNotIn('C10', [c['id'] for c in registre.ouverts(self.studio)['ouverts']])
        # a third one joins the same group, not a second one
        self.enregistrer(titre="Capteur en défaut: l'alerte technique", ancienne='un', nouvelle='deux', sources=('s1', 's2'))
        self.assertEqual(registre.groupes(self.studio), {'C1': ['C10', 'C11']})

    def test_a_new_case_on_a_settled_fact_with_nothing_newer_is_left_out(self):
        registre.regrouper(self.studio, 'Eric', appliquer=True)
        avant = self.chemin.read_text(encoding='utf-8')
        cid = self.enregistrer(titre='Mode clair: maintenu ou non', ancienne='x', nouvelle='y',
                               dates=('02/11/2026', '09/11/2026'), sources=('p', 'q'))
        self.assertEqual(cid, 'C4')                                      # the settled case, nothing written
        self.assertEqual(self.chemin.read_text(encoding='utf-8'), avant)

    def test_a_new_case_on_a_settled_fact_with_something_newer_is_a_real_new_case(self):
        registre.regrouper(self.studio, 'Eric', appliquer=True)
        cid = self.enregistrer(titre='Mode clair: maintenu ou non', ancienne='x', nouvelle='y',
                               dates=('02/11/2026', '25/11/2026'), sources=('p', 'q'))
        self.assertEqual(cid, 'C10')
        self.assertNotIn('C10', registre.rattaches(registre.groupes(self.studio)))
        self.assertIn('C10', [c['id'] for c in registre.ouverts(self.studio)['ouverts']])

    def test_an_unrelated_case_is_a_case_of_its_own(self):
        cid = self.enregistrer(titre='Délai de livraison du lot deux', ancienne='a', nouvelle='b')
        self.assertEqual(registre.groupes(self.studio), {})
        self.assertEqual(cid, 'C10')

    def test_the_same_sources_still_give_the_same_case(self):
        a = self.enregistrer(titre='Délai de livraison du lot deux', ancienne='a', nouvelle='b')
        b = self.enregistrer(titre='Autre titre', ancienne='a', nouvelle='b')
        self.assertEqual(a, b)

    def test_an_attached_case_is_never_asked_by_the_conflicts_session(self):
        registre.regrouper(self.studio, 'Eric', appliquer=True)
        plan = self.plan()
        conflits.completer_du_registre(plan)
        asked = {d['cas'] for d in plan['decisions']}
        self.assertEqual(asked & {'C2', 'C8'}, set())
        self.assertTrue({'C1', 'C7', 'C5', 'C6', 'C9'} <= asked)
        self.assertEqual({d['cas'] for d in conflits._restantes(plan)} & {'C2', 'C8'}, set())

    def test_the_wait_the_pm_reads_counts_a_group_once(self):
        registre.regrouper(self.studio, 'Eric', appliquer=True)
        r = conflits.attente(str(self.studio))
        self.assertEqual(r['evidents'] + r['arbitrages'], 5)


class Commande(Base):
    def lancer(self, *args):
        import contextlib
        import io
        sortie = io.StringIO()
        with contextlib.redirect_stdout(sortie):
            code = conflits.main(list(args))
        return code, sortie.getvalue()

    def test_the_command_shows_then_applies_and_says_before_and_after(self):
        code, texte = self.lancer('regrouper', str(self.studio))
        self.assertEqual(code, 0)
        self.assertIn('Conflits ouverts : 8 avant, 5 après regroupement. Rien n\'est écrit', texte)
        self.assertFalse(registre.chemin_groupes(self.studio).exists())
        code, texte = self.lancer('regrouper', str(self.studio), '--appliquer', '--pm', 'Eric')
        self.assertEqual(code, 0)
        self.assertIn('Conflits ouverts : 8 avant, 5 après.', texte)
        self.assertTrue(registre.chemin_groupes(self.studio).exists())
        code, texte = self.lancer('regrouper', str(self.studio), '--appliquer', '--pm', 'Eric')
        self.assertIn('Aucun doublon à regrouper.', texte)

    def test_applying_needs_a_name(self):
        code, texte = self.lancer('regrouper', str(self.studio), '--appliquer')
        self.assertEqual(code, 2)
        self.assertFalse(registre.chemin_groupes(self.studio).exists())

    def test_the_answer_to_the_main_case_settles_the_group(self):
        self.lancer('regrouper', str(self.studio), '--appliquer', '--pm', 'Eric')
        code, texte = self.lancer('trancher', str(self.studio), 'C1', 'remplacer', '--pm', 'Eric')
        self.assertEqual((self.etats()['C1'], self.etats()['C2']), ('tranché', 'tranché'))

    def test_detach_gives_the_case_back(self):
        self.lancer('regrouper', str(self.studio), '--appliquer', '--pm', 'Eric')
        code, texte = self.lancer('detacher', str(self.studio), 'C8', '--pm', 'Eric')
        self.assertEqual(code, 0)
        self.assertEqual(registre.groupes(self.studio), {'C1': ['C2'], 'C4': ['C3']})


if __name__ == '__main__':
    unittest.main()
