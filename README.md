# Mind Mapper

Mind Mapper sert à préparer, piloter et clôturer des interventions d'infrastructure : migration de serveurs, remplacement de switchs, routeurs et firewalls, déploiement wifi, renouvellement de postes, re-IP d'un site complet.

Chaque intervention est un arbre de phases, de jalons et de tâches, affiché en mind map. Autour de cet arbre, on retrouve les check-lists terrain, l'attribution à une équipe ou à une personne, le plan de re-IP avec ses contrôles, la mise en supervision, les livrables et le rapport d'après intervention.

Le détail des choix techniques est dans [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md). Une maquette complète, utilisable sans serveur, est dans [prototype/index.html](prototype/index.html) : il suffit de l'ouvrir dans un navigateur.

## Où on en est

Version 0.1 en cours. Ce qui fonctionne déjà :

- connexion par compte local (argon2id, TOTP, verrouillage après échecs), session côté serveur et jeton CSRF ;
- mot de passe provisoire à changer obligatoirement à la première connexion, avec règles de robustesse ;
- gestion des comptes par l'administrateur dans l'interface : création, désactivation, droits, réinitialisation, déverrouillage ;
- chaque utilisateur ne voit que les interventions dont il est membre (les administrateurs les voient toutes) ;
- gestion des membres et de leur rôle par le chef de projet : chef de projet, technicien, lecteur ;
- arbre de travail, check-lists, attribution et verrouillage optimiste ;
- plan de re-IP avec contrôle des doublons, des adresses hors plage, des passerelles et des adresses réseau ou broadcast ;
- journal d'audit ;
- front React avec la mind map (React Flow) et le plan de re-IP.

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

## Déployer

L'installation est native, sans conteneur : PostgreSQL sur l'hôte, l'API comme service systemd durci qui n'écoute qu'en local, et Caddy (ou nginx) en frontal HTTPS qui sert aussi le front.

Distributions prises en charge :

| Distribution | Paquets | Reverse proxy par défaut | Particularités gérées par le script |
|---|---|---|---|
| Debian 13, Ubuntu 24.04 | apt | Caddy | aucune |
| Fedora (version courante) | dnf | Caddy | initialisation PostgreSQL, SELinux, firewalld |
| RHEL 9 et 10, AlmaLinux, Rocky Linux | dnf | nginx | flux AppStream PostgreSQL 16 et Python 3.12 sur la 9, initialisation PostgreSQL, authentification scram au lieu d'ident, SELinux, firewalld, certificat autosigné provisoire |

```bash
git clone https://github.com/oolphin/mind-mapper.git && cd mind-mapper
sudo ./deploy/install.sh
```

Sans argument, le script pose quatre questions, avec une valeur par défaut pour chacune : le nom DNS du serveur, le port HTTPS (443), le port local de l'API (8000) et l'adresse du premier administrateur. Tout peut aussi se passer en ligne de commande, par exemple pour une installation sans écran :

```bash
sudo ./deploy/install.sh mindmapper.corp.local --port 8443 --api-port 9100 --proxy nginx --admin-email admin@corp.local --yes
```

| Option | Rôle | Défaut |
|---|---|---|
| `--port` | port HTTPS public | 443 |
| `--api-port` | port de l'API, ouvert sur 127.0.0.1 uniquement | 8000 |
| `--proxy` | `caddy` ou `nginx` | caddy, nginx sur RHEL |
| `--admin-email` | identifiant du premier administrateur | `admin@<nom du serveur>` |
| `--yes` | aucune question, valeurs par défaut pour le reste | |

Le script vérifie que les ports sont libres. Si le port HTTPS n'est pas 443, il l'ajoute aussi à SELinux et à firewalld. Les ports et le reverse proxy choisis sont enregistrés dans `/etc/mind-mapper/api.env`, et une mise à jour les reprend sans qu'on ait à les repréciser. Si l'on change de reverse proxy, l'ancien est arrêté.

À la fin, le script affiche une seule fois le mot de passe provisoire du premier administrateur. À la première connexion, l'interface oblige à le remplacer. Les autres comptes se créent ensuite dans l'onglet Comptes, et chacun reçoit lui aussi un mot de passe provisoire à changer.

Si la distribution fournit un Node.js trop ancien pour construire le front, le script télécharge la version LTS officielle sur nodejs.org et vérifie son empreinte SHA-256. Node ne sert qu'à la construction : il n'est pas utilisé en production.

Chaque modification du dépôt déclenche une installation complète, lancée deux fois de suite, sur Debian 13, Ubuntu 24.04, Fedora, AlmaLinux 9 et AlmaLinux 10, avec et sans port personnalisé. La CI vérifie aussi que le mot de passe provisoire impose bien un changement. La CI teste AlmaLinux parce que RHEL demande une souscription ; les paquets sont les mêmes.

Le script installe les paquets, crée le compte de service `mindmapper` et la base avec un mot de passe aléatoire. Il écrit la configuration dans `/etc/mind-mapper/api.env`, applique les migrations, construit le front et active les services. On peut le relancer pour une mise à jour : il ne touche ni à la base ni aux comptes.

Ce qui est en place après l'installation :

| Élément | Emplacement |
|---|---|
| Code et environnement Python | `/opt/mind-mapper` |
| Configuration | `/etc/mind-mapper/api.env` (droits 640) |
| Service API | `mind-mapper-api.service`, sur 127.0.0.1 et le port choisi |
| Sauvegarde | `mind-mapper-backup.timer`, chaque nuit vers `/var/backups/mind-mapper`, 14 jours gardés |
| Reverse proxy | `/etc/caddy/Caddyfile`, ou `/etc/nginx/conf.d/mind-mapper.conf` avec nginx |
| Journal d'audit | table en ajout seul, droits posés par `deploy/postgresql/02-audit.sql` |

Avec Caddy, le certificat vient de `tls internal`, ce qui convient à un réseau interne. Avec nginx, un certificat autosigné provisoire est créé dans `/etc/ssl/mind-mapper/`. Dans les deux cas, remplacez-le par un certificat de votre PKI, ou utilisez le TLS automatique si le serveur est joignable publiquement.

Conseil : gardez l'outil derrière un VPN ou un proxy d'identité. Il contient des plans réseau et des adressages, ce n'est pas une application à exposer directement sur Internet.

## Arborescence

```
api/        API FastAPI, modèle SQLAlchemy, migrations Alembic, tests
web/        Front React + TypeScript + Vite
deploy/     Script d'installation, services systemd, Caddy, nginx, PostgreSQL
docs/       Architecture et choix techniques
prototype/  Maquette autonome en un fichier HTML
```

## Sécurité

Voir [SECURITY.md](SECURITY.md) pour signaler une faille et pour la liste des protections en place.

---

© 2026 Guy SOW / LAB-INF0. Tous droits réservés. Contact : contact@thetekitpro.fr
