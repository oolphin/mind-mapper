# Installer Mind Mapper sur un serveur

L'installation tient dans un seul fichier, `mind-mapper-install.sh`. Il contient le code de l'API, l'interface déjà construite et toutes les configurations. Il n'y a rien d'autre à copier ni à préparer : un serveur Linux tout juste installé suffit. Le serveur n'a besoin ni de Node.js ni d'un accès au dépôt GitHub, seulement des dépôts de paquets de sa distribution et de PyPI (ou de rien du tout avec le fichier hors ligne).

Compter cinq minutes environ, dont une à répondre aux questions.

**Récupérer le fichier.** Trois façons, au choix, qui font exactement la même installation :

- Le fichier autonome `mind-mapper-install.sh`. Il est joint à chaque version publiée (tag `v*`) sur la page Releases, avec son empreinte SHA-256, et il est disponible dans les artefacts de chaque exécution de la CI. C'est la solution à préférer pour un serveur : il n'a besoin ni de Node.js ni du dépôt.
- Le fichier hors ligne `mind-mapper-install-hors-ligne.sh` (environ 800 Mo), pour un serveur sans accès à Internet. Il contient en plus les paquets système (PostgreSQL, Python, Caddy, nginx et toutes leurs dépendances) et les modules Python de chaque distribution prise en charge. À l'installation, seuls les paquets de la distribution du serveur sont extraits, et le gestionnaire de paquets n'installe que ce qui manque. La CI le fabrique et l'installe dans des conteneurs sans aucun réseau. Les paquets viennent des dépôts officiels de chaque distribution au moment de la fabrication ; leur intégrité est garantie par l'empreinte SHA-256 du fichier.
- Le script `install.sh` d'un clone du dépôt, lancé tel quel avec `sudo bash install.sh`. Il construit l'interface lui-même dans un dossier temporaire. Si le système n'a pas de Node.js assez récent, il télécharge Node 22 depuis nodejs.org, vérifie son empreinte et l'efface à la fin. Il faut donc en plus un accès à nodejs.org et au registre npm.

Pour fabriquer soi-même le fichier autonome depuis le dépôt :

```bash
./install.sh --bundle dist/mind-mapper-install.sh
```

**L'installer.** Copiez le fichier sur le serveur, vérifiez son empreinte, puis lancez-le en root :

```bash
sha256sum -c mind-mapper-install.sh.sha256
sudo bash mind-mapper-install.sh
```

Un assistant pose trois questions. Entrée garde la valeur proposée entre crochets.

