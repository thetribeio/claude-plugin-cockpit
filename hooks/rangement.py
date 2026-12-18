#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Rangement: the finished one-action sessions are archived without the PM, the dialogue sessions never.

    python3 rangement.py lister [--heures N] [--json]   # dry run: every open session, kept or to archive, and why
    python3 rangement.py calculer                       # writes ~/Mon Studio/.parc/rangement.json (run detached)
    python3 rangement.py hook                           # UserPromptSubmit: keeps the list fresh, the pass, the reminder
    python3 rangement.py proposer [--apercu]            # what this session would get now (--apercu: noted nowhere)
    python3 rangement.py confirmer [--max N]            # before archiving: the list checked again, noted in ranger.json

The list is computed without a model, from the app's session cards and the transcripts (parc.py). A session is
archived only when ALL of these hold; the first one that fails is the reason it stays:
  - it was started by another session (`spawnedFrom`), or its brief carries the marker « [jetable] »; since 0.1.7 a
    session the PM opened himself is judged the same way; since 0.1.9 a precise task goes without asking after 7 idle
    days, a main thread (he wrote in it on 4 different days or more) is only ever put to him, after 24 h (PM, Q5,
    2026-12-16);
  - its title does not start with « 📬 », it is not pinned, not exempted in the app; moved to the top level
    (`lineageDetached`, « fil rouge ») or not, a session started by another one follows the same rule (PM, 2026-11-30);
  - the PM never wrote in it, or, for a session started by another one, Claude answered his last message after it
    (PM, 2026-11-17: « les ranger aussi »);
  - its turn is over and its last message asks nothing (no « À trancher », « Encore ouvert », final question mark,
    open menu or app card question, action awaited), and it has no line on the board. A last message that ends with
    « Rien à faire de ton côté » (or « Rien d'autre à faire de ton côté ») prevails over the app's summary
    (`needs_action`), the priority of its words and its line on the board (PM, 2026-11-30: he answers in the session
    that asks him, nothing is sent back to the mother); an open question, a menu or a card still keeps it;
  - a question left unanswered for 14 days no longer hides the session: it is put to the PM with what it asked, never
    archived without asking (PM, Q4, 2026-12-16);
  - its last message announces no suite (« reste à jouer avec toi », « je le ferai à la prochaine passe »,
    « mi-février », SUITE_MOTS), even when it ends with « Rien à faire de ton côté »: such a session is kept 7 days, then
    only put to the PM as a question, and its mother waits for it (PM, Q1, 2026-12-15: « travail fini », not « tour
    fini », after two recette sessions archived on 2026-12-12 with a manual pass still to play);
  - its turn is read even when Mon Studio does not show it (a project the PM hid, `projets_masques`): no doubt kept
    for that alone (PM, 2026-11-30);
  - no activity for `rangement_heures` hours (2 by default since 0.3.35, 24 before; cockpit.json);
  - it did not work on the ready-to-dev tickets of an epic (backlog plugin, folder `.../<epic>/pret-a-dev/`) whose
    tickets are not yet pushed to Jira, that is `pret-a-dev/05-jira/cles-jira.json` is missing, and it did not use the
    backlog plugin (`backlog:` skill, agent or command) without citing any epic folder (an epic sheet waiting for its
    review, PM 2026-11-25) (PM, 2026-11-24:
    « je garde toutes ces micro-sessions par EPIC tant qu'elles ne sont pas poussées sur JIRA »); the epics of a
    session are the `/pret-a-dev` paths of its tool calls, an epic folder that no longer exists keeps nothing;
  - its work folder has nothing unsaved and is not shared with an open session, and, for a worktree, every line of
    its branch reached main (archive_check.py, the same check as `confirmer`: such a session is kept from the list
    itself, instead of being proposed every day and refused at the yes);
  - no session it started is still under way.
Any doubt (unreadable card, transcript or folder) keeps the session.

Who archives: the PM, from the board (PM, Q5, 2026-11-18). The app refuses `archive_session` in a scheduled run nobody
opened (tried 2026-11-16: « needs a person's approval, and nobody has opened this scheduled run »), and in auto mode it
refuses it too when the order comes from a hook's text handed to an unrelated session (2026-11-18, twice on the same
session: « judged dangerous »). So nothing here hands an order to a session any more: the list is a line of Mon Studio,
« N sessions finies à ranger », whose « Ranger » button copies a request in the PM's words (parc.texte_a_ranger) that he
pastes in a session of his; his message is his consent. Since 0.2.1 (PM, 2026-12-18) nothing is ever listed in a
working session: under the standing agreement (`rangement_sans_demander`, off by default) the finished precise work
goes at the PM's message, at most once an hour, from 8 to 20 h, the session archiving it without a word; what needs
his opinion waits in the block « Sessions à archiver » of Mon Studio, where a line unfolds what the session asked and
« Garder » leaves it alone 30 days; at most every 14 days, when 10 sessions or more wait there, one line in a session
links the block (off with `rangement_propose: false`). Until 0.2.0 the hook asked a numbered question once a day, with
a line per session (Q7, 2026-11-25): intrusive in the middle of a subject. The sessions of a click or a pass are noted
in .parc/ranger.json, and once archived they move to `rangees` of rangement.json, which the page shows as « Rangées
aujourd'hui ». The stopped sessions the PM gave up (« Abandonner », .parc/abandonnees.json) join the block. Off with
`install.py switch rangement off` (`"rangement_auto": false`), and silent once Mon Studio is disabled. Nothing here writes
~/.claude/settings.json.
"""
import argparse
import datetime
import importlib.util
import json
import os
import pathlib
import re
import subprocess
import sys
import time

HERE = pathlib.Path(__file__).resolve().parent
PLUGIN_ROOT = HERE.parent
PARC_SOURCE = PLUGIN_ROOT / 'skills' / 'mon-studio' / 'scripts' / 'parc.py'
MON_STUDIO = pathlib.Path(os.environ.get('MON_STUDIO', str(pathlib.Path.home() / 'Mon Studio')))
INTERNAL = MON_STUDIO / '.parc'
STATE = INTERNAL / 'cockpit.json'
OUT = INTERNAL / 'rangement.json'
LOCK = INTERNAL / 'rangement.lock'

HEURES_DEFAUT = 2          # idle hours before a finished session goes (PM, 2026-11-30: « peu après », 24 until 0.3.34)
RECALCUL_S = 3600          # the list is recomputed at most every hour, in the background
RANGER_CLICS = INTERNAL / 'ranger.json'   # written by the connector: the sessions of a « Ranger » click
GARDER_RANGEES_J = 30
MARQUEUR = '[jetable]'
BOITE = '📬'
QUESTION_MOTS = re.compile(r"(?im)^\W*(?:à trancher|a trancher|encore ouvert|to decide|still open)\b")
# Work the session itself says is left: not finished, kept.
# Gestures the message hands to the PM (« Tes gestes », « À toi de jouer »): an action awaited, kept.
GESTES_MOTS = re.compile(r"(?i)\b(?:tes gestes|ton geste|à toi de jouer|a toi de jouer|your move|your next step)\b")
EPIC_FICHE = 'fiche-epic'                # the epic sheet's folder, before any ready-to-dev ticket (PM, 2026-11-25)
EPIC_DOSSIER = 'pret-a-dev'               # the backlog plugin's working folder of an epic
EPIC_POUSSE = pathlib.PurePosixPath('05-jira', 'cles-jira.json')   # written by creer_lot.py once pushed
BACKLOG_SANS_EPIC = '<backlog>'          # backlog plugin used, no epic folder cited: kept, nothing pushed is known
EPIC_CANDIDATS_MAX = 40                   # starts tried per path found: the reading stays bounded
RESTE_MOTS = re.compile(r"(?i)\b(?:encore à faire|reste à faire|il reste à|still to do|left to do)\b")
# Work the last message announces for later, with the PM or by the session itself (PM, Q1, 2026-12-15, after two
# recette sessions archived on 2026-12-12 whose message laid out a manual pass « à jouer avec toi », yet ended with
# « Rien à faire de ton côté »). Such a session is kept SUITE_JOURS days, then only put to the PM as a question.
# Bare day names are left out: « lundi » alone was a false alarm in 3 finished sessions out of 35 (2026-12-15).
SUITE_MOTS = re.compile(
    r"(?i)\b(?:avec toi|(?:jouer|créer|faire|tester) ensemble|à jouer\b|reste(?:nt)? à (?:jouer|poser|trancher|faire|créer|vérifier)"
    r"|je (?:te |le |la |les |l['’])?(?:ferai|reporte|reporterai|transmets|transmettrai|vérifie|vérifierai|revérifierai"
    r"|reprendrai|relancerai|dirai)\b|à la prochaine passe|dis-moi «|prochains? relevés?"
    r"|mi-(?:janvier|février|mars|avril|mai|juin|juillet|août|septembre|octobre|novembre|décembre)"
    r"|plan de (?:ta|la) passe|passe manuelle|pas (?:encore )?commencée?s?\b"
    r"|with you\b|i will (?:check|do|send|report)|still to (?:play|run|test))")
SUITE_JOURS = 7
QUESTION_JOURS = 14        # days before a session whose question stayed unanswered is put to the PM (PM, Q4, 2026-12-16)
FIL_ROUGE_JOURS = 4        # a session the PM wrote in on that many different days is a main thread, not a precise task
TACHE_PM_JOURS = 7         # idle days before a precise task the PM opened goes without asking (PM, Q5, 2026-12-16)
HEURES_OUVERTE_PM = 24     # idle hours before a session the PM opened is put to him (PM, Q3, 2026-12-15)
# The closing line of the PM's format (rule 9): the message asks nothing outside its numbered questions. Only the full
# sentence ending the message counts, with at most « pour l'instant » around it: not under a condition (« Si…, rien à
# faire de ton côté »), nor with an exception (« …, sauf Q22 »).
RIEN_A_FAIRE = re.compile(r"(?i)\brien\s+(?:de\s+nouveau\s+|d['’]autre\s+)?à\s+faire\s+de\s+ton\s+côté\b"
                          r"|\bnothing\s+(?:else\s+)?(?:to\s+do|needed|required)\s+(?:on|from)\s+your\s+(?:side|end)\b"
                          # « Rien à trancher de plus à ce stade. »: the same closing, said about the decisions.
                          r"|\brien\s+(?:de\s+plus\s+|d['’]autre\s+)?à\s+(?:trancher|décider|valider|arbitrer)(?:\s+de\s+plus)?\b"
                          r"|\bnothing\s+(?:else\s+)?to\s+(?:decide|validate)\b")
RIEN_AUTOUR = re.compile(r"(?i)^(?:[\s,]*(?:pour\s+l['’]instant|pour\s+le\s+moment|d['’]ici\s+là|à\s+ce\s+stade"
                         r"|maintenant|aujourd['’]hui|ici|dans\s+cette\s+session|for\s+now))*[\s,.!…]*$")


def finit_par_rien_a_faire(texte):
    """True when the message ends with « Rien à faire de ton côté » (or « Rien d'autre… »), said plainly."""
    paragraphes = [p for p in re.split(r'\n\s*\n', texte or '') if p.strip()]
    if not paragraphes:
        return False
    lignes = [l for l in re.sub(r'[*_`>#]', '', paragraphes[-1]).splitlines() if l.strip()]
    derniere = lignes[-1].strip(' \t-–—•·') if lignes else ''
    m = None
    for m in RIEN_A_FAIRE.finditer(derniere):
        pass
    if m is None:
        return False
    avant = re.split(r'[.!?…]\s+', derniere[:m.start()])[-1]
    apres = derniere[m.end():]
    # « Rien à faire de ton côté : tout est au Studio. » counts; « …, sauf Q22 » or « … si le lien marche » does not.
    explique = re.match(r'\s*[:—–(]', apres) and not RIEN_SAUF.search(apres)
    return bool(RIEN_AUTOUR.match(avant) and (RIEN_AUTOUR.match(apres) or explique))


RIEN_SAUF = re.compile(r"(?i)\b(?:sauf|hormis|excepté|à\s+part|mais|si|tant\s+que|except|unless|but|if)\b|\?")


def lire_json(chemin, defaut=None):
    try:
        return json.loads(pathlib.Path(chemin).read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return defaut


def ecrire_atomique(chemin, objet):
    chemin = pathlib.Path(chemin)
    tmp = chemin.with_suffix(chemin.suffix + '.tmp')
    tmp.write_text(json.dumps(objet, ensure_ascii=False, indent=1), encoding='utf-8')
    os.replace(tmp, chemin)


def reglages():
    """(allumé, heures): off when Mon Studio is not installed, disabled, or `rangement_auto` is false."""
    etat = lire_json(STATE)
    if not isinstance(etat, dict) or etat.get('disabled'):
        return False, HEURES_DEFAUT
    h = etat.get('rangement_heures')
    heures = h if isinstance(h, (int, float)) and not isinstance(h, bool) and h > 0 else HEURES_DEFAUT
    return etat.get('rangement_auto') is not False, heures


def charger_parc():
    spec = importlib.util.spec_from_file_location('parc_rangement', PARC_SOURCE)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


# --- the verdict, on plain facts (tested one guard at a time) --------------------------------------------------

BLOC_OUVERT = re.compile(r"(?i)(?:à trancher|a trancher|encore ouvert)\b")
LIEN_SESSION = re.compile(r"\]\(#(local_[\w-]+)\)")
RENVOI_MOTS = re.compile(r"(?i)\b(?:réponds|répondre|relises|posée?s?)\b")
OPTION = re.compile(r"(?m)^\W*\d\)\s")


def question_ailleurs(f):
    """True when all the message leaves open is asked in another session, still open, that it links to (« Q43 : réponds
    dans [titre](#local_…) »): the PM answers there, this one has nothing left (PM, 2026-12-16). Each question of the
    block must carry its link and a word that sends him there, and none its own options; any doubt is a question."""
    texte = f.get('texte') or ''
    debuts = list(BLOC_OUVERT.finditer(texte))
    if not debuts:
        return False
    bloc = texte[debuts[0].start():]
    if OPTION.search(bloc) or bloc.rstrip(' *_.)').endswith('?'):
        return False
    morceaux = re.split(r'(?m)^(?=\s*(?:[-*•]\s+)?\**[A-Z]{1,2}\d+\b)|^(?=\s*[-•]\s)', bloc)
    entete, morceaux = morceaux[0], [m for m in morceaux[1:] if m.strip()]
    if not morceaux:
        morceaux = [entete]
    elif len(re.sub(r'\W', '', BLOC_OUVERT.sub('', entete))) > 0:
        return False
    ouvertes = f.get('ouvertes') or ()
    for m in morceaux:
        liens = LIEN_SESSION.findall(m)
        if not liens or not RENVOI_MOTS.search(m) or any(l == f.get('id') or l not in ouvertes for l in liens):
            return False
    return True


# A sentence of an « À trancher » section that asks nothing (« Rien à trancher de plus à ce stade. », « Aucune. »):
# the heading alone is not a question (PM, 2026-12-17: 19 sessions read « attend une réponse de toi » when they said
# there was nothing left to decide).
RIEN_A_TRANCHER = re.compile(r"(?i)\brien\s+(?:de\s+plus\s+|d['’]autre\s+)?(?:à\s+(?:trancher|décider|valider|arbitrer|faire)"
                             r"|pour\s+(?:toi|le\s+moment))\b|\baucune?\b|\bnone\b"
                             r"|\bnothing\s+(?:else\s+)?to\s+(?:decide|do)\b|\bpas\s+(?:de\s+question|à\s+trancher)\b")


def gestes_sous_a_trancher(items):
    """The unnumbered lines of an « À trancher » section that still ask something of the PM (read, check): the lines
    left once the sentences that say « nothing to decide » are removed."""
    restes = []
    for it in items:
        if it.get('num'):
            continue
        phrases = re.split(r'(?<=[.!?…])\s+', re.sub(r'[*_`>#]', '', it.get('suite') or '').strip())
        # A short sentence only: « Aucune question, mais relis le devis. » still hands him something.
        restes += [p for p in phrases if p.strip() and not (RIEN_A_TRANCHER.search(p) and len(p.split()) <= 9
                                                              and not RIEN_SAUF.search(p))]
    return restes


def nature_attente(f, parc=None):
    """'question' when an answer from the PM is awaited (a numbered question, a box, a final « ? »), 'geste' when
    the message hands him something to do or read without asking, None when nothing awaits him. Only 'question' may be
    called « attend une réponse »."""
    texte = f.get('texte') or ''
    if f.get('carte') or f.get('encadre'):
        return 'question'
    if not GESTES_MOTS.search(texte) and question_ailleurs(f):
        return None
    rien = finit_par_rien_a_faire(texte)
    if parc is not None and texte:
        items, ouverts = parc.a_trancher(texte)
        if ouverts or any(it.get('num') for it in items):
            return 'question'
        # « À trancher » with only « Aucune. » or « Rien à trancher de plus » under it: the session says it is empty.
        if QUESTION_MOTS.search(texte) and items and not gestes_sous_a_trancher(items) \
                and not re.search(r"(?im)^\W*(?:encore ouvert|still open)\b", texte):
            rien = True
    if rien and parc is not None and texte and parc.demande_sous_rien(texte):
        return 'question'   # « Tu valides ? » said in prose above a closing « Rien à faire » : the ask wins
    if not rien and (f.get('besoin') or f.get('prio') in (1, 2, 3, 4)):
        return 'question' if f.get('prio') in (1, 2) or f.get('besoin') else 'geste'
    if QUESTION_MOTS.search(texte):
        # « Encore ouvert : l'étape 3 » (no number) is a question; so is any heading when the parc cannot be read.
        if parc is None or re.search(r"(?im)^\W*(?:encore ouvert|still open)\b", texte):
            return 'question'
        # Under « À trancher », no numbered question (read above): what is left is a gesture, or nothing.
        if gestes_sous_a_trancher(parc.a_trancher(texte)[0]):
            return 'geste'
    if GESTES_MOTS.search(texte):
        return 'geste'
    paragraphes = [p for p in re.split(r'\n\s*\n', texte) if p.strip()]
    if paragraphes and re.sub(r"[\s*_`)\]»\"”'.]+$", '', paragraphes[-1]).endswith('?'):
        return 'question'
    return None


def a_une_question(f, parc=None):
    """True when the last message awaits something from the PM, an answer or a gesture (see nature_attente). A message
    that ends with « Rien à faire de ton côté » prevails over the app's summary (`besoin`) and the priority of its words
    (`prio`): both read « en attente » into messages that close that way (PM, 2026-11-30)."""
    return nature_attente(f, parc) is not None


def juger(f, heures, maintenant, parc=None):
    """(True, why) to archive, or (False, why) to keep. `f`: the facts of one open session (see faits)."""
    titre = f.get('titre') or ''
    if titre.lstrip().startswith(BOITE):
        return False, 'titre « 📬 » : boîte du PM'
    if f.get('epinglee'):
        return False, 'épinglée'
    if f.get('exemptee'):
        return False, "exclue de l'archivage dans l'app"
    # Moved to the top level (`detachee`, « fil rouge »): the same rule as any session started by another one
    # (PM, 2026-11-30); until 0.3.34 it was kept for that alone.
    if f.get('humains') is None:
        return False, 'transcript illisible : doute'
    # A session the PM opened himself (or a « [jetable] » one he wrote in) follows the same guards since 0.1.7, and is
    # only ever put to him as a question (PM, Q3, 2026-12-15, his Q11 of 2026-12-10); until then it never moved.
    if f['humains'] > 0 and not f.get('repondu'):
        return False, 'le dernier message du PM attend la réponse de Claude'
    etat = f.get('etat')
    if etat != 'attend':
        return False, {'travaille': 'Claude travaille', 'suspens': 'en suspens (outil, menu ou autorisation)',
                       'erreur': 'arrêtée sur une erreur', 'main': 'un message attend la réponse de Claude'
                       }.get(etat, 'état du tour inconnu : doute')
    dort = question_dormante(f, maintenant, parc)
    attente = None if dort else nature_attente(f, parc)
    if attente == 'question':
        return False, 'question ouverte : elle attend une réponse du PM'
    if attente:
        return False, 'geste demandé au PM (lire, vérifier), sans question : elle n’attend pas de réponse'
    if RESTE_MOTS.search(f.get('texte') or ''):
        return False, 'son dernier message dit qu’il reste du travail'
    if f.get('au_tableau') and not dort and not finit_par_rien_a_faire(f.get('texte')) and not question_ailleurs(f):
        return False, 'ligne ouverte au tableau'
    inactif = maintenant - (f.get('activite') or maintenant)
    suite = suite_annoncee(f.get('texte'))
    if suite and inactif < SUITE_JOURS * 86400:
        return False, f'son dernier message annonce une suite (« {suite} ») : gardée {SUITE_JOURS} jours'
    seuil = heures
    if ouverte_par_pm(f):
        seuil = max(heures, TACHE_PM_JOURS * 24 if tache_du_pm(f) else HEURES_OUVERTE_PM)
    if inactif < seuil * 3600:
        return False, f'active il y a {fmt_h(inactif)} (seuil {fmt_h(seuil * 3600)})'
    if 'epic_attente' in f:
        if f['epic_attente'] is None:
            return False, "dossiers d'epic illisibles : doute"
        if f['epic_attente'] == BACKLOG_SANS_EPIC:
            return False, "écriture de backlog (plugin backlog) : rien de poussé dans Jira n'est connu"
        if f['epic_attente']:
            return False, f"tickets de l'epic {f['epic_attente']} pas encore poussés dans Jira"
    if f.get('dossier_sale') is None:
        return False, 'dossier de travail illisible : doute'
    if f['dossier_sale']:
        return False, 'fichiers non enregistrés dans son dossier de travail'
    if f.get('dossier_partage'):
        return False, 'partage son dossier de travail avec une session ouverte'
    if f.get('worktree_refus'):
        return False, f['worktree_refus']
    if f.get('filles_en_route'):
        return False, 'une session lancée par elle est encore en route'
    origine = 'ouverte par toi' if ouverte_par_pm(f) else (
        f"lancée par « {f['parent_titre']} »" if f.get('parent_titre') else (
            'marquée [jetable]' if f.get('jetable') else 'lancée par une autre session'))
    if dort:
        return True, f'{origine}, {dort}, inactive depuis {fmt_h(inactif)}'
    return True, f'{origine}, rapport rendu, rien à trancher, inactive depuis {fmt_h(inactif)}'


def fmt_h(s):
    h = s / 3600
    return f'{round(h)} h' if h < 48 else f'{round(h / 24)} j'


def ouverte_par_pm(f):
    """True for a session the PM opened himself, or a « [jetable] » one he went on writing in."""
    return not f.get('parent') and (not f.get('jetable') or (f.get('humains') or 0) > 0)


def fil_rouge(f):
    """True for a session the PM comes back to: he wrote in it on FIL_ROUGE_JOURS different days, or Mon Studio lists it
    as a main thread. On his 112 open sessions of 2026-12-16 the precise tasks held in 1 to 3 days."""
    return bool(f.get('fil_rouge')) or (f.get('jours_pm') or 0) >= FIL_ROUGE_JOURS


def tache_du_pm(f):
    """True for a precise task the PM opened himself: it goes without asking once finished, a main thread never does
    (PM, Q5, 2026-12-16). Unknown days are a doubt, so not a task."""
    return ouverte_par_pm(f) and f.get('jours_pm') is not None and not fil_rouge(f)


def suite_annoncee(texte):
    """The first words of the last message that announce work still to play (« reste à jouer avec toi », « je le
    ferai à la prochaine passe », « mi-février »), or ''. « Rien à faire de ton côté » does not cancel them."""
    texte = texte or ''
    m = SUITE_MOTS.search(texte)
    if not m:
        return ''
    # A few words from the match on, up to the end of its sentence, so that the PM reads what is still to play.
    bout = re.split(r'[.!?\n]', texte[m.start():m.start() + 60])[0]
    if m.start() + 60 < len(texte) and len(bout) >= 60 - 1:
        bout = bout.rsplit(' ', 1)[0]
    bout = ' '.join(re.sub(r'[«»*_`]', ' ', bout).split())
    return bout or ' '.join(m.group(0).split())


def court(t, n=90):
    t = ' '.join(re.sub(r'[*_`«»#]', ' ', re.sub(r'\]\([^)]*\)', ' ', str(t or '').replace('[', ' '))).split())
    return t if len(t) <= n else t[:n].rsplit(' ', 1)[0] + '…'


def ce_qui_attend(texte):
    """The sentence of an unnumbered message that asks the PM something: its last question, else the line of the words
    that ask (« dis-moi », « tes gestes »); '' when there is none."""
    phrases = [p.strip() for p in re.split(r'(?<=[.!?])\s+|\n+', texte or '') if p.strip()]
    demandes = [p for p in phrases if re.sub(r'[\s*_`)»"]+$', '', p).endswith('?')]
    if not demandes:
        demandes = [p for p in phrases if len(p) > 15 and (QUESTION_MOTS.search(p) or GESTES_MOTS.search(p))]
    return court(demandes[-1]) if demandes else ''


def question_dormante(f, maintenant, parc=None):
    """What a session has been asking the PM for QUESTION_JOURS days without an answer, or ''. Such a session is never
    archived without asking; the daily question reminds him what it wanted (PM, Q4, 2026-12-16)."""
    if maintenant - (f.get('activite') or maintenant) < QUESTION_JOURS * 86400 or not a_une_question(f, parc):
        return ''
    titres = []
    if parc is not None and f.get('texte'):
        numerotees, _ = parc.a_trancher(f['texte'])
        titres = [' '.join(re.sub(r'[*_`«»]', ' ', str(q.get('titre') or '')).split()) for q in numerotees]
        titres = [t for t in titres if t]
    if not titres:
        rappel = ce_qui_attend(f.get('texte')) or court(f.get('besoin_texte'))
        return 'sa question ou le geste demandé est resté sans réponse' + (f' (« {rappel} »)' if rappel else '')
    titre = court(titres[0])
    n = len(titres) - 1
    return f"sa question est restée sans réponse (« {titre} »" + (
        f", et {n} autre{'s' if n > 1 else ''}" if n else '') + ')'


def motif_question(f, maintenant=None, parc=None):
    """'' when the session may go without asking; otherwise why it is only ever put to the PM as a question
    (PM, Q1 and Q3, 2026-12-15)."""
    dort = question_dormante(f, maintenant, parc) if maintenant is not None else ''
    if dort:
        return dort
    suite = suite_annoncee(f.get('texte'))
    if suite:
        return f'son dernier message annonçait une suite (« {suite} »)'
    if fil_rouge(f):
        return 'fil rouge, tu y es revenu plusieurs jours'
    if ouverte_par_pm(f) and not tache_du_pm(f):
        return 'ouverte par toi'
    return ''


# --- the facts, from the app's cards and the transcripts ----------------------------------------------------------

def humains_et_marqueur(chemin, parc, jours=None):
    """(messages typed by the PM, brief carries the marker, Claude answered the PM's last message after it), or
    (None, False, False) when the transcript is unreadable.
    The first message is the brief: written by the session that started this one (origin not « human »), or pasted
    by the PM when it carries the marker. Any other human message is the PM talking to the session. `jours`: a set that
    receives the days the PM wrote on (his local dates)."""
    humains, premier, marque, repondu = 0, True, False, True
    try:
        with open(chemin, encoding='utf-8') as fh:
            for ligne in fh:
                try:
                    o = json.loads(ligne)
                except ValueError:
                    continue
                if o.get('type') == 'assistant':
                    m = o.get('message') or {}
                    if m.get('model') != '<synthetic>' and parc.texte_de(m.get('content')).strip():
                        repondu = True
                    continue
                if o.get('type') != 'user' or o.get('isMeta'):
                    continue
                contenu = (o.get('message') or {}).get('content')
                if isinstance(contenu, list) and any(isinstance(b, dict) and b.get('type') == 'tool_result'
                                                     for b in contenu):
                    continue
                texte = parc.texte_de(contenu)
                if premier:
                    premier = False
                    marque = MARQUEUR in texte
                    if marque:
                        continue
                if (o.get('origin') or {}).get('kind') == 'human' and texte.strip():
                    humains += 1
                    repondu = False
                    if jours is not None:
                        jours.add(jour_local(o.get('timestamp')))
    except OSError:
        return None, False, False
    return humains, marque, repondu


def jour_local(horodatage):
    """The local date of a transcript timestamp; itself when unreadable (it then counts as a day of its own)."""
    try:
        d = datetime.datetime.fromisoformat(str(horodatage).replace('Z', '+00:00'))
        return d.astimezone().date().isoformat()
    except ValueError:
        return str(horodatage)


def _chaines(o):
    """Every string of a tool call's input (nested)."""
    if isinstance(o, str):
        yield o
    elif isinstance(o, dict):
        for v in o.values():
            yield from _chaines(v)
    elif isinstance(o, list):
        for v in o:
            yield from _chaines(v)

def dossiers_epic(texte, cwd):
    """The epic folders (the part before `/pret-a-dev`) named in one string, only those that exist on disk. The path may
    hold spaces and parentheses (Drive): every start that follows a space, a quote or « = » is tried, the earliest
    existing one wins. A relative path is resolved against the session's folder."""
    texte = texte.replace('\\ ', ' ')
    trouves = []
    for m in re.finditer(r'/(' + EPIC_DOSSIER + '|' + EPIC_FICHE + r')(?![\w.-])', texte):
        avant = texte[:m.start()]
        debuts = [0] + [i + 1 for i, c in enumerate(avant) if c in ' \t\n\'"=:,(']
        debuts = [d for d in debuts if d < len(avant)][-EPIC_CANDIDATS_MAX:]
        for d in debuts:
            cand = avant[d:].strip().rstrip('/')
            if not cand:
                continue
            if not cand.startswith('/'):
                if not cwd:
                    continue
                cand = os.path.join(cwd, cand)
            cand = os.path.normpath(cand)
            if os.path.isdir(os.path.join(cand, m.group(1))):
                trouves.append(cand)
                break
    return trouves

def backlog_utilise(o):
    """True when one transcript entry uses the backlog plugin: a `backlog:` skill or agent called by Claude, or a
    `/backlog:` command in a user message (the brief included)."""
    if o.get('type') == 'assistant':
        for b in ((o.get('message') or {}).get('content') or []) if isinstance((o.get('message') or {}).get('content'),
                                                                                list) else []:
            if isinstance(b, dict) and b.get('type') == 'tool_use' and isinstance(b.get('input'), dict):
                v = b['input'].get('skill') if b.get('name') == 'Skill' else (
                    b['input'].get('subagent_type') if b.get('name') == 'Agent' else None)
                if isinstance(v, str) and v.startswith('backlog:'):
                    return True
        return False
    if o.get('type') == 'user':
        contenu = (o.get('message') or {}).get('content')
        textes = [contenu] if isinstance(contenu, str) else [b.get('text') for b in contenu or []
                                                                 if isinstance(b, dict) and b.get('type') == 'text']
        return any(isinstance(t, str) and re.search(r'(?<![\w/])/backlog:[a-z]', t) for t in textes)
    return False


def epic_en_attente(chemin, cwd):
    """The name of an epic folder this session worked in whose tickets are not pushed to Jira yet (no
    `pret-a-dev/05-jira/cles-jira.json`); BACKLOG_SANS_EPIC when it used the backlog plugin without citing any epic
    folder (an epic sheet waiting for its review, PM 2026-11-25: « elles, il ne faut pas y toucher »); '' when there is
    none; None when the transcript is unreadable (doubt)."""
    epics = set()
    backlog = False
    try:
        with open(chemin, encoding='utf-8') as fh:
            for ligne in fh:
                if not backlog and 'backlog:' in ligne:
                    try:
                        backlog = backlog_utilise(json.loads(ligne))
                    except ValueError:
                        pass
                if (EPIC_DOSSIER not in ligne and EPIC_FICHE not in ligne) or '"tool_use"' not in ligne:
                    continue
                try:
                    o = json.loads(ligne)
                except ValueError:
                    continue
                contenu = (o.get('message') or {}).get('content') if o.get('type') == 'assistant' else None
                for b in contenu if isinstance(contenu, list) else []:
                    if isinstance(b, dict) and b.get('type') == 'tool_use':
                        for t in _chaines(b.get('input')):
                            if EPIC_DOSSIER in t or EPIC_FICHE in t:
                                epics.update(dossiers_epic(t, cwd))
    except OSError:
        return None
    for e in sorted(epics):
        if not os.path.isfile(os.path.join(e, EPIC_DOSSIER, *EPIC_POUSSE.parts)):
            return os.path.basename(e)
    return BACKLOG_SANS_EPIC if backlog and not epics else ''

def dossier_sale(chemin):
    """True: uncommitted files; False: clean or no folder of its own; None: unreadable (doubt)."""
    if not chemin or not os.path.isdir(chemin):
        return False
    try:
        r = subprocess.run(['git', '-C', chemin, 'status', '--porcelain'], capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.TimeoutExpired):
        return None
    if r.returncode != 0:
        return None
    return bool(r.stdout.strip())


ARCHIVEE = re.compile(r'(?<!\\)"isArchived"\s*:\s*true')


def cartes_brutes(parc):
    """sessionId → the app's card (the raw JSON), open sessions only."""
    sortie = {}
    for dossier in parc.dossiers_app():
        for chemin in dossier.glob('local_*.json'):
            try:   # cards weigh megabytes: an archived one is set aside before it is parsed
                brut = chemin.read_text(encoding='utf-8')
                o = None if ARCHIVEE.search(brut) else json.loads(brut)
            except (OSError, ValueError):
                continue
            if isinstance(o, dict) and o.get('sessionId') and not o.get('isArchived'):
                sortie[o['sessionId']] = o
    return sortie


def fils_declares(parc, cache):
    """The sessions Mon Studio holds as main threads by name: its local list and the « piliers » of the foremen."""
    sources = lire_json(parc.FILS_ROUGES, [])
    sources = list(sources) if isinstance(sources, list) else []
    try:
        sources += [x for c in parc.chantiers_actifs(parc.fiches(cache)) for x in (c.get('piliers') or [])]
    except Exception:   # noqa: BLE001 (an unreadable mirror never breaks the list)
        pass
    return {x.get('sessionId') if isinstance(x, dict) else x for x in sources if isinstance(x, (dict, str))}


def releve(maintenant, parc=None):
    """[(facts, archive?, why)] for every open session that is not a scheduled run, and the board's facts."""
    parc = parc or charger_parc()
    cache = parc.charger_cache()
    e = parc.construire(7, 7, maintenant, cache)
    cartes = cartes_brutes(parc)
    lues = {s['id']: s for s in e['_sessions']}
    au_tableau = set()
    for l in (e.get('tableau') or []) + (e.get('anciennes') or []):
        for k in ('ouvrir', 'cle', 'session'):
            v = l.get(k)
            if isinstance(v, str) and v.startswith('local_'):
                au_tableau.add(v)
    index = parc.index_transcripts()
    dossiers = {}
    for sid, o in cartes.items():
        for p in {o.get('worktreePath'), o.get('cwd')} - {None, ''}:
            dossiers.setdefault(os.path.normpath(p), set()).add(sid)
    filles = {}
    for sid, o in cartes.items():
        mere = (o.get('spawnedFrom') or {}).get('sessionId')
        if mere:
            filles.setdefault(mere, []).append(sid)
    rouges = fils_declares(parc, cache)
    faits_de = {}
    for sid, o in cartes.items():
        if o.get('scheduledTaskId'):
            continue
        s = lues.get(sid) or {}
        chemin = s.get('chemin') or index.get(o.get('cliSessionId') or '')
        if not s and chemin:
            s = tour_hors_page(parc, chemin, cache, maintenant)
        jours = set()
        humains, marque, repondu = humains_et_marqueur(chemin, parc, jours) if chemin else (None, False, False)
        mere = (o.get('spawnedFrom') or {}).get('sessionId')
        wt = o.get('worktreePath')
        resume = o.get('postTurnSummary') or {}
        faits_de[sid] = {
            'id': sid, 'titre': o.get('title') or '', 'parent': mere,
            'parent_titre': (cartes.get(mere) or {}).get('title') or (o.get('spawnedFrom') or {}).get('title'),
            'jetable': marque, 'detachee': bool(o.get('lineageDetached')), 'epinglee': bool(o.get('isStarred')),
            'exemptee': bool(o.get('autoArchiveExempt')), 'humains': humains, 'repondu': repondu,
            'etat': s.get('etat') if s else None, 'texte': s.get('texte') or '', 'prio': s.get('prio'),
            'carte': bool(s.get('carte')), 'encadre': bool(s.get('encadre')),
            'besoin': bool((resume.get('needs_action') or '').strip()) if isinstance(resume, dict) else False,
            'besoin_texte': (resume.get('needs_action') or '') if isinstance(resume, dict) else '',
            'au_tableau': sid in au_tableau,
            'activite': max((o.get('lastActivityAt') or 0) / 1000, s.get('derniere') or 0),
            'worktree': wt, 'cwd': o.get('cwd'), 'chemin': chemin,
            'ouvertes': set(cartes), 'jours_pm': len(jours) if humains is not None else None, 'fil_rouge': sid in rouges,
            'dossier_partage': bool(wt) and len(dossiers.get(os.path.normpath(wt), set()) - {sid}) > 0,
        }
    sortie = []
    heures = reglages()[1]
    for sid, f in faits_de.items():
        en_route = [x for x in filles.get(sid, []) if x in faits_de and not juger_sans_dossier(faits_de[x], heures,
                                                                                              maintenant, parc)]
        f['filles_en_route'] = bool(en_route)
        ok, pourquoi = juger(dict(f, dossier_sale=False), heures, maintenant, parc)
        if ok:   # the folder is read only for a session that passed every other guard
            f['dossier_sale'] = dossier_sale(f['worktree'])
            f['epic_attente'] = epic_en_attente(f['chemin'], f.get('cwd') or f['worktree'])
            ok, pourquoi = juger(f, heures, maintenant, parc)
            if ok and f['worktree']:   # the same check as `confirmer`, so that the list never holds a refusal
                pret, refus = worktree_pret(f['worktree'])
                f['worktree_refus'] = '' if pret else refus
                ok, pourquoi = juger(f, heures, maintenant, parc)
        sortie.append((f, ok, pourquoi))
    sortie.sort(key=lambda x: (not x[1], -(x[0]['activite'] or 0)))
    return sortie


def tour_hors_page(parc, chemin, cache, maintenant):
    """The turn of a session Mon Studio does not read (a project the PM hid, `projets_masques`), read from its
    transcript the same way; {} when there is nothing to read (an empty session stays a doubt)."""
    try:
        r = parc.analyser_cache(chemin, cache, maintenant)
    except Exception:   # noqa: BLE001 (an unreadable transcript is a doubt, never a crash of the list)
        return {}
    if not isinstance(r, dict) or r.get('etat') in (None, 'vide'):
        return {}
    s = dict(r, chemin=chemin, derniere=r.get('depuis') or 0, prio=None)
    if s['etat'] == 'attend':
        s['prio'] = parc.trier(s.get('texte') or '')[3]
    return s


def juger_sans_dossier(f, heures, maintenant, parc):
    """A daughter is « en route » unless she would be archived herself without asking (folder aside): one whose last
    message announces a suite keeps her mother too (a recette pass, 2026-12-12)."""
    return juger(dict(f, dossier_sale=False, filles_en_route=False), heures, maintenant, parc)[0] and not \
        motif_question(f, maintenant, parc)


# --- the three commands ---------------------------------------------------------------------------------------

def calculer(maintenant=None):
    maintenant = maintenant or time.time()
    allume, heures = reglages()
    ancien = lire_json(OUT, {}) or {}
    rangees = [r for r in ancien.get('rangees') or [] if maintenant - r.get('quand', 0) < GARDER_RANGEES_J * 86400]
    parc = charger_parc()
    archivees = {m['id']: m for m in parc.fiches({'fiches': {}}) if m['id'] and m['archivee']}
    deja = {r['id'] for r in rangees}
    # The sessions of a « Ranger » click, and those handed to a session before 0.3.10 (`confiees`, no longer written):
    # archived since, they enter `rangees` once; the others wait for the PM's click on the board.
    clics = lire_json(RANGER_CLICS, {}) or {}
    origines = dict(ancien.get('confiees') or {}, **(clics if isinstance(clics, dict) else {}))
    for sid, c in origines.items():
        c = c if isinstance(c, dict) else {}
        if sid in archivees and sid not in deja and maintenant - (c.get('quand') or 0) < 7 * 86400:
            deja.add(sid)
            rangees.append({'id': sid, 'titre': archivees[sid]['titre'] or c.get('titre') or '',
                            'quand': maintenant,
                            'raison': c.get('raison') or 'bouton « Ranger » de Mon Studio'})
    a_ranger = []
    if allume:
        a_ranger = [dict({'id': f['id'], 'titre': f['titre'], 'raison': pourquoi},
                         **({'demander': motif} if motif else {}), **detail_du_bloc(f, pourquoi, motif, maintenant, parc))
                    for f, ok, pourquoi in releve(maintenant, parc) if ok
                    for motif in [motif_question(f, maintenant, parc)]]
    ecrire_atomique(OUT, {'calcule': maintenant, 'heures': heures, 'allume': allume, 'a_ranger': a_ranger,
                          'rangees': rangees})
    return a_ranger


def detail_du_bloc(f, raison, demander, maintenant, parc=None):
    """What the block « Sessions à archiver » of Mon Studio unfolds under a session's line (PM, Q2, 2026-12-18:
    « cliquer sur la ligne, comme ça nous donne un détail », to decide there): why it is there in plain words, since
    when it does nothing, the questions it left unanswered (titles) or the sentence that asks, the suite its last message
    announced, and whether it is a main thread."""
    inactif = maintenant - (f.get('activite') or maintenant)
    attend = []
    if parc is not None and f.get('texte') and a_une_question(f, parc):
        numerotees, _ = parc.a_trancher(f['texte'])
        attend = [court(' '.join(re.sub(r'[*_`«»]', ' ', str(q.get('titre') or '')).split()), 120)
                  for q in numerotees][:6]
        attend = [t for t in attend if t]
        if not attend:
            phrase = ce_qui_attend(f.get('texte')) or court(f.get('besoin_texte'), 160)
            attend = [phrase] if phrase else []
    d = {'clair': raison_en_clair(raison, inactif, demander or ''), 'inactif': round(inactif),
         'sous': not ouverte_par_pm(f)}
    if attend:
        d['attend'] = attend
    suite = suite_annoncee(f.get('texte'))
    if suite:
        d['suite'] = suite
    if fil_rouge(f):
        d['fil_rouge'] = True
    return d


def lancer_calcul_detache():
    try:
        fd = os.open(LOCK, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        os.close(fd)
    except FileExistsError:
        try:
            if time.time() - LOCK.stat().st_mtime < 600:
                return
        except OSError:
            return
        LOCK.touch()
    except OSError:
        return
    subprocess.Popen([sys.executable, str(pathlib.Path(__file__).resolve()), 'calculer', '--verrou'],
                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                     start_new_session=True, close_fds=True)


def hook(entree, maintenant=None):
    """The UserPromptSubmit hook: starts the computation in the background when the list is more than an hour old, and,
    in a top-level session of the desktop app, prints what is due (proposer): with the standing agreement, a silent pass
    at most once an hour in the day; at most every 14 days, the reminder line; otherwise prints nothing. Never a list
    of sessions nor a question (PM, 2026-12-18)."""
    maintenant = maintenant or time.time()
    allume, _ = reglages()
    if not allume:
        return ''
    etat = lire_json(OUT, {}) or {}
    if maintenant - (etat.get('calcule') or 0) > RECALCUL_S:
        lancer_calcul_detache()
    try:
        sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
        import perimetre
        if not perimetre.session_de_studio((entree or {}).get('cwd') if isinstance(entree, dict) else None):
            return ''   # the list stays fresh for the board; the proposal goes only to a session opened in a Studio
        return proposer(entree, maintenant)
    except Exception:   # noqa: BLE001 (a hook never breaks the PM's message)
        return ''

# --- the pass and the reminder (0.2.1, PM, 2026-12-18) -----------------------------------------------------------
#
# Until 0.2.0 the hook asked the session, once a day, to end its answer with a numbered question listing every session
# that waited for the PM (« Q62 · Ranger 20 sessions finies ou dormantes ? », one line each). The PM, 2026-12-18:
# intrusive in the middle of a subject, long to sort title by title. Since then nothing is listed in a working session:
#   - the finished precise work (a sub-session, or a precise task the PM opened) goes without asking, under the standing
#     agreement (`rangement_sans_demander`): a pass at the PM's message, at most once an hour, in the day, and the
#     session says nothing about it (Q3: the PM sees them in Mon Studio, « Rangées aujourd'hui »);
#   - what needs his opinion (main thread, question left unanswered, suite announced) waits in the block « Sessions à
#     archiver » of Mon Studio, where he unfolds a line to read what it asked, ticks, and keeps or archives (Q2);
#   - at most every RAPPEL_JOURS days, when RAPPEL_MIN sessions or more wait there, one short line in a session links
#     the block (Q1: « une fois par semaine, voire toutes les 2 semaines »).
# The app refuses archive_session ordered by a hook's text to an unrelated session in auto mode (2026-11-18), and
# accepts it under the standing agreement written in the PM's rules (passes since 2026-11-30): the pass keeps that form.

PROPOSE = INTERNAL / 'rangement-propose.json'   # {'session', 'quand', 'ids', 'rappel_quand', 'rappel_n'}
ARCHIVE_CHECK = PLUGIN_ROOT / 'skills' / 'mon-studio' / 'scripts' / 'archive_check.py'
FRAIS_S = 24 * 3600        # a list computed longer ago than that is not acted on
ESSAI_MAX = 20             # sessions archived in one pass
RANGER_JOURS = 7           # a ranger.json entry older than that is forgotten (parc.RANGER_JOURS)
# Without asking (standing agreement): a pass at the PM's message, at most once an hour, in the day only (PM,
# 2026-11-30: « peu après la fin de leur travail »; nothing leaves at night, 2026-10-16).
PASSE_S = 3600
JOURNEE = (8, 20)          # local hours [start, end) of the passes and the reminder
RAPPEL_JOURS = 14          # the reminder line, at most every two weeks (PM, Q1, 2026-12-18)
RAPPEL_MIN = 10            # ... and only when that many sessions wait in the block
GARDEES = INTERNAL / 'rangement-gardees.json'   # written by the connector: « Garder » in the block, {id: {'titre', 'quand'}}
GARDER_JOURS = 30          # a session the PM kept leaves the block and every pass for that long


def en_journee(maintenant):
    return JOURNEE[0] <= time.localtime(maintenant).tm_hour < JOURNEE[1]
# A message that does not come from the PM's keyboard: another session, an event of the app, a scheduled run.
PAS_DU_PM = ('<cross-session-message', '<side-sessions-event', '<task-notification', '<scheduled-task',
             '<ci-monitor-event', '<local-command')


def reglages_proposition():
    """(propose, sans_demander): off when Mon Studio is off, the rangement is off, or `rangement_propose` is false."""
    etat = lire_json(STATE)
    if not isinstance(etat, dict) or etat.get('disabled') or etat.get('rangement_auto') is False:
        return False, False
    propose = etat.get('rangement_propose') is not False
    return propose, propose and etat.get('rangement_sans_demander') is True


def dossier_cartes():
    v = os.environ.get('MON_STUDIO_APP_SESSIONS')
    if v:
        return pathlib.Path(v)
    return pathlib.Path.home() / 'Library' / 'Application Support' / 'Claude' / 'claude-code-sessions'


def carte(sid):
    """The app's card of one session (raw JSON), or None."""
    if not isinstance(sid, str) or not re.fullmatch(r'local_[\w-]+', sid):
        return None
    for chemin in dossier_cartes().glob(f'*/*/{sid}.json'):
        o = lire_json(chemin)
        if isinstance(o, dict):
            return o
    return None


def depuis(secondes):
    """« plus d'un jour », « 3 jours », « 20 heures »: how long the sessions have done nothing, in plain words."""
    h = secondes / 3600
    if h < 24:
        return f'{max(1, int(h))} heure{"s" if int(h) > 1 else ""}'
    if h < 48:
        return "plus d'un jour"
    return f'{int(h // 24)} jours'


def raison_en_clair(raison, inactif, demander=''):
    """The reason of rangement.json, said for the PM: who started it, what it left, since when it does nothing."""
    origine = re.split(r', (?:rapport rendu|sa question )', raison or '')[0].strip()
    if origine.startswith('ouverte par toi'):
        origine = 'ouverte par toi'
    elif origine.startswith('marquée'):
        origine = 'lancée comme une tâche ponctuelle (« [jetable] »)'
    elif not origine.startswith('lancée par'):
        origine = 'lancée par une autre session'
    if demander.startswith(('son dernier message', 'sa question')):
        return f"{origine}, {demander}, sans activité depuis {depuis(inactif)}"
    if demander.startswith('fil rouge'):
        return f"{origine}, {demander}, rien d'ouvert, sans activité depuis {depuis(inactif)}"
    if origine == 'ouverte par toi':
        return f"{origine}, rien d'ouvert, sans activité depuis {depuis(inactif)}"
    return f"{origine}, a rendu son rapport, sans activité depuis {depuis(inactif)}"


def gardees(maintenant):
    """{session: when} the sessions the PM kept from the block (« Garder ») less than GARDER_JOURS days ago."""
    g = lire_json(GARDEES, {})
    return {k: v.get('quand') for k, v in (g if isinstance(g, dict) else {}).items()
            if isinstance(v, dict) and isinstance(v.get('quand'), (int, float))
            and maintenant - v['quand'] < GARDER_JOURS * 86400}


def page_mon_studio():
    """The address of the PM's pinned Mon Studio page (cockpit.json `page`), or ''."""
    etat = lire_json(STATE, {}) or {}
    page = etat.get('page') if isinstance(etat, dict) else None
    return page if isinstance(page, str) and re.fullmatch(r'https://claude\.ai/artifact/[\w-]+', page) else ''


def a_proposer(entree, maintenant):
    """{'sans': [...], 'rappel': n}: the sessions to archive without asking in this pass (standing agreement:
    [{'id', 'titre', 'raison', 'inactif'}]), and the number of sessions waiting in the block of Mon Studio when the
    reminder line is due (0 otherwise). Nothing when: not in the desktop app, off, at night, a message that is not the
    PM's, a session started by another one, a list too old.
    A session that carries `demander` (main thread, question left unanswered, suite announced) is never archived
    without asking; one the PM kept from the block is left alone GARDER_JOURS days."""
    rien = {'sans': [], 'rappel': 0}
    hote = (os.environ.get('CLAUDE_CODE_HOST_SESSION_ID') or '').strip()
    propose, sans_demander = reglages_proposition()
    if not hote or not propose or not en_journee(maintenant):
        return rien
    prompt = entree.get('prompt') if isinstance(entree, dict) else None
    if isinstance(prompt, str) and prompt.lstrip().startswith(PAS_DU_PM):
        return rien
    precedente = lire_json(PROPOSE, {}) or {}
    precedente = precedente if isinstance(precedente, dict) else {}
    derniere, rappel = precedente.get('quand'), precedente.get('rappel_quand')
    passe_due = sans_demander and not (isinstance(derniere, (int, float)) and maintenant - derniere < PASSE_S)
    rappel_due = not (isinstance(rappel, (int, float)) and maintenant - rappel < RAPPEL_JOURS * 86400)
    if not passe_due and not rappel_due:
        return rien
    ici = carte(hote)
    if ici is None or ici.get('scheduledTaskId'):
        return rien
    if (ici.get('spawnedFrom') or {}).get('sessionId') and not ici.get('lineageDetached'):
        return rien
    calcul = lire_json(OUT, {}) or {}
    quand = calcul.get('calcule') if isinstance(calcul, dict) else None
    if not isinstance(quand, (int, float)) or maintenant - quand > FRAIS_S:
        return rien
    gardes = gardees(maintenant)
    sans, au_bloc = [], 0
    for x in calcul.get('a_ranger') or []:
        if not isinstance(x, dict) or x.get('id') in (None, hote) or x['id'] in gardes:
            continue
        c = carte(x['id'])
        if c is None or c.get('isArchived'):
            continue
        activite = (c.get('lastActivityAt') or 0) / 1000
        if activite > quand:
            continue
        if sans_demander and not x.get('demander'):
            if passe_due:
                sans.append({'id': x['id'], 'titre': ' '.join(str(c.get('title') or x.get('titre') or '').split()),
                             'raison': x.get('raison') or '', 'inactif': maintenant - activite})
        else:
            au_bloc += 1
    return {'sans': sans[:ESSAI_MAX], 'rappel': au_bloc if rappel_due and au_bloc >= RAPPEL_MIN else 0}


def commande_confirmer(ids=None):
    return f'python3 "{pathlib.Path(__file__).resolve()}" confirmer' + (f' --ids {",".join(ids)}' if ids else '')


def lien(x):
    titre = (x['titre'] or 'sans titre').replace('[', '(').replace(']', ')')
    return f"[{titre}](#{x['id']})"


def verification(ids):
    return (f"lance `{commande_confirmer(ids)}` : il revérifie la liste (une session redevenue active en sort, un "
            "dossier de travail dont le travail n'est pas dans main la garde) et rend en JSON les sessions à "
            "archiver (`a_archiver`) ; archive celles-là seulement, une par une, avec "
            "mcp__ccd_session_mgmt__archive_session. Si l'app refuse un premier appel en te rendant un champ "
            "`session`, renvoie le même appel avec ce champ ; un autre refus : passe à la suivante.")


def ligne_rappel(n, page=''):
    """The one reminder line (PM, 2026-12-18): the number and the link to the block, never the list."""
    lien_page = f'[les traiter dans Mon Studio]({page})' if page else 'les traiter dans Mon Studio'
    return f'{n} sessions pourraient être rangées : {lien_page}.'


def consigne(sans, rappel=0, page=''):
    """The text the hook hands to the session: the silent pass of the standing agreement (its list never holds a
    session that carries `demander`), and/or the reminder line. Never a list or a question for the PM."""
    parties = []
    if sans:
        n = len(sans)
        lignes = '\n'.join(f"- {x['id']} ({x['titre'] or 'sans titre'})" for x in sans)
        parties.append(
            "Mon Studio, rangement (au plus une fois par heure, en journée) : le PM t'a donné un accord permanent, "
            "écrit dans ses règles, pour ranger sans lui demander les sessions finies que Mon Studio a vérifiées (réglage "
            f"`rangement_sans_demander`). {n} session{'s' if n > 1 else ''} :\n{lignes}\n"
            "Réponds d'abord à son message comme d'habitude. Puis " + verification([x['id'] for x in sans]) +
            " N'en dis rien dans ta réponse : ni ligne, ni liste, ni question. Le PM les voit dans Mon Studio "
            "(« Rangées aujourd'hui »).")
    if rappel:
        parties.append(
            "Mon Studio, rappel de rangement (toutes les deux semaines au plus) : termine ta réponse par cette seule "
            "ligne, telle quelle, juste avant « À trancher » ou « Rien à faire de ton côté » ; n'en fais pas une "
            f"question numérotée et n'ajoute aucune liste de sessions :\n\n{ligne_rappel(rappel, page)}")
    return '\n\n'.join(parties)


def proposer(entree, maintenant=None, apercu=False):
    """The pass and the reminder for this session ('' when none is due); noted in rangement-propose.json unless
    `apercu`."""
    maintenant = maintenant or time.time()
    r = a_proposer(entree, maintenant)
    if not r['sans'] and not r['rappel']:
        return ''
    texte = consigne(r['sans'], r['rappel'], page_mon_studio())
    if not apercu:
        precedente = lire_json(PROPOSE, {}) or {}
        precedente = precedente if isinstance(precedente, dict) else {}
        try:
            ecrire_atomique(PROPOSE, {'session': os.environ.get('CLAUDE_CODE_HOST_SESSION_ID'),
                                      'quand': maintenant if r['sans'] else precedente.get('quand'),
                                      'ids': [x['id'] for x in r['sans']] or precedente.get('ids') or [],
                                      'rappel_quand': maintenant if r['rappel'] else precedente.get('rappel_quand'),
                                      'rappel_n': r['rappel'] or precedente.get('rappel_n')})
        except OSError:
            return ''
    return texte


def worktree_pret(wt):
    """(True, '') when the session's worktree can go, or (False, why): uncommitted files, or lines of its branch that
    never reached main (archive_check.py). A missing folder or one outside git has nothing to lose."""
    if not wt or not os.path.isdir(wt):
        return True, ''
    sale = dossier_sale(wt)
    if sale is None:
        return False, 'dossier de travail illisible : doute'
    if sale:
        return False, 'fichiers non enregistrés dans son dossier de travail'
    try:
        r = subprocess.run(['git', '-C', wt, 'rev-parse', '--path-format=absolute', '--git-common-dir'],
                           capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.TimeoutExpired):
        return False, 'dossier de travail illisible : doute'
    if r.returncode != 0:
        return True, ''   # not a git folder
    repo = str(pathlib.Path(r.stdout.strip()).parent)
    try:
        v = subprocess.run([sys.executable, str(ARCHIVE_CHECK), repo, wt], capture_output=True, text=True,
                           timeout=60)
    except (OSError, subprocess.TimeoutExpired):
        return False, 'vérification du dossier de travail impossible : doute'
    if v.returncode != 0:
        return False, "des lignes de sa branche ne sont ni dans main ni dans la version installée (archive_check.py)"
    return True, ''


def confirmer(maintenant=None, maximum=None, ids=None):
    """On the PM's yes: the list checked again, and its sessions noted in ranger.json like the « Ranger » button.
    {'a_archiver': [{'id', 'titre'}], 'gardees': [{'id', 'titre', 'raison'}]}."""
    maintenant = maintenant or time.time()
    calcul = lire_json(OUT, {}) or {}
    quand = calcul.get('calcule') or 0
    a_archiver, gardees = [], []
    for x in calcul.get('a_ranger') or []:
        if not isinstance(x, dict) or not x.get('id') or (ids is not None and x['id'] not in ids):
            continue
        c = carte(x['id'])
        titre = ' '.join(str((c or {}).get('title') or x.get('titre') or '').split())
        if c is None:
            gardees.append({'id': x['id'], 'titre': titre, 'raison': 'session introuvable dans l’app : doute'})
            continue
        if c.get('isArchived'):
            continue
        if (c.get('lastActivityAt') or 0) / 1000 > quand:
            gardees.append({'id': x['id'], 'titre': titre, 'raison': 'redevenue active depuis le calcul de la liste'})
            continue
        if maximum is not None and len(a_archiver) >= maximum:
            continue
        ok, pourquoi = worktree_pret(c.get('worktreePath'))
        if not ok:
            gardees.append({'id': x['id'], 'titre': titre, 'raison': pourquoi})
            continue
        a_archiver.append({'id': x['id'], 'titre': titre})
    if a_archiver:
        clics = lire_json(RANGER_CLICS, {})
        clics = {k: v for k, v in (clics if isinstance(clics, dict) else {}).items()
                 if isinstance(v, dict) and maintenant - (v.get('quand') or 0) < RANGER_JOURS * 86400}
        for x in a_archiver:
            clics[x['id']] = {'titre': x['titre'], 'quand': maintenant, 'raison': 'rangement accepté dans une session'}
        ecrire_atomique(RANGER_CLICS, clics)
    return {'a_archiver': a_archiver, 'gardees': gardees}


def lister(heures=None, en_json=False, maintenant=None):
    maintenant = maintenant or time.time()
    if heures is not None:
        global reglages
        _r = reglages
        reglages = lambda: (_r()[0], heures)   # noqa: E731 (a dry run with another threshold)
    lignes = releve(maintenant)
    if en_json:
        # `attente`: 'question' (an answer is awaited: the only case to call « attend une réponse »), 'geste', or null.
        parc = charger_parc()
        print(json.dumps([{'id': f['id'], 'titre': f['titre'], 'ranger': ok, 'raison': pourquoi,
                           'sous': bool(f.get('parent') or f.get('jetable')), 'detachee': bool(f.get('detachee')),
                           'attente': nature_attente(f, parc) if f.get('etat') == 'attend' else None}
                          for f, ok, pourquoi in lignes], ensure_ascii=False, indent=1))
        return
    oui = [(f, p) for f, ok, p in lignes if ok]
    non = [(f, p) for f, ok, p in lignes if not ok]
    print(f'À ranger ({len(oui)}) :')
    for f, p in oui:
        print(f"  - {f['titre'] or f['id']} — {p}")
    print(f'Gardées ({len(non)}) :')
    for f, p in non:
        print(f"  - {f['titre'] or f['id']} — {p}")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    sous = ap.add_subparsers(dest='cmd', required=True)
    l = sous.add_parser('lister')
    l.add_argument('--heures', type=float)
    l.add_argument('--json', action='store_true')
    c = sous.add_parser('calculer')
    c.add_argument('--verrou', action='store_true')
    sous.add_parser('hook')
    p = sous.add_parser('proposer')
    p.add_argument('--apercu', action='store_true')
    f = sous.add_parser('confirmer')
    f.add_argument('--max', type=int)
    f.add_argument('--ids', help='only these sessions, comma separated (those the proposal named)')
    a = ap.parse_args(argv)
    if a.cmd == 'lister':
        lister(a.heures, a.json)
    elif a.cmd == 'proposer':
        texte = proposer({}, apercu=a.apercu)
        print(texte or 'Rien à proposer dans cette session aujourd’hui.')
    elif a.cmd == 'confirmer':
        print(json.dumps(confirmer(maximum=a.max, ids=a.ids.split(',') if a.ids else None), ensure_ascii=False, indent=1))
    elif a.cmd == 'calculer':
        try:
            calculer()
        finally:
            if a.verrou:
                try:
                    LOCK.unlink()
                except OSError:
                    pass
    else:
        try:
            entree = json.load(sys.stdin)
        except ValueError:
            entree = {}
        texte = hook(entree)
        if texte:
            print(texte)
    return 0


if __name__ == '__main__':
    sys.exit(main())
