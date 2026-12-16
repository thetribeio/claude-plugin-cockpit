"""Tests of skills/mon-studio/scripts/archive_check.py: python3 -m unittest discover -s tests."""
import pathlib
import subprocess
import sys
import os
import tempfile
import unittest

SCRIPT = pathlib.Path(__file__).resolve().parents[1] / 'skills' / 'mon-studio' / 'scripts' / 'archive_check.py'


def run(cwd, *args):
    return subprocess.run(['git', '-C', str(cwd), '-c', 'user.name=t', '-c', 'user.email=t@t', *args],
                          capture_output=True, text=True, check=True).stdout


class ArchiveCheck(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = pathlib.Path(self.tmp.name)
        self.repo = self.root / 'repo'
        self.repo.mkdir()
        run(self.repo, 'init', '-b', 'main')
        (self.repo / 'a.md').write_text('un\ndeux\n')
        run(self.repo, 'add', '.')
        run(self.repo, 'commit', '-m', 'base')
        self.installed = self.root / 'installed'      # the cockpit the PM runs
        self.installed.mkdir()
        (self.installed / 'a.md').write_text('un\ndeux\n')

    def tearDown(self):
        self.tmp.cleanup()

    def worktree(self, branch):
        wt = self.root / branch
        run(self.repo, 'worktree', 'add', '-b', branch, str(wt))
        return wt

    def commit(self, wt, text, name='a.md'):
        with open(wt / name, 'a') as f:
            f.write(text)
        run(wt, 'add', '.')
        run(wt, 'commit', '-m', 'work ' + text.strip())

    def check(self, *wts):
        env = dict(os.environ, COCKPIT_INSTALLED_DIRS=str(self.installed))
        return subprocess.run([sys.executable, str(SCRIPT), str(self.repo), *map(str, wts)], capture_output=True,
                              text=True, env=env)

    def install(self, text, name='a.md'):
        with open(self.installed / name, 'a') as f:
            f.write(text)

    def other_history(self):
        """origin/main: a history with no common ancestor with main (snapshots, like partage/main)."""
        env = dict(os.environ, GIT_AUTHOR_NAME='t', GIT_AUTHOR_EMAIL='t@t', GIT_COMMITTER_NAME='t',
                   GIT_COMMITTER_EMAIL='t@t')
        blob = subprocess.run(['git', '-C', str(self.repo), 'hash-object', '-w', '--stdin'], input='un\ndeux\n',
                              capture_output=True, text=True, check=True).stdout.strip()
        tree = subprocess.run(['git', '-C', str(self.repo), 'mktree'], input=f'100644 blob {blob}\ta.md\n',
                              capture_output=True, text=True, check=True).stdout.strip()
        commit = subprocess.run(['git', '-C', str(self.repo), 'commit-tree', tree, '-m', 'cockpit 0.3.0'],
                                capture_output=True, text=True, check=True, env=env).stdout.strip()
        run(self.repo, 'update-ref', 'refs/remotes/origin/main', commit)
        return commit

    def worktree_from(self, branch, ref):
        wt = self.root / branch
        run(self.repo, 'worktree', 'add', '-b', branch, str(wt), ref)
        return wt

    def test_a_branch_merged_by_a_merge_commit_can_be_archived(self):
        wt = self.worktree('feat')
        self.commit(wt, 'trois\n')
        run(self.repo, 'merge', '--no-ff', '-m', 'merge feat', 'feat')
        r = self.check(wt)
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertIn('déjà dans l\'historique de main', r.stdout)

    def test_a_squash_merge_passes_too(self):
        wt = self.worktree('feat')
        self.commit(wt, 'trois\n')
        self.commit(wt, 'quatre\n')
        run(self.repo, 'merge', '--squash', 'feat')
        run(self.repo, 'commit', '-m', 'squash feat')
        r = self.check(wt)
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertIn('toute la branche est entrée dans main en', r.stdout)

    def test_main_reworking_the_lines_afterwards_does_not_count_as_a_gap(self):
        wt = self.worktree('feat')
        self.commit(wt, 'trois\n')
        run(self.repo, 'merge', '--no-ff', '-m', 'merge feat', 'feat')
        (self.repo / 'a.md').write_text('un\ndeux\nreprise\n')   # main drops the branch's line later
        run(self.repo, 'commit', '-am', 'rework')
        r = self.check(wt)
        self.assertEqual(r.returncode, 0, r.stdout)   # a naive diff with main as it is now would call this a gap

    def test_a_commit_that_never_reached_main_is_listed(self):
        wt = self.worktree('feat')
        self.commit(wt, 'jamais\n')
        r = self.check(wt)
        self.assertEqual(r.returncode, 1)
        self.assertIn('jamais entrées dans main : 1', r.stdout)
        self.assertIn('jamais', r.stdout.split('a.md :')[1])

    def test_an_uncommitted_or_untracked_file_blocks(self):
        wt = self.worktree('feat')
        (wt / 'brouillon.md').write_text('pas commité\n')
        r = self.check(wt)
        self.assertEqual(r.returncode, 1)
        self.assertIn('changements non commités : 1', r.stdout)

    def test_a_branch_without_new_lines_can_be_archived(self):
        wt = self.worktree('feat')
        self.assertEqual(self.check(wt).returncode, 0)

    def test_a_folder_outside_git_has_nothing_to_check(self):
        plain = self.root / 'Studio'
        plain.mkdir()
        r = self.check(plain)
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertIn('pas un dépôt git', r.stdout)

    def test_two_worktrees_one_blocked_exits_one(self):
        ok, bad = self.worktree('ok'), self.worktree('bad')
        self.commit(bad, 'jamais\n')
        r = self.check(ok, bad)
        self.assertEqual(r.returncode, 1)
        self.assertIn('== ok', r.stdout)
        self.assertIn('== bad', r.stdout)

    def test_no_main_branch_says_it_cannot_decide(self):
        run(self.repo, 'branch', '-m', 'main', 'trunk')
        wt = self.worktree('feat')
        r = self.check(wt)
        self.assertEqual(r.returncode, 2)
        self.assertIn('Vérification impossible', r.stdout)

    def test_a_branch_installed_but_not_in_main_passes(self):
        wt = self.worktree('feat')
        self.commit(wt, 'trois\n')
        self.install('trois\n')
        r = self.check(wt)
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertIn('version installée', r.stdout)

    def test_release_bookkeeping_alone_does_not_keep_a_delivered_branch(self):
        wt = self.worktree('feat')
        self.commit(wt, 'trois\n')
        self.commit(wt, '## Unreleased\n', 'CHANGELOG.md')
        self.commit(wt, '  "version": "0.3.5",\n', 'plugin.json')
        self.assertEqual(self.check(wt).returncode, 1)      # the code itself is nowhere yet
        self.install('trois\n')
        self.assertEqual(self.check(wt).returncode, 0)

    def test_a_branch_with_only_a_changelog_line_is_checked_in_full(self):
        wt = self.worktree('feat')
        self.commit(wt, '## Unreleased\n', 'CHANGELOG.md')
        self.assertEqual(self.check(wt).returncode, 1)

    def test_a_branch_inside_a_published_version_passes(self):
        wt = self.worktree('feat')
        self.commit(wt, 'trois\n')
        run(self.repo, 'branch', 'integration/0.2.0', 'feat')
        self.assertEqual(self.check(wt).returncode, 1)      # gathered, not published
        run(self.repo, 'branch', 'publication/0.2.0', 'main')
        r = self.check(wt)
        self.assertEqual(r.returncode, 0)
        self.assertIn('version publiée 0.2.0', r.stdout)

    def test_a_branch_only_partly_installed_is_kept(self):
        wt = self.worktree('feat')
        self.commit(wt, 'trois\n')
        self.commit(wt, 'quatre\n')
        self.install('trois\n')
        r = self.check(wt)
        self.assertEqual(r.returncode, 1)
        self.assertIn('quatre', r.stdout)

    def test_a_branch_started_from_the_other_history_uses_origin_main(self):
        self.other_history()
        wt = self.worktree_from('feat', 'origin/main')
        self.commit(wt, 'trois\n')
        self.install('trois\n')
        r = self.check(wt)
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertNotIn('Vérification impossible', r.stdout)

    def test_a_branch_from_the_other_history_never_installed_is_kept(self):
        self.other_history()
        wt = self.worktree_from('feat', 'origin/main')
        self.commit(wt, 'jamais\n')
        r = self.check(wt)
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn('jamais entrées dans main : 1', r.stdout)

    def test_a_branch_never_installed_nor_in_main_is_kept(self):
        wt = self.worktree('feat')
        self.commit(wt, 'jamais\n')
        self.install('autre chose\n')
        self.assertEqual(self.check(wt).returncode, 1)

    def test_no_common_ancestor_with_any_main_says_it_cannot_decide(self):
        other = self.other_history()
        wt = self.worktree_from('feat', other)
        run(self.repo, 'update-ref', '-d', 'refs/remotes/origin/main')   # only the unrelated main is left
        self.commit(wt, 'trois\n')
        r = self.check(wt)
        self.assertEqual(r.returncode, 2, r.stdout)
        self.assertIn('Vérification impossible', r.stdout)
        self.assertIn('aucun ancêtre commun', r.stdout)


if __name__ == '__main__':
    unittest.main()
