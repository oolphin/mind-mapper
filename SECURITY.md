# Signaler une vulnérabilité

Si vous trouvez une faille dans Mind Mapper, merci de ne pas ouvrir d'issue publique.
Écrivez à contact@thetekitpro.fr avec une description, les étapes pour reproduire et l'impact estimé.
Nous accusons réception sous 72 heures et vous tenons informé jusqu'à la correction.

## Ce qui est déjà en place

- Sessions côté serveur, cookie HttpOnly, Secure et SameSite=Strict, jeton CSRF sur toute écriture.
- Mots de passe en argon2id, 12 caractères minimum, TOTP disponible, verrouillage après 5 échecs.
- Droits vérifiés par l'API à chaque appel, par intervention (chef de projet, technicien, lecteur).
- Un utilisateur non membre reçoit une 404 : l'existence d'une intervention n'est pas révélée.
- Verrouillage optimiste (409 en cas de modification concurrente).
- Journal d'audit sur les connexions et toutes les modifications.
- En-têtes stricts (CSP, HSTS, X-Frame-Options, nosniff).
- API sous un compte système dédié, service systemd durci (ProtectSystem, NoNewPrivileges, filtrage des appels système), écoute en local uniquement.
- Journal d'audit en ajout seul au niveau PostgreSQL : le compte applicatif ne peut ni modifier ni effacer.
- CI : Ruff, Bandit, pip-audit, npm audit, Semgrep, Trivy (dépendances, secrets et configurations), actions épinglées par SHA.
