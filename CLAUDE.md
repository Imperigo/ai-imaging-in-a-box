# AI Imaging in a Box

Prototyp zur Vertiefungsarbeit an der ETH Zürich (HS26, ITA, Betreuung Gonzalo Casas).
Öffentliches Repo, Apache-2.0.

> **Hinweis zur Entstehung dieser Datei:** Beim ersten Arbeitsauftrag (2026-08-14) war das
> Repo leer — nur eine zweizeilige `README.md`, keine `CLAUDE.md`, kein `LICENSE`. Die vier
> Regeln unten sind aus dem Auftrag des Owners übernommen und hier erstmals schriftlich
> fixiert. Wenn eine ältere, andere `CLAUDE.md` existiert, hat diese Vorrang — bitte melden.

---

## Die vier nicht verhandelbaren Regeln

### 1 · Permissive Lizenzen, ohne GPL/AGPL

Alles, was in das ausgelieferte Produkt eingeht, ist MIT, Apache-2.0, BSD, MPL-2.0, ISC, PSF-2.0 oder CNRI-Python.
**Kein GPL, kein AGPL** — weder als Abhängigkeit noch als gebündelte Komponente.

- GPL/AGPL-Funde werden **ausdrücklich als solche gemeldet**, nie stillschweigend übergangen.
- Modellgewichte zählen mit: Non-Commercial-Lizenzen (FLUX.1-dev, FLUX.2-dev) sind
  ausgeschlossen, auch für daraus abgeleitete LoRAs.

**Präzisierung LGPL (Owner-Entscheid 2026-08-14):** LGPL-Bibliotheken sind zugelassen,
aber ausschliesslich unter drei Auflagen:

1. **Nur hinter einer Prozessgrenze** — eigenes venv, Aufruf als Subprozess, Austausch
   über Dateien. Kein `import` im Produkt-venv.
2. **Unverändert** — wird die Bibliothek selbst angefasst, greift das Copyleft. Wer eine
   Änderung braucht, eskaliert statt zu patchen.
3. **Austauschbar und deklariert** — die Bibliothek muss ersetzbar bleiben, und sie
   gehört mit ihrer Lizenz ins `NOTICE`.

**Ausnahme für Mitgeliefertes (Owner-Entscheid 101, 20.10.2026):** Eine LGPL-Komponente, die
unverändert in einem permissiven Paket mitreist und die niemand direkt einbindet (heute
libquadmath im numpy-Wheel), braucht keine Prozessgrenze — sie bleibt austauschbar und steht im
`NOTICE` (`AUFLOESUNG: Mitgeliefert`). Für alles, was wir selbst einbinden, gilt Auflage 1 weiter.

Dieselben drei Auflagen gelten für GPL-Komponenten, die als eigenständiges Programm
aufgerufen werden (Blender, IfcOpenShell) — siehe Regel 2.

**Präzisierung Schriften (Owner-Entscheid 2026-09-22):** Schriftdateien unter der **SIL
Open Font License (OFL-1.1)** sind zugelassen — ausschliesslich Schriften (heute IBM Plex
und Instrument Serif für die Oberflächen), unverändert und mit ihrer Lizenz im `NOTICE`
deklariert. Die OFL ist permissiv, stand aber nicht in der Liste oben; sie gilt nur für
Schriften, nicht für Code.

**Präzisierung Texturen und Himmelsbilder (Owner-Entscheid 107, 2026-10-20):** Bilddaten unter **CC0**
(gemeinfrei, z. B. ambientCG, Poly Haven) sind zugelassen — ausschliesslich Texturen, Materialkarten und Himmelsbilder
(HDRI), unverändert und mit Quelle im `NOTICE` deklariert. CC0 gilt nur für Bilddaten, nicht für Code.

**Präzisierung Forschungsmodelle (Owner-Entscheid 2026-09-29):** Modellgewichte unter einer
Forschungslizenz (heute Qwen-Image-2.1, «research or evaluation purposes only») dürfen für die
Vertiefungsarbeit **rechnen**, weil ein Verkauf noch fern ist — ausschliesslich unter vier Auflagen:

1. **Nur am Heimrechner und nur mit Schalter** — geladen wird nur mit
   `AIIMAGING_FORSCHUNGSMODELLE=1`, gesetzt für einen Messlauf, nie dauerhaft.
