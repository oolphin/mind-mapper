On ne touche pas au cœur de réseau un mardi à 14 h parce que la tâche est prête. Avant une intervention, quelqu'un décrit ce qui va changer, ce que ça peut casser, comment on revient en arrière, et d'autres disent « d'accord » ou « pas comme ça ». C'est le circuit des demandes de changement (les RFC d'ITIL), et l'onglet **Changements** le porte du brouillon jusqu'au bilan.

<picture><source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/oolphin/mind-mapper/main/docs/captures/sombre/changements-demande.png"><img src="https://raw.githubusercontent.com/oolphin/mind-mapper/main/docs/captures/clair/changements-demande.png" alt="Onglet Changements de l'intervention NTE-DC27 : trois demandes, la RFC-001 dépliée avec sa description, son analyse d'impact, son retour arrière et les deux avis favorables"></picture>

## Une demande, de bout en bout

| État | Ce qui se passe |
|---|---|
| **Brouillon** | Le demandeur remplit la fiche. Rien n'est encore visible des approbateurs |
| **Soumis au CAB** | Les approbateurs donnent leur avis, un par un |
| **Approuvé** | Assez d'avis favorables : le changement peut commencer à la date prévue |
| **Refusé** | Un avis défavorable suffit. Le motif est obligatoire |
| **En cours** | Le changement a commencé (à la main, ou tout seul au démarrage de la première tâche le jour J) |
| **Terminé** | Le bilan est écrit : succès, succès partiel, échec ou retour arrière effectué |
| **Annulé** | Abandonné, avec un mot pour dire pourquoi |

Une demande soumise, refusée ou même approuvée peut être **revue** (le créneau a bougé, le périmètre a changé) : elle repasse en brouillon, on corrige, on la soumet à nouveau. C'est un nouveau passage, les avis du passage précédent restent dans l'historique.

## Remplir la fiche

On crée une demande depuis l'onglet, avec un titre et une catégorie. Si **Préremplir depuis l'intervention** est coché, Mind Mapper reprend ce qu'il sait déjà : la fenêtre d'intervention pour le créneau, les plans d'adressage pour les équipements touchés, les plans de retour arrière notés sur les tâches, et les check-lists pour les tests. Il reste à relire et à compléter.

La fiche suit le modèle classique :

- description, justification, analyse d'impact, services et équipements touchés ;
- plan de retour arrière, tests et contrôles, communication prévue ;
- **risque** : probabilité et impact de 1 à 5. Le produit donne le niveau (faible, moyen, élevé, critique) ;
- coupure de service prévue, début et fin du créneau, date du passage en comité si on en fait un.

Les trois catégories ne suivent pas le même chemin :

- **Standard** : un changement connu, déjà fait cent fois (une mise à jour de firmware par exemple). Il est pré-approuvé à la soumission, sans attendre d'avis ;
- **Normal** : le cas général, qui passe par les approbateurs ;
- **Urgent** : un seul avis favorable suffit, et c'est le seul qui peut passer pendant une période de gel.

## Qui approuve

Dans l'ordre :

1. Les **approbateurs désignés** sur la demande, s'il y en a. Ils doivent tous donner leur accord. On peut désigner une personne de l'intervention ou un membre du comité, y compris un client en lecture seule.
2. Sinon le **comité des changements** (CAB) défini par l'administrateur, avec le nombre d'avis favorables demandé.
3. Sinon les **chefs de projet** de l'intervention.

Le demandeur ne compte jamais parmi ses propres approbateurs, sauf s'il s'est désigné nommément. L'administrateur peut toujours trancher : s'il n'est pas lui-même approbateur, son avis favorable approuve la demande à lui seul. Un membre du comité qui n'a aucun rôle sur l'intervention voit quand même la demande dans **À approuver** et peut donner son avis ; il ne voit pas le reste de l'intervention.

<picture><source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/oolphin/mind-mapper/main/docs/captures/sombre/changements-avis.png"><img src="https://raw.githubusercontent.com/oolphin/mind-mapper/main/docs/captures/clair/changements-avis.png" alt="La RFC-002 soumise au CAB : avertissement « le créneau sort des fenêtres de maintenance » et bloc Votre avis avec les boutons Avis favorable et Refuser"></picture>

## Fenêtres de maintenance et périodes de gel

La rubrique **Fenêtres et gel** liste les créneaux où l'on a le droit d'intervenir (le vendredi soir, par exemple, répété chaque semaine) et les périodes où l'on ne touche à rien (clôture comptable, soldes, audit). L'administrateur en pose pour toute l'organisation, un chef de projet pour son intervention.

Mind Mapper contrôle le créneau de chaque demande et affiche ce qui ne va pas :

- le créneau tombe pendant une période de gel : la soumission est refusée, sauf pour un changement urgent (l'administrateur peut transformer ce blocage en simple avertissement) ;
- le créneau sort des fenêtres de maintenance ;
- un autre changement de la même intervention occupe déjà le créneau ;
- le délai de prévenance n'est pas respecté (nombre de jours entre la soumission et le début, réglable).

Ces avertissements n'empêchent pas de soumettre : ils sont là pour que les approbateurs les voient.

## Le calendrier des changements

Le **Calendrier** montre un mois entier : les fenêtres de maintenance en vert, les périodes de gel hachurées, et les changements avec leur numéro. On peut afficher l'intervention en cours ou toutes celles où l'on a un rôle.

<picture><source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/oolphin/mind-mapper/main/docs/captures/sombre/changements-calendrier.png"><img src="https://raw.githubusercontent.com/oolphin/mind-mapper/main/docs/captures/clair/changements-calendrier.png" alt="Calendrier de mars 2027 : créneau du vendredi soir chaque semaine, RFC-001 le 12 et 13 mars, RFC-002 le 13 et 14 mars, gel de clôture trimestrielle à partir du 26"></picture>

## Le jour J

En mode [Jour J](Jour-J), un bandeau rappelle les demandes de l'intervention et leur état. Quand la première tâche démarre, le changement approuvé passe tout seul à « En cours ».

Si l'administrateur a coché **Le jour J ne démarre pas sans changement approuvé**, une tâche ne peut pas passer de « À faire » à « En cours » tant qu'aucune demande de l'intervention n'est approuvée. C'est le garde-fou pour les organisations où personne ne touche à la production sans accord écrit.

Après l'intervention, on termine le changement avec son résultat et un bilan. La [recette](Recette) reste à part : le changement dit « on avait le droit », la recette dit « c'est bien fait ».

## Les règles (administrateur)

Dans **Changements → Règles** :

- les membres du comité des changements ;
- le nombre d'avis favorables requis (1 à 10) ;
- le délai de prévenance en jours ;
- si une période de gel bloque ou se contente d'avertir ;
- si le jour J attend un changement approuvé.

## Notifications

La soumission prévient les approbateurs (pour un changement standard, pré-approuvé, ce sont les chefs de projet qui sont prévenus). La décision finale, favorable ou non, prévient le demandeur et les chefs de projet, avec le commentaire s'il y en a un. L'événement **Changement** se coupe dans le compte comme les autres (voir [Notifications](Notifications)).

## Et la fiche à imprimer

La fiche de demande de changement est aussi un [livrable](Livrables) : le modèle « Fiche de demande de changement » reprend tous les champs de la demande et le tableau des avis, en PDF ou en Word.
