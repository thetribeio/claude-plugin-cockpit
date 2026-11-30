"""PreToolUse hook, « Conflits à chaud » (0.3.32): before writing outside the Studio, a value in open conflict stops the
session, which asks the PM first.

The writes watched (the only blocking case: this is where undoing costs):
- Bash `creer_lot.py <TRAVAIL> <LOT>` without `--essai` nor `--fermer` (the backlog kit pushing tickets to Jira): the
  content is the ticket files of `<TRAVAIL>/03-redaction/<LOT>/`, the epic the `backlog/EP-nnn-…/` part of `<TRAVAIL>`;
- Bash `pousser_fiche.py <dossier> …` without `--lire` (the epic's sheet pushed to Jira): the sheet of that epic;
- Bash `acli jira workitem create|edit` (content: its `--from-json` file and its words) and the Atlassian tools
  `createJiraIssue` / `editJiraIssue` (content: the tool input): the epic last touched in the session
  (conflits_chaud.py keeps it), else every epic of the Studio;
- Figma write tools (`use_figma`, `send_code_to_figma`, `html_to_figma`, `upload_assets`): the tool input, the epic
  last touched in the session, nothing when there is none.

The match is on the value, not on the whole epic: for each open case of the epic, the distinctive words of its old
value and of its new value (lower case, accents removed, five letters or more or holding a digit, no French stop word,
no word that is frequent across the register of the Studio) are looked for in the content. A value hits when at least
three of its words are there (all of them when it has fewer, two at least), or when one of its numbers stands next to
one of its words. Tuned on the real register and backlog of one Studio (2026-11-29).

A hit on a case that waits for the PM: `permissionDecision: deny`, with in French the case, its two dated values, the
recommendation, and the way to write the PM's answer; the session asks him one numbered question, then pushes again
once the case is settled. A hit on a case that waits for the client (`Attend : client`) never stops anything: a line
tells the session. No hit: nothing printed.

Fail open: any error lets the call through, silently. Silent without Mon Studio or when disabled
(`conflits_arret: false` in cockpit.json cuts it alone).
"""
import json
import os
import pathlib
import re
import sys
import unicodedata

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import conflits_chaud as chaud  # noqa: E402  same state, same readers

FIGMA_ECRITURE = ('use_figma', 'send_code_to_figma', 'html_to_figma', 'upload_assets')
JIRA_ECRITURE = ('createJiraIssue', 'editJiraIssue')
MAX_OCTETS = 3_000_000
AFFICHES = 3

# The thresholds of the match (tuned on the real register and backlog of a Studio, 2026-11-29).
MOTS_MIN = 3             # distinctive words of one value found in the content
MOTS_PETIT = 2           # a value with fewer words than MOTS_MIN: all of them, two at least
LONGUEUR_MIN = 5
FREQUENT_MIN = 4         # a word in at least this many cases of the register is frequent ...
FREQUENT_PART = 0.05     # ... or in this fraction of them
DISTANCE_NOMBRE = 6      # a number counts when one of the value's words stands within this many words of it
FENETRE = 25             # the words of a value must stand within this many words of one another in the content

STOP = set('''alors aussi autre autres avant avec avoir cette ceux chaque comme dans depuis donc elle elles encore entre
etait etre faire leur leurs mais meme moins notre nous parce pendant plus pour quand quel quelle quelles quels sans selon
sera sont sous tous tout toute toutes tres vers votre vous etaient apres doit peut faut point fait faite ainsi celle celles
celui dont lorsque projet studio source decision regle statut actif superseded remplace remplacee contexte consequences
date valeur valeurs nouvelle ancienne cela ceci seront serait pouvoir devoir doivent peuvent afin aucun aucune avait etant
fois jusqu lequel laquelle mieux parmi partir premier premiere puis ensuite suite client clients doivent devra devront
pourra pourront ainsi lors leurs celle quelque quelques notamment seulement toujours jamais aucun encore autant tandis
ancien anciens nouveau nouveaux nouvelles possible gestion cadre ensemble niveau compte comptes trois quatre cinq
septembre octobre novembre decembre janvier'''.split())


COMBINANTS = re.compile('[\u0300-\u036f\u1ab0-\u1aff\u1dc0-\u1dff\u20d0-\u20ff\ufe20-\ufe2f]')


def norm(s):
    """Accents removed, case folded. A regular expression rather than a loop over each character: on a register of
    1 500 cases, the loop was half the time of the hook."""
    return COMBINANTS.sub('', unicodedata.normalize('NFKD', str(s or ''))).casefold()


