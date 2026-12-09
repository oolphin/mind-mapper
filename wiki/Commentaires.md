Une question sur une tâche, une précision du câbleur, la capture de la baie ou la config du switch : tout ça finissait dans un mail ou dans Teams, loin de la tâche. Chaque tâche a maintenant son fil de commentaires, avec des pièces jointes et des mentions.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/oolphin/mind-mapper/main/docs/captures/sombre/commentaires.png">
  <img src="https://raw.githubusercontent.com/oolphin/mind-mapper/main/docs/captures/clair/commentaires.png" alt="Panneau d'une tâche avec trois commentaires : un schéma de câblage en vignette, un PDF et un fichier de configuration joints, et des mentions surlignées" width="900">
</picture>

## Écrire

Le fil est en bas du panneau de la tâche, sous la recette. Tapez votre message, puis **Publier** (ou Ctrl+Entrée). Les techniciens, les chefs de projet et les administrateurs peuvent écrire ; les lecteurs lisent seulement.

Sur la carte, une petite bulle avec un chiffre indique les tuiles qui ont des commentaires.

On modifie ou supprime ses propres messages. Un chef de projet peut supprimer celui de quelqu'un d'autre, pour faire le ménage. Un message modifié porte la mention « modifié ».

## Mentionner quelqu'un

Tapez **@** puis le début d'un nom : la liste propose les personnes de l'intervention, on choisit avec les flèches et Entrée (ou à la souris). La personne mentionnée reçoit une notification « vous a mentionné », dans la cloche et par les canaux qu'elle a choisis. On ne peut mentionner que des gens qui ont accès à l'intervention.

Les intervenants de la tâche sont aussi prévenus d'un nouveau commentaire, même sans mention. Chacun peut couper l'un ou l'autre dans ses réglages de notifications. Modifier un message ne renvoie de notification qu'aux nouvelles personnes mentionnées.

## Joindre des fichiers

Le trombone ajoute jusqu'à 5 fichiers par message, 10 Mo chacun. Les fichiers acceptés :

| Type | Extensions |
|---|---|
| Images | png, jpg, gif, webp (affichées en vignette) |
| Documents | pdf, docx, xlsx, pptx, vsdx, odt, ods, odp, odg |
| Texte | txt, log, cfg, conf, md, csv, json, yaml |

Le serveur ne se fie pas à l'extension : il regarde le contenu. Une image doit en être une, un PDF doit commencer comme un PDF, un fichier texte ne doit pas cacher de binaire. Les documents Office et LibreOffice sont ouverts pour vérifier leur structure, et refusés s'ils contiennent des macros ou des contrôles ActiveX. Les archives qui gonflent démesurément à la décompression sont refusées aussi. Le message d'erreur dit pourquoi.

Rien n'est jamais exécuté ni affiché tel quel par le navigateur : les fichiers sont toujours proposés en téléchargement, sauf les images, montrées en vignette. Ils sont stockés dans la base avec leur empreinte SHA-256, pas sur le disque du serveur.

## Ce qui se passe quand la tâche disparaît

Une tâche supprimée part à la corbeille avec ses commentaires. Restaurée, elle les retrouve. Quand la corbeille est vidée, les commentaires et leurs fichiers sont effacés avec elle.
