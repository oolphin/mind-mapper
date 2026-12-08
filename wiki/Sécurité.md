Mind Mapper contient des plans d'adressage, des matrices de flux et des procédures d'intervention. Ce sont exactement les documents qu'un attaquant cherche avant de s'en prendre à un réseau. Ce guide décrit ce qui protège l'application, comment le régler, et comment gérer le certificat HTTPS depuis l'onglet **Serveur**.

## Connexion et force brute

Deux compteurs travaillent en parallèle, tous les deux tenus en base de données pour que les processus de l'API partagent la même vision.

**Par identifiant.** Après 5 échecs sur une même adresse de connexion, elle est bloquée 15 minutes. Tant qu'aucune connexion ne réussit, chaque nouvel échec relance le blocage, et la durée double à chaque nouvelle série de 5 : 30 minutes, puis une heure, et ainsi de suite jusqu'à 24 heures. Une adresse qui n'existe pas est traitée exactement comme une vraie : la réponse et le blocage sont identiques, ce qui empêche de deviner quels comptes existent.

**Par adresse IP.** Si une même adresse IP accumule 20 échecs en 15 minutes, quels que soient les comptes visés, elle est bloquée 30 minutes. C'est la parade contre la pulvérisation de mots de passe (un mot de passe courant essayé sur beaucoup de comptes).

Pendant un blocage, l'API répond 429 avec un en-tête `Retry-After`, sans même vérifier le mot de passe.

Les ressaisies de mot de passe comptent comme des tentatives de connexion : changement de mot de passe, activation ou retrait du TOTP, export de la clé privée. Si quelqu'un profite d'une session laissée ouverte pour deviner le mot de passe, le compte se bloque et toutes ses sessions sont fermées.

Derrière nginx, une deuxième barrière limite la page de connexion à 10 requêtes par minute et par adresse. Caddy n'a pas de limiteur intégré, l'API suffit dans ce cas.

**Où voir et lever un blocage.** Onglet Serveur, carte Sécurité : identifiants et adresses bloqués avec le temps restant, bouton Débloquer, et les 200 derniers événements de sécurité (échecs, blocages, changements de mot de passe, TOTP, certificats). Dans l'onglet Comptes, le bouton Déverrouiller fait la même chose pour un compte.

## Double authentification

Chaque utilisateur l'active lui-même en cliquant sur son nom en haut à droite : il ressaisit son mot de passe, scanne le QR code avec son application (FreeOTP, Aegis, KeePassXC, Google Authenticator…) et confirme avec un premier code. Un code déjà utilisé est refusé, même s'il est encore dans sa fenêtre de validité.

Le premier administrateur, celui que crée l'installation, n'a pas le choix : juste après avoir remplacé son mot de passe provisoire, il doit configurer la double authentification avant d'accéder à quoi que ce soit. L'API refuse toute autre action (`mfa_enrollment_required`) tant que ce n'est pas fait. L'accès de secours (`mind-mapper-secours`) remet cette obligation si le compte n'a plus de TOTP actif.

La carte Sécurité affiche en rouge la liste des administrateurs qui ne l'ont pas encore activée. Si quelqu'un perd son téléphone, un administrateur peut retirer la double authentification de son compte depuis l'onglet Comptes ; ses sessions sont fermées au passage.

## Administrateur bloqué : l'accès de secours

Si plus aucun administrateur ne peut se connecter (mot de passe oublié, téléphone perdu, compte bloqué), la seule issue est la commande `sudo mind-mapper-secours`, sur le serveur, en root. Elle choisit le compte, remplace le mot de passe, retire le TOTP si besoin, lève les blocages et ferme les sessions, avec un récapitulatif à valider et un retour possible à chaque question. Rien de tout ça n'est accessible depuis le web. Chaque passage est inscrit au journal d'audit et ressort en rouge dans la carte Sécurité. Le mode d'emploi complet est dans [Accès de secours](Accès-de-secours).

<picture><source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/oolphin/mind-mapper/main/docs/captures/sombre/acces-secours-terminal.png"><img src="https://raw.githubusercontent.com/oolphin/mind-mapper/main/docs/captures/clair/acces-secours-terminal.png" alt="L'assistant mind-mapper-secours lancé en root sur le serveur" width="640"></picture>

## Comptes du domaine (RADIUS)

Les comptes du domaine passent par les mêmes protections que les comptes locaux : blocage après cinq échecs, blocage de l'adresse IP, journal. Un identifiant bloqué n'est pas transmis au serveur RADIUS, ce qui protège aussi les comptes AD contre un verrouillage provoqué depuis Mind Mapper. Chaque demande porte un Message-Authenticator et les réponses sans lui sont refusées par défaut (BlastRADIUS, CVE-2024-3596). Le secret partagé est chiffré dans la base avec `MM_SECRET_KEY`, rangée dans `/etc/mind-mapper/api.env`. Tout est expliqué dans [RADIUS](RADIUS).

