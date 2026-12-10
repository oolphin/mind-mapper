Mind Mapper contient des plans d'adressage, des matrices de flux et des procédures d'intervention. Ce sont exactement les documents qu'un attaquant cherche avant de s'en prendre à un réseau. Ce guide décrit ce qui protège l'application, comment le régler, et comment gérer le certificat HTTPS depuis l'onglet **Serveur**.

## Connexion et force brute

Deux compteurs travaillent en parallèle, tous les deux tenus en base de données pour que les processus de l'API partagent la même vision.

**Par identifiant.** Après 5 échecs sur une même adresse de connexion, elle est bloquée 15 minutes. Tant qu'aucune connexion ne réussit, chaque nouvel échec relance le blocage, et la durée double à chaque nouvelle série de 5 : 30 minutes, puis une heure, et ainsi de suite jusqu'à 24 heures. Une adresse qui n'existe pas est traitée exactement comme une vraie : la réponse et le blocage sont identiques, ce qui empêche de deviner quels comptes existent.

**Par adresse IP.** Si une même adresse IP accumule 20 échecs en 15 minutes, quels que soient les comptes visés, elle est bloquée 30 minutes. C'est la parade contre la pulvérisation de mots de passe (un mot de passe courant essayé sur beaucoup de comptes).

Pendant un blocage, l'API répond 429 avec un en-tête `Retry-After`, sans même vérifier le mot de passe.

Les ressaisies de mot de passe comptent comme des tentatives de connexion : changement de mot de passe, activation ou retrait du TOTP, export de la clé privée. Si quelqu'un profite d'une session laissée ouverte pour deviner le mot de passe, le compte se bloque et toutes ses sessions sont fermées.

Derrière nginx, une deuxième barrière limite la page de connexion à 10 requêtes par minute et par adresse. Caddy n'a pas de limiteur intégré, l'API suffit dans ce cas.

**Où voir et lever un blocage.** Onglet Serveur, carte Sécurité : comptes et identifiants verrouillés avec le temps restant, le nombre d'échecs et la dernière adresse, adresses bloquées, bouton Déverrouiller, et les 200 derniers événements de sécurité. Dans l'onglet Comptes, le bouton Déverrouiller fait la même chose pour un compte. L'historique complet, avec filtres et export, est dans l'onglet Journaux.

**Les seuils se règlent dans l'interface** (nombre d'échecs, durée, progression, verrouillage jusqu'à déblocage par un administrateur, alerte aux administrateurs). Les valeurs ci-dessus sont celles d'origine. Tout est décrit dans [Journaux et verrouillage](Journaux-et-verrouillage).

## Mots de passe

Douze caractères au minimum, et au moins trois types de caractères parmi minuscules, majuscules, chiffres et symboles. Ça ne suffit pas à lui seul : « Soleil2025! » coche toutes les cases et tombe pourtant en quelques secondes, parce que les outils de cassage commencent par les mots courants suivis d'une année et d'un point d'exclamation.

Chaque nouveau mot de passe est donc comparé à deux listes livrées avec l'application, sans aucun accès à Internet :

- environ 73 000 mots de passe de 12 caractères et plus, vus tels quels dans les grandes fuites ;
- environ 55 000 mots qui servent de base aux mots de passe les plus courants (prénoms, villes, « azerty », « motdepasse »…). Avant la comparaison, on retire les chiffres et symboles du début et de la fin, et on défait les substitutions habituelles : 0 pour o, @ pour a, 3 pour e, 1 pour i, $ pour s. « P@ssw0rd-1234 », « Marseille13!! » et « 4zerty-2024!! » sont refusés. Une vraie phrase de passe comme « Ma-chèvre-grimpe-au-toit-7 » passe sans problème.

Le nom de l'application et l'identifiant de la personne sont refusés aussi, ainsi que les mots que l'administrateur ajoute dans la politique des comptes (nom de la société, des sites, du produit).

En option, l'administrateur peut demander une vérification de plus auprès de [Have I Been Pwned](https://haveibeenpwned.com/Passwords). Seuls les 5 premiers caractères de l'empreinte SHA-1 du mot de passe partent sur Internet, le service renvoie toutes les empreintes qui commencent pareil et la comparaison se fait sur le serveur. Ni le mot de passe ni son empreinte complète ne sortent. Si le service ne répond pas, le changement de mot de passe n'est pas bloqué : le contrôle hors ligne a déjà eu lieu.

