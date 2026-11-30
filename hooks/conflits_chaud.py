"""PostToolUse hook, « Conflits à chaud » (0.3.32): a session that works an epic is shown that epic's open conflicts.

When a tool call touches an epic of a Studio, the session receives (additionalContext) the open conflicts of that epic
that wait for the PM, to ask him in one numbered question at the end of its turn. No model, nothing read but the
register: the epic worked is compared with the `Epic` line of each case.

What touches an epic:
- Read / Edit / Write / MultiEdit / NotebookEdit on a path under `backlog/EP-nnn-…/` of a Studio;
- Bash whose command holds such a path;
- a Figma tool (an MCP tool whose input carries a `fileKey` or a `nodeId`): the epic last touched in this session, if any.
A Studio is a folder that holds `.claude/.studio-manifest.json`, found from the touched path, else from the session's
folder. The epic last touched is kept per session in ~/Mon Studio/.parc/conflits-chaud/<session_id>.json (also read by
the PreToolUse hook conflits_arret.py), with `derniere_epic_ts`, the time it was last worked (rewritten every ten
minutes at most): the morning point reads it to find the open conflicts no session has worked for 7 days.

What is proposed: the open cases of that epic without `Attend : client`, oldest first, not yet proposed in this session,
two at most per session and per rolling hour. Never in the first turn of a session (the state then stays as it is, so
the proposal comes with the next touch), never in a scheduled task nor in the session « <Projet> · Conflits Studio »
(it has its own flow). The state files older than 7 days are removed.

Silent without Mon Studio or when disabled (`conflits_a_chaud: false` in cockpit.json cuts it alone), and a hook never
fails a tool call: any error prints nothing, exit 0.
"""
import datetime as dt
import importlib.util
import json
import os
import pathlib
import re
import shlex
import sys
import tempfile
import time
import unicodedata

ICI = pathlib.Path(__file__).resolve().parent
PLUGIN = ICI.parent
SCRIPTS = PLUGIN / 'skills' / 'conflits' / 'scripts'
PAR_HEURE = 2
HEURE_S = 3600
GARDE_ETAT_S = 7 * 86400
REFRAICHIR_EPIC_S = 600          # the epic's last-worked date is rewritten at most this often
VALEUR_MAX = 200
EPIC_CHEMIN = re.compile(r"backlog/(EP-\d+)(?:-[^/\s'\"\\;|&)]*)?(?=[/\s'\"\\;|&)]|$)")
SESSION_ID = re.compile(r'^[A-Za-z0-9_-]{1,80}$')
OUTILS_FICHIER = ('Read', 'Edit', 'Write', 'MultiEdit', 'NotebookEdit')
# Text the app puts in a « user » message that the PM did not type.
PAS_DU_PM = ('<task-notification>', '<local-command', '<command-', 'This session is being continued', 'The app was quit',
             'Another Claude session sent', 'Continue from where you left off', '<system-reminder>', '<scheduled-task',
             'Caveat: The messages below', 'Stop hook feedback', '[Request interrupted', '<cross-session-message',
             '<side-sessions-event', '<ci-monitor-event')


# ---------- the setting

def mon_studio():
    return pathlib.Path(os.environ.get('MON_STUDIO') or (pathlib.Path.home() / 'Mon Studio'))