def mots_de(texte):
    """The words of a text, lower case, accents removed, a plural « s » or « x » taken off words of six letters or more."""
    return [w[:-1] if len(w) > 5 and w[-1] in 'sx' else w for w in re.findall(r'[a-z0-9]+', norm(texte))]


def est_annee(w):
    return w.isdigit() and len(w) == 4 and 1990 <= int(w) <= 2100


def mot_distinctif(w, frequents):
    if w in STOP or w in frequents or w.isdigit():
        return False
    return len(w) >= LONGUEUR_MIN or any(c.isdigit() for c in w)


def mots_distinctifs(texte, frequents):
    return {w for w in mots_de(texte) if mot_distinctif(w, frequents)}


def nombres_de(texte):
    """The numbers of a value that are worth looking for: two digits or more, not a year."""
    return {w for w in mots_de(texte) if w.isdigit() and len(w) >= 2 and not est_annee(w)}


def mots_frequents(tous):
    """The words found in many cases of the register (their title or one of their values): topic words, not signs."""
    n = len(tous)
    seuil = max(FREQUENT_MIN, FREQUENT_PART * n)
    compte = {}
    for c in tous:
        for w in set(mots_de(' '.join((c['sujet'], c['ancienne']['texte'], c['nouvelle']['texte'])))):
            compte[w] = compte.get(w, 0) + 1
    return {w for w, k in compte.items() if k >= seuil}


class Contenu:
    """The content looked at, read once: its words as a set and as a list."""

    def __init__(self, texte):
        self.liste = mots_de(texte)
        self.ensemble = set(self.liste)
        self.places = {}   # word -> its positions in the content, so a case never walks the whole content again
        for i, w in enumerate(self.liste):
            self.places.setdefault(w, []).append(i)

    def pres_de(self, nombre, mots):
        """True when `nombre` appears in the content within DISTANCE_NOMBRE words of one of `mots`."""
        for i in self.places.get(nombre, ()):
            voisins = self.liste[max(0, i - DISTANCE_NOMBRE):i + DISTANCE_NOMBRE + 1]
            if any(v in mots for v in voisins):
                return True
        return False


def plus_grand_groupe(contenu, mots):
    """The most distinct words of `mots` found within FENETRE consecutive words of the content (sorted): a value is
    carried by a passage, not by a word here and a word there in a long document."""
    places = sorted((i, w) for w in mots for i in contenu.places.get(w, ()))
    meilleur, fin = [], 0
    for debut in range(len(places)):
        while fin < len(places) and places[fin][0] - places[debut][0] < FENETRE:
            fin += 1
        groupe = {w for _, w in places[debut:fin]}
        if len(groupe) > len(meilleur):
            meilleur = sorted(groupe)
        if len(meilleur) == len(mots):
            break
    return meilleur


def preuve_valeur(valeur, contenu, frequents):
    """The words (and numbers) of one value found in the content when it hits, else []. A value hits when MOTS_MIN of its
    distinctive words (all of them when it has fewer, two at least) stand in one passage of the content, or when one
    of its numbers stands next to one of its words."""
    mots = mots_distinctifs(valeur['texte'], frequents)
    if len(mots) >= MOTS_PETIT and mots & contenu.ensemble:
        groupe = plus_grand_groupe(contenu, mots)
        if len(mots) >= MOTS_MIN and len(groupe) >= MOTS_MIN or MOTS_PETIT <= len(mots) < MOTS_MIN and len(groupe) == len(mots):
            return groupe
    trouves = sorted(mots & contenu.ensemble)
    for n in sorted(nombres_de(valeur['texte'])):
        if n in contenu.ensemble and contenu.pres_de(n, mots):
            return [n] + trouves[:2]
    return []


def preuve_cas(c, contenu, frequents):
    """(which value, the words found) when the content carries a value of the case, else None."""
    for cle, nom in (('nouvelle', 'nouvelle'), ('ancienne', 'ancienne')):
        p = preuve_valeur(c[cle], contenu, frequents)
        if p:
            return nom, p
    return None


# ---------- what is about to be written

def lire_texte(chemin):
    try:
        if os.path.getsize(chemin) > MAX_OCTETS:
            return ''
        return pathlib.Path(chemin).read_text(encoding='utf-8', errors='replace')
    except OSError:
        return ''


def epic_du_chemin(p):
    ep = chaud.epics_du_texte(chaud.norm_chemin(p) + '/')
    return ep[0] if ep else None


