Mind Mapper sert aussi à faire tourner des équipes. Chaque équipe a ses managers, ses membres et ses propres interventions : elle avance seule sur son planning, et quand il le faut, elle travaille avec une autre équipe sur la même intervention ou lui confie une tâche précise.

<picture><source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/oolphin/mind-mapper/main/docs/captures/sombre/equipes.png"><img src="https://raw.githubusercontent.com/oolphin/mind-mapper/main/docs/captures/clair/equipes.png" alt="Onglet Équipes : la liste des équipes à gauche, l'équipe Infra Nantes à droite avec ses membres, leur charge, son intervention et les tâches qu'on lui a confiées"></picture>

## Les mots

- **Membre** : quelqu'un qui fait partie d'une équipe. Ce peut être un compte de l'application ou un intervenant.
- **Intervenant** : une personne affectée aux tâches. Un intervenant **sans connexion** (prestataire, câbleur, technicien d'un sous-traitant) apparaît sur la carte et dans les équipes, mais ne se connecte pas ; un administrateur peut lui ouvrir un accès plus tard, depuis l'onglet **Comptes**.
- **Manager** : le responsable de l'équipe. Il ajoute et retire les membres, nomme d'autres managers, et pilote les interventions de son équipe. Il faut un compte pour être manager.

L'ancien mot « Personnes » a disparu de l'interface : le widget de l'accueil s'appelle **Mon équipe**, et sur la carte on parle d'**intervenants affectés**.

## Créer une équipe

Onglet **Équipes**, puis **Nouvelle équipe** en bas de la liste : un nom, une description si on veut, une couleur. Tout le monde peut créer une équipe, et celui qui la crée en devient le premier manager.

Le manager ajoute ensuite ses membres, avec le bouton du bas de la liste des membres :

- **Une personne existante** : un compte ou un intervenant déjà connu de l'installation, comme simple membre ou comme manager ;
- **Un nouvel intervenant** : un nom, une adresse facultative, et il entre dans l'équipe sans accès à l'application.

### Les invitations

Faire partie d'une équipe n'est pas anodin : le manager voit les temps passés et les absences de ses membres, et peut les saisir pour eux. Une personne qui se connecte à Mind Mapper n'est donc jamais ajoutée sans son accord. Quand un manager la choisit, elle reçoit une **invitation** (dans la cloche, et en haut de l'onglet Équipes) et rejoint l'équipe en l'acceptant. Elle peut aussi la refuser. Tant qu'elle n'a pas répondu, l'invitation apparaît chez les managers sous **Invitations en attente**, où ils peuvent l'annuler.

Les intervenants sans connexion entrent directement, puisqu'ils n'ont personne pour accepter à leur place. Si l'un d'eux reçoit ensuite un accès (par exemple à sa première connexion unique), ses équipes se transforment en invitations à accepter. Un administrateur, lui, ajoute directement.

Une équipe garde toujours au moins un manager : on nomme un remplaçant avant de retirer le dernier. Chacun peut quitter une équipe de lui-même. Supprimer une équipe demande de retaper son nom ; ses interventions et ses tâches restent, seuls ses membres perdent l'accès qu'ils tenaient d'elle.

## Les interventions d'une équipe

Une équipe a accès aux interventions auxquelles elle est rattachée, de deux façons :

- **Propriétaire** : l'équipe porte l'intervention. Ses membres y travaillent avec le rôle choisi (technicien par défaut), et ses managers la pilotent comme chefs de projet.
- **Associée** : l'équipe vient prêter main-forte. Ses membres, managers compris, ont le rôle choisi (technicien ou lecteur, par exemple).

Pour rattacher une équipe, deux chemins :

1. En créant l'intervention : le formulaire de l'onglet **Projet / Intervention** propose les équipes dont vous faites partie. L'équipe choisie en devient propriétaire, et toute l'équipe y a accès tout de suite.
2. Après coup, dans l'onglet **Membres** de l'intervention, rubrique **Équipes de l'intervention** : choisir l'équipe, sa place et le rôle de ses membres. Il faut être chef de projet de l'intervention.

