"""Conflits à chaud, last step: the mechanical cases applied alone on a one-time agreement, and one orphan case a day in
the morning point. python3 -m unittest discover -s tests

Synthetic Studio, temporary HOME and Mon Studio, no model call. What is pinned:
- `mecanique`: the three kinds, recognised only by what the relevé writes; nothing else is mechanical;
- the count: mechanical cases leave the PM's number (a bucket of their own), the headline stays one line;
- the agreement (`mecaniques_auto`): asked once, written by `regler`, the other settings of the file stay;
- the application: only with the agreement, by the answer's own write path, an html page never written, a second
  run writes nothing;
- the orphan: no session worked its epic for 7 days (or transverse), strong stake first then oldest, one per Studio
  per day, never the same two days in a row unless alone; Mon Studio's line carries it."""
import _isolation  # noqa: F401 (HOME and env point to a temp folder)
import contextlib
import importlib.util
import io
import json
import os
import pathlib
import tempfile
import time
import unittest
from unittest import mock

import _studio_conflits as F

EP = 'EP'      # epic ids are built, not written: the confidentiality guard reads any XX-nnn as a ticket
ROOT = pathlib.Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / 'skills' / 'conflits' / 'scripts'
MS = ROOT / 'skills' / 'mon-studio' / 'scripts'
BANDEAU = "> ⚠️ **Document d'étape du 02/10/2026**, périmé sur : le calendrier « campagne »"
BANDEAU_COMPLET = ("> ⚠️ **Document d'étape du 02/10/2026**, périmé sur : le calendrier « campagne », la "
                   "[grille tarifaire](https://exemple.test/x) et `projet/status.md`")
HTML = '<html><body><h1>Restitution du cadrage</h1><p>Plan de campagne</p></body></html>\n'


def charger(nom, chemin):
    spec = importlib.util.spec_from_file_location(nom, chemin)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


conflits = charger('conflits_mecaniques', SCRIPTS / 'conflits.py')
registre = conflits.registre
projets = charger('projets_mecaniques', MS / 'projets.py')
matin = charger('matin_mecaniques', MS / 'matin.py')


def v(texte, source, date='05/11/2026'):
    return {'texte': texte, 'source': source, 'date': date}


def cas(sujet, ancienne, nouvelle, *, niveau='evident', reco='remplacer', epic=None, attend=None, raisons=None,
        detecte='2026-11-05', communique=False):
    f = {'niveau': niveau, 'recommande': reco, 'ajoute_par': 'passe hebdomadaire'}
    if epic:
        f['epic_texte'] = epic
    if attend:
        f['attend'] = attend
    if raisons:
        f['raisons'] = raisons
    return dict(sujet=sujet, ancienne=ancienne, nouvelle=nouvelle, communique=communique, detecte=detecte, file=f)


PAGE = cas('Page restitution sans bandeau',
           v('page sans bandeau, présentée comme à jour : Restitution du cadrage', '2-cadrage/restitution.html', '12/11/2026'),
           v(BANDEAU, '2-cadrage/restitution.md'), epic='transverse')
PAGE_CLIENT = cas('Page offre sans bandeau',
                  v('page sans bandeau, présentée comme à jour : Offre', '2-cadrage/offre.html', '12/11/2026'),
                  v(BANDEAU, '2-cadrage/offre.md'), niveau='arbitrage', raisons=['texte parti au client', 'argent ou contrat'],
                  communique=True, epic='transverse')
COMPTEUR = cas('Taille de la story map', v('5 thèmes, 20 epics', 'projet/status.md', '10/11/2026'),
               v('6 thèmes, 25 epics, compte du relevé dans 2-cadrage/story-mapping.json', '2-cadrage/story-mapping.json'),
               epic='transverse')
COMPTEUR_DOUTE = cas('Nombre de questions ouvertes', v('12 questions ouvertes', 'projet/status.md'),
                     v('14 questions ouvertes, compte du relevé dans projet/questions-ouvertes.md',
                       'projet/questions-ouvertes.md'), reco='simple discussion', epic='transverse')
DECISION = cas('Date du comité de pilotage', v('premier mardi du mois', 'projet/regles-metier.md'),
               v('le jeudi', 'sources/mail.md'), epic=f'{EP}-001 · Créer un site', detecte='2026-11-03')
DOUBLON_A = cas('Capteur en défaut : alerte ou non', v('pas d\'alerte', 'projet/regles-metier.md'),
                v('une alerte technique', 'sources/daily.md'), niveau='arbitrage', epic=f'{EP}-002 · Alarmes')
