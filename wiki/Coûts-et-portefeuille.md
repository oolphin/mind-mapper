Mind Mapper sert à préparer des interventions, mais beaucoup d'équipes l'utilisent aussi pour mener de vrais projets : un déménagement de salle serveur sur trois mois, une refonte du wifi sur plusieurs sites, une fusion de SI. Pour ces cas-là, deux modules s'ajoutent à la demande : les **coûts** et le **portefeuille**.

Rien n'est obligatoire. Les deux modules sont coupés à l'installation. Tant qu'un module est coupé, il n'existe pas pour les utilisateurs : pas d'onglet, pas de champ dans le panneau des tâches, rien dans les exports ni dans le rapport.

<picture><source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/oolphin/mind-mapper/main/docs/captures/sombre/onglet-projet-intervention.png"><img src="https://raw.githubusercontent.com/oolphin/mind-mapper/main/docs/captures/clair/onglet-projet-intervention.png" alt="Barre d'onglets avec Portefeuille, Coûts et l'onglet Projet / Intervention"></picture>

Au passage, l'onglet de création s'appelle désormais **Projet / Intervention** : on y crée l'un ou l'autre, de la même façon (type, code, intitulé, équipe, carte de départ, modèle, document ou fichier exporté).

## Activer les modules

Dans **Personnalisation > Modules de gestion de projet**, l'administrateur coche ce qu'il veut.

<picture><source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/oolphin/mind-mapper/main/docs/captures/sombre/modules-personnalisation.png"><img src="https://raw.githubusercontent.com/oolphin/mind-mapper/main/docs/captures/clair/modules-personnalisation.png" alt="Rubrique Modules de gestion de projet : coûts activés en euros, taux par défaut 55, seuil d'alerte 90 %, portefeuille activé, puis la liste des taux horaires par personne" width="720"></picture>

Pour les coûts :

- **Devise** : une seule pour toute l'installation (euro, dollar, livre, franc suisse, dollar canadien, franc CFA BCEAO et BEAC, dirham, dinar tunisien et algérien, yen, dollar australien). Le franc CFA et le yen s'affichent sans centimes.
- **Taux horaire par défaut** : celui des personnes qui n'ont pas le leur. Laissé vide, leur temps ne coûte rien, et l'écran le signale.
- **Seuil d'alerte** : à partir de quelle part du budget dépensée le projet passe « à surveiller » (90 % d'origine).
- **Qui voit les montants** : les chefs de projet et l'administrateur (réglage d'origine), ou tous les membres de l'intervention. Dans le second cas, techniciens et lecteurs voient les chiffres sans pouvoir les changer.
- **Temps prévu compté comme passé** : une tâche terminée sur laquelle personne n'a rien saisi dans la feuille de temps compte sa durée prévue. Pratique quand personne ne pointe ; à décocher si l'équipe saisit toujours ses heures.

Juste en dessous, la liste des **taux horaires** de chaque personne, intervenants sans compte compris. Seul l'administrateur la voit. Un taux vide reprend le taux par défaut.

