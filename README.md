<p align="center">
  <img src="docs/captures/banniere.svg" alt="Mind Mapper : préparer, piloter et clôturer vos interventions d'infrastructure" width="100%">
</p>

<p align="center">
  <a href="https://github.com/oolphin/mind-mapper/actions/workflows/ci.yml"><img src="https://github.com/oolphin/mind-mapper/actions/workflows/ci.yml/badge.svg" alt="CI"></a>
  <img src="https://img.shields.io/badge/version-0.1-ff2e7e" alt="Version 0.1">
  <img src="https://img.shields.io/badge/Python-3.12%2B-3776AB?logo=python&logoColor=white" alt="Python 3.12+">
  <img src="https://img.shields.io/badge/FastAPI-009688?logo=fastapi&logoColor=white" alt="FastAPI">
  <img src="https://img.shields.io/badge/React-TypeScript-61DAFB?logo=react&logoColor=black" alt="React et TypeScript">
  <img src="https://img.shields.io/badge/PostgreSQL-4169E1?logo=postgresql&logoColor=white" alt="PostgreSQL">
  <img src="https://img.shields.io/badge/installation-native%2C%20sans%20Docker-0d3346" alt="Installation native, sans Docker">
  <img src="https://img.shields.io/badge/licence-AGPL--3.0-blue" alt="Licence AGPL-3.0">
  <img src="https://img.shields.io/badge/interface-fran%C3%A7ais%20%7C%20English-0055A4" alt="Interface en français et en anglais">
</p>

<p align="center"><b>Français</b> · <a href="README.en.md">English</a></p>

<p align="center">
  <a href="#ce-que-ça-change">Ce que ça change</a> ·
  <a href="#en-images">En images</a> ·
  <a href="#essayer-en-cinq-minutes">Essayer</a> ·
  <a href="#installer-sur-un-serveur">Installer</a> ·
  <a href="docs/GUIDE.md">Guide</a> ·
  <a href="#participer">Participer</a>
</p>

---

Une migration de datacenter, ça se prépare souvent dans un Excel, des mails et trois réunions. La nuit de la bascule, plus personne ne sait quelle check-list est la bonne, qui s'occupe du firewall, ni si la nouvelle IP du serveur ERP a été vérifiée.

**Mind Mapper met toute l'intervention sur une seule carte.** Les phases, les tâches, qui fait quoi, ce qui attend quoi, les contrôles à cocher et le plan d'adressage. L'équipe voit la même chose au même moment, et le rapport se fait presque tout seul.

<p align="center">
  <picture><source media="(prefers-color-scheme: dark)" srcset="docs/captures/sombre/carte-animee.gif"><img src="docs/captures/clair/carte-animee.gif" alt="On glisse une personne sur une tâche, on déplace une tuile, on ouvre la tâche et on coche un point de contrôle" width="100%"></picture>
</p>

Pensé pour les intégrateurs, les équipes infra et réseau, les DSI et les prestataires qui enchaînent :

- migrations complètes de société ou de SI (fusion, rachat, changement de système) ;
- déménagements de site ou de datacenter ;
- migrations de serveurs, de switchs, de routeurs, de firewalls ;
- déploiements wifi, renouvellements de postes, segmentation réseau, re-IP.

## Ce que ça change

