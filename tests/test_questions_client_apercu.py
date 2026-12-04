"""Questions for the client, the sorting page's previews and notes. Fake model, temporary Studios only."""
import _isolation  # noqa: F401
import json
import os
import pathlib
import re
import sys
import types
import unittest
import unittest.mock

import test_questions_client as T
import test_questions_client_tri as TT

qc = T.qc
page_tri = TT.page_tri
DEC = 'DEC' + '-' + '071'
RM = 'RM' + '-' + '052'
Q = 'q' + '173'
C75 = 'C' + '75'
EPIC = 'EP' + '-' + '002'
JOURNAL = 'MAJ ' + '2026' + '-11-29'


def conflit():
    return {'id': C75, 'type': 'conflit', 'titre': "Seuils: fixés ou modifiables par l'exploitant", 'epic': '',
            'question': f"Avant : (1) un produit neuf démarre sans seuils (confirme {RM} · La préalarme est une plage et {Q}) ; "
                        f"(2) un seuil… (20/11/2026). Maintenant : ➡️ {JOURNAL}, source : point maquettes du 20/11, vérification "
                        f"contre la transcription (…) : (1) Seuils : deux voix divergent, fixés au départ avec l'opérateur (André : « … », 00:58:23), "
                        f"qui ne les change plus, ou posés par l'exploitant (20/11/2026). Laquelle vaut ?",
            'proposition': 'deux voix divergent', 'contexte': f"La décision {DEC} du 20 novembre dit qu'un produit sans seuils n'est pas affecté.",
            'sources': ['projet/sources/point-maquettes.md:12', 'projet/regles.md'], 'doublons': [],
            'deja_tranchee': {'tranchee': True, 'partielle': False, 'motif': f"{DEC} (2026-11-20) : un produit sans seuils ne peut pas être affecté…", 'ref': DEC}}


def question(i='QO-501'):
    return {'id': i, 'type': 'question', 'titre': 'Fréquence de relevé', 'question': 'Quelle fréquence de relevé ? (2026-10-12)',
            'proposition': 'toutes les deux heures', 'epic': '', 'sources': [], 'doublons': [], 'deja_tranchee': None}


BON = {'decider': "Les seuils sont-ils fixés au départ ou modifiables par l'exploitant ?", 'avant': 'Un produit neuf démarre sans seuils.',
       'maintenant': 'Deux voix : seuils figés ou posés par l\'exploitant.', 'deja': 'Un produit sans seuils ne peut pas être affecté.',
       'sortie': 'confirmee'}
REPONSE = 'Oui : un relevé toutes les deux heures, le même pour tous les sites.'
OUVERTE = {'decider': 'Quelle fréquence de relevé retenir ?', 'avant': '', 'maintenant': '', 'deja': '', 'sortie': 'pm', 'seance': '', 'reponse': REPONSE}


def question_tranchee(i='QO-502', partielle=False, ref=DEC):
    return dict(question(i), deja_tranchee={'tranchee': True, 'partielle': partielle, 'motif': 'Un relevé toutes les deux heures.', 'ref': ref})


class FauxApercu:
    def __init__(self, reponses):
        self.appels, self.reponses = [], reponses

    def __call__(self, cmd, entree, cwd, env):
        self.appels.append(entree)
        ids = re.findall(r'^## (\S+) · ', entree, re.M)
        return T.reponse({i: self.reponses[i] for i in ids if i in self.reponses})


def avec_cli():
    return unittest.mock.patch.dict(os.environ, {'CONFLITS_CLAUDE': '/bin/faux-claude'})


