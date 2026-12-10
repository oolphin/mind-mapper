Avec la connexion unique, on entre dans Mind Mapper avec le compte de son organisation, sans mot de passe de plus à retenir. Deux protocoles sont pris en charge :

- **OpenID Connect** : Entra ID (Azure AD), Keycloak, Google Workspace, Okta, Authentik, LemonLDAP::NG… ;
- **SAML 2.0** : ADFS, Shibboleth, Keycloak, LemonLDAP::NG, et la plupart des fournisseurs d'identité d'entreprise.

C'est en option. Les comptes locaux et les comptes [RADIUS](RADIUS) continuent de fonctionner à côté, et on peut déclarer jusqu'à huit fournisseurs. Tout se règle dans l'onglet **SSO**, réservé aux administrateurs.

<img src="https://raw.githubusercontent.com/oolphin/mind-mapper/main/docs/captures/clair/connexion-sso.png" alt="Écran de connexion avec le bouton « Se connecter avec Annuaire Démo » au-dessus du formulaire mot de passe" width="720">

## Avant de commencer

Renseignez l'**adresse publique de l'application** en haut de l'onglet, par exemple `https://planning.corp.fr`. Elle sert à fabriquer les adresses de retour qu'on déclare chez le fournisseur ; si elle est vide, l'application prend l'adresse avec laquelle vous êtes connecté. Le SSO exige HTTPS, sauf sur `localhost` pour les essais.

Chaque fournisseur a un **identifiant** court (`entra`, `keycloak`, `adfs`…). Il apparaît dans les adresses de retour : changez-le avant de déclarer l'application chez le fournisseur, pas après.

<img src="https://raw.githubusercontent.com/oolphin/mind-mapper/main/docs/captures/clair/sso-admin.png" alt="Onglet SSO : fournisseur OpenID Connect « Annuaire Démo », adresse de redirection à copier, règles de groupes vers administrateur et équipe, vérification réussie" width="640">

## OpenID Connect

Le bloc « À déclarer chez le fournisseur » donne l'adresse de redirection, de la forme `https://planning.corp.fr/api/auth/sso/<identifiant>/callback`, avec un bouton pour la copier.

Côté Mind Mapper, il faut l'**émetteur** (issuer), l'**identifiant client** et, sauf client public, le **secret client**. L'application lit le reste dans le document de découverte du fournisseur (`/.well-known/openid-configuration`). Le secret est chiffré dans la base et n'est jamais réaffiché : laisser le champ vide garde celui qui est enregistré.

Quelques repères selon le fournisseur :

- **Entra ID** : dans « Inscriptions d'applications », créez une application de type Web avec l'adresse de redirection, puis un secret client. L'émetteur est `https://login.microsoftonline.com/<id du tenant>/v2.0`. Pour recevoir les groupes, ajoutez la revendication `groups` dans « Configuration du jeton » ; Entra envoie alors les identifiants des groupes (des GUID), c'est donc eux qu'on met dans les règles.
- **Keycloak** : créez un client OpenID Connect avec « Client authentication » activé et l'adresse de redirection dans « Valid redirect URIs ». L'émetteur est `https://keycloak.corp.fr/realms/<royaume>`. Pour les groupes, ajoutez au client un mapper « Group Membership » nommé `groups`, sans le chemin complet si vous préférez des noms courts.
- **Google Workspace** : l'émetteur est `https://accounts.google.com`. Google n'envoie pas de groupes : on passe par la création de compte et on règle les droits à la main.

L'application utilise toujours le flux « authorization code » avec PKCE, vérifie la signature du jeton d'identité avec les clés publiées par le fournisseur, et contrôle l'émetteur, l'audience, la date d'expiration et le nonce. L'adresse e-mail n'est reprise que si le fournisseur la dit vérifiée.

Les noms des revendications (identifiant, e-mail, nom, groupes) se changent dans « Revendications lues dans le jeton » si votre fournisseur ne suit pas les noms habituels. Un chemin pointé comme `realm_access.roles` marche aussi.

## SAML 2.0

Le bloc « À déclarer chez le fournisseur » donne l'identifiant de l'application (entity ID), l'adresse de réception des réponses (ACS, `…/api/auth/sso/<identifiant>/acs`) et un lien vers les métadonnées de Mind Mapper, que beaucoup de fournisseurs savent lire directement.

Dans l'autre sens, le plus simple est de coller les **métadonnées du fournisseur** (le XML, ou son adresse) dans « Importer les métadonnées » : l'application en tire l'entity ID, l'adresse de connexion et le certificat de signature. On peut aussi les remplir à la main.

- **ADFS** : ajoutez une approbation de partie de confiance à partir des métadonnées de Mind Mapper. Dans les règles d'émission, envoyez au minimum l'adresse e-mail en NameID, et les groupes dans l'attribut `http://schemas.microsoft.com/ws/2008/06/identity/claims/role` ou `…/claims/groups`. Les métadonnées d'ADFS sont à `https://adfs.corp.fr/FederationMetadata/2007-06/FederationMetadata.xml`.
- **Keycloak** : créez un client SAML dont le Client ID est l'entity ID de Mind Mapper, avec l'ACS en « Assertion Consumer Service POST Binding URL ». Laissez « Sign assertions » activé et le chiffrement des assertions désactivé. Les métadonnées sont à `https://keycloak.corp.fr/realms/<royaume>/protocol/saml/descriptor`.

