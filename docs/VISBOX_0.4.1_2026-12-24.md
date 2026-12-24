# Visbox 0.4.1: Fassungsblatt, Vorabversion (24.12.2026)

**Vorabversion:** Zum Ausprobieren, nicht die «neueste Freigabe». Es gibt ein Paket für Linux und ein Vorabpaket zum
Ansehen am Mac. Die Apps für Mac und iPad bleiben bei 0.3.76. Vorgängerin ist die Vorabversion 0.3.77.

**Das Wichtigste zuerst:** Die Prüfung der Bilder ist grob. Vergleiche jedes Bild selbst mit deinem Modell, bevor du
es weitergibst. «Grobprüfung gut», früher «bestanden», meint nur Lage und Umriss, nicht jedes Bauteil. Beim Umbau prüft das Urteil nur die neuen Bauteile, den Altbau bitte selbst ansehen.

## Einrichten

Das Blatt LIESMICH-LINUX.txt im Archiv führt durch die drei Schritte. Du brauchst Python 3.11 oder 3.12. Neue
Systeme wie Ubuntu 26.04 bringen es nicht mit; das Blatt nennt den Weg. Hole danach mit `visbox --gewichte` und
`visbox --nur-bausteine` die Modelle und die Bausteine. Ohne sie gibt es kein Bild.

Gib bei der Frage nach den Modellen «1, 2, 7, 10» ein, das sind rund 38 GB. «ja» holt alle, rund 119 GB. Insgesamt
brauchst du rund 50 GB freien Platz.

## Umstieg von 0.3.77

- **Kopiere deine Mappen zuerst.** Der Weg zurück zu einer älteren Fassung ist mit 0.4.1 nicht geprobt.
- **Jede Mappe rechnet einmal neu:** Beim nächsten «Rechnen» entstehen Grundbild, Bild und Urteil neu, weil die Kamera anders steht. Danach nicht mehr. Von selbst rechnet keine Mappe.
- **Alte Bilder behalten ihr altes Urteil,** auch das Wort «bestanden», bis du neu rechnest.
- **Lade offene Browserfenster neu.**
- **Nur wenn du die Visbox mit Kennwort für andere Geräte betreibst** (Anleitung `betrieb/README.md`): Gekoppelte Geräte sehen nur noch Mappen, die du am Rechner selbst geöffnet hast. Öffne sie nach einem Neustart dort einmal. Ein eigenes Kennwort braucht zwölf Zeichen, sonst startet die Visbox nicht im Netz. Umlaute gehen jetzt.

## Was neu ist

Alles seit der Vorabversion 0.3.77.

**Kamera und Bild**

- **Dein Haus steht gross im Bild,** auch ohne eigenen Standpunkt. Die Kamera richtet sich nach dem Haus und nicht nach Garage oder Mast, auch beim Rohbau und beim Umbau. Nachbarhäuser lässt sie weg, wenn sie das Material «Bestand» tragen.
- **Die Kamera steht auf dem Boden.** 1,7 m heisst 1,7 m über dem Gelände an der gewählten Stelle, auch am Hang und mit Untergeschoss. Liegt dein Standpunkt unter dem Gelände, nennt die Visbox die Zahl, die du eintragen musst.
- **Freie Sicht:** Verdeckt etwas dicht vor der Kamera das Haus, sucht sie die nächste freie Stelle. Findet sie keine, steht am Bild, was davor steht.
- **«Näher heran»:** Steht das Haus zu klein, sagt es die Visbox, bevor das Bildmodell rechnet, und schlägt einen Standpunkt vor.
- **Kein schwarzes Bild ohne Erklärung:** Steckt der Standpunkt in einer Mauer oder im Nachbarhaus, sagt es die Visbox. Bilder aus einem Zimmer gehen.
- **Standpunkt mit der Tastatur:** Standort und Blickziel lassen sich in Metern eintippen.
- **Grosse Häuser rechnen:** Modelle mit mehr als 1300 Bauteilen brechen beim Grundbild nicht mehr ab.
- **Material und Himmel** kommen in der Auflösung, die das volle Bild braucht.
- **Karten mit 24 GB:** Das Linux-Paket bringt mit, was das Standard-Bildmodell dafür braucht. Auch das Bildmodell Qwen rechnet mit dem Paket.

