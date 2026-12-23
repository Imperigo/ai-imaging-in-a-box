# Visbox 0.4.0: Fassungsblatt, Vorabversion (24.12.2026)

**Vorabversion:** Zum Ausprobieren, nicht die «neueste Freigabe». Es gibt ein Paket für Linux. Die Apps für Mac und
iPad bleiben bei 0.3.76. Vorgängerin ist die Vorabversion 0.3.77.

**Das Wichtigste zuerst:** Die Prüfung der Bilder ist grob. Vergleiche jedes Bild selbst mit deinem Modell, bevor du
es weitergibst.

## Einrichten

Das Blatt LIESMICH-LINUX.txt im Archiv führt durch die drei Schritte. Du brauchst Python 3.11 oder 3.12. Neue
Systeme wie Ubuntu 26.04 bringen es nicht mit; das Blatt nennt den Weg. Hole danach mit `visbox --gewichte` und
`visbox --nur-bausteine` die Modelle und die Bausteine. Ohne sie gibt es kein Bild.

Gib bei der Frage nach den Modellen «1, 2, 7, 10» ein, das sind rund 38 GB. «ja» holt alle, rund 119 GB. Insgesamt
brauchst du rund 50 GB freien Platz.

## Was neu ist

**Bilder**

- **Die Kamera steht auf dem Boden.** Erkennt die Visbox das Gelände, zählt sie die Augenhöhe ihrer eigenen Kameras ab dort, auch am Hang. Liegt ein Standpunkt von dir unter dem Gelände, rechnet sie nicht, sondern nennt die Zahl, die du eintragen musst.
- **Grosse Häuser rechnen.** Modelle mit mehr als 1300 Bauteilen brechen beim Grundbild nicht mehr ab.
- **Das Haus steht richtig im Ausschnitt,** auch bei Modellen, in denen Z oben ist.
- **Volle Bilder mit Material und Himmel.** Texturen und Himmelsbilder kommen in der Auflösung, die das volle Bild braucht.
- **Karten mit 24 GB:** Das Linux-Paket bringt mit, was das Standard-Bildmodell zum Auslagern braucht. Das kleine Bildmodell rechnet ohne Zusatzangaben.
- **Standpunkt mit der Tastatur:** Standort und Blickziel lassen sich in Metern eintippen.

**Prüfung und Bericht**

- **«Grob geprüft» statt «geprüft».** Seite und PDF versprechen nicht mehr, als die Prüfung weiss.
- **Gemalter Boden vor dem Haus** lässt ein richtiges Bild nicht mehr durchfallen. Solche Bilder heissen «nicht beurteilbar».
- **Fehlende oder kaputte Bilder** gelten nie als bestanden.
- **Prüfbericht als PDF** mit einem Knopf.
- **Alles in einem Befehl:** `visbox --kette` rechnet eine Mappe ohne Rückfrage bis zum PDF.

**Modelle laden**

- **Rhino-Dateien (.3dm) öffnen direkt.** Was dabei verloren geht, steht am Modell.
- **Grosse IFC laden zu Ende.** Die Seite zeigt den Stand in Bauteilen.
- **Materialien aus der IFC** kommen mit Namen an, und mit Farbe, wenn die Datei eine nennt.
- **Fehlende Bauteile** und abgeschnittene Dateien meldet die Visbox beim Laden.
- **Was ist oben?** Die Visbox misst es und schlägt es vor, du bestätigst.
- **Ersetzen löscht nichts:** Das bisherige Modell bleibt in der Mappe. Bei gleichem Dateinamen und anderem Inhalt fragt die Visbox zuerst.

**Arbeiten**

- **Lot antwortet im Browser,** auch bei grossen Graphen. Dafür muss Ollama auf deinem Rechner laufen.
- **Was du getippt hast, gilt:** «Rechnen» nimmt den Text, der im Feld steht. Zwei Fenster überschreiben sich die Einstellungen nicht mehr.
- **Nach einem Absturz** geht es sofort weiter. Kopierte Mappen bleiben getrennt.
- **Meldungen in Klartext:** Fehlt etwas oder ist die Platte voll, steht da, was zu tun ist.
- **Modelle und Bausteine holen:** mit Lizenzhinweis und Prüfsumme. Ein abgebrochener Abruf geht dort weiter, wo er stand.
- **Fremde Webseiten** im selben Browser können in der Visbox nichts mehr starten.
- **Fremde Namen:** Der Name einer anderen Person aus einem Dateipfad steht nicht mehr in deiner Mappe.
- **Urheber genannt:** Die Vermerke zu fremdem Code liegen vollständig bei.