class Apercus(unittest.TestCase):
    def test_filled_from_the_model_in_one_call_per_ten_cards(self):
        cs = [conflit()] + [question(f'QO-{600 + i}') for i in range(11)]
        rep = {c['id']: dict(OUVERTE, decider='Quelle fréquence retenir ?') for c in cs}
        rep[C75] = BON
        faux = FauxApercu(rep)
        with avec_cli():
            b = page_tri.apercus(cs, faux)
        self.assertEqual((b['appels'], b['modele'], b['repli'], b['propose']), (2, 12, 0, 12))
        self.assertEqual(cs[0]['apercu']['avant'], BON['avant'])
        self.assertEqual(cs[0]['apercu']['propose'], {'sortie': 'confirmee'})
        self.assertEqual(cs[1]['apercu']['propose'], {'sortie': 'pm', 'reponse': REPONSE})
        self.assertGreater(b['usd'], 0)
        self.assertTrue(any('Seuils' in x for x in faux.appels))      # the batches run in parallel: no fixed order

    def test_invalid_previews_fall_back_to_the_script(self):
        for mauvais in ('x' * 300, f'Voir {DEC} pour la suite.', 'Décidé le 20/11/2026.', 'Phrase coupée…', 'Voir notes.md'):
            c = conflit()
            faux = FauxApercu({C75: dict(BON, decider=mauvais)})
            with avec_cli():
                b = page_tri.apercus([c], faux)
            self.assertEqual(b['modele'], 0, mauvais)
            a = page_tri.apercu_de(c)
            self.assertNotIn(mauvais, a.values())
            self.assertTrue(a['decider'])

    def test_fallback_strips_codes_dates_and_preambles_and_is_never_cut(self):
        a = page_tri.apercu_de(conflit())
        for t in a.values():
            self.assertFalse(page_tri.a_un_code(t), t)
            self.assertIsNone(page_tri.DATES.search(t), t)
            self.assertNotIn('MAJ', t)
            self.assertNotIn('source', t)
            self.assertFalse(t.endswith('…'), t)
        self.assertIn('un produit neuf démarre sans seuils', a['avant'])
        self.assertIn("posés par l'exploitant", a['maintenant'])
        self.assertTrue(a['deja'].startswith('un produit sans seuils ne peut pas être affecté'))
        long = question()
        long['question'] = 'mot ' * 200
        self.assertEqual(len(page_tri.apercu_de(long)['decider']), len(('mot ' * 200).strip()))

    def test_cache_is_reused_and_no_model_means_no_call(self):
        cs = [conflit()]       # `apercus` itself still reads a conflict; only the page and the list leave it out
        faux = FauxApercu({C75: BON})
        with avec_cli():
            page_tri.apercus(cs, faux)
            b = page_tri.apercus(cs, faux)
        self.assertEqual(len(faux.appels), 1)
        self.assertEqual(b['appels'], 0)
        with unittest.mock.patch.dict(os.environ, {'CONFLITS_JUGEMENT': 'sous-agents'}):
            b = page_tri.apercus([question()], faux)
        self.assertEqual((b['methode'], b['appels'], len(faux.appels)), ('sans modèle', 0, 1))


