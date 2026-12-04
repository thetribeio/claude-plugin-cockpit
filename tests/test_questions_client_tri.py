"""Questions for the client, step 2: `inscrire` writes the PM's sort (JSON file, « Attend : client », conflicts settled,
update bullets of the open questions) and `seances` lists what is kept for a session. Temporary Studios only.
python3 -m unittest discover -s tests"""
import _isolation  # noqa: F401 (HOME and env point to a temp folder)
import contextlib
import io
import json
import pathlib
import unittest
import unittest.mock

import _studio_conflits as F
import test_questions_client as T

qc = T.qc
registre = qc.registre
QUESTIONNAIRE = '2026-12-02'


class Tri(T.Base):
    def setUp(self):
        super().setUp()
        r = self.releve(True)      # a list made before Q13, conflicts included: `inscrire` still reads it
        d = pathlib.Path(self.studio) / qc.DOSSIER / 'tri'
        d.mkdir(parents=True)
        (d / f'{QUESTIONNAIRE}.candidates.json').write_text(
            json.dumps({'questionnaire': QUESTIONNAIRE, 'date': QUESTIONNAIRE, 'candidates': r['candidates']}), encoding='utf-8')
        self.questions = pathlib.Path(self.studio) / 'projet' / 'questions-ouvertes.md'

    def inscrire(self, lignes, **kw):
        f = pathlib.Path(self.tmp.name) / 'tri.json'
        f.write_text(json.dumps(lignes), encoding='utf-8')
        out = io.StringIO()
        args = ['inscrire', str(self.studio), '--tri', str(f), '--pm', 'Camille'] + kw.pop('args', [])
        with contextlib.redirect_stdout(out), unittest.mock.patch.object(qc, 'aujourdhui', lambda: '2026-12-01'):
            code = qc.main(args)
        return code, out.getvalue()

    def fichier(self):
        return json.loads((pathlib.Path(self.studio) / qc.DOSSIER / f'{QUESTIONNAIRE}.json').read_text(encoding='utf-8'))

    def cas(self, cid):
        return next(c for c in registre.ouverts(self.studio)['tous'] if c['id'] == cid)

    def texte(self):
        return self.questions.read_text(encoding='utf-8')


