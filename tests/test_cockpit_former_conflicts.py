"""Tests: the upgrade to 0.2.0 removes what the cockpit had put in place for the conflicts, now in the plugin `conflits`
(python3 -m unittest discover -s tests). `install.py apply` (what sync.py runs when the version moves) and `repair` remove,
on a temporary HOME: .parc/conflits.py and .parc/registre_conflits.py with their compiled copies (the plugin `conflits`
hands over when conflits.py is gone), the keys conflits_a_chaud and conflits_arret of cockpit.json, and the two permission
rules of the connector's former conflicts tools, after a dated copy of the settings. The data the plugin `conflits` still
reads is never touched."""
import _isolation  # noqa: F401 (HOME and env point to a temp folder)
import contextlib
import importlib.util
import io
import json
import os
import pathlib
import tempfile
import unittest
from unittest import mock

ROOT = pathlib.Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / 'skills' / 'mon-studio' / 'scripts'
JUGER = 'mcp__mon-studio__conflits_juger'
TRANCHER = 'mcp__mon-studio__conflits_trancher'
MATIN = 'mcp__mon-studio__matin_ecrire'


def load(home):
    with mock.patch.dict(os.environ, {'HOME': str(home)}):
        os.environ.pop('MON_STUDIO', None)
        spec = importlib.util.spec_from_file_location('install_former_conflicts', SCRIPTS / 'install.py')
        m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(m)
    return m


