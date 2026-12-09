Ce guide couvre deux choses qui vont ensemble : l'onglet **Journaux**, où l'administrateur retrouve tout ce qui s'est passé sur l'application, et le **verrouillage des comptes** après des échecs de connexion, qu'il règle dans l'onglet Serveur.

## L'onglet Journaux

Il n'apparaît qu'aux administrateurs. En haut, quatre chiffres sur les dernières 24 heures : échecs de connexion, connexions refusées parce que l'identifiant était bloqué, verrouillages, erreurs du serveur. Un clic sur l'un d'eux ouvre directement la liste correspondante.

<picture><source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/oolphin/mind-mapper/main/docs/captures/sombre/journaux-connexions.png"><img src="https://raw.githubusercontent.com/oolphin/mind-mapper/main/docs/captures/clair/journaux-connexions.png" alt="Onglet Journaux, liste des connexions avec l'adresse et le navigateur" width="900"></picture>

Cinq sources, présentées de la même façon (date, niveau, événement, compte, adresse, message) :

| Source | Ce qu'on y trouve |
|---|---|
| **Audit** | Tout le journal d'audit : interventions créées ou supprimées, comptes, réglages, exports, recettes… |
| **Connexions** | Chaque tentative, réussie, en échec, refusée (identifiant bloqué) ou levée par un administrateur, avec l'adresse IP, le navigateur et la voie utilisée : mot de passe, RADIUS, SSO, portail client, ressaisie, code TOTP. |
| **Sécurité** | La partie du journal d'audit qui touche à la sécurité : verrouillages, double authentification, mots de passe, certificats, RADIUS, SSO, accès de secours, changements de ces réglages. |
| **Erreurs serveur** | Avertissements et erreurs de l'API. Une erreur non prévue y arrive avec la route appelée et la trace complète, pendant que la personne ne voit qu'un « Erreur interne du serveur » sans détail technique. |
| **Système** | Le journal systemd des services : l'API, le proxy HTTPS (nginx ou Caddy), le service des certificats, la sauvegarde et PostgreSQL. |

Les filtres se combinent : recherche libre, période (dernière heure, 24 heures, 7 jours, 30 jours, tout, ou dates choisies), niveau, compte, adresse IP, type d'événement. Un clic sur un compte ou une adresse dans la liste filtre dessus, pratique pour suivre une IP suspecte d'une source à l'autre. Un clic sur une ligne déplie son détail (valeurs avant et après pour un réglage, trace pour une erreur). « Suivre en direct » recharge la liste toutes les 15 secondes.

<picture><source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/oolphin/mind-mapper/main/docs/captures/sombre/journaux-securite.png"><img src="https://raw.githubusercontent.com/oolphin/mind-mapper/main/docs/captures/clair/journaux-securite.png" alt="Journal de sécurité avec une ligne dépliée" width="900"></picture>

**Export.** Les boutons Exporter CSV et Exporter JSON reprennent exactement les filtres affichés (100 000 lignes au plus). Le CSV s'ouvre directement dans Excel, accents compris, et une cellule qui commencerait par `=`, `+`, `-` ou `@` est neutralisée pour qu'aucune formule ne s'exécute à l'ouverture. Chaque export est lui-même noté au journal d'audit.

### Les journaux système, sans donner le journal du serveur à l'application

L'API tourne sous un compte sans droits et n'a pas accès au journal du système, et c'est voulu : elle n'a pas à lire les connexions SSH ou les journaux des autres logiciels de la machine. Quand on ouvre la source Système, l'API dépose une petite demande dans `/var/lib/mind-mapper/journaux`. Le service `mind-mapper-journaux` (root, déclenché par cette demande) vérifie chaque valeur, interroge `journalctl` sur les seules unités prévues et répond. Il ne sait rien lire d'autre, même si on lui demande.

Pour nginx, l'installation ajoute une copie des journaux d'accès et d'erreurs dans le journal systemd, avec l'étiquette `mind_mapper_proxy`. Les fichiers habituels de `/var/log/nginx` restent écrits comme avant. Caddy écrit déjà dans le journal systemd.

Une installation antérieure n'a pas ce service : il suffit de relancer l'installation, qui l'ajoute sans toucher aux données.

## Conservation

En bas de l'onglet, la rubrique **Conservation et envoi syslog / SIEM**. Enregistrer demande de retaper son mot de passe (et son code TOTP), parce que raccourcir la conservation efface des traces.

- **Journal d'audit** : 0 par défaut, c'est-à-dire tout garder. Le compte de l'application n'a ni le droit de modifier ni celui d'effacer ce journal, même s'il était compromis. C'est donc la sauvegarde de la nuit, sous le compte postgres, qui supprime les lignes trop anciennes, juste après avoir copié la base. Une ligne effacée existe encore dans les sauvegardes des 14 derniers jours.
- **Connexions** : 90 jours par défaut, 8 au minimum (le verrouillage regarde les 7 derniers jours).
- **Erreurs serveur** : 30 jours par défaut.

## Envoi vers un syslog ou un SIEM

Pour centraliser les journaux ailleurs que sur le serveur (rsyslog, syslog-ng, Graylog, Elastic, Splunk, QRadar, Sentinel…) :

