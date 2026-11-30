"""A plan of another Studio is never applied (2026-11-28):
python3 -m unittest discover -s tests -p test_conflits_plan_d_un_autre_studio.py

A trial run on a copy of a client Studio loaded a plan copied from the real Studio (`projet/.conflits/`), whose
`studio` field still named the real one: the script wrote into the real Studio (register cases settled, markings in
fifty documents). Every command that writes from a plan now refuses a plan whose `studio` is not the Studio it works on
(the Studio named on the command line, else the Studio holding the plan file), before any write: nothing is written,
neither in the real Studio nor in the copy. The same folder written otherwise (accents NFD or NFC, case) is the same
Studio. A plan kept outside any Studio writes only with --studio. `trancher` and `rouvrir` set a plan of another Studio
aside (one line on stderr) and decide on the Studio's own register. Synthetic Studios (tests/_studio_conflits.py),
temporary HOME."""
import _isolation  # noqa: F401 (HOME and env point to a temp folder)
import contextlib
import hashlib
import io
import json
import os
import pathlib
import shutil
import tempfile
import unittest
import unicodedata
import unittest.mock

import _studio_conflits as F
from test_conflits_parcours import JUGEMENTS, conflits, registre


def empreintes(dossier):
    """Every file's sha256 (and its mtime), by relative path, hidden plan folder included."""
    out = {}
    for racine, _, fichiers in os.walk(dossier):
        for f in fichiers:
            p = os.path.join(racine, f)
            with open(p, 'rb') as h:
                out[os.path.relpath(p, dossier)] = (hashlib.sha256(h.read()).hexdigest(), os.stat(p).st_mtime_ns)
    return out


