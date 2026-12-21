# Lizenzprüfung Prüfbericht als PDF · welche Bibliothek in die Zusatzgruppe `bericht` darf

**Stand:** 2026-12-19 · **Auftrag:** A1210 «Prüfbericht als PDF» · **Basis:** `fab/visbox/int-0377-vorab`
(Kopf `d7537b53`) · **Prüfraster:** Regel 1 aus `CLAUDE.md` (permissiv, kein GPL/AGPL, auch nicht als
gebündelte Komponente; LGPL nur hinter einer Prozessgrenze; Schriften nur unter OFL-1.1; Ausnahme 101
nur für unverändert Mitgeliefertes unter LGPL). Dies ist keine Rechtsberatung, sondern eine
technische Einordnung.

**Nachgeführt in Runde 2 (2026-12-19):** Die Steuerung hat die Wahl nach Owner-Antwort 27
(«Steuerung prüft Lizenzen zuerst», `plan/visbox-vision.md`) und Regel 1 selbst getroffen; die
Frage F-A1210-01 aus Runde 1 ist damit beantwortet und an den Owner nicht mehr offen. Geprüft
wurden pdfme, fpdf2 und der Weg ohne Bibliothek. **Gewählt ist der Weg ohne Bibliothek:** der
Bericht schreibt das PDF mit der Standardbibliothek (`src/aiimaging/bericht_pdf.py`). Keine neue
Abhängigkeit, keine Zusatzgruppe `bericht`, `dependencies` bleibt leer. Begründung und Messung
in Abschnitt 7; die Abschnitte 0 bis 6 sind der Stand von Runde 1 und bleiben als Beleg stehen.

---

## 0 · Ergebnis in vier Sätzen (Runde 1)

1. **reportlab ist nicht zulässig, solange der Owner nichts anderes entscheidet.** Sein Code ist
   BSD-3-Clause, aber sein Wheel bringt eine **GPL-2.0-Schrift** (`DarkGardenMK`) und zwei Gruppen
   von Schriften **ohne Lizenzdatei** (Type-1 von Monotype, darunter Arial, und Type-1 von Adobe) mit. Regel 1 sagt:
   «Kein GPL, kein AGPL, weder als Abhängigkeit noch als gebündelte Komponente.»
2. **Darum steht keine PDF-Bibliothek in `pyproject.toml`**, `dependencies` bleibt leer, die
   Zusatzgruppe `bericht` entsteht erst, wenn die Bibliothek in der Tabelle unten «zulässig» trägt
   (die Probe `tests/test_a1210_bericht_pdf.py` hält das fest).
3. **Empfohlen wird `pdfme` 0.5.0** (MIT, reines Python, keine Abhängigkeit, keine Schrift und
   keine Binärbibliothek im Wheel). Das Wheel wurde gelesen, aber **nicht ausgeführt**; seine
   Eignung (Textauszug, Umlaute, PNG) ist ungeprüft (Abschnitt 4).
4. Die Entscheidung ist die Frage F-A1210-01 an den Owner (Abschnitt 5, im Feld `owner_frage` der
   Meldung). Bis dahin ist der Bau des Berichts angehalten; die fertige Vorlage mit reportlab
   (13 Proben grün) liegt auf dem Zweig `vorlage-reportlab-A1210` und wird **nicht** eingespielt.

---

## 1 · Umfang und Prüfweg

**Umfang.** Die Kandidaten für «Bibliothek, die ein PDF mit Text und Bild schreibt»: `reportlab`
(der Standard), `pdfme` (reines Python) und `pikepdf` (nur als Gegenprobe gelesen). Dazu die
Abhängigkeiten dessen, was gewählt würde, und `pypdf`, das die Probe zum Lesen des Textauszugs
braucht (nur Tests, nie Laufzeit).

**Prüfweg je Paket** (wie `docs/LIZENZPRUEFUNG_BINAER_2026-08-18.md`, Weg 2):