| | |
|---|---|
| 🗺️ **Une carte qui se manipule** | Phases, jalons et tâches en mind map. On glisse une tuile sur une autre pour la rattacher, on tire un trait pour dire « celle-ci d'abord ». Une tâche qui attend une étape pas finie le signale toute seule. Une phase déplacée emporte ses sous-tâches, qui suivent en ondulant (Alt pour ne bouger qu'elle). |
| ↶ **Droit à l'erreur** | Ctrl+Z et Ctrl+Y sur toute la carte : tuile supprimée, intitulé écrasé, rattachement raté, check-list. Une tâche supprimée revient avec ses sous-tâches et ses personnes. Les interventions supprimées passent par une corbeille, restaurable 30 jours (délai réglable). L'annulation n'écrase jamais le travail d'un collègue. |
| ✅ **Des check-lists qui servent sur le terrain** | Points bloquants, modèles réutilisables (switch, serveur, re-IP, bascule, recette), liste collée depuis Excel ou un fichier texte, cases à cocher directement sur la tuile de la carte, avancement qui remonte jusqu'à la phase. Les techniciens cochent, le chef de projet voit. |
| 📊 **L'avancement d'un coup d'œil** | Un anneau coloré sur chaque tuile, calculé à partir des sous-tâches et des check-lists, à tous les niveaux, avec un poids réglable par tâche. L'avancement de toute l'intervention en tête de carte, et la liste de ce qui reste à faire pour chaque personne, qu'on peut mettre en avant sur la carte. |
| ⚡ **Des cases qui se cochent seules** | Après un re-IP, un ping, un port TCP, une page web ou un enregistrement DNS vérifie le point de check-list et le coche au vert. Les tests partent du serveur, limités aux réseaux du plan d'adressage, et sont tous inscrits au journal. |
| ⌨️ **Ctrl+K pour aller vite** | Une palette de commandes retrouve une tâche, un onglet ou une intervention en quelques lettres. Et quand une phase atteint 100 %, la carte le fête discrètement. |
| 🕒 **Chronologie et retour arrière** | Un Gantt calculé à partir des dépendances de la carte : durées, fenêtre d'intervention, chemin critique en rouge, tâches en retard sur leur échéance. Chaque tâche a son étape de retour arrière, et le point de non-retour se voit sur la carte comme dans le Gantt. Le plan de retour arrière se lit dans l'ordre où il faut le dérouler, avec l'heure limite pour décider. |
| 🗂️ **Carte, arbre, liste, tableau, calendrier ou charge** | Le même plan se lit en mind map, en arbre à colonnes (n°, priorité, %, prévu, écoulé, échéance) avec des filtres qui se combinent, en liste par phase, en tableau par statut (on glisse une carte pour la faire avancer, avec une limite de tâches par colonne et des couloirs par personne ou par phase) en calendrier, où l'on glisse une tâche sur un autre jour, ou en charge de travail : une matrice tâches × personnes qui repère les doubles réservations, avec le pourcentage de charge de chacun en histogramme. On range les tâches à sa guise dans l'arbre, la liste, la charge et la chronologie, par glisser-déposer ou avec les flèches (monter, descendre, changer de niveau), et la carte suit. Rien n'est recopié d'une vue à l'autre, et Ctrl+Z marche partout. L'onglet « Mes tâches » réunit ce qui vous est confié dans toutes vos interventions, rangé par date. |
| 🏠 **Un accueil qui dit par quoi commencer** | À la connexion : vos tâches à venir, en retard et terminées, vos interventions récentes, la charge de l'équipe, les prochaines fenêtres et un bloc-notes. Chacun affiche, range et élargit ses widgets comme il veut. |
| 🧭 **Le diagramme qu'il vous faut** | Gantt détaillé, par phase, par personne, des jalons et prévu / réel, roadmap, burndown, burnup, courbe en S et valeur acquise, flux cumulés, histogramme de charge, Pareto, Eisenhower, matrice des risques, parties prenantes (pouvoir / intérêt), SWOT, MoSCoW, circuit des changements ITIL, cycle en V, organigramme des tâches (WBS), arbre, arbre radial, treemap, rayons de soleil, logigramme, couloirs, séquence, diagramme d'états, réseau PERT, graphe des dépendances, frise, Ishikawa, matrice RACI, carte de charge, matrice phases × statuts, anneau, schéma réseau du plan d'adressage et carte des dépendances applicatives. Les registres (risques, parties prenantes, SWOT, changements, applications) se remplissent sous le dessin. Tous dessinés depuis la carte, filtrables, cliquables, exportables en SVG ou PNG. |
| 👥 **Plusieurs personnes par tâche** | On glisse les pastilles des personnes sur les tuiles, une étoile désigne le responsable. Le prestataire câblage peut figurer sur la carte sans avoir de compte. |
| 🌙 **Le mode jour J** | Un écran pour la nuit d'intervention : l'heure, le temps écoulé, la fin de fenêtre et le point de non-retour en grand, l'avancement, la tâche en cours de chacun et la suivante. Un bouton « Bloqué » demande la raison et prévient le chef de projet tout de suite. |
| 🔔 **Prévenu au bon moment** | Une notification quand on vous confie une tâche, quand celle dont vous dépendez est finie, ou quand une tâche bloque. Dans l'application d'office, et par mail, Teams ou webhook si l'administrateur les ouvre. Rien ne sort du serveur sans ça. |
| 🌐 **Un plan d'adressage qui vérifie pour vous** | Ancien et nouveau réseau, VLAN, passerelle. Les doublons, les adresses hors plage, la passerelle prise par un équipement et les réseaux qui se chevauchent sont signalés tout de suite. Import CSV tout ou rien. |
| 📄 **Votre planning Excel devient une carte** | Déposez un Excel, un Word, un PDF ou un CSV : phases, tâches, responsables, dates, check-lists et plan d'adressage sont proposés. Vous relisez, vous corrigez, vous créez. Analyse locale, sans IA ni service extérieur. |
| 🌗 **Clair, sombre ou système** | Chacun choisit son mode d'un clic dans le bandeau, et le mode « système » bascule tout seul le soir. Les contrastes restent lisibles quelle que soit la couleur choisie. |
| 🌍 **En français ou en anglais** | Chacun choisit sa langue dans le bandeau, l'application suit celle du navigateur à la première visite. Messages, dates, modèles fournis : tout suit. Ce que l'équipe saisit reste tel quel. |
| 🎨 **À vos couleurs** | Nom, logo, couleur principale, palette, polices, densité, libellé des états, types d'intervention et cartes de départ se changent dans l'interface, avec un aperçu en direct. |
| 🧾 **Le rapport en un clic** | Un PDF soigné, à vos couleurs, prêt à remettre au client : avancement, écarts relevés tout seuls, check-lists avec qui a coché quoi, plan d'adressage, journal et cadre de validation. En français ou en anglais. |
| 📚 **Une bibliothèque de modèles** | Une intervention réussie devient un modèle en un clic, et la suivante part de là, échéances recalées sur la nouvelle date. Les modèles se partagent entre équipes par fichier. |
| 🔁 **Exporter, réimporter** | Toute une intervention tient dans un fichier JSON versionné, qu'on reprend sur une autre installation. |
| 🏢 **Comptes du domaine par RADIUS** | En option, les équipes se connectent avec leur compte AD via NPS, FreeRADIUS ou privacyIDEA : PAP, CHAP, MS-CHAP v1 et v2, EAP-MD5, EAP-MSCHAPv2, second facteur du serveur et TOTP de l'application, rôle d'administrateur tiré des groupes. Un écran de test montre la réponse et les attributs du serveur. Détails dans [docs/RADIUS.md](docs/RADIUS.md). |
| 🔒 **Sérieux sur la sécurité** | Comptes locaux en argon2id, TOTP, rôles par intervention, journal d'audit en ajout seul, en-têtes stricts, service systemd durci. Administrateur bloqué : accès de secours en root sur le serveur seulement ([docs/ACCES-SECOURS.md](docs/ACCES-SECOURS.md)). Détails dans [SECURITY.md](SECURITY.md). |
| 📦 **Installé en quelques minutes** | Un seul fichier, trois questions, et tout le reste se fait seul : paquets, base, Python, HTTPS, compte administrateur. Debian, Ubuntu, Fedora, RHEL, AlmaLinux, Rocky. Pas de Docker. |