2. **Nie Vorgabe, nie bestellbar** — kein Vorgabe-, Vorschau- oder Rückfallmodell, nicht in
   `waehle(kommerziell=True)`, nicht über den Bestellweg von KosmoOrbit.
3. **Markiert** — jeder Lauf trägt `nur_forschung`; `pruefe_lizenz` sagt weiter «nicht im
   Produkt». Die Gewichte liegen nicht im Repo und stehen als «nicht ausgeliefert» im `NOTICE`.
4. **Vor einem Verkauf entfernt oder lizenziert** — das gilt auch für darauf trainierte LoRAs.

Die Ausnahme gilt je Registereintrag (`Backbone.nur_forschung` mit Begründung), nicht für alles
Nicht-Kommerzielle: FLUX.1-dev und FLUX.2-dev bleiben ausgeschlossen.

**Präzisierung Einbau mit offener Lizenz (Owner-Entscheid E128, 2026-09-30):** Qwen-Image-2.1
wird **regulär eingebaut**, nicht nur für die Forschung; die Lizenz wird **vor einer
Veröffentlichung** gelöst (kommerzielle Lizenz oder Tausch). Das ersetzt für dieses Modell die
Forschungs-Ausnahme, unter drei Auflagen:

1. **Bestellbar, aber nie Vorgabe** — auch über KosmoOrbit, ohne Schalter; nie Vorgabe-,
   Vorschau- oder Rückfallmodell, nicht in `waehle(kommerziell=True)`.
2. **Markiert bis ins Ergebnis** — jeder Lauf trägt `lizenz_offen`, jedes Ergebnis
   `engine_license_open: true`; `pruefe_lizenz` sagt weiter «nicht im Produkt». Der
   Lizenzwächter von KosmoOrbit sperrt damit eine Veröffentlichung.
3. **Vor einer Veröffentlichung gelöst oder entfernt** — gilt auch für darauf trainierte LoRAs.

Die Freigabe gilt je Registereintrag (`Backbone.lizenz_offen` mit Begründung). Die
Forschungs-Ausnahme bleibt als Mechanismus für künftige Forschungsmodelle bestehen.

**Nachtrag 02.11.2026 (Visbox 0.3.74, A0093):** Qwen-Image 2.1 und alle übrigen Bildwerkzeuge ausser Z-Image Turbo
sind in der Knotenansicht gesperrt, bis ihr Start vom Render gemessen ist (Bezug E128, E146, E153; «Immer vom Render»).

**Präzisierung Fremdprogramme, vom Nutzer installiert (Owner-Entscheid 79, 2026-10-13):**
Proprietäre Programme (heute Epic **RealityScan**) dürfen über eine Brücke aufgerufen werden —
ausschliesslich unter vier Auflagen:

1. **Nie mitgeliefert** — kein Binary, kein Installer, kein Download durch uns. Der Nutzer
   installiert es selbst, mit eigener Lizenz (RealityScan: eigener Platz, gratis unter 1 Mio. USD
   Umsatz in 12 Monaten, sonst 1250 USD je Platz und Jahr).
2. **Nur als Prozess, nur auf dem Rechner seines Lizenznehmers** — Befehlszeile oder lokale
   Fernsteuerung; nie als Dienst für Dritte (RealityScan-EULA §1.2 c/d: keine Nutzung durch
   Dritte, kein Hosting, kein «service bureau»). Darum nie über den Bestellweg von KosmoOrbit
   für Kunden.
3. **Nie Voraussetzung** — der offene Weg (heute gsplat + Open3D, Apache-2.0/MIT) liefert
   dasselbe Ergebnis in geringerer Güte; fehlt das Fremdprogramm, läuft der offene Weg.
4. **Deklariert** — im `NOTICE` als «nicht ausgeliefert, vom Nutzer installiert», mit Lizenz.

**Plattform-Bausteine:** Die Apple-Frameworks der iPad-App (SwiftUI, PencilKit, Network,
Security) gehören zur Plattform wie das Betriebssystem und werden nicht mitgeliefert. Sie
stehen als Vermerk im `NOTICE`, nicht als Abhängigkeit.

### 2 · Blender nur als externer Prozess, nie als Add-on

Blender ist GPL. Die saubere Grenze ist der **Prozessaufruf**, nicht der Import.