**Prüfung und Bericht**

- **Drei Stufen statt «bestanden»:** «Grobprüfung gut», «Unsicher, bitte ansehen» und «Anderes Haus». Seite, PDF und Knotenansicht sagen dasselbe.
- **Fehlende, kaputte oder ausgetauschte Bilder** gelten nie als gut. Tauschst du eine Bilddatei in der Mappe aus, gilt das alte Urteil nicht mehr.
- **Prüfbericht als PDF** mit einem Knopf. Er nennt dieselben Vorbehalte wie die Seite.
- **Alles in einem Befehl:** `visbox --kette` rechnet eine Mappe ohne Rückfrage bis zum PDF.

**Material und Modell**

- **Rhino-Dateien (.3dm) öffnen direkt.** Was dabei verloren geht, steht am Modell.
- **Grosse IFC laden zu Ende.** Die Seite zeigt den Stand in Bauteilen. Materialien kommen mit Namen an, und mit Farbe, wenn die Datei eine nennt.
- **Texturen beim Namen:** Holz, Beton und Metall lassen sich je Material wählen, nicht nur je Art von Bauteil. Backstein und Lattung liegen richtig, auch bei IFC und bei Modellen mit Z nach oben.
- **Was ist oben?** Die Visbox misst es und schlägt es vor, du bestätigst. Bäume und Autos stehen auf dem Boden, ob im Modell Y oder Z oben ist.
- **Fehlende Bauteile, Fenster und Öffnungen** und abgeschnittene Dateien meldet die Visbox beim Laden.
- **Ersetzen löscht nichts:** Das bisherige Modell bleibt in der Mappe. Heisst die Datei anders als die offene Mappe oder hat sie bei gleichem Namen einen anderen Inhalt, fragt die Visbox zuerst.
- **USD und Collada** finden Bilder, die neben der Datei liegen.
- **Kuppeln** haben keinen dunklen Fleck mehr an der Spitze. **Figuren und zweite Szenen** im Modell verschieben die Kamera nicht mehr.
- **Die IFC-Umgebung** lässt sich mit Python 3.11 bis 3.14 einrichten. Das Linux-Paket braucht weiter 3.11 oder 3.12.
- **Anonyme Kopien einer IFC** behalten die Richtung der Wände. Bleibt der Ort lesbar, entsteht keine Kopie.

**Arbeiten**

- **Kein Strich verschwindet still:** Vor dem Wechsel fragt die Visbox. Nach Schliessen oder Absturz bietet sie deine Striche wieder an, auch wenn du die Mappe umbenannt hast.
- **Was du getippt hast, gilt:** «Rechnen» nimmt den Text, der im Feld steht. Zwei Fenster überschreiben sich die Einstellungen nicht mehr, und beim Laden bleibt eine Eingabe in ihrer Mappe.
- **Nach einem Absturz** geht es sofort weiter. Beschädigte Mappen gehen auf und sagen, was nicht stimmt.
- **Lot antwortet im Browser,** wenn Ollama auf deinem Rechner läuft. Nach jeder Antwort steht da, ob etwas geändert ist. Lehnt die Visbox einen Vorschlag ab, versucht es Lot noch einmal oder nennt den Grund.
- **Tiefe und Materialflächen** lassen sich am Bild sichern, zum Beispiel für dein Bildprogramm.
- **Modelle und Bausteine holen:** mit Lizenzhinweis und Prüfsumme. Ein abgebrochener Abruf geht dort weiter, wo er stand. Ist die Lizenz eines Bildmodells offen, steht es schon bei der Wahl.
- **Meldungen in Klartext:** Fehlt etwas oder ist die Platte voll, steht da, was zu tun ist.
- **Am Handy und am Tablet** musst du nicht mehr seitlich schieben, und ein laufendes Bild steht oben auf der Seite. Mit der Tastatur erreichst du auch die Parametergruppen.

**Sicherheit**