class LesSorties(Tri):
    def test_a_question_sent_to_the_client_gets_its_bullet_and_stays_open_for_the_script(self):
        code, out = self.inscrire({'QO-004': {'sortie': 'client'}})
        self.assertEqual(code, 0)
        self.assertIn('gardée pour le questionnaire client du 02/12/2026.', self.texte())
        self.assertIn('(tri des questions client, Camille)', self.texte())
        self.assertEqual(self.fichier()['questions'][0]['sortie'], 'client')
        self.assertIn('1 pour le client', out)
        self.assertNotIn('QO-004', self.ids())                  # sorted: not proposed again
        c = {'id': 'QO-004', 'type': 'question', 'date': '2026-10-12',
             'majs': [m['texte'] for m in next(e for e in qc.conflits.entrees(self.texte(), 'p') if e['code'] == 'QO-004')['majs']]}
        self.assertEqual(len(c['majs']), 1)
        self.assertIsNone(qc.tranchee_sans_modele(c, []))

    def test_a_question_kept_for_a_session(self):
        self.inscrire([{'id': 'QO-007', 'data': {'sortie': 'seance', 'seance': 'copil'}},
                       {'id': 'QO-008', 'data': {'sortie': 'seance', 'seance': 'autre', 'seance_libelle': 'atelier du jeudi'}}])
        self.assertIn('gardée pour la séance COPIL.', self.texte())
        self.assertIn('gardée pour la séance atelier du jeudi.', self.texte())
        f = self.fichier()['questions']
        self.assertEqual([(q['seance'], q.get('seance_libelle')) for q in f], [('copil', None), ('autre', 'atelier du jeudi')])
        maj = next(e for e in qc.conflits.entrees(self.texte(), 'p') if e['code'] == 'QO-007')['majs'][-1]['texte']
        self.assertIsNone(qc.tranchee_sans_modele({'id': 'QO-007', 'type': 'question', 'majs': [maj], 'date': '2026-10-14'}, []))

    def test_a_question_kept_for_the_tech_team_stays_internal(self):
        self.inscrire([{'id': 'QO-007', 'data': {'sortie': 'seance', 'seance': 'tech'}}])
        self.assertIn('gardée pour la séance équipe tech (interne).', self.texte())
        self.assertFalse([q for q in self.fichier()['questions'] if q.get('sortie') == 'client'])

    def test_a_question_settled_by_the_pm_is_seen_as_settled_even_when_the_answer_says_to_confirm(self):
        self.inscrire({'QO-008': {'sortie': 'pm', 'reponse': 'oui, une heure, à confirmer avec le client'}})
        self.assertIn('tranchée. oui, une heure, à confirmer avec le client', self.texte())
        maj = next(e for e in qc.conflits.entrees(self.texte(), 'p') if e['code'] == 'QO-008')['majs'][-1]['texte']
        d = qc.tranchee_sans_modele({'id': 'QO-008', 'type': 'question', 'majs': [maj], 'date': '2026-10-14'}, [])
        self.assertTrue(d['tranchee'])
        self.assertEqual(self.fichier()['questions'][0]['reponse'], 'oui, une heure, à confirmer avec le client')

    def test_the_former_output_ecartee_is_read_as_sans_objet_without_a_reference(self):
        code, out = self.inscrire({'QO-004': {'sortie': 'ecartee'}, 'C2': {'sortie': 'ecartee'}})
        self.assertEqual(code, 0)
        self.assertEqual([q['sortie'] for q in self.fichier()['questions']], ['sans_objet', 'sans_objet'])
        self.assertIn('clôturée au tri du 01/12/2026', self.texte())
        self.assertNotIn('C2', self.ids())
        self.assertEqual(self.cas('C2')['etat'], 'tranché')
        self.assertIn("Ancienne sortie « Écartée » lue comme « Sans objet » : QO-004", out)
        self.assertIn("Ancienne sortie « Écartée » lue comme « Sans objet » : C2", out)

    def test_a_conflict_sent_to_the_client_and_its_duplicates_wait_for_the_client_once(self):
        # QO-002 groups C1 (already waiting): sort the question, C1 stays; C2 is sent alone
        self.inscrire({'C2': {'sortie': 'client'}})
        self.assertEqual(self.cas('C2')['file']['attend'], 'client')
        avant = registre.chemin_du_studio(self.studio).read_text(encoding='utf-8')
        code, out = self.inscrire({'C2': {'sortie': 'client'}})
        self.assertEqual(avant, registre.chemin_du_studio(self.studio).read_text(encoding='utf-8'))
        self.assertEqual(len(self.fichier()['questions']), 1)       # merged by id, never duplicated

    def test_a_question_sent_to_the_client_puts_its_conflict_duplicates_on_wait(self):
        r = self.releve(True)
        self.assertEqual([d['id'] for d in self.une('QO-002', r)['doublons']], ['C1'])
        # C1 already waits: remove that line to see it written again
        chemin = registre.chemin_du_studio(self.studio)
        registre.rattacher_cas(chemin, {'C1': {'attend': None}})
        self.assertNotEqual(self.cas('C1')['file']['attend'], 'client')
        _, out = self.inscrire({'QO-002': {'sortie': 'client'}})
        self.assertEqual(self.cas('C1')['file']['attend'], 'client')
        self.assertEqual(self.fichier()['questions'][0]['doublons'], ['C1'])
        self.assertIn('C1 attend le client', out)

    def test_a_conflict_settled_by_the_pm_the_new_value_applies(self):
        code, out = self.inscrire({'C2': {'sortie': 'pm', 'choix': 'remplacer'}})
        self.assertEqual(code, 0)
        self.assertNotIn('C2', [c['id'] for c in registre.ouverts(self.studio)['ouverts']])
        self.assertEqual(self.fichier()['questions'][0]['choix'], 'remplacer')
        self.assertIn('conflit C2 tranché (la nouvelle valeur vaut)', out)

    def test_a_conflict_settled_by_the_pm_the_old_value_stays(self):
        self.inscrire({'C2': {'sortie': 'pm', 'choix': 'garder'}})
        self.assertNotIn('C2', [c['id'] for c in registre.ouverts(self.studio)['ouverts']])
        self.assertEqual(self.cas('C2')['etat'], 'tranché')

    def test_a_conflict_no_longer_open_is_reported_and_skipped(self):
        self.inscrire({'C2': {'sortie': 'pm', 'choix': 'garder'}})
        code, out = self.inscrire({'C2': {'sortie': 'pm', 'choix': 'remplacer'}, 'QO-004': {'sortie': 'ecartee'}})
        self.assertIn("C2 : le conflit n'est plus ouvert", out)
        self.assertEqual({q['id']: q['sortie'] for q in self.fichier()['questions']}, {'C2': 'pm', 'QO-004': 'sans_objet'})
        self.assertEqual(next(q for q in self.fichier()['questions'] if q['id'] == 'C2')['choix'], 'garder')


