"""Tests: « Sans réponse » of Today (PM, 2026-11-20): a wait whose source session is archived does not show.
PM, 2026-12-01: Today shows a wait only the day it reaches two working days; older, it is a board line « À relancer ».
Sessions and texts are made up."""
import _isolation  # noqa: F401 (HOME and env point to a temp folder)
import datetime as dt
import time
import unittest

from test_cockpit_board_lighter import charger

parc = charger('parc_sans_reponse', 'parc.py')
JOUR = 86400


def lire(fonction, journal, metas, maintenant):
    ancien = (parc.chantiers_actifs, parc.dossiers_du_miroir, parc.journal_du_miroir, parc.tiers_recus)
    parc.chantiers_actifs = lambda m: [{'chantier': 'Essai', 'sessionId': 'b'}]
    parc.dossiers_du_miroir = lambda c, cwd: ['/x/Essai']
    parc.journal_du_miroir = lambda c: journal
    parc.tiers_recus = lambda: {}
    try:
        return fonction({'genere': maintenant, '_metas': metas, 'tableau': []}, maintenant)
    finally:
        parc.chantiers_actifs, parc.dossiers_du_miroir, parc.journal_du_miroir, parc.tiers_recus = ancien


class TodayOrBoard(unittest.TestCase):
    def test_only_the_reminder_day_in_today_older_on_the_board(self):
        maintenant = dt.datetime(2026, 12, 2, 12, 0).timestamp()   # a Wednesday
        iso = lambda d: dt.datetime(2026, 12, d, 12, 0).astimezone().isoformat()
        journal = [
            {'type': 'blocked', 'sessionId': 'hier', 'text': 'Attente d\'hier', 'at': iso(1)},          # Tuesday: 1 working day
            {'type': 'blocked', 'sessionId': 'seuil', 'text': 'Attente de lundi', 'at': dt.datetime(2026, 11, 30, 12, 0).astimezone().isoformat()},  # Monday: 2
            {'type': 'blocked', 'sessionId': 'vieille', 'text': 'Attente de 19 jours', 'at': dt.datetime(2026, 11, 13, 12, 0).astimezone().isoformat()},
        ]
        metas = [{'id': x, 'archivee': False, 'cwd': ''} for x in ('b', 'hier', 'seuil', 'vieille')]
        self.assertEqual([x['session'] for x in lire(parc.sans_reponse, journal, metas, maintenant)], ['seuil'])
        relances = lire(parc.a_relancer, journal, metas, maintenant)
        self.assertEqual([x['session'] for x in relances], ['vieille'])
        self.assertEqual(relances[0]['dossier'], '/x/Essai')

    def test_the_friday_wait_comes_back_on_tuesday_not_on_monday(self):
        iso = dt.datetime(2026, 11, 27, 12, 0).astimezone().isoformat()   # a Friday
        journal = [{'type': 'blocked', 'sessionId': 'v', 'text': 'Attente du vendredi', 'at': iso}]
        metas = [{'id': 'v', 'archivee': False, 'cwd': ''}]
        lundi, mardi = dt.datetime(2026, 11, 30, 12).timestamp(), dt.datetime(2026, 12, 1, 12).timestamp()
        self.assertEqual(lire(parc.sans_reponse, journal, metas, lundi), [])
        self.assertEqual([x['session'] for x in lire(parc.sans_reponse, journal, metas, mardi)], ['v'])


class ArchivedSource(unittest.TestCase):
    def test_a_wait_of_an_archived_session_is_dropped(self):
        maintenant = time.time()
        quand = lambda j: time.strftime('%Y-%m-%dT%H:%M:%S+00:00', time.gmtime(maintenant - j * JOUR))
        journal = [
            {'type': 'blocked', 'sessionId': 'a', 'session': 'Reprise', 'text': 'Cockpit pas publié : reprendre les points', 'at': quand(13)},
            {'type': 'blocked', 'sessionId': 'b', 'session': 'Suivi', 'text': 'Ana : exemplaire signé du contrat', 'at': quand(13)},
        ]
        metas = [{'id': 'a', 'archivee': True, 'cwd': ''}, {'id': 'b', 'archivee': False, 'cwd': ''}]
        ancien = (parc.chantiers_actifs, parc.dossiers_du_miroir, parc.journal_du_miroir, parc.tiers_recus)
        parc.chantiers_actifs = lambda m: [{'chantier': 'Essai', 'sessionId': 'b'}]
        parc.dossiers_du_miroir = lambda c, cwd: ['/x/Essai']
        parc.journal_du_miroir = lambda c: journal
        parc.tiers_recus = lambda: {}
        try:
            r = parc.a_relancer({'genere': maintenant, '_metas': metas, 'tableau': []}, maintenant)
        finally:
            parc.chantiers_actifs, parc.dossiers_du_miroir, parc.journal_du_miroir, parc.tiers_recus = ancien
        self.assertEqual([x['session'] for x in r], ['b'])


class BoardLine(unittest.TestCase):
    def test_a_wait_past_its_day_is_a_board_line_and_receu_closes_it(self):
        from test_cockpit_board_actionable import run_page, rangee
        x = {'cle': 't0123456789ab', 'titre': 'Ana : exemplaire signé du contrat', 'projet': 'Essai', 'dossier': '/x/Essai',
             'session': 'local_00000000-0000-0000-0000-0000000000b1', 'depuis': int((time.time() - 19 * JOUR) * 1000), 'ouvres': 13}
        out, _ = run_page(a_relancer=[x])
        r = rangee(out['tableau'], 'exemplaire signé du contrat')
        self.assertIn('À relancer', r)
        self.assertIn('data-sid="local_00000000-0000-0000-0000-0000000000b1"', r)
        self.assertIn('data-retirer="t0123456789ab"', r)
        out, _ = run_page(a_relancer=[x], cliquer=[['data-retirer', 't0123456789ab']])
        self.assertIn(['clore', {'cle': 't0123456789ab'}], out['appels'])


if __name__ == '__main__':
    unittest.main()