## En images

Toutes les captures viennent du jeu de démonstration fourni avec le code. Les sociétés, les personnes et les adresses sont fictives. Elles suivent le mode de votre GitHub : passez-le en sombre pour voir l'autre version.

<table>
  <tr>
    <td width="50%"><b>Mode clair</b><img src="docs/captures/clair/carte-et-checklist.png" alt="La carte en mode clair"></td>
    <td width="50%"><b>Mode sombre</b><img src="docs/captures/sombre/carte-et-checklist.png" alt="La carte en mode sombre"></td>
  </tr>
</table>

**La carte et le détail d'une tâche.** À gauche, le déménagement d'un datacenter, phase par phase. À droite, la tâche sélectionnée, ses personnes et sa check-list.

<picture><source media="(prefers-color-scheme: dark)" srcset="docs/captures/sombre/carte-et-checklist.png"><img src="docs/captures/clair/carte-et-checklist.png" alt="Mind map d'un déménagement de datacenter, avec le panneau de détail d'une tâche" width="100%"></picture>

**Ce qui reste à faire, par personne.** Chaque tuile porte son anneau d'avancement, l'intervention entière a le sien en tête de carte. La liste « À faire par intervenant » donne les tâches et les points restants de chacun ; ici, la carte ne fait ressortir que les tâches de Camille.