## Sessions

- Une session se ferme après 60 minutes sans activité, et au bout de 10 heures dans tous les cas.
- 5 sessions ouvertes au plus par compte : la plus ancienne est fermée à la sixième connexion.
- Le cookie est `HttpOnly`, `Secure`, `SameSite=Strict` et préfixé `__Host-`, ce qui interdit à un sous-domaine de le poser ou de le remplacer.
- Toute écriture exige le jeton CSRF de la session. Une requête d'écriture dont l'en-tête `Origin` désigne un autre site est refusée avant même d'arriver à la route.

Après la mise à jour qui introduit le préfixe `__Host-`, chacun doit se reconnecter une fois.

## Requêtes, injections et fichiers

- Taille maximale d'une requête : 2 Mo, 20 Mo pour les routes qui reçoivent un fichier (import de document, d'intervention ou de plan d'adressage). Le proxy coupe au-delà de 25 Mo.
- Limite de débit générale : 600 requêtes par minute et par adresse, pour chaque processus de l'API.
- Toutes les requêtes SQL passent par l'ORM avec des paramètres liés. Aucune chaîne SQL n'est construite à partir d'une saisie.
- L'API n'exécute aucune commande système. Le service root `mind-mapper-tls` lit dans la demande une action prise dans une liste fixe et, pour le port, un nombre ; le mot de passe d'un export de clé lui parvient dans un fichier, jamais en argument de commande.
- Les documents importés sont lus en mémoire : archives Office bornées une fois décompressées, XML lu sans entités externes (defusedxml), nombre de lignes, colonnes et pages plafonné.
- Notifications sortantes (Teams, webhook) : l'adresse est vérifiée à l'enregistrement puis, résolution DNS comprise, avant chaque envoi. Le serveur lui-même (127.0.0.1, ::1, localhost), le link-local (dont 169.254.169.254) et le multicast sont toujours refusés, le réseau privé seulement sur autorisation de l'administrateur. HTTPS obligatoire hors réseau local, pas d'identifiants dans l'adresse, redirections non suivies, délai de 10 secondes. Le mot de passe SMTP n'est jamais renvoyé par l'API, et le journal du service n'écrit que l'hôte d'une adresse de webhook. Ces canaux sont fermés par défaut.
- L'interface affiche tout en texte : React échappe le contenu, aucun HTML fourni par un utilisateur n'est injecté dans la page, et la politique de sécurité du contenu (CSP) n'autorise que les scripts servis par Mind Mapper.

## Vérifications automatiques

Les vérifications des check-lists (ping, port TCP, page web, DNS) partent du serveur de l'application. Il devient donc une porte d'entrée vers le réseau interne, et c'est traité comme tel :

