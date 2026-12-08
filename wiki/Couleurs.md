Sur une grosse intervention, on finit par avoir quarante tuiles à l'écran. Une couleur par phase, ou une couleur pour tout ce qui touche au réseau, et l'œil retrouve tout de suite où il en est. Mind Mapper laisse choisir une couleur pour chaque phase, tâche, sous-tâche ou jalon, et pour l'intervention elle-même.

<picture><source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/oolphin/mind-mapper/main/docs/captures/sombre/couleurs-carte.png"><img src="https://raw.githubusercontent.com/oolphin/mind-mapper/main/docs/captures/clair/couleurs-carte.png" alt="Carte de NTE-DC27 : la phase Préparation en ambre, ses tâches légèrement teintées, la tâche Plan de retour arrière en rouge"></picture>

## Choisir une couleur

Sélectionnez la tâche (ou la phase) : dans le panneau, la ligne **Couleur** ouvre une petite fenêtre avec :

- **douze teintes prêtes à l'emploi** (rouge, orange, ambre, vert pomme, vert, sarcelle, cyan, bleu, indigo, violet, rose, ardoise) ;
- les **couleurs libres déjà utilisées** dans l'intervention, pour réutiliser la même sans retenir son code ;
- **Autre couleur** : le sélecteur du navigateur, ou un code `#rrggbb` tapé ou collé, puis **Appliquer** ;
- **Sans couleur**, pour la retirer.

<picture><source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/oolphin/mind-mapper/main/docs/captures/sombre/couleurs-choix.png"><img src="https://raw.githubusercontent.com/oolphin/mind-mapper/main/docs/captures/clair/couleurs-choix.png" alt="Fenêtre de choix de couleur ouverte depuis le panneau de la tâche : palette, couleur libre, bouton Sans couleur"></picture>

On peut aussi colorer sans ouvrir le panneau : dans les vues **Liste** et **Arbre**, une pastille apparaît devant le nom au survol de la ligne. La couleur de l'intervention se choisit avec la pastille à gauche de son nom, en haut de l'écran.

Changer une couleur passe par l'historique comme le reste : **Ctrl+Z** la remet comme avant.

Il faut le droit de modifier la structure de la carte (chef de projet, administrateur). Un technicien voit les couleurs mais ne les change pas.

## Une couleur pour toute une branche

Une tâche sans couleur à elle prend celle de son parent le plus proche qui en a une, en plus discret. Colorer une phase suffit donc à repérer toutes ses tâches et sous-tâches. Une sous-tâche peut toujours avoir sa propre couleur, qui reprend alors le dessus pour elle et pour ce qui est en dessous.

Dans le panneau, une tâche qui hérite d'une couleur l'indique (« comme « Préparation » »).

## Où on la retrouve

| Endroit | Ce qu'on voit |
|---|---|
| Carte | Tuile teintée avec un liseré en haut, bordure à la couleur ; lien vers la tuile de la même couleur. Une couleur héritée est plus pâle |
| Arbre | Barre à gauche de la ligne, pastille devant le nom. Le menu « Couleur des titres » de l'arbre a une option « Couleurs choisies » (par défaut) qui colore aussi le nom |
| Liste | Barre à gauche, pastille cliquable devant le nom et devant chaque phase |
| Tableau | Carte teintée avec un liseré en haut, pastille devant le titre |
| Calendrier | Étiquette teintée |
| Chronologie | Barre à gauche de l'intitulé, pastille, liseré sous la barre du Gantt |
| Charge, Recette | Barre ou pastille devant le nom |
| Mes tâches, Accueil | Pastille devant la tâche et devant le code de l'intervention, icône de l'intervention à sa couleur |

La couleur de statut (bande à gauche des tuiles, pastilles d'état) ne change pas : la couleur de repérage s'ajoute, elle ne remplace rien.

<picture><source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/oolphin/mind-mapper/main/docs/captures/sombre/couleurs-arbre.png"><img src="https://raw.githubusercontent.com/oolphin/mind-mapper/main/docs/captures/clair/couleurs-arbre.png" alt="Vue Arbre avec une couleur par phase et les tâches qui la reprennent"></picture>

<picture><source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/oolphin/mind-mapper/main/docs/captures/sombre/couleurs-tableau.png"><img src="https://raw.githubusercontent.com/oolphin/mind-mapper/main/docs/captures/clair/couleurs-tableau.png" alt="Vue Tableau : cartes teintées à la couleur de leur phase"></picture>

## Thème clair, thème sombre

Les couleurs ne sont jamais posées en fond plein : elles sont mélangées à la couleur de fond du thème. Le texte reste lisible dans tous les thèmes, y compris le contraste élevé, quelle que soit la teinte choisie.

## Dans les exports

- **Excel** : le nom de la tâche a une bande à gauche de sa couleur, et un fond teinté quand la couleur est la sienne. Les phases de la feuille « Par phase » ont la même bande.
- **PDF** : pastille devant le nom des tâches et des phases, tuiles teintées sur la carte, repère à gauche des lignes du Gantt.
- **PowerPoint** : tuiles de la carte et cellules de nom teintées, repère à gauche des lignes du planning.
- **Export JSON de l'intervention** et **corbeille** : la couleur suit la tâche, et l'intervention garde la sienne.

## Pour l'administrateur

Seuls les codes `#rrggbb` sont acceptés par le serveur. Les couleurs sont rangées en minuscules dans la colonne `color` des tables `plan_node` et `project` (migration `0023_couleurs`). Le changement de couleur d'une intervention est noté dans le journal (`update_color`).