- Erlaubt: `blender --background --python script.py` als Subprozess.
- Verboten: `import bpy` im Produkt-venv, das `bpy`-PyPI-Wheel, jede Add-on-Verpackung
  (`bl_info`, `register()`/`unregister()`), jede Abhängigkeit von einer laufenden Blender-UI.
- Das Blender-Binary wird als GPL-Komponente im `NOTICE` deklariert, nicht einverleibt.

### 3 · Keine echten Projektdaten, keine darauf trainierten Gewichte im Repo

- Keine Bürodaten, keine Kundenprojekte, keine IFC/Pläne/Renders aus echten Aufträgen.
- Keine LoRAs oder Checkpoints, die auf solchen Daten trainiert wurden.
- Auch keine Büro-, Kunden- oder Projektnamen in Pfaden, Kommentaren oder Testfixtures.
- Testdaten sind synthetisch und im Repo erzeugbar.

### 4 · Der Kern ist eine Bibliothek, ohne Oberfläche aufrufbar

Jede Fähigkeit muss aus Python heraus nutzbar sein, ohne dass eine GUI läuft.

- Die Oberfläche ist eine dünne Schicht über der Bibliothek, nie deren Voraussetzung.
- Kein `import bpy` und kein UI-Framework-Import im Kern.
- Faustregel: Was nur über einen Klick erreichbar ist, existiert nicht.

---

---

## Arbeitsregeln

### Das Lexikon wird mitgeführt

`docs/LEXIKON.md` erklärt jeden nicht-architektonischen Fachbegriff des Projekts für
Leser:innen ohne Informatikhintergrund. Es ist Anhang der Vertiefungsarbeit, kein
Nebenprodukt.

**Pflicht bei jeder Sitzung:** Taucht ein Fachbegriff in Code, Commit, Erklärung oder
Gespräch auf, der dort noch nicht steht, wird er nachgetragen — in derselben Sitzung,
nicht später. Definitionen sind für Laien geschrieben: was es ist, wozu es dient, und
wo es im Projekt vorkommt. Keine Definition, die einen anderen unerklärten Fachbegriff
voraussetzt.

### Jede Sitzung wird protokolliert

Nach `docs/sitzungen/JJJJ-MM-TT_sitzung-NN.md`. Die Gespräche tragen Entscheidungen und
Begründungen, die sonst nur im Kontext des Modells existieren — und der geht mit der
Sitzung verloren. Was nicht in einer Datei steht, ist weg.

Ins Protokoll gehören: getroffene Entscheidungen **mit Begründung**, korrigierte
Fehlannahmen (die kehren wieder), geprüfte Befunde samt Prüfweg, die Fragen des Owners,
und was am Ende offen blieb. Kein wörtliches Gesprächsprotokoll — die Substanz.

`docs/PLAN.md` wird in derselben Sitzung fortgeschrieben: Erledigtes abhaken, nicht
löschen.

### Aufträge gehören in das Repo, nicht in den Chat

**Es gibt drei Worker, und sie können nicht dasselbe** (Owner-Hinweis 2026-08-22,
erweitert 2026-08-26):

* **`local` — die HomeStation.** GPU, Blender, `.venv-ifc`, unser Repo. Misst, rendert,
  prüft. Liest `auftraege/offen/` und legt Ergebnisse daneben.
* **`cloud` — der Worker an KosmoOrbit.** Hat unser Repo **nicht**; er hält **ihren
  Vertrag** und ihre Warteschlange. Was er tun soll, betrifft nie unseren Code.
  **Name seit 29.09.2026 (Owner-Hinweis):** «KosmoOrbit Int 1» — der Integrator, Zweig
  `claude/kosmo-orbit-v1-build-pzxkbj`. Er arbeitet mit Hilfs-Sitzungen «KosmoOrbit Int 2–5»
  auf Zweigen `claude/v016-*`; die spielen **nicht** selbst ein, eingespielt wird immer bei
  Int 1. Blätter und Rückmeldungen gehen weiter an «Integrator» bzw. «KosmoOrbit Int 1» (in
  ihren Eingang `kosmo-orbit/docs/auftraege-kosmovis/`). Ihre Liste:
  `kosmo-orbit/docs/AUFTRAEGE-AN-WORKER.md`.
