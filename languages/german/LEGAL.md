# Smart Citizen — Rechtliches & Compliance

Diese Seite sammelt jede rechtliche, lizenzrechtliche und datenschutzbezogene Offenlegung für Smart Citizen an einem Ort. Sollte hier etwas im Widerspruch zu den neben der ausführbaren Datei mitgelieferten Dateien `LICENSE` oder `NOTICE` stehen, sind diese Dateien maßgeblich.

## Star Citizen / Cloud Imperium — Anerkennung

Smart Citizen ist ein **inoffizielles Community-Werkzeug** für Star Citizen. Es wird nicht von Cloud Imperium Games (CIG) oder Roberts Space Industries (RSI) entwickelt, unterstützt, gesponsert oder ist in irgendeiner Weise mit ihnen verbunden. Smart Citizen fällt unter CIGs „Made by the Community“-Richtlinien für von Fans erstellte Inhalte und Werkzeuge.

**Star Citizen®**, **Roberts Space Industries®** und **Cloud Imperium®** sind eingetragene Marken der Cloud Imperium Rights LLC und der Cloud Imperium Rights Ltd. Alle Star-Citizen-Spieldaten, einschließlich des Inhalts von `Data.p4k`, Schiffs- und Komponentenmodelle, Gegenstandsnamen, Missionstext und Hintergrundgeschichte, sind geistiges Eigentum der Cloud Imperium Rights LLC.

Abgesehen von den Schiffsbildern, den Herstellerlogos und dem aUEC-Zeichen, die das Overlay zeigt (siehe *Gebündelte Drittanbieter-Software*), verbreitet Smart Citizen keine Inhalte von CIG oder RSI weiter. Die App liest Dateien aus **deiner eigenen lizenzierten Star-Citizen-Installation** auf deinem lokalen Rechner und schreibt benutzerdefinierte Strings zurück in dieselbe Installation. Kein CIG-eigener Inhalt verlässt deinen Computer über Smart Citizen.

## Smart-Citizen-Lizenz