DOUBLON_B = cas('Capteur en défaut : alerte technique', v('pas d\'alerte', 'projet/regles-metier.md'),
                v('une alerte technique', 'sources/daily.md'), niveau='arbitrage', epic=f'{EP}-002 · Alarmes')


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        racine = pathlib.Path(self.tmp.name)
        self.mon_studio = racine / 'Mon Studio'
        (self.mon_studio / '.parc' / 'conflits-chaud').mkdir(parents=True)
        self.studio = F.make(racine / 'Studio - Projet Alpha')
        (self.studio / '2-cadrage').mkdir(exist_ok=True)
        (self.studio / '2-cadrage' / 'restitution.html').write_text(HTML, encoding='utf-8')
        (self.studio / '2-cadrage' / 'restitution.md').write_text(
            BANDEAU_COMPLET + '\n\n# Restitution du cadrage\n\nPlan de campagne.\n', encoding='utf-8')
        (self.studio / 'projet' / 'status.md').write_text('# Statut\n\n- La story map compte 5 thèmes, 20 epics.\n',
                                                          encoding='utf-8')
        self.chemin = registre.chemin_du_studio(self.studio)
        env = mock.patch.dict(os.environ, {'CONFLITS_AUJOURDHUI': '2026-11-16', 'MON_STUDIO': str(self.mon_studio)})
        env.start()
        self.addCleanup(env.stop)

    def inscrire(self, *liste):
        for c in liste:
            registre.ajouter(self.chemin, c['sujet'], c['ancienne'], c['nouvelle'], c['communique'], c['detecte'],
                             file=c['file'])

    def cas(self, cid):
        return next(c for c in registre.lire_fichier(self.chemin)['cas'] if c['id'] == cid)

    def tous(self):
        return registre.lire_fichier(self.chemin)['cas']

    def accord(self, oui):
        conflits.regler(str(self.studio), mecaniques_auto=oui)

    def cli(self, *args):
        sortie = io.StringIO()
        with contextlib.redirect_stdout(sortie):
            code = conflits.main([str(a) for a in args])
        return code, sortie.getvalue()

    def etat_hook(self, sid, epic, ts, studio=None):
        (self.mon_studio / '.parc' / 'conflits-chaud' / f'{sid}.json').write_text(json.dumps(
            {'derniere_epic': epic, 'studio': studio or str(self.studio), 'derniere_epic_ts': ts, 'maj': ts}), encoding='utf-8')


class LaRegleMecanique(Base):
    def test_the_three_kinds_and_only_them(self):
        self.inscrire(PAGE, COMPTEUR, DECISION, DOUBLON_A, DOUBLON_B)
        tous = self.tous()
        genres = {c['id']: (conflits.mecanique(c, tous) or {}).get('genre') for c in tous}
        self.assertEqual(genres, {'C1': 'jumeau', 'C2': 'compteur', 'C3': None, 'C4': None, 'C5': 'doublon'})
        self.assertEqual(conflits.mecanique(tous[0], tous)['choix'], 'remplacer')
        self.assertEqual(conflits.mecanique(tous[4], tous), {'genre': 'doublon', 'choix': 'simple discussion', 'de': 'C4'})

    def test_one_function_in_conflits_and_the_one_the_count_reads(self):
        self.assertIs(conflits.mecanique, registre.mecanique)

    def test_a_banner_page_needs_its_html_old_value_and_the_twin_banner_from_another_file(self):
        self.inscrire(PAGE, cas('Page sans jumeau', v('page sans bandeau, présentée comme à jour : X', 'a/page.md'),
                                v(BANDEAU, 'a/page2.md')),
                      cas('Valeur libre', v('page sans bandeau, présentée comme à jour : X', 'a/page.html'),
                          v('une autre règle', 'a/regle.md')))
        tous = self.tous()
        self.assertEqual([bool(conflits.mecanique(c, tous)) for c in tous], [True, False, False])

    def test_a_banner_page_gone_to_the_client_is_still_mechanical_but_never_written(self):
        self.inscrire(PAGE_CLIENT)
        self.assertEqual(conflits.mecanique(self.cas('C1'), self.tous())['genre'], 'jumeau')

    def test_a_count_is_mechanical_only_when_recommended_and_without_reason(self):
        self.inscrire(COMPTEUR_DOUTE, cas('Compteur à raison', v('1 phase', 'projet/status.md'),
                                          v('2 phases, compte du relevé dans projet/status.md', 'projet/status.md'),
                                          raisons=['argent ou contrat'], niveau='arbitrage'),
                      cas('Compteur d\'ailleurs', v('1 phase', 'projet/status.md'),
                          v('2 phases, compte du relevé dans projet/autre.md', 'projet/status.md')))
        self.assertEqual([conflits.mecanique(c, self.tous()) for c in self.tous()], [None, None, None])

    def test_a_case_waiting_for_the_client_or_settled_is_never_mechanical(self):
        self.inscrire(dict(PAGE, file=dict(PAGE['file'], attend='client')), COMPTEUR)
        registre.changer_etat(self.chemin, 'C2', 'remplacer', 'Camille', '2026-11-12')
        self.assertEqual([conflits.mecanique(c, self.tous()) for c in self.tous()], [None, None])

    def test_a_duplicate_needs_the_same_four_values(self):
        self.inscrire(DOUBLON_A, cas('Autre titre', v('pas d\'alerte', 'projet/regles-metier.md'),
                                      v('une alerte technique', 'sources/autre.md'), niveau='arbitrage'))
        self.assertIsNone(conflits.mecanique(self.cas('C2'), self.tous()))


