Version de travail du 5 décembre 2026.

Mind Mapper sert à préparer, piloter et clôturer des projets d'infrastructure : migration complète d'une société ou de son SI, déménagement de site, migrations de serveurs, remplacement de switchs, routeurs et firewalls, déploiement de bornes wifi, renouvellement de postes et re-IP. Le re-IP n'est qu'un type d'intervention parmi d'autres. L'idée est de tout centraliser au même endroit, de la carte des étapes jusqu'au rapport remis au client.

Ce document pose la stack, le découpage de l'application, le modèle de données et les règles de sécurité. Il sert de base de discussion avant d'écrire la première ligne du vrai code.

---

## 1. Ce que l'outil doit faire

| Besoin | Ce que ça donne concrètement |
|---|---|
| Planifier en mind map | Une carte par intervention : phases, jalons, tâches, points clés. On clique sur un nœud pour l'éditer. |
| Check-lists | Chaque nœud porte sa check-list (pré-requis, actions, contrôles de recette). Cochable sur le terrain. |
| Attribution | Une tâche est confiée à une équipe ou à une personne, avec une échéance et un statut. |
| Re-IP / migration IP | Plan d'adressage ancien vers nouveau, par équipement, avec contrôle des doublons et des plages. |
| Mise en supervision | Suivi de chaque équipement : ajouté dans l'outil de supervision, sondes actives, état remonté. |
| Livrables | Plans réseau, plan d'adressage, matrice de flux, DAT, procédures, sauvegardes de configuration, PV de recette. Versionnés et validés. |
| Rapport d'après intervention | Généré à partir des données réelles : avancement, incidents, écarts, état de la supervision, livrables remis, signature. |
| Traçabilité | Qui a fait quoi et quand, sur chaque action sensible. |

---

## 2. Stack proposée

### Ma recommandation

