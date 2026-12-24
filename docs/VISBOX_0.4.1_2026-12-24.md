# Visbox 0.4.1: Fassungsblatt, Vorabversion (24.12.2026)

**Vorabversion:** Zum Ausprobieren, nicht die «neueste Freigabe». Es gibt ein Paket für Linux und ein Vorabpaket zum
Ansehen am Mac. Die Apps für Mac und iPad bleiben bei 0.3.76.

**Das Wichtigste zuerst:** Die Prüfung der Bilder ist grob. Vergleiche jedes Bild selbst mit deinem Modell, bevor du
es weitergibst. «Grobprüfung gut», früher «bestanden», meint nur Lage und Umriss, nicht jedes Bauteil. Beim Umbau prüft das Urteil nur die neuen Bauteile, den Altbau bitte selbst ansehen.

## Einrichten

Das Blatt LIESMICH-LINUX.txt im Archiv führt durch die drei Schritte. Du brauchst Python 3.11 oder 3.12. Neue
Systeme wie Ubuntu 26.04 bringen es nicht mit; das Blatt nennt den Weg. Hole danach mit `visbox --gewichte` und
`visbox --nur-bausteine` die Modelle und die Bausteine. Ohne sie gibt es kein Bild.

Gib bei der Frage nach den Modellen «1, 2, 7, 10» ein, das sind rund 38 GB. «ja» holt alle, rund 119 GB. Insgesamt
brauchst du rund 50 GB freien Platz.

## Umstieg von 0.3.77 oder 0.4.0

- **Kopiere deine Mappen zuerst.** Der Weg zurück zu einer älteren Fassung ist mit 0.4.1 nicht geprobt.
- **Jede Mappe rechnet einmal neu:** Beim nächsten «Rechnen» entstehen Grundbild, Bild und Urteil neu, weil die Kamera anders steht. Danach nicht mehr. Von selbst rechnet keine Mappe.
- **Alte Bilder behalten ihr altes Urteil,** auch das Wort «bestanden», bis du neu rechnest.
- **Lade offene Browserfenster neu.**
- **Nur wenn du die Visbox mit Kennwort für andere Geräte betreibst** (Anleitung `betrieb/README.md`): Gekoppelte Geräte sehen nur noch Mappen, die du am Rechner selbst geöffnet hast. Öffne sie nach einem Neustart dort einmal. Ein eigenes Kennwort braucht zwölf Zeichen, sonst startet die Visbox nicht im Netz. Umlaute gehen jetzt.

## Was neu ist

Gezählt ab der Vorabversion 0.4.0. Kommst du von 0.3.77, gilt dazu, was im Blatt zur 0.4.0 steht
(`docs/VISBOX_0.4.0_2026-12-24.md`); alles davon ist hier drin.

**Kamera**

- **Dein Haus steht gross im Bild,** auch ohne eigenen Standpunkt. Die Kamera richtet sich nach dem Haus und nicht nach Garage oder Mast, auch beim Rohbau und beim Umbau. Nachbarhäuser lässt sie weg, wenn sie das Material «Bestand» tragen.
- **Freie Sicht:** Verdeckt etwas dicht vor der Kamera das Haus, sucht sie die nächste freie Stelle. Findet sie keine, steht am Bild, was davor steht.
- **«Näher heran»:** Steht das Haus zu klein, sagt es die Visbox, bevor das Bildmodell rechnet, und schlägt einen Standpunkt vor.
- **1,7 m heisst 1,7 m über dem Boden** an der gewählten Stelle, auch am Hang und mit Untergeschoss.
- **Kein schwarzes Bild ohne Erklärung:** Steckt der Standpunkt in einer Mauer oder im Nachbarhaus, sagt es die Visbox. Bilder aus einem Zimmer gehen.
- **Figuren und zweite Szenen** im Modell verschieben die Kamera nicht mehr.

**Prüfung und Bericht**

- **Drei Stufen statt «bestanden»:** «Grobprüfung gut», «Unsicher, bitte ansehen» und «Anderes Haus». Seite, PDF und Knotenansicht sagen dasselbe.
- **Ausgetauschte Bilder:** Tauschst du eine Bilddatei in der Mappe aus, gilt das alte Urteil nicht mehr, und du siehst das neue Bild.
- **Das PDF nennt dieselben Vorbehalte** wie die Seite.

**Material und Modell**

- **Texturen beim Namen:** Holz, Beton und Metall lassen sich je Material wählen, nicht nur je Art von Bauteil.
- **Backstein und Lattung liegen richtig,** auch bei IFC und bei Modellen mit Z nach oben. Die Knotenansicht rechnet mit derselben Hochachse wie die Seite.
- **Kuppeln** haben keinen dunklen Fleck mehr an der Spitze.
- **Bäume und Autos** stehen auch bei Modellen mit Z nach oben auf dem Boden.
- **Fehlende Fenster und Öffnungen** meldet die Visbox beim Laden. Füllt eine Tür die ganze Wand, gibt es keinen falschen Alarm mehr.
- **USD und Collada** finden Bilder, die neben der Datei liegen.
- **Heisst die Datei anders als die offene Mappe,** fragt die Visbox: neue Mappe oder hier ersetzen.
- **Die IFC-Umgebung** lässt sich mit Python 3.11 bis 3.14 einrichten. Das Linux-Paket braucht weiter 3.11 oder 3.12.
- **Anonyme Kopien einer IFC** behalten die Richtung der Wände. Bleibt der Ort lesbar, entsteht keine Kopie.

**Arbeiten**

