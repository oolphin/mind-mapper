# Contribuer à Mind Mapper

Merci de votre intérêt. Mind Mapper sert à des équipes qui préparent des nuits de bascule, des déménagements de datacenter et des migrations complètes. Un retour de terrain vaut souvent plus qu'une ligne de code : n'hésitez pas à raconter comment vous travaillez.

## Avant de commencer

Mind Mapper est publié sous licence [GNU AGPL-3.0](LICENSE). En proposant une contribution, vous acceptez :

- qu'elle soit diffusée sous cette même licence ;
- que Guy SOW / LAB-INF0 puisse aussi la proposer sous une licence commerciale, à côté de l'AGPL. C'est ce qui permet de financer le projet sans le fermer.

Vous gardez la paternité de votre travail, et votre nom reste dans l'historique du dépôt. Si ces conditions vous posent question, écrivez à contact@thetekitpro.fr avant d'y passer du temps.

## Signaler un bug ou proposer une idée

Passez par les [modèles d'issues](https://github.com/oolphin/mind-mapper/issues/new/choose) :

- **Bug** : ce que vous avez fait, ce que vous attendiez, ce qui s'est passé, la version (`/opt/mind-mapper/VERSION` sur un serveur) et la distribution.
- **Idée** : décrivez l'intervention que vous menez et ce qui vous manque. Une situation réelle (« on remplace 40 switchs sur 3 sites en une nuit ») aide plus qu'une solution toute faite.

Une faille de sécurité ne doit pas faire l'objet d'une issue publique. Suivez [SECURITY.md](SECURITY.md).

Pas de capture contenant de vraies adresses IP, de vrais noms de machines ou de clients. Floutez, ou reproduisez avec le jeu de démonstration.

## Préparer son poste

Il faut Python 3.12 ou plus et Node 22.

```bash
cd api
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
export MM_DATABASE_URL=sqlite+aiosqlite:///./dev.db MM_COOKIE_SECURE=false
python -m scripts.seed_vitrine "un-mot-de-passe-de-dev"
uvicorn app.main:app --reload
```

```bash
cd web && npm install && npm run dev
```

L'application tourne sur http://localhost:5173. Le jeu de démonstration crée quatre interventions et six comptes, listés en tête de `api/scripts/seed_vitrine.py`.

## Proposer une modification

1. Créez une branche depuis `main`, avec un nom parlant (`carte-zoom-clavier`, `fix-import-csv-bom`).
2. Faites une modification à la fois. Une pull request courte se relit vite et part plus vite.
3. Vérifiez avant d'envoyer :

   ```bash
   cd api && ruff check . && ruff format --check . && pytest -q && bandit -q -r app
   cd web && npm run build
   ```

   La documentation de l'API est sur http://localhost:8000/api/docs, en mode développement uniquement. Le script `scripts.seed_demo` crée un jeu plus réduit que celui des captures, avec les comptes `chef@demo.fr`, `tech@demo.fr`, `lecteur@demo.fr` et `admin@demo.fr`.

4. Ouvrez la pull request en remplissant le modèle. Une capture d'écran est bienvenue dès que l'interface change.

La CI relance tout ça, plus Semgrep, Trivy et l'installation complète sur Debian, Ubuntu, Fedora et AlmaLinux. Une PR n'est fusionnée que si tout est vert.

## Conventions

- **Langue** : le code, les commentaires et la documentation sont en français. Les noms de variables et de fonctions suivent le code existant.
- **Traductions** : l'interface existe en français et en anglais. Dans `web/`, une phrase affichée s'écrit en français dans `t("…")` et sa traduction va dans `web/src/en.ts`, avec les mêmes marques `{nom}` ; `npm run i18n:check` (lancé par la CI) signale celles qui manquent. Côté API, les messages restent écrits en français et leur version anglaise va dans `api/app/i18n.py` : un test échoue si une erreur nouvelle n'y figure pas. Les libellés fournis d'origine (types, cartes de départ, modèles de check-lists) ont leur traduction dans `api/app/kinds.py`.
- **Écriture** : des phrases simples, comme on les dirait à un collègue. Un message d'erreur dit ce qui ne va pas et comment le corriger (« 10.20.10.5/24 n'est pas l'adresse du réseau, vouliez-vous dire 10.20.10.0/24 ? »).
- **Python** : Ruff fait foi pour le style (lignes de 120 caractères). Toute route nouvelle vérifie les droits côté API et passe par le journal d'audit si elle modifie quelque chose.
- **Base de données** : toute évolution du modèle passe par une migration Alembic. Une mise à jour ne doit jamais perdre de données.
- **Format d'export** : si le format JSON change, ajoutez une étape dans `UPGRADES` (`api/app/transfer.py`) pour que les anciens fichiers restent lisibles.
- **Interface** : chaque liste a son bouton d'ajout, de modification et de suppression. Un écran vide sans moyen d'ajouter quelque chose est considéré comme un bug.
- **Hors ligne** : aucune fonctionnalité ne doit dépendre d'un service extérieur pour marcher. Une option qui en utilise un reste facultative.
- **Commits** : un message court au présent, en français, qui dit ce que la modification apporte (« Zoom de la carte au clavier »).

## Documentation

La documentation vit dans le [wiki](https://github.com/oolphin/mind-mapper/wiki). Ses pages sont rangées dans le dossier `wiki/` du dépôt et publiées automatiquement à chaque fusion sur `main` : corrigez-les là, dans la même pull request que le code qu'elles décrivent. Une modification faite directement dans le wiki serait écrasée à la publication suivante.

Les images de démonstration restent dans `docs/captures/`. Elles se refont automatiquement à partir du jeu de démonstration, la marche à suivre est dans [docs/captures/outils/LISEZMOI.md](docs/captures/outils/LISEZMOI.md). Dans le wiki, une image s'affiche avec son adresse complète : `https://raw.githubusercontent.com/oolphin/mind-mapper/main/docs/captures/clair/nom.png`.

## Contact

contact@thetekitpro.fr

© 2026 Guy SOW / LAB-INF0