Il n'y a pas d'expiration périodique des mots de passe. Les recommandations actuelles de l'ANSSI et du NIST vont dans ce sens : forcer un changement tous les 90 jours pousse vers « Printemps2026! » puis « Ete2026! ». On change un mot de passe quand on a une raison de le faire.

La liste se reconstruit avec `api/scripts/liste_mots_de_passe.py`, à partir des listes publiques de [SecLists](https://github.com/danielmiessler/SecLists) (licence MIT).

## Politique des comptes

Dans l'onglet Serveur, la carte Sécurité commence par la politique des comptes. L'administrateur y règle :

- la longueur minimale des mots de passe (12 au moins) ;
- les mots interdits dans les mots de passe ;
- la vérification auprès de Have I Been Pwned ;
- la double authentification imposée aux administrateurs, ou à tous les comptes ;
- l'alerte de connexion depuis une adresse inhabituelle (active par défaut).

Enregistrer demande de ressaisir son mot de passe, et son code TOTP s'il est actif : assouplir la sécurité ne doit pas être possible à quelqu'un qui a seulement trouvé une session ouverte. Chaque changement est inscrit au journal avec l'avant et l'après.

Quand la double authentification devient obligatoire, les comptes concernés qui ne l'ont pas encore doivent la configurer dès leur prochaine action, sans attendre de se reconnecter. Décocher la case ensuite ne retire pas l'obligation à ceux qui l'ont déjà reçue : il faut alors qu'ils l'activent, ou qu'un administrateur passe par l'accès de secours.

## Mes sessions et connexions inhabituelles

En cliquant sur son nom en haut à droite, chacun voit la liste des appareils connectés à son compte : navigateur, système, adresse IP, date d'ouverture et dernière activité. Un bouton ferme une session précise, un autre ferme toutes les autres d'un coup. C'est le bon réflexe après avoir oublié de se déconnecter sur un poste partagé.

Quand un compte se connecte depuis une adresse IP qu'il n'a pas utilisée ces 90 derniers jours, la personne reçoit une notification dans la cloche, et par mail ou Teams si elle a choisi ces canaux. Le message donne l'adresse, l'heure et le navigateur, et rappelle quoi faire si ce n'était pas elle. L'événement apparaît aussi dans la carte Sécurité. La toute première connexion d'un compte ne déclenche rien, puisqu'il n'a pas encore d'adresse habituelle.

## Double authentification

Chaque utilisateur l'active lui-même en cliquant sur son nom en haut à droite : il ressaisit son mot de passe, scanne le QR code avec son application (FreeOTP, Aegis, KeePassXC, Google Authenticator…) et confirme avec un premier code. Un code déjà utilisé est refusé, même s'il est encore dans sa fenêtre de validité.

Le premier administrateur, celui que crée l'installation, n'a pas le choix : juste après avoir remplacé son mot de passe provisoire, il doit configurer la double authentification avant d'accéder à quoi que ce soit. L'API refuse toute autre action (`mfa_enrollment_required`) tant que ce n'est pas fait. L'accès de secours (`mind-mapper-secours`) remet cette obligation si le compte n'a plus de TOTP actif.

Le secret TOTP de chaque compte est chiffré dans la base avec `MM_SECRET_KEY`, la même clé que le secret RADIUS. Une sauvegarde de la base égarée, ou une lecture de la base par un autre moyen, ne suffit donc pas à générer les codes. Les secrets enregistrés avant cette protection sont chiffrés par la mise à jour, ou à la connexion suivante de leur titulaire. Si `MM_SECRET_KEY` venait à changer, les secrets deviendraient illisibles et chacun devrait réactiver sa double authentification : gardez `/etc/mind-mapper/api.env` dans vos sauvegardes.

La carte Sécurité affiche en rouge la liste des administrateurs qui ne l'ont pas encore activée. Si quelqu'un perd son téléphone, un administrateur peut retirer la double authentification de son compte depuis l'onglet Comptes ; ses sessions sont fermées au passage.

## Administrateur bloqué : l'accès de secours

Si plus aucun administrateur ne peut se connecter (mot de passe oublié, téléphone perdu, compte bloqué), la seule issue est la commande `sudo mind-mapper-secours`, sur le serveur, en root. Elle choisit le compte, remplace le mot de passe, retire le TOTP si besoin, lève les blocages et ferme les sessions, avec un récapitulatif à valider et un retour possible à chaque question. Rien de tout ça n'est accessible depuis le web. Chaque passage est inscrit au journal d'audit et ressort en rouge dans la carte Sécurité. Le mode d'emploi complet est dans [Accès de secours](Accès-de-secours).

<picture><source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/oolphin/mind-mapper/main/docs/captures/sombre/acces-secours-terminal.png"><img src="https://raw.githubusercontent.com/oolphin/mind-mapper/main/docs/captures/clair/acces-secours-terminal.png" alt="L'assistant mind-mapper-secours lancé en root sur le serveur" width="640"></picture>

## Comptes du domaine (RADIUS)

Les comptes du domaine passent par les mêmes protections que les comptes locaux : blocage après cinq échecs, blocage de l'adresse IP, journal. Un identifiant bloqué n'est pas transmis au serveur RADIUS, ce qui protège aussi les comptes AD contre un verrouillage provoqué depuis Mind Mapper. Chaque demande porte un Message-Authenticator et les réponses sans lui sont refusées par défaut (BlastRADIUS, CVE-2024-3596). Le secret partagé est chiffré dans la base avec `MM_SECRET_KEY`, rangée dans `/etc/mind-mapper/api.env`. Tout est expliqué dans [RADIUS](RADIUS).

## Sessions

- Une session se ferme après 60 minutes sans activité, et au bout de 10 heures dans tous les cas.
- 5 sessions ouvertes au plus par compte : la plus ancienne est fermée à la sixième connexion.
- Le cookie est `HttpOnly`, `Secure`, `SameSite=Strict` et préfixé `__Host-`, ce qui interdit à un sous-domaine de le poser ou de le remplacer.
- Toute écriture exige le jeton CSRF de la session. Une requête d'écriture dont l'en-tête `Origin` désigne un autre site est refusée avant même d'arriver à la route.

Après la mise à jour qui introduit le préfixe `__Host-`, chacun doit se reconnecter une fois.

### Et si le cookie est volé quand même ?

Un script de la page ne peut pas lire le cookie, et un autre site ne peut pas le faire envoyer. Reste le vol sur le poste lui-même : un logiciel malveillant qui copie les cookies du navigateur, une sauvegarde de profil qui traîne. Trois réglages, dans **Serveur → Sécurité → Politique des comptes**, rubrique *Sessions et vol de cookie*, réduisent ce qu'on peut en faire :

- **Fermer la session si le navigateur change.** Activé par défaut. La session retient le navigateur qui l'a ouverte ; un cookie rejoué depuis un autre navigateur ferme la session sur-le-champ, pour le voleur comme pour son titulaire, qui n'a qu'à se reconnecter.
- **Lier la session à l'adresse IP.** Coupé par défaut, parce que les portables, la 4G et certains VPN changent d'adresse en cours de journée. « Au même réseau » tolère un changement à l'intérieur d'un /24 (IPv4) ou d'un /64 (IPv6), « à la même adresse exacte » ne tolère rien.
- **Renouveler le jeton de session.** Toutes les 15 minutes par défaut, le navigateur reçoit un nouveau jeton et l'ancien cesse de fonctionner 90 secondes plus tard (le temps que les requêtes déjà parties arrivent). Un cookie copié ne sert donc pas longtemps.

Une session refusée pour l'une de ces raisons est notée « Session refusée (cookie réutilisé ailleurs) » dans les événements de sécurité, avec les deux adresses.

### Confirmation des actions sensibles

Même avec un cookie valide, les modifications qui touchent à la sécurité de l'installation demandent que la personne se soit authentifiée depuis moins de 10 minutes sur cette session : comptes, RADIUS, SSO, réglages, port d'écoute, certificat, moteur de dessin, canaux de notification, modèles d'export. Au-delà, une petite fenêtre demande le mot de passe (et le code TOTP s'il est actif) ou la clé d'accès, puis l'action reprend toute seule. La lecture, elle, reste libre.

