"""Questions for the client, step 2: the PM's private sorting page.

    page_tri.py <studio> --sortie PAGE.html [--candidates LISTE.json] [--questionnaire AAAA-MM-JJ]

Builds the sorting page from the kit's template (skills/questions-client/page/tri.html): one card per candidate, the
sort already proposed (« Écartée » when the Studio already settles it, « Client » otherwise, « en partie » included).
The candidates are those of `questions_client.py deja-tranche --json` (--candidates) or, without it, the list made
without any model (`releve`). They are kept in projet/.questions-client/tri/<questionnaire>.candidates.json, the list
`questions_client.py inscrire` reads back with the PM's sort. Claude publishes the page as a private Artifact with the
`db` capability; the PM's sort lives in the page's database, collection « tri », one document per candidate id:
{sortie: client|seance|pm|confirmee|sans_objet (ecartee: the former output, read back by `inscrire`), seance?, seance_libelle?, reponse?, choix?: remplacer|garder, maj}.
"""
import argparse
import datetime as dt
import json
import pathlib
import sys

ICI = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(ICI))
import questions_client as qc  # noqa: E402

GABARIT = ICI.parent / 'page' / 'tri.html'
DOSSIER_TRI = qc.DOSSIER / 'tri'


def nom_du_studio(studio):
    """The project's short name: the sheet's « Nom » (before any dash), else the folder's name."""
    for r in qc.tableaux(qc.lire(studio, 'projet/fiche-projet.md')):
        valeurs = list(r.values())
        if len(valeurs) >= 2 and qc.norm(valeurs[0]).strip('* ') == 'nom' and valeurs[1].strip():
            return qc.re.split(r'\s+[—–-]\s+', valeurs[1].strip('* '))[0]
    nom = pathlib.Path(studio).resolve().name
    return nom.split(' - ', 1)[1] if nom.startswith('Studio - ') else nom


def clair(texte, n):
    """One line of plain text: the Studio's markdown marks (bold, code, strike) removed."""
    return qc.une_ligne(qc.re.sub(r'\*\*|__|~~|`', '', texte or ''), n)


def carte(c):
    """What the page shows of one candidate: short texts, never a path."""
    d = c.get('deja_tranchee') or {}
    return {'id': c['id'], 'type': c['type'], 'titre': clair(c.get('titre'), 160),
            'question': clair(c.get('question'), 420), 'proposition': clair(c.get('proposition'), 320),
            'epic': c.get('epic') or '', 'destinataire': c.get('destinataire') or '',
            'deja': {'tranchee': bool(d.get('tranchee')), 'partielle': bool(d.get('partielle')),
                     'motif': clair(d.get('motif'), 260), 'ref': d.get('ref') or ''} if d.get('tranchee') else None,
            'doublons': [{'id': x['id'], 'titre': clair(x.get('titre'), 120)} for x in c.get('doublons') or []]}


def page(studio, candidates, questionnaire):
    epics = {e['id']: e.get('titre') or '' for e in qc.conflits.epics_du_studio(studio)}
    donnees = {'questionnaire': questionnaire, 'epics': {k: v for k, v in epics.items()
                                                         if any(c.get('epic') == k for c in candidates)},
               'candidates': [carte(c) for c in candidates]}
    texte = json.dumps(donnees, ensure_ascii=False).replace('<', '\\u003c')
    titre = f"Tri des questions {nom_du_studio(studio)}"
    return GABARIT.read_text(encoding='utf-8').replace('__TITRE__', titre).replace('__DONNEES__', texte)


def generer(studio, sortie, fichier=None, questionnaire=None):
    """Writes the page to `sortie` and the candidates to the kit's folder. Returns (number of cards, candidates file)."""
    questionnaire = questionnaire or dt.date.today().isoformat()
    if fichier:
        r = json.loads(pathlib.Path(fichier).read_text(encoding='utf-8'))
    else:
        r = qc.releve(studio)
    candidates = r['candidates'] if isinstance(r, dict) else r
    qc.ids_uniques(candidates)                 # a list made before ids were unique
    garde = pathlib.Path(studio) / DOSSIER_TRI / f'{questionnaire}.candidates.json'
    garde.parent.mkdir(parents=True, exist_ok=True)
    garde.write_text(json.dumps({'version': 1, 'questionnaire': questionnaire, 'date': dt.date.today().isoformat(),
                                 'candidates': candidates}, ensure_ascii=False, indent=1), encoding='utf-8')
    pathlib.Path(sortie).write_text(page(studio, candidates, questionnaire), encoding='utf-8')
    return len(candidates), garde


def main(argv=None):
    p = argparse.ArgumentParser(prog='page_tri.py')
    p.add_argument('studio')
    p.add_argument('--sortie', required=True, help='la page à publier (.html)')
    p.add_argument('--candidates', help='la liste jugée (sortie --json de deja-tranche)')
    p.add_argument('--questionnaire', help='AAAA-MM-JJ, par défaut aujourd’hui')
    a = p.parse_args(argv)
    if not (pathlib.Path(a.studio) / 'projet').is_dir():
        print(f"Pas de dossier projet/ dans {a.studio} : ce n'est pas un Studio.", file=sys.stderr)
        return 2
    n, garde = generer(a.studio, a.sortie, a.candidates, a.questionnaire)
    proposees = sum(1 for c in json.loads(garde.read_text(encoding='utf-8'))['candidates']
                    if qc.reference_deja(c) and not (c.get('deja_tranchee') or {}).get('partielle'))
    print(f"Page de tri prête : {n} questions, dont {proposees} proposées « Confirmer la décision tranchée » (déjà tranchées), "
          f"les autres proposées « Client ». Liste gardée dans {garde.relative_to(pathlib.Path(a.studio))}.")
    return 0


if __name__ == '__main__':
    sys.exit(main())
