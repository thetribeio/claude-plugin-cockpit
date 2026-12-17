"""« Épingler cette page projet » in the project view: python3 -m unittest discover -s tests

The page publishes nothing: the button copies « épingle-moi le projet <nom> » for the PM to paste in a session. It is
there only in the view opened from Mon Studio, while the project has no page of its own (the connector's tool `projet`
says it in `page_epinglee`, read in cockpit.json `pages_projet`). Synthetic data."""
import _isolation  # noqa: F401 (HOME and env point to a temp folder)
import importlib.util
import json
import pathlib
import shutil
import subprocess
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / 'skills' / 'mon-studio' / 'scripts'
PAGE = ROOT / 'skills' / 'mon-studio' / 'assets' / 'page-servie.html'
RUNNER = ROOT / 'tests' / 'tester-epinglee.js'
A = '/studios/Client-A/projet'
TEXTE = 'épingle-moi le projet Client-A'


@unittest.skipUnless(shutil.which('node'), 'node absent : la page épinglée n\'est pas essayée')
class Page(unittest.TestCase):
    def run_page(self, payload):
        with tempfile.TemporaryDirectory() as d:
            data = pathlib.Path(d) / 'payload.json'
            data.write_text(json.dumps(payload, ensure_ascii=False))
            r = subprocess.run([shutil.which('node'), str(RUNNER), str(PAGE), str(data)], capture_output=True, text=True,
                               timeout=60, stdin=subprocess.DEVNULL)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        return json.loads(r.stdout)

    def payload(self, epinglee, **more):
        vue = {'dossier': A, 'nom': 'Client-A', 'genere': 0, 'questions': [], 'anciennes': [], 'sujets': [], 'tiers': [],
               'journal': []}
        if epinglee is not None:
            vue['page_epinglee'] = epinglee
        return dict({'lignes': [], 'projets': [{'studio': 'projet', 'dossier': A, 'nom': 'Client-A'}], 'projet': vue,
                     'cliquer': [['data-projet', A]]}, **more)

    def test_button_in_the_view_of_a_project_without_page(self):
        out = self.run_page(self.payload(False))
        self.assertIn('Épingler cette page projet', out['projetEpingler'])
        self.assertIn('data-copier="' + TEXTE + '"', out['projetEpingler'])
        self.assertNotIn('hook', out['projetEpingler'].lower())

    def test_click_copies_the_exact_request_and_says_what_to_do(self):
        out = self.run_page(self.payload(False, cliquer=[['data-projet', A], ['data-epingler', '1']],
                                         attributs={'data-copier': TEXTE, 'data-apres': 'Colle-le dans une session.'}))
        self.assertIn(['ouvrir', {'copier': TEXTE}], out['appels'])
        self.assertFalse(out['noticeCopieHidden'])
        self.assertIn('Colle-le dans une session', out['noticeCopie'])

    def test_no_button_when_the_project_has_its_page(self):
        self.assertEqual(self.run_page(self.payload(True))['projetEpingler'], '')

    def test_no_button_when_the_state_is_unknown(self):
        self.assertEqual(self.run_page(self.payload(None))['projetEpingler'], '')

    def test_no_button_in_a_pinned_project_page(self):
        out = self.run_page(self.payload(False, projetFixe=A, cliquer=[]))
        self.assertEqual(out['projetEpingler'], '')

    def test_no_button_on_all_projects(self):
        out = self.run_page(self.payload(False, cliquer=[['data-projet', A], ['data-tous', '1']]))
        self.assertEqual(out['projetEpingler'], '')


class Connector(unittest.TestCase):
    def setUp(self):
        spec = importlib.util.spec_from_file_location('mcp_mon_studio_pin', SCRIPTS / 'mcp_mon_studio.py')
        self.mcp = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.mcp)
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.old = self.mcp.parc.INTERNE
        self.mcp.parc.INTERNE = pathlib.Path(self.tmp.name)
        self.addCleanup(setattr, self.mcp.parc, 'INTERNE', self.old)

    def ecrire(self, contenu):
        (pathlib.Path(self.tmp.name) / 'cockpit.json').write_text(json.dumps(contenu, ensure_ascii=False))

    def test_reads_pages_projet_of_cockpit_json(self):
        f = self.mcp.page_projet_epinglee
        self.assertFalse(f(A))                                  # no cockpit.json
        self.ecrire({'pages_projet': {}})
        self.assertFalse(f(A))
        self.ecrire({'pages_projet': {A: 'https://exemple/page'}})
        self.assertTrue(f(A))
        self.assertFalse(f('/studios/Client-B/projet'))

    def test_folders_compared_composed(self):
        self.ecrire({'pages_projet': {'/Drive partagés/C/projet': 'adresse'}})   # decomposed é
        self.assertTrue(self.mcp.page_projet_epinglee('/Drive partagés/C/projet'))   # composed é

    def test_the_request_is_copied_without_a_session_to_open(self):
        # The page's clipboard may be refused inside the app: the connector copies it (pbcopy), as for a setup step.
        from unittest import mock
        with mock.patch.object(self.mcp.subprocess, 'run') as run:
            self.assertEqual(self.mcp.ouvrir({'copier': TEXTE}), {'copie': TEXTE})
        self.assertEqual(run.call_args[0][0], ['pbcopy'])
        self.assertEqual(run.call_args[1]['input'], TEXTE.encode())
        import re
        self.assertTrue(re.fullmatch(self.mcp.COPIE_MOTIF[1:-1], TEXTE))   # the tool's declared pattern accepts it
        with self.assertRaises(ValueError):
            self.mcp.ouvrir({'copier': 'rm -rf /'})


if __name__ == '__main__':
    unittest.main()