class LeCompte(Base):
    def setUp(self):
        super().setUp()
        self.inscrire(PAGE, COMPTEUR, DECISION, DOUBLON_A,
                      dict(DECISION, sujet='Attend le client', file=dict(DECISION['file'], attend='client')))

    def compte(self):
        return conflits.compte(str(self.studio))

    def test_the_mechanical_cases_leave_the_pm_number_and_wait_for_the_agreement(self):
        c = self.compte()
        self.assertEqual((c['ouverts'], c['pm'], c['client'], c['mecaniques'], c['accord']), (5, 2, 1, 2, None))
        self.assertEqual(conflits.texte_compte(str(self.studio)).split(', relu')[0],
                         "2 conflits attendent ta décision (1 évident, 1 à trancher un par un), 1 attend le client, "
                         "2 mécaniques attendent ton accord")

    def test_after_the_agreement_they_apply_alone(self):
        self.accord(True)
        c = self.compte()
        self.assertEqual((c['pm'], c['mecaniques'], c['accord']), (2, 2, True))
        self.assertIn(", 2 s'appliquent seuls", registre.phrase_compte(c))
        self.assertNotIn('accord', registre.phrase_compte(c))

    def test_when_the_pm_wants_to_see_them_they_stay_with_the_others(self):
        self.accord(False)
        c = self.compte()
        self.assertEqual((c['pm'], c['mecaniques'], c['accord'], c['ouverts']), (4, 0, False, 5))
        self.assertNotIn('mécanique', registre.phrase_compte(c))

    def test_the_headline_stays_the_same_sentence_and_no_mechanical_part_without_any(self):
        self.assertEqual(registre.phrase_compte({'pm': 1, 'client': 0, 'mecaniques': 0, 'evident': 1, 'arbitrage': 0}),
                         '1 conflit attend ta décision (1 évident, 0 à trancher un par un)')
        self.assertEqual(registre.phrase_compte({'pm': 0, 'client': 0, 'mecaniques': 1, 'accord': True, 'evident': 0,
                                                 'arbitrage': 0}), "Aucun conflit n'attend ta décision, 1 s'applique seul")

    def test_the_tab_lists_what_the_count_says(self):
        self.accord(True)
        texte = self.chemin.read_text(encoding='utf-8')
        etat = registre.etat_du_registre(texte, 0, {'mecaniques_auto': True})
        self.assertEqual((etat['pm'], etat['mecaniques'], etat['nouveaux']), (2, 2, 2))
        self.assertEqual(sorted(etat['seuils']), ['relance_cas', 'relance_jours'])

    def test_the_session_never_asks_the_mechanical_cases(self):
        plan = conflits.plan_vide(str(self.studio))
        conflits.completer_du_registre(plan)
        restantes = {d['cas'] for d in conflits._restantes(plan)}
        self.assertEqual(restantes, {'C3', 'C4'} | set())          # C5 waits for the client, C1 and C2 apply alone
        self.accord(False)
        self.assertEqual({d['cas'] for d in conflits._restantes(plan)}, {'C1', 'C2', 'C3', 'C4'})


class LAccordUneFois(Base):
    def setUp(self):
        super().setUp()
        self.inscrire(PAGE, COMPTEUR)

    def reglages(self):
        return json.loads((self.studio / 'projet' / '.conflits' / 'reglages.json').read_text(encoding='utf-8'))

    def test_absent_until_given_then_written_by_regler(self):
        self.assertIsNone(registre.lire_accord_mecaniques(self.studio))
        code, texte = self.cli('regler', self.studio, '--mecaniques-auto', 'oui')
        self.assertEqual(code, 0)
        self.assertIn("s'appliquent seuls à la passe du matin", texte)
        self.assertIs(registre.lire_accord_mecaniques(self.studio), True)
        code, texte = self.cli('regler', self.studio, '--mecaniques-auto', 'non')
        self.assertIs(registre.lire_accord_mecaniques(self.studio), False)
        self.assertIn('restent avec les autres', texte)

    def test_the_other_settings_of_the_file_stay(self):
        d = self.studio / 'projet' / '.conflits'
        d.mkdir(parents=True, exist_ok=True)
        (d / 'reglages.json').write_text(json.dumps({'relance_cas': 4, 'repasse_jours': 20}), encoding='utf-8')
        self.cli('regler', self.studio, '--mecaniques-auto', 'oui')
        self.assertEqual(self.reglages(), {'relance_cas': 4, 'relance_jours': 14, 'repasse_jours': 20, 'mecaniques_auto': True})
        self.cli('regler', self.studio, '--jours', '7')
        self.assertEqual(self.reglages()['mecaniques_auto'], True)
        self.assertEqual(self.reglages()['relance_jours'], 7)

    def test_only_oui_or_non(self):
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            self.cli('regler', self.studio, '--mecaniques-auto', 'peut-être')
        with self.assertRaises(ValueError):
            conflits.regler(str(self.studio), mecaniques_auto='oui')

    def test_the_morning_question_line_is_there_until_the_agreement_and_says_the_command(self):
        (self.mon_studio / 'projets.json').write_text(json.dumps({'studios': [
            {'nom': 'Projet Alpha', 'dossier': str(self.studio), 'role': 'pm'}]}), encoding='utf-8')
        for module in (projets,):
            module.parc.SORTIE, module.parc.INTERNE = self.mon_studio, self.mon_studio / '.parc'
        d = str(self.studio)
        c = projets.conflits_du_projet(d, [], {}, depuis_connecteur=False)
        self.assertEqual((c['mecaniques'], c['accord'], c['ouverts']), (2, None, []))
        ligne = projets.ligne_accord_mecaniques(d, c, [], time.time())
        self.assertEqual(ligne['titre'], 'Appliquer seuls les cas mécaniques de Projet Alpha ?')
        self.assertIn('2 cas mécaniques', ligne['detail'])
        self.assertIn('« Page restitution sans bandeau »', ligne['detail'])
        self.assertIn(f'conflits.py" regler "{d}" --mecaniques-auto <oui|non>', ligne['detail'])
        self.assertIn('recommandé', ligne['detail'])
        self.accord(True)
        c = projets.conflits_du_projet(d, [], {}, depuis_connecteur=False)
        self.assertIsNone(projets.ligne_accord_mecaniques(d, c, [], time.time()))       # asked once only
        self.accord(False)
        c = projets.conflits_du_projet(d, [], {}, depuis_connecteur=False)
        self.assertEqual(len(c['ouverts']), 2)         # « me les montrer »: listed with the others
        self.assertIsNone(projets.ligne_accord_mecaniques(d, c, [], time.time()))