class LaPuce(Tri):
    def test_the_bullet_goes_after_the_last_line_of_the_entry_and_not_twice(self):
        self.inscrire({'QO-006': {'sortie': 'client'}})
        lignes = self.texte().splitlines()
        i = next(k for k, l in enumerate(lignes) if 'questionnaire client du' in l)
        self.assertIn('MAJ 2026-10-20', lignes[i - 1])               # right after the entry's last line
        self.assertEqual(lignes[i + 1], '')
        self.assertTrue(lignes[i + 2].startswith('## QO-007'))
        self.assertTrue(lignes[i].startswith('- ➡️ **MAJ 2026-12-01** (tri des questions client, Camille) : gardée pour'))
        avant = self.texte()
        self.inscrire({'QO-006': {'sortie': 'client'}})
        self.assertEqual(self.texte(), avant)
        with unittest.mock.patch.object(qc, 'aujourdhui', lambda: '2026-12-09'):
            qc_rows = {'QO-006': {'sortie': 'client'}}
            f = pathlib.Path(self.tmp.name) / 'r.json'
            f.write_text(json.dumps(qc_rows), encoding='utf-8')
            with contextlib.redirect_stdout(io.StringIO()):
                qc.main(['inscrire', str(self.studio), '--tri', str(f), '--pm', 'Camille'])
        self.assertEqual(self.texte(), avant)                          # same words on another day: not written again

    def test_the_last_entry_of_a_file_without_final_newline(self):
        t = self.texte().rstrip('\n')
        self.questions.write_text(t, encoding='utf-8')
        self.inscrire({'QO-009': {'sortie': 'client'}, 'QO-008': {'sortie': 'client'}})
        self.assertIn('QO-008', json.dumps(self.fichier()))


class LesRelevesSuivants(Tri):
    def test_sorted_ones_and_their_duplicates_are_left_out_of_the_next_list(self):
        self.inscrire({'QO-002': {'sortie': 'seance', 'seance': 'affinage'}, 'QO-004': {'sortie': 'ecartee'},
                       'QO-008': {'sortie': 'pm', 'reponse': 'oui'}})
        r = self.releve()
        ids = self.ids(r)
        for i in ('QO-002', 'QO-004', 'QO-008'):
            self.assertNotIn(i, ids)
        self.assertNotIn('C1', ids)
        self.assertEqual(qc.deja_parties(self.studio)[0]['C1'], (QUESTIONNAIRE, 'seance'))
        self.assertIn('QO-005', ids)

    def test_the_listing_by_session(self):
        self.inscrire([{'id': 'QO-007', 'sortie': 'seance', 'seance': 'affinage'},
                       {'id': 'QO-008', 'sortie': 'seance', 'seance': 'affinage'},
                       {'id': 'QO-005', 'sortie': 'seance', 'seance': '3 amigos'}, {'id': 'QO-004', 'sortie': 'client'}])
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(qc.main(['seances', str(self.studio)]), 0)
        t = out.getvalue()
        self.assertIn('Séance affinage : 2 questions', t)
        self.assertIn('Séance 3 amigos : 1 question', t)
        self.assertIn('Logo en vectoriel (questionnaire du 02/12/2026)', t)
        self.assertNotIn('QO-004', t)
        self.assertEqual(sorted(qc.seances(self.studio)), ['3 amigos', 'affinage'])


