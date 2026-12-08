Une tâche terminée n'est pas forcément une tâche acceptée. La recette, c'est le moment où quelqu'un d'autre que celui qui a fait le travail le regarde et dit « c'est bon », « c'est bon, mais il reste ça » ou « ça ne va pas ». Mind Mapper garde la trace de ces décisions, à trois niveaux : une tâche (ou un jalon), une phase, ou l'intervention entière.

<picture><source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/oolphin/mind-mapper/main/docs/captures/sombre/recette-vue.png"><img src="https://raw.githubusercontent.com/oolphin/mind-mapper/main/docs/captures/clair/recette-vue.png" alt="Vue Recette de l'intervention NTE-DC27 : compteurs par état, recette de l'intervention, liste des recettes avec une tâche validée, une validée avec réserves et deux en attente"></picture>

## Les quatre états

| État | Ce que ça veut dire |
|---|---|
| **À recetter** | La recette a été demandée, un valideur doit trancher |
| **Validé** | Accepté sans rien à redire |
| **Validé avec réserves** | Accepté, mais avec une ou plusieurs réserves à lever (une réserve est mineure ou majeure, et peut avoir une date limite) |
| **Refusé** | Pas accepté. Le valideur est obligé de dire pourquoi |

Quand la dernière réserve est levée, la recette passe toute seule à « Validé » et le demandeur est prévenu.

## Demander une recette

Dans le panneau d'une tâche, le bloc **Recette** est juste sous la check-list. Pour une tâche ou un jalon, le bouton n'apparaît qu'une fois la tâche au statut « Terminé » : on ne fait pas recetter un travail en cours. Une phase et l'intervention entière se demandent à tout moment, depuis le panneau de la phase ou depuis la vue Recette.

La demande peut porter un mot pour le valideur (« les 42 VM ont redémarré, captures dans le partage ») et désigner un ou plusieurs valideurs parmi les personnes de l'intervention. Un client en lecture seule peut être désigné : c'est même l'usage le plus courant pour la recette finale.

Il faut pouvoir faire avancer l'intervention (technicien, chef de projet, administrateur) pour demander une recette. Tant qu'elle n'est pas tranchée, le demandeur ou un chef de projet peut changer les valideurs ou annuler la demande.

<picture><source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/oolphin/mind-mapper/main/docs/captures/sombre/recette-panneau.png"><img src="https://raw.githubusercontent.com/oolphin/mind-mapper/main/docs/captures/clair/recette-panneau.png" alt="Panneau de la tâche Câblage des baies : recette validée avec réserves, une réserve levée et une réserve majeure encore ouverte" width="480"></picture>

## Qui peut valider

- Les **valideurs désignés**, s'il y en a. Une seule signature suffit.
- Sinon, les **chefs de projet** de l'intervention, y compris ceux qui le sont par leur équipe (manager de l'équipe propriétaire).
- L'**administrateur**, dans tous les cas.

Celui qui a demandé la recette ne peut pas la valider lui-même, sauf s'il s'est désigné nommément. Une recette, c'est un deuxième regard ; si un chef de projet travaille seul, il se désigne et c'est écrit dans l'historique.

Seuls les valideurs ajoutent, lèvent ou retirent des réserves. Une réserve levée garde qui l'a levée, quand, et un commentaire si on en a mis un.

## Refus, nouveau passage et réouverture

Après un refus, la correction faite, on redemande la recette : c'est un **nouveau passage** (« Passage 2 »), et le refus précédent reste dans l'historique. Si on annule ce nouveau passage, la recette revient à son refus.

Un valideur peut aussi **rouvrir** une recette déjà validée, par exemple si un défaut apparaît après coup. Elle repart à « À recetter » avec un nouveau passage.

Chaque étape (demande, décision, réserve ajoutée ou levée, réouverture, annulation) est datée et signée dans l'historique de la recette, et écrite au journal de l'intervention.

## La vue Recette

La vue **Recette**, dans le sélecteur de vues à côté de la Carte, de l'Arbre et des autres, rassemble tout :

- les compteurs : validées, avec réserves, refusées, en attente, et le nombre de réserves encore ouvertes ;
- la recette de l'intervention entière, en tête ;
- la liste des recettes de tâches et de phases, filtrable (Toutes, À traiter, ou un état), avec le détail dépliable de chacune ; « à vous de trancher » signale celles qui vous attendent ;
- « Prêtes pour la recette » : les tâches terminées et les phases pour lesquelles personne n'a encore rien demandé.

Ailleurs, un petit sceau de couleur signale l'état de la recette sur la tuile de la carte, dans l'Arbre, la Liste, le Tableau, la Charge, le Calendrier, la Chronologie et Mes tâches.

## Notifications

Une demande prévient les valideurs (ou les chefs de projet s'il n'y en a pas). Une décision, la levée de la dernière réserve ou une réouverture prévient le demandeur, les intervenants de la tâche et les chefs de projet. Tout passe par la cloche, et par le mail, Teams ou le webhook selon les réglages de chacun ; l'événement « Recette » peut se couper dans le compte comme les autres (voir [Notifications](Notifications)).

## Le procès-verbal de recette

Le bouton **Procès-verbal PDF** de la vue Recette produit un procès-verbal à remettre au client : la fiche de l'intervention, le bilan (validées, avec réserves, refusées, en attente, réserves à lever), puis chaque recette avec qui l'a demandée, qui l'a tranchée et quand, le mot de la demande, le commentaire de la décision et le tableau des réserves. Le document se termine par le cadre de signature habituel. Il suit la langue de l'interface, le fuseau du navigateur et la Personnalisation (nom, logo, couleur), comme le rapport.

<img src="https://raw.githubusercontent.com/oolphin/mind-mapper/main/docs/captures/exports/pv-recette.png" alt="Première page du procès-verbal de recette de NTE-DC27" width="60%">

La même section est ajoutée au [rapport d'intervention](Rapport-et-modèles) dès qu'il y a au moins une recette, juste avant les signatures.

## Dans les exports de pilotage

Les [exports de pilotage](Exports-de-pilotage) reprennent la recette : une colonne « Recette » dans les tâches (Excel, CSV), une feuille « Recette » dans le classeur avec les réserves, un indicateur dans le dossier PDF et une diapositive dans la présentation PowerPoint, pour savoir en comité ce qui reste à faire signer.

## Ce qu'il faut savoir

- Une recette suit sa tâche : si la tâche part à la corbeille, sa recette part avec, et revient si on la restaure.
- Les recettes ne sont pas reprises dans le fichier d'export JSON d'une intervention ni dans les modèles : une intervention créée depuis un modèle repart sans recette, ce qui est le but.
- Une réserve levée ne peut plus être supprimée, seulement remise à lever (bouton « Remettre »), pour que la trace reste.
