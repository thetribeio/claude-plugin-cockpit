"""Before archiving a session: is anything in its worktree or branch missing from main?

Usage: archive_check.py <repo> <worktree> [<worktree> ...]     (exit 0 when every worktree can be archived)

Archiving removes the session's working folder, not its branch. For each worktree this checks, read only:
  1. uncommitted changes (modified or untracked files: they would be lost with the folder);
  2. every line the branch added (merge-base..tip): is there one commit of main that contains all of them, in the
     same files? Looking for the commit where the branch entered main, not comparing with main as it is now, because
     main may have reworked those lines since (a squash merge, or a merge followed by other work, both pass).
  3. or all those lines are in the installed cockpit (the running plugin folder or the local catalogue): the PM
     installs from there, not from main. A branch with no common ancestor with main takes the one it has with
     origin/main or partage/main; with none at all the check cannot decide (exit 2).
  4. or the branch itself is contained in a published version (`integration/<v>`, with its `publication/<v>`).
Release bookkeeping (changelog, version number, the description of hooks.json) is rewritten at every release: those
lines alone never keep a branch whose other lines all landed (PM, 2026-12-16: finished sub-sessions stayed for weeks
over one changelog title). A branch that holds nothing else is still checked in full.
A branch whose lines never all reached main is listed with the lines missing: it was either dropped by a decision
traced somewhere (look for it), or it must not be archived. A folder that is not a git repository
has nothing to check here. Used by hooks/rangement.py (`confirmer`) just before a session is archived: a worktree that fails is kept.

Origin: first version by the product-kits foreman (2026-10-20); hardened here (no `main`, folder
outside git, very long branches).
"""
import os
import pathlib
import subprocess
import sys

MAX_COMMITS = 500   # a branch that diverged from main by more commits than this is for a human to look at


# The cockpit the PM actually runs is not built from main: it is installed from a local catalogue whose history shares
# nothing with the dev main. A branch whose lines are all in the installed files is in the PM's hands already.
# COCKPIT_INSTALLED_DIRS (os.pathsep list) replaces the default folders (tests).
HOME_CATALOGUE = pathlib.Path.home() / 'Documents' / 'thetribe-plugins' / 'catalogue-local' / 'cockpit'
OTHER_MAINS = ('origin/main', 'partage/main', 'origin/master')


def installed_dirs():
    env = os.environ.get('COCKPIT_INSTALLED_DIRS')
    if env is not None:
        dirs = [pathlib.Path(d) for d in env.split(os.pathsep) if d]
    else:
        dirs = [pathlib.Path(__file__).resolve().parents[3], HOME_CATALOGUE]   # the running plugin, then the catalogue
    return [d for d in dirs if d.is_dir()]


def intendance(path, line):
    """True for a line of release bookkeeping, rewritten when branches are gathered into a version."""
    name = path.rsplit('/', 1)[-1]
    text = line.strip()
    return (name == 'CHANGELOG.md' or (name in ('plugin.json', 'marketplace.json', 'package.json')
                                       and text.startswith('"version":'))
            or (name == 'hooks.json' and text.startswith('"description":')))


def version_publiee(repo, tip):
    """The published version that contains this commit (`integration/<v>` with a `publication/<v>`), or ''."""
    refs = git(repo, 'for-each-ref', '--contains', tip, '--format=%(refname:short)', 'refs/heads/integration',
               check=False).split()
    for ref in refs:
        v = ref.split('/', 1)[1]
        if git(repo, 'rev-parse', '--verify', '--quiet', f'refs/heads/publication/{v}', check=False).strip():
            return v
    return ''


class NotGit(Exception):
    pass


def git(cwd, *args, check=True):
    r = subprocess.run(['git', '-C', cwd, *args], capture_output=True, text=True)
    if check and r.returncode:
        raise subprocess.CalledProcessError(r.returncode, r.args, r.stdout, r.stderr)
    return r.stdout


def main_ref(repo):
    for name in ('main', 'master'):
        if git(repo, 'rev-parse', '--verify', '--quiet', name, check=False).strip():
            return name
    head = git(repo, 'symbolic-ref', '--short', 'refs/remotes/origin/HEAD', check=False).strip()
    if head:
        return head
    return None


