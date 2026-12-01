---
name: questions-client
description: Prépare les questions au client d'un Studio (questionnaire client) - relevé des questions ouvertes et des conflits qui attendent le client, ce que le Studio tranche déjà signalé, puis page de tri privée du PM et inscription du tri au Studio. Rien n'est envoyé.
disable-model-invocation: true
---

<!-- questions-client 0.2 (2026-12-01), plugin cockpit : étapes 1 et 2 du chantier « Questions au client » (docs/cadrage-questions-client.md) : relevé, page de tri, inscription du tri. Ni page client ni retour des réponses. -->

# Questions au client

Le PM veut préparer des questions pour son client, un questionnaire à lui faire remplir. Ce skill fait le relevé (la liste des questions que seul le client peut trancher, avec ce que le Studio tranche peut-être déjà), la page où le PM les trie, et l'inscription de ce tri au Studio. La page client et le retour des réponses viendront ensuite : dis-le au PM s'il les demande, ne les fabrique pas à la main.

Les étapes 1 et 2 n'écrivent rien dans le Studio. L'étape 4 écrit le tri du PM. Rien n'est envoyé à personne.

## 1. Le relevé, sans modèle

```
python3 "${CLAUDE_PLUGIN_ROOT}/skills/questions-client/scripts/questions_client.py" candidates "<Studio>"
```

(Si `${CLAUDE_PLUGIN_ROOT}` n'est pas remplacé : `scripts/questions_client.py` à partir du dossier de ce skill.)

Le script relève :
- les questions ouvertes de `projet/**/questions-ouvertes*.md` encore ouvertes, quand leur destinataire (« À trancher par », « À poser à », « À clarifier avec »…) nomme le client ou son entreprise ; sans destinataire écrit, elles restent, marquées « destinataire inconnu » ;
- les conflits ouverts du registre qui attendent le client (« Attend : client »), et ceux recommandés « à confirmer avec le client » que `conflits.py rattacher` n'a pas encore vus ;
- les doublons : deux questions du même sujet n'en font qu'une, l'autre est citée dessous ;
- ce qui est déjà parti dans un questionnaire ou gardé pour une séance (`projet/.questions-client/*.json`) est écarté.

Chaque question dit si le Studio la tranche déjà, sans modèle : une décision ou une règle postérieure qui la cite comme close, ou une mise à jour de la question qui le dit.

## 2. Le déjà-tranché, avec le modèle (sur accord du PM)

```
python3 "${CLAUDE_PLUGIN_ROOT}/skills/questions-client/scripts/questions_client.py" deja-tranche "<Studio>"
```

Un appel Sonnet sans outil par lot de 10 questions, avec les décisions et règles qui partagent leurs mots (15 au plus par question). Annonce le coût au PM avant : de l'ordre de 0,06 $ par lot de 10, une quarantaine de centimes pour 60 questions. Si l'appel échoue, la liste reste celle du relevé, les questions sont dites « non vérifiées ».

Une question signalée déjà tranchée n'est **jamais retirée** : elle garde sa place avec son motif et sa référence. C'est le PM qui l'écarte au tri.

## Ce que tu rends au PM

La sortie du script telle quelle, en tête le nombre de questions et d'où elles viennent. N'ajoute rien à la liste, n'en retire rien. Pas de nouvelle question rédigée par toi.

## 3. La page de tri, privée

```
python3 "${CLAUDE_PLUGIN_ROOT}/skills/questions-client/scripts/page_tri.py" "<Studio>" --candidates <liste.json> --sortie <scratchpad>/tri.html
```

`<liste.json>` est la sortie `deja-tranche --json` (sans `--candidates`, le relevé sans modèle). Le script garde la liste dans `projet/.questions-client/tri/<date>.candidates.json`.

Publie la page avec l'outil Artifact, `capabilities: {"db": {}}`, sans rien d'autre. **Ne la partage avec personne** : elle reste privée au PM, même s'il demande de l'envoyer au client (la page client est une autre page, pas encore construite). Donne-lui le lien et dis-lui :
- chaque carte arrive avec un tri proposé, en pointillés : « Écartée » pour ce que le Studio tranche déjà, « Client » pour le reste ;
- un clic change la sortie : Client · Séance (puis affinage, 3 amigos, COPIL ou autre) · Je tranche (sa réponse ; pour un conflit, quelle valeur vaut) · Écartée ;
- « Tout accepter » enregistre le tri proposé de toutes les cartes qu'il n'a pas touchées ;
- il te dit quand il a fini.

## 4. L'inscription du tri, quand le PM a fini

Relis la base de la page : outil ArtifactData, `action: "list"`, collection `tri`, `query.limit` 1000, `out_dir` dans ton scratchpad. Rassemble les documents en un seul fichier `{id: données}`, puis :

```
python3 "${CLAUDE_PLUGIN_ROOT}/skills/questions-client/scripts/questions_client.py" inscrire "<Studio>" --tri <tri.json> --pm "<nom du PM>"
```

Le script écrit `projet/.questions-client/<date>.json` ; « Attend : client » sur les conflits gardés pour le client ; la décision du PM sur un conflit (par le chemin de `conflits.py trancher`) ; une puce « ➡️ MAJ » sous chaque question ouverte gardée, tranchée par le PM ou gardée pour une séance (rien pour une écartée). Une question triée une fois ne revient plus dans le relevé. Rends sa sortie au PM telle quelle. `questions_client.py seances "<Studio>"` donne la liste des questions gardées pour chaque séance.

