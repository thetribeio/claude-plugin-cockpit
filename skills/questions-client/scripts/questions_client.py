#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Questions for the client (/cockpit:questions-client), step 1: the candidates, and what the Studio already settles.

    questions_client.py candidates   <studio> [--json]
        the questions only the client can settle: open questions of projet/**/questions-ouvertes*.md and open conflicts
        waiting for the client, duplicates grouped, what already left in a questionnaire or is kept for a session left
        out; each one checked without any model against the decisions and the rules (« déjà tranchée ? »)
    questions_client.py deja-tranche <studio> [--json] [--candidates F.json] [--au AAAA-MM-JJ]
        the same list, then one headless Sonnet call per batch of 10 candidates that the script did not already flag:
        each candidate with the decisions and rules that have words in common with it (15 at most). Nothing is ever removed: a
        candidate keeps its place with the reason and the reference, the PM's sort sets it aside.
        --candidates: judge this list instead ([{id, titre, question, date}], a hand-made list replayed);
        --au: ignore the decisions and rules dated that day or later (a replay of a past list).

    questions_client.py inscrire     <studio> --tri ROWS.json --pm NOM [--questionnaire AAAA-MM-JJ] [--essai]
        step 2, the sort: what the PM chose on the private page is written in the Studio (see below)
    questions_client.py seances      <studio> [--json]
        the questions kept for a session, by session (every questionnaire file; a pure read)

`candidates` and `deja-tranche` only read the Studio. `inscrire` is the only command that writes. Code and names are in
English; what the PM reads is in French. The reader of the Studio's stores is the one of the conflicts (conflits.py
`entrees`, `magasins_du_studio`), the register's is registre.py: no second reader.

