# Smart Citizen : guide de démarrage rapide

> Cette page est une traduction fournie pour votre confort. En cas de divergence, la version anglaise fait foi. Statut des traductions : `languages/TRANSLATIONS.md`.

## Première configuration

Au lancement, Smart Citizen recharge les personnalisations de votre session précédente et recherche votre installation de Star Citizen : l'installateur préremplit ce chemin, mais vous pouvez le modifier dans l'onglet **Paramètres**. Toutes les données de localisation et DataForge proviennent **directement de votre `Data.p4k` installé** (aucun téléchargement, aucun miroir communautaire), donc une extraction initiale est obligatoire après l'installation ou après chaque patch du jeu.

## Mode Simple et mode Avancé

Smart Citizen s'ouvre dans l'un de deux modes, et vous pouvez changer à tout moment.

- Le **mode Simple** est un écran à trois boutons : le premier, **Appliquer les enrichissements**, exécute toute la chaîne avec vos réglages actuels (extraction, génération, application, avec une sauvegarde préalable de votre fichier de jeu) ; **Démarrer la superposition** démarre ou arrête la superposition Smart Citizen, comme le bouton **Superposition** de la barre d'outils en mode Avancé ; le dernier bascule en **mode Avancé**. C'est la voie rapide quand vous voulez simplement appliquer les enrichissements sans retoucher les textes à la main.
- Le **mode Avancé** est l'application complète : le tableau de textes, les filtres, l'onglet Enrichissements, l'onglet Paramètres, et tout le reste de ce guide.

Choisissez votre mode par défaut à l'installation, ou basculez de l'un à l'autre depuis l'application. Le mode Simple utilise les derniers réglages enregistrés en mode Avancé.

## 1. Extraire la localisation de base depuis Data.p4k

Ouvrez l'onglet **Paramètres** et cliquez sur **Extraire depuis Data.p4k**. Cela décompresse le `global.ini` d'origine ainsi que les XML d'entités DataForge utilisés par le générateur d'enrichissements : vaisseaux, composants, armes, missions, plans de fabrication, etc.

Une fois l'extraction terminée, le `base.ini` extrait est chargé automatiquement dans le tableau, fusionné avec les fichiers d'enrichissements et vos modifications enregistrées dans `user.ini`.