## Clés d'accès (passkeys)

Chacun peut enregistrer une ou plusieurs clés d'accès dans **Mon compte → Mes clés d'accès** : le téléphone, Windows Hello, Touch ID ou une clé de sécurité USB. La connexion se fait ensuite avec le bouton « Se connecter avec une clé d'accès », sans identifiant ni mot de passe : l'appareil demande l'empreinte, le visage ou son code de déverrouillage.

Une clé d'accès vaut mot de passe et double authentification réunis, et elle ne fonctionne que sur l'adresse de Mind Mapper : une fausse page de connexion ne peut rien en tirer. Le serveur ne garde que la clé publique. Ajouter ou retirer une clé demande une authentification récente, et chaque ajout ou retrait est journalisé. Dix clés au plus par compte.

Dans la politique des comptes, l'administrateur peut couper les clés d'accès pour toute l'installation, ou décider qu'**un administrateur qui a une clé d'accès ne peut plus se connecter par mot de passe**. C'est la parade la plus solide contre l'hameçonnage des comptes d'administration. Gardez dans ce cas l'[accès de secours](Accès-de-secours) en tête : c'est lui qui sert si la clé est perdue.

L'adresse utilisée pour les clés est celle de `MM_DOMAIN` dans `/etc/mind-mapper/api.env`, à défaut la première origine autorisée. Changer de nom de domaine rend les clés existantes inutilisables : il faut les enregistrer de nouveau.

