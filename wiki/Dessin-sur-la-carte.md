Parfois le plan est plus vite dessiné qu'écrit. Le bouton **Dessiner** de la barre d'outils (sur la carte, pour qui peut la modifier) ouvre un calque transparent posé sur la mind map : on y trace son plan à la souris, au stylet ou au doigt, comme sur un tableau blanc, et Mind Mapper le met au propre en vraies tâches, liens, check-lists et tableaux.

Sur une intervention vide, la carte propose directement « Dessiner le plan à main levée ».

<picture><source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/oolphin/mind-mapper/main/docs/captures/sombre/dessin-a-main-levee.png"><img src="https://raw.githubusercontent.com/oolphin/mind-mapper/main/docs/captures/clair/dessin-a-main-levee.png" alt="Un plan dessiné à main levée sur la carte : une bulle, trois cadres reliés par des flèches, un tableau, et l'aperçu de ce qui sera créé dans le panneau de droite" width="100%"></picture>

## Ce que l'application reconnaît

| Vous dessinez | Il devient |
|---|---|
| un cadre (rectangle) avec un mot dedans | une tâche, dont le mot est le titre |
| une bulle (rond, ovale) | une idée ; avec des branches qui en partent, une phase |
| un losange | un jalon (point clé) |
| un trait entre deux formes | un rattachement : la forme du haut, ou celle d'où partent plusieurs traits, devient la tâche maître |
| une flèche d'une forme à une autre | une dépendance : « celle-ci avant celle-là » |
| une grille (cadre recoupé par des traits qui vont d'un bord à l'autre) | un tableau : une tâche avec une check-list à colonnes, la première ligne sert d'en-tête si elle y ressemble. Le cadre peut être un peu de travers ; des traits qui s'arrêtent au milieu ne font pas un tableau |
| plusieurs lignes écrites dans un cadre | un titre (la première ligne) et une check-list (les suivantes), les puces et tirets sont retirés |
| du texte libre, hors de toute forme | une note ; reliée à une forme par un trait, elle devient une tâche |
| un trait qui arrive sur une tuile existante | la nouvelle forme est rattachée à cette tuile |
| un triangle recoupé de traits d'un côté à l'autre | une pyramide, gardée telle quelle, avec son nombre d'étages |
| un croquis : oiseau, avion, bonhomme, maison, tout ce dont les traits se croisent ou se touchent sans former un cadre | un dessin gardé tel quel sur la carte |
| un gribouillis serré par-dessus des traits | une gomme : les traits recouverts sont effacés |

Un dessin n'est jamais lu comme du texte : quand des traits ne ressemblent pas à des mots (une lettre isolée, des signes sans suite), l'application ne propose aucun titre et garde les traits comme dessin. Dans l'aperçu, chaque élément peut aussi être passé en « Dessin gardé tel quel », et un croquis peut à l'inverse devenir une tâche. Le reste (une flèche qui ne relie rien) n'est pas perdu non plus : on peut le garder sur la carte, comme annotation.

## L'aperçu avant de créer quoi que ce soit

Rien n'est créé pendant qu'on dessine. Dès qu'on lève le stylet un instant, l'analyse repasse et le panneau de droite montre ce qui sera créé ; sur le dessin, chaque forme reconnue est entourée en pointillés avec ce qu'elle va devenir, et les liens prévus sont tracés en couleur.

Dans ce panneau, tout se corrige :

- le type (tâche, phase, jalon, note, tableau), le titre, la check-list et la tâche maître ;
- un mot dont l'application n'est pas sûre porte la marque « à vérifier », et une liste propose les autres lectures possibles ;
- un tableau se relit case par case avant d'être créé ;
- un lien peut être changé en dépendance ou ignoré ;
- une ligne qu'on ne veut pas se décoche.

On choisit aussi ce que devient le dessin une fois appliqué : on l'efface, on garde seulement ce qui n'a pas été reconnu, ou on garde tout comme annotation par-dessus la carte. Le bouton **Appliquer à la carte** (ou Ctrl+Entrée) crée tout d'un coup. **Garder seulement le dessin** pose le croquis sur la carte sans rien créer.

Après coup, un seul Ctrl+Z retire tout ce que le dessin a créé (tuiles, dépendances et annotations), et Ctrl+Y le remet.

<picture><source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/oolphin/mind-mapper/main/docs/captures/sombre/dessin-mis-au-propre.png"><img src="https://raw.githubusercontent.com/oolphin/mind-mapper/main/docs/captures/clair/dessin-mis-au-propre.png" alt="Le même plan une fois appliqué : une phase, trois tâches liées par des dépendances, un tableau de serveurs et une tâche à part" width="100%"></picture>

## Les outils du calque

