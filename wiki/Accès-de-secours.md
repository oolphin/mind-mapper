Ça finit toujours par arriver : le seul administrateur a oublié son mot de passe, changé de téléphone sans transférer son TOTP, ou s'est fait bloquer après quelques fautes de frappe. Personne ne peut le débloquer depuis l'interface, puisque c'est justement lui qui en aurait le droit.

Pour ce cas-là, Mind Mapper a une procédure de secours, souvent appelée « brise-glace ». Elle ne se fait **que sur le serveur, en root**, avec la commande `mind-mapper-secours`. Il n'existe volontairement aucune page web ni route de l'API pour y arriver : quelqu'un qui n'a que le navigateur ne peut pas s'en servir.

> Si un autre administrateur peut encore se connecter, pas besoin de tout ça : l'onglet **Comptes** permet déjà de réinitialiser un mot de passe, de déverrouiller un compte ou de retirer une double authentification.

## Il faut être root, ou passer par sudo

La commande ne marche qu'avec les droits root. Deux façons d'y arriver, selon la façon dont le serveur est administré :

```bash
# Votre compte a le droit d'utiliser sudo (cas le plus courant)
sudo mind-mapper-secours

# Vous avez le mot de passe root
su -
mind-mapper-secours
```

Lancée depuis un compte ordinaire sans sudo, elle refuse et affiche ce message :

```
L'accès de secours se lance en root uniquement.
  avec sudo :          sudo mind-mapper-secours
  depuis un shell root : su -   puis   mind-mapper-secours
```

Si `sudo` répond que votre compte n'est pas dans le fichier sudoers, il faut demander à la personne qui a le mot de passe root. C'est voulu : ce n'est pas l'application qui décide qui peut s'en servir, c'est l'administration du serveur.

La commande est rangée dans `/usr/sbin`, que sudo et root trouvent sur toutes les distributions prises en charge, y compris RHEL et AlmaLinux.

## En deux minutes

Connectez-vous au serveur (SSH ou console) puis lancez, en root ou avec sudo :

```bash
sudo mind-mapper-secours
```

L'assistant pose ses questions une par une :

1. **Le compte à débloquer.** La liste montre les administrateurs locaux, avec leur état (TOTP actif ou non, compte désactivé, mot de passe provisoire en attente). Tapez le numéro ou l'adresse. S'il n'y en a qu'un, Entrée suffit.
2. **Le nouveau mot de passe.**
   - `1` : un mot de passe provisoire est tiré au hasard et affiché une seule fois, à la fin. Il faudra le changer à la connexion. C'est le choix conseillé.
   - `2` : vous le tapez vous-même. Rien ne s'affiche pendant la saisie, et il est demandé deux fois. Les mêmes règles que dans l'application s'appliquent (12 caractères au moins, pas trop facile à deviner). Laissez le champ vide pour revenir au choix précédent.
