# Comptes du domaine avec RADIUS

Mind Mapper peut laisser les personnes de l'entreprise se connecter avec leur compte habituel, celui de l'Active Directory ou d'un autre annuaire. L'application ne parle pas à l'annuaire directement : elle pose la question à un serveur RADIUS (Windows NPS, FreeRADIUS, privacyIDEA, une appliance MFA…), qui répond oui ou non. C'est en option, coupé à l'installation, et les comptes locaux continuent de fonctionner à côté.

Tout se règle dans l'onglet **RADIUS**, réservé aux administrateurs.

<img src="captures/clair/radius-test.png" alt="Résultat d'un test RADIUS : Access-Accept, Message-Authenticator valide, preuve MS-CHAPv2 vérifiée, groupes et attributs renvoyés par le serveur" width="640">

## Ce qu'il faut préparer côté serveur

1. Déclarer Mind Mapper comme client RADIUS, avec l'adresse IP du serveur Mind Mapper et un secret partagé long (32 caractères ou plus, tirés au hasard).
2. Laisser passer l'UDP 1812 du serveur Mind Mapper vers le serveur RADIUS.
3. Choisir la méthode d'authentification acceptée par la stratégie réseau :
   - avec **Windows NPS** et l'Active Directory, MS-CHAPv2 est le choix habituel ;
   - avec **FreeRADIUS** adossé à un LDAP, ou avec un serveur d'OTP comme privacyIDEA, c'est PAP (le serveur a besoin du mot de passe pour le vérifier lui-même).
4. Pour piloter les droits, faire renvoyer un attribut **Class** (ou **Filter-Id**) qui dépend du groupe AD, par exemple `mm-admins` pour les administrateurs de l'application.

## Les réglages

**Serveurs.** Jusqu'à quatre, essayés dans l'ordre. Le suivant n'est interrogé que si le précédent ne répond pas dans le délai ; un refus du premier est définitif, on ne retente pas le mot de passe ailleurs. Le secret partagé est chiffré dans la base avec une clé qui n'y est pas (voir plus bas) et n'est jamais réaffiché : laisser le champ vide garde celui qui est enregistré, même si on change l'ordre des serveurs.

**Méthode.** PAP, CHAP, MS-CHAP v1, MS-CHAPv2, EAP-MD5 ou EAP-MSCHAPv2. Avec MS-CHAPv2 (et sa version EAP), l'application vérifie aussi la réponse du serveur : un serveur qui dit « oui » sans prouver qu'il connaît le mot de passe est traité comme un refus.

**Message-Authenticator.** L'application en met un dans chaque demande et, par défaut, refuse les réponses qui n'en ont pas. C'est la parade à l'attaque BlastRADIUS (CVE-2024-3596), qui permet à quelqu'un placé sur le chemin de transformer un refus en acceptation. Un serveur à jour l'envoie. Si le vôtre est ancien, le test le dira, et vous pourrez décocher la case en attendant sa mise à jour.

**Domaines routés.** On y met `corp.local`, par exemple : quiconque tape `jdupont@corp.local` passe par RADIUS. Liste vide, tout identifiant qui n'a pas de compte local passe par RADIUS. Le nom envoyé au serveur peut rester tel quel, perdre le domaine (`jdupont`) ou prendre le format Windows (`CORP\jdupont`).

**Création des comptes.** Par défaut, le compte est créé dans Mind Mapper à la première connexion réussie, comme simple utilisateur (ou administrateur si la case est cochée). Sans création automatique, seuls les comptes du domaine préparés dans l'onglet **Comptes** (case « Compte du domaine ») peuvent entrer. Un compte du domaine n'a pas de mot de passe dans l'application : il se change dans l'annuaire, et le bouton de réinitialisation n'apparaît pas pour lui.

**Groupes.** Chaque règle associe une valeur reçue dans Class ou Filter-Id au rôle administrateur. S'il existe au moins une règle, le rôle est recalculé à chaque connexion : quelqu'un retiré du groupe AD perd les droits d'administration à sa connexion suivante. La liste « valeurs exigées » ferme la porte à ceux qui ne reçoivent aucune des valeurs indiquées.

## Double authentification

Deux mécanismes, qui se cumulent.

**Le second facteur du serveur RADIUS.** Si le serveur répond par un Access-Challenge (code SMS, jeton OTP, notification à valider), l'écran de connexion affiche sa question et lui renvoie la réponse. L'échange est repris là où il s'était arrêté grâce à un jeton chiffré, valable trois minutes et lié à l'identifiant saisi. Plusieurs questions à la suite sont possibles.