* **`ui` — der Kosmo-UI-Worker.** Seit dem 26.08.2026 zuständig für die **ganze
  Oberfläche** von KosmoOrbit. Er hat unser Repo **als Quelle** — ein Auftrag in
  `auftraege/offen/` erreicht ihn also über git.

Ein Messauftrag an den Cloud-Worker wäre unerfüllbar, ein Vertragsauftrag an die
HomeStation liefe ins Leere, und ein Oberflächenauftrag an einen von beiden landete bei
jemandem, der die Oberfläche nicht mehr baut. `auftrag.py` verlangt das Feld `worker`
darum als Pflicht.

**Warum `ui` und `cloud` getrennt bleiben, obwohl beide „drüben" sind:** Vertrag und
Oberfläche sind zwei Gegenstände. *Welchen Feldnamen ein QA-Block je Kamera bekommt*, ist
eine Vertragsfrage; *ob neben der Zahl ihr Vorbehalt steht*, eine Oberflächenfrage. Beide
an dieselbe Stelle zu schicken hiesse, dass eine liegen bleibt, weil sie nicht zum Auftrag
des Lesers gehört.

**Was beim UI-Worker landet:** jeder Punkt zur Oberfläche, der bei der eigenen Arbeit
auffällt — ein Bedienelement ohne Wirkung, eine Zahl ohne ihren Vorbehalt, ein Zustand,
den die Anzeige auf zwei rundet. Sie werden **gesammelt und als Auftrag weitergegeben**,
nicht im Vorbeigehen erwähnt.

**Der Auftrag trägt seine Anweisung vollständig in sich** (Owner-Wunsch 2026-08-22). Bis
dahin galt: Auftragsdatei ins Repo, Prompt in den Chat. Das hiess für den Owner, jeden
Auftrag von Hand hin- und herzukopieren — Arbeit, die niemand tun sollte, und eine
Fehlerquelle obendrein.

Neu gilt: **Was der Worker wissen muss, steht in der Auftragsdatei.** Was zu tun ist, in
welcher Reihenfolge, was zurückkommen soll, und was **nicht** getan werden soll. Kein
„siehe Dokument XY", sondern der Inhalt — ein Auftrag, der auf etwas verweist, das der
Worker erst suchen muss, ist ein halber Auftrag.

Im Chat steht danach höchstens **ein Satz**: dass der Auftrag liegt und was er fragt.

Faustregel wie bei der Oberfläche: Was der Owner erst zusammensuchen muss, existiert nicht.

### Der Einbau ist das Ziel, nicht der Bau

**Owner-Auftrag 26.08.2026**, und er verschiebt den Massstab dieser Arbeit:

> *«Sorge dafür, dass andere Worker immer alles einbauen in die Software — das ist
> Endziel. Du verteilst, wo was hin muss, und du bist verantwortlich, dass sie es einbauen
> und mir dann bestätigst.»*

Damit ist gebauter Code **kein Ergebnis mehr, sondern eine Zwischenstufe.** Das Ergebnis
ist Code, der in KosmoOrbit läuft. Dazwischen liegen drei fremde Wartende, und keiner von
ihnen liest Gedanken.

Vier Pflichten folgen daraus:

1. **Verteilen.** Jeder offene Posten hat einen **Adressaten** — `local`, `cloud` oder
   `ui`. «Niemand» war bis zum 26.08.2026 eine zulässige Angabe im Einbau-Stand; sie ist
   es nicht mehr. Ein Posten ohne Adressaten wird nie eingebaut, und es fällt keinem auf.
2. **Nachhalten.** Der Rückstand wird **gezählt, nicht geschätzt**: `aiimaging.einbau`
   und `tools/einbau.py` sagen, welcher Auftrag wie lange bei wem liegt. Was von Hand
   gezählt wird, wird irgendwann nicht mehr gezählt.
3. **Einbauen lassen heisst einbauen beauftragen.** Ein Messauftrag ist kein
   Einbauauftrag. Wer eine Zahl liefert, hat nichts eingebaut — der Auftrag muss sagen,
   *was in die Software kommt*, und die Rückgabe muss den Einbau belegen, nicht die
   Messung.
4. **Bestätigen.** Was eingebaut ist, wird dem Owner gemeldet — mit Beleg und Datum, im
   Einbau-Stand abgehakt. **Nicht** gemeldet wird, was gebaut ist: Das ist der Unterschied,
   um den es in diesem Auftrag geht.