class PlanDUnAutreStudio(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        env = unittest.mock.patch.dict(os.environ, {'CONFLITS_AUJOURDHUI': '2026-11-10'})
        env.start()
        self.addCleanup(env.stop)
        base = pathlib.Path(os.path.realpath(self.tmp.name))
        # The real Studio: a judged preview written (one open case, C1), its plan kept next to the register.
        self.reel = F.make(base / 'Studio - Projet Alpha')
        plan = conflits.releve(self.reel)
        self.assertEqual(conflits.juger(plan, JUGEMENTS), [])
        conflits.ecrire(plan, 'Camille')
        self.plan_reel = conflits.chemin_plan_defaut(self.reel)
        conflits.sauver_plan(self.plan_reel, plan)
        conflits.sauver_plan(conflits.chemin_conflits(self.reel) / 'registre.json', conflits.plan_vide(self.reel))
        self.assertEqual([c['etat'] for c in registre.lire_fichier(registre.chemin_du_studio(self.reel))['cas']],
                         ['ouvert'])
        # Its copy, for a trial run: the plans copied with it still name the real Studio.
        self.copie = base / 'Copie - Projet Alpha'
        shutil.copytree(self.reel, self.copie)
        self.plan_copie = self.copie / self.plan_reel.relative_to(self.reel)
        self.assertEqual(json.loads(self.plan_copie.read_text(encoding='utf-8'))['studio'], str(self.reel))
        self.avant = (empreintes(self.reel), empreintes(self.copie))

    def run_cli(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = conflits.main([str(a) for a in args])
        return code, out.getvalue(), err.getvalue()

    def assert_rien_ecrit(self):
        self.assertEqual(empreintes(self.reel), self.avant[0], 'le vrai Studio a changé')
        self.assertEqual(empreintes(self.copie), self.avant[1], 'la copie a changé')

    def assert_refuse(self, *args):
        code, out, err = self.run_cli(*args)
        self.assertEqual(code, 2, (args, out, err))
        self.assertIn("Refusé, rien n'est écrit", err)
        self.assertIn(str(self.reel), err)
        self.assert_rien_ecrit()

    def test_answers_on_the_copy_are_refused_and_nothing_is_written_anywhere(self):
        reponses = json.dumps([{'cas': 'C1', 'choix': 'remplacer'}])
        self.assert_refuse('repondre', self.plan_copie, '--pm', 'Camille', '--reponses', reponses)

    def test_every_command_that_writes_from_a_plan_refuses_the_copied_plan(self):
        registre_copie = conflits.chemin_conflits(self.copie) / 'registre.json'
        for args in (('ecrire', self.plan_copie, '--pm', 'Camille'),
                     ('ecrire', self.plan_copie, '--pm', 'Camille', '--decisions-seules'),
                     ('formulaires', self.plan_copie, '--studio', self.copie),
                     ('formulaires', registre_copie, '--studio', self.copie),
                     ('evidents', self.plan_copie, '--studio', self.copie),
                     ('valider', registre_copie, '--studio', self.copie, '--pm', 'Camille'),
                     ('juger', self.plan_copie),
                     ('juger-lots', self.plan_copie),
                     ('cloturer', self.plan_copie),
                     ('ecrire', self.plan_copie, '--pm', 'Camille', '--studio', self.copie),
                     ('repondre', self.plan_copie, '--pm', 'Camille', '--reponses', '[]', '--studio', self.copie),
                     ('apercu', self.plan_copie),
                     ('lot', self.plan_copie, '1')):
            with self.subTest(args=args[0]):
                self.assert_refuse(*args)

    def test_a_plan_kept_outside_is_checked_against_the_studio_named(self):
        dehors = pathlib.Path(os.path.realpath(self.tmp.name)) / 'plan.json'
        shutil.copy(self.plan_reel, dehors)
        self.avant = (empreintes(self.reel), empreintes(self.copie))
        self.assert_refuse('formulaires', dehors, '--studio', self.copie)
        self.assert_refuse('evidents', dehors, '--studio', self.copie)

    def test_a_plan_kept_outside_writes_only_with_the_studio_named(self):
        dehors = pathlib.Path(os.path.realpath(self.tmp.name)) / 'ailleurs' / 'plan.json'
        dehors.parent.mkdir()
        shutil.copy(self.plan_reel, dehors)
        self.avant = (empreintes(self.reel), empreintes(self.copie))
        reponses = json.dumps([{'cas': 'C1', 'choix': 'Garder tel quel'}])
        for args in (('ecrire', dehors, '--pm', 'Camille'),
                     ('repondre', dehors, '--pm', 'Camille', '--reponses', reponses),
                     ('juger', dehors), ('juger-lots', dehors), ('cloturer', dehors)):
            with self.subTest(args=args[0]):
                code, out, err = self.run_cli(*args)
                self.assertEqual(code, 2, (args, out, err))
                self.assertIn("plan hors d'un Studio", err)
                self.assertIn('donne --studio <Studio>', err)
                self.assert_rien_ecrit()
        plan_avant = dehors.read_bytes()
        self.assertEqual(self.run_cli('apercu', dehors)[0], 0)          # a read stays open
        self.assertEqual(dehors.read_bytes(), plan_avant)
        code, out, err = self.run_cli('repondre', dehors, '--pm', 'Camille', '--reponses', reponses, '--studio', self.reel)
        self.assertEqual((code, err), (0, ''), out)
        self.assertEqual(registre.lire_fichier(registre.chemin_du_studio(self.reel))['cas'][0]['etat'], 'tranché')
        self.assertEqual(empreintes(self.copie), self.avant[1])

    def test_the_same_studio_written_otherwise_is_accepted(self):
        accents = pathlib.Path(os.path.realpath(self.tmp.name)) / 'Drive partagés' / 'Studio - Équipe Bêta'
        accents.parent.mkdir()
        F.make(accents)
        plan = conflits.plan_vide(accents)
        chemin = conflits.chemin_conflits(accents) / 'registre.json'
        for forme in ('NFD', 'NFC'):
            with self.subTest(forme=forme):
                conflits.sauver_plan(chemin, dict(plan, studio=unicodedata.normalize(forme, str(accents))))
                self.assertTrue(conflits.charger_plan(chemin, unicodedata.normalize('NFD', str(accents))))
                self.assertTrue(conflits.charger_plan(chemin, unicodedata.normalize('NFC', str(accents))))
        conflits.sauver_plan(chemin, dict(plan, studio=str(accents).upper()))
        self.assertTrue(conflits.charger_plan(chemin, str(accents).lower()))
        self.assertTrue(conflits.meme_dossier(str(accents) + '-absent', (str(accents) + '-ABSENT')))
        conflits.sauver_plan(chemin, dict(plan, studio=str(self.reel)))
        with self.assertRaises(conflits.PlanDUnAutreStudio):
            conflits.charger_plan(chemin)
        self.assertFalse(conflits.meme_dossier(self.reel, self.copie))

    def test_a_stale_plan_of_another_studio_never_blocks_a_decision(self):
        # The copy's register holds C1; its two plans name the real Studio (a moved Studio, another machine's path).
        etrangers = {p: p.read_bytes() for p in conflits.chemin_conflits(self.copie).glob('*.json')}
        code, out, err = self.run_cli('trancher', self.copie, 'C1', 'Garder tel quel', '--pm', 'Camille')
        self.assertEqual(code, 0, (out, err))
        self.assertEqual(err.count("Plan écarté, rien n'y est écrit"), 2, err)
        self.assertEqual(registre.lire_fichier(registre.chemin_du_studio(self.copie))['cas'][0]['etat'], 'tranché')
        code, out, err = self.run_cli('rouvrir', self.copie, 'C1')
        self.assertEqual(code, 0, (out, err))
        self.assertIn("Plan écarté", err)
        self.assertEqual(registre.lire_fichier(registre.chemin_du_studio(self.copie))['cas'][0]['etat'], 'ouvert')
        for p, octets in etrangers.items():
            self.assertEqual(p.read_bytes(), octets, p)
        self.assertEqual(empreintes(self.reel), self.avant[0])

    def test_function_level_paths_refuse_before_any_write(self):
        with self.assertRaises(conflits.PlanDUnAutreStudio):
            conflits.charger_plan(self.plan_copie)
        with self.assertRaises(conflits.PlanDUnAutreStudio):
            conflits.charger_plan(self.plan_reel, self.copie)
        with self.assertRaises(conflits.PlanDUnAutreStudio):
            conflits.juger_le_plan(str(self.plan_copie))
        with self.assertRaises(conflits.PlanDUnAutreStudio):
            conflits.cloturer(str(self.plan_copie), [])
        plan_reel = conflits.charger_plan(self.plan_reel)
        with self.assertRaises(conflits.PlanDUnAutreStudio):
            conflits.ouvrir_passe(self.copie, dict(plan_reel, depuis='2026-11-01'))
        with self.assertRaises(conflits.PlanDUnAutreStudio):
            conflits.verifier_plan(plan_reel, self.copie)
        self.assert_rien_ecrit()
        # What only reads skips the plan of another Studio, without failing, and says so in one line.
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            self.assertEqual(conflits.attente(self.copie)['marquages_en_attente'], [])
        self.assertIn("Plan écarté, rien n'y est écrit", err.getvalue())
        self.assertEqual(empreintes(self.reel), self.avant[0])

    def test_the_real_studio_s_own_plan_still_works(self):
        self.assertEqual(conflits.charger_plan(self.plan_reel, self.reel)['studio'], str(self.reel))
        code, out, err = self.run_cli('repondre', self.plan_reel, '--pm', 'Camille',
                                      '--reponses', json.dumps([{'cas': 'C1', 'choix': 'Garder tel quel'}]))
        self.assertEqual((code, err), (0, ''), out)
        self.assertEqual(out.strip(), '1 faites, 0 restent.')
        self.assertEqual(registre.lire_fichier(registre.chemin_du_studio(self.reel))['cas'][0]['etat'], 'tranché')
        self.assertEqual(empreintes(self.copie), self.avant[1])

    def test_the_copy_works_once_its_own_plan_is_made(self):
        # The register's cases alone, from a plan built for the copy: written in the copy, never in the real Studio.
        os.unlink(self.plan_copie)
        os.unlink(conflits.chemin_conflits(self.copie) / 'registre.json')
        code, out, err = self.run_cli('trancher', self.copie, 'C1', 'Garder tel quel', '--pm', 'Camille')
        self.assertEqual((code, err), (0, ''), out)
        self.assertEqual(registre.lire_fichier(registre.chemin_du_studio(self.copie))['cas'][0]['etat'], 'tranché')
        self.assertEqual(empreintes(self.reel), self.avant[0])


if __name__ == '__main__':
    unittest.main()