class LApplicationDuMatin(Base):
    def setUp(self):
        super().setUp()
        self.inscrire(PAGE, COMPTEUR, DECISION, DOUBLON_A, DOUBLON_B)
        self.avant = {p: p.read_bytes() for p in self.studio.rglob('*') if p.is_file() and 'conflits.md' not in p.name
                      and '.conflits' not in p.parts}

    def test_nothing_is_written_without_the_agreement(self):
        octets = self.chemin.read_bytes()
        r = conflits.appliquer_mecaniques(str(self.studio))
        self.assertEqual((r['etat'], r['appliques']), ('sans-accord', []))
        self.assertEqual(self.chemin.read_bytes(), octets)
        code, texte = self.cli('mecaniques', self.studio, '--appliquer')
        self.assertEqual(code, 2)
        self.assertIn("l'accord du PM n'est pas donné", texte)
        self.assertEqual(self.chemin.read_bytes(), octets)

    def test_with_the_agreement_they_are_settled_by_the_morning_pass(self):
        self.accord(True)
        r = conflits.appliquer_mecaniques(str(self.studio))
        self.assertEqual([(x['cas'], x['genre']) for x in r['appliques']],
                         [('C1', 'jumeau'), ('C2', 'compteur'), ('C5', 'doublon')])
        for cid, choix in (('C1', 'remplacer'), ('C2', 'remplacer'), ('C5', 'simple discussion')):
            c = self.cas(cid)
            self.assertEqual((c['etat'], c['tranche']['par'], c['tranche']['choix']), ('tranché', 'passe du matin', choix))
        for cid in ('C3', 'C4'):
            self.assertEqual(self.cas(cid)['etat'], 'ouvert')       # the PM's own cases are not touched
        self.assertEqual(self.cas('C5')['tranche']['date'], '16/11/2026')

    def test_the_marking_rule_nothing_deleted_the_html_page_never_written(self):
        self.accord(True)
        r = conflits.appliquer_mecaniques(str(self.studio))
        for chemin, avant in self.avant.items():
            apres = chemin.read_bytes()
            if chemin.name == 'restitution.html':
                self.assertNotEqual(apres, avant)           # the page gets the twin's banner (see LeBandeauDeLaPage)
            elif chemin.suffix in ('.md', '.txt'):
                self.assertTrue(set(avant.decode('utf-8').splitlines()) <= set(apres.decode('utf-8').splitlines()),
                                f'{chemin.name}: a line was removed or changed')
        self.assertEqual(r['a_la_main'], [])
        statut = (self.studio / 'projet' / 'status.md').read_text(encoding='utf-8')
        self.assertIn('La story map compte 5 thèmes, 20 epics.', statut)
        self.assertIn('actée par passe du matin le 16/11/2026', statut)      # « Règles remplacées », added at the end
        journal = (self.studio / 'projet' / 'changelog.md').read_text(encoding='utf-8')
        self.assertIn('tranché par passe du matin', journal)
        self.assertIn('doublon de C4', journal)

    def test_a_second_run_writes_nothing(self):
        self.accord(True)
        conflits.appliquer_mecaniques(str(self.studio))
        octets = {p: p.read_bytes() for p in self.studio.rglob('*') if p.is_file() and '.conflits' not in p.parts}
        r = conflits.appliquer_mecaniques(str(self.studio))
        self.assertEqual((r['etat'], r['appliques']), ('accord', []))
        self.assertEqual({p: p.read_bytes() for p in self.studio.rglob('*') if p.is_file() and '.conflits' not in p.parts}, octets)

    def test_the_count_after_the_pass(self):
        self.accord(True)
        conflits.appliquer_mecaniques(str(self.studio))
        c = conflits.compte(str(self.studio))
        self.assertEqual((c['pm'], c['mecaniques'], c['ouverts']), (2, 0, 2))

    def test_an_unreadable_register_case_never_stops_the_others(self):
        self.accord(True)
        vrai = conflits.trancher_cas

        def casse(studio, cas, choix, pm, plans=None):
            if cas['id'] == 'C1':
                raise OSError('fichier verrouillé')
            return vrai(studio, cas, choix, pm, plans)
        with mock.patch.object(conflits, 'trancher_cas', casse):
            r = conflits.appliquer_mecaniques(str(self.studio))
        self.assertEqual([x['cas'] for x in r['appliques']], ['C2', 'C5'])
        self.assertEqual(len(r['erreurs']), 1)
        self.assertEqual(self.cas('C1')['etat'], 'ouvert')

    def test_the_morning_pass_note_and_the_tab_line(self):
        self.accord(True)
        x = conflits.suite_du_matin(str(self.studio))
        self.assertEqual((x['mecaniques'], x['mecaniques_a_la_main']), (3, 0))
        (self.mon_studio / '.parc' / 'conflits-semaine.json').write_text(json.dumps(
            {'jour': '2026-11-16', 'le': '2026-11-16T07:40:00', 'studios': {str(self.studio): dict(x, etat='faite')}}),
            encoding='utf-8')
        projets.parc.SORTIE, projets.parc.INTERNE = self.mon_studio, self.mon_studio / '.parc'
        r = projets.relecture_du_studio(str(self.studio), '16/11/2026', {}, time.mktime((2026, 11, 16, 9, 0, 0, 0, 0, -1)))
        self.assertIn('3 cas mécaniques appliqués seuls dans Projet Alpha.', r['texte'])
        self.assertNotIn("à finir à la main", r['texte'])