**Der Zustand dazwischen hat einen eigenen Namen.** Was bei uns fertig ist und drüben
ungeprüft, heisst im Einbau-Stand `gebaut, am Gerät unbestätigt` — weder erledigt noch
offen. Die dritte Antwort dieses Projekts, angewandt auf den Einbau.

**Und der stillste Weg ist der dritte.** Die HomeStation führt `tools/homeworker.py` und
`tools/abholen.py` **aus diesem Repo** aus: Ein `git pull` dort ändert, was gerechnet
wird, ohne dass irgendwo ein Posten umspringt. Eine Verhaltensänderung auf diesem Weg
**wird angesagt, bevor sie ankommt** — sonst sieht sie drüben aus wie ein Fehler.

**Ein Messauftrag an die HomeStation braucht keine Rückfrage** (Owner-Freigabe
2026-08-26): *«Schicke Aufträge an den Local Worker immer, wenn du HomePC-Tests
benötigst.»* Was GPU, echte Gewichte oder einen Blick auf das fremde Backend braucht,
wird als Auftrag abgelegt — nicht als Frage an den Owner und nicht als Vorbehalt in einem
Dokument. **Eine Messung, die hier nicht geht, ist keine offene Frage, sondern ein
unverschickter Auftrag.**
### Oberfläche wird gezeichnet, bevor sie gebaut wird

**Owner-Vorgabe 21.09.2026:** *«Nutze immer für UI- und UX-Arbeiten.»* Gemeint ist die
Entwurfsfläche — das gezeichnete Dokument, auf dem die Bildschirme als Blätter
nebeneinander liegen.

Ab sofort gilt für **jede** Arbeit an Bedienung und Aussehen:

1. **Erst zeichnen, dann bauen.** Ein Bildschirm, über den entschieden werden soll, wird
   als Blatt gezeichnet. Fragen zur Bedienung lassen sich an einem Bild stellen, an einem
   fertigen Programm nicht mehr — *wer erst baut und dann fragt, hat die Antwort schon
   gegeben.*
2. **Eine Fläche, nicht viele.** Es gibt **eine** Entwurfsfläche für Visbox, und neue
   Blätter kommen auf sie darauf. Eine zweite anzulegen heisst, zwei Stände zu haben, von
   denen einer still veraltet.
   → `https://claude.ai/artifact/DBiXUJ6LLMhBJrZ6asg8fa` («Visbox iPad — Stift zu Bild»)
3. **Was entschieden wird, kommt ins Repo.** Die Fläche trägt das Bild, aber nicht das
   Gedächtnis: Entscheide gehören in `docs/ENTSCHEIDE_IPAD_2026-09-21.md` (oder das
   Nachfolgeblatt), Begriffe ins Lexikon, der Verlauf ins Sitzungsprotokoll.
   *Ein Entscheid, der nur in einem Bild steht, ist beim nächsten Öffnen eine Vermutung.*

### Der Owner schreibt die Arbeit, Claude schreibt die Unterlagen

**Owner-Entscheid 21.09.2026:**

> *«Die Arbeit musst du nicht schreiben, das mach ich. Ich möchte nur, dass du immer
> sauber dafür einfach das Dokument schreibst von den Schritten und so.»*

Damit ist die Rollenteilung für den Text festgelegt: **Der fertige Text der
Vertiefungsarbeit ist Sache des Owners.** Claude liefert die Unterlage dazu — was gebaut
wurde, in welcher Reihenfolge, mit welcher Begründung, und was dabei offen blieb.

Das Blatt dafür ist `docs/PRODUKT_DIE_SCHRITTE.md`. Es wird **in derselben Sitzung
fortgeschrieben, in der gebaut wird** — wie das Lexikon und wie `docs/PLAN.md`.
*Ein Standblatt, das nachgezogen wird, wenn Zeit ist, steht irgendwann auf einem alten
Stand — und ein alter Stand sieht genauso aus wie ein aktueller.*

Die Kapitelentwürfe in `docs/arbeit/` bleiben stehen: Sie sind Material, kein Ersatz für
den Text des Owners. Neue Kapitel werden **nicht** von sich aus angefangen.

### Wie im Chat geantwortet wird

**Owner-Vorgabe 10.09.2026, und sie gilt ab sofort für jede Antwort:**