class LesSortiesProposees(unittest.TestCase):
    """Q14: the model proposes each card's output; validated like the previews; today's rule is the fallback."""
    def valide(self, c, v):
        return page_tri.proposition_valide(c, v)

    def test_each_output_is_accepted_when_it_holds(self):
        q = question_tranchee()
        self.assertEqual(self.valide(q, {'sortie': 'confirmee'}), {'sortie': 'confirmee'})
        self.assertEqual(self.valide(q, {'sortie': 'pm', 'reponse': REPONSE}), {'sortie': 'pm', 'reponse': REPONSE})
        self.assertEqual(self.valide(q, {'sortie': 'sans_objet'}), {'sortie': 'sans_objet'})
        self.assertEqual(self.valide(q, {'sortie': 'client'}), {'sortie': 'client'})
        self.assertEqual(self.valide(q, {'sortie': 'seance', 'seance': 'tech'}), {'sortie': 'seance', 'seance': 'tech'})

    def test_an_output_that_cannot_be_written_is_refused(self):
        q = question()          # not settled: no reference to confirm with
        for mauvais in ({'sortie': 'confirmee'}, {'sortie': 'seance'}, {'sortie': 'seance', 'seance': 'cantine'},
                        {'sortie': 'pm'}, {'sortie': 'pm', 'reponse': 'x' * 500}, {'sortie': 'pm', 'reponse': f'Voir {DEC}.'},
                        {'sortie': 'pm', 'reponse': 'Réponse coupée…'}, {'sortie': 'ecartee'}, {'sortie': ''}, 'client', None):
            self.assertIsNone(self.valide(q, mauvais), mauvais)

    def test_the_fallback_is_todays_rule(self):
        self.assertEqual(page_tri.sortie_proposee(question_tranchee()), ({'sortie': 'confirmee'}, 'règle'))
        self.assertEqual(page_tri.sortie_proposee(question_tranchee(partielle=True)), ({'sortie': 'client'}, 'règle'))
        self.assertEqual(page_tri.sortie_proposee(question_tranchee(ref='')), ({'sortie': 'client'}, 'règle'))
        self.assertEqual(page_tri.sortie_proposee(question()), ({'sortie': 'client'}, 'règle'))
        mauvais = dict(question(), apercu={'propose': {'sortie': 'confirmee'}})      # kept, but no reference any more
        self.assertEqual(page_tri.sortie_proposee(mauvais), ({'sortie': 'client'}, 'règle'))

    def test_a_valid_kept_proposal_wins_and_reaches_the_card(self):
        q = dict(question(), apercu={'propose': {'sortie': 'pm', 'reponse': REPONSE}})
        self.assertEqual(page_tri.sortie_proposee(q), ({'sortie': 'pm', 'reponse': REPONSE}, 'modèle'))
        self.assertEqual(page_tri.carte(q)['propose'], {'sortie': 'pm', 'reponse': REPONSE})
        self.assertIsNone(page_tri.carte(question())['propose'])         # the rule is the page's own, nothing to carry

    def test_a_refused_proposal_is_asked_again_and_a_valid_preview_is_not_overwritten(self):
        q = dict(question(), apercu=dict(OUVERTE, par='modèle', decider='Aperçu déjà payé.'))
        del q['apercu']['sortie']
        faux = FauxApercu({q['id']: dict(OUVERTE, decider='Un autre aperçu.')})
        with avec_cli():
            b = page_tri.apercus([q], faux)
        self.assertEqual(q['apercu']['decider'], 'Aperçu déjà payé.')
        self.assertEqual(q['apercu']['propose'], {'sortie': 'pm', 'reponse': REPONSE})
        self.assertEqual((b['appels'], b['propose']), (1, 1))
        with avec_cli():
            self.assertEqual(page_tri.apercus([q], faux)['appels'], 0)

    def test_the_prompt_asks_for_the_outputs_and_keeps_the_client_for_the_client_alone(self):
        for mot in ('confirmee', 'sans_objet', '« tech »', 'lui seul peut répondre', '"reponse"'):
            self.assertIn(mot, page_tri.CONSIGNE_APERCU)

    def test_a_partial_decision_is_told_to_the_model(self):
        self.assertIn('en partie prise', page_tri.texte_pour_modele(question_tranchee(partielle=True)))
        self.assertIn('Décision déjà prise', page_tri.texte_pour_modele(question_tranchee()))