- **Kein Strich verschwindet still:** Vor dem Wechsel fragt die Visbox. Nach Schliessen oder Absturz bietet sie deine Striche wieder an, auch wenn du die Mappe umbenannt hast.
- **Was du beim Laden tippst,** bleibt in der Mappe, in der du es getippt hast.
- **Beschädigte Mappen gehen auf** und sagen, was nicht stimmt.
- **Lot sagt nach jeder Antwort, ob etwas geändert ist.** Lehnt die Visbox einen Vorschlag ab, versucht es Lot noch einmal oder nennt den Grund.
- **Das Bildmodell Qwen** rechnet jetzt mit dem Linux-Paket.
- **Tiefe und Materialflächen** lassen sich am Bild sichern, zum Beispiel für dein Bildprogramm.
- **Lizenz offen?** Das steht schon bei der Wahl des Bildmodells.
- **Am Handy und am Tablet** musst du nicht mehr seitlich schieben, und ein laufendes Bild steht oben auf der Seite.
- **Mit der Tastatur** erreichst du auch die Parametergruppen.

**Sicherheit**

- **Gekoppelte Geräte** sehen nur deine geöffneten Mappen. Verlierst du eines, sperrt ein neues Kennwort alle Geräte aus, bis du sie neu koppelst (`betrieb/README.md`, «Gerät verloren?»).
- **Fremde Modelle** holen keine Dateien mehr von deinem Rechner ins Bild. Geprüft unter Linux.
- **Andere Geräte im Netz** können die Visbox nicht mehr so leicht blockieren.

## Stand am Gerät

- **Die 0.4.1 ist als Ganzes noch nicht am Gerät geprüft.** Fertige Bilder mit echtem Bildmodell aus dieser Fassung gibt es noch nicht.
- Mit der 0.4.0 entstanden an drei eigenen Projekten 21 Bilder mit echtem Bildmodell. Bei vierzehn stimmten Grossform und Lage, vier zeigten ein anderes Haus und bestanden das Urteil trotzdem, drei waren unbrauchbar. Einzelheiten waren überall teils erfunden. Keines war ohne Nacharbeit zeigbar. Ob die 0.4.1 besser ist, ist noch nicht gemessen.
- Volle Probensammlung kurz vor dieser Fassung, in der Cloud, ohne Grafikkarte und mit nachgestelltem Bildmodell: 26672 Fälle, 26488 grün, 157 übersprungen. 27 sind rot oder brechen ab, alle wegen der Umgebung dort; 26 davon sind mit der 0.4.0 genauso rot. Die letzte kam neu dazu und ist nur bei einem langen Ordnernamen rot. Danach kam noch eine Korrektur der Seitenbreite dazu, geprüft mit den Proben der Web-Seite.
- Zwei Messungen am Gerät, an Bildern von zwei echten Projekten: Die Suche nach einer nach unten verlängerten Hauswand erkannte eines von vier Bildern. Bei Fenstern und Türen trennte die erprobte Messung richtig und falsch nicht. Beides steht unter den Grenzen.
- Eine Mappe aus 0.4.0 rechnete im Versuch genau einmal neu und danach nicht mehr.
- Qwen hat am 23.12. auf dem Linux-Rechner mit den neuen Bausteinen ein Bild gerechnet.

**Noch nicht am Gerät geprüft:**

- die drei Stufen des Urteils an einem der drei echten Projekte
- Kamera und freie Sicht an echten Projekten
- das Vorabpaket am Mac, Safari und die Seite am iPad, auch die Anmeldung mit Umlauten im Kennwort
- fremde Modelle unter Windows

## Bekannte Grenzen

**Bilder und Prüfung**

- **Die Prüfung ist grob und nicht geeicht.** Ein falsches Haus kann «Grobprüfung gut» bekommen, zum Beispiel mit einem zusätzlichen Geschoss an einem hohen Haus oder einer Garage unter einem Teil der Front. Auch ein falsches Dach kann durchgehen.
- **Malt das Bildmodell dein Haus nach unten weiter,** merkt die Visbox es meist nicht. An vier solchen Bildern vom Gerät erkannte die Messung dafür nur eines.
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
- **Teile den Auftragsordner nur mit Leuten, denen du vertraust.**
- **Lade Modelle nur aus vertrauter Quelle,** besonders unter Windows. Benutze nur Bildmodelle, die die Visbox selbst holt.
- **Sieh eine anonyme Kopie an,** bevor du sie weitergibst.
- **Öffnet 0.3.77 eine Mappe einer anderen Person und wählt das Modell neu,** steht deren Name wieder darin, bis eine neuere Fassung speichert.

**Geräte**

- **Gerechnet wird nur unter Linux (x86_64) mit NVIDIA-Grafikkarte.** Die Bildmodelle liegen nicht im Paket.
- **Am Mac** kannst du mit dem Vorabpaket Mappen und Berichte ansehen, aber nicht rechnen.
- **Die Apps für Mac und iPad** sind nicht neu gebaut. Koppeln mit einem Bild, die Frage vor dem Schliessen und die Angabe zur Augenhöhe am iPad kommen erst mit der nächsten App.

## Für die Technik

**Codestand:** `a8cb04d` mit den 211 Patches der 0.4.1 (Baum `2d755d88d59e`), der Korrektur der Seitenbreite und diesem Blatt. Vorgängerin: die
Vorabversion 0.4.0, Stand `a8cb04d`.

**Grundlage:** kameras, abholer, haustreue, kette, bericht_pdf und der Runner blender_depth_stage. Ändert sich einer
dieser Teile, gelten die Zahlen unter «Stand am Gerät» nicht mehr.
