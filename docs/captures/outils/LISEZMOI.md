# Refaire les captures du README

Les images de `docs/captures/clair/` et `docs/captures/sombre/` viennent toutes du même jeu de démonstration. Quand l'interface change, on les refait en quelques minutes, sans retoucher quoi que ce soit à la main.

Toutes les données sont fictives : sociétés, personnes, adresses IP.

## 1. Lancer l'application avec le jeu de démonstration

```bash
cd api
source .venv/bin/activate
export MM_DATABASE_URL=sqlite+aiosqlite:///./vitrine.db MM_COOKIE_SECURE=false
rm -f vitrine.db
python -m scripts.seed_vitrine "Demo-Vitrine-2027!"
PYTHONPATH=. python ../docs/captures/outils/secours-demo.py
uvicorn app.main:app --port 8000
```

`secours-demo.py` passe une fois l'accès de secours sur `admin@demo.fr`, pour que la capture du journal de sécurité montre la ligne correspondante. Le mot de passe de la démo ne change pas.

Si vous recréez la base alors que l'API tourne, redémarrez aussi `uvicorn` : il garderait sinon l'ancien fichier ouvert, et plus personne ne pourrait se connecter.

Dans un second terminal :

```bash
cd web && npm run dev
```

Le mot de passe `Demo-Vitrine-2027!` est celui qu'attend le script de capture. Le script ouvre le navigateur en `fr-FR` : l'interface, qui suit la langue du navigateur à la première visite, s'affiche donc en français, comme les libellés qu'il cherche. Pour se promener dans la démo à la main, connectez-vous avec `camille.durand@demo.fr` (cheffe de projet) ou `admin@demo.fr` (administrateur).

## 2. Prendre les captures

Il faut Playwright et Chromium, à installer une fois, en dehors du dépôt :

```bash
mkdir -p ~/outils-captures && cd ~/outils-captures
npm init -y && npm install playwright && npx playwright install chromium
```

Puis, depuis la racine du dépôt :

```bash
api/.venv/bin/python docs/captures/outils/planning-exemple.py
for mode in clair sombre; do
  NODE_PATH=~/outils-captures/node_modules LANG=fr_FR.UTF-8 node docs/captures/outils/faire-captures.js stills $mode
done
```

Le navigateur est réglé en clair ou en sombre, et l'application, laissée en mode « système », suit ce réglage.

Le premier argument choisit une partie : `stills` (écrans de l'application, dont l'arbre en cours de reclassement, la chronologie repliée et le journal de sécurité), `checklists` (check-lists dépliées dans l'arbre, la liste, le tableau et Mes tâches ; colle au passage un tableau de VM sur « Migration des VM »), `diagrammes`, `exports` (menu Exporter dans l'arbre filtré, et téléchargement d'un classeur pour vérifier), `recette` (vue Recette et panneau d'une tâche validée avec réserves), `changements` (onglet Changements avec la RFC-001 approuvée dépliée, la RFC-002 qui attend l'avis de Camille, puis le calendrier de mars 2027 ; l'horloge du navigateur est placée au 8 mars 2027), `livrables` (le DAT ouvert, texte et aperçu côte à côte ; même horloge), `couleurs` (couleurs de repérage posées sur les phases et une tâche, fenêtre de choix, carte, arbre et tableau ; les couleurs sont retirées à la fin), `personnalisation-couleurs` (couleurs de l'organisation collées en hex, RGB et HSL, jeu adapté au daltonisme, palette de thème perso, fenêtre de choix d'une tâche ; tout est remis d'origine à la fin), `themes-export` (rubrique Thèmes des fichiers exportés sur « Océan », et menu Exporter avec « Mes couleurs » ajustées ; rien n'est enregistré), `modeles-powerpoint` (importe le modèle fictif « Ardent Réseaux », le règle par défaut, capture la rubrique Modèles PowerPoint de la société et le menu Exporter, puis le supprime ; le modèle est lu dans `/tmp/ardent-reseaux.potx` ou dans la variable `MODELE`, fabriquez-le d'abord avec `cd api && PYTHONPATH=. .venv/bin/python ../docs/captures/outils/modele-societe.py /tmp/ardent-reseaux.potx`), `couts` (active les modules Coûts et Portefeuille, règle des taux, un budget et quelques dépenses sur la démo, capture la rubrique, l'onglet Coûts, le panneau d'une tâche, le portefeuille et la barre d'onglets, puis remet tout d'origine), `collaboration` (commentaires d'une tâche avec une mention en cours de saisie, rapports planifiés avec l'aperçu du point hebdo et son réglage, abonnement d'agenda tout juste créé puis révoqué), `dessin` (crée une intervention vide au code neuf, y dessine le plan de `dessin-exemple.json` au crayon, capture l'aperçu puis la carte mise au propre, et envoie l'intervention à la corbeille), `journaux` (quelques connexions ratées sur deux identifiants, puis l'onglet Journaux sur les connexions et sur la sécurité avec une ligne dépliée, la rubrique syslog réglée en TLS sans être enregistrée, et les règles de verrouillage avec les comptes verrouillés ; les blocages sont levés à la fin), `secours` (l'assistant `mind-mapper-secours` dans un terminal, mis en page à partir de son vrai texte) ou `gif`. Sans argument, tout est refait. `stills` modifie un peu la démo en passant : recréez la base avant le GIF.

`LANG=fr_FR.UTF-8` donne les dates au format français dans les champs de date.

## 3. Le GIF de la carte

Le script modifie la démo pendant l'enregistrement (il affecte une personne, déplace une tuile, coche un point). Recréez la base avant chaque enregistrement, comme à l'étape 1, puis, pour chaque mode (`clair` ou `sombre`) :

```bash
mode=sombre
NODE_PATH=~/outils-captures/node_modules LANG=fr_FR.UTF-8 node docs/captures/outils/faire-captures.js gif $mode
video=$(ls -t /tmp/mind-mapper-video-$mode/*.webm | head -1)
ffmpeg -y -ss 2.6 -i "$video" \
  -vf "fps=10,scale=960:-1:flags=lanczos,split[a][b];[a]palettegen=max_colors=80:stats_mode=diff[p];[b][p]paletteuse=dither=bayer:bayer_scale=5:diff_mode=rectangle" \
  docs/captures/$mode/carte-animee.gif
```

Gardez le GIF sous 5 Mo, sinon GitHub l'affiche mal sur mobile.

## Aperçus des exports de pilotage

Les images de `docs/captures/exports/` montrent les fichiers produits (classeur, dossier PDF, présentation, et `themes-presentation.png` : couverture et synthèse dans chacun des thèmes livrés, et `modele-societe.png` : la présentation construite sur le modèle fictif « Ardent Réseaux ») sur l'intervention NTE-DC27, à la date figée des captures. L'aperçu `pv-recette.png` est la première page du procès-verbal (`GET /api/projects/{id}/acceptance.pdf`), convertie par `pdftoppm -r 110`. `dat-livrable.png` montre les deux premières pages du DAT de la démo, téléchargé en PDF depuis l'onglet Livrables (bouton PDF, thème Classique), converties par `pdftoppm -r 80` et posées côte à côte. Elles ne dépendent pas du mode clair ou sombre. Il faut LibreOffice (`soffice`, Calc et Impress) et `pdftoppm` (poppler-utils) :

```bash
cd api
PYTHONPATH=. MM_DATABASE_URL=sqlite+aiosqlite:///./vitrine.db .venv/bin/python ../docs/captures/outils/exports-apercu.py
```
