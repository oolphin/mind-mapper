Beaucoup d'entreprises ont déjà leur modèle PowerPoint : le fond, le logo en bas à droite, la police maison, les couleurs de la charte. Plutôt que de refaire tout ça à la main dans un thème, on importe ce modèle tel quel, et les présentations exportées sont construites dessus.

<img src="https://raw.githubusercontent.com/oolphin/mind-mapper/main/docs/captures/exports/modele-societe.png" alt="Présentation exportée sur le modèle fictif Ardent Réseaux : couverture bleu marine avec le logo, puis synthèse, avancement par phase, planning, risques et tâches, chacune avec le bandeau bleu et orange à gauche et le logo en bas à droite" width="900">

*Ci-dessus, la présentation de l'intervention de démonstration sur « Ardent Réseaux », une société inventée pour les captures. Son modèle est fabriqué par `docs/captures/outils/modele-societe.py`.*

## Ce que le modèle apporte

| Fichier | Ce qui vient du modèle |
|---|---|
| Présentation (.pptx) | masques et dispositions, fond, logo et décor, polices du thème, couleurs des titres, format de page (16:9, 4:3…) |
| Dossier de pilotage (.pdf), classeur (.xlsx), rapport et PV | la couleur principale du modèle (accent 1) et sa police de texte |

Dans la présentation, le titre de chaque diapositive va dans la zone de titre du modèle, avec sa police et sa taille. Les indicateurs, graphiques, tableaux, Gantt et matrices sont ensuite posés dans la place libre sous ce titre et mis à l'échelle pour y tenir, sans déborder sur le pied de page ni sur le logo. Les zones que l'export ne remplit pas (date, pied de page, numéro) sont retirées pour ne pas laisser de « Cliquez pour ajouter du texte » à l'écran.

Le fichier reste une vraie présentation construite sur le modèle : dans PowerPoint, **Accueil > Disposition** propose toutes les dispositions de la société, et on peut ajouter ses propres diapositives à la suite.

Si le modèle contient des diapositives d'exemple, elles sont retirées à l'export.

## Importer le modèle (administrateur)

Dans **Administration > Personnalisation**, la rubrique **Modèles PowerPoint de la société** se trouve juste sous les thèmes.

<picture><source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/oolphin/mind-mapper/main/docs/captures/sombre/modeles-powerpoint-personnalisation.png"><img src="https://raw.githubusercontent.com/oolphin/mind-mapper/main/docs/captures/clair/modeles-powerpoint-personnalisation.png" alt="Rubrique Modèles PowerPoint de la société : le modèle Ardent Réseaux 2027 marqué par défaut, ses dispositions de couverture et de pages, le panneau clair, les informations du fichier et sa miniature" width="760"></picture>

