"""Tests: a draft the PM sent closes the question that asks to send it (Q79, 2026-12-08): python3 -m unittest discover -s tests

The real case: a session drafted an announcement in Slack, then asked « Q79 · annonce : Relire et envoyer le brouillon
d'annonce dans #projet-interne ». The PM posted it six minutes later; four days on, Q79 was still on the board and the
morning task still listed the draft as unsent (Slack had turned **x** into *x*, so the text did not match).

1. Board: a line that asks to send a draft closes (« réglé : brouillon envoyé dans <destinataire> ») when brouillons.json
   holds a draft of the asking session (the `source` of a line a foreman relayed), noted before the question and marked sent.
   A named channel must be the draft's; with no channel, every draft of the session must be sent. Never a guess.
2. Morning: `envoyes: [{cle, lien}]` is checked (channel of the draft, message later than it) and recorded as `envoye_le`
   and `envoye_lien`; the draft leaves the list to check. Slack drafts are checked from the next working day.
Everything is synthetic: the real ~/Mon Studio is never read."""
import _isolation  # noqa: F401 (HOME and env point to a temp folder)
import datetime as dt
import importlib.util
import json
import os
import pathlib
import tempfile
import time
import unittest
import unittest.mock

import test_cockpit_matin as tm
from test_cockpit_matin import MatinBase, iso
from test_cockpit_projets import MONDAY, local

ROOT = pathlib.Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('parc', ROOT / 'skills' / 'mon-studio' / 'scripts' / 'parc.py')
parc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(parc)

NOW = time.time()
ASKER, FOREMAN, OTHER = 'local_832f346b-0000-0000-0000-000000000001', 'local_foreman', 'local_other'
DIR = os.path.join(str(parc.HOME), 'Documents', 'plugins', 'outil')
Q79 = "Q79 · annonce : Relire et envoyer le brouillon d'annonce dans #projet-interne"


def at(minutes_ago):
    return dt.datetime.fromtimestamp(NOW - minutes_ago * 60, dt.timezone.utc).isoformat()


def draft(session=ASKER, canal='#projet-interne', created=65, sent=True, **extra):
    d = {'cle': f'slack:C{abs(hash(canal)) % 10**8}', 'outil': 'slack', 'destinataire': canal, 'session_locale': session,
         'cree_le': at(created), 'objet': '**Annonce** : la version 2'}
    if sent:
        d.update(envoye_le=at(5), envoye_lien='https://x.slack.com/archives/C0BHZ1VLQDA/p1796000000000100')
    return dict(d, **extra)


