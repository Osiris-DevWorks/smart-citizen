# Smart Citizen — Note legali e conformità

Questa pagina raccoglie in un unico posto tutte le informazioni legali, di licenza e di gestione dei dati relative a Smart Citizen. Se qualcosa qui contraddice i file `LICENSE` o `NOTICE` distribuiti insieme all'eseguibile, tali file fanno fede.

## Riconoscimento Star Citizen / Cloud Imperium

Smart Citizen è uno **strumento comunitario non ufficiale** per Star Citizen. Non è sviluppato, approvato, sponsorizzato né in alcun modo affiliato a Cloud Imperium Games (CIG) o Roberts Space Industries (RSI). Smart Citizen rientra nelle linee guida "Made by the Community" di CIG per i contenuti e gli strumenti creati dai fan.

**Star Citizen®**, **Roberts Space Industries®** e **Cloud Imperium®** sono marchi registrati di Cloud Imperium Rights LLC e Cloud Imperium Rights Ltd. Tutti i dati di gioco di Star Citizen, inclusi i contenuti di `Data.p4k`, i modelli di navi e componenti, i nomi degli oggetti, i testi delle missioni e il lore, sono proprietà intellettuale di Cloud Imperium Rights LLC.

A parte le immagini delle navi, i loghi dei costruttori e il simbolo dell'aUEC che l'overlay mostra (vedi *Software di terze parti incluso*), Smart Citizen non ridistribuisce alcun contenuto di CIG o RSI. L'applicazione legge i file dalla **tua installazione di Star Citizen regolarmente licenziata** sulla tua macchina locale e riscrive le stringhe personalizzate dall'utente su quella stessa installazione. Nessun contenuto di proprietà di CIG lascia il tuo computer tramite Smart Citizen.

## Licenza di Smart Citizen