def base_and_ref(repo, tip):
    """(ref, merge-base) of the first reference sharing history with the branch: main first, then the shared
    history (origin/main, partage/main) for a branch started from the other one."""
    refs = [r for r in (main_ref(repo), *OTHER_MAINS)
            if r and git(repo, 'rev-parse', '--verify', '--quiet', r, check=False).strip()]
    if not refs:
        raise NotGit('no main branch')
    for ref in refs:
        base = git(repo, 'merge-base', ref, tip, check=False).strip()
        if base:
            return ref, base
    raise NotGit('la branche n\'a aucun ancêtre commun avec ' + ', '.join(refs))


def check(repo, wt):
    name = wt.rstrip('/').rsplit('/', 1)[-1]
    if git(wt, 'rev-parse', '--is-inside-work-tree', check=False).strip() != 'true':
        print(f'== {name} : pas un dépôt git, rien à vérifier côté git')
        return True
    dirty = [l for l in git(wt, 'status', '--porcelain').splitlines() if l.strip()]
    tip = git(wt, 'rev-parse', 'HEAD').strip()
    branch = git(wt, 'rev-parse', '--abbrev-ref', 'HEAD').strip()
    main, base = base_and_ref(repo, tip)
    added = {}
    for path in git(repo, 'diff', '--name-only', base, tip).splitlines():
        lines = [l[1:] for l in git(repo, 'diff', '-U0', base, tip, '--', path).splitlines()
                 if l.startswith('+') and not l.startswith('+++') and l[1:].strip()]
        if lines:
            added[path] = lines
    utiles = {p: [l for l in ls if not intendance(p, l)] for p, ls in added.items()}
    utiles = {p: ls for p, ls in utiles.items() if ls}
    if utiles:
        added = utiles
    publiee = version_publiee(repo, tip) if added else ''

    def missing_at(commit):
        out = []
        for path, lines in added.items():
            try:
                there = set(git(repo, 'show', f'{commit}:{path}').splitlines())
            except subprocess.CalledProcessError:
                there = set()
            out += [(path, l.strip()) for l in lines if l not in there]
        return out

    def missing_installed():
        """Lines absent from every installed copy, each file looked at where the branch has it."""
        dirs, out = installed_dirs(), []
        for path, lines in added.items():
            there = set()
            for d in dirs:
                try:
                    there |= set((d / path).read_text(errors='replace').splitlines())
                except OSError:
                    pass
            out += [(path, l.strip()) for l in lines if l not in there]
        return out

    best, landed, too_many = None, None, False
    # The quick answers first: walking main reads every file of the branch at every commit (minutes on a busy Mac).
    installed = bool(added) and not publiee and not missing_installed()
    commits = (git(repo, 'rev-list', '--reverse', f'{base}..{main}').splitlines()
               if added and not publiee and not installed else [])
    if len(commits) > MAX_COMMITS:
        commits, too_many = commits[-MAX_COMMITS:], True
    for commit in commits:
        m = missing_at(commit)
        if not m:
            landed = commit
            break
        if best is None or len(m) < len(best):
            best = m
    if added and landed is None and best is None and not publiee and not installed:
        best = missing_at(main)   # main has no commit since the branch left it: nothing of the branch is there
    print(f'== {name} (branche {branch}, {tip[:7]}, main = {main})')
    print(f'   changements non commités : {len(dirty)}')
    for l in dirty[:5]:
        print(f'     {l.strip()[:110]}')
    if base == tip:
        print('   la branche est déjà dans l\'historique de main (aucun commit à elle seule)')
    elif not added:
        print('   la branche n\'apporte aucune ligne')
    elif publiee:
        print(f'   toute la branche est dans la version publiée {publiee}')
    elif landed:
        print(f'   toute la branche est entrée dans main en {git(repo, "log", "-1", "--format=%h %s", landed).strip()}')
    elif installed:
        print('   toute la branche est dans la version installée du cockpit (pas encore dans main)')
    else:
        print(f'   lignes de la branche jamais entrées dans main : {len(best or [])}'
              + (f' (seuls les {MAX_COMMITS} derniers commits de main ont été regardés)' if too_many else ''))
        for path, text in (best or [])[:8]:
            print(f'     {path} : {text[:110]}')
    return not dirty and (not added or landed is not None or installed or bool(publiee))


if __name__ == '__main__':
    if len(sys.argv) < 3:
        sys.exit(__doc__.strip().split('\n')[2])
    repo, worktrees = sys.argv[1], sys.argv[2:]
    try:
        results = [check(repo, wt) for wt in worktrees]
    except (NotGit, subprocess.CalledProcessError) as e:
        print(f'Vérification impossible : {e}. Ne pas archiver sans regarder à la main.')
        sys.exit(2)
    sys.exit(0 if all(results) else 1)