## Requêtes, injections et fichiers

- Taille maximale d'une requête : 2 Mo, 20 Mo pour les routes qui reçoivent un fichier (import de document, d'intervention ou de plan d'adressage). Le proxy coupe au-delà de 25 Mo.
- Limite de débit générale : 600 requêtes par minute et par adresse, pour chaque processus de l'API.
- Toutes les requêtes SQL passent par l'ORM avec des paramètres liés. Aucune chaîne SQL n'est construite à partir d'une saisie.
- L'API n'exécute aucune commande système. Le service root `mind-mapper-tls` lit dans la demande une action prise dans une liste fixe et, pour le port, un nombre ; le mot de passe d'un export de clé lui parvient dans un fichier, jamais en argument de commande.
- Les documents importés sont lus en mémoire : archives Office bornées une fois décompressées (200 Mo, 5 000 fichiers, et refus d'un taux de compression supérieur à 200 pour 1, signe d'une bombe de décompression), XML lu sans entités externes (defusedxml), nombre de lignes, colonnes et pages plafonné.
- Les modèles PowerPoint importés passent un contrôle plus strict encore : pas de macro, pas d'ActiveX, pas de lien vers un contenu extérieur, aucune DTD dans le XML.
- Exports Excel et CSV : un titre de tâche qui commence par `=`, `+`, `-` ou `@` reste du texte. Sans ça, un titre comme `=HYPERLINK("http://…")` deviendrait une formule active à l'ouverture du classeur (injection de formule). Les seules formules du classeur sont celles que Mind Mapper écrit lui-même pour les totaux et le tableau croisé.
- Rapport PDF : le moteur ne charge que les images intégrées au document. Aucune adresse réseau, aucun fichier du serveur ne peut être lu par ce biais.
- Notifications sortantes (Teams, webhook) : l'adresse est vérifiée à l'enregistrement puis, résolution DNS comprise, avant chaque envoi. L'envoi se connecte ensuite à l'adresse IP qui vient d'être contrôlée, sans résoudre le nom une seconde fois : un DNS qui changerait de réponse entre les deux (DNS rebinding) ne peut pas détourner la requête vers une machine interne. Le certificat HTTPS est vérifié pour le nom demandé. Le serveur lui-même (127.0.0.1, ::1, localhost), le link-local (dont 169.254.169.254) et le multicast sont toujours refusés ; le réseau privé, et toutes les plages non publiques comme 100.64.0.0/10, seulement sur autorisation de l'administrateur. HTTPS obligatoire hors réseau local, pas d'identifiants dans l'adresse, redirections non suivies, délai de 10 secondes. Le mot de passe SMTP n'est jamais renvoyé par l'API, et le journal du service n'écrit que l'hôte d'une adresse de webhook. Ces canaux sont fermés par défaut.
- L'interface affiche tout en texte : React échappe le contenu, aucun HTML fourni par un utilisateur n'est injecté dans la page, et la politique de sécurité du contenu (CSP) n'autorise que les scripts servis par Mind Mapper.

## Vérifications automatiques

Les vérifications des check-lists (ping, port TCP, page web, DNS) partent du serveur de l'application. Il devient donc une porte d'entrée vers le réseau interne, et c'est traité comme tel :

