# Das Protokoll zwischen iPad-App und HomeStation

**Dieses Blatt ist die Grundlage für die spätere Integration in KosmoOrbit.** Nach der Abgabe
der Arbeit (Januar 2027) wird die iPad-App «Visbox» in KosmoOrbit eingebaut und heisst dann
«KosmoSketch» (Owner-Entscheid 22.09.2026, Nr. 34). Wer sie dort anschliesst, braucht nicht
den Code dieses Repos, sondern das, was über die Leitung geht: welche Wege es gibt, welche
Felder hin- und zurückgehen, welche Zustände eine Antwort haben kann und was ein Fehler ist.
Das steht hier — **gelesen aus dem Code, nicht aus der Absicht.** Was im Code nicht steht,
heisst hier «nicht vorhanden», auch wenn es geplant ist.

Gelesen aus: `oberflaeche/server.py` (Wege, Tür, Antworten), `oberflaeche/rundruf.py`
(Finden im Heimnetz), `src/aiimaging/kopplung.py` (erstes Verbinden),
`src/aiimaging/projekt.py` (Mappe, Standnummer, Kollision, Urteil, Skizzen, Namen),
`src/aiimaging/arbeitsgang.py` (Entwurf, Varianten, Skizze rechnen, Abbrechen). Stand:
22.09.2026, abends (Einheit D-SERVER), nachgeführt nach den Durchsichten der Welle 1
(Skizze auf Unterlage, Zahl nur mit Urteil, Abbruch zwischen Varianten, Kopplungssatz,
Rundruf) und der Welle 2 (23.09.2026: `vorher` und `unterlage_hinweis` je Bild, der Name der
App in der Abweisung, eine während des Laufs verworfene Skizze, die Unterlage der App; gebaut
als Welle 2b, `f8f2a40`) und nachgesehen nach deren Durchsicht (23.09.2026). Die App schreibt
die Wege in `ipad/Visbox.swiftpm/Kern/Wege.swift` ab; `tests/test_ipad_geruest.py` fällt, sobald die Abschrift und der Server auseinanderlaufen.

---

## 1 · Grundsätze

| | |
|---|---|
| Übertragung | Gewöhnliches **HTTP/1.0** (die Vorgabe von `http.server`; nach jeder Antwort schliesst der Server die Verbindung), unverschlüsselt. Kennwort und Bilder gehen lesbar durch das Netz. HTTPS: **nicht vorhanden** — am Server selbst; unterwegs verschlüsselt Tailscale Serve davor (§8, «Unterwegs», Entscheid 63). |
| Adresse | Vorgabe `127.0.0.1` (nur der Rechner selbst). Mit `--im-heimnetz` hört der Server auf allen Adressen (`0.0.0.0`) und druckt beim Start die erreichbare Adresse im Heimnetz — oder den Satz «Adresse im Heimnetz nicht ermittelt — am Rechner nachsehen». |
| Anschluss | Vorgabe **8731** (`--anschluss`). |
| Inhalt | Anfragen und Antworten sind **JSON in UTF-8** (`Content-Type: application/json; charset=utf-8`). Ausnahmen: `GET /` und `GET /koppeln` (HTML) und `GET /bild` (Bildbytes). |
| Anfragerumpf | Bei POST ein JSON-Objekt. Ein leerer Rumpf gilt als `{}`. Ein unlesbarer Rumpf gibt **400** «Die Anfrage war nicht lesbar: …» — und zwar **vor** der Wegprüfung: Ein unbekannter Weg mit kaputtem Rumpf antwortet 400, nicht 404. |
| Fehlerform | Immer `{"fehler": "<Satz>"}` mit einem Zustandscode. Der Satz ist für einen Menschen geschrieben und soll so angezeigt werden. Ausnahme: `POST /api/verbinden` bei falscher Zahl (siehe dort). |
| Zwischenspeichern | Nur `GET /bild` und `GET /koppeln` sagen es ausdrücklich: `Cache-Control: no-store`. |
| Versionskennung des Protokolls | **Nur im Rundruf:** Der TXT-Eintrag trägt `fassung=1` (§8). Keine HTTP-Antwort nennt eine Protokollfassung; die Mappe trägt `schema: "visbox.projekt/v1"`. |
| Abbrechen eines Laufs | `POST /api/abbrechen` (Entscheid 31) — angehalten wird **zwischen zwei Knoten**, siehe §3. |
| Nebenläufigkeit | Seit dem 01.10.2026 bedient der Server jede Anfrage in einem eigenen Faden (`ThreadingHTTPServer`). **Hintereinander laufen trotzdem alle Wege** — unter einer Sperre (`Flaeche.reihe`), in der Reihenfolge wie bisher —, **ausser zweien:** `POST /api/assistent` (wartet auf das Sprachmodell; eigene Sperre «eine Frage zur Zeit») und `GET /api/heim` (liest nur). Während eine Frage denkt, antworten `/api/fortschritt`, die Webseite und die Vermittlung zum iPad sofort; bis dahin hingen sie, bis die Antwort da war. |
| Langsame Leitung | **Der Rumpf eines POST wird vor der Reihe gelesen** (seit A1470), nach der Tür; die Antwort geht erst **nach** der Reihe hinaus (seit A1471). Wer seine Anfrage nicht fertig schickt oder seine Antwort nicht abnimmt, hält darum niemanden sonst auf. Kommt der Rumpf 30 s lang nicht weiter (`ANFRAGE_FRIST_S`, gezählt wird die Stille, nicht die Dauer), kommt **408** «Die Anfrage an <weg> kam nicht vollständig an und wurde nach 30 s ohne Fortschritt beendet.», und derselbe Satz steht im Protokoll. Ein Kopf, der so lange unvollständig bleibt, endet ohne Antwort. Alle Wege, auch die ohne Anmeldung. |
| Viele Verbindungen | **Ohne Anmeldung dürfen höchstens 96 zugleich offen sein** (`LEITUNGEN_HOECHSTENS`, seit A1487), an beiden Servern zusammen. Kommt eine mehr, endet die älteste des Geräts, das am meisten offen hat; eine angemeldete endet nie. **Grenze:** Kommen sehr viele Geräte zugleich, kann es auch dich treffen, solange deine Anfrage noch unterwegs ist. Über Tailscale haben alle dieselbe Adresse; dort weicht die älteste von allen. |

## 2 · Die Tür (Anmeldung)

Jede Anfrage geht durch dieselbe Tür, **auch die nach der Seite selbst.**

* **Ohne Kennwort gestartet** (nur auf `127.0.0.1` zulässig): keine Anmeldung verlangt.
* **Mit Kennwort** (`--kennwort` oder `--kennwort-erzeugen`, Pflicht für jede andere Adresse):
  HTTP-Basic-Anmeldung, `Authorization: Basic base64(<benutzer>:<kennwort>)`.
  * Der Benutzername ist heute `visbox`. **Die App soll ihn nicht fest einbauen**, sondern
    aus der Antwort von `POST /api/verbinden` (Feld `benutzer`) übernehmen — sonst trägt
    KosmoSketch den alten Namen weiter.
  * Das Kennwort ist 32 Zeichen lang, zufällig erzeugt, verglichen in konstanter Zeit.

**Abweisung: 401**, Rumpf `{"fehler": "Nicht angemeldet. Benutzername und Kennwort stehen im
Fenster, in dem <Name> gestartet wurde."}`, Kopf `WWW-Authenticate: Basic realm="<Name>",
charset="UTF-8"`. Nach einer 401 geht **nichts** weiter an die Anfrage. `<Name>` ist der Name
der App aus `Marke.name` (heute «Visbox», nach der Abgabe «KosmoSketch»; in `server.py` die
Konstante `NAME`, ein `"` darin wird im Bereich maskiert) — seit dem 23.09.2026 auch hier und
im Kopf `Server` jeder Antwort; vorher stand an diesen Stellen «Visbox» fest. **Die App soll
den Bereich nicht auswerten**: Er ändert sich mit dem Namen.

**Im Dienstbetrieb** (`--kennwort-datei`, seit 01.10.2026, Befund `auf-214`) lautet der Satz
stattdessen «Nicht angemeldet. <Name> läuft am Heim-PC als Dienst; Benutzername «visbox», das
Kennwort steht dort in der Kennwortdatei (siehe betrieb/README.md).» — ein Fenster gibt es dann
nicht. Die App soll keinen der beiden Sätze auswerten, nur anzeigen.

**Die zwei Ausnahmen, beide nur bei offener Kopplung (`--kopplung` beim Start oder, seit
dem 01.10.2026, `POST /api/kopplung` zur Laufzeit):**

* `POST /api/verbinden` kommt ohne Anmeldung durch, solange an der HomeStation eine Kopplung
  besteht (auch eine verbrauchte oder abgelaufene: Das Gerät bekommt dann den gleichbleibenden
  Ablehnungssatz aus §7). Ohne Kopplung ist auch dieser Weg 401 (oder, ohne Kennwort auf
  `127.0.0.1`, 403 «kein Verbinden offen»). `GET /api/verbinden` gibt es nicht.
* `GET /koppeln` (seit 22.09.2026, Entscheid 26) kommt ohne Anmeldung durch, **nur solange die
  Zahl wirklich gilt** (`kopplung.stand` ist `offen`). Nach Verbrauch, Ablauf oder fünf
  Fehlversuchen ist sie wieder 401. Nur genau dieser Pfad und nur GET — `/koppeln/`,
  `POST /koppeln` und jeder andere Weg bleiben 401.

Bewacht in `tests/test_flaeche_fuer_die_app.py` (die Koppelseite, «und nichts sonst») und
`tests/test_ipad_geruest.py` (die App führt genau diese zwei als `ohneAnmeldung`).

## 3 · Die Wege

### Lesen (GET)

| Weg | Frage | Antwort (200) | Fehler |
|---|---|---|---|
| `/` und `/index.html` | — | Die Webseite (HTML). Die App braucht sie nicht. | — |
| `/api/projekt` | `ordner` (freiwillig; ohne Angabe gilt der beim Start mit `--ordner` gesetzte); `nachsehen=1` (freiwillig, A1544), wenn eine Seite nur nachlädt, was schon offen ist: Die Antwort ist dieselbe, aber es gilt nicht als Öffnen und gibt keine Mappe daneben frei | Die **Sicht** auf das Projekt, siehe §4 | **404** «Kein Projektordner angegeben — …»; **404** mit dem Satz von `projekt.ProjektError` (kein Projekt, unlesbar, unbekanntes Schema) |
| `/api/fortschritt` | — | Der **Laufstand**, siehe §5 | — |
| `/api/boden` | `ordner` (freiwillig), `x`, `y`, `hoehe` (Augenhöhe in Metern), `z` (freiwillig: Höhe eines gespeicherten Auges) | Der **Boden am Punkt** des Grundrisses (A1597), nur gelesen: `{gelaende, z, darauf, abstand_m, naechster, unter}`. `gelaende` ist `da`, `keines` oder `unlesbar`; `z` ist die Höhe, ab der die Augenhöhe zählt; ohne lesbares Gelände die Unterkante des Hauses. `darauf` ist `false` neben dem Gelände, dann nennt `naechster` den nächsten Punkt darauf. `unter` ist die Geländehöhe, wenn das Auge auf der Höhe `z` darunter läge, sonst `null`. Läuft **nebenher** (§1). | **400** ohne Zahlen für `x`, `y` und `hoehe`; **404** ohne lesbare Mappe oder ohne Grundriss |
| `/bild` | `ordner` (freiwillig), `name` (Dateiname relativ zum Projektordner) | Die Bildbytes, `Content-Type` nach Endung: `.png` `image/png`, `.jpg`/`.jpeg` `image/jpeg`, `.webp` `image/webp` | **404** «Es fehlt der Projektordner oder der Bildname.»; **404** wenn der Name aus dem Projektordner herauszeigt (absolut, `..`, Verweis nach draussen), eine andere Endung hat oder die Datei fehlt; **404** «Das Bild liess sich nicht lesen: …» |
| `/koppeln` | — | Die **Koppelseite** (HTML) für einen Browser: ein Zahlenfeld, das `POST /api/verbinden` ruft und im Erfolgsfall Benutzer und Kennwort **einmal** zeigt. Sie trägt nichts aus dem Projekt und lädt nichts nach. Die App braucht sie nicht. | Unangemeldet ohne geltende Zahl: **401** (Tür). Angemeldet ohne geltende Zahl: **404** «Auf dieser HomeStation ist gerade kein Verbinden offen. …» |
| `/api/heim` | — | Die **Startzeilen der Mac-App** (seit 01.10.2026, Plan v0.1.7; aus `aiimaging.heimstand.heimstand`). **Fester Vertrag:** `{"blender": {"da": bool, "satz"}, "grafikkarte": {"frei_gb": number\|null, "satz"}, "assistent": {"stand": "bereit"\|"laedt"\|"fehlt"\|"aus", "modell": str\|null, "satz"}, "satz"}`. `blender.da`: das Programm, das die Kette aufriefe, liegt als ausführbare Datei da — **nur nachgesehen**, nie gestartet, kein `import bpy`. `frei_gb`: freier Grafikspeicher der ersten Karte laut `nvidia-smi` (GB zu 1024 MiB, eine Stelle); `null` heisst **nicht gemessen** (kein `nvidia-smi`, Fehler, keine Zahl). `assistent.stand`: `aus` — Ollama antwortet nicht; `fehlt` — das Modell liegt nicht da oder ist nach Regel 1 nicht zugelassen; `laedt` — es liegt da, aber gerade rechnet ein Bild (Sprach- und Bildmodell passen nicht zugleich auf die Karte), **oder** — seit 01.10.2026, Befund `auf-20261001-218` — das Bildmodell liegt nach einem Lauf noch im Prozess des Servers auf der Karte (ab 1 GB, gemessen an torch, nur wenn torch schon geladen ist; Satz «Das Bildmodell liegt nach dem letzten Lauf noch auf der Grafikkarte …»; bis dahin hiess das «bereit» bei 6,1 GB frei); `bereit` — es antwortet (der Satz sagt, ob es erst geladen wird, einige Sekunden). **Keine Pfade, keine Rechner- oder Gerätenamen, keine Adresse** in der Antwort. Liest nur, lädt nichts, gibt nichts frei — und läuft darum **nebenher** (§1, Nebenläufigkeit). `blender.da` gilt seit 01.10.2026 auch, wenn `AIIMAGING_BLENDER` nur einen Namen trägt (`blender`), der über den Suchpfad gefunden wird — wie die Kette ihn aufruft; bis dahin hiess das «Datei fehlt». | — (jedes Scheitern steht als Satz in der Zeile) |
| `/api/hallo` | — | Seit 13.10.2026 (Entscheid 83), **ohne Anmeldung**, auch hinter einer Weiterleitung ohne Kennwort: `{"visbox": true, "fassung": "<aiimaging.__version__>", "name": "Visbox Heim-PC"}` (Schlüssel und Name aus `NAME`). Kein Rechnername, kein Geheimnis, nicht einmal, ob gerade eine Zahl offen ist. Damit erkennt der Mac bei der Suche einen Heim-PC, siehe §7b. | — |
| `/api/geraete` | — | Seit 20.10.2026 (Owner-Befund an 0.2.11), **mit Anmeldung**: das **Gerätebuch** des Heim-PC (`aiimaging.geraetebuch`) — `{"ipad": {"gekoppelt": bool, "gekoppelt_vor_s": int\|null, "zuletzt_gesehen_s": int\|null, "weg": "direkt"\|"mac"\|null}}`. Vermerkt wird jede angenommene Zahl fürs iPad (Kopf `X-Geraet: ipad`, oder ohne Kopf eine Zahl aus `POST /api/kopplung`; nie eine selbst angeforderte des Mac) und jede **angemeldete** Anfrage mit `X-Geraet: ipad`; `weg` ist `mac`, wenn die Vermittlung des Mac `X-Geraet-Weg: mac` setzt. Zeiten in Sekunden vor der Antwort. Gespeichert in `geraete.json` neben der Kennwortdatei (0600, ganz oder gar nicht geschrieben; Meldungen höchstens einmal je 60 s), ohne Kennwortdatei nur im Speicher. **Kein Kennwort, keine Zahl, kein Name, keine Adresse.** Die Zeile «iPad» am Mac leitet sich daraus ab (`Ipadzeile`, §8b). | **401** ohne Anmeldung |
| jeder andere | — | — | **404** `{"fehler": "Unbekannter Weg: <pfad>"}` |