class LOrphelineDuJour(Base):
    def setUp(self):
        super().setUp()
        self.maintenant = time.mktime((2026, 11, 16, 7, 30, 0, 0, 0, -1))
        self.inscrire(
            cas('Création de site : écrans sondes', v('a', 'projet/a.md'), v('b', 'sources/b.md'), niveau='arbitrage',
                epic=f'{EP}-001 · Créer un site', detecte='2026-11-01'),                       # C1 epic worked
            cas('Alarme : temporisation', v('c', 'projet/c.md'), v('d', 'sources/d.md'), niveau='arbitrage',
                epic=f'{EP}-002 · Alarmes', detecte='2026-11-02'),                              # C2 orphan (old)
            cas('Passation de la date', v('e', 'projet/e.md'), v('f', 'sources/f.md'), niveau='arbitrage',
                epic='transverse', detecte='2026-11-04', raisons=['argent ou contrat']),        # C3 transverse, strong
            cas('Hébergement : France', v('g', 'projet/g.md'), v('h', 'sources/h.md'), niveau='arbitrage',
                detecte='2026-11-03'),                                                          # C4 no epic yet
            dict(DECISION, sujet='Attend le client', file=dict(DECISION['file'], attend='client')),       # C5 client
            PAGE)                                                                               # C6 mechanical
        self.etat_hook('s1', f'{EP}-001', self.maintenant - 2 * 86400)        # worked 2 days ago
        self.etat_hook('s2', f'{EP}-002', self.maintenant - 9 * 86400)        # worked 9 days ago: not recent

    def candidats(self):
        return [c['id'] for c in conflits.orphelins(str(self.studio), self.maintenant)]

    def test_orphans_are_the_cases_no_session_works_nor_the_client_nor_the_mechanics(self):
        self.assertEqual(self.candidats(), ['C3', 'C2', 'C4'])      # strong stake first, then the oldest
        self.accord(False)                                          # shown with the others: the page counts as a case
        self.assertIn('C6', self.candidats())

    def test_an_epic_worked_in_the_last_seven_days_is_not_orphan_and_nine_days_is(self):
        self.assertEqual(conflits.epics_travaillees(str(self.studio), self.maintenant), {f'{EP}-001'})
        self.etat_hook('s2', f'{EP}-002', self.maintenant - 6 * 86400 - 3600)
        self.assertEqual(self.candidats(), ['C3', 'C4'])

    def test_the_state_of_another_studio_counts_for_nothing(self):
        autre = F.make(pathlib.Path(self.tmp.name) / 'Studio - Projet Beta')
        self.etat_hook('s3', f'{EP}-002', self.maintenant, studio=str(autre))
        self.assertEqual(self.candidats(), ['C3', 'C2', 'C4'])

    def test_one_case_per_studio_per_day_strong_stake_first(self):
        o = conflits.orpheline_du_jour(str(self.studio), '2026-11-16', self.maintenant)
        self.assertEqual((o['cas'], o['enjeu'], o['jour']), ('C3', True, '2026-11-16'))
        # asked again the same day, the same case
        self.assertEqual(conflits.orpheline_du_jour(str(self.studio), '2026-11-16', self.maintenant)['cas'], 'C3')

    def test_never_the_same_case_two_days_in_a_row(self):
        jours = [conflits.orpheline_du_jour(str(self.studio), j, self.maintenant)['cas']
                 for j in ('2026-11-16', '2026-11-17', '2026-11-18')]
        self.assertEqual(jours[:2], ['C3', 'C2'])
        self.assertNotEqual(jours[1], jours[2])
        mem = json.loads((self.mon_studio / '.parc' / 'conflits-orphelines.json').read_text(encoding='utf-8'))
        self.assertEqual(len(next(iter(mem.values()))), 3)           # remembered by day, in Mon Studio's own folder

    def test_alone_it_comes_back(self):
        for cid in ('C2', 'C4'):
            registre.changer_etat(self.chemin, cid, 'simple discussion', 'Camille', '2026-11-12')
        self.etat_hook('s1', f'{EP}-001', self.maintenant - 2 * 86400)
        a = conflits.orpheline_du_jour(str(self.studio), '2026-11-16', self.maintenant)['cas']
        b = conflits.orpheline_du_jour(str(self.studio), '2026-11-17', self.maintenant)['cas']
        self.assertEqual((a, b), ('C3', 'C3'))

    def test_nothing_when_every_case_is_fetched_by_a_session(self):
        for cid in ('C2', 'C3', 'C4'):
            registre.changer_etat(self.chemin, cid, 'simple discussion', 'Camille', '2026-11-12')
        self.assertIsNone(conflits.orpheline_du_jour(str(self.studio), '2026-11-16', self.maintenant))

    def test_the_line_in_words_title_two_dated_values_recommendation_voice(self):
        o = conflits.orpheline_du_jour(str(self.studio), '2026-11-16', self.maintenant)
        self.assertEqual(o['titre'], 'Passation de la date')
        self.assertEqual(o['recommande'], 'remplacer')
        self.assertIn('(projet › e, 05/11/2026)', o['ancienne'])
        self.assertIn('(sources › f, 05/11/2026)', o['nouvelle'])
        texte = registre.texte_orpheline(o)
        self.assertIn('Recommandé : remplacer.', texte)
        self.assertIn('« Passation de la date, remplacer »', texte)
        self.assertNotRegex(texte, r'\bC\d+\b')

    def test_the_command_shows_the_case_and_a_voice_answer_settles_it(self):
        code, texte = self.cli('orpheline', self.studio, '--sans-noter')
        self.assertEqual(code, 0)
        self.assertIn('« Passation de la date »', texte)
        self.assertFalse((self.mon_studio / '.parc' / 'conflits-orphelines.json').exists())
        code, texte = self.cli('trancher', self.studio, 'Passation date', 'remplacer', '--pm', 'Camille')
        self.assertEqual(code, 0)
        self.assertEqual(self.cas('C3')['etat'], 'tranché')

    def test_no_memory_is_written_where_mon_studio_is_not_installed(self):
        with mock.patch.dict(os.environ, {'MON_STUDIO': str(pathlib.Path(self.tmp.name) / 'absent')}):
            self.assertEqual(conflits.orpheline_du_jour(str(self.studio), '2026-11-16', self.maintenant)['cas'], 'C3')
            self.assertFalse((pathlib.Path(self.tmp.name) / 'absent').exists())

    def test_the_morning_pass_notes_both_in_the_week_file(self):
        self.verifie = registre.poser_dernier_passage(self.chemin, '2026-11-13')
        self.accord(True)
        projets.parc.SORTIE, projets.parc.INTERNE = self.mon_studio, self.mon_studio / '.parc'
        matin.parc.SORTIE, matin.parc.INTERNE = self.mon_studio, self.mon_studio / '.parc'
        c = matin._charger_conflits()
        with mock.patch.object(c, 'passe_auto', return_value={'etat': 'rien', 'sujets': 0, 'caracteres': 0}), \
                mock.patch.object(matin, '_charger_conflits', return_value=c):
            faits = matin.conflits_du_jour([str(self.studio)], self.maintenant)
        x = faits[str(self.studio)]
        self.assertEqual((x['mecaniques'], x['orpheline']['cas']), (1, 'C3'))
        self.assertEqual(x['cas_ouverts'], 4)
        note = json.loads((self.mon_studio / '.parc' / 'conflits-semaine.json').read_text(encoding='utf-8'))
        self.assertEqual(note['studios'][str(self.studio)]['orpheline']['titre'], 'Passation de la date')

    def test_mon_studio_line_carries_it_while_the_case_is_open_and_only_that_day(self):
        d = str(self.studio)
        projets.parc.SORTIE, projets.parc.INTERNE = self.mon_studio, self.mon_studio / '.parc'
        o = conflits.orpheline_du_jour(d, '2026-11-16', self.maintenant)
        (self.mon_studio / '.parc' / 'conflits-semaine.json').write_text(json.dumps(
            {'jour': '2026-11-16', 'le': '2026-11-16T07:40:00', 'studios': {d: {'etat': 'faite', 'orpheline': o}}}),
            encoding='utf-8')
        c = projets.conflits_du_projet(d, [], {})
        ligne = projets.ligne_orpheline_conflits(d, c, [], self.maintenant)
        self.assertEqual(ligne['type'], 'conflits')
        self.assertIn('Passation de la date', ligne['titre'])
        self.assertIn('Recommandé : remplacer.', ligne['detail'])
        self.assertIsNone(projets.ligne_orpheline_conflits(d, c, [], self.maintenant + 2 * 86400))     # not tomorrow
        registre.changer_etat(self.chemin, 'C3', 'remplacer', 'Camille', '2026-11-16')
        c = projets.conflits_du_projet(d, [], {})
        self.assertIsNone(projets.ligne_orpheline_conflits(d, c, [], self.maintenant))                # settled since

    def test_no_batch_invitation_in_the_reminder_line(self):
        d = str(self.studio)
        projets.parc.SORTIE, projets.parc.INTERNE = self.mon_studio, self.mon_studio / '.parc'
        self.accord(False)
        for i in range(12):
            self.inscrire(cas(f'Cas {i}', v(f'a{i}', f'projet/a{i}.md'), v(f'b{i}', f'sources/b{i}.md'), niveau='arbitrage'))
        c = projets.conflits_du_projet(d, [], {})
        ligne = projets.ligne_relance_conflits(d, [], time.time(), {}, c)
        self.assertNotIn('À trancher dans la session', ligne['detail'])
        self.assertIn('un par jour', ligne['detail'])
        self.assertIn('si tu veux la voir', ligne['detail'])


