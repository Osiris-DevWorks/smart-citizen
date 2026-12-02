# Smart Citizen — Schnellstartanleitung

## Erste Einrichtung

Beim Start lädt Smart Citizen alle Anpassungen aus deiner vorherigen Sitzung neu und prüft deine Star-Citizen-Installation — der Installer trägt diesen Pfad bereits vor, aber du kannst ihn im **Konfiguration**-Tab ändern. Alle Standard-Lokalisierungs- und DataForge-Daten stammen **direkt aus deiner installierten `Data.p4k`** (keine Downloads, keine Community-Spiegelserver), daher ist eine einmalige Extraktion nach der Installation oder nach jedem Spiel-Patch erforderlich.

## Einfacher & erweiterter Modus

Smart Citizen öffnet sich in einem von zwei Modi, und du kannst jederzeit wechseln.

- Der **einfache Modus** ist ein Drei-Knopf-Bildschirm: ein Knopf, **Erweiterungen anwenden**, führt die gesamte Kette mit deinen aktuellen Einstellungen aus (extrahieren, erstellen, anwenden, wobei zuerst eine Sicherung deiner Spieldatei erstellt wird); **Overlay starten** startet oder beendet das Smart Citizen Overlay, genau wie der Knopf **Overlay** in der Werkzeugleiste des erweiterten Modus; der letzte wechselt zum **erweiterten Modus**. Das ist der schnelle Weg, wenn du nur die Erweiterungen angewendet haben möchtest und keine Strings von Hand bearbeiten musst.
- Der **erweiterte Modus** ist die vollständige App: die String-Tabelle, Filter, der Erweiterungen-Tab, der Konfiguration-Tab und alles andere in dieser Anleitung.

Wähle deinen Standard bei der Installation, oder wechsle innerhalb der App zwischen ihnen. Der einfache Modus verwendet die Einstellungen, die du zuletzt im erweiterten Modus gespeichert hast.

## 1. Basis-Lokalisierung aus Data.p4k extrahieren

Öffne den **Konfiguration**-Tab und klicke auf **Aus Data.p4k extrahieren**. Dies entpackt die Standard-`global.ini` sowie die vom Erweiterungsgenerator verwendeten DataForge-Entitäts-XMLs — Schiffe, Komponenten, Waffen, Missionen, Baupläne usw.

Nach Abschluss der Extraktion wird die extrahierte `base.ini` automatisch in die Tabelle geladen — zusammengeführt mit allen Erweiterungsdateien und deinen gespeicherten `user.ini`-Überschreibungen.

Um weiterzuarbeiten, während sie läuft, drücke **Esc** oder schließe das Fortschrittsfenster und wähle **Im Hintergrund ausführen**: Der Fortschritt wandert in die Statusleiste, und die Einstellungen, von denen der Vorgang abhängt (Spiel-, Daten- und Cache-Ordner, Kanal, Sprache, Erweiterungsauswahl), bleiben gesperrt, bis er fertig ist. **Stoppen** bricht den Lauf stattdessen ab; du kannst ihn später erneut starten. Das Generieren der Erweiterungen bietet dieselbe Wahl.

## 2. Lokalisierungs-Strings bearbeiten

- Doppelklicke eine beliebige Zelle in **Benutzerdefinierter Wert**, um Text zu bearbeiten.
- **Standardwert** — Originaltext aus der von `Data.p4k` extrahierten `base.ini`.
- **Aktueller Wert** — der effektive Wert vor deiner Überschreibung (Basis + alle importierten INI-Schichten).
- **Benutzerdefinierter Wert** — deine persönliche Bearbeitung. Wird bei jeder Änderung automatisch gespeichert und in `<Datenordner>\<Kanal>\user.ini` persistiert (der Datenordner ist standardmäßig `Dokumente\Smart Citizen`, und jeder Star-Citizen-Kanal — LIVE, PTU, EPTU, HOTFIX, TECH-PREVIEW — hat seine eigenen isolierten Überschreibungen).
- Die Spalte **Status** kennzeichnet jede Zeile danach, woher ihr aktueller Wert stammt:
  - **Geändert** — du hast den benutzerdefinierten Wert explizit bearbeitet.
  - **Erweitert** — automatisch von der Erweiterungspipeline erzeugt (Statistik-Overlays, Bauplan-Tags usw.).
  - **Unverändert** — Standardtext aus `base.ini`.
  - **Neu** — der Schlüssel existiert nur in deinen Überschreibungen oder in der Erweiterungspipeline, nicht in der Standard-`base.ini`.
- **Ändere die Breite jeder Spalte**, indem du den Trenner zwischen zwei Spaltenköpfen ziehst, oder doppelklicke auf einen Trenner, damit sich die Spalte an ihren breitesten sichtbaren Inhalt anpasst. Deine Breiten bleiben über Neustarts hinweg erhalten. Solange du nichts selbst anpasst, passt Smart Citizen die Spalten automatisch an dein Fenster an, damit eine frische Installation immer sinnvoll auf ihrem eigenen Bildschirm öffnet. Um dieses automatische Layout zurückzubekommen, nutze **Fensterproportionen zurücksetzen** (siehe unten).

## 3. Vorschaubereich

Der **Vorschaubereich** oben rechts zeigt den gerenderten Text der aktuell ausgewählten Zeile. Die Loc-String-Tokens des Spiels werden in gestyltes HTML übersetzt, sodass du ungefähr siehst, wie dein String im Spiel aussehen wird:

- `\n` → Zeilenumbruch
- `<EM3>...</EM3>` → unterstrichene Abschnittsüberschrift
- `<EM4>...</EM4>` → fette blaue Inline-Hervorhebung (typischerweise Statistikwerte)
- `~mission(Name)` → grau dargestellter `[Name]`-Platzhalter (das Spiel setzt zur Laufzeit den tatsächlichen Wert ein)

Der Bereich bleibt über alle Tabs hinweg sichtbar und spiegelt die zuletzt im **String-Editor** ausgewählte Zeile — nützlich, um zu prüfen, wie eine lange Missionsbeschreibung oder ein Journaleintrag formatiert wird, bevor du sie anwendest.

## 4. Kategorien

Verwende den **Kategorie**-Filter, um dich auf einen Bereich zu konzentrieren:

- **Schiffe** — Schiffsnamen und -beschreibungen (`vehicle_Name*`, `vehicle_Desc*`, plus Wikelo/Collector-Mods).
- **Schiffsgegenstände** — Schilde, Kraftwerke, Kühler, Quantenantriebe, Sprungantriebe, Schiffswaffen, Raketen, Bomben, Geschütztürme.
- **Missionen** — Missionsbriefings, Vertragstext, Belohnungsbeschreibungen.
- **Ausrüstung** — FPS-Waffen, Rüstung, Helme, Anzüge, Optiken.
- **Rohstoffe** — Handelswaren und Herstellungsmaterialien.
- **Journal** — In-Game-Journal-/Galactapedia-artige Einträge.
- **Sonstiges** — Alles andere.

## 5. Suchen & Filtern

- Verwende das **Suchfeld**, um Strings nach Schlüssel oder Textinhalt zu finden.
- Kombiniere mit Filtern für **Kategorie** und **Status** (Geändert / Erweitert / Unverändert / Neu).
- Aktiviere **Unveränderte ausblenden**, um dich nur auf deine eigenen Bearbeitungen zu konzentrieren.
- Die **Spaltenfilterfelder** unter jeder Überschrift grenzen die Tabelle weiter ein.
- Klicke auf eine Spaltenüberschrift, um nach dieser Spalte zu sortieren. Klicke auf die Überschrift **★**, um Favoriten nach oben zu sortieren.

## 6. Schiffsfavoriten

- Klicke auf die Spalte **★** einer beliebigen Schiffszeile, um sie als Favorit zu markieren. Nur die Namenszeile eines Schiffs kann favorisiert werden; die Beschreibungszeile desselben Schiffs hat im Spiel kein entsprechendes Verhalten, daher bleiben dort die Spalten für Stern und Sortierreihenfolge leer.
- Favorisierte Schiffe erhalten ein konfigurierbares Präfix vor ihrem Namen, wodurch sie in der In-Game-Schiffsliste ganz oben einsortiert werden.
- Ändere das Präfix-Zeichen im **Erweiterungen**-Tab (Standard: `*`).
- Aktiviere **Nur Schiffs-/Fahrzeugnamen** in der Suchen-&-Filtern-Zeile, um die Tabelle auf Schiffs- und Fahrzeugnamenszeilen einzugrenzen und Schiffsbeschreibungen sowie alle anderen Kategorien auszublenden; in Kombination mit **Nur Favoriten** siehst du genau die Zeilen, die du favorisieren kannst.