En haut à gauche : le crayon, la gomme (un trait touché disparaît), la main pour déplacer la carte, cinq couleurs et trois épaisseurs, puis annuler le dernier trait, tout effacer, Apprendre (l'entraînement à votre écriture) et Fermer.

- Ctrl+Z pendant le dessin retire le dernier trait.
- Espace maintenu, le clic du milieu ou deux doigts déplacent la carte ; la molette ou le pincement zooment.
- Avec un stylet, la paume posée sur l'écran est ignorée.
- Échap ferme le calque (avec une confirmation s'il reste des traits non appliqués).

Les annotations gardées sur la carte se sélectionnent d'un clic, se déplacent, se modifient (pour une note) ou se suppriment, et tout cela s'annule aussi par Ctrl+Z.

## L'écriture : ce qu'il faut savoir

La lecture se fait dans le navigateur, sans rien envoyer nulle part. Elle reconnaît les formes de façon fiable ; pour l'écriture, soyons honnêtes sur ce qu'elle sait faire.

**Ce qui marche bien.** Les lettres détachées (script, capitales ou minuscules), les chiffres, les adresses IP, les accents usuels et la ponctuation courante. Un vocabulaire de près de huit cents mots du métier (réseau, serveurs, migration, gestion de projet) en français et en anglais, complété par les mots déjà présents sur la carte, sert à trancher entre deux lectures proches. Sur nos jeux d'essai d'écriture détachée régulière, environ 98 % des mots sont lus juste ; avec une écriture plus irrégulière, autour de 95 %.

**Ce qui marche moins bien.** L'écriture attachée (cursive) n'est pas lue correctement par le moteur intégré, et une écriture très penchée ou très serrée fait des erreurs. Le texte reste alors modifiable dans l'aperçu, avant toute création.

**Pour aller plus loin, quatre façons de faire mieux :**

1. **Apprendre son écriture.** Le bouton « Apprendre » de la barre du calque ouvre une page où l'on écrit chaque lettre quelques fois. Ces modèles sont gardés dans votre compte et servent à toutes les lectures suivantes. Si la case « Apprendre de mes corrections » est cochée, un mot corrigé dans l'aperçu (une ou deux lettres de différence) enseigne aussi ses lettres.
2. **Le moteur du navigateur.** Quand le navigateur sait lire l'écriture lui-même, sur l'appareil (c'est le cas de Chrome sur certains systèmes), il apparaît dans la liste « Lecture par ». Il gère l'écriture attachée.
3. **Le moteur de l'installation.** L'administrateur peut brancher, dans Personnalisation, rubrique « Dessin sur la carte : aide extérieure à la reconnaissance », un modèle capable de lire une image : de préférence hébergé chez vous (Ollama, vLLM, LM Studio), ou un service en ligne (OpenAI, Anthropic, Google Gemini, Mistral, OpenRouter). Il est **coupé d'origine**.
4. **Votre propre service.** Dans Mon compte, rubrique « Mon service de reconnaissance », chacun peut brancher son compte OpenAI, Anthropic (Claude), Google Gemini, Mistral ou OpenRouter avec sa clé d'API. Les appels sont facturés par ce service, sur votre compte. Une adresse libre (un Ollama à vous, un serveur compatible OpenAI) n'est proposée que si l'administrateur l'a permise : c'est le serveur de Mind Mapper qui l'appelle, il ne faut pas qu'un utilisateur puisse lui faire visiter le réseau interne. L'administrateur peut aussi fermer complètement les services personnels.

Ces aides se choisissent dans la liste « Lecture par » de l'aperçu, de deux façons :

- **pour l'écriture** : chaque texte reconnu est relu par le service, les formes restent analysées dans le navigateur ;
- **pour tout le dessin** : l'image entière lui est envoyée, et c'est lui qui dit ce qui est une tâche, un tableau, une flèche ou un croquis. Sa lecture arrive dans le même aperçu, modifiable de la même façon ; revenir au moteur intégré remet l'analyse locale à l'écran.

Seule l'image des traits est envoyée, jamais les autres données de l'intervention, et seulement quand on choisit le service dans l'aperçu. Chaque réglage a un bouton **Tester** : il vérifie que le service répond et que la clé est acceptée, puis, si l'on a tracé quelque chose dans la case d'essai (un mot, ou un petit plan), il montre ce que le service en a lu. Les clés d'accès sont chiffrées sur le serveur et ne se relisent jamais ; « Oublier ce service » efface tout.

Quel que soit le moteur, c'est l'aperçu qui fait foi : rien n'arrive sur la carte sans être passé sous vos yeux.

## Droits et journal

Seuls ceux qui peuvent modifier la carte voient le bouton Dessiner. La création se fait en une seule fois côté serveur : si un élément pose problème (une boucle de dépendances, une tâche maître disparue entre-temps), rien n'est créé et le message dit pourquoi. Chaque mise au propre est inscrite au journal d'audit, avec le nombre de tâches, de dépendances et d'annotations créées.