<picture><source media="(prefers-color-scheme: dark)" srcset="docs/captures/sombre/a-faire-par-intervenant.png"><img src="docs/captures/clair/a-faire-par-intervenant.png" alt="Liste de ce qui reste à faire par personne, avec la carte filtrée sur une personne" width="100%"></picture>

**Le statut en un clic, et toute la tâche sous les yeux.** La pastille de couleur d'une tuile ouvre un petit menu pour passer la tâche à « En cours », « Terminé » ou « Bloqué », sans ouvrir le panneau. La flèche en bas de la tuile (ou un double-clic) l'agrandit pour lire tout ce que la ligne du bas coupait : échéance, attentes, retour arrière, chemin critique…

<picture><source media="(prefers-color-scheme: dark)" srcset="docs/captures/sombre/statut-et-tuile-agrandie.png"><img src="docs/captures/clair/statut-et-tuile-agrandie.png" alt="Menu de statut ouvert sur une tuile, et deux tuiles agrandies" width="640"></picture>

**La nuit de bascule en chronologie.** Le chemin critique est entouré de rouge, le trait rouge marque le point de non-retour, le pointillé orange l'heure limite pour décider d'un retour arrière. Les phases se replient sur leur barre de synthèse, le pourcentage suit chaque nom et les personnes s'affichent au bout de leurs barres. En dessous, le plan de retour arrière à dérouler si on renonce.

<picture><source media="(prefers-color-scheme: dark)" srcset="docs/captures/sombre/chronologie.png"><img src="docs/captures/clair/chronologie.png" alt="Chronologie de la nuit de bascule avec chemin critique, point de non-retour et plan de retour arrière" width="100%"></picture>

**Le même plan dans le diagramme de son choix.** Organigramme des tâches, logigramme, couloirs, séquence, PERT, frise, Ishikawa, matrice RACI, carte de charge, schéma réseau… trente-huit types, dont cinq Gantt, burndown, burnup, courbe en S et valeur acquise, flux cumulés, roadmap, Eisenhower, matrice des risques, parties prenantes, SWOT, MoSCoW, circuit ITIL et carte applicative, tous recalculés depuis la carte et exportables en SVG ou PNG.

<picture><source media="(prefers-color-scheme: dark)" srcset="docs/captures/sombre/diagramme-pert.png"><img src="docs/captures/clair/diagramme-pert.png" alt="Réseau PERT de la nuit de bascule, chemin critique en rouge" width="100%"></picture>

**Le même plan en tableau.** Une colonne par statut, un couloir par personne : on glisse une carte d'une colonne à l'autre pour la faire avancer, et la carte suit. La liste par phase, qui se modifie sur place comme un tableur (coche, personnes, échéance, priorité, sous-tâches), le calendrier, l'onglet « Mes tâches » et l'accueil à widgets lisent les mêmes données.

<picture><source media="(prefers-color-scheme: dark)" srcset="docs/captures/sombre/vue-tableau.png"><img src="docs/captures/clair/vue-tableau.png" alt="Tableau des tâches par statut, avec un couloir par personne" width="100%"></picture>

