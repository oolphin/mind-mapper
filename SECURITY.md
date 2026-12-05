# Signaler une vulnérabilité

Si vous trouvez une faille dans Mind Mapper, merci de ne pas ouvrir d'issue publique.
Écrivez à contact@thetekitpro.fr avec une description, les étapes pour reproduire et l'impact estimé.
Nous accusons réception sous 72 heures et vous tenons informé jusqu'à la correction.

## Ce qui est déjà en place

- Sessions côté serveur, cookie HttpOnly, Secure et SameSite=Strict, jeton CSRF sur toute écriture.
- Mots de passe en argon2id : 12 caractères minimum, trois types de caractères, refus des mots de passe contenant l'identifiant. TOTP disponible, verrouillage après 5 échecs.
- Tout compte créé ou réinitialisé reçoit un mot de passe provisoire affiché une seule fois. Tant qu'il n'est pas changé, l'API refuse toute autre action. Un changement ou une réinitialisation ferme les autres sessions du compte.
- Gestion des comptes réservée aux administrateurs. Impossible de retirer ses propres droits ou de désactiver le dernier administrateur.
- Droits vérifiés par l'API à chaque appel, par intervention (chef de projet, technicien, lecteur).
- Un utilisateur non membre reçoit une 404 : l'existence d'une intervention n'est pas révélée. Les administrateurs voient toutes les interventions, ce que le réglage `MM_ADMIN_SEES_ALL_PROJECTS=false` désactive.
- Verrouillage optimiste (409 en cas de modification concurrente).
- Journal d'audit sur les connexions et toutes les modifications.
- En-têtes stricts (CSP, HSTS, X-Frame-Options, nosniff).
- API sous un compte système dédié, service systemd durci (ProtectSystem, NoNewPrivileges, filtrage des appels système), écoute en local uniquement.
- Journal d'audit en ajout seul au niveau PostgreSQL : le compte applicatif ne peut ni modifier ni effacer.
- Connexion à PostgreSQL par le socket local uniquement, sans port réseau à ouvrir.
- Certificat HTTPS géré depuis l'interface par un administrateur, avec séparation des droits : l'API (sans privilèges) vérifie le certificat et le dépose dans un dossier d'échange ; un service root distinct refait les contrôles (clé assortie, nom DNS, dates), installe la clé lisible par le seul proxy, valide la configuration et revient en arrière en cas d'échec. Chaque changement est inscrit au journal d'audit.
- CI : Ruff, Bandit, pip-audit, npm audit, Semgrep, Trivy (dépendances, secrets et configurations), actions épinglées par SHA.
