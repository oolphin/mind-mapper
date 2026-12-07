# Mind Mapper

Mind Mapper sert à préparer, piloter et clôturer des projets d'infrastructure, du plus ciblé au plus large : migration complète d'une société ou de son SI (fusion, rachat, changement de système), déménagement ou migration de site, migration de serveurs, remplacement de switchs, routeurs et firewalls, déploiement wifi, renouvellement de postes, re-IP.

À la création, on choisit le type d'intervention. Une carte de départ est proposée (cadrage, préparation, bascule, recette, clôture, avec les tâches courantes du type choisi), que l'équipe adapte ensuite librement.

Chaque intervention est un arbre de phases, de jalons et de tâches, affiché en mind map. Autour de cet arbre, on retrouve les check-lists terrain, l'affectation à une équipe ou à une personne (y compris un intervenant extérieur créé à la volée, sans accès à l'application), le plan d'adressage avec ses contrôles, la mise en supervision, les livrables et le rapport d'après intervention.

La carte se manipule à la souris. On range les tuiles où l'on veut, et leur place est gardée. Glisser une tuile sur une autre la rattache comme sous-tâche, avec tout ce qu'elle contient ; une tâche ne peut pas passer sous l'une de ses propres sous-tâches. Tirer un trait d'une poignée à l'autre propose deux choix : rattacher, ou poser une dépendance (« celle-ci doit être finie avant »). Les dépendances apparaissent en pointillés, et une tâche qui attend une étape non terminée le signale. Un clic sur un lien permet de le retirer. Une tâche peut avoir plusieurs personnes : on glisse autant de pastilles que nécessaire, on retire une personne d'un clic sur la croix, et l'étoile du panneau de détail désigne un responsable si on en veut un. Le bouton Réorganiser remet la disposition automatique. Seuls les chefs de projet (et l'administrateur) peuvent modifier la carte, et chaque rattachement ou dépendance est inscrit au journal d'audit.

Le détail des choix techniques est dans [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md). Une maquette complète, utilisable sans serveur, est dans [prototype/index.html](prototype/index.html) : il suffit de l'ouvrir dans un navigateur.

## Où on en est

Version 0.1 en cours. Ce qui fonctionne déjà :

- connexion par compte local (argon2id, TOTP, verrouillage après échecs), session côté serveur et jeton CSRF ;
- mot de passe provisoire à changer obligatoirement à la première connexion, avec règles de robustesse ;
- gestion des comptes par l'administrateur dans l'interface : création, désactivation, droits, réinitialisation, déverrouillage ;
- chaque utilisateur ne voit que les interventions dont il est membre (les administrateurs les voient toutes) ;
- gestion des membres et de leur rôle par le chef de projet : chef de projet, technicien, lecteur ;
- arbre de travail, check-lists, attribution et verrouillage optimiste ;
- plan d'adressage (re-IP) avec contrôle des doublons, des adresses hors plage, des passerelles et des adresses réseau ou broadcast ;
- journal d'audit ;
- suppression d'une tâche, d'une intervention ou d'un compte, avec confirmation et trace dans le journal d'audit ;
- export et import d'une intervention complète d'une installation à l'autre (fichier JSON versionné) ;
- création d'une intervention à partir d'un document (Excel, CSV, Word, OpenDocument, texte, PDF) : type d'intervention reconnu, carte, check-lists et plan d'adressage proposés, relus avant création ;
- front React avec la mind map (React Flow) et le plan d'adressage.

La suite (supervision, livrables, rapport PDF, OIDC, NetBox) est décrite dans la feuille de route de l'architecture. La maquette montre déjà ces écrans.

## Démarrer en local

Il faut Python 3.12 ou plus et Node 22.

```bash
# API
cd api
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
export MM_DATABASE_URL=sqlite+aiosqlite:///./dev.db MM_COOKIE_SECURE=false
python -m scripts.seed_demo "un-mot-de-passe-de-demo"
uvicorn app.main:app --reload
```