1. Paketmetadaten wörtlich aus `METADATA` (`License-Expression`, `License`, Klassifikatoren,
   `Requires-Dist`).
2. Lizenzdatei aus dem Wheel gelesen, SHA-256 unten.
3. **Alle Nicht-Code-Dateien des Wheels aufgelistet** (Schriften, Binärbibliotheken, Lizenzordner).
   Dieser Schritt hat den Fund an reportlab erbracht; die Metadaten allein hätten «BSD» gesagt.
4. Wo eine Schrift ohne Lizenzdatei kommt: der Vermerk im Schriftkopf gelesen (`strings`).

**Was nicht lief.** `pdfme` wurde mit `pip download --no-deps` geholt und als Wheel geöffnet, aber
nicht installiert: die Installation lehnte die Schutzstufe der Sitzung ab, und ein Umweg über
einen Suchpfad wäre dieselbe Handlung gewesen. Alles zu `pdfme` unten ist darum **gelesen, nie
ausgeführt**.

---

## 2 · Tabelle

Urteile: «zulässig», «nicht zulässig», «nicht weiter geprüft». Die Spalte «Beleg» nennt die Quelle.

| Paket | Fassung | Lizenz | Urteil | Beleg |
|---|---|---|---|---|
| reportlab | 5.0.1 | BSD-3-Clause (Code); im Wheel zusätzlich GPL-2.0 (DarkGardenMK), Monotype-Schriften (Arial und Verwandte) ohne Lizenzdatei, Adobe-Type-1 ohne Lizenzdatei, Bitstream Vera | nicht zulässig (Owner-Tor Lizenzen, F-A1210-01) | `LICENSE` SHA-256 `ef831761646313921375fc2cb888e8eeaf7da213d0b92852c10c42f3a0b4d138`; Abschnitt 3 |
| pdfme | 0.5.0 | MIT | zulässig (Lizenz; in Runde 2 ausgeführt und als Weg verworfen, Abschnitt 7) | Wheel `pdfme-0.5.0-py3-none-any.whl` SHA-256 `4868928f0077b5b9646ddb43f8c2fe5c621a25be2547bd3cac8a69438612a6bf`, `LICENSE` SHA-256 `b6f2b1c07062a2ab8c91ea01a463354c6860626ddc69a4fa80cde172884eb8f1`; kein `Requires-Dist`, keine Schrift, keine Binärdatei |
| pillow | 13.0.0.post1 | MIT-CMU | zulässig (steht schon in `dev`; bei pdfme nur ein ortsgebundener Import, `image.py` Zeile 161) | `LICENSE` SHA-256 `dda12a98c1979cf3d94df1cff45d27a4cb3f04a60c76f76902ac54cac03ec0ce`; Binärprüfung `docs/LIZENZPRUEFUNG_BINAER_2026-08-18.md` |
| charset-normalizer | 3.5.1 | MIT | zulässig (nur Abhängigkeit von reportlab, bei pdfme entfällt sie) | `LICENSE` SHA-256 `6d0d41bfe170ac6c7dc248c9a63e254d0fb45a60d50a8257d0af92c6e249b887` |
| pypdf | 6.17.0 | BSD-3-Clause | zulässig (nur Tests: liest den Textauszug; im Wheel nur Code und `LICENSE`) | `LICENSE` SHA-256 `a97ac230e5f33ef10a5367a850eb01f91f1a0b064e34742c7794d2294557f524` |
| pikepdf | 10.18.5 | MPL-2.0 (Code); im Wheel libqpdf, libjpeg und ein Ordner `third-party-licenses` mit GPL-3.0-Text und GCC-Ausnahme | nicht weiter geprüft (Binärbibliotheken im Wheel, Aufwand ohne Gewinn gegenüber pdfme) | Dateiliste des Wheels, Metadaten |
| fpdf2 | 2.9.0 | LGPL-3.0-only (Code); im Wheel nur ein sRGB-Farbprofil des ICC («without restriction», mit Lizenzdatei), keine Schrift | nicht zulässig (als `import` im Produkt; LGPL nur hinter einer Prozessgrenze, Regel 1 Auflage 1) | Wheel `fpdf2-2.9.0-py3-none-any.whl` SHA-256 `e57f9eb183a61bbfc1a16ccb3eb68654f9ef3de0d9a78e37015a0df2eb29ab89`; `Requires-Dist` Pillow, fonttools |
| fonttools | 4.69.1 | MIT | nicht weiter geprüft (nur Abhängigkeit von fpdf2, das nicht gewählt ist; 7 Binärmodule im Wheel) | Wheel `fonttools-4.69.1-cp313-…manylinux2014_x86_64.whl` SHA-256 `845682da756e7d04f194778a9bdde667f34ab12da9d51068fbc752043d125150`, Metadaten |
| chromium | 158.0.8127.88 | BSD-3-Clause (Chromium) und viele Fremdlizenzen | nicht weiter geprüft (HTML-Weg: kein Teil der Visbox, nicht überall vorhanden, Ausgabe nicht wiederholbar; Abschnitt 7) | Lauf `--headless --print-to-pdf` in dieser Sitzung, eingebettete Systemschriften |
| python-stdlib | 3.11 bis 3.13 (gemessen 3.13.18) | PSF-2.0 | zulässig (gewählt: `zlib`, `hashlib`, `tempfile`; Schrift Helvetica nicht eingebettet) | Regel 1 nennt PSF-2.0; keine Datei kommt dazu |