Pour continuer à travailler pendant l'extraction, appuyez sur **Échap** ou fermez la fenêtre de progression et choisissez **Exécuter en arrière-plan** : la progression passe dans la barre d'état, et les réglages dont la tâche dépend (dossiers du jeu, des données et du cache, canal, langue, choix d'enrichissements) restent verrouillés jusqu'à la fin. **Arrêter** met fin à l'extraction ; vous pourrez la relancer plus tard. La génération des enrichissements propose le même choix.

## 2. Modifier les textes de localisation

- Double-cliquez sur une cellule **Valeur personnalisée** pour modifier le texte.
- **Valeur par défaut** : texte d'origine du `base.ini` extrait de `Data.p4k`.
- **Valeur actuelle** : la valeur effective avant votre modification (base + couches INI importées).
- **Valeur personnalisée** : votre modification personnelle. Enregistrée automatiquement à chaque changement et conservée dans `<dossier de données>\<canal>\user.ini` (le dossier de données par défaut est `Documents\Smart Citizen`, et chaque canal de Star Citizen, LIVE, PTU, EPTU, HOTFIX, TECH-PREVIEW, a ses propres modifications isolées).
- La colonne **Statut** indique la provenance de la valeur actuelle de chaque ligne :
  - **Modifié** : vous avez explicitement modifié la Valeur personnalisée.
  - **Enrichi** : généré automatiquement par le pipeline d'enrichissements (surcouches de stats, balises de plans, etc.).
  - **Inchangé** : texte d'origine du `base.ini`.
  - **Nouveau** : la clé n'existe que dans vos modifications ou dans le pipeline d'enrichissements, pas dans le `base.ini` d'origine.
- **Redimensionnez n'importe quelle colonne** en faisant glisser le séparateur entre deux en-têtes, ou double-cliquez sur un séparateur pour ajuster la colonne à la largeur de son contenu le plus large. Vos largeurs sont mémorisées d'une session à l'autre. Tant que vous ne redimensionnez rien vous-même, Smart Citizen ajuste les colonnes à votre fenêtre automatiquement, afin qu'une nouvelle installation s'ouvre toujours correctement sur son propre écran. Pour retrouver cette mise en page automatique, utilisez **Réinitialiser les proportions de la fenêtre** (voir plus bas).

## 3. Panneau d'aperçu

Le **panneau d'aperçu** en haut à droite affiche le rendu du texte de la ligne sélectionnée. Les jetons de localisation du jeu sont traduits en HTML stylisé pour donner un aperçu proche du rendu en jeu :

- `\n` → saut de ligne
- `<EM3>...</EM3>` → titre de section souligné
- `<EM4>...</EM4>` → emphase en gras bleu (généralement des valeurs de stats)
- `~mission(Name)` → libellé `[Name]` grisé (le jeu substitue la valeur réelle à l'exécution)

Le panneau reste visible dans tous les onglets et reflète la dernière ligne sélectionnée dans l'**Éditeur de textes** : pratique pour vérifier la mise en forme d'une longue description de mission ou d'une entrée de journal avant d'appliquer.

## 4. Catégories

Utilisez le filtre **Catégorie** pour vous concentrer sur un domaine :

- **Ships** : noms et descriptions de vaisseaux (`vehicle_Name*`, `vehicle_Desc*`, plus les variantes Wikelo/Collector).
- **Ship Items** : boucliers, générateurs, refroidisseurs, moteurs quantiques, moteurs de saut, armes de vaisseau, missiles, bombes, tourelles.
- **Missions** : briefings de mission, textes de contrats, descriptions de récompenses.
- **Gear** : armes FPS, armures, casques, combinaisons, optiques.
- **Commodities** : marchandises et matériaux de fabrication.
- **Journal** : entrées de journal en jeu, style Galactapedia.
- **Other** : tout le reste.

## 5. Recherche et filtres

- Utilisez la **zone de recherche** pour trouver des textes par clé ou par contenu.
- Combinez avec les filtres **Catégorie** et **Statut** (Modifié / Enrichi / Inchangé / Nouveau).
- Cochez **Masquer les inchangés** pour ne voir que vos propres modifications.
- Les **champs de filtre par colonne** sous chaque en-tête affinent la recherche dans le tableau.
- Cliquez sur un en-tête de colonne pour trier. Cliquez sur l'en-tête **★** pour remonter les favoris en haut.

## 6. Vaisseaux favoris

- Cliquez sur la colonne **★** d'une ligne de vaisseau pour le marquer comme favori. Seule la ligne de nom d'un vaisseau peut être mise en favori ; la ligne de description du même vaisseau n'a pas de comportement équivalent en jeu, donc les colonnes d'étoile et d'ordre de tri y restent vides.
- Les vaisseaux favoris reçoivent un préfixe configurable devant leur nom, ce qui les fait remonter en tête de la liste de vaisseaux en jeu.
- Changez le caractère de préfixe dans l'onglet **Enrichissements** (par défaut : `*`).
- Cochez **Noms de vaisseaux et véhicules uniquement** dans la ligne Recherche et filtres pour réduire le tableau aux seules lignes de noms de vaisseaux et de véhicules, en masquant les descriptions de vaisseaux et toutes les autres catégories ; se combine avec **Favoris uniquement** pour parcourir exactement les lignes que vous pouvez mettre en favori.

## 7. Appliquer les modifications au jeu

Cliquez sur **Appliquer les enrichissements** pour écrire vos modifications dans l'installation du jeu. Une sauvegarde horodatée du `global.ini` actuel est créée dans `<dossier de données>\<canal>\backups\` avant toute écriture.

La couleur du bouton vous indique où vous en êtes : **rouge** signifie que quelque chose a changé depuis votre dernière application (une modification, une régénération, un changement de langue ou de canal) et que le jeu ne l'a pas encore ; **vert** signifie que le jeu correspond déjà à ce qui est chargé, et le bouton reste désactivé puisqu'il n'y a rien à refaire. La même convention rouge/vert s'applique à **Générer les enrichissements** et **Appliquer les modifications d'étiquettes** dans l'onglet Enrichissements. Si vous fermez l'application alors que le bouton Appliquer est encore rouge, Smart Citizen vous demande s'il faut appliquer maintenant ou quitter sans appliquer, pour qu'aucun travail non appliqué ne se perde en silence. Restaurer une sauvegarde ou effacer la localisation rend aussi le bouton rouge, mais fermer l'application ensuite ne pose aucune question : vous avez choisi ce changement, et le bouton rouge sert de rappel.

Smart Citizen ajoute aussi un petit filigrane à la version affichée par le lanceur (`Frontend_PU_Version`), en ajoutant `\nLocalizations Enhanced with Smart Citizen v{VERSION}` sur sa propre ligne. C'est ainsi que vous pouvez confirmer en jeu que votre loc-pack est actif : regardez l'étiquette de version sur le menu principal de Star Citizen. Le filigrane est réécrit à chaque application, il ne s'accumule donc jamais d'une version à l'autre.

L'application ajoute aussi une deuxième ligne au bouton Jouer du menu principal (`Frontend_play_star_citizen`), `Run Smart Citizen after every patch`, et centre les deux lignes. Un patch du jeu laisse en place le `global.ini` appliqué, mais les clés ajoutées par le patch s'affichent comme des noms `@key` bruts jusqu'à ce que vous lanciez Smart Citizen et appliquiez à nouveau. Le rappel est donc dans le menu dès le premier lancement du jeu après un patch. Comme le filigrane, il est réécrit à chaque application, et il reste en anglais quelle que soit votre langue.

## 8. Restaurer une sauvegarde

Ouvrez le menu **Plus** de la barre d'outils et choisissez **Restaurer une sauvegarde** pour revenir à une version précédente. Smart Citizen conserve jusqu'à **5 sauvegardes automatiques** ; la plus ancienne est supprimée à mesure que de nouvelles sont créées.

## 9. Effacer la localisation

Ouvrez le menu **Plus** et choisissez **Effacer la localisation** pour supprimer le `global.ini` personnalisé du répertoire du jeu et revenir au texte par défaut (d'origine). Vos modifications enregistrées dans `<dossier de données>\<canal>\user.ini` sont intactes et peuvent être réappliquées à tout moment.

## 10. Importer un INI

Utilisez **Importer un INI** dans l'onglet **Paramètres** (aussi disponible dans le menu **Plus** de la barre d'outils) pour fusionner un fichier INI existant dans vos modifications. Une boîte de dialogue de résolution de conflits vous laisse décider, clé par clé : **conserver la valeur actuelle**, **utiliser la valeur importée**, **ajouter après**, **ajouter avant**, ou saisir une valeur **personnalisée**.

L'import ignore toute valeur vide ou identique au texte d'origine : importer un `global.ini` exporté en entier n'ajoute que les textes que vous avez vraiment modifiés, et les textes enrichis continuent de se mettre à jour après un patch du jeu.

Pour modifier beaucoup de textes à la fois (par exemple pour les traduire dans Excel ou Google Sheets), ouvrez le menu **Plus** et choisissez **Exporter en CSV…**. Il enregistre les lignes que le tableau affiche, alors utilisez d'abord les filtres et la recherche pour choisir un lot. Remplissez la colonne **Custom Value**, enregistrez le fichier en CSV, puis choisissez **Plus → Importer un CSV…**. Seules les colonnes Key et Custom Value sont lues, et la même règle s'applique. Les lignes importées apparaissent comme modifiées et vont dans le jeu au prochain Appliquer.

## 11. Exporter un Loc-Pack

Ouvrez le menu **Plus** et choisissez **Exporter un INI…** pour regrouper le `global.ini` actuellement appliqué dans un zip unique, `SmartCitizen-LocPack-{canal}-{AAAAMMJJ}.zip`, que n'importe qui peut déposer dans son dossier `StarCitizen\<canal>\data\Localization\english\` pour utiliser le même loc-pack sans installer Smart Citizen. Pratique pour partager des préréglages avec des amis ou votre organisation.

## 12. Réinitialiser user.ini

Utilisez **Réinitialiser user.ini** dans l'onglet **Paramètres** pour effacer toutes vos modifications personnelles du canal actif. Une demande de confirmation évite les faux clics, et une sauvegarde automatique du `user.ini` actuel est d'abord placée dans `<dossier de données>\<canal>\backups\` : une réinitialisation reste donc récupérable si vous changez d'avis.

## 13. Exporter / Importer les paramètres

Utilisez **Exporter les paramètres…** et **Importer les paramètres…** dans l'onglet **Paramètres** pour déplacer toute votre configuration Smart Citizen d'un PC à l'autre, ou la sauvegarder avant une réinstallation. L'export regroupe vos paramètres d'application et les modifications `user.ini` de chaque canal dans un petit zip unique, y compris votre chemin d'installation de Star Citizen ; les chemins propres à la machine qui n'auraient pas de sens sur un autre PC (votre dossier de données, l'emplacement du cache, la géométrie de la fenêtre, la largeur des colonnes de l'éditeur de chaînes) sont laissés de côté. La sauvegarde enregistre tous les paramètres, y compris ceux que vous avez laissés à leur valeur par défaut : la restaurer remet donc votre configuration exactement dans l'état où elle était, et un paramètre modifié *après* la sauvegarde revient à sa valeur par défaut au lieu de conserver la valeur plus récente. L'import superpose cette sauvegarde à vos paramètres actuels et remplace `user.ini` pour les canaux qu'elle contient : vos fichiers `user.ini` actuels sont d'abord pris en instantané via **Restaurer user.ini**, un import est donc réversible. Votre chemin Star Citizen n'est conservé que s'il existe encore sur le PC où vous importez ; sinon Smart Citizen le détecte automatiquement à la place. Smart Citizen redémarre après un import pour charger les nouveaux paramètres, puis propose de régénérer et d'appliquer vos enrichissements.

## 14. Après les mises à jour du jeu

Quand Star Citizen est mis à jour, vos modifications sont préservées dans `<dossier de données>\<canal>\user.ini`. Relancez **Extraire depuis Data.p4k** pour récupérer les textes d'origine du jeu patché : le tableau se recharge automatiquement et vos personnalisations se réappliquent par-dessus.

## 15. Changer de langue

Choisissez une langue dans le menu **Langue** de l'onglet **Paramètres** (à côté de Canal). Le changement porte à la fois sur l'interface de l'application et sur les textes du jeu dans le tableau :

- **L'anglais** (par défaut) utilise les textes d'origine extraits de votre propre `Data.p4k`.
- **Les autres langues** téléchargent le `global.ini` traduit par la communauté pour cette langue et le superposent à la base anglaise : tout texte non couvert par la traduction retombe sur l'anglais au lieu de disparaître. Le téléchargement est mis en cache par langue ; revenir à une langue déjà utilisée réutilise le cache.
- **Les améliorations suivent votre langue.** Les libellés de statistiques, les détails de mission et les lignes de journal ajoutés par Smart Citizen sont écrits dans la langue choisie. Les noms d'objets viennent de la traduction elle-même, et les tags comme `[BP]` ainsi que les titres de section des missions restent tels quels.
- **La traduction reste à jour.** À chaque démarrage, Smart Citizen vérifie s'il existe une version plus récente de la traduction communautaire et recharge avec elle. Une correction publiée après un patch du jeu vous parvient donc sans changer de langue.
- **Associer un fichier de langue** (onglet Paramètres) permet de pointer une langue vers un autre `global.ini` : une URL (par exemple votre propre fork d'une traduction communautaire) ou, via **Parcourir...**, un fichier que vous avez déjà sur votre disque. Une URL est téléchargée et mise en cache, un fichier local est copié. Dans les deux cas, il l'emporte sur la valeur par défaut intégrée. Pour une langue dont la traduction communautaire ne peut pas être redistribuée (par ex. le coréen), l'association d'un fichier local est la seule option : installez d'abord le correctif de cette communauté, **copiez son `global.ini` ailleurs que dans votre installation de Star Citizen** (associer la copie que Smart Citizen y applique déjà renverrait sa propre sortie fusionnée comme « source » suivante et doublerait chaque enrichissement), puis utilisez Parcourir pour choisir cette copie.
- **Le russe et le coréen partagent un même emplacement de langue du jeu.** Le jeu n'a pas d'emplacement russe et sa police coréenne est la seule à afficher le cyrillique, donc le russe est appliqué comme langue coréenne du jeu. Appliquer l'une remplace le fichier de l'autre dans le jeu, et seule la dernière appliquée s'affiche en jeu.
- Certains textes de l'interface ne se mettent à jour qu'après un redémarrage de l'application. Les textes du tableau se rechargent immédiatement.

L'application écrit dans le dossier de langue correspondant de votre installation du jeu et règle `g_language` dans `user.cfg`, pour que le jeu charge le bon fichier.

Envie d'aider à traduire ? L'état des traductions par langue est suivi dans `languages/TRANSLATIONS.md` du dépôt, et nous préférons de loin vos mots à ceux d'une machine. Contactez-nous sur le Discord.

## 16. Mises à jour de l'application

Smart Citizen vérifie l'existence d'une nouvelle version à chaque démarrage. Quand une mise à jour est disponible, les notes de version s'affichent dans une fenêtre défilante avec deux choix :

- **Mettre à jour maintenant** télécharge le nouvel installateur, Windows demande l'autorisation, puis Smart Citizen se ferme, se met à jour et se rouvre sur la nouvelle version. Vos modifications, sauvegardes et réglages sont intacts.
- **Plus tard** vous laisse sur la version actuelle ; la question reviendra au prochain lancement.

Vous pouvez aussi vérifier manuellement à tout moment avec **Vérifier les mises à jour** dans l'onglet Paramètres. Les versions portables affichent à la place un bouton **Ouvrir la page de version**, puisqu'il n'y a pas d'installateur à exécuter : téléchargez le nouveau zip et décompressez-le par-dessus l'ancien dossier.

## Onglet Enrichissements

- Activez les surcouches de stats qui ajoutent des données chiffrées aux descriptions : vitesse SCM, PV de bouclier, DPS, capacité de soute, stats de faisceau des lasers de minage (Fracture / Extraction), rendements des outils de récupération portatifs, listes de plans, XP de mission, et plus. L'XP de mission nomme aussi la voie de réputation qu'elle alimente (ex. : `750 XP (Hauling)`), les contrats de scan/minage de Battaglia portent une balise `[RS ####]` avec la signature de ressource de base du minerai ciblé, et le journal Mining Compendium liste la RS de base de chaque minerai à côté de ses lieux d'extraction.
- **Consommables médicaux** : ajoute une ligne d'effet en langage clair aux injecteurs CureLife de base (MedPen, OxyPen, AdrenaPen et compagnie), pour que la description dise ce que fait réellement l'injecteur au lieu de se limiter à son texte d'ambiance.
- **Afficher les stats au-dessus de la description** : placez le bloc de stats en tête de description plutôt qu'en bas, pour que les chiffres soient la première chose lue en jeu.
- **Afficher les Signatures de Ressources (RS) à côté des noms de minerais** : ajoute la Signature de Ressource de base de chaque minerai exploitable à son propre nom d'affichage (par ex. « Aluminium (RS 4285) »), pour qu'elle apparaisse partout où le jeu affiche ce nom, y compris le suivi de mission. Indépendant de la ligne Signatures de ressource des champs des détails de mission ci-dessous.
- Activez ou désactivez chaque catégorie d'enrichissements indépendamment.
- Configurez le caractère de préfixe des vaisseaux favoris.
- **Le suivi des plans possédés** a déménagé dans son propre onglet **Suivi des plans** ; voir la section suivante.
- **Générateur d'étiquettes** : personnalisez les balises entre crochets placées sur les noms de composants, missiles, armes de vaisseau, armures et marchandises. Réordonnez les éléments avec ▲/▼, désactivez des éléments individuels, changez la longueur des abréviations (`M` / `MIL` / `Military`), choisissez le séparateur (aucun, tiret, espace, etc.) et les crochets (carrés, ronds, aucun, etc.), et placez la balise avant ou après le nom. Les composants disposent aussi d'un élément **Type** optionnel (Bouclier, Refroidisseur, Générateur, etc.), désactivé par défaut. Les marchandises ont des éléments **Label**, **Usage** (à quoi servent les matériaux de fabrication d'une marchandise) et **Collection**, tous désactivés par défaut ; activez ceux que vous voulez depuis le Générateur d'étiquettes. **Armor** a un seul élément **Weight**, lui aussi désactivé par défaut : il marque les armures FPS, les casques et les sacs à dos avec leur classe de poids (`L` Light, `M` Medium, `H` Heavy, `S` Super Heavy, `U` Utility pour les combinaisons d'environnement de style Novikov et Pembroke) et les vêtements avec `C`, déterminé à partir des données du jeu. Utilisez **Modifier la correspondance…** pour changer n'importe laquelle de ces lettres. Les balises sur les noms d'armure sont écrites avec les enrichissements **Gear**, donc Gear doit être activé pour elles. Quand **Annoter les composants dans les descriptions de mission** est coché, la même balise apparaît aussi sur les armures dans les listes POTENTIAL BLUEPRINTS des descriptions de mission, qui viennent des enrichissements **Missions** et la montrent donc même avec Gear désactivé. L'onglet Armor n'a pas de crochets None (espace seul) : sans crochets, le Suivi des plans ne pourrait pas relier une balise d'armure d'un seul mot à son objet, donc cette option ne peut pas servir pour les armures. Cliquez sur **Appliquer les modifications d'étiquettes** pour enregistrer et régénérer. (**Générer les enrichissements** enregistre aussi d'abord toute modification d'étiquette en attente, pour qu'un réglage non enregistré ne puisse pas échapper à une régénération.)
- **Titres de mission** (onglet Générateur d'étiquettes) : faites précéder les titres des missions de transport par leur itinéraire. Choisissez le placement (avant, après, ou en remplacement du titre), la flèche d'itinéraire (`>`, `->`, `to`, ou les formes `->-`/`->=`/`=>-`/`=>=` qui distinguent un point unique de plusieurs à chaque extrémité), le séparateur de titre, et le niveau de détail du lieu (adresse complète par défaut ; le nom court peut ne pas s'afficher sur de rares missions), avec un aperçu en direct. Une course de transport se lit alors `Area18 > Lorville - <titre d'origine>`, pour voir le trajet d'un coup d'œil dans la liste de contrats, et les transports multi-étapes listent leurs destinations (`Area18 > Lorville, New Babbage`). Deux options indépendantes raccourcissent le titre d'origine : **Raccourcir les titres d'origine** applique des abréviations de formules choisies (par ex. « Opportunity for Independent Cargo Hauler » → « Intro », « Local Shipment Route » → « Route », plus la gestion de la famille Ling et des préfixes de rang), et **Raccourcir les tailles de cargaison** abrège les tailles (« Extra Small » → « XS »). Des cases individuelles affinent encore : supprimer « Cargo » ou « Haul », retirer « Rank », ou souligner les transports « Direct » pour les mettre en valeur, pour que l'itinéraire et les balises tiennent même sur les titres longs. Les cases **Étiquettes générales** de la même page affichent ou masquent les balises réservées aux titres : la récompense de réputation, la balise de plan, `[ACE]`, la balise Battaglia `[RS ####]`, et le nom de la voie de réputation. La balise de plan s'affiche `[BP]` quand chaque version d'une mission rapporte un plan, et `[BP?]` quand ce n'est pas garanti (seules certaines versions en portent un, ou les données du jeu marquent la récompense comme un tirage aléatoire). **BP terminés** la remplace par `[BP Complete]` dès que vous possédez chaque plan que la mission liste, d'après votre collection de l'onglet Suivi des plans. Elle suit cette collection quand vous la modifiez, sans nouvelle génération, mais il faut d'abord une génération faite avec cette version, et les listes POTENTIAL BLUEPRINTS affichées dans les descriptions de mission.
- **Étiquettes de mission** : personnalisez les en-têtes de section des blocs d'enrichissement de mission (MISSION DETAILS, POTENTIAL BLUEPRINTS, ITEM REWARDS, BLUEPRINT DATA), le libellé d'XP affiché sur les missions sans rang de réputation spécifique (par défaut « Rep »), et la balise d'emphase (EM3 = souligné, EM4 = couleur) des en-têtes.
- **Champs des détails de mission** : affichez ou masquez individuellement chaque ligne du bloc MISSION DETAILS (type de mission, difficulté, apparitions, réputation, plans, pilote ace et signatures de ressource), pour que vos descriptions de mission ne portent que les données qui vous intéressent. **Signatures de ressource** ajoute aux contrats de scan/minage de Recco Battaglia un détail listant la progression complète des valeurs RS de chaque minerai ciblé, distinct de la balise de titre `[RS ####]` et de l'annotation des noms de minerais ci-dessus. **Hostiles** liste les vaisseaux que chaque groupe hostile peut faire apparaître, sous leur nom en jeu (les groupes alliés aussi), lus dans les tags d'apparition du jeu ; si aucun vrai vaisseau ne correspond, ses tags le décrivent, comme vaisseau Very Easy Ninetails, et les ennemis à pied gardent leur nombre. « 2x parmi A, B ou C » signifie deux vaisseaux tirés de cette liste ; quand le jeu choisit entre plusieurs options, chacune a sa propre ligne, et deux vagues ou plus sont numérotées. Quand les contrats d'une même description diffèrent, chaque variante a son propre titre, nommé d'après son système stellaire, ou son niveau de combat quand les systèmes sont les mêmes. Les régions de contrats de Pyro s'appellent Région A à D de Pyro, et une mission dont le texte en nomme une reçoit, après son histoire, un bloc Régions indiquant les planètes et les stations de chacune. Un groupe qui ne vient que par chance l'indique, par exemple (10% de chance), et un groupe sans aucune chance est omis. Les noms de vaisseaux demandent l'arbre de tags qu'enregistre une extraction DataForge : après la mise à jour, extrayez DataForge une fois quand on vous le demande. **Recharge** indique dans combien de temps vous pouvez reprendre la mission, avec le délai d'abandon s'il diffère et dépasse une minute. La liste **Vaisseaux par type** à côté de **Hostiles** fixe combien de vaisseaux chaque type liste sous Types de vaisseaux : 8 par défaut, de 4 à 128 ou **Tous** ; un type qui en a plus liste les plus grands et les plus petits, avec le nombre des autres entre eux.
- Cliquez sur **Générer les enrichissements** pour extraire les données DataForge de `Data.p4k` et reconstruire les fichiers INI d'enrichissements. Les correctifs déclaratifs de `patches/` sont réappliqués de façon idempotente à chaque régénération, pour que les bugs de données connus de CIG restent corrigés sans attendre un patch du jeu.

## Onglet Suivi des plans

Suivez les plans de fabrication que vous possédez déjà, et retrouvez cette information en jeu : les objets possédés reçoivent une balise bleue `[Owned]` dans les listes POTENTIAL BLUEPRINTS des missions, pour voir d'un coup d'œil dans un contrat ce qu'il vous reste à chasser.

- **Deux listes, une navette.** Les plans disponibles à gauche, votre collection à droite. Sélectionnez des éléments et déplacez-les avec les boutons fléchés. La collection persiste entre les sessions.
- **Trouvez vite.** Une zone de recherche filtre les deux listes, et les filtres **Mission / Type / Classe / Taille / Grade** réduisent la liste des disponibles selon la mission d'origine du plan et le type d'objet (armure, munitions, arme FPS, équipement de vaisseau, etc.).
- **Survolez n'importe quel plan** pour voir son type, sa classe, sa taille et son grade, ainsi que toutes les missions qui peuvent le donner, une par ligne.
- **Rechercher les plans possédés dans les journaux** remplit la collection automatiquement : la fonction lit les fichiers journaux de Star Citizen pour repérer les plans reçus en jeu et les marque comme possédés. Seuls les plans reçus depuis la dernière recherche sont importés, donc la relancer à tout moment ne coûte rien. Elle nécessite que le chemin d'installation de Star Citizen soit renseigné dans l'onglet Paramètres.
- **Plans de départ.** Chaque joueur possède dès son premier fabricateur le P4-AR Rifle et son chargeur, le S-38 Pistol et son chargeur, ainsi que les quatre pièces de la Field Recon Suit. Le jeu n'enregistre jamais leur réception dans les journaux et aucune mission ne les propose, ils sont donc listés sous le libellé de mission *Default blueprint (every player has it)*, et votre première recherche après la mise à jour les ajoute à votre collection et les signale comme tout autre nouveau plan. Cela n'arrive qu'une fois : remettez-en un dans les disponibles et il y reste.
- **Quels serveurs sont analysés.** La recherche dans les journaux lit toujours LIVE, et aussi HOTFIX s'il est installé, quel que soit le canal sélectionné dans l'onglet Paramètres. LIVE et HOTFIX tournent sur le même serveur et partagent une seule progression de compte, donc un plan obtenu sur l'un apparaît aussi dans les journaux de l'autre. PTU, EPTU et TECH-PREVIEW sont des serveurs de test séparés, réinitialisés plus souvent, et ne sont donc jamais analysés.
- **Réanalyser tous les journaux (ignorer la dernière analyse)** force la prochaine analyse à relire chaque entrée de journal depuis le début, au lieu des seules nouveautés depuis votre dernière analyse. Utilisez cette case si votre collection semble incorrecte et qu'une analyse normale ne la corrige pas. Elle se décoche d'elle-même une fois l'analyse terminée.
- **Rechercher automatiquement dans les journaux au démarrage** relance la même recherche automatiquement à chaque démarrage de Smart Citizen, pour que votre collection reste à jour sans clic manuel. Désactivé par défaut. Le résultat s'affiche discrètement dans la barre d'état plutôt que dans une fenêtre, donc un démarrage qui ne trouve rien de nouveau reste silencieux.
- **Afficher une fenêtre pour les nouveaux plans trouvés par l'analyse automatique** réactive la fenêtre de résumé habituelle (avec la liste déroulante de ce qui a été ajouté) quand la recherche automatique au démarrage trouve quelque chose de nouveau, au lieu du simple message dans la barre d'état. Désactivé par défaut. Ne s'applique que si la recherche automatique est elle aussi activée, et seulement quand elle trouve réellement quelque chose de nouveau.
- **Exporter les plans possédés… / Importer des plans possédés…** déplacent votre collection d'un PC à l'autre, ou la partagent avec un ami. L'export écrit tout ce que vous possédez dans un fichier JSON ou CSV ; l'import en relit un et ajoute ce qu'il y trouve, sans jamais retirer ce que vous possédez déjà. Les exports de scmdb.net s'importent aussi. Le résumé d'import indique combien de plans étaient nouveaux et liste les noms du fichier que Smart Citizen ne suit pas.
- **Smart Sync** garde la même liste de plans possédés sur tous les PC où vous jouez. Dans l'onglet **Paramètres**, sous **Smart Sync**, choisissez un dossier que votre application cloud synchronise déjà (Google Drive, OneDrive, Dropbox ou un dossier réseau partagé), puis choisissez le même dossier sur vos autres PC. Chaque PC y écrit son propre petit fichier et lit ceux des autres : un plan obtenu sur un PC apparaît comme possédé sur les autres, et un plan remis dans Disponibles y reste. Smart Citizen ne se connecte lui-même à aucun réseau ; c'est votre application cloud qui déplace les fichiers. **Désactiver** arrête la synchronisation et laisse la liste de ce PC telle quelle. Il synchronise aussi vos modifications de textes (le user.ini de chaque canal) et vos paramètres. Les paramètres venus d'un autre PC s'appliquent au prochain démarrage de Smart Citizen. Un PC que vous ajoutez reprend ce que les autres partagent déjà. Avant qu'une synchronisation ne change quoi que ce soit sur ce PC, Smart Citizen enregistre une sauvegarde dans `backups\smart-sync`, que vous pouvez restaurer avec **Importer les paramètres**. Les chemins de dossiers, l'emplacement du jeu et la disposition de la fenêtre restent sur chaque PC, et chaque PC génère son propre global.ini quand vous appuyez sur **Appliquer**.
- **Appliquer les étiquettes [Owned]** retisse les balises `[Owned]` dans vos textes chargés après un changement de collection. Comme les autres boutons d'action, il passe au **rouge** quand votre collection contient des changements que le tableau n'a pas encore intégrés, et au **vert** une fois tout synchronisé. Il retisse aussi la balise de titre de mission `[BP Complete]`.
- La colonne **Possédé** du tableau de textes affiche toujours une étoile et trie les possédés en premier, mais elle est désormais en lecture seule ; la collection se gère depuis cet onglet.

## Onglet Superposition

La **Superposition Smart Citizen** affiche deux petites fenêtres par-dessus Star Citizen : un décodeur de scan minier et un tiroir de recherches. Démarrez-la et arrêtez-la avec **Démarrer la superposition** dans cet onglet ou avec le bouton **Superposition** de la barre d'outils. Lancez le jeu en mode fenêtré sans bordure sur votre écran principal, sinon la superposition ne peut pas s'afficher par-dessus. La superposition se contente de lire votre écran et `Game.log`, de demander à Windows quelle fenêtre est au premier plan et si le pointeur de la souris est affiché (pour que vos tirs traversent le tiroir pendant que vous visez) et, si vous définissez un raccourci pour le tiroir, si sa touche et les touches Ctrl, Alt, Maj et Win sont enfoncées ; elle ne touche jamais au jeu lui-même.

- **Décodeur de scan minier** : lit la signature de scan sous votre radar et affiche juste en dessous le type et le nombre de gisements (par exemple `3 × Lindinium`). L'étiquette ne change qu'une fois le même nombre lu deux fois de suite, pour qu'une erreur de lecture sur une seule image ne la fasse pas clignoter. **Taille du texte du scan** rend l'étiquette plus petite ou plus grande. Un nombre rond comme 12,000 peut être de la récupération ou un gisement de surface (minage ROC ou FPS) ; la récupération est listée en premier et les autres sont marqués surface uniquement, car dans l'espace seule la récupération est possible.
  - **Quand un minéral surveillé ou de la récupération est scanné** : choisissez comment l'étiquette vous prévient. **Lueur** et **Clignotement** sont activés par défaut ; **Changer la couleur du texte** (vert vif), **Texte plus grand** et **Jouer un son** peuvent s'y ajouter. Le clignotement et le son viennent quand la cible est lue pour la première fois, pas de nouveau tant qu'elle reste à l'écran. Avec **Jouer un son** activé, **Son d'alerte** choisit le son : **Smart Citizen par défaut** (un court carillon), une voix en anglais (accent américain, britannique, australien, irlandais ou nigérian) ou l'un des sons Windows, et **Écouter** le joue. Un son Windows suit votre modèle de sons Windows : un son réglé sur (Aucun) reste muet.
- **Tiroir de la superposition** : place des sections à onglets au bord de l'écran. Cliquez sur un onglet pour ouvrir sa section, cliquez de nouveau pour la fermer. **Position du tiroir** propose huit emplacements (au milieu à droite par défaut). **Raccourci du tiroir** définit une combinaison de touches qui ouvre le tiroir depuis le jeu sur la dernière section utilisée ; une nouvelle pression le ferme. En jeu, maintenez toujours F pour vous servir de la souris dedans, car Windows ne laisse pas la superposition prendre la souris à Star Citizen. Star Citizen reçoit quand même ces touches : choisissez donc une combinaison que vous n'utilisez pas en jeu. En jeu, maintenez les touches un instant : un appui très bref, comme un bouton de Stream Deck sans durée de maintien, peut être manqué. Si Star Citizen tourne en tant qu'administrateur, Smart Citizen doit aussi tourner ainsi, sinon le raccourci ne fait rien en jeu. Elle doit comporter Ctrl, Alt ou Win, sauf s'il s'agit d'une touche F ou de Pause. **Effacer** supprime le raccourci. Si un autre programme l'utilise déjà, l'onglet le signale.
  - **Plans** : cherchez des plans, voyez quelles missions les donnent, et cochez ceux que vous possédez (la même collection que dans l'onglet Suivi des plans). Se remplit quand vous générez les enrichissements avec **Missions** et son champ **Plans** cochés.
  - **Minéraux** : tapez un minéral pour voir où le trouver, regroupé par système stellaire, ou un lieu pour voir ses minéraux. Cochez un minéral, ou **Récupération** en bas de la liste, pour le surveiller : l'étiquette du scan vous prévient quand un scan le détecte. Le décodeur peut aussi être activé ou désactivé ici. Se remplit quand vous cliquez sur **Extraire depuis Data.p4k** dans l'onglet **Paramètres**, en mode avancé.
  - **Fabrication** : tapez un minéral pour voir les objets qui l'utilisent, ou un objet pour voir les minéraux qu'il demande. Se remplit quand vous générez les enrichissements avec **Commodities** ou **Journal** coché.
  - **Commande** : préparez une commande de fabrication. Cherchez un objet pour l'ajouter ; l'ajouter à nouveau augmente sa quantité. Le **récapitulatif** en haut totalise chaque matériau nécessaire, réparti par qualité, en cSCU ou en SCU (**Afficher en SCU**). Chaque objet s'ouvre sur ses emplacements : faites glisser le curseur de qualité d'un emplacement pour voir comment il change les statistiques de l'objet (pour les minerais, il ne s'arrête qu'aux qualités où ce matériau existe vraiment, ses paliers F à Perfect, et à 0, 500 et 1000, tous marqués sous le curseur). Les objets dont vous ne possédez pas le plan sont signalés. **Surveiller les minéraux** ajoute les minéraux de la commande à la liste de surveillance du scan, **Copier** met la commande dans le presse-papiers pour Discord, et **Nouvelle commande** (deux clics) la vide pour recommencer. Survolez un matériau pour voir où l'extraire. Se remplit quand vous générez les enrichissements avec **Commodities** ou **Journal** coché. Cochez **Possédés uniquement** pour ne chercher que parmi les plans que vous possédez. Décochez **Caler sur les qualités du minerai** quand vous mélangez des minerais à une qualité intermédiaire : les curseurs acceptent alors toute qualité de 0 à 1000. Saisissez un nom et cliquez sur **Enregistrer** pour garder la commande, puis choisissez-la dans **Commandes enregistrées** et cliquez sur **Charger** pour la retrouver, ou sur **Supprimer** (deux clics) pour l'effacer.
  - **Recherche d'objets** (loupe) : tapez un objet pour voir toutes les boutiques qui le vendent, de la moins chère à la plus chère. Cliquez sur un résultat pour voir chaque boutique, son emplacement et son prix. La liste vient d'[UEX](https://uexcorp.space), un site communautaire où les joueurs signalent les prix, elle peut donc être dépassée. Elle demande Internet : Smart Citizen la récupère au plus toutes les 12 heures et garde la dernière copie hors ligne. Les noms d'objets sont en anglais.
  - **Marchandises** (deux flèches) : tapez une marchandise pour voir les meilleures routes commerciales, où l'acheter le moins cher et où la vendre le plus cher. Indiquez où vous êtes, votre vaisseau et votre solde pour dimensionner les routes à votre soute (**Soute abordable** ou **Soute pleine**) et voir les distances en Gm ; une fois la télémétrie du jeu activée, Smart Citizen les remplit. Filtrez par système stellaire, stations ou sol et stock qui remplit votre soute, et triez par meilleur prix ou proximité. Les prix viennent d'[UEX](https://uexcorp.space), signalés par les joueurs, et peuvent être dépassés. Smart Citizen les récupère au plus une fois par heure (**Actualiser** pour de nouveaux) et garde la dernière copie hors ligne.
  - Chaque section a son propre interrupteur ; désactiver le tiroir les masque toutes.
- **Marquer les nouveaux plans comme possédés** : surveille `Game.log` pendant que la superposition tourne, une fois les chaînes chargées, et marque comme possédés les plans que vous recevez. Comme la recherche dans les journaux, elle ne lit que LIVE et HOTFIX : avec PTU, EPTU ou TECH-PREVIEW sélectionné dans l'onglet Paramètres, elle reste désactivée.

Si le décodeur de scan rencontre une erreur, il s'arrête et la barre d'état l'indique. Arrêtez puis redémarrez la superposition pour réessayer ; l'onglet Journal donne les détails. La visite guidée (bouton **Tutoriel**) comporte une étape consacrée à cet onglet.

## Onglet Paramètres

- **Apparence** : choisissez le thème de l'application (voir plus bas) et la **Taille du texte** (Petite, Moyenne ou Grande). La taille du texte agrandit ou réduit ensemble le texte et les contrôles qui l'entourent, de sorte que rien n'est coupé. Smart Citizen propose de redémarrer, car la nouvelle taille ne s'applique qu'au démarrage de l'application. Cochez **Réduire dans la zone de notification** pour que Smart Citizen, une fois réduit, se range dans la zone de notification (les icônes près de l'horloge) au lieu de la barre des tâches, et cliquez sur son icône pour le faire revenir. Tant qu'il s'y trouve, relancer Smart Citizen fait revenir cette fenêtre au lieu d'ouvrir une deuxième copie. La première fois qu'il passe dans la zone de notification, une notification près de l'horloge indique que Smart Citizen est toujours en cours d'exécution.
- **Installation de Star Citizen** : chemin vers votre répertoire LIVE ; détecté automatiquement à l'installation, modifiable ici. Le menu **Canal** choisit le canal que l'application lit et écrit, et le menu **Langue** change la langue de l'application et des textes du jeu (voir *Changer de langue* plus haut).
- **Vérifier le dossier d'installation** : vérifie que Smart Citizen pointe bien vers la copie de Star Citizen à laquelle vous jouez réellement. Si votre PC contient plusieurs installations (un dossier de bibliothèque déplacé, un second disque, les restes d'une réinstallation), l'application peut très bien écrire dans celle que le lanceur RSI ne démarre jamais : l'application signale une réussite, mais rien ne change en jeu. Ce bouton recherche toutes les installations possibles et vous indique celle que le lanceur utilise vraiment, en lisant le journal du lanceur plutôt qu'en devinant d'après les noms de dossiers. Chaque installation trouvée est affichée avec ses justificatifs, et **Utiliser cette installation** y redirige Smart Citizen en un clic. Si votre installation se trouve à un emplacement inhabituel, **Analyser tous les disques** effectue une recherche plus lente et plus approfondie.
- **Données Smart Citizen** : dossier pour `user.ini`, les textes de base en cache, les INI d'enrichissements générés et les sauvegardes. Par défaut `Documents\Smart Citizen` ; déplacez-le hors de OneDrive si le nettoyage du cache est lent.
- **Dossier du cache DataForge** : emplacement où sont conservées les données d'entités DataForge extraites de `Data.p4k`, séparé du dossier de données ci-dessus. Par défaut `%LOCALAPPDATA%\Smart Citizen`. Une extraction peut demander jusqu'à environ 4,5 Go d'espace libre pendant qu'elle tourne (moins quand un cache existe déjà) et travaille à côté de ce dossier, avec repli sur `%TEMP%` quand le dossier se trouve sur OneDrive, sur un lecteur réseau ou amovible, ou que son chemin est très long. S'il n'y a pas assez de place, elle s'arrête avant de commencer et indique l'espace qu'il lui faut. Pointez-le vers un autre disque avec **Parcourir** pour épargner cette charge disque à `C:` ; le changer implique de refaire l'extraction.
- **Localisation de base (extraction P4K)** : cliquez sur **Extraire depuis Data.p4k** pour décompresser la localisation d'origine et les données d'entités DataForge directement depuis votre jeu installé. C'est l'unique source des textes de base et des données d'enrichissements.
- **Importer un INI** : fusionnez un fichier INI existant dans vos modifications via la boîte de dialogue de résolution de conflits.
- **Réinitialiser user.ini** : effacez toutes vos modifications personnelles du canal actif. Demande confirmation et sauvegarde automatiquement le `user.ini` actuel avant l'effacement.
- **Restaurer user.ini** : ramenez vos modifications personnelles à un instantané antérieur. Smart Citizen conserve des sauvegardes tournantes de `user.ini` (jusqu'à 5, prises automatiquement avant chaque changement) : si un import ou une modification tourne mal, choisissez une version précédente et récupérez vos textes. La restauration est elle-même réversible : le fichier actuel est d'abord sauvegardé.
- **Exporter les paramètres… / Importer les paramètres…** : sauvegardez toute votre configuration (les paramètres plus le `user.ini` de chaque canal) dans un petit zip unique, ou restaurez-la sur un nouveau PC. Voir *Exporter / Importer les paramètres* plus haut.
- **Outils Star Citizen → Vider le cache des shaders…** — liste le dossier de cache des shaders de chaque build de Star Citizen dans `%LOCALAPPDATA%\Star Citizen` (par ex. *Star Citizen Alpha 4.10.2*, *Star Citizen Tech Preview*). **Vider** supprime les dossiers `shaders` et `vulkanshadercache` de la build et conserve ses paramètres graphiques ; une build sans rien à vider est grisée. **Supprimer** efface sans confirmation tout le dossier de la build, paramètres graphiques compris. Aucun des deux ne s'exécute tant que Star Citizen est ouvert. Le jeu recrée le cache au prochain lancement, le premier démarrage sera donc plus long.

## Onglet Journal

- Journal d'application en temps réel.
- Filtrez par niveau, activez le défilement automatique, et **exportez** le journal pour le dépannage ou les rapports de bug.

## Thèmes

Choisissez un thème dans **Paramètres → Apparence** :

- **Défaut** : SCLE, un thème cyber bleu nuit inspiré de l'interface mobiGlas de Star Citizen.
- **Clair / Sombre** : thèmes d'interface classiques.
- **ODW** : signature Osiris DevWorks, anthracite marine et or antique.

## Disposition de la fenêtre

Smart Citizen mémorise la taille de votre fenêtre, la disposition de l'éditeur de textes ancré et la largeur de vos colonnes d'une session à l'autre. Chaque onglet fait défiler son propre contenu : vous pouvez donc réduire la fenêtre autant que vous le souhaitez et atteindre chaque contrôle en faisant défiler, plutôt que de les voir comprimés ou tronqués.

Si votre disposition finit dans un état gênant (une colonne réduite à un filet, ou une taille de fenêtre qui ne convient plus à votre écran), utilisez **Plus → Réinitialiser les proportions de la fenêtre**. Cela restaure la taille de la fenêtre, la disposition des panneaux et la largeur des colonnes par défaut. Vos réglages, vos modifications et vos données de localisation ne sont pas touchés.

## Barre d'état

Affiche le nombre d'entrées chargées / modifiées et l'état de tout traitement en arrière-plan (extraction, génération, application).

## Visite guidée

Cliquez sur le bouton **Tutoriel** de la barre d'outils à tout moment pour rejouer la visite guidée : un parcours pas à pas du flux de travail principal avec des info-bulles pointant chaque contrôle. La visite se lance aussi automatiquement au premier lancement d'une nouvelle version, pour qu'une installation fraîche ne démarre jamais à froid. Cliquez sur **Passer** à tout moment pour la fermer.

## Onglet FAQ

L'onglet **FAQ** répond aux questions qu'on nous pose le plus souvent, directement dans l'application : quels fichiers Smart Citizen touche, si l'on risque un bannissement en l'utilisant, pourquoi Windows signale l'installateur, et comment annuler ses modifications. Consultez-le d'abord ; si votre question n'y figure pas, le Discord est à un clic.

## Raccourcis clavier

- **Ctrl+Shift+C** : copier les lignes filtrées dans le presse-papiers (format clé=valeur).

## Dépannage

- **Tableau vide** : vérifiez que **Extraire depuis Data.p4k** s'est terminé et que le rechargement post-extraction est fini, puis consultez l'onglet **Journal** pour les erreurs d'analyse.
- **Enrichissements vides ou incomplets** : lancez **Générer les enrichissements** depuis l'onglet Enrichissements ; cela nécessite un cache DataForge (cliquez d'abord sur **Extraire depuis Data.p4k** si ce n'est pas déjà fait).
- **Échec d'Appliquer les enrichissements** : vérifiez le chemin d'installation de Star Citizen dans l'onglet **Paramètres** et que le jeu n'est pas en cours d'exécution.
- **L'application réussit mais le jeu semble inchangé** : vous avez peut-être plusieurs installations de Star Citizen, Smart Citizen pointant vers celle que vous ne lancez pas. Cliquez sur **Vérifier le dossier d'installation** dans l'onglet **Paramètres** : il nomme l'installation réellement utilisée par le lanceur RSI et redirige l'application en un clic.
- **L'extraction dit que Data.p4k est verrouillé** : le lanceur RSI télécharge ou vérifie une mise à jour. Attendez qu'il termine (ou fermez le lanceur), puis cliquez de nouveau sur **Extraire depuis Data.p4k**.
- **L'extraction dit qu'il n'y a pas assez d'espace libre** : le message indique chaque lecteur qui manque de place, l'espace libre dont il dispose et l'espace dont l'extraction a besoin. Libérez de l'espace sur ce lecteur, ou choisissez dans l'onglet **Paramètres** un **Dossier du cache DataForge** sur un lecteur qui a plus de place. Votre cache DataForge actuel reste tel quel.
- **L'extraction dit que Windows a refusé de créer un dossier de travail** : le message indique le dossier. Vérifiez les autorisations de ce dossier, autorisez Smart Citizen via l'Accès contrôlé aux dossiers dans Sécurité Windows, ou choisissez dans l'onglet **Paramètres** un autre **Dossier du cache DataForge**. L'extraction n'a pas démarré, votre cache DataForge actuel reste donc tel quel.
- **Windows a refusé de créer le cache DataForge, ou Smart Citizen n'a pas pu y accéder** : le message indique le dossier. Vérifiez les autorisations de ce dossier, autorisez Smart Citizen via l'Accès contrôlé aux dossiers dans Sécurité Windows, reconnectez le disque où il se trouve, ou choisissez dans l'onglet **Paramètres** un autre **Dossier du cache DataForge**. Rien n'a été modifié : un dossier choisi dans l'onglet **Paramètres** n'a pas été enregistré, et l'extraction n'a pas démarré. Tant que ce disque est déconnecté, l'onglet Enrichissements indique que le cache DataForge n'est pas encore extrait.
- **L'extraction dit que le dossier du cache DataForge est un lien vers un autre dossier** : le message indique le dossier et l'endroit où il mène. Ce dossier est une jonction ou un lien symbolique, et Smart Citizen ne supprime rien à travers un lien, donc l'extraction n'a pas démarré et votre cache DataForge actuel reste tel quel. Choisissez dans l'onglet **Paramètres** le dossier vers lequel mène le lien comme **Dossier du cache DataForge**, puis relancez l'extraction.
- **Données obsolètes après une mise à jour du jeu** : relancez **Extraire depuis Data.p4k**, puis régénérez les enrichissements.

## Problèmes connus

Certaines anomalies de texte proviennent des données de Star Citizen elles-mêmes : une référence de clé de localisation erronée dans un enregistrement de contrat de CIG, ou une récompense de plan dont les données ne renvoient à aucun nom d'affichage réel. Le jeu lit les contrats et les récompenses de plans depuis son propre `Data.p4k` à l'exécution, donc Smart Citizen ne peut pas corriger cela à la source ; il ne peut corriger que le *texte* qu'il génère et applique. Quand c'est possible, nous contournons ces bugs au niveau des données ou de la génération pour que le résultat en jeu s'affiche correctement quand même.

- **Dossier Jorrit, « Updated Power Usage Data » affiche le texte d'Energy Anomaly** : CIG Issue Council [STARC-176797](https://issue-council.robertsspaceindustries.com/projects/STAR-CITIZEN/issues/STARC-176797). Le contrat `Hockrow_FacilityDelve_P2M4-Stanton4_Repeat` de CIG pointe son paramètre `Description` vers `@Hockrow_FacilityDelve_P2M1_Repeat_desc` au lieu de son propre `P2M4_Repeat_desc`, donc les joueurs voient en jeu le texte d'ambiance Energy Anomaly de P2M1 pour une mission intitulée « Power Usage Data ». Smart Citizen contourne cela en deux temps, tous deux déclarés dans `patches/contracts/contractgenerator/mercenary_guild/hockrowagency/hockrowagency_facilitydelve.patch.json` :
  1. Une modification du XML DataForge pour que notre générateur d'enrichissements attache la bonne liste de plans P2M4 (Corbel Smolder, Geist Rogue/Whiteout) à `P2M4_Repeat_desc` au lieu de la rabattre sur celle de P2M1.
  2. Un contournement de texte qui ajoute le contenu complet de `P2M4_Repeat_desc` (son texte d'ambiance plus sa propre liste de plans) à la suite de `P2M1_Repeat_desc`, séparé par un intercalaire libellé. Comme le jeu lit le pointeur bugué et consulte `P2M1_Repeat_desc` pour les deux contrats, le contrat P2M4 affiche désormais son contenu prévu. Les joueurs de P2M1 voient le bloc P2M4 en annexe libellée après leur propre description : plus verbeux, mais les deux contrats affichent maintenant la bonne liste de plans et le bon texte d'ambiance.

  Quand CIG corrigera STARC-176797, le fichier de correctif pourra être supprimé et la régénération suivante produira de nouveau des descriptions proprement séparées.

- **Missions de ravitaillement affichant des noms de buses corrompus** (par ex. « Nozzle Fuelgiver Grin Nozzlefast » au lieu de « Norfield ») dans la liste POTENTIAL BLUEPRINTS d'une mission. Les récompenses de plans pour les buses de ravitaillement ne renvoient à aucun nom d'entité résolvable dans les données de CIG, contrairement aux autres objets fabricables, donc notre générateur d'enrichissements revenait à une version « slugifiée » du nom de fichier interne au lieu du vrai nom du produit. Corrigé pour les 8 variantes de buses connues (Marlin, Lindstrom, Bendix, Torrez, Ezra, Norfield, Harkin, RN-7s) via une correction de noms connus dans `scripts/generate_enhancements_ini.py` ; relancez **Générer les enrichissements** et **Appliquer au jeu** pour appliquer la correction aux missions déjà rencontrées.

## Guides

Des guides pas à pas pour Smart Citizen, écrits avec Karolinger Guides, se trouvent sur la [page des guides Smart Citizen]({KAROLINGER_GUIDES_URL}). Le logo **Karolinger Guides** en bas de la fenêtre ouvre la même page, et la dernière étape de la visite guidée mène au tutoriel vidéo.

## Retours, bugs et vote des fonctionnalités

- **Signalez les bugs, partagez vos configurations et votez pour les prochaines fonctionnalités** dans le canal Discord dédié à Smart Citizen : [Discord Osiris DevWorks, retours et votes #smart-citizen](https://discord.com/channels/1438175448420057323/1472394204347895890) (il faut d'abord rejoindre le serveur Osiris DevWorks : [invitation](https://discord.gg/BNzRegKZ7k)). La priorisation des fonctionnalités est pilotée par les réactions et votes dans ce canal : plus une demande a de soutien, plus vite elle arrive.
- Quand vous signalez un bug, joignez le journal (onglet Journal → **Exporter**) et précisez votre version de Star Citizen, pour que nous puissions distinguer les problèmes d'origine des changements en amont.