1. **Le nom DNS** par lequel les utilisateurs joindront le serveur. Le nom de la machine est proposé. Le certificat HTTPS est fait pour ce nom.
2. **Le port HTTPS.** 443 est proposé, ce qui donne une adresse sans numéro de port. Le script vérifie tout de suite que le port est libre (et, pour 443, que le port 80 l'est aussi, il sert à rediriger vers HTTPS). S'il est pris, il dit par quel programme et propose le premier port libre parmi 8443, 9443, 10443…
3. **Le premier administrateur.** `admin@mind-map.local` est proposé. Pour un autre domaine, tapez simplement `corp.local` : l'identifiant devient `admin@corp.local`. Une adresse complète marche aussi. Le nom affiché vient ensuite (Administrateur par défaut).

Un récapitulatif s'affiche. Répondez non pour corriger une réponse, sinon l'installation démarre et se déroule seule, en sept étapes affichées à l'écran :

1. vérification du serveur : systemd, place disque, horloge (les codes de double authentification dépendent de l'heure exacte) ;
2. paquets système : PostgreSQL, Python, le reverse proxy, Pango et les polices DejaVu (pour le rapport PDF) et les outils nécessaires ;
3. environnement Python : le script cherche un Python 3.12 ou plus capable de créer un environnement virtuel, en le testant réellement. S'il manque le module venv (le paquet `python3.x-venv` sur Debian et Ubuntu), il l'installe, y compris depuis le fichier hors ligne. Un environnement absent, incomplet ou bâti sur une ancienne version de Python est refait ;
4. base de données : initialisation de PostgreSQL si besoin, base et compte dédiés, mot de passe aléatoire ;
5. application : API et dépendances, migrations, premier administrateur, interface ;
6. services : service systemd durci, reverse proxy HTTPS, sauvegarde quotidienne, SELinux et firewalld ;
7. démarrage, puis un contrôle de bout en bout : l'adresse choisie doit répondre en HTTPS.

Les sorties des gestionnaires de paquets ne défilent pas à l'écran : elles vont dans `/var/log/mind-mapper-install.log`. Si une étape échoue, ses dernières lignes s'affichent directement, avec le nom de l'étape.

**Le résumé final** donne l'adresse à ouvrir, l'identifiant et le mot de passe provisoire de l'administrateur. Ce mot de passe est tiré au hasard, il n'est écrit nulle part sur le disque et ne s'affiche qu'à ce moment-là. Le résumé rappelle aussi les étapes suivantes et les commandes utiles (état du service, journaux, mise à jour, désinstallation). Si vous l'avez perdu avant la première connexion, relancez simplement le fichier : tant que l'administrateur ne s'est jamais connecté, chaque passage lui en donne un nouveau.

**La première connexion** se fait en deux écrans, et rien d'autre n'est accessible avant :

1. choisir son mot de passe (12 caractères au moins, trois types de caractères) ;
2. configurer la double authentification : confirmer le nouveau mot de passe, scanner le QR code avec FreeOTP, Aegis, Google Authenticator ou KeePassXC, puis saisir le code affiché.

Ensuite, un code à six chiffres est demandé à chaque connexion de ce compte. Les autres comptes se créent dans l'onglet Comptes.

Le nom choisi doit mener au serveur depuis les postes des utilisateurs : une entrée dans le DNS interne, ou dans le fichier hosts du poste pour un essai. Le résumé rappelle l'adresse IP du serveur. Au départ, le certificat est interne au serveur : le navigateur demande de l'accepter une fois, jusqu'à ce que vous déposiez celui de votre PKI dans l'onglet Serveur (voir plus bas).

**Sans question, pour un déploiement automatisé.** Avec `--yes`, ou quand le script n'est pas lancé depuis un terminal, rien n'est demandé : les valeurs viennent des options, des variables d'environnement ou des valeurs par défaut. Le port HTTPS, s'il n'est pas précisé, est le premier libre parmi 443, 8443, 9443… Un port précisé mais déjà pris arrête l'installation avant toute modification.

```bash
sudo bash mind-mapper-install.sh mindmapper.corp.local --port 8443 --admin-email corp.local --yes
sudo MM_DOMAIN=mindmapper.corp.local MM_PORT=8443 MM_ADMIN_EMAIL=admin@corp.local bash mind-mapper-install.sh --yes
```

| Option | Variable | Rôle | Défaut |
|---|---|---|---|
| *(premier argument)* | `MM_DOMAIN` | nom DNS du serveur | nom de la machine |
| `--port` | `MM_PORT` | port HTTPS public | 443, ou le premier libre |
| `--api-port` | `MM_API_PORT` | port de l'API, ouvert sur 127.0.0.1 uniquement | 8000, ou le suivant libre |
| `--proxy` | `MM_PROXY` | `caddy` ou `nginx` | caddy, nginx sur RHEL |
| `--admin-email` | `MM_ADMIN_EMAIL` | identifiant du premier administrateur ; un domaine seul donne `admin@domaine` | `admin@mind-map.local` |
| `--admin-name` | `MM_ADMIN_NAME` | nom affiché du premier administrateur | Administrateur |
| `--yes` | | aucune question | |
| `--uninstall` | | désinstalle proprement, après une dernière sauvegarde de la base (voir plus bas) | |
| `--purge` | | avec `--uninstall`, supprime aussi la base et les sauvegardes | |
| `--reset-admin` | | avec `--admin-email`, donne un nouveau mot de passe provisoire à cet administrateur | |
| `--version` | | affiche la version contenue dans le fichier | |

Le résumé final s'écrit de la même façon sans terminal : un outil de déploiement peut y relever l'identifiant et le mot de passe provisoire (ligne `Mot de passe : ...`).

**Mettre à jour ou changer de réglages.** Relancez le fichier d'une version plus récente, en ligne ou hors ligne. Le script reconnaît l'installation en place et ne pose aucune question : nom DNS, ports, proxy, comptes et données sont repris tels quels. Pour changer un réglage, passez l'option correspondante (`--port`, ou un nouveau nom en premier argument) ; le port HTTPS se change aussi depuis l'onglet Serveur. Avant toute modification, le script sauvegarde la base (`/var/backups/mind-mapper/avant-mise-a-jour-<date>.dump`, les cinq dernières sont gardées) et met de côté la version en place. Il applique ensuite les migrations, en gardant les comptes, les interventions, la configuration et le certificat, puis vérifie que l'API redémarre. Si une étape échoue, il remet la version précédente et restaure la base depuis la sauvegarde. La CI teste ce parcours à chaque modification : une ancienne version est installée et remplie de données, puis une mise à jour qui échoue est annulée, et une mise à jour réelle conserve tout.

**Désinstaller.** `sudo bash mind-mapper-install.sh --uninstall` commence par une dernière sauvegarde de la base, rangée dans `/root/mind-mapper-derniere-sauvegarde-<date>.dump`. Il retire ensuite les services, la configuration du proxy (le Caddyfile d'origine est rendu), les règles SELinux et firewalld propres à l'application, les fichiers et le compte de service. Par défaut, la base, les sauvegardes et `/etc/mind-mapper/api.env` sont gardés : une réinstallation repart avec les mêmes données. Avec `--purge`, ou en répondant oui à la question, ils sont supprimés aussi, mais la dernière sauvegarde reste dans `/root`. PostgreSQL, Caddy ou nginx restent installés, puisque d'autres services peuvent s'en servir.

Distributions prises en charge :

| Distribution | Paquets | Reverse proxy par défaut | Particularités gérées |
|---|---|---|---|
| Debian 13, Ubuntu 24.04 | apt | Caddy | aucune |
| Fedora 44 et suivantes | dnf | Caddy | initialisation PostgreSQL, SELinux, firewalld |
| RHEL 9 et 10, AlmaLinux, Rocky Linux | dnf | nginx | PostgreSQL 16 et Python 3.12 via AppStream sur la 9, authentification scram, SELinux, firewalld, certificat provisoire |

Chaque modification du dépôt fabrique le fichier, puis l'installe seul, deux fois de suite, sur des machines vierges : Debian 13, Ubuntu 24.04, Fedora 44 et la dernière Fedora, AlmaLinux 9 et AlmaLinux 10, avec et sans port personnalisé. Les tests couvrent aussi l'assistant interactif (réponses tapées dans un vrai terminal), un port 443 déjà occupé par un autre programme, un environnement Python laissé cassé par une tentative précédente, une mise à jour qui doit refaire un environnement abîmé, et la première connexion complète avec la double authentification. Un test lance aussi `install.sh` directement depuis un clone, sans rien construire avant. La CI teste AlmaLinux parce que RHEL demande une souscription ; les paquets sont les mêmes.

Après l'installation :

| Élément | Emplacement |
|---|---|
| Application | `/opt/mind-mapper` (version dans `/opt/mind-mapper/VERSION`) |
| Configuration | `/etc/mind-mapper/api.env` (droits 640) |
| Service API | `mind-mapper-api.service`, sur 127.0.0.1 et le port choisi |
| Sauvegarde | `mind-mapper-backup.timer`, chaque nuit vers `/var/backups/mind-mapper`, 14 jours gardés |
| Reverse proxy | `/etc/caddy/Caddyfile` ou `/etc/nginx/conf.d/mind-mapper.conf` |
| Journal d'audit | table en ajout seul : le compte de l'application ne peut ni modifier ni effacer |

**Certificat HTTPS.** Au départ, Caddy utilise son autorité interne (`tls internal`) et nginx un certificat autosigné provisoire. Pour mettre le certificat de votre PKI, connectez-vous en administrateur et ouvrez l'onglet **Serveur** : déposez le certificat, la clé privée (sans mot de passe) et la chaîne, au format PEM. Avant toute installation, le serveur vérifie que la clé correspond au certificat, que le certificat couvre le nom DNS choisi et qu'il est en cours de validité, et que la chaîne est dans l'ordre. Il recharge ensuite le proxy sans coupure. Si quelque chose échoue, l'ancien certificat reste en place. Un bouton permet de revenir au certificat interne.

L'API n'a aucun droit sur le proxy. Elle dépose le certificat dans `/var/lib/mind-mapper/tls`, et c'est le service système `mind-mapper-tls` (déclenché par `mind-mapper-tls.path`) qui refait ses propres vérifications, puis installe le certificat dans `/etc/ssl/mind-mapper/custom` et recharge Caddy ou nginx.

**Port HTTPS.** Le port choisi à l'installation se change aussi dans l'onglet **Serveur** : 443, ou un port entre 1024 et 65535. Le même service système vérifie que le port est libre, réécrit la configuration du proxy, déclare le port à SELinux et l'ouvre dans firewalld si besoin, recharge le proxy et contrôle que l'application répond bien sur la nouvelle adresse. Ce n'est qu'ensuite qu'il referme l'ancien port. Au moindre problème, il remet la configuration précédente et l'ancien port continue de servir. Une fois le changement fait, le navigateur est emmené vers la nouvelle adresse. Le port est enregistré dans `api.env`, une mise à jour le garde donc.

Conseil : gardez l'outil derrière un VPN ou un proxy d'identité. Il contient des plans réseau et des adressages, ce n'est pas une application à exposer directement sur Internet.

---

© 2026 Guy SOW / LAB-INF0. Contact : contact@thetekitpro.fr
