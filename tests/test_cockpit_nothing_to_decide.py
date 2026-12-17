"""Tests: « À trancher » with nothing to decide is not a question: python3 -m unittest discover -s tests

PM, 2026-12-17: the day's tidy-up said « 19 attendent une réponse de toi depuis plus de 14 jours », while many of those
sessions said there was nothing left for him. Two causes, one test each below:
- the heading « À trancher » alone counted as a question (hooks/rangement.py), even over « Rien à trancher de plus à ce
  stade. », and that closing sentence made a line of Mon Studio (parc.py NEGATION knew « rien à faire », not « rien à
  trancher »);
- a section « À trancher » with a gesture and no question (« à relire en lot ») was read as a question: it is a gesture.
Only a real question may be called « attend une réponse »."""
import _isolation  # noqa: F401 (HOME and env point to a temp folder)
import importlib.util
import pathlib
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
RAPPORT = "Le calcul est fini, les doublons sont écartés, rien n'a été poussé.\n\n"


def faits(texte, **kw):
    f = {'id': 'local_aaaa', 'titre': 'Alpha · Ingestion', 'parent': 'local_mere', 'parent_titre': 'Alpha · Suivi',
         'jetable': False, 'detachee': False, 'epinglee': False, 'exemptee': False, 'humains': 0, 'repondu': True,
         'etat': 'attend', 'texte': texte, 'prio': None, 'carte': False, 'encadre': False, 'besoin': False,
         'au_tableau': False, 'activite': NOW - 30 * 3600, 'dossier_sale': False, 'dossier_partage': False,
         'filles_en_route': False}
    f.update(kw)
    return f


def lignes(texte):
    _, _, notes, _ = parc.trier(texte, expliquer=True)
    return [n['p'] for n in notes if n['prio'] is not None]


class NothingToDecide(unittest.TestCase):
    def test_the_closing_sentence_makes_no_line_in_mon_studio(self):
        for t in ("**À trancher**\n\nRien à trancher de plus à ce stade.",
                  "## À trancher\n\nRien de plus à trancher.",
                  "## To decide\n\nNothing else to decide."):
            self.assertEqual(lignes(t), [], t)

    def test_a_real_question_next_to_it_stays(self):
        self.assertTrue(lignes("**À trancher**\n\nTu valides le texte ? Rien à trancher d'autre."))

    def test_heading_over_nothing_to_decide_is_no_question(self):
        # the app's summary (`besoin`) and the priority of the words both read « en attente » in it
        for t in ("**À trancher**\n\nRien à trancher de plus à ce stade.", "## À trancher\n\nAucune.",
                  "## To decide\n\nNothing else to decide."):
            f = faits(RAPPORT + t, besoin=True, prio=1)
            self.assertIsNone(rg.nature_attente(f, parc), t)
            self.assertTrue(rg.juger(f, 24, NOW, parc)[0], t)

    def test_a_numbered_question_is_a_question_and_says_so(self):
        f = faits(RAPPORT + "## À trancher\n\nQ4 · Devis : je l'envoie ?\n1) **Oui** (recommandé) : demain.")
        self.assertEqual(rg.nature_attente(f, parc), 'question')
        ok, why = rg.juger(f, 24, NOW, parc)
        self.assertFalse(ok)
        self.assertIn('attend une réponse', why)

    def test_a_gesture_without_a_question_is_not_called_waiting_for_an_answer(self):
        f = faits(RAPPORT + "## À trancher\n\nLes 41 choix faits à ta place sont dans arbitrages.md, à relire en lot.\n\n"
                  "Rien d'autre à faire de ton côté.", prio=1)
        self.assertEqual(rg.nature_attente(f, parc), 'geste')
        ok, why = rg.juger(f, 24, NOW, parc)
        self.assertFalse(ok)
        self.assertNotIn('attend une réponse', why)
        self.assertIn('sans question', why)

    def test_a_short_nothing_sentence_does_not_hide_a_gesture(self):
        f = faits(RAPPORT + "## À trancher\n\nAucune question, mais relis le devis avant jeudi.")
        self.assertEqual(rg.nature_attente(f, parc), 'geste')

    def test_still_open_without_a_number_is_a_question(self):
        f = faits(RAPPORT + "Encore ouvert : l'étape 3, dans l'encadré.")
        self.assertEqual(rg.nature_attente(f, parc), 'question')

    def test_a_box_or_a_final_question_mark_is_a_question(self):
        self.assertEqual(rg.nature_attente(faits(RAPPORT, carte=True), parc), 'question')
        self.assertEqual(rg.nature_attente(faits(RAPPORT + "Je l'envoie ?"), parc), 'question')

    def test_nothing_awaited_says_nothing_waits(self):
        self.assertIsNone(rg.nature_attente(faits(RAPPORT + "Rien à faire de ton côté."), parc))


if __name__ == '__main__':
    unittest.main()