Pour le portefeuille, une seule case, et le nombre de jours avant la fin à partir duquel un projet peu avancé est signalé (7 d'origine).

« Revenir à l'origine » coupe les deux modules. Les montants déjà saisis restent en base : si on réactive, on les retrouve.

## Les coûts d'un projet

L'onglet **Coûts** apparaît à côté du Rapport pour qui a le droit de voir les montants.

<picture><source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/oolphin/mind-mapper/main/docs/captures/sombre/couts-onglet.png"><img src="https://raw.githubusercontent.com/oolphin/mind-mapper/main/docs/captures/clair/couts-onglet.png" alt="Onglet Coûts de NTE-DC27 : budget 48 000 €, 18 366 € dépensés, prévu, prévision à terminaison, écart, puis le tableau des tâches avec dépenses, heures et main-d'œuvre"></picture>

Deux sortes de coûts s'additionnent :

1. **Les dépenses** que vous saisissez sur une tâche, une phase ou un jalon : matériel, licences, sous-traitance, transport. Une valeur prévue, une valeur réelle.
2. **La main-d'œuvre**, calculée. Le prévu, c'est la durée prévue de la tâche (une heure par défaut, comme dans la chronologie) × le taux horaire de chaque personne affectée : deux personnes sur une tâche de 3 h, c'est 3 h chacune, comme dans la vue Charge. Le réel vient de la [feuille de temps](Disponibilités-et-temps-passé) : chaque saisie compte au taux de la personne qui l'a faite. Si Karim a passé 3 h 15 sur une tâche et qu'il coûte 70 € de l'heure, la tâche a coûté 227,50 € de main-d'œuvre, même si Julie y était affectée aussi et n'a rien saisi.

La main-d'œuvre ne se compte que sur les tâches qui n'ont pas de sous-tâches : une tâche maître regroupe le temps de ses sous-tâches, on ne le compte pas deux fois. Les dépenses, elles, se saisissent à n'importe quel niveau. Une ligne en gras (phase ou tâche maître) affiche son total avec tout ce qui est rangé dessous.

En haut de l'onglet :

- **Budget** : modifiable par le chef de projet. Vide, le projet est « sans budget » et rien n'est comparé.
- **Dépensé** : le réel, avec la part du budget consommée.
- **Prévu** : dépenses prévues plus main-d'œuvre prévue.
- **Prévision à terminaison** : ce qui est terminé compte pour ce qu'il a coûté, le reste pour le plus grand du prévu et du déjà dépensé. C'est le chiffre à surveiller en cours de route.
- **Écart** : réel moins prévu. En vert quand on dépense moins que prévu, en rouge au-delà.

La pastille à côté du budget résume la situation : **Dans le budget**, **À surveiller** (seuil d'alerte atteint, ou prévu déjà supérieur au budget), **Budget dépassé** (réel ou prévision au-delà du budget).

Les montants s'écrivent comme on en a l'habitude : `1 234,50`, `1234.5` ou `2 000 €`, et s'enregistrent en quittant le champ.

Le temps passé ne se tape pas ici : il n'existe qu'à un endroit, la feuille de temps (onglet **Temps**, ou bloc « Temps passé » du panneau d'une tâche). L'onglet Coûts le relit. Une valeur suivie d'un astérisque est le temps prévu d'une tâche terminée sans saisie, compté comme passé selon le réglage ci-dessus.

En bas, la **main-d'œuvre par personne** : taux appliqué (avec la mention « par défaut » le cas échéant), heures prévues et passées, montants.

## Dans le panneau d'une tâche

Le même bloc se retrouve dans le panneau de la tâche, sous le planning : dépense prévue, dépense réelle, le temps passé relu dans la feuille de temps, et le total avec les sous-tâches. Juste en dessous, le bloc « Temps passé » sert à saisir ou corriger ce temps.

<picture><source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/oolphin/mind-mapper/main/docs/captures/sombre/couts-panneau.png"><img src="https://raw.githubusercontent.com/oolphin/mind-mapper/main/docs/captures/clair/couts-panneau.png" alt="Bloc Coûts dans le panneau de la tâche Préconfig. switchs cœur : 3 200 € prévus, 3 480 € réels, 8 h passées" width="360"></picture>

## Le portefeuille

L'onglet **Portefeuille** réunit tous les projets et interventions auxquels vous avez accès, sur une seule page.

<picture><source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/oolphin/mind-mapper/main/docs/captures/sombre/portefeuille.png"><img src="https://raw.githubusercontent.com/oolphin/mind-mapper/main/docs/captures/clair/portefeuille.png" alt="Portefeuille : quatre projets, un en difficulté (tâche bloquée), trois en bonne voie, avec équipes, chef de projet, fenêtre, avancement, budget, réel et prévision"></picture>

Pour chaque projet : sa santé, son code, son type, ses équipes, son chef de projet, sa fenêtre, son avancement (le même calcul pondéré que sur la carte), les tâches en retard ou bloquées, et, si le module Coûts est actif et que vous avez le droit de les voir, le budget, le réel avec sa jauge et la prévision.

La **santé** se calcule toute seule :

| Santé | Quand |
|---|---|
| 🔴 En difficulté | une tâche bloquée, la fin prévue dépassée sans avoir fini, ou le budget dépassé |
| 🟠 À surveiller | des tâches en retard, la fin dans moins de 7 jours avec moins de la moitié du travail fait, ou le budget au seuil d'alerte |
| 🟢 En bonne voie | rien de tout ça |
| ⚪ Terminé | tout est fait |

La raison est écrite sous la pastille, pour ne pas avoir à ouvrir le projet pour comprendre.

Les filtres : recherche (code, titre, chef de projet), équipe (ou « sans équipe »), santé, type, et « masquer les projets terminés ». Les cases de santé en haut servent aussi de filtre : un clic sur « En difficulté » ne garde que ceux-là. Le tri se fait par santé (le plus urgent d'abord), fin prévue, avancement, code ou budget. Filtres et tri restent dans le navigateur d'une visite à l'autre. Un clic sur une ligne ouvre le projet sur sa carte.

Les droits ne changent pas : on ne voit que les projets où l'on est membre, directement ou par une équipe. L'administrateur voit tout si l'installation le prévoit.

## Exports et rapport

Quand le module Coûts est actif, et seulement pour qui a le droit de voir les montants :

- le **rapport PDF** gagne une partie « Coûts » après l'avancement : chiffres clés, dépenses et main-d'œuvre, écart, reste sur le budget, détail par phase et par personne ;
- le **classeur Excel** gagne une feuille « Coûts » : synthèse en formules (les totaux se recalculent si vous retouchez une ligne), tableau par phase, main-d'œuvre par personne, et le détail tâche par tâche avec filtres ;
- le **dossier PDF** de pilotage et la **présentation PowerPoint** ont une page « Coûts » (graphique prévu / réel par phase et tableau des chiffres clés) ;
- l'**export JSON** d'une intervention garde le budget et les montants saisis, et un modèle créé à partir d'une intervention garde les dépenses prévues (le réel repart de zéro).

Un technicien qui exporte la même vue, quand les montants sont réservés aux chefs de projet, obtient les mêmes fichiers sans la partie Coûts.

## Ce qui est enregistré

Chaque changement de budget, de montant ou de taux horaire passe au journal d'audit, avec l'ancienne et la nouvelle valeur.
