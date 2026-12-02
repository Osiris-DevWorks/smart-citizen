# Smart Citizen — Guida rapida

## Prima configurazione

All'avvio, Smart Citizen ricarica le personalizzazioni della sessione precedente e verifica la tua installazione di Star Citizen — il programma di installazione precompila questo percorso, ma puoi modificarlo nella scheda **Configurazione**. Tutti i dati di localizzazione stock e DataForge provengono **direttamente dal tuo `Data.p4k` installato** (nessun download, nessun mirror della community), quindi estrarre una volta è un passaggio obbligatorio dopo l'installazione o dopo ogni patch del gioco.

## Modalità Semplice e Avanzata

Smart Citizen si apre in una di due modalità, e puoi passare dall'una all'altra in qualsiasi momento.

- La **modalità Semplice** è una schermata a tre pulsanti: uno, **Applica Miglioramenti**, esegue l'intera catena con le impostazioni correnti (estrazione, generazione, applicazione, con un backup del file di gioco eseguito prima); **Avvia overlay** avvia o ferma l'overlay di Smart Citizen, come il pulsante **Overlay** della barra degli strumenti in modalità Avanzata; l'ultimo passa alla **modalità Avanzata**. È la via rapida quando vuoi semplicemente applicare i miglioramenti senza dover modificare i testi a mano.
- La **modalità Avanzata** è l'applicazione completa: la tabella dei testi, i filtri, la scheda Miglioramenti, la scheda Configurazione, e tutto il resto descritto in questa guida.

Scegli la modalità predefinita durante l'installazione, oppure passa dall'una all'altra dall'interno dell'app. La modalità Semplice usa le ultime impostazioni salvate in modalità Avanzata.

## 1. Estrarre la localizzazione di base da Data.p4k

Apri la scheda **Configurazione** e clicca su **Estrai da Data.p4k**. Questo estrae il `global.ini` stock e gli XML delle entità DataForge usati dal generatore di miglioramenti — navi, componenti, armi, missioni, blueprint, ecc.

Al termine dell'estrazione, il `base.ini` estratto viene caricato automaticamente nella tabella — unito a eventuali file di miglioramenti e alle tue modifiche salvate in `user.ini`.

Per continuare a lavorare mentre è in corso, premi **Esc** o chiudi la finestra di avanzamento e scegli **Esegui in Background**: l'avanzamento passa nella barra di stato e le impostazioni da cui dipende l'operazione (cartelle del gioco, dei dati e della cache, canale, lingua, scelte dei miglioramenti) restano bloccate finché non termina. **Interrompi** invece la ferma; potrai avviarla di nuovo più tardi. La generazione dei miglioramenti offre la stessa scelta.

## 2. Modificare i testi di localizzazione

- Fai doppio clic su qualsiasi cella **Valore personalizzato** per modificare il testo.
- **Valore predefinito** — testo originale del `base.ini` estratto da `Data.p4k`.
- **Valore attuale** — il valore effettivo prima della tua modifica (base + eventuali livelli INI importati).
- **Valore personalizzato** — la tua modifica personale. Salvato automaticamente a ogni cambiamento e conservato in `<cartella dati>\<canale>\user.ini` (la cartella dati predefinita è `Documents\Smart Citizen`, e ogni canale di Star Citizen — LIVE, PTU, EPTU, HOTFIX, TECH-PREVIEW — ha le proprie modifiche isolate).
- La colonna **Stato** indica da dove proviene il valore attuale di ogni riga:
  - **Modificato** — hai modificato esplicitamente il Valore personalizzato.
  - **Migliorato** — generato automaticamente dalla pipeline dei miglioramenti (sovrapposizioni di statistiche, tag dei blueprint, ecc.).
  - **Non modificato** — testo originale del `base.ini`.
  - **Nuovo** — la chiave esiste solo nelle tue modifiche o nella pipeline dei miglioramenti, non nel `base.ini` originale.
- **Ridimensiona qualsiasi colonna** trascinando il separatore tra due intestazioni, oppure fai doppio clic su un separatore per adattare la colonna alla larghezza del suo contenuto più esteso. Le tue larghezze vengono ricordate tra un avvio e l'altro. Finché non ridimensioni nulla tu stesso, Smart Citizen adatta le colonne alla tua finestra automaticamente, così una nuova installazione si apre sempre correttamente sul proprio schermo. Per riavere quella disposizione automatica, usa **Reimposta le proporzioni della finestra** (vedi sotto).

## 3. Riquadro di anteprima

Il **riquadro di anteprima** in alto a destra mostra il rendering del testo della riga attualmente selezionata. I token delle stringhe di localizzazione del gioco vengono tradotti in HTML stilizzato, così puoi vedere all'incirca come apparirà la tua stringa in gioco:

- `\n` → interruzione di riga
- `<EM3>...</EM3>` → intestazione di sezione sottolineata
- `<EM4>...</EM4>` → enfasi in linea grassetto blu (in genere valori di statistiche)
- `~mission(Name)` → segnaposto `[Name]` in grigio (il gioco sostituisce il valore reale a runtime)

Il riquadro resta visibile in tutte le schede e riflette l'ultima riga selezionata nell'**Editor di stringhe** — utile per verificare come verrà formattata una lunga descrizione di missione o una voce di journal prima di applicare.

## 4. Categorie

Usa il filtro **Categoria** per concentrarti su un ambito specifico:

- **Ships** — Nomi e descrizioni delle navi (`vehicle_Name*`, `vehicle_Desc*`, più le varianti Wikelo/Collector).
- **Ship Items** — Scudi, generatori, raffreddatori, motori quantici, motori di salto, armi di nave, missili, bombe, torrette.
- **Missions** — Briefing di missione, testi dei contratti, descrizioni delle ricompense.
- **Gear** — Armi FPS, armature, caschi, tute, ottiche.
- **Commodities** — Beni commerciabili e materiali di crafting.
- **Journal** — Voci del journal di gioco, in stile Galactapedia.
- **Other** — Tutto il resto.

## 5. Ricerca e filtri

- Usa la **casella di ricerca** per trovare stringhe per chiave o contenuto testuale.
- Combina con i filtri **Categoria** e **Stato** (Modificato / Migliorato / Non modificato / Nuovo).
- Seleziona **Nascondi non modificati** per concentrarti solo sulle tue modifiche.
- Le **caselle di filtro per colonna** sotto ogni intestazione restringono ulteriormente la tabella.
- Clicca su un'intestazione di colonna per ordinare in base a essa. Clicca sull'intestazione **★** per portare i preferiti in cima.

## 6. Navi preferite

- Clicca sulla colonna **★** su qualsiasi riga di nave per contrassegnarla come preferita. Solo la riga del nome di una nave può essere aggiunta ai preferiti; la riga della descrizione della stessa nave non ha un comportamento equivalente in gioco, quindi lì le colonne della stella e dell'ordinamento restano vuote.
- Le navi preferite ricevono un prefisso configurabile anteposto al nome, che le porta in cima alla lista navi in gioco.
- Cambia il carattere del prefisso nella scheda **Miglioramenti** (predefinito: `*`).
- Seleziona **Solo Nomi di Navi e Veicoli** nella riga Ricerca e filtri per restringere la tabella alle sole righe dei nomi di navi e veicoli, nascondendo le descrizioni delle navi e ogni altra categoria; si abbina a **Solo Preferiti** per sfogliare esattamente le righe che puoi aggiungere ai preferiti.

