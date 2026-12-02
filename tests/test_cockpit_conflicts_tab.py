"""Tests of the « Conflits » tab of a project view in Mon Studio: python3 -m unittest discover -s tests

Without LLM: the open cases of the Studio's register (projet/conflits.md), with their old and new value, source and
date, and whether the client already heard of it. The PM settles them in the tab (PM, 2026-11-27): three answers per
case through the connector's « conflits_trancher » tool, the évidents grouped and validated at once, a comment that
sends the case back to be reworded; no session to open for that, only the full passes stay in a session. The session
« <Projet> · Conflits Studio » is still found by its title (the most recent; a title that starts so counts) for the
passes and the global tab. Synthetic data."""
import _isolation  # noqa: F401 (HOME and env point to a temp folder)
import importlib.util
import json
import pathlib
import re
import shutil
import subprocess
import tempfile
import unittest
import unittest.mock

ROOT = pathlib.Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / 'skills' / 'mon-studio' / 'scripts'
PAGE = ROOT / 'skills' / 'mon-studio' / 'assets' / 'page-servie.html'
RUNNER = ROOT / 'tests' / 'tester-epinglee.js'
spec = importlib.util.spec_from_file_location('projets_conflits', SCRIPTS / 'projets.py')
projets = importlib.util.module_from_spec(spec)
spec.loader.exec_module(projets)
spec = importlib.util.spec_from_file_location('conflits_codes', ROOT / 'skills' / 'conflits' / 'scripts' / 'conflits.py')
conflits = importlib.util.module_from_spec(spec)
spec.loader.exec_module(conflits)

REGISTRE = """# Registre des conflits

Dernier passage : 10/11/2026

### C1 · Jour du comité de pilotage
- **Détecté le** : 10/11/2026
- **Ancienne valeur** : comité le premier mardi du mois (source : 2-cadrage/roadmap.md, 02/09/2026)
- **Nouvelle valeur** : comité le jeudi (source : sources/2026-10-20-mail.md, 20/10/2026)
- **Déjà communiqué au client** : oui
- **Options** : remplacer · à confirmer avec le client · simple discussion
- **État** : ouvert

### C2 · Plafond de remise
- **Détecté le** : 10/11/2026
- **Ancienne valeur** : remise à 10 % (source : projet/regles-metier.md, 15/09/2026)
- **Nouvelle valeur** : remise à 15 % (source : sources/2026-11-03-cr.md, 03/11/2026)
- **Déjà communiqué au client** : non
- **Options** : remplacer · à confirmer avec le client · simple discussion
- **État** : tranché le 10/11/2026 par Camille : remplacer

### C3 · Cas abîmé
- **Détecté le** : hier
"""


def meta(sid, cwd, titre, activite, archivee=False):
    return {'id': sid, 'cwd': cwd, 'titre': titre, 'activite': activite, 'archivee': archivee}


