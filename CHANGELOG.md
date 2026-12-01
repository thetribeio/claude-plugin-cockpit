# Changelog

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
