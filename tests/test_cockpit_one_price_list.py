"""Tests: the plugin prices tokens from one list (2026-11-15, item 1 of the review before sharing): Mon Studio's plan
used to price Haiku ten times apart from another script. Since 0.2.0 the table lives in install.py alone.
python3 -m unittest discover -s tests"""
import _isolation  # noqa: F401 (HOME and env point to a temp folder)
import importlib.util
import pathlib
import re
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
INSTALL = ROOT / 'skills/mon-studio/scripts/install.py'


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class OnePriceList(unittest.TestCase):
    def test_haiku_is_priced_at_haiku_5_5(self):
        install = load('install_t', INSTALL)
        self.assertEqual(install.PRICES['haiku'], (0.10, 0.50, 0.01))

    def test_prices_is_the_one_table_of_the_scripts(self):
        table = re.compile(r"'haiku'\s*:\s*\(")
        found = [p.relative_to(ROOT).as_posix() for p in sorted(ROOT.glob('skills/*/scripts/*.py'))
                 if table.search(p.read_text(encoding='utf-8'))]
        self.assertEqual(found, ['skills/mon-studio/scripts/install.py'])


if __name__ == '__main__':
    unittest.main()