- **Pas de commande système.** Le ping passe par une socket ICMP « datagramme », celle que le noyau Linux ouvre à un utilisateur sans privilège ; le reste par les sockets de Python. Aucun shell, aucun `/bin/ping`, aucune saisie qui finit en argument de commande. La cible est validée avant tout : une adresse IP ou un nom d'hôte au format RFC 1123, rien d'autre.
- **Seulement les réseaux de l'intervention.** La cible est résolue, puis chaque adresse obtenue doit appartenir à un réseau du plan d'adressage de l'intervention (ancien ou nouveau) ou à un réseau ajouté par l'administrateur. Si un nom renvoie une seule adresse en dehors, tout est refusé. Le refus est expliqué à l'écran et aucun paquet ne part.
- **Pas de réseau fourre-tout dans le plan d'adressage.** Le plan d'adressage est écrit par le chef de projet. Un réseau plus large qu'un /8 en IPv4 (ou un /32 en IPv6), comme 0.0.0.0/1, n'est pas pris en compte pour les vérifications : il ouvrirait tout le réseau, voire Internet. L'administrateur peut toujours ajouter lui-même un grand réseau dans les réglages s'il en a vraiment besoin.
- **Toujours refusé**, même si l'administrateur l'ajoute : la boucle locale (127.0.0.0/8, ::1), le lien local (169.254.0.0/16, donc l'adresse de métadonnées des clouds, et fe80::/10), le multicast, les adresses réservées et non spécifiées, y compris écrites en IPv6 (::ffff:127.0.0.1). Un réseau /0 est refusé dans les réglages.
- **Pas de détournement par le DNS.** La connexion se fait vers l'adresse qui a été contrôlée, jamais vers un nom résolu une seconde fois. Les pages web ne suivent pas les redirections et seule la ligne de statut est lue. Pour HTTPS, le certificat est vérifié ; s'il n'est pas reconnu, le résultat le dit (« certificat non reconnu ») mais la vérification de disponibilité reste valable.
- **Débit et durée bornés.** 30 vérifications par personne et par minute par défaut, délai d'attente de 3 secondes, 8 vérifications simultanées au plus par processus. Au-delà, l'API répond 429.
- **Droits.** Régler une vérification : chef de projet ou administrateur. La lancer : technicien, chef de projet ou administrateur. Un lecteur ne lance rien.
- **Journal.** Chaque réglage, retrait et lancement est inscrit au journal d'audit, avec la cible, l'adresse effectivement contactée et le résultat.

Tout se règle dans **Personnalisation > Vérifications automatiques** : activation, réseaux du plan d'adressage pris d'office ou non, réseaux en plus (un CIDR par ligne), débit et délai.

Pour le ping, le noyau doit autoriser le groupe du service dans `net.ipv4.ping_group_range`. La plupart des distributions l'ouvrent déjà à tout le monde ; sinon l'installateur ajoute le groupe `mindmapper` dans `/etc/sysctl.d/60-mind-mapper-ping.conf` (retiré à la désinstallation). Sans cela, les vérifications par ping disent « ping ICMP non autorisé pour le service », les autres marchent.

## Serveur et proxy

L'installateur applique ces réglages, et les remet à chaque mise à jour :

- **TLS.** TLS 1.2 et 1.3 uniquement. En TLS 1.2, seules les suites avec échange de clé éphémère et chiffrement authentifié sont proposées (ECDHE avec AES-GCM ou ChaCha20), ce qui correspond au profil « intermediate » de Mozilla. Pas de ticket de session, cache de session partagé.
- **nginx.** Version masquée, y compris sur le port 80. Délais courts pour l'envoi des en-têtes et du corps (contre les connexions lentes volontaires), 50 connexions simultanées au plus par adresse, fichiers cachés (`.git`, `.env`…) jamais servis.
- **API.** Compte système sans droits, écoute sur 127.0.0.1 seulement. Le service systemd ferme tout ce qui ne sert pas : système de fichiers en lecture seule sauf `/var/lib/mind-mapper`, pas de `/home`, pas de périphériques, aucune capacité, appels système filtrés, processus des autres comptes invisibles, pas de mémoire partagée ni de trousseau du noyau, pas de fichier core (il contiendrait des sessions en mémoire).
- **Service des certificats.** Il tourne en root parce qu'il doit écrire la configuration du proxy, de SELinux et du pare-feu, mais sans accès à `/home`, sans modules ni journaux du noyau, sans changement d'horloge, et sans pouvoir acquérir de nouveaux privilèges.

La note A ou A+ sur [SSL Labs](https://www.ssllabs.com/ssltest/) est atteignable dès que le certificat est signé par une autorité reconnue et que le serveur est joignable depuis Internet. Pour un serveur interne, `testssl.sh` donne le même diagnostic en local.

## Surveillance des dépendances et des CVE

Une bibliothèque sûre aujourd'hui peut recevoir une CVE la semaine prochaine sans que le code de Mind Mapper change. Deux mécanismes s'en occupent :

- **À chaque modification**, la CI lance Ruff, Bandit, Semgrep, pip-audit, npm audit et Trivy. Une PR qui introduit une dépendance vulnérable ne passe pas.
- **Chaque lundi matin**, le workflow « Sécurité » refait l'inventaire de ce qu'une installation neuve poserait ce jour-là, et le passe à pip-audit (bases PyPA et OSV), OSV-Scanner, npm audit, Trivy, puis gitleaks sur tout l'historique du dépôt pour repérer un secret qui aurait été publié par erreur. Il se lance aussi à la main depuis l'onglet Actions de GitHub.

Dependabot propose chaque semaine les mises à jour des bibliothèques Python et npm, et chaque mois celles des actions GitHub. Chaque proposition passe par la CI complète, installation sur les cinq distributions comprise.

Les versions minimales des bibliothèques sensibles (Starlette, h11, cryptography, pypdf, Pillow, fontTools) sont fixées au-dessus des derniers correctifs de sécurité connus. Même avec un vieux cache pip, l'installation ne peut pas retomber sur une version vulnérable.

Pour vérifier un serveur déjà installé :

```
sudo -u mindmapper /opt/mind-mapper/venv/bin/pip install pip-audit
sudo -u mindmapper /opt/mind-mapper/venv/bin/pip-audit
```

La mise à jour se fait comme d'habitude en relançant le fichier d'installation de la dernière version : il sauvegarde la base, installe les nouvelles versions et revient en arrière si un pas échoue.

## Audit de décembre 2026

Un audit complet a été mené en décembre 2026 : relecture du code selon l'OWASP Top 10 et l'ASVS (contrôle d'accès par objet, injections, SSRF, fichiers importés, CSRF, en-têtes, cookies, journalisation), scan des dépendances Python et npm, recherche de secrets dans tout l'historique, revue de l'installateur. Ce qui a été trouvé, par gravité :

**Élevée**

- Injection de formule dans l'export Excel : un titre de tâche commençant par `=` devenait une formule à l'ouverture du classeur. Corrigé, les titres restent du texte.

**Moyenne**

- Webhooks et Teams : le nom était résolu une fois pour le contrôle, une seconde fois pour l'envoi. Un DNS complice pouvait faire passer la requête vers une adresse interne entre les deux. Corrigé, l'envoi se connecte à l'adresse contrôlée.
- Webhooks : les plages non publiques qui ne sont pas « privées » au sens strict (100.64.0.0/10, 198.18.0.0/15…) étaient acceptées sans l'autorisation de l'administrateur. Corrigé.
- Vérifications automatiques : un chef de projet pouvait écrire un réseau très large dans son plan d'adressage (0.0.0.0/1) et s'en servir pour sonder n'importe quelle adresse. Corrigé, ces réseaux ne comptent plus.
- Secrets TOTP en clair dans la base. Corrigé, ils sont chiffrés.
- Contrôle des mots de passe limité à quelques mots de passe évidents. Remplacé par la comparaison hors ligne décrite plus haut.

**Faible**

- Archives Office importées : pas de limite sur le nombre de fichiers ni sur le taux de compression. Ajoutées.
- nginx : suites TLS 1.2 laissées aux valeurs par défaut de la distribution, version affichée sur le port 80. Corrigé.
- Durcissement systemd complété pour l'API et pour le service des certificats.
- Pas de scan planifié des dépendances. Ajouté, avec Dependabot.

**Ajouts**

- Politique des comptes réglable depuis l'interface, double authentification imposable.
- « Mes sessions » et fermeture des sessions à distance.
- Alerte de connexion depuis une adresse inhabituelle.

**Rien à signaler** sur le contrôle d'accès (chaque route vérifie que l'objet appartient bien à l'intervention de l'URL), les injections SQL (aucune requête construite à la main), les commandes système (aucune), le XSS (aucun HTML injecté, CSP stricte), la CSRF, les cookies, la limitation de débit et le journal d'audit. Aucune dépendance vulnérable connue au moment de l'audit, aucun secret dans l'historique du dépôt.

### Deuxième passe, 10 décembre 2026

Une seconde relecture a porté sur ce qui a été ajouté depuis : dessin et aide extérieure, journaux, SSO et portail client, équipes, demandes de changement, recette. Axes suivis : injections (SQL, commandes, formules, SSRF), élévation de privilèges entre équipes, interventions et portail, XSS, force brute, usurpation, rétro-ingénierie des services root, vol de cookie.

**Élevée**

- Équipes : un manager pouvait ajouter n'importe quel compte à son équipe, et s'en servir pour lire ses temps et ses absences ou les saisir à sa place. Désormais une personne qui se connecte reçoit une **invitation** et ne rejoint l'équipe qu'en l'acceptant (voir [Équipes](Équipes)). Les intervenants sans connexion s'ajoutent toujours directement.
- Demandes de changement : le demandeur pouvait se désigner comme approbateur, et n'importe quel membre faire passer un changement « standard » sans approbation. Le demandeur ne peut plus approuver son propre changement, seul un chef de projet choisit les approbateurs, et seul lui peut lancer un changement standard pré-approuvé.
- Recette : même règle des quatre yeux. Celui qui demande la recette ne peut plus la valider.
- SSO : un compte déjà lié à un fournisseur pouvait être repris par un second fournisseur qui annonçait la même adresse e-mail. Refusé désormais (« compte déjà lié à une autre connexion unique »).
- Service root des certificats : il suivait les liens symboliques posés dans son dossier d'échange. Un accès au compte `mindmapper` permettait de lui faire écraser ou lire un fichier de root. Le dossier `/var/lib/mind-mapper` appartient maintenant à root (groupe `mindmapper`), les fichiers sont lus sans suivre les liens et écrits sous un nom temporaire puis renommés.

**Moyenne**

- Service root des journaux : même course sur son fichier de réponse. Corrigé de la même façon.
- Aide extérieure au dessin : un service personnel à adresse libre pouvait viser une machine du réseau interne ou le service de métadonnées du cloud. L'adresse est contrôlée puis la connexion épinglée sur l'IP vérifiée, comme pour les webhooks ; les adresses de métadonnées (AWS, Azure, Alibaba, GCP) sont toujours refusées.
- Vérifications automatiques : un plan d'adressage en /8 servait encore à sonder tout un réseau. Les réseaux plus larges qu'un /16 (IPv4) ou un /48 (IPv6) sont ignorés par défaut. Le seuil se règle dans **Personnalisation → Vérifications**.
- SSO : la connexion unique réactivait un compte désactivé par un administrateur. Elle le refuse maintenant.
- Annuaire des personnes : visible de tous les comptes. Il peut désormais être limité aux personnes avec qui on partage une équipe ou une intervention (**Serveur → Sécurité**, rubrique *Annuaire*).

**Faible**

- Force brute : une connexion réussie remettait à zéro le compteur de l'adresse IP, ce qui permettait d'alterner un compte connu et des essais sur d'autres. Le compteur ne se remet plus à zéro.
- SAML : une réponse non sollicitée était acceptée si l'assertion seule était signée, et une même assertion pouvait être rejouée. Les deux sont refusés.
- La ressaisie d'un compte SSO s'appuyait sur une connexion récente de n'importe laquelle de ses sessions, et non de celle en cours. Corrigé.
- Portail client : se déconnecter ou changer le mot de passe du portail ne fermait pas les sessions déjà ouvertes chez le client. C'est fait maintenant, et le compteur d'erreurs ne peut plus être contourné en parallèle.
- Actions sensibles d'administration possibles longtemps après la connexion : ajout de la confirmation décrite plus haut.
- Pied de page des PDF : du CSS pouvait y être glissé par le texte personnalisé. Échappé.
- RADIUS : avec plusieurs domaines, ou aucun, un identifiant inconnu pouvait partir vers le serveur RADIUS sous une forme ambiguë. Il est refusé localement.

**Ajouts**

- Liaison des sessions au navigateur et, en option, à l'adresse IP ; renouvellement périodique du jeton ; événement « Session refusée ».
- Clés d'accès (passkeys) pour tous les comptes, imposables aux administrateurs qui en ont une.
- Confirmation des actions sensibles d'administration.

**Restent ouverts**, de faible gravité : la bibliothèque de modèles conserve l'adressage et les coûts de l'intervention d'origine ; l'import d'une intervention rattache les comptes existants par leur adresse e-mail ; le champ équipe d'une tâche n'est pas contrôlé à la modification ; la vérification DNS ne passe pas par la liste d'autorisation ; l'option « adresse e-mail vérifiée » du SSO n'est pas encore utilisée ; le jeton des agendas ICS peut apparaître dans les journaux du proxy.

**Rien à signaler** sur les injections SQL et de commandes (bandit ne relève rien, aucune requête ni commande construite à la main), le XSS (aucun HTML injecté, CSP stricte), les fichiers importés, OIDC, les signatures SAML enveloppées (XSW refusé) et l'en-tête `X-Forwarded-For`. Le cookie de session était déjà `HttpOnly`, `SameSite=Strict` et préfixé `__Host-`.

**À savoir après la mise à jour**

- Les membres d'équipe ajoutés avant la mise à jour gardent leur place. Les nouveaux ajouts de comptes passent par une invitation.
- Une recette ou un changement dont le demandeur figurait parmi les validateurs doit recevoir un autre validateur.
- Un plan d'adressage plus large qu'un /16 ne sert plus aux vérifications, sauf à baisser le seuil.

## Régler les seuils

Les valeurs se changent dans `/etc/mind-mapper/api.env`, puis `systemctl restart mind-mapper-api` :

| Variable | Défaut | Rôle |
|---|---|---|
| `MM_LOGIN_MAX_FAILURES` | 5 | échecs avant blocage d'un identifiant |
| `MM_LOGIN_LOCK_MINUTES` | 15 | premier blocage, doublé à chaque série |
| `MM_LOGIN_LOCK_MAX_MINUTES` | 1440 | blocage maximal |
| `MM_LOGIN_IP_MAX_FAILURES` | 20 | échecs avant blocage d'une adresse IP |
| `MM_LOGIN_IP_WINDOW_MINUTES` | 15 | fenêtre de comptage par adresse |
| `MM_LOGIN_IP_LOCK_MINUTES` | 30 | durée du blocage d'une adresse |
| `MM_API_RATE_PER_MINUTE` | 600 | requêtes par minute et par adresse |
| `MM_MAX_BODY_BYTES` | 2097152 | taille maximale d'une requête ordinaire |
| `MM_SESSION_IDLE_MINUTES` | 60 | inactivité avant fermeture de session |
| `MM_SESSION_TTL_HOURS` | 10 | durée maximale d'une session |
| `MM_MAX_SESSIONS_PER_USER` | 5 | sessions ouvertes par compte |

## Certificat HTTPS

Tout se passe dans l'onglet Serveur et reste réservé aux administrateurs. Chaque action est inscrite au journal d'audit et apparaît dans la carte Sécurité.

### Importer

Deux formats au choix :

- **PEM ou DER** : le certificat, sa clé et, si l'autorité en fournit, les certificats intermédiaires. Les fichiers `.cer` binaires sont convertis automatiquement. Une clé chiffrée (`ENCRYPTED PRIVATE KEY`) est acceptée si l'on donne son mot de passe.
- **PKCS#12** (`.pfx` ou `.p12`) : un seul fichier contenant le certificat, la clé et la chaîne, avec son mot de passe. C'est le format que produisent Windows et la plupart des autorités internes.

Avant d'installer quoi que ce soit, l'API vérifie que la clé correspond au certificat, que le certificat couvre le nom du serveur, qu'il est en cours de validité, que ce n'est pas un certificat d'autorité, et que la clé est assez solide (RSA 2048 bits au moins, ou ECDSA). La chaîne est remise dans l'ordre quel que soit l'ordre fourni, chaque signature est contrôlée, et un certificat qui n'a rien à faire dans la chaîne est signalé. Le service root refait ses propres contrôles, installe le tout, valide la configuration du proxy et revient au certificat précédent si quelque chose ne va pas.

### Exporter

La partie publique s'exporte en PEM : le certificat seul, la chaîne, ou les deux ensemble. Pratique pour la poser sur un équilibreur de charge, un reverse proxy en amont ou dans le magasin de confiance des postes.

La clé privée ne sort que sous conditions :

1. l'administrateur ressaisit son mot de passe, et son code TOTP s'il l'a activé ;
2. il choisit un mot de passe d'au moins 12 caractères pour le fichier ;
3. il coche la case qui rappelle que ce fichier se protège comme un mot de passe.

Le service root fabrique alors un fichier PFX chiffré en AES-256 (PBKDF2, 600 000 itérations). L'API ne lit jamais la clé en clair : elle ne fait que transmettre le fichier chiffré. Ce fichier se télécharge une seule fois, par l'administrateur qui l'a demandé, dans les 5 minutes ; il est ensuite effacé du serveur.

Seule la clé d'un certificat importé s'exporte. Le certificat interne généré par le serveur n'a pas vocation à être réutilisé ailleurs.

Pour convertir le PFX exporté en PEM sur un autre serveur :

```
openssl pkcs12 -in serveur.pfx -nokeys -out certificat-et-chaine.pem
openssl pkcs12 -in serveur.pfx -nocerts -noenc -out cle.pem
chmod 600 cle.pem
```