### Handeln (POST)

| Weg | Anfrage (JSON) | Antwort (200) | Fehler |
|---|---|---|---|
| `/api/verbinden` | `pin` (Zeichenkette, sechs Ziffern; Leerraum am Rand wird entfernt) | `{"verbunden": true, "benutzer", "kennwort", "satz"}` | **403** `{"verbunden": false, "satz"}` bei falscher/abgelaufener/aufgebrauchter/verbrauchter Zahl; **403** `{"fehler": "Auf dieser HomeStation ist gerade kein Verbinden offen."}` |
| `/api/kopplung/anfordern` | — (`{}`) | Seit 13.10.2026, **ohne Anmeldung**: eine Zahl für den Mac, **am Heim-PC gezeigt, nie in der Antwort** — siehe §7b | **429** gedrosselt; **400** Server ohne Kennwort; **413** Rumpf über 1 KiB |
| `/api/anlegen` | `ordner`, `modell` (Pfade **auf der HomeStation**), `name` (freiwillig), `einstellungen` (freiwillig, Objekt) | `{"angelegt": true, "import": {…}}` — der Import-Block, siehe §4 | **400** «Es fehlt der Projektordner oder die Modelldatei.»; **400** mit dem Satz der Bibliothek (Projekt liegt schon da, Import scheitert). *Ein unbrauchbares Modell ist kein Fehler*: Es wird angelegt, und der Befund steht im Import-Block. |
| `/api/einstellungen` | `ordner` (freiwillig), `einstellungen` (Objekt; ein Feld mit `null` wird **entfernt** und gilt dann wieder als Vorgabe) | `{"gespeichert": true, "einstellungen": {…}}` (der ganze neue Satz) | **400** «Kein Projektordner angegeben.» / «Es fehlen die Einstellungen.»; **404** kein Projekt; **400** wenn die Kette damit nicht baut (Satz der Bibliothek) oder ein Feld unbekannt ist («Diese Einstellung kennt das Programm nicht: …») — **dann wird nichts gespeichert**; **400** bei Kollision, siehe §6 |
| `/api/skizze` | `ordner` (freiwillig), `png_base64` (die Zeichnung als PNG, Base64), `ueber` (freiwillig: Bildname, auf den gezeichnet wurde; fehlt er, ist es eine Skizze auf leerem Grund), `bemerkung` (freiwillig), `name` (freiwillig; wird **nicht** Dateiname, sondern geht in die Bemerkung), `schluessel` (freiwillig, seit 22.09.2026: 8–128 Zeichen aus `A–Z a–z 0–9 . _ -`, z. B. eine UUID — gegen Doppelsendung, siehe unten) | `{"abgelegt": true, "skizze": "<dateiname>", "hinweis": "<satz>"}`, mit Schlüssel zusätzlich `"schluessel"` | **400** «Es fehlt der Projektordner oder die Zeichnung.»; **400** Schlüssel in falscher Form; **400** derselbe Schlüssel mit einer **anderen** Zeichnung («…schon mit einer ANDEREN Zeichnung angekommen…», es wird nichts abgelegt); **400** kein gültiges Base64 / kein PNG (erkannt an den ersten acht Bytes) / grösser als **2 MiB** (geprüft **vor** dem Schreiben); **400** Satz der Bibliothek; **400** «Die Zeichnung liess sich nicht schreiben: …» |
| `/api/rechne` | `ordner` (freiwillig), `einstellungen` (freiwillig, Objekt; gelten nur für diesen Lauf; **nur Felder von `baue_kette`**), `trotz_aenderung` (freiwillig, `true`/`false`: auch rechnen, wenn das Modell sich geändert hat), `entwurf` (freiwillig, `true`/`false`, Entscheid 30: höchstens 8 Schritte, **keine** Geometrieprüfung), `varianten` (freiwillig, ganze Zahl 2–8, Entscheid 32: eine Reihe mit den Startwerten `seed`, `seed+1`, …) | **Sofort**: `{"gestartet": true, "schritte_gesamt": <zahl oder null>, "entwurf": <bool>, "varianten": <zahl oder null>}`. `schritte_gesamt` gilt **je Variante** (jede zählt von vorn). Nennen weder Mappe noch Anfrage `schritte`, ist es seit 01.10.2026 die Vorgabe der Kette (`baue_kette`, heute 20) — mit ihr rechnet der Lauf; bis dahin stand dort `null` (Befund `auf-20261001-218`). `null` heisst weiter: unbekannt. Nach dem Lauf gibt der Server den Grafikspeicher seines Prozesses frei, **bevor** der Laufstand «fertig» sagt. Der Lauf selbst geht im Hintergrund; sein Stand kommt über `GET /api/fortschritt`. | **400** «Kein Projektordner angegeben.»; **400** «Gerade beantwortet der Assistent eine Frage. Sprachmodell und Bildmodell passen nicht zugleich auf die Grafikkarte — gerechnet werden kann, sobald die Antwort da ist.» (seit 01.10.2026); **400** «Es läuft schon einer. …» (es gibt **einen** Lauf zur Zeit; Prüfen und Beginnen geschehen seit 01.10.2026 in einem Griff, zwei gleichzeitige Anfragen starten höchstens einen Lauf); **400** vor dem Start, wenn die Form nicht stimmt: `entwurf`/`trotz_aenderung` kein Wahrheitswert («… ist wahr oder falsch …»), `einstellungen` kein Objekt oder mit einem Feld, das `baue_kette` nicht kennt («Diese Einstellung kennt das Programm nicht: …» — so kommen auch Ausführer, Speicher oder Melder nie aus dem Netz in die Bibliothek), `varianten` ausserhalb 2–8 oder keine ganze Zahl (Satz der Bibliothek). Ein Scheitern **während** des Laufs kommt nicht hier, sondern im Laufstand (`fehler`) — auch `entwurf` zusammen mit `einstellungen.qa: true`. |
| `/api/rechne-skizze` | `ordner` (freiwillig), `skizze` (Pflicht: ein Dateiname aus `skizzen[]` der Mappe, **oder eine Liste von 2–8** — dann je Skizze ein Lauf als **Ebenen-Reihe**, Entscheid 32), `anweisung` (freiwillig, Text: was sich am Bild ändern soll; ohne Angabe gilt die `bemerkung` der Skizze), `entwurf`, `trotz_aenderung`, `einstellungen` (wie bei `/api/rechne`) | **Sofort**: `{"gestartet": true, "schritte_gesamt": …, "entwurf": <bool>, "skizzen": [<namen>]}` | **400** wie bei `/api/rechne` (auch «Gerade beantwortet der Assistent eine Frage. …»); **400** ohne `skizze` oder mit etwas, das kein Dateiname ist; **400** `varianten` mitgeschickt (Startwert-Reihen gibt es nur für das Bild aus dem Modell); **400** `anweisung` kein Text. Was die Bibliothek an der Skizze selbst abweist (steht nicht oder doppelt in der Mappe, verworfen, Datei fehlt, keine Anweisung, dieselbe Skizze zweimal in der Liste, seit dem 22.09.2026 auch: die Unterlage `ueber` steht nicht in der Mappe oder ihre Datei fehlt, eines der Bilder ist kein lesbares PNG), kommt **im Laufstand** als `fehler`. |
| `/api/benennen` | `ordner` (freiwillig), **genau eines** von `bild` / `skizze` (der Dateiname, wie er in der Mappe steht), `titel` (**Pflichtfeld**: Text bis 120 Zeichen ohne Zeilenumbruch und ohne Steuerzeichen — seit dem 22.09.2026 auch ohne die Unicode-Trenner U+2028, U+2029 und U+0085; `null` oder leer nimmt den Namen zurück), `von_stand` (freiwillig: die `stand_nr` aus der letzten Sicht) | `{"benannt": true, "eintrag": {…}, "stand_nr": <neue Nummer>}` — der Eintrag, wie er jetzt in der Mappe steht. **Die Datei behält ihren Namen** (Entscheid 19). | **400** «Kein Projektordner angegeben.»; **400** ohne Feld `titel` («Es fehlt der Name …» — ein fehlendes Feld löscht keinen Namen); **400** Satz der Bibliothek (Eintrag unbekannt oder mehrfach, beides oder keines angegeben, zu lang, Steuerzeichen); **400** Kollision mit Zusatz «Die Seite neu laden zeigt den neuen Stand.» — **nicht** wiederholt, siehe §6 |
| `/api/abbrechen` | — (ein `ordner` wird nicht gebraucht: es gibt einen Lauf zur Zeit) | `{"abbruch_verlangt": true, "satz": "Abbruch verlangt. Der Schritt, der gerade rechnet, rechnet zu Ende; danach beginnt keiner mehr. Was fertig ist, bleibt in der Mappe."}` | **400** «Es läuft gerade kein Lauf — es gibt nichts abzubrechen.» |
| `/api/assistent` | `nachricht` (Text, 1–2000 Zeichen), `verlauf` (freiwillig: Liste von höchstens 40 `{"von": "mensch"\|"assistent", "text"}`, Text je bis 4000 Zeichen; eine andere Rolle wird abgewiesen), `ordner` (freiwillig, seit 01.10.2026; ohne Angabe der beim Start gesetzte) | `{"antwort": "<satz>", "vorschlag"?: {"einstellungen": {…}, "varianten": <2–8 oder null>, "saetze": [<zeilen der karte>], "rechenzeit": {"sekunden": <zahl oder null>, "satz"}}}` (seit 01.10.2026, aus `aiimaging.assistent.frage`). **Rechnet nie.** `antwort` ist nur, was das Modell als Antwort schrieb — nie sein Gedankentext. `vorschlag` nur, wenn ein Werkzeug (Standpunkt, Bildauftrag, Varianten) gültig vorschlug; `einstellungen` sind Felder von `baue_kette` (`kamera`, `kamera_modus`, `rahmung`, `augenhoehe`, `bias_grad`, `auge`, `blick_auf`, `brennweite`, `prompt`, `seed`), ein `null` darin **leert** das Feld für diesen Lauf (die Gegenquelle des Standpunkts, damit er nicht zweimal bestellt ist). `saetze` baut der Server aus den geprüften Einstellungen. `rechenzeit.sekunden`: seit 01.10.2026 angesetzt (15 s je Variante plus 4,6 s Wechsel, nach `auf-20261001-218`); `null` hiesse «nicht gemessen». **Seit 01.10.2026 gegen die Mappe:** Ein Standpunkt wird gegen die Einstellungen der Mappe geprüft, über die er sich legt (`{**mappe, **vorschlag}`) — «1,6 m Augenhöhe» gilt bei einer Mappe mit Richtung, eine Brennweite allein bei einer Mappe mit Innenraum wird abgewiesen. Das Sprachmodell erfährt im Systemtext, welche Standpunktangaben die Mappe trägt (nur Kürzel und Zahlen, keine Pfade, kein Raumname) und ihren bisherigen Bildauftrag, mit der Bitte, dessen Gegenstand zu behalten. **Läuft nebenher** (§1); vor der Frage gibt der Server den Grafikspeicher seines Prozesses frei. **Gesamtfrist 240 s** für alle Runden zusammen (vorher 300 s je Runde, bis 900 s; die Mac-App wartet 330 s): Lag bis dahin ein geprüfter Vorschlag vor, kommt er mit dem Zusatz «Die Frist von 240 s ist abgelaufen; …» zurück. | **400** «Es fehlt die Nachricht …», zu lang, Verlauf in falscher Form; **400** «Der Assistent beantwortet gerade eine andere Frage — eine zur Zeit. …» (seit 01.10.2026: eine zweite gleichzeitige Frage wird abgewiesen, nicht gewartet); **400** «Gerade rechnet ein Bild. …» (während eines Laufs fragt der Assistent nicht); **400** «Das Bildmodell liegt nach dem letzten Lauf noch auf der Grafikkarte und liess sich nicht freigeben. …» (seit 01.10.2026); **400** Sprachmodell nach Regel 1 nicht zugelassen; **400** «Ollama lehnte die Anfrage ab (Zustand …). Den Grund nennt das Protokoll von Ollama am Heim-PC.» (seit 01.10.2026 **ohne** den Satz von Ollama — er nannte Pfade unter `~/.ollama`); **400** «Der Assistent hat in 240 s keine Antwort gefunden — …» (Gesamtfrist abgelaufen, ohne Vorschlag); **503** «Ollama antwortet nicht — …» oder «Ollama brach die Antwort ab — …» (halbe Antwort, seit 01.10.2026; vorher ein Absturz der Anfrage). Ein abgewiesener Werkzeugaufruf ist **kein** Fehler: Er steht als «Nicht übernommen: …» in `antwort`. |
| `/api/assistent/anwenden` | `vorschlag` (Pflicht: der `vorschlag` aus `/api/assistent`; gelesen werden nur `einstellungen` und `varianten`), `ordner` (freiwillig, wie bei `/api/rechne`) | **Wie `/api/rechne`**: `{"gestartet": true, "schritte_gesamt", "entwurf", "varianten"}`. Vorher wird der Vorschlag **neu geprüft** (nur, was ein Werkzeug hätte vorschlagen können; der Standpunkt seit 01.10.2026 gegen die Einstellungen der Mappe) und das Sprachmodell **entladen** (`keep_alive: 0`; antwortet Ollama nicht, ist nichts zu entladen); dann startet derselbe Weg wie `/api/rechne`. | **400** Vorschlag fehlt, ist leer oder trägt Felder, die der Assistent nie vorschlägt (z. B. `qa`, `qa_schwelle`, `backbone`) — **dann wird weder entladen noch gerechnet**; **400** «Gerade beantwortet der Assistent eine Frage. …» (seit 01.10.2026, **vor** dem Entladen — eine laufende Frage verliert ihr Modell nicht); **400** Standpunkt widerspricht der Mappe (z. B. «Standpunkt zweimal bestellt …»; bis dahin erst am Blender-Knoten); **400** Entladen scheiterte oder Ollama brach dabei ab (dann wird nicht gerechnet); sonst **dieselben Fehler wie `/api/rechne`** («Kein Projektordner angegeben.», «Es läuft schon einer. …», Varianten ausserhalb 2–8). |
| `/api/kopplung` | — (seit 01.10.2026, Owner-Entscheid 63). **Nur angemeldet** — keine Ausnahme an der Tür. | `{"zahl": "<sechs Ziffern>", "gilt_noch_s": 600, "satz"}` — öffnet eine **neue** Kopplung nach denselben Regeln wie `--kopplung` (§7); eine noch offene wird geschlossen und ersetzt. Danach geht `POST /api/verbinden` mit dieser Zahl ohne Anmeldung durch. Die Zahl steht nur in dieser Antwort, nie im Fenster oder Protokoll des Servers. | **401** ohne Anmeldung; **400** «<Name> läuft ohne Kennwort — es gibt nichts, was eine Zahl übergeben könnte. …» |
| jeder andere | — | — | **404** `{"fehler": "Unbekannter Weg: <pfad>"}` |