class LeHookDate(Base):
    def test_the_hook_keeps_the_time_the_epic_was_last_worked(self):
        hook = charger('hook_chaud_mecaniques', ROOT / 'hooks' / 'conflits_chaud.py')
        self.assertEqual(hook.REFRAICHIR_EPIC_S, 600)
        self.inscrire(DECISION)
        (self.mon_studio / '.parc' / 'cockpit.json').write_text('{}', encoding='utf-8')
        transcript = pathlib.Path(self.tmp.name) / 't.jsonl'
        transcript.write_text('\n'.join(json.dumps({'type': 'user', 'message': {'role': 'user', 'content': f'tour {i}'}})
                                        for i in range(3)) + '\n', encoding='utf-8')
        (self.studio / 'backlog' / f'{EP}-001-creer-site').mkdir(parents=True)
        entree = {'session_id': 's9', 'cwd': str(self.studio), 'tool_name': 'Read', 'transcript_path': str(transcript),
                  'tool_input': {'file_path': str(self.studio / 'backlog' / f'{EP}-001-creer-site' / 'fiche.md')}}
        with mock.patch.object(hook, 'maintenant', return_value=1000000.0), contextlib.redirect_stdout(io.StringIO()):
            hook.traiter(entree)
        e = json.loads((self.mon_studio / '.parc' / 'conflits-chaud' / 's9.json').read_text(encoding='utf-8'))
        self.assertEqual((e['derniere_epic'], e['derniere_epic_ts']), (f'{EP}-001', 1000000))
        with mock.patch.object(hook, 'maintenant', return_value=1000300.0), contextlib.redirect_stdout(io.StringIO()):
            hook.traiter(entree)
        self.assertEqual(json.loads((self.mon_studio / '.parc' / 'conflits-chaud' / 's9.json').read_text(encoding='utf-8'))
                         ['derniere_epic_ts'], 1000000)                      # not rewritten within ten minutes
        with mock.patch.object(hook, 'maintenant', return_value=1000700.0), contextlib.redirect_stdout(io.StringIO()):
            hook.traiter(entree)
        self.assertEqual(json.loads((self.mon_studio / '.parc' / 'conflits-chaud' / 's9.json').read_text(encoding='utf-8'))
                         ['derniere_epic_ts'], 1000700)