- **Pas de commande système.** Le ping passe par une socket ICMP « datagramme », celle que le noyau Linux ouvre à un utilisateur sans privilège ; le reste par les sockets de Python. Aucun shell, aucun `/bin/ping`, aucune saisie qui finit en argument de commande. La cible est validée avant tout : une adresse IP ou un nom d'hôte au format RFC 1123, rien d'autre.
- **Seulement les réseaux de l'intervention.** La cible est résolue, puis chaque adresse obtenue doit appartenir à un réseau du plan d'adressage de l'intervention (ancien ou nouveau) ou à un réseau ajouté par l'administrateur. Si un nom renvoie une seule adresse en dehors, tout est refusé. Le refus est expliqué à l'écran et aucun paquet ne part.
- **Toujours refusé**, même si l'administrateur l'ajoute : la boucle locale (127.0.0.0/8, ::1), le lien local (169.254.0.0/16, donc l'adresse de métadonnées des clouds, et fe80::/10), le multicast, les adresses réservées et non spécifiées, y compris écrites en IPv6 (::ffff:127.0.0.1). Un réseau /0 est refusé dans les réglages.
- **Pas de détournement par le DNS.** La connexion se fait vers l'adresse qui a été contrôlée, jamais vers un nom résolu une seconde fois. Les pages web ne suivent pas les redirections et seule la ligne de statut est lue. Pour HTTPS, le certificat est vérifié ; s'il n'est pas reconnu, le résultat le dit (« certificat non reconnu ») mais la vérification de disponibilité reste valable.
- **Débit et durée bornés.** 30 vérifications par personne et par minute par défaut, délai d'attente de 3 secondes, 8 vérifications simultanées au plus par processus. Au-delà, l'API répond 429.
- **Droits.** Régler une vérification : chef de projet ou administrateur. La lancer : technicien, chef de projet ou administrateur. Un lecteur ne lance rien.
- **Journal.** Chaque réglage, retrait et lancement est inscrit au journal d'audit, avec la cible, l'adresse effectivement contactée et le résultat.

Tout se règle dans **Personnalisation > Vérifications automatiques** : activation, réseaux du plan d'adressage pris d'office ou non, réseaux en plus (un CIDR par ligne), débit et délai.

Pour le ping, le noyau doit autoriser le groupe du service dans `net.ipv4.ping_group_range`. La plupart des distributions l'ouvrent déjà à tout le monde ; sinon l'installateur ajoute le groupe `mindmapper` dans `/etc/sysctl.d/60-mind-mapper-ping.conf` (retiré à la désinstallation). Sans cela, les vérifications par ping disent « ping ICMP non autorisé pour le service », les autres marchent.

## Régler les seuils

Les valeurs se changent dans `/etc/mind-mapper/api.env`, puis `systemctl restart mind-mapper-api` :

| Variable | Défaut | Rôle |
|---|---|---|
| `MM_LOGIN_MAX_FAILURES` | 5 | échecs avant blocage d'un identifiant |
| `MM_LOGIN_LOCK_MINUTES` | 15 | premier blocage, doublé à chaque série |
| `MM_LOGIN_LOCK_MAX_MINUTES` | 1440 | blocage maximal |
| `MM_LOGIN_IP_MAX_FAILURES` | 20 | échecs avant blocage d'une adresse IP |
| `MM_LOGIN_IP_WINDOW_MINUTES` | 15 | fenêtre de comptage par adresse |
| `MM_LOGIN_IP_LOCK_MINUTES` | 30 | durée du blocage d'une adresse |
| `MM_API_RATE_PER_MINUTE` | 600 | requêtes par minute et par adresse |
| `MM_MAX_BODY_BYTES` | 2097152 | taille maximale d'une requête ordinaire |
| `MM_SESSION_IDLE_MINUTES` | 60 | inactivité avant fermeture de session |
| `MM_SESSION_TTL_HOURS` | 10 | durée maximale d'une session |
| `MM_MAX_SESSIONS_PER_USER` | 5 | sessions ouvertes par compte |

## Certificat HTTPS

Tout se passe dans l'onglet Serveur et reste réservé aux administrateurs. Chaque action est inscrite au journal d'audit et apparaît dans la carte Sécurité.

### Importer

Deux formats au choix :

- **PEM ou DER** : le certificat, sa clé et, si l'autorité en fournit, les certificats intermédiaires. Les fichiers `.cer` binaires sont convertis automatiquement. Une clé chiffrée (`ENCRYPTED PRIVATE KEY`) est acceptée si l'on donne son mot de passe.
- **PKCS#12** (`.pfx` ou `.p12`) : un seul fichier contenant le certificat, la clé et la chaîne, avec son mot de passe. C'est le format que produisent Windows et la plupart des autorités internes.

Avant d'installer quoi que ce soit, l'API vérifie que la clé correspond au certificat, que le certificat couvre le nom du serveur, qu'il est en cours de validité, que ce n'est pas un certificat d'autorité, et que la clé est assez solide (RSA 2048 bits au moins, ou ECDSA). La chaîne est remise dans l'ordre quel que soit l'ordre fourni, chaque signature est contrôlée, et un certificat qui n'a rien à faire dans la chaîne est signalé. Le service root refait ses propres contrôles, installe le tout, valide la configuration du proxy et revient au certificat précédent si quelque chose ne va pas.

### Exporter

La partie publique s'exporte en PEM : le certificat seul, la chaîne, ou les deux ensemble. Pratique pour la poser sur un équilibreur de charge, un reverse proxy en amont ou dans le magasin de confiance des postes.

La clé privée ne sort que sous conditions :

1. l'administrateur ressaisit son mot de passe, et son code TOTP s'il l'a activé ;
2. il choisit un mot de passe d'au moins 12 caractères pour le fichier ;
3. il coche la case qui rappelle que ce fichier se protège comme un mot de passe.

Le service root fabrique alors un fichier PFX chiffré en AES-256 (PBKDF2, 600 000 itérations). L'API ne lit jamais la clé en clair : elle ne fait que transmettre le fichier chiffré. Ce fichier se télécharge une seule fois, par l'administrateur qui l'a demandé, dans les 5 minutes ; il est ensuite effacé du serveur.

Seule la clé d'un certificat importé s'exporte. Le certificat interne généré par le serveur n'a pas vocation à être réutilisé ailleurs.

Pour convertir le PFX exporté en PEM sur un autre serveur :

```
openssl pkcs12 -in serveur.pfx -nokeys -out certificat-et-chaine.pem
openssl pkcs12 -in serveur.pfx -nocerts -noenc -out cle.pem
chmod 600 cle.pem
```
