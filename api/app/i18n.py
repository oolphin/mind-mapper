"""Langue des réponses de l'API : français par défaut, anglais sur demande.

Le code écrit ses messages en français, comme avant. Quand le navigateur demande
l'anglais (en-tête Accept-Language, que l'interface remplit avec la langue choisie),
le middleware `Translate` traduit les messages d'erreur et les remarques avant l'envoi.

On ne traduit que les champs qui portent un message de l'application (detail, problems,
issues, notes, message, msg), jamais les titres, libellés ou noms saisis par les
utilisateurs : une tâche nommée « Session expirée » reste telle quelle.

Les messages variables s'écrivent avec des marques {nom}. Une valeur capturée est
elle-même traduite si elle correspond à un message connu (« nouveau réseau », par exemple),
et une liste séparée par des virgules est traduite élément par élément.
"""

import json
import re
from typing import Literal

Lang = Literal["fr", "en"]
LANGS: tuple[Lang, ...] = ("fr", "en")

# Clés JSON dont la valeur est un message de l'application
MESSAGE_KEYS = {"detail", "problems", "issues", "notes", "message", "msg"}

MESSAGES: dict[str, str] = {
    # Dessin sur la carte
    "Un dessin doit avoir au moins un trait": "A drawing needs at least one stroke",
    "Dessin trop détaillé": "Drawing too detailed",
    "Une bulle doit avoir un texte": "A bubble needs some text",
    "Cette annotation existe déjà": "This annotation already exists",
    "Trop d'annotations sur cette carte (300 au maximum)": "Too many annotations on this map (300 at most)",
    "Annotation introuvable": "Annotation not found",
    "Annotation modifiée entre-temps : rechargez la carte": "Annotation changed meanwhile: reload the map",
    "Rien à appliquer": "Nothing to apply",
    "Deux éléments du dessin portent le même repère": "Two drawing elements share the same reference",
    "Élément du dessin introuvable : {ref}": "Drawing element not found: {ref}",
    "Le dessin forme une boucle de rattachements": "The drawing makes a parent loop",
    "Clé de chiffrement absente : impossible d'enregistrer une clé d'API": (
        "No encryption key: an API key cannot be stored"
    ),
    "Adresse et modèle sont obligatoires": "Address and model are required",
    "Le moteur renforcé n'est pas activé": "The enhanced engine is not enabled",
    "Les services personnels ne sont pas autorisés sur cette installation": "Personal services are not allowed on this installation",
    "Votre service de reconnaissance n'est pas activé": "Your recognition service is not enabled",
    "Adresse personnalisée non autorisée par l'administrateur": "Custom address not allowed by the administrator",
    "Clé d'API refusée par le service": "API key rejected by the service",
    "Réponse du moteur illisible": "Unreadable engine response",
    "Image attendue au format PNG": "PNG image expected",
    "Image illisible": "Unreadable image",
    "Moteur renforcé injoignable": "Enhanced engine unreachable",
    "Le moteur renforcé a répondu {code}": "The enhanced engine answered {code}",
    "Réponse du moteur renforcé illisible": "Unreadable answer from the enhanced engine",
    "Modèle absent du serveur": "Model not found on the server",
    "Serveur joignable, modèle disponible": "Server reachable, model available",
    "Service joignable, clé acceptée (modèle non listé : faites un essai de lecture)": "Service reachable, key accepted (model not listed: try a reading)",
    "Lecture réussie": "Reading succeeded",
    # Rapports planifiés
    "Rapport planifié introuvable": "Scheduled report not found",
    "L'envoi à des adresses sans compte n'est pas permis par l'administrateur": (
        "Sending to addresses without an account is not allowed by the administrator"
    ),
    "Choisissez au moins un destinataire": "Choose at least one recipient",
    "Trop de rapports planifiés sur cette intervention (20 au maximum)": (
        "Too many scheduled reports on this intervention (20 at most)"
    ),
    "Ce rapport a été modifié entre-temps : rechargez la page": "This report was changed meanwhile: reload the page",
    "Un destinataire doit avoir un rôle sur l'intervention": "A recipient needs a role on the intervention",
    "fuseau horaire inconnu": "unknown time zone",
    "adresse mail invalide : {value}": "invalid email address: {value}",
    # Commentaires et pièces jointes
    "Tâche introuvable": "Task not found",
    "Commentaire introuvable": "Comment not found",
    "On ne cite que des personnes qui ont un rôle sur l'intervention": (
        "You can only mention people who have a role on the intervention"
    ),
    "Trop de commentaires sur cette tâche": "Too many comments on this task",
    "Seul l'auteur modifie son commentaire": "Only the author can edit their comment",
    "Seuls l'auteur et les chefs de projet suppriment un commentaire": (
        "Only the author and project leads can delete a comment"
    ),
    "Fichier trop volumineux (10 Mo au maximum)": "File too large (10 MB at most)",
    "Seul l'auteur joint des fichiers à son commentaire": "Only the author can attach files to their comment",
    "5 fichiers au maximum par commentaire": "5 files at most per comment",
    "Fichier introuvable": "File not found",
    "Seuls l'auteur et les chefs de projet retirent un fichier": "Only the author and project leads can remove a file",
    "Fichier refusé : {reason}": "File refused: {reason}",
    "fichier trop volumineux (10 Mo au maximum)": "file too large (10 MB at most)",
    "type de fichier refusé": "file type not allowed",
    "le contenu ne correspond pas à l'extension": "the content does not match the extension",
    "archive illisible": "unreadable archive",
    "document trop gros une fois décompressé": "document too large once unpacked",
    "chemin interdit dans l'archive": "forbidden path in the archive",
    "document avec macros refusé": "documents with macros are not allowed",
    # Agenda
    "Abonnement introuvable": "Subscription not found",
    "20 abonnements d'agenda au maximum par personne": "20 calendar subscriptions at most per person",
    "Agenda introuvable": "Calendar not found",
    "Choisissez une intervention dont vous êtes membre": "Choose an intervention you are a member of",
    # Modules Coûts et Portefeuille
    "Module des coûts désactivé": "Cost module disabled",
    "Module portefeuille désactivé": "Portfolio module disabled",
    "Les coûts de cette intervention sont réservés aux chefs de projet": "Costs of this intervention are for project leads only",
    "devise non proposée": "currency not offered",
    # Connexion SSO
    "Fournisseur SSO inconnu ou désactivé": "Unknown or disabled SSO provider",
    "Adresse SSO du fournisseur SAML absente ou non HTTPS": "SAML provider SSO address missing or not HTTPS",
    "Adresse publique en HTTPS attendue": "Public address must use HTTPS",
    "Aucun essai récent": "No recent test",
    "Code incorrect": "Wrong code",
    "Connexion SSO expirée : recommencez": "SSO sign-in expired: start again",
    "Deux fournisseurs ont le même identifiant": "Two providers share the same identifier",
    "Un compte SSO n'a pas de mot de passe ici : il se connecte par son fournisseur": (
        "An SSO account has no password here: it signs in through its provider"
    ),
    "Fournisseur OIDC injoignable : {error}": "OIDC provider unreachable: {error}",
    "{label} : certificat du fournisseur illisible": "{label}: provider certificate unreadable",
    "{label} : adresse de l'émetteur (issuer) en HTTPS attendue": "{label}: issuer address must use HTTPS",
    "{label} : identifiant client (client_id) attendu": "{label}: client ID required",
    "{label} : secret client attendu (ou choisissez un client public)": (
        "{label}: client secret required (or choose a public client)"
    ),
    "{label} : adresse SSO du fournisseur en HTTPS attendue": "{label}: provider SSO address must use HTTPS",
    "{label} : identifiant (entityID) du fournisseur attendu": "{label}: provider entityID required",
    "{label} : au moins un certificat de signature du fournisseur attendu": (
        "{label}: at least one provider signing certificate required"
    ),
    "{label} : équipe inconnue dans une règle de groupe": "{label}: unknown team in a group rule",
    # Portail client
    "Accès au portail expiré ou retiré": "Portal access expired or withdrawn",
    "Accès au portail requis": "Portal access required",
    "Accès introuvable": "Access not found",
    "Cet accès ne permet pas de signer la recette": "This access cannot sign the acceptance",
    "Cochez la case de confirmation pour signer": "Tick the confirmation box to sign",
    "Document introuvable": "Document not found",
    "Document trop volumineux (20 Mo au maximum)": "Document too large (20 MB at most)",
    "En-tête X-Portal manquant": "Missing X-Portal header",
    "Le contenu du fichier ne correspond pas à son extension": "The file content does not match its extension",
    "Lien invalide, expiré ou retiré": "Invalid, expired or withdrawn link",
    "Mot de passe du portail : 12 caractères au moins": "Portal password: at least 12 characters",
    "Type de fichier refusé (PDF, Office, OpenDocument, image, texte ou zip)": (
        "File type refused (PDF, Office, OpenDocument, image, text or zip)"
    ),
    "Image SVG refusée : elle contient du script": "SVG image refused: it contains script",
    # Demandes de changement
    "Aucun changement approuvé pour cette intervention : le démarrage attend l'accord du CAB": "No approved change for this intervention: starting waits for the CAB's approval",
    "Demande de changement introuvable": "Change request not found",
    "Trop de demandes de changement sur cette intervention": "Too many change requests on this intervention",
    "Seuls le demandeur et les chefs de projet modifient la demande": "Only the requester and project leads can change the request",
    "Repassez la demande en brouillon pour la modifier": "Move the request back to draft to edit it",
    "La demande a été modifiée entre-temps, rechargez-la": "The request was changed in the meantime, reload it",
    "Session refusée depuis cet appareil": "Session refused from this device",
    "Invitation introuvable": "Invitation not found",
    "Seuls les chefs de projet choisissent les approbateurs": "Only project leads choose the approvers",
    "Le demandeur ne peut pas approuver sa propre demande": "The requester cannot approve their own request",
    "Celui qui demande la recette ne peut pas en être le valideur": "The person requesting acceptance cannot also validate it",
    "Adresse du service refusée : {reason}": "Service address refused: {reason}",
    "Assertion déjà utilisée (rejeu refusé)": "Assertion already used (replay refused)",
    "Cette adresse est déjà reliée à un autre fournisseur d'identité": "This address is already linked to another identity provider",
    "Clé d'accès refusée": "Passkey refused",
    "Clé d'accès introuvable": "Passkey not found",
    "Les clés d'accès sont désactivées sur cette installation": "Passkeys are disabled on this installation",
    "La demande de clé d'accès a expiré, recommencez": "The passkey request expired, try again",
    "Les administrateurs se connectent avec une clé d'accès": "Administrators sign in with a passkey",
    "Seule une demande en brouillon ou annulée se supprime": "Only a draft or cancelled request can be deleted",
    "Cette demande a déjà été soumise": "This request has already been submitted",
    "Indiquez le début et la fin prévus du changement": "Enter the planned start and end of the change",
    "Créneau en période de gel ({name}) : seul un changement urgent peut passer": "Slot during a change freeze ({name}): only an emergency change can go through",
    "Cette demande n'attend pas d'avis": "This request is not waiting for opinions",
    "Vous n'êtes pas approbateur de ce changement": "You are not an approver of this change",
    "Vous avez déjà donné votre avis sur ce passage": "You already gave your opinion on this round",
    "Dites pourquoi le changement est refusé": "Say why the change is refused",
    "Cette demande ne peut plus être revue": "This request can no longer be revised",
    "Un changement commencé ne s'annule plus : terminez-le": "A started change can't be cancelled: finish it",
    "Seul un changement approuvé peut commencer": "Only an approved change can start",
    "Seul un changement en cours peut être terminé": "Only a change in progress can be finished",
    "Racontez ce qui s'est passé dans le bilan": "Describe what happened in the review",
    "Période de calendrier invalide (400 jours au plus)": "Invalid calendar period (400 days at most)",
    "Trop de fenêtres enregistrées": "Too many windows saved",
    "Fenêtre introuvable": "Window not found",
    "La fenêtre a été modifiée entre-temps, rechargez-la": "The window was changed in the meantime, reload it",
    "La fin doit venir après le début": "The end must come after the start",
    "la fin doit venir après le début": "the end must come after the start",
    "un créneau hebdomadaire dure au plus une semaine": "a weekly slot lasts one week at most",
    "identifiant de compte invalide": "invalid account id",
    "Un approbateur doit avoir un compte, et un rôle sur l'intervention ou au CAB": "An approver needs an account, and a role on the intervention or in the CAB",
    # Livrables
    "Trop de modèles de livrables": "Too many deliverable templates",
    "Modèle de livrable introuvable": "Deliverable template not found",
    "Le modèle a été modifié entre-temps, rechargez-le": "The template was changed in the meantime, reload it",
    "Seul un modèle d'origine se rétablit": "Only a built-in template can be restored",
    "Un modèle d'origine ne se supprime pas : rétablissez-le": "A built-in template can't be deleted: restore it instead",
    "Livrable introuvable": "Deliverable not found",
    "Trop de livrables sur cette intervention": "Too many deliverables on this intervention",
    "Le livrable a été modifié entre-temps, rechargez-le": "The deliverable was changed in the meantime, reload it",
    "Trop de versions livrées pour ce livrable": "Too many delivered versions for this deliverable",
    "Le texte contient des champs inconnus : corrigez-les avant de livrer": "The text has unknown fields: fix them before delivering",
    "Version livrée introuvable": "Delivered version not found",
    # Sécurité des comptes
    "Session introuvable": "Session not found",
    "au moins {n} caractères": "at least {n} characters",
    "figure dans les listes de mots de passe divulgués": "appears in lists of leaked passwords",
    "construit sur un mot trop courant (les chiffres et symboles autour ne suffisent pas)": (
        "built on a very common word (digits and symbols around it are not enough)"
    ),
    "contient le nom de l'application ou de l'organisation": "contains the name of the application or organisation",
    "connu des attaquants : vu {n} fois dans des fuites de données (Have I Been Pwned)": (
        "known to attackers: seen {n} times in data breaches (Have I Been Pwned)"
    ),
    "60 caractères au plus par mot interdit": "60 characters at most per banned word",
    # Disponibilités, temps passé, références de planning
    "Période introuvable": "Period not found",
    "Vous ne pouvez pas modifier les disponibilités de cette personne": (
        "You cannot change this person's availability"
    ),
    "La fin doit être après le début": "The end must be after the start",
    "Une période ne dépasse pas 400 jours": "A period cannot exceed 400 days",
    "Jours de 1 (lundi) à 7 (dimanche)": "Days from 1 (Monday) to 7 (Sunday)",
    "Saisie introuvable": "Time entry not found",
    "Vous ne pouvez pas saisir de temps pour cette personne": "You cannot log time for this person",
    "Vous ne pouvez pas modifier cette saisie": "You cannot change this time entry",
    "Cette personne ne travaille pas sur cette intervention": "This person does not work on this intervention",
    "Un jalon ne reçoit pas de temps passé": "A milestone does not take time entries",
    "Plus de 24 h sur une même journée": "More than 24 h on a single day",
    "Il y a déjà du temps saisi ce jour-là sur cette tâche : modifiez cette ligne": (
        "Time is already logged on this task that day: edit that line instead"
    ),
    "Une feuille de temps couvre au plus 100 jours": "A timesheet covers at most 100 days",
    "Référence introuvable": "Baseline not found",
    "20 références au plus par intervention : supprimez-en une ancienne": (
        "At most 20 baselines per intervention: delete an old one"
    ),
    "La carte est vide : rien à figer": "The map is empty: nothing to freeze",
    # Recette
    "Recette introuvable": "Acceptance not found",
    "Réserve introuvable": "Reservation not found",
    "Une tâche se recette une fois terminée": "A task can be accepted once it is done",
    "Une recette est déjà en cours ou validée pour cet élément": (
        "An acceptance is already pending or granted for this item"
    ),
    "Un valideur doit avoir un compte et un rôle sur l'intervention": (
        "An approver needs an account and a role on the intervention"
    ),
    "Seuls le demandeur et les chefs de projet choisissent les valideurs": (
        "Only the requester and project leads choose the approvers"
    ),
    "Seuls le demandeur et les chefs de projet retirent une demande": (
        "Only the requester and project leads can withdraw a request"
    ),
    "La recette a déjà été tranchée": "The acceptance has already been decided",
    "Vous n'êtes pas valideur de cette recette": "You are not an approver for this acceptance",
    "Dites pourquoi la recette est refusée": "Say why the acceptance is refused",
    "Ajoutez au moins une réserve à lever": "Add at least one reservation to lift",
    "Des réserves ne vont qu'avec « validé avec réserves »": "Reservations only go with “accepted with reservations”",
    "Trop de réserves sur cette recette": "Too many reservations on this acceptance",
    "Seule une recette validée se rouvre": "Only a granted acceptance can be reopened",
    "Une recette refusée ne prend pas de réserve": "A refused acceptance takes no reservation",
    "Une réserve levée reste au procès-verbal": "A lifted reservation stays on the record",
    # Équipes
    "Équipe introuvable": "Team not found",
    "Réservé aux managers de l'équipe": "Team managers only",
    "Une équipe porte déjà ce nom": "A team already has this name",
    "Il doit rester au moins un manager dans l'équipe": "The team must keep at least one manager",
    "Cette personne n'est pas dans l'équipe": "This person is not in the team",
    "Nommez un autre manager avant de retirer le dernier de l'équipe": "Appoint another manager before removing the team's last one",
    "Cette équipe n'est pas rattachée à l'intervention": "This team is not linked to the intervention",
    "Cette équipe n'a pas cette tâche": "This task is not shared with this team",
    "Fiche introuvable": "Profile not found",
    "un intervenant sans connexion ne peut pas être manager": "a field worker without sign-in cannot be a manager",
    "le nom saisi ne correspond pas à celui de l'équipe": "the name entered does not match the team's name",
    "équipe inconnue, ou dont vous n'êtes pas membre": "unknown team, or one you are not a member of",
    "couleur attendue au format #rrggbb": "colour expected as #rrggbb",
    # Connexion, session, droits
    "Authentification requise": "Authentication required",
    "Session expirée": "Session expired",
    "Session expirée après inactivité": "Session expired after inactivity",
    "Jeton CSRF invalide": "Invalid CSRF token",
    "Réservé aux administrateurs": "Administrators only",
    "Projet introuvable": "Project not found",
    "Action non autorisée pour ce rôle": "This role is not allowed to do that",
    "Identifiants invalides": "Invalid credentials",
    # Registres de pilotage
    "Catégorie inconnue pour ce registre": "Unknown category for this register",
    "Étape inconnue pour ce registre": "Unknown step for this register",
    "Seule une application dépend d'autres applications": "Only an application can depend on other applications",
    "Une application ne peut pas dépendre d'elle-même": "An application cannot depend on itself",
    "Dépendance vers une application inconnue": "Dependency on an unknown application",
    "Trop de lignes dans les registres de cette intervention": "Too many rows in this intervention's registers",
    "La ligne a été modifiée entre-temps, rechargez-la": "The row was changed in the meantime, reload it",
    # Comptes du domaine (RADIUS)
    "Le serveur d'authentification du domaine ne répond pas. Les comptes locaux restent utilisables.": (
        "The domain authentication server is not answering. Local accounts still work."
    ),
    "Le serveur du domaine demande un second facteur : cette vérification n'est pas possible ici": (
        "The domain server asks for a second factor: this check cannot be done here"
    ),
    "Le mot de passe d'un compte du domaine se change dans l'annuaire, pas ici": (
        "A domain account's password is changed in the directory, not here"
    ),
    "Clé de chiffrement des secrets absente : relancez l'installation pour la créer": (
        "The key that encrypts secrets is missing: run the installer again to create it"
    ),
    "Pour activer RADIUS, indiquez au moins un serveur avec son secret partagé": (
        "To turn RADIUS on, enter at least one server with its shared secret"
    ),
    "Indiquez le nom NetBIOS du domaine (CORP par exemple)": "Enter the domain NetBIOS name (CORP for example)",
    "Indiquez le secret partagé de ce serveur": "Enter this server's shared secret",
    "Aucun serveur RADIUS enregistré : renseignez un serveur à tester": "No RADIUS server saved: enter a server to test",
    "aucun serveur configuré": "no server configured",
    "injoignable": "unreachable",
    "réponse non authentifiée (secret partagé incorrect ?)": "unauthenticated answer (wrong shared secret?)",
    "réponse sans Message-Authenticator": "answer without Message-Authenticator",
    "échange EAP interrompu": "EAP exchange interrupted",
    "échange EAP trop long": "EAP exchange too long",
    "le serveur n'a pas prouvé qu'il connaît le mot de passe (MS-CHAP2-Success)": (
        "the server did not prove it knows the password (MS-CHAP2-Success)"
    ),
    "Mot de passe incorrect": "Incorrect password",
    "Mot de passe ou code TOTP incorrect": "Incorrect password or TOTP code",
    "Mot de passe actuel incorrect": "Current password is incorrect",
    "La double authentification est déjà active": "Two-factor authentication is already on",
    "La double authentification n'est pas active": "Two-factor authentication is not on",
    "Commencez par générer un secret": "Generate a secret first",
    "Code incorrect : vérifiez l'heure de votre téléphone": "Wrong code: check the time on your phone",
    "Trop de tentatives. Réessayez dans {n} minute.": "Too many attempts. Try again in {n} minute.",
    "{n} clés d'accès au plus par compte": "{n} passkeys at most per account",
    "Cette clé d'accès est déjà enregistrée": "This passkey is already registered",
    "Trop de tentatives. Réessayez dans {n} minutes.": "Too many attempts. Try again in {n} minutes.",
    "Trop de requêtes, ralentissez.": "Too many requests, slow down.",
    # Journaux
    "Erreur interne du serveur": "Internal server error",
    "Indiquez le serveur syslog": "Enter the syslog server",
    "indiquez le serveur syslog": "enter the syslog server",
    "nom ou adresse du serveur invalide": "invalid server name or address",
    "Message envoyé à {target}": "Message sent to {target}",
    "Échec de l'envoi : {reason}": "Sending failed: {reason}",
    "Journaux système indisponibles : le service mind-mapper-journaux n'est pas installé sur ce serveur "
    "(relancez l'installation pour l'ajouter)": (
        "System logs unavailable: the mind-mapper-journaux service is not installed on this server "
        "(run the installer again to add it)"
    ),
    "Le service mind-mapper-journaux n'a pas répondu : voir « systemctl status mind-mapper-journaux »": (
        "The mind-mapper-journaux service did not answer: see “systemctl status mind-mapper-journaux”"
    ),
    "Compte verrouillé après trop d'échecs. Un administrateur doit le déverrouiller.": (
        "Account locked after too many failures. An administrator has to unlock it."
    ),
    "Origine refusée": "Origin refused",
    "Requête trop volumineuse": "Request too large",
    # Mots de passe
    "au moins 12 caractères": "at least 12 characters",
    "256 caractères au maximum": "256 characters at most",
    "au moins trois types de caractères parmi minuscules, majuscules, chiffres et symboles": (
        "at least three kinds of characters among lowercase, uppercase, digits and symbols"
    ),
    "trop facile à deviner": "too easy to guess",
    "différent du mot de passe actuel": "different from the current password",
    "Le mot de passe doit faire au moins 12 caractères.": "The password must be at least 12 characters long.",
    "adresse invalide": "invalid address",
    # Comptes
    "Compte introuvable": "Account not found",
    "Compte introuvable ou désactivé": "Account not found or disabled",
    "Un compte existe déjà avec cette adresse": "An account already exists with this address",
    "Vous ne pouvez pas retirer vos propres droits ni désactiver votre compte": (
        "You cannot remove your own rights or disable your own account"
    ),
    "Il doit rester au moins un administrateur actif": "At least one active administrator must remain",
    "Cet intervenant n'a pas d'accès : utilisez « Ouvrir un accès »": ("This person has no login: use “Give access”"),
    "Désactivez votre propre TOTP depuis « Mon compte »": "Turn off your own TOTP from “My account”",
    "Ce compte a déjà un accès": "This account already has a login",
    "Vous ne pouvez pas supprimer votre propre compte": "You cannot delete your own account",
    "une adresse est nécessaire pour se connecter": "an email address is needed to sign in",
    # Interventions, carte, membres
    "Type d'intervention inconnu : {kind}": "Unknown intervention type: {kind}",
    "Intervention introuvable": "Intervention not found",
    # Corbeille
    "Intervention introuvable dans la corbeille": "Intervention not found in the bin",
    "Élément introuvable dans la corbeille": "Item not found in the bin",
    "Cette tâche est déjà sur la carte": "This task is already on the map",
    "Cet élément existe déjà": "This item already exists",
    "Ce code est déjà pris par une autre intervention": "This code is already used by another intervention",
    "Ce code est déjà pris par une intervention de la corbeille : restaurez-la ou choisissez un autre code": (
        "This code is used by an intervention in the bin: restore it or pick another code"
    ),
    "La tâche parente n'existe plus : la tâche revient à la racine de la carte": (
        "The parent task no longer exists: the task comes back at the root of the map"
    ),
    "Personnes supprimées depuis, non réaffectées : {n}": "People deleted since then, not reassigned: {n}",
    "Dépendances non remises (tâche effacée ou boucle) : {n}": "Dependencies not restored (task gone or loop): {n}",
    "saisissez le code « {code} » pour confirmer": "type the code “{code}” to confirm",
    "Personne introuvable": "Person not found",
    "Nœud introuvable": "Node not found",
    "Le nœud a été modifié entre-temps, rechargez-le": "The node was changed in the meantime, reload it",
    "Cette personne n'est pas affectée à la tâche": "This person is not assigned to the task",
    "Impossible de rattacher une tâche à elle-même ou à l'une de ses sous-tâches": (
        "A task cannot be attached to itself or to one of its subtasks"
    ),
    "Une tâche ne peut pas dépendre d'elle-même": "A task cannot depend on itself",
    "Ce lien existe déjà": "This link already exists",
    # Jour J et notifications
    "Cette tâche n'est pas bloquée": "This task is not blocked",
    "Adresse refusée : {reason}": "Address refused: {reason}",
    "Pour activer le mail, indiquez le serveur et l'adresse d'expédition": "To turn on email, enter the server and the sender address",
    "adresse locale refusée": "local address refused",
    "adresse du réseau privé refusée (à autoriser par l'administrateur)": "private network address refused (an administrator can allow it)",
    "HTTPS obligatoire": "HTTPS required",
    "identifiants dans l'adresse refusés": "credentials in the address are not allowed",
    "nom introuvable": "name not found",
    "Ce lien créerait une boucle de dépendances": "This link would create a dependency loop",
    "La fin de la fenêtre doit être après son début": "The window must end after it starts",
    "Lien introuvable": "Link not found",
    "Une personne existe déjà avec cette adresse : choisissez-la dans la liste": (
        "A person already exists with this address: pick them from the list"
    ),
    "Élément introuvable": "Item not found",
    "Modèle de check-list introuvable": "Checklist template not found",
    "Une check-list ne peut pas dépasser 1000 éléments": "A checklist cannot have more than 1000 items",
    "La liste doit contenir chaque élément de la check-list une fois": (
        "The list must contain each checklist item exactly once"
    ),
    "Cet intervenant n'a pas d'accès à l'application : un administrateur doit d'abord lui en ouvrir un": (
        "This person has no login to the application: an administrator must give them access first"
    ),
    "Ce compte n'est pas membre": "This account is not a member",
    "L'intervention doit garder au moins un chef de projet": "The intervention must keep at least one project lead",
    # Personnalisation
    "Rubrique inconnue": "Unknown section",
    "logo attendu en PNG, JPEG, WebP ou SVG": "logo must be PNG, JPEG, WebP or SVG",
    "deux types d'intervention ont le même code": "two intervention types share the same code",
    "deux modèles de check-list ont le même code": "two checklist templates share the same code",
    # Plan d'adressage
    "Plan d'adressage introuvable": "Addressing plan not found",
    "Ligne introuvable": "Row not found",
    "Un plan s'appelle déjà « {label} »": "A plan is already called “{label}”",
    "Le plan « {label} » contient encore {n} équipement(s) : supprimez-les ou déplacez-les d'abord": (
        "Plan “{label}” still holds {n} device(s): delete or move them first"
    ),
    "ancien réseau": "old network",
    "nouveau réseau": "new network",
    "passerelle": "gateway",
    "{name} : {value} n'est pas l'adresse du réseau, vouliez-vous dire {fixed} ?": (
        "{name}: {value} is not the network address, did you mean {fixed}?"
    ),
    "{name} : {value} n'est pas un réseau valide (ex. 10.20.30.0/24)": (
        "{name}: {value} is not a valid network (e.g. 10.20.30.0/24)"
    ),
    "{name} : seul l'IPv4 est pris en charge pour l'instant": "{name}: only IPv4 is supported for now",
    "passerelle : {ip} n'est pas une adresse IPv4": "gateway: {ip} is not an IPv4 address",
    "passerelle : {ip} est hors de {net}": "gateway: {ip} is outside {net}",
    "ancienne IP invalide": "invalid old IP",
    "ancienne IP hors {net}": "old IP outside {net}",
    "nouvelle IP invalide": "invalid new IP",
    "hors du plan {net}": "outside plan {net}",
    "adresse réseau ou broadcast": "network or broadcast address",
    "identique à la passerelle": "same as the gateway",
    "doublon avec {list}": "duplicate of {list}",
    "en-tête attendu : equipement;type;plan;ancienne_ip;nouvelle_ip (type et ancienne_ip facultatifs)": (
        "expected header: equipement;type;plan;ancienne_ip;nouvelle_ip (type and ancienne_ip are optional)"
    ),
    "ligne {n} : plan « {plan} » inconnu, créez-le d'abord": "row {n}: unknown plan “{plan}”, create it first",
    "ligne {n} : nom d'équipement ou adresse manquant": "row {n}: device name or address missing",
    "ligne {n} ({host}) : {list}": "row {n} ({host}): {list}",
    "… import arrêté après 50 erreurs": "… import stopped after 50 errors",
    "aucune ligne à importer": "no rows to import",
    # Export et import d'une intervention
    "fichier trop volumineux (20 Mo au maximum)": "file too large (20 MB at most)",
    "fichier vide": "empty file",
    "le fichier n'est pas un JSON lisible": "the file is not readable JSON",
    # Rapport et bibliothèque de modèles
    "Le rapport a été modifié entre-temps : rechargez-le avant d'enregistrer": (
        "The report was changed in the meantime: reload it before saving"
    ),
    "Rapport verrouillé : déverrouillez-le pour le modifier": "Report locked: unlock it to edit it",
    "Les thèmes ajustés à l'export sont désactivés": "Adjusted export themes are turned off",
    "20 modèles au plus : supprimez-en un avant d'en importer un autre": "20 templates at most: delete one before importing another",
    "Ce fichier n'est pas un modèle PowerPoint (.potx ou .pptx)": "This file is not a PowerPoint template (.potx or .pptx)",
    "Ce modèle n'a aucune disposition de diapositive": "This template has no slide layout",
    "Cette disposition n'existe pas dans le modèle": "This layout does not exist in the template",
    "Fichier vide": "Empty file",
    "Modèle PowerPoint introuvable": "PowerPoint template not found",
    "Modèle refusé : archive anormale": "Template rejected: abnormal archive",
    "Modèle refusé : contenu XML non autorisé": "Template rejected: XML content not allowed",
    "Modèle refusé : il charge du contenu à l'extérieur du fichier": "Template rejected: it loads content from outside the file",
    "Modèle refusé : il contient des macros ou des contrôles ActiveX": "Template rejected: it contains macros or ActiveX controls",
    "Modèle trop volumineux (20 Mo au maximum)": "Template too large (20 MB at most)",
    "Pas de miniature dans ce modèle": "No thumbnail in this template",
    "PowerPoint ne pourrait pas ouvrir ce fichier : il semble abîmé": "PowerPoint could not open this file: it looks damaged",
    "Seuls les fichiers .potx et .pptx sont acceptés (pas de .pptm ni .potm)": "Only .potx and .pptx files are accepted (no .pptm or .potm)",
    "Le moteur PDF n'est pas disponible sur ce serveur : relancez l'installateur pour le mettre en place": (
        "The PDF engine is not available on this server: run the installer again to set it up"
    ),
    "Modèle introuvable": "Template not found",
    "Un modèle porte déjà ce nom": "A template with this name already exists",
    "Seuls l'auteur du modèle et les administrateurs peuvent le modifier": (
        "Only the template's author and administrators can edit it"
    ),
    "Seuls l'auteur du modèle et les administrateurs peuvent le supprimer": (
        "Only the template's author and administrators can delete it"
    ),
    "ce fichier n'est ni un modèle ni un export d'intervention Mind Mapper": (
        "this file is neither a Mind Mapper template nor an intervention export"
    ),
    "modèle au format {v}, plus récent que cette installation (format {cur}) : mettez Mind Mapper à jour avant d'importer": (
        "template in format {v}, newer than this installation (format {cur}): update Mind Mapper before importing"
    ),
    "contenu du modèle manquant": "template content missing",
    "contenu du modèle illisible": "unreadable template content",
    "ce fichier n'est pas un export de projet Mind Mapper": "this file is not a Mind Mapper project export",
    "version du fichier illisible": "unreadable file version",
    "fichier au format {v}, plus récent que cette installation (format {cur}) : mettez Mind Mapper à jour avant d'importer": (
        "file uses format {v}, newer than this installation (format {cur}): update Mind Mapper before importing"
    ),
    "plus de {n} points de check-list": "more than {n} checklist items",
    "tâche « {t} » : parent « {p} » inconnu": "task “{t}”: unknown parent “{p}”",
    "tâche « {t} » : personne « {p} » inconnue": "task “{t}”: unknown person “{p}”",
    "la tâche « {t} » est sa propre ancêtre": "task “{t}” is its own ancestor",
    "dépendance {a} → {b} invalide": "invalid dependency {a} → {b}",
    "adresse {ip} : équipement ou plan inconnu": "address {ip}: unknown device or plan",
    "livrable « {t} » : responsable inconnu": "deliverable “{t}”: unknown owner",
    "incident rattaché à une tâche inconnue": "incident attached to an unknown task",
    "registre « {t} » : catégorie « {c} » inconnue": "register “{t}”: unknown category “{c}”",
    "registre « {t} » : étape « {c} » inconnue": "register “{t}”: unknown step “{c}”",
    "registre « {t} » : dépendance « {c} » invalide": "register “{t}”: invalid dependency “{c}”",
    "{kind} « {ref} » présent deux fois": "{kind} “{ref}” appears twice",
    "type d'intervention « {k} » inconnu ici, remplacé par « mixte »": (
        "intervention type “{k}” is unknown here, replaced by “mixte”"
    ),
    "le code {c} existe déjà ici, l'intervention importée s'appelle {n}": (
        "code {c} already exists here, the imported intervention is named {n}"
    ),
    # Lecture de documents
    "format non pris en charge ({ext}) ; formats acceptés : {list}": "unsupported format ({ext}); accepted formats: {list}",
    "inconnu": "unknown",
    "archive trop volumineuse une fois décompressée": "archive too large once decompressed",
    "document OpenDocument vide": "empty OpenDocument file",
    "ce PDF ne contient pas de texte (document scanné ?) : il faudrait d'abord le passer en OCR": (
        "this PDF has no text (scanned document?): run it through OCR first"
    ),
    "fichier {fmt} illisible ou abîmé ({err})": "{fmt} file unreadable or damaged ({err})",
    "classeur Excel illisible ({err})": "unreadable Excel workbook ({err})",
    "PDF protégé par mot de passe : enregistrez-le sans protection puis réessayez": (
        "password-protected PDF: save it without protection and try again"
    ),
    "PDF illisible ({err})": "unreadable PDF ({err})",
    "OpenDocument texte": "OpenDocument text",
    "OpenDocument classeur": "OpenDocument spreadsheet",
    "feuille « {name} »": "sheet “{name}”",
    "tâches (colonnes non reconnues)": "tasks (columns not recognised)",
    "{where} : colonnes non reconnues, chaque ligne a été reprise comme une tâche": (
        "{where}: columns not recognised, each row became a task"
    ),
    "{where} : {n} équipement(s) sans nouvelle adresse, gardé(s) dans l'inventaire": (
        "{where}: {n} device(s) without a new address, kept in the inventory"
    ),
    "{where} : réseau non précisé pour {n} ligne(s), un /24 a été supposé (à vérifier)": (
        "{where}: no network given for {n} row(s), a /24 was assumed (please check)"
    ),
    "aucune structure trouvée dans le document": "no structure found in the document",
    "document très long : seules les {n} premières tâches ont été reprises": (
        "very long document: only the first {n} tasks were kept"
    ),
    "adresse {ip} attribuée deux fois : seule la première est gardée": (
        "address {ip} assigned twice: only the first one is kept"
    ),
    # Serveur, certificats, port
    "Un changement de réglage du serveur est déjà en cours": "A server setting change is already in progress",
    "Rien à exporter : aucun certificat déposé, ou pas de chaîne": "Nothing to export: no certificate uploaded, or no chain",
    "Seule la clé d'un certificat déposé peut être exportée, pas celle du certificat interne": (
        "Only the key of an uploaded certificate can be exported, not the internal one"
    ),
    "fournissez soit un fichier PFX, soit le certificat et la clé en PEM": (
        "provide either a PFX file, or the certificate and key as PEM"
    ),
    "le certificat et la clé privée sont nécessaires": "the certificate and private key are required",
    "Dossier des certificats inaccessible": "Certificate folder not reachable",
    "Dossier d'échange inaccessible": "Exchange folder not reachable",
    "L'export a échoué": "The export failed",
    "fichier PFX mal transmis (base64 attendu)": "PFX file badly sent (base64 expected)",
    "la clé privée n'est pas chiffrée : laissez le mot de passe vide": (
        "the private key is not encrypted: leave the password empty"
    ),
    "la clé privée est protégée par un mot de passe : indiquez-le": "the private key is password-protected: enter the password",
    "mot de passe de la clé privée incorrect": "wrong private key password",
    "la clé privée n'est pas un fichier PEM lisible (BEGIN PRIVATE KEY)": (
        "the private key is not a readable PEM file (BEGIN PRIVATE KEY)"
    ),
    "signature invalide : « {a} » n'est pas signé par la clé de « {b} »": "invalid signature: “{a}” is not signed by the key of “{b}”",
    "le certificat « {cn} » de la chaîne ne se rattache pas au certificat du serveur": (
        "certificate “{cn}” in the chain does not link to the server certificate"
    ),
    "clé RSA de {n} bits : 2048 bits au minimum": "{n}-bit RSA key: 2048 bits minimum",
    "type de clé non pris en charge (RSA ou ECDSA attendu)": "unsupported key type (RSA or ECDSA expected)",
    "la clé privée ne correspond pas au certificat": "the private key does not match the certificate",
    "certificat expiré depuis le {d}": "certificate expired on {d}",
    "certificat valable seulement à partir du {d}": "certificate only valid from {d}",
    "le certificat ne couvre pas {domain} (noms présents : {list})": "the certificate does not cover {domain} (names found: {list})",
    "aucun nom": "no name",
    "c'est un certificat d'autorité (CA), pas un certificat de serveur": "this is a CA certificate, not a server certificate",
    "fichier trop volumineux pour un certificat (64 Ko au plus)": "file too large for a certificate (64 KB at most)",
    "le certificat n'est pas un fichier PEM lisible (BEGIN CERTIFICATE)": (
        "the certificate is not a readable PEM file (BEGIN CERTIFICATE)"
    ),
    "la chaîne n'est pas un fichier PEM lisible": "the chain is not a readable PEM file",
    "chaîne trop longue ({n} certificats au plus)": "chain too long ({n} certificates at most)",
    "fichier PFX illisible ou mot de passe incorrect": "unreadable PFX file or wrong password",
    "le fichier PFX doit contenir le certificat du serveur et sa clé privée": (
        "the PFX file must contain the server certificate and its private key"
    ),
    "Mind Mapper écoute déjà sur le port {p}": "Mind Mapper already listens on port {p}",
    "le port 80 sert à la redirection HTTP, choisissez un autre port HTTPS": (
        "port 80 is used for the HTTP redirect, choose another HTTPS port"
    ),
    "le port {p} est celui de l'API locale": "port {p} is the local API port",
    "choisissez 443 ou un port entre 1024 et 65535": "choose 443 or a port between 1024 and 65535",
    "mot de passe du fichier exporté : 12 caractères au minimum": "export file password: 12 characters minimum",
    "mot de passe du fichier exporté : 128 caractères au maximum": "export file password: 128 characters maximum",
    "mot de passe du fichier exporté : pas de retour à la ligne": "export file password: no line breaks",
    "certificat du serveur seul": "server certificate only",
    "chaîne (intermédiaires et racine)": "chain (intermediates and root)",
    "certificat et chaîne": "certificate and chain",
    # Messages du service système mind-mapper-tls (install.sh)
    "Port invalide : {p}": "Invalid port: {p}",
    "Le port 80 sert à la redirection HTTP, choisissez un autre port HTTPS": (
        "Port 80 is used for the HTTP redirect, choose another HTTPS port"
    ),
    "Le port {p} est celui de l'API locale": "Port {p} is the local API port",
    "Choisissez 443 ou un port entre 1024 et 65535": "Choose 443 or a port between 1024 and 65535",
    "Le port {p} est déjà utilisé par {who}": "Port {p} is already used by {who}",
    "Le port 80 (redirection vers HTTPS) est déjà utilisé par {who}": "Port 80 (redirect to HTTPS) is already used by {who}",
    "SELinux refuse le port {p}": "SELinux refuses port {p}",
    "firewalld n'a pas pu ouvrir le port {p}": "firewalld could not open port {p}",
    "Configuration refusée par {proxy} : le port {p} est conservé": "Configuration refused by {proxy}: port {p} is kept",
    "{proxy} n'a pas pu recharger : le port {p} est conservé": "{proxy} could not reload: port {p} is kept",
    "Mind Mapper ne répond pas sur le port {p} : retour au port {old}": (
        "Mind Mapper does not answer on port {p}: back to port {old}"
    ),
    "Mind Mapper répond maintenant sur {url}": "Mind Mapper now answers on {url}",
    "Aucun certificat déposé : rien à exporter": "No certificate uploaded: nothing to export",
    "Mot de passe d'export manquant": "Export password missing",
    "Demande d'export refusée (fichier inattendu)": "Export request refused (unexpected file)",
    "openssl n'a pas pu fabriquer le fichier PFX": "openssl could not build the PFX file",
    "Clé privée exportée dans un fichier PFX chiffré, à télécharger dans les 5 minutes": (
        "Private key exported to an encrypted PFX file, download it within 5 minutes"
    ),
    "Certificat illisible": "Unreadable certificate",
    "Clé privée illisible ou protégée par un mot de passe": "Private key unreadable or password-protected",
    "La clé privée ne correspond pas au certificat": "The private key does not match the certificate",
    "Certificat expiré": "Certificate expired",
    "Le certificat ne couvre pas {domain}": "The certificate does not cover {domain}",
    "Certificat installé et pris en compte par {proxy}": "Certificate installed and loaded by {proxy}",
    "Retour au certificat interne": "Back to the internal certificate",
    "Demande inconnue": "Unknown request",
    "Configuration refusée par {proxy} : certificat précédent conservé": (
        "Configuration refused by {proxy}: previous certificate kept"
    ),
    "{proxy} n'a pas pu recharger : certificat précédent conservé": "{proxy} could not reload: previous certificate kept",
    "Erreur inattendue, voir journalctl -u mind-mapper-tls": "Unexpected error, see journalctl -u mind-mapper-tls",
    # Vérifications automatiques
    "Les vérifications automatiques sont désactivées": "Automatic checks are turned off",
    "Trop de vérifications, réessayez dans une minute.": "Too many checks, try again in a minute.",
    "Aucune vérification sur cet élément": "No check on this item",
    "{host} introuvable dans le DNS": "{host} not found in DNS",
    "{a} refusée : {why}": "{a} refused: {why}",
    "boucle locale": "loopback",
    "adresse de lien local": "link-local address",
    "adresse multicast": "multicast address",
    "adresse non spécifiée": "unspecified address",
    "adresse réservée": "reserved address",
    "{a} est en dehors des réseaux autorisés pour les vérifications": "{a} is outside the networks allowed for checks",
    "ping ICMP non autorisé pour le service (voir net.ipv4.ping_group_range)": (
        "ICMP ping not allowed for the service (see net.ipv4.ping_group_range)"
    ),
    "ping impossible sur ce serveur : {e}": "ping not possible on this server: {e}",
    "{address} répond au ping en {ms} ms": "{address} answers ping in {ms} ms",
    "{address} ne répond pas au ping ({s} s)": "{address} does not answer ping ({s} s)",
    "{address} injoignable : {e}": "{address} unreachable: {e}",
    "{address} ne répond pas sur le port {port} ({s} s)": "{address} does not answer on port {port} ({s} s)",
    "{address} refuse la connexion sur le port {port}": "{address} refuses connections on port {port}",
    "port {port} ouvert sur {address} en {ms} ms": "port {port} open on {address} in {ms} ms",
    "{host} ne répond pas ({s} s)": "{host} does not answer ({s} s)",
    "{url} répond {code} au lieu de {want}": "{url} answers {code} instead of {want}",
    "{url} répond {code} en {ms} ms, certificat non reconnu": "{url} answers {code} in {ms} ms, certificate not trusted",
    "{url} répond {code} en {ms} ms": "{url} answers {code} in {ms} ms",
    "réponse qui n'est pas du HTTP": "response is not HTTP",
    "{name} pointe bien vers {want}": "{name} points to {want} as expected",
    "{name} pointe vers {shown}, pas vers {want}": "{name} points to {shown}, not to {want}",
    "{name} est résolu en {shown}": "{name} resolves to {shown}",
    "adresse web attendue, commençant par http:// ou https://": "web address expected, starting with http:// or https://",
    "pas d'identifiant ni de mot de passe dans l'adresse": "no username or password in the address",
    "nom d'hôte ou adresse IP invalide": "invalid host name or IP address",
    "port invalide": "invalid port",
    "caractère interdit dans le chemin": "forbidden character in the path",
    "code attendu sous la forme 200 ou 200-399": "expected code written as 200 or 200-399",
    "code attendu entre 100 et 599": "expected code between 100 and 599",
    "cible obligatoire": "target required",
    "port obligatoire pour une vérification de port TCP": "port required for a TCP port check",
    "pour une vérification DNS, la cible est un nom, pas une adresse": "for a DNS check, the target is a name, not an address",
    "l'adresse attendue doit être une adresse IP": "the expected address must be an IP address",
    "réseau invalide : {raw}": "invalid network: {raw}",
    "un réseau qui couvre tout Internet (/0) n'est pas accepté": "a network covering the whole Internet (/0) is not accepted",
    # Validation Pydantic : « Value error, <message> »
    "Value error, {m}": "Value error, {m}",
    "dates attendues avec leur fuseau": "dates must include their time zone",
    "période de 62 jours au plus": "period of 62 days at most",
}

