---
name: questions-client
description: Prépare les questions au client d'un Studio (questionnaire client) - relevé des questions ouvertes et des conflits qui attendent le client, ce que le Studio tranche déjà signalé, puis page de tri privée du PM et inscription du tri au Studio. Rien n'est envoyé.
disable-model-invocation: true
---

<!-- questions-client 0.3 (2026-12-02, PM Q4 : « Écartée » remplacée par « Confirmer la décision tranchée » et « Sans objet : clôturer la question »), 0.2 (2026-12-01), plugin cockpit : étapes 1 et 2 du chantier « Questions au client » (docs/cadrage-questions-client.md) : relevé, page de tri, inscription du tri. Ni page client ni retour des réponses. -->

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

Une question signalée déjà tranchée n'est **jamais retirée** : elle garde sa place avec son motif et sa référence. C'est le PM qui la confirme ou la clôture au tri.

## Ce que tu rends au PM

La sortie du script telle quelle, en tête le nombre de questions et d'où elles viennent. N'ajoute rien à la liste, n'en retire rien. Pas de nouvelle question rédigée par toi.

## 3. La page de tri, privée

```
python3 "${CLAUDE_PLUGIN_ROOT}/skills/questions-client/scripts/page_tri.py" "<Studio>" --candidates <liste.json> --sortie <scratchpad>/tri.html
```

`<liste.json>` est la sortie `deja-tranche --json` (sans `--candidates`, le relevé sans modèle). Le script garde la liste dans `projet/.questions-client/tri/<date>.candidates.json`.

Publie la page avec l'outil Artifact, `capabilities: {"db": {}}`, sans rien d'autre. **Ne la partage avec personne** : elle reste privée au PM, même s'il demande de l'envoyer au client (la page client est une autre page, pas encore construite). Donne-lui le lien et dis-lui :
- en haut, une légende d'une ligne par sortie ; sous les boutons de chaque carte, une ligne dit ce que la sortie choisie écrira (« Elle sera fermée dans le Studio, avec PRJ-12 comme réponse. ») ;
- chaque carte arrive avec un tri proposé, en pointillés : « Confirmer la décision tranchée » pour ce que le Studio tranche déjà en entier avec une référence, « Client » pour le reste (en partie tranchée comprise : la confirmation reste permise) ;
- un clic change la sortie : Client · Séance (puis affinage, 3 amigos, COPIL ou autre) · Je tranche (sa réponse ; pour un conflit, quelle valeur vaut) · Confirmer la décision tranchée (grisée quand le Studio ne cite aucune référence ; pour un conflit, le PM dit quelle valeur la décision retient) · Sans objet : clôturer la question ;
- « Tout accepter » enregistre le tri proposé de toutes les cartes qu'il n'a pas touchées ;
- il te dit quand il a fini.

## 4. L'inscription du tri, quand le PM a fini

Relis la base de la page : outil ArtifactData, `action: "list"`, collection `tri`, `query.limit` 1000, `out_dir` dans ton scratchpad. Rassemble les documents en un seul fichier `{id: données}`, puis :

```
python3 "${CLAUDE_PLUGIN_ROOT}/skills/questions-client/scripts/questions_client.py" inscrire "<Studio>" --tri <tri.json> --pm "<nom du PM>"
```

Le script écrit `projet/.questions-client/<date>.json` ; « Attend : client » sur les conflits gardés pour le client ; la décision du PM sur un conflit (par le chemin de `conflits.py trancher`) ; une puce « ➡️ MAJ » sous chaque question triée : gardée pour le client ou une séance, tranchée par le PM, « tranchée par PRJ-12 : <motif> » pour une décision confirmée, « sans objet, clôturée au tri du JJ/MM/AAAA » pour une question sans objet. Ces deux dernières ferment la question : le Studio la lit comme close et elle ne figure plus parmi les questions ouvertes. Rien n'est effacé, seulement marqué. Pour un conflit : « Confirmer » le tranche par le chemin de `conflits.py trancher` avec la valeur que le PM a choisie ; sans choix, le conflit reste ouvert et la sortie le signale (rien n'est deviné). « Sans objet » le règle « simple discussion » (rien ne change dans les documents, le registre garde la trace). Une question triée une fois ne revient plus dans le relevé.

L'ancienne sortie « Écartée » (avant le 2026-12-02, décision du PM, Q4 : elle n'écrivait rien dans le Studio, une question déjà tranchée y restait ouverte) reste lisible : un tri enregistré en « Écartée » est lu « Confirmer la décision tranchée » quand la carte cite une référence, « Sans objet » sinon, et `inscrire` liste chaque ligne ainsi relue pour que le PM la vérifie. Les fichiers `projet/.questions-client/*.json` déjà écrits ne sont pas réécrits. Rends sa sortie au PM telle quelle. `questions_client.py seances "<Studio>"` donne la liste des questions gardées pour chaque séance.

