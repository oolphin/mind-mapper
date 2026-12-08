Les dates de l'intervention vivent dans Mind Mapper, mais la journée de chacun vit dans Outlook ou Google Agenda. Plutôt que de recopier les tâches, on abonne son agenda à un flux : il se met à jour tout seul.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/oolphin/mind-mapper/main/docs/captures/sombre/agenda.png">
  <img src="https://raw.githubusercontent.com/oolphin/mind-mapper/main/docs/captures/clair/agenda.png" alt="Rubrique Agenda du compte : un flux « Mes tâches » et un flux d'intervention, avec le bouton Copier le lien et les actions Renouveler et Révoquer" width="900">
</picture>

## Créer un flux

Dans votre compte (clic sur votre nom), rubrique **Agenda**. Deux sortes de flux :

- **Mes tâches** : tout ce qui vous est confié, dans toutes vos interventions ;
- **Une intervention** : toutes ses tâches et ses jalons, pour suivre le planning entier.

On coche ce qu'on veut voir : les tâches, les jalons, les tâches déjà terminées et, pour une intervention, sa fenêtre et l'heure limite de retour arrière. Un rappel avant le début peut s'ajouter, de quelques minutes à la veille.

À la création, le lien s'affiche **une seule fois**. Copiez-le tout de suite. Le serveur n'en garde qu'une empreinte et ne peut pas le réafficher. S'il est perdu, **Renouveler l'adresse** en donne une nouvelle et l'ancien cesse de marcher.

## S'abonner

- **Outlook** (bureau ou web) : Ajouter un calendrier, À partir d'Internet, coller le lien. Le bouton « Ouvrir dans mon agenda » ouvre directement Outlook, Calendrier sur Mac ou Thunderbird.
- **Google Agenda** : Autres agendas, +, À partir de l'URL, coller le lien. Le bouton « Ajouter à Google Agenda » ouvre cette page avec le lien déjà rempli. Google va chercher le flux depuis Internet : le serveur doit donc être joignable de l'extérieur.
- **Thunderbird, Apple Calendrier, téléphone** : ajouter un abonnement par URL.

Outlook et Google relisent le flux à leur rythme, de quelques minutes à quelques heures pour Google. Ce n'est pas réglable côté serveur.

## Ce qu'on y voit

Chaque tâche est un événement avec son code et son titre. Un ✓ marque une tâche finie, un ⛔ une tâche bloquée, un ◆ un jalon. Les jalons n'occupent pas votre agenda (ils apparaissent comme « disponible »).

Les heures viennent de la chronologie : si l'intervention a une fenêtre ou des heures de début, on retrouve les mêmes créneaux que dans le Gantt. Sinon la tâche apparaît sur sa date d'échéance, sur la journée entière. Une tâche sans aucune date n'apparaît pas. La description de l'événement donne la phase, les intervenants et le lien vers la tâche si l'adresse de l'application est réglée.

## Sécurité

Le lien est le seul secret du flux : quelqu'un qui l'a voit votre agenda, en lecture seule, sans se connecter. C'est le fonctionnement normal d'un abonnement Outlook ou Google, qui ne savent pas s'authentifier autrement. D'où quelques garde-fous :

- les droits sont revérifiés à chaque lecture : si vous quittez une intervention, ses tâches sortent du flux ; si votre compte est désactivé, le flux ne répond plus ;
- **Révoquer** coupe le lien immédiatement ; **Renouveler** le remplace ;
- la liste montre quand un agenda a lu chaque flux pour la dernière fois, pour repérer un lien qui sert encore alors qu'il ne devrait plus ;
- 20 flux au plus par personne.
