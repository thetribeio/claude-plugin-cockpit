"""SessionStart and Stop hook: keeps the snapshot of the Studios fresh for the Mon Studio connector, without an LLM.

The connector is launched by the desktop app, and macOS refuses it any read under ~/Library/CloudStorage (the Drive,
where the Studios live): without help, the list by project shows every Studio as « membre », with no « À toi » and no
entries. projets.py, run outside the connector, writes what it read of each Studio to
~/Mon Studio/.parc/projets-sources.json, and the connector falls back to it for a Studio it cannot read.

This hook runs that copy of projets.py in the background, detached, its output thrown away, so a session never waits
for it and nothing reaches the model's context. Throttled: nothing is launched when the snapshot, or the last launch,
is less than 5 minutes old. The « Conflits » tab's decisions waiting in conflits-file.json are written to the Studios
at once (`conflits.py appliquer-file`, detached), since the connector may not change the Drive. Past 11 h on a working day, it also launches `matin.py rattraper`, the day's conflicts
pass, when no morning point launched it (the app was closed in the morning). Silent and a no-op when Mon Studio is not installed (no ~/Mon Studio/.parc/projets.py);
never fails a session.
"""
import os
import pathlib
import subprocess
import sys
import time

FRAIS_S = 300


def mon_studio():
    return pathlib.Path(os.environ.get('MON_STUDIO') or (pathlib.Path.home() / 'Mon Studio'))


def recent(chemin, maintenant):
    try:
        return maintenant - chemin.stat().st_mtime < FRAIS_S
    except OSError:
        return False


def lire(chemin):
    try:
        return chemin.read_text(encoding='utf-8')
    except OSError:
        return ''

def main():
    base = mon_studio() / '.parc'
    script = base / 'projets.py'
    if not script.is_file():
        return
    maintenant = time.time()
    appliquer_la_file(base, maintenant)
    marque = base / 'projets-sources.lance'
    if recent(base / 'projets-sources.json', maintenant) or recent(marque, maintenant):
        return
    marque.write_text(str(int(maintenant)), encoding='utf-8')   # a second hook in the same minutes launches nothing
    subprocess.Popen([sys.executable, str(script)], cwd=str(base), stdin=subprocess.DEVNULL,
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True, close_fds=True)
    rattrapage_des_conflits(base, maintenant)


FILE_RELANCE_S = 60

def appliquer_la_file(base, maintenant, lancer=None):
    """The « Conflits » tab's decisions waiting in ~/Mon Studio/.parc/conflits-file.json (the connector may not change
    the Drive, 2026-12-02): `conflits.py appliquer-file`, detached, writes them to the Studios. A session's process has
    the Drive. Not throttled like the snapshot: launched at each session's start and turn's end while entries wait,
    one launch a minute at most. True when launched."""
    file = base / 'conflits-file.json'
    if not (base / 'conflits.py').is_file() or '"cas"' not in lire(file):
        return False
    marque = base / 'conflits-file.lance'
    try:
        if maintenant - marque.stat().st_mtime < FILE_RELANCE_S:
            return False
    except OSError:
        pass
    marque.write_text(str(int(maintenant)), encoding='utf-8')
    (lancer or (lambda: subprocess.Popen(
        [sys.executable, str(base / 'conflits.py'), 'appliquer-file'], cwd=str(base), stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True, close_fds=True)))()
    return True

def rattrapage_des_conflits(base, maintenant, lancer=None):
    """The day's conflicts pass, when no morning point launched it (the app was closed in the morning): after 11 h on
    a working day, `matin.py rattraper`, which keeps the day's marker (one pass a day, 2026-11-27). True when launched."""
    t = time.localtime(maintenant)
    jour = time.strftime('%Y-%m-%d', t)
    if not (base / 'matin.py').is_file() or t.tm_wday >= 5 or t.tm_hour < 11 or \
            (f'"jour": "{jour}"' in (note := lire(base / 'conflits-semaine.json')) and '"studios"' in note):
        return False
    (lancer or (lambda: subprocess.Popen(
        [sys.executable, str(base / 'matin.py'), 'rattraper'], cwd=str(base), stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True, close_fds=True)))()
    return True

if __name__ == '__main__':
    try:
        main()
    except Exception:   # a hook never stops a session
        pass
    sys.exit(0)
