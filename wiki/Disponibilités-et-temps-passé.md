Une nuit de bascule se prépare avec des gens, pas avec des cases. Si Thomas est en congé le samedi, il ne fera pas la mise en supervision du samedi matin, même si son nom est sur la tâche. Et une fois l'intervention passée, on veut savoir combien de temps elle a vraiment coûté. C'est l'objet de l'onglet **Temps**, qui regroupe trois écrans : la feuille de temps, les disponibilités, et le prévu face au réel.

## Disponibilités

Chaque personne a deux choses à renseigner.

**Son rythme de travail.** Par défaut, tout le monde suit les réglages de la vue Charge (7 h par jour, du lundi au vendredi). Pour un temps partiel, on change les heures par jour, les jours travaillés, ou les deux : Julie à 80 % ne travaille pas le vendredi, un prestataire peut faire 4 h par jour. Le bouton « Revenir au rythme par défaut » efface ce réglage.

**Ses périodes.** Quatre types :

| Type | Effet |
|---|---|
| **Congé** | La personne ne travaille pas sur la période |
| **Absence** | Pareil (maladie, rendez-vous, récupération…) |
| **Formation** | Pareil |
| **Astreinte** | La personne reste disponible : on le signale, rien n'est retiré de sa capacité |

Une période a un début et une fin à l'heure près : une demi-journée de congé, ou une absence jusqu'à 22 h avant une nuit de bascule, se saisissent telles quelles. Le motif est facultatif et reste privé : seuls ceux qui gèrent les disponibilités de la personne le voient. Les autres voient le type et les dates.

<picture><source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/oolphin/mind-mapper/main/docs/captures/sombre/disponibilites.png"><img src="https://raw.githubusercontent.com/oolphin/mind-mapper/main/docs/captures/clair/disponibilites.png" alt="Planning des disponibilités sur quatre semaines : Karim d'astreinte, Thomas en congé, Julie à temps partiel, jours non travaillés hachurés"></picture>

### Qui peut les modifier

- chacun pour soi ;
- un manager d'une de ses équipes, et un administrateur ;
- pour un intervenant sans connexion (un prestataire, par exemple), qui ne peut rien saisir lui-même : un chef de projet d'une intervention où il travaille.

On voit les disponibilités des personnes avec qui l'on travaille : son équipe et les personnes de ses interventions. Elles s'affichent dans **Temps > Disponibilités** (son propre rythme en haut, le planning de tout le monde en dessous) et sur la fiche de chaque membre, dans **Équipes**. Dans le planning, un clic sur une case libre pose une période ce jour-là, un clic sur une période l'ouvre pour la modifier.

### Ce que ça change dans l'application

**Au moment d'affecter quelqu'un.** Dans le panneau d'une tâche, la liste « Ajouter un intervenant » indique à côté du nom les personnes absentes pendant la tâche (« absent(e) : congé »). Si une personne déjà affectée est absente, un encadré le dit, avec les dates.

<picture><source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/oolphin/mind-mapper/main/docs/captures/sombre/absence-signalee.png"><img src="https://raw.githubusercontent.com/oolphin/mind-mapper/main/docs/captures/clair/absence-signalee.png" alt="Panneau de la tâche Mise en supervision : Thomas Lefèvre est en congé pendant la tâche" width="480"></picture>

**Dans la vue Charge.** La capacité n'est plus la même pour tout le monde : une ligne « Capacité » montre ce que chacun peut travailler sur la période, temps partiel et absences déduits, et le pourcentage de charge est calculé dessus. Une case hachurée signale une personne prévue sur une tâche pendant son absence ; le nom d'une personne absente sur une partie de la période est marqué d'un point orange.

<picture><source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/oolphin/mind-mapper/main/docs/captures/sombre/charge-disponibilites.png"><img src="https://raw.githubusercontent.com/oolphin/mind-mapper/main/docs/captures/clair/charge-disponibilites.png" alt="Vue Charge : ligne Capacité, Julie à quatre jours par semaine, Nicolas absent sur une partie de la période"></picture>

## Temps passé

Le temps se saisit par personne, par tâche et par jour. Deux façons de faire :

