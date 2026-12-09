# Signaler une vulnérabilité

Si vous trouvez une faille dans Mind Mapper, merci de ne pas ouvrir d'issue publique.
Écrivez à contact@thetekitpro.fr avec une description, les étapes pour reproduire et l'impact estimé.
Nous accusons réception sous 72 heures et vous tenons informé jusqu'à la correction.

## Ce qui est déjà en place

- Sessions côté serveur, cookie HttpOnly, Secure et SameSite=Strict, jeton CSRF sur toute écriture.
- Mots de passe en argon2id : 12 caractères minimum (réglable), trois types de caractères, refus des mots de passe contenant l'identifiant, des mots de passe divulgués et de ceux bâtis sur un mot courant (« Soleil2025! »), contrôlés hors ligne. Vérification en option auprès de Have I Been Pwned, par k-anonymat.
- Politique des comptes réglable par l'administrateur, avec ressaisie de son mot de passe : longueur, mots interdits, double authentification imposée aux administrateurs ou à tous.
- « Mes sessions » : chacun voit ses appareils connectés et peut les fermer. Alerte (cloche, mail ou Teams) quand un compte se connecte depuis une adresse jamais vue ces 90 derniers jours.
- Double authentification TOTP que chacun active lui-même (QR code), codes non rejouables, secrets chiffrés en base. L'écran Sécurité signale les administrateurs qui ne l'ont pas activée ; un administrateur peut la retirer d'un compte dont le téléphone est perdu.
- Anti force brute tenu en base : un identifiant est bloqué après 5 échecs (15 minutes, puis le double à chaque nouvelle série, 24 heures au plus), qu'il existe ou non, pour ne pas révéler les comptes. Une adresse IP est bloquée 30 minutes après 20 échecs en 15 minutes, tous comptes confondus. Les ressaisies de mot de passe (changement, TOTP, export de clé) comptent aussi ; trop d'erreurs ferment toutes les sessions du compte. Blocages et levées sont visibles et réversibles dans l'onglet Serveur.
- Limite de débit générale par adresse, taille des requêtes bornée (2 Mo, 20 Mo pour les imports de fichiers), requête d'écriture venant d'un autre site refusée (contrôle de l'en-tête Origin en plus du jeton CSRF).
- Sessions fermées après 60 minutes d'inactivité, 5 sessions ouvertes au plus par compte, cookie préfixé `__Host-` en HTTPS.
- Tout compte créé ou réinitialisé reçoit un mot de passe provisoire affiché une seule fois. Tant qu'il n'est pas changé, l'API refuse toute autre action. Un changement ou une réinitialisation ferme les autres sessions du compte.
- Administrateur bloqué ou mot de passe perdu : accès de secours uniquement sur le serveur, en root (`sudo mind-mapper-secours`), tracé dans le journal d'audit. Aucune route web ne permet de contourner l'authentification. Voir [Accès de secours](https://github.com/oolphin/mind-mapper/wiki/Accès-de-secours) dans le wiki.
- Le premier administrateur, créé par l'installation, doit en plus configurer la double authentification juste après son nouveau mot de passe ; l'API refuse tout le reste tant que ce n'est pas fait.
- Gestion des comptes réservée aux administrateurs. Impossible de retirer ses propres droits, de supprimer son propre compte, ou de désactiver ou supprimer le dernier administrateur.
- Un compte supprimé est anonymisé (nom, adresse, mot de passe et TOTP effacés), retiré des interventions et des équipes, et ne peut plus se connecter. La ligne reste en base parce que le journal d'audit, en ajout seul, y fait référence ; l'adresse est libérée.
- Les intervenants créés à la volée depuis la carte n'ont aucun accès à l'application tant qu'un administrateur ne leur en ouvre pas un.
- Supprimer une intervention demande de ressaisir son code ; supprimer une tâche emporte ses sous-tâches après confirmation. Toutes les suppressions sont inscrites au journal d'audit.
- Droits vérifiés par l'API à chaque appel, par intervention (chef de projet, technicien, lecteur).
- Un utilisateur non membre reçoit une 404 : l'existence d'une intervention n'est pas révélée. Les administrateurs voient toutes les interventions, ce que le réglage `MM_ADMIN_SEES_ALL_PROJECTS=false` désactive.
- Verrouillage optimiste (409 en cas de modification concurrente).
- Journal d'audit sur les connexions et toutes les modifications.
- En-têtes stricts (CSP, HSTS, X-Frame-Options, nosniff, Permissions-Policy, Cross-Origin-Opener-Policy). Derrière nginx, limitation supplémentaire sur la page de connexion et adresse client prise uniquement sur la connexion TCP (un X-Forwarded-For forgé est ignoré).
- API sous un compte système dédié, service systemd durci (ProtectSystem, NoNewPrivileges, filtrage des appels système), écoute en local uniquement.
- Journal d'audit en ajout seul au niveau PostgreSQL : le compte applicatif ne peut ni modifier ni effacer.
- Connexion à PostgreSQL par le socket local uniquement, sans port réseau à ouvrir.
- Certificat HTTPS géré depuis l'interface par un administrateur, avec séparation des droits : l'API (sans privilèges) vérifie le certificat et le dépose dans un dossier d'échange ; un service root distinct refait les contrôles (clé assortie, nom DNS, dates), installe la clé lisible par le seul proxy, valide la configuration et revient en arrière en cas d'échec. Le port HTTPS se change de la même façon : l'API contrôle la demande, le service root vérifie que le port est libre, adapte proxy, SELinux et pare-feu, s'assure que la nouvelle adresse répond avant de fermer l'ancienne, et revient en arrière sinon. Chaque changement est inscrit au journal d'audit.
- Certificats : import en PEM, DER ou PKCS#12 (.pfx), clé chiffrée acceptée avec son mot de passe, chaîne remise dans l'ordre et signatures vérifiées. Export de la partie publique en PEM. Export de la clé privée uniquement dans un PFX chiffré en AES-256, après ressaisie du mot de passe (et du code TOTP) de l'administrateur : le fichier est fabriqué par le service root, l'API ne voit jamais la clé en clair, et il ne se télécharge qu'une fois dans les 5 minutes. Tout est réservé aux administrateurs et journalisé.
- Aucun appel au shell avec une donnée saisie : l'API n'exécute aucune commande, le service root ne lit dans la demande qu'une action parmi une liste fixe et un numéro de port, et le mot de passe d'export passe par un fichier, jamais en argument.
- Exports Excel et CSV protégés contre l'injection de formule. Archives importées contrôlées contre les bombes de décompression.
- Webhooks envoyés à l'adresse IP contrôlée, sans nouvelle résolution DNS (pas de DNS rebinding).
- CI : Ruff, Bandit, pip-audit, npm audit, Semgrep, Trivy (dépendances, secrets et configurations), actions épinglées par SHA. Chaque lundi, scan planifié des CVE (pip-audit, OSV-Scanner, npm audit, Trivy) et des secrets de tout l'historique (gitleaks). Dependabot propose les mises à jour.

Le détail des réglages, des protections et de la gestion des certificats est dans la page [Sécurité](https://github.com/oolphin/mind-mapper/wiki/Sécurité) du wiki.
