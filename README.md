# Mind Mapper

Mind Mapper sert à préparer, piloter et clôturer des interventions d'infrastructure : migration de serveurs, remplacement de switchs, routeurs et firewalls, déploiement wifi, renouvellement de postes, re-IP d'un site complet.

Chaque intervention est un arbre de phases, de jalons et de tâches, affiché en mind map. Autour de cet arbre, on retrouve les check-lists terrain, l'attribution à une équipe ou à une personne, le plan de re-IP avec ses contrôles, la mise en supervision, les livrables et le rapport d'après intervention.

Le détail des choix techniques est dans [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md). Une maquette complète, utilisable sans serveur, est dans [prototype/index.html](prototype/index.html) : il suffit de l'ouvrir dans un navigateur.

## Où on en est

Version 0.1 en cours. Ce qui fonctionne déjà :

- connexion par compte local (argon2id, TOTP, verrouillage après échecs), session côté serveur et jeton CSRF ;
- rôles par intervention : chef de projet, technicien, lecteur ;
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

Ouvrez http://localhost:5173 et connectez-vous avec `chef@demo.fr`, `tech@demo.fr` ou `lecteur@demo.fr` et le mot de passe choisi. Comparez ce que chaque profil peut faire. La documentation de l'API est sur http://localhost:8000/api/docs, en mode développement uniquement.

Tests et contrôles :

```bash
cd api && pytest -q && ruff check . && bandit -q -r app
```

## Déployer

Le dossier `deploy/` contient un Docker Compose : PostgreSQL sur un réseau interne, l'API, le front et un Caddy frontal en HTTPS.

```bash
cd deploy
cp .env.example .env                       # adapter le domaine et l'URL de base
openssl rand -base64 32 > secrets/db_password.txt
# reporter ce mot de passe dans MM_DATABASE_URL du fichier .env
docker compose up -d --build
docker compose exec api alembic revision --autogenerate -m "schéma initial"   # première fois seulement
docker compose exec api alembic upgrade head
docker compose exec api python -m app.cli create-admin admin@votre-domaine.fr "Votre nom"
```

Conseil : gardez l'outil derrière un VPN ou un proxy d'identité. Il contient des plans réseau et des adressages, ce n'est pas une application à exposer directement sur Internet.

## Arborescence

```
api/        API FastAPI, modèle SQLAlchemy, migrations Alembic, tests
web/        Front React + TypeScript + Vite
deploy/     Docker Compose et Caddy
docs/       Architecture et choix techniques
prototype/  Maquette autonome en un fichier HTML
```

## Sécurité

Voir [SECURITY.md](SECURITY.md) pour signaler une faille et pour la liste des protections en place.

---

© 2026 Guy SOW / LAB-INF0. Tous droits réservés. Contact : contact@thetekitpro.fr