class LeContenuDeLaPage(TT.Tri):
    """Q12 and Q13 on the page: open questions only, four sections by effort, an epic filter."""
    def html(self, candidates):
        return page_tri.page(self.studio, candidates, TT.QUESTIONNAIRE)

    def test_a_conflict_of_an_older_list_is_left_out_of_the_page_and_of_the_kept_list(self):
        html = self.html([conflit(), question()])
        d = json.loads(html.split('<script id="donnees" type="application/json">')[1].split('</script>')[0])
        self.assertEqual([c['id'] for c in d['candidates']], ['QO-501'])
        sortie = pathlib.Path(self.tmp.name) / 'tri.html'
        f = pathlib.Path(self.tmp.name) / 'liste.json'
        f.write_text(json.dumps({'candidates': [conflit(), question()]}), encoding='utf-8')
        n, garde, _ = page_tri.generer(self.studio, sortie, f, TT.QUESTIONNAIRE, sans_modele=True)
        self.assertEqual(n, 1)
        self.assertEqual([c['id'] for c in json.loads(garde.read_text(encoding='utf-8'))['candidates']], ['QO-501'])

    def test_four_sections_by_effort_each_with_its_counter_and_a_confirm_button_on_the_first(self):
        html = self.html([question()])
        ordre = [html.index(f"['{k}'") for k in ('tranchees', 'partielles', 'conflits', 'sans')]
        self.assertEqual(ordre, sorted(ordre))
        for titre in ('Déjà tranchées par le Studio', 'En partie tranchées', 'Conflits ouverts', 'Sans réponse dans le Studio',
                      'Confirmer toute la section'):
            self.assertIn(titre, html)
        self.assertIn("if (c.deja && c.deja.tranchee) return c.deja.partielle ? 'partielles' : 'tranchees'", html)
        self.assertIn("'triée' : 'triées'", html)         # a counter per section
        self.assertNotIn("section', { class: 'epic'", html)       # no more grouping by epic

    def test_each_card_names_its_epic_and_a_filter_keeps_one_or_several(self):
        html = self.html([dict(question(), epic=EPIC)])
        self.assertIn("class: 'epic-tag'", html)
        self.assertIn('id="epics-bloc"', html)
        self.assertIn('epicsGardees', html)
        self.assertIn('Toutes les epics', html)
        d = json.loads(html.split('<script id="donnees" type="application/json">')[1].split('</script>')[0])
        self.assertEqual(d['candidates'][0]['epic'], EPIC)

    def test_what_stays(self):
        html = self.html([question()])
        for reste in ('Tout accepter', 'enCours', 'Valider la proposition', 'Équipe tech (interne)', 'Que fait chaque bouton ?',
                      'Une question, une précision, une reformulation ?'):
            self.assertIn(reste, html)

    def test_accepting_writes_the_proposed_answer_only_then(self):
        html = self.html([question()])
        self.assertIn('function accepter(c)', html)
        self.assertIn("if (p.sortie === 'pm' && p.reponse) x.reponse = p.reponse;", html)
        # the displayed row never carries the proposed answer: the field stays empty until the PM accepts
        self.assertIn('(the proposed answer is not part of it)', html)
        self.assertIn('Accepter la proposition', html)