3. **Le changer à la prochaine connexion ?** Seulement si vous l'avez saisi vous-même. Par défaut, oui.
4. **Retirer la double authentification ?** Seulement si le compte en a une. Répondez oui si le téléphone est perdu : elle sera reconfigurée juste après la connexion, avec un nouveau QR code. Répondez non si seul le mot de passe est oublié.
5. **Débloquer les adresses IP ?** Seulement si des adresses sont bloquées en ce moment par la protection anti force brute (le poste de l'administrateur peut en faire partie).
6. **Le récapitulatif.** Rien n'est encore modifié à ce stade. `o` valide, `<` revient en arrière, `q` quitte.

À chaque question :

| Touche | Effet |
|---|---|
| Entrée | garde la valeur proposée entre crochets |
| `<` | revient à la question précédente, les réponses déjà données sont gardées |
| `q` | quitte sans rien changer |
| Ctrl+C | pareil que `q` |

## Ce qui est fait à la validation

Tout se passe dans une seule transaction : soit tout est appliqué, soit rien.

- Le mot de passe est remplacé.
- Le compte est réactivé s'il avait été désactivé, et le blocage anti force brute sur son identifiant est levé.
- Les adresses IP choisies sont débloquées.
- Toutes les sessions ouvertes de ce compte sont fermées. Si quelqu'un d'autre s'en servait, il est déconnecté.
- La double authentification est retirée si vous l'avez demandé. Un administrateur sans TOTP devra de toute façon la configurer à sa prochaine connexion, avant de pouvoir faire quoi que ce soit.
- Une ligne **Accès de secours depuis le serveur** est ajoutée au journal d'audit. Elle apparaît en rouge dans **Administration > Sécurité**, avec le compte concerné, le compte système qui a lancé la commande (celui derrière `sudo`), le type de mot de passe, le sort du TOTP et le nombre de sessions fermées. Aucun mot de passe n'y est écrit. Ce journal est en ajout seul : l'application ne peut ni modifier ni effacer cette ligne.

<picture><source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/oolphin/mind-mapper/main/docs/captures/sombre/securite-journal.png"><img src="https://raw.githubusercontent.com/oolphin/mind-mapper/main/docs/captures/clair/securite-journal.png" alt="Journal de la carte Sécurité : la ligne rouge « Accès de secours depuis le serveur » avec le compte, l'opérateur et ce qui a été fait" width="640"></picture>

## Sans question, pour un script

```bash
sudo mind-mapper-secours admin@exemple.fr               # nouveau mot de passe provisoire
sudo mind-mapper-secours admin@exemple.fr --reset-mfa   # idem, et TOTP retiré
```

La sortie tient en deux lignes faciles à lire depuis un script :

```
ADMIN_EMAIL=admin@exemple.fr
ADMIN_TEMP_PASSWORD=Xk7p-...
```

Les mêmes actions sont faites (déblocage, sessions fermées, ligne d'audit), sauf le déblocage des adresses IP, qui reste un choix de l'assistant.

L'ancienne méthode `sudo bash mind-mapper-install.sh --reset-admin --admin-email ADRESSE` marche toujours, mais elle repasse par toute la mise à jour. La commande de secours va droit au but.

## Ce que la commande ne fait pas

- **Les comptes du domaine (RADIUS) ne sont pas concernés.** Leur mot de passe vit dans l'annuaire de l'entreprise (AD, LDAP…) et se change là-bas. Ils n'apparaissent pas dans la liste, et la version sans question les refuse.
- Elle ne crée pas d'administrateur. S'il n'en reste aucun, utilisez :
  ```bash
  cd /opt/mind-mapper/api
  sudo bash -c 'set -a; . /etc/mind-mapper/api.env; set +a; runuser -u mindmapper -- /opt/mind-mapper/venv/bin/python -m app.cli create-admin ADRESSE "Nom affiché"'
  ```
- Elle ne touche pas aux interventions, aux tâches ni aux réglages.

## Pourquoi c'est sûr

- La commande est installée dans `/usr/sbin/mind-mapper-secours`, propriété de root. Elle ne contient aucun secret et commence par vérifier qu'elle tourne en root : lancée par un autre compte, elle s'arrête tout de suite en expliquant quoi faire.
- Elle lit la connexion à la base dans `/etc/mind-mapper/api.env` (root et groupe mindmapper seulement), puis travaille sous le compte de service `mindmapper`, comme l'application.
- Rien ne passe par le réseau : pas de port ouvert, pas de jeton, pas de lien envoyé par mail. Avoir la main sur le serveur en root est la seule porte d'entrée, et à ce niveau-là on pourrait de toute façon tout faire dans la base.
- Le journal d'audit garde la trace de chaque passage. Une ligne « Accès de secours » que personne n'attendait mérite qu'on aille voir qui s'est connecté au serveur ce jour-là (`journalctl`, `last`, journaux sudo).
- La commande est retirée à la désinstallation.

## Exemple complet

<picture><source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/oolphin/mind-mapper/main/docs/captures/sombre/acces-secours-terminal.png"><img src="https://raw.githubusercontent.com/oolphin/mind-mapper/main/docs/captures/clair/acces-secours-terminal.png" alt="L'assistant mind-mapper-secours dans un terminal root : choix du compte, mot de passe généré, TOTP retiré, récapitulatif validé" width="760"></picture>

Le même échange, en texte :

```
$ sudo mind-mapper-secours
Mind Mapper, accès de secours d'un administrateur
Tapez < pour revenir à la question précédente, q pour quitter sans rien changer.

Comptes administrateurs locaux :
  1. admin@corp.local  (Administrateur, TOTP actif)
Numéro ou adresse du compte à débloquer [1] :

Nouveau mot de passe :
  1. Générer un mot de passe provisoire, affiché une seule fois (conseillé)
  2. Le saisir moi-même, sans affichage à l'écran
Votre choix [1] :

Retirer la double authentification (téléphone perdu) ? Elle sera à reconfigurer à la connexion. [o/N] o

Récapitulatif, rien n'est encore modifié :
  Compte                     admin@corp.local (Administrateur)
  Mot de passe               provisoire, généré et affiché à la fin
  À changer à la connexion   oui
  Double authentification    retirée, à reconfigurer
  Blocage anti force brute   levé pour ce compte
  Sessions ouvertes          toutes fermées
  Journal d'audit            une ligne « accès de secours » sera ajoutée

Valider ? o (oui), < (revenir), q (quitter sans rien changer) : o

C'est fait.
  Compte            admin@corp.local
  Mot de passe      iF2H-wj9R-AAqi-TG8P
                    (provisoire, affiché une seule fois, à changer à la connexion)
  Sessions fermées  1
  Double authentification retirée : elle sera reconfigurée à la connexion.
  L'opération est inscrite dans le journal d'audit (Administration > Sécurité).
```

Ensuite, ouvrez l'application, connectez-vous avec ce mot de passe, choisissez-en un nouveau, puis scannez le nouveau QR code avec votre application TOTP.
