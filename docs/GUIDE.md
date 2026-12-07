# Guide d'utilisation

Chaque écran de Mind Mapper, dans l'ordre où on le découvre. L'installation est décrite dans [INSTALLATION.md](INSTALLATION.md).

![La carte en action : affecter une personne, déplacer une tuile, cocher un point](captures/carte-animee.gif)

**La carte.** La carte se manipule à la souris. On range les tuiles où l'on veut, et leur place est gardée. Glisser une tuile sur une autre la rattache comme sous-tâche, avec tout ce qu'elle contient ; une tâche ne peut pas passer sous l'une de ses propres sous-tâches. Tirer un trait d'une poignée à l'autre propose deux choix : rattacher, ou poser une dépendance (« celle-ci doit être finie avant »). Les dépendances apparaissent en pointillés, et une tâche qui attend une étape non terminée le signale. Un clic sur un lien permet de le retirer. Une tâche peut avoir plusieurs personnes : on glisse autant de pastilles que nécessaire, on retire une personne d'un clic sur la croix, et l'étoile du panneau de détail désigne un responsable si on en veut un. Le bouton Réorganiser remet la disposition automatique. Seuls les chefs de projet (et l'administrateur) peuvent modifier la carte, et chaque rattachement ou dépendance est inscrit au journal d'audit.

![Panneau d'une tâche affiché en grand, avec sa check-list](captures/panneau-en-grand.png)

**Check-lists.** Dans le panneau d'une tâche, on ajoute des éléments, on les coche, on les renomme (double-clic ou crayon), on les monte ou descend, on les marque bloquants (« ! ») et on les supprime. Le menu « Partir d'un modèle » ajoute d'un coup les éléments d'un modèle, sans doublon. Cinq modèles sont fournis (switch, serveur, re-IP, bascule d'une zone, recette) et se modifient dans Personnalisation. L'avancement (par exemple 3/7) s'affiche sur la tuile et remonte vers la phase. Les techniciens cochent ; ajouter ou modifier des éléments est réservé aux chefs de projet.

![Plan d'adressage d'un déménagement de datacenter, avec le contrôle des adresses](captures/plan-adressage.png)

**Plan d'adressage.** On crée d'abord les plans : un nom, l'ancien réseau s'il existe (laissez-le vide pour un VLAN créé de toutes pièces, en segmentation par exemple), le nouveau réseau, les VLAN et la passerelle. Une saisie fausse est expliquée (« 10.20.10.5/24 n'est pas l'adresse du réseau, vouliez-vous dire 10.20.10.0/24 ? »), et les plans qui se chevauchent sont signalés. On ajoute ensuite les équipements un par un, ou par import CSV (`equipement;type;plan;ancienne_ip;nouvelle_ip`, un modèle est téléchargeable). L'import est tout ou rien : si une ligne pose problème, rien n'est enregistré et chaque erreur est indiquée avec son numéro de ligne. Plans et équipements se modifient et se suppriment depuis le même écran.

**Agrandir la carte ou le panneau.** La poignée entre la carte et le panneau de détail se tire à la souris pour élargir le panneau (double-clic pour revenir à la largeur d'origine, flèches gauche et droite au clavier). Au-dessus de la carte, « Carte seule » masque le panneau, « Panneau en grand » affiche le détail et la check-list sur toute la largeur, et « Plein écran » utilise toute la fenêtre (Échap pour en sortir). Le navigateur retient la largeur et la vue choisies.

**Exporter et importer une intervention.** Le bouton « Exporter », en haut à droite, télécharge toute l'intervention dans un fichier JSON : la carte avec la position des tuiles et les dépendances, les check-lists, les personnes affectées, les membres et leur rôle, les plans d'adressage et les équipements, les livrables, les incidents et le rapport. Il est réservé aux chefs de projet et à l'administrateur. Pour reprendre ce fichier sur une autre installation, ouvrez « Nouvelle intervention », puis « Importer une intervention ». Le fichier est d'abord vérifié et un résumé s'affiche avant toute création. L'import crée toujours une nouvelle intervention, il n'écrase rien. Si le code existe déjà, un suffixe est proposé (NET-02-2), et vous pouvez le changer. Vous devenez chef de projet de la copie. Les personnes sont retrouvées par leur adresse, ou par leur nom pour les intervenants sans adresse. Les comptes retrouvés gardent leur rôle. Les personnes inconnues sont créées comme intervenants, sans accès, et l'administrateur peut leur en ouvrir un. Les mots de passe, sessions, fichiers déposés et réglages du serveur ne partent jamais dans l'export.

Le fichier porte un numéro de format (`"format": "mind-mapper-projet", "version": 1`). Une installation plus récente sait toujours lire les fichiers des versions précédentes. Une installation plus ancienne refuse un fichier plus récent et demande de la mettre à jour. La limite est de 20 Mo par fichier.

![Aperçu d'une intervention créée à partir d'un planning Excel](captures/import-document.png)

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

![Onglet Personnalisation](captures/personnalisation.png)

**Personnalisation.** L'onglet **Personnalisation** (administrateur) permet de changer le nom de l'application, son logo et sa couleur principale, le nom et la couleur des quatre états de tâche, et la liste des types d'intervention avec leur carte de départ. Une carte de départ s'écrit en texte simple : une phase par ligne, ses tâches dessous précédées d'un tiret, une étoile en fin de ligne pour un point clé. Chaque rubrique peut revenir aux réglages d'origine. Les interventions existantes ne sont pas touchées quand on modifie ou supprime un type. Un type ajouté par une nouvelle version (comme « Segmentation réseau ») apparaît aussi dans une liste déjà personnalisée.

---

© 2026 Guy SOW / LAB-INF0. Contact : contact@thetekitpro.fr