_MARK = re.compile(r"\{(\w+)\}")


def _compile(template: str) -> re.Pattern[str]:
    out, pos = [], 0
    for m in _MARK.finditer(template):
        out.append(re.escape(template[pos : m.start()]))
        out.append(f"(?P<{m.group(1)}>.+?)")
        pos = m.end()
    out.append(re.escape(template[pos:]))
    return re.compile("^" + "".join(out) + "$", re.DOTALL)


_EXACT = {fr: en for fr, en in MESSAGES.items() if not _MARK.search(fr)}
# Les modèles les plus longs d'abord : le plus précis l'emporte
_PATTERNS = sorted(
    ((_compile(fr), en) for fr, en in MESSAGES.items() if _MARK.search(fr)),
    key=lambda p: -len(_MARK.sub("", p[0].pattern)),
)


def translate(text: str, lang: Lang, depth: int = 0) -> str:
    """Traduit un message de l'application. Un texte inconnu est rendu tel quel."""
    if lang == "fr" or not text or depth > 4:
        return text
    if text in _EXACT:
        return _EXACT[text]
    for pattern, en in _PATTERNS:
        m = pattern.match(text)
        if m:
            values = {k: translate(v, lang, depth + 1) for k, v in m.groupdict().items()}
            return _MARK.sub(lambda x, values=values: values[x.group(1)], en)
    # Messages assemblés : « a ; b » (import) ou « a, b » (liste de problèmes)
    for sep in ("; ", ", "):
        if sep in text:
            parts = text.split(sep)
            done = [translate(p, lang, depth + 1) for p in parts]
            if done != parts:
                return sep.join(done)
    return text