> *«Antworte mir bitte nur noch in kompakten Paketen mit gefassten, einfachen Aussagen —
> für mich als Laien easy zu verstehen: was erledigt ist, was noch offen ist, kurz was
> gemacht wurde, und wie es weitergeht.»*

Und die Rollenteilung, die dahintersteht: **Der Owner ist der Visionär und Denker, Claude
der Ausführer und Spezialist.** Der Owner muss nicht wissen, *wie* etwas gebaut ist, um zu
entscheiden, *ob* es gebaut wird. Eine Antwort, die ihn zwingt, sich durch Fachsprache zu
einer Entscheidung durchzuarbeiten, hat ihre Aufgabe verfehlt.

**Die vier Blöcke, immer in dieser Reihenfolge:**

| | |
|---|---|
| **Erledigt** | Was jetzt fertig ist. Ein Satz je Punkt. |
| **Offen** | Was noch aussteht — und **bei wem** es liegt. |
| **Gemacht** | Kurz, in einfachen Worten, was dafür getan wurde. |
| **Wie weiter** | Der nächste Schritt, und wo eine Entscheidung des Owners nötig ist. |

**Was das für die Sprache heisst:**

* **Fachbegriffe nur, wenn sie unvermeidlich sind — dann mit drei Wörtern Erklärung.**
  Nicht «ρ über die Bauwerksmaske», sondern «wie gut das Bild zur Geometrie passt,
  gemessen nur auf dem Gebäude».
* **Zahlen nur, wenn sie eine Entscheidung tragen.** Eine Zahl ohne Folge ist Ballast.
* **Kein Herleitungsweg.** Der gehört ins Protokoll, nicht in den Chat.
* **Kurz.** Wer alles erzählt, sagt nichts.

**Was dadurch nicht wegfällt:** *Schlechte Nachrichten bleiben drin.* Kompakt heisst nicht
geschönt — ein Befund, der eine Annahme umwirft, gehört unter **Erledigt** oder **Offen**,
in einfachen Worten und ohne Beschönigung. Die Genauigkeit wandert in die Dokumente; sie
verschwindet nicht.

**Fragen an den Owner nur über die Zentrale (Owner-Entscheid 112, 20.10.2026; ersetzt die Vorgabe vom
08.10.2026):** Eine Entscheidung, die beim Owner liegt, geht **nur** als Zentrale-Nachricht (`art: frage`, an
`owner` und `homestation`) — als Auswahlfrage mit Empfehlung als erster Option. Die HomeStation stellt sie ihm
gebündelt als Klickfrage. **Im Chat wird nicht zusätzlich gefragt** (*Anlass: «teils fragst du doppelt … einmal hier
und einmal beim Vis-Worker, genau das gleiche»*). Fragt der Owner im Chat selbst etwas, wird dort geantwortet.
**Und jede Angabe in der Frage wird vorher gegen den eigenen Kern geprüft** (Lehre vom 08.10.2026,
Protokoll 74 §68): Eine Frage ist so gut wie die Zahlen darin.

*Die ausführliche Fassung steht weiterhin im Sitzungsprotokoll und in den Dokumenten unter
`docs/` — dort ändert sich nichts. Was sich ändert, ist allein die Antwort im Chat.*

### Eigene Zweige im KosmoOrbit-Repo (Owner-Entscheid 65, 01.10.2026)

Bis zum 01.10.2026 ging alles, was Visbox drüben brauchte, als Auftrag an den Integrator oder
den UI-Worker — und wartete dort. **Seither bauen wir es selbst:** alles für Visbox und das
KosmoVis-Werkzeug (Vis-Station, Vertrag Bild/Ergebnis, ihre Proben) im Repo
`Imperigo/architektur-cosmos`, **auf eigenem Zweig** `claude/kosmovis-*`, mit ihren Proben und
Toren grün. Fertig ist es erst, wenn **KosmoOrbit Int 1** es eingespielt hat: Wir melden den
Zweig mit einem Blatt in seinem Eingang (`kosmo-orbit/docs/auftraege-kosmovis/`) und führen
**nie selbst** in seinen Zweig zusammen. Was nicht Visbox ist, fassen wir dort nicht an; ihre
Regeln (dortige `CLAUDE.md`) gelten auf dem Zweig wie hier unsere.

### KosmoVis und Visbox immer auf demselben Stand (Owner-Vorgabe 14.10.2026)