What was sorted lives in `projet/.questions-client/<questionnaire>.json`, one file per questionnaire, written by
`inscrire` (the candidates of a sort are in `projet/.questions-client/tri/<questionnaire>.candidates.json`, written by
the page's generator):

    {"version": 1, "questionnaire": "2026-12-02", "date": "2026-12-02",
     "questions": [{"id": "QO-061", "sortie": "client", "type": "question", "titre": "...", "doublons": []},
                   {"id": "C12", "sortie": "seance", "seance": "affinage", ...}]}

`sortie` is one of « client » (sent in that questionnaire), « seance » (kept for a session: tech, affinage, 3 amigos, copil or
autre with `seance_libelle`), « pm » (the PM settles it: `reponse` for a question, `choix` remplacer or garder for a
conflict), « confirmee » (the Studio already settles it and the PM confirms: the question is closed with the decision's
reference as its answer; a conflict is settled by the `choix` the PM gave, left open and reported when none is given)
and « sans_objet » (no longer relevant: the question is closed « sans objet », a conflict is settled « simple
discussion »). Nothing is deleted from the Studio, only marked. A candidate sorted once, with any of these, is not
proposed again, nor any id of its group (`doublons`). To put one back, remove its line from the file.

PM decision (Q4, 2026-12-02): the former single output « ecartee » (« Écartée ») wrote nothing in the Studio, so a
question the Studio already settled stayed among the open ones, and an unsettled one vanished from the next sorts
without trace; its label was unclear. It is replaced by « confirmee » and « sans_objet ». « ecartee » stays valid in the
files already written (no rewrite) and in a stored sort: `inscrire` reads it as « confirmee » when the candidate has a
déjà-tranchée reference, else as « sans_objet », and lists each such row in its output.
"""
import argparse
import concurrent.futures
import datetime as dt
import importlib.util
import json
import os
import pathlib
import re
import sys

ICI = pathlib.Path(__file__).resolve().parent
SCRIPTS_CONFLITS = ICI.parent.parent / 'conflits' / 'scripts'


def _charger(nom, chemin):
    spec = importlib.util.spec_from_file_location(nom, chemin)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


conflits = _charger('conflits_questions_client', SCRIPTS_CONFLITS / 'conflits.py')
registre = conflits.registre
norm, une_ligne = conflits.norm, conflits.une_ligne

DOSSIER = pathlib.Path('projet') / '.questions-client'
# sent, kept for a session, settled by the PM, settled by the Studio's own decision (confirmed), no longer relevant;
# « ecartee » is the former output (until 2026-12-02): still valid in the files already written, read again on input.
SORTIES = ('client', 'seance', 'pm', 'confirmee', 'sans_objet', 'ecartee')
SORTIES_ACTUELLES = SORTIES[:-1]
# « tech » (PM, 2026-12-03): seen internally with the tech team, never sent to the client.
SEANCES = ('tech', 'affinage', '3 amigos', 'copil', 'autre')
LIBELLE_SEANCE = {'tech': 'équipe tech (interne)', 'affinage': 'affinage', '3 amigos': '3 amigos', 'copil': 'COPIL'}
CHOIX = {'remplacer': 'remplacer', 'garder': 'simple discussion'}     # a conflict settled by the PM
TRI = 'tri des questions client'
# The PM's own update bullets of the sort: settled (« tranchée. », « tranchée par PRJ-12 : … »), closed « sans objet »,
# or only kept (« gardée pour … », still open).
TRI_MAJ = re.compile(r'\(' + TRI + r', [^)]*\) : (tranchée\b|sans objet\b|gardée pour)')
CLIENT_RECO = 'à confirmer avec le client'

# The field that says who settles an open question, by the names seen on real Studios (normalized: no accent, lower
# case). The first one present is read.
DESTINATAIRE = ('a trancher par', 'a poser a', 'a clarifier avec', 'a etablir par', 'a valider par', 'qui tranche', 'pour qui',
                'porteur', 'responsable')
PROPOSITION = ('proposition', 'notre proposition', 'notre hypothese', 'hypothese', 'recommandation', 'reco', 'piste',
               'option proposee')
QUESTION = ('question', 'questions', 'question precise')
AUCUNE = re.compile(r'(?i)^\W*(aucune?|rien|non|pas d)')
# A recipient line that keeps the question inside the team, whoever it names besides.
INTERNE = re.compile(r"(?i)à trancher par (?:le )?PM|\binterne\b|côté theTribe|\bpas (?:pour|au|à) |\bhors client")
CLIENT_MOT = re.compile(r"(?i)\b(?:le|du|au|côté|avec le|puis le)\s+client\b|\(client\)")
INTERNES = re.compile(r'(?i)the\s*tribe')
MOTS_GENERIQUES = {'client', 'clients', 'final', 'finale', 'association', 'societe', 'groupe', 'contact', 'projet',
                   'intermediaire', 'partenaire'}

STATUT_TITRE = re.compile(r'\s*[:—–-]+\s*(?:🟠|🟡|❓)?\s*(?:ouverte?|en cours|à trancher)\s*$|'
                          r'\s*\*(?:Remplacé|Complément|Précisé|Corrigé)\b.*$', re.I)
# A question set aside without an answer is not a candidate either.
ECARTEE = re.compile(r'(?i)sans objet|caduque|[ée]cart[ée]e|abandonn[ée]e')
PROPOSITION_DANS = re.compile(r'\s*(?:\*\*)?(?:Proposition|Notre proposition|Notre hypothèse)(?:\*\*)?\s*:\s*', re.I)
QO_CODE = re.compile(r'(?<![\w-])([A-Z]{1,4}-\d{1,4})(?![\w-])')
DATE_ISO = conflits.DATE_ISO
# An update line that says the question is settled; « à trancher », « non tranché », « reste à valider » say the reverse.
TRANCHE_MAJ = re.compile(r'(?i)\b(tranch[ée]e?s?|r[ée]solue?s?|valid[ée]e?s?|clos[e]?|close|r[ée]pondue?)\b')
PAS_TRANCHE = re.compile(r"(?i)\bà (?:trancher|valider|confirmer|clore|clarifier|voir|vérifier|reposer)\b|"
                         r"\b(?:non|pas(?: encore)?|jamais|sans être)\s+(?:tranch|r[ée]solu|valid|clos|r[ée]pondu)|"
                         r"\breste (?:à|ouvert)|\bouverte?s?\b|\ben attente\b|\bpartiellement\b")
FERME = re.compile(r"(?i)\b(tranch[ée]e?s?|r[ée]solue?s?|clos[e]?|close|ferm[ée]e?|lev[ée]e|r[ée]gl[ée]e|r[ée]pond(?:u|ue)? à|"
                   r"r[ée]ponse à)\b")
# A decision or rule line that cites a question while saying it stays open does not settle it.
CITE_OUVERTE = re.compile(r"(?i)\bouverte?s?\b|\breste (?:à|ouvert)|\bà (?:faire )?(?:trancher|confirmer|clarifier|voir|"
                          r"vérifier|valider|fixer|préciser|poser|demander)|\ben attente\b|non (?:tranch|décid)|pas encore|"
                          r"pas (?:tranch|décid)|\bvoir\b|\bdépend")

LOT = 10                       # candidates per model call
ENTREES_MAX = 15               # decisions and rules given with one candidate
ENTREE_CARACTERES = 420        # of an entry's text given to the model: its pieces closest to the candidate
LOT_CARACTERES = 60000
SCORE_MIN = 3.0                # shared words' weight for an entry to be given to the model (one rare word is enough)

REPONSES = {'oui': 'oui', 'true': 'oui', 'en partie': 'en partie', 'partiellement': 'en partie', 'non': 'non',
            'false': 'non'}
CONSIGNE = """Tu aides un PM qui s'apprête à poser des questions à son client. Pour chaque question du message, on te donne les décisions et les règles du Studio du projet qui partagent ses mots ; tu ne lis aucun fichier.
Dis si la question est déjà tranchée par l'une de ces entrées :
- « oui » quand une entrée donne la réponse à la question posée elle-même (la même chose, pas un sujet voisin), y compris quand elle répond autrement que la proposition ou la rend sans objet ;
- « en partie » quand une entrée répond à une partie de la question et qu'il reste une précision à demander ;
- « non » sinon, et dans le doute. Une entrée qui pose seulement un principe général, ou qui dit que le point reste ouvert, à confirmer ou à revoir, ne tranche pas.
Le motif tient en une ligne, en français simple : ce que l'entrée a décidé, et ce qui reste à demander pour « en partie ». La référence est le code de l'entrée qui tranche, recopié tel qu'il est donné (vide pour « non »).
Réponds seulement par un objet JSON {"<id>": {"tranchee": "oui", "motif": "…", "ref": "…"}, …}, une entrée par question du message, sans texte autour ni bloc de code."""


# ---------- reading

def lire(studio, rel):
    return conflits.lire_texte(pathlib.Path(studio) / rel) or ''


def iso(texte):
    m = DATE_ISO.search(texte or '')
    return m.group(1) if m else None


def champ(e, noms):
    """The first of the fields `noms` an entry carries (normalized key), as written, or ''."""
    for n in noms:
        if e['champs'].get(n):
            return e['champs'][n]
    return ''


def tableaux(texte):
    """The rows of the markdown tables of `texte`, as dicts keyed by the normalized header."""
    lignes, sortie, entete = (texte or '').splitlines(), [], None
    for ligne in lignes:
        if not ligne.strip().startswith('|'):
            entete = None
            continue
        cellules = [c.strip() for c in ligne.strip().strip('|').split('|')]
        if all(re.fullmatch(r':?-{2,}:?', c) for c in cellules if c):
            continue
        if entete is None:
            entete = [norm(c).strip('* ') for c in cellules]
            continue
        sortie.append(dict(zip(entete, cellules)))
    return sortie


def noms_du_client(studio):
    """The words that name the client in this Studio: its people (stakeholders not from theTribe) and its company
    (projet/fiche-projet.md « Client »). A word shared with a theTribe person is left out. Normalized words."""
    client, internes = set(), set()
    racine = pathlib.Path(studio) / 'projet'
    textes = [lire(studio, os.path.relpath(p, studio)) for p in sorted(racine.glob('**/stakeholders*.md'))
              if '.conflits' not in p.parts]
    for t in textes:
        for r in tableaux(t):
            nom = r.get('nom') or r.get('personne') or ''
            org = r.get('organisation') or r.get('entreprise') or r.get('societe') or ''
            if not nom:
                continue
            mots = {w for w in re.findall(r'[a-z0-9]+', norm(re.sub(r'[*_`]', '', nom))) if len(w) >= 3}
            if INTERNES.search(org):
                internes |= mots
            else:
                client |= mots
                client |= {w for w in re.findall(r'[a-z0-9]+', norm(re.split(r'[,(]', org)[0])) if len(w) >= 4}
    for r in tableaux(lire(studio, 'projet/fiche-projet.md')):
        valeurs = list(r.values())
        if len(valeurs) >= 2 and norm(valeurs[0]).strip('* ') == 'client':
            client |= {w for w in re.findall(r'[a-z0-9]+', norm(valeurs[1])) if len(w) >= 4}
    return client - internes - MOTS_GENERIQUES


def destinataire(e, client):
    """'client' when the question names the client (or nobody: 'inconnu'), None when it stays inside the team."""
    valeur = champ(e, DESTINATAIRE)
    if not valeur:
        return 'inconnu'
    if INTERNE.search(valeur):
        return None
    mots = set(re.findall(r'[a-z0-9]+', norm(valeur)))
    if mots & client or CLIENT_MOT.search(valeur):
        return 'client'
    return None


def epics_des_tickets(studio, epics):
    """{Jira key: epic id}: each epic's own key, and the keys its sheet cites when no other sheet cites them."""
    vus = {}
    for e in epics:
        if e.get('jira'):
            vus.setdefault(e['jira'], set()).add(e['id'])
        dossier = next(iter(sorted((pathlib.Path(studio) / 'backlog').glob(e['id'] + '*'))), None)
        if not dossier:
            continue
        for p in list(dossier.glob('fiche-epic/*.md')) + list(dossier.glob('*.md')):
            for cle in set(QO_CODE.findall(conflits.lire_texte(p) or '')):
                vus.setdefault(cle, set()).add(e['id'])
    return {k: next(iter(v)) for k, v in vus.items() if len(v) == 1}


def epic_de_la_question(e, epics, par_ticket):
    """The epic of an open question, from its « Recoupe » line: an epic id, or Jira keys that point to one epic."""
    texte = champ(e, ('recoupe', 'lie a', 'epic'))
    ids = {x['id'] for x in epics}
    votes = {}
    for code in QO_CODE.findall(texte):
        eid = code if code in ids else par_ticket.get(code)
        if eid:
            votes[eid] = votes.get(eid, 0) + 1
    if not votes:
        return ''
    meilleur = sorted(votes.items(), key=lambda x: -x[1])
    if len(meilleur) > 1 and meilleur[0][1] == meilleur[1][1]:
        return ''
    return meilleur[0][0]


def questions_ouvertes(studio, client, epics, par_ticket):
    """(candidates, read): the open questions the client can settle. A closed, settled, struck or replaced entry
    (as `entrees` reads it, plus « sans objet ») is not a candidate."""
    sortie, lues = [], 0
    for rel in conflits.magasins_du_studio(studio)['questions']:
        for e in conflits.entrees(lire(studio, rel), rel):
            if not e.get('code'):
                continue
            lues += 1
            if e['etat'] != 'actif' or ECARTEE.search(e['titre'] + ' ' + e['statut']):
                continue
            dest = destinataire(e, client)
            if not dest:
                continue
            question = champ(e, QUESTION) or e['texte'] or e['libelle']
            proposition = champ(e, PROPOSITION)
            morceaux = PROPOSITION_DANS.split(question, maxsplit=1)
            if len(morceaux) == 2 and morceaux[1].strip():
                question, proposition = morceaux[0], proposition or morceaux[1]
            sortie.append({
                'id': e['code'], 'code': e['code'], 'type': 'question', 'titre': STATUT_TITRE.sub('', e['libelle']).strip() or e['libelle'],
                'question': une_ligne(question, 600),
                'proposition': '' if not proposition or AUCUNE.match(proposition) else une_ligne(proposition, 400),
                'epic': epic_de_la_question(e, epics, par_ticket),
                'sources': [s for s in [une_ligne(e['source'], 200), f"{rel}:{e['ligne']}"] if s],
                'date': iso(champ(e, ('ajoute le', 'date'))) or e['date'],
                'destinataire': dest, 'recoupe': champ(e, ('recoupe', 'lie a')),
                'majs': [m['texte'] for m in e['majs']], 'fichier': rel, 'ligne': e['ligne']})
    return sortie, lues


def conflits_client(studio, avec_proposes=False):
    """The open conflicts waiting for the client: « Attend : client », set by the PM alone (Q13, 2026-12-03). A case
    only recommended « à confirmer avec le client » is the PM's first: not listed, unless `avec_proposes` (the list
    as it was before Q13, which `inscrire` still reads). A case attached to another one of the register's groups is
    not repeated."""
    sortie = []
    for c in registre.ouverts(studio)['ouverts']:
        f = c['file']
        if not (f['attend'] == 'client' or (avec_proposes and f['recommande'] == CLIENT_RECO and not f['epic'])):
            continue
        a, n = c['ancienne'], c['nouvelle']
        sortie.append({
            'id': c['id'], 'type': 'conflit', 'titre': c['sujet'],
            'question': une_ligne(f"Avant : {a['texte']} ({a['date']}). Maintenant : {n['texte']} ({n['date']}). "
                                  "Laquelle vaut ?", 600),
            'proposition': une_ligne(n['texte'], 400),
            'epic': f['epic'] if f['epic'] and f['epic'] != registre.TRANSVERSE else '',
            'sources': [a['source'], n['source']], 'date': registre.iso(c['detecte']),
            'destinataire': 'client', 'attend': f['attend'] or '', 'majs': [],
            'apres': max(filter(None, [registre.iso(a['date']), registre.iso(n['date'])]), default=None),
            'contexte': f.get('contexte') or f.get('pourquoi') or '',
            'cite': ' '.join([a['texte'], n['texte'], a['source'], n['source'], f.get('contexte') or '',
                              f.get('pourquoi') or ''])})
    return sortie


def ids_uniques(candidates):
    """A Studio may number two questions alike (seen on a real one, 2026-12-01: two QO-109): each of them then gets
    the id « QO-109@<line> », its own on the sorting page and in the questionnaire files; « code » keeps the number
    written in the Studio. Changes the list in place and returns it."""
    vus = {}
    for c in candidates:
        vus[c['id']] = vus.get(c['id'], 0) + 1
    for c in candidates:
        if vus[c['id']] > 1 and c.get('ligne'):
            c.setdefault('code', c['id'])
            c['id'] = f"{c['code']}@{c['ligne']}"
    return candidates

def deja_parties(studio):
    """({id: (questionnaire, sortie)}, unreadable files) from projet/.questions-client/*.json: every id sorted with any
    of the four sorties, and the ids of its group (`doublons`)."""
    ids, illisibles = {}, []
    for p in sorted((pathlib.Path(studio) / DOSSIER).glob('*.json')):
        try:
            x = json.loads(p.read_text(encoding='utf-8'))
            questions = x['questions']
            assert isinstance(questions, list)
        except (OSError, ValueError, KeyError, TypeError, AssertionError):
            illisibles.append(p.name)
            continue
        for q in questions:
            if isinstance(q, dict) and q.get('sortie') in SORTIES and isinstance(q.get('id'), str):
                marque = (x.get('questionnaire') or p.stem, q['sortie'])
                for i in [q['id']] + [d for d in (q.get('doublons') or []) if isinstance(d, str)]:
                    ids.setdefault(i, marque)
    return ids, illisibles


# ---------- duplicates

def empreinte(c):
    return {'mots': registre.mots_du_sujet(c['titre']),
            'codes': set(QO_CODE.findall(' '.join([c['titre'], c.get('proposition', ''), c.get('recoupe', '')])))}


def meme_sujet(a, b, ea, eb):
    """Why two candidates speak of the same subject, or None. Two rules, strict, since a wrong link hides a question
    under another one:
    - one cites the other (a conflict's values or context, a question's « Recoupe ») and their titles have a word in common;
    - their titles are close: two words in common and half of all their words (registre.meme_fait's rule), or three
      words in common and more than half of the longer title's."""
    communs = ea['mots'] & eb['mots']
    for x, y in ((a, b), (b, a)):
        cite = ' '.join([x['titre'], x.get('recoupe', ''), x.get('cite', '')])
        if communs and y['type'] == 'question' and re.search(r'(?<![\w-])' + re.escape(y['id']) + r'(?![\w-])', cite):
            return f"{x['id']} cite {y['id']}"
    if ea['mots'] and eb['mots']:
        if len(communs) >= 2 and len(communs) / len(ea['mots'] | eb['mots']) >= 0.5:
            return 'titres voisins'
        if len(communs) >= 3 and len(communs) / max(len(ea['mots']), len(eb['mots'])) > 0.5:
            return 'titres voisins'
    return None


def rang(c):
    """The order of the list: open questions first, then conflicts, each by number."""
    return (c['type'] != 'question', int(re.sub(r'\D', '', c['id']) or 0))


def regrouper(candidates):
    """The candidates with their duplicates under them: one per subject. Taken in order (open questions first, they
    carry a question, the oldest number first), each joins the first main candidate it speaks of the same subject as,
    or becomes one. No chain: a candidate is compared with the main ones only, never through a third one."""
    tetes = []
    for c in sorted(candidates, key=rang):
        e = empreinte(c)
        for t, et in tetes:
            r = meme_sujet(t, c, et, e)
            if r:
                t['doublons'].append({'id': c['id'], 'type': c['type'], 'titre': c['titre'], 'raison': r})
                if not t.get('epic') and c.get('epic'):
                    t['epic'] = c['epic']
                break
        else:
            tetes.append((dict(c, doublons=[]), e))
    return [t for t, _ in tetes]


# ---------- already settled, without any model

def references(studio, au=None):
    """The active decisions and rules of the Studio (every store), as `entrees` reads them, with their whole text.
    `au`: entries dated that day or later are left out (a replay of a past list)."""
    sortie = []
    m = conflits.magasins_du_studio(studio)
    for rel in m['decisions'] + m['regles']:
        for e in conflits.entrees(lire(studio, rel), rel):
            if e['etat'] == 'remplace' or not (e.get('code') or e.get('date')):
                continue
            if au and e.get('date') and e['date'] >= au:
                continue
            if au:                            # an update written that day or later did not exist yet
                e = dict(e, corps=[l for l in e['corps'] if not (conflits.CHANGE.search(l) and iso(l) and iso(l) >= au)])
            e = dict(e, tout='\n'.join([e['titre']] + e['corps']), ref=e.get('code') or e.get('date'))
            sortie.append(e)
    return sortie


def cite_comme_tranchee(ligne, motif, e):
    """A line of a decision or rule that cites a question as settled: it names the question, says it is settled
    (« QO-12 tranchée », « close », « répond à ») or is the entry's heading or its decision itself, and says nothing
    of it staying open (« reste ouvert », « à faire valider », « non décidé », « points ouverts »)."""
    if not motif.search(ligne) or CITE_OUVERTE.search(ligne) or PAS_TRANCHE.search(ligne):
        return False
    f = conflits.CHAMP.match(ligne)
    cle = norm(f.group(1)).strip() if f else ''
    if cle in ('contexte', 'consequences', 'non decide', 'points ouverts', 'ouvert', 'reste ouvert', 'a suivre',
               'source', 'sources', 'recoupe'):
        return False
    return bool(FERME.search(ligne)) or ligne.startswith('#') or cle in ('decision', 'regle', 'reponse', 'resolution')


def tranchee_sans_modele(c, refs):
    """{'tranchee': True, 'motif', 'ref', 'par': 'script'} when the Studio says, without any model, that an open
    question is settled: an update line of the question that says so, or a decision or rule dated on or after the
    question that cites it (and does not say it stays open). A decision of the same day as the question is the one
    that raised it, most of the time: it does not count. Else None."""
    if c['type'] != 'question':        # a conflict, or a hand-made list whose ids are not the Studio's
        return None
    for maj in reversed(c.get('majs') or []):
        tri = TRI_MAJ.search(maj)
        if tri and tri.group(1) == 'gardée pour':       # kept for the client or a session: still open
            continue
        if tri or (TRANCHE_MAJ.search(maj) and not PAS_TRANCHE.search(maj)):   # the PM's own « tranchée. » stands whatever he wrote
            codes = [x for x in QO_CODE.findall(maj) if x != c['id']]
            return {'tranchee': True, 'motif': f"une mise à jour de la question le dit : {une_ligne(maj, 160)}",
                    'ref': codes[0] if codes else '', 'par': 'script'}
    motif = re.compile(r'(?<![\w-])' + re.escape(c.get('code') or c['id']) + r'(?![\w-])')
    for e in refs:
        if c.get('date') and e.get('date') and e['date'] <= c['date']:
            continue
        if any(cite_comme_tranchee(l, motif, e) for l in e['tout'].splitlines()):
            qui = e['code'] if e.get('code') else f"la décision du {e['date']}"
            return {'tranchee': True, 'motif': f"citée par {qui}{' (' + e['date'] + ')' if e.get('code') and e.get('date') else ''} : "
                                                f"{une_ligne(e['libelle'], 120)}", 'ref': e['ref'], 'par': 'script'}
    return None


# ---------- the list

def releve(studio, avec_conflits=False):
    """The candidates of `studio`: {'candidates': [...], 'compte': {...}, 'illisibles': [...]}. Nothing is written.
    PM, 2026-12-03 (Q13): the list carries open questions only; a conflict is decided in the Studio's conflicts tab,
    never on the sorting page. `avec_conflits` rebuilds the list as it was before (a list kept from that time stays
    readable by `inscrire`)."""
    epics = conflits.epics_du_studio(studio)
    client = noms_du_client(studio)
    qo, lues = questions_ouvertes(studio, client, epics, epics_des_tickets(studio, epics))
    ids_uniques(qo)
    cf = conflits_client(studio, avec_proposes=True) if avec_conflits else []
    tout = regrouper(qo + cf)
    parties, illisibles = deja_parties(studio)
    gardees, exclues = [], []
    for c in tout:
        ids = [c['id']] + [d['id'] for d in c['doublons']]
        deja = next((parties[i] for i in ids if i in parties), None)
        (exclues if deja else gardees).append(dict(c, deja_partie=deja) if deja else c)
    refs = references(studio)
    for c in gardees:
        c['deja_tranchee'] = tranchee_sans_modele(c, refs)
    return {'candidates': gardees, 'exclues': exclues, 'illisibles': illisibles,
            'compte': {'questions_lues': lues, 'questions': len(qo), 'conflits': len(cf),
                       'regroupees': sum(len(c['doublons']) for c in tout), 'exclues': len(exclues),
                       'total': len(gardees), 'destinataire_inconnu': sum(1 for c in gardees
                                                                          if c['destinataire'] == 'inconnu'),
                       'deja_tranchees_script': sum(1 for c in gardees if c.get('deja_tranchee'))}}


# ---------- already settled, with the model

def poids_des_mots(refs):
    """{word: weight}: a word that few decisions and rules carry weighs more (log of the inverse frequency)."""
    import math
    compte = {}
    for e in refs:
        for w in e.setdefault('mots', conflits.mots(e['titre'] + ' ' + e['texte'])):
            compte[w] = compte.get(w, 0) + 1
    return {w: math.log((len(refs) + 1) / k) for w, k in compte.items()}


def entrees_voisines(c, refs, n=ENTREES_MAX, poids=None):
    """The decisions and rules closest to a candidate: those that cite its id first, then by the weight of the words
    they have in common with it (a rare word counts more than a common one), the best `n`. For a conflict, only the entries
    dated after both its values: an older one is one of the two values, not what settles them (tried on 2026-11-30:
    without this, 20 of 28 conflicts « already settled » by the very decision they oppose)."""
    poids = poids if poids is not None else poids_des_mots(refs)
    voulus = conflits.mots(' '.join([c['titre'], c.get('question', ''), c.get('proposition', '')]))
    motif = re.compile(r'(?<![\w-])' + re.escape(c.get('code') or c['id']) + r'(?![\w-])') if c['type'] != 'liste' else None
    notes = []
    for i, e in enumerate(refs):
        if c.get('apres') and not (e.get('date') and e['date'] > c['apres']):
            continue
        cite = bool(motif and motif.search(e['tout']))
        score = sum(poids.get(w, 0) for w in voulus & e.setdefault('mots', conflits.mots(e['titre'] + ' ' + e['texte'])))
        if cite or score >= SCORE_MIN:
            notes.append((not cite, -score, i))
    return [refs[i] for _, _, i in sorted(notes)[:n]]


MORCEAU = re.compile(r'\s*(?:;|\.\s|\(\d{1,2}\)|\n)\s*')


def extrait(e, voulus, poids, n=ENTREE_CARACTERES):
    """The part of an entry that speaks of the candidate: its pieces (sentences, numbered points, lines) with
    the most weighted words in common with it, kept in their order, `n` characters at most. A long decision often settles ten
    points: the one asked for may sit at its end."""
    corps = [l for l in e['corps'] if not conflits.CHAMP.match(l) or norm(conflits.CHAMP.match(l).group(1)).strip()
             in ('decision', 'regle', 'enonce', 'description')]
    morceaux = [m.strip(' -*>`') for m in MORCEAU.split(re.sub(r'\*\*[^*]+\*\*\s*:?', '', '\n'.join(corps)))]
    morceaux = [m for m in morceaux if len(m) > 12]
    if not morceaux:
        return une_ligne(e['texte'], n)
    notes = sorted(range(len(morceaux)), key=lambda i: -sum(poids.get(w, 0) for w in voulus & conflits.mots(morceaux[i])))
    gardes, taille = set(), 0
    for i in [notes[0]] + notes[1:]:
        if taille + len(morceaux[i]) > n and gardes:
            continue
        gardes.add(i)
        taille += len(morceaux[i]) + 3
    return une_ligne(' ; '.join(morceaux[i] for i in sorted(gardes)), n)


def texte_candidate(c, voisines, poids=None):
    lignes = [f"## {c['id']} · {une_ligne(c['titre'], 140)}" + (f" (posée le {c['date']})" if c.get('date') else ''),
              f"Question : {une_ligne(c.get('question'), 500)}"]
    if c.get('proposition'):
        lignes.append(f"Proposition : {une_ligne(c['proposition'], 300)}")
    for m in (c.get('majs') or [])[-2:]:
        lignes.append(f"Mise à jour : {une_ligne(m, 300)}")
    if c.get('apres'):
        lignes.append("Conflit entre deux valeurs : seules les entrées datées après elles sont données ; une entrée "
                      "le tranche si elle choisit l'une des deux.")
    lignes.append("Décisions et règles du Studio :" if voisines else "Aucune décision ni règle voisine.")
    voulus = conflits.mots(' '.join([c['titre'], c.get('question', ''), c.get('proposition', '')]))
    for e in voisines:
        lignes.append(f"- {e['ref']} ({e.get('date') or 'sans date'}) : {une_ligne(e['libelle'], 120)} : "
                      f"{extrait(e, voulus, poids or {})}")
    return '\n'.join(lignes) + '\n'


def lots(candidates, refs):
    """[(message text, [ids], {id: [allowed refs]})]: 10 candidates per batch at most, under LOT_CARACTERES."""
    sortie, courant, taille = [], [], 0
    poids = poids_des_mots(refs)
    for c in candidates:
        voisines = entrees_voisines(c, refs, poids=poids)
        x = texte_candidate(c, voisines, poids)
        if courant and (len(courant) >= LOT or taille + len(x) > LOT_CARACTERES):
            sortie.append(courant)
            courant, taille = [], 0
        courant.append((c['id'], x, [e['ref'] for e in voisines]))
        taille += len(x)
    if courant:
        sortie.append(courant)
    return [('Questions à vérifier :\n\n' + '\n'.join(x for _, x, _ in lot), [i for i, _, _ in lot],
             {i: r for i, _, r in lot}) for lot in sortie]


def juger(candidates, refs, executer=None):
    """{'avis': {id: {'tranchee', 'motif', 'ref', 'par': 'modèle'}}, 'appels', 'usd', 'entree', 'sortie', 'echecs'}:
    one headless Sonnet call per batch (conflits.appel_tete, the way `conflits.py rattacher` calls it). A batch that
    fails leaves its candidates without an answer (« non vérifiée »): nothing is removed."""
    bilan = {'avis': {}, 'appels': 0, 'usd': 0.0, 'entree': 0, 'sortie': 0, 'echecs': [], 'methode': 'modèle'}
    a_faire = lots(candidates, refs)
    if not a_faire:
        bilan['methode'] = 'rien'
        return bilan
    cli = conflits.claude_cli()
    if not cli:
        bilan['methode'] = 'sans modèle'
        bilan['echecs'].append("la commande claude est introuvable ici")
        return bilan

    def un(lot):
        texte, ids, permis = lot
        try:
            return lot, conflits.appel_tete(cli, texte, executer, CONSIGNE, lire=conflits.objet_json), None
        except RuntimeError as exc:
            return lot, (None, exc.args[1] if len(exc.args) > 1 else None), str(exc.args[0])

    def lire_lots(lots_a_juger):
        with concurrent.futures.ThreadPoolExecutor(max_workers=conflits.TETE_PARALLELES) as pool:
            resultats = list(pool.map(un, lots_a_juger))
        for (texte, ids, permis), (x, trace), erreur in resultats:
            bilan['appels'] += 1
            if trace:
                bilan['usd'] += trace.get('usd', 0.0)
                bilan['entree'] += trace.get('entree', 0) + trace.get('cache_ecrit', 0) + trace.get('cache_lu', 0)
                bilan['sortie'] += trace.get('sortie', 0)
            if erreur:
                bilan['echecs'].append(une_ligne(erreur, 160))
                continue
            for cid in ids:
                v = x.get(cid)
                reponse = norm(v.get('tranchee')).strip() if isinstance(v, dict) else ''
                if reponse not in REPONSES:
                    continue
                ref = str(v.get('ref') or '').strip()
                bilan['avis'][cid] = {'tranchee': REPONSES[reponse] != 'non',
                                      'partielle': REPONSES[reponse] == 'en partie',
                                      'motif': une_ligne(v.get('motif'), 240), 'ref': ref if ref in permis[cid] else '',
                                      'par': 'modèle'}

    lire_lots(a_faire)
    # A candidate the answer left out (or a batch that failed) is asked again once, with the others left out.
    oubliees = [c for c in candidates if c['id'] not in bilan['avis']]
    if oubliees and len(oubliees) < len(candidates):
        lire_lots(lots(oubliees, refs))
    if bilan['echecs'] and not bilan['avis']:
        bilan['methode'] = 'sans modèle'
    bilan['usd'] = round(bilan['usd'], 4)
    return bilan


def candidates_du_fichier(chemin):
    """A hand-made list to judge: [{id, titre, question, date?, proposition?}]."""
    x = json.loads(pathlib.Path(chemin).read_text(encoding='utf-8'))
    sortie = []
    for q in x if isinstance(x, list) else x.get('candidates', []):
        if isinstance(q, dict) and q.get('id') and (q.get('titre') or q.get('question')):
            sortie.append({'id': str(q['id']), 'type': 'liste', 'titre': q.get('titre') or '',
                           'question': q.get('question') or q.get('titre'), 'proposition': q.get('proposition') or '',
                           'date': q.get('date'), 'majs': [], 'doublons': [], 'epic': '', 'sources': [],
                           'destinataire': 'client'})
    return sortie


def deja_tranche(studio, fichier=None, au=None, executer=None):
    """The list (`releve`, or `fichier`), the script's flags, then the model's on the candidates left."""
    if fichier:
        r = {'candidates': candidates_du_fichier(fichier), 'exclues': [], 'illisibles': [], 'compte': {}}
        refs = references(studio, au)
        for c in r['candidates']:
            c['deja_tranchee'] = tranchee_sans_modele(c, refs)
    else:
        r = releve(studio)
        refs = references(studio, au)
    restantes = [c for c in r['candidates'] if not c.get('deja_tranchee')]
    bilan = juger(restantes, refs, executer)
    for c in restantes:
        c['deja_tranchee'] = bilan['avis'].get(c['id'])
    r['modele'] = {k: v for k, v in bilan.items() if k != 'avis'}
    r['compte'] = dict(r['compte'], total=len(r['candidates']),
                       deja_tranchees_script=sum(1 for c in r['candidates'] if (c.get('deja_tranchee') or {}).get('par') == 'script'),
                       deja_tranchees_modele=sum(1 for c in r['candidates'] if (c.get('deja_tranchee') or {}).get('par') == 'modèle'
                                                 and c['deja_tranchee']['tranchee']),
                       non_verifiees=sum(1 for c in restantes if not c.get('deja_tranchee')))
    return r


# ---------- step 2: the sort, written in the Studio

CAS = re.compile(r'^C\d+$')


def aujourdhui():
    return dt.date.today().isoformat()


def ecrire_json(chemin, objet):
    chemin.parent.mkdir(parents=True, exist_ok=True)
    brouillon = chemin.with_name(chemin.name + '.tmp')
    brouillon.write_text(json.dumps(objet, ensure_ascii=False, indent=1) + '\n', encoding='utf-8')
    os.replace(brouillon, chemin)


def candidates_du_tri(studio, questionnaire=None):
    """(questionnaire, {id: candidate}, date) from projet/.questions-client/tri/<questionnaire>.candidates.json (the
    newest one by default). FileNotFoundError / ValueError, with a sentence for the PM."""
    dossier = pathlib.Path(studio) / DOSSIER / 'tri'
    fichiers = sorted(dossier.glob('*.candidates.json')) if dossier.is_dir() else []
    if questionnaire:
        chemin = dossier / f'{questionnaire}.candidates.json'
    elif fichiers:
        chemin = fichiers[-1]
    else:
        raise FileNotFoundError(f"Aucune liste de questions à trier dans {DOSSIER / 'tri'} : la page de tri n'a pas été préparée.")
    if not chemin.is_file():
        raise FileNotFoundError(f"La liste des questions du {questionnaire} est introuvable ({DOSSIER / 'tri' / chemin.name}).")
    try:
        x = json.loads(chemin.read_text(encoding='utf-8'))
        liste = x['candidates']
        assert isinstance(liste, list)
    except (OSError, ValueError, KeyError, TypeError, AssertionError):
        raise ValueError(f"La liste des questions à trier est illisible : {DOSSIER / 'tri' / chemin.name}.")
    nom = questionnaire or x.get('questionnaire') or chemin.name[:-len('.candidates.json')]
    return nom, {c['id']: c for c in liste if isinstance(c, dict) and isinstance(c.get('id'), str)}, x.get('date') or nom


def lignes_du_tri(chemin):
    """{id: row}: the rows of the page's database, as a list of {id, data}, a list of flat {id, sortie…} or a dict
    {id: {...}}."""
    x = json.loads(pathlib.Path(chemin).read_text(encoding='utf-8'))
    if isinstance(x, dict) and isinstance(x.get('docs'), list):
        x = x['docs']
    sortie = {}
    if isinstance(x, dict):
        for i, v in x.items():
            if isinstance(v, dict):
                sortie[str(i)] = v
        return sortie
    for r in x if isinstance(x, list) else []:
        if not isinstance(r, dict) or not r.get('id'):
            continue
        sortie[str(r['id'])] = r['data'] if isinstance(r.get('data'), dict) else r
    return sortie


def texte_libre(v):
    return ' '.join(str(v or '').replace('«', '"').replace('»', '"').split())


def note_sans_reponse(r):
    """The PM's note of a row when Claude has not answered it yet (no `retour`, or one older than the note), else ''."""
    note = texte_libre(r.get('note'))
    retour = r.get('retour') if isinstance(r.get('retour'), dict) else {}
    if not note or (texte_libre(retour.get('texte')) or texte_libre(retour.get('question'))) and \
            str(retour.get('maj') or '') >= str(r.get('note_maj') or ''):
        return ''
    return note


def valider(cid, r, c):
    """(entry for the JSON file, None) or (None, reason in French) for one row on candidate `c`."""
    sortie = norm(r.get('sortie')).strip()
    if sortie not in SORTIES:
        return None, f"sortie « {r.get('sortie') or ''} » inconnue"
    e = {'id': cid, 'sortie': sortie}
    if sortie == 'ecartee':                    # the former output, read as one of the two that replace it
        sortie = e['sortie'] = 'confirmee' if reference_deja(c) else 'sans_objet'
        e['lue_comme'] = sortie
    if sortie == 'confirmee':
        if not reference_deja(c):
            return None, "pas de décision citée par le Studio : choisis « Sans objet » ou une autre sortie"
        e['ref'] = reference_deja(c)
        if c['type'] == 'conflit' and norm(r.get('choix')).strip() in CHOIX:
            e['choix'] = norm(r.get('choix')).strip()
    if sortie == 'seance':
        seance = norm(r.get('seance')).strip()
        if seance not in SEANCES:
            return None, "séance à choisir (équipe tech, affinage, 3 amigos, COPIL ou autre)"
        e['seance'] = seance
        if seance == 'autre' and texte_libre(r.get('seance_libelle')):
            e['seance_libelle'] = texte_libre(r.get('seance_libelle'))
    if sortie == 'pm':
        if c['type'] == 'conflit':
            choix = norm(r.get('choix')).strip()
            if choix not in CHOIX:
                return None, "il faut dire quelle valeur vaut (la nouvelle ou l'ancienne)"
            e['choix'] = choix
        else:
            if not texte_libre(r.get('reponse')):
                return None, "tu tranches, mais sans écrire la réponse"
            e['reponse'] = texte_libre(r.get('reponse'))
    if sortie == 'sans_objet' and c['type'] == 'conflit':
        e['choix'] = 'garder'                  # « simple discussion »: nothing changes in the documents, the register keeps the trace
    formulation = texte_libre(r.get('formulation'))
    if formulation:                            # the PM took Claude's rewording: it is the question the client reads
        e['question'], e['question_studio'] = formulation, c.get('question') or ''
    e.update({'type': c.get('type') or 'question', 'titre': c.get('titre') or '',
              'doublons': [d['id'] for d in c.get('doublons') or [] if isinstance(d, dict) and d.get('id')]})
    return e, None


def reference_deja(c):
    """The reference (decision, rule…) that settles candidate `c` according to the Studio, '' when there is none."""
    d = c.get('deja_tranchee') or {}
    return str(d.get('ref') or '').strip() if d.get('tranchee') else ''


def reference_lisible(ref):
    """« PRJ-12 » as is, a date reference (a decision without a code) as « la décision du 20/11/2026 »."""
    return f"la décision du {registre.jjmmaaaa(ref)}" if DATE_ISO.fullmatch(ref or '') else ref


def motif_court(c):
    """What the Studio's settling entry decided, in one short sentence: without the « citée par … : » lead the sweep adds,
    without the reference repeated (« PRJ-12 a décidé que … »), cut at the first sentence."""
    d = c.get('deja_tranchee') or {}
    motif = str(d.get('motif') or '')
    motif = re.sub(r'^citée par \S+(?: \([^)]*\))? : ', '', motif).strip()
    if d.get('ref'):
        motif = re.sub(r'^' + re.escape(str(d['ref'])) + r'(?: \([^)]*\))? (?:a (?:décidé|retenu|fixé)|décide|dit|retient|fixe|prévoit) (?:que |qu\')\s*',
                       '', motif)
    premiere = re.split(r'(?<=\.) ', motif, maxsplit=1)[0]
    if len(premiere) >= 25:
        motif = premiere
    return une_ligne(motif, 180).rstrip(' .;')


def libelle_seance(e):
    return e.get('seance_libelle') or LIBELLE_SEANCE.get(e.get('seance'), e.get('seance') or '')


def puce_maj(e, c, pm, jour, questionnaire_date):
    """The line to add at the end of an open question's entry. The wording of « tranchée » and « sans objet » is what
    the Studio's own reading of a closed question recognises (`TRI_MAJ`, `TRANCHE_MAJ`)."""
    nom = ' '.join(re.sub(r'[()]', ' ', pm).split())
    tete = f"- ➡️ **MAJ {jour}** ({TRI}, {nom}) : "
    if e['sortie'] == 'pm':
        return tete + f"tranchée. {e['reponse']}"
    if e['sortie'] == 'client':
        return tete + f"gardée pour le questionnaire client du {registre.jjmmaaaa(questionnaire_date)}."
    if e['sortie'] == 'seance':
        return tete + f"gardée pour la séance {libelle_seance(e)}."
    if e['sortie'] == 'confirmee':
        motif = motif_court(c)
        return tete + f"tranchée par {reference_lisible(e['ref'])}" + (f" : {motif}{'' if motif.endswith('…') else '.'}" if motif else '.')
    if e['sortie'] == 'sans_objet':
        return tete + f"sans objet, clôturée au tri du {registre.jjmmaaaa(jour)}."
    return None


def poser_puces(studio, par_fichier, jour):
    """{id: 'ecrit' | 'deja' | 'introuvable'} : each file's bullets added at the end of their entry (after its last
    non-blank line), under the lock; a bullet already there (same words, any date) is not written twice."""
    etat = {}
    for rel, puces in par_fichier.items():
        def changer(texte, puces=puces, rel=rel):
            lignes = (texte or '').splitlines(keepends=True)
            ajouts = {}
            entrees = [x for x in conflits.entrees(texte or '', rel) if not x.get('puce')]
            for cid, (puce, c) in puces.items():
                memes = [x for x in entrees if x.get('code') == (c.get('code') or cid)]
                # one number written twice in the Studio: the entry at the candidate's line, else the one of its title
                e = memes[0] if len(memes) == 1 else next(
                    (x for x in memes if x['ligne'] == c.get('ligne')), None) or next(
                    (x for x in memes if STATUT_TITRE.sub('', x['libelle']).strip() == c.get('titre')), None)
                if not e:
                    etat[cid] = 'introuvable'
                    continue
                fin = min(e['fin'], len(lignes))
                while fin > e['ligne'] and not lignes[fin - 1].strip():
                    fin -= 1
                suite = puce.split('** ', 1)[1]
                if any(suite in l for l in lignes[e['ligne'] - 1:fin]):
                    etat[cid] = 'deja'
                    continue
                ajouts[fin] = puce
                etat[cid] = 'ecrit'
            for fin in sorted(ajouts, reverse=True):
                if not lignes[fin - 1].endswith('\n'):
                    lignes[fin - 1] += '\n'
                lignes.insert(fin, ajouts[fin] + '\n')
            return ''.join(lignes) if ajouts else None
        registre.modifier(pathlib.Path(studio) / rel, changer)
    return etat


def inscrire(studio, lignes, pm, questionnaire=None, essai=False, jour=None):
    """Writes the PM's sort. Returns {'questionnaire', 'date', 'retenues': [entries], 'ignorees': [(id, reason)],
    'non_triees': n, 'ecrit': [sentences], 'erreurs': [sentences], 'conflits': sentence}. `essai`: nothing written."""
    jour = jour or aujourdhui()
    nom, candidates, date = candidates_du_tri(studio, questionnaire)
    r = {'questionnaire': nom, 'date': date, 'retenues': [], 'ignorees': [], 'ecrit': [], 'erreurs': [], 'essai': essai,
         'notes': []}
    for cid, ligne in lignes.items():
        c = candidates.get(cid)
        if not c:
            r['ignorees'].append((cid, "elle n'est pas dans la liste du tri"))
            continue
        note = note_sans_reponse(ligne)
        if note:                               # Claude answers first: nothing of this row is inscribed yet
            r['notes'].append((cid, note))
            continue
        e, raison = valider(cid, ligne, c)
        if raison:
            r['ignorees'].append((cid, raison))
        else:
            r['retenues'].append(e)
    r['non_triees'] = len([i for i in candidates if i not in {e['id'] for e in r['retenues']} | {i for i, _ in r['ignorees']} | {i for i, _ in r['notes']}])
    fichier = pathlib.Path(studio) / DOSSIER / f'{nom}.json'
    existant = {'version': 1, 'questionnaire': nom, 'date': date, 'questions': []}
    if fichier.is_file():
        try:
            existant = json.loads(fichier.read_text(encoding='utf-8'))
            assert isinstance(existant['questions'], list)
        except (OSError, ValueError, KeyError, TypeError, AssertionError):
            raise ValueError(f"Le fichier du questionnaire est illisible, rien n'est écrit : {DOSSIER / fichier.name}.")
    # 1. the register: « Attend : client », the PM's answers on conflicts
    attend, puces = [], {}
    pour_attend = []
    for e in r['retenues']:
        c = candidates[e['id']]
        if e['sortie'] == 'client':
            pour_attend += [i for i in [e['id']] + e['doublons'] if CAS.match(i)]
        if e['type'] == 'question':
            puce = puce_maj(e, c, pm, jour, date)
            if puce and not c.get('fichier'):
                r['erreurs'].append(f"{e['id']} : on ne sait pas dans quel fichier est la question, rien d'écrit")
            elif puce:
                puces.setdefault(c.get('fichier') or '', {})[e['id']] = (puce, c)
    for e in r['retenues']:
        if e['sortie'] == 'confirmee' and e['type'] == 'conflit' and not e.get('choix'):
            r['erreurs'].append(f"{e['id']} : confirmé par {reference_lisible(e['ref'])}, mais la valeur que cette décision retient "
                                "n'est pas donnée : le conflit reste ouvert, à trancher par toi (onglet Conflits de Mon Studio)")
    if essai:
        for e in r['retenues']:
            r['ecrit'].append(decrire(e, candidates[e['id']]))
        r['conflits'] = registre.phrase_compte(conflits.compte(studio))
        return r
    tous = {c['id']: c for c in registre.ouverts(studio)['tous']}
    # only a case still open waits for the client: one settled since the list was made is left as it is
    a_marquer = [i for i in dict.fromkeys(pour_attend)
                 if i in tous and tous[i]['etat'] == 'ouvert' and tous[i]['file']['attend'] != 'client']
    for i in dict.fromkeys(pour_attend):
        if i not in tous:
            r['erreurs'].append(f"{i} : conflit introuvable dans le registre, « Attend : client » pas écrit")
        elif tous[i]['etat'] != 'ouvert':
            r['erreurs'].append(f"{i} : déjà tranché depuis la préparation du tri, il n'attend pas le client")
    touche = False
    if a_marquer:
        try:
            registre.rattacher_cas(registre.chemin_du_studio(studio), {i: {'attend': 'client'} for i in a_marquer})
            touche = True
            r['ecrit'].append(f"registre des conflits : {', '.join(a_marquer)} attend le client" if len(a_marquer) == 1
                              else f"registre des conflits : {', '.join(a_marquer)} attendent le client")
        except (OSError, ValueError, KeyError, registre.Illisible, registre.Change) as exc:
            r['erreurs'].append(f"« Attend : client » pas écrit ({exc})")
    for e in [e for e in r['retenues'] if e['type'] == 'conflit' and e['sortie'] in ('pm', 'confirmee', 'sans_objet') and e.get('choix')]:
        cas = next((x for x in registre.ouverts(studio)['ouverts'] if x['id'] == e['id']), None)
        if not cas:
            r['erreurs'].append(f"{e['id']} : le conflit n'est plus ouvert, rien d'écrit")
            r['ignorees'].append((e['id'], "le conflit n'est plus ouvert"))
            r['retenues'] = [x for x in r['retenues'] if x is not e]
            continue
        try:
            t = conflits.trancher_cas(studio, cas, CHOIX[e['choix']], pm)
        except (OSError, ValueError, KeyError, registre.Illisible, registre.Change) as exc:
            r['erreurs'].append(f"{e['id']} : pas tranché ({exc})")
            continue
        touche = touche or bool(t['ecrites'])
        r['ecrit'].append(f"conflit {e['id']} {phrase_conflit(e)}")
        r['erreurs'] += [f"{e['id']} : {x}" for x in t['erreurs']]
        r['erreurs'] += t['details']
    # 2. the open questions' files
    etat = {}
    try:
        etat = poser_puces(studio, puces, jour)
    except (OSError, registre.Illisible, registre.Change) as exc:
        r['erreurs'].append(f"mises à jour des questions pas écrites ({exc})")
    for rel, pu in puces.items():
        ecrites = [i for i in pu if etat.get(i) == 'ecrit']
        if ecrites:
            r['ecrit'].append(f"{rel} : une mise à jour sur {', '.join(ecrites)}")
        r['erreurs'] += [f"{i} : question introuvable dans {rel}, rien d'écrit" for i in pu if etat.get(i) == 'introuvable']
    # 3. the questionnaire file, merged by id
    ids = {e['id'] for e in r['retenues']}
    garde = [q for q in existant['questions'] if not (isinstance(q, dict) and q.get('id') in ids)]
    existant.update({'version': 1, 'questionnaire': existant.get('questionnaire') or nom, 'date': existant.get('date') or date,
                     'questions': garde + r['retenues']})
    if r['retenues']:
        ecrire_json(fichier, existant)
        r['ecrit'].append(f"{DOSSIER / fichier.name} : {pluriel(len(r['retenues']), 'question inscrite', 'questions inscrites')}")
    if touche:
        registre.copier_dans_mon_studio(studio)
    r['conflits'] = registre.phrase_compte(conflits.compte(studio))
    return r


def phrase_conflit(e, conditionnel=False):
    """What happened (or would happen) to a conflict the sort settles, in a few words."""
    vaut = 'la nouvelle valeur vaut' if e['choix'] == 'remplacer' else 'l’ancienne reste'
    verbe = 'serait ' if conditionnel else ''
    if e['sortie'] == 'sans_objet':
        return f"{verbe}réglé sans objet (« simple discussion » : rien ne change dans les documents, le registre garde la trace)"
    if e['sortie'] == 'confirmee':
        return f"{verbe}tranché d'après {reference_lisible(e['ref'])} ({vaut})"
    return f"{verbe}tranché ({vaut})" if conditionnel else f"tranché ({vaut})"


def decrire(e, c):
    s = e['sortie']
    if s == 'client':
        return f"{e['id']} partirait dans le questionnaire du client"
    if s == 'seance':
        return f"{e['id']} serait gardée pour la séance {libelle_seance(e)}"
    if e['type'] == 'conflit' and e.get('choix'):
        return f"conflit {e['id']} {phrase_conflit(e, True)}"
    if e['type'] == 'conflit':
        return f"conflit {e['id']} resterait ouvert (confirmé par {reference_lisible(e['ref'])}, valeur retenue pas donnée)"
    if s == 'confirmee':
        return f"{e['id']} serait fermée dans le Studio, avec {reference_lisible(e['ref'])} comme réponse"
    if s == 'sans_objet':
        return f"{e['id']} serait fermée dans le Studio comme sans objet"
    return f"{e['id']} serait tranchée par toi"


def texte_inscription(r):
    n = {s: [e for e in r['retenues'] if e['sortie'] == s] for s in SORTIES_ACTUELLES}
    tete = "Essai, rien n'est écrit. " if r['essai'] else ''
    lignes = [tete + f"Tri du questionnaire du {registre.jjmmaaaa(r['date'])} : {pluriel(len(r['retenues']), 'question triée', 'questions triées')} "
              f"({len(n['client'])} pour le client, {len(n['seance'])} pour une séance, {len(n['pm'])} que tu tranches, "
              f"{len(n['confirmee'])} décisions confirmées, {len(n['sans_objet'])} sans objet), "
              f"{r['non_triees']} pas encore triées (laissées telles quelles)."]
    lignes += [f"{i} : en attente de ta réponse à la note : « {n} »" for i, n in r['notes']]
    lignes += [('Serait fait : ' if r['essai'] else 'Écrit : ') + x for x in r['ecrit']]
    for e in r['retenues']:
        if e.get('lue_comme'):
            lignes.append(f"Ancienne sortie « Écartée » lue comme « "
                          f"{'Confirmer la décision tranchée' if e['lue_comme'] == 'confirmee' else 'Sans objet'} » : "
                          f"{e['id']} · {une_ligne(e.get('titre') or e['id'], 80)}. Vérifie qu'elle te convient.")
    for seance, titres in par_seance(r['retenues']).items():
        lignes.append(f"Séance {seance} : {pluriel(len(titres), 'question', 'questions')}")
        lignes += [f"- {t}" for t in titres]
    lignes += [f"Pas pris en compte : {i} ({m})." for i, m in r['ignorees']]
    lignes += [f"Attention : {x}." for x in r['erreurs']]
    lignes.append(r['conflits'] + '.')
    return '\n'.join(lignes)


def par_seance(entrees_tri, dates=None):
    """{séance label: ['title (questionnaire date)' or 'title']} of the entries sorted « seance »."""
    sortie = {}
    for e in entrees_tri:
        if e.get('sortie') == 'seance':
            t = une_ligne(e.get('titre') or e['id'], 110)
            sortie.setdefault(libelle_seance(e), []).append(f"{e['id']} · {t}" + (f" ({dates[e['id']]})" if dates else ''))
    return sortie


def seances(studio):
    """{séance label: [lines]}: every question kept for a session, in every questionnaire file."""
    entrees_tri, dates = [], {}
    for p in sorted((pathlib.Path(studio) / DOSSIER).glob('*.json')):
        try:
            x = json.loads(p.read_text(encoding='utf-8'))
            for q in x['questions']:
                if isinstance(q, dict) and q.get('sortie') == 'seance' and isinstance(q.get('id'), str):
                    entrees_tri.append(q)
                    dates[q['id']] = 'questionnaire du ' + registre.jjmmaaaa(x.get('date') or x.get('questionnaire') or p.stem)
        except (OSError, ValueError, KeyError, TypeError):
            continue
    return par_seance(entrees_tri, dates)


def texte_seances(r):
    if not r:
        return "Aucune question gardée pour une séance."
    lignes = []
    for seance, titres in r.items():
        lignes.append(f"Séance {seance} : {pluriel(len(titres), 'question', 'questions')}")
        lignes += [f"- {t}" for t in titres]
    return '\n'.join(lignes)


# ---------- what the PM reads

def pluriel(n, un, plusieurs):
    return f"{n} {un if n < 2 else plusieurs}"


def texte(r, studio):
    k = r['compte']
    lignes = []
    if 'questions_lues' in k:
        lignes.append(f"{pluriel(k['total'], 'question pour le client', 'questions pour le client')} : "
                      f"{k['questions']} questions ouvertes retenues sur {k['questions_lues']} lues, "
                      + (f"{pluriel(k['conflits'], 'conflit qui attend le client', 'conflits qui attendent le client')}, " if k['conflits'] else '')
                      + f"{k['regroupees']} regroupées sous une autre du même sujet"
                      + (f", {k['exclues']} déjà triées lors d'un questionnaire précédent" if k['exclues'] else '') + '.')
        if k.get('destinataire_inconnu'):
            lignes.append(f"{k['destinataire_inconnu']} sans destinataire écrit : à toi de dire si elles vont au client.")
    else:
        lignes.append(f"{pluriel(k['total'], 'question vérifiée', 'questions vérifiées')}.")
    tranchees = sum(1 for c in r['candidates'] if (c.get('deja_tranchee') or {}).get('tranchee'))
    if tranchees:
        lignes.append(f"{pluriel(tranchees, 'semble déjà tranchée', 'semblent déjà tranchées')} par le Studio : "
                      "elles restent dans la liste avec leur motif ; au tri, tu les confirmes (la question est fermée dans le Studio) ou tu les gardes.")
    m = r.get('modele')
    if m:
        if m['methode'] == 'modèle':
            lignes.append(f"Vérification par le modèle (Sonnet) : {pluriel(m['appels'], 'appel', 'appels')}, "
                          f"{m['entree'] + m['sortie']} tokens, {conflits.fr(round(m['usd'], 3))} $.")
        elif m['methode'] == 'sans modèle':
            lignes.append("Vérification par le modèle impossible (" + '; '.join(m['echecs'][:2])
                          + ") : seul le repérage sans modèle est fait.")
        if m['methode'] == 'modèle' and m['echecs']:
            lignes.append(f"{len(m['echecs'])} lot(s) sans réponse : leurs questions restent « non vérifiées ».")
    for x in r.get('illisibles') or []:
        lignes.append(f"Fichier de questionnaire illisible, ignoré : {DOSSIER / x}.")
    lignes.append('')
    for c in r['candidates']:
        tete = f"- {c['id']} · {une_ligne(c['titre'], 110)}"
        marques = []
        if c.get('epic'):
            marques.append(c['epic'])
        if c.get('destinataire') == 'inconnu':
            marques.append('destinataire inconnu')
        if marques:
            tete += f" [{', '.join(marques)}]"
        lignes.append(tete)
        lignes.append(f"  Question : {une_ligne(c.get('question'), 260)}")
        if c.get('proposition'):
            lignes.append(f"  Proposition : {une_ligne(c['proposition'], 200)}")
        d = c.get('deja_tranchee')
        if d and d['tranchee']:
            lignes.append(f"  Déjà tranchée ? {'En partie' if d.get('partielle') else 'Oui'}"
                          f"{' (' + d['ref'] + ')' if d.get('ref') else ''} : {d['motif']}"
                          f" ({'repéré sans modèle' if d['par'] == 'script' else 'avis du modèle'})")
        for x in c.get('doublons') or []:
            lignes.append(f"  Même sujet : {x['id']} « {une_ligne(x['titre'], 90)} »")
    return '\n'.join(lignes).rstrip()


def main(argv=None):
    p = argparse.ArgumentParser(prog='questions_client.py')
    sp = p.add_subparsers(dest='commande', required=True)
    x = sp.add_parser('candidates')
    x.add_argument('studio')
    x.add_argument('--json', action='store_true')
    x = sp.add_parser('deja-tranche')
    x.add_argument('studio')
    x.add_argument('--json', action='store_true')
    x.add_argument('--candidates', help='liste à vérifier à la place du relevé ([{id, titre, question, date}])')
    x.add_argument('--au', help='AAAA-MM-JJ : ignore les décisions et règles datées de ce jour ou après')
    x = sp.add_parser('inscrire')
    x.add_argument('studio')
    x.add_argument('--tri', required=True, help='ROWS.json : ce que la base de la page de tri contient')
    x.add_argument('--pm', required=True, help='nom du PM qui a trié')
    x.add_argument('--questionnaire', help='AAAA-MM-JJ (par défaut : la liste la plus récente)')
    x.add_argument('--essai', action='store_true', help="n'écrit rien, dit ce qui serait fait")
    x = sp.add_parser('seances')
    x.add_argument('studio')
    x.add_argument('--json', action='store_true')
    a = p.parse_args(argv)
    if not (pathlib.Path(a.studio) / 'projet').is_dir():
        print(f"Pas de dossier projet/ dans {a.studio} : ce n'est pas un Studio.", file=sys.stderr)
        return 2
    if a.commande == 'inscrire':
        try:
            lignes = lignes_du_tri(a.tri)
        except (OSError, ValueError):
            print(f"Le fichier du tri est introuvable ou illisible : {a.tri}.", file=sys.stderr)
            return 2
        try:
            r = inscrire(a.studio, lignes, a.pm, a.questionnaire, a.essai)
        except (OSError, ValueError) as exc:
            print(exc, file=sys.stderr)
            return 2
        print(texte_inscription(r))
        return 0
    if a.commande == 'seances':
        r = seances(a.studio)
        print(json.dumps(r, ensure_ascii=False, indent=1) if a.json else texte_seances(r))
        return 0
    r = releve(a.studio) if a.commande == 'candidates' else deja_tranche(a.studio, a.candidates, a.au)
    if a.json:
        print(json.dumps(r, ensure_ascii=False, indent=1))
    else:
        print(texte(r, a.studio))
    return 0


if __name__ == '__main__':
    sys.exit(main())
