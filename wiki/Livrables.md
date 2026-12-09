À la fin d'une intervention, on rend des documents : le dossier d'architecture technique (DAT), le dossier d'exploitation (DEX), la procédure de retour arrière, la fiche de changement. La plupart du contenu existe déjà dans Mind Mapper : les phases et les tâches, les plans d'adressage, les équipements, les check-lists, les risques, le déroulé du retour arrière. L'onglet **Livrables** part d'un modèle, le remplit avec tout ça, et vous laisse retoucher le texte avant de livrer en PDF ou en Word.

<picture><source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/oolphin/mind-mapper/main/docs/captures/sombre/livrables-editeur.png"><img src="https://raw.githubusercontent.com/oolphin/mind-mapper/main/docs/captures/clair/livrables-editeur.png" alt="Le DAT du datacenter de Nantes Est ouvert : texte du modèle avec ses champs à gauche, aperçu rempli par l'intervention à droite, avec le tableau des phases"></picture>

## Les modèles fournis

| Modèle | Ce qu'il contient |
|---|---|
| **DAT** | Objet, périmètre, organisation des travaux, plans d'adressage, équipements, applications et dépendances, risques, changements, contacts |
| **DEX** | Exploitation au quotidien : contacts, équipements et adresses, contrôles à faire (les check-lists), dépendances, procédure en cas d'incident |
| **Procédure de retour arrière** | Heure limite de décision, points de non-retour, étapes de retour dans l'ordre avec leur durée, contrôles après retour |
| **Fiche de demande de changement** | Tous les champs d'une [demande de changement](Demandes-de-changement) et le tableau des avis |

Chacun existe en français et en anglais.

## Créer un livrable

Dans **Nouveau livrable**, on choisit le modèle, un titre si celui du modèle ne convient pas, et éventuellement la demande de changement à laquelle le document se rattache (c'est elle qui remplit les champs `changement.*`). Le livrable garde une copie du texte du modèle : changer le modèle ensuite ne touche pas les documents déjà créés.

Il faut être chef de projet de l'intervention pour créer, modifier ou livrer un document. Les autres le consultent et le téléchargent.

## Le texte et ses champs

Le texte s'écrit dans un Markdown simple : `#` pour un titre, `##` pour un sous-titre, `-` pour une liste, `1.` pour une liste numérotée, `>` pour un encadré, des tableaux avec `|`, `**gras**` et `*italique*`.

Les champs s'écrivent entre doubles accolades et se remplissent au moment de l'aperçu ou de l'export. La liste **Insérer un champ rempli par l'intervention** les place à l'endroit du curseur. Il y en a de trois sortes :

- les **valeurs**, dans une phrase : `{{projet.titre}}`, `{{projet.debut}}`, `{{projet.chefs}}`, `{{document.version}}`, `{{changement.ref}}`, `{{retour_arriere.decision}}`…
- les **textes**, qui reprennent un paragraphe entier : `{{changement.impact}}`, `{{changement.retour_arriere}}`, `{{rapport.synthese}}`…
- les **blocs**, seuls sur leur ligne : `{{carte}}` (la carte en liste à niveaux), `{{saut_de_page}}`, et les tableaux `{{tableau:phases}}`, `{{tableau:taches}}`, `{{tableau:chronologie}}`, `{{tableau:intervenants}}`, `{{tableau:checklists}}`, `{{tableau:adressage}}`, `{{tableau:equipements}}`, `{{tableau:retour_arriere}}`, `{{tableau:risques}}`, `{{tableau:applications}}`, `{{tableau:changements}}`, `{{tableau:approbations}}`, `{{tableau:recette}}`.

Un champ mal écrit apparaît dans l'aperçu sous la forme `[nom ?]`, pour qu'on le repère tout de suite. L'aperçu se met à jour pendant qu'on tape.

## Statut, versions et livraison

Un livrable passe par **Brouillon**, **En relecture**, **Validé** puis **Livré**. Le numéro de version (0.1, 0.3, 1.0…) est libre.

**Livrer une version** fige le document : les champs sont remplis une fois pour toutes avec les données du moment, et cette version est gardée telle quelle, même si l'intervention avance ensuite. On peut retélécharger n'importe quelle version livrée depuis la liste des versions. Mind Mapper refuse de livrer un document qui contient encore un champ inconnu.

## PDF et Word

Les boutons **PDF** et **Word** téléchargent le document rempli avec les données du moment. La liste **Présentation** applique un des [thèmes des exports](Thèmes-des-exports), comme pour les autres fichiers : couleur de la page de garde, des titres et des en-têtes de tableau.

Le fichier commence par une page de garde avec un cartouche (document, intervention, version, statut, date, auteur), puis le contenu. Le numéro de page et le nom de l'intervention sont en pied de page. Le Word utilise de vrais styles de titres : la table des matières de Word fonctionne dessus.

<img src="https://raw.githubusercontent.com/oolphin/mind-mapper/main/docs/captures/exports/dat-livrable.png" alt="Les deux premières pages du DAT en PDF : page de garde rose avec le cartouche, objet du document, périmètre avec le tableau des phases, plans d'adressage et tableau des équipements">

## Modifier les modèles (administrateur)

Dans **Modèles de livrables**, l'administrateur ouvre un modèle, change son nom, sa description et son texte, avec le même éditeur et le même aperçu (sur l'intervention sélectionnée). Il peut aussi créer ses propres modèles, dans la langue de son choix, par exemple un DAT à la charte de la société ou un compte rendu de comité.

Un modèle fourni ne se supprime pas, mais **Revenir au texte d'origine** annule toutes ses retouches. Un modèle créé par l'administrateur se supprime ; les livrables qui en sont partis gardent leur texte.