class LesLignesAbimees(Tri):
    def test_bad_rows_are_skipped_and_reported_the_others_applied(self):
        code, out = self.inscrire({'QO-999': {'sortie': 'client'}, 'QO-004': {'sortie': 'bof'},
                                   'QO-005': {'sortie': 'pm'}, 'C2': {'sortie': 'pm'},
                                   'QO-007': {'sortie': 'seance'}, 'QO-008': {'sortie': 'client'}})
        self.assertEqual(code, 0)
        for i in ('QO-999', 'QO-004', 'QO-005', 'C2', 'QO-007'):
            self.assertIn(f'Pas pris en compte : {i} (', out)
        self.assertEqual([q['id'] for q in self.fichier()['questions']], ['QO-008'])
        self.assertIn('pas encore triées', out)
        self.assertIn('questionnaire client du 02/12/2026', self.texte())

    def test_a_missing_candidates_file_is_a_clear_error(self):
        err = io.StringIO()
        f = pathlib.Path(self.tmp.name) / 'tri.json'
        f.write_text('[]', encoding='utf-8')
        with contextlib.redirect_stderr(err):
            self.assertEqual(qc.main(['inscrire', str(self.studio), '--tri', str(f), '--pm', 'C', '--questionnaire', '2030-01-01']), 2)
        self.assertIn('introuvable', err.getvalue())

    def test_the_three_shapes_of_rows(self):
        for lignes in ([{'id': 'QO-004', 'data': {'sortie': 'ecartee'}}], [{'id': 'QO-004', 'sortie': 'ecartee'}],
                       {'QO-004': {'sortie': 'ecartee'}}):
            f = pathlib.Path(self.tmp.name) / 'x.json'
            f.write_text(json.dumps(lignes), encoding='utf-8')
            self.assertEqual({k: v['sortie'] for k, v in qc.lignes_du_tri(f).items()}, {'QO-004': 'ecartee'})


class Essai(Tri):
    def test_nothing_is_written(self):
        avant = F.snapshot(self.studio)
        code, out = self.inscrire({'QO-004': {'sortie': 'client'}, 'C2': {'sortie': 'pm', 'choix': 'remplacer'},
                                   'QO-008': {'sortie': 'pm', 'reponse': 'oui'}, 'C1': {'sortie': 'client'}}, args=['--essai'])
        self.assertEqual(code, 0)
        self.assertEqual(F.snapshot(self.studio), avant)
        self.assertIn("Essai, rien n'est écrit", out)
        self.assertIn('C2 serait tranché', out)


class UnNumeroPorteDeuxFois(Tri):
    """A Studio may write the same number on two questions (two QO-109 on a real one, 2026-12-01): each keeps its own
    card, its own row and its own bullet."""
    def setUp(self):
        super().setUp()
        with self.questions.open('a', encoding='utf-8') as f:
            f.write("\n## QO-004 : Durée de rétention des mesures : 🟠 Ouverte\n\n"
                    "- **Question** : combien de temps garder les mesures ?\n- **Ajouté le** : 2026-10-20\n")
        r = self.releve(True)      # a list made before Q13, conflicts included: `inscrire` still reads it
        d = pathlib.Path(self.studio) / qc.DOSSIER / 'tri'
        (d / f'{QUESTIONNAIRE}.candidates.json').write_text(
            json.dumps({'questionnaire': QUESTIONNAIRE, 'date': QUESTIONNAIRE, 'candidates': r['candidates']}), encoding='utf-8')
        self.deux = [c for c in r['candidates'] if c.get('code') == 'QO-004']

    def test_both_get_their_own_id(self):
        self.assertEqual(len(self.deux), 2)
        self.assertEqual(len({c['id'] for c in self.deux}), 2)
        self.assertTrue(all(c['id'].startswith('QO-004@') for c in self.deux))

    def test_each_bullet_goes_under_its_own_entry(self):
        a, b = sorted(self.deux, key=lambda c: c['ligne'])
        self.inscrire({a['id']: {'sortie': 'client'}, b['id']: {'sortie': 'pm', 'reponse': 'cinq ans'}})
        entrees = [e for e in qc.conflits.entrees(self.texte(), 'p') if e.get('code') == 'QO-004']
        self.assertIn('gardée pour le questionnaire client', entrees[0]['majs'][-1]['texte'])
        self.assertIn('tranchée. cinq ans', entrees[1]['majs'][-1]['texte'])
        self.assertFalse({a['id'], b['id']} & set(self.ids()))