Smart Citizen è un software open source concesso in licenza secondo i termini della **Apache License, Version 2.0**. Puoi ottenerne una copia su [apache.org/licenses/LICENSE-2.0](https://www.apache.org/licenses/LICENSE-2.0). Il testo completo della licenza è distribuito nel file `LICENSE` accanto all'eseguibile, e il codice sorgente è disponibile presso il [repository GitHub](https://github.com/Osiris-DevWorks/smart-citizen).

Salvo quanto richiesto dalla legge applicabile o concordato per iscritto, il software distribuito sotto questa Licenza è fornito **"COSÌ COM'È", senza garanzie o condizioni di alcun tipo**, espresse o implicite. Per il testo specifico che regola i permessi e le limitazioni, consulta la Licenza.

## Software di terze parti incluso

Smart Citizen distribuisce nel proprio installer i seguenti software di terze parti. Il testo completo di attribuzione per ciascuno si trova nel file `NOTICE` accanto all'eseguibile.

- **unp4k / unforge** — Incluso in `assets/unp4k/` come `unp4k.exe` e `unforge.exe`. Osiris DevWorks distribuisce un proprio fork ([odw-fast-unp4k](https://github.com/Osiris-DevWorks/odw-fast-unp4k)) del progetto originale [dolkensp/unp4k](https://github.com/dolkensp/unp4k), con estrazione parallela e miglioramenti delle prestazioni. Utilizzato per estrarre `Data.p4k` e convertire in XML i file delle entità DataForge. Concesso in licenza secondo i termini della **MIT License**.
- **PyQt6** — Framework per l'interfaccia grafica, di Riverbank Computing. Utilizzato secondo i termini della **GNU General Public License v3 (GPL-3.0)** per la distribuzione non commerciale; una licenza commerciale è disponibile anche presso Riverbank. Smart Citizen è uno strumento comunitario gratuito e open source e soddisfa i requisiti della GPL-3.0.
- **lxml** — Libreria per il parsing XML, di lxml.de. Utilizzata secondo i termini della **licenza BSD-3-Clause**.
- **grpcio** — Libreria gRPC, dei gRPC Authors. Utilizzata secondo i termini della **licenza Apache 2.0**, solo per il flusso di telemetria del gioco quando lo attivi.
- **Caratteri dei temi dell'overlay**: Audiowide, Cinzel, Exo 2, Jura, Krona One, Michroma, Orbitron, Oswald, Rajdhani, Russo One e Teko, inclusi in `assets/fonts/makers/` per i temi dei costruttori di navi. Ognuno è sotto **SIL Open Font License 1.1**, con il testo della licenza accanto. I nomi e i loghi dei costruttori mostrati da questi temi sono marchi di Star Citizen di Cloud Imperium Rights LLC, usati qui come contenuto dei fan.
- **segno** — Libreria per codici QR, di Lars Heuer. Utilizzata secondo i termini della **licenza BSD 3-Clause**, solo per disegnare il codice QR della vista tablet nella scheda Overlay.
- **PyAV** e **FFmpeg** (con x264) — librerie video, del progetto PyAV e degli sviluppatori di FFmpeg e x264. PyAV è usato sotto **licenza BSD 3-Clause**, FFmpeg e x264 sotto la **GNU General Public License v2 o successiva**, solo per scrivere le clip dello schermo di Citizen Guard.
- **Viste dall'alto delle navi**: le immagini di ogni nave vista dall'alto che la scheda Nave dell'overlay disegna dentro l'indicatore degli scudi, incluse in `assets/ship_tops/`. Render delle navi per gentile concessione di [Starjump Fleetviewer](https://hangar.link/fleet/canvas), tramite Battlestations di Osiris DevWorks. Le navi sono contenuti di Star Citizen di Cloud Imperium Rights LLC, usati qui come contenuti dei fan.
- **Simbolo dell'aUEC**: il simbolo del gioco stesso per la sua valuta, mostrato nella scheda Guadagni dell'overlay. È contenuto di Star Citizen di Cloud Imperium Rights LLC, usato qui come contenuto dei fan.
- **Voci di Safe Citizen**: gli avvisi parlati inclusi in `assets/sounds/safe_citizen/`, creati in anticipo con il modello di sintesi vocale Kokoro di hexgrad (voci Donna UK, Uomo UK e Donna US), utilizzato secondo la **licenza Apache 2.0**, e il modello di sintesi vocale Supertonic di Supertone (voce Uomo US), utilizzato secondo la **licenza OpenRAIL-M**. Smart Citizen riproduce le registrazioni e non include nessuno dei due modelli.

La libreria standard di Python e le altre dipendenze di runtime incluse tramite PyInstaller sono soggette alle rispettive licenze; vedi la Python Software Foundation License su [docs.python.org/3/license.html](https://docs.python.org/3/license.html).

## Privacy e gestione dei dati

Smart Citizen è un'**applicazione desktop locale**. Non trasmette le tue modifiche, il tuo `user.ini`, il tuo `base.ini`, le tue personalizzazioni, né alcun altro contenuto del tuo computer a nessun server gestito da Osiris DevWorks o da terze parti.

### Cosa rimane sul tuo computer

Tutto. Le tue modifiche di localizzazione, i backup, le impostazioni dell'applicazione e la cache DataForge risiedono esclusivamente sul tuo disco locale:

- **Impostazioni** — Registro di Windows sotto `HKEY_CURRENT_USER\Software\Osiris DevWorks\Smart Citizen` nell'installazione predefinita, oppure `config.json` accanto all'eseguibile nella build portatile.
- **Modifiche utente + backup** — `Documents\Smart Citizen\{channel}\` per impostazione predefinita (configurabile nella scheda Config; la build portatile usa invece `<exe-dir>\data\`).
- **Cache XML DataForge** — `%LOCALAPPDATA%\Smart Citizen\{channel}\cache\dataforge\`.
- **Dump di arresto anomalo + esportazioni manuali del log** — `Documents\Smart Citizen\logs\` (o equivalente portatile), scritti solo quando l'applicazione si arresta in modo anomalo o quando fai clic su *Export* nella scheda Log.
- **Smart Sync** — solo se lo attivi. Smart Citizen scrive i tuoi progetti posseduti, le modifiche ai testi e le impostazioni nella cartella scelta nella scheda Config, e vi legge i file degli altri tuoi PC. Se quella cartella è una cartella cloud (OneDrive, Dropbox, Google Drive), è quel servizio a copiare i file; Smart Citizen di per sé non invia nulla.

### Cosa viene trasmesso in rete

Smart Citizen effettua richieste di rete in uscita solo in otto circostanze:

- **Controllo aggiornamenti** — Una piccola richiesta non autenticata a `api.github.com/repos/Osiris-DevWorks/smart-citizen/releases/latest` circa ogni 6 ore, per confrontare la versione installata con l'ultima release su GitHub. Restituisce solo metadati della release (nome del tag, URL della release); non viene inviato alcuno stato di Smart Citizen.
- **Download delle lingue** — Quando passi a una lingua diversa dall'inglese, Smart Citizen scarica il `global.ini` tradotto dalla comunità per quella lingua dall'URL configurato (per impostazione predefinita il repository GitHub [Dymerz/StarCitizen-Localization](https://github.com/Dymerz/StarCitizen-Localization)). Il download viene memorizzato in cache localmente; nulla dalla tua macchina viene inviato.
- **Fonti remote configurate dall'utente** — Se hai configurato una fonte dati che punta a un URL `http(s)://` nella scheda Config, Smart Citizen recupera quell'URL durante l'aggiornamento dei file di origine. Di base questo riguarda solo la forma URL GitHub-raw della fonte `global`; la configurazione standard a partire dalla v1.0 legge invece `base.ini` dalla tua estrazione locale di Data.p4k.
- **Elenco negozi di Cerca oggetti SCO** — Mentre l'overlay è attivo con la sezione Cerca oggetti accesa, Smart Citizen scarica l'elenco dei negozi e dei prezzi dall'API di [UEX](https://uexcorp.space) (`api.uexcorp.uk`), al massimo ogni 12 ore. Sono due semplici richieste che inviano solo il nome e la versione dell'app; nulla del tuo computer viene inviato. L'elenco viene salvato in locale. Disattiva Cerca oggetti nella scheda Overlay per fermarlo.
- **Prezzi della scheda Merci dello SCO** — Mentre l'overlay è attivo con la sezione Merci accesa, Smart Citizen scarica prezzi delle merci, terminali commerciali e capacità di stiva delle navi dall'API di [UEX](https://uexcorp.space) (`api.uexcorp.uk`), al massimo una volta all'ora o quando premi Aggiorna. Quando indichi dove sei o ordini per vicinanza, chiede a UEX anche la distanza tra coppie di terminali, una piccola richiesta per coppia, e la conserva per 30 giorni. Le richieste portano solo nome e versione dell'app e i numeri dei terminali; saldo, nave e posizione restano sul tuo computer. Tutto è salvato in cache localmente. Spegni la sezione Merci nella scheda Overlay per fermarlo.
- **Timer degli Hangar esecutivi dello SCO** — Mentre l'overlay è attivo con la sezione Info accesa, Smart Citizen legge le impostazioni del timer degli hangar da [exec.xyxyll.com](https://exec.xyxyll.com) (il timer degli Hangar esecutivi di Xyxyll, licenza MIT), al massimo una volta ogni 6 ore. È una semplice richiesta che porta solo il nome e la versione dell'app; nulla del tuo computer viene inviato. Le impostazioni sono salvate in locale e l'orologio mondiale sopra usa solo l'orologio del tuo PC. Spegni la sezione Info nella scheda Overlay per fermarlo.
- **Collegamento dell'account Battlestations** — Solo se fai clic su **Collega account** nella scheda Overlay. Il browser apre Battlestations (`battlestations.osiris-devworks.com`, di Osiris DevWorks), dove accedi con Discord e premi Consenti; Smart Citizen non vede mai le tue credenziali Discord. Poi conserva una chiave di collegamento, cifrata con il tuo account Windows e mai inclusa in un backup delle impostazioni o in Smart Sync. Finché sei collegato, il Resolver chiede a `api-battlestations.osiris-devworks.com` l'equipaggiamento salvato per la nave da estrazione mostrata, una volta per nave in ogni sessione; la richiesta contiene solo la chiave e il nome della nave. **Scollega** nella scheda Overlay, o App collegate sul sito, rimuove la chiave.
- **Equipaggiamento della scheda Nave** — Solo mentre l'overlay è in funzione con la scheda Nave e la telemetria del gioco attive. La prima volta che piloti una nave in una sessione, Smart Citizen chiede a `api-battlestations.osiris-devworks.com` l'equipaggiamento di quella nave: quello che hai salvato se l'account è collegato, altrimenti quello di serie. La richiesta contiene solo il nome della nave, più la chiave di collegamento se l'account è collegato. Disattiva la scheda Nave per fermarlo.

### L'overlay di Smart Citizen

L'overlay resta spento finché non lo avvii. Mentre è attivo, tutto ciò che legge rimane sul tuo computer:

- **Schermo** — cattura una piccola area intorno al display dello scanner minerario per leggere il numero del segnale. **Rileva automaticamente**, nella finestra «Imposta area», cerca il numero su tutto lo schermo. Le catture vengono lette in memoria e non salvate.
- **Game.log** — legge il log di Star Citizen per trovare i blueprint che ricevi e, per la scheda Guadagni, le missioni che accetti e completi, quello che compri e vendi e le navi che reclami.
- **Windows** — chiede a Windows quale finestra è in primo piano e se il puntatore del mouse è visibile, così il cassetto lascia passare i tuoi clic al gioco mentre miri. Chiede anche su quale schermo si trova il gioco. Lo chiede anche la scheda Overlay mentre la tieni aperta, e così fa **Avvio automatico** con Star Citizen, per vedere quando il gioco si avvia e si chiude.
- **Modalità finestra** — la scheda Overlay legge la modalità finestra salvata nel tuo profilo di gioco, per avvisarti se il gioco non è impostato su Senza bordi (Borderless).
- **Scorciatoia del cassetto** — solo se ne imposti una. Mentre Star Citizen è in primo piano, chiede a Windows se il tasto della scorciatoia è premuto, e i tasti Ctrl, Alt, Maiusc e Win solo quando lo è. Non chiede di nessun altro tasto e non riceve mai ciò che digiti.

Non legge mai la memoria del gioco e non si aggancia né si inietta mai nel gioco. Non invia nulla al gioco a meno che tu non attivi **Attiva i comandi di gioco** (vedi sotto).

**Attiva la telemetria del gioco** nella scheda Overlay resta spento finché non lo attivi. Quando è attivo, Smart Citizen aggiunge tre righe al `user.cfg` di Star Citizen in ogni canale installato (disattivarlo le toglie) e, mentre l'overlay è in esecuzione, legge il flusso di telemetria che il gioco stesso offre su questo PC (127.0.0.1, porta 2942) per riempire le schede Nave, Giocatore, Info e Guadagni del cassetto e le schede della vista tablet. Da sola, questa opzione legge soltanto quel flusso e non invia mai comandi al gioco. Nulla di ciò che legge lascia il tuo computer, a parte ciò che **Vista tablet** mostra sulla tua rete. In Star Citizen 5.0 legge anche la passphrase del flusso dal tuo profilo di gioco a ogni connessione e la invia solo al gioco su questo PC. Una passphrase incollata nella scheda Overlay resta nelle impostazioni di Smart Citizen su questo PC e non viene mai esportata né sincronizzata.

**Guadagni** nella scheda Overlay resta spento finché non lo attivi. Durante una sessione annota ogni volta che i tuoi aUEC aumentano o diminuiscono, quello che compri, vendi e reclami e, con **Registra le missioni completate** attivo, le missioni che completi. Viene conservata solo l'ultima sessione, nelle impostazioni di Smart Citizen su questo PC. Non viene mai esportata né sincronizzata, e avviare una nuova sessione la sostituisce.

**Note** nella scheda Overlay resta spento finché non lo attivi. Quello che scrivi lì, e quando hai avviato un timer, viene conservato nelle impostazioni di Smart Citizen su questo PC e finisce in un backup delle impostazioni. Non viene mai sincronizzato. Mentre la vista tablet è attiva, qualsiasi dispositivo della tua rete domestica che apre la sua pagina può leggere e modificare le tue note.

**Safe Citizen** chiede qualcosa al gioco solo quando tocchi un pulsante su un tablet: Esci dal quantum chiede al flusso di telemetria del gioco l'azione del gioco stesso `v_toggle_qdrive_engagement` e Spegni l'energia `v_power_set_off`, una volta per ogni tocco. Non viene mai inviato nulla per ciò che mostrano la telemetria o lo schermo, e non invia tasti né altri input. Finché Safe Citizen è attivo, legge il flusso di telemetria (quando Attiva la telemetria del gioco è attivo) anche con l'overlay fermo. Per mostrare i tuoi tasti, legge le assegnazioni dei tasti salvate nel tuo profilo di gioco (`actionmaps.xml`). Per accorgersi di un'interdizione, cattura circa una volta al secondo, mentre voli, il riquadro che hai posizionato sullo schermo e lo legge con il lettore di testo di Windows, sul tuo PC. Le immagini non vengono conservate né inviate.

**Citizen Guard** è disattivato finché non lo attivi. Mentre è attivo chiede a Windows ogni pochi secondi quali programmi sono collegati alla porta di telemetria del gioco (127.0.0.1:2942), con file e firmatario di ciascuno, e legge `user.cfg` e il profilo di gioco per le impostazioni di telemetria. Con il controllo tasti chiede a Windows se sono premuti i tasti e i pulsanti del joystick assegnati a spegnimento, espulsione e autodistruzione, e nessun altro tasto. Con Salva clip tiene in memoria gli ultimi secondi dello schermo del gioco. Incidenti, clip e programmi di fiducia restano su questo PC, in `Documents\Smart Citizen\incidents` e nelle impostazioni di Smart Citizen; niente viene inviato da nessuna parte, e scegli tu cosa allegare a un ticket del supporto CIG. Modifica `user.cfg` solo quando premi Correggi o Disattiva, e chiude un programma solo quando premi Chiudi programma.

**Attiva i comandi di gioco** nella scheda Overlay resta spento finché non lo attivi, e richiede anche che **Game Telemetry Actions** sia attivo nelle opzioni del gioco stesso. Quando è attivo, puoi usare i comandi della nave, di estrazione, di recupero e in prima persona dall'overlay, come carrello, porte, energia, assistenze di volo, impostazioni di fuoco, richieste di atterraggio, attracco e avvio di un salto quantico. Smart Citizen invia un comando solo quando lo usi, mai di sua iniziativa, e soltanto attraverso il flusso che il gioco offre su questo PC. Non invia pressioni di tasti né input del mouse, e non può sparare, espellerti o avviare l'autodistruzione.

**Vista tablet** nella scheda Overlay resta disattivata finché non la attivi. Quando è attiva e l'overlay è in esecuzione, Smart Citizen offre le schede del cassetto come pagina web da questo PC (porta 8765, o la successiva libera) solo a tablet, telefoni e altri PC della tua rete locale. Chiunque su quella rete può aprire la pagina, vedere ciò che mostra il cassetto (anche il portafoglio e la posizione, quando la telemetria del gioco è attiva) e usarla come nel cassetto. Niente va su Internet. La pagina non può usare i comandi di gioco a meno che tu non attivi anche **Attiva i comandi di gioco nella vista tablet**, spento finché non lo attivi. Quando è attivo, chiunque su quella rete può usarli.

### Cosa Smart Citizen **non** fa

- Nessuna telemetria, analisi o segnalazione di utilizzo di alcun tipo.
- Nessuna informazione personalmente identificabile raccolta, memorizzata o trasmessa.
- Nessun caricamento di dati in background.
- Nessuna segnalazione automatica degli arresti anomali a un server remoto — i dump di arresto anomalo vengono scritti **solo localmente** in `Documents\Smart Citizen\logs\`. Se desideri condividerne uno per una segnalazione di bug, sei tu a copiare e incollare il file.
- Nessun account, nessun login, nessuna identità remota.

Se riscontri un comportamento in contrasto con quanto sopra, ti preghiamo di segnalare un bug su [github.com/Osiris-DevWorks/smart-citizen/issues](https://github.com/Osiris-DevWorks/smart-citizen/issues).

## Dichiarazione sull'uso dell'IA

Alcune parti del codice sorgente di Smart Citizen sono state scritte con l'assistenza di **Claude**, l'assistente IA per la programmazione di Anthropic. Il codice generato viene **revisionato e approvato da un maintainer umano prima del merge** — l'IA non esegue commit direttamente ed è trattata come qualsiasi altro contributo di codice: letto, testato e accettato solo in base ai suoi meriti.

Nello specifico:

- L'assistenza dell'IA accelera lo sviluppo di generatori, classificatori, refactoring e test; i commit realizzati con l'aiuto dell'IA riportano un trailer `Co-Authored-By: Claude` nel messaggio di commit, in modo che la cronologia sia verificabile.
- Tutta la logica di analisi dei dati di gioco di Star Citizen, la classificazione delle missioni e le regole di gestione delle stringhe sono progettate dai maintainer umani e validate su campioni reali della cache DataForge.
- Alcune traduzioni dell'interfaccia e della documentazione di Smart Citizen sono generate dall'IA come sostituti temporanei, in attesa dell'arrivo di traduzioni umane. Sono tracciate, per lingua e per stringa, in `languages/TRANSLATIONS.md`, e vengono sostituite man mano che arrivano le traduzioni umane. Le traduzioni umane già esistenti non vengono mai modificate dall'IA.
- **L'applicazione in sé non contiene alcuna funzionalità di IA o apprendimento automatico.** Smart Citizen non include alcun modello, non richiama alcun servizio di IA in fase di esecuzione, e non trasmette le tue modifiche né i dati di gioco di Star Citizen a un fornitore di IA.
- Le frasi vocali di Safe Citizen sono state create con modelli di sintesi vocale prima del rilascio (vedi i riconoscimenti sopra). L'app riproduce quelle registrazioni; non esegue alcun modello.

## Segnalazione di questioni legali

Se ritieni che Smart Citizen violi un diritto d'autore, un marchio o un altro diritto di cui sei titolare — oppure se hai una domanda su come l'applicazione gestisce i tuoi dati — apri una issue o contatta i maintainer tramite il [Discord di Osiris DevWorks](https://discord.gg/BNzRegKZ7k).