## Stand am Gerät

Stand 23.12.2026, auf einem Linux-Rechner mit NVIDIA-Grafikkarte, mit drei echten Projekten.

- Die Kamera wurde zuletzt an allen drei Projekten nachgemessen. 25 Bilder ohne Bildmodell gerechnet: Das Auge steht über dem Boden. Sechs Standpunkte unter dem Gelände wurden richtig abgelehnt, und mit der genannten Zahl kam jedes Mal ein Bild mit dem Haus.
- Davor stand die Kamera bei zwei der drei Projekte 4,6 bis 8,7 m unter dem Gelände. 18 fertige Bilder zeigten das Haus darum nicht. Das ist der Hauptfund der Probe und in dieser Fassung behoben.
- Danach kam noch eine Verbesserung für Hänge und Vordächer dazu. Mit ihr sind alle 25 Bilder an den drei Projekten neu gerechnet, wieder ohne Bildmodell. Sie sind Punkt für Punkt gleich wie ohne sie. Was sie an Hängen bis 40 % bringt, ist nur an erfundenen Häusern gemessen.
- Fertige Bilder dieser zwei Projekte vom neuen Standpunkt aus gibt es noch nicht. Beim dritten Projekt stimmen Form und Dach, Fenster und Türen sind teils erfunden.
- Volle Probensammlung mit dieser Verbesserung, auf GitHub: 20705 Fälle, 20330 grün, 375 übersprungen, keiner rot. Auf einem zweiten Rechner waren drei davon rot. Sie sind bekannt und waren dort schon vorher rot.
- Vom Laden bis zum PDF einmal ganz gefahren, mit nachgestelltem Bildmodell.
- Das Paket liess sich in einem leeren Ordner für Benutzerdaten installieren. Beim Installieren werden rund 2,8 GB geladen. Am Gerät dauerte das je nach Netz 3 bis 23 Minuten und brauchte 7,6 GB Platz. Mit einem Nutzer am Gerät ist das nicht geprobt.
- Zurück zu 0.3.77: Mappen wanderten zwischen beiden Fassungen hin und her, ohne Verlust, mit nachgestelltem Bildmodell und ohne Mappen aus IFC. In 0.3.77 fehlt danach der Knopf für den Prüfbericht, und die Kamera steht wieder wie früher. Kopiere deine Mappen trotzdem, bevor du wechselst.

## Bekannte Grenzen

**Bilder und Prüfung**

- **Die Prüfung ist grob und nicht geeicht.** Ein falsches Haus kann bestehen, vor allem wenn viel Gelände im Bild ist. Auch ein Haus, das nach unten weitergemalt ist, fällt nicht immer auf.
- **Fenster und Türen kann das Bildmodell erfinden.**
- **Setze den Standpunkt von Hand nahe ans Haus.** Bei verstreuten Bauteilen oder grossem Gelände steht das Haus sonst zu klein oder gar nicht im Bild und bekommt kein Urteil.
- **Die Augenhöhe zählt ab der Unterkante des Hauses.** Bei Keller oder Hang ist das nicht der Boden, auf dem du stehst. Die Visbox lehnt dann ab und nennt die Zahl, die einzutragen ist. Sie kann mehrere Meter betragen.
- **Der Rand des Geländes** kann im Bild zu sehen sein und das Haus teils verdecken.
- **Am steilen Hang:** Ab rund 30 % Neigung talwärts kann das Haus im Vorgabebild klein sein. Setze den Standpunkt dann von Hand. Quer zum Hang kann die Augenhöhe bis zu einem halben Meter abweichen, auch am sanften Hang. Diese Zahl stammt aus erfundenen Szenen, nicht von den drei Projekten.
- **Ist das Gelände im Modell nicht erkennbar,** kann die Kamera weiter zu tief stehen. Dasselbe gilt, wenn du die Geländehöhe von Hand setzt.
- **Alte Mappen rechnen nach dem Wechsel einmal neu.**
- **Tausche geprüfte Bilder nicht von Hand aus.** Das alte Urteil bleibt sonst stehen.
- **Eine Textur gilt je Art von Bauteil,** nicht je Material. Kennt die Datei keine Arten, bekommt das ganze Haus dieselbe.
- **Im PDF** steht zwischen Wert und Schwelle ein Fragezeichen statt des Zeichens für «grösser oder gleich».

