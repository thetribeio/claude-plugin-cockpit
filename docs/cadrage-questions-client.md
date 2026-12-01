# Cadrage · Questions au client

Statut : validé par Eric le 30/11/2026 : quatre sorties au tri (Q1), pas de plafond par envoi (Q2), un « D'accord » ferme seul une question ouverte et revient en question remplie pour un conflit (Q3), construction lancée à l'étape 1 (Q4). Le 01/12 : le kit se lance seulement par `/cockpit:questions-client`, jamais sur une demande en mots (Q7). Une question triée une fois, écartée comprise, ne revient plus au relevé ; on la fait revenir en retirant sa ligne du fichier du questionnaire (Q10).
Chantier issu du cadrage [Conflits à chaud](cadrage-conflits-a-chaud.md) (geste 4).

## La décision attendue

Eric décide si le kit cockpit généralise à tous les Studios le questionnaire qu'il a fait à la main sur les Studios A et B : une page que le client remplit, préparée depuis le Studio, triée par le PM en un geste par question, et dont les réponses reviennent fermer les questions et les conflits sans recopie.

## Le problème, vu du PM

Les questions que seul le client peut trancher s'accumulent dans le Studio (questions ouvertes, conflits « à confirmer avec le client ») et on les repose au PM, qui ne peut rien en faire. Les envoyer au client marche, mais chaque envoi se fabrique à la main, le tri se fait en conversation, et le retour se recopie ligne à ligne.

## Ce que les Studios A et B ont montré

**Ce qui a marché**
- Une seule page privée, une carte par question, une proposition préremplie et un bouton « D'accord ». Le client du Studio A a répondu aux 55 questions en deux soirées. Le client du Studio B : « il y a rien de fumeux », puis « Ok pour tout le reste ».
- Le regroupement par thème ou par epic, avec un compteur par onglet.
- La base de la page : sur le Studio A, les réponses ont été relues directement, sans copier-coller.
- La carte qui passe au vert quand sa réponse est reprise dans un ticket.

**Ce qui a pesé**
- Le volume : 56 questions pour le client du Studio A. Eric en a retiré 8 et en a tranché 2 lui-même le lendemain, après l'envoi. Studio B : 16 questions, 11 après filtrage, 1 seule au client au final.
- Des questions déjà tranchées reposées : 9 sur 23 dans la liste du Studio A du 20/11 (« question 7 bouclée depuis longtemps »).
- Des questions mal comprises (« Je ne comprends la question »), des réponses vides (« A en discuter »), et des réponses qui contredisent le contrat ou une décision sans que le client le sache. La charge est revenue sur Eric.
- L'accès : sur le Studio B, le client n'avait que le droit de commenter, l'enregistrement a échoué et il a répondu sur Slack. Sur le Studio A, il a fallu un compte claude.ai et une invitation en éditeur. La page n'avait pas été essayée avant l'envoi.
- Le retour, toujours à la main : comptes rendus, règles, décisions, tickets mis à jour par des sous-agents, chiffres d'export faux.

**Le tri réel n'avait pas trois sorties mais quatre** : au client, Eric tranche lui-même, séance (maquettes, visio, Slack), retirée (déjà tranchée, doublon, sans objet).

## Le principe