## 7. Änderungen auf das Spiel anwenden

Klicke auf **Erweiterungen anwenden**, um deine Bearbeitungen in die Spielinstallation zu schreiben. Eine Sicherung der aktuellen `global.ini` mit Zeitstempel wird in `<Datenordner>\<Kanal>\backups\` erstellt, bevor irgendetwas überschrieben wird.

Die Farbe des Knopfs zeigt dir, wo du stehst: **Rot** bedeutet, dass sich seit deinem letzten Anwenden etwas geändert hat (eine Bearbeitung, eine Neuerstellung, ein Sprach- oder Kanalwechsel) und das Spiel es noch nicht hat; **Grün** bedeutet, dass das Spiel bereits mit dem geladenen Stand übereinstimmt, und der Knopf bleibt deaktiviert, da nichts zu wiederholen ist. Dieselbe Rot/Grün-Konvention gilt für **Erweiterungen erstellen** und **Tag-Änderungen speichern** im Erweiterungen-Tab. Wenn du die App schließt, während der Anwenden-Knopf noch rot ist, fragt Smart Citizen, ob jetzt angewendet werden soll oder ohne Anwenden beendet werden soll, damit nicht angewendete Arbeit nicht stillschweigend verloren geht. Auch das Wiederherstellen einer Sicherung oder das Leeren der Lokalisierung färbt den Knopf rot, aber beim anschließenden Schließen fragt Smart Citizen nicht nach: Diese Änderung hast du selbst gewählt, und der rote Knopf ist die Erinnerung.

Smart Citizen stempelt außerdem ein kleines Wasserzeichen in die Launcher-Versionszeichenfolge (`Frontend_PU_Version`) und hängt `\nLocalizations Enhanced with Smart Citizen v{VERSION}` in einer eigenen Zeile an. So kannst du im Spiel bestätigen, dass dein Loc-Pack aktiv ist — schau dir das Versionslabel im Star-Citizen-Hauptmenü an. Der Stempel wird bei jedem Anwenden neu geschrieben, sodass er sich über Versionen hinweg nicht anhäuft.

Beim Anwenden bekommt außerdem die Spielen-Schaltfläche im Hauptmenü (`Frontend_play_star_citizen`) eine zweite Zeile, `Run Smart Citizen after every patch`, und beide Zeilen werden zentriert. Ein Spiel-Patch lässt die angewendete `global.ini` an ihrem Platz, aber die Schlüssel, die der Patch hinzugefügt hat, erscheinen als rohe `@key`-Namen, bis du Smart Citizen startest und erneut anwendest. So steht die Erinnerung schon beim ersten Spielstart nach einem Patch im Menü. Wie der Stempel wird sie bei jedem Anwenden neu geschrieben, und sie bleibt in jeder Sprache englisch.

## 8. Eine Sicherung wiederherstellen

Öffne das Menü **Mehr** in der Symbolleiste und wähle **Sicherung wiederherstellen**, um zu einer früheren Version zurückzukehren. Smart Citizen bewahrt bis zu **5 automatische Sicherungen** auf — die älteste wird entfernt, sobald eine neue erstellt wird.

## 9. Lokalisierung leeren

Öffne das Menü **Mehr** und wähle **Lokalisierung leeren**, um die benutzerdefinierte `global.ini` aus dem Spielverzeichnis zu löschen und das Spiel auf seinen ursprünglichen (Original-) Text zurückzusetzen. Deine gespeicherten Überschreibungen in `<Datenordner>\<Kanal>\user.ini` bleiben unberührt und können jederzeit erneut angewendet werden.

## 10. INI importieren

Verwende **INI importieren** im **Konfiguration**-Tab (auch über das Menü **Mehr** in der Symbolleiste verfügbar), um eine vorhandene INI-Datei in deine Überschreibungen einzufügen. Ein Konfliktlösungsdialog lässt dich pro Schlüssel entscheiden, ob du den **aktuellen behalten**, den **importierten verwenden**, **anhängen**, **voranstellen** oder einen **benutzerdefinierten** Wert angeben möchtest.

Der Import überspringt jeden Wert, der leer oder gleich dem Originaltext ist. So fügt der Import einer komplett exportierten `global.ini` nur die Texte hinzu, die du wirklich geändert hast, und erweiterte Texte werden nach einem Spielpatch weiter aktualisiert.

Um viele Texte auf einmal zu bearbeiten (zum Beispiel, um sie in Excel oder Google Sheets zu übersetzen), öffne das Menü **Mehr** und wähle **CSV exportieren…**. Es speichert die Zeilen, die die Tabelle gerade zeigt, also wähle zuerst mit Filtern und Suche einen Stapel aus. Fülle die Spalte **Custom Value** aus, speichere die Datei als CSV und wähle dann **Mehr → CSV importieren…**. Nur die Spalten Key und Custom Value werden gelesen, und es gilt dieselbe Regel. Importierte Zeilen erscheinen als geändert und kommen beim nächsten Anwenden ins Spiel.

## 11. Lokalisierungspaket exportieren

Öffne das Menü **Mehr** und wähle **INI exportieren…**, um die aktuell angewendete `global.ini` in ein einzelnes Zip zu verpacken — `SmartCitizen-LocPack-{channel}-{YYYYMMDD}.zip` —, das jeder andere in seinen Ordner `StarCitizen\<Kanal>\data\Localization\english\` legen kann, um dasselbe Loc-Pack ohne Installation von Smart Citizen zu nutzen. Nützlich, um Voreinstellungen mit Freunden oder deiner Organisation zu teilen.

## 12. user.ini zurücksetzen

Verwende **user.ini zurücksetzen** im **Konfiguration**-Tab, um alle deine persönlichen Bearbeitungen für den aktiven Kanal zu löschen. Eine Bestätigungsabfrage stellt sicher, dass es kein Fehlklick ist, und eine automatische Sicherung der aktuellen `user.ini` wird zuerst in `<Datenordner>\<Kanal>\backups\` angelegt — ein Zurücksetzen ist also wiederherstellbar, falls du es dir anders überlegst.

## 13. Einstellungen exportieren / importieren

Verwende **Einstellungen exportieren…** und **Einstellungen importieren…** im **Konfiguration**-Tab, um dein gesamtes Smart-Citizen-Setup zwischen PCs zu übertragen oder es vor einer Neuinstallation zu sichern. Der Export bündelt deine App-Einstellungen und die `user.ini`-Überschreibungen jedes Kanals in ein einziges kleines Zip, einschließlich deines Star-Citizen-Installationspfads; maschinenspezifische Pfade, die auf einem anderen PC keinen Sinn ergeben würden (dein Datenordner, der Cache-Speicherort, die Fenstergeometrie, die Spaltenbreiten des String-Editors), bleiben außen vor. Die Sicherung erfasst jede Einstellung, auch die, die du auf ihrem Standardwert belassen hast. Beim Wiederherstellen ist dein Setup daher exakt wie zuvor: Eine Einstellung, die du *nach* der Sicherung geändert hast, kehrt zu ihrem Standardwert zurück, statt den neueren Wert zu behalten. Der Import legt diese Sicherung über deine aktuellen Einstellungen und ersetzt die `user.ini` für die enthaltenen Kanäle; deine aktuellen `user.ini`-Dateien werden zuvor über **user.ini wiederherstellen** als Momentaufnahme gesichert, sodass ein Import umkehrbar ist. Dein Star-Citizen-Pfad wird nur übernommen, wenn er auf dem Ziel-PC noch existiert; andernfalls erkennt Smart Citizen ihn stattdessen automatisch. Nach einem Import startet Smart Citizen neu, um die neuen Einstellungen zu laden, und bietet dann an, deine Erweiterungen neu zu erstellen und anzuwenden.

## 14. Nach Spiel-Updates

Wenn Star Citizen aktualisiert wird, bleiben deine Bearbeitungen in `<Datenordner>\<Kanal>\user.ini` erhalten. Führe **Aus Data.p4k extrahieren** erneut aus, um frische Standard-Strings aus dem gepatchten Spiel zu holen — die Tabelle lädt automatisch neu, und deine Anpassungen werden erneut darauf angewendet.

## 15. Sprachen wechseln

Wähle eine Sprache aus dem Dropdown-Menü **Sprache** im **Konfiguration**-Tab (neben Kanal). Der Wechsel ändert sowohl die Oberfläche der App als auch die Spieltexte in der Tabelle:

- **Englisch** (der Standard) verwendet die aus deiner eigenen `Data.p4k` extrahierten Standard-Strings.
- **Andere Sprachen** laden die von der Community übersetzte `global.ini` dieser Sprache herunter und legen sie über die englische Basis, sodass jeder String, den die Übersetzung nicht abdeckt, auf Englisch zurückfällt, statt zu fehlen. Der Download wird pro Sprache zwischengespeichert; ein späterer Wechsel zurück nutzt den Cache erneut.
- **Erweiterungen folgen deiner Sprache.** Die Werte-Bezeichnungen, Missionsdetails und Journalzeilen, die Smart Citizen hinzufügt, erscheinen in der gewählten Sprache. Gegenstandsnamen stammen aus der Übersetzung selbst, und Tags wie `[BP]` sowie die Abschnittsüberschriften der Missionen bleiben, wie sie sind.
- **Die Übersetzung bleibt aktuell.** Bei jedem Start prüft Smart Citizen, ob es eine neuere Version der Community-Übersetzung gibt, und lädt neu, falls ja. So erreicht dich eine Korrektur nach einem Spiel-Patch, ohne dass du die Sprache wechseln musst.
- **Sprachdatei zuordnen** (Konfiguration-Tab) lässt dich eine Sprache auf eine andere `global.ini` verweisen — eine URL (zum Beispiel dein eigener Fork einer Community-Übersetzung) oder, über **Durchsuchen…**, eine Datei, die du bereits auf der Festplatte hast. Eine URL wird heruntergeladen und zwischengespeichert, eine lokale Datei wird hineinkopiert. In beiden Fällen gewinnt sie gegenüber dem mitgelieferten Standard. Für eine Sprache, deren Community-Übersetzung nicht weiterverbreitet werden darf (z. B. Koreanisch), ist die Zuordnung einer lokalen Datei die einzige Möglichkeit — installiere zuerst den eigenen Patch dieser Community, **kopiere dessen `global.ini` an einen Ort außerhalb deiner Star-Citizen-Installation** (würdest du die Kopie zuordnen, die Smart Citizen dort bereits anwendet, würde die eigene zusammengeführte Ausgabe als nächste „Quelle“ zurückgespeist und jede Erweiterung verdoppelt), und wähle diese Kopie dann über „Durchsuchen“ aus.
- **Russisch und Koreanisch teilen sich einen Sprachplatz im Spiel.** Das Spiel hat keinen russischen Platz, und seine koreanische Schrift ist die einzige, die Kyrillisch darstellt, daher wird Russisch als koreanische Sprache des Spiels angewendet. Wendest du eine an, ersetzt sie die Datei der anderen im Spiel, und im Spiel erscheint nur die zuletzt angewendete.
- Einige Oberflächentexte werden erst nach einem Neustart der App aktualisiert. Die Tabellen-Strings laden sofort neu.

Anwenden schreibt in den passenden Sprachordner deiner Spielinstallation und legt `g_language` in `user.cfg` fest, damit das Spiel die richtige Datei lädt.

Möchtest du beim Übersetzen helfen? Der Übersetzungsstatus pro Sprache wird in `languages/TRANSLATIONS.md` im Repository verfolgt, und wir liefern viel lieber deine Worte als die einer Maschine aus. Melde dich im Discord.

## 16. App-Updates

Smart Citizen prüft bei jedem Start auf eine neue Version. Wenn eine verfügbar ist, erscheinen die Release-Notizen in einem scrollbaren Fenster mit zwei Optionen:

- **Jetzt aktualisieren** lädt das neue Installationsprogramm herunter, Windows fragt um Erlaubnis, und Smart Citizen schließt sich, aktualisiert und öffnet sich in der neuen Version neu. Deine Bearbeitungen, Sicherungen und Einstellungen bleiben unberührt.
- **Später** belässt dich auf der aktuellen Version; du wirst beim nächsten Start erneut gefragt.

Du kannst auch jederzeit manuell mit **Nach Updates suchen** im Konfiguration-Tab prüfen. Portable Builds zeigen stattdessen einen Knopf **Release-Seite öffnen**, da es kein Installationsprogramm zum Ausführen gibt: lade das neue Zip herunter und entpacke es über den alten Ordner.

## Erweiterungen-Tab

- Statistik-Overlays umschalten, die numerische Werte an Beschreibungen anhängen — SCM-Geschwindigkeit, Schild-HP, DPS, Frachtkapazität, Bergbaulaser-Strahlwerte (Fracture / Extraction), Werte für Handsalvage-Werkzeuge, Bauplan-Pools, Missions-XP und mehr. Missions-XP nennt außerdem die Ruf-Spur, die sie speist (z. B. `750 XP (Fracht)`), Battaglias Scan-/Bergbauverträge tragen ein `[RS ####]`-Tag mit der Basis-Ressourcensignatur des Zielerzes, und das Bergbau-Kompendium-Journal listet die Basis-RS jedes Erzes neben seinen Abbauorten auf.
- **Medizinische Verbrauchsgüter** — fügt eine verständliche Wirkungszeile zu den Basis-CureLife-Pens (MedPen, OxyPen, AdrenaPen und Verwandte) hinzu, sodass die Beschreibung erzählt, was der Pen tatsächlich bewirkt, statt nur seine Hintergrundgeschichte.
- **Werte oberhalb der Beschreibung anzeigen** — kippt den Statistikblock so, dass er oben statt unten in einer Beschreibung sitzt, sodass die Zahlen das Erste sind, was du im Spiel liest.
- **Ressourcensignaturen (RS) neben Erznamen anzeigen**: hängt die Basis-Ressourcensignatur jedes abbaubaren Erzes an dessen eigenen Anzeigenamen an (z. B. „Aluminium (RS 4285)“), sodass sie überall erscheint, wo das Spiel diesen Namen anzeigt, einschließlich des Missions-Trackers. Unabhängig von der Zeile Ressourcensignaturen unter den Missionsdetail-Feldern weiter unten.
- Jede Erweiterungskategorie unabhängig aktivieren oder deaktivieren.
- Das Präfix-Zeichen für Schiffsfavoriten konfigurieren.
- **Bauplan-Besitz** wurde in einen eigenen Tab **Bauplan-Tracker** verschoben; siehe den nächsten Abschnitt.
- **Tag-Generator** — passe die eingeklammerten Tags an, die bei Komponenten-, Raketen-, Schiffswaffen-, Rüstungs- und Rohstoffnamen platziert werden. Elemente mit ▲/▼ neu anordnen, einzelne Elemente ausschalten, Abkürzungslänge ändern (`M` / `MIL` / `Military`), Trennzeichen (keines, Bindestrich, Leerzeichen usw.) und Klammern (eckig, rund, keine usw.) wählen, und festlegen, ob das Tag vor oder nach dem Namen erscheint. Komponenten haben außerdem ein optionales **Typ**-Element (Schild, Kühler, Kraftwerk usw.) — standardmäßig deaktiviert. Rohstoffe haben die Elemente **Bezeichnung**, **Verwendung** (zeigt, wofür die Herstellungsmaterialien eines Rohstoffs verwendet werden) und **Sammlung**, alle standardmäßig deaktiviert; aktiviere die gewünschten im Tag-Generator. **Armor** hat ein einziges Element **Weight**, ebenfalls standardmäßig deaktiviert: Es kennzeichnet FPS-Rüstungen, Helme und Rucksäcke mit ihrer Gewichtsklasse (`L` Light, `M` Medium, `H` Heavy, `S` Super Heavy, `U` Utility für die Umgebungsanzüge im Stil von Novikov und Pembroke) und Kleidung mit `C`, abgeleitet aus den Spieldaten. Mit **Zuordnung bearbeiten…** kannst du jeden dieser Buchstaben ändern. Die Tags an Rüstungsnamen werden mit den Erweiterungen der Kategorie **Ausrüstung** geschrieben, daher muss Ausrüstung dafür aktiviert sein. Ist **Komponenten und Rüstungen in Missionsbeschreibungen kennzeichnen** aktiviert, erscheint dasselbe Tag auch bei Rüstungen in den Listen POTENTIAL BLUEPRINTS der Missionsbeschreibungen. Diese stammen aus den Erweiterungen der Kategorie **Missionen** und zeigen es daher auch bei ausgeschalteter Ausrüstung. Der Armor-Tab hat keine Klammern „Keine“ (nur Leerzeichen): Ohne Klammern könnte der Bauplan-Tracker ein einwortiges Rüstungs-Tag nicht seinem Gegenstand zuordnen, deshalb ist diese Option bei Rüstungen nicht verfügbar. Klicke auf **Tag-Änderungen speichern**, um zu speichern und neu zu erstellen. (**Erweiterungen erstellen** speichert ebenfalls zuerst alle ausstehenden Tag-Bearbeitungen, sodass eine ungespeicherte Änderung nicht bei einer Neuerstellung verloren gehen kann.)
- **Missionstitel** (Tag-Generator-Tab) — leite Frachtmissionstitel mit ihrer Route ein. Wähle Platzierung (Voranstellen, Anhängen oder Titel ersetzen), den Routenpfeil (`>`, `->`, `to`, oder die formkodierenden `->-`/`->=`/`=>-`/`=>=`, die Eins-zu-Viele-Endpunkte je Seite anzeigen), das Titeltrennzeichen und wie viel des Orts angezeigt wird (standardmäßig vollständige Adresse; der Kurzname kann bei seltenen Missionen nicht angezeigt werden), mit Live-Vorschau. Eine Frachtfahrt liest sich wie `Area18 > Lorville - <Originaltitel>`, sodass du den Auftrag auf einen Blick in der Vertragsliste erkennst, und Frachtfahrten mit mehreren Stopps listen ihre Ablieferungsorte auf (`Area18 > Lorville, New Babbage`). Zwei unabhängige Umschalter kürzen den Originaltitel: **Originaltitel kürzen** wendet ausgewählte Phrasenkürzungen an (z. B. „Opportunity for Independent Cargo Hauler“ → „Intro“, „Local Shipment Route“ → „Route“, plus Behandlung der Ling-Familie und Rangpräfixe), und **Frachtgrößen kürzen** kürzt Frachtgrößen ab („Extra Small“ → „XS“). Einzelne Kontrollkästchen bieten feinere Kontrolle — „Fracht“ oder „Haul“ ganz entfernen, „Rang“ weglassen oder „Direkt“-Fahrten zur Betonung unterstreichen — damit Route und Tags auch bei langen Titeln passen. Die Kontrollkästchen unter **Allgemeine Tags** auf derselben Seite blenden die Nur-Titel-Tags ein oder aus: die Ruf-Belohnung, das Bauplan-Tag, `[ACE]`, das Battaglia-`[RS ####]`-Tag und den Namen der Ruf-Spur. Das Bauplan-Tag lautet `[BP]`, wenn jede Version einer Mission einen Bauplan auszahlt, und `[BP?]`, wenn es keine sichere Sache ist (nur manche Versionen tragen einen, oder die Spieldaten kennzeichnen die Auszahlung als Zufallswurf). **BP komplett** ersetzt es durch `[BP Complete]`, sobald du jeden Bauplan besitzt, den die Mission auflistet, nach deiner Besessen-Liste im Bauplan-Tracker-Tab. Es folgt dieser Liste, wenn du sie änderst, ohne neue Generierung, braucht aber zuerst eine Generierung mit dieser Version und die in Missionsbeschreibungen gezeigten POTENTIAL-BLUEPRINTS-Listen.
- **Missionsbezeichnungen** — passe die in Missionserweiterungsblöcken verwendeten Abschnittsüberschriften an (MISSIONSDETAILS, MÖGLICHE BAUPLÄNE, GEGENSTANDSBELOHNUNGEN, BAUPLÄNE-DATEN), die auf Missionen ohne bestimmten Rufrang angezeigte XP-Bezeichnung (Standard „Ruf“) und das für Überschriften verwendete Hervorhebungs-Tag (EM3 = unterstrichen, EM4 = farbig).
- **Missionsdetail-Felder** — jede Zeile des MISSIONSDETAILS-Blocks einzeln ein- oder ausblenden (Missionstyp, Schwierigkeit, Feindkräfte, Ruf, Baupläne, Ass-Pilot und Ressourcensignaturen), sodass deine Missionsbeschreibungen nur die Daten enthalten, die dich interessieren. **Ressourcensignaturen** fügt Recco-Battaglia-Scan-/Bergbauverträgen eine Aufschlüsselung hinzu, die die vollständige RS-Wertprogression jedes Zielerzes auflistet, getrennt vom `[RS ####]`-Tag im Missionstitel und der Erznamen-Anmerkung weiter oben. **Feindkräfte** listet die Schiffe jeder feindlichen Gruppe mit ihrem Spielnamen auf (verbündete Gruppen ebenso), gelesen aus den Spawn-Tags des Spiels; passt kein echtes Schiff, beschreiben die Tags es, z. B. Very Easy Ninetails-Schiff, und Gegner zu Fuß behalten ihre Anzahl. „2x aus A, B oder C“ heißt zwei Schiffe aus dieser Liste; wählt das Spiel zwischen mehreren Möglichkeiten, steht jede in einer eigenen Zeile, und zwei oder mehr Wellen werden nummeriert. Unterscheiden sich die Aufträge einer Beschreibung, bekommt jede Variante eine eigene Überschrift, benannt nach ihrem Sternensystem oder, wo die Systeme gleich sind, nach ihrer Kampfstufe. Pyros Auftragsregionen heißen Pyro Region A bis D, und eine Mission, deren Text eine davon nennt, bekommt nach ihrer Geschichte einen Regionen-Block mit den Planeten und Stationen jeder Region. Eine Gruppe, die nur mit einer gewissen Chance erscheint, zeigt sie, etwa (10% Chance), und eine ohne jede Chance fehlt. Die Schiffsnamen brauchen den Tag-Baum, den eine DataForge-Extraktion speichert: Extrahiere DataForge nach dem Update einmal, wenn du gefragt wirst. **Abklingzeit** zeigt, wann du die Mission wieder annehmen kannst, mit der Abbruch-Abklingzeit, wenn sie abweicht und länger als eine Minute ist. Die Auswahl **Schiffe pro Typ** neben **Feindkräfte** legt fest, wie viele Schiffe jeder Typ unter Schiffstypen auflistet: standardmäßig 8, von 4 bis 128 oder **Alle**; ein Typ mit mehr nennt seine größten und kleinsten, mit der Zahl der übrigen dazwischen.
- Klicke auf **Erweiterungen erstellen**, um DataForge-Daten aus `Data.p4k` zu extrahieren und die Erweiterungs-INI-Dateien neu zu erstellen. Deklarative Patches unter `patches/` werden bei jeder Neuerstellung idempotent erneut angewendet, sodass bekannte CIG-Datenfehler behoben bleiben, ohne auf einen Spiel-Patch warten zu müssen.

## Bauplan-Tracker-Tab

Verfolge, welche Herstellungs-Baupläne du bereits besitzt, und sieh es im Spiel widergespiegelt: besessene Gegenstände erhalten ein blaues `[Owned]`-Tag in den MÖGLICHE-BAUPLÄNE-Listen von Missionen, sodass dir eine Vertragsauflistung auf einen Blick sagt, was du noch aufspüren musst.

- **Zwei Listen, ein Verschiebemechanismus.** Verfügbare Baupläne links, deine besessenen rechts. Wähle Gegenstände aus und verschiebe sie mit den Pfeilknöpfen. Die Besessen-Liste bleibt über Neustarts hinweg erhalten.
- **Dinge schnell finden.** Ein Suchfeld grenzt beide Listen ein, und die Filter **Mission / Typ / Klasse / Größe / Grad** grenzen die verfügbare Liste danach ein, wo ein Bauplan fällt und um welche Art von Gegenstand es sich handelt (Rüstung, Munition, FPS-Waffe, Schiffsgegenstand usw.).
- **Fahre mit der Maus über einen Bauplan**, um Typ, Klasse, Größe und Grad zu sehen, dazu jede Mission, in der er fallen kann, eine pro Zeile.
- **Protokolle nach besessenen Bauplänen durchsuchen** füllt die Besessen-Liste automatisch: es liest deine Star-Citizen-Protokolldateien nach den Bauplänen, die du im Spiel erhalten hast, und markiert sie als besessen. Es werden nur Baupläne importiert, die seit deinem letzten Scan erhalten wurden, sodass ein erneutes Ausführen jederzeit günstig ist. Der Scan benötigt deinen im Konfiguration-Tab festgelegten Star-Citizen-Installationspfad.
- **Start-Baupläne.** Jeder Spieler besitzt ab seinem ersten Fabrikator das P4-AR Rifle samt Magazin, die S-38 Pistol samt Magazin und die vier Teile des Field Recon Suit. Das Spiel protokolliert ihren Erhalt nie und keine Mission bietet sie an, deshalb stehen sie unter dem Missionslabel *Default blueprint (every player has it)*, und dein erster Scan nach dem Update fügt sie deiner Besessen-Liste hinzu und meldet sie wie jeden anderen neuen Bauplan. Das passiert nur einmal: Verschiebst du einen zurück zu den verfügbaren, bleibt er dort.
- **Welche Server der Scan liest.** Der Scan liest immer LIVE und, sofern installiert, auch HOTFIX, unabhängig vom im Konfiguration-Tab ausgewählten Kanal. LIVE und HOTFIX laufen auf demselben Server und teilen sich dieselbe Konto-Progression, sodass ein auf einem der beiden verdienter Bauplan auch in den Protokollen des anderen auftaucht. PTU, EPTU und TECH-PREVIEW sind separate Testserver, die häufiger zurückgesetzt werden, und werden daher nie gescannt.
- **Alle Logs erneut scannen (letzten Scan ignorieren)** zwingt den nächsten Scan, jeden Protokolleintrag von Grund auf neu zu lesen, statt nur das, was seit deinem letzten Scan neu ist. Verwende es, wenn deine Besessen-Liste falsch aussieht und ein normaler Scan das nicht behebt. Das Kontrollkästchen deaktiviert sich selbst, sobald der Scan abgeschlossen ist.
- **Protokolle beim Start automatisch durchsuchen** führt denselben Scan automatisch bei jedem Start von Smart Citizen aus, sodass deine Besessen-Liste ohne manuellen Klick aktuell bleibt. Standardmäßig deaktiviert. Das Ergebnis wird dezent in der Statusleiste gemeldet statt in einem Popup, sodass ein Start ohne neue Funde stumm bleibt.
- **Popup für vom Auto-Scan gefundene neue Baupläne anzeigen** bringt das gewohnte Zusammenfassungs-Popup (mit der ausklappbaren Liste der Ergänzungen) zurück, wenn der automatische Start-Scan etwas Neues findet, statt nur der Statusleisten-Meldung. Standardmäßig deaktiviert. Wirkt sich nur aus, wenn der Auto-Scan selbst aktiviert ist, und auch nur, wenn tatsächlich etwas Neues gefunden wird.
- **Eigene Baupläne exportieren… / Eigene Baupläne importieren…** übertragen deine Besessen-Liste zwischen PCs oder teilen sie mit einem Freund. Der Export schreibt alles, was du besitzt, in eine JSON- oder CSV-Datei; der Import liest eine solche Datei ein und ergänzt, was er findet, ohne jemals etwas zu entfernen, das du bereits besitzt. Exporte von scmdb.net lassen sich ebenfalls importieren. Die Importzusammenfassung nennt, wie viele Baupläne neu waren, und listet alle Namen in der Datei auf, die Smart Citizen nicht erfasst.
- **Smart Sync** hält deine Liste besessener Baupläne auf jedem PC gleich, auf dem du spielst. Wähle im Tab **Konfiguration** unter **Smart Sync** einen Ordner, den deine Cloud-App bereits synchronisiert (Google Drive, OneDrive, Dropbox oder ein freigegebener Netzwerkordner), und wähle denselben Ordner auf deinen anderen PCs. Jeder PC schreibt dort seine eigene kleine Datei und liest die der anderen, sodass ein Bauplan, den du auf einem PC bekommst, auch auf den anderen als besessen gilt, und einer, den du zurück nach Verfügbar verschiebst, dort bleibt. Smart Citizen selbst stellt keine Netzwerkverbindungen her; deine Cloud-App überträgt die Dateien. **Ausschalten** beendet die Synchronisierung und lässt die Liste auf diesem PC, wie sie ist. Außerdem werden deine Textänderungen (die user.ini jedes Kanals) und deine Einstellungen synchronisiert. Einstellungen von einem anderen PC gelten beim nächsten Start von Smart Citizen. Ein neu hinzugefügter PC übernimmt, was die anderen bereits teilen. Bevor eine Synchronisierung auf diesem PC etwas ändert, speichert Smart Citizen eine Sicherung in `backups\smart-sync`, die du mit **Einstellungen importieren** zurückholen kannst. Ordnerpfade, der Spielort und das Fensterlayout bleiben auf jedem PC, und jeder PC erstellt seine eigene global.ini, wenn du **Anwenden** drückst.
- **Besessen-Tags anwenden** webt die `[Owned]`-Tags erneut in deine geladenen Strings ein, nachdem du die Besessen-Liste geändert hast. Wie die anderen Aktionsknöpfe wird er **rot**, wenn deine Besessen-Liste Änderungen hat, die die Tabelle noch nicht übernommen hat, und **grün**, sobald alles übereinstimmt. Er webt auch das Missionstitel-Tag `[BP Complete]` erneut ein.
- Die Spalte **Besessen** der String-Tabelle zeigt weiterhin einen Stern und sortiert besessene zuerst, ist aber jetzt schreibgeschützt; der Besitz wird von diesem Tab aus verwaltet.

## Overlay-Tab

Das **Smart Citizen Overlay** zeichnet zwei kleine Fenster über Star Citizen: einen Bergbau-Scan-Decoder und eine Schublade mit Suchfunktionen. Starte und stoppe es mit **Overlay starten** auf diesem Tab oder mit der Schaltfläche **Overlay** in der Symbolleiste. Starte das Spiel im randlosen Fenstermodus auf deinem Hauptbildschirm, sonst kann das Overlay nicht darüber angezeigt werden. Das Overlay liest nur deinen Bildschirm und `Game.log`, fragt Windows, welches Fenster im Vordergrund ist und ob der Mauszeiger sichtbar ist (damit deine Schüsse beim Zielen durch die Schublade gehen), und, wenn du ein Tastenkürzel für die Schublade festlegst, ob seine Taste und die Tasten Strg, Alt, Umschalt und Win gedrückt sind; das Spiel selbst berührt es nie.

- **Bergbau-Scan-Decoder** liest die Scan-Signatur unter deinem Radar und zeigt Vorkommenstyp und Anzahl direkt darunter an (zum Beispiel `3 × Lindinium`). Die Anzeige ändert sich erst, wenn dieselbe Zahl zweimal hintereinander gelesen wurde, sodass eine Fehllesung in einem einzelnen Frame nicht aufblitzt. **Textgröße des Scans** macht die Anzeige kleiner oder größer. Eine runde Zahl wie 12,000 kann Bergungsgut oder ein Oberflächenvorkommen sein (ROC- oder FPS-Bergbau); Bergungsgut steht zuerst, die anderen sind als nur Oberfläche markiert, denn im All kann es nur Bergungsgut sein.
  - **Wenn ein beobachtetes Mineral oder Bergungsgut gescannt wird**: Wähle, wie die Anzeige dich darauf hinweist. **Leuchten** und **Blinken** sind standardmäßig an; **Textfarbe ändern** (hellgrün), **Größerer Text** und **Ton abspielen** lassen sich dazunehmen. Blinken und Ton kommen, wenn das Ziel zum ersten Mal gelesen wird, nicht erneut, solange es auf dem Bildschirm bleibt. Ist **Ton abspielen** an, wählt **Alarmton** den Ton: **Smart Citizen Standard** (ein kurzer Klang), eine englische Stimme (US-amerikanisch, britisch, australisch, irisch oder nigerianisch) oder einen der Windows-Töne, und **Vorhören** spielt ihn ab. Ein Windows-Ton folgt deinem Windows-Soundschema; ein dort auf (Kein) gesetzter Ton bleibt stumm.
- **Overlay-Schublade** setzt Bereiche mit Reitern an den Bildschirmrand. Klicke auf einen Reiter, um seinen Bereich zu öffnen, und erneut, um ihn zu schließen. **Position der Schublade** wählt eine von acht Stellen (standardmäßig Mitte rechts). **Tastenkürzel der Schublade** legt eine Tastenkombination fest, die die Schublade aus dem Spiel heraus mit dem zuletzt genutzten Bereich öffnet; ein erneuter Druck schließt sie. Im Spiel hältst du weiterhin F gedrückt, um die Maus darin zu nutzen, denn Windows lässt das Overlay Star Citizen die Maus nicht wegnehmen. Star Citizen bekommt diese Tasten trotzdem, also wähle eine Kombination, die du im Spiel nicht nutzt. Halte die Tasten im Spiel einen Moment gedrückt: Ein sehr kurzer Druck, etwa eine Stream-Deck-Taste ohne Haltezeit, kann übersehen werden. Läuft Star Citizen als Administrator, muss auch Smart Citizen als Administrator laufen, sonst tut das Tastenkürzel im Spiel nichts. Sie braucht Strg, Alt oder Win, außer bei einer F-Taste oder Pause. **Löschen** entfernt das Tastenkürzel. Belegt sie schon ein anderes Programm, sagt der Tab es dir.
  - **Baupläne**: Baupläne suchen, sehen, welche Missionen sie belohnen, und die abhaken, die du besitzt (dieselbe Besessen-Liste wie im Bauplan-Tracker-Tab). Wird gefüllt, wenn du Erweiterungen mit aktiviertem **Missions** und aktiviertem Feld **Baupläne** erstellst.
  - **Mineralien**: Gib ein Mineral ein, um zu sehen, wo es vorkommt, gruppiert nach Sternensystem, oder einen Ort, um seine Mineralien zu sehen. Hake ein Mineral ab, oder **Bergung** unten in der Liste, um danach Ausschau zu halten: Die Scan-Anzeige weist dich darauf hin, wenn ein Scan es findet. Der Decoder lässt sich auch hier ein- und ausschalten. Wird gefüllt, wenn du im **Konfiguration**-Tab auf **Aus Data.p4k extrahieren** klickst, in der erweiterten Ansicht.
  - **Herstellung**: Gib ein Mineral ein, um zu sehen, welche Gegenstände es verwenden, oder einen Gegenstand, um die benötigten Mineralien zu sehen. Wird gefüllt, wenn du Erweiterungen mit aktiviertem **Commodities** oder **Journal** erstellst.
  - **Auftrag**: Stelle einen Herstellungsauftrag zusammen. Suche einen Gegenstand, um ihn hinzuzufügen; fügst du ihn erneut hinzu, steigt seine Anzahl. Die **Auftragsübersicht** oben zählt jedes nötige Material zusammen, nach Qualität aufgeteilt, in cSCU oder SCU (**SCU zeigen**). Jeder Gegenstand klappt auf und zeigt seine Plätze: Zieh den Qualitätsregler eines Platzes, um zu sehen, wie er die Werte des Gegenstands ändert (bei Erzen und Mineralien hält er nur bei den Qualitäten, in denen es das Material wirklich gibt, seinen Stufen F bis Perfect, und bei 0, 500 und 1000, alle unter dem Regler markiert). Gegenstände, deren Blaupause du nicht besitzt, sind markiert. **Mineralien beobachten** setzt die Mineralien des Auftrags auf die Scan-Beobachtungsliste, **Kopieren** legt den Auftrag für Discord in die Zwischenablage, und **Neuer Auftrag** (zweimal klicken) leert ihn für einen Neuanfang. Fahre über ein Material, um zu sehen, wo man es abbaut. Wird gefüllt, wenn du Erweiterungen mit aktiviertem **Commodities** oder **Journal** erstellst. Hake **Nur besessene** an, um nur deine eigenen Baupläne zu durchsuchen. Nimm den Haken bei **An Erzqualitäten einrasten** heraus, wenn du Erze zu einer Qualität dazwischen mischst: Die Regler nehmen dann jede Qualität von 0 bis 1000. Gib einen Namen ein und klicke auf **Speichern**, um den Auftrag aufzuheben; wähle ihn später unter **Gespeicherte Aufträge** und klicke auf **Laden**, oder auf **Löschen** (zweimal klicken), um ihn zu entfernen.
  - **Gegenstandssuche** (Lupe): Gib einen Gegenstand ein, um jeden Shop zu sehen, der ihn verkauft, der günstigste zuerst. Klicke auf einen Treffer, um jeden Shop, seinen Ort und den Preis zu sehen. Die Shopliste kommt von [UEX](https://uexcorp.space), einer Community-Seite, auf der Spieler Preise melden, und kann daher veraltet sein. Sie braucht Internet: Smart Citizen lädt sie höchstens alle 12 Stunden und behält die letzte Kopie für den Offline-Fall. Gegenstandsnamen sind auf Englisch.
  - **Rohstoffe** (zwei Pfeile): Gib einen Rohstoff ein, um die besten Handelsrouten zu sehen, wo er am günstigsten zu kaufen und wo er am teuersten zu verkaufen ist. Gib an, wo du bist, dein Schiff und dein Guthaben, damit Routen zu deinem Laderaum passen (**Bezahlbare Ladung** oder **Volle Ladung**) und Entfernungen in Gm erscheinen; sobald die Spieltelemetrie eingeschaltet ist, füllt Smart Citizen sie aus. Filtere nach Sternsystem, Stationen oder Boden und Bestand, der deinen Laderaum füllt, und sortiere nach bestem Preis oder Nähe. Preise kommen von [UEX](https://uexcorp.space), von Spielern gemeldet, und können veraltet sein. Smart Citizen lädt sie höchstens einmal pro Stunde (**Aktualisieren** holt neue) und behält die letzte Kopie für den Offline-Fall.
  - Jeder Bereich hat seinen eigenen Schalter; wenn du die Schublade ausschaltest, werden alle ausgeblendet.
- **Neue Baupläne als besessen markieren** beobachtet `Game.log`, während das Overlay läuft und deine Texte geladen sind, und markiert Baupläne, die du erhältst, als besessen. Wie **Protokolle nach besessenen Bauplänen durchsuchen** liest es nur LIVE und HOTFIX: Ist im Konfiguration-Tab PTU, EPTU oder TECH-PREVIEW ausgewählt, bleibt es aus.

Wenn der Scan-Decoder auf einen Fehler stößt, hält er an, und die Statusleiste meldet das. Stoppe das Overlay und starte es erneut, um es noch einmal zu versuchen; Details findest du im Protokoll-Tab. Die geführte Tour (Schaltfläche **Tutorial**) enthält einen Schritt zu diesem Tab.

## Konfiguration-Tab

- **Erscheinungsbild** — das App-Design wählen (siehe unten) und die **Schriftgröße** (Klein, Mittel oder Groß). Die Schriftgröße skaliert den Text und die Bedienelemente um ihn herum gemeinsam, sodass nichts abgeschnitten wird. Smart Citizen bietet einen Neustart an, weil die neue Größe erst beim Start der App wirksam wird. Mit **In den Infobereich minimieren** verschwindet Smart Citizen beim Minimieren in den Infobereich (die Symbole neben der Uhr) statt in die Taskleiste, und ein Klick auf sein Symbol dort holt es zurück. Solange es dort ist, holt ein erneuter Start von Smart Citizen dieses Fenster zurück, statt eine zweite Kopie zu öffnen. Beim ersten Mal im Infobereich meldet eine Benachrichtigung neben der Uhr, dass Smart Citizen weiterläuft.
- **Star-Citizen-Installation** — Pfad zu deinem LIVE-Verzeichnis; bei der Installation automatisch erkannt, hier bearbeitbar. Das Dropdown **Kanal** wählt, welchen Kanal die App liest und beschreibt, und das Dropdown **Sprache** wechselt App- und Spieltexte (siehe *Sprachen wechseln* oben).
- **Installationsort überprüfen** — prüft, ob Smart Citizen auf die Star-Citizen-Kopie zeigt, die du tatsächlich spielst. Wenn auf deinem PC mehrere Installationen liegen (ein verschobener Bibliotheksordner, eine zweite Festplatte, Reste einer Neuinstallation), kann die App in genau die schreiben, die der RSI-Launcher nie startet: Das Anwenden meldet Erfolg, im Spiel ändert sich aber nichts. Diese Schaltfläche findet jede erreichbare Installation und nennt dir die, die der Launcher wirklich verwendet — sie liest dazu das Launcher-Protokoll, statt anhand von Ordnernamen zu raten. Jede gefundene Installation wird mit ihren Belegen aufgelistet, und **Diese Installation verwenden** richtet Smart Citizen mit einem Klick darauf aus. Liegt deine Installation an einem ungewöhnlichen Ort, sucht **Alle Laufwerke durchsuchen** langsamer, dafür gründlicher.
- **Smart-Citizen-Daten** — Ordner für `user.ini`, die zwischengespeicherten Basis-Strings, erzeugte Erweiterungs-INIs und Sicherungen. Standardmäßig `Dokumente\Smart Citizen`; verschiebe ihn aus OneDrive heraus, falls die Cache-Bereinigung langsam ist.
- **DataForge-Cache-Ordner** — hier werden die aus `Data.p4k` extrahierten DataForge-Entitätsdaten abgelegt, getrennt vom obigen Datenordner. Standardmäßig `%LOCALAPPDATA%\Smart Citizen`. Eine Extraktion braucht während der Ausführung bis zu etwa 4,5 GB freien Speicherplatz (weniger, wenn schon ein Cache vorhanden ist) und arbeitet neben diesem Ordner, mit Rückfall auf `%TEMP%`, wenn der Ordner auf OneDrive, einem Netzlaufwerk oder Wechseldatenträger liegt oder sein Pfad sehr lang ist. Reicht der Platz nicht aus, bricht sie schon vor dem Start ab und nennt, wie viel Platz sie braucht. Lege ihn mit **Durchsuchen** auf ein anderes Laufwerk, um diese Festplattenlast von `C:` fernzuhalten; nach einer Änderung muss erneut extrahiert werden.
- **Basis-Lokalisierung (P4K-Extraktion)** — klicke auf **Aus Data.p4k extrahieren**, um Standard-Lokalisierung sowie DataForge-Entitätsdaten direkt aus deinem installierten Spiel zu entpacken. Dies ist die einzige Quelle für Basis-Strings und Erweiterungsdaten.
- **INI importieren** — eine vorhandene INI-Datei über den Konfliktlösungsdialog in deine Überschreibungen einfügen.
- **user.ini zurücksetzen** — alle deine persönlichen Bearbeitungen für den aktiven Kanal löschen. Fragt um Bestätigung und sichert die aktuelle `user.ini` automatisch, bevor sie geleert wird.
- **user.ini wiederherstellen** — deine persönlichen Bearbeitungen auf eine frühere Momentaufnahme zurücksetzen. Smart Citizen bewahrt rotierende Sicherungen von `user.ini` auf (bis zu 5, automatisch vor jeder Änderung erstellt), sodass du bei einem fehlgeschlagenen Import oder einer Bearbeitung eine frühere Version auswählen und deine Strings zurückbekommen kannst. Die Wiederherstellung selbst ist umkehrbar: die aktuelle Datei wird zuerst gesichert.
- **Einstellungen exportieren… / Einstellungen importieren…**: dein gesamtes Setup (Einstellungen plus die `user.ini` jedes Kanals) in ein kleines Zip sichern oder auf einem neuen PC wiederherstellen. Siehe *Einstellungen exportieren / importieren* oben.
- **Star Citizen-Werkzeuge → Shader-Cache leeren…** — listet den Shader-Cache-Ordner jedes Star Citizen-Builds in `%LOCALAPPDATA%\Star Citizen` auf (z. B. *Star Citizen Alpha 4.10.2*, *Star Citizen Tech Preview*). **Leeren** löscht die Ordner `shaders` und `vulkanshadercache` des Builds und behält die Grafikeinstellungen; ein Build ohne etwas zu leeren ist ausgegraut. **Entfernen** löscht ohne Nachfrage den ganzen Build-Ordner, einschließlich der Grafikeinstellungen. Beides läuft nicht, solange Star Citizen geöffnet ist. Das Spiel erstellt den Cache beim nächsten Start neu, daher dauert der erste Start länger.

## Protokoll-Tab

- Echtzeit-Anwendungsprotokoll.
- Nach Protokollstufe filtern, automatisch zu den neuesten Einträgen scrollen und das Protokoll für Fehlerbehebung oder Fehlerberichte **exportieren**.

## Designs

Wähle ein Design im Abschnitt **Konfiguration-Tab → Erscheinungsbild**:

- **Standard** — SCLE, ein tiefes Marineblau-Cyber-Design, inspiriert von der mobiGlas-Oberfläche aus Star Citizen.
- **Hell / Dunkel** — klassische Oberflächen-Designs.
- **ODW** — Osiris-DevWorks-Signatur, Marineblau-Anthrazit mit Antikgold.

## Fensterlayout

Smart Citizen merkt sich deine Fenstergröße, das Layout des angedockten String-Editors und deine Spaltenbreiten über Neustarts hinweg. Jeder Tab scrollt seinen eigenen Inhalt, du kannst das Fenster also beliebig klein ziehen und alles durch Scrollen erreichen, statt Bedienelemente gestaucht oder abgeschnitten zu sehen.

Wenn dein Layout einmal unbrauchbar wird (eine Spalte auf einen Streifen zusammengezogen oder eine Fenstergröße, die nicht mehr zu deinem Bildschirm passt), nutze **Mehr → Fensterproportionen zurücksetzen**. Damit werden Fenstergröße, Panel-Layout und Spaltenbreiten auf die Standardwerte zurückgesetzt. Deine Einstellungen, Bearbeitungen und Lokalisierungsdaten bleiben unberührt.

## Statusleiste

Zeigt die Anzahl geladener/geänderter Einträge und den Status eines eventuell laufenden Hintergrund-Arbeitsvorgangs (Extrahieren, Erstellen, Anwenden).

## Geführte Tour

Klicke jederzeit auf den Knopf **Tutorial** in der Symbolleiste, um die geführte Tour erneut abzuspielen — einen Schritt-für-Schritt-Durchgang durch den Kernarbeitsablauf mit Bildschirmhinweisen, die auf jedes Bedienelement zeigen. Die Tour läuft auch automatisch beim ersten Start einer neuen Version, sodass eine frische Installation nie kalt startet. Drücke jederzeit **Überspringen**, um sie zu schließen.

## FAQ-Tab

Der **FAQ**-Tab beantwortet die Fragen, die wir am häufigsten hören, direkt in der App — welche Dateien Smart Citizen berührt, ob du für die Nutzung gebannt werden kannst, warum Windows das Installationsprogramm markiert und wie du deine Änderungen rückgängig machst. Schau zuerst dort nach; wenn deine Frage nicht behandelt wird, ist der Discord nur einen Klick entfernt.

## Tastenkürzel

- **Strg+Umschalt+C** — Gefilterte Zeilen in die Zwischenablage kopieren (Schlüssel=Wert-Format).

## Fehlerbehebung

- **Nichts in der Tabelle** — Stelle sicher, dass **Aus Data.p4k extrahieren** abgeschlossen ist und das Neuladen nach der Extraktion beendet ist, und prüfe dann den **Protokoll-Tab** auf Parsing-Fehler.
- **Erweiterungen leer oder fehlende Einträge** — Führe **Erweiterungen erstellen** aus dem Erweiterungen-Tab aus; dies benötigt einen DataForge-Cache (klicke zuerst auf **Aus Data.p4k extrahieren**, falls noch nicht geschehen).
- **Erweiterungen anwenden schlägt fehl** — Überprüfe den Star-Citizen-Installationspfad im **Konfiguration-Tab** und dass das Spiel nicht läuft.
- **Anwenden meldet Erfolg, aber im Spiel ändert sich nichts** — Möglicherweise hast du mehrere Star-Citizen-Installationen, und Smart Citizen zeigt auf die, die du nicht startest. Klicke im **Konfiguration-Tab** auf **Installationsort überprüfen**: Es nennt die Installation, die der RSI-Launcher tatsächlich verwendet, und richtet die App mit einem Klick neu aus.
- **Die Extraktion meldet, dass Data.p4k gesperrt ist**: Der RSI-Launcher lädt gerade ein Update herunter oder überprüft es. Warte, bis er fertig ist (oder schließe den Launcher), und klicke dann erneut auf **Aus Data.p4k extrahieren**.
- **Die Extraktion meldet zu wenig freien Speicherplatz** — Die Meldung nennt jedes Laufwerk, auf dem der Platz nicht reicht, wie viel dort frei ist und wie viel die Extraktion braucht. Gib auf diesem Laufwerk Speicherplatz frei oder wähle im **Konfiguration-Tab** einen **DataForge-Cache-Ordner** auf einem Laufwerk mit mehr Platz. Dein aktueller DataForge-Cache bleibt unverändert.
- **Die Extraktion meldet, dass Windows das Anlegen eines Arbeitsordners verweigert hat** — Die Meldung nennt den Ordner. Prüfe die Berechtigungen dieses Ordners, lass Smart Citizen in der Windows-Sicherheit durch den überwachten Ordnerzugriff zu oder wähle im **Konfiguration-Tab** einen anderen **DataForge-Cache-Ordner**. Die Extraktion wurde nicht gestartet, dein aktueller DataForge-Cache bleibt also unverändert.
- **Windows hat das Anlegen des DataForge-Caches verweigert, oder Smart Citizen konnte ihn nicht erreichen** — Die Meldung nennt den Ordner. Prüfe die Berechtigungen dieses Ordners, lass Smart Citizen in der Windows-Sicherheit durch den überwachten Ordnerzugriff zu, schließe das Laufwerk wieder an, auf dem er liegt, oder wähle im **Konfiguration-Tab** einen anderen **DataForge-Cache-Ordner**. Es wurde nichts geändert: Ein im **Konfiguration-Tab** gewählter Ordner wurde nicht gespeichert, und die Extraktion wurde nicht gestartet. Solange das Laufwerk getrennt ist, zeigt der Erweiterungen-Tab den DataForge-Cache als noch nicht extrahiert an.
- **Die Extraktion meldet, dass der DataForge-Cache-Ordner ein Link auf einen anderen Ordner ist** — Die Meldung nennt den Ordner und wohin er führt. Der Ordner ist eine Verzeichnisverbindung oder ein symbolischer Link, und Smart Citizen löscht nichts über einen Link, daher wurde die Extraktion nicht gestartet, und dein aktueller DataForge-Cache bleibt unverändert. Wähle im **Konfiguration-Tab** den Ordner, zu dem der Link führt, als **DataForge-Cache-Ordner** und starte die Extraktion dann erneut.
- **Veraltete Daten nach Spiel-Update** — Führe **Aus Data.p4k extrahieren** erneut aus und erstelle dann die Erweiterungen neu.

## Bekannte Probleme

Manche Missionstext-Anomalien stammen aus den eigenen Daten von Star Citizen: ein falscher Loc-Schlüssel-Verweis in einem Vertragsdatensatz oder eine Bauplan-Belohnung, deren Daten nicht auf einen echten Anzeigenamen zurückverweisen. Das Spiel liest Verträge und Bauplan-Belohnungen zur Laufzeit aus seiner eigenen `Data.p4k`, sodass Smart Citizen diese Fehler nicht an der Quelle beheben kann; es kann nur den *Text* korrigieren, den es selbst erzeugt und anwendet. Wo praktikabel, umgehen wir sie auf Daten- oder Erzeugungsebene, damit das Ergebnis im Spiel trotzdem korrekt lesbar ist.

- **Jorrit-Dossier — „Updated Power Usage Data“ zeigt Energie-Anomalie-Text** — CIG Issue Council [STARC-176797](https://issue-council.robertsspaceindustries.com/projects/STAR-CITIZEN/issues/STARC-176797). CIGs Vertrag `Hockrow_FacilityDelve_P2M4-Stanton4_Repeat` verweist mit seinem `Description`-Parameter auf `@Hockrow_FacilityDelve_P2M1_Repeat_desc` statt auf seinen eigenen `P2M4_Repeat_desc`, sodass Spieler im Spiel für eine Mission mit dem Titel „Power Usage Data“ den Energie-Anomalie-Stimmungstext von P2M1 sehen. Smart Citizen umgeht dies in zwei Schritten, beide deklariert in `patches/contracts/contractgenerator/mercenary_guild/hockrowagency/hockrowagency_facilitydelve.patch.json`:
  1. Eine DataForge-XML-Bearbeitung, damit unser Erweiterungsgenerator den korrekten P2M4-Bauplan-Pool (Corbel Smolder, Geist Rogue/Whiteout) an `P2M4_Repeat_desc` anhängt, statt auf den von P2M1 zusammenzufallen.
  2. Ein Loc-String-Workaround, der den vollständigen Inhalt von `P2M4_Repeat_desc` (dessen Stimmungstext plus eigenen Bauplan-Pool) an `P2M1_Repeat_desc` anhängt, getrennt durch einen beschrifteten Trenner. Da das Spiel den fehlerhaften Verweis liest und für beide Verträge `P2M1_Repeat_desc` nachschlägt, zeigt der P2M4-Vertrag nun seinen vorgesehenen Inhalt an. P2M1-Spieler sehen den P2M4-Block als beschrifteten Anhang nach ihrer eigenen Beschreibung — unübersichtlicher, aber beide Verträge zeigen jetzt den richtigen Bauplan-Pool und den richtigen Stimmungstext.

  Wenn CIG STARC-176797 korrigiert, kann die gesamte Patch-Datei gelöscht werden, und die nächste Neuerstellung erzeugt wieder saubere, getrennte Beschreibungen.

- **Betankungsmissionen zeigen entstellte Düsennamen** (z. B. „Nozzle Fuelgiver Grin Nozzlefast“ statt „Norfield“) in der MÖGLICHE-BAUPLÄNE-Liste einer Mission. Treibstoffdüsen-Bauplan-Belohnungen verweisen in CIGs Daten nicht wie andere herstellbare Gegenstände auf einen auflösbaren Entitätsnamen zurück, daher fiel unser Erweiterungsgenerator auf eine aus dem internen Dateinamen abgeleitete Namensform statt auf den echten Produktnamen zurück. Für alle 8 bekannten Treibstoffdüsen-Varianten (Marlin, Lindstrom, Bendix, Torrez, Ezra, Norfield, Harkin, RN-7s) über eine Korrektur bekannter Namen in `scripts/generate_enhancements_ini.py` behoben; führe **Erweiterungen erstellen** und **Erweiterungen anwenden** erneut aus, um die Korrektur auch bei Missionen zu übernehmen, die du bereits gesehen hast.

## Anleitungen

Schritt-für-Schritt-Anleitungen für Smart Citizen, geschrieben mit Karolinger Guides, findest du auf der [Smart-Citizen-Anleitungsseite]({KAROLINGER_GUIDES_URL}). Das **Karolinger Guides**-Logo unten im Fenster öffnet dieselbe Seite, und der letzte Schritt der geführten Tour verlinkt das Video-Tutorial.

## Feedback, Fehler & Funktionsabstimmung

- **Melde Fehler, teile benutzerdefinierte Konfigurationen und stimme über kommende Funktionen ab** im eigenen Smart-Citizen-Discord-Kanal: [Osiris DevWorks Discord — #smart-citizen feedback & voting](https://discord.com/channels/1438175448420057323/1472394204347895890) (erfordert zuerst den Beitritt zum Osiris-DevWorks-Discord-Server — [Einladung](https://discord.gg/BNzRegKZ7k)). Die Priorisierung von Funktionen richtet sich nach Reaktionen/Abstimmungen in diesem Kanal, je mehr Nachfrage eine Anfrage hat, desto früher landet sie.
- Wenn du einen Fehler meldest, hänge das Protokoll an (Protokoll-Tab → **Exportieren**) und gib die Star-Citizen-Version an, die du verwendest, damit wir Standardprobleme von vorgelagerten Änderungen unterscheiden können.