<table>
  <tr>
    <td width="50%">
      <b>L'arbre, rangé comme on veut</b><br>
      Toutes les tâches en arborescence, avec n°, priorité, prévu et écoulé. On glisse une ligne pour la reclasser, ou on la monte, la descend et change son niveau avec les flèches.
      <picture><source media="(prefers-color-scheme: dark)" srcset="docs/captures/sombre/reclasser.png"><img src="docs/captures/clair/reclasser.png" alt="Vue Arbre, une tâche glissée au-dessus d'une autre"></picture>
    </td>
    <td width="50%">
      <b>Qui est pris, et quand</b><br>
      La charge croise tâches et personnes sur la nuit de bascule : les doubles réservations ressortent en rouge, l'histogramme montre qui déborde.
      <picture><source media="(prefers-color-scheme: dark)" srcset="docs/captures/sombre/vue-charge.png"><img src="docs/captures/clair/vue-charge.png" alt="Vue Charge : matrice tâches par personnes et histogramme de charge"></picture>
    </td>
  </tr>
  <tr>
    <td width="50%">
      <b>Un accueil pour commencer la journée</b><br>
      Mes tâches à venir, en retard et terminées, les interventions récentes et l'équipe, en widgets que chacun range à sa façon.
      <picture><source media="(prefers-color-scheme: dark)" srcset="docs/captures/sombre/accueil.png"><img src="docs/captures/clair/accueil.png" alt="Page d'accueil avec ses widgets"></picture>
    </td>
    <td width="50%">
      <b>Administrateur bloqué ? Seulement en root</b><br>
      Mot de passe ou TOTP perdu : <code>sudo mind-mapper-secours</code> sur le serveur remet l'accès, avec un retour possible à chaque question et une trace au journal d'audit.
      <picture><source media="(prefers-color-scheme: dark)" srcset="docs/captures/sombre/acces-secours-terminal.png"><img src="docs/captures/clair/acces-secours-terminal.png" alt="Assistant d'accès de secours dans un terminal root"></picture>
    </td>
  </tr>
</table>

<table>
  <tr>
    <td width="50%">
      <b>Toute l'intervention d'un coup d'œil</b><br>
      Plein écran : l'avancement de chaque phase, les points clés en rose, les dépendances en pointillés.
      <picture><source media="(prefers-color-scheme: dark)" srcset="docs/captures/sombre/carte-plein-ecran.png"><img src="docs/captures/clair/carte-plein-ecran.png" alt="La carte entière en plein écran"></picture>
    </td>
    <td width="50%">
      <b>Le Go / No go, en grand</b><br>
      Les points bloquants ressortent, le responsable est marqué d'une étoile.
      <picture><source media="(prefers-color-scheme: dark)" srcset="docs/captures/sombre/panneau-en-grand.png"><img src="docs/captures/clair/panneau-en-grand.png" alt="Le panneau d'une tâche affiché sur toute la largeur"></picture>
    </td>
  </tr>
  <tr>
    <td width="50%">
      <b>Le plan d'adressage</b><br>
      Quinze équipements, quatre réseaux. Le firewall qui reprend l'adresse de la passerelle est repéré.
      <picture><source media="(prefers-color-scheme: dark)" srcset="docs/captures/sombre/plan-adressage.png"><img src="docs/captures/clair/plan-adressage.png" alt="Plan d'adressage avec contrôle des adresses"></picture>
    </td>
    <td width="50%">
      <b>Un planning Excel devient une intervention</b><br>
      Type détecté, responsables et dates repris, tâches habituelles du type ajoutées si on le souhaite.
      <picture><source media="(prefers-color-scheme: dark)" srcset="docs/captures/sombre/import-document.png"><img src="docs/captures/clair/import-document.png" alt="Aperçu d'une intervention créée à partir d'un fichier Excel"></picture>
    </td>
  </tr>
  <tr>
    <td width="50%">
      <b>Les membres et leur rôle</b><br>
      Chef de projet, technicien ou lecteur, intervention par intervention.
      <picture><source media="(prefers-color-scheme: dark)" srcset="docs/captures/sombre/membres.png"><img src="docs/captures/clair/membres.png" alt="Gestion des membres d'une intervention"></picture>
    </td>
    <td width="50%">
      <b>Personnalisation</b><br>
      Nom, logo, thème clair et sombre, états des tâches, modèles de check-lists, types d'intervention.
      <picture><source media="(prefers-color-scheme: dark)" srcset="docs/captures/sombre/personnalisation.png"><img src="docs/captures/clair/personnalisation.png" alt="Onglet Personnalisation"></picture>
    </td>
  </tr>
