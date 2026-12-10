Le client veut savoir où en est son intervention, sans avoir à appeler le chef de projet, et sans qu'on lui ouvre un compte. Le portail client lui donne une page à lui, en lecture seule : l'avancement, les phases, les jalons, les recettes et les documents qu'on a choisi de lui montrer. S'il en a le droit, il y signe aussi la recette.

<img src="https://raw.githubusercontent.com/oolphin/mind-mapper/main/docs/captures/clair/portail-client.png" alt="Portail client de l'intervention NTE-DC27 : 29 % d'avancement, phases avec leur barre, jalons datés, recettes avec bouton Signer la recette, documents publiés" width="720">

## Ce que le client voit, et ce qu'il ne voit pas

Il voit :

- le nom et le code de l'intervention, sa fenêtre, l'avancement global, le nombre de tâches terminées et bloquées ;
- les phases avec leur état et leur pourcentage (on peut le masquer, accès par accès) ;
- les jalons, avec leur date et leur état ;
- les recettes : état, décision, commentaire, réserves et leur levée ;
- le procès-verbal de recette en PDF ;
- les documents publiés pour lui.

Il ne voit pas les personnes ni les équipes, les check-lists, le détail des tâches, le plan d'adressage, la chronologie de retour arrière, le journal, les coûts ou les commentaires internes. Ce n'est pas une version allégée de l'application : le portail a ses propres adresses côté serveur, qui ne renvoient que ces informations-là.

## Ouvrir un accès

Dans l'onglet **Membres** de l'intervention, la carte **Portail client** est visible des chefs de projet et des administrateurs.

<img src="https://raw.githubusercontent.com/oolphin/mind-mapper/main/docs/captures/clair/portail-equipe.png" alt="Carte Portail client dans l'onglet Membres : lien à copier pour Claire Martin, liste des accès invités avec leurs droits et leur expiration, formulaire de nouvel accès, documents publiés" width="720">

Pour chaque accès on indique :

- le nom de la personne et sa société (ils apparaissent sur le portail et au procès-verbal) ;
- une adresse e-mail, facultative, pour s'y retrouver dans la liste (le portail n'envoie pas de mail) ;
- la durée de validité, de 1 à 365 jours (30 par défaut) ;
- un mot de passe, facultatif, de 12 caractères au moins ;
- s'il voit les phases, et s'il **peut signer la recette**.

En cliquant **Créer le lien**, l'application affiche une adresse de la forme `https://planning.corp.fr/portail#…`. Copiez-la tout de suite : elle n'est montrée qu'une fois, la base n'en garde qu'une empreinte. Si vous avez mis un mot de passe, envoyez-le par un autre canal que le lien (téléphone, SMS).

Le tableau des accès invités montre ensuite, pour chacun, ses droits, sa date d'expiration et sa dernière visite. Trois boutons :

- **Nouveau lien** fabrique une nouvelle adresse et rend l'ancienne inutilisable, par exemple si le lien a circulé plus que prévu. Il débloque aussi un accès bloqué par des erreurs de mot de passe ;
- **Prolonger de 30 jours** ;
- **Révoquer** ferme l'accès tout de suite, même pour quelqu'un qui a la page ouverte.

On peut ouvrir plusieurs accès pour la même intervention : un par interlocuteur, c'est plus propre pour savoir qui a signé quoi.

## Publier des documents

Sous les accès, **Documents publiés** reçoit ce que le client doit pouvoir télécharger : DAT, plans réseau, procédures, compte rendu… Les formats acceptés sont le PDF, les fichiers Office et OpenDocument, les images, le texte et le zip, jusqu'à 20 Mo. Le contenu est contrôlé à l'envoi : un fichier dont le contenu ne correspond pas à l'extension, ou une image SVG qui contient du script, est refusé.

Chaque document a un titre modifiable et une case **Publié**. Décochée, le document reste dans l'intervention mais disparaît du portail. Le procès-verbal de recette, lui, est toujours proposé : il est fabriqué au moment du téléchargement, à jour.

Il faut le droit de gérer les livrables pour ajouter ou retirer un document ; toute l'équipe de l'intervention peut les consulter.

## La signature de la recette

Si l'accès a le droit de signer, chaque recette **À recetter** porte un bouton **Signer la recette** sur le portail. Le client choisit sa décision (validée, validée avec réserves, refusée), ajoute ses réserves avec leur gravité, un commentaire, puis tape son nom et sa fonction et coche « Je signe cette décision au nom de ma société ».

<img src="https://raw.githubusercontent.com/oolphin/mind-mapper/main/docs/captures/clair/portail-signature.png" alt="Formulaire de signature sur le portail : décision Validé avec réserves, une réserve mineure, nom et fonction du signataire, case d'engagement, bouton Signer" width="560">

Les règles sont celles de la [Recette](Recette) : un refus doit être motivé, une validation avec réserves doit en porter au moins une. La décision est enregistrée exactement comme celle d'un valideur interne, avec en plus le nom tapé par le client. Dans l'application, la recette indique « Signée sur le portail client par Claire Martin, DSI Groupe Atlantique », et le procès-verbal reprend ce nom avec la mention « (client) ». Le demandeur et les chefs de projet sont prévenus comme d'habitude.

Une fois signée, la recette ne se modifie plus depuis le portail. S'il faut revenir dessus, un valideur la rouvre dans l'application, et le client pourra signer le nouveau passage.

## Sécurité

- Le lien contient un jeton aléatoire long ; la base n'en garde que l'empreinte. Sans le lien, on ne trouve rien.
- Le jeton est dans la partie de l'adresse après `#`, qui n'est jamais envoyée au serveur ni aux proxys, et donc n'apparaît pas dans leurs journaux.
- À l'ouverture, le portail échange le jeton contre un cookie de session chiffré, valable 8 heures, limité au site. L'accès est revérifié à chaque page : un accès révoqué ou expiré coupe la session aussitôt. Changer le mot de passe du portail, ou se déconnecter côté client, ferme aussi toutes les sessions déjà ouvertes avec cet accès.
- Avec un mot de passe, cinq erreurs bloquent l'accès un quart d'heure.
- Créer, prolonger, révoquer un accès, chaque ouverture de session, chaque document publié ou retiré et chaque signature sont écrits au journal d'audit. La signature apparaît aussi dans l'historique de la recette.

Le portail est une page à part (`/portail`) : le client n'a ni menu, ni onglets, ni moyen d'aller voir ailleurs dans l'application. Il garde le choix de la langue (français ou anglais) et du thème clair ou sombre.