- **Importer un modèle** : un fichier `.potx` (modèle) ou `.pptx` (présentation déjà aux couleurs de l'entreprise). Le nom proposé vient du nom du fichier ; on le change ensuite avec **Renommer**.
- **Utiliser par défaut** : les exports se font sur ce modèle quand personne n'a rien choisi. Pour revenir à un thème par défaut, on clique sur **Utiliser par défaut** dans la rubrique des thèmes.
- **Remplacer le fichier** : pour la nouvelle version de la charte. Les réglages du modèle sont gardés, et tout le monde passe sur la nouvelle version au prochain export.
- **Télécharger** rend le fichier d'origine, **Supprimer** le retire. Si c'était le modèle par défaut, le défaut repasse sur le premier thème.
- Vingt modèles au plus, utile quand on travaille pour plusieurs clients qui ont chacun le leur.

L'aperçu montre la miniature enregistrée dans le fichier par PowerPoint. Si le fichier n'en a pas, on voit un schéma avec ses couleurs et ses polices.

### Dispositions utilisées

Mind Mapper choisit lui-même deux dispositions du modèle :

- pour la **couverture**, celle qui a un titre centré (« Diapositive de titre » dans PowerPoint) ;
- pour **les autres diapositives**, une disposition avec un titre et le moins de zones possible (« Titre seul » de préférence).

Si le modèle a des noms à lui ou plusieurs variantes, on choisit dans les deux listes. **Revenir aux dispositions proposées** remet le choix automatique.

### Panneau clair

Sur un fond sombre ou très décoré, les tableaux et les graphiques se liraient mal. La case **Poser le contenu sur un panneau clair** place le contenu sur un panneau aux coins arrondis, de la couleur claire du modèle. Elle est cochée d'office quand le fond du masque est sombre, ou quand ses formes et images couvrent plus d'un quart de la page.

## Choisir le modèle au moment d'exporter

Les modèles apparaissent en tête du choix de présentation, dans le bouton **Exporter** de chaque vue, au-dessus des thèmes. Le choix est retenu par le navigateur comme pour un thème, et il sert aussi au rapport et au procès-verbal de recette.

<picture><source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/oolphin/mind-mapper/main/docs/captures/sombre/modeles-powerpoint-menu.png"><img src="https://raw.githubusercontent.com/oolphin/mind-mapper/main/docs/captures/clair/modeles-powerpoint-menu.png" alt="Menu Exporter : la vignette du modèle Ardent Réseaux 2027 sélectionnée au-dessus des thèmes, avec une note qui explique que le PDF et l'Excel prennent sa couleur principale" width="420"></picture>

## Les fichiers refusés

Le modèle est ouvert sur le serveur et sur le poste de chacun : il est contrôlé à l'import, et le fichier est refusé avec un message clair s'il ne passe pas.

- Seuls les `.potx` et `.pptx` sont acceptés. Les `.pptm` et `.potm` (avec macros) sont refusés, comme un `.pptx` renommé qui contiendrait quand même un projet VBA ou des contrôles ActiveX.
- 20 Mo au plus. L'archive doit être saine : pas de chemin qui sort du dossier, pas plus de 3 000 éléments ni 200 Mo une fois décompressée, pas de taux de compression aberrant (archive piégée).
- Le XML ne doit déclarer ni DOCTYPE ni entité, et il est lu avec une bibliothèque protégée contre les attaques XML.
- Aucun lien vers l'extérieur du fichier (image distante, modèle attaché, objet lié), à part les liens hypertexte ordinaires.
- Le fichier doit s'ouvrir comme une présentation et avoir au moins une disposition.

Chaque import, remplacement, réglage et suppression est inscrit au journal d'audit, avec l'empreinte SHA-256 du fichier.

## Quelques conseils

- Un `.potx` enregistré depuis PowerPoint (**Fichier > Enregistrer sous > Modèle PowerPoint**) est le plus propre : il contient la miniature et seulement les masques.
- Les polices du modèle doivent être installées sur les postes qui ouvrent la présentation, comme pour n'importe quel fichier PowerPoint. Le PDF utilise une police libre proche si le serveur n'a pas celle du modèle.
- Un modèle exporté depuis LibreOffice (`.otp` converti en `.pptx`) fonctionne, mais LibreOffice donne souvent le même nom à plusieurs dispositions : vérifiez les deux listes de dispositions après l'import.

## Pour aller plus loin

- Les modèles sont rangés dans la table `export_template` (migration `0024_modeles_powerpoint`), fichier compris.
- `GET /api/export-templates` liste les modèles pour tout utilisateur connecté, `GET /api/export-templates/{id}/thumbnail` renvoie la miniature.
- Côté administration : `POST /api/admin/export-templates?filename=…&name=…` avec le fichier en corps de requête, `PUT /api/admin/export-templates/{id}` (nom, dispositions, panneau), `PUT …/{id}/file` (remplacer), `GET …/{id}/file` (télécharger), `DELETE …/{id}`.
- À l'export : `{"template": "<id>"}` dans le corps, ou la clé `modele:<id>` partout où l'on passe un thème (`?theme=modele:<id>` sur la présentation, le rapport ou le PV). Un modèle supprimé entre-temps retombe sur le défaut.
- Le défaut des exports (`exports.default` dans les réglages) peut valoir `modele:<id>`.

Voir aussi [Thèmes des exports](Thèmes-des-exports) et [Exports de pilotage](Exports-de-pilotage).
