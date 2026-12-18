# Changelog

## 0.2.2 · 2026-12-18 · « Rien à faire de ton côté » est toujours vrai

Version publiée avec le lancement du plugin `conflits` : le cockpit ne porte plus aucun conflit (depuis 0.2.0), installer les deux ne fait pas de doublon. Reprend le correctif publié le 17/12 sur le dépôt (thetribeio/claude-plugin-cockpit#3).

Le PM cesse de lire une session dès qu'elle dit « Rien à faire de ton côté » : la phrase ne peut plus contredire le message. Effet pour le PM :

- Un message qui finit par cette phrase mais demande quelque chose plus haut (« Tu valides le texte ? », « J'attends ton go ») est renvoyé une fois à la session, qui met la demande sous « À trancher » ou la retire (contrôle de fin de tour, mêmes réglages que « Rien à faire » / « À trancher » : `controle_fin_de_tour`). Le code, les citations et les tableaux ne comptent pas.
- Le rangement garde une telle session (« question ouverte ») au lieu de l'archiver comme finie.

## 0.2.1 · 2026-12-18 · rangement : plus aucune liste dans tes sessions

- La question quotidienne « Qn · Ranger N sessions finies ? », glissée en fin de réponse avec une ligne par session, disparaît : elle tombait en plein milieu d'un sujet et se triait titre par titre.
- Avec l'accord permanent (`rangement_sans_demander`), le travail précis fini (sous-session, ou tâche précise que tu as ouverte) part sans rien dire dans la session : tu le retrouves dans « Rangées aujourd'hui » de Mon Studio.
- Ce qui demande ton avis (fil rouge, question restée sans réponse, suite annoncée) attend dans le bloc « Sessions à archiver » de Mon Studio. Une ligne se déplie au clic : pourquoi elle est là, les questions qu'elle attendait, la suite annoncée, le bouton pour l'ouvrir. Tu coches, « Ranger les cochées » copie la demande d'archivage ; « Garder » la retire du bloc pour 30 jours. Les sessions qui demandent ton avis partent décochées.
- Toutes les deux semaines au plus, quand 10 sessions ou plus y attendent, une seule ligne dans une session : « N sessions pourraient être rangées : les traiter dans Mon Studio », avec le lien. Jamais la liste.

## 0.2.0 · 2026-12-17 · les conflits et les questions au client quittent le cockpit

- Les conflits entre les sources d'un Studio et les questions au client sont désormais dans le plugin `conflits` (`/conflits:ouvrir`, `/conflits:questions-client`). Le cockpit n'en porte plus rien : plus d'onglet Conflits dans Mon Studio, plus de ligne « Vérifier les conflits », plus de relecture des conflits dans le point du matin, plus de conflit posé pendant le travail ni d'arrêt avant un envoi dans Jira ou Figma. `/cockpit:conflits`, `/cockpit:conflits-rattrapage` et `/cockpit:questions-client` disparaissent.
- À la mise à jour, le cockpit retire ce qu'il avait posé pour les conflits et que plus rien n'utilise : ses copies du relevé dans Mon Studio, ses deux réglages, les deux autorisations des outils des conflits. Le retrait du relevé passe la main au plugin `conflits`, qui reprend une fois les décisions restées en attente. Les registres des Studios et la file d'attente ne sont pas touchés.
- Le point du matin et Mon Studio coûtent moins : la passe des conflits sort du coût annoncé.
- Repris du correctif publié le 17/12 sur le dépôt (« À trancher : rien » n'est plus une question) : un message qui finit par « Rien à trancher de plus à ce stade. » (ou « Aucune. » sous « À trancher ») ne fait plus une ligne de demande dans Mon Studio, et la session n'est plus gardée pour une question. Une section « À trancher » avec seulement un geste (« à relire en lot ») est gardée comme un geste. Seule une vraie question s'écrit « attend une réponse » ; `rangement.py lister --json` porte `attente` (`question`, `geste` ou `null`).

## 0.1.10 · 2026-12-17 · installation plus claire, réponses moins bavardes, une seule page épinglée

Retour d'un PM qui l'avait essayé puis retiré : page vide après l'installation, sessions bavardes, une page par projet.

- Après l'installation, la page « Mon Studio » ne montre plus d'erreur tant que l'app n'a pas redémarré : elle dit « Dernière étape : quitte et rouvre l'app (Cmd+Q) ». La fin de l'installation, le README et l'annonce mettent ce redémarrage en avant, comme dernière consigne avant d'ouvrir la page.
- La page publiée change : à la prochaine vérification, `/cockpit:mon-studio` la republie à la même adresse (`republish_page`), ainsi que chaque page projet déjà épinglée (`republish_project_pages`), sans rien demander et sans seconde page.
- « Encore ouvert » tient en une ligne par question, avec ses options en deux ou trois mots : « Q4 · Envoyer à Florian : 1 tel quel / 2 attendre ». Un lien vers le message de la question n'est pas possible dans l'app.
- « Pourquoi » et « Si tu ne fais rien » ne s'écrivent plus que pour un vrai choix entre plusieurs options, plus pour un oui ou non.
- Au premier message d'une session, plus de ligne « Réglage : …, adapté » : Claude ne parle du modèle et de l'effort que s'il faut en changer.
- « Rien à faire de ton côté » ou « À trancher » ne sont plus exigés pour une réponse de simple conversation, seulement quand la session a travaillé ou attend quelque chose.
- Les numéros Qn et le bloc « À trancher » ne changent pas : Mon Studio les lit toujours.
- L'installation n'épingle plus que « Mon Studio » ; plus de page par projet d'office. Dans la vue d'un projet, le bouton « Épingler cette page projet » copie la demande à coller dans une session ; il disparaît dès que le projet a sa page.

## 0.1.9 · 2026-12-16 · les vieilles questions ressortent, les tâches finies partent seules

- Une session dont la question attend ta réponse depuis 14 jours t'est proposée au rangement du jour, avec ce qu'elle te demandait. Jamais rangée sans ton accord.
- Une session que tu as ouverte pour une tâche précise part sans demander une fois finie, après 7 jours sans activité. Un fil rouge (tu y as écrit au moins 4 jours différents) reste seulement proposé.
- Le calcul du rangement commence par les vérifications rapides : il occupe moins longtemps l'ordinateur.

## 0.1.8 · 2026-12-16 · les sous-sessions finies ne restent plus bloquées à tort

- Vérification du code avant de ranger : une ligne du journal des versions, un numéro de version ou la description des mécanismes, réécrits à chaque version, ne retiennent plus une session dont tout le reste est livré. Une branche contenue dans une version publiée passe aussi.
- Une session qui te renvoie seulement vers une autre session encore ouverte (« Q43 : réponds dans … ») n'est plus prise pour une question : elle a fini, la question vit dans l'autre. Une question à elle, des options, un encadré ou un geste à faire la gardent.

## 0.1.7 · 2026-12-15 · le rangement range le travail fini, pas le tour fini

- Une session dont le dernier message annonce une suite (« reste à jouer avec toi », « je le ferai à la prochaine passe », « mi-février », une partie « pas encore commencée ») n'est plus rangée, même s'il finit par « Rien à faire de ton côté » : elle reste 7 jours, puis t'est seulement proposée. La session qui l'a lancée attend avec elle. Cas réel : deux sessions de recette rangées le 12/12 avec une passe manuelle encore à jouer.
- Les sessions que tu as ouvertes toi-même peuvent être rangées, mais jamais sans ton accord : mêmes vérifications, rien depuis 24 h, puis une question par jour au plus. Une session que tu gardes n'est pas reproposée pendant 7 jours.
- Avec l'accord permanent (`rangement_sans_demander`), le passage silencieux ne prend plus que les sessions lancées par une autre session et sans suite annoncée ; les autres passent par la question du jour.
- Une question qui demande d'envoyer un brouillon (« Relire et envoyer le brouillon dans #canal ») quitte le tableau quand ce brouillon, posé par la session qui la pose, est noté envoyé ; une ligne relayée par un contremaître se ferme aussi.
- Le point du matin rend `envoyes: [{cle, lien}]` ; Mon Studio contrôle le lien (canal du brouillon, message plus tardif) et inscrit `envoye_le`. Un brouillon envoyé n'est plus à vérifier.
- La vérification Slack compare les premiers mots du brouillon sans la mise en forme (`*x*`, mentions, liens) et commence dès le jour ouvré suivant.
- Mon Studio : un geste sur une ligne dépliée la replie ; « Ensuite » est rangé par fraîcheur, par petits groupes de trois lignes au plus d'un même projet.

## 0.1.6 · 2026-12-04 · un conflit « pour le client » reste d'abord au PM

- Un conflit dont la recommandation est « à confirmer avec le client » ne part plus tout seul dans la liste d'attente du client : il reste dans ta liste, compté à part (« dont 9 que je propose d'envoyer au client si tu es d'accord »). Seul toi l'envoies, par « À confirmer avec le client » ; ni le rattachement par epic ni la passe du matin ne le font à ta place.
- `conflits.py rendre-au-pm <studio> [--essai]` rend à ta liste les « Attend : client » que l'ancien automatisme avait posés sans ton choix, et garde ceux que tu as envoyés toi-même. À lancer en essai d'abord, une fois par Studio ancien.

## 0.1.5 · 2026-12-04 · la règle des heures de publication quitte le cockpit, page de tri des questions au client refondue

- La règle « Heures de publication » (rien ne part hors des heures ouvrées) était la règle personnelle d'un seul PM : elle n'a plus sa place dans le cockpit. Le fichier de règle optionnelle, l'interrupteur « je veux la règle des heures de publication » et la mention dans le plan d'installation disparaissent. Une ancienne clé `regles_optionnelles` dans `cockpit.json` est simplement ignorée.
- Corriger les tickets d'un conflit : une fois ton go donné, la description part tout de suite, à toute heure. Le go explicite, la description seulement et la relecture du ticket juste avant chaque push restent.
- Page de tri des questions au client : les cartes sont lisibles (détail complet, note du PM, un clic par choix) ; quatre sections par effort avec un filtre par epic ; seules les questions ouvertes y figurent ; le modèle propose une sortie par question ; une session « Équipe tech (interne) » reçoit les questions qui relèvent de l'équipe.

## 0.1.4 · 2026-12-02 · Today ne remontre plus chaque matin les mêmes attentes

- « Sans réponse » (Today) ne montre une attente de tiers que le jour où elle atteint 2 jours ouvrés, celui où la relancer. Avant, toutes les attentes de plus de 2 jours y revenaient chaque matin, la plus vieille en tête.
- Plus ancienne, l'attente est une ligne « À relancer » du tableau, avec « Ouvrir ↗ » vers la session qui attend ; « Fait » la marque reçue.

## 0.1.3 · 2026-12-02 · conflits en attente du client, guidage des boutons, tri des questions au client

- Onglet Conflits : l'en-tête compte aussi les conflits en attente du client (« 1 conflit à trancher · 28 en attente du client »). Leur bloc dit ce qu'ils sont (ils ne bloquent ni une fiche ni un push), combien ne sont pas encore posés, et comment les poser (« Préparer les questions au client »). Chaque cas se déplie et se tranche quand le client a répondu de vive voix, ou revient dans ta liste.
- Les boutons ↗ de l'onglet Conflits affichent, après le clic, « Commande copiée : colle-la et envoie-la » et ce qui va se passer. « Tickets à corriger » dit en clair ce que fait Claude et ce que tu valides.
- Une session qui écrit la fiche d'une epic sépare les conflits à trancher par le PM de ceux qui attendent le client : seuls les premiers bloquent ; les seconds vont en points d'attention « à confirmer par le client » (`conflits.py ouverts --epic`).
- Tri des questions au client : « Écartée » est remplacé par « Confirmer la décision tranchée » et « Sans objet : clôturer la question », qui ferment chacun la question dans le Studio ; une légende et une ligne par carte disent ce que chaque choix écrira. Un tri déjà enregistré « Écartée » est relu et listé à l'inscription.
- README : « Ce que tu fais dans l'onglet Conflits ».

## 0.1.2 · 2026-12-02 · README : questions au client et installation par le catalogue

- Le tableau « Quand lancer quoi » cite `/cockpit:questions-client`.
- L'installation passe d'abord par le catalogue theTribe (`cockpit@thetribe`) ; l'installation depuis le dépôt reste décrite. Même chose dans `docs/annonce.md`.

## 0.1.1 · 2026-12-02 · onglet Conflits : les décisions passent aussi quand le Studio est dans Google Drive

- Les boutons de l'onglet Conflits (Remplacer, À confirmer avec le client, Garder tel quel, Valider les recommandations, Revenir, Commenter) enregistrent la décision même quand le Studio est dans Google Drive, que macOS interdit à Mon Studio de modifier. La décision s'affiche aussitôt comme prise, compte compris, et s'écrit dans le Studio au tour suivant d'une session du PM (ou à la passe du matin). « Revenir » sur une décision pas encore écrite l'annule simplement.

## 0.1.0 · 2026-12-01 · première version

Le cockpit du PM qui mène plusieurs projets et plusieurs sessions Claude en même temps : une page épinglée dans l'app Claude dit ce que chaque session attend de lui, projet par projet, avec le bouton qui ouvre la bonne session.

- **Mon Studio** (`/cockpit:mon-studio`) : la page épinglée de toutes les sessions, et une page par projet suivi. On y répond aux questions, on autorise ou refuse les demandes d'outil, on ferme une ligne d'un clic.
- **Le point du matin** : chaque jour ouvré à 7 h 30, le tour des mails, de Slack et de l'agenda, rangé dans l'onglet Today.
- **Les conflits entre sources** d'un Studio : relevés, posés au PM dans la session qui travaille leur sujet, ou tranchés d'un clic dans l'onglet Conflits de son projet.
- **Les questions au client** (`/cockpit:questions-client`) : la liste des questions que seul le client peut trancher, sans rien envoyer.
- **Le point sur les sessions** d'un Studio (`/cockpit:point`), sans modèle.
- **Le rangement des sessions finies** : une session lancée par Claude dont le dernier message dit « Rien à faire de ton côté » se range environ 2 h après, entre 8 h et 20 h. Les sessions ouvertes par le PM et celles qui attendent sa réponse restent.
- **Des règles de travail dans toutes les sessions** : réponses lues vite (questions numérotées en fin de message), livrables, choix du modèle et de l'effort, une session par sujet, passation, heures de publication en option.

Le détail de la mise au point, du 29 octobre au 1er décembre 2026, est dans `docs/historique-mise-au-point.md`.