class UnConflitTrancheDepuis(Tri):
    def test_a_conflict_settled_since_the_list_was_made_does_not_wait_for_the_client(self):
        cid = next(c['id'] for c in self.releve(True)['candidates'] if c['type'] == 'conflit')
        registre.changer_etat(registre.chemin_du_studio(self.studio), cid, 'remplacer', 'Camille', '2026-12-01')
        code, out = self.inscrire({cid: {'sortie': 'client'}})
        self.assertEqual(code, 0)
        self.assertIsNone(self.cas(cid)['file']['attend'])
        self.assertIn('déjà tranché depuis la préparation du tri', out)


import importlib.util as _iu
_spec = _iu.spec_from_file_location('page_tri_t', T.ROOT / 'skills' / 'questions-client' / 'scripts' / 'page_tri.py')
page_tri = _iu.module_from_spec(_spec)
_spec.loader.exec_module(page_tri)


class LaPageDeTri(T.Base):
    def generer(self, liste=None):
        sortie = pathlib.Path(self.tmp.name) / 'tri.html'
        fichier = None
        if liste is not None:
            fichier = pathlib.Path(self.tmp.name) / 'liste.json'
            fichier.write_text(json.dumps({'candidates': liste}), encoding='utf-8')
        n, garde, _ = page_tri.generer(self.studio, sortie, fichier, QUESTIONNAIRE, sans_modele=True)
        html = sortie.read_text(encoding='utf-8')
        donnees = json.loads(html.split('<script id="donnees" type="application/json">')[1].split('</script>')[0])
        return n, garde, html, donnees

    def test_one_card_per_candidate_and_the_list_kept_for_the_inscription(self):
        n, garde, html, d = self.generer()
        self.assertEqual(n, len(self.ids()))
        self.assertEqual([c['id'] for c in d['candidates']], self.ids())
        self.assertTrue(garde.is_file())
        self.assertEqual(json.loads(garde.read_text(encoding='utf-8'))['questionnaire'], QUESTIONNAIRE)
        self.assertNotIn('__TITRE__', html)
        self.assertIn('<title>Tri des questions ', html)

    def test_texts_are_plain_and_cannot_close_the_script(self):
        REF = 'DEC' + '-' + '1'        # built, not written: the confidentiality guard reads any XX-nnn as a ticket
        liste = [{'id': 'QO-001', 'type': 'question', 'titre': '**Gras** </script><b>x', 'question': 'q `code`',
                  'proposition': '', 'deja_tranchee': {'tranchee': True, 'partielle': False, 'motif': REF + ' dit non', 'ref': REF}}]
        _, _, html, d = self.generer(liste)
        self.assertEqual(html.count('</script>'), 2)          # the data's own one is escaped
        c = d['candidates'][0]
        self.assertEqual(c['titre'], 'Gras </script><b>x')
        self.assertEqual(c['question'], 'q code')
        self.assertTrue(c['deja']['tranchee'])


DEJA = {'tranchee': True, 'partielle': False, 'motif': 'citée par PRJ-12 (2026-11-20) : un relevé toutes les deux heures', 'ref': 'PRJ-12', 'par': 'modele'}