---

## 3 · Der Fund an reportlab 5.0.1

Der Code von reportlab ist BSD-3-Clause, die Metadaten sagen es, und die Lizenzdatei bestätigt es.
**Das Wheel ist aber mehr als der Code.** Unter `reportlab/fonts/` liegen 32 Dateien (davon alle Schriftköpfe der `.pfb` gelesen), darunter:

- **`DarkGardenMK.pfb`, `DarkGarden.sfd`, `DarkGardenMK.afm`** mit `DarkGarden-copying.txt` und
  `DarkGarden-copying-gpl.txt`: die Schrift steht unter der **GNU General Public License, Version 2
  oder später**, mit einer Ausnahme für Dokumente, die sie einbetten. Die Ausnahme schützt das
  *Dokument*, nicht das Paket, das die Schrift ausliefert.
- **`_a______.pfb` und sieben weitere** (`_ab_____`, `_abi____`, `_ai_____`, `_eb_____`,
  `_ebi____`, `_ei_____`, `_er_____`): alle acht tragen im Schriftkopf «(C) Copyright … The Monotype
  Corporation» (bei `_a______.pfb` dazu «Arial is a trademark …»). **Keine Lizenzdatei im Wheel.**
  Eine Weitergabe ist damit nicht belegt.
- **`cob_____.pfb`, `cobo____.pfb`, `com_____.pfb`, `coo_____.pfb`, `sy______.pfb`,
  `zd______.pfb`, `zx______.pfb`, `zy______.pfb`:** Schriftkopf «Copyright Adobe Systems
  Incorporated. All Rights Reserved», ebenfalls ohne Lizenzdatei.
- `callig15.pfb`: «You may freely use, modify and/or distribute this file, as long as this
  copyright notice is retained» (permissiv).
- `Vera*.ttf` mit `bitstream-vera-license.txt` (Bitstream-Vera-Lizenz, frei weitergebbar; sie steht
  nicht in der Liste von Regel 1, wäre aber wie die OFL eine Schriftenfrage für den Owner).

**Wird davon etwas benutzt?** Der Bericht würde nur die Standardschrift Helvetica des PDF-Formats
setzen, die **nicht eingebettet** wird. Die GPL-Schrift wird im Wheel nur von
`reportlab/graphics/testshapes.py` genannt (Zeile 421). Das ist ein Argument für den Owner, aber
**keines für diese Sitzung**: Regel 1 verlangt «weder als Abhängigkeit noch als gebündelte
Komponente», und «unklare oder verbotene Lizenz» entscheidet die Bau-Sitzung nicht selbst. Die
Ausnahme 101 gilt für LGPL, nicht für GPL, und nicht für Schriften ohne Lizenzdatei.