**Was beim Rechnen einer Skizze an den Nachrender geht** (seit dem 22.09.2026): **die Skizze
auf ihrer Unterlage**, nicht die Skizze allein. Die Unterlage ist das Bild, das die Mappe an der
Skizze unter `ueber` führt; fehlt `ueber`, ein neutrales Grau (128, 128, 128). Verrechnet wird
mit dem **Alphakanal** (durchsichtig heisst Unterlage, halb deckend heisst halb). Die Grösse ist
die der Unterlage, die Skizze wird Blatt auf Bild abgebildet; bei anderem Seitenverhältnis wird
gestreckt, und das Bild sagt es (`herkunft.unterlage.gestreckt`). Die App zeigt die Unterlage
seit der Welle 2b nach derselben Regel (unten); ob es am Gerät deckungsgleich aussieht, ist
**unbestätigt**. Ohne
Unterlage bleibt die Grösse der Skizze. *Befund dazu:* Bis dahin ging die Zeichnung allein
hinein, und die Bildstufe (die das Ausgangsbild ohne Alpha liest) machte aus dem durchsichtigen
Grund **Schwarz** — das Bild, auf das gezeichnet war, kam nie an.

**Was die App schickt — die Unterlage in der App (gebaut in der Welle 2b, `f8f2a40`,
23.09.2026; auf dem Mac übersetzt ohne Warnung, am Gerät unbestätigt).** Bis zum Stand
`edbdcad` zeigte die App keine Unterlage und parkte jede
Skizze **ohne `ueber`**; jede Skizze aus der App wurde darum auf Grau gerechnet (das Bild sagt es
seither selbst, `unterlage_hinweis`, §4). Bis zum 23.09.2026 stand hier ausserdem «Die App muss
dafür nichts ändern» — das stimmte nur für die Webseite, die `ueber` schon mitschickt. Jetzt:

* **Legen.** In der grossen Bildansicht steht «Darauf skizzieren» (`Bilder/Daraufskizzieren.swift`;
  das Wort steht auf keinem Blatt und ist gesetzt). Der Knopf holt das Bild über `GET /bild` —
  oder nimmt die Grafik, die das Bildband unter demselben Namen und derselben Zeit schon hat —,
  legt es unter die Ebenen, stellt das Seitenfeld auf «Ebenen» und schliesst die Ansicht. **Ein
  Bild, das nicht geladen ist, wird nicht gelegt** (sonst ginge ein Name als `ueber` hinaus,
  während das Blatt leer aussieht); der Satz sagt, warum nicht.
* **Zeigen.** Die Unterlage liegt unter allen Zeichenflächen, **blattfüllend und bei anderem
  Seitenverhältnis gestreckt** — so, wie `setze_auf_unterlage` die Skizze auf das Bild abbildet
  (Blatt 1536 × 1024 auf das ganze Bild). Ob gestreckt wird, rechnet der Kern mit der Regel des
  Servers nach (`Blattunterlage.gestreckt`: mehr als ein Prozent Abweichung im
  Seitenverhältnis; lässt sich die Grösse des Bildes nicht lesen, heisst es **nicht bekannt**,
  nicht «nein»), und die Ebenentafel sagt es. Die Regel ist eine **Abschrift**;
  `tests/test_app_abschrift_server.py` hält sie gegen den Server (seit dem 23.09.2026: der
  Server wird gefahren, die Swift-Zeilen werden gelesen und ausgewertet — eine Schwelle, die
  sich auf einer Seite verschiebt, fällt dort). Beim Schieben und Zoomen folgt sie der gewählten
  Fläche. Der Titel über dem Blatt lautet dann «Skizze über <Name> · <Ebene>».
* **Keine Ebene.** Die Unterlage steht als **unterste Zeile** der Ebenentafel, mit dem Namen des
  Bildes, ein- und ausblendbar und entfernbar, aber nicht wählbar. Sie wird nicht radiert (sie
  ist keine Zeichenfläche), nicht ins PNG gemalt und nicht mitgeschickt — der Server hat das
  Bild. Sie zählt nicht zur Höchstzahl der Ebenen, nicht zu «Geht mit», nicht zur
  Leer-Prüfung und ist nie eine Variante: **Liegt nur die Unterlage und ist nichts gezeichnet,
  geht nichts hinaus**, mit dem Satz «Auf «<Name>» ist noch nichts gezeichnet — die Unterlage
  allein geht nicht hinaus.»
* **`ueber` geht genau dann mit, wenn eine Unterlage liegt und sichtbar ist** (Entscheid 7,
  «gerechnet wird, was sichtbar ist», auf die Unterlage angewandt): **Eine ausgeblendete
  Unterlage geht nicht mit** — wer sie ausblendet, sieht die Striche auf dem leeren Blatt, und
  genau das wird gerechnet (auf Grau). Die Tafel sagt es in einem Satz. Bei «Drei Ebenen» trägt
  jede Variante dieselbe Unterlage.
* **Nur in der eigenen Mappe.** Die Unterlage merkt sich die Mappe (`ordner`), aus der sie kam.
  Würde in eine andere abgelegt, lehnt die App **ab, mit Satz**, statt auf Grau auszuweichen:
  Dort gibt es das Bild nicht, und der Server wiese die Skizze erst beim Rechnen ab.
* **Geparkt überlebt sie den Neustart.** Das Parkfach schreibt `ueber` in den Eintrag auf der
  Platte, und aus dem Fach geht es mit der Skizze hinaus (`Anfragen.skizze(_:png:anmeldung:)`).
  Die Unterlage **auf dem Blatt** dagegen überlebt einen Neustart nicht — wie die Striche selbst.

Die Regeln stehen im Kern (`ipad/Visbox.swiftpm/Kern/Blattunterlage.swift`: `Blattunterlage`,
`Unterlagenangabe`, `Ablageplan`; `Parkfach.parke(_:ueber:ordner:jetzt:)`) und sind in
`BlattunterlageTests` bewacht, bis zum Weg Stapel → Parkfach → Neustart → Anfrage. Die App-Seite
(Laden, Zeigen, Tafel, Knopf) ist SwiftUI/UIKit: hier nicht übersetzt, auf dem Mac übersetzt
(Prüfstrecke, Lauf 5 für `6e267d7`), am Gerät nicht bedient.

**«In die Mappe legen»** steht seit dem 23.09.2026 unten im Seitenfeld (Blätter «Main» und
«MainHoch», `Leiste/Mappenknopf.swift`), unter beiden Reitern, und nicht mehr in der
Verbindungszeile.

**Das Eingangsbild** liegt in der Mappe unter `eingang/<stamm>-<prüfsumme>.png`, die Prüfsumme
aus dem Skizzennamen (seit dem 23.09.2026; vorher `eingang/<stamm>.png`, und zwei Skizzen mit
gleichem Stamm aus verschiedenen Unterordnern überschrieben sich in einer Ebenen-Reihe — beide
Ebenen rechneten auf der zweiten Zeichnung). Der Name steht am Bild unter
`herkunft.unterlage.eingangsbild`; die App braucht ihn nicht.

**Zum Ablegen einer Skizze:** Der Dateiname entsteht aus der Uhrzeit (`skizze-JJJJMMTT-HHMMSS.png`,
Weltzeit), nie aus dem Wunsch des Geräts. **Er ist eindeutig** (seit 22.09.2026): Kommt in
derselben Sekunde eine zweite, heisst sie `skizze-…-2.png`, `-3.png` usw.; geschrieben wird nur
eine Datei, die es noch nicht gibt. *Befund dazu:* Bis dahin überschrieb die zweite Skizze einer
Sekunde die erste still, und die Mappe nannte zweimal dieselbe Datei.

Der `hinweis` sagt heute immer: *«Abgelegt, aber NICHT gerechnet: Die Zeichnung liegt in der Mappe
und wartet, bis jemand «Rechnen lassen» wählt. Auf dem Vorgabe-Bildmodell kommt sie dabei nicht an
(gemessen, auf-20260919-123) — das Bild trägt dann den Hinweis «Skizze nicht angekommen».»* —
**eine abgelegte Skizze ist keine gerechnete**, und nichts rechnet von selbst (Entscheid 11).

**Der Schlüssel gegen Doppelsendung.** Schickt das Gerät denselben `schluessel` zweimal (weil die
Antwort beim ersten Mal nicht ankam), geht **dieselbe Antwort** noch einmal hinaus, und es entsteht
**keine zweite Datei**. Derselbe Schlüssel mit einer anderen Zeichnung (verglichen am SHA-256 der
PNG-Bytes) wird abgewiesen. Eine gescheiterte Ablage merkt sich den Schlüssel nicht — die
Wiederholung versucht es noch einmal. **Grenze, und sie gehört hierher:** Der Server merkt sich die
Schlüssel **im Arbeitsspeicher** (die letzten 512). Nach einem Neustart erkennt er keinen wieder,
und eine Wiederholung legt dann eine zweite Datei an. Dauerhaft wäre er erst, wenn die Mappe ihn an
der Skizze führte (`projekt.vermerke_skizze`) — offener Posten an den Kern. Ohne Schlüssel schützt
nichts.

Wer ihn schickt, und wann er wechselt:

* **Die App** schickt ihn aus dem **Parkfach** (`Kern/Parkfach.swift`, `Kern/Anfragen.swift`:
  `Anfragen.skizze(_:png:anmeldung:)`, bewacht in `AnfragenTests.testDieSkizzeAusDemFachTraegtIhrenSchluessel`).
  Jede geparkte Skizze hat ihren eigenen Schlüssel und behält ihn bei jeder Wiederholung.
* **Der Zustand «ungewiss»** gehört der App, nicht der Leitung: Eine Skizze ist dort
  `ungewiss`, wenn schon Bytes hinaus waren und keine Antwort kam, oder wenn die App mitten im
  Senden beendet wurde. Ging ihr Schlüssel mit, schickt die App sie **von selbst** noch einmal
  (höchstens `Parkfach.selbstHoechstens`-mal) — der Schlüssel macht aus der Wiederholung die
  Frage «liegt sie drüben?». Ohne Schlüssel entscheidet ein Mensch. Die Grenze oben gilt auch
  hier: Nach einem Neustart des Servers entsteht bei der Wiederholung doch eine zweite Datei.
* **Die Webseite** schickt seit dem 22.09.2026 je Zeichnung einen, und **jeder neue Strich**
  (auch mit dem Radierer) macht daraus eine neue Zeichnung mit neuem Schlüssel. Ein zweiter
  Klick auf «In die Mappe legen» ohne neuen Strich schickt denselben. **Ein Strich ist erst,
  was sich bewegt** (seit dem 23.09.2026): Ein Tipp ohne Bewegung ändert weder Zeichnung noch
  Schlüssel. Wird die Tafel durch eine andere Unterlage geleert (auch eine gleich grosse), vergisst
  die Seite Zeichnung und Schlüssel; ein neues Laden der Mappe (nach jedem Lauf) leert sie nicht
  mehr. Kam das Bild unter der Tafel nicht (`error`), sagt die Seite es und versucht denselben
  Namen beim nächsten Laden der Mappe neu, ohne die Tafel zu leeren (seit dem 23.09.2026; bis
  dahin blieb es unter diesem Namen leer, bis eine andere Unterlage gewählt wurde). *Befund dazu:* Bis dahin
  galt der Schlüssel bis zum Leeren der Tafel; eine nach verlorener Antwort ergänzte Zeichnung
  ging mit dem alten hinaus und wurde als «andere Zeichnung» abgewiesen.