- **depuis la tâche** : dans le panneau, bloc « Temps passé », bouton « + Saisir du temps ». On indique le jour, la durée (`1h30`, `90` ou `1:30`) et un commentaire si besoin. Saisir deux fois le même jour sur la même tâche additionne les deux ;
- **depuis la feuille de temps** : **Temps > Feuille de temps** montre la semaine, une ligne par tâche (celles où la personne est affectée et pas terminées, plus celles où elle a déjà du temps cette semaine), une colonne par jour. On tape la durée dans la case puis Entrée ; vider la case l'efface.

<picture><source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/oolphin/mind-mapper/main/docs/captures/sombre/feuille-de-temps.png"><img src="https://raw.githubusercontent.com/oolphin/mind-mapper/main/docs/captures/clair/feuille-de-temps.png" alt="Feuille de temps de Karim Benali pour la semaine du 8 mars, une ligne par tâche et par intervention"></picture>

Le temps se saisit sur les tâches, pas sur les phases ni sur les jalons : une phase additionne ses sous-tâches.

### Qui saisit pour qui

- chacun saisit son propre temps sur les interventions où il peut faire avancer les tâches (technicien ou chef de projet) ;
- un chef de projet saisit pour toute personne qui travaille sur son intervention, ce qui couvre les intervenants sans connexion ;
- un manager d'équipe saisit pour ses membres.

Un lecteur voit le temps passé, il n'en saisit pas. Une feuille de temps est visible par les mêmes personnes que la fiche du membre.

### Prévu et réel

Le prévu d'une tâche, c'est sa durée dans la chronologie multipliée par le nombre de personnes affectées : à deux pendant 3 h, on prévoit 6 h de travail. Une tâche sans personne compte pour une.

Le panneau de chaque tâche affiche une barre prévu / réel (verte, orange à partir de 90 %, rouge au-delà de 100 %) et la liste des saisies, que l'on peut modifier ou supprimer. **Temps > Prévu et réel** donne la même chose pour toute l'intervention ouverte, phase par phase, avec le total par personne.

<picture><source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/oolphin/mind-mapper/main/docs/captures/sombre/prevu-reel.png"><img src="https://raw.githubusercontent.com/oolphin/mind-mapper/main/docs/captures/clair/prevu-reel.png" alt="Prévu et réel de l'intervention NTE-DC27, phase par phase, avec l'écart et la barre de consommation"></picture>

Une tâche mise à la corbeille garde son temps : il reste compté sur l'intervention (« tâche à la corbeille » dans la feuille de temps), et revient sur la tâche si on la restaure.

### Exports

Les deux écrans ont des boutons **Excel** et **CSV** :

- la feuille de temps exporte les saisies de la semaine affichée (une ligne par jour, personne, intervention et tâche) ;
- le prévu et réel exporte toutes les saisies de l'intervention, et, dans le classeur Excel, une deuxième feuille avec le prévu, le passé, l'écart et le pourcentage consommé de chaque tâche.

Le CSV est séparé par des points-virgules et s'ouvre directement dans Excel. Les en-têtes suivent la langue de l'interface. Chaque export est noté dans le journal d'audit.

L'export complet d'une intervention (fichier JSON, menu de l'intervention) emporte aussi la feuille de temps : en l'important ailleurs, on retrouve chaque saisie sur la bonne tâche et la bonne personne.

### Et le module Coûts ?

Le temps passé n'existe qu'à un endroit, ici. Quand le [module Coûts](Coûts-et-portefeuille) est activé, il relit ces saisies pour calculer la main-d'œuvre réelle : chaque saisie compte au taux horaire de la personne qui l'a faite. Il n'y a donc plus de champ « temps passé » à remplir dans l'onglet Coûts, et rien à tenir à jour deux fois.

Si vous aviez déjà tapé du temps passé dans l'onglet Coûts avant cette version, il n'est pas perdu : la mise à jour le transforme en saisies, une par personne affectée à la tâche, datées du jour de son échéance (ou de son début). Une tâche sans personne affectée passe au nom du chef de projet. Vous pouvez ensuite corriger ces lignes dans la feuille de temps comme les autres ; leur commentaire indique d'où elles viennent.

## Pour aller plus loin

- les références de planning (figer le planning et voir ce qui glisse) sont décrites dans [Chronologie et retour arrière](Chronologie-et-retour-arrière#plannings-de-référence) ;
- la vue Charge elle-même est dans [Les vues](Les-vues).