> *«Grundsätzlich immer alles für beide Softwares, also KosmoOrbit und Visbox — ohne dass ich es freigeben muss. KosmoVis ist
> immer auf demselben Stand wie Visbox.»*

Jede Änderung am Vis-Werkzeug geht **in beide**: in KosmoOrbit auf eigenem Zweig `claude/kosmovis-*` (gemeldet an Int 1,
wie oben), in Visbox in die Kopie unter `kosmovis/` (`tools/kosmovis_uebernahme.py`, vorab Geändertes in `HERKUNFT.json`
unter `geaendert` mit Grund, bis Int 1 eingespielt hat und die Kopie nachgezogen ist). Was KosmoOrbit drüben am
Vis-Werkzeug weiterbaut, zieht Visbox **von sich aus** nach, ohne Frage an den Owner. Was nicht Vis-Werkzeug ist, geht
weiter als Auftrag an den Integrator bzw. den UI-Worker. *Anlass: Die Kopie stand drei Wochen still, und der Owner sah am
Mac noch die alten Knoten.*

**Und die Oberfläche ist dieselbe (Owner-Entscheid 115, 20.10.2026, stehend):** *«ansichten ui und ux sollte zu
kosmovis identisch sein immer».* Die Visbox-Ansichten übernehmen die KosmoOrbit-Vis-Oberfläche 1:1 — Gestaltung,
Abstände, Pillen, Legende, Verhalten und die Kopfteile; was in KosmoOrbit über Inseln läuft (Assistent, Einrichten …),
läuft auch in Visbox als Insel. Ausnahmen nur, wo eine Funktion in Visbox fachlich nicht existiert — benannt im
Abgleich-Blatt. Eine Probe hält die Kopie wortgleich und wird beim Bau rot, sobald sie abweicht.

### Die Knotenansicht ist die Arbeitsfläche zum Rendern (Owner-Klarstellung 14.10.2026)

> *«Bei beiden Softwares ist die Node-Tree-Oberfläche die offizielle Rendering-Arbeitsfläche für den Architekten.»*

In KosmoOrbit wie in Visbox wird ein Bild **in der Knotenansicht** bestellt, verglichen und abgelegt. Andere Flächen
(die Visbox-Seite, das iPad) liefern zu — Skizzen, Mappe, Standpunkte —, sind aber keine zweite Arbeitsfläche. Was ein
Architekt zum Rendern braucht, kommt als Knoten oder an einen Knoten, nicht auf eine Nebenseite (Entscheid 94).

### KI-Bild nur für Entwürfe und Varianten, nicht für Grundlagen (Owner-Klarstellung 15.10.2026)

> *«AI Imaging brauchen wir ja nur für Entwürfe und Varianten und evtl. als Add-on fürs Rendering — nicht für
> Grundlagen-Darstellungen wie Gaussian Splats oder Punktwolken.»*

Grundlagen — der Bestand aus Fotos (Gaussian Splat, Netz mit Textur), Punktwolken, Vermessung — werden **direkt
dargestellt**, so wie sie aufgenommen sind; sie gehen nicht durch das Bildmodell. Das KI-Bild ist für den **Entwurf**
da (Skizze, Varianten, Stimmungen) und höchstens als Zusatz beim Rendern. Eine Messung, die prüft, ob das Bildmodell
eine Grundlage «richtig nachmalt», beantwortet die falsche Frage (Entscheid 97, Anlass `auf-20261015-287` B).

**Und wie weit (Entscheid 97a, gleicher Tag):** *«User entscheidet. Grundsätzlich gilt: möglichst viel soll modelliert
sein, und dem AI Imaging die Grundlagen so weit wie es geht liefern. AI Imaging kann gut Skizzen, Varianten und Stimmung,
gewisse Dinge gut ergänzen oder schnelle Änderungen.»* Ob der Bestand im fertigen Bild direkt gerendert oder von der KI
mitgemalt wird, wählt der Architekt am Bild — die Vorgabe ist: so viel wie möglich modelliert und als Grundlage an die KI
geliefert (Tiefe, Masken, Vorschaubild), die KI ergänzt.

**Messmodelle bleiben (Owner-Entscheid über den Integrator, 15.10.2026):** Der Grundsatz betrifft nur **erzeugte
Bilder**. Modelle, die im Splat-Weg messen oder prüfen — die Personen-Maske, die MoGe-2-Gegenprobe —, bleiben.