**Zum Abbrechen:** Die Kette fragt **vor jedem Knoten** (`kette.fuehre_aus(abbrechen=…)`). Der
Knoten, der gerade rechnet — ein Blender-Lauf, eine Bildstufe —, rechnet zu Ende; danach beginnt
keiner mehr und **keine weitere Variante**. Was fertig ist, bleibt in der Mappe (Entscheid 14), der
Lauf steht dort mit `abgebrochen: true`. Kommt der Wunsch erst nach dem letzten Knoten, lief der
Lauf regulär zu Ende: Dann steht im Laufstand `abbruch_verlangt: true`, aber `ergebnis.abgebrochen:
false` — **verlangt ist nicht gewirkt.**

**In einer Reihe wird auch zwischen zwei Varianten gefragt** (seit dem 22.09.2026). Kommt der
Wunsch während des letzten Knotens von Variante *i*, rechnet diese zu Ende, und Variante *i+1*
**beginnt nicht mehr**: `ergebnis.abgebrochen: true`, `ergebnis.varianten_nicht_begonnen` zählt
die nicht begonnenen. In der Mappe steht der Lauf von Variante *i* mit `abgebrochen: false` (er
lief ja zu Ende) und `varianten_nicht_begonnen: <zahl>`. *Befund dazu:* Bis dahin begann die
nächste Variante trotzdem und wurde erst vor ihrem ersten Knoten angehalten — mit einem leeren
Lauf in der Mappe.

**Ohne bestellten Standpunkt** (seit dem 07.10.2026; in der Antwort seit dem 08.10.2026): Nennt weder
die Mappe noch der Aufruf `kamera`, `auge`/`blick_auf` oder `innenraum`, rechnet der Lauf frontal von
Süden (`kamera: "s"`, wie der Abholer). Dann steht im Ergebnis `standpunkt_vorgabe: {kamera, satz}` —
der Satz ist für einen Menschen geschrieben und kann so gezeigt werden. War ein Standpunkt bestellt,
ist das Feld `null`. Seit dem 08.10.2026 trägt es zusätzlich `zeile` — die kurze Zeile unter dem
Bild («Kein Standpunkt bestellt — von Süden gerechnet.», Entscheid 73) —, und dasselbe steht **am
Bildeintrag in der Mappe** (`herkunft.standpunkt_vorgabe`); die Sicht gibt die Zeile je Bild als
`standpunkt_vorgabe` aus (§4).

**Zum Pfad `ordner`:** Er ist ein Pfad **auf der HomeStation**. Die App kennt ihn nur, wenn sie
ihn gesagt bekommt; wurde der Server mit `--ordner` gestartet, kann sie ihn weglassen. Ein Weg,
auf dem die App die Projekte der HomeStation auflisten könnte: `GET /knoten/mappen` (nur Namen).

**Ein gekoppeltes Gerät öffnet nur bekannte Mappen** (seit A1471). Nennt es unter `ordner`, beim
Lesen oder beim Schreiben, etwas anderes, kommt immer dieselbe Antwort, gleich ob dort etwas liegt:
**404** «Das liegt in keiner bekannten Mappe. Ein gekoppeltes Gerät öffnet nur, was in den Mappen am
Heim-PC liegt. Öffne die Mappe am Heim-PC selbst, dann findet sie auch dieses Gerät.» Geprüft wird
`ordner` für alle Wege an derselben Stelle (`Flaeche._nur_mappen_lesen`, `_nur_mappen_schreiben`).

* **Bekannt** sind die Mappen aus `GET /knoten/mappen`: die vom Start, die zuletzt geöffnete und die im
  Ordner für neue Mappen. Mappen im selben Ordner daneben zählen nur neben der vom Start und neben der
  offenen, solange diese **am Rechner selbst** geöffnet wurde; öffnet ein Gerät eine Mappe, gibt das ihre
  Nachbarn nicht frei. Dazu jede, die am Rechner selbst geöffnet wurde, bis der Server neu startet. `..` und Verweise werden vorher aufgelöst. Ein
  Verweis, den der Besitzer selbst **neben** seine Mappen legt, macht die Mappe dahinter bekannt.
* **Ein Gerät** ist jede Anfrage über eine Weiterleitung (Tailscale Serve), über den Zuhörer im
  Heim-WLAN oder von einer anderen Adresse. Am Rechner selbst (`127.0.0.1` oder seine eigene
  Adresse, ohne Weiterleitung) öffnet die Fläche jede Mappe wie bisher. Ein SSH-Tunnel zählt als
  «am Rechner».
* Dasselbe **404** gibt es für andere Pfade ausserhalb der bekannten Mappen: `modell`
  (`/api/anlegen`) und `context.ply` und `context.verortung` in der Szene eines Auftrags
  (`/bruecke/jobs`; dort gilt auch die Auftragsablage). Die Pfade in den Einstellungen
  (`kette.EINGABEDATEIEN`, etwa `umgebung_hdr`) setzt ein Gerät gar nicht. Eine **neue** Mappe legt ein Gerät darum nicht mehr über `/api/anlegen` an,
  sondern mit «Datei laden …» (`/knoten/modell-laden`).