def absolu(p, cwd):
    return p if os.path.isabs(p) else os.path.join(cwd, p)


def positionnels(jets, apres):
    """The words after position `apres` that are not options (an option with a value is not told apart: the kit's
    scripts take their folders first)."""
    return [j for j in jets[apres + 1:] if not j.startswith('-') and j not in ('&&', '||', ';', '|', '&')]


def segments(jets):
    """The commands of a shell line, split at the control words."""
    sortie, courant = [], []
    for j in jets:
        if j in ('&&', '||', ';', '|', '&'):
            if courant:
                sortie.append(courant)
            courant = []
        else:
            courant.append(j)
    if courant:
        sortie.append(courant)
    return sortie


def fichiers_du_lot(dossier):
    """The ticket files of a lot folder (`ticket-*.md`), else its other Markdown files."""
    try:
        noms = sorted(os.listdir(dossier))
    except OSError:
        return []
    tickets = [n for n in noms if n.startswith('ticket') and n.endswith('.md')]
    return [os.path.join(dossier, n) for n in (tickets or [n for n in noms if n.endswith('.md')])]


def cibles_du_bash(commande, cwd):
    """[(content text, epic id | None, studio path | None, 'epic' | 'session')] for the watched writes of a command.
    'epic' when the epic comes from the command's own paths, 'session' when it is the one the session worked."""
    sortie = []
    for seg in segments(chaud.jetons(commande)):
        for i, j in enumerate(seg):
            base = os.path.basename(j)
            if base == 'creer_lot.py':
                if '--essai' in seg or '--fermer' in seg:
                    continue
                pos = positionnels(seg, i)
                if not pos:
                    continue
                travail = absolu(pos[0], cwd)
                dossiers = ([os.path.join(travail, '03-redaction', pos[1])] if len(pos) > 1
                            else [os.path.join(travail, '03-redaction', d) for d in sorted(
                                os.listdir(os.path.join(travail, '03-redaction')))
                                if os.path.isdir(os.path.join(travail, '03-redaction', d))])
                texte = '\n'.join(lire_texte(f) for d in dossiers for f in fichiers_du_lot(d))
                sortie.append((texte, epic_du_chemin(travail), chaud.studio_de(travail) or chaud.studio_de(cwd), 'epic'))
            elif base == 'pousser_fiche.py':
                if '--lire' in seg or '--essai' in seg:
                    continue
                pos = positionnels(seg, i)
                if not pos:
                    continue
                dossier = absolu(pos[0], cwd)
                m = chaud.EPIC_CHEMIN.search(chaud.norm_chemin(dossier) + '/')
                if not m:
                    continue
                racine = chaud.norm_chemin(dossier)[:m.end()] if chaud.norm_chemin(dossier).startswith('/') else ''
                texte = ''
                for rel in ('fiche-epic/fiche-epic.md', 'fiche-epic.md'):
                    texte += '\n' + lire_texte(os.path.join(racine, rel))
                texte += '\n' + lire_texte(os.path.join(dossier, 'fiche-epic.md'))
                sortie.append((texte, m.group(1), chaud.studio_de(dossier) or chaud.studio_de(cwd), 'epic'))
            elif base == 'acli' and seg[i + 1:i + 4] and seg[i + 1] == 'jira' and 'workitem' in seg[i + 1:i + 3] \
                    and any(x in ('create', 'edit') for x in seg[i + 1:i + 5]):
                texte = ' '.join(seg)
                if '--from-json' in seg:
                    k = seg.index('--from-json')
                    if k + 1 < len(seg):
                        texte += '\n' + lire_texte(absolu(seg[k + 1], cwd))
                sortie.append((texte, None, chaud.studio_de(cwd), 'session'))
    return sortie


def suffixe(nom, liste):
    return any(str(nom).endswith('__' + s) for s in liste)


def cibles(entree):
    nom = str(entree.get('tool_name') or '')
    t = entree.get('tool_input') if isinstance(entree.get('tool_input'), dict) else {}
    cwd = entree.get('cwd') if isinstance(entree.get('cwd'), str) else os.getcwd()
    if nom == 'Bash':
        cmd = t.get('command')
        if isinstance(cmd, str) and ('creer_lot' in cmd or 'pousser_fiche' in cmd or 'acli' in cmd):
            return cibles_du_bash(cmd, cwd)
        return []
    if suffixe(nom, JIRA_ECRITURE):
        return [(json.dumps(t, ensure_ascii=False), None, chaud.studio_de(cwd), 'session')]
    if suffixe(nom, FIGMA_ECRITURE):
        return [(json.dumps(t, ensure_ascii=False), None, chaud.studio_de(cwd), 'figma')]
    return []