**Die Dateien, die den Fund tragen** (Grösse in Byte): `DarkGarden-copying-gpl.txt` 17976,
`DarkGardenMK.pfb` 79824, `_a______.pfb` 32084, `cob_____.pfb` 35500.

---

## 4 · pdfme 0.5.0: was gelesen wurde, was nicht

**Gelesen:** `METADATA` (Klassifikator «License :: OSI Approved :: MIT License», kein `Requires-Dist`),
`LICENSE` (MIT, Copyright 2020), Dateiliste des Wheels (nur `pdfme/`, `tests/` und `dist-info`;
keine Schrift, keine Binärdatei, kein Ordner `.libs`), Quelltext auf Importe: Standardbibliothek,
dazu ortsgebunden `PIL` für einen Zweig der Bildverarbeitung (JPEG und PNG werden sonst selbst gelesen).

**Nicht geprüft (und darum Vorbehalt des Urteils «zulässig»):**
- ob der Textauszug eines `pdfme`-PDF die Umlaute und Zeichen des Berichts trägt (Standardschriften
  mit WinAnsi-Kodierung sind zu prüfen);
- ob PNG-Bilder mit Alphakanal richtig eingebettet werden;
- **Reproduzierbarkeit:** `pdfme/base.py` Zeile 115 setzt die Kennung des Dokuments aus `uuid4()`; zwei
  Läufe sind darum nicht byte-gleich (die Vorlage mit reportlab ist es). Das ist für den Bericht kein
  Mangel, aber eine Abweichung von der Vorlage;
- Pflege: Fassung 0.5.0, Stufe «Beta» im Klassifikator, ein einzelner Urheber. Ein Risiko, das der
  Owner kennen soll, kein Lizenzbefund.

---

## 5 · Frage an den Owner (F-A1210-01, Owner-Tor Lizenzen)

*Welche PDF-Bibliothek trägt den Prüfbericht, nachdem reportlab eine GPL-Schrift und Schriften ohne
Lizenzdatei im Wheel mitbringt?*

1. **Empfehlung: `pdfme` 0.5.0 in die Zusatzgruppe `bericht`** (`bericht = ["pdfme>=0.5,<0.6"]`),
   Eignung und Lizenz in A1210 Runde 2 in einer Sitzung ausführen und belegen, die `pip install`
   darf. Die Vorlage mit reportlab liefert dafür Aufbau, Wortlaut und die Gegenprobe; nur das
   Zeichnen wird ersetzt. Das Risiko: ein kleines Projekt in Beta; fällt die Eignungsprobe durch,
   kommt die Frage mit Befund erneut.
2. reportlab freigeben mit ausdrücklicher Ausnahme in Regel 1 («ungenutzte Beilagen im Wheel»). Das
   schreibt eine GPL-Datei und Schriften ohne Lizenzdatei in jedes `pip install "visbox[bericht]"`
   und verlangt einen Eintrag im `NOTICE`. **Nicht empfohlen**: es dehnt Regel 1 für einen
   Bericht, den es auch ohne diese Dehnung gibt.
3. Den Bericht ohne PDF-Bibliothek als HTML zum Drucken liefern. Kein Lizenzthema, aber dann ist es
   kein PDF mit Textauszug, wie Owner-Antwort 10 es verlangt.

---

## 6 · Was diese Prüfung nicht sagt

- Sie ersetzt keine juristische Prüfung.
- Sie gilt der Fassung, die hier steht (reportlab 5.0.1, pdfme 0.5.0). Eine andere Fassung ist eine
  neue Prüfung; darum tragen die Gruppen in `pyproject.toml` eine Obergrenze.
- Die Schriften in `pypdf`-Ausgaben, die Tests lesen, spielen keine Rolle: `pypdf` liest, es schreibt
  die Berichtsdatei nicht.

---

## 7 · Runde 2: die drei Wege, geprüft und gemessen