* `cameras[].name` wird zum Ordner der Bilder. Von einem Gerät gilt darum nur ein reiner Name (kein
  `/`, kein `\`, keine Steuerzeichen, höchstens 100 Zeichen), sonst **400** mit Satz.
* Ist das Modell in der Mappe ein Verweis nach draussen, geht es an kein Gerät (**404** mit Satz). Ein
  Modell, dessen Ort die Projektdatei selbst ausserhalb nennt, geht hinaus wie bisher: So legt nur der
  Rechner selbst Mappen an.

## 4 · Die Sicht auf ein Projekt (`GET /api/projekt`)

| Feld | Inhalt |
|---|---|
| `name` | Anzeigename des Projekts |
| `ordner` | Der angefragte Ordner, wie angegeben |
| `stand_nr` | Die Standnummer der Mappe (§6), seit 22.09.2026; `null` bei einer Mappe, die sie noch nicht führt. Als `von_stand` an `POST /api/benennen` zurückschicken. |
| `modell` | `{pfad, stand, grund, einlass}` — `stand` ist einer aus `unveraendert`, `veraendert`, `fehlt`, `nicht_pruefbar` (**weder ja noch nein**); `grund` ist ein Satz |
| `import` | Der Import-Block, unverändert aus der Mappe: `status`, `weg`, `glb`, `format`, `treue`, `hochachse`, `hochachse_steht_fest`, `hinweise`, `grund`, `naechster_schritt`, `raeume` |
| `einstellungen` | Was gesetzt ist (nur Gesetztes; Vorgaben stehen in `bedienfelder`) |
| `knotenbaum` | Je Knoten `{id, art, eingaenge, params}`, in Rechenreihenfolge; leer ohne umgewandelte Geometrie |
| `knotenbaum_fehler` | `null` oder ein Satz, warum die Kette mit diesen Einstellungen nicht baut |
| `bedienfelder` | Je Feld `{name, vorgabe, wert, gesetzt, knoten, wirkt_auf}`; `wirkt_auf` ist `knoten`, `bau` oder `unbekannt` (**die dritte Antwort**) |
| `bilder` | Je Bild siehe unten |
| `skizzen` | Unverändert aus der Mappe: je `{skizze, ueber, erzeugt, stand, bemerkung, ergebnis, titel}`; `stand` ist `offen`, `gerechnet` oder `verworfen`; `ergebnis` ist `null`, solange nichts daraus wurde (sonst der Bildname); `titel` ist der eigene Name oder `null` (ältere Einträge führen das Feld nicht) |
| `grundriss` | `{bbox, grund, schrumpfung}`; `bbox` ist `null`, wenn sich nichts lesen liess — dann sagt `grund` warum |
| `laeufe` | Die Läufe, unverändert aus der Mappe (je `status`, `gerechnet`, `cache_treffer`, `gescheitert`, `dauer_s`, `error`, `modell_stand`, `bilder_vermerkt`, `modus_abweichungen`, `modus_ungemessen`, `messungen`, `angaben`, seit 22.09.2026 auch `abgebrochen`, `abgebrochene_knoten`, `entwurf`, `variantengruppe`, `skizze`, `varianten_nicht_begonnen`). `status` kann `abgebrochen` sein. `varianten_nicht_begonnen` ist `null` ausserhalb einer Reihe, sonst die Zahl der Varianten, die **nach diesem Lauf** nicht mehr begannen (0, wo es weiterging); ältere Läufe führen das Feld nicht. Ihr Innenleben ist hier nicht weiter beschrieben. |
| `formate` | Welche Modellformate der Import kennt |

**Je Bild** (`bilder[]`): `{bild, schicht, zeichen, satz, erzeugt, herkunft, vorhanden, basis,
score, schwelle, titel, entwurf, variantengruppe, vorher, hinweise, skizze_nicht_angekommen,
skizze_hinweis, unterlage_hinweis, standpunkt_vorgabe, augenhoehe_satz}` (`score` bis `skizze_hinweis` ohne
`vorher` seit dem 22.09.2026; `vorher` und `unterlage_hinweis` seit dem 23.09.2026;
`standpunkt_vorgabe` seit dem 08.10.2026; `augenhoehe_satz` seit A1597).

* `zeichen` ist **einer von vier** Werten: `bestanden`, `durchgefallen`, `nicht-gemessen` und
  (seit dem 08.10.2026) `nicht-beurteilbar`. In der Mappe steht dasselbe als
  `geometrie_bestanden: true | false | null`. **`null` heisst nicht gemessen — nie «in Ordnung»
  und nie «nicht bestanden».** Die App führt es als eigenen Fall
  (`Urteil.nichtGemessen`, `ipad/Visbox.swiftpm/Kern/Urteil.swift`); ein unbekanntes Zeichen wird
  dort **nicht** geraten.
* `nicht-beurteilbar` (Entscheid 70, Blatt 16): **gemessen, aber ohne Urteil**, weil das Haus
  weniger als 20 % des Bildes füllt und der Gesamtwert dort nicht anwendbar ist. Der Server setzt
  es, wenn `geometrie_bestanden` `null` ist **und** `herkunft.messung.gesamtwert_anwendbar`
  ausdrücklich `false` (nie bei einem fehlenden Feld, nie bei einem Entwurf); sonst bleibt es
  `nicht-gemessen`. Kein viertes Urteil: In der Mappe steht `null`, und die App liest es als
  `Urteil.nichtGemessen` mit eigenem Wort (`Zeichenart.nichtBeurteilbar`, «NICHT BEURTEILBAR»,
  Ton und Strich wie «nicht gemessen»). `satz` ist die Begründung der Prüfung («Nicht beurteilbar
  — das Haus füllt nur …»). Ein älterer Server schickt es nie; eine ältere App zeigt es als
  «ZEICHEN UNBEKANNT», ebenfalls gestrichelt in Gelb.
* `herkunft.messung.gesamtwert_anwendbar` (seit dem 08.10.2026): `true`, `false` oder `null` —
  aus der Prüfung, die das Urteil fällte (oder die gerechnet, aber nicht geurteilt hat). `null`:
  keine Prüfung (Entwurf), oder eine, die das Feld nicht meldet; ältere Einträge führen es nicht.
* `augenhoehe_satz` (seit A1597): ab welcher Höhe die Augenhöhe zählt, gebildet aus
  `herkunft.augenhoehe_ab` (`{z, abstand_m, bezug, ueber_m}`). **`null`** bei älteren Bildern und
  ohne erkanntes Gelände. Webseite und PDF zeigen ihn, die App noch nicht.
* `kurz`, `standpunkt_satz`, `naeher` (seit dem 23.12.2026, A1588): nur da, wenn es etwas zu sagen gibt.
  `kurz` ist der Grund, warum das Bild kein Urteil hat, in einem Satz; `standpunkt_satz` sagt, was die
  Kamera der Vorgabe tat; `naeher` ist `{auge: [x, y], ziel: [x, y]}` im Grundriss in Metern.
  `standpunkt_richtung` ist der Buchstabe der gezeigten Richtung (`N`, `O`, `S`, `W`), wenn sie auswich.
* `standpunkt_vorgabe` (seit dem 08.10.2026, Entscheid 73): die Zeile «Kein Standpunkt bestellt —
  von Süden gerechnet.», gelesen aus `herkunft.standpunkt_vorgabe.zeile` (dort `{kamera, satz,
  zeile}` wie im Ergebnis von `POST /api/rechnen`, §3). **`null`**, wenn ein Standpunkt bestellt
  war, bei älteren Einträgen ohne das Feld und bei allem, was keine Zeile ist — dann steht unter
  dem Bild nichts. Eine Auskunft, kein Vorbehalt: Webseite und App zeigen sie direkt unter dem
  Bild, ohne Warnzeichen und ohne Urteilsfarbe; die Webseite mit dem Verweis «Standpunkt setzen»
  zum Abschnitt «Standpunkt» (Grundriss), die App ohne Verweis (sie hat noch keine Ansicht dafür).
* `satz` ist der Satz zum Zeichen; bei «nicht gemessen» der Grund aus der Herkunft des Bildes.
* `schicht` ist `geometrielayer` oder `ai-imaging-layer`.
* `vorhanden` ist `true`, `false` (die Mappe nennt das Bild, die Datei fehlt) oder `null`
  (nicht gefragt).
* `basis` ist das **geerbte** Urteil eines Bildes der zweiten Stufe — ein eigenes Feld, nie in
  `zeichen` gemischt.
* `score`, `schwelle`: **die Zahl zum Zeichen** (Entscheid 16) aus der Prüfung, die das Urteil
  gefällt hat — endliche Zahlen oder `null`. **`null` heisst nicht gemessen, nie 0**; auch bei
  älteren Einträgen, die die Felder nicht führen, und bei allem, was keine endliche Zahl ist.
  **Nur bei `zeichen` `bestanden` oder `durchgefallen`** (seit dem 22.09.2026): Hat die Prüfung
  gerechnet, aber nicht geurteilt (Maskenweg fehlt), sind beide `null`, und der gemeldete Wert
  steht in der Herkunft unter `herkunft.messung.score` / `herkunft.messung.schwelle`. Die Sicht
  unterdrückt die Zahl ohne Urteil auch bei einer älteren Mappe, die sie noch trägt. *Befund
  dazu:* Neben «nicht gemessen» las sich die Zahl wie eine Messung.
* `herkunft.unterlage` (nur bei einem Bild aus einer Skizze, seit dem 22.09.2026):
  `{bild, eingangsbild, breite, hoehe, gestreckt, grund}` — worauf die Skizze gesetzt wurde
  (`bild` ist `null` ohne Unterlage), die Datei, die der Nachrender bekam (relativ zur Mappe),
  und ob gestreckt wurde. Siehe «Was beim Rechnen einer Skizze an den Nachrender geht» in §3.
* `titel`: der eigene Name (Entscheid 19) oder `null` — dann gilt der Name nach der Zeit (`bild`).
* `entwurf`: `true` für ein Bild aus einem Entwurfslauf (Entscheid 30), `false` sonst, `null` bei
  älteren Einträgen. **Kein viertes Zeichen:** Ein Entwurf hat `zeichen: "nicht-gemessen"`, und
  `satz` beginnt mit «Entwurf — nicht geprüft». Das blaue Zeichen entsteht an diesem Feld.
* `variantengruppe`: `{id, art, nummer, von, seed | skizze}` für ein Bild aus einer Reihe
  (`art` ist `startwerte` oder `ebenen`), sonst `null`.
* `vorher` (seit dem 23.09.2026): **das Bild, über das skizziert wurde** — der Name, wie er
  unter `bilder[].bild` steht, gelesen aus `herkunft.unterlage.bild`. **Nur der Name eines
  Bildes dieser Mappe**: Er steht unter `bilder`, die Datei liegt im Projektordner (so, wie
  `GET /bild` sie ausliefert), und er ist nicht das Bild selbst (jede der drei Bedingungen
  bewacht über `GET /api/projekt`, die letzte seit dem 23.09.2026). **Sonst `null`** — ohne
  Unterlage gezeichnet (auf Grau), kein Bild aus einer Skizze, ein älteres Bild ohne
  `herkunft.unterlage`, die Unterlage ist nicht (mehr) zu haben. **Nie ein Pfad.** Die App holt
  die Bytes über `GET /bild` unter genau diesem Namen (Entscheid 17: Vorher und Nachher); die
  Webseite nimmt es für Nebeneinander und Wischregler.
* `hinweise`: die Hinweise der Bildstufe (`herkunft.messung.hinweise`) als Liste von Sätzen;
  `[]` heisst gemessen und ohne Hinweis, **`null` heisst nicht gemessen**. Seit dem 23.09.2026
  hängt der Server **hinten** den Satz aus `unterlage_hinweis` an, **wenn** es einen gibt und
  die Liste nicht `null` ist — damit Webseite und App ihn ohne eigenen Code zeigen. An `null`
  hängt er nichts an: Das hiesse, «nicht gemessen» in eine Liste zu verwandeln.
* `unterlage_hinweis` (seit dem 23.09.2026): der Satz der Bibliothek zur Unterlage
  (`herkunft.unterlage.grund`), **nur wenn er etwas zu sagen hat**: die Skizze wurde auf ihr
  Bild **gestreckt** (anderes Seitenverhältnis), oder sie wurde **ohne Unterlage auf Grau**
  gerechnet. Sonst `null` (Blatt auf Bild ohne Streckung, kein Skizzenbild, ein älteres
  Bild). Er steht zusätzlich in `hinweise` (siehe oben), ausser dort steht `null`. **Die
  Webseite** zeigt ihn in beiden Fällen genau einmal (bewacht seit dem 23.09.2026, auch bei
  `hinweise: null`). **Die App liest das Feld nicht** (nachgesehen am 23.09.2026: kein
  `unterlage_hinweis` unter `ipad/`) — sie sieht den Satz nur über `hinweise`, bei
  `hinweise: null` also nicht. Offen für die App.
* `skizze_nicht_angekommen`: **drei Antworten.** `true` — das Bild kam aus einer Skizze, und die
  Bildstufe sagt, sie kam beim Modell nicht an (auf dem Vorgabemodell der Normalfall, Befund
  `auf-20260919-123`: Das Bild ist dann aus Tiefenkarte und Text gerechnet, was gezeichnet war,
  steckt nicht darin). `false` — aus einer Skizze, gemessen, ohne diesen Hinweis. `null` — kein
  Skizzenbild oder nicht gemessen.
* `skizze_hinweis`: der Satz der Bibliothek dazu (beginnt mit «SKIZZE NICHT ANGEKOMMEN»), sonst
  `null`. Die App zeigt ihn, statt ihn an seinem Anfang wiederzuerkennen.

## 5 · Der Laufstand (`GET /api/fortschritt`)

`{laeuft, ordner, seit_s, knoten, knotenart, nummer, von, knoten_seit_s, schritt,
schritte_gesamt, art_des_zeichens, fertige, ergebnis, fehler, abbruch_verlangt, variante,
bestellung}` (die letzten drei seit 22.09.2026)

* `art_des_zeichens` ist `belegt` (gezählte Schritte mit bekanntem Gesamt — ein Anteil ist hier
  ehrlich) oder `unbelegt` (ein Knoten läuft, mehr ist nicht bekannt). **Einen Prozentsatz über
  den ganzen Lauf gibt es nicht**, und die App soll keinen ausrechnen.
* `schritte_gesamt` ist `null`, wenn unbekannt — nicht 0.
* `fertige[]`: je `{knoten, knotenart, status, aus_cache, dauer_s, variante}`; `status` ist `ok`,
  `abgelehnt`, `fehler`, `uebersprungen` oder `abgebrochen` (ein Knoten, der wegen des Abbruchs
  nicht mehr begann — er meldet sich fertig, ohne je begonnen zu haben). `variante` ist die
  Nummer der Variante oder `null`. **Fünf Werte, nicht vier:** `abgebrochen` kam am 22.09.2026
  dazu. Die App führt den Status roh als Text; ihr Kommentar dazu (`FertigerKnoten.status` in
  `Kern/Anfragen.swift`) nennt seit der Welle 2b (`f8f2a40`) alle fünf, samt dem Unterschied
  zwischen `abgebrochen` und `uebersprungen`; bis dahin nannte er nur die ersten vier.
* `abbruch_verlangt`: ob `POST /api/abbrechen` kam. **Nicht**, ob es gewirkt hat — das steht
  nach dem Lauf in `ergebnis.abgebrochen`.
* `variante`: bei einer Reihe `{nummer, von, gruppe}` der laufenden Variante, sonst `null`. Mit
  jeder neuen Variante beginnen `nummer` (Knoten) und `schritt` wieder von vorn.
* `bestellung`: `{art: "modell" | "skizze", entwurf, varianten, skizzen}` — was bestellt ist.
* Nach dem Lauf: `ergebnis` = `{status, vermerkt, modell_stand, error, abgebrochen, bilder,
  variantengruppe, varianten_nicht_begonnen}` **oder** `fehler` = Satz. `status` ist der des
  **letzten** Kettenlaufs und kann `abgebrochen` sein.
* Es gibt **einen** Laufstand für den ganzen Server, nicht einen je Projekt oder Gerät.

## 6 · Standnummer und Kollision

Jede Mappe (`projekt.json`) trägt eine **Standnummer** `stand_nr`, die bei jedem Speichern um
eins steigt. Wer speichern will und von einem älteren Stand kommt als dem, der auf der Platte
liegt, wird **abgewiesen statt überschrieben** (`projekt.ProjektKollision`). Das ist der
Normalfall, sobald ein iPad und die HomeStation dieselbe Mappe führen.

Was davon über die Leitung geht:

| | |
|---|---|
| `stand_nr` in einer Antwort | `GET /api/projekt` liefert sie seit dem 22.09.2026 mit (§4). **Mitschicken kann die App sie nur an `POST /api/benennen`** (`von_stand`); alle anderen schreibenden Wege prüfen weiterhin zwischen dem eigenen Öffnen und Speichern auf der HomeStation. |
| Zustandscode 409 | **nicht vorhanden.** Eine Kollision kommt als **400** mit Satz. |
| `POST /api/einstellungen` | Bei Kollision **400** mit dem Satz der Bibliothek und dem Zusatz «Die Seite neu laden zeigt den neuen Stand.» — **es wird nicht wiederholt**, weil eine Einstellung ersetzt und eine Wiederholung die des anderen wegwürfe. |
| `POST /api/skizze` | Bei Kollision **einmal still wiederholt** (auf dem frischen Stand neu eingetragen), weil eine Skizze hinzufügt. Kommt die Kollision zweimal in Folge: **400** mit Satz. Die Datei liegt dann schon auf der Platte. |
| `POST /api/rechne`, `POST /api/rechne-skizze` | Schreibt während des Laufs jemand anderes in die Mappe (ein Name, eine Skizze, Einstellungen), **trägt der Lauf seine Vermerke auf den neueren Stand nach** (seit dem 22.09.2026, höchstens dreimal; `arbeitsgang.NACHHOLEN_HOECHSTENS`) — der Name des anderen bleibt, und der Lauf verliert nichts. **Wurde die gerechnete Skizze inzwischen verworfen, bleibt sie verworfen** (seit dem 23.09.2026): Das Bild steht in der Mappe und an der Skizze unter `ergebnis`, ihr `stand` wird nicht auf `gerechnet` zurückgedreht. Steht sie gar nicht mehr in der Mappe, wird an ihr nichts vermerkt; das Bild nennt sie weiter (`herkunft.skizze`). Erst wenn es dreimal in Folge kollidiert, kommt die Kollision im Laufstand als `fehler`. *Befund dazu:* Bis dahin warf der Lauf am Ende die Kollision, und **alle seine Vermerke fehlten** in der Mappe, sobald während des Laufs benannt oder eine Skizze abgelegt wurde. |
| `POST /api/benennen` | Mit `von_stand`: abgewiesen, sobald auf der Platte ein neuerer Stand liegt. Ohne: nur ein Schreiber im selben Augenblick kollidiert. **400** mit Zusatz «Die Seite neu laden …», **nicht** wiederholt — ein Name ersetzt einen anderen. |

Was die Prüfung **nicht** fängt (steht so in `projekt.speichere`): zwei Schreibvorgänge im
selben Augenblick zwischen Nachsehen und Umbenennen.

## 7 · Das erste Verbinden (Kopplung)

Die HomeStation zeigt beim Start mit `--kopplung` eine **sechsstellige Zahl**. Das Gerät
schickt sie einmal an `POST /api/verbinden` und bekommt dafür Benutzer und Kennwort, die es
danach selbst aufbewahrt.

**Zur Laufzeit** (seit 01.10.2026, Owner-Entscheid 63): Der Dienst am Heim-PC läuft dauerhaft
mit `--kennwort-datei` und ohne `--kopplung`. Unterwegs spricht das iPad über Tailscale direkt
mit ihm; die Zahl holt der **angemeldete** Mac über `POST /api/kopplung` und zeigt sie. Es
gelten dieselben Regeln wie unten; eine neue Zahl ersetzt eine noch offene (die alte gilt dann
nicht mehr). Gesetzt wird die Kopplung auf der Klasse des Servers, unter derselben Sperre, unter
der die Tür und `/api/verbinden` sie lesen (§1, Nebenläufigkeit). Die Zahl steht nur in der
Antwort an den Mac, nicht im Fenster des Dienstes.

| | |
|---|---|
| Frist | **600 s** (zehn Minuten), gerechnet auf einer Uhr, die nicht zurückspringen kann |
| Versuche | **5**; danach ist die Zahl tot, auch die richtige hilft nicht mehr. Eine Eingabe mit Zeichen ausserhalb von ASCII (z. B. arabisch-indische oder breite Ziffern) ist ein gewöhnlicher falscher Versuch — bis zum 01.10.2026 brach die Anfrage dann ohne Antwort ab (`hmac.compare_digest` warf), und der Versuch war trotzdem gezählt |
| Verbrauch | Nach dem ersten Erfolg ist die Zahl verbraucht; ein zweites Gerät braucht einen Neustart mit `--kopplung` oder eine neue Zahl über `POST /api/kopplung` |
| Zustände (an der HomeStation) | `offen`, `abgelaufen`, `aufgebraucht`, `verbraucht` |
| Was das Gerät erfährt | Bei jeder Ablehnung **denselben** Satz: «Das hat nicht geklappt. An der HomeStation eine neue Zahl holen.» — absichtlich ohne Grund; der genaue Grund erscheint nur im Fenster der HomeStation |
| … wenn die Zahl vom Mac kam | Seit dem 01.10.2026 (Befund `auf-20261001-221`): Kam die offene Zahl über `POST /api/kopplung`, lautet der Satz «Das hat nicht geklappt. Am Mac unter «iPad koppeln» eine neue Zahl holen.» — unterwegs steht die HomeStation zuhause. |
| Erfolg | `{"verbunden": true, "benutzer": …, "kennwort": …, "satz": "Verbunden. Benutzer und Kennwort kommen nur dieses eine Mal über die Leitung."}` — seit dem 22.09.2026. Vorher hiess der Satz «Dieses Gerät merkt sich die Anmeldung»; das stimmt für die App (Schlüsselbund), nicht für einen Browser auf der Koppelseite, und der Server kann es für keines der beiden wissen. Ob und wo die Anmeldung aufbewahrt wird, sagt die App selbst. |

**Eine erteilte Anmeldung zurückziehen** (seit A1471): nur für alle zugleich, denn alle Geräte tragen
dasselbe Kennwort. `--kennwort-erneuern` schreibt ein neues in die Kennwortdatei; nach dem Neustart
des Dienstes bekommt jedes Gerät 401, bis es neu gekoppelt ist. Die drei Schritte stehen in
`betrieb/README.md`, «Gerät verloren?». Ein einzelnes Gerät am Heim-PC auszusperren: **nicht
vorhanden**, es bräuchte ein eigenes Kennwort je Gerät. Ein iPad ist am Mac angemeldet und wird dort
vergessen (§8b).

## 7b · Der Mac koppelt sich selbst (Entscheid 83, 13.10.2026)

Der Mac sucht den Heim-PC (Tailscale: `tailscale status --json`, je Gerät `GET /api/hallo`;
WLAN: Bonjour `_visbox._tcp` mit TXT `tls=1`), fordert eine Zahl an und tauscht sie wie jedes
Gerät an `POST /api/verbinden` gegen Benutzer und Kennwort.

**`POST /api/kopplung/anfordern`** — **ohne Anmeldung**, Rumpf `{}` (höchstens 1 KiB wie
`verbinden`). Die Zahl erscheint im Fenster des Dienstes und als Mitteilung (`notify-send`),
**nie in der Antwort**.

| Antwort | Rumpf |
|---|---|
| **200**, neue Zahl | `{"angezeigt": true, "neu": true, "gilt_bis": "HH:MM", "gilt_noch_s": 300, "versuche": 3, "satz": "Zahl am Heim-PC angezeigt, gültig bis …"}` |
| **200**, gedrosselt, die letzte gilt noch | `{"angezeigt": true, "neu": false, "gilt_bis", "gilt_noch_s", "versuche", "satz": "Die Zahl steht schon am Heim-PC, … Eine neue gibt es in N s."}` |
| **429**, gedrosselt, keine gilt | `{"angezeigt": false, "warten_s": N, "satz"}` |
| **429**, eine Zahl des Besitzers gilt (seit A1470) | `{"angezeigt": false, "warten_s": N, "satz": "Es gilt gerade eine andere Zahl. Eine neue gibt es in …"}` |
| **400** | Server ohne Kennwort: `{"fehler": …}` |

| | |
|---|---|
| Frist | **300 s**, stetige Uhr (`kopplung.FRIST_ANGEFORDERT_S`) |
| Versuche | **3** (`kopplung.VERSUCHE_ANGEFORDERT`); der Mac zählt selbst mit und meldet nach dem dritten «geschlossen» — der Server sagt es absichtlich nicht |
| Drossel | höchstens **eine neue Zahl je 30 s** (`kopplung.DROSSEL_ANGEFORDERT_S`), gesetzt. **Nach zehn Zahlen, die niemand brauchte** (`kopplung.UNGENUTZT_FREI`, seit A1470), wächst der Abstand: 5, 10, 20, 40, dann 60 Minuten (`kopplung.drossel_nach`). Der Zähler steht wieder auf null nach jedem gelungenen Koppeln (auch mit einer Zahl oder dem Schlüssel des Besitzers), 24 Stunden nach der letzten ausgegebenen Zahl (`kopplung.RUHE_S`, seit A1482) oder nach einem Neustart |
| Der Besitzer | wartet nie: `POST /api/kopplung` mit `{"schluessel": true}`, **nur angemeldet**, gibt statt der Zahl `{"schluessel", "pfad": "/koppeln#…", "gilt_noch_s": 300, "satz"}` (seit A1482). Der Schlüssel hat 256 zufällige Bit, gilt fünf Minuten und einmal, und kein Fehlversuch schliesst ihn. Eingelöst mit `POST /api/verbinden`, Rumpf `{"schluessel": "…"}`, oder im Browser über den Pfad. Am Heim-PC zeigt ihn `python oberflaeche/server.py --koppel-link --kennwort-datei …`, nie das Fenster des Dienstes |
| Das Bild (seit A1529) | Dieselbe Antwort trägt `link` (die ganze Adresse, `https://…/koppeln#<schluessel>`, im Heimnetz dazu `&zertifikat=<64 hex>`) und `bild` (Zeilen eines QR-Codes aus `1` und `0`, ohne Rand). Kennt der Server keine https-Adresse, sind beide `null`, und `ohne_bild` sagt warum. `rechner` (Adresse mit Anschluss) und `zeichen` (nur im Heimnetz) stehen am Heim-PC und am Mac zum Vergleichen; einen Fingerabdruck zu einem Namen lehnt die Mac-App ab. `POST /api/kopplung` mit `{"stand": "<schluessel>"}` antwortet `{"stand": "offen"}`, `"verbraucht"` oder `"abgelaufen"`: Danach verschwindet das Bild |
| Zurücknehmen (seit A1638) | `POST /api/kopplung` mit `{"stand": "<schluessel>", "zurueck": true}`, **nur angemeldet**, lässt genau diesen Schlüssel sofort ablaufen und antwortet mit seinem Stand danach: `"abgelaufen"`, oder `"verbraucht"`, wenn sich schon ein Gerät damit verbunden hat. Das Gerät bleibt verbunden. Ein anderer, neuerer Schlüssel bleibt, wie er ist. Eine Antwort `"offen"` (ältere Fassung) oder gar keine ist keine Bestätigung. So enden `--koppel-link` bei Strg+C, SIGTERM und geschlossenem Fenster und, seit A1668, das Koppelbild der Web-Seite bei «Schliessen», Escape, «Neues Bild» und beim Verlassen der Seite. Stürzt der Browser ab oder endet der Befehl hart (Strg+\, SIGKILL), gilt der Schlüssel bis zu seiner Frist |
| Nichts offen (seit A1529) | Gilt weder eine Zahl noch ein Schlüssel, weist schon die Tür `POST /api/verbinden` ohne Anmeldung ab: 401, wenn seit dem Start nie etwas offen war, sonst 403 mit `{"verbunden": false, "satz"}`. Vom Rumpf liest der Server danach höchstens 1 MiB und 2 s lang weg, damit die Absage ankommt. Ins Fenster kommt höchstens eine Zeile je Minute |
| Verbrauch | einmal; eine neue Zahl ersetzt die vorige angeforderte. **Nicht** ersetzt wird eine Zahl des Besitzers, solange sie gilt (`POST /api/kopplung`, `--kopplung`; seit A1470) |
| Ablehnung | «Das hat nicht geklappt. Am Mac «Neue Zahl anfordern» wählen — sie erscheint am Heim-PC.» |

**`POST /api/verbinden` sagt seither, wohin es künftig geht** — Feld `zugang` in der
Erfolgsantwort (für jedes Gerät; die iPad-App liest es nicht und braucht es nicht):

* über den verschlüsselten Zuhörer im Heim-WLAN (`--heimnetz`): `{"weg": "heimnetz", "adresse":
  "https://<adresse-im-wlan>:8732", "zertifikat_sha256": "<64 hex>"}` — der Mac prüft, dass der
  Fingerabdruck der ist, den er im Handschlag sah, und **heftet ihn an**;
* sonst: `{"weg": "wie_gefragt", "adresse": null, "zertifikat_sha256": null}` — die Adresse,
  unter der gefragt wurde (über Tailscale kennt der Server seinen Namen nicht, der Mac schon).

**Der Zuhörer im Heim-WLAN** (`--heimnetz`, nur mit `--kennwort-datei`): eigene Adresse im WLAN,
Anschluss 8732, **nur TLS ≥ 1.2** (wer Klartext schickt, bekommt keine Antwort), selbst
unterschriebenes Zertifikat (`openssl`, im Dienstordner), dieselbe Tür und dieselbe Kopplung wie
der Hauptserver. Warum die Zahl nicht mit dem Fingerabdruck verrechnet wird (eine Million Werte
sind in unter einer Sekunde durchprobiert) und was das «Zeichen des Heim-PC» leistet, steht in
`src/aiimaging/heimnetz.py` (`ZEICHEN_STELLEN`); Betrieb und Abschalten in `betrieb/README.md`.

## 8 · Finden im Heimnetz

**Vorhanden seit dem 22.09.2026, am Gerät unbestätigt.** Mit `--im-heimnetz` startet der Server
neben der Fläche einen kleinen mDNS/DNS-SD-Antworter (`oberflaeche/rundruf.py`, nur
Standardbibliothek, Entscheid Nr. 27). Ohne `--im-heimnetz` startet er nicht — auf `127.0.0.1`
kann kein anderes Gerät herein.

| | |
|---|---|
| Verfahren | mDNS (RFC 6762) / DNS-SD (RFC 6763): DNS-Pakete an `224.0.0.251`, Anschluss **5353** |
| Dienst | `_visbox._tcp.local` — dieselbe Zeichenkette wie `Marke.dienst` (bewacht in `tests/test_rundruf.py`) |
| PTR | `_visbox._tcp.local` → `Visbox auf <rechner>._visbox._tcp.local` (Name wie `Marke.name`, bewacht) |
| SRV | Anschluss, auf dem die Fläche **wirklich** hört (auch bei `--anschluss 0`), Ziel `visbox-<rechner>.local` |
| TXT | `fassung=1` — die Fassung dieses Protokolls |
| A | Die Adresse aus `heimnetz_adresse()` — dieselbe, die die Startzeile nennt, **festgestellt beim Start** |
| Beantwortet | nur Fragen nach dem eigenen Dienst, der eigenen Instanz, dem eigenen Rechnernamen und nach `_services._dns-sd._udp.local`. Alles andere bleibt still. |
| Nebeneinander | `SO_REUSEADDR` und, wo vorhanden, `SO_REUSEPORT`. **Geprüft ist das Binden:** Der Rundruf bindet an denselben Anschluss, an dem schon ein anderer Socket mit einer der beiden Optionen hört (`tests/test_rundruf.py`) — **nachgestellt auf einem freien Anschluss an 127.0.0.1, nicht an 5353**; ob es an 5353 neben einem echten avahi genauso geht, ist am Gerät unbestätigt (bis zum 23.09.2026 stand hier «bindet an 5353»). **Nicht** «verdrängt keinen»: Setzt ein vorhandener Dienst (avahi) nur `SO_REUSEADDR`, landen **alle direkt adressierten Pakete** (Unicast) beim später gebundenen Rundruf und keines beim anderen; mit `SO_REUSEPORT` werden sie nach Absender auf beide verteilt (Linux, nachgefahren und bewacht in `tests/test_durchsicht_kern_server.py`, 22.09.2026; auf anderen Systemen werden diese Proben mit Grund übersprungen). Der Rundruf beantwortet davon nur Fragen nach seinem Dienst. Ob Pakete an die Gruppe beide erreichen: nicht nachgestellt. Offener Posten an `local` (HomeStation mit avahi). |
| Einfache Fragesteller | Wer nicht von 5353 fragt, bekommt die Antwort direkt, mit seiner Kennung, ohne cache-flush, höchstens 10 s gültig (RFC 6762 §6.7). |
| Start/Ende | Ankündigung beim Start; beim Beenden (Strg-C) ein Abschied mit Gültigkeit 0. |
| Scheitert er | Keine Adresse ermittelt, Anschluss 5353 nicht zu haben, Beitritt verweigert: Die Fläche läuft trotzdem, und die Startzeile sagt «kein Rundruf — … Die Adresse am iPad eintippen.» |

**Was er nicht tut:** Er prüft seinen Namen nicht vorab (kein «Probing»); ein Namensstreit mit
einer zweiten HomeStation wird nicht erkannt — der Rechnername im Namen macht ihn nur
unwahrscheinlich. Wechselt der Rechner nach dem Start das Netz, nennt er die alte Adresse.

Die App nennt in ihrem Manifest den Dienst `_visbox._tcp` (Quelle: `Kern/Marke.swift`),
weil iOS jede gesuchte Bonjour-Art vorher im Manifest verlangt. **Vorbehalt, am Gerät
unbestätigt:** Nach Apples Unterlagen braucht eine App, die selbst Rundrufe (Broadcast/Multicast)
sendet oder empfängt, eine eigene Berechtigung von Apple, die ein kostenloses Konto (Entscheid
Nr. 23) nicht bekommt. Bonjour-Suche über das System braucht sie nicht.

**Daraus folgt die Aufteilung (22.09.2026):** Den Rundruf **beantwortet** der Python-Server auf
dem Rechner — er ist der «eigene Rundruf» aus Entscheid Nr. 27. Das iPad **sucht** nur über die
Bonjour-Suche des Systems und sendet selbst keinen Rundruf; die Sonderberechtigung ist auf seiner
Seite damit nicht nötig. Ob das am echten iPad trägt, prüft der Owner beim ersten Aufspielen
(Abnahmeblatt) — die HomeStation hat kein iPad. **Hier geprüft** ist nur, dass eine
selbstgebaute DNS-Frage über einen lokalen UDP-Socket die richtige Antwort bekommt
(`tests/test_rundruf.py`), nicht, dass iOS sie genauso stellt.

### Unterwegs: direkt über Tailscale (Entscheid 63)

**App-Seite gebaut am 01.10.2026, am Gerät unbestätigt.** Unterwegs gibt es kein Heimnetz, und
die Suche findet nichts. Die App spricht dann **direkt mit dem Heim-PC**, über Tailscale und
**verschlüsselt**: `https://<rechner>.<netz>.ts.net:8443` — Tailscale Serve am Heim-PC, mit
gültigem Zertifikat, leitet auf die Fläche weiter. Auf dem iPad läuft dafür die Tailscale-App.
**Nicht mehr über den Mac** (§8b): Zwischen iPad und Mac ginge die Leitung im fremden WLAN
unverschlüsselt — Zugangsdaten und Bilder lesbar für jeden im selben Netz (Befund einer
Sicherheitsdurchsicht, «Grenzen» in §8b). Über Tailscale ist sie es auf der ganzen Strecke.

| | |
|---|---|
| Wege, Felder, Sätze | **dieselben** wie §1–§7. Nur die Basis der Adresse ist eine andere; jede Anfrage baut ihre Adresse aus der gemerkten Basis samt Schema (`Wege.adresse`), ein festes `http://` gibt es dazwischen nicht (bewacht: `StreckeTests.testKeinFestesHttpAusserhalbDerHeimnetzregeln`) |
| Koppeln | wie §7: Adresse eintippen oder einfügen, die **sechsstellige Zahl** eingeben → `POST /api/verbinden` über https → Benutzer und Kennwort in den Schlüsselbund. **Die Zahl** zeigt unterwegs der Mac («iPad koppeln»); er holt sie beim Heim-PC mit `POST /api/kopplung`. **Dieser Weg ist im Server dieses Stands nicht vorhanden** — er entsteht in einem eigenen Strang. Bis dahin gilt die Zahl, die der Heim-PC beim Start mit `--kopplung` zeigt. |
| Adresse eintippen | `Suche.pruefe(eingabe:)` im Kern: **http** im Heimnetz (ohne Anschluss 8731) **oder https** über Tailscale. https prüft **`Heimadresse.pruefe`**, dieselbe Prüfung wie in der Mac-App: ohne Anschluss **8443** (mit Hinweis), kein Pfad, keine Frage. Ohne Schema gilt http — ausser der Name endet auf `.ts.net`, dann https. Abgelehnt, jeweils mit Satz: `http://` vor einem `.ts.net`-Namen, Benutzer oder Kennwort in der Adresse, jedes andere Schema. |
| Gemerkt | die Adresse **samt Schema** (`Verbindungsgedaechtnis`, zurückgelesen über `Suche.gemerkt`); das Geheimnis wie bisher nur im Schlüsselbund |
| Zeile | «`<rechner>` · über Tailscale · antwortet» (`Suche.anzeigename`, `Strecke.zusatz`) |
| Keine Antwort | Die Einteilung der Fehlercodes ist die der Mac-App (`Leitungsfehler(urlFehlercode:)`), der Satz der des iPad (`Leitungsfehler.satzAmIPad`): über Tailscale beginnen **Name unbekannt, keine Verbindung, keine Antwort in der Frist und Zertifikat** mit «Tailscale am iPad an?». Die Zeile zeigt «Getrennt» mit diesem Satz, und **Skizzen parken** (§3, Parkfach), bis der Heim-PC wieder antwortet. Im Heimnetz bleiben die Sätze wortgleich die alten. |
| App Transport Security | **keine neue Ausnahme.** https mit gültigem Zertifikat braucht keine; `InfoZusatz.plist` nimmt weiter nur lokale Netze aus (`NSAllowsLocalNetworking`), bewacht in `tests/test_ipad_geruest.py` |
| Wechsel Heimnetz ↔ unterwegs | Die App merkt sich **eine** Adresse (§8b, «Grenzen»). Wer am iPad Tailscale hat, nimmt die Tailscale-Adresse **auch zuhause** — Tailscale verbindet im selben WLAN direkt, und die Leitung bleibt verschlüsselt. Wer zuhause die Heimnetz-Adresse nimmt, koppelt beim Wechsel neu. |

Der Server selbst spricht weiter nur HTTP (§1); verschlüsselt wird zwischen iPad und Tailscale
Serve am Heim-PC. **Am Gerät unbestätigt:** dass die App den `.ts.net`-Namen über die
Tailscale-App auflöst, dass `URLSession` das Zertifikat ohne Ausnahme annimmt, welcher Fehler
bei ausgeschaltetem Tailscale wirklich kommt (erwartet: Name unbekannt) und dass die
Netzänderung beim Einschalten von Tailscale sofort ein neues Prüfen auslöst (`NWPathMonitor`).

## 8b · Über den Mac (Vermittler)

**Nicht der Weg für die Vorführung (Owner-Entscheid 63, 01.10.2026): unterwegs spricht das
iPad über Tailscale direkt mit dem Heim-PC (§8, «Unterwegs: direkt über Tailscale»), weil diese
Strecke iPad ↔ Mac unverschlüsselt ist (siehe «Grenzen»); die Vermittlung ist aus, bis man sie
einschaltet.** Der Code bleibt; bietet ein Mac sie an, zeigt die App ihn weiter «über den Mac».

**Gebaut am 01.10.2026 (Plan v0.1.7, Strom B; Entscheide 42 und 47), am Gerät unbestätigt;
nachgeführt nach der Sicherheitsdurchsicht vom selben Tag.** Gedacht für den Fall, dass das iPad
den Heim-PC nicht erreicht, der Mac aber schon (Tailscale auf dem Mac). **Er gibt sich dem iPad
gegenüber als Server aus** und reicht weiter. Für die App ist er eine HomeStation wie jede
andere — sie findet, koppelt und fragt ihn mit denselben Feldern und Sätzen wie in §1–§8, **aber
nur auf den Wegen, die sie wirklich ruft** (die Positivliste unten); alle anderen beantwortet der
Mac mit 404.

**Ausdrücklich einschalten.** Der Mac bietet sich nur an, wenn in der Mac-App «iPad über diesen
Mac anbieten» an ist (Menü «iPad»; gemerkt in `Vermittlergedaechtnis.angeboten`, **Vorgabe
aus**). Ist es aus, hört er auf keinem Anschluss, zeigt keine Zahl, und die Zeile «iPad» sagt
«Aus — im Menü «iPad» einschalten, wenn ein iPad mitkommt.». Ausschalten schliesst jede offene
Verbindung und macht eine geltende Zahl tot. *Bis zur Durchsicht bot er sich in jedem WLAN an,
sobald der Heim-PC eingerichtet war, und zeigte beim ersten Start eine Zahl — fünf Versuche für
jeden im selben Netz.*

```
iPad ──(WLAN / Hotspot, HTTP UNVERSCHLÜSSELT, 8731)──> Mac ──(Tailscale, HTTPS, 8443)──> Heim-PC
      Anmeldung: Zugangsdaten DES MAC                     Anmeldung: Kennwort DES HEIM-PC
```

Gelesen aus: `ipad/Visbox.swiftpm/Kern/Leitung.swift` (Lesen und Schreiben einer Anfrage),
`Kern/Vermittlung.swift` (Tür, Weiterreichen, Antworten, Zeile «iPad», Anbieten),
`Kern/Vermittlerkopplung.swift` (Kopplung und Zugang am Mac),
`ipad/VisboxMac/Sources/VisboxMac/Vermittlung/` (Anbieten, Verbindungen, Leitung zum Heim-PC,
Schlüsselbund des Mac).

### Finden

| | |
|---|---|
| Dienst | derselbe wie der Heim-PC (`Marke.dienst`, §8), angeboten mit `NWListener` (Bonjour des Systems) |
| TXT | `fassung=1` (wie §8) **und** `vermittler=mac` |
| Name | «`<Name der App>` über `<Name des Mac>`», höchstens 63 Bytes (`Vermittlerangebot.dienstname`) |
| Anschluss | 8731 wie der Server (`Suche.vorgabeAnschluss`); ist er belegt, ein freier — das iPad findet den Mac über den Namen, nicht über die Zahl |
| Am iPad | Die Suche (§8) findet den Mac wie eine HomeStation. Trägt der Eintrag `vermittler=mac`, steht im Koppelbildschirm neben dem Namen **«über den Mac»**, und die Verbindungszeile sagt «… · über den Mac» (`GefundenerDienst.ueberDenMac`, gemerkt in `Verbindungsgedaechtnis`). Sonst ändert sich an der App nichts. |
| Erlaubnis | Der Satz für «Lokales Netzwerk» im Manifest nennt seit dem 01.10.2026 auch den Mac (`Package.swift`, `.localNetwork`; bewacht in `tests/test_ipad_geruest.py`) |

### Die Anmeldung: zwei Strecken, zwei Geheimnisse

* **iPad ↔ Mac — eine eigene Kopplung am Mac.** Der Mac zeigt eine sechsstellige Zahl; das iPad
  schickt sie an `POST /api/verbinden` **des Mac** und bekommt dafür **Zugangsdaten des Mac**:
  Benutzer wie beim Server (der Name der App, klein), Kennwort aus 32 zufälligen Zeichen
  (`Vermittlerzugang`). Dieselben Regeln wie §7 (Abschrift von `aiimaging.kopplung`, bewacht):
  Frist **600 s** auf einer Uhr, die nicht zurückspringt **und den Ruhezustand mitzählt**
  (`Vermittlungsuhr`, `ContinuousClock`, im Mac-Teil; der Kern bekommt die Zeit hineingereicht —
  bis zur Durchsicht vom 01.10.2026 war es `systemUptime`, das bei zugeklapptem Deckel
  stillsteht), **5** Versuche, nach Erfolg **verbraucht**, Zustände
  `offen`/`abgelaufen`/`aufgebraucht`/`verbraucht` in derselben Reihenfolge, Vergleich in
  gleichbleibender Zeit. **Die Sätze** sind die von §7, nur steht «am Mac», wo dort «an der
  HomeStation» steht — der Satz sagt, *wo* es eine neue Zahl gibt: Das Gerät hört bei jeder
  Ablehnung «Das hat nicht geklappt. Am Mac eine neue Zahl holen.», der genaue Grund steht nur
  am Mac. Erfolg: `{"verbunden": true, "benutzer", "kennwort", "satz"}` mit dem Satz von §7.
  **Diese Antwort geht unverschlüsselt durchs WLAN** (siehe «Übertragung» unten): Wer beim
  Koppeln mithört, hat die Zugangsdaten des Mac.
* **Mac ↔ Heim-PC — das Kennwort des Heim-PC**, aus dem Schlüsselbund des Mac, HTTP-Basic über
  HTTPS (`https://<rechner>.<netz>.ts.net:8443`). **Es geht nie zum iPad.**
* **Der `Authorization`-Kopf des iPad wird nie weitergereicht**, sondern **ersetzt**
  (`Weiterreichung.koepfe(mit:)`). Zwei `Authorization`-Köpfe sind keine Anmeldung (Tür).
* Wann der Mac eine Zahl zeigt: beim **Einschalten** von «iPad über diesen Mac anbieten»
  (auch beim Start, wenn es an ist), solange noch nie ein iPad gekoppelt hat, und auf Wunsch
  (`Vermittlungsdienst.neueZahl()`, nur eingeschaltet). Die Zugangsdaten des Mac liegen in **seinem
  Schlüsselbund** und überleben einen Neustart. **«Das iPad vergessen»**
  (`vergissIPad()`) erzeugt neue — ein gekoppeltes iPad bekommt danach 401 und muss neu
  koppeln; am Heim-PC ändert sich nichts. *Das ist der Weg, eine erteilte Anmeldung
  zurückzuziehen, den es am Server nicht gibt (§7) — für die Strecke iPad ↔ Mac.*

### Die Tür am Mac

Dieselbe Form wie §2: **401** mit dem Satz «Nicht angemeldet. Benutzername und Kennwort stehen
im Fenster, in dem `<Name>` gestartet wurde.» und `WWW-Authenticate: Basic realm="<Name>",
charset="UTF-8"`. Ohne die Zugangsdaten des Mac kommen nur die zwei Ausnahmen durch, unter
denselben Bedingungen wie beim Server: `POST /api/verbinden`, solange am Mac eine Kopplung
**besteht**, und `GET /koppeln`, solange die Zahl **gilt**. Die Tür entscheidet **am Kopf**,
bevor der Rumpf gelesen ist (`Vermittlungsregel.vorab`).

**Die zwei Koppelwege entscheidet der Kopf ganz** (seit der Sicherheitsdurchsicht vom
01.10.2026), angemeldet oder nicht: Kündigt er mehr als **1 KiB** Rumpf an
(`Vermittlungsregel.koppelRumpfGrenze`; die App schickt `{"pin":"123456"}`, 16 Bytes), kommt
**413** «Zum Koppeln genügt die Zahl — höchstens 1 KiB.». Gilt die Zahl nicht mehr (abgelaufen,
aufgebraucht, verbraucht), kommt **403** mit dem gleichbleibenden Ablehnungssatz aus §7, **ohne
dass ein Byte des Rumpfs gelesen ist**; ein solcher Versuch zählt nicht (wie §7), sein Grund
steht am Mac. *Vorher durfte ein Fremder dort auch bei toter Zahl 4 MiB JSON schicken, die der
Mac auf dem Hauptfaden las.*

**Die zwei Koppelwege beantwortet immer der Mac selbst** — auch angemeldet, auch
prozentkodiert geschrieben (`/api/verbinde%6E`). Ginge `POST /api/verbinden` weiter, bekäme das
iPad bei offener Kopplung am Heim-PC **dessen** Kennwort. `GET /koppeln` des Mac ist eine
eigene, schlichte Seite (ein Zahlenfeld, das `POST /api/verbinden` ruft); angemeldet ohne
geltende Zahl: **404** «Auf diesem Mac ist gerade kein Verbinden offen. …»; angemeldet
`POST /api/verbinden` ohne Kopplung: **403** «Auf diesem Mac ist gerade kein Verbinden offen.»

### Was weitergereicht wird — und was nie

| Geht weiter | Bleibt am Mac |
|---|---|
| Art (`GET`, `POST`) — jede andere: **501** «Diese Art Anfrage reicht der Mac nicht weiter: …» | der `Authorization`-Kopf des iPad (ersetzt durch den des Mac), `Proxy-Authorization` |
| **nur die Wege der Positivliste** (unten), verglichen **wörtlich** an Art und Pfad; Pfad und Frage gehen unverändert, nur in der Form `/pfad?frage` | `POST /api/verbinden`, `GET /koppeln` (beantwortet der Mac selbst) und **jeder Weg, der nicht wörtlich auf der Liste steht**: **404** «Diesen Weg reicht der Mac nicht zum Heim-PC weiter: <ART> <pfad>» — auch `/api/verbinden;x`, `/api/proj%65kt`, `/api/projekt/`, `/api//projekt` |
| die Köpfe `Accept`, `Accept-Language`, `Content-Type` — **nur diese** | jeder andere Kopf: die der Verbindung (`Connection`, `Keep-Alive`, `Host`, `Content-Length`, `Transfer-Encoding`, `Upgrade`, `Expect`), Kekse, und die einer Weiterleitung (`X-Forwarded-*`, `Forwarded`, `Tailscale-User-*`) — der Heim-PC erkennt daran Weiterleitungen (`_darf_herein` in `server.py`), und keiner soll sie ihm vortäuschen oder verbergen |
| bei `POST` der Rumpf, wie er kam (auch leer); bei `GET` keiner | — |

**Die Positivliste** (`Vermittlungsregel.weiterreichbar`, seit der Sicherheitsdurchsicht vom
01.10.2026) — genau die Wege, die die iPad-App ruft (gesucht in `ipad/Visbox.swiftpm`):

| Weiter | Wozu die App ihn ruft |
|---|---|
| `GET /api/projekt` | die Mappe lesen |
| `GET /api/fortschritt` | den Laufstand (alle 10 s) |
| `GET /bild` | Bilder des Bildbands und die Unterlage |
| `POST /api/skizze` | eine Skizze ablegen (aus dem Parkfach) |
| `POST /api/rechne` | eine Startwert-Reihe rechnen lassen (`Rechenbestellung`) |
| `POST /api/rechne-skizze` | eine Skizze oder eine Ebenen-Reihe rechnen lassen |
| `POST /api/benennen` | einen Namen geben |
| `POST /api/abbrechen` | den Lauf anhalten |

**Bewusst nicht** (`Vermittlungsregel.nichtWeitergereicht`): `verbinden` und `koppeln` (der Mac
antwortet selbst — drüben gäbe es das Kennwort des Heim-PC); `/` und `/index.html` (die Webseite
gehört dem Browser zuhause); `POST /api/anlegen` (nimmt **Pfade auf dem Heim-PC**, die App ruft
es nicht); `POST /api/einstellungen` (die App ruft es nicht); `GET /api/heim` und der Assistent
(`/api/assistent`, `/api/assistent/anwenden`) — die fragt die Mac-App selbst, direkt; die
Knotenansicht (`/knoten…`) und die Brücke (`/bruecke…`) stehen nicht einmal in `Wege`. Ruft die
App einen neuen Weg, gehört er auf die Liste; `VermittlungTests` fällt, bis jeder Weg aus
`Wege.alle` einer der zwei Listen zugeordnet ist, und `tests/test_ipad_geruest.py` hält die
Liste gegen die Wegtafeln des Servers (und dass `verbinden`/`koppeln` nie darin stehen).

*Befund dazu (belegt):* Bis dahin ging alles weiter, was nicht `verbinden` oder `koppeln` hiess
— und `POST /api/verbinden;x` hiess am Mac nicht so. Python liest den Pfad mit `urlparse` ohne
`;x`, prüfte die Zahl gegen **seine** Kopplung und gab bei richtiger Zahl **das Kennwort des
Heim-PC** zurück. Zwei Leser lesen denselben Pfad verschieden; eine Liste, die wörtlich
vergleicht, lässt dazwischen nichts durch.

**Zurück zum iPad** geht der Zustandscode des Heim-PC und sein Rumpf, mit den Köpfen
`Content-Type`, `Cache-Control`, `Content-Disposition`, `Last-Modified`, `ETag` und `Location`
(nur als Pfad `/…`). **Umleitungen folgt der Mac nicht** — sie gehen als Antwort zurück. Drei
Ausnahmen, und sie gehören hierher, weil sie die Lesart der App betreffen:

| Was geschah | Was das iPad bekommt | Warum |
|---|---|---|
| Der Heim-PC antwortet **401** | **403** «Der Heim-PC nimmt das Kennwort des Mac nicht an. Am Mac das Kennwort des Heim-PC neu eingeben.» | Eine 401 hiesse am iPad «die gemerkte Anmeldung gilt nicht mehr, neu koppeln» — neu koppeln hülfe nichts. |
| Der Heim-PC ist **nicht erreicht** (die Leitung zu ihm stand nie; bei `GET` immer) | **403** «Der Mac antwortet, erreicht aber den Heim-PC nicht: …» | **Nicht 502:** Die App legt eine Skizze bei 401/403 zurück ins Parkfach und schickt sie wieder; bei jedem anderen Code gälte sie als abgewiesen und wartete auf einen Menschen (`Sendeergebnis.aus`). Drüben kam nichts an — sie gehört zurück ins Fach. Das Prüfen der App zeigt den Satz als «Getrennt». |
| Bei einem `POST` **stand die Leitung** (die Anfrage begann hinauszugehen, nach den Messwerten der Sitzung) oder waren Rumpf-Bytes unterwegs, eine Antwort kam nicht | **keine Antwort** — die Verbindung wird abgebrochen | Ob es drüben ankam, weiss auch der Mac nicht. Die abgebrochene Verbindung sagt der App genau das (`ohneAntwort`, «ungewiss»); eine Skizze geht mit ihrem Schlüssel noch einmal, und drüben entsteht keine zweite Datei (§3, mit der dortigen Grenze). *Seit der Sicherheitsdurchsicht vom 01.10.2026 auch ohne Rumpf:* `POST /api/abbrechen` galt vorher immer als «nicht erreicht», weil nur Rumpf-Bytes zählten — auch wenn sein Kopf drüben angekommen war. Liefert die Sitzung keine Messwerte, entscheidet die Art des Fehlers, im Zweifel «ungewiss». |

### Grenzen

| | |
|---|---|
| Rumpf | höchstens **4 MiB** (die zwei Koppelwege: **1 KiB**, siehe «Die Tür am Mac»), abgewiesen **am Kopf** (`Content-Length`), bevor ein Byte des Rumpfs gelesen ist: **413**. Begründung: Die grösste Anfrage der App ist eine Skizze bis 2 MiB PNG (Riegel des Servers, §3), als Base64 im JSON 2,67 MiB plus wenige Kilobyte Felder. Bewacht gegen `SKIZZE_GROESSENRIEGEL`. Der Auftrag der Knotenansicht mit einem ganzen Modell geht so **nicht** durch — der gehört dem Browser am Heim-PC. |
| Köpfe | höchstens 32 KiB (**431**). Das Kopfende wird in linearer Zeit gesucht (ab der letzten Stelle, ohne Kopie) — bis zur Sicherheitsdurchsicht vom 01.10.2026 kopierte der Leser bei jedem Stück den Puffer und suchte von vorn: Ein Kopf in Einzelbytes kostete bis 32 KiB rund eine halbe Milliarde Vergleiche. |
| Form | HTTP/1.0 und 1.1 (sonst **505**); Ziel nur `/pfad?frage` — eine ganze Adresse, `//…`, `#` oder Rückstrich: **400**; gestückelt (`Transfer-Encoding`): **411**, zusammen mit `Content-Length`: **400**; zwei verschiedene Längen, eine fortgesetzte Kopfzeile: **400**. `Expect: 100-continue` bekommt nach der Tür ein `100 Continue`. |
| Verbindung | **eine Anfrage je Verbindung**, danach schliesst der Mac (wie §1); **der Kopf muss in 5 s da sein**, das Lesen einer Anfrage darf 30 s dauern, eine Verbindung lebt höchstens 120 s. Höchstens **16 zugleich, je Gegenstelle (Adresse) 8**; ist das Haus voll, schliesst der Mac **die älteste noch unangemeldete** Verbindung (bei einer Gegenstelle an ihrer Grenze: deren älteste), nie eine angemeldete — sind alle angemeldet, bleibt die neue draussen (`Leitungsplaetze`). *Vorher wurde bei 16 jede neue geschlossen: 16 stumme Verbindungen eines Fremden sperrten das iPad aus.* Wer mehrere Adressen im WLAN hat, kann das iPad weiterhin verdrängen, solange es sich nicht angemeldet hat — aber nicht mehr mit einem Gerät. |
| Heim-PC | wartet höchstens **25 s** ohne ein Byte — kürzer als die 30 s der App, damit der Mac «nicht erreicht» sagt, bevor das iPad selbst aufgibt |
| Übertragung | **iPad ↔ Mac: unverschlüsseltes HTTP, im fremden WLAN** (Befund 2 der Sicherheitsdurchsicht vom 01.10.2026, hoch, **nicht behoben**). Wer im selben WLAN mithört, liest die Basic-Anmeldung des iPad (die Zugangsdaten des Mac, bei jeder Anfrage), beim Koppeln die Antwort mit Benutzer und Kennwort, und jede Skizze und jedes Bild. Wer sich im WLAN **als Mac ausgibt** (denselben Dienst anbietet), bekommt die Anmeldung vom iPad sogar geschickt. Mit ihr kann er **über den Mac alles, was die Positivliste erlaubt**: Mappe und Bilder lesen, Skizzen ablegen, rechnen lassen, benennen, abbrechen — bis «Das iPad vergessen» sie zurückzieht. **Die Positivliste begrenzt den Schaden**: das Kennwort des Heim-PC geht nie zum iPad, und Pfade anlegen (`/api/anlegen`), Einstellungen, Assistent, Webseite, Knotenansicht und Brücke sind über den Mac nicht zu erreichen. Die Lösung — TLS mit einem beim Koppeln festgehaltenen Schlüssel — ist **nicht gebaut**; sie entscheidet der Owner. Darum ist die Vermittlung **aus, bis man sie einschaltet**, und unterwegs spricht das iPad über Tailscale direkt mit dem Heim-PC. Mac ↔ Heim-PC: HTTPS über Tailscale, **ohne Proxy des Systems** (`connectionProxyDictionary = [:]`: ein Proxy, den ein fremdes WLAN setzt, sähe sonst Adresse und Zeitpunkt jeder Anfrage). |
| Eine HomeStation | Die App merkt sich **eine** gekoppelte Gegenstelle (§7, Schlüsselbund). Zwischen Heim-PC (zuhause) und Mac (unterwegs) zu wechseln heisst heute: neu koppeln. Wer das nicht will, koppelt nur mit dem Mac und nimmt ihn auch zuhause. |
| Gedächtnis | **Keine Bilder zwischengespeichert** (flüchtige Sitzung, ohne Ablage und Kekse), **keine Anfrage protokolliert** — weder Kopf noch Rumpf noch Pfad. Am Mac bleiben: die Zugangsdaten (Schlüsselbund), dass schon ein iPad gekoppelt hat und ob «iPad über diesen Mac anbieten» an ist (je eine Ja/Nein-Angabe), und im Arbeitsspeicher die Zeit der letzten Anfrage. |

### Die Zeile «iPad» am Mac

`Vermittlerlage` (Kern) mit `wort` aus **steht / lädt / wartet / fehlt** und einem Satz:
*aus* (Wort «wartet», weil die Startzeilen nur diese vier Wörter kennen) — «Aus — im Menü «iPad»
einschalten, wenn ein iPad mitkommt.»; geht jedem anderen Zustand vor, auch einer Zahl;
*lädt* — er bietet sich noch nicht an; *wartet* — kein iPad meldet sich (mit «Letzte Anfrage vor
…», wenn es je eine gab) **oder** eine Zahl gilt («Am iPad koppeln und diese Zahl eingeben: 123 456
(gilt noch 10 min).» — eine geltende Zahl geht vor «verbunden»); *steht* — eine angemeldete
Anfrage kam vor höchstens 30 s («Verbunden, letzte Anfrage vor 4 s.»; das iPad fragt alle 10 s);
*fehlt* — mit Grund, z. B. «Lokales Netzwerk nicht erlaubt: Systemeinstellungen → Datenschutz &
Sicherheit → Lokales Netzwerk.»

**Seit dem 20.10.2026 entscheidet `Ipadzeile.stand` (Kern) die Zeile**, nicht mehr die
Vermittlung allein (Owner-Befund an 0.2.11: das iPad war direkt über Tailscale gekoppelt, die Zeile
sagte «wartet» mit einer Zahl). Reihenfolge: ein offenes Koppelfenster zeigt seine Zahl (ausser der
Heim-PC meldet eine Kopplung **nach** dem Öffnen); die Vermittlung meldet ein iPad → «iPad
gekoppelt · über diesen Mac»; eine ausdrücklich angeforderte Zahl der Vermittlung; das Gerätebuch
(`GET /api/geraete`) meldet ein gekoppeltes iPad → «iPad gekoppelt · direkt · zuletzt vor …»
(steht, solange es sich in den letzten **24 h** meldete; länger nicht → wartet, «seit … nicht
gemeldet»; nie gesehen seit der Kopplung → steht, «zuletzt gesehen: unbekannt»); sonst die
Vermittlung, zuletzt die Vorgabe. Die Vermittlung öffnet **keine Zahl mehr von selbst** beim Start,
nur beim Einschalten von Hand. «Wer rechnet wo» folgt `Ipadzeile.weg`: über den Mac nur, wenn die
Vermittlung an ist und ein iPad über sie spricht (oder der Heim-PC es zuletzt so sah).

### Was geprüft ist, und was nicht

**Geprüft unter Linux** (`swift test` im Kern: `LeitungTests`, `VermittlungTests`,
`VermittlerkopplungTests`, `LeitungsplaetzeTests`): Lesen in beliebigen Stücken, jede Abweisung,
die Grenze am Kopf, das Kopfende in Einzelbytes in linearer Zeit; nur die Positivliste geht
weiter, `;`, Prozentschreibung und andere Schreibweisen nicht; die Koppelwege am Kopf (1 KiB,
tote Zahl ohne Lesen); ein POST ohne Rumpf ist ungewiss, sobald die Leitung stand; die Zeile
«aus»; wer bei vollem Haus geht; der
Kopf des iPad geht nie weiter; ohne Anmeldung geht nichts weiter; genau die zwei Ausnahmen, und
es sind die, die die App als `ohneAnmeldung` führt; Fristen und Versuche; **die App koppelt mit
ihren eigenen Bauformen und Lesern mit dem Mac** und bekommt dessen Zugangsdaten, nicht die des
Heim-PC; «nicht erreicht» legt die Skizze im Parkfach der App zurück ins Fach. In
`tests/test_ipad_geruest.py`: Fassung, Kopplungsregeln, **alle** Sätze der Kopplung (mit «am
Mac» statt «an der HomeStation»), Benutzername und die Grenze des Rumpfs gegen Python; die
Positivliste gegen die Wegtafeln des Servers; Wartezeit des Mac unter der Frist der App; keine
Uhr ohne Ruhezustand; kein Proxy des Systems; Anbieten nur eingeschaltet; der Satz «Lokales
Netzwerk»; die Importe des Mac-Teils.

**Am Gerät unbestätigt — alles, was Netz ist:** dass der Mac sich anbietet und das iPad ihn
findet (`NWListener` mit Dienst und TXT, Bonjour über Hotspot), dass macOS nach «Lokales Netzwerk»
fragt und die Zeile die Ablehnung erkennt, dass die Firewall des Mac die Verbindung durchlässt,
dass `URLSession` den gesetzten `Authorization`-Kopf so hinausgibt, dass der Schlüsselbund des Mac
den Zugang ohne Rückfrage hergibt, und ob die Anzeige «über den Mac» am iPad erscheint. Aus der
Sicherheitsdurchsicht ausserdem: dass `ContinuousClock` über einen Ruhezustand weiterzählt, dass
die Sitzung ihre Messwerte (`requestStartDate`) vor dem Ende der Anfrage liefert, dass ein leeres
`connectionProxyDictionary` wirklich keinen Proxy heisst, und dass die Gegenstelle einer
Verbindung (`NWConnection.endpoint`) die Adresse des Geräts trägt. Der
Mac-Teil ist hier **nicht übersetzt** (Linux kennt `Network` nicht); übersetzt wird er erst in
der Prüfstrecke der Mac-App.

## 9 · Was dieses Blatt nicht ist

Keine Beschreibung der Webseite (`oberflaeche/seite.html`) und keine der Bibliothek. Es
beschreibt die Leitung. Ändert sich ein Weg im Server, fällt `tests/test_ipad_geruest.py`; ändert
sich ein Feld, fällt **nichts** — dieses Blatt ist dann nachzuziehen, in derselben Sitzung.
