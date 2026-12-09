<img src="https://raw.githubusercontent.com/oolphin/mind-mapper/main/docs/captures/clair/notifications.png" alt="Cloche ouverte avec deux notifications : une tâche terminée et une tâche bloquée">

Huit événements donnent lieu à une notification :

- on vous affecte à une tâche (ou on vous en nomme responsable) ;
- une tâche dont la vôtre dépend vient d'être terminée, avec ce qui reste à attendre ou « vous pouvez démarrer » ;
- une tâche est signalée bloquée, pour les chefs de projet et le responsable de la tâche ;
- une recette est demandée, tranchée, rouverte ou a vu sa dernière réserve levée (voir [Recette](Recette)) ;
- quelqu'un vous mentionne avec @ dans un commentaire ;
- un commentaire est ajouté sur une tâche qui vous est confiée (voir [Commentaires](Commentaires)) ;
- votre compte vient de se connecter depuis une adresse jamais vue (voir [Sécurité](Sécurité)) ;
- une demande de changement est soumise à votre avis, ou la décision tombe sur une demande que vous suivez (voir [Demandes de changement](Demandes-de-changement)).

Les [rapports planifiés](Rapports-planifiés) passent aussi par la cloche et par ces canaux.

Personne n'est prévenu de ce qu'il vient de faire lui-même. La **cloche**, en haut de l'écran, reçoit toujours les notifications, sans rien configurer et sans accès à Internet. Le chiffre rouge compte celles qui ne sont pas lues ; cliquer sur une notification ouvre l'intervention concernée. Les notifications de plus de 60 jours sont effacées.

**Vos réglages.** Dans votre compte (clic sur votre nom), la rubrique **Notifications** permet de couper un événement et de choisir les canaux que l'administrateur a ouverts : le mail, à l'adresse de votre compte ; Teams, en collant l'adresse d'un webhook de canal (dans Teams : Flux de travail, « Publier dans un canal lorsqu'une requête webhook est reçue ») ; ou un webhook qui reçoit un JSON en POST, pour n8n, Node-RED, Mattermost ou tout autre outil. « Envoyer un essai » passe par chaque canal réglé et dit lequel a marché. Les intervenants sans accès à l'application reçoivent seulement le mail, si une adresse est connue.

**Côté administrateur.** L'onglet **Notifications** ouvre les canaux. Tout est fermé à l'installation : l'application marche hors ligne avec la seule cloche. Pour le mail, indiquez le serveur SMTP, le port, le chiffrement (STARTTLS sur 587, TLS direct sur 465, ou aucun pour un relais interne), l'adresse d'expédition et, si besoin, un identifiant et un mot de passe. Le mot de passe n'est jamais réaffiché ; laisser le champ vide garde celui enregistré. « Envoyer un mail d'essai » teste la configuration avant de l'ouvrir à tout le monde. « Adresse de l'application » sert au lien des mails, des cartes Teams et des événements d'[agenda](Agenda). La case « Rapports planifiés : permettre l'envoi à des adresses sans compte » laisse les chefs de projet adresser un rapport à la direction ou au client ; elle est décochée à l'installation.

Les webhooks et Teams ne peuvent pas viser le serveur lui-même (127.0.0.1, localhost, adresses link-local) : sinon n'importe quel compte pourrait faire appeler une adresse interne par le serveur. Les adresses du réseau privé (10.x, 172.16-31.x, 192.168.x) sont refusées aussi, sauf si l'administrateur coche « Autoriser les webhooks vers le réseau local », utile pour un n8n ou un Node-RED interne. Sans cette case, seules les adresses publiques en HTTPS passent. Les envois partent après la réponse à l'écran : un serveur mail lent ne fait jamais attendre un technicien. Un échec est écrit dans le journal du service (`journalctl -u mind-mapper`), sans le secret de l'adresse Teams.

Pour que le mail et Teams partent, le serveur doit pouvoir joindre le serveur SMTP et Internet en sortie (ou un proxy, lu dans les variables `https_proxy` du service).