class Board(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = pathlib.Path(self.tmp.name)
        for nom, valeur in (('CHANTIERS', root / 'chantiers'), ('INTERNE', root / '.parc')):
            saved = getattr(parc, nom)
            setattr(parc, nom, valeur)
            valeur.mkdir()
            self.addCleanup(setattr, parc, nom, saved)

    def notes(self, *brouillons):
        (parc.INTERNE / 'brouillons.json').write_text(json.dumps({'version': 1, 'brouillons': list(brouillons)}), encoding='utf-8')

    def board(self, titre=Q79, source=ASKER, detail=''):
        """The line of a foreman's register, relayed from `source`; (lines, closed)."""
        parc.CHANTIERS.joinpath('essai.json').write_text(json.dumps({'chantier': 'Essai', 'sessionId': FOREMAN, 'attentes': [
            {'type': 'task', 'titre': titre, 'depuis': at(60), 'sessionId': FOREMAN, 'source': source, 'detail': detail}]}))
        metas = [{'id': i, 'archivee': False, 'cwd': DIR, 'titre': t, 'parent': None, 'tache': None, 'creee': NOW - 9000}
                 for i, t in ((FOREMAN, 'Contremaître'), (ASKER, 'Annonce'), (OTHER, 'Autre'))]
        fermees = []
        with unittest.mock.patch.object(parc, 'est_un_studio', lambda d: True):
            lignes = parc.tableau([], metas, [], 7, NOW, {}, fermees)
        return lignes, fermees


class BoardProof(Board):
    def test_the_real_case_closes_through_the_relayed_line(self):
        self.notes(draft())
        lignes, fermees = self.board()
        self.assertEqual(lignes, [])
        f, = fermees
        self.assertEqual(f['preuve'], 'réglé : brouillon envoyé dans #projet-interne')
        self.assertEqual((f['chantier'], f['num']), ('Essai', 79))

    def test_not_sent_yet_stays(self):
        self.notes(draft(sent=False))
        lignes, fermees = self.board()
        self.assertEqual((len(lignes), fermees), (1, []))

    def test_no_notes_stays(self):
        lignes, fermees = self.board()
        self.assertEqual((len(lignes), fermees), (1, []))

    def test_another_channel_named_stays(self):
        self.notes(draft(canal='#autre-canal'))
        lignes, fermees = self.board()
        self.assertEqual((len(lignes), fermees), (1, []))

    def test_a_draft_of_another_session_stays(self):
        self.notes(draft(session=OTHER))
        lignes, fermees = self.board()
        self.assertEqual((len(lignes), fermees), (1, []))

    def test_the_foreman_own_drafts_are_not_the_asker(self):
        self.notes(draft(session=FOREMAN))
        self.assertEqual(len(self.board()[0]), 1)

    def test_a_draft_written_long_after_the_question_stays(self):
        self.notes(draft(created=30))
        self.assertEqual(len(self.board()[0]), 1)

    def test_a_draft_written_a_few_minutes_after_counts(self):
        self.notes(draft(created=57))
        self.assertEqual(self.board()[0], [])

    def test_a_denied_or_unrelated_question_stays(self):
        self.notes(draft())
        for titre in ("Q79 · Annonce : ne pas envoyer le brouillon dans #projet-interne",
                      "Q79 · Annonce : Relire le brouillon dans #projet-interne", "Q79 · Annonce : poster dans #projet-interne"):
            self.assertEqual(len(self.board(titre)[0]), 1, titre)

    def test_no_channel_named_needs_every_draft_of_the_session_sent(self):
        titre = "Q80 · Annonce : Relire et envoyer le brouillon"
        self.notes(draft(), draft(canal='#autre', sent=False))
        self.assertEqual(len(self.board(titre)[0]), 1)
        self.notes(draft(), draft(canal='#autre'))
        lignes, fermees = self.board(titre)
        self.assertEqual(lignes, [])
        self.assertEqual(fermees[0]['preuve'], 'réglé : brouillon envoyé dans #autre, #projet-interne')

    def test_two_channels_named_need_a_draft_each(self):
        titre = "Q81 · Annonce : envoyer le brouillon dans #projet-interne et #autre"
        self.notes(draft())
        self.assertEqual(len(self.board(titre)[0]), 1)

    def test_a_gmail_draft_closes_the_same_way(self):
        self.notes({'cle': 'gmail:r-1', 'outil': 'gmail', 'destinataire': 'client@example.org', 'objet': 'Compte rendu',
                    'session_locale': ASKER, 'cree_le': at(65), 'envoye_le': at(5), 'envoye_lien': 'https://mail.google.com/x'})
        lignes, fermees = self.board("Q82 · Compte rendu : Relire et envoyer le brouillon à Léo")
        self.assertEqual(lignes, [])
        self.assertEqual(fermees[0]['preuve'], 'réglé : brouillon envoyé dans client@example.org')


class Morning(MatinBase):
    CANAL = 'C0BHZ1VLQDA'
    CREE = local(2026, 11, 2, 13, 41)
    GOOD = 'https://x.slack.com/archives/C0BHZ1VLQDA/p1794000000000100'

    def setUp(self):
        super().setUp()
        self.file = self.mon_studio / '.parc' / 'brouillons.json'
        self.cree = dt.datetime.fromtimestamp(self.CREE).astimezone().isoformat(timespec='seconds')
        self.write_notes()

    def write_notes(self, **extra):
        e = {'cle': f'slack:{self.CANAL}', 'outil': 'slack', 'brouillon': 'Dr1', 'canal': self.CANAL, 'destinataire': '#projet-interne',
             'objet': '**Annonce**', 'lien': 'https://x.slack.com/archives/C0BHZ1VLQDA', 'session_locale': ASKER,
             'dossier': '', 'cree_le': self.cree}
        self.file.write_text(json.dumps({'version': 1, 'brouillons': [dict(e, **extra)]}), encoding='utf-8')

    def link(self, channel=CANAL, ts=None):
        ts = ts or self.CREE + 360
        return f'https://x.slack.com/archives/{channel}/p{int(ts)}{int((ts % 1) * 1e6):06d}'

    def point(self, envoyes, **champs):
        return json.dumps(dict({'genere_le': iso(MONDAY), 'brouillons': [{'cle': f'slack:{self.CANAL}', 'outil': 'slack',
                                'lien': 'https://x.slack.com/archives/C0BHZ1VLQDA'}], 'envoyes': envoyes}, **champs))

    def entry(self):
        return json.loads(self.file.read_text(encoding='utf-8'))['brouillons'][0]

    def test_a_valid_link_is_recorded_and_the_draft_leaves_the_list(self):
        lien = self.link()
        ok, msg = self.m.ecrire(self.point([{'cle': f'slack:{self.CANAL}', 'lien': lien}]), maintenant=MONDAY)
        self.assertTrue(ok, msg)
        e = self.entry()
        self.assertEqual(e['envoye_lien'], lien)
        self.assertTrue(e['envoye_le'])
        point = json.loads((self.mon_studio / 'matin.json').read_text(encoding='utf-8'))
        self.assertEqual(point['brouillons'], [])
        self.assertNotIn('envoyes', point)
        self.assertEqual(e['session_locale'], ASKER, 'the rest of the entry is kept')

    def test_a_link_from_another_channel_is_set_aside(self):
        ok, msg = self.m.ecrire(self.point([{'cle': f'slack:{self.CANAL}', 'lien': self.link('C0AUTRE')}]), maintenant=MONDAY)
        self.assertTrue(ok)
        self.assertIn('canal différent', msg)
        self.assertNotIn('envoye_le', self.entry())
        point = json.loads((self.mon_studio / 'matin.json').read_text(encoding='utf-8'))
        self.assertEqual(len(point['brouillons']), 1, 'the draft stays to check')

    def test_a_link_earlier_than_the_draft_is_set_aside(self):
        ok, msg = self.m.ecrire(self.point([{'cle': f'slack:{self.CANAL}', 'lien': self.link(ts=self.CREE - 60)}]), maintenant=MONDAY)
        self.assertIn('antérieur', msg)
        self.assertNotIn('envoye_le', self.entry())

    def test_an_unknown_draft_or_a_foreign_link_is_set_aside(self):
        _, msg = self.m.ecrire(self.point([{'cle': 'slack:C0X', 'lien': self.link()},
                                           {'cle': f'slack:{self.CANAL}', 'lien': 'https://exemple.org/p1'}]), maintenant=MONDAY)
        self.assertIn('brouillon inconnu', msg)
        self.assertIn("lien d'un autre outil", msg)
        self.assertNotIn('envoye_le', self.entry())

    def test_a_sent_draft_is_no_longer_to_check_and_slack_is_checked_the_next_working_day(self):
        studios = []
        self.assertEqual(self.m.brouillons_a_verifier(studios, self.CREE + 600), [], 'the same day: too early')
        self.assertEqual(len(self.m.brouillons_a_verifier(studios, self.CREE + 86400)), 1, 'the next working day')
        self.m.ecrire(self.point([{'cle': f'slack:{self.CANAL}', 'lien': self.link()}]), maintenant=self.CREE + 86400)
        self.assertEqual(self.m.brouillons_a_verifier(studios, self.CREE + 86400), [])

    def test_gmail_still_waits_two_working_days(self):
        self.write_notes(cle='gmail:r-1', outil='gmail', canal='')
        self.assertEqual(self.m.brouillons_a_verifier([], self.CREE + 86400), [])
        self.assertEqual(len(self.m.brouillons_a_verifier([], self.CREE + 2 * 86400)), 1)


class Prompt(unittest.TestCase):
    def test_the_morning_prompt_compares_the_first_words_without_formatting_and_asks_for_envoyes(self):
        c = (ROOT / 'skills' / 'mon-studio' / 'assets' / 'consigne-point-du-matin.md').read_text(encoding='utf-8')
        for mot in ('`envoyes`', 'premiers mots de `objet`', '`**x**` en `*x*`', '`<@U…>`', '`<url|texte>`', 'jamais celui du brouillon'):
            self.assertIn(mot, c)


if __name__ == '__main__':
    unittest.main()