## 7. Applicare le modifiche al gioco

Clicca su **Applica Miglioramenti** per scrivere le tue modifiche nell'installazione del gioco. Un backup con timestamp del `global.ini` attuale viene creato in `<cartella dati>\<canale>\backups\` prima che qualsiasi cosa venga sovrascritta.

Il colore del pulsante ti indica a che punto sei: **rosso** significa che qualcosa è cambiato dall'ultima applicazione (una modifica, una rigenerazione, un cambio di lingua o canale) e il gioco non lo ha ancora; **verde** significa che il gioco corrisponde già a ciò che è caricato, e il pulsante resta disabilitato perché non c'è nulla da rifare. La stessa convenzione rosso/verde si applica a **Genera Miglioramenti** e **Salva Modifiche Tag** nella scheda Miglioramenti. Se chiudi l'app mentre il pulsante Applica è ancora rosso, Smart Citizen ti chiede se applicare subito o uscire senza applicare, così il lavoro non applicato non può sparire silenziosamente. Anche ripristinare un backup o cancellare la localizzazione rende il pulsante rosso, ma chiudere l'app subito dopo non fa domande: hai scelto tu quella modifica e il pulsante rosso fa da promemoria.

Smart Citizen aggiunge anche una piccola filigrana alla stringa di versione del launcher (`Frontend_PU_Version`), aggiungendo `\nLocalizations Enhanced with Smart Citizen v{VERSION}` su una riga propria. È così che puoi confermare in gioco che il tuo loc-pack è attivo — guarda l'etichetta di versione nel menu principale di Star Citizen. La filigrana viene riscritta a ogni applicazione, quindi non si accumula mai tra le versioni.

L'applicazione aggiunge anche una seconda riga al pulsante Gioca del menu principale (`Frontend_play_star_citizen`), `Run Smart Citizen after every patch`, con entrambe le righe centrate. Una patch del gioco lascia al suo posto il `global.ini` applicato, ma le chiavi aggiunte dalla patch compaiono come nomi `@key` grezzi finché non avvii Smart Citizen e applichi di nuovo, quindi il promemoria è nel menu la prima volta che il gioco si avvia dopo una patch. Come la filigrana, viene riscritto a ogni applicazione, e resta in inglese in qualsiasi lingua.

## 8. Ripristinare un backup

Apri il menu **Altro** sulla barra degli strumenti e scegli **Ripristina Backup** per tornare a una versione precedente. Smart Citizen conserva fino a **5 backup automatici** — il più vecchio viene eliminato man mano che se ne creano di nuovi.

## 9. Cancellare la localizzazione

Apri il menu **Altro** e scegli **Cancella Localizzazione** per eliminare il `global.ini` personalizzato dalla directory di gioco, riportando il gioco al testo predefinito (vanilla). Le tue modifiche salvate in `<cartella dati>\<canale>\user.ini` restano intatte e possono essere riapplicate in qualsiasi momento.

## 10. Importare un INI

Usa **Importa INI** nella scheda **Configurazione** (disponibile anche nel menu **Altro** della barra degli strumenti) per integrare un file INI esistente nelle tue modifiche. Una finestra di risoluzione dei conflitti ti permette di decidere, chiave per chiave, se **mantenere l'attuale**, **usare l'importato**, **aggiungere in coda**, **aggiungere in testa**, oppure fornire un valore **personalizzato**.

L'importazione salta ogni valore vuoto o uguale al testo originale, quindi importare un `global.ini` esportato per intero aggiunge solo i testi che hai davvero cambiato, e i testi arricchiti continuano ad aggiornarsi dopo una patch del gioco.

Per modificare molti testi insieme (per esempio per tradurli in Excel o Google Sheets), apri il menu **Altro** e scegli **Esporta CSV…**. Salva le righe che la tabella mostra in quel momento, quindi usa prima i filtri e la ricerca per scegliere un gruppo. Compila la colonna **Custom Value**, salva il file come CSV e poi scegli **Altro → Importa CSV…**. Vengono lette solo le colonne Key e Custom Value, e vale la stessa regola. Le righe importate appaiono come modificate ed entrano nel gioco al prossimo Applica.

## 11. Esportare un Loc-Pack