class Lecture(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.studio = pathlib.Path(self.tmp.name) / 'Studio - Projet Alpha'
        (self.studio / 'projet').mkdir(parents=True)
        (self.studio / 'projet' / 'conflits.md').write_text(REGISTRE, encoding='utf-8')
        self.d = str(self.studio)

    def test_open_cases_only_and_unreadable_counted(self):
        c = projets.conflits_du_projet(self.d, [])
        self.assertEqual([x['id'] for x in c['ouverts']], ['C1'])
        self.assertEqual(c['ouverts'][0]['nouvelle'], {'texte': 'comité le jeudi', 'source': 'sources › 2026 10 20 mail',
                                                       'date': '20/10/2026'})
        self.assertTrue(c['ouverts'][0]['communique'])
        self.assertEqual(c['illisibles'], 1)
        self.assertEqual(c['titre_session'], 'Projet Alpha · Conflits Studio')
        self.assertIsNone(c['session'])

    def test_no_register_no_case(self):
        (self.studio / 'projet' / 'conflits.md').unlink()
        c = projets.conflits_du_projet(self.d, [])
        self.assertEqual((c['ouverts'], c['illisibles'], c['lu']), ([], 0, True))

    def test_the_session_is_found_by_its_title_most_recent_first(self):
        metas = [meta('local_a', self.d, 'Projet Alpha · Conflits Studio', 10),
                 meta('local_b', self.d, 'Projet Alpha · Conflits Studio (rattrapage)', 20),
                 meta('local_c', self.d, 'Projet Alpha · Compte rendu', 30),
                 meta('local_d', '/ailleurs/Beta', 'Beta · Conflits Studio', 40)]
        self.assertEqual(projets.conflits_du_projet(self.d, metas)['session']['sessionId'], 'local_b')

    def test_studio_folder_first(self):
        metas = [meta('local_a', '/ailleurs', 'Projet Alpha · Conflits Studio', 50),
                 meta('local_b', self.d, 'projet alpha · conflits studio', 5)]
        self.assertEqual(projets.session_conflits(self.d, metas)['sessionId'], 'local_b')
        self.assertFalse(projets.est_session_conflits('Projet Alpha · Compte rendu des conflits', self.d))
        self.assertFalse(projets.est_session_conflits('Conflits Studio', self.d))

    def test_refused_read_falls_back_on_the_snapshot(self):
        with unittest.mock.patch.object(projets, 'lire_texte', side_effect=PermissionError()):
            c = projets.conflits_du_projet(self.d, [], instantane={self.d: {'conflits': REGISTRE}})
            self.assertEqual([x['id'] for x in c['ouverts']], ['C1'])
            c = projets.conflits_du_projet(self.d, [], instantane={})
            self.assertFalse(c['lu'])

    def test_no_code_in_the_tab_values(self):
        (self.studio / 'projet' / 'regles-metier.md').write_text('# Règles\n\n### PRJ-2 : Remise relevée\n', encoding='utf-8')
        texte = REGISTRE.replace('comité le jeudi (source', 'comité le jeudi, voir PRJ-2 et PRJ-99 (source')
        (self.studio / 'projet' / 'conflits.md').write_text(texte, encoding='utf-8')
        c = projets.conflits_du_projet(self.d, [])
        self.assertIn('voir Remise relevée', c['ouverts'][0]['nouvelle']['texte'])
        montre = [x['sujet'] + ' ' + x['ancienne']['texte'] + ' ' + x['ancienne']['source'] + ' ' + x['nouvelle']['texte']
                  + ' ' + x['nouvelle']['source'] for x in c['ouverts']]      # what the tab shows; `id` is never shown
        self.assertEqual(conflits.registre.codes_pour_le_pm(' '.join(montre)), [])

    def test_an_unreadable_register_costs_only_the_tab(self):
        vrai = projets.lire_texte

        def lire(chemin):
            if str(chemin).endswith('conflits.md'):
                raise PermissionError()
            return vrai(chemin)
        with unittest.mock.patch.object(projets, 'lire_texte', side_effect=lire):
            s = projets.lire_sources(self.d, 0)
        self.assertFalse(s['refus'])
        self.assertIsNone(s['conflits'])

    def test_a_studio_never_takes_the_session_of_a_longer_name(self):
        metas = [meta('local_x', '/ailleurs/Studio - Client Alpha', 'Client Alpha · Conflits Studio', 50)]
        studio_court = pathlib.Path(self.tmp.name) / 'Studio - Alpha'
        self.assertIsNone(projets.session_conflits(str(studio_court), metas))
        self.assertFalse(projets.est_session_conflits('Alpha · Conflits Studio', self.d))     # « Projet Alpha »
        self.assertTrue(projets.est_session_conflits('Projet Alpha · Conflits Studio (rattrapage)', self.d))

    def test_the_calculation_keeps_the_register_in_the_snapshot(self):
        s = projets.lire_sources(self.d, 0)
        self.assertEqual(s['conflits'], REGISTRE)

    def test_the_copy_next_to_projets_is_used_in_mon_studio(self):
        with tempfile.TemporaryDirectory() as d:
            for f in ('projets.py', 'parc.py', 'matin.py'):
                shutil.copy(SCRIPTS / f, d)
            shutil.copy(ROOT / 'skills' / 'conflits' / 'scripts' / 'registre.py', pathlib.Path(d) / 'registre_conflits.py')
            sp = importlib.util.spec_from_file_location('projets_copie', pathlib.Path(d) / 'projets.py')
            copie = importlib.util.module_from_spec(sp)
            sp.loader.exec_module(copie)
            self.assertEqual(len(copie.conflits_du_projet(self.d, [])['ouverts']), 1)

    def test_install_copies_the_reader(self):
        sp = importlib.util.spec_from_file_location('install_conflits', SCRIPTS / 'install.py')
        install = importlib.util.module_from_spec(sp)
        sp.loader.exec_module(install)
        self.assertTrue(install.REGISTRE_SOURCE.is_file())
        self.assertEqual(install.REGISTRE_COPY.name, 'registre_conflits.py')


@unittest.skipUnless(shutil.which('node'), 'node absent : la page épinglée n\'est pas essayée')
class Page(unittest.TestCase):
    A = '/studios/Projet Alpha'

    def run_page(self, conflits_vue, cliquer=(), **extra):
        vue = {'dossier': self.A, 'nom': 'Projet Alpha', 'genere': 0, 'questions': [], 'anciennes': [], 'sujets': [],
               'tiers': [], 'journal': [], 'conflits': conflits_vue}
        payload = {'lignes': [], 'projets': [{'studio': 'Projet Alpha', 'dossier': self.A, 'nom': 'Projet Alpha'}],
                   'projet': vue, 'cliquer': [['data-projet', self.A]] + list(cliquer)}
        payload.update(extra)
        with tempfile.TemporaryDirectory() as d:
            data = pathlib.Path(d) / 'payload.json'
            data.write_text(json.dumps(payload, ensure_ascii=False))
            r = subprocess.run([shutil.which('node'), str(RUNNER), str(PAGE), str(data)], capture_output=True, text=True,
                               timeout=60, stdin=subprocess.DEVNULL)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        return json.loads(r.stdout)

    def vue(self, session=True):
        with tempfile.TemporaryDirectory() as d:
            s = pathlib.Path(d) / 'Projet Alpha'
            (s / 'projet').mkdir(parents=True)
            (s / 'projet' / 'conflits.md').write_text(REGISTRE, encoding='utf-8')
            metas = [meta('local_' + '1' * 36, str(s), 'Projet Alpha · Conflits Studio', 1)] if session else []
            return projets.conflits_du_projet(str(s), metas)

    def onglet(self, vue=None, cliquer=(), **extra):
        return self.run_page(vue or self.vue(), [['data-vue-conflits', 'conflits']] + list(cliquer), **extra)

    def test_the_tab_shows_open_cases_with_three_answers(self):
        out = self.onglet()
        html = out['projetConflits']
        self.assertTrue(out['projetPrincipalHidden'])
        self.assertIn('Jour du comité de pilotage', html)
        self.assertIn('comité le premier mardi du mois</strong> (2 cadrage › roadmap, 02/09/2026)', html)
        self.assertIn('comité le jeudi</strong> (sources › 2026 10 20 mail, 20/10/2026)', html)
        self.assertIn('Déjà communiqué au client : <strong>oui</strong>', html)
        self.assertIn('1 cas illisible', html)
        for ch, libelle in (('remplacer', 'Remplacer'), ('à confirmer avec le client', 'À confirmer avec le client'),
                            ('simple discussion', 'Garder tel quel')):
            self.assertIn('data-conflit-choix="' + ch + '" data-cas="C1">' + libelle + '</button>', html)
        # No recommendation in the register: « à confirmer avec le client » is the primary one.
        self.assertRegex(html, r'class="reco" aria-label="À confirmer avec le client \(recommandé\)" title="Recommandé\.[^"]*" data-conflit-choix="à confirmer avec le client"')
        self.assertIn('Une question, une précision ?', html)
        # No session to decide in: only the full pass opens one.
        self.assertNotIn('Ouvrir « Projet Alpha · Conflits Studio »', html)
        self.assertNotIn('Lecture seule', html)
        self.assertIn('Refaire une passe complète', html)
        for interdit in ('data-repondre', 'data-reveil', 'data-clore', 'data-decider', 'data-matin-fait'):
            self.assertNotIn(interdit, html)
        self.assertIn('pastille">1<', out['ongletConflits'])
        # The journal is folded, its count in its title; a click unfolds it.
        self.assertIn('Tranché <span class="n">(1)</span>', html)
        self.assertNotIn('Plafond de remise', html)
        out = self.onglet(cliquer=[['data-conflit-replier', 'journal']])
        self.assertIn('Plafond de remise', out['projetConflits'])

    def test_no_code_in_the_tab(self):
        out = self.onglet(self.vue_riche())
        texte = re.sub(r'<[^>]+>', ' ', out['projetConflits'] + ' ' + out['projetLigneConflits'] + ' ' + out['ongletConflits'])
        texte = re.sub(r'local_\w+', '', texte)
        self.assertEqual(conflits.registre.codes_pour_le_pm(texte), [], texte)
        self.assertNotIn('C7', texte)

    def test_an_answer_calls_the_tool_and_moves_the_case(self):
        out = self.onglet(cliquer=[['data-conflit-choix', 'remplacer'], ['data-conflit-choix', 'remplacer']],
                          attributs={'data-cas': 'C1'},
                          trancher={'choisir': {'ok': True, 'etat': 'tranché', 'a_la_main': ['Prévenir le client du nouveau jour'],
                                                'tickets_en_file': 2}})
        html = out['projetConflits']
        envois = [a for o, a in out['appels'] if o == 'conflits_trancher']
        self.assertEqual(envois, [{'dossier': self.A, 'cas': 'C1', 'action': 'choisir', 'choix': 'remplacer'}])   # never twice
        avant, _, apres = html.partition("Tranché à l'instant")
        self.assertNotIn('Jour du comité de pilotage', avant)
        self.assertIn('Jour du comité de pilotage', apres)
        self.assertIn('data-conflit-revenir="C1"', apres)
        self.assertIn('Remplacé', apres)
        self.assertIn('À faire à la main :', apres)
        self.assertIn('Prévenir le client du nouveau jour', apres)
        self.assertIn('sont à corriger : « Corriger les tickets »', apres)
        self.assertNotIn('1 conflit ouvert', out['projetLigneConflits'])

    def cas_client(self):
        """A case waiting for the client, as projets.py gives it (the same row as an open case, plus `attend`)."""
        return {'id': 'C8', 'cas': 'C8', 'sujet': 'Plafond de remise client', 'epic': 'transverse', 'attend': 'client',
                'ancienne': {'texte': 'remise à 10 %', 'source': 'regles', 'date': '15/09/2026'},
                'nouvelle': {'texte': 'remise à 15 %', 'source': 'cr', 'date': '03/11/2026'},
                'communique': False, 'niveau': 'arbitrage', 'groupe': 0, 'recommande': 'à confirmer avec le client',
                'options': [], 'raisons': [], 'commentaires': [], 'questionnaire': 'pas encore posé'}

    def test_the_header_says_the_cases_waiting_for_the_client_next_to_the_pms(self):
        vue = self.vue()
        vue.update(client=28, attend_client=[self.cas_client()])
        html = self.onglet(vue)['projetConflits']
        self.assertIn('1 conflit à trancher · 28 en attente du client', html)
        vue['ouverts'] = []
        vue['pm'] = 0
        html = self.onglet(vue)['projetConflits']
        self.assertIn('Rien à trancher pour toi · 28 en attente du client', html)
        self.assertNotIn('Aucun conflit ouvert', html)
        vue['client'], vue['attend_client'] = 0, []
        self.assertNotIn('en attente du client', self.onglet(vue)['projetConflits'])

    def test_a_client_case_unfolds_with_its_values_and_the_answers_but_the_client_one(self):
        vue = self.vue()
        vue.update(client=1, attend_client=[self.cas_client()])
        out = self.onglet(vue, cliquer=[['data-conflit-replier', 'client'], ['data-conflit-deplier', 'C8']])
        apres = out['projetConflits'].partition('En attente du client')[2]
        self.assertIn('remise à 10 %</strong>', apres)
        self.assertIn('remise à 15 %</strong>', apres)
        self.assertIn('data-conflit-choix="remplacer" data-cas="C8">Remplacer</button>', apres)
        self.assertIn('data-conflit-choix="simple discussion" data-cas="C8">Garder tel quel</button>', apres)
        self.assertNotIn('data-conflit-choix="à confirmer avec le client" data-cas="C8"', apres)
        self.assertIn('data-conflit-reprendre="C8"', apres)
        self.assertNotIn('Recommandé', apres)
        self.assertIn('pas encore posé', apres)
        # The PM's count does not move: the dot stays on his own cases.
        self.assertIn('pastille">1<', out['ongletConflits'])

    def test_a_click_on_a_copy_button_shows_what_to_do_and_what_will_happen(self):
        vue = self.vue()
        vue['tickets_a_corriger'] = 2
        html = self.onglet(vue)['projetConflits']
        self.assertIn('data-copier="/cockpit:conflits tickets" data-apres="', html)
        # Every command-copying button of the tab says what follows (PM, 2026-12-02).
        for m in re.finditer(r'<button[^>]*data-copier="[^"]*"[^>]*>', html):
            self.assertIn('data-apres="', m.group(0), m.group(0))
        apres = re.search(r'data-copier="/cockpit:conflits tickets" data-apres="([^"]*)"', html).group(1)
        out = self.onglet(vue, cliquer=[['data-sid', 'local_' + '1' * 36]],
                          attributs={'data-copier': '/cockpit:conflits tickets', 'data-apres': apres})
        self.assertFalse(out['noticeCopieHidden'])
        self.assertIn("Commande copiée : dans la session qui vient de s'ouvrir, colle-la (⌘V) et envoie-la.", out['noticeCopie'])
        self.assertIn('rien ne part sans ton go', out['noticeCopie'])
        # No command copied: no notice.
        out = self.onglet(vue, cliquer=[['data-sid', 'local_' + '1' * 36]])
        self.assertTrue(out['noticeCopieHidden'])

    def test_the_tickets_line_says_what_the_pm_does_and_what_happens(self):
        vue = self.vue()
        vue['tickets_a_corriger'] = 3
        html = self.onglet(vue)['projetConflits']
        ligne = re.search(r'<p class="cf-tickets">.*?</p>', html, re.S).group(0)
        texte = re.sub(r'<[^>]+>', ' ', ligne)
        self.assertIn('Tickets à corriger (3)', texte)
        for mot in ('ancienne valeur', 'ton go', 'brouillon', 'la description seulement', 'relis', 'heures ouvrées'):
            self.assertIn(mot, texte)
        self.assertEqual(conflits.registre.codes_pour_le_pm(texte), [])

    def test_the_client_block_offers_the_questionnaire_command(self):
        vue = self.vue()
        vue.update(client=1, attend_client=[self.cas_client()])
        apres = self.onglet(vue, cliquer=[['data-conflit-replier', 'client']])['projetConflits'].partition('En attente du client')[2]
        self.assertIn('data-copier="/cockpit:questions-client"', apres)
        self.assertIn('Préparer les questions au client', apres)
        self.assertIn('Si le client répond de vive voix, tranche le cas ici', apres)
        self.assertIn('(1)</span> · 1 pas encore posé', apres)

    def test_settling_a_client_case_uses_the_same_call_and_moves_it(self):
        vue = self.vue()
        vue.update(client=1, attend_client=[self.cas_client()])
        out = self.onglet(vue, cliquer=[['data-conflit-replier', 'client'], ['data-conflit-choix', 'remplacer']],
                          attributs={'data-cas': 'C8'},
                          trancher={'choisir': {'ok': True, 'etat': 'tranché', 'a_la_main': []}})
        envois = [a for o, a in out['appels'] if o == 'conflits_trancher']
        self.assertEqual(envois, [{'dossier': self.A, 'cas': 'C8', 'action': 'choisir', 'choix': 'remplacer'}])
        html = out['projetConflits']
        self.assertIn("Tranché à l'instant", html)
        self.assertIn('data-conflit-revenir="C8"', html.partition("Tranché à l'instant")[2])
        self.assertNotIn('data-conflit-reprendre="C8"', html)

    def test_putting_a_client_case_back_in_the_pms_list_calls_revenir(self):
        vue = self.vue()
        vue.update(client=1, attend_client=[self.cas_client()])
        out = self.onglet(vue, cliquer=[['data-conflit-replier', 'client'], ['data-conflit-deplier', 'C8'], ['data-conflit-reprendre', 'C8']],
                          attributs={'data-cas': 'C8'},
                          trancher={'revenir': {'ok': True, 'etat': 'ouvert', 'defait': [], 'a_la_main': []}})
        envois = [a for o, a in out['appels'] if o == 'conflits_trancher']
        self.assertEqual(envois, [{'dossier': self.A, 'cas': 'C8', 'action': 'revenir'}])
        html = out['projetConflits']
        self.assertIn('À arbitrer', html)
        self.assertIn('data-conflit-choix="à confirmer avec le client" data-cas="C8"', html)

    def test_each_row_says_its_epic_a_group_is_one_row_and_the_client_cases_are_folded_apart(self):
        vue = self.vue()
        vue['ouverts'][0].update(epic='Gouvernance du projet', groupe=2)
        vue['attend_client'] = [self.cas_client()]
        out = self.onglet(vue)
        html = out['projetConflits']
        self.assertIn('Epic « Gouvernance du projet »', html)
        self.assertIn('Relevé 3 fois', html)
        self.assertIn('En attente du client <span class="n">(1)</span>', html)
        self.assertNotIn('Plafond de remise client', html)          # folded
        self.assertNotIn('data-conflit-choix="remplacer" data-cas="C8"', html)
        out = self.onglet(vue, cliquer=[['data-conflit-replier', 'client']])
        self.assertIn('Plafond de remise client', out['projetConflits'])
        self.assertIn('Transverse', out['projetConflits'])
        # À confirmer avec le client: the row says it waits for the client, « Revenir » stays.
        out = self.onglet(vue, cliquer=[['data-conflit-choix', 'à confirmer avec le client']], attributs={'data-cas': 'C1'},
                          trancher={'choisir': {'ok': True, 'etat': 'attend le client', 'a_la_main': []}})
        apres = out['projetConflits'].partition("Tranché à l'instant")[2]
        self.assertIn('Attend le client', apres)
        self.assertIn('data-conflit-revenir="C1"', apres)

    def test_back_brings_the_case_back(self):
        out = self.onglet(cliquer=[['data-conflit-choix', 'simple discussion'], ['data-conflit-revenir', 'C1']], attributs={'data-cas': 'C1'})
        envois = [a['action'] for o, a in out['appels'] if o == 'conflits_trancher']
        self.assertEqual(envois, ['choisir', 'revenir'])
        self.assertNotIn("Tranché à l'instant", out['projetConflits'])
        self.assertIn('data-conflit-choix="remplacer" data-cas="C1"', out['projetConflits'])

    def test_a_refused_tool_is_said_on_the_row_and_the_case_stays_open(self):
        out = self.onglet(cliquer=[['data-conflit-choix', 'remplacer']], attributs={'data-cas': 'C1'},
                          trancherErreurs={'choisir': 'not_in_manifest'})
        html = out['projetConflits']
        self.assertIn('n&#39;est pas accordé à cette page', html)
        self.assertNotIn("Tranché à l'instant", html)
        self.assertIn('data-conflit-choix="remplacer" data-cas="C1"', html)
        out = self.onglet(cliquer=[['data-conflit-choix', 'remplacer']], attributs={'data-cas': 'C1'},
                          trancher={'choisir': {'ok': False, 'raison': 'le cas a déjà été tranché'}})
        self.assertIn('Pas enregistré : le cas a déjà été tranché.', out['projetConflits'])

    def vue_riche(self):
        def cas(i, sujet, niveau, **k):
            x = {'cas': 'C%d' % i, 'sujet': sujet, 'niveau': niveau, 'communique': False,
                 'ancienne': {'texte': 'ancienne règle ' + sujet.lower(), 'source': 'cadrage › roadmap', 'date': '02/09/2026 10:00'},
                 'nouvelle': {'texte': 'nouvelle règle ' + sujet.lower(), 'source': 'sources › mail', 'date': '20/10/2026 09:30'}}
            x.update(k)
            return x
        ouverts = [cas(1, 'Jour du comité', 'evident', recommande='remplacer', pourquoi='Le mail est plus récent.'),
                   cas(2, 'Couleur du bouton', 'evident', options=[
                       {'choix': 'simple discussion', 'libelle': 'Garder tel quel', 'description': 'Le vert reste.', 'recommande': True},
                       {'choix': 'remplacer', 'libelle': 'Passer au bleu', 'description': 'La charte change.', 'recommande': False},
                       {'choix': 'à confirmer avec le client', 'libelle': 'À confirmer avec le client', 'description': '', 'recommande': False}]),
                   cas(3, 'Libellé du menu', 'évident', recommande='remplacer', reformule_le='26/11/2026 08:00'),
                   cas(5, 'Plafond de remise', 'arbitrage', recommande=None, contexte='La remise passe de 10 à 15 %.',
                       raisons=['Touche au prix vendu', 'Le client a validé 10 % par écrit'],
                       commentaires=[{'date': '25/11/2026', 'texte': 'Qui a dit 15 % ?'}], reprise='en cours'),
                   cas(7, 'Délai de livraison', None, reprise='en attente')]
        return {'ouverts': ouverts, 'illisibles': 0, 'session': None, 'titre_session': 'Projet Alpha · Conflits Studio',
                'lu': True, 'tickets_a_corriger': 2, 'journal': [], 'tranches': 0, 'dernier_passage': '10/11/2026',
                'verification': 'verifie'}

    def test_evidents_first_then_real_decisions(self):
        out = self.onglet(self.vue_riche())
        html = out['projetConflits']
        self.assertLess(html.index('Évidents <span class="n">(3)'), html.index('À arbitrer <span class="n">(2)'))
        self.assertIn('Valider les 3 recommandations', html)
        evidents, _, arbitrages = html.partition('À arbitrer')
        self.assertEqual(evidents.count('aria-expanded="false"'), 3)             # évidents folded
        self.assertNotIn('Le mail est plus récent', evidents)
        self.assertEqual(arbitrages.count('class="cf-detail"'), 2)              # real decisions unfolded
        self.assertIn('Touche au prix vendu', arbitrages)
        self.assertIn('Qui a dit 15 % ?', arbitrages)
        self.assertIn('En cours de reprise…', arbitrages)
        self.assertIn('En attente de reprise (point du matin)', arbitrages)
        self.assertIn('Reformulé le 26/11', evidents)
        self.assertIn('Tickets à corriger (2)', html)
        self.assertIn('rien ne part sans ton go', html); self.assertIn('/cockpit:conflits tickets', html)
        self.assertIn('aria-label="Garder tel quel (recommandé)" title="Recommandé. Le vert reste." data-conflit-choix="simple discussion" data-cas="C2"', evidents)
        self.assertIn('title="La charte change." data-conflit-choix="remplacer" data-cas="C2">Passer au bleu</button>', evidents)
        self.assertIn('(cadrage › roadmap, 02/09/2026)', arbitrages)
        out = self.onglet(self.vue_riche(), cliquer=[['data-conflit-deplier', 'C1']])
        self.assertIn('Le mail est plus récent', out['projetConflits'])

    def test_validate_the_evidents_at_once(self):
        out = self.onglet(self.vue_riche(), cliquer=[['data-conflit-valider', '1'], ['data-conflit-valider', '1']])
        envois = [a for o, a in out['appels'] if o == 'conflits_trancher']
        self.assertEqual(envois, [{'dossier': self.A, 'cas': ['C1', 'C2', 'C3'], 'action': 'valider_evidents'}])
        html = out['projetConflits']
        self.assertNotIn('Évidents', html)
        self.assertIn("Tranché à l'instant <span class=\"n\">(3)", html)

    def test_a_partial_validation_reopens_the_refused_case(self):
        out = self.onglet(self.vue_riche(), cliquer=[['data-conflit-valider', '1']],
                          trancher={'valider_evidents': {'ok': True, 'etat': 'partiel', 'a_la_main': [], 'resultats': [
                              {'cas': 'C1', 'ok': True}, {'cas': 'C2', 'ok': False, 'erreur': 'déjà tranché autrement'},
                              {'cas': 'C3', 'ok': True}]}})
        html = out['projetConflits']
        evidents, _, apres = html.partition('À arbitrer')
        self.assertIn('Pas enregistré : déjà tranché autrement.', evidents)
        self.assertIn('data-conflit-choix="remplacer" data-cas="C2"', evidents)
        self.assertIn("Tranché à l'instant <span class=\"n\">(2)", apres)

    def test_back_lists_what_to_undo_by_hand(self):
        out = self.onglet(cliquer=[['data-conflit-choix', 'remplacer'], ['data-conflit-revenir', 'C1']], attributs={'data-cas': 'C1'},
                          trancher={'revenir': {'ok': True, 'defait': ['C1'], 'a_la_main': ['Retirer la mention du jeudi dans le compte rendu']}})
        self.assertIn('Retirer la mention du jeudi dans le compte rendu', out['projetConflits'])
        self.assertNotIn("Tranché à l'instant", out['projetConflits'])

    def test_a_comment_sends_the_case_back_to_be_reworded(self):
        out = self.onglet(self.vue_riche(), cliquer=[['data-conflit-deplier', 'C2'], ['@saisir', 'data-conflit-note', 'C2', 'Le client a parlé de bleu, pas de vert'],
                                                     ['data-conflit-envoyer', 'C2']], attributs={'data-cas': 'C2'})
        envois = [a for o, a in out['appels'] if o == 'conflits_trancher']
        self.assertEqual(envois, [{'dossier': self.A, 'cas': 'C2', 'action': 'commenter', 'texte': 'Le client a parlé de bleu, pas de vert'}])
        html = out['projetConflits']
        self.assertIn('Le client a parlé de bleu, pas de vert', html)
        self.assertEqual(html.count('En cours de reprise…'), 2)                  # C2 now, C5 from the data
        # A case already waiting for the morning reprise says « en cours » once the PM asks again.
        out = self.onglet(self.vue_riche(), cliquer=[['@saisir', 'data-conflit-note', 'C7', 'Et pour les îles ?'],
                                                     ['data-conflit-envoyer', 'C7']], attributs={'data-cas': 'C7'})
        self.assertEqual(out['projetConflits'].count('En cours de reprise…'), 2)
        self.assertNotIn('En attente de reprise', out['projetConflits'])

    def test_the_project_tab_has_a_line_to_the_tab_when_cases_are_open(self):
        out = self.run_page(self.vue())
        self.assertFalse(out['projetPrincipalHidden'])
        self.assertIn('1 conflit attend ta décision', out['projetLigneConflits'])
        self.assertIn('data-vue-conflits="conflits">Trancher ici', out['projetLigneConflits'])

    def test_without_session_the_cases_are_settled_all_the_same(self):
        out = self.onglet(self.vue(session=False))
        self.assertNotIn('Pas encore de session', out['projetConflits'])
        self.assertIn('data-conflit-choix="remplacer"', out['projetConflits'])

    def test_nothing_open_no_line_and_a_quiet_tab(self):
        out = self.run_page({'ouverts': [], 'illisibles': 0, 'session': None, 'titre_session': 'Projet Alpha · Conflits Studio',
                             'commande': '/cockpit:conflits', 'lu': True}, [['data-vue-conflits', 'conflits']])
        self.assertEqual(out['projetLigneConflits'], '')
        self.assertIn('Aucun conflit ouvert', out['projetConflits'])
        self.assertNotIn('pastille', out['ongletConflits'])

    def test_a_connector_without_conflicts_breaks_nothing(self):
        out = self.run_page(None, [['data-vue-conflits', 'conflits']])
        self.assertIn('pas encore lu', out['projetConflits'])
        out = self.run_page(None)
        self.assertEqual(out['projetLigneConflits'], '')
        self.assertFalse(out['projetPrincipalHidden'])


if __name__ == '__main__':
    unittest.main()