1. **Préparer sans modèle.** Un script relève les candidates : les questions ouvertes du Studio, et les conflits ouverts recommandés « à confirmer avec le client ». Il écarte d'office les doublons et ce qui est déjà en attente du client. Un passage court de modèle signale ce qu'une décision, une règle ou une maquette tranche déjà (motif affiché, jamais retiré en silence).
2. **Trier en un geste.** Une page privée, jamais partagée, montre chaque candidate avec un tri proposé. Un clic par carte : **Client** · **Séance** (affinage, 3 amigos, COPIL, autre : un second clic) · **Je tranche** (un champ réponse s'ouvre) · **Écartée**. Accepter tout le tri proposé se fait en un clic. Le tri s'inscrit au Studio par le script.
3. **Une page client courte.** Générée depuis le tri : regroupée par thème, sans plafond de nombre (choix d'Eric, 30/11 : tout part d'un coup ; le tri et le repérage du déjà-tranché font l'allègement), une proposition et « D'accord » quand c'est possible, des choix plutôt que du texte libre, et un bouton « On en parle en séance » qui renvoie la question à la prochaine séance sans la perdre. Ton du Studio (tu ou vous), aucun code interne, aucun nom de collaborateur, aucun chiffre de budget.
4. **Envoyer seulement sur le go d'Eric.** Avant de proposer le partage, le kit vérifie : la page s'ouvre et enregistre pour quelqu'un qui n'en est pas le propriétaire ; le client est invité en éditeur ; l'heure est ouvrée (lue, pas estimée). Le kit prépare le message d'envoi, Eric l'envoie.
5. **Le retour ferme ce qu'il peut, pose le reste.** Les réponses sont relues dans la base de la page et rangées dans `sources/`. Puis :
   - « D'accord » sur une proposition : la question ouverte est close (source : le questionnaire, daté) ; le conflit revient au PM à chaud en une question déjà remplie (« le client confirme X : remplacer ? »), conformément au cadrage des conflits à chaud.
   - Réponse libre : toujours une question au PM, avec la réponse du client citée.
   - Réponse qui contredit le contrat, une décision ou une règle : signalée comme telle, jamais appliquée.
   - « On en parle en séance » : la question passe en séance.
   - Ce qui en dépend (règles, décisions, tickets cités par la question) est listé pour mise à jour ; la carte du client passe au vert quand c'est fait.

## Au registre : rien de neuf

Le chantier conflits à chaud (0.3.32) a déjà posé le champ « Attend : client » : le cas reste « ouvert », le compteur ne le montre plus au PM, il revient quand la réponse du client entre. Les questions au client s'en servent tel quel et n'ajoutent aucun champ au registre.

Le suivi propre au questionnaire (questionnaire où la question est partie, séance où elle est gardée, réponse reçue) vit dans le dossier du kit, `projet/.questions-client/`, un fichier par questionnaire. Côté questions ouvertes, la mention s'ajoute en puce, au format du Studio (« ➡️ MAJ »).

## Les critères de décision

- Tri d'un lot de 40 candidates en moins de 5 minutes.
- Aucune question déjà tranchée dans une page client (Studio A : 9 sur 23).
- 80 % au moins des questions avec une proposition ; aucune question incomprise renvoyée par le client (Studio A : 3 au moins).
- Aucune recopie à la main au retour : chaque réponse change l'état de sa question ou de son conflit, ou devient une question au PM.
- Coût : préparation, tri, génération et retour par script ; le modèle seulement pour le repérage du déjà-tranché, la reformulation des questions et la lecture des réponses libres.

## Contraintes

- Rien ne part chez le client sans le go d'Eric, ni hors heures ouvrées. Le partage de la page compte comme envoi.
- Aucun essai dans un vrai Studio : copie protégée (les plans des conflits gardent le chemin du vrai Studio, l'essai les réécrit vers la copie).
- Registre au même format, compatible avec la correction des doublons et les conflits à chaud.
- Le client doit avoir un compte claude.ai et être invité en éditeur pour que ses réponses s'enregistrent. Sinon, la page garde ses réponses sur son appareil et propose « Copier mes réponses » ; le kit sait relire ce texte collé.

## Hypothèses clés, et comment les vérifier

1. **Les 35 conflits du Studio A « à confirmer avec le client » sont de vraies questions client, distinctes.** À recompter après la correction des doublons, sur copie.
2. **Le déjà-tranché se repère à bas coût.** Rejouer la liste du Studio A du 20/11 : le repérage doit retrouver au moins 8 des 9 questions déjà tranchées.
3. **Un client invité en éditeur enregistre bien.** Vérifié sur le Studio A ; refait avec un compte d'essai non propriétaire avant chaque premier envoi d'un Studio.

## Ce qu'on ne fera pas

- Pas de Google Form ni de document à remplir : on garde la page qui a marché.
- Pas d'envoi par le kit : Eric partage et envoie le message.
- Pas de décision à la place du PM sur une réponse libre ou un conflit.
- Pas d'ordre du jour de séance rédigé : la liste des questions gardées pour une séance, seulement.
- Pas de questionnaire à plusieurs répondants dans cette version : un répondant par page.
- Pas de nouvel onglet dans Mon Studio : la page de tri vit à part, le temps du tri.

## Ordre de construction

1. **Relevé des candidates et repérage du déjà-tranché**, rejoué sur une copie du Studio A (après les doublons) et du Studio B. Attendu : la liste du Studio A tient sous 40 candidates, les 9 déjà tranchées du 20/11 sont repérées.
2. **Page de tri et inscription du tri** au Studio (champ « En attente du client », mention dans les questions ouvertes, liste par séance).
3. **Page client** générée depuis le tri, avec les vérifications avant envoi (essai non propriétaire, invitation en éditeur, heure).
4. **Retour** : relecture des réponses, fermetures, questions au PM, signalement des contradictions et de ce qui en dépend, carte verte.

Chaque étape se vérifie sur copie protégée avant d'être livrée.
