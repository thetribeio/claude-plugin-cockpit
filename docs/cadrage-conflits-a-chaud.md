# Cadrage · Conflits à chaud

Statut : validé par Eric le 29/11/2026, avec deux amendements : les doublons sont une correction de l'existant, pas une étape de cette refonte ; les questions au client deviennent un chantier à part (questionnaire à faire remplir, avec tri).

Trois chantiers en découlent :
- **Correction des doublons** du registre (même sujet inscrit plusieurs fois). Préalable aux deux autres.
- **Questions au client** : un questionnaire que le client remplit, généralisé à tous les Studios, avec un tri par le PM de ce qui part au client et de ce qui se garde pour une séance (affinage, 3 amigos, COPIL).
- **Conflits à chaud** : le reste de cette page.

## La décision attendue

Eric décide si le kit conflits passe d'une corvée par salves à un traitement au fil du travail, dans les sessions où le sujet est déjà ouvert. Il tranche aussi le sort des cas ouverts aujourd'hui.

## Le problème, vu du PM

Trancher des conflits se fait aujourd'hui dans une session à part, par salves de dizaines de cas sortis de leur contexte : c'est lourd, on le repousse, et pendant ce temps on écrit des tickets et des maquettes sur des règles qui ne sont pas tranchées, qu'il faudra défaire.

Ce qu'Eric en a dit : la session est rarement la bonne et lourde, il faut retaper une commande pour avoir les formulaires (27/11) ; le compteur passe de 10 à 30 en cours de route, « il ne faut pas qu'il y ait de l'inconnu » (27/11) ; des cas sans enjeu (« je m'en fiche un peu, c'est signé… next », 19/11) ; « les PM vont le faire une fois, puis plus rien » (19/11).

Preuve, Studio A au 29/11 : 72 cas au registre, 58 ouverts, 14 tranchés ; parmi les 58, la recommandation est « à confirmer avec le client » pour 35 : le PM ne peut pas les trancher seul, on les lui repose quand même. le Studio B : 19 ouverts depuis le 17/11, aucun tranché. Parmi les ouverts, « Création de site : écrans sondes supprimés » et « Création de site : déclaration avant plan » attendent dans le registre pendant que trois sessions travaillent la fiche epic « Créer un site » et le ticket pilote. Le bon moment pour les trancher, c'était là.

## Le principe

Un conflit se tranche dans la session qui touche son sujet, au moment où il pèse sur ce qu'on écrit. La session des conflits ne sert plus qu'aux cas que rien ne vient chercher.

Trois gestes, du plus automatique au plus humain :

1. **Sans question.** Les cas mécaniques (page html sans le bandeau de son document, compteur périmé, doublon) s'appliquent seuls à la passe du matin, sur un accord donné une fois par Studio. Une ligne dans le point du matin les compte.
2. **À chaud, une question.** Quand une session du Studio travaille une epic (son dossier de backlog, sa fiche, ses tickets, ses maquettes) qui a un conflit ouvert, elle reçoit ce conflit (titre, deux valeurs datées, recommandation) et le pose au PM en une question numérotée, au format habituel, au moment où il compte. La réponse s'inscrit au registre par le script, sans modèle. Au plus deux conflits proposés par session et par heure, jamais en ouverture de session.
3. **Avant d'écrire dehors.** Avant de pousser un ticket dans Jira ou d'écrire dans Figma, si le contenu porte une valeur en conflit ouvert, la session s'arrête et le pose d'abord. C'est le seul cas bloquant : c'est là qu'on fait pour défaire.

4. **Ce qui attend le client part chez le client.** Un cas que le PM ne peut pas trancher seul (recommandation « à confirmer avec le client ») ne lui est pas reposé : il entre dans les questions au client (chantier à part), et le registre le note « en attente du client ». Il revient à chaud quand la réponse du client entre au Studio.

