# Lizenzprüfung 3DM · welcher Leser Rhino-Dateien öffnen darf

**Stand:** 2026-12-22 · **Auftrag:** A1209 «3DM öffnet» · **Basis:** `fab/visbox/int-0378`
(Kopf `897f099b`) · **Prüfraster:** Regel 1 aus `CLAUDE.md` (permissiv, kein GPL/AGPL, auch nicht
als gebündelte Komponente; LGPL nur hinter einer Prozessgrenze). Dies ist keine Rechtsberatung,
sondern eine technische Einordnung.

---

## 0 · Ergebnis

1. **rhino3dm 9.2.0 ist zulässig.** Metadaten und Lizenzdatei nennen MIT; Rechteinhaber ist Robert
   McNeel & Associates, der Hersteller von Rhino und von openNURBS, der eingebauten Bibliothek.
2. Alles, was fest eingebaut ist (Tabelle in Abschnitt 2), steht unter einer permissiven Lizenz.
   GPL- oder LGPL-Code wurde nicht gefunden.
3. Der Leser läuft trotzdem **nur in seiner eigenen Umgebung als eigener Prozess**. Das verlangt der
   Auftrag, nicht die Lizenz: ein Absturz im fremden Binärteil trifft so nie die Visbox, und
   `dependencies` bleibt leer.
4. Er liegt **nicht** im Visbox-Archiv. Wer ihn nutzt, holt ihn selbst von PyPI
   (`packaging/linux/HINWEIS-LIZENZEN.txt`, Abschnitt 6).

---

## 1 · Prüfweg

1. Wheels und Quellpaket von PyPI geholt, SHA-256 gerechnet und mit der Angabe von PyPI verglichen.
2. `METADATA` wörtlich gelesen (`License`, Klassifikatoren, `Requires-Dist`), Lizenzdatei gelesen.
3. Alle Dateien des Wheels aufgelistet: `__init__.py`, `__init__.pyi`, `_rhino3dm.abi3.so`,
   `py.typed` und `dist-info`. Keine Schrift, kein Ordner mit fremden Bibliotheken.
4. `ldd` auf den Binärteil: nur Systembibliotheken (libstdc++, libm, libgcc_s, libc, libdl).
5. Quellpaket durchsucht: Lizenzköpfe jeder mitgebauten Fremdbibliothek, dazu eine Suche nach
   «GPL», «General Public» und «GNU» über alle Quellen.

---

## 2 · Tabelle

| Paket | Fassung | Lizenz | Urteil | Beleg |
|---|---|---|---|---|
| rhino3dm | 9.2.0 | MIT (Metadaten und Lizenzdatei) | **zulässig, gewählt** | Metadaten `License: MIT`, Klassifikator «OSI Approved :: MIT License», kein `Requires-Dist`; `LICENSE` «MIT License, Copyright (c) 2023 Robert McNeel & Associates»; Wheel Linux x86_64 für Python 3.11 (cp311) SHA-256 `600704a2afb84f71c733b6f1247fb09b074c03eee3f438b078218e16b43d839e`, ab Python 3.12 (cp312-abi3) `644ee2ef8f10102368432eee8a3590fe074e0a391cc54a237ad1632085a3a1d4`, Linux aarch64 `5d3e56fb588f9660fd7cd17a714b779b8fd8b444c1aaafab2a261fbe4b7a1fb7`, macOS universal2 `597375e373297cc6cea1da9e0aedc2652362535b142c099aa47bd05782dcd04e`, Quellpaket `34dc4a57963a93f2978f380b2cf1dfc663a3f00be736c978de2f2cb09a02cdc5` |
| rhino3dm | 8.35.0 | MIT | zulässig, nicht gewählt | Wheel Linux x86_64 (cp313) SHA-256 `783db09d49cbe632b1c26cfc96e5b3910d82a4c9dc07b8d174f212a61229c7a4`; gibt die Randkurven beschnittener Flächen nicht heraus, Flächen ohne gespeichertes Netz blieben damit leer |
| openNURBS (eingebaut) | im Quellpaket 9.2.0 | MIT über rhino3dm; Herstellerangabe frei | zulässig | Abschnitt 3 |
| MD5 von RSA Data Security (in openNURBS) | Quelltext von 1991 | eigene, frei, **mit Nennungspflicht** | zulässig | Kopf von `opennurbs_md5.cpp`; Wortlaut in Abschnitt 4 |
| zlib (eingebaut) | 1.3.1 | Zlib | zulässig | Kopf von `zlib.h` |
| FreeType (eingebaut) | 2.6.3 | FreeType License (FTL), wahlweise GPL-2.0; gewählt ist die FTL | zulässig | Dateiköpfe «FreeType project license»; dieselbe Wahl wie bei Pillow |
| android_uuid (eingebaut) | ohne Nummer | BSD-3-Clause | zulässig | Dateiköpfe |
| Draco (eingebaut) | ohne Nummer gelesen | Apache-2.0 | zulässig | Lizenzdatei und Dateiköpfe |
| nanobind (eingebaut) | ohne Nummer gelesen | BSD-3-Clause | zulässig | Lizenzdatei |
| robin_map (eingebaut) | ohne Nummer gelesen | MIT | zulässig | Lizenzdatei |

---

## 3 · openNURBS: eine Feinheit, offen benannt

Die Datei `LICENSE` im Ordner von openNURBS nennt das Urheberrecht von McNeel und den Ausschluss der
Haftung, **aber keinen ausdrücklichen Satz, der die Nutzung erlaubt**. Als Einzelstück wäre das
unklar. Zwei Belege räumen es aus:

- rhino3dm **enthält** openNURBS, und derselbe Rechteinhaber gibt das ganze Paket unter MIT weiter.
- Der Hersteller schreibt in seiner Anleitung (developer.rhino3d.com, «What is openNURBS?», gelesen
  am 22.12.2026): «Commercial use is encouraged.» und «There are no restrictions. Neither copyright
  nor copyleft restrictions apply.»

Darum das Urteil «zulässig» und keine Frage an den Owner.

---

## 4 · MD5 von RSA Data Security: Nennung im Wortlaut

openNURBS enthält den MD5-Code von RSA. Die Nutzung ist frei, auch gewerblich und verändert; verlangt
ist die Nennung überall, wo der Code erwähnt wird. Sie steht darum hier und im Lizenzhinweis des Pakets:

> Copyright (C) 1991-2, RSA Data Security, Inc. Created 1991. All rights reserved.
> License to copy and use this software is granted provided that it is identified as the "RSA Data
> Security, Inc. MD5 Message-Digest Algorithm" in all material mentioning or referencing this software
> or this function. License is also granted to make and use derivative works provided that such works
> are identified as "derived from the RSA Data Security, Inc. MD5 Message-Digest Algorithm" in all
> material mentioning or referencing the derived work. RSA Data Security, Inc. makes no
> representations concerning either the merchantability of this software or the suitability of this
> software for any particular purpose. It is provided "as is" without express or implied warranty of
> any kind. These notices must be retained in any copies of any part of this documentation and/or
> software.

---

## 5 · Was diese Prüfung nicht sagt

- Sie ersetzt keine juristische Prüfung.
- Sie gilt für die Fassung 9.2.0. Eine andere Fassung ist eine neue Prüfung.
- Der Text der FreeType-Lizenz liegt im Quellpaket nicht bei, nur der Verweis in den Dateiköpfen.
- Die Wheels für macOS und aarch64 wurden nicht geöffnet; ihre Prüfsummen sind die Angabe von PyPI.