def reglages():
    try:
        e = json.loads((mon_studio() / '.parc' / 'cockpit.json').read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return None
    return e if isinstance(e, dict) and not e.get('disabled') else None


def dossier_etat():
    return mon_studio() / '.parc' / 'conflits-chaud'


def registre_module():
    spec = importlib.util.spec_from_file_location('registre_conflits_hook', SCRIPTS / 'registre.py')
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def maintenant():
    return time.time()


# ---------- what the call touches

def norm_chemin(p):
    return unicodedata.normalize('NFC', os.path.normpath(p))


def studio_de(chemin):
    """The Studio holding `chemin` (a file or a folder, absolute): the nearest folder above it with
    `.claude/.studio-manifest.json`, never the home folder or above. None otherwise."""
    if not isinstance(chemin, str) or not os.path.isabs(chemin):
        return None
    maison = os.path.normpath(str(pathlib.Path.home()))
    cur = norm_chemin(chemin)
    while cur and cur != maison and cur != os.path.dirname(cur):
        if os.path.isfile(os.path.join(cur, '.claude', '.studio-manifest.json')):
            return cur
        cur = os.path.dirname(cur)
    return None


def epics_du_texte(texte):
    return [m.group(1) for m in EPIC_CHEMIN.finditer(texte or '')]


def jetons(commande):
    """The words of a shell command (quotes undone), or a plain split when it does not parse."""
    try:
        lex = shlex.shlex(commande, posix=True, punctuation_chars=True)
        lex.whitespace_split = True
        return list(lex)
    except ValueError:
        return commande.split()


def chemins_absolus_du_texte(texte, cwd):
    """The absolute paths of a command that run through `backlog/EP-…` (the words of the command, relative ones
    resolved from `cwd`)."""
    sortie = []
    for j in jetons(texte or ''):
        if 'backlog/EP-' in j:
            sortie.append(j if os.path.isabs(j) else os.path.join(cwd, j))
    return sortie


def entree_chemin(t):
    for k in ('file_path', 'notebook_path', 'path'):
        if isinstance(t.get(k), str):
            return t[k]
    return None


def est_figma(nom, t):
    return str(nom).startswith('mcp__') and isinstance(t, dict) and any(isinstance(t.get(k), str) and t.get(k)
                                                                        for k in ('fileKey', 'nodeId'))


def cherche(entree):
    """(studio, epic id | None, kind) for a tool call, kind 'epic' (the call names an epic) or 'figma'; None when
    it touches no epic of any Studio."""
    nom = str(entree.get('tool_name') or '')
    t = entree.get('tool_input') if isinstance(entree.get('tool_input'), dict) else {}
    cwd = entree.get('cwd') if isinstance(entree.get('cwd'), str) else os.getcwd()
    if nom in OUTILS_FICHIER:
        p = entree_chemin(t)
        if not p:
            return None
        p = p if os.path.isabs(p) else os.path.join(cwd, p)
        ep = epics_du_texte(norm_chemin(p) + '/')
        st = studio_de(p) if ep else None
        return (st, ep[0], 'epic') if st and ep else None
    if nom == 'Bash':
        cmd = t.get('command')
        if not isinstance(cmd, str) or 'backlog/EP-' not in cmd:
            return None
        ep = epics_du_texte(cmd)
        if not ep:
            return None
        for base in chemins_absolus_du_texte(cmd, cwd) + [cwd]:
            st = studio_de(base)
            if st:
                return st, ep[0], 'epic'
        return None
    if est_figma(nom, t):
        return studio_de(cwd), None, 'figma'
    return None


# ---------- the session's state

def lire_etat(sid):
    try:
        e = json.loads((dossier_etat() / f'{sid}.json').read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return {}
    return e if isinstance(e, dict) else {}


def ecrire_etat(sid, etat):
    """Atomic write (temporary file, then replace); the files older than 7 days are removed."""
    d = dossier_etat()
    d.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=d, prefix='.etat-', suffix='.tmp')
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as f:
            json.dump(etat, f, ensure_ascii=False)
        os.replace(tmp, d / f'{sid}.json')
    except OSError:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise
    limite = maintenant() - GARDE_ETAT_S
    for p in d.glob('*.json'):
        try:
            if p.stat().st_mtime < limite:
                p.unlink()
        except OSError:
            continue


# ---------- who the session is

def dossier_cartes():
    v = os.environ.get('MON_STUDIO_APP_SESSIONS')
    return pathlib.Path(v) if v else pathlib.Path.home() / 'Library' / 'Application Support' / 'Claude' / 'claude-code-sessions'


def carte_de_la_session():
    """The app's card of this session (its title, its scheduled task), or {} when there is none."""
    local = (os.environ.get('CLAUDE_CODE_HOST_SESSION_ID') or '').strip()
    if not re.fullmatch(r'local_[\w-]+', local):
        return {}
    try:
        for chemin in dossier_cartes().glob(f'*/*/{local}.json'):
            o = json.loads(chemin.read_text(encoding='utf-8'))
            if isinstance(o, dict):
                return o
    except (OSError, ValueError):
        pass
    return {}


def texte_du_message(o):
    m = o.get('message') if isinstance(o.get('message'), dict) else {}
    c = m.get('content')
    if isinstance(c, str):
        return c
    if isinstance(c, list):
        return ' '.join(b.get('text', '') for b in c if isinstance(b, dict) and b.get('type') == 'text')
    return ''


def tours_du_pm(transcript, jusqu_a=2):
    """How many real user messages the transcript holds, counted up to `jusqu_a` (a tool result, a system message or
    a message of another session is not one). Stops reading as soon as the count is reached."""
    n = 0
    premier = True
    try:
        with open(transcript, 'rb') as f:
            for brut in f:
                if b'"user"' not in brut:
                    continue
                try:
                    o = json.loads(brut)
                except ValueError:
                    continue
                if not isinstance(o, dict) or o.get('type') != 'user' or o.get('isSidechain') or o.get('isMeta'):
                    continue
                texte = texte_du_message(o).strip()
                if not texte:
                    continue
                if premier and texte.startswith('<scheduled-task'):
                    return -1
                premier = False
                if texte.startswith(PAS_DU_PM):
                    continue
                n += 1
                if n >= jusqu_a:
                    return n
    except OSError:
        return 0
    return n


def nom_projet(studio):
    d = os.path.basename(studio.rstrip('/'))
    return re.sub(r'^Studio\s*[-–]\s*', '', d).strip()


def norm_titre(s):
    return ' '.join(unicodedata.normalize('NFC', s or '').casefold().split())


def session_exclue(entree, studio):
    """True for a scheduled task and for the session « <Projet> · Conflits Studio » of this Studio."""
    c = carte_de_la_session()
    if c.get('scheduledTaskId'):
        return True
    titre = norm_titre(c.get('title'))
    if titre and 'conflits studio' in titre.partition(' · ')[2]:
        return True
    return False


# ---------- the cases

def date_cas(c, registre):
    return (registre.iso(c['detecte']) or '', c['n'])


def cas_du_pm(studio, registre, epic=None, epics=None):
    """The open cases of the register that wait for the PM (without `Attend : client`) and are attached to `epic`
    (or to one of `epics`), oldest first. Returns (cases, all cases read)."""
    r = registre.lire_fichier(registre.chemin_du_studio(studio))
    voulus = set(epics or ([epic] if epic else []))
    # Not the mechanical cases either: the morning pass applies them (or waits for the PM's agreement).
    pm = registre.repartir(r['cas'], registre.lire_accord_mecaniques(studio), registre.groupes(studio))['pm']
    cas = [c for c in pm if c['file']['epic'] in voulus]
    return sorted(cas, key=lambda c: date_cas(c, registre)), r['cas']


def court(texte, n=VALEUR_MAX):
    s = ' '.join(re.sub(r'\*\*|`|^[-*>\s]+|[➡️⚠✅]️?', ' ', str(texte or '')).split())
    return s if len(s) <= n else s[:n - 1].rstrip() + '…'


def titres_cache(studio, registre, cache={}):
    if studio not in cache:
        try:
            cache[studio] = registre.titres_du_studio(studio)
        except Exception:
            cache[studio] = {}
    return cache[studio]


def pour_le_pm(texte, studio, registre):
    return registre.sans_codes(texte, titres_cache(studio, registre))


def valeur_en_clair(v, studio, registre):
    return (f"{court(pour_le_pm(v['texte'], studio, registre))} "
            f"({registre.chemin_lisible(v['source'])}, {v['date']})")


def commande_trancher(studio, ids):
    """The command that writes the PM's answer; `ids` the case ids it may name (one, or the choice of two)."""
    script = SCRIPTS / 'conflits.py'
    return (f'python3 "{script}" trancher "{studio}" {"|".join(ids)} '
            f'<remplacer|à confirmer avec le client|simple discussion> --pm <prénom du PM>')


def recommande_en_clair(c):
    return c['file']['recommande'] or "pas de recommandation (à toi de proposer)"


def texte_cas(c, studio, registre, numero=None):
    titre = pour_le_pm(c['sujet'], studio, registre)
    return (f"{f'{numero}. ' if numero else ''}« {titre} ». Ancienne valeur : {valeur_en_clair(c['ancienne'], studio, registre)}. "
            f"Nouvelle valeur : {valeur_en_clair(c['nouvelle'], studio, registre)}. Recommandé : {recommande_en_clair(c)}.")


def message(cas, studio, registre):
    epic = cas[0]['file']['epic_texte'] or cas[0]['file']['epic']
    if len(cas) == 1:
        tete = f"Conflit ouvert sur l'epic {epic}, que tu travailles : "
        corps = texte_cas(cas[0], studio, registre)
    else:
        tete = f"Deux conflits ouverts sur l'epic {epic}, que tu travailles : "
        corps = ' '.join(texte_cas(c, studio, registre, i) for i, c in enumerate(cas, 1))
    suite = (" Pose-le au PM en fin de tour, en une question numérotée au format habituel (recommandation en premier) ; "
             "si tu rédiges un lot, attends la fin du lot. " if len(cas) == 1 else
             " Pose-les au PM en fin de tour, en une question numérotée par conflit au format habituel (recommandation "
             "en premier) ; si tu rédiges un lot, attends la fin du lot. ")
    ecrit = (" Sa réponse s'écrit par : " + commande_trancher(studio, [c['id'] for c in cas])
             + (f" ({cas[0]['id']} pour le premier conflit, {cas[1]['id']} pour le second)" if len(cas) > 1 else '') + '.')
    fin = " S'il ne répond pas, ne le repose pas." if len(cas) == 1 else " S'il ne répond pas, ne les repose pas."
    return tete + corps + suite.rstrip() + ecrit + fin


# ---------- the hook

def sortie(contexte):
    print(json.dumps({'hookSpecificOutput': {'hookEventName': 'PostToolUse', 'additionalContext': contexte}},
                     ensure_ascii=False))


def traiter(entree):
    cfg = reglages()
    if cfg is None or cfg.get('conflits_a_chaud') is False:
        return
    sid = str(entree.get('session_id') or '')
    if not SESSION_ID.match(sid):
        return
    trouve = cherche(entree)
    if not trouve:
        return
    studio, epic, genre = trouve
    etat = lire_etat(sid)
    if genre == 'figma':
        # no epic named by the call: the one the session worked last, in its Studio
        epic = etat.get('derniere_epic')
        studio = etat.get('studio') or studio
        if not epic or not studio:
            return
    elif not studio:
        return
    if session_exclue(entree, studio):
        return
    nouveau = dict(etat)
    if genre == 'epic' and (etat.get('derniere_epic'), etat.get('studio')) != (epic, studio):
        nouveau.update(derniere_epic=epic, studio=studio)
    registre = registre_module()
    adj = tours_du_pm(entree.get('transcript_path'))
    premier_tour = adj < 2
    if adj == -1:       # a scheduled task: nothing, not even the epic worked
        return
    maintenant_ = maintenant()
    if epic and maintenant_ - (etat.get('derniere_epic_ts') or 0) > REFRAICHIR_EPIC_S:
        nouveau['derniere_epic_ts'] = round(maintenant_)    # when the epic was last worked (the morning point's orphans)
    propose = [p for p in etat.get('propose') or [] if isinstance(p, dict) and isinstance(p.get('cas'), str)
               and isinstance(p.get('ts'), (int, float))]
    recents = [p for p in propose if p['ts'] > maintenant_ - HEURE_S]
    a_poser = []
    if not premier_tour and len(recents) < PAR_HEURE:
        deja = {(p.get('studio') or studio, p['cas']) for p in propose}
        cas, _ = cas_du_pm(studio, registre, epic)
        a_poser = [c for c in cas if (studio, c['id']) not in deja][:PAR_HEURE - len(recents)]
    if a_poser:
        nouveau['propose'] = propose + [{'cas': c['id'], 'studio': studio, 'epic': epic, 'ts': round(maintenant_)}
                                        for c in a_poser]
    if nouveau != etat:
        ecrire_etat(sid, dict(nouveau, maj=round(maintenant_)))
    if a_poser:
        sortie(message(a_poser, studio, registre))


def main():
    entree = json.loads(sys.stdin.read() or '{}')
    if isinstance(entree, dict):
        traiter(entree)


if __name__ == '__main__':
    try:
        main()
    except Exception:   # a hook never breaks a tool call
        pass
    sys.exit(0)
