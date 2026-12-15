"""« Ensuite » in the order of freshness, in small groups by project (PM, 2026-12-04).

Before, « Ensuite » went Studio by Studio: a fresh line of a project sat under the whole block of an older project. Now
the freshest line comes first; a line of the same project at most 3 places lower comes up next to it, 3 lines at most
per group. Close deadlines stay on top, « à confirmer » at the end. Studios and titles are made up."""
import _isolation  # noqa: F401 (HOME and env point to a temp folder)
import shutil
import unittest

from test_cockpit_impact_effort import NOW, ligne, run_page

HEURE = 3600


def il_y_a(heures):
    return int((NOW - heures * HEURE) * 1000)


def session(titre, studio, heures, n, **plus):
    t = il_y_a(heures)
    return ligne(titre, studio=studio, depuis=t, recente=t, cle=f'local_00000000-0000-0000-0000-{n:012d}',
                 **dict({'urgence': 2}, **plus))


def ordre(html, *titres):
    return sorted(titres, key=lambda t: html.find(t))


@unittest.skipUnless(shutil.which('node'), 'node absent')
class EnsuiteFreshness(unittest.TestCase):
    def test_a_fresh_line_is_not_buried_under_an_older_project(self):
        lignes = [session('Alpha vieille 1', 'Alpha', 30, 1), session('Alpha vieille 2', 'Alpha', 40, 2),
                  session('Alpha vieille 3', 'Alpha', 50, 3), session('Alpha vieille 4', 'Alpha', 60, 4),
                  session('Beta fraîche', 'Beta', 1, 5), session('Alpha récente', 'Alpha', 2, 6)]
        t = run_page(lignes=lignes)['tableau']
        rang = ordre(t, *[l['affiche_titre'] for l in lignes])
        self.assertEqual(rang[0], 'Beta fraîche')
        self.assertEqual(rang[1], 'Alpha récente')

    def test_groups_of_three_at_most_and_only_from_nearby(self):
        lignes = [session('A1', 'Alpha', 1, 1), session('B1', 'Beta', 2, 2), session('A2', 'Alpha', 3, 3),
                  session('A3', 'Alpha', 4, 4), session('A4', 'Alpha', 5, 5), session('B2', 'Beta', 6, 6),
                  session('C1', 'Gamma', 7, 7), session('C2', 'Gamma', 8, 8), session('C3', 'Gamma', 9, 9),
                  session('B3', 'Beta', 10, 10)]
        t = run_page(lignes=lignes)['tableau']
        # A1 takes A2 and A3 (3 at most, A4 waits); B1 takes B2 (one place lower) but not B3 (too far); then A4, the
        # Gammas, B3.
        self.assertEqual(ordre(t, *[l['affiche_titre'] for l in lignes]),
                         ['A1', 'A2', 'A3', 'B1', 'B2', 'A4', 'C1', 'C2', 'C3', 'B3'])

    def test_close_deadline_first_a_confirmer_last(self):
        lignes = [session('À confirmer récente', 'Alpha', 1, 1, urgence=5),
                  session('Ordinaire', 'Beta', 5, 2),
                  session('Échéance proche', 'Gamma', 40, 3, urgence=0)]
        t = run_page(lignes=lignes)['tableau']
        self.assertEqual(ordre(t, 'À confirmer récente', 'Ordinaire', 'Échéance proche'),
                         ['Échéance proche', 'Ordinaire', 'À confirmer récente'])


if __name__ == '__main__':
    unittest.main()