# ---------- the verdict

def raison(touches, studio, registre):
    """The French reason of a refusal: each case that hit, its two dated values, the recommendation, the way out."""
    lignes = []
    for c, nom, mots in touches[:AFFICHES]:
        lignes.append(f"- {chaud.texte_cas(c, studio, registre)} (la valeur {'nouvelle' if nom == 'nouvelle' else 'ancienne'} "
                      f"est dans ce que tu envoies : {', '.join(mots)}.)")
    reste = len(touches) - AFFICHES
    if reste > 0:
        lignes.append(f"- … et {reste} autre{'s' if reste > 1 else ''}.")
    commandes = chaud.commande_trancher(studio, [c['id'] for c, _, _ in touches[:AFFICHES]])
    un = len(touches) == 1
    debut = ("Avant d'écrire hors du Studio : un conflit ouvert porte sur une valeur de ce contenu." if un else
             f"Avant d'écrire hors du Studio : {len(touches)} conflits ouverts portent sur des valeurs de ce contenu.")
    fin = ("Pose-le d'abord au PM, une question numérotée (recommandation en premier), puis relance l'envoi après sa "
           "réponse." if un else
           "Pose-les d'abord au PM, une question numérotée par conflit (recommandation en premier), puis relance "
           "l'envoi après ses réponses.")
    return f"{debut}\n" + '\n'.join(lignes) + f"\n{fin} Sa réponse s'écrit par : {commandes}."


def avertissement(touches, studio, registre):
    t = ' ; '.join(f"« {chaud.pour_le_pm(c['sujet'], studio, registre)} »" for c, _, _ in touches[:AFFICHES])
    return f"Valeur encore en attente du client : {t}. Ce qui part reprend peut-être une valeur qu'il n'a pas encore confirmée."


def traiter(entree):
    cfg = chaud.reglages()
    if cfg is None or cfg.get('conflits_arret') is False:
        return None
    cs = cibles(entree)
    if not cs:
        return None
    sid = str(entree.get('session_id') or '')
    etat = chaud.lire_etat(sid) if chaud.SESSION_ID.match(sid) else {}
    registre = chaud.registre_module()
    avis_pm, avis_client = [], []
    studio_final = None
    for texte, epic, studio, genre in cs:
        if not texte or not texte.strip():
            continue
        if genre in ('session', 'figma'):
            # the epic the session worked last, in its Studio; Jira without any: every epic of the Studio
            if etat.get('derniere_epic') and (not studio or not etat.get('studio') or etat['studio'] == studio):
                epic, studio = etat['derniere_epic'], etat.get('studio') or studio
            elif genre == 'figma':
                continue
        if not studio:
            continue
        r = registre.lire_fichier(registre.chemin_du_studio(studio))
        lies = registre.rattaches(registre.groupes(studio))    # a grouped duplicate is its main case's, never stopped apart
        ouverts = [c for c in r['cas'] if c['etat'] == 'ouvert' and c['id'] not in lies]
        if epic:
            ouverts = [c for c in ouverts if c['file']['epic'] == epic]
        else:
            ouverts = [c for c in ouverts if c['file']['epic'] != registre.TRANSVERSE]
        if not ouverts:
            continue
        frequents = mots_frequents(r['cas'])
        contenu = Contenu(texte)
        for c in sorted(ouverts, key=lambda c: chaud.date_cas(c, registre)):
            p = preuve_cas(c, contenu, frequents)
            if p:
                (avis_client if c['file']['attend'] else avis_pm).append((c, p[0], p[1]))
                studio_final = studio
    if avis_pm:
        print(json.dumps({'hookSpecificOutput': {'hookEventName': 'PreToolUse', 'permissionDecision': 'deny',
                                                  'permissionDecisionReason': raison(avis_pm, studio_final, registre)}},
                         ensure_ascii=False))
    elif avis_client:
        print(json.dumps({'hookSpecificOutput': {'hookEventName': 'PreToolUse',
                                                  'additionalContext': avertissement(avis_client, studio_final, registre)}},
                         ensure_ascii=False))
    return avis_pm, avis_client


def main():
    entree = json.loads(sys.stdin.read() or '{}')
    if isinstance(entree, dict):
        traiter(entree)


if __name__ == '__main__':
    try:
        main()
    except Exception:   # fail open: a hook never breaks a tool call
        pass
    sys.exit(0)
