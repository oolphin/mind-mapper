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
  <a href="https://github.com/oolphin/mind-mapper/wiki/">Documentation</a> ·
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

- 🗺️ **Une carte qui se manipule.** Phases, jalons et tâches en mind map : on glisse, on rattache, on tire une dépendance, Ctrl+Z rattrape tout.
- 🗂️ **Le même plan, sept façons de le lire.** Carte, arbre, liste, tableau, calendrier, charge et chronologie, avec un rangement libre des tâches et un accueil qui dit par quoi commencer.
- ✅ **Des check-lists qui servent sur le terrain.** Collées depuis Excel, cochées sur la carte comme dans l'arbre, la liste, le tableau ou Mes tâches, et même vérifiées toutes seules (ping, port, page web, DNS).
- 🕒 **La nuit de bascule sous contrôle.** Demande de changement approuvée par le CAB, fenêtres de maintenance et périodes de gel, chemin critique, point de non-retour, plan de retour arrière et un écran jour J pour suivre l'heure et l'avancement.
- 🧭 **Trente-huit diagrammes.** PERT, Gantt prévu / réel, burndown, courbe en S, Ishikawa, matrice des risques, SWOT… tous recalculés depuis la carte.
- 📄 **Votre planning Excel devient une carte.** Excel, Word, PDF ou CSV, sans service extérieur, avec un aperçu à corriger avant de créer.
- 🧾 **Le rapport, la recette et le comité en un clic.** Un rapport PDF à vos couleurs pour le client, le DAT, le DEX et la procédure de retour arrière remplis par l'intervention et livrés en PDF ou Word, une recette par tâche, phase ou intervention (réserves comprises) avec son procès-verbal à signer (le client peut le faire depuis son portail en lecture seule), et dans chaque vue un export Excel (tableau croisé dynamique, synthèses, graphiques), PDF ou PowerPoint pour le comité de pilotage, construit si besoin sur le modèle PowerPoint de votre société.
- 💶 **Des projets aussi, si vous voulez.** Coûts (budget, prévu, réel, main-d'œuvre au taux horaire, prévision) et portefeuille de projets avec leur santé, en modules à activer : coupés, ils ne laissent aucune trace.
- 🔒 **Sérieux sur la sécurité.** TOTP imposable, anti force brute, mots de passe divulgués refusés hors ligne, alerte de connexion inhabituelle, RADIUS pour les comptes du domaine, connexion unique OIDC et SAML, journal d'audit en ajout seul, onglet Journaux avec export et envoi syslog/SIEM, verrouillage des comptes réglable, scans CVE chaque semaine, accès de secours réservé à root sur le serveur.
- 📦 **Installé en quelques minutes.** Un seul fichier, trois questions, sans Docker, en français ou en anglais, clair ou sombre.

La liste complète est dans le wiki : **[Fonctionnalités](https://github.com/oolphin/mind-mapper/wiki/Fonctionnalités)**.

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
  <tr>
    <td width="50%">
      <b>Exporter pour le comité</b><br>
      Excel, PDF, PowerPoint ou CSV, avec les filtres et les colonnes de la vue.
      <picture><source media="(prefers-color-scheme: dark)" srcset="docs/captures/sombre/export-menu.png"><img src="docs/captures/clair/export-menu.png" alt="Menu Exporter dans la vue Arbre filtrée"></picture>
    </td>
    <td width="50%">
      <b>Le classeur de pilotage</b><br>
      Indicateurs, synthèses croisées, tableau croisé dynamique, Gantt et charge, qui se recalculent.
      <img src="docs/captures/exports/classeur-synthese.png" alt="Feuille Synthèse du classeur Excel">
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

Les tests, les contrôles et les conventions sont dans [CONTRIBUTING.md](CONTRIBUTING.md).

## Installer sur un serveur

Pas de Docker, pas de fichier de configuration à écrire. On copie un fichier sur un serveur Linux tout juste installé (Debian, Ubuntu, Fedora, RHEL, AlmaLinux, Rocky), on le lance en root et on répond à trois questions :

```bash
sha256sum -c mind-mapper-install.sh.sha256
sudo bash mind-mapper-install.sh
```

Quelques minutes plus tard, un résumé donne l'adresse à ouvrir, l'identifiant et un mot de passe provisoire. Relancer le même fichier fait la mise à jour, avec une sauvegarde avant et un retour automatique en cas d'échec. Le fichier est joint à chaque version sur la page Releases.

Administrateur bloqué (mot de passe ou TOTP perdu) ? Sur le serveur, **en root ou avec sudo** : `sudo mind-mapper-secours`.

Toutes les options sont dans le wiki : **[Installation](https://github.com/oolphin/mind-mapper/wiki/Installation)** et **[Accès de secours](https://github.com/oolphin/mind-mapper/wiki/Accès-de-secours)**.

> Mind Mapper contient des plans réseau et des adressages. Gardez-le derrière un VPN ou un proxy d'identité plutôt qu'exposé directement sur Internet.

## Documentation

Tout le détail est dans le **[wiki](https://github.com/oolphin/mind-mapper/wiki/)** :

| Démarrer | Utiliser | Administrer |
|---|---|---|
| [Installation](https://github.com/oolphin/mind-mapper/wiki/Installation) | [La carte](https://github.com/oolphin/mind-mapper/wiki/La-carte) · [Check-lists](https://github.com/oolphin/mind-mapper/wiki/Check-lists) | [Sécurité](https://github.com/oolphin/mind-mapper/wiki/Sécurité) |
| [Premiers pas](https://github.com/oolphin/mind-mapper/wiki/Premiers-pas) | [Les vues](https://github.com/oolphin/mind-mapper/wiki/Les-vues) · [Diagrammes](https://github.com/oolphin/mind-mapper/wiki/Diagrammes) | [RADIUS](https://github.com/oolphin/mind-mapper/wiki/RADIUS) · [SSO](https://github.com/oolphin/mind-mapper/wiki/SSO) |
| [Fonctionnalités](https://github.com/oolphin/mind-mapper/wiki/Fonctionnalités) | [Chronologie](https://github.com/oolphin/mind-mapper/wiki/Chronologie-et-retour-arrière) · [Jour J](https://github.com/oolphin/mind-mapper/wiki/Jour-J) | [Accès de secours](https://github.com/oolphin/mind-mapper/wiki/Accès-de-secours) |
| [Architecture](https://github.com/oolphin/mind-mapper/wiki/Architecture) | [Rapport et modèles](https://github.com/oolphin/mind-mapper/wiki/Rapport-et-modèles) · [Recette](https://github.com/oolphin/mind-mapper/wiki/Recette) · [Portail client](https://github.com/oolphin/mind-mapper/wiki/Portail-client) · [Changements](https://github.com/oolphin/mind-mapper/wiki/Demandes-de-changement) · [Livrables](https://github.com/oolphin/mind-mapper/wiki/Livrables) · [Exports](https://github.com/oolphin/mind-mapper/wiki/Exports-de-pilotage) | [Comptes](https://github.com/oolphin/mind-mapper/wiki/Comptes-et-personnalisation) |

## Participer

Mind Mapper est fait par des gens du terrain, pour des gens du terrain. Votre retour compte, même sans écrire une ligne de code.

- **Vous avez trouvé un bug ?** Ouvrez une [issue](https://github.com/oolphin/mind-mapper/issues/new/choose) avec le modèle « Bug ».
- **Il vous manque quelque chose pour votre prochaine migration ?** Le modèle « Idée » est fait pour ça. Racontez l'intervention, on s'occupe de la fonctionnalité.
- **Vous voulez coder ?** Lisez [CONTRIBUTING.md](CONTRIBUTING.md) et l'[architecture](https://github.com/oolphin/mind-mapper/wiki/Architecture) : installation, conventions et façon de proposer une modification.
- **Une faille de sécurité ?** Pas d'issue publique, écrivez à contact@thetekitpro.fr (voir [SECURITY.md](SECURITY.md)).

Si l'outil vous rend service, une ⭐ sur le dépôt aide d'autres équipes à le trouver.

---

## Licence

Mind Mapper est un logiciel libre, publié sous licence [GNU AGPL-3.0](LICENSE). Vous pouvez l'utiliser, l'étudier, le modifier et le redistribuer. Si vous proposez une version modifiée à d'autres personnes, y compris en tant que service accessible par le réseau, vous devez leur donner accès au code source de cette version, sous la même licence.

Pour un usage qui ne convient pas à ces conditions, une licence commerciale peut être discutée : contact@thetekitpro.fr.

---

© 2026 Guy SOW / LAB-INF0. Contact : contact@thetekitpro.fr
