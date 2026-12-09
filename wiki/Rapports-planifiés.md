Le point du lundi matin, on finit toujours par le faire à la main : ouvrir l'intervention, exporter le PDF, l'attacher à un mail, retrouver la liste des destinataires. Un rapport planifié le fait à votre place, à l'heure dite, et l'envoie par les canaux de notification déjà ouverts sur le serveur (mail, Teams, webhook).

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/oolphin/mind-mapper/main/docs/captures/sombre/rapports-planifies.png">
  <img src="https://raw.githubusercontent.com/oolphin/mind-mapper/main/docs/captures/clair/rapports-planifies.png" alt="Onglet Rapport avec deux rapports planifiés : le point hebdo du lundi et le bilan mensuel direction, avec la prochaine date d'envoi et le résultat du dernier envoi" width="900">
</picture>

## Où ça se règle

Dans l'intervention, onglet **Rapport**, rubrique **Rapports planifiés**. Tout le monde voit la liste ; seuls les chefs de projet (et les administrateurs) créent, modifient, envoient ou suppriment un rapport. Une intervention peut en avoir 20.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/oolphin/mind-mapper/main/docs/captures/sombre/rapports-planifies-reglage.png">
  <img src="https://raw.githubusercontent.com/oolphin/mind-mapper/main/docs/captures/clair/rapports-planifies-reglage.png" alt="Formulaire d'un rapport planifié : fréquence, jour et heure, sections du contenu, fichiers joints, thème et destinataires" width="900">
</picture>

## Quand

| Fréquence | Ce qu'on choisit |
|---|---|
| Tous les jours | l'heure, et si on saute le week-end (coché par défaut) |
| Toutes les semaines | le jour et l'heure |
| Tous les mois | le jour du mois (1 à 28, pour tomber juste en février) et l'heure |

L'heure s'entend dans le fuseau du rapport (celui de votre navigateur à la création, modifiable), changement d'heure compris. La prochaine date d'envoi s'affiche sous le nom du rapport, et le résultat du dernier envoi juste à côté : « Envoyé », « Envoi partiel » si un canal a échoué, ou « Échec » avec la raison.

## Quoi

Le message reprend les sections cochées :

- les chiffres clés (avancement, tâches finies, en retard, bloquées) ;
- les tâches bloquées, avec leur raison ;
- les tâches en retard sur leur échéance ;
- ce qui arrive dans les jours qui viennent (le lendemain pour un rapport quotidien, 7 jours pour un hebdomadaire, un mois pour un mensuel) ;
- les jalons ;
- ce qui a été terminé depuis le dernier envoi ;
- l'état de la recette.

On peut joindre en plus les fichiers de pilotage : dossier PDF, classeur Excel, présentation PowerPoint, CSV. Ce sont les mêmes que ceux du bouton Exporter ([Exports de pilotage](Exports-de-pilotage)), avec le thème choisi, ou le modèle PowerPoint de la société ([Modèles PowerPoint](Modèles-PowerPoint)). Au-delà de 15 Mo de pièces jointes, le mail part sans elles et le dit.

La langue du rapport (français ou anglais) se choisit aussi : elle ne dépend pas de celle de la personne qui l'a créé.

**Aperçu** montre le message tel qu'il partira, sans rien envoyer. **Envoyer maintenant** l'envoie tout de suite, sans décaler le prochain envoi prévu.

## À qui

- des personnes de l'intervention, choisies une à une ;
- tous ceux qui ont un rôle donné (chefs de projet, techniciens, lecteurs) ;
- des adresses mail extérieures, par exemple la direction du client, si l'administrateur l'a permis ;
- un canal Teams, par l'adresse de son webhook ;
- un webhook qui reçoit le rapport en JSON (n8n, Node-RED…).

Les droits sont revérifiés à chaque envoi. Quelqu'un qui a quitté l'intervention ne reçoit plus rien, même s'il est encore coché. Chaque destinataire de l'intervention reçoit aussi le rapport dans sa cloche, ce qui marche sans aucun canal ouvert.

## Côté administrateur

Les rapports passent par les canaux de l'onglet **Notifications** : sans serveur SMTP réglé, pas de mail ; sans Teams ouvert, pas de Teams. Une case **Autoriser les rapports vers des adresses extérieures** décide si un chef de projet peut taper une adresse qui n'est pas celle d'un compte. Elle est fermée à l'installation. Les adresses Teams et webhook passent par les mêmes contrôles que les notifications (pas d'adresse interne, HTTPS pour Teams).

Chaque envoi, programmé ou manuel, est inscrit au journal d'audit, avec le nombre de destinataires et les canaux qui ont marché. Les adresses de webhook y sont masquées.

## Comment ça tourne

Pas de cron à ajouter : le service vérifie toutes les minutes s'il y a un rapport à envoyer. Avec plusieurs processus, un seul prend chaque rapport, il ne part donc jamais deux fois. Si le serveur était arrêté à l'heure prévue, le rapport part au redémarrage, une seule fois, puis reprend son rythme.