Smart Citizen ist Open-Source-Software, lizenziert unter der **Apache-Lizenz, Version 2.0**. Eine Kopie der Lizenz erhältst du unter [apache.org/licenses/LICENSE-2.0](https://www.apache.org/licenses/LICENSE-2.0). Der vollständige Lizenztext liegt der `LICENSE`-Datei neben der ausführbaren Datei bei, und der Quellcode ist im [GitHub-Repository](https://github.com/Osiris-DevWorks/smart-citizen) verfügbar.

Sofern nicht durch geltendes Recht gefordert oder schriftlich vereinbart, wird die unter der Lizenz vertriebene Software **„WIE BESEHEN“ ohne jegliche ausdrückliche oder stillschweigende Gewährleistungen oder Bedingungen** bereitgestellt. Die genauen Berechtigungen und Einschränkungen findest du in der Lizenz.

## Gebündelte Drittanbieter-Software

Smart Citizen liefert die folgende Drittanbieter-Software in seinem Installationsprogramm mit. Der vollständige Zuschreibungstext für jede findet sich in der Datei `NOTICE` neben der ausführbaren Datei.

- **unp4k / unforge** — Mitgeliefert unter `assets/unp4k/` als `unp4k.exe` und `unforge.exe`. Osiris DevWorks liefert einen eigenen Fork ([odw-fast-unp4k](https://github.com/Osiris-DevWorks/odw-fast-unp4k)) des ursprünglichen Projekts [dolkensp/unp4k](https://github.com/dolkensp/unp4k) mit paralleler Extraktion und Leistungsverbesserungen. Wird verwendet, um `Data.p4k` zu entpacken und DataForge-Entitätsdateien in XML zu konvertieren. Lizenziert unter der **MIT-Lizenz**.
- **PyQt6** — Oberflächen-Framework von Riverbank Computing. Verwendet unter der **GNU General Public License v3 (GPL-3.0)** für nicht-kommerzielle Verbreitung; eine kommerzielle Lizenzierung ist ebenfalls von Riverbank erhältlich. Smart Citizen ist ein kostenloses, quelloffenes Community-Werkzeug und erfüllt die Bedingungen der GPL-3.0.
- **lxml** — XML-Parsing-Bibliothek von lxml.de. Verwendet unter der **BSD-3-Clause-Lizenz**.
- **grpcio** — gRPC-Bibliothek der gRPC Authors. Verwendet unter der **Apache License 2.0**, nur für den eigenen Telemetrie-Feed des Spiels, wenn du ihn einschaltest.
- **Schriften der Overlay-Designs**: Audiowide, Cinzel, Exo 2, Jura, Krona One, Michroma, Orbitron, Oswald, Rajdhani, Russo One und Teko, enthalten in `assets/fonts/makers/` für die Designs der Schiffshersteller. Jede steht unter der **SIL Open Font License 1.1**, mit ihrem Lizenztext daneben. Die Namen und Logos der Hersteller in diesen Designs sind Star-Citizen-Marken von Cloud Imperium Rights LLC und werden hier als Fan-Inhalt genutzt.
- **segno** — QR-Code-Bibliothek von Lars Heuer. Verwendet unter der **BSD-3-Clause-Lizenz**, nur um den QR-Code der Tablet-Ansicht im Overlay-Tab zu zeichnen.
- **PyAV** und **FFmpeg** (mit x264) — Videobibliotheken vom PyAV-Projekt und den Entwicklern von FFmpeg und x264. PyAV wird unter der **BSD-3-Clause-Lizenz** genutzt, FFmpeg und x264 unter der **GNU General Public License v2 oder später**, nur um die Bildschirm-Clips von Citizen Guard zu schreiben.
- **Schiffsansichten von oben**: die Bilder jedes Schiffs von oben, die der Schiff-Tab des Overlays in seiner Schildanzeige zeichnet, mitgeliefert unter `assets/ship_tops/`. Schiffsrenders mit freundlicher Genehmigung von [Starjump Fleetviewer](https://hangar.link/fleet/canvas), über Battlestations von Osiris DevWorks. Die Schiffe sind Star-Citizen-Inhalte der Cloud Imperium Rights LLC, hier als Fan-Inhalte verwendet.
- **aUEC-Zeichen**: das Zeichen des Spiels für seine Währung, zu sehen im Tab Einnahmen des Overlays. Es ist Star-Citizen-Inhalt der Cloud Imperium Rights LLC, hier als Fan-Inhalt verwendet.
- **Safe-Citizen-Stimmen**: die gesprochenen Warnungen unter `assets/sounds/safe_citizen/`, vorab erzeugt mit dem Sprachsynthese-Modell Kokoro von hexgrad (Stimmen UK weiblich, UK männlich und US weiblich), verwendet unter der **Apache License 2.0**, und dem Sprachsynthese-Modell Supertonic von Supertone (Stimme US männlich), verwendet unter der **OpenRAIL-M-Lizenz**. Smart Citizen spielt die Aufnahmen ab und liefert keines der Modelle mit.

Die Python-Standardbibliothek und andere von PyInstaller mitgelieferte Laufzeitabhängigkeiten unterliegen ihren eigenen Lizenzen; siehe die Python Software Foundation License unter [docs.python.org/3/license.html](https://docs.python.org/3/license.html).

## Datenschutz & Datenverarbeitung

Smart Citizen ist eine **lokale Desktop-Anwendung**. Sie überträgt deine Bearbeitungen, deine `user.ini`, deine `base.ini`, deine Anpassungen oder andere Inhalte von deinem Computer nicht an einen von Osiris DevWorks oder Dritten betriebenen Server.

### Was auf deinem Computer bleibt

Alles. Deine Lokalisierungsbearbeitungen, Sicherungen, Anwendungseinstellungen und der DataForge-Cache leben ausschließlich auf deiner lokalen Festplatte:

- **Einstellungen** — Windows-Registry unter `HKEY_CURRENT_USER\Software\Osiris DevWorks\Smart Citizen` bei der Standardinstallation, oder `config.json` neben der ausführbaren Datei beim portablen Build.
- **Benutzerbearbeitungen + Sicherungen** — standardmäßig `Dokumente\Smart Citizen\{Kanal}\` (konfigurierbar im Konfiguration-Tab; der portable Build verwendet stattdessen `<exe-Verzeichnis>\data\`).
- **DataForge-XML-Cache** — `%LOCALAPPDATA%\Smart Citizen\{Kanal}\cache\dataforge\`.
- **Absturzprotokolle + manuelle Protokollexporte** — `Dokumente\Smart Citizen\logs\` (oder das portable Äquivalent), nur geschrieben, wenn die App abstürzt oder du im Protokoll-Tab auf *Exportieren* klickst.
- **Smart Sync** — nur, wenn du es einschaltest. Smart Citizen schreibt deine besessenen Blaupausen, Textänderungen und Einstellungen in den Ordner, den du im Konfiguration-Tab wählst, und liest dort die Dateien deiner anderen PCs. Ist dieser Ordner ein Cloud-Ordner (OneDrive, Dropbox, Google Drive), kopiert dieser Dienst die Dateien; Smart Citizen selbst sendet nichts.

### Was über das Netzwerk läuft

Smart Citizen stellt ausgehende Netzwerkanfragen nur in acht Fällen:

- **Update-Prüfung** — Eine kleine, nicht authentifizierte Anfrage an `api.github.com/repos/Osiris-DevWorks/smart-citizen/releases/latest` etwa alle 6 Stunden, um die installierte Version mit dem neuesten GitHub-Release zu vergleichen. Liefert nur Release-Metadaten (Tag-Name, Release-URL); es wird kein Smart-Citizen-Zustand gesendet.
- **Sprach-Downloads** — Wenn du zu einer nicht-englischen Sprache wechselst, lädt Smart Citizen die von der Community übersetzte `global.ini` dieser Sprache von der konfigurierten URL herunter (standardmäßig das GitHub-Repository [Dymerz/StarCitizen-Localization](https://github.com/Dymerz/StarCitizen-Localization) für einige Sprachen, andere Sprachen verwenden ihre eigene konfigurierte Quelle — siehe `languages/sources.json`). Der Download wird lokal zwischengespeichert; nichts von deinem Rechner wird gesendet.
- **Benutzerdefinierte Remote-Quellen** — Wenn du im Konfiguration-Tab eine Datenquelle konfiguriert hast, die auf eine `http(s)://`-URL verweist, ruft Smart Citizen diese URL beim Aktualisieren von Quelldateien ab. Standardmäßig gilt dies nur für die GitHub-Raw-URL-Form der `global`-Quelle; die Standardkonfiguration liest seit v1.0 stattdessen `base.ini` aus deiner lokalen Data.p4k-Extraktion.
- **Shopliste der SCO-Gegenstandssuche** — Solange das Overlay mit eingeschalteter Gegenstandssuche läuft, lädt Smart Citizen die Liste der Shops und Gegenstandspreise von der [UEX](https://uexcorp.space)-API (`api.uexcorp.uk`), höchstens alle 12 Stunden. Es sind zwei einfache Anfragen, die nur den Namen und die Version der App mitsenden; nichts von deinem Rechner wird gesendet. Die Liste wird lokal zwischengespeichert. Schalte die Gegenstandssuche im Overlay-Tab aus, um das zu beenden.
- **Preise im SCO-Rohstoff-Tab** — Solange das Overlay mit eingeschaltetem Rohstoff-Bereich läuft, lädt Smart Citizen Rohstoffpreise, Handelsterminals und Frachtgrößen der Schiffe von der [UEX](https://uexcorp.space)-API (`api.uexcorp.uk`), höchstens einmal pro Stunde oder wenn du Aktualisieren drückst. Sobald du angibst, wo du bist, oder nach Nähe sortierst, fragt es UEX auch nach der Entfernung zwischen Paaren von Handelsterminals, eine kleine Anfrage pro Paar, und behält diese 30 Tage. Die Anfragen senden nur Namen und Version der App und die Terminalnummern; dein Guthaben, Schiff und Standort bleiben auf deinem Rechner. Alles wird lokal zwischengespeichert. Schalte den Rohstoff-Bereich im Overlay-Tab aus, um das zu beenden.
- **SCO-Timer für die Executive Hangars** — Solange das Overlay mit eingeschaltetem Info-Bereich läuft, liest Smart Citizen die Einstellungen des Hangar-Timers von [exec.xyxyll.com](https://exec.xyxyll.com) (Xyxylls Executive-Hangar-Timer, MIT-Lizenz), höchstens einmal alle 6 Stunden. Es ist eine einfache Anfrage, die nur den Namen und die Version der App mitschickt; nichts von deinem Rechner wird gesendet. Die Einstellungen werden lokal zwischengespeichert, und die Weltuhr darüber nutzt nur die Uhr deines PCs. Schalte den Info-Bereich im Overlay-Tab aus, um es zu beenden.
- **Battlestations-Kontoverknüpfung** — Nur wenn du im Overlay-Tab auf **Konto verknüpfen** klickst. Dein Browser öffnet Battlestations (`battlestations.osiris-devworks.com`, von Osiris DevWorks), wo du dich mit Discord anmeldest und auf Erlauben klickst; Smart Citizen sieht deine Discord-Anmeldung nie. Danach behält es einen Verknüpfungsschlüssel, verschlüsselt mit deinem Windows-Konto und nie in einer Einstellungssicherung oder in Smart Sync. Solange verknüpft, fragt der Resolver `api-battlestations.osiris-devworks.com` nach der Ausrüstung, die du für das angezeigte Bergbauschiff gespeichert hast, einmal pro Schiff und Sitzung; die Anfrage enthält nur den Schlüssel und den Schiffsnamen. **Trennen** im Overlay-Tab oder Verknüpfte Apps auf der Website entfernt den Schlüssel.
- **Ausrüstung im Schiff-Tab** — Nur während das Overlay läuft und sein Schiff-Tab und die Spieltelemetrie an sind. Wenn du ein Schiff in einer Sitzung zum ersten Mal fliegst, fragt Smart Citizen `api-battlestations.osiris-devworks.com` nach der Ausrüstung dieses Schiffs: deiner gespeicherten, wenn dein Konto verknüpft ist, sonst der Serienausstattung. Die Anfrage enthält nur den Namen des Schiffs, bei verknüpftem Konto dazu den Verknüpfungsschlüssel. Schalte den Schiff-Tab aus, um das zu beenden.

### Das Smart-Citizen-Overlay

Das Overlay ist aus, bis du es startest. Während es läuft, bleibt alles, was es liest, auf deinem Computer:

- **Bildschirm** — es nimmt einen kleinen Bereich um die Anzeige des Bergbau-Scanners auf, um die Signalzahl zu lesen. **Automatisch erkennen** im Fenster „Bereich festlegen“ sucht die Zahl auf dem ganzen Bildschirm. Die Aufnahmen werden im Speicher gelesen und nicht gespeichert.
- **Game.log** — es liest das Log von Star Citizen, um Baupläne zu finden, die du erhältst, und für den Tab Einnahmen die Missionen, die du annimmst und abschließt, was du kaufst und verkaufst, und die Schiffe, die du beanspruchst.
- **Windows** — es fragt Windows, welches Fenster im Vordergrund ist und ob der Mauszeiger sichtbar ist, damit die Schublade deine Klicks beim Zielen zum Spiel durchlässt. Es fragt auch, auf welchem Bildschirm das Spiel ist. Das fragt auch der Overlay-Tab, solange du ihn geöffnet hast, und **Autostart** mit Star Citizen, um zu sehen, wann das Spiel startet und beendet wird.
- **Fenstermodus** — der Overlay-Tab liest den in deinem Spielprofil gespeicherten Fenstermodus, um dich zu warnen, wenn das Spiel nicht auf Randlos (Borderless) eingestellt ist.
- **Tastenkürzel der Schublade** — nur wenn du eins festlegst. Während Star Citizen im Vordergrund ist, fragt es Windows, ob die Taste des Kürzels gedrückt ist, und die Tasten Strg, Alt, Umschalt und Win nur dann, wenn sie es ist. Es fragt nach keiner anderen Taste und empfängt nie, was du tippst.

Es liest nie den Speicher des Spiels, hängt sich nie ins Spiel ein und schleust nichts ein. Es sendet dem Spiel nichts, solange du nicht **Spielsteuerung aktivieren** einschaltest (siehe unten).

**Spieltelemetrie aktivieren** im Overlay-Tab ist aus, bis du es einschaltest. Solange es an ist, fügt Smart Citizen der `user.cfg` von Star Citizen in jedem installierten Kanal drei Zeilen hinzu (Ausschalten nimmt sie wieder heraus), und während das Overlay läuft, liest es den Telemetrie-Feed, den das Spiel selbst auf diesem PC anbietet (127.0.0.1, Port 2942), um die Tabs Schiff, Spieler, Info und Einnahmen der Schublade und die Tabs der Tablet-Ansicht zu füllen. Für sich allein liest es diesen Feed nur und sendet dem Spiel nie einen Befehl. Nichts, was es liest, verlässt deinen Computer, außer dem, was die **Tablet-Ansicht** in deinem eigenen Netzwerk zeigt. In Star Citizen 5.0 liest es bei jeder Verbindung auch die Passphrase des Feeds aus deinem Spielprofil und schickt sie nur an das Spiel auf diesem PC. Eine im Overlay-Tab eingefügte Passphrase bleibt in den Einstellungen von Smart Citizen auf diesem PC und wird nie exportiert oder synchronisiert.

**Einnahmen** im Overlay-Tab ist aus, bis du es einschaltest. Während einer Sitzung merkt es sich jedes Mal, wenn deine aUEC steigen oder sinken, was du kaufst, verkaufst und beanspruchst und, wenn **Abgeschlossene Missionen erfassen** eingeschaltet ist, die Missionen, die du abschließt. Nur die letzte Sitzung wird behalten, in den Einstellungen von Smart Citizen auf diesem PC. Sie wird nie exportiert oder synchronisiert, und eine neue Sitzung ersetzt sie.

**Notizen** im Overlay-Tab ist aus, bis du es einschaltest. Was du dort schreibst, und wann du einen Timer gestartet hast, wird in den Einstellungen von Smart Citizen auf diesem PC behalten und kommt in eine Einstellungssicherung. Es wird nie synchronisiert. Solange die Tablet-Ansicht an ist, kann jedes Gerät in deinem Heimnetzwerk, das ihre Seite öffnet, deine Notizen lesen und ändern.

**Safe Citizen** bittet das Spiel nur dann um etwas, wenn du auf einem Tablet auf einen Knopf tippst: Quantum verlassen bittet den Telemetrie-Feed des Spiels um die spieleigene Aktion `v_toggle_qdrive_engagement` und Energie aus um `v_power_set_off`, einmal pro Tippen. Nichts wird jemals wegen dessen gesendet, was die Telemetrie oder der Bildschirm zeigt, und es sendet keine Tasten und keine andere Eingabe. Solange Safe Citizen an ist, liest es den Telemetrie-Feed (wenn Spieltelemetrie aktivieren an ist) auch bei gestopptem Overlay. Um deine eigenen Tasten zu zeigen, liest es die in deinem Spielprofil gespeicherte Tastenbelegung (`actionmaps.xml`). Um eine Interdiktion zu erkennen, nimmt es etwa einmal pro Sekunde, während du fliegst, den Rahmen auf, den du auf deinem Bildschirm festgelegt hast, und liest ihn mit der Texterkennung von Windows auf deinem PC. Die Bilder werden weder gespeichert noch gesendet.

**Citizen Guard** ist aus, bis du es einschaltest. Solange es an ist, fragt es Windows alle paar Sekunden, welche Programme mit dem Telemetrie-Port des Spiels (127.0.0.1:2942) verbunden sind, samt Datei und Signierer, und es liest `user.cfg` und dein Spielprofil für die Telemetrie-Einstellungen. Mit der Tastenprüfung fragt es Windows, ob die Tasten und Joystick-Knöpfe gedrückt sind, die du für Abschalten, Schleudersitz und Selbstzerstörung belegt hast, und keine andere Taste. Mit „Clip speichern“ hält es die letzten Sekunden des Spielbildschirms im Speicher. Vorfälle, Clips und die Programme, denen du vertraust, bleiben auf diesem PC, in `Documents\Smart Citizen\incidents` und den Einstellungen von Smart Citizen; nichts wird irgendwohin gesendet, und du entscheidest, was du einem CIG-Support-Ticket anhängst. Es ändert `user.cfg` nur, wenn du Beheben oder Ausschalten drückst, und schließt ein Programm nur, wenn du Programm schließen drückst.

**Spielsteuerung aktivieren** im Overlay-Tab ist aus, bis du es einschaltest, und braucht außerdem **Game Telemetry Actions**, das du in den Optionen des Spiels selbst einschaltest. Solange es an ist, kannst du Schiffs-, Bergbau-, Bergungs- und First-Person-Steuerung über das Overlay nutzen, etwa Fahrwerk, Türen, Energie, Flughilfen, Feuereinstellungen, Landeanfragen, Andocken und den Start eines Quantensprungs. Smart Citizen sendet nur dann etwas, wenn du ein Bedienelement benutzt, nie von selbst, und nur über den Feed, den das Spiel auf diesem PC anbietet. Es sendet keine Tastendrücke und keine Mauseingaben, und es kann weder Waffen abfeuern noch den Schleudersitz oder die Selbstzerstörung auslösen.

**Tablet-Ansicht** im Overlay-Tab ist aus, bis du sie einschaltest. Solange sie an ist und das Overlay läuft, stellt Smart Citizen die Tabs der Schublade als Webseite von diesem PC bereit (Port 8765 oder der nächste freie), nur für Tablets, Handys und andere PCs in deinem lokalen Netzwerk. Jeder in diesem Netzwerk kann die Seite öffnen, sehen, was die Schublade zeigt (bei eingeschalteter Spieltelemetrie auch dein Guthaben und deinen Ort), und sie wie die Schublade nutzen. Nichts geht ins Internet. Die Seite kann die Spielsteuerung nicht benutzen, solange du nicht auch **Spielsteuerung in der Tablet-Ansicht aktivieren** einschaltest, das aus ist, bis du es einschaltest. Solange es an ist, kann jeder in diesem Netzwerk sie benutzen.

### Was Smart Citizen **nicht** tut

- Keine Telemetrie, Analyse oder Nutzungsberichte jeglicher Art.
- Keine personenbezogenen Daten werden erfasst, gespeichert oder übertragen.
- Keine Hintergrund-Daten-Uploads.
- Keine automatische Absturzmeldung an einen Remote-Server — Absturzprotokolle werden **nur lokal** unter `Dokumente\Smart Citizen\logs\` geschrieben. Wenn du eines für einen Fehlerbericht teilen möchtest, kopierst und fügst du die Datei selbst ein.
- Keine Konten, keine Anmeldung, keine Remote-Identität.

Solltest du ein Verhalten entdecken, das im Widerspruch zum Obigen steht, melde bitte einen Fehler unter [github.com/Osiris-DevWorks/smart-citizen/issues](https://github.com/Osiris-DevWorks/smart-citizen/issues).

## KI-Nutzungserklärung

Teile des Quellcodes von Smart Citizen wurden mit Unterstützung von **Claude**, Anthropics KI-Programmierassistent, geschrieben. Generierter Code wird **von einem menschlichen Maintainer geprüft und freigegeben, bevor er zusammengeführt wird** — die KI committet nicht direkt und wird wie jeder andere Code-Beitrag behandelt: gelesen, getestet und nur nach seinen Verdiensten akzeptiert.

Im Einzelnen:

- KI-Unterstützung beschleunigt die Entwicklung von Generatoren, Klassifikatoren, Refactorings und Tests; mit KI-Hilfe erstellte Commits tragen einen `Co-Authored-By: Claude`-Vermerk in ihrer Commit-Nachricht, sodass die Historie überprüfbar ist.
- Alle Star-Citizen-Spieldaten-Parsing-Logik, Missionsklassifikation und String-Verarbeitungsregeln werden von den menschlichen Maintainern entworfen und gegen echte DataForge-Cache-Beispiele validiert.
- Einige der Oberflächen- und Dokumentationsübersetzungen von Smart Citizen sind KI-generierte Platzhalter, bis menschliche Übersetzungen eintreffen. Sie werden pro Sprache und pro String in `languages/TRANSLATIONS.md` verfolgt und ersetzt, sobald menschliche Übersetzungen eintreffen. Vorhandene menschliche Übersetzungen werden niemals von der KI verändert.
- **Die Anwendung selbst enthält keine KI- oder Machine-Learning-Funktionen.** Smart Citizen bündelt kein Modell, ruft zur Laufzeit keinen KI-Dienst auf und überträgt deine Bearbeitungen oder Star-Citizen-Spieldaten nicht an einen KI-Anbieter.
- Die Sprachzeilen von Safe Citizen wurden vor der Veröffentlichung mit Sprachsynthese-Modellen erzeugt (siehe die Danksagungen oben). Die App spielt diese Aufnahmen ab; sie führt kein Modell aus.

## Rechtliche Anliegen melden

Wenn du glaubst, dass Smart Citizen ein Urheberrecht, eine Marke oder ein anderes Recht verletzt, das du besitzt — oder wenn du eine Frage dazu hast, wie die App mit deinen Daten umgeht — eröffne ein Issue oder kontaktiere die Maintainer über den [Osiris DevWorks Discord](https://discord.gg/BNzRegKZ7k).