```bash
# Front, dans un second terminal
cd web
npm install
npm run dev
```

Ouvrez http://localhost:5173 et connectez-vous avec `chef@demo.fr`, `tech@demo.fr`, `lecteur@demo.fr` ou `admin@demo.fr` et le mot de passe choisi. Comparez ce que chaque profil peut faire. La documentation de l'API est sur http://localhost:8000/api/docs, en mode développement uniquement.

Tests et contrôles :

```bash
cd api && pytest -q && ruff check . && bandit -q -r app
```

## Installer sur un serveur

L'installation tient dans un seul fichier, `mind-mapper-install.sh`. Il contient le code de l'API, l'interface déjà construite et toutes les configurations. Il n'y a rien d'autre à copier, et le serveur n'a besoin ni de Node.js ni d'un accès au dépôt GitHub privé. Il lui faut seulement un accès aux dépôts de paquets de la distribution et à PyPI.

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

Sans argument, le script pose quatre questions, avec une valeur par défaut pour chacune : le nom DNS du serveur, le port HTTPS (443), le port local de l'API (8000) et l'identifiant du premier administrateur. Tout peut aussi se passer en ligne de commande, pour une installation sans écran :

```bash
sudo bash mind-mapper-install.sh mindmapper.corp.local --port 8443 --api-port 9100 --proxy nginx --admin-email admin@corp.local --yes
```

| Option | Rôle | Défaut |
|---|---|---|
| `--port` | port HTTPS public | 443 |
| `--api-port` | port de l'API, ouvert sur 127.0.0.1 uniquement | 8000 |
| `--proxy` | `caddy` ou `nginx` | caddy, nginx sur RHEL |
| `--admin-email` | identifiant du premier administrateur | `admin@<nom du serveur>` |
| `--yes` | aucune question, valeurs par défaut pour le reste | |
| `--uninstall` | désinstalle proprement, après une dernière sauvegarde de la base (voir plus bas) | |
| `--purge` | avec `--uninstall`, supprime aussi la base et les sauvegardes | |
| `--reset-admin` | avec `--admin-email`, donne un nouveau mot de passe provisoire à cet administrateur | |
| `--version` | affiche la version contenue dans le fichier | |

Le script fait toute la procédure, dans cet ordre :
- les paquets système ;
- PostgreSQL, avec un mot de passe aléatoire ;
- le compte de service `mindmapper` ;
- l'API et son environnement Python, puis les migrations de la base ;
- le premier administrateur ;
- l'interface ;
- le service systemd durci ;
- le reverse proxy HTTPS ;
- la sauvegarde quotidienne ;
- SELinux et firewalld.

Il vérifie que les ports sont libres. Dès que l'administrateur est créé, son mot de passe provisoire s'affiche, puis encore une fois à la fin. L'interface oblige à le remplacer dès la première connexion. Si l'installation s'arrête avant que vous l'ayez noté, relancez-la : tant que l'administrateur ne s'est jamais connecté, chaque passage lui en donne un nouveau. Les autres comptes se créent ensuite dans l'onglet Comptes.

**Mettre à jour ou changer de réglages.** Relancez le fichier d'une version plus récente, en ligne ou hors ligne. Les questions sont reposées avec les réglages actuels proposés par défaut : Entrée pour les garder, ou une nouvelle valeur pour changer le nom DNS ou les ports. Avant toute modification, le script sauvegarde la base (`/var/backups/mind-mapper/avant-mise-a-jour-<date>.dump`, les cinq dernières sont gardées) et met de côté la version en place. Il applique ensuite les migrations, en gardant les comptes, les interventions, la configuration et le certificat, puis vérifie que l'API redémarre. Si une étape échoue, il remet la version précédente et restaure la base depuis la sauvegarde. La CI teste ce parcours à chaque modification : une ancienne version est installée et remplie de données, puis une mise à jour qui échoue est annulée, et une mise à jour réelle conserve tout.