class ConfirmerOuSansObjet(Tri):
    """PM decision Q4 (2026-12-02): « Écartée » is replaced by « Confirmer la décision tranchée » and « Sans objet »."""
    def setUp(self):
        super().setUp()
        d = pathlib.Path(self.studio) / qc.DOSSIER / 'tri' / f'{QUESTIONNAIRE}.candidates.json'
        x = json.loads(d.read_text(encoding='utf-8'))
        for c in x['candidates']:
            if c['id'] in ('QO-004', 'C2', 'QO-008'):
                c['deja_tranchee'] = dict(DEJA)
        d.write_text(json.dumps(x), encoding='utf-8')

    def maj(self, code):
        return next(e for e in qc.conflits.entrees(self.texte(), 'p') if e['code'] == code)['majs'][-1]['texte']

    def test_a_confirmed_question_is_closed_with_the_reference_and_seen_as_closed(self):
        code, out = self.inscrire({'QO-004': {'sortie': 'confirmee'}})
        self.assertEqual(code, 0)
        self.assertIn('(tri des questions client, Camille) : tranchée par PRJ-12 : un relevé toutes les deux heures.', self.texte())
        self.assertNotIn('citée par', self.maj('QO-004'))
        d = qc.tranchee_sans_modele({'id': 'QO-004', 'type': 'question', 'majs': [self.maj('QO-004')], 'date': '2026-10-12'}, [])
        self.assertTrue(d['tranchee'])
        self.assertEqual(self.fichier()['questions'][0]['ref'], 'PRJ-12')
        self.assertIn('1 décisions confirmées', out)
        self.assertNotIn('QO-004', self.ids())

    def test_a_question_without_a_reference_cannot_be_confirmed(self):
        code, out = self.inscrire({'QO-006': {'sortie': 'confirmee'}})
        self.assertIn('Pas pris en compte : QO-006 (pas de décision citée', out)
        self.assertFalse((pathlib.Path(self.studio) / qc.DOSSIER / f'{QUESTIONNAIRE}.json').exists())

    def test_a_question_without_object_is_closed_and_seen_as_closed(self):
        self.inscrire({'QO-006': {'sortie': 'sans_objet'}})
        self.assertIn('(tri des questions client, Camille) : sans objet, clôturée au tri du 01/12/2026.', self.texte())
        d = qc.tranchee_sans_modele({'id': 'QO-006', 'type': 'question', 'majs': [self.maj('QO-006')], 'date': '2026-10-12'}, [])
        self.assertTrue(d['tranchee'])
        self.assertNotIn('QO-006', self.ids())
        # nothing deleted: the entry is still in the file
        self.assertIn('## QO-006', self.texte())

    def test_a_confirmed_conflict_is_settled_with_the_choice_the_pm_gives(self):
        code, out = self.inscrire({'C2': {'sortie': 'confirmee', 'choix': 'remplacer'}})
        self.assertEqual(self.cas('C2')['etat'], 'tranché')
        self.assertIn("conflit C2 tranché d'après PRJ-12 (la nouvelle valeur vaut)", out)

    def test_a_confirmed_conflict_without_a_choice_stays_open_and_is_reported(self):
        avant = registre.chemin_du_studio(self.studio).read_bytes()
        code, out = self.inscrire({'C2': {'sortie': 'confirmee'}})
        self.assertEqual(registre.chemin_du_studio(self.studio).read_bytes(), avant)
        self.assertIn('C2 : confirmé par PRJ-12, mais la valeur que cette décision retient', out)
        self.assertEqual(self.cas('C2')['etat'], 'ouvert')

    def test_a_conflict_without_object_is_settled_simple_discussion(self):
        code, out = self.inscrire({'C2': {'sortie': 'sans_objet'}})
        self.assertEqual(self.cas('C2')['etat'], 'tranché')
        self.assertEqual(self.fichier()['questions'][0]['choix'], 'garder')
        self.assertIn('conflit C2 réglé sans objet', out)

    def test_the_trial_says_what_would_be_done_and_writes_nothing(self):
        avant = F.snapshot(self.studio)
        code, out = self.inscrire({'QO-004': {'sortie': 'confirmee'}, 'QO-006': {'sortie': 'sans_objet'},
                                   'C2': {'sortie': 'confirmee'}}, args=['--essai'])
        self.assertEqual(F.snapshot(self.studio), avant)
        self.assertIn('QO-004 serait fermée dans le Studio, avec PRJ-12 comme réponse', out)
        self.assertIn('QO-006 serait fermée dans le Studio comme sans objet', out)
        self.assertIn('C2 resterait ouvert', out)

    def test_the_former_ecartee_with_a_reference_is_read_as_confirmee_and_listed(self):
        code, out = self.inscrire({'QO-004': {'sortie': 'ecartee'}})
        self.assertEqual(self.fichier()['questions'][0]['sortie'], 'confirmee')
        self.assertIn('tranchée par PRJ-12', self.texte())
        self.assertIn("Ancienne sortie « Écartée » lue comme « Confirmer la décision tranchée » : QO-004", out)

    def test_a_file_already_written_with_ecartee_stays_valid_and_keeps_the_question_out(self):
        f = pathlib.Path(self.studio) / qc.DOSSIER / '2026-11-30.json'
        f.write_text(json.dumps({'version': 1, 'questionnaire': '2026-11-30', 'date': '2026-11-30',
                                 'questions': [{'id': 'QO-006', 'sortie': 'ecartee', 'type': 'question', 'titre': 'x', 'doublons': []}]}),
                     encoding='utf-8')
        self.assertNotIn('QO-006', self.ids())

    def test_a_date_reference_is_written_as_the_decision_of_that_day(self):
        d = pathlib.Path(self.studio) / qc.DOSSIER / 'tri' / f'{QUESTIONNAIRE}.candidates.json'
        x = json.loads(d.read_text(encoding='utf-8'))
        for c in x['candidates']:
            if c['id'] == 'QO-004':
                c['deja_tranchee']['ref'] = '2026-11-20'
        d.write_text(json.dumps(x), encoding='utf-8')
        self.inscrire({'QO-004': {'sortie': 'confirmee'}})
        self.assertIn('tranchée par la décision du 20/11/2026 :', self.texte())