Plusieurs équipes peuvent travailler sur la même intervention. Une personne peut aussi y avoir un rôle donné directement dans la liste des membres : c'est alors le plus élevé des deux qui compte. Retirer l'équipe retire l'accès qu'elle donnait, pas celui donné directement.

## Confier une tâche à une autre équipe

Dans le panneau de détail d'une tâche, sous les intervenants, la rubrique **Équipes** confie la tâche à une ou plusieurs équipes. C'est la façon de partager le travail : l'équipe réseau confie les règles de pare-feu à l'équipe sécurité, qui les retrouve dans sa page, rubrique **Tâches confiées à l'équipe**.

Si l'équipe ne travaille pas encore sur l'intervention, elle y est associée d'office avec le rôle technicien, sinon ses membres ne verraient pas la tâche. Le chef de projet peut ensuite changer ce rôle dans l'onglet **Membres**. Il faut le droit de modifier la structure de la carte. Une tâche mise à la corbeille revient avec ses équipes quand on la restaure.

## La page d'une équipe

Pour ses membres, la page d'une équipe montre :

- **Les membres**, managers en tête, avec leur charge dans les interventions de l'équipe : **Disponible**, **Charge normale**, **Bien chargé**, ou **En retard** dès qu'une de leurs tâches a dépassé son échéance, et le nombre de tâches en cours et à venir. Un clic sur un nom ouvre sa fiche.
- **Les interventions de l'équipe**, propriétaires ou associées, avec le rôle donné. Un clic ouvre la carte.
- **Les tâches confiées à l'équipe**, rangées en retard, en cours, à venir et terminées. Un clic ouvre la tâche sur la carte.

La liste de gauche montre vos équipes, ou toutes celles de l'installation avec **Toutes** : leur nom, leurs managers et leur taille sont visibles de tous, pour pouvoir associer une équipe à une intervention ou lui confier une tâche. Le détail de leur travail reste réservé à leurs membres et aux administrateurs.

## La fiche d'un membre

Sur l'accueil, le widget **Mon équipe** liste les membres de vos équipes et ceux qui travaillent avec vous sur vos interventions, avec leurs tâches en retard, terminées sur la période et à venir. L'étiquette **Mon équipe** signale ceux dont vous êtes le manager. Un clic sur un nom ouvre sa fiche, comme depuis la page d'une équipe.

<picture><source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/oolphin/mind-mapper/main/docs/captures/sombre/fiche-membre.png"><img src="https://raw.githubusercontent.com/oolphin/mind-mapper/main/docs/captures/clair/fiche-membre.png" alt="Fiche d'un membre : ses équipes, ses interventions avec son rôle et son avancement, et ses tâches rangées en retard, en cours, à venir et terminées"></picture>

La fiche montre ses équipes, ses interventions (avec son rôle et ses tâches terminées sur le total) et ses tâches. Ce qu'on y voit dépend du lien qu'on a avec la personne :

| Votre lien avec elle | Ce que vous voyez |
|---|---|
| Vous êtes son manager (dans une de ses équipes), ou administrateur | Tout son travail, son adresse comprise. Une intervention où vous n'avez pas accès est listée mais ne s'ouvre pas. |
| Même équipe, ou même intervention (membre, ou intervenant affecté à une tâche) | Son travail dans les interventions auxquelles vous avez vous-même accès, sans son adresse. |
| Aucun lien | Pas de fiche. Le serveur répond comme si la personne n'existait pas. |

Un chef de projet voit donc le travail de tous les membres de ses interventions, et un manager celui de toute son équipe, où qu'elle travaille. Les droits sur les interventions ne changent pas : ouvrir une carte, modifier sa structure ou cocher une check-list suit toujours le rôle qu'on y a.

## Traçabilité

Création, modification et suppression d'une équipe, arrivée et départ d'un membre, changement de rôle, rattachement d'une équipe à une intervention et tâche confiée à une équipe : tout passe par le journal d'audit, avec l'auteur et l'heure.