Apri il menu **Altro** e scegli **Esporta INI…** per raggruppare il `global.ini` attualmente applicato in un unico zip — `SmartCitizen-LocPack-{channel}-{YYYYMMDD}.zip` — che chiunque altro può inserire nella propria cartella `StarCitizen\<channel>\data\Localization\english\` per usare lo stesso loc-pack senza installare Smart Citizen. Utile per condividere preset con amici o con la tua organizzazione.

## 12. Reimpostare user.ini

Usa **Reimposta user.ini** nella scheda **Configurazione** per cancellare tutte le tue modifiche personali per il canale attivo. Una richiesta di conferma assicura che non sia un clic accidentale, e un backup automatico del `user.ini` attuale viene prima salvato in `<cartella dati>\<canale>\backups\` — così una reimpostazione è recuperabile se cambi idea.

## 13. Esportare / Importare le impostazioni

Usa **Esporta Impostazioni…** e **Importa Impostazioni…** nella scheda **Configurazione** per spostare l'intera configurazione di Smart Citizen tra PC, o per farne un backup prima di un'installazione pulita. L'esportazione raccoglie le impostazioni dell'app e le modifiche `user.ini` di ogni canale in un unico piccolo zip, incluso il percorso di installazione di Star Citizen; i percorsi specifici della macchina che non avrebbero senso su un altro PC (la cartella dati, la posizione della cache, la geometria della finestra, le larghezze delle colonne dell'editor di stringhe) vengono esclusi. Il backup registra ogni impostazione, comprese quelle lasciate al valore predefinito: ripristinarlo riporta quindi la configurazione esattamente com'era, e un'impostazione modificata *dopo* il backup torna al suo valore predefinito invece di mantenere quello più recente. L'importazione sovrappone quel backup alle impostazioni attuali e sostituisce `user.ini` per i canali che contiene: i tuoi file `user.ini` attuali vengono prima salvati in uno snapshot tramite **Ripristina user.ini**, quindi un'importazione è reversibile. Il percorso di Star Citizen viene mantenuto solo se esiste ancora sul PC su cui stai importando; altrimenti Smart Citizen lo rileva automaticamente. Dopo un'importazione Smart Citizen si riavvia per caricare le nuove impostazioni, poi propone di rigenerare e applicare i tuoi miglioramenti.

## 14. Dopo gli aggiornamenti del gioco

Quando Star Citizen si aggiorna, le tue modifiche vengono conservate in `<cartella dati>\<canale>\user.ini`. Riesegui **Estrai da Data.p4k** per recuperare i testi originali aggiornati dal gioco patchato — la tabella si ricarica automaticamente e le tue personalizzazioni si riapplicano sopra.

## 15. Cambiare lingua

Scegli una lingua dal menu a tendina **Lingua** nella scheda **Configurazione** (accanto a Canale). Il cambio modifica sia l'interfaccia dell'app sia i testi di gioco nella tabella:

- **Inglese** (predefinito) usa i testi originali estratti dal tuo `Data.p4k`.
- **Le altre lingue** scaricano il `global.ini` tradotto dalla community per quella lingua e lo sovrappongono alla base inglese, così qualsiasi stringa non coperta dalla traduzione torna all'inglese invece di risultare mancante. Il download viene messo in cache per lingua; tornare a una lingua già usata riutilizza la cache.
- **I miglioramenti seguono la tua lingua.** Le etichette delle statistiche, i dettagli di missione e le righe del diario aggiunti da Smart Citizen sono scritti nella lingua scelta. I nomi degli oggetti vengono dalla traduzione stessa, e i tag come `[BP]` e i titoli delle sezioni delle missioni restano come sono.
- **La traduzione resta aggiornata.** A ogni avvio Smart Citizen controlla se esiste una versione più recente della traduzione della community e ricarica con quella, così una correzione dopo una patch del gioco ti arriva senza cambiare lingua.
- **Associa File Lingua** (scheda Configurazione) ti permette di puntare una lingua verso un `global.ini` diverso: un URL (per esempio un tuo fork di una traduzione della community) oppure, tramite **Sfoglia...**, un file che hai già sul disco. Un URL viene scaricato e messo in cache, un file locale viene copiato. In entrambi i casi prevale sul valore predefinito integrato. Per una lingua la cui traduzione della community non può essere ridistribuita (ad es. il coreano), associare un file locale è l'unica opzione: installa prima la patch di quella community, **copia il suo `global.ini` in un punto diverso dall'installazione di Star Citizen** (associare la copia che Smart Citizen applica già lì reimmetterebbe il suo stesso output unito come «sorgente» successiva e raddoppierebbe ogni miglioramento), poi usa Sfoglia per scegliere quella copia.
- **Russo e coreano condividono uno stesso slot di lingua del gioco.** Il gioco non ha uno slot per il russo e il suo font coreano è l'unico che mostra il cirillico, quindi il russo viene applicato come lingua coreana del gioco. Applicarne una sostituisce nel gioco il file dell'altra, e in gioco compare solo l'ultima applicata.
- Alcuni testi dell'interfaccia si aggiornano solo dopo un riavvio dell'app. I testi della tabella si ricaricano immediatamente.

L'applicazione scrive nella cartella lingua corrispondente della tua installazione di gioco e imposta `g_language` in `user.cfg`, così il gioco carica il file giusto.

Vuoi aiutare a tradurre? Lo stato delle traduzioni per lingua è tracciato in `languages/TRANSLATIONS.md` nel repository, e preferiamo di gran lunga pubblicare le tue parole piuttosto che quelle di una macchina. Contattaci su Discord.

## 16. Aggiornamenti dell'app

Smart Citizen controlla la presenza di una nuova versione a ogni avvio. Quando ne è disponibile una, le note di rilascio appaiono in una finestra scorrevole con due opzioni:

- **Aggiorna Ora** scarica il nuovo programma di installazione, Windows chiede l'autorizzazione, e Smart Citizen si chiude, si aggiorna e si riapre sulla nuova versione. Le tue modifiche, i backup e le impostazioni restano intatti.
- **Più Tardi** ti mantiene sulla versione attuale; ti verrà richiesto di nuovo al prossimo avvio.

Puoi anche controllare manualmente in qualsiasi momento con **Controlla Aggiornamenti** nella scheda Configurazione. Le build portable mostrano invece un pulsante **Apri Pagina Rilascio**, dato che non c'è un installer da eseguire: scarica il nuovo zip e decomprimilo sopra la cartella precedente.

## Scheda Miglioramenti

- Attiva le sovrapposizioni di statistiche che aggiungono valori numerici alle descrizioni — velocità SCM, HP degli scudi, DPS, capacità di carico, statistiche del fascio del laser di minaggio (Fracture / Extraction), tassi degli strumenti di recupero portatili, pool di blueprint, XP di missione, e altro. L'XP di missione indica anche la voce di reputazione che alimenta (es.: `750 XP (Hauling)`), i contratti di scan/minaggio di Battaglia portano un tag `[RS ####]` con la signature di risorsa base del minerale bersaglio, e il journal Mining Compendium elenca la RS base di ogni minerale accanto ai suoi luoghi di estrazione.
- **Consumabili Medici** — aggiunge una riga di effetto in linguaggio semplice alle penne CureLife base (MedPen, OxyPen, AdrenaPen e simili), così la descrizione dice cosa fa realmente la penna invece di limitarsi al suo testo di ambientazione.
- **Mostra statistiche sopra la descrizione** — sposta il blocco di statistiche in cima alla descrizione invece che in fondo, così i numeri sono la prima cosa che leggi in gioco.
- **Mostra le Firme delle Risorse (RS) accanto ai nomi dei minerali**: aggiunge la Firma delle Risorse di base di ogni minerale estraibile al suo nome visualizzato (es. "Aluminium (RS 4285)"), così compare ovunque il gioco mostri quel nome, incluso il tracker delle missioni. Indipendente dalla riga Firme delle Risorse nei Campi Dettagli Missione più sotto.
- Abilita o disabilita ogni categoria di miglioramento in modo indipendente.
- Configura il carattere del prefisso per le navi preferite.
- **Il possesso dei blueprint** si è spostato nella propria scheda **Tracciatore Blueprint**; vedi la sezione successiva.
- **Generatore di Tag** — personalizza i tag tra parentesi applicati ai nomi di componenti, missili, armi di nave, armature e commodity. Riordina gli elementi con ▲/▼, disattiva singoli elementi, cambia la lunghezza dell'abbreviazione (`M` / `MIL` / `Military`), scegli il separatore (nessuno, trattino, spazio, ecc.) e le parentesi (quadre, tonde, nessuna, ecc.), e scegli se il tag appare prima o dopo il nome. I componenti hanno anche un elemento **Tipo** opzionale (Shield, Cooler, Power Plant, ecc.) — disattivato per impostazione predefinita. Le commodity hanno gli elementi **Etichetta**, **Utilizzo** (in cosa confluiscono i materiali di crafting di una commodity) e **Collezione**, tutti disattivati per impostazione predefinita; attiva quelli che vuoi dal Generatore di Tag. **Armor** ha un solo elemento **Weight**, anch'esso disattivato per impostazione predefinita: contrassegna armature FPS, caschi e zaini con la loro classe di peso (`L` Light, `M` Medium, `H` Heavy, `S` Super Heavy, `U` Utility per le tute ambientali in stile Novikov e Pembroke) e l'abbigliamento con `C`, ricavato dai dati di gioco. Usa **Modifica mappatura…** per cambiare una qualsiasi di queste lettere. I tag sui nomi delle armature vengono scritti con i miglioramenti **Gear**, quindi Gear deve essere attivo per averli. Con **Annota componenti e armature nelle descrizioni delle missioni** spuntato, lo stesso tag compare anche sulle armature negli elenchi POTENTIAL BLUEPRINTS delle descrizioni delle missioni, che provengono dai miglioramenti **Missions** e quindi lo mostrano anche con Gear disattivato. La scheda Armor non ha le parentesi None (solo spazio): senza parentesi il Tracker Blueprint non potrebbe ricollegare un tag di armatura di una sola parola al suo oggetto, quindi quell'opzione non è utilizzabile per le armature. Clicca su **Salva Modifiche Tag** per salvare e rigenerare. (**Genera Miglioramenti** salva anche prima ogni modifica ai tag in sospeso, così una modifica non salvata non può sfuggire a una rigenerazione.)
- **Titoli di Missione** (scheda Generatore di Tag) — fai precedere ai titoli delle missioni di trasporto il loro percorso. Scegli il posizionamento (Anteponi, Aggiungi in coda, o Sostituisci il titolo), la freccia del percorso (`>`, `->`, `to`, o le forme codificate `->-`/`->=`/`=>-`/`=>=` che mostrano una singola destinazione contro più destinazioni per lato), il separatore del titolo, e quanto mostrare della località (indirizzo completo per impostazione predefinita; il nome breve può non essere visualizzato in rare missioni), con un'anteprima dal vivo. Un trasporto si legge come `Area18 > Lorville - <titolo originale>`, così vedi il lavoro a colpo d'occhio nella lista contratti, e i trasporti multi-tappa elencano le loro destinazioni (`Area18 > Lorville, New Babbage`). Due opzioni indipendenti riducono il titolo originale: **Abbrevia titoli originali** applica abbreviazioni di frasi selezionate (es. "Opportunity for Independent Cargo Hauler" → "Intro", "Local Shipment Route" → "Route", più la gestione della Ling Family e dei prefissi di rango), e **Abbrevia dimensioni di carico** abbrevia le dimensioni di carico ("Extra Small" → "XS"). Caselle di controllo individuali offrono un controllo più fine — rimuovere del tutto "Cargo" o "Haul", eliminare "Rank", oppure sottolineare i trasporti "Direct" per enfasi — così il percorso e i tag rientrano anche nei titoli lunghi. Le caselle di controllo **Tag Generali** nella stessa pagina mostrano o nascondono i tag riservati ai titoli: la ricompensa di reputazione, il tag blueprint, `[ACE]`, il tag `[RS ####]` di Battaglia e il nome del percorso di reputazione. Il tag blueprint appare come `[BP]` quando ogni versione di una missione ricompensa con un blueprint, e come `[BP?]` quando non è garantito (solo alcune versioni ne includono uno, oppure i dati di gioco indicano la ricompensa come un tiro a probabilità). **BP completati** lo sostituisce con `[BP Complete]` quando possiedi ogni blueprint elencato dalla missione, in base alla collezione posseduta nella scheda Tracker Blueprint. Segue la collezione mentre la modifichi, senza una nuova generazione, ma serve prima una generazione fatta con questa versione, e gli elenchi POTENTIAL BLUEPRINTS mostrati nelle descrizioni delle missioni.
- **Etichette di Missione** — personalizza le intestazioni di sezione usate nei blocchi di miglioramento delle missioni (MISSION DETAILS, POTENTIAL BLUEPRINTS, ITEM REWARDS, BLUEPRINT DATA), l'etichetta XP mostrata sulle missioni senza un rango di reputazione specifico (predefinito "Rep"), e il tag di enfasi (EM3 = sottolineato, EM4 = colore) usato per le intestazioni.
- **Campi Dettagli Missione** — mostra o nascondi individualmente ogni riga del blocco MISSION DETAILS (tipo di missione, difficoltà, spawn, reputazione, blueprint, pilota asso e firme delle risorse), così le tue descrizioni di missione riportano solo i dati che ti interessano. **Firme delle Risorse** aggiunge ai contratti di scansione/estrazione di Recco Battaglia un riepilogo che elenca la progressione completa dei valori RS di ogni minerale bersaglio, separato dal tag `[RS ####]` nel titolo della missione e dall'annotazione sul nome del minerale descritta sopra. **Ostili** elenca le navi che ogni gruppo ostile può generare, con il loro nome nel gioco (anche i gruppi alleati), lette dai tag di spawn del gioco; se nessuna nave reale corrisponde, i tag la descrivono, come nave Very Easy Ninetails, e i nemici a piedi mantengono il loro numero. «2x tra A, B o C» indica due navi scelte da quell'elenco; quando il gioco sceglie tra più opzioni, ognuna ha la sua riga, e due o più ondate sono numerate. Quando i contratti di una stessa descrizione differiscono, ogni variante ha la sua intestazione, con il nome del suo sistema stellare, o del suo livello di combattimento dove i sistemi coincidono. Le regioni dei contratti di Pyro si chiamano Regione A-D di Pyro, e una missione il cui testo ne nomina una riceve, dopo la sua storia, un blocco Regioni con i pianeti e le stazioni di ciascuna. Un gruppo che arriva solo con una certa probabilità la indica, ad esempio (10% di probabilità), e uno senza alcuna probabilità è omesso. I nomi delle navi richiedono l'albero dei tag salvato da un'estrazione DataForge: dopo l'aggiornamento, estrai DataForge una volta quando richiesto. **Ricarica** indica fra quanto puoi accettare di nuovo la missione, con il tempo di abbandono se è diverso e supera un minuto. Il menu **Navi per tipo** accanto a **Ostili** stabilisce quante navi elenca ogni tipo sotto Tipi di nave: 8 per impostazione predefinita, da 4 a 128 o **Tutte**; un tipo con più navi elenca le più grandi e le più piccole, con il numero delle altre in mezzo.
- Clicca su **Genera Miglioramenti** per estrarre i dati DataForge da `Data.p4k` e ricostruire i file INI dei miglioramenti. I patch dichiarativi sotto `patches/` vengono riapplicati in modo idempotente a ogni rigenerazione, così i bug noti nei dati di CIG restano corretti senza dover attendere una patch di gioco.

## Scheda Tracciatore Blueprint

Tieni traccia dei blueprint di crafting che possiedi già, e vedi il riscontro in gioco: gli oggetti posseduti ricevono un tag blu `[Owned]` nelle liste POTENTIAL BLUEPRINTS delle missioni, così un elenco contratti ti dice a colpo d'occhio cosa ti resta ancora da procurarti.

- **Due liste, una navetta.** I blueprint disponibili a sinistra, la tua collezione posseduta a destra. Seleziona gli elementi e spostali con i pulsanti freccia. La collezione posseduta persiste tra i riavvii.
- **Trova le cose in fretta.** Una casella di ricerca restringe entrambe le liste, e i filtri **Mission / Type / Class / Size / Grade** riducono la lista dei disponibili in base a dove un blueprint viene droppato e a che tipo di oggetto appartiene (Armor, Ammo, FPS Weapon, Ship Item, e così via).
- **Passa il mouse su qualsiasi blueprint** per vederne tipo, classe, dimensione e grado, oltre a tutte le missioni che possono rilasciarlo, elencate una per riga.
- **Scansiona i Log per i Blueprint Posseduti** riempie automaticamente la collezione posseduta: legge i file di log di Star Citizen per individuare i blueprint ricevuti in gioco e li contrassegna come posseduti. Vengono importati solo i blueprint ricevuti dall'ultima scansione, quindi rieseguirla in qualsiasi momento è economico. La scansione richiede che il percorso di installazione di Star Citizen sia impostato nella scheda Configurazione.
- **Blueprint iniziali.** Ogni giocatore possiede fin dal primo fabbricatore il P4-AR Rifle e il suo caricatore, la S-38 Pistol e il suo caricatore, e i quattro pezzi della Field Recon Suit. Il gioco non registra mai nei log la loro ricezione e nessuna missione li offre, quindi sono elencati sotto l'etichetta di missione *Default blueprint (every player has it)*, e la tua prima scansione dopo l'aggiornamento li aggiunge alla tua collezione posseduta e li segnala come qualsiasi altro nuovo blueprint. Succede una sola volta: se ne riporti uno tra i disponibili, resta lì.
- **Quali server legge la scansione.** La scansione dei log legge sempre LIVE, e anche HOTFIX quando è installato, qualunque canale sia selezionato nella scheda Config. LIVE e HOTFIX girano sullo stesso server e condividono un'unica progressione dell'account, quindi un blueprint ottenuto in uno appare anche nei log dell'altro. PTU, EPTU e TECH-PREVIEW sono server di test separati che vengono azzerati più spesso, quindi non vengono mai scansionati.
- **Riesegui la scansione di tutti i log (ignora l'ultima scansione)**: forza la prossima scansione a rileggere ogni voce di log da zero invece delle sole novità dall'ultima scansione. Usala se la tua collezione posseduta sembra errata e una scansione normale non la corregge. Si deseleziona da sola al termine della scansione.
- **Analizza automaticamente i log all'avvio** esegue la stessa scansione automaticamente a ogni avvio di Smart Citizen, così la tua collezione posseduta resta aggiornata senza un clic manuale. Disattivato per impostazione predefinita. Il risultato viene segnalato silenziosamente nella barra di stato invece che con un popup, quindi un avvio che non trova nulla di nuovo resta silenzioso.
- **Mostra popup per i nuovi blueprint trovati dalla scansione automatica** riporta il normale popup di riepilogo (con l'elenco espandibile di ciò che è stato aggiunto) quando la scansione automatica all'avvio trova qualcosa di nuovo, invece del solo messaggio nella barra di stato. Disattivato per impostazione predefinita. Ha effetto solo se anche la scansione automatica è attiva, e solo quando trova davvero qualcosa di nuovo.
- **Esporta Blueprint Posseduti… / Importa Blueprint Posseduti…**: spostano la tua lista dei posseduti tra PC, o la condividono con un amico. L'esportazione scrive tutto ciò che possiedi in un file JSON o CSV; l'importazione ne rilegge uno e aggiunge ciò che trova, senza mai rimuovere nulla che già possiedi. Anche le esportazioni da scmdb.net si importano. Il riepilogo dell'importazione dice quanti blueprint erano nuovi ed elenca gli eventuali nomi nel file che Smart Citizen non traccia.
- **Smart Sync** mantiene la stessa lista di blueprint posseduti su ogni PC su cui giochi. Nella scheda **Config**, sotto **Smart Sync**, scegli una cartella che la tua app cloud sincronizza già (Google Drive, OneDrive, Dropbox o una cartella di rete condivisa), poi scegli la stessa cartella sugli altri PC. Ogni PC vi scrive un suo piccolo file e legge quelli degli altri, così un blueprint ottenuto su un PC risulta posseduto anche sugli altri, e uno che riporti tra i Disponibili ci resta. Smart Citizen non si collega da solo a nessuna rete; è la tua app cloud a spostare i file. **Disattiva** interrompe la sincronizzazione e lascia la lista di questo PC com'è. Sincronizza anche le tue modifiche ai testi (lo user.ini di ogni canale) e le tue impostazioni. Le impostazioni arrivate da un altro PC si usano al prossimo avvio di Smart Citizen. Un PC che aggiungi prende ciò che gli altri condividono già. Prima che una sincronizzazione cambi qualcosa su questo PC, Smart Citizen salva un backup in `backups\smart-sync` che puoi ripristinare con **Importa impostazioni**. I percorsi delle cartelle, la posizione del gioco e la disposizione della finestra restano su ogni PC, e ogni PC crea il proprio global.ini quando premi **Applica**.
- **Applica Tag Posseduti** reintegra i tag `[Owned]` nei tuoi testi caricati dopo che hai modificato la collezione posseduta. Come gli altri pulsanti di azione, diventa **rosso** quando la tua lista posseduti ha modifiche che la tabella non ha ancora recepito, e **verde** quando tutto corrisponde. Reintegra anche il tag del titolo di missione `[BP Complete]`.
- La colonna **Owned** della tabella dei testi mostra ancora una stella e ordina prima i posseduti, ma ora è di sola lettura; il possesso si gestisce da questa scheda.

## Scheda Overlay

L'**Overlay di Smart Citizen** disegna due piccole finestre sopra Star Citizen: un decodificatore delle scansioni minerarie e un cassetto di ricerche. Avvialo e fermalo con **Avvia overlay** in questa scheda o con il pulsante **Overlay** della barra degli strumenti. Esegui il gioco in modalità finestra senza bordi sullo schermo principale, altrimenti l'overlay non può comparire sopra di esso. L'overlay legge solo il tuo schermo e `Game.log`, chiede a Windows quale finestra è in primo piano e se il puntatore del mouse è visibile (così i tuoi colpi attraversano il cassetto mentre miri) e, se imposti una scorciatoia per il cassetto, se il suo tasto e i tasti Ctrl, Alt, Maiusc e Win sono premuti; non tocca mai il gioco in sé.

- **Decodificatore scansioni minerarie** legge la firma di scansione sotto il tuo radar e mostra subito sotto il tipo di giacimento e la quantità (per esempio `3 × Lindinium`). L'etichetta cambia solo dopo che lo stesso numero è stato letto due volte di fila, così una lettura errata di un singolo fotogramma non la fa lampeggiare. **Dimensione del testo della scansione** rende l'etichetta più piccola o più grande. Un numero tondo come 12,000 può essere materiale di recupero o un giacimento in superficie (estrazione ROC o FPS); il recupero è elencato per primo e gli altri sono segnati come solo in superficie, perché nello spazio può essere solo recupero.
  - **Quando viene scansionato un minerale osservato o materiale di recupero**: scegli come l'etichetta ti avvisa. **Bagliore** e **Lampeggio** sono attivi per impostazione predefinita; puoi aggiungere **Cambia colore del testo** (verde brillante), **Testo più grande** e **Riproduci un suono**. Il lampeggio e il suono arrivano quando il bersaglio viene letto per la prima volta, non di nuovo mentre resta sullo schermo. Con **Riproduci un suono** attivo, **Suono di avviso** sceglie il suono: **Smart Citizen predefinito** (un breve suono), una voce in inglese (accento statunitense, britannico, australiano, irlandese o nigeriano) o uno dei suoni di Windows, e **Ascolta** lo riproduce. Un suono di Windows segue la combinazione di suoni di Windows: uno impostato su (Nessuno) resta muto.
- **Cassetto dell'overlay** colloca delle sezioni a schede sul bordo dello schermo. Clicca su una scheda per aprirne la sezione, cliccaci di nuovo per chiuderla. **Posizione del cassetto** sceglie uno di otto punti (al centro a destra per impostazione predefinita). **Scorciatoia del cassetto** imposta una combinazione di tasti che apre il cassetto dal gioco sull'ultima sezione usata; premendola di nuovo si chiude. In gioco tieni comunque premuto F per usare il mouse al suo interno, perché Windows non lascia che l'overlay tolga il mouse a Star Citizen. Star Citizen riceve comunque quei tasti, quindi scegli una combinazione che non usi in gioco. In gioco, tieni premuti i tasti per un attimo: una pressione molto breve, come un pulsante dello Stream Deck senza tempo di pressione, può sfuggire. Se Star Citizen è avviato come amministratore, deve esserlo anche Smart Citizen, altrimenti la scorciatoia non fa nulla in gioco. Deve contenere Ctrl, Alt o Win, a meno che non sia un tasto F o Pausa. **Cancella** rimuove la scorciatoia. Se un altro programma la usa già, la scheda te lo dice.
  - **Blueprint**: cerca i blueprint, vedi quali missioni li danno come ricompensa e spunta quelli che possiedi (la stessa lista dei posseduti della scheda Tracker Blueprint). Si riempie quando generi i miglioramenti con **Missions** e il suo campo **Progetti** spuntati.
  - **Minerali**: digita un minerale per vedere dove si trova, raggruppato per sistema stellare, oppure una località per vederne i minerali. Spunta un minerale, o **Recupero** in fondo alla lista, per tenerlo d'occhio: l'etichetta della scansione ti avvisa quando una scansione lo trova. Da qui puoi anche attivare e disattivare il decodificatore. Si riempie quando clicchi su **Estrai da Data.p4k** nella scheda **Configurazione**, in modalità Avanzata.
  - **Fabbricazione**: digita un minerale per vedere quali oggetti lo usano, oppure un oggetto per vedere i minerali di cui ha bisogno. Si riempie quando generi i miglioramenti con **Commodities** o **Journal** spuntato.
  - **Ordine**: prepara un ordine di fabbricazione. Cerca un oggetto per aggiungerlo; aggiungerlo di nuovo ne aumenta la quantità. Il **riepilogo ordine** in alto somma ogni materiale necessario, diviso per qualità, in cSCU o SCU (**Mostra SCU**). Ogni oggetto si apre per mostrare i suoi slot: trascina il cursore di qualità di uno slot per vedere come cambia le statistiche dell'oggetto (per minerali e gemme si ferma solo alle qualità in cui quel materiale esiste davvero, i suoi livelli da F a Perfect, e a 0, 500 e 1000, tutti segnati sotto il cursore). Gli oggetti di cui non possiedi il progetto sono segnalati. **Osserva minerali** aggiunge i minerali dell'ordine alla lista di osservazione della scansione, **Copia** mette l'ordine negli appunti per Discord e **Nuovo ordine** (due clic) lo svuota per ricominciare. Passa sopra un materiale per vedere dove estrarlo. Si riempie quando generi i miglioramenti con **Commodities** o **Journal** spuntato. Spunta **Solo posseduti** per cercare solo tra i progetti che possiedi. Togli la spunta da **Aggancia alle qualità del minerale** quando mescoli minerali a una qualità intermedia: i cursori accettano allora qualsiasi qualità da 0 a 1000. Inserisci un nome e fai clic su **Salva** per conservare l'ordine, poi sceglilo in **Ordini salvati** e fai clic su **Carica** per riaverlo, oppure su **Elimina** (due clic) per cancellarlo.
  - **Cerca oggetti** (lente): digita un oggetto per vedere tutti i negozi che lo vendono, dal più economico. Clicca su un risultato per vedere ogni negozio, dove si trova e il prezzo. L'elenco viene da [UEX](https://uexcorp.space), un sito della community dove i giocatori segnalano i prezzi, quindi può non essere aggiornato. Serve Internet: Smart Citizen lo scarica al massimo ogni 12 ore e tiene l'ultima copia per quando sei offline. I nomi degli oggetti sono in inglese.
  - **Merci** (due frecce): digita una merce per vedere le migliori rotte commerciali, dove comprarla al prezzo più basso e dove venderla al più alto. Indica dove sei, la tua nave e il saldo per dimensionare le rotte sulla stiva (**Stiva accessibile** o **Stiva piena**) e vedere le distanze in Gm; quando la telemetria del gioco è attiva, Smart Citizen li compila. Filtra per sistema stellare, stazioni o superficie e scorte che riempiono la stiva, e ordina per prezzo migliore o vicinanza. I prezzi vengono da [UEX](https://uexcorp.space), segnalati dai giocatori, quindi possono essere vecchi. Smart Citizen li scarica al massimo una volta all'ora (premi **Aggiorna** per averne di nuovi) e tiene l'ultima copia per quando sei offline.
  - Ogni sezione ha il proprio interruttore; disattivando il cassetto le nascondi tutte.
- **Segna i nuovi blueprint come posseduti** osserva `Game.log` mentre l'overlay è in esecuzione, una volta caricate le stringhe, e contrassegna come posseduti i blueprint che ricevi. Come la scansione dei log, legge solo LIVE e HOTFIX: con PTU, EPTU o TECH-PREVIEW selezionato nella scheda Config, resta disattivato.

Se il decodificatore delle scansioni incontra un errore si ferma, e la barra di stato lo segnala. Ferma e riavvia l'overlay per riprovare; la scheda Log riporta i dettagli. Il tour guidato (pulsante **Tutorial**) include un passaggio dedicato a questa scheda.

## Scheda Configurazione

- **Aspetto** — scegli il tema dell'app (vedi sotto) e la **Dimensione testo** (Piccola, Media o Grande). La dimensione del testo ridimensiona insieme il testo e i controlli che lo circondano, così nulla viene tagliato. Smart Citizen propone di riavviare, perché la nuova dimensione ha effetto all'avvio dell'app. Seleziona **Riduci nell'area di notifica** perché Smart Citizen, ridotto a icona, si nasconda nell'area di notifica (le icone accanto all'orologio) invece che nella barra delle applicazioni, e fai clic sulla sua icona per riportarlo indietro. Finché è lì, avviare di nuovo Smart Citizen riporta quella finestra invece di aprirne una seconda copia. La prima volta che va nell'area di notifica, una notifica accanto all'orologio avvisa che Smart Citizen è ancora in esecuzione.
- **Installazione di Star Citizen** — percorso della tua directory LIVE; rilevato automaticamente all'installazione, modificabile qui. Il menu a tendina **Canale** sceglie quale canale l'app legge e scrive, e il menu a tendina **Lingua** cambia i testi dell'app e del gioco (vedi *Cambiare lingua* sopra).
- **Verifica posizione installazione** — verifica che Smart Citizen punti alla copia di Star Citizen con cui giochi davvero. Se sul PC hai più di un'installazione (una cartella della libreria spostata, un secondo disco, i residui di una reinstallazione), l'app può scrivere proprio in quella che il launcher RSI non avvia mai: l'applicazione segnala il successo, ma in gioco non cambia nulla. Questo pulsante trova ogni installazione rilevabile e ti indica quella che il launcher usa davvero, leggendo il registro del launcher invece di tirare a indovinare dai nomi delle cartelle. Ogni installazione trovata è elencata con le sue prove, e **Usa questa installazione** vi reindirizza Smart Citizen con un clic. Se la tua installazione si trova in un percorso insolito, **Analizza tutti i dischi** esegue una ricerca più lenta e approfondita.
- **Dati di Smart Citizen** — cartella per `user.ini`, le stringhe di base in cache, gli INI di miglioramenti generati e i backup. Predefinita su `Documents\Smart Citizen`; spostala fuori da OneDrive se la pulizia della cache è lenta.
- **Cartella cache DataForge** — dove vengono conservati i dati delle entità DataForge estratti da `Data.p4k`, separata dalla cartella dati qui sopra. Predefinita su `%LOCALAPPDATA%\Smart Citizen`. Un'estrazione richiede fino a circa 4,5 GB di spazio libero durante l'esecuzione (meno se c'è già una cache) e lavora accanto a questa cartella, ripiegando su `%TEMP%` quando la cartella si trova su OneDrive, su un'unità di rete o rimovibile, o il suo percorso è molto lungo. Se lo spazio non basta, si ferma prima di iniziare e indica quanto spazio le serve. Puntala su un altro disco con **Sfoglia...** per tenere quel carico sul disco lontano da `C:`; cambiarla comporta una nuova estrazione.
- **Localizzazione di Base (Estrazione P4K)** — clicca su **Estrai da Data.p4k** per estrarre la localizzazione originale e i dati delle entità DataForge direttamente dal tuo gioco installato. È l'unica fonte per i testi di base e i dati dei miglioramenti.
- **Importa INI** — integra un file INI esistente nelle tue modifiche tramite la finestra di risoluzione dei conflitti.
- **Reimposta user.ini** — cancella tutte le tue modifiche personali per il canale attivo. Richiede conferma ed esegue automaticamente il backup del `user.ini` attuale prima di cancellarlo.
- **Ripristina user.ini** — riporta le tue modifiche personali a uno snapshot precedente. Smart Citizen mantiene backup rotanti di `user.ini` (fino a 5, eseguiti automaticamente prima di ogni modifica), così se un'importazione o una modifica va storta puoi scegliere una versione precedente e recuperare i tuoi testi. Il ripristino stesso è reversibile: il file attuale viene prima salvato in uno snapshot.
- **Esporta Impostazioni… / Importa Impostazioni…**: salva l'intera configurazione (impostazioni più lo `user.ini` di ogni canale) in un unico piccolo zip, oppure ripristinala su un nuovo PC. Vedi *Esportare / Importare le impostazioni* sopra.
- **Strumenti di Star Citizen → Svuota cache shader…** — elenca la cartella della cache shader di ogni build di Star Citizen in `%LOCALAPPDATA%\Star Citizen` (ad es. *Star Citizen Alpha 4.10.2*, *Star Citizen Tech Preview*). **Svuota** elimina le cartelle `shaders` e `vulkanshadercache` della build e mantiene le impostazioni grafiche; una build senza nulla da svuotare appare in grigio. **Rimuovi** elimina senza chiedere l'intera cartella della build, impostazioni grafiche incluse. Nessuno dei due viene eseguito mentre Star Citizen è aperto. Il gioco ricrea la cache al prossimo avvio, quindi il primo avvio richiederà più tempo.

## Scheda Log

- Log dell'applicazione in tempo reale.
- Filtra per livello di log, scorrimento automatico alle voci più recenti, ed **Esporta** il log per la risoluzione dei problemi o le segnalazioni di bug.

## Temi

Scegli un tema nella sezione **scheda Configurazione → Aspetto**:

- **Predefinito** — SCLE, un tema cyber blu notte ispirato all'interfaccia mobiGlas di Star Citizen.
- **Chiaro / Scuro** — temi classici dell'interfaccia.
- **ODW** — firma Osiris DevWorks, antracite blu notte con oro antico.

## Disposizione della finestra

Smart Citizen ricorda le dimensioni della finestra, la disposizione dell'editor di stringhe agganciato e le larghezze delle colonne tra un avvio e l'altro. Ogni scheda scorre il proprio contenuto, quindi puoi rimpicciolire la finestra quanto vuoi e raggiungere ogni controllo scorrendo, invece di vederli compressi o tagliati.

Se la disposizione finisce in uno stato scomodo (una colonna ridotta a una striscia, o una dimensione della finestra che non si adatta più al tuo schermo), usa **Altro → Reimposta le proporzioni della finestra**. Ripristina le dimensioni della finestra, la disposizione dei pannelli e le larghezze delle colonne ai valori predefiniti. Le tue impostazioni, le tue modifiche e i dati di localizzazione non vengono toccati.

## Barra di stato

Mostra il conteggio delle voci caricate / modificate e lo stato di qualsiasi processo in background in esecuzione (estrazione, generazione, applicazione).

## Tour guidato

Clicca sul pulsante **Tutorial** nella barra degli strumenti in qualsiasi momento per rivedere il tour guidato — una spiegazione passo passo del flusso di lavoro principale con indicazioni a schermo che puntano a ogni controllo. Il tour parte anche automaticamente al primo avvio di una nuova versione, così un'installazione nuova non parte mai a freddo. Premi **Salta** in qualsiasi momento per chiuderlo.

## Scheda FAQ

La scheda **FAQ** risponde alle domande che riceviamo più spesso, direttamente dentro l'app — quali file tocca Smart Citizen, se si rischia il ban usandolo, perché Windows segnala il programma di installazione, e come annullare le tue modifiche. Controlla lì per prima cosa; se la tua domanda non è coperta, il Discord è a un clic di distanza.

## Scorciatoie da tastiera

- **Ctrl+Shift+C** — Copia le righe filtrate negli appunti (formato chiave=valore).

## Risoluzione dei problemi

- **Tabella vuota** — Assicurati che **Estrai da Data.p4k** sia terminato e che il ricaricamento post-estrazione sia completo, poi controlla la **scheda Log** per errori di parsing.
- **Miglioramenti vuoti o oggetti mancanti** — Esegui **Genera Miglioramenti** dalla scheda Miglioramenti; richiede una cache DataForge (clicca prima su **Estrai da Data.p4k** se non l'hai ancora fatto).
- **Applica Miglioramenti fallisce** — Verifica il percorso di installazione di Star Citizen nella **scheda Configurazione** e che il gioco non sia in esecuzione.
- **L'applicazione riesce ma il gioco sembra invariato** — Potresti avere più installazioni di Star Citizen, con Smart Citizen puntato su quella che non avvii. Fai clic su **Verifica posizione installazione** nella **scheda Configurazione**: indica l'installazione che il launcher RSI usa davvero e reindirizza l'app con un clic.
- **L'estrazione dice che Data.p4k è bloccato**: il launcher RSI sta scaricando o verificando un aggiornamento. Attendi che finisca (oppure chiudi il launcher), poi clicca di nuovo su **Estrai da Data.p4k**.
- **L'estrazione dice che non c'è abbastanza spazio libero** — Il messaggio indica ogni unità con spazio insufficiente, quanto spazio è libero lì e quanto ne serve all'estrazione. Libera spazio su quell'unità, oppure scegli nella **scheda Configurazione** una **Cartella cache DataForge** su un'unità con più spazio. La tua cache DataForge attuale resta com'era.
- **L'estrazione dice che Windows ha negato la creazione di una cartella di lavoro** — Il messaggio indica la cartella. Controlla le autorizzazioni di quella cartella, consenti Smart Citizen tramite l'accesso controllato alle cartelle in Sicurezza di Windows oppure scegli nella **scheda Configurazione** un'altra **Cartella cache DataForge**. L'estrazione non è partita, quindi la tua cache DataForge attuale resta com'era.
- **Windows ha negato la creazione della cache DataForge, oppure Smart Citizen non è riuscito a raggiungerla** — Il messaggio indica la cartella. Controlla le autorizzazioni di quella cartella, consenti Smart Citizen tramite l'accesso controllato alle cartelle in Sicurezza di Windows, ricollega l'unità su cui si trova oppure scegli nella **scheda Configurazione** un'altra **Cartella cache DataForge**. Non è stato modificato nulla: una cartella scelta nella **scheda Configurazione** non è stata salvata e l'estrazione non è partita. Finché l'unità resta scollegata, la scheda Miglioramenti mostra la cache DataForge come non ancora estratta.
- **L'estrazione dice che la cartella cache DataForge è un collegamento a un'altra cartella** — Il messaggio indica la cartella e dove porta. Quella cartella è una giunzione o un collegamento simbolico, e Smart Citizen non elimina nulla attraverso un collegamento, quindi l'estrazione non è partita e la tua cache DataForge attuale resta com'era. Scegli nella **scheda Configurazione** la cartella a cui porta il collegamento come **Cartella cache DataForge**, poi riavvia l'estrazione.
- **Dati obsoleti dopo un aggiornamento del gioco** — Riesegui **Estrai da Data.p4k**, poi rigenera i miglioramenti.

## Problemi noti

Alcune anomalie nei testi delle missioni hanno origine nei dati stessi di Star Citizen — un riferimento a loc-key errato in un record di contratto, o una ricompensa in blueprint i cui dati non rimandano a un nome visualizzato reale. Il gioco legge i contratti e le ricompense in blueprint dal proprio `Data.p4k` a runtime, quindi Smart Citizen non può correggerli alla fonte; può solo correggere il *testo* che genera e applica. Dove possibile, aggiriamo questi problemi a livello di dati o di generazione, così il risultato in gioco appare comunque corretto.

- **Dossier Jorrit — "Updated Power Usage Data" mostra il testo di Energy Anomaly** — CIG Issue Council [STARC-176797](https://issue-council.robertsspaceindustries.com/projects/STAR-CITIZEN/issues/STARC-176797). Il contratto `Hockrow_FacilityDelve_P2M4-Stanton4_Repeat` di CIG punta il proprio parametro `Description` a `@Hockrow_FacilityDelve_P2M1_Repeat_desc` invece che al proprio `P2M4_Repeat_desc`, quindi i giocatori vedono in gioco il testo di ambientazione di Energy Anomaly di P2M1 per una missione intitolata "Power Usage Data". Smart Citizen aggira questo problema in due passaggi, entrambi dichiarati in `patches/contracts/contractgenerator/mercenary_guild/hockrowagency/hockrowagency_facilitydelve.patch.json`:
  1. Una modifica XML di DataForge affinché il nostro generatore di miglioramenti assegni il pool di blueprint P2M4 corretto (Corbel Smolder, Geist Rogue/Whiteout) a `P2M4_Repeat_desc` invece di ricadere su quello di P2M1.
  2. Un espediente sulla stringa di localizzazione che aggiunge il contenuto completo di `P2M4_Repeat_desc` (il suo testo di ambientazione più il proprio pool di blueprint) in coda a `P2M1_Repeat_desc`, separato da un divisore etichettato. Poiché il gioco legge il puntatore bacato e cerca `P2M1_Repeat_desc` per entrambi i contratti, il contratto P2M4 ora mostra il contenuto previsto. I giocatori di P2M1 vedono il blocco P2M4 come un'appendice etichettata dopo la propria descrizione — più affollato, ma entrambi i contratti ora mostrano il pool di blueprint corretto e il testo di ambientazione corretto.

  Quando CIG correggerà STARC-176797, l'intero file di patch potrà essere eliminato e la rigenerazione successiva produrrà di nuovo descrizioni pulite e separate.

- **Missioni di rifornimento che mostrano nomi di ugelli corrotti** (es. "Nozzle Fuelgiver Grin Nozzlefast" invece di "Norfield") nella lista POTENTIAL BLUEPRINTS di una missione. Le ricompense in blueprint degli ugelli di rifornimento non rimandano a un nome di entità risolvibile nei dati di CIG come fanno gli altri oggetti fabbricabili, quindi il nostro generatore di miglioramenti ricadeva su una versione "de-slugificata" del nome di file interno invece del vero nome del prodotto. Corretto per tutte le 8 varianti note di ugelli di rifornimento (Marlin, Lindstrom, Bendix, Torrez, Ezra, Norfield, Harkin, RN-7s) tramite una correzione con nomi noti in `scripts/generate_enhancements_ini.py`; riesegui **Genera Miglioramenti** e **Applica al Gioco** per applicare la correzione alle missioni già viste.

## Guide

Le guide passo passo per Smart Citizen, scritte con Karolinger Guides, sono sulla [pagina delle guide di Smart Citizen]({KAROLINGER_GUIDES_URL}). Il logo **Karolinger Guides** in fondo alla finestra apre la stessa pagina, e l'ultimo passo del tour guidato porta al video tutorial.

## Feedback, bug e voto delle funzionalità

- **Segnala bug, condividi configurazioni personalizzate e vota le prossime funzionalità** nel canale Discord dedicato a Smart Citizen: [Osiris DevWorks Discord — #smart-citizen feedback & voting](https://discord.com/channels/1438175448420057323/1472394204347895890) (richiede prima l'iscrizione al server Discord di Osiris DevWorks — [invito](https://discord.gg/BNzRegKZ7k)). La priorità delle funzionalità è guidata dalle reazioni/voti in quel canale, quindi più richiesta ha una proposta, prima verrà realizzata.
- Quando segnali un bug, allega il log (scheda Log → **Esporta**) e indica la versione di Star Citizen che stai usando, così possiamo distinguere i problemi originali dai cambiamenti a monte.
