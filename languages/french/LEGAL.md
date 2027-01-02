# Smart Citizen : mentions légales et conformité

> Cette page est une traduction fournie à titre d'information. **La version anglaise fait foi** ; en cas de divergence, le texte anglais (et les fichiers `LICENSE` et `NOTICE` livrés à côté de l'exécutable) prévaut.

Cette page rassemble en un seul endroit toutes les informations juridiques, de licence et de gestion des données de Smart Citizen. Si quelque chose ici contredit les fichiers `LICENSE` ou `NOTICE` livrés à côté de l'exécutable, ces fichiers font autorité.

## Reconnaissance Star Citizen / Cloud Imperium

Smart Citizen est un **outil communautaire non officiel** pour Star Citizen. Il n'est ni développé, ni approuvé, ni sponsorisé, ni affilié à Cloud Imperium Games (CIG) ou Roberts Space Industries (RSI) de quelque manière que ce soit. Smart Citizen relève des directives « Made by the Community » de CIG pour les contenus et outils créés par les fans.

**Star Citizen®**, **Roberts Space Industries®** et **Cloud Imperium®** sont des marques déposées de Cloud Imperium Rights LLC et Cloud Imperium Rights Ltd. Toutes les données du jeu Star Citizen, y compris le contenu de `Data.p4k`, les modèles de vaisseaux et de composants, les noms d'objets, les textes de mission et le lore, sont la propriété intellectuelle de Cloud Imperium Rights LLC.

Hormis les images de vaisseaux, les logos de constructeurs et le symbole de l'aUEC qu'affiche la superposition (voir *Logiciels tiers embarqués*), Smart Citizen ne redistribue aucun contenu de CIG ou RSI. L'application lit des fichiers depuis **votre propre installation licenciée de Star Citizen** sur votre machine locale et écrit des textes personnalisés par l'utilisateur dans cette même installation. Aucun contenu appartenant à CIG ne quitte votre ordinateur par l'intermédiaire de Smart Citizen.

## Licence de Smart Citizen