| Couche | Choix | Pourquoi |
|---|---|---|
| Front | React 19 + TypeScript + Vite | Écosystème mûr, typage fort, build rapide. |
| Mind map | React Flow (@xyflow/react) + elkjs pour le placement | Gère le zoom, le glisser-déposer, les nœuds personnalisés. elkjs calcule une disposition d'arbre propre. |
| État serveur côté front | TanStack Query | Cache, invalidation, gestion des erreurs réseau sans réinventer la roue. |
| API | Python 3.13 + FastAPI + Pydantic v2 | Voir ci-dessous, c'est le point le plus important. |
| ORM et migrations | SQLAlchemy 2 + Alembic | Standard solide, migrations versionnées. |
| Base de données | PostgreSQL 17 | Types `inet` et `cidr` natifs, contraintes d'exclusion, JSONB pour les champs souples, row level security si besoin. |
| Tâches de fond | Redis + arq | Synchronisation supervision, génération de PDF, imports CSV. |
| Fichiers | Stockage disque local (ou MinIO installé nativement) + scan ClamAV à l'upload | Les livrables restent chez vous, pas sur un cloud tiers. |
| PDF du rapport | WeasyPrint (HTML vers PDF) | Le rapport est un template HTML, facile à habiller à la charte LAB-INF0. |
| Exports de pilotage | XlsxWriter, python-pptx, WeasyPrint | `app/exports/` : `data.py` rassemble les lignes et les synthèses une fois, `xlsx.py`, `pdf.py` et `pptx.py` les mettent en forme. XlsxWriter écrit les formules avec leur valeur calculée ; `pivot.py` ajoute le tableau croisé dynamique (cache actualisé à l'ouverture). Les diapositives sont faites de formes et de graphiques natifs. Rien ne sort du serveur. |
| Plans réseau | diagrams.net auto-hébergé en iframe | Le fichier `.drawio` est stocké comme livrable versionné, éditable directement depuis l'application. |
| Déploiement | Installation native sur Debian, Ubuntu, RHEL et dérivés, Fedora : services systemd, PostgreSQL sur l'hôte, Caddy ou nginx en frontal, SELinux et firewalld pris en compte | Pas de conteneur à maintenir, tout se gère avec les outils habituels d'un admin Linux. |

### Pourquoi Python côté API plutôt que Node

Le métier de l'outil, c'est le réseau et le système. Or tout l'outillage d'automatisation réseau sérieux est en Python :

- `ipaddress` dans la bibliothèque standard pour valider les plans de re-IP (appartenance à un sous-réseau, chevauchements, passerelles) ;
- Netmiko, NAPALM et Nornir pour récupérer les configurations avant et après bascule ;
- pynetbox pour se synchroniser avec NetBox ;
- les API Zabbix, Centreon et LibreNMS ont toutes des clients Python maintenus.

Avec une API en Node, on finirait par écrire ces briques en Python à côté, avec deux langages à maintenir. Autant partir directement sur le bon.

### Les points où je ne suis pas d'accord avec l'approche intuitive

1. **La mind map est une vue, pas le modèle.** Si on stocke la carte comme un dessin, on ne peut plus en tirer de planning, de liste de tâches ou de rapport. Je propose de stocker un arbre de travail (phases, jalons, tâches) et d'afficher cet arbre en mind map. La même donnée alimente ensuite la vue liste, la vue par équipe, et plus tard un Gantt. Le prototype fonctionne déjà comme ça.

2. **Ne pas reconstruire un IPAM.** Le plan de re-IP vit dans l'intervention, mais la référence des adresses doit rester un vrai IPAM. Si NetBox est présent chez le client, on lit et on écrit dedans. S'il n'y en a pas, l'outil se suffit à lui-même avec import et export CSV. Refaire un IPAM complet serait un projet à part entière.

3. **La supervision ne se coche pas à la main en production.** Dans le prototype on change l'état manuellement pour la démonstration. Dans la vraie version, l'état vient de l'API de l'outil de supervision. L'humain valide, il ne déclare pas.

4. **Pas d'édition collaborative en temps réel dans la première version.** C'est coûteux (CRDT, gestion des conflits) pour un gain faible. On met un verrouillage optimiste (un numéro de version par objet) et des notifications. Le temps réel viendra si le besoin se confirme sur le terrain.

5. **Un monolithe modulaire, pas des microservices.** Une seule API découpée en modules clairs. C'est plus simple à sécuriser, à sauvegarder et à faire tourner sur une seule VM, installée nativement sans conteneur.

### Alternative si vous préférez un seul langage

Tout en TypeScript (Next.js ou NestJS + Prisma) reste tout à fait viable. On gagne un langage unique, on perd l'accès direct aux bibliothèques réseau. Je le déconseille pour ce projet précis, mais c'est un choix défendable.

---

## 3. Découpage de l'application

```
mind-mapper/
├── install.sh              installation complète en un seul fichier autonome
├── api/                    FastAPI
│   ├── auth/               OIDC, sessions, MFA, comptes locaux
│   ├── projects/           interventions, sites, clients
│   ├── plan/               arbre de travail, check-lists, attributions
│   ├── addressing/         plans de re-IP, contrôles, import et export CSV
│   ├── documents/          lecture de documents (Excel, Word, PDF...) et carte proposée
│   ├── monitoring/         connecteurs Zabbix, Centreon, LibreNMS, PRTG
│   ├── deliverables/       fichiers, versions, validation
│   ├── reports/            génération du rapport, PDF
│   ├── audit/              journal des actions
│   └── integrations/       NetBox, notifications mail et Teams
├── web/                    React + Vite
├── worker/                 tâches de fond (arq)
├── docs/captures/          captures d'écran et script qui les refait
└── wiki/                   pages de ce wiki, publiées à chaque fusion sur main
```

---

## 4. Modèle de données

Toutes les tables ont `id` (UUID v7), `created_at`, `updated_at`, `created_by` et `version` (verrouillage optimiste). Les suppressions sont logiques (`deleted_at`) sur les objets métier.

### Organisation et accès

| Table | Champs principaux |
|---|---|
| `user` | email, display_name, auth_source (oidc ou local), password_hash (argon2id, local seulement), mfa_secret chiffré, is_active, last_login_at |
| `team` | name, description, color, created_by (ex. Réseau, Systèmes, Poste de travail, Sécurité, prestataire) |
| `team_member` | team_id, user_id, role (manager ou membre), added_at |
| `client` | name, contact principal, notes |
| `site` | client_id, name, adresse, contraintes d'accès (horaires, badge, interlocuteur sur place) |

### Intervention et plan de travail

| Table | Champs principaux |
|---|---|
| `project` | client_id, site_id, code, title, kind (societe, site, serveurs, reseau, securite, wifi, postes, reip, mixte : chacun propose une carte de départ), status, window_start, window_end, rollback_deadline, template_id, deleted_at et deleted_by (intervention à la corbeille) |
| `project_member` | project_id, user_id, role (chef_projet, technicien, lecteur) |
| `project_team` | project_id, team_id, owner (équipe propriétaire ou associée), role donné à ses membres |
| `plan_node` | project_id, parent_id, position, kind (phase, jalon, tache), title, description, status (a_faire, en_cours, termine, bloque), due_at, is_key_point, weight (0 à 10, poids dans l'avancement du parent), start_at et duration_min (planning), rollback_plan, rollback_min et is_no_return (retour arrière) |
| `assignment` | node_id, team_id ou user_id (exactement l'un des deux, contrainte CHECK) |
| `node_assignee` | node_id, user_id, is_lead : les intervenants de la tâche |
| `node_team` | node_id, team_id : équipes à qui la tâche est confiée (migration `0021_equipes`) |
| `checklist_item` | node_id, position, label, is_done, done_by, done_at, is_blocking |
| `node_dependency` | node_id, depends_on_id (pour bloquer une tâche tant qu'une autre n'est pas finie) |
| `node_trash` | project_id, root_id, title, count, payload (JSONB : tâches, check-lists, personnes, dépendances et incidents du sous-arbre, avec leurs identifiants d'origine), deleted_by, deleted_at |
| `template` | name, description, arbre de nœuds et check-lists en JSONB (ex. « Remplacement switch d'accès », « Migration firewall ») |

L'avancement n'est pas stocké : il se calcule dans le navigateur à partir des tâches déjà chargées pour la carte (`web/src/progress.ts`, sans dépendance, testé par `npm test`). Rien à tenir à jour en base quand on coche un point, pas de risque qu'un pourcentage enregistré contredise la check-list, et la règle de calcul peut évoluer sans migration. Seul le poids de chaque tâche est enregistré, parce que c'est un choix du chef de projet.

Les vues Liste, Tableau et Calendrier suivent la même règle : elles lisent les tâches déjà chargées pour la carte et passent par les mêmes actions (`web/src/mapActions.ts`), donc par le même historique d'annulation et les mêmes routes protégées par les rôles. La logique de tri, de filtre, de couloirs et de dates est dans `web/src/workViews.ts`, sans dépendance, testée par `npm test`. Deux choses seulement sont côté serveur : la route `GET /api/me/tasks`, qui rassemble les tâches de l'utilisateur dans toutes ses interventions actives, et les limites du tableau (`GET/PUT /api/projects/{id}/board`, colonne JSON `project.board`, migration `0018_vues_tableau`), partagées par l'équipe et modifiables par le chef de projet. Les choix d'affichage de chacun (vue, couloirs, sections repliées, tâches ouvertes, tri, regroupement, colonnes de la liste, mois ou semaine) restent dans le navigateur.

Le rôle sur une intervention est le plus élevé de ceux qu'on tient de `project_member` et des équipes rattachées (`project_team`) : le rôle choisi pour l'équipe, ou chef de projet pour le manager d'une équipe propriétaire. Le calcul est dans `api/app/teams.py` (`project_roles`, `role_on`), utilisé par `deps.require`, la liste des interventions, Mes tâches, l'accueil et la corbeille. La même page décide qui voit la fiche d'un membre (`person_access`) : complète pour son manager et l'administrateur, limitée aux interventions partagées pour un collègue d'équipe ou d'intervention, introuvable sans lien. Les routes sont dans `api/app/routers/teams.py` (`/api/teams`, `/api/projects/{id}/teams`, `/api/projects/{id}/nodes/{node_id}/teams/{team_id}`, `/api/people/{id}`).

Le reclassement (arbre, liste, charge, colonne de gauche de la chronologie) passe par `POST /api/projects/{id}/nodes/{node_id}/move` avec `parent_id` et `index`, le rang parmi les sœurs : le serveur renumérote la fratrie, refuse un déplacement dans sa propre branche et note l'ancienne et la nouvelle position au journal d'audit. Les calculs de place (monter, descendre, changer de niveau, dépôt avant, après ou dedans) sont dans `web/src/treeGrid.ts` (`stepMove`, `sistersOf`).

La liste modifie les tâches sur place (nom, personnes, échéance, début, priorité MoSCoW) par ces mêmes actions ; son découpage en sections est calculé par `listSections` dans `workViews.ts`. Les petites fenêtres de choix passent par `web/src/components/Popover.tsx`, posé dans `<body>` pour ne pas être coupé par le tableau qui défile.

L'accueil (`web/src/views/Home.tsx`) lit `GET /api/me/tasks`, qui rend aussi `finished_at` (la fin réelle tenue par `node_live`), la liste des interventions, et `GET /api/me/home?start=…&end=…`. Cette route compte, pour chaque personne des interventions dont l'utilisateur est membre, ses tâches en retard, terminées sur la période et à venir avant sa fin ; la période vient du navigateur pour suivre son fuseau, 62 jours au plus. Aucune table nouvelle : la disposition des widgets, les interventions récentes et le bloc-notes restent dans le navigateur, par compte.

La vue Diagramme ne demande rien de plus au serveur. `web/src/diagrams.ts` prend les tâches, les dépendances, la chronologie (`/schedule`) et le plan d'adressage, et rend pour chaque type une scène en pixels : des boîtes, des traits, des surfaces et des textes. `web/src/views/work/DiagramView.tsx` dessine cette scène en SVG, sans bibliothèque ni ressource extérieure, ce qui tient dans la CSP stricte. Les précédences du PERT sont calculées comme dans `api/app/schedule.py` (une dépendance posée sur une phase vaut pour toutes ses tâches), puis réduites pour ne pas tracer les liens qu'un autre lien couvre déjà ; les dates, les marges et le chemin critique viennent de la chronologie du serveur. L'export SVG recopie les couleurs calculées du thème sur chaque élément ; le PNG passe par une image `data:` (autorisée par `img-src`) dessinée dans un canevas. Les dessins sont testés par `tests/diagrammes.test.ts`. Les Gantt, la roadmap et les courbes de suivi (burndown, burnup, courbe en S, flux cumulés, histogramme, Pareto, Eisenhower, cycle en V) sont dans `web/src/diagramsPlanning.ts`. Ils comparent la chronologie au réalisé, lu par `GET /api/projects/{id}/actuals` : les heures de début et de fin que `live.on_status` note dans `node_live` à chaque changement de statut, quelle que soit la vue qui l'a fait. Rien de nouveau n'est stocké, donc pas de migration. Les diagrammes de gouvernance (matrice des risques, parties prenantes, SWOT, MoSCoW, circuit ITIL, carte applicative) sont dans `web/src/diagramsPilotage.ts`. Ils lisent les registres de pilotage, une seule table `project_entry` pour les cinq (migration 0019) : `kind` dit le registre, et les champs génériques (`category`, `state`, `score_a`, `score_b`, `owner`, `due_at`, `links`) changent de sens selon lui, comme le décrit le modèle `ProjectEntry` et, côté interface, `web/src/registers.ts`. Les routes sont `GET/POST /api/projects/{id}/entries` et `PATCH/DELETE /api/projects/{id}/entries/{entry_id}` (`api/app/routers/registers.py`) : lecture avec le droit de voir, écriture avec celui de modifier la structure, valeurs refusées si elles n'appartiennent pas au registre, journal d'audit. Les liens « dépend de » ne relient que des applications de la même intervention. La priorité MoSCoW est une colonne `plan_node.moscow`, modifiée par le PATCH habituel du nœud (donc annulable). Registres et priorités suivent l'export (champs facultatifs, le format reste en version 1) et la corbeille. Pour ajouter un type : une entrée dans `DIAGRAMS`, une fonction dans `BUILDERS` (ou `PLANNING_BUILDERS`, `PILOTAGE_BUILDERS`), un pictogramme dans `PICTO`, et les traductions dans `en.ts` (le test vérifie qu'elles y sont).
La chronologie n'est pas stockée : `app/schedule.py` la recalcule à chaque lecture à partir des tâches et de `node_dependency`. Seules les tâches sans sous-tâche portent une durée (une heure par défaut, rien pour un jalon) ; une phase couvre ses sous-tâches, et une dépendance posée sur une phase vaut pour toutes ses sous-tâches. Le calcul fait les deux passes habituelles, au plus tôt puis au plus tard, et une tâche sans marge est sur le chemin critique. Ce qui a une date de début après la fin de la fenêtre (la livraison des plans le lendemain, par exemple) ne compte ni dans le dépassement ni dans le chemin critique. Le plan de retour arrière reprend, du plus récent au plus ancien, ce qui se termine avant le premier point de non-retour ; avec une fenêtre, la préparation des jours d'avant n'y figure que si une étape de retour y est écrite.

Deux façons de garder ce qui est supprimé, chacune pour une raison. Une intervention est seulement marquée (`deleted_at`) : elle touche une dizaine de tables, et la restaurer revient à effacer la marque. Toutes les routes d'une intervention passent par la même vérification de droits, qui refuse aussi une intervention à la corbeille. Une tâche, elle, est vraiment effacée, mais photographiée avant dans `node_trash` : marquer les tâches aurait obligé chaque requête de la carte, des rapports et de l'export à filtrer les tâches supprimées, avec le risque d'en oublier une. La restauration remet les lignes avec leurs identifiants d'origine, ce qui garde valable l'historique annuler/rétablir du navigateur. Passé le délai réglé dans Personnalisation, la purge efface les deux ; elle tourne à la lecture de la liste des interventions, sans tâche planifiée à installer.

Le déplacement d'une grappe (une tâche et ses sous-tâches) se fait entièrement dans le navigateur, dans `web/src/octopus.ts`, sans React ni React Flow : chaque sous-tâche est tirée vers sa place par un petit ressort, plus mou à chaque niveau, et le lien qui y mène ondule tant qu'elle n'est pas arrivée. Les positions changent par image, sans feuille de style injectée, ce qui reste compatible avec la CSP. À la fin du glisser, toutes les positions partent dans un seul `PUT /layout` et forment une seule étape d'annulation. Seules les sous-tâches déjà placées à la main sont enregistrées : celles qui suivent la disposition automatique se recalent toutes seules sur leur parent. Le réglage par défaut est dans `app_setting` (rubrique `map`), le choix de chacun dans `user_account.drag_mode`.

### Disponibilités, temps passé et références (migration `0028_disponibilites_temps`)

| Table | Champs principaux |
|---|---|
| `person_availability` | user_id, kind (conge, absence, formation, astreinte), start_at, end_at, label (motif, montré seulement à ceux qui peuvent modifier), created_by |
| `work_pattern` | user_id, hours_per_day, work_days (1 = lundi … 7 = dimanche), note : absent, la personne suit les réglages de la vue Charge |
| `time_entry` | project_id, node_id (vide si la tâche est à la corbeille), node_title, user_id, day, minutes (1 à 1440), note ; une ligne par personne, tâche et jour |
| `baseline` | project_id, name, note, is_primary, start_at, end_at, window_start, window_end, items (JSON : id, parent_id, title, kind, level, start, end, duration_min de chaque ligne de la chronologie au moment où on fige) |

Les droits sont dans `api/app/availability.py` (qui voit, qui modifie : soi, son manager, l'administrateur, et le chef de projet pour un intervenant sans connexion) et `api/app/timesheet.py` (qui saisit pour qui, calcul du prévu). Les routes : `GET/POST /api/availability`, `PATCH/DELETE /api/availability/{id}`, `PUT /api/people/{id}/work-pattern`, `GET /api/projects/{id}/availability` (personnes, périodes et affectations en conflit), `GET /api/projects/{id}/time`, `POST /api/projects/{id}/nodes/{node_id}/time`, `PATCH/DELETE /api/projects/{id}/time/{entry_id}`, `GET/PUT /api/people/{id}/timesheet`, les exports `…/time.csv|xlsx` et `…/timesheet.csv|xlsx`, et `GET/POST/PATCH/DELETE /api/projects/{id}/baselines` avec `GET …/baselines/{id}/compare`. La capacité de chacun dans la vue Charge est calculée dans le navigateur (`web/src/availability.ts`, testé par `tests/disponibilites.test.ts`). La corbeille garde le lien entre une tâche et son temps passé : `remove_nodes` met `time_entry.node_id` à vide, la restauration le remet.

`time_entry` est la seule source du temps passé. Le module Coûts la relit (`timesheet.spent_by_node`, passé à `costs.compute`) : la main-d'œuvre réelle, c'est chaque saisie au taux de la personne qui l'a faite. L'ancien champ `plan_node.spent_min` du module Coûts est repris en saisies au passage de la migration (une par personne affectée, ou au nom du premier chef de projet, datée de l'échéance ou du début de la tâche, découpée en journées de 24 h), puis supprimé. La même reprise s'applique à l'import d'un fichier d'avant la feuille de temps et à la restauration d'une tâche mise à la corbeille avant. L'export d'une intervention emporte la feuille de temps dans une liste `time` (tâche, personne, jour, minutes, note) ; un fichier sans cette liste reste importable.

### Équipements et adressage

| Table | Champs principaux |
|---|---|
| `asset` | project_id, hostname, kind (switch, routeur, firewall, borne_wifi, serveur, poste, imprimante, autre), vendor, model, serial, location, netbox_id |
| `subnet_plan` | project_id, old_cidr (`cidr`), new_cidr (`cidr`), old_vlan, new_vlan, new_gateway (`inet`), label |
| `ip_mapping` | project_id, asset_id, subnet_plan_id, old_ip (`inet`), new_ip (`inet`), status (a_faire, bascule, valide, rollback), switched_at, switched_by |

Contraintes en base : unicité de `new_ip` par projet, `new_ip` contenue dans `new_cidr` du plan associé (vérifiée par trigger), et pas deux plans dont les `new_cidr` se chevauchent (contrainte d'exclusion GiST).

### Supervision

| Table | Champs principaux |
|---|---|
| `monitoring_source` | name, kind (zabbix, centreon, librenms, prtg), base_url, credential_ref (référence vers le coffre, jamais le secret en clair) |
| `monitoring_check` | asset_id, source_id, check_type (ping, snmp, https, service, port), external_id, state (non_configure, en_attente, ok, alerte), last_seen_at, validated_by, validated_at |

### Livrables, incidents et rapport

| Table | Champs principaux |
|---|---|
| `deliverable` | project_id, kind (plan_reseau, plan_adressage, matrice_flux, dat, procedure, backup_config, pv_recette, autre), title, owner_id, status (brouillon, relecture, valide, livre) |
| `deliverable_version` | deliverable_id, number, object_key (MinIO), sha256, size, mime, scan_status, uploaded_by |
| `incident` | project_id, node_id optionnel, severity (mineur, majeur, critique), description, resolution, opened_at, closed_at |
| `report` | project_id, summary, deviations, recommendations, generated_pdf_key, signed_by_client, signed_at, locked. Le PDF est fabriqué à la demande (`app/report.py`, WeasyPrint), il n'est pas stocké. Les exports de pilotage (`/projects/{id}/exports/{xlsx,pdf,pptx,csv}`) ne stockent rien non plus : ils lisent les mêmes tables, sans migration. |
| `template` | name, description, tree (contenu au format d'export d'intervention, remis à zéro, échéances en décalage par rapport au début), kind, source_code, created_by. Voir `app/library.py`. |
| `scheduled_report` | project_id, name, enabled, frequency (daily, weekly, monthly), weekday, monthday, hour, minute, timezone, workdays, lang, content (sections, formats), theme, recipients (users, roles, emails, teams_url, webhook_url), next_run_at, last_run_at, last_status. Une boucle asyncio dans chaque processus (`app/scheduled.py`) passe toutes les minutes ; un processus « réserve » un rapport par un UPDATE conditionnel sur next_run_at, si bien qu'un rapport ne part jamais deux fois. Désactivable avec `MM_SCHEDULER=false`. |
| `node_comment` | project_id, node_id (sans clé étrangère, pour survivre à la corbeille), author_id, body, mentions, created_at, edited_at. Effacé quand la corbeille est purgée. |
| `comment_attachment` | comment_id, filename, mime, size, sha256, content (dans la base). Type vérifié sur le contenu (`app/attachments.py`), servi en téléchargement sous CSP stricte. |
| `calendar_feed` | user_id, token_hash (le jeton n'est jamais stocké en clair), scope (mine, project), project_id, name, options, last_used_at. Flux ICS public en `/api/calendar/{jeton}.ics`, droits revérifiés à chaque lecture (`app/calendar_ics.py`). |
| `audit_log` | at, user_id, ip, action, object_type, object_id, before et after en JSONB. Table en ajout seul : pas d'UPDATE ni de DELETE accordés au rôle applicatif. |

### Modules facultatifs : coûts et portefeuille

Migration `0025_couts` : `project.budget`, `plan_node.cost_planned`, `plan_node.cost_actual`, `plan_node.spent_min` (repris en saisies de `time_entry` puis supprimé par `0028_disponibilites_temps`), `user_account.cost_rate` (montants en `NUMERIC(14,2)`, tous facultatifs). Les réglages sont dans la rubrique `modules` de `app_setting` (`app/custom.py`, classes `CostModule` et `PortfolioModule`), coupés d'origine.

Le calcul est dans `app/costs.py`, sans accès à la base : dépenses saisies à tout niveau, main-d'œuvre seulement sur les tâches sans sous-tâches (durée prévue, une heure par défaut comme `schedule.DEFAULT_MIN`, ou temps passé, × taux de chaque personne affectée), cumuls par branche, prévision à terminaison. Les routes sont dans `app/routers/costs.py` : `GET /api/projects/{id}/costs`, `PUT /api/projects/{id}/budget`, `PUT /api/projects/{id}/nodes/{node_id}/costs`, `GET/PUT /api/admin/rates`, `GET /api/portfolio`. Module coupé : 404. Montants réservés aux chefs de projet par défaut (`visible_to`), écriture avec `edit_structure`, taux réservés à l'administrateur, tout au journal d'audit. Les montants ne sont jamais dans `NodeOut` : un technicien qui lit la carte ne les reçoit pas. `block_for()` ajoute la partie Coûts au rapport et aux exports seulement pour qui peut la voir. Côté interface : `web/src/costs.ts` (formats, saisie, filtres du portefeuille, testé par `tests/couts.test.ts`), `views/Costs.tsx`, `views/Portfolio.tsx`, `views/ModulesForm.tsx`, `components/CostFields.tsx`.

---

## 5. Sécurité

L'outil va contenir des plans réseau, des adresses, des matrices de flux et parfois des procédures d'accès. C'est exactement ce qu'un attaquant cherche avant une intrusion. La sécurité n'est pas une option.

**Authentification**
- OIDC en priorité (Entra ID, Keycloak, Authentik) pour s'appuyer sur l'annuaire du client et son MFA.
- Comptes locaux en secours : argon2id, TOTP obligatoire pour les administrateurs et chefs de projet, verrouillage progressif après échecs.
- Session côté serveur dans un cookie `HttpOnly`, `Secure`, `SameSite=Strict`. Pas de JWT stocké dans le navigateur.
- Protection CSRF par jeton synchronisé sur toutes les requêtes qui modifient des données.

**Autorisations**
- Rôle global : administrateur ou utilisateur.
- Rôle par intervention : chef de projet (tout), technicien (coche les check-lists, met à jour ses tâches et les bascules IP), lecteur (consultation seule, utile pour le client).
- Les droits sont vérifiés côté API à chaque appel, objet par objet. Le front ne fait que masquer les boutons.

**Données et fichiers**
- Aucun mot de passe d'équipement stocké dans l'application. Les identifiants des connecteurs vont dans un coffre (Vault ou variables chiffrées), référencés par nom.
- Uploads : liste blanche de types, taille maximale, scan antivirus, empreinte SHA-256, téléchargement via URL signée à durée courte.
- Documents analysés pour créer une intervention (Excel, Word, OpenDocument, PDF, texte) : lus en mémoire puis oubliés, jamais enregistrés sur le disque. Taille limitée à 20 Mo, taille décompressée des archives Office bornée avant lecture (bombes ZIP), XML lu avec defusedxml (pas d'entités), nombre de lignes, de colonnes et de pages plafonné. La lecture tourne hors de la boucle principale de l'API pour ne pas la bloquer.
- Chiffrement au repos du volume PostgreSQL et du stockage MinIO.

**Exploitation**
- En-têtes stricts (CSP, HSTS, X-Content-Type-Options, Referrer-Policy).
- Limitation de débit sur l'authentification et l'API, verrouillage progressif par identifiant et par adresse IP, TOTP activable par chacun (détail dans [Sécurité](Sécurité)).
- Journal d'audit en ajout seul, exportable vers un SIEM (syslog ou JSON).
- Accès de secours d'un administrateur uniquement sur le serveur, en root : `/usr/sbin/mind-mapper-secours` appelle `python -m app.cli secours` (logique dans `api/app/breakglass.py`) sous le compte de service. Aucune route web, une ligne `break_glass` au journal d'audit à chaque passage ([Accès de secours](Accès-de-secours)).
- Sauvegardes chiffrées quotidiennes, test de restauration mensuel.
- Chaîne CI : lint, tests, Semgrep et Bandit, pip-audit et npm audit, scan Trivy du dépôt (dépendances, secrets, configurations), renouvellement des dépendances par Renovate.
- Exposition conseillée derrière VPN ou proxy d'identité, pas directement sur Internet.

---

## 6. Feuille de route

**v0.1, le socle**
Authentification et rôles, clients et sites, interventions, arbre de travail affiché en mind map et en liste, check-lists, attributions, plan de re-IP avec contrôles, dépôt de livrables, rapport PDF, journal d'audit.

**v0.2, les intégrations**
Modèles d'intervention réutilisables, connecteurs Zabbix et Centreon, synchronisation NetBox, notifications mail et Teams, import CSV des inventaires.

**Analyse de documents, la suite**
L'analyse actuelle repose sur des règles (titres, listes, en-têtes de colonnes, vocabulaire), sans service extérieur, ce qui la garde utilisable hors ligne. Une analyse par un modèle de langage pourrait venir en option, désactivée par défaut, pour les documents rédigés en prose libre : l'administrateur choisirait le service (hébergé chez lui de préférence) et le document ne partirait qu'avec son accord explicite. La reconnaissance de caractères des PDF scannés (Tesseract) est une autre piste.

**v0.3, le terrain**
Vue Gantt, mode mobile pour les techniciens avec fonctionnement hors ligne, sauvegarde automatique des configurations avant et après bascule via Nornir, signature du PV par le client.

---

## 7. Prototype

Le dossier `prototype/` contient une maquette fonctionnelle en un seul fichier HTML. Elle tourne dans le navigateur, sans serveur, avec des données d'exemple (re-IP d'un site fictif). Elle sert à valider les écrans et les parcours avant le développement :

- mind map de l'intervention, éditable ;
- check-lists regroupées par phase ;
- tâches par équipe ou par personne ;
- plan de re-IP avec détection des doublons et des adresses hors plage ;
- suivi de la mise en supervision ;
- livrables et leur statut ;
- rapport d'après intervention généré à partir des données, copiable en Markdown ;
- sélecteur de rôle pour voir ce que chaque profil peut faire.

Les données sont gardées dans le navigateur uniquement. Rien n'est envoyé nulle part.