**Désinstaller.** `sudo bash mind-mapper-install.sh --uninstall` commence par une dernière sauvegarde de la base, rangée dans `/root/mind-mapper-derniere-sauvegarde-<date>.dump`. Il retire ensuite les services, la configuration du proxy (le Caddyfile d'origine est rendu), les règles SELinux et firewalld propres à l'application, les fichiers et le compte de service. Par défaut, la base, les sauvegardes et `/etc/mind-mapper/api.env` sont gardés : une réinstallation repart avec les mêmes données. Avec `--purge`, ou en répondant oui à la question, ils sont supprimés aussi, mais la dernière sauvegarde reste dans `/root`. PostgreSQL, Caddy ou nginx restent installés, puisque d'autres services peuvent s'en servir.

Distributions prises en charge :

| Distribution | Paquets | Reverse proxy par défaut | Particularités gérées |
|---|---|---|---|
| Debian 13, Ubuntu 24.04 | apt | Caddy | aucune |
| Fedora 44 et suivantes | dnf | Caddy | initialisation PostgreSQL, SELinux, firewalld |
| RHEL 9 et 10, AlmaLinux, Rocky Linux | dnf | nginx | PostgreSQL 16 et Python 3.12 via AppStream sur la 9, authentification scram, SELinux, firewalld, certificat provisoire |

Chaque modification du dépôt fabrique le fichier, puis l'installe seul, deux fois de suite, sur des machines vierges : Debian 13, Ubuntu 24.04, Fedora 44 et la dernière Fedora, AlmaLinux 9 et AlmaLinux 10, avec et sans port personnalisé. Un test lance aussi `install.sh` directement depuis un clone, sans rien construire avant. La CI teste AlmaLinux parce que RHEL demande une souscription ; les paquets sont les mêmes.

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

**Check-lists.** Dans le panneau d'une tâche, on ajoute des éléments, on les coche, on les renomme (double-clic ou crayon), on les monte ou descend, on les marque bloquants (« ! ») et on les supprime. Le menu « Partir d'un modèle » ajoute d'un coup les éléments d'un modèle, sans doublon. Cinq modèles sont fournis (switch, serveur, re-IP, bascule d'une zone, recette) et se modifient dans Personnalisation. L'avancement (par exemple 3/7) s'affiche sur la tuile et remonte vers la phase. Les techniciens cochent ; ajouter ou modifier des éléments est réservé aux chefs de projet.

**Plan d'adressage.** On crée d'abord les plans : un nom, l'ancien réseau s'il existe (laissez-le vide pour un VLAN créé de toutes pièces, en segmentation par exemple), le nouveau réseau, les VLAN et la passerelle. Une saisie fausse est expliquée (« 10.20.10.5/24 n'est pas l'adresse du réseau, vouliez-vous dire 10.20.10.0/24 ? »), et les plans qui se chevauchent sont signalés. On ajoute ensuite les équipements un par un, ou par import CSV (`equipement;type;plan;ancienne_ip;nouvelle_ip`, un modèle est téléchargeable). L'import est tout ou rien : si une ligne pose problème, rien n'est enregistré et chaque erreur est indiquée avec son numéro de ligne. Plans et équipements se modifient et se suppriment depuis le même écran.

**Agrandir la carte ou le panneau.** La poignée entre la carte et le panneau de détail se tire à la souris pour élargir le panneau (double-clic pour revenir à la largeur d'origine, flèches gauche et droite au clavier). Au-dessus de la carte, « Carte seule » masque le panneau, « Panneau en grand » affiche le détail et la check-list sur toute la largeur, et « Plein écran » utilise toute la fenêtre (Échap pour en sortir). Le navigateur retient la largeur et la vue choisies.

**Exporter et importer une intervention.** Le bouton « Exporter », en haut à droite, télécharge toute l'intervention dans un fichier JSON : la carte avec la position des tuiles et les dépendances, les check-lists, les personnes affectées, les membres et leur rôle, les plans d'adressage et les équipements, les livrables, les incidents et le rapport. Il est réservé aux chefs de projet et à l'administrateur. Pour reprendre ce fichier sur une autre installation, ouvrez « Nouvelle intervention », puis « Importer une intervention ». Le fichier est d'abord vérifié et un résumé s'affiche avant toute création. L'import crée toujours une nouvelle intervention, il n'écrase rien. Si le code existe déjà, un suffixe est proposé (NET-02-2), et vous pouvez le changer. Vous devenez chef de projet de la copie. Les personnes sont retrouvées par leur adresse, ou par leur nom pour les intervenants sans adresse. Les comptes retrouvés gardent leur rôle. Les personnes inconnues sont créées comme intervenants, sans accès, et l'administrateur peut leur en ouvrir un. Les mots de passe, sessions, fichiers déposés et réglages du serveur ne partent jamais dans l'export.

Le fichier porte un numéro de format (`"format": "mind-mapper-projet", "version": 1`). Une installation plus récente sait toujours lire les fichiers des versions précédentes. Une installation plus ancienne refuse un fichier plus récent et demande de la mettre à jour. La limite est de 20 Mo par fichier.

**Créer une intervention depuis un document.** Dans « Nouvelle intervention », la rubrique « Créer une intervention depuis un document » accepte un classeur Excel (.xlsx), un CSV, un document Word (.docx), un fichier OpenDocument (.odt, .ods), du texte ou du Markdown, et un PDF qui contient du texte. Un PDF scanné n'est pas lu, il faudrait d'abord le passer en OCR. Tout se passe sur le serveur, sans service extérieur, donc aussi sur une installation hors ligne. Rien n'est créé tant que vous n'avez pas validé.

Ce que l'analyse en tire :

- les titres deviennent des phases (premier niveau) puis des tâches, les listes à puces ou numérotées des tâches et sous-tâches ; un titre unique en tête de document devient l'intitulé de l'intervention ;
- les cases à cocher (`[ ]`, `[x]`, ☐, ☑, ou les cases de Word) et tout ce qui est rangé sous un titre « Check-list », « Contrôles », « Vérifications », « Points de contrôle », « Recette » ou « Prérequis » deviennent la check-list de la tâche au-dessus ;
- « (!) », « critique », « bloquant », « impératif » ou « go/no go » marquent un point clé ; « jalon » ou « go/no go » font un jalon ; « Responsable : Paul Martin » ou « @Julie » affectent une personne ; une date (15/01/2027) devient l'échéance ;
- un tableau est reconnu à ses en-têtes. Avec Tâche ou Action, c'est une liste de tâches : la colonne Phase (ou Lot, Étape) les regroupe, une case vide reprend la phase de la ligne du dessus, et les colonnes Responsable, Date, Statut, Critique, Contrôles (points séparés par des points-virgules), N° et Dépend de sont reprises. Un N° de la forme 1.2.3, ou une colonne Niveau comme dans un export MS Project, donne la hiérarchie. Avec Équipement et Ancienne IP / Nouvelle IP, c'est un plan d'adressage : les équipements, leur type et les réseaux cibles sont créés dans l'onglet Plan d'adressage, et une tâche « Bascule du plan d'adressage importé » est ajoutée avec un point de check-list par réseau. Avec Réseau, VLAN et Passerelle mais sans équipement, c'est une liste de réseaux ;
- le type d'intervention est déduit du vocabulaire (VLAN, firewall, déménagement, messagerie, rachat, P2V, SSID…) et des tableaux trouvés. Le classement s'affiche, et vous pouvez choisir un autre type. Un type créé dans Personnalisation est reconnu aux mots de son libellé.

La carte de départ du type peut compléter le document : les phases et tâches habituelles qui manquent sont ajoutées, marquées « modèle » dans l'aperçu, sans doublon de ce que le document dit déjà. C'est coché d'office quand le document décrit peu de tâches (moins de 15), et décoché sinon.

L'aperçu montre la carte proposée : décochez ce qui ne doit pas être créé (une phase décochée emporte ses tâches), corrigez un intitulé, marquez ou retirez un point clé, changez l'intitulé et le code. Changer de type ou la case de complément relit le document, les corrections déjà faites sont alors perdues. Le bouton « Créer l'intervention » passe ensuite par le même import que les fichiers d'export : vous devenez chef de projet, les personnes citées sont retrouvées par leur adresse ou leur nom, sinon créées comme intervenants sans accès. Tout reste modifiable dans la mind map. La limite est de 20 Mo par fichier.

**Supprimer une intervention.** Le bouton « Supprimer l'intervention », en haut à droite, est visible des chefs de projet et de l'administrateur. Il demande de retaper le code de l'intervention.

**Personnalisation.** L'onglet **Personnalisation** (administrateur) permet de changer le nom de l'application et son logo, le thème (voir plus bas), le nom et la couleur des quatre états de tâche, et la liste des types d'intervention avec leur carte de départ. Une carte de départ s'écrit en texte simple : une phase par ligne, ses tâches dessous précédées d'un tiret, une étoile en fin de ligne pour un point clé. Chaque rubrique peut revenir aux réglages d'origine. Les interventions existantes ne sont pas touchées quand on modifie ou supprime un type. Un type ajouté par une nouvelle version (comme « Segmentation réseau ») apparaît aussi dans une liste déjà personnalisée.

**Apparence, modes clair et sombre.** Chacun choisit son mode dans le bandeau, avec les trois petits boutons soleil, lune et écran : clair, sombre, ou « système » qui suit le réglage de l'ordinateur et bascule avec lui le soir. Le changement est immédiat, et le choix suit le compte d'un poste à l'autre. Dans **Personnalisation > Thème et apparence**, l'administrateur fixe le mode par défaut (et peut imposer le même à tout le monde), la couleur principale, la palette (Glacier, Ardoise, Forêt, Sable, Minuit, Contraste élevé, ou des couleurs retouchées une à une pour chaque mode), les arrondis, la densité (compacte, confortable, aérée), les polices du texte et des titres, et les animations. Deux miniatures, claire et sombre, montrent le résultat à chaque réglage ; on peut aussi appliquer l'aperçu à toute l'application avant d'enregistrer. Les contrastes sont vérifiés au fil de l'eau : si une couleur choisie se lit mal en texte, l'application en prend une nuance plus foncée (ou plus claire en sombre) pour rester au niveau AA. Les animations restent discrètes et s'arrêtent d'elles-mêmes pour qui a demandé à les réduire dans son système. Les polices sont livrées avec l'application, rien n'est chargé depuis Internet. Une installation mise à jour garde sa couleur principale d'avant.

**Port HTTPS.** Le port choisi à l'installation se change aussi dans l'onglet **Serveur** : 443, ou un port entre 1024 et 65535. Le même service système vérifie que le port est libre, réécrit la configuration du proxy, déclare le port à SELinux et l'ouvre dans firewalld si besoin, recharge le proxy et contrôle que l'application répond bien sur la nouvelle adresse. Ce n'est qu'ensuite qu'il referme l'ancien port. Au moindre problème, il remet la configuration précédente et l'ancien port continue de servir. Une fois le changement fait, le navigateur est emmené vers la nouvelle adresse. Le port est enregistré dans `api.env`, une mise à jour le garde donc.

Conseil : gardez l'outil derrière un VPN ou un proxy d'identité. Il contient des plans réseau et des adressages, ce n'est pas une application à exposer directement sur Internet.

## Arborescence

```
install.sh  Installation complète en un fichier (et fabrication du fichier autonome)
api/        API FastAPI, modèle SQLAlchemy, migrations Alembic, tests
web/        Front React + TypeScript + Vite
docs/       Architecture et choix techniques
prototype/  Maquette autonome en un fichier HTML
```

## Sécurité

Voir [SECURITY.md](SECURITY.md) pour signaler une faille et pour la liste des protections en place.

---

© 2026 Guy SOW / LAB-INF0. Tous droits réservés. Contact : contact@thetekitpro.fr