- **Gekoppelte Geräte** sehen nur deine geöffneten Mappen. Verlierst du eines, sperrt ein neues Kennwort alle Geräte aus, bis du sie neu koppelst (`betrieb/README.md`, «Gerät verloren?»).
- **Fremde Webseiten** im selben Browser können in der Visbox nichts mehr starten, und andere Geräte im Netz können sie nicht mehr so leicht blockieren.
- **Fremde Modelle** holen keine Dateien mehr von deinem Rechner ins Bild. Geprüft unter Linux.
- **Fremde Namen:** Der Name einer anderen Person aus einem Dateipfad steht nicht mehr in deiner Mappe.
- **Urheber genannt:** Die Vermerke zu fremdem Code liegen vollständig bei.

## Stand am Gerät

- **Die 0.4.1 ist als Ganzes noch nicht am Gerät geprüft.** Fertige Bilder mit echtem Bildmodell aus dieser Fassung gibt es noch nicht.
- Mit einem Vorstand dieser Fassung entstanden an drei eigenen Projekten 21 Bilder mit echtem Bildmodell. Bei vierzehn stimmten Grossform und Lage, vier zeigten ein anderes Haus und bestanden das Urteil trotzdem, drei waren unbrauchbar. Einzelheiten waren überall teils erfunden. Keines war ohne Nacharbeit zeigbar. Ob es jetzt besser ist, ist noch nicht gemessen.
- Mit einem Vorstand ist auch die Kamera an allen drei Projekten nachgemessen, an 25 Bildern ohne Bildmodell: Das Auge stand über dem Boden. Seither ist sie weiter geändert.
- Volle Probensammlung kurz vor dieser Fassung, in der Cloud, ohne Grafikkarte und mit nachgestelltem Bildmodell: 26672 Fälle, 26488 grün, 157 übersprungen. 27 sind rot oder brechen ab, alle wegen der Umgebung dort; 26 davon waren mit einem Vorstand genauso rot. Die letzte kam neu dazu und ist nur bei einem langen Ordnernamen rot. Danach kamen zwei Korrekturen an der Web-Seite dazu, geprüft mit deren Proben.
- Zwei Messungen am Gerät, an Bildern von zwei echten Projekten: Die Suche nach einer nach unten verlängerten Hauswand erkannte eines von vier Bildern. Bei Fenstern und Türen trennte die erprobte Messung richtig und falsch nicht. Beides steht unter den Grenzen.
- Eine Mappe aus einem Vorstand rechnete im Versuch genau einmal neu und danach nicht mehr.
- Qwen hat am 23.12. auf dem Linux-Rechner mit den neuen Bausteinen ein Bild gerechnet.

**Noch nicht am Gerät geprüft:**

- die drei Stufen des Urteils an einem der drei echten Projekte
- Kamera und freie Sicht an echten Projekten
- das Vorabpaket am Mac, Safari und die Seite am iPad, auch die Anmeldung mit Umlauten im Kennwort
- fremde Modelle unter Windows

## Bekannte Grenzen

**Bilder und Prüfung**

- **Die Prüfung ist grob und nicht geeicht.** Ein falsches Haus kann «Grobprüfung gut» bekommen, zum Beispiel mit einem zusätzlichen Geschoss an einem hohen Haus oder einer Garage unter einem Teil der Front. Auch ein falsches Dach kann durchgehen.
- **Malt das Bildmodell dein Haus nach unten weiter,** kann trotzdem «Grobprüfung gut» dastehen. An vier solchen Bildern vom Gerät erkannte die Messung dafür nur eines.
- **Fenster und Türen prüft sie nicht.** Das Bildmodell kann sie erfinden oder weglassen. An 15 Bildern vom Gerät waren sie bei zwei richtig, bei neun teils richtig und bei vier falsch. Keine erprobte Messung trennt richtig und falsch zuverlässig, darum sagt die Visbox dazu nichts.
- **Modell ohne Gelände:** Es gibt keine der drei Stufen, und auch ein richtiges Bild kann «durchgefallen» heissen.
- **Ist kein einzelnes Haus klar zu erkennen,** richtet sich das Bild nach dem ganzen Modell. Es sagt das. Setze den Standpunkt dann von Hand.
- **Steht ein grösseres Nachbarhaus im Modell,** kann das Bild den Nachbarn statt deines Hauses zeigen, ohne dich zu warnen. Gib den Nachbarhäusern das Material «Bestand» oder setze den Standpunkt von Hand.
- **Trägt das ganze Modell das Material «Bestand»,** gibt es kein Urteil.
- **Ein eigenes Haus unter 2,5 m Höhe** neben einem Nachbarn findet die Kamera nicht, und sie sagt es nicht.
- **Berührt der Entwurf den Altbau nur an einer Ecke,** kann das Haus angeschnitten sein.
- **Am Hang** kann die Augenhöhe quer zum Hang bis zu einem halben Meter abweichen. Ist das Gelände im Modell nicht erkennbar, kann die Kamera zu tief stehen. Dasselbe gilt, wenn du die Geländehöhe von Hand setzt.
- **Der Rand des Geländes** kann im Bild zu sehen sein und das Haus teils verdecken.
- **«Veraltet»** steht manchmal auch an einem Bild, das noch stimmt, etwa wenn du die Brennweite änderst und zurückstellst.
- **Figuren mit Skelett:** Ist in der Datei jedes Teil einzeln gedreht, kann eine Textur noch quer liegen.
- **Im PDF** fehlt die Höhe der Kamera, wenn sie in einem Körper steht.