Smart Citizen est un logiciel open source sous licence **Apache, version 2.0**. Vous pouvez en obtenir une copie à [apache.org/licenses/LICENSE-2.0](https://www.apache.org/licenses/LICENSE-2.0). Le texte complet de la licence est livré dans le fichier `LICENSE` à côté de l'exécutable, et le code source est disponible sur le [dépôt GitHub](https://github.com/Osiris-DevWorks/smart-citizen).

Sauf si la loi applicable l'exige ou si cela est convenu par écrit, le logiciel distribué sous la Licence est distribué **« EN L'ÉTAT », sans garanties ni conditions d'aucune sorte**, expresses ou implicites. Consultez la Licence pour le texte précis régissant les permissions et limitations.

## Logiciels tiers embarqués

Smart Citizen livre les logiciels tiers suivants dans son installateur. Le texte complet d'attribution de chacun se trouve dans le fichier `NOTICE` à côté de l'exécutable.

- **unp4k / unforge** : embarqués dans `assets/unp4k/` sous les noms `unp4k.exe` et `unforge.exe`. Osiris DevWorks livre son propre fork ([odw-fast-unp4k](https://github.com/Osiris-DevWorks/odw-fast-unp4k)) du projet original [dolkensp/unp4k](https://github.com/dolkensp/unp4k), avec extraction parallèle et améliorations de performance. Utilisés pour décompresser `Data.p4k` et convertir les fichiers d'entités DataForge en XML. Sous licence **MIT**.
- **PyQt6** : framework d'interface graphique, par Riverbank Computing. Utilisé sous la **GNU General Public License v3 (GPL-3.0)** pour la distribution non commerciale ; une licence commerciale est aussi disponible auprès de Riverbank. Smart Citizen est un outil communautaire gratuit et open source et remplit les conditions de la GPL-3.0.
- **lxml** : bibliothèque d'analyse XML, par lxml.de. Utilisée sous licence **BSD-3-Clause**.
- **grpcio** : bibliothèque gRPC, par les gRPC Authors. Utilisée sous **licence Apache 2.0**, uniquement pour le flux de télémétrie du jeu quand vous l'activez.
- **Polices des thèmes de la superposition** : Audiowide, Cinzel, Exo 2, Jura, Krona One, Michroma, Orbitron, Oswald, Rajdhani, Russo One et Teko, incluses dans `assets/fonts/makers/` pour les thèmes des constructeurs de vaisseaux. Chacune est sous **SIL Open Font License 1.1**, avec le texte de sa licence à côté. Les noms et logos des constructeurs affichés par ces thèmes sont des marques de Star Citizen appartenant à Cloud Imperium Rights LLC, utilisées ici comme contenu de fan.
- **segno** : bibliothèque de QR codes, par Lars Heuer. Utilisée sous **licence BSD 3-Clause**, uniquement pour dessiner le QR code de la vue tablette de l'onglet Superposition.
- **PyAV** et **FFmpeg** (avec x264) — bibliothèques vidéo, par le projet PyAV et les développeurs de FFmpeg et x264. PyAV est utilisé sous **licence BSD 3-Clause**, FFmpeg et x264 sous la **GNU General Public License v2 ou ultérieure**, uniquement pour écrire les clips d'écran de Citizen Guard.
- **Vues de dessus des vaisseaux** : les images de chaque vaisseau vu de dessus que l'onglet Vaisseau de la superposition dessine dans son indicateur de boucliers, incluses dans `assets/ship_tops/`. Rendus des vaisseaux avec l'aimable autorisation de [Starjump Fleetviewer](https://hangar.link/fleet/canvas), via Battlestations d'Osiris DevWorks. Les vaisseaux sont du contenu Star Citizen de Cloud Imperium Rights LLC, utilisé ici comme contenu de fans.
- **Symbole de l'aUEC** : le symbole de la monnaie du jeu lui-même, affiché dans l'onglet Gains de la superposition. C'est du contenu Star Citizen de Cloud Imperium Rights LLC, utilisé ici comme contenu de fans.
- **Voix de Safe Citizen** : les alertes parlées incluses dans `assets/sounds/safe_citizen/`, créées à l'avance avec le modèle de synthèse vocale Kokoro de hexgrad (voix Femme UK, Homme UK et Femme US), utilisé sous **licence Apache 2.0**, et le modèle de synthèse vocale Supertonic de Supertone (voix Homme US), utilisé sous **licence OpenRAIL-M**. Smart Citizen lit les enregistrements et n'inclut aucun des deux modèles.

La bibliothèque standard Python et les autres dépendances embarquées par PyInstaller portent leurs propres licences ; voir la licence de la Python Software Foundation à [docs.python.org/3/license.html](https://docs.python.org/3/license.html).

## Confidentialité et gestion des données

Smart Citizen est une **application de bureau locale**. Elle ne transmet ni vos modifications, ni votre `user.ini`, ni votre `base.ini`, ni vos personnalisations, ni aucun autre contenu de votre ordinateur à un serveur exploité par Osiris DevWorks ou un tiers.

### Ce qui reste sur votre ordinateur

Tout. Vos modifications de localisation, sauvegardes, réglages d'application et cache DataForge résident exclusivement sur votre disque local :

- **Réglages** : registre Windows sous `HKEY_CURRENT_USER\Software\Osiris DevWorks\Smart Citizen` dans l'installation par défaut, ou `config.json` à côté de l'exécutable dans la version portable.
- **Modifications + sauvegardes** : `Documents\Smart Citizen\{canal}\` par défaut (configurable dans l'onglet Paramètres ; la version portable utilise `<dossier-exe>\data\` à la place).
- **Cache XML DataForge** : `%LOCALAPPDATA%\Smart Citizen\{canal}\cache\dataforge\`.
- **Rapports de plantage + exports manuels du journal** : `Documents\Smart Citizen\logs\` (ou équivalent portable), écrits uniquement quand l'application plante ou quand vous cliquez sur *Exporter* dans l'onglet Journal.
- **Smart Sync** — seulement si vous l'activez. Smart Citizen écrit vos plans possédés, vos modifications de textes et vos réglages dans le dossier choisi dans l'onglet Paramètres, et y lit les fichiers de vos autres PC. Si ce dossier est un dossier cloud (OneDrive, Dropbox, Google Drive), c'est ce service qui copie les fichiers ; Smart Citizen lui-même n'envoie rien.

### Ce qui passe par le réseau

Smart Citizen n'effectue de requêtes réseau sortantes que dans huit cas :

- **Vérification de mise à jour** : une petite requête non authentifiée vers `api.github.com/repos/Osiris-DevWorks/smart-citizen/releases/latest` environ toutes les 6 heures pour comparer la version installée à la dernière version GitHub. Ne renvoie que des métadonnées de version (nom du tag, URL) ; aucun état de Smart Citizen n'est envoyé.
- **Téléchargement des langues** : quand vous passez à une langue autre que l'anglais, Smart Citizen télécharge le `global.ini` traduit par la communauté pour cette langue depuis l'URL configurée (par défaut, le dépôt GitHub [Dymerz/StarCitizen-Localization](https://github.com/Dymerz/StarCitizen-Localization)). Le téléchargement est mis en cache localement ; rien de votre machine n'est envoyé.
- **Sources distantes configurées par l'utilisateur** : si vous avez configuré une source de données pointant vers une URL `http(s)://` dans l'onglet Paramètres, Smart Citizen consulte cette URL lors de l'actualisation des fichiers sources. Par défaut, cela ne concerne que la forme URL GitHub-raw de la source `global` ; la configuration standard depuis la v1.0 lit `base.ini` depuis votre extraction locale de Data.p4k.
- **Liste des boutiques de la recherche d'objets SCO** — Tant que l'overlay tourne avec sa section Recherche d'objets activée, Smart Citizen télécharge la liste des boutiques et des prix depuis l'API [UEX](https://uexcorp.space) (`api.uexcorp.uk`), au plus toutes les 12 heures. Ce sont deux requêtes simples qui n'envoient que le nom et la version de l'application ; rien de votre machine n'est envoyé. La liste est mise en cache localement. Désactivez la Recherche d'objets dans l'onglet Superposition pour l'arrêter.
- **Prix de l'onglet Marchandises du SCO** — Tant que l'overlay tourne avec sa section Marchandises activée, Smart Citizen télécharge les prix des marchandises, les terminaux commerciaux et les tailles de soute des vaisseaux depuis l'API [UEX](https://uexcorp.space) (`api.uexcorp.uk`), au plus une fois par heure ou quand vous appuyez sur Actualiser. Dès que vous indiquez où vous êtes ou triez par proximité, il demande aussi à UEX la distance entre des paires de terminaux, une petite requête par paire, conservée 30 jours. Les requêtes n'envoient que le nom et la version de l'application et les numéros de terminaux ; votre solde, votre vaisseau et votre position restent sur votre machine. Tout est mis en cache localement. Désactivez la section Marchandises dans l'onglet Superposition pour l'arrêter.
- **Minuteur des Hangars exécutifs du SCO** — Tant que l'overlay tourne avec sa section Infos activée, Smart Citizen lit les réglages du minuteur des hangars sur [exec.xyxyll.com](https://exec.xyxyll.com) (le minuteur des Hangars exécutifs de Xyxyll, licence MIT), au plus une fois toutes les 6 heures. C'est une simple requête qui ne transmet que le nom et la version de l'application ; rien de votre machine n'est envoyé. Les réglages sont mis en cache localement, et l'horloge mondiale au-dessus n'utilise que l'horloge de votre PC. Désactivez la section Infos dans l'onglet Superposition pour l'arrêter.
- **Liaison du compte Battlestations** — Uniquement si vous cliquez sur **Lier le compte** dans l'onglet Superposition. Votre navigateur ouvre Battlestations (`battlestations.osiris-devworks.com`, par Osiris DevWorks), où vous vous connectez avec Discord et cliquez sur Autoriser ; Smart Citizen ne voit jamais vos identifiants Discord. Il garde ensuite une clé de liaison, chiffrée avec votre compte Windows et jamais incluse dans une sauvegarde des paramètres ni dans Smart Sync. Tant que le compte est lié, le Résolveur demande à `api-battlestations.osiris-devworks.com` l'équipement enregistré pour le vaisseau de minage affiché, une fois par vaisseau et par session ; la requête ne contient que la clé et le nom du vaisseau. **Délier** dans l'onglet Superposition, ou Applications liées sur le site, supprime la clé.
- **Équipement de l'onglet Vaisseau** — Uniquement quand la superposition tourne avec son onglet Vaisseau et la télémétrie du jeu activés. La première fois que vous pilotez un vaisseau dans une session, Smart Citizen demande à `api-battlestations.osiris-devworks.com` l'équipement de ce vaisseau : celui que vous avez enregistré si votre compte est lié, sinon l'équipement d'origine. La requête ne contient que le nom du vaisseau, plus la clé de liaison si votre compte est lié. Désactivez l'onglet Vaisseau pour l'arrêter.

### La superposition Smart Citizen

La superposition reste désactivée tant que vous ne la lancez pas. Pendant qu'elle tourne, tout ce qu'elle lit reste sur votre ordinateur :

- **Écran** — elle capture une petite zone autour de l'affichage du scanner minier pour lire le nombre du signal. **Détection auto**, dans la fenêtre « Définir la zone », cherche le nombre sur tout l'écran. Les captures sont lues en mémoire et ne sont pas enregistrées.
- **Game.log** — elle lit le journal de Star Citizen pour trouver les plans que vous recevez et, pour l'onglet Gains, les missions que vous acceptez et terminez, ce que vous achetez et vendez, et les vaisseaux que vous réclamez.
- **Windows** — elle demande à Windows quelle fenêtre est au premier plan et si le pointeur de la souris est affiché, pour que le tiroir laisse passer vos clics vers le jeu pendant que vous visez. Elle demande aussi sur quel écran se trouve le jeu. L'onglet Superposition le demande aussi tant que vous l'avez ouvert, tout comme **Démarrage auto** avec Star Citizen, pour savoir quand le jeu démarre et se ferme.
- **Mode de fenêtre** — l'onglet Superposition lit le mode de fenêtre enregistré dans votre profil de jeu, pour vous avertir si le jeu n'est pas réglé sur Sans bordure (Borderless).
- **Raccourci du tiroir** — seulement si vous en définissez un. Quand Star Citizen est au premier plan, elle demande à Windows si la touche du raccourci est enfoncée, et les touches Ctrl, Alt, Maj et Win seulement quand elle l'est. Elle ne demande l'état d'aucune autre touche et ne reçoit jamais ce que vous tapez.

Elle ne lit jamais la mémoire du jeu et ne s'y accroche ni ne s'y injecte jamais. Elle n'envoie rien au jeu, sauf si vous activez **Activer les commandes du jeu** (voir plus bas).

**Activer la télémétrie du jeu**, dans l'onglet Superposition, reste désactivé tant que vous ne l'activez pas. Une fois activé, Smart Citizen ajoute trois lignes au `user.cfg` de Star Citizen dans chaque canal installé (le désactiver les retire), et pendant que la superposition tourne, il lit le flux de télémétrie que le jeu propose lui-même sur ce PC (127.0.0.1, port 2942) pour remplir les onglets Vaisseau, Joueur, Infos et Gains du tiroir et les onglets de la vue tablette. À elle seule, cette option ne fait que lire ce flux et n'envoie jamais de commande au jeu. Rien de ce qui est lu ne quitte votre ordinateur, à part ce que la **Vue tablette** montre sur votre propre réseau. Dans Star Citizen 5.0, il lit aussi la phrase secrète du flux dans votre profil de jeu à chaque connexion et ne l'envoie qu'au jeu sur ce PC. Une phrase secrète collée dans l'onglet Superposition est gardée dans les réglages de Smart Citizen sur ce PC, et n'est jamais exportée ni synchronisée.

**Gains**, dans l'onglet Superposition, reste désactivé tant que vous ne l'activez pas. Pendant une session, il note chaque hausse ou baisse de vos aUEC, ce que vous achetez, vendez et réclamez et, si **Suivre les missions terminées** est activé, les missions que vous terminez. Seule la dernière session est conservée, dans les paramètres de Smart Citizen sur ce PC. Elle n'est jamais exportée ni synchronisée, et démarrer une nouvelle session la remplace.

**Notes**, dans l'onglet Superposition, reste désactivé tant que vous ne l'activez pas. Ce que vous y écrivez, et le moment où vous avez démarré un chronomètre, est conservé dans les paramètres de Smart Citizen sur ce PC et fait partie d'une sauvegarde des paramètres. Ce n'est jamais synchronisé. Tant que la vue tablette est activée, tout appareil de votre réseau domestique qui ouvre sa page peut lire et modifier vos notes.

**Safe Citizen** ne demande quelque chose au jeu que quand vous touchez un bouton sur une tablette : Quitter le quantum demande au flux de télémétrie du jeu l'action propre au jeu `v_toggle_qdrive_engagement` et Couper l'énergie `v_power_set_off`, une fois par toucher. Rien n'est jamais envoyé à cause de ce que montrent la télémétrie ou l'écran, et aucune touche ni autre saisie n'est envoyée. Tant que Safe Citizen est activé, il lit le flux de télémétrie (quand Activer la télémétrie du jeu est activé) même avec la superposition arrêtée. Pour afficher vos propres touches, il lit les affectations de touches enregistrées dans votre profil de jeu (`actionmaps.xml`). Pour repérer une interdiction, il capture environ une fois par seconde, pendant que vous volez, le cadre que vous avez placé sur votre écran et le lit avec le lecteur de texte de Windows, sur votre PC. Les images ne sont ni gardées ni envoyées.

**Citizen Guard** est désactivé jusqu'à ce que vous l'activiez. Tant qu'il est activé, il demande à Windows toutes les quelques secondes quels programmes sont connectés au port de télémétrie du jeu (127.0.0.1:2942), avec le fichier et le signataire de chacun, et il lit `user.cfg` et votre profil de jeu pour les réglages de télémétrie. Avec la vérification des touches, il demande à Windows si les touches et boutons de joystick assignés à l'alimentation, l'éjection et l'autodestruction sont enfoncés, et aucune autre touche. Avec l'enregistrement de clip, il garde en mémoire les dernières secondes de l'écran du jeu. Les incidents, les clips et les programmes approuvés restent sur ce PC, dans `Documents\Smart Citizen\incidents` et les réglages de Smart Citizen ; rien n'est envoyé nulle part, et vous choisissez quoi joindre à un ticket du support CIG. Il ne modifie `user.cfg` que quand vous appuyez sur Corriger ou Désactiver, et ne ferme un programme que quand vous appuyez sur Fermer le programme.

**Activer les commandes du jeu**, dans l'onglet Superposition, reste désactivé tant que vous ne l'activez pas, et il faut aussi que **Game Telemetry Actions** soit activé dans les options du jeu lui-même. Une fois activé, vous pouvez utiliser les commandes du vaisseau, du minage, de la récupération et à la première personne depuis la superposition, comme le train d'atterrissage, les portes, l'énergie, les aides au vol, les réglages de tir, les demandes d'atterrissage, l'amarrage et le lancement d'un saut quantique. Smart Citizen n'envoie une commande que lorsque vous l'utilisez, jamais de lui-même, et seulement par le flux que le jeu propose sur ce PC. Il n'envoie ni frappe de touche ni entrée de souris, et ne peut ni tirer, ni vous éjecter, ni lancer l'autodestruction.

**Vue tablette**, dans l'onglet Superposition, reste désactivée tant que vous ne l'activez pas. Une fois activée et pendant que la superposition tourne, Smart Citizen sert les onglets du tiroir comme une page web depuis ce PC (port 8765, ou le suivant de libre) aux tablettes, téléphones et autres PC de votre réseau local uniquement. Toute personne sur ce réseau peut ouvrir la page, voir ce que montre le tiroir (votre portefeuille et votre position aussi, quand la télémétrie du jeu est activée) et l'utiliser comme dans le tiroir. Rien ne part sur Internet. La page ne peut pas utiliser les commandes du jeu, sauf si vous activez aussi **Activer les commandes du jeu dans la vue tablette**, désactivé tant que vous ne l'activez pas. Une fois activé, toute personne sur ce réseau peut les utiliser.

### Ce que Smart Citizen ne fait **pas**

- Aucune télémétrie, analyse d'usage ou rapport d'utilisation d'aucune sorte.
- Aucune information personnellement identifiable collectée, stockée ou transmise.
- Aucun envoi de données en arrière-plan.
- Aucun rapport de plantage automatique vers un serveur distant : les rapports de plantage sont écrits **localement uniquement** sous `Documents\Smart Citizen\logs\`. Si vous souhaitez en partager un pour un rapport de bug, c'est vous qui copiez et collez le fichier.
- Aucun compte, aucune connexion, aucune identité distante.

Si vous constatez un comportement en contradiction avec ce qui précède, merci de signaler un bug à [github.com/Osiris-DevWorks/smart-citizen/issues](https://github.com/Osiris-DevWorks/smart-citizen/issues).

## Déclaration d'usage de l'IA

Des parties du code source de Smart Citizen ont été écrites avec l'aide de **Claude**, l'assistant de programmation IA d'Anthropic. Le code généré est **relu et approuvé par un mainteneur humain avant fusion** : l'IA ne commite pas directement et est traitée comme toute autre contribution de code, lue, testée et acceptée uniquement sur ses mérites.

En particulier :

- L'assistance IA accélère le développement des générateurs, classifieurs, refontes et tests ; les commits réalisés avec l'aide de l'IA portent un trailer `Co-Authored-By: Claude` dans leur message, pour que l'historique soit auditable.
- Toute la logique d'analyse des données du jeu Star Citizen, la classification des missions et les règles de traitement des textes sont conçues par les mainteneurs humains et validées sur de vrais échantillons de cache DataForge.
- Certaines traductions de l'interface et de la documentation de Smart Citizen sont générées par IA en attendant des traductions humaines. Elles sont recensées, langue par langue et clé par clé, dans `languages/TRANSLATIONS.md`, et sont remplacées par des traductions humaines dès qu'elles arrivent. Les traductions humaines existantes ne sont jamais modifiées par l'IA.
- **L'application elle-même ne contient aucune fonctionnalité d'IA ou d'apprentissage automatique.** Smart Citizen n'embarque aucun modèle, n'appelle aucun service d'IA à l'exécution, et ne transmet ni vos modifications ni les données du jeu Star Citizen à un fournisseur d'IA.
- Les répliques vocales de Safe Citizen ont été créées avec des modèles de synthèse vocale avant la sortie (voir les crédits ci-dessus). L'application lit ces enregistrements ; elle n'exécute aucun modèle.

## Signaler un problème juridique

Si vous estimez que Smart Citizen porte atteinte à un droit d'auteur, une marque ou tout autre droit que vous détenez, ou si vous avez une question sur la façon dont l'application gère vos données, ouvrez un ticket ou contactez les mainteneurs via le [Discord Osiris DevWorks](https://discord.gg/BNzRegKZ7k).