Ce qui reste (cas qu'aucune session ne touche) : le point du matin en propose un par jour au plus, le plus ancien à fort enjeu. Plus de salve.

Le compteur de Mon Studio ne montre plus qu'un chiffre : les cas qui attendent le PM lui-même, sans ceux qui attendent le client ni les mécaniques. Il ne saute pas : un cas regroupé avec un autre ne compte qu'une fois.

## Les critères de décision

- Plus aucune séance de plus de 10 cas d'affilée.
- Un conflit lié à un sujet en cours est tranché avant que le ticket ou la maquette de ce sujet parte (mesuré sur les pushs Jira du kit backlog).
- Le nombre de cas ouverts d'un Studio actif baisse d'une semaine sur l'autre, sans séance dédiée.
- Coût : la détection à chaud ne coûte rien en modèle (correspondance par script entre fichiers et registre) ; seule la question posée coûte, dans une session déjà ouverte.
- Une question à chaud se lit en dix secondes : titre, deux valeurs datées, recommandation.

## Contraintes

- Rien ne change dans les documents sans le script ni sans la règle de marquage actuelle (rien supprimé, document parti chez le client seulement marqué).
- Le registre reste le même fichier, lu aussi par l'ingestion automatique du Studio.
- Une session de backlog en cours n'est pas interrompue au milieu d'une rédaction de lot : la question attend la fin du lot, sauf avant un push.
- Heures ouvrées inchangées pour tout ce qui part chez quelqu'un.

## Hypothèses, et ce que le Studio A en dit déjà

1. **Les cas ouverts se rattachent à un sujet travaillé.** Première lecture des 58 titres : environ 45 tombent dans une epic du backlog (alarmes, création de site, consultation et historique, comptes, socle technique). Une dizaine est du bruit (pages html sans bandeau, taille de story map, date de retour d'une personne, date du kick-off). À confirmer par un classement en règle.
2. **Le lien par fichier ne suffit pas.** 25 des 58 citent le journal des décisions et 23 les règles métier : deux fichiers que toutes les sessions lisent. Rattacher par fichier ferait sonner chaque session. Le rattachement se fait donc par sujet : chaque cas reçoit son epic (ou « transverse ») au moment où il entre au registre, et une session déclenche quand elle travaille dans le dossier de cette epic, ou qu'un ticket, une fiche ou une maquette de cette epic est en jeu.
3. **Les doublons faussent tout.** « Capteur en défaut » revient 3 à 5 fois. C'est un défaut du relevé actuel, corrigé à part avant ce chantier.

## Ce qu'on ne fera pas

- Pas de nouvelle session ni de nouvel onglet : on retire de l'interface, on n'en ajoute pas.
- Pas de détection par modèle à chaque tour de session.
- Pas de décision prise à la place du PM : à chaud, c'est une question avec recommandation, jamais une application silencieuse (sauf les cas mécaniques, sur accord une fois).
- Pas de refonte du relevé ni du jugement actuels : ils continuent d'alimenter le registre.
- Pas de passe à chaque tour de session (refusé le 27/11, Q56) : la détection à chaud ne relit rien, elle compare l'epic travaillée au registre.

## Lien avec le travail en pause

La branche « trancher dans l'onglet, champ commentaire » (session [Gestion des conflits dans les projets](#local_91cd7e07-bdc4-4f78-be43-839e970537e3)) reste utile pour les cas orphelins. Elle reprend après celle-ci, sur la même base de registre (epic et regroupement ajoutés ici).

## Ordre de construction proposé

1. Rattachement de chaque cas à une epic, rejoué sur le Studio A et le Studio B après la correction des doublons ; les cas « à confirmer avec le client » passent aux questions au client. Résultat attendu : le compteur le Studio A tombe à une quinzaine de questions pour Eric.
2. La question à chaud dans les sessions qui travaillent une epic, et l'arrêt avant un push Jira.
3. Les cas mécaniques appliqués seuls, et un cas orphelin par jour dans le point du matin.

Chaque étape se vérifie sur le Studio A réel (copie protégée, jamais le vrai Studio pendant l'essai) avant d'être livrée.