La réponse doit être signée (la réponse entière ou l'assertion), en SHA-256 ou mieux. SHA-1 est refusé par défaut ; une case permet de l'accepter le temps de mettre à jour un vieux fournisseur. L'application vérifie aussi le destinataire, l'audience, les dates de validité et que la réponse correspond bien à une demande partie d'ici.

Ce qui n'est pas pris en charge, pour l'instant :

- les assertions chiffrées (elles sont refusées, désactivez le chiffrement côté fournisseur : le transport est déjà en HTTPS) ;
- la connexion lancée depuis le portail du fournisseur (« IdP-initiated ») : il faut partir du bouton de Mind Mapper ;
- la signature des demandes envoyées au fournisseur ;
- la déconnexion unique (se déconnecter de Mind Mapper ne ferme pas la session chez le fournisseur).

## Les comptes

**Un compte local n'est jamais ouvert par le SSO**, même si l'adresse e-mail est la même. Le compte administrateur local reste donc toujours l'accès de secours : si le fournisseur tombe ou si un réglage est faux, on se connecte avec son mot de passe comme avant. Il en va de même pour les comptes RADIUS.

À la première connexion, la personne est retrouvée par l'identifiant que le fournisseur lui donne. Si elle n'est pas encore connue :

- avec **« Créer le compte à la première connexion réussie »**, le compte est créé (ou un intervenant sans connexion qui a la même adresse reçoit son accès) ;
- sans, seuls les comptes préparés dans l'onglet **Comptes** avec la case « Compte SSO » peuvent entrer.

Un compte SSO n'a pas de mot de passe dans l'application : le bouton de réinitialisation n'apparaît pas pour lui, et le changement de mot de passe se fait chez le fournisseur. Pour les actions sensibles qui demandent normalement de retaper son mot de passe, il suffit de s'être connecté par le SSO dans les dix dernières minutes ; sinon, on se reconnecte.

La **double authentification** des comptes locaux ne change pas. Pour les comptes SSO, c'est en général le fournisseur qui la demande ; si vous voulez en plus le code TOTP de l'application, cochez « Exiger aussi le TOTP de l'application après le SSO ». Quelqu'un qui n'a pas encore configuré son TOTP le fera à sa première connexion.

## Groupes, rôles et équipes

Chaque règle part d'une valeur de groupe reçue du fournisseur et dit ce qu'elle donne :

- **Administrateur** : le rôle administrateur de l'application ;
- **une équipe**, avec le rôle manager ou membre dans cette équipe (voir [Équipes](Équipes)).

Les règles sont rejouées à chaque connexion. S'il existe au moins une règle « Administrateur », le rôle est recalculé : quelqu'un retiré du groupe perd les droits d'administration à sa connexion suivante. Pour les équipes, la personne est ajoutée ; elle n'en est retirée que si la case « Retirer des équipes les personnes qui n'ont plus le groupe » est cochée, et jamais si elle est le dernier manager de l'équipe.

La liste **« Groupes exigés pour entrer »** ferme la porte à ceux qui n'ont aucun des groupes indiqués, même s'ils sont connus du fournisseur.

## Tester avant d'ouvrir

Deux boutons sous chaque fournisseur :

- **Vérifier la configuration** contacte le fournisseur et liste ce qui va et ce qui ne va pas : découverte, algorithmes, clés publiques, PKCE pour OpenID Connect ; certificat (avec sa date d'expiration), adresse de connexion et algorithmes pour SAML. Rien n'est enregistré.
- **Essai complet avec un compte** fait un vrai aller-retour chez le fournisseur, avec le compte de votre choix (ouvrez une fenêtre de navigation privée si vous voulez en prendre un autre que le vôtre). Au retour, l'application affiche ce qu'elle a reçu (identifiant, adresse, nom, groupes) et ce qu'elle en ferait : compte retrouvé, lié ou créé, droits d'administration, équipes. L'essai ne crée rien, n'ouvre aucune session et ne change aucun droit.

<img src="https://raw.githubusercontent.com/oolphin/mind-mapper/main/docs/captures/clair/sso-essai.png" alt="Résultat d'un essai complet : identité reçue, groupes mm-admins et reseau, décision « compte créé », administrateur, équipe Infra Nantes" width="640">

Faites l'essai avant de cocher « Proposer ce fournisseur à la connexion » : tant que la case est décochée, le bouton n'apparaît pas sur l'écran de connexion.

## L'écran de connexion

Chaque fournisseur actif a son bouton. Si vous avez renseigné des domaines, ils s'affichent en petit sous le nom (« @corp.fr »), ce qui aide quand il y a plusieurs fournisseurs. Avec **« Mettre les boutons SSO en avant »**, l'écran ne montre que les boutons, et le formulaire mot de passe reste à un clic (« Utiliser un compte local ») pour les comptes locaux et le compte de secours.

Si le fournisseur refuse, ou si la personne n'a pas le droit d'entrer, l'écran de connexion le dit simplement (groupe manquant, compte local existant, compte inconnu, compte désactivé). Un compte n'est lié qu'à un seul fournisseur : si un second fournisseur annonce la même adresse e-mail, la connexion est refusée (« compte déjà lié à une autre connexion unique »), pour qu'un fournisseur mal réglé ou compromis ne puisse pas prendre la main sur un compte existant. Un compte désactivé par un administrateur le reste, même si le fournisseur continue de l'accepter.

Côté SAML, seules les réponses à une demande partie de Mind Mapper sont acceptées, et une même assertion ne sert qu'une fois. Le détail est dans le journal d'audit, onglet Sécurité.

## Journal

Chaque connexion SSO, chaque refus, chaque compte créé ou lié et chaque changement de rôle ou d'équipe dû aux règles est écrit au journal d'audit, avec le fournisseur. Les modifications des réglages SSO aussi.
