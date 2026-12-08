La présentation qu'on projette en comité, le dossier PDF qu'on envoie au client ou le rapport qu'on laisse après l'intervention n'ont pas forcément à porter les couleurs de l'application. Chaque fichier généré peut prendre un thème : un fond uni, un dégradé, un bandeau, une diagonale de deux couleurs, ou la présentation classique sur fond blanc.

<img src="https://raw.githubusercontent.com/oolphin/mind-mapper/main/docs/captures/exports/themes-presentation.png" alt="Couverture et page de synthèse de la présentation PowerPoint dans les six thèmes livrés : Classique, Nuit, Océan, Bandeau ardoise, Diagonale corail et Sobre" width="900">

## Ce que le thème change

| Fichier | Ce qui suit le thème |
|---|---|
| Présentation (.pptx) | fond de la couverture et des diapositives, couleur des titres, des en-têtes de tableaux et des graphiques, police |
| Dossier de pilotage (.pdf) | bandeau de titre, fond des pages, filets et en-têtes de tableaux, police |
| Classeur (.xlsx) | bandeau de titre de la feuille Synthèse, couleur des onglets, en-têtes et graphiques, police |
| Rapport d'intervention et procès-verbal de recette (.pdf) | couverture, fond des pages, filets, police |

Le CSV n'a pas de mise en forme : il n'est pas concerné.

## Choisir le thème au moment d'exporter

Dans n'importe quelle vue, le bouton **Exporter** montre les thèmes disponibles sous les formats, chacun avec une petite vignette. Celui qu'on choisit est retenu par le navigateur pour les exports suivants, et sert aussi au rapport et au procès-verbal téléchargés depuis leurs écrans.

<picture><source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/oolphin/mind-mapper/main/docs/captures/sombre/themes-export-menu.png"><img src="https://raw.githubusercontent.com/oolphin/mind-mapper/main/docs/captures/clair/themes-export-menu.png" alt="Menu Exporter : les formats, puis les thèmes en vignettes et « Mes couleurs » ouvert avec un bandeau brique à gauche sur fond crème" width="420"></picture>

**Mes couleurs** part du thème sélectionné et laisse tout ajuster pour soi : style du fond, les deux couleurs, l'accent, le fond sur toutes les pages ou seulement la couverture, la police. Rien n'est enregistré sur le serveur, ça ne change rien pour les autres. L'administrateur peut retirer cette possibilité s'il veut que tout le monde reste dans la charte.

## Gérer les thèmes (administrateur)

Dans **Administration > Personnalisation**, la rubrique **Thèmes des fichiers exportés** liste les thèmes. Un clic sur une vignette ouvre ses réglages, avec l'aperçu de la couverture et d'une page intérieure à droite, qui se met à jour à chaque changement.

<picture><source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/oolphin/mind-mapper/main/docs/captures/sombre/themes-export-personnalisation.png"><img src="https://raw.githubusercontent.com/oolphin/mind-mapper/main/docs/captures/clair/themes-export-personnalisation.png" alt="Rubrique Thèmes des fichiers exportés : six vignettes, le thème Océan ouvert avec son dégradé bleu, ses couleurs et l'aperçu" width="760"></picture>

- **Nouveau thème**, **Dupliquer**, **Supprimer** : on garde au moins un thème, trente au plus.
- **Utiliser par défaut** : le thème pris quand personne n'a rien choisi, et pour les liens directs.
- **Style du fond** : Classique (fond blanc, couverture à la couleur d'accent), Fond uni, Dégradé (de gauche à droite, de haut en bas ou en diagonale), Bandeau (à gauche, en haut ou en bas) ou Diagonale.
- **Couleurs** : chaque champ accepte le nuancier, un code hex, RGB ou HSL, ou un clic sur une pastille. Les pastilles sont les couleurs de l'organisation et le jeu choisi dans **Couleurs des tâches** : la charte saisie une fois sert partout.
- **Accent** : la couleur des titres, filets, en-têtes de tableaux et barres. Laissé sur « couleur principale de l'application », il suit le thème de l'interface.
- **Fond appliqué** : sur toutes les pages, ou seulement sur la couverture si l'on préfère des pages intérieures blanches, plus sobres à l'impression.
- **Police** : Calibri, Arial, Segoe UI, Verdana, Trebuchet MS ou Georgia. PowerPoint et Excel utilisent la police installée sur le poste qui ouvre le fichier ; le PDF prend une police libre équivalente si le serveur ne l'a pas.

**Revenir à l'origine** remet les six thèmes livrés.

## Un texte toujours lisible

On peut choisir des couleurs franches sans risquer un titre illisible :

- La couleur du texte posé sur le fond est calculée pour garder un contraste d'au moins 4,5:1 sur toutes les couleurs du fond, y compris les deux bouts d'un dégradé. Le réglage montre le contraste obtenu.
- On peut imposer une couleur de texte. Si elle n'atteint pas ce contraste, l'écran le dit et la couleur automatique est utilisée à la place.
- Tableaux et graphiques sont posés sur un **fond du contenu** qui reste clair. Avec un fond sombre ou coloré sur toutes les pages, le contenu apparaît dans un panneau clair aux coins arrondis : les chiffres se lisent, et le document s'imprime correctement. Le serveur refuse un fond du contenu trop sombre.

## Le modèle PowerPoint de la société

Si l'entreprise a déjà son modèle PowerPoint, on peut l'importer tel quel plutôt que d'en recopier les couleurs dans un thème : voir [Modèles PowerPoint](Modèles-PowerPoint). Il apparaît alors dans le même choix, au-dessus des thèmes.

## Pour aller plus loin

- Lien direct avec un thème : `GET /api/projects/{id}/exports/pptx?theme=ocean`, et de même pour `report.pdf?theme=…` et `acceptance.pdf?theme=…`. Une clé inconnue retombe sur le thème par défaut.
- En `POST`, le corps peut porter `theme` (une clé) ou `theme_custom` (un thème complet, pour cet export seulement). Le second est refusé (403) si l'administrateur a coupé l'ajustement.
- Le journal de l'intervention note le thème utilisé pour chaque export (« ajusté » pour Mes couleurs).
- Les thèmes sont rangés dans la rubrique `exports` des réglages : pas de migration de base.
