#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Reader and writer of a Studio's conflict register, `projet/conflits.md`, without LLM nor dependency.

The format is the shared one (« Format du registre des conflits ») that `/studio:auto-ingest` writes too: one level-3
heading per case, then fixed `- **Champ** : valeur` lines. Every regular expression below is copied from it, letter
for letter. Nothing here may write anything that format does not read back:

- an id is never reused: new id = the largest C<n> found in the file (readable or not) + 1, C1 for an empty file;
- a new case is only appended at the end of the file; an existing case is never rewritten nor moved, except its
  `État` line and one exception (« Conflits à chaud », 0.3.32): its two optional lines `Epic` and `Attend` may be
  inserted, replaced or removed (`rattacher_cas`), in place or right before `État`; nothing else of the case changes;
  Settling and commenting from Mon Studio's tab (FACULTATIFS, `changer_champs`) may also write its optional fields.
- a case whose required field is missing or malformed is reported as unreadable, the others are still read;
- dates are DD/MM/YYYY in the file; a reader converts to ISO itself when it needs to.

One line outside any case, « Dernier passage : JJ/MM/AAAA », right under the title, tells the incremental re-read
(`conflits.py releve --incremental`) where to start. The format ignores text outside a case, so other readers skip it.

Used by `conflits.py` (the /cockpit:conflits skill) and, read-only, by Mon Studio's project view (copied next to
projets.py in ~/Mon Studio/.parc as registre_conflits.py).
"""
import contextlib
import datetime as dt
import os
import pathlib
import re
import time

# The one price list of the plugin, $ per million tokens: input, output, cache read (a cache write is input x 1.25).
# Anthropic list prices checked on 2026-11-15: Opus 5.5 4 / 20, Sonnet 5.5 2 / 10, Haiku 5.5 0.10 / 0.50 (prompts of
# 100,000 tokens or fewer, which every cockpit call stays under), cache reads at a twentieth of the input for Opus and
# Sonnet, a tenth for Haiku. conflits.py and Mon Studio's install.py both read it from here.
PRIX = {'opus': (4.0, 20.0, 0.20), 'sonnet': (2.0, 10.0, 0.10), 'haiku': (0.10, 0.50, 0.01)}
TITRE = '# Registre des conflits'
CHOIX = ('remplacer', 'à confirmer avec le client', 'simple discussion')
OPTIONS = ' · '.join(CHOIX)
CHEMIN = pathlib.Path('projet') / 'conflits.md'

# The format's expressions, verbatim (« Règles de lecture »).
CAS = re.compile(r'^### (C[1-9][0-9]*) · (.+)$')
DETECTE = re.compile(r'^- \*\*Détecté le\*\* : (\d{2}/\d{2}/\d{4})$')
ANCIENNE = re.compile(r'^- \*\*Ancienne valeur\*\* : (.+) \(source : (.+), (\d{2}/\d{2}/\d{4})\)$')
NOUVELLE = re.compile(r'^- \*\*Nouvelle valeur\*\* : (.+) \(source : (.+), (\d{2}/\d{2}/\d{4})\)$')
COMMUNIQUE = re.compile(r'^- \*\*Déjà communiqué au client\*\* : (oui|non)$')
OPTIONS_LIGNE = re.compile(r'^- \*\*Options\*\* : (.+)$')
ETAT = re.compile(r'^- \*\*État\*\* : (ouvert|tranché le (\d{2}/\d{2}/\d{4}) par (.+) : '
                  r'(remplacer|à confirmer avec le client|simple discussion))$')

# What starts a case or a field, to tell a malformed line from an unknown one.
TITRE_CAS = re.compile(r'^### C(\d+)\b')
TITRE_QUELCONQUE = re.compile(r'^#{1,6} ')
CHAMPS = {'Détecté le': DETECTE, 'Ancienne valeur': ANCIENNE, 'Nouvelle valeur': NOUVELLE,
          'Déjà communiqué au client': COMMUNIQUE, 'Options': OPTIONS_LIGNE, 'État': ETAT}
CHAMP = re.compile(r'^- \*\*(.+?)\*\* : ')

# The queue (file d'attente) shared with /studio:auto-ingest (agreed with it on 2026-11-10): the open cases of the
# register, with optional fields between « Options » and « État ». The format ignores unknown fields, so a reader that
# does not know them still reads the case. A case without « Niveau » is a real decision (never pre-answered without an
# opinion); a « Raisons » line makes it one whatever « Niveau » says; « Recommandé » absent or unknown is « à confirmer
# avec le client ».
FACULTATIFS = ('Niveau', 'Recommandé', 'Pourquoi', 'Contexte', 'Options expliquées', 'Raisons', 'Ajouté par', 'Epic',
               'Attend', 'Réponse', 'Tranché dans', 'Commentaire du PM', 'Reprise', 'Reformulé le')
# « Epic » (« EP-nnn · Créer un site », or « transverse »: the subject the case belongs to, to be asked at the moment
# that subject is worked) and « Attend » (« client »: the case waits for the client, not for the PM), 2026-11-29. Both
# are absent until the case is attached; absent « Attend » means it waits for the PM.
TRANSVERSE = 'transverse'
ATTEND = ('client',)
ID_EPIC = re.compile(r'^(EP-\d+)\b')
# « Réponse » (the PM's own words, when richer than the choice) and « Tranché dans » (the Studio file where the PM
# settled it): written by the reprise of decisions settled by hand before the tool (PM, Q12, 2026-11-15), and
# « Tranché dans : onglet Conflits » when the PM settles a case from Mon Studio's tab (PM, 2026-11-27).
# Settling from the tab (PM, 2026-11-27): « Commentaire du PM » (repeated, one line each, « JJ/MM/AAAA HH:MM · text »,
# every comment kept), « Reprise » (« en cours JJ/MM/AAAA HH:MM » while the case is reworded in the background after a
# comment, « en attente » when that failed: the morning pass retries), « Reformulé le » (JJ/MM/AAAA HH:MM), and
# « Options expliquées » (what each choice does for this case: « remplacer : … | à confirmer avec le client : … |
# simple discussion : … »; the « Options » line itself stays the format's fixed one).
REPETES = ('Commentaire du PM',)
COMMENTAIRE_MAX = 1000
SEPARATEUR_OPTIONS = ' | '
LIBELLES_OPTIONS = {'remplacer': 'Remplacer', 'à confirmer avec le client': 'À confirmer avec le client',
                    'simple discussion': 'Garder tel quel'}
DESCRIPTIONS_OPTIONS = {
    'remplacer': "L'ancienne valeur passe dans « Règles remplacées », marquée partout où elle est écrite.",
    'à confirmer avec le client': "L'ancienne valeur reste ; la nouvelle est notée à côté, à confirmer avec le client.",
    'simple discussion': "On ignore la nouvelle information ; l'ancienne valeur reste en vigueur. Le registre garde la trace."}
REPRISE = re.compile(r'^(en cours|en attente)(?: (\d{2}/\d{2}/\d{4} \d{2}:\d{2}))?$')
COMMENTAIRE = re.compile(r'^(\d{2}/\d{2}/\d{4}(?: \d{2}:\d{2})?) · (.+)$')
NIVEAUX = {'évident': 'evident', 'evident': 'evident', 'arbitrage': 'arbitrage'}
RAISONS = ('texte parti au client', 'argent ou contrat', 'source seulement orale', 'savoir propre au PM')
AJOUTE_PAR = ('ingestion auto', 'passe hebdomadaire', 'rattrapage', 'relecture', 'reprise')
DIR_CONFLITS = pathlib.Path('projet') / '.conflits'
SEUILS = {'relance_cas': 10, 'relance_jours': 14}     # PM, 2026-11-10: a reminder from 10 open cases or 14 days
DERNIER_PASSAGE = re.compile(r'^Dernier passage : (\d{2}/\d{2}/\d{4})$')
DATE = re.compile(r'^\d{2}/\d{2}/\d{4}$')


# Every code shown to the PM is followed by « · » and a short title (PM, 2026-11-10): a case (C3), a decision, a rule,
# a question, a story, a ticket. One definition for the conflicts skill and for Mon Studio's tab.
# A Studio code (PRJ-1, PRJB-46), a one-letter code (C3, D2, T5, S1, E1.2) or « Q-008 ». Not V1, V2: a
# product version, plain words for the PM.
CODE = re.compile(r'(?<![\w-])((?:[A-Z]{1,6}-\d{1,4})|(?:[A-UW-Z]\d{1,4}(?:\.\d{1,3})?)|(?:Q-?\d{1,4}))(?![\w-])')
SANS_TITRE = 'titre introuvable dans le Studio'
_TITRE_CODE = re.compile(r'^#{2,4}\s+~*([A-Z]{1,6}-\d{1,4})~*\s*[:·—–-]+\s*(.+?)\s*$')
_PUCE_CODE = re.compile(r'^[-*+]\s+\*\*~*([A-Z]{1,6}-\d{1,4})~*\*\*\s*[:·—–-]?\s*(.+)$')


def codes_nus(texte):
    """The codes of `texte` not followed by « · » and a title: what the PM must never see alone."""
    return [m.group(1) for m in CODE.finditer(texte or '') if not texte[m.end():m.end() + 3].startswith(' · ')]


def etiqueter(texte, titres, defaut=None):
    """Adds « · <title> » after each code of `texte` that has none: its title when known, else `defaut` (a code
    left bare only when `defaut` is None)."""
    def un(m):
        code = m.group(1)
        if m.string[m.end():m.end() + 3].startswith(' · '):
            return code
        titre = (titres or {}).get(code) or defaut
        return f'{code} · {titre}' if titre else code
    return CODE.sub(un, texte or '')


# What the PM is shown carries no code at all (PM, 2026-11-10, replacing « code · title »): no Studio code (decision,
# rule, question, story, ticket, ADR), no case id, no internal id, no class or cause letter. Codes stay in the register
# and in the markings written in the Studio, for traceability, and are given to the PM only when he asks.
CODES_PM = re.compile(r"(?<![\w-])(?:[A-Z]{1,6}-\d{1,4}|[A-UW-Z]\d{1,4}(?:\.\d{1,3})?|Q-?\d{1,4})(?![\w-])"
                      r"|(?<![\w'’-])(?<!\ble )(?<!\bdu )(?<!\bau )(?<!\bLe )(?<!\bDu )(?<!\bAu )(?<!\bun )(?<!\bUn )(?<!\bce )"
                      r"(?<!\bCe )PM(?![\w'’-])"
                      r"|(?<![\w'’-])(?:M|A|B|C|D|E|F|G|H|I)(?![\w'’-])")
# « le PM », « du PM », « au PM » name the person, the project manager, not the class « PM » (seen on 2026-11-10: five
# judgments of a real Studio refused for « le PM a tranché »).


def codes_pour_le_pm(texte):
    """The codes, ids and class letters of a text meant for the PM: it must give none."""
    return [m.group(0) for m in CODES_PM.finditer(texte or '')]


def sans_codes(texte, titres=None):
    """A text for the PM: « PRJ-2 · Remise relevée » and « PRJ-2 » (title known) become « Remise relevée »; a code
    without a known title is dropped, with the brackets or commas it leaves."""
    def un(m):
        suite = m.string[m.end():m.end() + 3]
        if suite.startswith(' · '):
            return '\x00'                     # its title follows: keep the title only
        return (titres or {}).get(m.group(1)) or ''
    t = CODE.sub(un, texte or '')
    t = t.replace('\x00 · ', '').replace('\x00', '')
    # A Studio title may itself carry a code (« Remplacement : décision prise (PRJ-74) »): what a substitution
    # brought back goes too (seen on a real Studio, 2026-11-10).
    t = CODE.sub('', t)
    t = re.sub(r'\(\s*[,;:/]*\s*\)', '', t)
    t = re.sub(r'\(\s*[,;/]\s*', '(', t)
    t = re.sub(r'\s*[,;/]\s*\)', ')', t)
    t = re.sub(r'(?:,\s*){2,}', ', ', t)
    t = re.sub(r'«\s*»', '', t)
    t = re.sub(r'\s+([,.;:)])', r'\1', t)
    t = re.sub(r'([(«])\s+', r'\1', t)
    t = re.sub(r'\s+(?:et|ou)\s*(?=[,.;)]|$)', '', t)
    t = re.sub(r'\s{2,}', ' ', t).strip(' ,;·—–-')
    return t


def chemin_lisible(rel):
    """A Studio path as the PM reads it, without the codes its folder and file names carry:
    « backlog/EPR-001-socle/USR-004-emails.md » becomes « backlog › socle › emails »."""
    parts = []
    for p in str(rel or '').replace('\\', '/').split('/'):
        p = re.sub(r'\.(md|txt|json|html?|pdf|docx?)$', '', p)
        p = re.sub(r'(?<![A-Za-z])[A-Z]{1,6}-\d{1,4}(?=$|[-_ ])', '', p)
        p = re.sub(r'^[-_ ]*\d{3}-', '', p)
        p = ' '.join(re.sub(r'[-_]+', ' ', p).split())
        if p:
            parts.append(p)
    return ' › '.join(parts)


def titre_court(texte, n=8):
    mots_ = re.sub(r'[*_`~✅❓🟢🔴⚠️➡️]', ' ', texte or '').split()
    return ' '.join(mots_[:n]).rstrip(' :;,.—–-') or ''


def titres_du_studio(studio):
    """{code: short title} from the Studio's stores (decisions, rules, questions, their sub-folder copies too), read
    only, for the codes a PM is shown. A store that cannot be read gives nothing."""
    titres = {}
    racine = pathlib.Path(studio) / 'projet'
    if not racine.is_dir():
        return titres
    for chemin, sous, fichiers in os.walk(racine):
        sous[:] = [d for d in sous if not d.startswith('.') and not d.startswith('rattrapage') and d != 'pilotage']
        for f in fichiers:
            if not f.startswith(('decisions-log', 'regles-metier', 'questions-ouvertes')) or not f.endswith('.md'):
                continue
            try:
                lignes = pathlib.Path(chemin, f).read_text(encoding='utf-8').splitlines()
            except (OSError, UnicodeDecodeError):
                continue
            for l in lignes:
                m = _TITRE_CODE.match(l) or _PUCE_CODE.match(l)
                if m:
                    titres.setdefault(m.group(1), titre_court(m.group(2)))
    return titres


def jjmmaaaa(jour=None):
    """A date as the register writes it: DD/MM/YYYY (today by default; accepts a date or an ISO string)."""
    if jour is None:
        jour = dt.date.today()
    if isinstance(jour, str):
        if DATE.match(jour):
            return jour
        jour = dt.date.fromisoformat(jour[:10])
    return jour.strftime('%d/%m/%Y')


def iso(jjmmaaaa_texte):
    """DD/MM/YYYY -> YYYY-MM-DD, or None."""
    if not isinstance(jjmmaaaa_texte, str) or not DATE.match(jjmmaaaa_texte):
        return None
    j, m, a = jjmmaaaa_texte.split('/')
    try:
        return dt.date(int(a), int(m), int(j)).isoformat()
    except ValueError:
        return None


def _lignes(texte):
    return [l.rstrip('\r\n') for l in texte.splitlines()]


def lire(texte):
    """The register's cases: {'cas': [...], 'illisibles': [...], 'dernier_passage': 'JJ/MM/AAAA' | None, 'max_id': n}.

    A case: {'id', 'n', 'sujet', 'detecte', 'ancienne': {texte, source, date}, 'nouvelle': {...}, 'communique': bool,
    'etat': 'ouvert' | 'tranché', 'tranche': None | {date, par, choix}, 'ligne', 'file': lire_file(...)}
    (ligne: its heading, from 1).
    An unreadable case: {'id', 'sujet', 'ligne', 'erreurs'}. Unknown fields and text outside cases are ignored."""
    lignes = _lignes(texte or '')
    sortie = {'cas': [], 'illisibles': [], 'dernier_passage': None, 'max_id': 0}
    courant = None

    def fermer():
        if courant is None:
            return
        erreurs = [f'champ « {nom} » absent' for nom in CHAMPS if nom not in courant['champs']]
        erreurs = courant['erreurs'] + erreurs
        if erreurs or not courant.get('titre_ok'):
            if not courant.get('titre_ok'):
                erreurs.insert(0, 'titre hors format (« ### C<n> · <sujet> »)')
            sortie['illisibles'].append({'id': courant['id'], 'sujet': courant['sujet'], 'ligne': courant['ligne'],
                                         'erreurs': erreurs})
            return
        c = courant['champs']
        etat = c['État']
        cas = {'id': courant['id'], 'n': int(courant['id'][1:]), 'sujet': courant['sujet'], 'ligne': courant['ligne'],
               'detecte': c['Détecté le'].group(1),
               'ancienne': dict(zip(('texte', 'source', 'date'), c['Ancienne valeur'].groups())),
               'nouvelle': dict(zip(('texte', 'source', 'date'), c['Nouvelle valeur'].groups())),
               'communique': c['Déjà communiqué au client'].group(1) == 'oui',
               'etat': 'ouvert' if etat.group(1) == 'ouvert' else 'tranché',
               'tranche': None if etat.group(1) == 'ouvert' else
               {'date': etat.group(2), 'par': etat.group(3), 'choix': etat.group(4)}}
        cas['file'] = lire_file(courant['extra'])
        sortie['cas'].append(cas)

    for i, ligne in enumerate(lignes, 1):
        if TITRE_QUELCONQUE.match(ligne):
            fermer()
            courant = None
            m_num = TITRE_CAS.match(ligne)
            if not m_num:
                continue
            sortie['max_id'] = max(sortie['max_id'], int(m_num.group(1)))
            m = CAS.match(ligne)
            courant = {'id': m.group(1) if m else 'C' + m_num.group(1), 'sujet': m.group(2) if m else ligne[4:].strip(),
                       'ligne': i, 'champs': {}, 'erreurs': [], 'titre_ok': bool(m), 'extra': {}}
            continue
        if courant is None:
            m = DERNIER_PASSAGE.match(ligne)
            if m:
                sortie['dernier_passage'] = m.group(1)
            continue
        m = CHAMP.match(ligne)
        if m and m.group(1) in REPETES:
            courant['extra'].setdefault(m.group(1), []).append(_une_ligne(ligne[m.end():]))
            continue
        if m and m.group(1) in FACULTATIFS and m.group(1) not in courant['extra']:
            courant['extra'][m.group(1)] = _une_ligne(ligne[m.end():])
            continue
        if not m or m.group(1) not in CHAMPS or m.group(1) in courant['champs']:
            continue                       # unknown field, free text, or a repeated field: ignored
        trouve = CHAMPS[m.group(1)].match(ligne)
        if trouve:
            courant['champs'][m.group(1)] = trouve
        else:
            courant['champs'][m.group(1)] = None
            courant['erreurs'].append(f'champ « {m.group(1)} » hors format')
    fermer()
    for x in sortie['illisibles']:
        x['erreurs'] = [e for e in x['erreurs'] if e]
    return sortie


def lire_file(extra):
    """The queue fields of a case, normalized: {'niveau': 'evident'|'arbitrage', 'recommande': a choice or None,
    'pourquoi', 'contexte', 'raisons': [...], 'ajoute_par', 'epic' (« EP-nnn », « transverse » or None), 'epic_texte'
    (the line's value), 'attend' (« client » or None)}. No « Niveau », or any reason: 'arbitrage'."""
    extra = extra or {}
    raisons = [r for r in (x.strip() for x in re.split(r'\s*;\s*', extra.get('Raisons') or '')) if r]
    niveau = NIVEAUX.get((extra.get('Niveau') or '').strip().lower(), 'arbitrage')
    if raisons:
        niveau = 'arbitrage'
    recommande = (extra.get('Recommandé') or '').strip()
    sortie = {'niveau': niveau, 'recommande': recommande if recommande in CHOIX else None,
              'pourquoi': extra.get('Pourquoi') or '', 'contexte': extra.get('Contexte') or '', 'raisons': raisons,
              'ajoute_par': extra.get('Ajouté par') or '',
              'epic': epic_de(extra.get('Epic')), 'epic_texte': (extra.get('Epic') or '').strip(),
              'attend': 'client' if (extra.get('Attend') or '').strip().lower() == 'client' else None,
              **{k: extra[n] for k, n in (('reponse', 'Réponse'), ('tranche_dans', 'Tranché dans')) if extra.get(n)}}
    # Settling from the tab (2026-11-27): only present when written, so that the case read back stays the same.
    commentaires = [lire_commentaire(x) for x in extra.get('Commentaire du PM') or []]
    if commentaires:
        sortie['commentaires'] = [x for x in commentaires if x]
    reprise = REPRISE.match((extra.get('Reprise') or '').strip())
    if reprise:
        sortie['reprise'] = reprise.group(1)
        if reprise.group(2):
            sortie['reprise_depuis'] = reprise.group(2)
    if extra.get('Reformulé le'):
        sortie['reformule_le'] = extra['Reformulé le']
    options = lire_options_expliquees(extra.get('Options expliquées'))
    if options:
        sortie['options_expliquees'] = options
    return sortie


def lire_commentaire(valeur):
    """« 27/11/2026 14:32 · text » → {'date', 'texte'}; a line without its date keeps its text, date ''."""
    valeur = _une_ligne(valeur)
    if not valeur:
        return None
    m = COMMENTAIRE.match(valeur)
    return {'date': m.group(1), 'texte': m.group(2)} if m else {'date': '', 'texte': valeur}


def lire_options_expliquees(valeur):
    """« remplacer : … | à confirmer avec le client : … | simple discussion : … » → {choice: description}."""
    sortie = {}
    for morceau in (valeur or '').split(SEPARATEUR_OPTIONS.strip()):
        nom, sep, description = morceau.partition(' : ')
        nom = nom.strip()
        if sep and nom in CHOIX and description.strip():
            sortie[nom] = _une_ligne(description)
    return sortie


def texte_options_expliquees(options):
    """{choice: description} → the « Options expliquées » value, in the order of CHOIX; '' when none."""
    return SEPARATEUR_OPTIONS.join(f"{c} : {_une_ligne(options[c]).replace('|', '/')}" for c in CHOIX
                                   if _une_ligne((options or {}).get(c)))


def options_du_cas(file):
    """The three choices of a case for Mon Studio's tab, its recommendation first: [{'choix', 'libelle',
    'description', 'recommande'}]. The description is the case's own (« Options expliquées ») when written."""
    file = file or {}
    rec = file.get('recommande')
    propres = file.get('options_expliquees') or {}
    ordre = ([rec] if rec in CHOIX else []) + [c for c in CHOIX if c != rec]
    return [{'choix': c, 'libelle': LIBELLES_OPTIONS[c], 'description': propres.get(c) or DESCRIPTIONS_OPTIONS[c],
             'recommande': c == rec} for c in ordre]


def epic_de(texte):
    """The epic id of an `Epic` value: « EP-nnn » for « EP-nnn · Créer un site », « transverse » for « transverse »
    (any case), None when the line is absent or says nothing readable."""
    texte = (texte or '').strip()
    m = ID_EPIC.match(texte)
    if m:
        return m.group(1)
    return TRANSVERSE if texte.lower().startswith(TRANSVERSE) else None


def lignes_file(file):
    """The optional queue lines of a case, in the agreed order, for what `file` gives (nothing for an empty dict)."""
    if not file:
        return []
    sortie = []
    niveau = file.get('niveau')
    if niveau in ('evident', 'arbitrage'):
        sortie.append(f"- **Niveau** : {'évident' if niveau == 'evident' else 'arbitrage'}")
    if file.get('recommande') in CHOIX:
        sortie.append(f"- **Recommandé** : {file['recommande']}")
    for cle, nom in (('pourquoi', 'Pourquoi'), ('contexte', 'Contexte')):
        if _une_ligne(file.get(cle)):
            sortie.append(f"- **{nom}** : {_une_ligne(file[cle])}")
    if texte_options_expliquees(file.get('options_expliquees')):
        sortie.append(f"- **Options expliquées** : {texte_options_expliquees(file['options_expliquees'])}")
    if file.get('raisons'):
        sortie.append(f"- **Raisons** : {' ; '.join(_une_ligne(r) for r in file['raisons'])}")
    if _une_ligne(file.get('ajoute_par')):
        sortie.append(f"- **Ajouté par** : {_une_ligne(file['ajoute_par'])}")
    if _une_ligne(file.get('epic_texte')):
        sortie.append(f"- **Epic** : {_une_ligne(file['epic_texte'])}")
    if file.get('attend') in ATTEND:
        sortie.append(f"- **Attend** : {file['attend']}")
    for cle, nom in (('reponse', 'Réponse'), ('tranche_dans', 'Tranché dans')):
        if _une_ligne(file.get(cle)):
            sortie.append(f"- **{nom}** : {_une_ligne(file[cle])}")
    return sortie


# ---------- the optional fields of an existing case (settling from Mon Studio's tab, PM, 2026-11-27)

def _nom_du_champ(ligne):
    m = CHAMP.match(ligne.rstrip('\r\n'))
    return m.group(1) if m else None


def changer_champs(chemin, cid, champs=None, ajouts=None, si_ouvert=False):
    """Rewrites optional fields of case `cid`, in place and under the lock: `champs` {name: value | None} replaces each
    named field's line (None removes it; a new one goes just before the État line); `ajouts` [(name, value)] appends
    lines of a repeated field (« Commentaire du PM ») after its last one, else before the État line. Only optional
    fields (FACULTATIFS): the format's fixed fields and every other line stay byte for byte. With `si_ouvert`, a case
    no longer open is left as it is (returns False). Returns True when something changed. KeyError when the case is
    absent, ValueError for a field that is not optional or a case without État line, Illisible, Change."""
    champs, ajouts = dict(champs or {}), list(ajouts or [])
    for nom in list(champs) + [n for n, _ in ajouts]:
        if nom not in FACULTATIFS:
            raise ValueError(f'champ non facultatif : {nom!r}')
    resultat = {'change': False}

    def etat_de(lignes):
        return next((i for i, l in enumerate(lignes) if _nom_du_champ(l) == 'État'), None)

    def changer(texte):
        if texte is None:
            raise KeyError(cid)
        lignes = texte.splitlines(keepends=True)
        bornes = _bornes(lignes, cid)
        if not bornes:
            raise KeyError(cid)
        nl = _fin_de_ligne(texte)
        debut, fin = bornes
        bloc = lignes[debut:fin]
        i_etat = etat_de(bloc)
        if i_etat is None:
            raise ValueError(f'{cid} : pas de ligne État')
        if si_ouvert and not bloc[i_etat].rstrip('\r\n').endswith(' : ouvert'):
            return None
        # The last line of a file may lack its newline: lines may move after it, so give it one.
        garde, places = [], {}
        for l in bloc:
            nom = _nom_du_champ(l)
            if nom in champs:
                places.setdefault(nom, len(garde))
                continue                      # replaced below, or removed
            garde.append(l if l.endswith(('\n', '\r')) else l + nl)
        neuves = {nom: f'- **{nom}** : {_une_ligne(v)}{nl}' for nom, v in champs.items() if _une_ligne(v)}
        # A replaced line keeps its place (last first, so that the earlier places hold); a new one goes before État.
        for nom in sorted((n for n in neuves if n in places), key=lambda n: -places[n]):
            garde.insert(places[nom], neuves[nom])
        i_etat = etat_de(garde)
        garde[i_etat:i_etat] = [neuves[n] for n in FACULTATIFS if n in neuves and n not in places]
        for nom, v in ajouts:
            if not _une_ligne(v):
                continue
            derniers = [i for i, l in enumerate(garde) if _nom_du_champ(l) == nom]
            garde.insert(derniers[-1] + 1 if derniers else etat_de(garde), f'- **{nom}** : {_une_ligne(v)}{nl}')
        if ''.join(garde) == ''.join(bloc) or [l.rstrip('\r\n') for l in garde] == [l.rstrip('\r\n') for l in bloc]:
            return None
        nouveau = ''.join(lignes[:debut] + garde + lignes[fin:])
        if any(x['id'] == cid for x in lire(nouveau)['illisibles']):
            raise ValueError(f'{cid} : illisible une fois écrit')
        resultat['change'] = True
        return nouveau
    modifier(chemin, changer)
    return resultat['change']


def maintenant_texte(maintenant=None):
    """« JJ/MM/AAAA HH:MM », local time (CONFLITS_MAINTENANT: an ISO time, for the tests)."""
    if maintenant is None and os.environ.get('CONFLITS_MAINTENANT'):
        maintenant = dt.datetime.fromisoformat(os.environ['CONFLITS_MAINTENANT'])
    if maintenant is None:
        maintenant = dt.datetime.now()
    if isinstance(maintenant, (int, float)):
        maintenant = dt.datetime.fromtimestamp(maintenant)
    return maintenant.strftime('%d/%m/%Y %H:%M')


def instant_du_texte(texte):
    """« JJ/MM/AAAA HH:MM » → a timestamp, or None."""
    try:
        return dt.datetime.strptime(texte or '', '%d/%m/%Y %H:%M').timestamp()
    except ValueError:
        return None


# ---------- the tickets to correct (PM, 2026-11-27): each case settled « remplacer » joins a queue the morning point
# reads, until the conflicts session has searched its tickets (tickets.json, « cherches »).

FILE_TICKETS = 'tickets-a-corriger.json'


def chemin_file_tickets(studio):
    return pathlib.Path(studio) / DIR_CONFLITS / FILE_TICKETS


def file_tickets(studio, garde=None):
    """The queue's entries still waiting: settled « remplacer », tickets not searched yet. `garde`: the queue as Mon
    Studio's snapshot keeps it, when the Studio cannot be read."""
    try:
        x = _lire_json(chemin_file_tickets(studio))
    except Exception:
        x = None
    if x is None:
        x = garde
    entrees = [e for e in ((x or {}).get('cas') or []) if isinstance(e, dict) and CAS_ID.match(str(e.get('cas') or ''))]
    try:
        cherches = set((_lire_json(pathlib.Path(studio) / DIR_CONFLITS / 'tickets.json') or {}).get('cherches') or [])
    except Exception:
        cherches = set()
    return [e for e in entrees if e['cas'] not in cherches]


def lire_fichier(chemin):
    """lire() on a file; an absent file is a register without cases."""
    try:
        texte = pathlib.Path(chemin).read_text(encoding='utf-8')
    except FileNotFoundError:
        texte = ''
    return lire(texte)


def chemin_du_studio(studio):
    return pathlib.Path(studio) / CHEMIN


def ouverts(studio):
    """The open cases of a Studio's register (a group of duplicates counts once: its main case), and its unreadable
    ones."""
    r = lire_fichier(chemin_du_studio(studio))
    lies = rattaches(groupes(studio))
    return {'ouverts': [c for c in r['cas'] if c['etat'] == 'ouvert' and c['id'] not in lies],
            'illisibles': r['illisibles'], 'dernier_passage': r['dernier_passage'], 'tous': r['cas']}


# ---------- writing

def _une_ligne(texte):
    return ' '.join(str(texte or '').split())


def _valeur(v):
    return f"{_une_ligne(v['texte'])} (source : {_une_ligne(v['source'])}, {jjmmaaaa(v['date'])})"


def bloc_du_cas(cid, sujet, ancienne, nouvelle, communique, detecte=None, etat='ouvert', file=None):
    """The lines of one case, exactly as the format lays them out; the queue's optional fields between « Options »
    and « État »."""
    return [f'### {cid} · {_une_ligne(sujet)}',
            f'- **Détecté le** : {jjmmaaaa(detecte)}',
            f'- **Ancienne valeur** : {_valeur(ancienne)}',
            f'- **Nouvelle valeur** : {_valeur(nouvelle)}',
            f"- **Déjà communiqué au client** : {'oui' if communique else 'non'}",
            f'- **Options** : {OPTIONS}'] + lignes_file(file) + [f'- **État** : {etat}']


class Illisible(OSError):
    """A file that exists but cannot be read as UTF-8 text (another encoding, a Drive file not downloaded, a refusal):
    it is never written to."""


class Change(RuntimeError):
    """The file changed between the read and the write (another writer, the night ingestion): nothing written."""


VERROU_S = 10          # how long a writer waits for the lock
VERROU_MORT_S = 120    # a lock older than this is left over by a writer that died


def empreinte(chemin):
    try:
        st = os.stat(chemin)
    except FileNotFoundError:
        return None
    return (st.st_mtime_ns, st.st_size)


def lire_existant(chemin):
    """(text, fingerprint): (None, None) when the file is absent; Illisible when it exists and cannot be read."""
    chemin = pathlib.Path(chemin)
    try:
        emp = empreinte(chemin)
        if emp is None:
            return None, None
        if chemin.is_dir():
            raise Illisible(f'{chemin} est un dossier')
        with open(chemin, encoding='utf-8', newline='') as f:
            return f.read(), emp
    except FileNotFoundError:
        return None, None
    except Illisible:
        raise
    except (OSError, UnicodeDecodeError) as exc:
        raise Illisible(f'{chemin} : {exc}') from exc


@contextlib.contextmanager
def verrou(chemin):
    """An exclusive lock next to the file (`.<name>.lock`), waited for VERROU_S seconds at most. A leftover `.tmp` of an
    earlier version is removed."""
    chemin = pathlib.Path(chemin)
    chemin.parent.mkdir(parents=True, exist_ok=True)
    lock = chemin.with_name('.' + chemin.name + '.lock')
    fin = time.time() + VERROU_S
    while True:
        try:
            fd = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            os.close(fd)
            break
        except FileExistsError:
            try:
                if time.time() - os.stat(lock).st_mtime > VERROU_MORT_S:
                    os.unlink(lock)
                    continue
            except FileNotFoundError:
                continue
            if time.time() > fin:
                raise Change(f'{chemin} : un autre outil écrit dedans (verrou {lock.name})')
            time.sleep(0.1)
    try:
        tmp = chemin.with_name('.' + chemin.name + '.tmp')
        if tmp.exists():
            tmp.unlink()
        yield
    finally:
        try:
            os.unlink(lock)
        except FileNotFoundError:
            pass


def _sur_place(chemin, texte, attendu):
    """Writes `texte` into the same file (same identity for the Drive), after checking it did not change."""
    if empreinte(chemin) != attendu:
        raise Change(f'{chemin} a changé depuis sa lecture')
    if attendu is None:
        with open(chemin, 'x', encoding='utf-8', newline='') as f:
            f.write(texte)
        return
    with open(chemin, 'r+', encoding='utf-8', newline='') as f:
        f.write(texte)
        f.truncate()


def modifier(chemin, fonction):
    """Under the lock: reads the file, `fonction(text or None)` gives the new text (None: nothing to write), writes it
    in place if the file did not change meanwhile. Returns what `fonction` returned. Illisible, Change."""
    with verrou(chemin):
        texte, emp = lire_existant(chemin)
        nouveau = fonction(texte)
        if nouveau is not None and nouveau != texte:
            _sur_place(chemin, nouveau, emp)
        return nouveau


def ajouter_fin(chemin, fonction):
    """Under the lock: `fonction(text or None)` gives what to append (None: nothing), appended in append mode, never a
    rewrite of what is there. Returns the appended text."""
    with verrou(chemin):
        texte, emp = lire_existant(chemin)
        ajout = fonction(texte)
        if not ajout:
            return None
        if empreinte(chemin) != emp:
            raise Change(f'{chemin} a changé depuis sa lecture')
        with open(chemin, 'a' if emp else 'x', encoding='utf-8', newline='') as f:
            f.write(ajout)
        return ajout


def _texte(chemin):
    return lire_existant(chemin)[0]


def _fin_de_ligne(texte):
    return '\r\n' if texte and '\r\n' in texte else '\n'


def trouver(texte, ancienne, nouvelle, sujet=None, par_sources=False):
    """An existing case with the same old and new value and sources (and subject, when given), or None: a re-run
    never registers a case twice."""
    for c in lire(texte or '')['cas']:
        if par_sources:
            # The case's identity: where the old and the new value come from, and when; not their wording.
            # A value dated by its file (« date inconnue, celle du fichier ») keeps its identity when the file changes:
            # the same case as /studio:auto-ingest sees it (agreed on 2026-11-10).
            # Its date then gives no identity: its wording does (two undated conflicts between the same files are two
            # cases).
            if all(_une_ligne(c[k]['source']) == _une_ligne(v['source'])
                   and ((_date_du_fichier(c[k]['texte']) and _date_du_fichier(v['texte'])
                         and _sans_date(c[k]['texte']) == _sans_date(v['texte']))
                        or (not (_date_du_fichier(c[k]['texte']) and _date_du_fichier(v['texte']))
                            and c[k]['date'] == jjmmaaaa(v['date'])))
                   for k, v in (('ancienne', ancienne), ('nouvelle', nouvelle))):
                return c
            continue
        if (_une_ligne(c['ancienne']['source']) == _une_ligne(ancienne['source'])
                and _une_ligne(c['nouvelle']['source']) == _une_ligne(nouvelle['source'])
                and _une_ligne(c['ancienne']['texte']) == _une_ligne(ancienne['texte'])
                and _une_ligne(c['nouvelle']['texte']) == _une_ligne(nouvelle['texte'])
                and (sujet is None or _une_ligne(c['sujet']) == _une_ligne(sujet))):
            return c
    return None


SUFFIXE_FICHIER = '(date inconnue, celle du fichier)'


def _date_du_fichier(texte):
    return _une_ligne(texte).endswith(SUFFIXE_FICHIER)


def _sans_date(texte):
    t = _une_ligne(texte)
    return t[:-len(SUFFIXE_FICHIER)].strip() if t.endswith(SUFFIXE_FICHIER) else t


def ajouter(chemin, sujet, ancienne, nouvelle, communique, detecte=None, par_sources=False, file=None, etat='ouvert',
            fusionner=False):
    """Appends a new case at the end of the register (created with its title when absent) and returns its id: open,
    or already settled when `etat` is a full « tranché le … par … : … » (the reprise of hand-made decisions).
    The same case already there (same values and sources): nothing written, its id returned. Raises ValueError when
    the case would not read back as written (a value on several lines, a date out of format).
    `fusionner`: a case about the same fact as an existing one (`cas_equivalent`) is attached to it (written, counted
    with it) or, when that one is settled and nothing is newer, not written at all: the id returned is the existing
    case's."""
    lignes_cas = {}

    def suite(texte):
        deja = trouver(texte, ancienne, nouvelle, None if par_sources else sujet, par_sources)
        if deja:
            lignes_cas['id'] = deja['id']
            return None
        if fusionner:
            eq = cas_equivalent(lire(texte or '')['cas'], groupes_du_registre(chemin), sujet, ancienne, nouvelle)
            if eq and eq[0] == 'ecarter':
                lignes_cas['id'] = eq[1]['id']
                return None
            if eq:
                lignes_cas['tete'] = eq[1]['id']
        cid = f"C{lire(texte or '')['max_id'] + 1}"
        lignes = bloc_du_cas(cid, sujet, ancienne, nouvelle, communique, detecte, etat=etat, file=file)
        relu = lire('\n'.join(lignes) + '\n')
        if relu['illisibles'] or len(relu['cas']) != 1 \
                or _une_ligne(relu['cas'][0]['ancienne']['texte']) != _une_ligne(ancienne['texte']) \
                or _une_ligne(relu['cas'][0]['nouvelle']['texte']) != _une_ligne(nouvelle['texte']):
            raise ValueError(f'cas illisible une fois écrit : {sujet!r}')
        lignes_cas['id'] = cid
        if texte is None:
            return TITRE + '\n\n' + '\n'.join(lignes) + '\n'
        nl = _fin_de_ligne(texte)
        debut = '' if texte.endswith(('\n', '\r')) or not texte else nl
        if texte.strip():
            debut += nl                  # a blank line before the new heading
        return debut + nl.join(lignes) + nl
    ajouter_fin(chemin, suite)
    if lignes_cas.get('tete'):
        grouper_cas(pathlib.Path(chemin).parent.parent, lignes_cas['id'], lignes_cas['tete'], 'rattachement automatique')
    return lignes_cas['id']


def _bornes(lignes, cid):
    """(start, end) indexes of case `cid` in `lignes` (end excluded), or None."""
    debut = None
    for i, l in enumerate(lignes):
        if TITRE_QUELCONQUE.match(l.rstrip('\r\n')):
            if debut is not None:
                return debut, i
            m = CAS.match(l.rstrip('\r\n'))
            if m and m.group(1) == cid:
                debut = i
    return (debut, len(lignes)) if debut is not None else None


def changer_etat(chemin, cid, choix=None, par=None, jour=None):
    """Rewrites the `État` line of case `cid`, and only that line, in place and under the lock: « tranché le
    JJ/MM/AAAA par <par> : <choix> », or « ouvert » when `choix` is None (« rouvre C3 »). Returns the new line, or None
    when it was already that. KeyError when the case is absent, ValueError when it has no État line or the choice is
    unknown, Illisible, Change.
    A group's main case (`projet/.conflits/groupes.json`) carries its attached cases with it: when they were still
    open they take the same answer; reopening the main case reopens those that had taken its answer, and only them."""
    nouvelle = '- **État** : ' + texte_etat(choix, par, jour)
    resultat = {}
    rattaches = groupes_du_registre(chemin).get(cid, [])

    def ligne_etat(lignes, ident):
        bornes = _bornes(lignes, ident)
        for i in range(*bornes) if bornes else ():
            m = CHAMP.match(lignes[i].rstrip('\r\n'))
            if m and m.group(1) == 'État':
                return i
        return None

    def changer(texte):
        if texte is None:
            raise KeyError(cid)
        lignes = texte.splitlines(keepends=True)
        if not _bornes(lignes, cid):
            raise KeyError(cid)
        i = ligne_etat(lignes, cid)
        if i is None:
            raise ValueError(f'{cid} : pas de ligne État')
        brute = lignes[i].rstrip('\r\n')
        avant, change = brute, False
        if brute != nouvelle:
            lignes[i] = nouvelle + lignes[i][len(brute):]
            resultat['ligne'] = nouvelle
            change = True
        suivant = '- **État** : ouvert' if choix is None else None
        for autre in rattaches:
            j = ligne_etat(lignes, autre)
            if j is None:
                continue
            b = lignes[j].rstrip('\r\n')
            # tranchant: only a still-open attached case follows; rouvrant: only one that had taken the main answer
            if (choix is not None and b == '- **État** : ouvert') or (choix is None and b == avant and b != suivant):
                lignes[j] = nouvelle + lignes[j][len(b):]
                change = True
        return ''.join(lignes) if change else None
    modifier(chemin, changer)
    return resultat.get('ligne')


def rattacher_cas(chemin, changements):
    """The one exception to « an existing case is never rewritten » besides `État`: the `Epic` and `Attend` lines of
    existing cases, in one atomic write under the lock. `changements` = {case id: {'epic': 'EP-nnn · Créer un site' |
    'transverse', 'attend': 'client' | None}}; a key left out is left as it is, `attend` None removes the line. A line
    already there is replaced where it stands, else inserted right before `État`; nothing else of any case changes, and
    the text is read back before it is written (a write that would change a case's reading is refused: ValueError).
    Returns the ids of the cases whose text changed. KeyError for an absent case, Illisible, Change."""
    modifies = []
    for cid, c in changements.items():
        if not CAS_ID.match(cid):
            raise ValueError(f'identifiant de cas invalide : {cid!r}')
        if c.get('epic') is not None and not epic_de(_une_ligne(c['epic'])):
            raise ValueError(f"{cid} : epic illisible ({c['epic']!r})")
        if c.get('attend') is not None and c['attend'] not in ATTEND:
            raise ValueError(f"{cid} : « Attend » vaut {' ou '.join(ATTEND)}, pas {c['attend']!r}")

    def changer(texte):
        if texte is None:
            raise KeyError(next(iter(changements), ''))
        lignes = texte.splitlines(keepends=True)
        for cid, c in changements.items():
            bornes = _bornes(lignes, cid)
            if not bornes:
                raise KeyError(cid)
            debut, fin = bornes
            fin_etat = None
            place = {}
            for i in range(debut, fin):
                m = CHAMP.match(lignes[i].rstrip('\r\n'))
                if m and m.group(1) in ('Epic', 'Attend') and m.group(1) not in place:
                    place[m.group(1)] = i
                elif m and m.group(1) == 'État' and fin_etat is None:
                    fin_etat = i
            if fin_etat is None:
                raise ValueError(f'{cid} : pas de ligne État')
            nl = lignes[fin_etat][len(lignes[fin_etat].rstrip('\r\n')):] or '\n'
            neuf = {}
            if c.get('epic') is not None:
                neuf['Epic'] = f"- **Epic** : {_une_ligne(c['epic'])}"
            if 'attend' in c:
                neuf['Attend'] = f"- **Attend** : {c['attend']}" if c['attend'] else None
            avant_etat = []
            for nom in ('Epic', 'Attend'):
                if nom not in neuf:
                    continue
                if nom in place:
                    lignes[place[nom]] = (neuf[nom] + nl) if neuf[nom] else None
                elif neuf[nom]:
                    avant_etat.append(neuf[nom] + nl)
            if avant_etat:
                lignes[fin_etat] = ''.join(avant_etat) + lignes[fin_etat]
            lignes = [l for l in lignes if l is not None]
        nouveau = ''.join(lignes)
        avant, apres = lire(texte), lire(nouveau)
        if len(avant['cas']) != len(apres['cas']) or len(avant['illisibles']) != len(apres['illisibles']):
            raise ValueError('écriture refusée : elle changerait la lecture du registre')
        for a, b in zip(avant['cas'], apres['cas']):
            if {k: v for k, v in a.items() if k not in ('file', 'ligne')} != {k: v for k, v in b.items() if k not in ('file', 'ligne')}:
                raise ValueError(f"écriture refusée : le cas {a['id']} changerait au-delà de ses lignes Epic et Attend")
        for cid in changements:
            modifies.append(cid)
        return nouveau
    avant_texte = {}

    def suivre(texte):
        avant_texte['t'] = texte
        return changer(texte)
    nouveau = modifier(chemin, suivre)
    if nouveau is None or nouveau == avant_texte.get('t'):
        return []
    a, b = avant_texte['t'].splitlines(), nouveau.splitlines()
    return [cid for cid in modifies if _bloc(a, cid) != _bloc(b, cid)]


def _bloc(lignes, cid):
    bornes = _bornes([l + '\n' for l in lignes], cid)
    return lignes[bornes[0]:bornes[1]] if bornes else None


def texte_etat(choix=None, par=None, jour=None):
    """The value of an `État` line: « ouvert » (choix None), else « tranché le JJ/MM/AAAA par <par> : <choix> ».
    ValueError for an unknown choice, a missing name or anything the format would not read back."""
    if choix is None:
        return 'ouvert'
    if choix not in CHOIX:
        raise ValueError(f'choix inconnu : {choix!r}')
    par = _une_ligne(par)
    if not par:
        raise ValueError('le nom du PM manque')
    valeur = f'tranché le {jjmmaaaa(jour)} par {par} : {choix}'
    if not ETAT.match('- **État** : ' + valeur):
        raise ValueError(f'état hors format : {valeur!r}')
    return valeur


def poser_dernier_passage(chemin, jour=None):
    """Writes « Dernier passage : JJ/MM/AAAA » outside any case, right under the title (the line is replaced when
    present). Creates the register with its title when absent. Never touches a case."""
    ligne = f'Dernier passage : {jjmmaaaa(jour)}'

    def poser(texte):
        if texte is None:
            return TITRE + '\n\n' + ligne + '\n'
        nl = _fin_de_ligne(texte)
        lignes = texte.splitlines(keepends=True)
        dans_un_cas = False
        for i, l in enumerate(lignes):
            brute = l.rstrip('\r\n')
            if TITRE_QUELCONQUE.match(brute):
                dans_un_cas = bool(TITRE_CAS.match(brute))
                continue
            if not dans_un_cas and DERNIER_PASSAGE.match(brute):
                if brute == ligne:
                    return None
                lignes[i] = ligne + l[len(brute):]
                return ''.join(lignes)
        # Not there yet: under the title (or at the top when the file has none), before the first case.
        pos = 0
        for i, l in enumerate(lignes):
            if l.rstrip('\r\n') == TITRE:
                pos = i + 1
                break
        ajout = [nl, ligne + nl] if pos else [ligne + nl, nl]
        if pos and pos < len(lignes) and lignes[pos].strip() == '':
            lignes[pos:pos + 1] = [nl, ligne + nl, lignes[pos]]
        else:
            if pos and pos == len(lignes) and not lignes[-1].endswith(('\n', '\r')):
                lignes[-1] += nl
            lignes[pos:pos] = ajout
        return ''.join(lignes)
    modifier(chemin, poser)
    return ligne


# ---------- what Mon Studio shows: the new cases not seen yet, the reminder (PM, 2026-11-10)
#
# Two small files of the conflicts session, in projet/.conflits/, read here and by Mon Studio, never by the ingestion:
# - vu.json {"vu": <the largest case number the PM has been shown>}: ids are never reused, so a case above it is new;
# - reglages.json {"relance_cas": 10, "relance_jours": 14}: the reminder's thresholds for this Studio.

def _lire_json(chemin):
    import json
    try:
        x = json.loads(pathlib.Path(chemin).read_text(encoding='utf-8'))
    except (OSError, ValueError, UnicodeDecodeError):
        return None
    return x if isinstance(x, dict) else None


def lire_vu(studio):
    x = _lire_json(pathlib.Path(studio) / DIR_CONFLITS / 'vu.json') or {}
    v = x.get('vu')
    return v if isinstance(v, int) and v >= 0 else 0


def lire_reglages(studio):
    """The reminder's thresholds of this Studio, each a whole number from 1 to 365, else the default."""
    x = _lire_json(pathlib.Path(studio) / DIR_CONFLITS / 'reglages.json') or {}
    return {k: x[k] if isinstance(x.get(k), int) and not isinstance(x.get(k), bool) and 1 <= x[k] <= 365 else d
            for k, d in SEUILS.items()}


def lire_accord_mecaniques(studio):
    """The PM's agreement for this Studio (`mecaniques_auto` in projet/.conflits/reglages.json): True, False, or None."""
    return accord_mecaniques(_lire_json(pathlib.Path(studio) / DIR_CONFLITS / 'reglages.json'))


def _jour(jjmmaaaa_texte):
    try:
        return dt.date.fromisoformat(iso(jjmmaaaa_texte))
    except (TypeError, ValueError):
        return None


def tranches(texte):
    """The register's journal (PM, Q12, 2026-11-15): every settled case, the most recent first: {'id', 'sujet', 'date'
    (JJ/MM/AAAA), 'par', 'choix', 'reponse' (the PM's own words, when the register keeps them), 'ajoute_par',
    'tranche_dans'}. What was settled, when, by whom; the open cases are not in it."""
    sortie = []
    for c in lire(texte or '')['cas']:
        if not c['tranche']:
            continue
        f = c.get('file') or {}
        sortie.append({'id': c['id'], 'n': c['n'], 'sujet': c['sujet'], 'date': c['tranche']['date'],
                       'par': c['tranche']['par'], 'choix': c['tranche']['choix'], 'reponse': f.get('reponse') or '',
                       'ajoute_par': f.get('ajoute_par') or '', 'tranche_dans': f.get('tranche_dans') or ''})
    sortie.sort(key=lambda x: (iso(x['date']) or '', x['n']), reverse=True)
    return sortie


# Cases kept in the register for the record, never shown as conflicts in the tab's journal (PM, Q16, 2026-11-23): what
# the reprise of 10/11 took in that was not two values of one fact (a duplicate marked, a banner put, a question
# closed, a word left). The register's format allows no field added to an existing case, so the list lives next to
# it, in `projet/.conflits/hors-journal.json`: {"cas": {"C4": "<reason, in words>"}, "le": "AAAA-MM-JJ", "par": "…"}.
def chemin_hors_journal(studio):
    return pathlib.Path(studio) / DIR_CONFLITS / 'hors-journal.json'


def hors_journal(studio, garde=None):
    """{case id: reason} of the cases the journal does not show; {} when none or unreadable. `garde`: the copy kept
    in Mon Studio's snapshot, read when the Studio's own file cannot be (the Drive refused)."""
    try:
        x = __import__('json').loads(chemin_hors_journal(studio).read_text(encoding='utf-8'))
    except FileNotFoundError:
        x = {}
    except (OSError, ValueError, UnicodeDecodeError):
        x = garde
    x = x if isinstance(x, dict) else {}
    cas = x.get('cas')
    return {k: str(v) for k, v in cas.items() if isinstance(k, str) and CAS_ID.match(k)} if isinstance(cas, dict) else {}


def mettre_hors_journal(studio, ids, raison, par, jour=None):
    """Adds `ids` (cases of the register) to the list; returns the ids added. Nothing is written in the register."""
    import json
    connus = {c['id'] for c in lire_fichier(chemin_du_studio(studio))['cas']}
    inconnus = [i for i in ids if i not in connus]
    if inconnus:
        raise ValueError(f"cas absents du registre : {', '.join(inconnus)}")
    x = _lire_json(chemin_hors_journal(studio)) or {}
    cas = dict(hors_journal(studio))
    ajoutes = [i for i in dict.fromkeys(ids) if i not in cas]
    cas.update({i: raison for i in ajoutes})
    chemin = chemin_hors_journal(studio)
    chemin.parent.mkdir(parents=True, exist_ok=True)
    tmp = chemin.with_name('.' + chemin.name + '.tmp')
    tmp.write_text(json.dumps(dict(x, cas=dict(sorted(cas.items(), key=lambda kv: int(kv[0][1:]))),
                                   le=iso(jjmmaaaa(jour)) if jour else dt.date.today().isoformat(), par=par),
                              ensure_ascii=False, indent=1), encoding='utf-8')
    os.replace(tmp, chemin)
    return ajoutes


CAS_ID = re.compile(r'^C[1-9][0-9]*$')


# The mechanical cases (« Conflits à chaud », 2026-11-29): a case whose answer needs no judgment, recognised only by
# what the relevé itself writes, never by free text. Three kinds:
# - 'jumeau': an html page without the banner of its markdown twin (the relevé's genre « jumeau »: the old value starts
#   with PAGE_SANS_BANDEAU, its source is an html page, the new value is the twin's banner line, from a non-html file);
# - 'compteur': a count the relevé itself made (« …, compte du relevé dans <file> », the new value's source is that
#   file), recommended « remplacer » and without any reason that makes it a real decision;
# - 'doublon': the same four values (old and new, text and source) as a case registered earlier.
# The answer to apply is `choix`: « remplacer » for the first two (the banner is the twin's, the count is the relevé's),
# « simple discussion » for a duplicate (nothing to change in the documents: the first case carries the decision).
PAGE_SANS_BANDEAU = 'page sans bandeau, présentée comme à jour'
COMPTE_DU_RELEVE = re.compile(r', compte du relevé dans (.+)$')
MECANIQUES = ('jumeau', 'compteur', 'doublon')


def _html(chemin):
    return str(chemin or '').lower().endswith(('.html', '.htm'))


def _valeurs(c):
    return tuple((c[k]['texte'], c[k]['source']) for k in ('ancienne', 'nouvelle'))


def est_page_jumelle(a, n):
    """True when the old value `a` and the new value `n` (dicts texte/source) are those of the relevé's « page html sans
    le bandeau de son document jumeau »: the page is the old value's source, the twin's banner the new value."""
    return a['texte'].startswith(PAGE_SANS_BANDEAU) and _html(a['source']) and not _html(n['source']) \
        and n['texte'].lstrip().startswith(('>', '⚠'))


def index_des_valeurs(cas):
    """{(old value, its source, new value, its source): [cases, in the file's order]}: `mecanique` finds a duplicate
    without going through the whole register for each case (a 1 500-case register took seconds in a hook)."""
    index = {}
    for o in cas:
        index.setdefault(_valeurs(o), []).append(o)
    return index


def mecanique(c, cas=(), index=None):
    """None, or {'genre': 'jumeau' | 'compteur' | 'doublon', 'choix': the answer to apply, 'de': the case a duplicate
    repeats} when the open case `c` is mechanical. `cas`: the register's cases (a duplicate is found among the ones
    registered before it; `index`: index_des_valeurs(cas), when the caller asks for many cases). A case that waits for
    the client is never mechanical."""
    f = c.get('file') or {}
    if c.get('etat') != 'ouvert' or f.get('attend'):
        return None
    a, n = c['ancienne'], c['nouvelle']
    if est_page_jumelle(a, n):
        return {'genre': 'jumeau', 'choix': 'remplacer', 'de': None}
    m = COMPTE_DU_RELEVE.search(n['texte'])
    if m and m.group(1).strip() == n['source'] and f.get('recommande') == 'remplacer' and not f.get('raisons') \
            and f.get('niveau') == 'evident':
        return {'genre': 'compteur', 'choix': 'remplacer', 'de': None}
    voisins = [o for o in (index.get(_valeurs(c), ()) if index is not None else cas)
               if o['n'] < c['n'] and (index is not None or _valeurs(o) == _valeurs(c))]
    if voisins:
        return {'genre': 'doublon', 'choix': 'simple discussion', 'de': voisins[0]['id']}
    return None


def texte_orpheline(o):
    """The line of the day's orphan case (conflits.orpheline_du_jour), as the PM reads it: its title, the two dated
    values, the recommendation, and how to answer by voice."""
    reco = o.get('recommande') or ''
    return (f"« {o['titre']} » : avant, {o['ancienne']} ; maintenant, {o['nouvelle']}. "
            + (f"Recommandé : {reco}." if reco else "Pas de recommandation : à toi de proposer.")
            + f" Réponds à la voix, par exemple « {o['titre']}, {reco or 'remplacer'} » : une session du Studio écrit la réponse.")


def accord_mecaniques(reglages):
    """True, False or None (not asked yet) : the PM's agreement to apply the mechanical cases alone."""
    v = (reglages or {}).get('mecaniques_auto')
    return v if isinstance(v, bool) else None


def repartir(cas, auto=None, groupes=None):
    """The open cases in three lists: ('pm' the PM's own, 'client' waiting for the client, 'mecaniques' applied by
    themselves). Mechanical cases leave the PM's list unless the PM said he wants to see them (`auto` False).
    `groupes`: the register's groups (see `groupes`): a case attached to a main case is not counted, a group counts once."""
    lies = rattaches(groupes)
    ouverts = [c for c in cas if c['etat'] == 'ouvert' and c['id'] not in lies]
    client = [c for c in ouverts if c['file']['attend']]
    reste = [c for c in ouverts if not c['file']['attend']]
    index = index_des_valeurs(cas) if auto is not False and reste else None
    meca = [c for c in reste if auto is not False and mecanique(c, cas, index)]
    ids = {c['id'] for c in meca}
    return {'pm': [c for c in reste if c['id'] not in ids], 'client': client, 'mecaniques': meca}


def compter(cas, auto=None, groupes=None):
    """The one count of open conflicts, shared by every view (Mon Studio, the morning point, `conflits.py compte`):
    {'ouverts' (all the open cases), 'pm' (those waiting for the PM himself: without « Attend : client », not
    mechanical), 'client' (those waiting for the client), 'mecaniques' (those that need no judgment: applied by
    themselves once the PM agreed, `auto` True, or waiting for his agreement, `auto` None; with `auto` False he sees
    them with the others, 0 here), 'accord' (`auto`), 'evident' and 'arbitrage' (the PM's, by level)}. What the PM is
    told is 'pm'. `groupes`: a group of duplicates counts once."""
    r = repartir(cas, auto, groupes)
    return {'ouverts': len(r['pm']) + len(r['client']) + len(r['mecaniques']), 'pm': len(r['pm']),
            'client': len(r['client']), 'mecaniques': len(r['mecaniques']), 'accord': auto,
            # PM, 2026-12-03 (Q13): a case judged « for the client » stays the PM's own; this is how many of his cases
            # carry that proposal (a subset of 'pm'). It goes to the client only when he decides so.
            'propose_client': sum(1 for c in r['pm'] if c['file']['recommande'] == 'à confirmer avec le client'),
            'evident': sum(1 for c in r['pm'] if c['file']['niveau'] == 'evident'),
            'arbitrage': sum(1 for c in r['pm'] if c['file']['niveau'] == 'arbitrage')}


def pluriel(n, un, plusieurs):
    return f"{n} {un if n < 2 else plusieurs}"


def phrase_compte(c):
    """The count in words, from `compter` (or etat_du_registre, which carries the same keys): « 22 conflits attendent
    ta décision (8 évidents, 14 à trancher un par un), 36 attendent le client, 3 s'appliquent seuls », « Aucun conflit
    n'attend ta décision » when the PM has none. The mechanical cases: « M s'appliquent seuls » once the PM agreed,
    « M mécaniques attendent ton accord » before."""
    n = c.get('a_traiter') or c            # etat_du_registre nests the levels in 'a_traiter', compter does not
    if not c['pm']:
        phrase = "Aucun conflit n'attend ta décision"
    else:
        phrase = (f"{c['pm']} conflit{'s attendent' if c['pm'] > 1 else ' attend'} ta décision "
                  f"({pluriel(n['evident'], 'évident', 'évidents')}, {n['arbitrage']} à trancher un par un)")
        k = c.get('propose_client') or 0
        if k:
            phrase += f", dont {k} que je propose d'envoyer au client si tu es d'accord"
    if c['client']:
        phrase += f", {c['client']} attend{'ent' if c['client'] > 1 else ''} le client"
    m = c.get('mecaniques') or 0
    if m:
        if c.get('accord'):
            phrase += f", {m} s'applique{'nt' if m > 1 else ''} seul{'s' if m > 1 else ''}"
        else:
            phrase += f", {m} mécanique{'s attendent' if m > 1 else ' attend'} ton accord"
    return phrase


def etat_du_registre(texte, vu=0, reglages=None, aujourdhui=None, groupes=None):
    """What Mon Studio shows of a register: {'ouverts' (all the open cases), 'pm', 'client', 'mecaniques' and 'accord'
    (see `compter`), 'nouveaux' (the PM's open cases above `vu`), 'a_traiter' (the PM's, by level), 'jours' (days without
    a treatment, counted from the last answer or from the oldest open case if it came after), 'relance' (True from
    `relance_cas` cases waiting for the PM, or `relance_jours` days without a treatment), 'raison' (in words), 'seuils',
    'illisibles'}. A case that waits for the client is not the PM's to settle: it does not ring the reminder. `reglages`
    may carry `mecaniques_auto` (the PM's agreement). `groupes`: the register's groups: an attached case is not counted."""
    r = lire(texte or '')
    reglages = dict(reglages or {})
    auto = accord_mecaniques(reglages)
    seuils = dict(SEUILS, **{k: v for k, v in reglages.items() if k in SEUILS})
    aujourdhui = aujourdhui or dt.date.today()
    pm = repartir(r['cas'], auto, groupes)['pm']
    n = compter(r['cas'], auto, groupes)
    tranches = [d for d in (_jour(c['tranche']['date']) for c in r['cas'] if c['tranche']) if d]
    detectes = [d for d in (_jour(c['detecte']) for c in pm) if d]
    jours = 0
    if pm and (tranches or detectes):
        depuis = max(([max(tranches)] if tranches else []) + ([min(detectes)] if detectes else []))
        jours = max(0, (aujourdhui - depuis).days)
    raisons = []
    if n['pm'] and n['pm'] >= seuils['relance_cas']:
        raisons.append(f"{n['pm']} conflit{'s' if n['pm'] > 1 else ''} à traiter")
    if n['pm'] and jours >= seuils['relance_jours']:
        raisons.append(f"rien de traité depuis {jours} jours")
    return {'ouverts': n['ouverts'], 'pm': n['pm'], 'client': n['client'], 'mecaniques': n['mecaniques'], 'accord': auto,
            'propose_client': n['propose_client'],
            'nouveaux': sum(1 for c in pm if c['n'] > (vu or 0)),
            'a_traiter': {'evident': n['evident'], 'arbitrage': n['arbitrage']},
            'jours': jours, 'relance': bool(raisons), 'raison': ', '.join(raisons), 'seuils': seuils,
            'illisibles': len(r['illisibles']), 'max_id': r['max_id'], 'dernier_passage': r['dernier_passage'],
            'tranches': sum(1 for c in r['cas'] if c['tranche'])}


# ---------- the same fact registered twice (PM, 2026-11-29)
#
# The register's identity of a case is where its two values come from (sources and dates), never the fact they speak
# of. Two documents saying the same thing in two ways, or one fact met from two other documents the next week, gave
# two cases, and the PM was asked the same question several times (a real Studio: « capteur en défaut » in five
# cases, one question about the light mode already settled on 11/11 asked again). Two gestures, without any model:
# - a new case about the same fact as an existing one is attached to it (or left out when that one is settled and
#   nothing newer than its decision backs the new one);
# - `regrouper` gathers the duplicates already there: a main case, the others attached. One answer settles the group
#   (`changer_etat` carries it), the count shows a group once. Nothing is deleted nor rewritten in the register: the
#   groups live next to it, in `projet/.conflits/groupes.json` {"groupes": {"C27": ["C48", "C66"]}, "le", "par"}.

def chemin_groupes(studio):
    return pathlib.Path(studio) / DIR_CONFLITS / 'groupes.json'


def _nettoyer_groupes(x):
    """{main id: [attached ids]} from what the file says: well-formed ids only, nobody attached twice or to itself,
    no chain (an attached case is never a main case)."""
    brut = x.get('groupes') if isinstance(x, dict) else None
    if not isinstance(brut, dict):
        return {}
    sortie = {}
    for tete, ids in brut.items():
        if isinstance(tete, str) and CAS_ID.match(tete) and isinstance(ids, list):
            sortie[tete] = [i for i in ids if isinstance(i, str) and CAS_ID.match(i) and i != tete]
    for tete in list(sortie):
        if any(tete in v for k, v in sortie.items() if k != tete):
            sortie.pop(tete)                  # attached elsewhere: its own list is ignored
    vus = set()
    for tete, ids in sortie.items():
        sortie[tete] = [i for i in dict.fromkeys(ids) if i not in sortie and i not in vus]
        vus.update(sortie[tete])
    return {k: v for k, v in sortie.items() if v}


def groupes(studio, garde=None):
    """{main case id: [attached ids]}; {} when none or unreadable. `garde`: the copy kept in Mon Studio's snapshot, read
    when the Studio's own file cannot be (the Drive refused)."""
    try:
        x = __import__('json').loads(chemin_groupes(studio).read_text(encoding='utf-8'))
    except FileNotFoundError:
        x = {}
    except (OSError, ValueError, UnicodeDecodeError):
        x = garde
    return _nettoyer_groupes(x)


def groupes_du_registre(chemin):
    """The groups of the register file `chemin` (<Studio>/projet/conflits.md)."""
    return groupes(pathlib.Path(chemin).parent.parent)


def rattaches(g):
    """The ids attached to a main case, in a `groupes` dict (None: none)."""
    return {i for ids in (g or {}).values() for i in ids}


def principal_de(g, cid):
    """The main case of `cid` (itself when it is not attached)."""
    return next((t for t, ids in (g or {}).items() if cid in ids), cid)


MOTS_VIDES = frozenset("""
    les des une aux ces ses nos vos par pour sur dans avec sans sous vers chez entre contre face apres avant depuis
    que qui quoi dont est sont etre ont avoir pas plus moins non oui aussi encore toujours deja tout tous toute
    mais donc car comme ainsi alors cet cette leur elle elles ils lui eux nous vous mon ton son
    deux trois quatre premier premiere seulement seule seul meme autre autres ceux celui celle""".split())

_CODE_STUDIO = re.compile(r'(?<![\w-])([A-Z]{2,6}-\d{1,4})(?![\w-])')


def mots_du_sujet(sujet):
    """The significant words of a case's title: lower case, no accent, no plural, no filler. « Capteur en défaut :
    alertes » -> {capteur, defaut, alerte}."""
    import unicodedata
    t = ''.join(c for c in unicodedata.normalize('NFKD', str(sujet or '')) if not unicodedata.combining(c)).casefold()
    sortie = set()
    for w in re.findall(r'[a-z0-9]+', t):
        if len(w) < 3 or w in MOTS_VIDES or w.isdigit():
            continue
        sortie.add(w[:-1] if len(w) > 4 and w[-1] in 'sx' else w)
    return sortie


def codes_du_cas(c):
    """The Studio codes (PRJ-122, PRJ-93…) in the two values of a case."""
    return set(_CODE_STUDIO.findall(' '.join(str(c[k]['texte']) for k in ('ancienne', 'nouvelle'))))


def _empreinte_fait(c):
    return {'mots': mots_du_sujet(c['sujet']), 'codes': codes_du_cas(c)}


def meme_fait(a, b):
    """Why two cases (as `_empreinte_fait` gives them) speak of the same fact, in words, or None. Two rules, strict: a
    wrong link would silence a question that deserves its own answer (tried on 2026-11-29 and dropped: « words that no
    other title carries », which joined « story map » and « question ouverte » of unrelated cases).
    - titles with at least two words in common, half of all their words at least;
    - the same Studio references: exactly the same set and one word of title in common, or at least half of all they
      cite and two words in common."""
    communs = a['mots'] & b['mots']
    if len(communs) >= 2 and len(communs) / len(a['mots'] | b['mots']) >= 0.5:
        return 'titres voisins'
    if communs and a['codes'] and b['codes']:
        part = len(a['codes'] & b['codes']) / len(a['codes'] | b['codes'])
        if part == 1 or (part >= 0.5 and len(communs) >= 2):
            return 'mêmes références du Studio'
    return None


def _avant_decision(c, ref):
    """True when no value of `c` is dated after the day `ref` was settled: nothing newer than the decision."""
    jour = _jour(ref['tranche']['date'])
    dates = [_jour(c[k]['date']) for k in ('ancienne', 'nouvelle')]
    return bool(jour) and all(d and d <= jour for d in dates)


def cas_equivalent(cas, g, sujet, ancienne, nouvelle):
    """For a case about to be registered: ('rattacher', main case, rule) when it speaks of the same fact as an open
    case, ('ecarter', settled case, rule) when it speaks of a settled one and nothing in it is newer than that
    decision, else None. `cas`: the register's cases, `g`: its groups."""
    nouveau = _empreinte_fait({'sujet': sujet, 'ancienne': ancienne, 'nouvelle': nouvelle})
    par_id = {c['id']: c for c in cas}
    emp = {c['id']: _empreinte_fait(c) for c in cas}
    candidats = []
    for c in sorted(cas, key=lambda x: x['n']):
        regle = meme_fait(nouveau, emp[c['id']])
        if regle:
            candidats.append((par_id.get(principal_de(g, c['id']), c), regle))
    for tete, regle in candidats:
        if tete['etat'] == 'ouvert':
            return 'rattacher', tete, regle
    for tete, regle in candidats:
        if tete['etat'] != 'ouvert' and _avant_decision({'ancienne': ancienne, 'nouvelle': nouvelle}, tete):
            return 'ecarter', tete, regle
    return None


def proposer_groupes(texte, g=None):
    """What `regrouper` would do on the register `texte`, without writing: {'groupes': [{'principal', 'rattaches',
    'regles', 'ferme' (the main case is settled: the attached ones close with it)}], 'a_part': [{'id', 'raison'}]
    (open cases that look like a settled one but carry something newer: they stay apart), 'avant', 'apres' (open cases
    counted before and after), 'nouveau' (the groups as they would be written)}. Idempotent: what is already grouped
    is kept, a new duplicate joins its group."""
    r = lire(texte or '')
    cas = {c['id']: c for c in r['cas']}
    g = {t: [i for i in ids if i in cas] for t, ids in _nettoyer_groupes({'groupes': g}).items() if t in cas}
    lies = rattaches(g)
    tetes = [c for c in r['cas'] if c['id'] not in lies]
    emp = {c['id']: _empreinte_fait(c) for c in tetes}
    parent = {c['id']: c['id'] for c in tetes}

    def racine(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x
    regles = {}
    for i, a in enumerate(tetes):
        for b in tetes[i + 1:]:
            regle = meme_fait(emp[a['id']], emp[b['id']])
            if regle:
                parent[racine(b['id'])] = racine(a['id'])
                regles[frozenset((a['id'], b['id']))] = regle
    composantes = {}
    for c in tetes:
        composantes.setdefault(racine(c['id']), []).append(c)
    propositions, a_part = [], []
    for membres in composantes.values():
        if len(membres) < 2:
            continue
        membres.sort(key=lambda c: c['n'])
        decides = [c for c in membres if c['etat'] != 'ouvert']
        if decides:
            ref = max(decides, key=lambda c: (_jour(c['tranche']['date']) or dt.date.min, -c['n']))
            suivent = [c for c in membres if c['etat'] == 'ouvert' and _avant_decision(c, ref)]
            a_part += [{'id': c['id'], 'raison': f"{ref['id']} est tranché le {ref['tranche']['date']}, ce cas porte "
                                                 "une date plus récente"}
                       for c in membres if c['etat'] == 'ouvert' and c not in suivent]
            tete, ferme = ref, True
        else:
            tete, ferme = membres[0], False
            suivent = membres[1:]
        if not suivent:
            continue
        ids = {c['id'] for c in membres}
        propositions.append({'principal': tete['id'], 'ferme': ferme, 'rattaches': [c['id'] for c in suivent],
                             'regles': sorted({v for k, v in regles.items() if k <= ids})})
    nouveau = {t: list(ids) for t, ids in g.items()}
    for p in propositions:
        nouveau.setdefault(p['principal'], [])
        for i in p['rattaches']:
            nouveau[p['principal']] += [i] + nouveau.pop(i, [])
    fermes = {i for p in propositions if p['ferme'] for i in p['rattaches']}

    def compte(gg, sauf=()):
        lies_gg = rattaches(gg)
        return sum(1 for c in r['cas'] if c['etat'] == 'ouvert' and c['id'] not in lies_gg and c['id'] not in sauf)
    return {'groupes': propositions, 'a_part': a_part, 'avant': compte(g), 'apres': compte(nouveau, fermes),
            'nouveau': {t: list(dict.fromkeys(ids)) for t, ids in nouveau.items()}}


def ecrire_groupes(studio, g, par, jour=None):
    """Writes `projet/.conflits/groupes.json` (atomically, next to the register; never the register itself)."""
    import json
    chemin = chemin_groupes(studio)
    chemin.parent.mkdir(parents=True, exist_ok=True)
    tmp = chemin.with_name('.' + chemin.name + '.tmp')
    tmp.write_text(json.dumps({'groupes': dict(sorted(g.items(), key=lambda kv: int(kv[0][1:]))),
                               'le': iso(jjmmaaaa(jour)) if jour else dt.date.today().isoformat(), 'par': par},
                              ensure_ascii=False, indent=1), encoding='utf-8')
    os.replace(tmp, chemin)


def regrouper(studio, par, appliquer=False, jour=None):
    """The one gesture over a register's duplicates. Without `appliquer`: the proposal (`proposer_groupes`). With: the
    groups written, then the attached cases of a settled group take its État line (the only line of the register
    that changes); nothing is deleted. Returns the proposal."""
    chemin = chemin_du_studio(studio)
    texte = _texte(chemin) or ''
    proposition = proposer_groupes(texte, groupes(studio))
    if not appliquer or not proposition['groupes']:
        return proposition
    ecrire_groupes(studio, proposition['nouveau'], par, jour)
    cas = {c['id']: c for c in lire(texte)['cas']}
    for p in proposition['groupes']:
        if p['ferme']:
            t = cas[p['principal']]['tranche']
            for i in p['rattaches']:
                changer_etat(chemin, i, t['choix'], t['par'], t['date'])
    return proposition


def detacher(studio, cid, par, jour=None):
    """Takes `cid` out of its group (a wrong link): it counts again on its own. The answer it took with the group stays
    until the PM reopens it. True when it was attached."""
    g = groupes(studio)
    tete = principal_de(g, cid)
    if tete == cid:
        return False
    g[tete] = [i for i in g[tete] if i != cid]
    ecrire_groupes(studio, {t: ids for t, ids in g.items() if ids}, par, jour)
    return True


def grouper_cas(studio, cid, tete, par, jour=None):
    """Attaches case `cid` to the main case `tete` (written in groupes.json)."""
    g = groupes(studio)
    g.setdefault(tete, []).append(cid)
    ecrire_groupes(studio, g, par, jour)


# ---------- the copy Mon Studio's tab reads (2026-11-18)
#
# The connector that serves Mon Studio's page cannot read the Drive (macOS refuses it): it reads the register from the
# snapshot ~/Mon Studio/.parc/projets-sources.json, refreshed by a hook at a session's start and turn's end, five
# minutes at most often. Right after the first relevé of a real Studio the tab showed no case while the register held
# 19. So every command of conflits.py that writes the register, or what the PM has seen of it, copies them into that
# snapshot at once, without an LLM: the register's text, vu.json, reglages.json and the time of the copy
# (`conflits_copie`, which a refresh read before it never overwrites). Nothing is written when Mon Studio is not
# installed (no ~/Mon Studio/.parc).

INSTANTANE = 'projets-sources.json'


def _dossier_mon_studio(studio):
    """The Studio's key in the snapshot, as projets.dossier_normal makes it (NFC, without the app's worktree)."""
    import unicodedata
    chemin = unicodedata.normalize('NFC', os.path.normpath(os.path.expanduser(str(studio))))
    m = re.match(r'^(.+?)/\.claude/worktrees/[^/]+(?:/.*)?$', chemin)
    return m.group(1) if m else chemin


def copier_dans_mon_studio(studio, maintenant=None):
    """Copies the register of `studio` into Mon Studio's snapshot. True when it is there (or Mon Studio is not
    installed: nothing to follow), False when the copy could not be written: the tab then follows within minutes."""
    import json
    base = pathlib.Path(os.environ.get('MON_STUDIO') or (pathlib.Path.home() / 'Mon Studio')) / '.parc'
    if not base.is_dir():
        return True
    try:
        texte = chemin_du_studio(studio).read_text(encoding='utf-8')
    except FileNotFoundError:
        texte = ''
    except (OSError, UnicodeDecodeError):
        return False
    chemin = base / INSTANTANE
    try:
        tout = json.loads(chemin.read_text(encoding='utf-8'))
    except FileNotFoundError:
        tout = None
    except (OSError, ValueError, UnicodeDecodeError):
        return False
    if not isinstance(tout, dict) or not isinstance(tout.get('dossiers'), dict):
        tout = {'version': 1, 'ecrit': 0, 'dossiers': {}}
    # Mon Studio keys a Studio as the sessions' folder says it; a plan keeps its real path (/private/var, a symlink):
    # every key of the same real folder gets the copy, else the Studio's own key.
    vrai = os.path.realpath(_dossier_mon_studio(studio))
    cles = [k for k in tout['dossiers'] if os.path.realpath(k) == vrai] or [_dossier_mon_studio(studio)]
    copie = {'conflits': texte, 'conflits_vu': _lire_json(pathlib.Path(studio) / DIR_CONFLITS / 'vu.json'),
             'conflits_reglages': _lire_json(pathlib.Path(studio) / DIR_CONFLITS / 'reglages.json'),
             'conflits_hors_journal': _lire_json(chemin_hors_journal(studio)),
             'conflits_groupes': _lire_json(chemin_groupes(studio)),
             'conflits_tickets': _lire_json(chemin_file_tickets(studio)),
             'conflits_copie': time.time() if maintenant is None else maintenant}
    for cle in cles:
        entree = tout['dossiers'].get(cle)
        tout['dossiers'][cle] = dict(entree if isinstance(entree, dict) else {}, **copie)
    tmp = chemin.with_name(f'{chemin.name}.{os.getpid()}.tmp')
    try:
        tmp.write_text(json.dumps(tout, ensure_ascii=False, indent=1), encoding='utf-8')
        os.replace(tmp, chemin)
    except OSError:
        try:
            tmp.unlink()
        except OSError:
            pass
        return False
    return True


# ---------- the tab's decisions waiting for the Drive (2026-12-02)
#
# The connector that serves Mon Studio's page is started by the desktop app through its `disclaimer` helper, so macOS
# treats its python3 as a process of its own, without the consent to change files in Google Drive: every write of the
# « Conflits » tab failed (« Operation not permitted », 02/12 on a real Studio). The connector now never writes the
# Studio: each click is an entry of ~/Mon Studio/.parc/conflits-file.json, where it may write. The tab and every count
# read the register with the entries still waiting laid over it (texte_avec_la_file), so a decision shows as taken at
# once. `conflits.py appliquer-file`, run where the Drive can be written (launched by the cockpit hook at each
# session's start and turn's end, and before any conflits.py command on that Studio), writes them through the same
# path as before (conflits.onglet) and takes them out of the queue.

FILE_ONGLET = 'conflits-file.json'
ACTIONS_FILE = ('choisir', 'revenir', 'commenter')


def chemin_file_onglet():
    return pathlib.Path(os.environ.get('MON_STUDIO') or (pathlib.Path.home() / 'Mon Studio')) / '.parc' / FILE_ONGLET


def cle_studio(studio):
    """The Studio's key in the queue: as Mon Studio names it (NFC, without the app's worktree)."""
    return _dossier_mon_studio(studio)


def meme_studio(a, b):
    a, b = cle_studio(a), cle_studio(b)
    return a == b or os.path.realpath(a) == os.path.realpath(b)


def _entrees_valides(x):
    brut = x.get('entrees') if isinstance(x, dict) else None
    return [e for e in brut or [] if isinstance(e, dict) and isinstance(e.get('id'), str)
            and isinstance(e.get('studio'), str) and e.get('action') in ACTIONS_FILE
            and isinstance(e.get('cas'), str) and CAS_ID.match(e['cas'])]


def lire_file_onglet(studio=None):
    """The entries still waiting, oldest first; only those of `studio` when given. [] when none or unreadable."""
    entrees = _entrees_valides(_lire_json(chemin_file_onglet()))
    return [e for e in entrees if studio is None or meme_studio(e['studio'], studio)]


def modifier_file_onglet(fonction):
    """Under the lock, in ~/Mon Studio/.parc: `fonction(entries)` gives the new list (None: unchanged). Returns what it
    returned. Change when the lock stays taken; OSError when the queue cannot be written."""
    import json
    chemin = chemin_file_onglet()
    with verrou(chemin):
        avant = _entrees_valides(_lire_json(chemin))
        apres = fonction(list(avant))
        if apres is not None and apres != avant:
            tmp = chemin.with_name(f'{chemin.name}.{os.getpid()}.tmp')
            tmp.write_text(json.dumps({'version': 1, 'entrees': apres}, ensure_ascii=False, indent=1) + '\n',
                           encoding='utf-8')
            os.replace(tmp, chemin)
        return apres


def nouvelle_entree(studio, action, cas, choix=None, texte=None, pm=None, quand=None):
    import uuid
    return {'id': uuid.uuid4().hex[:12], 'studio': cle_studio(studio), 'action': action, 'cas': cas,
            'choix': choix, 'texte': texte, 'pm': pm, 'le': maintenant_texte(quand)}


def texte_avec_la_file(studio, texte, garde_groupes=None, entrees=None):
    """The register's text as it will be once the waiting entries of `studio` are written: each one laid over a copy
    of the text in a temporary folder, by the register's own writers (changer_etat, rattacher_cas, changer_champs) and
    the same rules as conflits.onglet (a group's main case carries its attached cases). The Studio is never touched;
    an entry that cannot be laid over is skipped. `texte` itself when nothing waits."""
    import json
    import tempfile
    entrees = lire_file_onglet(studio) if entrees is None else entrees
    if not entrees or texte is None:
        return texte
    with tempfile.TemporaryDirectory(prefix='conflits-file-') as tmp:
        copie = pathlib.Path(tmp)
        chemin = chemin_du_studio(copie)
        chemin.parent.mkdir(parents=True)
        with open(chemin, 'w', encoding='utf-8', newline='') as f:
            f.write(texte)
        g = groupes(studio, garde_groupes)
        if g:
            chemin_groupes(copie).parent.mkdir(parents=True, exist_ok=True)
            chemin_groupes(copie).write_text(json.dumps({'groupes': g}), encoding='utf-8')
        for e in entrees:
            try:
                appliquer_a_la_copie(chemin, e)
            except (OSError, KeyError, ValueError, RuntimeError):
                continue
        with open(chemin, encoding='utf-8', newline='') as f:
            return f.read()


def appliquer_a_la_copie(chemin, e):
    """One entry on a register file that is a copy (texte_avec_la_file): only the register's lines, as onglet writes
    them; plans, documents, journal and tickets wait for the real write."""
    c = next((x for x in lire_fichier(chemin)['cas'] if x['id'] == e['cas']), None)
    if c is None:
        return
    attend = (c.get('file') or {}).get('attend')
    if e['action'] == 'choisir':
        if c['etat'] != 'ouvert':
            return
        if e.get('choix') == 'à confirmer avec le client':
            if attend != 'client':
                rattacher_cas(chemin, {c['id']: {'attend': 'client'}})
            return
        changer_etat(chemin, c['id'], e.get('choix'), e.get('pm') or 'le PM', _jour_de(e.get('le')))
        changer_champs(chemin, c['id'], {'Tranché dans': 'onglet Conflits', 'Reprise': None})
    elif e['action'] == 'revenir':
        if c['etat'] == 'ouvert' and attend == 'client':
            rattacher_cas(chemin, {c['id']: {'attend': None}})
        elif c['etat'] != 'ouvert':
            changer_etat(chemin, c['id'])
            changer_champs(chemin, c['id'], {'Tranché dans': None})
    elif e['action'] == 'commenter' and c['etat'] == 'ouvert' and _une_ligne(e.get('texte')):
        changer_champs(chemin, c['id'], {'Reprise': f"en cours {e.get('le') or maintenant_texte()}"},
                       [('Commentaire du PM', f"{e.get('le') or maintenant_texte()} · {_une_ligne(e['texte'])}")])


def _jour_de(le):
    """« JJ/MM/AAAA HH:MM » → the date for an État line (None: today)."""
    try:
        return dt.datetime.strptime(str(le or ''), '%d/%m/%Y %H:%M').date()
    except ValueError:
        return None