- transport UDP, TCP ou TLS (RFC 5425, avec l'autorité du collecteur à coller si elle n'est pas connue du système ; le certificat est toujours vérifié) ;
- format syslog RFC 5424 avec données structurées (compte, adresse, source), CEF pour les SIEM qui l'attendent, ou JSON ;
- facility au choix (auth, authpriv, local0 à local7) ;
- sources envoyées : audit et sécurité, connexions, erreurs du serveur.

Le bouton **Envoyer un message de test** essaie les réglages tels qu'ils sont saisis, avant même de les enregistrer, et affiche la réponse ou l'erreur.

Une fois activé, les nouvelles lignes partent toutes les 10 secondes. L'historique n'est pas renvoyé d'un coup. Si le collecteur ne répond plus, rien n'est perdu : l'envoi reprend là où il s'était arrêté dès qu'il revient, et un avertissement apparaît dans les erreurs du serveur (une fois toutes les 10 minutes au plus). Avec plusieurs processus d'API, chaque ligne n'est envoyée qu'une fois.

## Verrouillage des comptes

Il existait déjà un blocage automatique après 5 échecs, mais ses seuils ne se réglaient que dans `api.env`. Ils se règlent maintenant dans **Serveur > Sécurité**, rubrique **Verrouillage des comptes**, avec ressaisie du mot de passe.

<picture><source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/oolphin/mind-mapper/main/docs/captures/sombre/verrouillage.png"><img src="https://raw.githubusercontent.com/oolphin/mind-mapper/main/docs/captures/clair/verrouillage.png" alt="Comptes verrouillés et règles de verrouillage dans l'écran Sécurité" width="640"></picture>

- **Échecs avant blocage** (5 par défaut, entre 3 et 50) et **durée du premier blocage** (15 minutes).
- **Doubler la durée** à chaque nouvelle série d'échecs, jusqu'à la durée maximale (24 heures). Décoché, chaque blocage dure le même temps. La ligne « Progression » montre ce que donne la règle : 15 min, 30 min, 1 h, 2 h…
- **Verrouiller jusqu'à déblocage par un administrateur**, après un nombre de séries choisi. Le compte ne se rouvre plus tout seul. C'est le réglage à prendre quand l'outil contient des plans réseau sensibles : un attaquant patient ne peut plus revenir toutes les 24 heures.
- **Blocage par adresse IP** : 20 échecs en 15 minutes, tous comptes confondus, bloquent l'adresse 30 minutes. C'est la parade contre la pulvérisation (un mot de passe courant essayé sur beaucoup de comptes).
- **Prévenir les administrateurs** à chaque verrouillage : cloche de l'application, et mail ou Teams selon les préférences de chacun.

Les valeurs d'`api.env` (`MM_LOGIN_*`) servent de point de départ tant que personne n'a rien enregistré ici. Une installation qui les avait ajustées garde donc son comportement.

Un identifiant qui ne correspond à aucun compte est traité exactement comme un vrai : même réponse, même blocage, même verrouillage permanent. Sinon on pourrait deviner quels comptes existent rien qu'en regardant quand le blocage arrive.

### Voir et lever un verrouillage

Juste au-dessus des règles, la liste **Comptes et identifiants verrouillés** donne pour chacun le compte concerné (ou « aucun compte »), le temps restant ou « verrouillé jusqu'à déblocage », le nombre d'échecs et la dernière adresse qui a essayé. Le bouton **Déverrouiller** lève le blocage, y compris le verrouillage permanent. Le bouton Déverrouiller de l'onglet Comptes fait la même chose. Le déblocage est noté au journal.

### Toutes les voies de connexion

- **Mot de passe local** : bien sûr.
- **Comptes du domaine (RADIUS)** : tant que l'identifiant est bloqué, la demande ne part même pas vers le serveur RADIUS. Un attaquant ne peut donc pas se servir de Mind Mapper pour verrouiller les comptes de l'Active Directory.
- **SSO** : le fournisseur d'identité authentifie la personne, un blocage temporaire ne la gêne donc pas, et la connexion réussie remet le compteur à zéro. Le code TOTP demandé après le SSO, lui, compte comme une tentative. Un verrouillage permanent bloque aussi le SSO : quand un administrateur a décidé de fermer un compte, il reste fermé par toutes les portes.
- **Ressaisies du mot de passe** (changement de mot de passe, double authentification, export de clé, réglages de sécurité) : elles comptent comme des connexions, et un verrouillage ferme toutes les sessions ouvertes du compte.
- **Accès de secours** : `sudo mind-mapper-secours` sur le serveur lève aussi le verrouillage permanent de l'administrateur qu'il remet en service.

## Ce qui part dans le journal

Les nouveaux événements de sécurité : `account_locked` (verrouillage jusqu'à déblocage), `lockout_policy` (règles modifiées, avec avant et après), `logs_settings`, `logs_export` et `syslog_test`. Ils s'ajoutent à ceux qui existaient : `login_failed`, `login_locked`, `ip_blocked`, `unblock`, `user_unlock`, etc.
