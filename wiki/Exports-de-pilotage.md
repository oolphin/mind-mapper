Pour un comité de validation, un point de pilotage ou un client qui veut « un Excel », chaque vue de l'intervention a un bouton **Exporter**, en couleur dans la barre d'outils, juste avant la corbeille. Il propose quatre fichiers :

| Fichier | Pour quoi faire |
|---|---|
| **Classeur Excel (.xlsx)** | Analyser, filtrer, retravailler les chiffres : tâches en tableau, synthèses croisées, tableau croisé dynamique, graphiques |
| **Dossier de pilotage (.pdf)** | Projeter ou imprimer pour le comité : synthèse, avancement, points d'attention, Gantt, risques, carte, tâches |
| **Présentation (.pptx)** | Préparer la séance dans PowerPoint : diapositives modifiables, graphiques natifs, page des décisions attendues |
| **Tâches en CSV** | Reprendre les lignes dans un autre outil |

<picture><source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/oolphin/mind-mapper/main/docs/captures/sombre/export-menu.png"><img src="https://raw.githubusercontent.com/oolphin/mind-mapper/main/docs/captures/clair/export-menu.png" alt="Vue Arbre filtrée sur les tâches pas terminées, menu Exporter ouvert : ce qui est affiché (16 tâches) ou toute l'intervention, puis Excel, PDF, PowerPoint et CSV" width="720"></picture>

## Ce qui part dans le fichier

L'export reprend **ce que vous voyez**. Dans l'Arbre, ce sont les tâches retenues par les filtres, dans l'ordre de l'écran (tri compris), avec les colonnes que vous avez cochées et leur ordre. Dans la Liste, le regroupement et le tri choisis, et les colonnes affichées. Dans le Tableau, les cartes colonne par colonne. Dans le Calendrier, les tâches de la période affichée. Dans la Charge, les tâches de la chronologie, limitées à la période si vous l'avez demandé. Dans le Diagramme, les tâches qui passent le filtre. Sur la carte et dans la Chronologie, toute l'intervention.

Une branche repliée à l'écran est quand même exportée : replier sert à lire, pas à filtrer.

Quand un filtre réduit l'affichage, le menu demande s'il faut exporter **ce qui est affiché** (le nombre de tâches est indiqué) ou **toute l'intervention**. Les synthèses, les graphiques et les indicateurs portent alors sur les tâches exportées, et chaque page le rappelle (« Vue Arbre : 16 tâche(s) sur 20, telles qu'affichées »).

Les dates sont écrites à l'heure de votre navigateur, et les textes dans la langue de l'interface (français ou anglais). Le nom, le logo et la couleur viennent de la Personnalisation, les libellés et couleurs des états aussi.

## Le classeur Excel

<img src="https://raw.githubusercontent.com/oolphin/mind-mapper/main/docs/captures/exports/classeur-synthese.png" alt="Feuille Synthèse du classeur : indicateurs, dates clés, anneau des statuts, barres par phase, charge par intervenant" width="720">