**Laden und Bedienen**

- **IFC frisch einrichten braucht Python 3.11 oder 3.12.**
- **Sehr grosse IFC** (rund 340 MB) brauchen 6 bis 8 Minuten. Einen Knopf zum Abbrechen gibt es nicht.
- **«Bauteile fehlen im Modell»** kann falsch sein, wenn eine Tür oder ein Fenster die ganze Wand ausfüllt.
- **«Datei laden …» legt eine neue Mappe an,** wenn die Datei anders heisst als die offene Mappe. Bilder und Skizzen bleiben in der alten.
- **Knotenansicht:** Gib nichts ein, während ein Modell in eine neue Mappe lädt. Lade die Seite danach neu und prüfe den Modellnamen am Knoten, bevor du «Grundlage rendern» wählst. Sonst kann ein Bild vom vorigen Haus unter dem neuen Namen entstehen.
- **Skizzen:** Lege Striche zuerst in die Mappe, bevor du Bild oder Mappe wechselst. Sonst sind sie ohne Warnung weg.
- **Frühere Fassungen eines Modells** bleiben in der Mappe und brauchen Platz. Stürzt der Rechner beim Ersetzen ab, lade das Modell noch einmal.
- **Lot** lehnt eine Bitte um eine Vorschau ab, ohne es klar zu sagen. Bitten um volle Güte legt es zur Bestätigung vor.
- **Am Handy ist die Seite zu breit.**
- **Nur Deutsch.**

**Sicherheit und Weitergabe**

- **Nur am eigenen Gerät benutzen, nicht ins Netz stellen.** Geräte mit Zugang könnten die Visbox blockieren und Dateien ausserhalb der Mappen erreichen.
- **Teile den Auftragsordner nur mit Leuten, denen du vertraust.** Wer dort schreiben darf, kann Dateien ausserhalb überschreiben.
- **Lade Modelle nur aus vertrauter Quelle.** Eine fremde Datei kann ein Bild von deinem Rechner ins Ergebnis holen. Benutze nur Bildmodelle, die die Visbox selbst holt.
- **Gib anonyme Kopien einer IFC nicht weiter.** Der Ort kann als Zahl darin stehen bleiben, und Bauteile können verdreht sein.
- **Öffnet 0.3.77 eine Mappe einer anderen Person und wählt das Modell neu,** steht deren Name wieder darin, bis 0.4.0 speichert.

**Geräte**

- **Gerechnet wird nur unter Linux (x86_64) mit NVIDIA-Grafikkarte.** Die Bildmodelle liegen nicht im Paket.
- **Am Mac** kannst du mit dem Vorabpaket, wenn es beiliegt, Mappen und Berichte ansehen, aber nicht rechnen. Seine Proben sind mit Python 3.11 und 3.15 grün.
- **Das Bildmodell Qwen** rechnet im Linux-Paket noch nicht.

**Kommt in 0.4.1:** das Haus gross im Bild ohne eigenen Standpunkt, eine strengere Prüfung, die Rückfrage vor
verlorenen Strichen, der sichere Mappenwechsel in der Knotenansicht und das Einrichten für IFC mit neuerem Python.

**Geschichte des Repos:** Sie ist mit dieser Fassung nicht umgeschrieben (Stand 23.12.2026).

## Für die Technik

**Codestand:** `a3b8136` mit den Aufträgen A1596, A1609 und A1355. Vorgängerin: Tag `v0.3.77-vorab`.

**Grundlage:** kameras, abholer, glbbox, bericht_pdf und der Runner blender_depth_stage. Ändert sich einer dieser
Teile, gelten die Zahlen unter «Stand am Gerät» nicht mehr.