**Laden und Bedienen**

- **Sehr grosse IFC** (rund 340 MB) brauchen 6 bis 8 Minuten, gemessen mit einer früheren Fassung. Einen Knopf zum Abbrechen des Ladens gibt es nicht.
- **Richtest du die IFC-Umgebung selbst ein,** nimm ifcopenshell 0.8.5.
- **Frühere Fassungen eines Modells** bleiben in der Mappe und brauchen Platz.
- **Eine Vorschau** kann Lot nicht rechnen. Es schlägt statt ihrer volle Güte vor.
- **Meinst du einen bestimmten Knoten,** wähle ihn per Klick, bevor du Lot fragst.
- **Lässt du Claude die Umgebung planen** und hat dein Modell Z nach oben, steht das Haus darin falsch.
- **Nur Deutsch.**

**Sicherheit und Weitergabe**

- **Der Befehl `visbox` hört nur auf deinen eigenen Rechner.** Betreibst du die Visbox für andere Geräte, dann nur in einem Netz, dem du vertraust, nie offen im Internet. Hinter Tailscale startet sie auch mit einem kurzen Kennwort und warnt nur. Nimm das erzeugte.
- **Beendest du den ganzen Browser, während ein Bild zum Koppeln offen ist,** kann der Link darin noch bis zu fünf Minuten gelten. Schliesse zuerst das Bild.
- **Teile den Auftragsordner nur mit Leuten, denen du vertraust.**
- **Lade Modelle nur aus vertrauter Quelle,** besonders unter Windows. Benutze nur Bildmodelle, die die Visbox selbst holt.
- **Sieh eine anonyme Kopie an,** bevor du sie weitergibst.
- **Öffnet 0.3.77 eine Mappe einer anderen Person und wählt das Modell neu,** steht deren Name wieder darin, bis eine neuere Fassung speichert.

**Geräte**

- **Gerechnet wird nur unter Linux (x86_64) mit NVIDIA-Grafikkarte.** Die Bildmodelle liegen nicht im Paket.
- **Am Mac** kannst du mit dem Vorabpaket Mappen und Berichte ansehen, aber nicht rechnen.
- **Die Apps für Mac und iPad** sind nicht neu gebaut. Koppeln mit einem Bild, die Frage vor dem Schliessen und die Angabe zur Augenhöhe am iPad kommen erst mit der nächsten App.

**Geschichte des Repos:** Sie ist mit dieser Fassung nicht umgeschrieben und enthält noch alte Angaben
(Stand 24.12.2026).

## Für die Technik

**Codestand:** `a8cb04d` mit den 211 Patches der 0.4.1 (Baum `2d755d88d59e`), zwei Korrekturen an der Web-Seite und diesem Blatt. Vorgängerin: Tag
`v0.3.77-vorab`.

**Grundlage:** kameras, abholer, haustreue, kette, bericht_pdf und der Runner blender_depth_stage. Ändert sich einer
dieser Teile, gelten die Zahlen unter «Stand am Gerät» nicht mehr.