class FormerConflicts(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.home = pathlib.Path(self.tmp.name)
        self.i = load(self.home)
        self.i.APP_SESSIONS.mkdir(parents=True, exist_ok=True)
        platform = mock.patch.object(self.i.sys, 'platform', 'darwin')
        platform.start()
        self.addCleanup(platform.stop)
        parc = self.i.INTERNAL
        parc.mkdir(parents=True, exist_ok=True)
        cache = parc / '__pycache__'
        cache.mkdir()
        self.old = [parc / 'conflits.py', parc / 'registre_conflits.py',
                    cache / 'conflits.cpython-39.pyc', cache / 'registre_conflits.cpython-39.pyc']
        for p in self.old:
            p.write_text('x', encoding='utf-8')
        # Data and code the plugin `conflits` still reads, or that belong to other things: never touched.
        (parc / 'conflits-chaud').mkdir()
        self.kept = {parc / 'conflits-file.json': '{"file": [1]}', parc / 'projets-sources.json': '{"a": 1}',
                     parc / 'conflits-chaud' / 'x.json': '{}', parc / 'conflits-journal.log': 'log',
                     cache / 'matin.cpython-39.pyc': 'x', self.i.MON_STUDIO / 'projets.json': '{"studios": []}'}
        for p, text in self.kept.items():
            p.write_text(text, encoding='utf-8')
        studio = self.home / 'Studio'
        (studio / 'projet' / '.conflits').mkdir(parents=True)
        (studio / 'projet' / 'conflits.md').write_text('registre', encoding='utf-8')
        (studio / 'projet' / '.conflits' / 'plan.json').write_text('{}', encoding='utf-8')
        self.kept[studio / 'projet' / 'conflits.md'] = 'registre'
        self.kept[studio / 'projet' / '.conflits' / 'plan.json'] = '{}'
        self.i.STATE.write_text(json.dumps({'version': '0.1.9', 'page': 'https://claude.ai/artifact/AbCdEf',
                                            'conflits_a_chaud': False, 'conflits_arret': False, 'rangement_auto': False,
                                            'refus_poses': ['mcp__mon-studio__repondre', TRANCHER]}), encoding='utf-8')
        self.i.CLAUDE_SETTINGS.parent.mkdir(parents=True, exist_ok=True)
        self.write_settings({'model': 'opus', 'permissions': {'allow': [JUGER, MATIN, 'Bash(ls)'],
                                                              'deny': [TRANCHER, 'mcp__mon-studio__decider', 'Bash(rm *)']}})

    def write_settings(self, data):
        self.i.CLAUDE_SETTINGS.write_text(json.dumps(data, indent=2), encoding='utf-8')

    def settings(self):
        return json.loads(self.i.CLAUDE_SETTINGS.read_text(encoding='utf-8'))

    def state(self):
        return json.loads(self.i.STATE.read_text(encoding='utf-8'))

    def run_command(self, *argv):
        with contextlib.redirect_stdout(io.StringIO()) as out:
            code = self.i.main(list(argv))
        return code, out.getvalue()

    def backups(self):
        return sorted(self.i.CLAUDE_SETTINGS.parent.glob('settings.json.avant-mon-studio-*'))

    def check_kept(self):
        for p, text in self.kept.items():
            self.assertEqual(p.read_text(encoding='utf-8'), text, p)

    def check_cleaned(self):
        for p in self.old:
            self.assertFalse(p.exists(), p)
        state = self.state()
        self.assertNotIn('conflits_a_chaud', state)
        self.assertNotIn('conflits_arret', state)
        self.assertNotIn(TRANCHER, state['refus_poses'])
        self.assertIn('mcp__mon-studio__repondre', state['refus_poses'])
        self.assertIs(state['rangement_auto'], False)
        self.assertEqual(state['page'], 'https://claude.ai/artifact/AbCdEf')
        s = self.settings()
        self.assertEqual(s['permissions']['allow'], [MATIN, 'Bash(ls)'])
        self.assertNotIn(TRANCHER, s['permissions']['deny'])
        for rule in ('mcp__mon-studio__decider', 'Bash(rm *)'):   # the PM's own rules stay
            self.assertIn(rule, s['permissions']['deny'])
        self.assertEqual(s['model'], 'opus')
        self.check_kept()

    def test_apply_cleans_what_the_cockpit_put_in_place(self):
        code, out = self.run_command('apply')
        self.assertEqual(code, 0, out)
        self.check_cleaned()
        saved = [json.loads(b.read_text(encoding='utf-8')) for b in self.backups()]
        self.assertIn(JUGER, saved[0]['permissions']['allow'])   # the first dated copy is the PM's original file
        self.assertIn(TRANCHER, saved[0]['permissions']['deny'])

    def test_repair_cleans_too(self):
        code, out = self.run_command('repair')
        self.assertEqual(code, 0, out)
        self.check_cleaned()

    def test_the_copies_are_no_longer_posed_and_never_asked_for(self):
        self.run_command('apply')
        self.assertFalse((self.i.INTERNAL / 'conflits.py').exists())
        self.assertFalse((self.i.INTERNAL / 'registre_conflits.py').exists())
        self.assertTrue((self.i.INTERNAL / 'parc.py').exists())
        status = self.i.status()
        self.assertNotIn('registreCopy', status)
        self.assertNotIn('conflitsCopy', status)

    def test_a_second_run_changes_nothing(self):
        self.run_command('apply')
        state, settings, backups = self.state(), self.settings(), self.backups()
        lines = []
        self.i.remove_former_conflicts(lines)
        self.assertEqual(lines, [])
        self.run_command('repair')
        self.assertEqual(self.settings(), settings)
        self.assertEqual(self.backups(), backups)
        self.assertEqual({k: v for k, v in self.state().items() if k != 'installedAt'},
                         {k: v for k, v in state.items() if k != 'installedAt'})
        self.check_cleaned()

    def test_an_unreadable_settings_file_is_left_alone(self):
        self.i.CLAUDE_SETTINGS.write_text('{not json', encoding='utf-8')
        self.run_command('apply')
        self.assertEqual(self.i.CLAUDE_SETTINGS.read_text(encoding='utf-8'), '{not json')
        self.assertFalse((self.i.INTERNAL / 'conflits.py').exists())

    def test_without_the_rules_there_is_no_copy_of_the_settings(self):
        self.write_settings({'permissions': {'allow': [MATIN]}})
        lines = []
        self.i.remove_former_conflicts(lines)
        self.assertEqual(self.backups(), [])
        self.assertEqual(self.settings(), {'permissions': {'allow': [MATIN]}})
        self.assertFalse([l for l in lines if 'settings.json' in l], lines)

    def test_only_the_exact_entries_go(self):
        similar = ['mcp__mon-studio__conflits_juger_autre', 'mcp__other__conflits_juger', 'Bash(python3 conflits.py)']
        self.write_settings({'permissions': {'allow': similar + [JUGER], 'deny': similar + [TRANCHER]}})
        self.i.remove_former_conflicts([])
        s = self.settings()
        self.assertEqual(s['permissions']['allow'], similar)
        self.assertEqual(s['permissions']['deny'], similar)


if __name__ == '__main__':
    unittest.main()