### Visbox steht für Leser allein (Owner-Entscheid 100, 20.10.2026)

> *«Für die Vertiefungsarbeit nichts von KosmoVis und KosmoOrbit erwähnen — das ist wie ein anderes Projekt; für die
> Vertiefungsexperten ist nur wichtig, was Visbox ist.»*

Was **Leser** sehen — Architektur-Blatt, die Visbox-Karten der Tafel (eigenes Abteil für Visbox Mac und iPad),
`docs/PRODUKT_DIE_SCHRITTE.md`, das Material in `docs/arbeit/` — nennt KosmoOrbit, KosmoVis, Integrator, Zentrale und
die anderen Worker **nicht**. Die Knotenansicht ist dort «die Knotenansicht von Visbox», ohne Herkunft (100a). Die
**Arbeitsunterlagen** (Protokolle, Plan, Einbau-Stand, Aufträge, Entscheide) bleiben, wie sie sind; die Zusammenarbeit
steht dort weiter. Der Ordner `kosmovis/` bleibt vorerst (100b).

### Nachrichten über die Zentrale (Owner-Entscheid 06.10.2026, abends)

Bis dahin konnte diese Cloud-Sitzung andere Sitzungen nicht erreichen; der Owner leitete jede Zeile
von Hand weiter. **Seither laufen alle Nachrichten zwischen den Workern über die «Zentrale»** — die
Sitzung des Home-PC-Workers. Der Owner leitet nichts mehr weiter.

* **Senden:** eine Datei `eingang/<JJJJMMTT-HHMMSS>-kosmovis-an-<an>-<stichwort>.json` (Zeit UTC,
  Schema `kosmo.zentrale/v1`: `von`, `an`, `art` auftrag/meldung/frage/antwort, `betreff`, `text`
  vollständig, `bezug`, `antwort_erwartet`, `dringend`) auf den Zweig `zentrale` im KosmoOrbit-Repo,
  über eine eigene Arbeitskopie, **nur diese eine Datei**, `git push origin HEAD:zentrale` (bei
  Zusammenstoss `pull --rebase`). Das Protokoll steht in `README.md` auf diesem Zweig.
* **Nie** andere Dateien auf `zentrale` ändern; `stand/` und `erledigt/` schreibt nur die Zentrale.
  Der Stand jeder Nachricht steht in `stand/STAND.md`.
* **Adressen:** `integrator`, `ui`, `prepare`, `homestation`, `owner`; mehrere als Liste.
* **Aufträge an die HomeStation** liegen weiter als Datei in `auftraege/offen/`; dazu eine kurze
  Zentrale-Nachricht an `homestation` mit dem Verweis.
* Was uns zugestellt wird und eine Antwort erwartet, beantworten wir ebenso (`art: antwort`,
  `bezug` = Kennung).
* Keine Kennwörter, Tokens, Hosts, IPs oder privaten Namen in Nachrichten (Regel 3 gilt).

Die Antwort im Chat an den Owner nennt darum keine «bitte weitergeben»-Zeilen mehr, sondern sagt,
was über die Zentrale gesendet wurde.

### Git

Innerhalb dieses Repos entscheidet Claude eigenständig über Zweige und Zusammenführungen
(Owner-Freigabe 2026-08-14). Gearbeitet wird auf Themenzweigen; ist ein Stand in sich
schlüssig und geprüft, wird nach `main` zusammengeführt. Ein Pull Request wird nur
angelegt, wenn wirklich etwas zu besprechen ist. Ausserhalb dieses Repos wird nichts
ohne Rückfrage geändert — ausgenommen die eigenen Zweige im KosmoOrbit-Repo (oben).

Commit-Messages tragen das *Warum*, nicht das *Was*.

---

## Arbeitsstand

Der erste Auftrag war ausdrücklich **kein Bau**, sondern eine Lagebeurteilung:
→ `docs/LAGEBEURTEILUNG_2026-08-14.md`

Diese Datei nennt für jeden offenen Baustein die Lizenz, meldet GPL/AGPL-Funde explizit
und benennt, wo der Prototyp eigenständig werden muss statt Bestehendes zu verdoppeln.

Es ist noch kein Code geschrieben.