**Prüfweg** je Kandidat in einer frischen venv: `pip download --no-deps`, Wheel geöffnet, alle
Nicht-Code-Dateien gelistet, Metadaten und Lizenzdatei gelesen; dann ausgeführt mit einer
Probemappe (Umlaute, «», –, PNG mit und ohne Alpha) und der Textauszug mit pypdf und pdftotext
gelesen (beide nur in der Prüfumgebung, nie in der Visbox).

| Weg | Lizenz | Gemessen | Urteil |
|---|---|---|---|
| pdfme 0.5.0 | MIT, kein `Requires-Dist`, keine Schrift im Wheel | bricht am Zeichen «–» mit `KeyError` ab (Breitentabelle der Standardschrift); jedes PNG geht über `from PIL import Image` (`image.py` Zeile 161), also eine **nicht deklarierte** Abhängigkeit auf Pillow; das Wheel legt neben `pdfme` ein Paket `tests` in die Umgebung (`top_level.txt`); Dokumentkennung aus `uuid4`, nicht wiederholbar | Lizenz zulässig, als Weg verworfen |
| fpdf2 2.9.0 | LGPL-3.0-only; Pillow (MIT-CMU), fonttools (MIT) | nicht ausgeführt: ein `import` im Produkt-venv verstösst gegen Regel 1 Auflage 1, die Prozessgrenze (eigenes venv, Subprozess) wöge mehr als der ganze Bericht | nicht zulässig im Produkt |
| HTML mit Druckvorlage, PDF über Chromium | Chromium BSD-3-Clause, nicht Teil der Visbox | läuft hier (Chrome for Testing 158.0.8127.88, `--print-to-pdf`), Umlaute im Textauszug richtig; bettet Systemschriften ein (hier Liberation Serif), zwei Läufe sind nicht byte-gleich; die Visbox bringt kein Chromium mit (nur `tools/knoten_tafel.py` sucht eines für Bildschirmbilder), auf dem Mac des Nutzers ist keines zugesichert | zulässig, als Weg nicht tragfähig |
| **ohne Bibliothek: PDF aus der Standardbibliothek** | PSF-2.0 (Python), eigener Code Apache-2.0 | PDF 1.4 mit Helvetica und Helvetica-Bold (Standardschriften, **nicht eingebettet**, keine Schriftdatei), Text in WinAnsi, Bilder als zlib-Strom über `bildlesen._png_entpacken` (8 und 16 Bit, Grau, RGB, mit Alpha als `SMask`); pypdf liest es im strengen Modus, pdftotext gibt Umlaute, «» und – richtig aus; zwei Läufe byte-gleich | **zulässig, gewählt** |

**Vorrang der Steuerung:** keine neue Abhängigkeit, dann permissiv, dann LGPL. Der Weg ohne
Bibliothek ist der einzige ohne neue Abhängigkeit, der in jeder Umgebung ein PDF ergibt. Es ist
dieselbe Entscheidung wie in `src/aiimaging/bildlesen.py` (PNG und EXR aus der Standardbibliothek).

**Folgen für den Auftrag.** Es gibt keine Zusatzgruppe `bericht`; `pip install .` zieht nichts
Neues, weil es nichts gibt. Satz 4 («ohne Zusatzgruppe ein Satz, wie man sie installiert») hat
damit keinen Gegenstand; die Probe dafür prüft stattdessen den Bericht in einem frischen
Interpreter, in dem Pillow, numpy und jede PDF-Bibliothek gesperrt sind. Das Lizenztor aus Runde 1
bleibt: eine Gruppe `bericht` mit reportlab wäre weiter rot.

**Grenzen des gewählten Wegs** (im Modul beschrieben): Zeichen ausserhalb von WinAnsi werden «?»;
die Zeilenbreite ist nach oben geschätzt, nicht aus der Schrifttabelle gelesen; Bilder nur PNG
(was `bildlesen` ablehnt, steht als Satz «Bild nicht lesbar» auf der Seite).