def translate_payload(value, lang: Lang, inside: bool = False):
    """Parcourt une réponse JSON et traduit les seuls champs de message."""
    if isinstance(value, dict):
        return {k: translate_payload(v, lang, inside or k in MESSAGE_KEYS) for k, v in value.items()}
    if isinstance(value, list):
        return [translate_payload(v, lang, inside) for v in value]
    if isinstance(value, str) and inside:
        return translate(value, lang)
    return value


def pick_lang(accept_language: str | None) -> Lang:
    """Première langue prise en charge dans Accept-Language, sinon le français."""
    if not accept_language:
        return "fr"
    weighted = []
    for i, part in enumerate(accept_language.split(",")):
        tag, _, params = part.strip().partition(";")
        q = 1.0
        if params.strip().startswith("q="):
            try:
                q = float(params.strip()[2:])
            except ValueError:
                q = 0.0
        weighted.append((-q, i, tag.strip().lower()[:2]))
    for _, _, primary in sorted(weighted):
        if primary in LANGS:
            return primary  # type: ignore[return-value]
    return "fr"


def request_lang(request) -> Lang:
    return pick_lang(request.headers.get("accept-language"))


class Translate:
    """Middleware ASGI : traduit les messages des réponses JSON quand l'anglais est demandé."""

    def __init__(self, app) -> None:
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or not scope["path"].startswith("/api/"):
            return await self.app(scope, receive, send)
        accept = next((v.decode("latin-1") for k, v in scope["headers"] if k.lower() == b"accept-language"), None)
        lang = pick_lang(accept)
        if lang == "fr":
            return await self.app(scope, receive, send)

        start: dict | None = None
        chunks: list[bytes] = []
        passthrough = False

        async def capture(message):
            nonlocal start, passthrough
            if message["type"] == "http.response.start":
                headers = {k.lower(): v for k, v in message.get("headers", [])}
                is_json = headers.get(b"content-type", b"").startswith(b"application/json")
                is_file = b"attachment" in headers.get(b"content-disposition", b"")
                if not is_json or is_file:
                    passthrough = True
                    return await send(message)
                start = message
                return None
            if passthrough:
                return await send(message)
            chunks.append(message.get("body", b""))
            if message.get("more_body"):
                return None
            body = b"".join(chunks)
            try:
                body = json.dumps(translate_payload(json.loads(body), lang), ensure_ascii=False).encode()
            except ValueError:
                pass
            if start is None:  # corps sans en-tête : ne devrait pas arriver avec Starlette
                return await send({"type": "http.response.body", "body": body})
            headers = [(k, v) for k, v in start.get("headers", []) if k.lower() != b"content-length"]
            headers.append((b"content-length", str(len(body)).encode()))
            await send({**start, "headers": headers})
            await send({"type": "http.response.body", "body": body})

        await self.app(scope, receive, capture)