</table>

<table>
  <tr>
    <td width="50%">
      <b>Le rapport PDF, à vos couleurs</b><br>
      Avancement, écarts relevés tout seuls, check-lists avec qui a coché quoi, plan d'adressage et journal.
      <img src="docs/captures/clair/rapport-pdf.png" alt="Première page du rapport PDF d'une intervention">
    </td>
    <td width="50%">
      <b>La bibliothèque de modèles</b><br>
      Une intervention réussie devient un modèle ; la suivante part de là.
      <img src="docs/captures/clair/modeles.png" alt="Onglet Modèles">
    </td>
  </tr>
</table>

## Essayer en cinq minutes

Il faut Python 3.12 ou plus et Node 22.

```bash
git clone https://github.com/oolphin/mind-mapper.git && cd mind-mapper

# API, avec le jeu de démonstration des captures
cd api
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
export MM_DATABASE_URL=sqlite+aiosqlite:///./demo.db MM_COOKIE_SECURE=false
python -m scripts.seed_vitrine "choisissez-un-mot-de-passe"
uvicorn app.main:app --reload
```

```bash
# Interface, dans un second terminal
cd web && npm install && npm run dev
```

Ouvrez http://localhost:5173 et connectez-vous avec `camille.durand@demo.fr` et le mot de passe choisi. Vous arrivez sur quatre interventions déjà bien avancées : le déménagement du datacenter de Nantes, la segmentation du siège de Lyon, l'intégration d'une société rachetée et un déploiement wifi.

Pour voir ce que chaque profil peut faire, essayez aussi `karim.benali@demo.fr` (technicien), `sophie.martin@demo.fr` (lecture seule) et `admin@demo.fr` (administrateur).

<details>
<summary>Tests et contrôles</summary>

```bash
cd api && pytest -q && ruff check . && bandit -q -r app
cd web && npm run build
```

La documentation de l'API est sur http://localhost:8000/api/docs, en mode développement uniquement. Le script `scripts.seed_demo` crée un jeu plus réduit, avec les comptes `chef@demo.fr`, `tech@demo.fr`, `lecteur@demo.fr` et `admin@demo.fr`.
</details>

## Installer sur un serveur

Pas de prérequis à préparer, pas de Docker, pas de fichier de configuration à écrire. On copie un fichier sur un serveur Linux tout juste installé, on le lance, on répond à trois questions :

```bash
sha256sum -c mind-mapper-install.sh.sha256
sudo bash mind-mapper-install.sh
```

