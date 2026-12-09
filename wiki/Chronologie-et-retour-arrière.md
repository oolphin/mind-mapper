**Chronologie.** L'onglet Chronologie dessine l'intervention dans le temps, à partir des dépendances posées sur la carte. Dans le panneau d'une tâche, la partie Planning donne sa durée (on tape « 45 », « 1h30 » ou « 2 h ») et, si besoin, un début au plus tôt : la préconfiguration des switchs faite trois jours avant, par exemple. Une tâche sans durée compte pour une heure, et le Gantt le signale. En haut de l'onglet, on règle la fenêtre d'intervention et l'heure après laquelle on ne décide plus de revenir en arrière. Les tâches entourées de rouge sont sur le chemin critique : si l'une glisse, toute l'intervention finit plus tard. Le bouton « Recalé sur maintenant » repart de l'heure actuelle pour tout ce qui n'est pas fini, ce qui montre tout de suite, pendant la nuit, si la fin glisse. « Fenêtre » montre seulement la nuit d'intervention, « Tout » va de la préparation à la clôture. Un clic sur une barre ouvre la tâche à droite. Sur la carte, le bouton « Chemin critique » entoure les mêmes tâches.

La colonne de gauche est un arbre : la flèche devant une phase ou une tâche maître la replie, et sa barre de synthèse reste visible (une dépendance vers une tâche cachée se raccroche alors à sa phase). À droite de chaque nom, l'avancement en pourcentage. Le bouton **Noms** écrit les personnes affectées au bout de chaque barre, le responsable en premier. La liste **Échelle** change la graduation : « Ajustée » fait tenir toute la période dans la largeur, « Heures », « Jours », « Semaines » et « Mois » donnent une largeur fixe à chaque unité et l'on fait défiler ; − et + zooment par-dessus. Ces choix, comme les branches repliées, sont gardés par le navigateur.

<picture><source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/oolphin/mind-mapper/main/docs/captures/sombre/chronologie.png"><img src="https://raw.githubusercontent.com/oolphin/mind-mapper/main/docs/captures/clair/chronologie.png" alt="Chronologie de la nuit de bascule : phase Cadrage repliée, pourcentages à côté des noms, personnes au bout des barres, chemin critique en rouge"></picture>

**Retour arrière et point de non-retour.** Chaque tâche a une partie Retour arrière : ce qu'on fait pour revenir à l'état d'avant, et combien de temps ça prend. On coche « Point de non-retour » sur la tâche après laquelle on ne peut plus reculer, la bascule du routage WAN par exemple. Elle apparaît en rouge sur la carte et un trait rouge la marque dans le Gantt. Sous le Gantt, le plan de retour arrière liste ce qui est fait avant ce point, en commençant par le plus récent, avec la durée totale et l'heure limite pour décider en restant dans la fenêtre. Une tâche sans étape de retour est signalée en rouge, pour qu'on l'écrive avant la nuit. Le technicien voit tout cela mais seul le chef de projet le modifie.

## Plannings de référence

Le planning bouge : une durée s'allonge, une dépendance apparaît, une tâche s'ajoute. Pour savoir de combien on a dérivé depuis le planning validé, on le fige.

Dans la barre de la Chronologie, le bouton **Figer…** ouvre la liste des références. On donne un nom (« Planning validé au lancement »), une note si on veut, et **Figer le planning actuel** garde les dates de chaque tâche telles qu'elles sont à ce moment. Il faut pouvoir modifier la carte (chef de projet) pour figer, renommer ou supprimer une référence ; tout le monde peut comparer.

Une intervention garde jusqu'à 20 références : celle du lancement, celle d'après le comité, celle d'après le report… L'une d'elles est **principale** : c'est elle que la Chronologie compare par défaut. La liste « Référence » dans la barre permet d'en choisir une autre, ou « Aucune » pour ne plus rien comparer. Ce choix reste dans le navigateur.

<picture><source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/oolphin/mind-mapper/main/docs/captures/sombre/reference-figer.png"><img src="https://raw.githubusercontent.com/oolphin/mind-mapper/main/docs/captures/clair/reference-figer.png" alt="Chronologie avec la liste des plannings de référence ouverte : formulaire pour figer et référence principale"></picture>

Avec une référence choisie :

- deux cadres de synthèse indiquent de combien la fin de l'intervention a glissé, et combien de tâches sont décalées (plus tard, plus tôt), nouvelles ou retirées ; le détail liste les tâches qui ont le plus bougé ;
- sur le graphique, un cadre en pointillés montre où se trouvait chaque tâche décalée dans la référence, et l'écart de fin s'affiche au bout de la barre (en rouge si c'est plus tard, en vert si c'est plus tôt). Une tâche ajoutée depuis porte la mention « nouvelle » ;
- l'infobulle d'une barre donne les dates de la référence et les écarts de début et de fin.

<picture><source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/oolphin/mind-mapper/main/docs/captures/sombre/reference-glissements.png"><img src="https://raw.githubusercontent.com/oolphin/mind-mapper/main/docs/captures/clair/reference-glissements.png" alt="Barres de la nuit de bascule avec leur position dans la référence en pointillés et les écarts +30 min et +1 h"></picture>

La comparaison se fait sur le planning prévu : en mode « Recalé sur maintenant », elle est masquée, parce que ce mode décale déjà tout ce qui n'est pas fini.
