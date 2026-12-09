<p align="center"><img src="https://raw.githubusercontent.com/oolphin/mind-mapper/main/docs/captures/banniere.svg" alt="Mind Mapper : préparer, piloter et clôturer vos interventions d'infrastructure" width="100%"></p>

Bienvenue dans la documentation de **Mind Mapper**, l'application qui met toute une intervention d'infrastructure sur une seule carte : phases, tâches, qui fait quoi, check-lists, chronologie, plan de retour arrière, rapport final.

La page du [dépôt](https://github.com/oolphin/mind-mapper) présente l'application en images. Ici, on entre dans le détail. *English speakers: start with [Features](Features) and the [English overview](English).*

## Par où commencer

| Vous voulez… | Lisez |
|---|---|
| installer Mind Mapper sur un serveur | [Installation](Installation) |
| faire vos premiers pas après l'installation | [Premiers pas](Premiers-pas) |
| savoir tout ce que fait l'application | [Fonctionnalités](Fonctionnalités) |
| reprendre la main sur un administrateur bloqué (en root ou avec sudo) | [Accès de secours](Accès-de-secours) |
| comprendre comment c'est construit | [Architecture](Architecture) |

## Le guide, écran par écran

- **[La carte](La-carte)** : tuiles, liens, dépendances, statuts, avancement, annuler et rétablir.
- **[Check-lists](Check-lists)** : listes collées depuis Excel, cases cochées sur la carte, vérifications automatiques.
- **[Chronologie et retour arrière](Chronologie-et-retour-arrière)** : Gantt, chemin critique, point de non-retour.
- **[Les vues](Les-vues)** : arbre, liste, tableau, calendrier, charge, accueil et Mes tâches, rangement libre des tâches.
- **[Équipes](Équipes)** : équipes autonomes, managers, intervenants, tâches partagées et fiche d'un membre.
- **[Disponibilités et temps passé](Disponibilités-et-temps-passé)** : congés, astreintes et temps partiel pris en compte dans la charge, feuille de temps, prévu et réel, exports.
- **[Diagrammes](Diagrammes)** : trente-huit types, du PERT à la courbe en S, registres de pilotage.
- **[Plan d'adressage](Plan-d'adressage)** : anciens et nouveaux réseaux, contrôle des adresses.
- **[Jour J](Jour-J)** : l'écran de la nuit d'intervention.
- **[Notifications](Notifications)** : cloche, mail, Teams et webhooks.
- **[Commentaires](Commentaires)** : le fil de chaque tâche, mentions avec @ et pièces jointes contrôlées.
- **[Rapports planifiés](Rapports-planifiés)** : le point hebdo ou mensuel envoyé tout seul, avec les fichiers de pilotage.
- **[Agenda](Agenda)** : abonner Outlook ou Google Agenda à ses tâches ou à une intervention.
- **[Rapport et modèles](Rapport-et-modèles)** : rapport PDF et bibliothèque de modèles.
- **[Couleurs](Couleurs)** : une couleur par phase, tâche ou intervention, reprise dans toutes les vues et les exports.
- **[Recette](Recette)** : faire valider une tâche, une phase ou l'intervention, réserves à lever, procès-verbal en PDF.
- **[Portail client](Portail-client)** : une page en lecture seule pour le client, avec l'avancement, les jalons, les documents publiés et la signature de la recette.
- **[Demandes de changement](Demandes-de-changement)** : circuit d'approbation avant intervention (CAB), fenêtres de maintenance, périodes de gel, calendrier des changements.
- **[Livrables](Livrables)** : DAT, DEX, procédure de retour arrière et fiche de changement remplis par l'intervention, retouchés puis livrés en PDF ou Word.
- **[Exports de pilotage](Exports-de-pilotage)** : classeur Excel avec tableaux croisés, dossier PDF et présentation PowerPoint pour un comité.
- **[Thèmes des exports](Thèmes-des-exports)** : fond uni, dégradé, bandeau ou diagonale, aux couleurs de son choix, pour la présentation, le PDF, le classeur et le rapport.
- **[Modèles PowerPoint](Modèles-PowerPoint)** : le modèle .potx ou .pptx de la société importé tel quel, et les présentations construites dessus (masques, logo, polices).

## Administrer

- **[Comptes et personnalisation](Comptes-et-personnalisation)** : comptes, langue, thème, couleurs et libellés.
- **[Sécurité](Sécurité)** : force brute, double authentification, sessions, certificats HTTPS.
- **[RADIUS](RADIUS)** : connexion des comptes du domaine (AD, NPS, FreeRADIUS, privacyIDEA).
- **[SSO](SSO)** : connexion unique par OpenID Connect ou SAML 2.0 (Entra ID, Keycloak, ADFS…), groupes vers rôles et équipes.
- **[Accès de secours](Accès-de-secours)** : mot de passe ou TOTP de l'administrateur perdu, uniquement sur le serveur, en root ou avec sudo.

## Où on en est

Version 0.1. Ce qui marche aujourd'hui : comptes et droits, mind map dynamique, vues arbre, liste, tableau, calendrier et charge, accueil à widgets, équipes autonomes avec fiche de chaque membre, mode jour J, notifications (application, mail, Teams, webhook), commentaires avec mentions et pièces jointes, rapports planifiés, abonnement d'agenda, chronologie avec chemin critique et plan de retour arrière, check-lists et modèles, vérifications automatiques, palette de commandes, plusieurs personnes par tâche, plan d'adressage contrôlé, création depuis un document, rapport PDF, exports de pilotage (Excel, PDF, PowerPoint, CSV), bibliothèque de modèles, export et import, personnalisation, interface en français et en anglais, connexion RADIUS, connexion unique OIDC et SAML, portail client en lecture seule, accès de secours en ligne de commande, journal d'audit, installation native avec mise à jour et retour arrière automatique.

Ce qui arrive : supervision, livrables, connexion OIDC, lien avec NetBox. Le détail est dans la feuille de route de l'[Architecture](Architecture), et la [maquette](https://github.com/oolphin/mind-mapper/blob/main/prototype/index.html), qui s'ouvre dans un navigateur sans serveur, montre déjà ces écrans.

## Contribuer à cette documentation

Les pages de ce wiki sont rangées dans le dossier [`wiki/`](https://github.com/oolphin/mind-mapper/tree/main/wiki) du dépôt et publiées ici à chaque fusion sur `main`. Pour corriger une page, proposez une modification de ce dossier : une modification faite directement dans le wiki serait écrasée à la publication suivante.