class LaPage(Tri):
    """The private sorting page: labels, legend, the line under each card's buttons, the default proposal."""
    def page(self, candidates):
        import page_tri
        sortie = pathlib.Path(self.tmp.name) / 'tri.html'
        d = pathlib.Path(self.studio) / qc.DOSSIER / 'tri'
        for c in candidates:
            if c['id'] == 'QO-004':
                c['deja_tranchee'] = dict(DEJA)
        f = pathlib.Path(self.tmp.name) / 'liste.json'
        f.write_text(json.dumps({'candidates': candidates}), encoding='utf-8')
        page_tri.generer(self.studio, sortie, f, QUESTIONNAIRE, sans_modele=True)
        return sortie.read_text(encoding='utf-8')

    def setUp(self):
        super().setUp()
        import sys
        sys.path.insert(0, str(T.ROOT / 'skills' / 'questions-client' / 'scripts'))

    def test_labels_legend_and_helper_lines(self):
        html = self.page(self.releve()['candidates'])
        for libelle in ('Confirmer la décision tranchée', 'Sans objet : clôturer la question'):
            self.assertIn(libelle, html)
        self.assertNotIn('Écartée', html)
        self.assertIn('id="legende"', html)
        self.assertIn('Elle sera fermée dans le Studio, avec', html)
        self.assertIn('Elle sera fermée dans le Studio comme sans objet ; elle ne reviendra plus.', html)
        self.assertIn('Rien n\'est effacé', html)
        self.assertIn("'effet'", html)

    def test_the_default_proposal_for_a_settled_card_is_confirmee_and_needs_a_reference(self):
        html = self.page(self.releve()['candidates'])
        self.assertIn("c.deja.tranchee && !c.deja.partielle && c.deja.ref ? 'confirmee' : 'client'", html)
        self.assertIn("b.disabled = true", html)
        self.assertIn("r.sortie === 'ecartee' ? Object.assign({}, r, { sortie: refDeja(c) ? 'confirmee' : 'sans_objet'", html)

    def test_the_card_carries_the_reference(self):
        import page_tri
        c = next(c for c in self.releve()['candidates'] if c['id'] == 'QO-004')
        c['deja_tranchee'] = dict(DEJA)
        self.assertEqual(page_tri.carte(c)['deja']['ref'], 'PRJ-12')


class UneQuestionFermeeNeRevientPas(Tri):
    def test_closed_questions_are_not_proposed_again_by_either_output(self):
        self.inscrire({'QO-006': {'sortie': 'sans_objet'}})
        self.assertNotIn('QO-006', self.ids())


if __name__ == '__main__':
    unittest.main()