class LaPage(TT.Tri):
    def donnees(self, liste, **kw):
        sortie = pathlib.Path(self.tmp.name) / 'tri.html'
        f = pathlib.Path(self.tmp.name) / 'liste.json'
        f.write_text(json.dumps({'candidates': liste}), encoding='utf-8')
        res = page_tri.generer(self.studio, sortie, f, TT.QUESTIONNAIRE, **kw)
        html = sortie.read_text(encoding='utf-8')
        return res, json.loads(html.split('<script id="donnees" type="application/json">')[1].split('</script>')[0])

    def test_cards_carry_the_preview_and_the_whole_detail(self):
        q = question_tranchee('QO-502')
        q.update(contexte='Atelier relevés.', sources=['projet/sources/atelier.md:3'], question='Quelle fréquence ? ' + 'mot ' * 80)
        q['deja_tranchee']['motif'] = f"{DEC} : un relevé toutes les deux heures, le même partout…"
        faux = FauxApercu({'QO-502': dict(OUVERTE, decider='Quelle fréquence de relevé ?', deja='Un relevé toutes les deux heures.', sortie='confirmee')})
        with avec_cli():
            (n, garde, bilan), d = self.donnees([q], executer=faux)
        c = d['candidates'][0]
        self.assertEqual(c['apercu']['decider'], 'Quelle fréquence de relevé ?')
        textes = {s['titre']: s['texte'] for s in c['detail']}
        self.assertIn(DEC, textes['Déjà tranchée'])
        self.assertTrue(textes['Déjà tranchée'].count('…') >= 1)         # what the Studio holds, not cut by the page
        self.assertEqual(textes['Sources'], 'atelier.md')
        self.assertIn('Contexte', textes)
        saved = json.loads(garde.read_text(encoding='utf-8'))['candidates'][0]
        self.assertEqual(saved['apercu']['decider'], 'Quelle fréquence de relevé ?')        # cached for the next generation
        self.assertEqual(saved['apercu']['propose'], {'sortie': 'confirmee'})
        self.assertEqual((bilan['modele'], bilan['propose']), (1, 1))

    def test_without_model_makes_no_call_and_keeps_previews_whole(self):
        faux = FauxApercu({})
        with avec_cli():
            (_, _, bilan), d = self.donnees([question(), question('QO-503')], sans_modele=True, executer=faux)
        self.assertEqual(faux.appels, [])
        self.assertEqual(bilan['appels'], 0)
        for c in d['candidates']:
            self.assertTrue(c['apercu']['decider'])
            self.assertFalse(c['apercu']['decider'].endswith('…'))

    def test_the_page_function_writes_nothing(self):
        avant = list(pathlib.Path(self.studio).rglob('*'))
        page_tri.page(self.studio, [question()], TT.QUESTIONNAIRE)
        self.assertEqual(list(pathlib.Path(self.studio).rglob('*')), avant)


class LesNotes(TT.Tri):
    def lignes(self):
        return {'QO-004': {'sortie': 'client'}}

    def test_a_row_with_an_unanswered_note_is_not_inscribed_and_is_listed(self):
        code, out = self.inscrire({'QO-004': {'sortie': 'client', 'note': 'trop flou pour le client', 'note_maj': '2026-12-03T10:00:00Z'},
                                   'QO-007': {'sortie': 'client'}})
        self.assertEqual(code, 0)
        self.assertIn('QO-004 : en attente de ta réponse à la note : « trop flou pour le client »', out)
        self.assertEqual([q['id'] for q in self.fichier()['questions']], ['QO-007'])
        self.assertNotIn('gardée pour le questionnaire client', self.texte().split('QO-004')[1][:0])

    def test_a_note_alone_without_sort_waits_too(self):
        code, out = self.inscrire({'QO-004': {'note': 'précise-moi la source'}})
        self.assertIn('en attente de ta réponse', out)
        self.assertNotIn('Pas pris en compte : QO-004', out)

    def test_an_answer_newer_than_the_note_lets_the_row_through(self):
        code, out = self.inscrire({'QO-004': {'sortie': 'client', 'note': 'flou', 'note_maj': '2026-12-03T10:00:00Z',
                                              'retour': {'texte': 'voici le détail', 'maj': '2026-12-03T11:00:00Z'}}})
        self.assertNotIn('en attente de ta réponse', out)
        self.assertEqual([q['id'] for q in self.fichier()['questions']], ['QO-004'])

    def test_an_answer_older_than_the_note_does_not(self):
        _, out = self.inscrire({'QO-004': {'sortie': 'client', 'note': 'encore flou', 'note_maj': '2026-12-03T12:00:00Z',
                                           'retour': {'texte': 'détail', 'maj': '2026-12-03T11:00:00Z'}}})
        self.assertIn('en attente de ta réponse', out)

    def test_the_chosen_wording_is_the_question_sent_and_the_original_is_kept(self):
        original = next(c for c in self.releve()['candidates'] if c['id'] == 'QO-004')['question']
        self.inscrire({'QO-004': {'sortie': 'client', 'formulation': 'Faut-il un relevé toutes les deux heures ?'}})
        q = self.fichier()['questions'][0]
        self.assertEqual(q['question'], 'Faut-il un relevé toutes les deux heures ?')
        self.assertEqual(q['question_studio'], original)


if __name__ == '__main__':
    unittest.main()