1. le nom DNS par lequel l'équipe joindra le serveur ;
2. le port HTTPS (443 par défaut ; s'il est déjà pris, le script le dit et propose le suivant libre) ;
3. l'identifiant du premier administrateur, `admin@mind-map.local` par défaut, ou le domaine de votre choix.

Un récapitulatif s'affiche, vous confirmez, et le script s'occupe du reste : paquets système, PostgreSQL, Python et son environnement virtuel, API, interface, service systemd durci, reverse proxy HTTPS (Caddy ou nginx), sauvegarde quotidienne, SELinux et firewalld. Quelques minutes plus tard, un résumé donne l'adresse à ouvrir, l'identifiant et un mot de passe provisoire tiré au hasard, affiché une seule fois.

À la première connexion, l'administrateur choisit son mot de passe puis scanne un QR code pour la double authentification. Deux écrans, et il arrive sur l'application, prêt à créer sa première intervention ou à importer son planning Excel.

Le fichier est joint à chaque version sur la page Releases. Relancer le même fichier fait la mise à jour sans rien redemander, avec une sauvegarde de la base avant et un retour automatique en cas d'échec. Pour un déploiement automatisé, tout se passe aussi en options (`--yes`) ou en variables d'environnement.

Mot de passe ou téléphone TOTP de l'administrateur perdu ? Sur le serveur, **en root ou avec sudo** : `sudo mind-mapper-secours`. Un assistant remet l'accès, et rien de tout ça n'est possible depuis le web ([docs/ACCES-SECOURS.md](docs/ACCES-SECOURS.md)).

| Distribution | Proxy par défaut |
|---|---|
| Debian 13, Ubuntu 24.04 | Caddy |
| Fedora 44 et suivantes | Caddy |
| RHEL 9 et 10, AlmaLinux, Rocky Linux | nginx |

Toutes les options, la mise à jour, la désinstallation, le certificat de votre PKI et le changement de port sont détaillés dans **[docs/INSTALLATION.md](docs/INSTALLATION.md)**.

> Mind Mapper contient des plans réseau et des adressages. Gardez-le derrière un VPN ou un proxy d'identité plutôt que de l'exposer directement sur Internet.

## Où on en est

Version 0.1. Ce qui marche aujourd'hui : comptes et droits, mind map dynamique, mode jour J, notifications (application, mail, Teams, webhook), chronologie avec chemin critique et plan de retour arrière, check-lists et modèles, vérifications automatiques, palette de commandes, plusieurs personnes par tâche, plan d'adressage contrôlé, création depuis un document, rapport PDF, bibliothèque de modèles, export et import, personnalisation, interface en français et en anglais, journal d'audit, installation native avec mise à jour et retour arrière automatique.

Ce qui arrive : supervision, livrables, connexion OIDC, lien avec NetBox. Le détail est dans la feuille de route de [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md), et la [maquette](prototype/index.html), qui s'ouvre dans un navigateur sans serveur, montre déjà ces écrans.

## Participer

Mind Mapper est fait par des gens du terrain, pour des gens du terrain. Votre retour compte, même sans écrire une ligne de code.

- **Vous avez trouvé un bug ?** Ouvrez une [issue](https://github.com/oolphin/mind-mapper/issues/new/choose) avec le modèle « Bug ».
- **Il vous manque quelque chose pour votre prochaine migration ?** Le modèle « Idée » est fait pour ça. Racontez l'intervention, on s'occupe de la fonctionnalité.
- **Vous voulez coder ?** Lisez [CONTRIBUTING.md](CONTRIBUTING.md) : installation, conventions et façon de proposer une modification.
- **Une faille de sécurité ?** Pas d'issue publique, écrivez à contact@thetekitpro.fr (voir [SECURITY.md](SECURITY.md)).

Si l'outil vous rend service, une ⭐ sur le dépôt aide d'autres équipes à le trouver.

## Arborescence

```
install.sh  Installation complète en un fichier (et fabrication du fichier autonome)
api/        API FastAPI, modèle SQLAlchemy, migrations Alembic, tests
web/        Interface React + TypeScript + Vite
docs/       Guide, installation, architecture, captures
prototype/  Maquette autonome en un fichier HTML
```

---

## Licence

Mind Mapper est un logiciel libre, publié sous licence [GNU AGPL-3.0](LICENSE). Vous pouvez l'utiliser, l'étudier, le modifier et le redistribuer. Si vous proposez une version modifiée à d'autres personnes, y compris en tant que service accessible par le réseau, vous devez leur donner accès au code source de cette version, sous la même licence.

Pour un usage qui ne convient pas à ces conditions, une licence commerciale peut être discutée : contact@thetekitpro.fr.

---

© 2026 Guy SOW / LAB-INF0. Contact : contact@thetekitpro.fr