**Le TOTP de l'application.** Une personne connectée par RADIUS peut activer le TOTP de Mind Mapper comme n'importe qui ; il est alors demandé en plus du mot de passe du domaine. La case « Exiger aussi le TOTP de l'application » le rend obligatoire pour tous les comptes du domaine, qui doivent le configurer à leur prochaine connexion.

## Tester depuis l'interface

La carte **Tester RADIUS**, sous les réglages, envoie une vraie demande avec un identifiant et un mot de passe de test, soit aux serveurs enregistrés (dans l'ordre, comme à la connexion), soit à un autre serveur qu'on saisit avec son secret. On peut choisir la méthode et le délai le temps de l'essai.

Le résultat montre la réponse (Access-Accept, Access-Reject, Access-Challenge ou pas de réponse), le serveur qui a répondu et ceux qui ont été essayés, le nom envoyé, la durée, l'état du Message-Authenticator, la preuve MS-CHAPv2, les groupes lus et ce que donnerait une vraie connexion (autorisée ou non, administrateur ou non), puis la liste des attributs renvoyés. Les clés de chiffrement MPPE sont masquées. Si le serveur pose une question, un champ permet d'y répondre pour aller au bout de l'essai.

Pas de réponse du tout veut souvent dire un secret partagé faux : la plupart des serveurs ignorent sans rien dire une demande signée avec un autre secret. Viennent ensuite le pare-feu, le port et la déclaration du client sur le serveur.

Chaque essai est inscrit au journal d'audit (serveur, méthode, identifiant, résultat), jamais le mot de passe.

## Sécurité

- **Force brute.** Les règles des comptes locaux s'appliquent telles quelles : cinq échecs bloquent l'identifiant, vingt échecs bloquent l'adresse IP. Un identifiant bloqué n'est plus transmis au serveur RADIUS du tout, si bien qu'un attaquant ne peut pas verrouiller les comptes AD en martelant l'écran de connexion de Mind Mapper.
- **Serveur muet.** Si aucun serveur ne répond, la connexion échoue avec un message clair, sans compter d'échec contre la personne, et l'événement part au journal (« RADIUS injoignable »).
- **Accès de secours.** Un compte local garde toujours la priorité, même si son adresse est dans un domaine routé vers RADIUS. Gardez au moins un administrateur local avec son TOTP : c'est votre porte d'entrée le jour où le serveur RADIUS tombe. L'onglet RADIUS affiche une alerte s'il n'y en a plus.
- **Clé de chiffrement.** L'installation crée `MM_SECRET_KEY` dans `/etc/mind-mapper/api.env` (lisible par root et le groupe mindmapper seulement), une seule fois, et la garde lors des mises à jour. Une copie de la base seule ne donne pas les secrets partagés. Si la clé est perdue ou changée, il suffit de ressaisir les secrets dans l'onglet RADIUS.
- **Journal.** Changements de réglages (avant/après, sans les secrets), essais, seconds facteurs demandés, serveurs injoignables et changements de rôle venus des groupes apparaissent dans la carte Sécurité de l'onglet Serveur.

## Ce qui n'est pas pris en charge

PEAP, EAP-TTLS et EAP-TLS ne sont pas proposés. Ils emballent l'échange dans un tunnel TLS pensé pour le 802.1X des postes et du wifi, et EAP-TLS demande un certificat client par personne : rien de tout cela n'a de sens pour une application web dont le lien avec le serveur RADIUS est déjà protégé par le Message-Authenticator. Si votre stratégie NPS n'accepte que PEAP, ajoutez-lui une seconde stratégie, limitée au client Mind Mapper, qui accepte MS-CHAPv2.

La comptabilité RADIUS (Accounting, port 1813) n'est pas envoyée : les connexions sont déjà tracées dans le journal d'audit de l'application. RadSec (RADIUS sur TLS) n'est pas encore géré.

Il n'existe pas de « MS-CHAP v3 » : les versions publiées sont MS-CHAP v1 (RFC 2433) et v2 (RFC 2759), toutes les deux disponibles.

## Vérifié avec

Chaque méthode est testée à chaque modification du code, contre un faux serveur écrit pour les tests (refus, serveur muet, mauvais secret, réponse sans Message-Authenticator, fausse preuve MS-CHAPv2, second facteur) et contre un vrai FreeRADIUS 3.2 installé dans la CI. Les calculs MS-CHAP sont vérifiés avec les valeurs d'exemple des RFC 2433 et 2759.

---

© 2026 Guy SOW / LAB-INF0. Contact : contact@thetekitpro.fr