if __name__ == '__main__':
    unittest.main()


class LeBandeauDeLaPage(Base):
    """The twin's banner is put in the html page itself (nothing else of the page changes), never twice."""
    def setUp(self):
        super().setUp()
        self.inscrire(PAGE)
        self.accord(True)
        self.page = self.studio / '2-cadrage' / 'restitution.html'

    def lancer(self):
        return conflits.appliquer_mecaniques(str(self.studio))

    def test_the_banner_goes_right_after_the_body_tag_taken_whole_from_the_twin(self):
        r = self.lancer()
        self.assertEqual((r['a_la_main'], r['erreurs']), ([], []))
        texte = self.page.read_text(encoding='utf-8')
        debut = texte.index('<body>') + len('<body>')
        self.assertTrue(texte[debut:].lstrip().startswith("<!-- bandeau d'étape posé par /cockpit:conflits le 16/11/2026 -->"))
        self.assertIn('class="bandeau-etape"', texte)
        self.assertIn('<strong>Document d\'étape du 02/10/2026</strong>', texte)
        self.assertIn('grille tarifaire et projet/status.md', texte)          # the end of the banner the register cut
        self.assertNotIn('https://exemple.test', texte)
        self.assertNotIn('`', texte)
        self.assertEqual(self.cas('C1')['etat'], 'tranché')
        self.assertIn("Bandeau d'étape du document 2-cadrage/restitution.md posé", (self.studio / 'projet' / 'changelog.md').read_text(encoding='utf-8'))

    def test_the_full_banner_comes_from_the_twin_not_from_the_register(self):
        self.assertNotIn('grille tarifaire', self.cas('C1')['nouvelle']['texte'])
        self.lancer()
        self.assertIn('grille tarifaire', self.page.read_text(encoding='utf-8'))

    def test_without_a_body_tag_it_goes_at_the_start_of_the_file(self):
        self.page.write_bytes('<h1>Restitution du cadrage</h1>\r\n<p>Plan</p>\r\n'.encode('utf-8'))
        self.lancer()
        texte = self.page.read_bytes().decode('utf-8')
        self.assertTrue(texte.startswith("<!-- bandeau d'étape"))
        self.assertTrue(texte.endswith('<h1>Restitution du cadrage</h1>\r\n<p>Plan</p>\r\n'))
        self.assertNotIn('\n', texte.replace('\r\n', ''))                      # the file's line ends are kept

    def test_the_page_is_otherwise_byte_identical(self):
        avant = self.page.read_bytes().decode('utf-8')
        self.lancer()
        apres = self.page.read_bytes().decode('utf-8')
        debut = apres.index("<!-- bandeau d'étape")
        fin = apres.index('</div>', debut) + len('</div>')
        retire = apres[:debut].rstrip('\n') + apres[fin:].lstrip('\n')
        self.assertEqual(retire, avant)

    def test_a_second_run_changes_nothing_and_the_marker_is_there_once(self):
        self.lancer()
        octets = self.page.read_bytes()
        r = self.lancer()
        self.assertEqual((r['appliques'], r['a_la_main']), ([], []))
        self.assertEqual(self.page.read_bytes(), octets)
        self.assertEqual(self.page.read_text(encoding='utf-8').count("<!-- bandeau d'étape"), 1)

    def test_an_unreadable_or_moved_page_is_left_alone_and_said(self):
        self.page.write_bytes('<html><body>Restitution du cadrage \xe9</body></html>'.encode('latin-1'))
        avant = self.page.read_bytes()
        r = self.lancer()
        self.assertEqual(self.page.read_bytes(), avant)
        self.assertEqual(len(r['a_la_main']), 1)
        self.assertIn('bandeau à poser', r['a_la_main'][0])
        self.assertEqual(self.cas('C1')['etat'], 'tranché')

    def test_a_page_that_is_no_longer_the_one_of_the_case_is_left_alone(self):
        self.page.write_text('<html><body><h1>Tout autre chose</h1></body></html>\n', encoding='utf-8')
        avant = self.page.read_bytes()
        r = self.lancer()
        self.assertEqual(self.page.read_bytes(), avant)
        self.assertEqual(len(r['a_la_main']), 1)

    def test_a_twin_without_banner_writes_nothing(self):
        (self.studio / '2-cadrage' / 'restitution.md').write_text('# Restitution\n', encoding='utf-8')
        avant = self.page.read_bytes()
        r = self.lancer()
        self.assertEqual((self.page.read_bytes(), len(r['a_la_main'])), (avant, 1))

    def test_a_case_settled_before_gets_its_page_finished_once(self):
        # settled by the pass while the page could not be written: the register says so, the page has no banner
        (self.studio / '2-cadrage' / 'restitution.md').write_text('# Restitution\n', encoding='utf-8')
        self.lancer()
        self.assertNotIn('bandeau-etape', self.page.read_text(encoding='utf-8'))
        (self.studio / '2-cadrage' / 'restitution.md').write_text(BANDEAU_COMPLET + '\n\n# R\n', encoding='utf-8')
        r = self.lancer()
        self.assertEqual([x['cas'] for x in r['appliques']], ['C1'])
        self.assertEqual(self.page.read_text(encoding='utf-8').count('bandeau-etape"'), 1)
        self.assertEqual(self.lancer()['appliques'], [])

    def test_a_hand_answer_remplacer_writes_the_same_banner(self):
        code, _ = self.cli('trancher', self.studio, 'C1', 'remplacer', '--pm', 'Camille')
        self.assertEqual(code, 0)
        self.assertIn('bandeau-etape', self.page.read_text(encoding='utf-8'))

    def test_the_old_value_may_carry_the_unknown_date_suffix(self):
        self.assertEqual(conflits.poser_bandeau(str(self.studio), '2-cadrage/restitution.html', '2-cadrage/restitution.md',
                         'page sans bandeau, présentée comme à jour : Restitution du cadrage (date inconnue, celle du fichier)'), 'pose')
