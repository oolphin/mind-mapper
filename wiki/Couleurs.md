Sur une grosse intervention, on finit par avoir quarante tuiles à l'écran. Une couleur par phase, ou une couleur pour tout ce qui touche au réseau, et l'œil retrouve tout de suite où il en est. Mind Mapper laisse choisir une couleur pour chaque phase, tâche, sous-tâche ou jalon, et pour l'intervention elle-même.

<picture><source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/oolphin/mind-mapper/main/docs/captures/sombre/couleurs-carte.png"><img src="https://raw.githubusercontent.com/oolphin/mind-mapper/main/docs/captures/clair/couleurs-carte.png" alt="Carte de NTE-DC27 : la phase Préparation en ambre, ses tâches légèrement teintées, la tâche Plan de retour arrière en rouge"></picture>

## Choisir une couleur

Sélectionnez la tâche (ou la phase) : dans le panneau, la ligne **Couleur** ouvre une petite fenêtre avec :

- le **jeu de teintes** choisi par l'administrateur : par défaut douze teintes vives (rouge, orange, ambre, vert pomme, vert, sarcelle, cyan, bleu, indigo, violet, rose, ardoise) ;
- les **couleurs de l'organisation**, avec leur nom (couleurs de la charte, d'un client…), si l'administrateur en a ajouté ;
- les **couleurs libres déjà utilisées** dans l'intervention, pour réutiliser la même sans retenir son code ;
- **Autre couleur** : le sélecteur du navigateur, ou un code tapé ou collé, puis **Appliquer**. Le code peut s'écrire en hex (`#1a63c4`, `#16c`), en RGB (`rgb(26, 99, 196)` ou simplement `26, 99, 196`) ou en HSL (`hsl(214, 77%, 44%)`). Quelques noms passent aussi : rouge, marine, corail…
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

## Pour l'administrateur : les couleurs proposées

Dans **Personnalisation > Couleurs des tâches**, on règle ce que la fenêtre de choix propose :

- **Jeu de couleurs proposé** : Vive (les douze teintes d'origine), Pastel, Sobre (teintes sourdes, pour des documents de comité), Adaptée au daltonisme (huit teintes qui restent distinctes pour les personnes daltoniennes), ou Aucun si l'on veut s'en tenir à ses propres couleurs.
- **Couleurs de l'organisation** : jusqu'à soixante couleurs avec un nom facultatif. Chacune se modifie sur place (nuancier ou code), se monte ou se descend dans la liste, se supprime. **Ajouter une couleur** en crée une ; **Ajouter plusieurs couleurs d'un coup** prend une liste collée, une couleur par ligne, le nom avant ou après le code (`#ffd800 Jaune charte`, `Bleu nuit rgb(20, 30, 70)`, `255, 216, 0`). Les lignes non comprises restent dans la zone pour être corrigées, et une couleur déjà présente n'est pas ajoutée deux fois.
- **Afficher les codes en** HEX, RGB ou HSL : simple affichage, le choix est retenu par le navigateur et vaut pour tous les champs de couleur.
- **Autoriser aussi une couleur libre** : décoché, la fenêtre ne propose plus que le jeu et les couleurs de l'organisation, pratique pour garder une charte stricte. Les couleurs déjà posées restent en place.

Rien ne change tant qu'on n'a pas cliqué sur **Enregistrer**, et **Revenir à l'origine** remet le jeu Vive, sans couleur d'organisation. Les couleurs de l'organisation sont aussi proposées pour la couleur principale du thème.

<picture><source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/oolphin/mind-mapper/main/docs/captures/sombre/personnalisation-couleurs.png"><img src="https://raw.githubusercontent.com/oolphin/mind-mapper/main/docs/captures/clair/personnalisation-couleurs.png" alt="Rubrique Couleurs des tâches : choix du jeu de couleurs, quatre couleurs de l'organisation affichées en RGB avec leur nom, zone pour en coller plusieurs"></picture>

<picture><source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/oolphin/mind-mapper/main/docs/captures/sombre/couleurs-organisation.png"><img src="https://raw.githubusercontent.com/oolphin/mind-mapper/main/docs/captures/clair/couleurs-organisation.png" alt="Fenêtre de choix d'une tâche avec le jeu adapté au daltonisme et les couleurs de l'organisation en dessous"></picture>

## Détails techniques

Quel que soit le format saisi, la couleur est enregistrée en `#rrggbb` : le serveur n'accepte que ce format, la conversion se fait dans le navigateur. Les couleurs sont rangées en minuscules dans la colonne `color` des tables `plan_node` et `project` (migration `0023_couleurs`). Le changement de couleur d'une intervention est noté dans le journal (`update_color`). Les réglages de l'administrateur sont dans la rubrique `colors` des réglages (`palette`, `custom`, `allow_free`), sans migration.