| Feuille | Contenu |
|---|---|
| Synthèse | Indicateurs (avancement pondéré, tâches, en cours, bloquées, en retard, points cochés), fenêtre, fin prévue, point de non-retour, chemin critique, risques ouverts, et trois graphiques : statuts, phases, charge par intervenant avec le % terminé |
| Tâches | Un tableau Excel nommé `Taches` : filtres et tris dans les en-têtes, première ligne et nom figés, statut et priorité en couleur, barre d'avancement dans la cellule, échéance dépassée en rouge, retard en jours. Les boutons 1, 2, 3 à gauche replient l'arborescence comme dans l'Arbre |
| Par phase, Par intervenant, Par équipe | Tableaux croisés : tâches par statut, en retard, % terminé, avancement moyen, heures prévues, avec un graphique en barres empilées |
| Statut × priorité | Le croisement des deux, en carte de chaleur, et la répartition par statut |
| Croisé dynamique | Un vrai tableau croisé dynamique (phases en lignes, statuts en colonnes). Excel et LibreOffice le remplissent à l'ouverture ; vous pouvez ensuite glisser d'autres champs |
| Retards et alertes | Tâches bloquées, en retard, points clés pas finis, points bloquants pas cochés, avec la raison |
| Planning | Dates prévues et un diagramme de Gantt Excel (barres rouges sur le chemin critique) |
| Charge | Heures prévues par intervenant et par jour, en carte de chaleur, plus le total par personne |
| Risques | Le registre des risques avec probabilité, impact, criticité et niveau, puis la matrice 5 × 5 |
| Recette | Chaque recette demandée (tâche, phase, intervention) avec son état, son passage, le demandeur, les valideurs, la décision et son commentaire, puis les réserves avec leur gravité, leur date limite et qui les a levées. La colonne « Recette » est aussi dans la feuille Tâches. Voir [Recette](Recette) |
| Check-lists | Chaque point avec son détail (les colonnes d'un tableau collé), coché ou non, bloquant, qui l'a coché et quand |

Les synthèses sont des formules qui lisent la feuille « Tâches ». Si vous changez un statut ou une priorité dans le classeur, elles se recalculent. Les valeurs sont aussi enregistrées dans le fichier : un aperçu dans la messagerie ou une visionneuse en ligne affiche les bons chiffres sans rien recalculer.

Une tâche confiée à deux intervenants compte pour chacun dans « Par intervenant » : le total de cette feuille peut donc dépasser le nombre de tâches. Les synthèses comptent les tâches réelles, pas les phases ni les tâches maîtres, pour ne pas compter deux fois le même travail. Une colonne cachée, « Feuille », marque ces tâches ; les colonnes dont les synthèses ont besoin et que la vue n'affichait pas sont ajoutées à droite, cachées (bouton + au-dessus des colonnes pour les voir).

## Le dossier PDF

<img src="https://raw.githubusercontent.com/oolphin/mind-mapper/main/docs/captures/exports/dossier-pdf.png" alt="Quatre pages du dossier de pilotage : synthèse, points d'attention et jalons, planning, risques" width="720">

En A4 paysage, dans l'ordre : la synthèse (indicateurs, anneau des statuts, avancement par phase, dates clés), les intervenants et les équipes avec le croisement statut × priorité, les points d'attention et les jalons, la recette (s'il y en a une), le planning (une page tous les 30 lignes, ligne rouge à l'heure de l'export, fenêtre d'intervention en fond), les risques avec leur matrice, la carte dessinée telle qu'elle est disposée dans l'application, le tableau des tâches avec les colonnes de la vue, et une page « Décisions attendues » à remplir en séance. Le numéro de page et le copyright sont en pied de page.

Le PDF est fabriqué sur le serveur par le même moteur que le rapport d'intervention (WeasyPrint), sans service extérieur.

## La présentation PowerPoint

<img src="https://raw.githubusercontent.com/oolphin/mind-mapper/main/docs/captures/exports/presentation.png" alt="Six diapositives : couverture, synthèse, avancement par phase, planning, risques, carte" width="720">

Format 16:9, dans le thème choisi (voir [Thèmes des exports](Thèmes-des-exports)) : couverture, synthèse, avancement par phase, charge par intervenant, planning, points d'attention, recette, risques, carte, tâches (14 lignes par diapositive) et décisions attendues.

Rien n'est une image. Les graphiques sont des graphiques PowerPoint : clic droit, « Modifier les données » pour les retoucher. Le Gantt, la carte et la matrice des risques sont des formes qu'on peut déplacer, recolorer ou annoter avant la réunion. Les tableaux sont de vrais tableaux. LibreOffice Impress et Keynote ouvrent aussi le fichier.

## Droits et traces

Il suffit de pouvoir lire l'intervention pour exporter, comme pour télécharger le rapport PDF. Chaque export est noté dans le journal de l'intervention (et donc dans le rapport) : qui, quand, quel format, combien de lignes.

Le bouton **Exporter (JSON)** en haut de l'écran est autre chose : il sert à transférer toute l'intervention vers une autre installation de Mind Mapper (voir [Premiers pas](Premiers-pas)).

## Pour aller plus loin

- Les exports sans filtre se récupèrent aussi par un lien direct, pratique pour un script : `GET /api/projects/{id}/exports/xlsx` (ou `pdf`, `pptx`, `csv`), avec `?lang=en` et `?tz=Europe/Paris` en option. La version filtrée passe par `POST` sur la même adresse, avec la liste des tâches et des colonnes.
- Dans le CSV, le séparateur est le point-virgule en français et la virgule en anglais. Une cellule qui commence par `=`, `+`, `-` ou `@` est précédée d'une apostrophe, pour qu'un tableur ne la prenne pas pour une formule.
