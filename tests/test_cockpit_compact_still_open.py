"""0.1.10: « Encore ouvert » is one compact line per open question (rule 5 of regles/format-reponses.md):
« Q4 · Envoyer à Florian : 1 tel quel / 2 attendre ». Mon Studio still reads its number and title, listed under the
heading or on the heading's own line. python3 -m unittest discover -s tests"""
import _isolation  # noqa: F401 (HOME and env point to a temp folder)
import importlib.util
import pathlib
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('parc_compact', ROOT / 'skills' / 'mon-studio' / 'scripts' / 'parc.py')
parc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(parc)
REGLE = (ROOT / 'regles' / 'format-reponses.md').read_text(encoding='utf-8')


class CompactStillOpen(unittest.TestCase):
    def test_the_rule_gives_the_compact_line(self):
        self.assertIn('Q4 · Envoyer à Florian : 1 tel quel / 2 attendre', REGLE)

    def test_listed_under_the_heading(self):
        texte = ("C'est fait : la page est republiée.\n\nEncore ouvert :\n"
                 "Q4 · Envoyer à Florian : 1 tel quel / 2 attendre\nQ6 · Publier la version : oui / non")
        items, _ = parc.a_trancher(texte)
        self.assertEqual([(q['num'], q['titre']) for q in items],
                         [(4, 'Q4 · Envoyer à Florian'), (6, 'Q6 · Publier la version')])
        self.assertEqual(items[0]['suite'], '1 tel quel / 2 attendre')

    def test_on_the_heading_line(self):
        texte = "C'est fait.\n\nEncore ouvert : Q4 · Envoyer à Florian : 1 tel quel / 2 attendre"
        self.assertEqual(parc.a_trancher(texte)[1], [4])
        self.assertEqual(parc.encore_ouvert(texte), {4: 'Envoyer à Florian : 1 tel quel / 2 attendre'})


if __name__ == '__main__':
    unittest.main()
