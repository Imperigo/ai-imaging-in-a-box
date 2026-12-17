# Visbox 0.3.77 — Fassungsblatt, Vorabversion (17.12.2026)

**Codestand:** Sammelzweig `fab/visbox/int-0377-vorab` (aus `fab/visbox/int-0377` mit A1177/A1180, A1178/A1181,
A1183 und A1184), Tag `v0.3.77-vorab`, nicht auf `main`; Vorgänger 0.3.76 = Tag `v0.3.76`

**Vorabversion:** Diese Fassung erscheint nur als GitHub-Vorabversion (pre-release) mit dem Linux-Paket, damit der
Linux-Download sofort da ist. Sie ist nicht die «neueste Freigabe» dieses Repos: Mac und iPad bieten sie nicht an,
ihre Dateien bleiben bei 0.3.76. Die Geschichte dieses Repos wird am 22./23.12.2026 anonymisiert; danach zeigen
Tag und Commits dieser Vorabversion auf umgeschriebene Commits, der Inhalt bleibt derselbe.

**Grundlage:** gegengelesen grün: A1180 (Runde 2, mit A1177), A1181 (Nachlauf, mit A1178), A1183 (Runde 2) und
A1184 (Runde 1); dazu alles, was seit 0.3.76 auf `fab/visbox/int-0377` liegt (Prüfgang 16.12.2026).

Visbox zählt selbst (Entscheid 66): Bibliothek `aiimaging`, iPad-App und Mac-App tragen dieselbe Nummer
(`tests/test_versionsnummer.py`).

## Warum 0.3.77

Visbox soll unter Linux ohne geklontes Repo laufen: eine Datei herunterladen, ein Skript, danach `visbox`. Dafür
braucht es ein Paket mit festen Fassungen, einen Start mit einem Befehl und einen Lizenzhinweis zu allem, was das
Paket ausliefert oder nachlädt.

## Was neu ist (mit Entscheid und Stand)

- **Linux-Paket zum Herunterladen:** `visbox-0.3.77-linux-x86_64.tar.gz` mit `install-linux.sh`; das Skript legt eine eigene Umgebung an, installiert die Rechen-Umgebung mit festen Fassungen und Prüfsummen und legt den Befehl `visbox` ab (A1178, A1181).
- **Ein Befehl startet:** `visbox` startet die Fläche und den Abholer zusammen; Fenster zu oder Strg+C räumt beide auf (A1177, A1180).
- **Lizenzen geprüft und beigelegt:** `HINWEIS-LIZENZEN.txt` liegt im Archiv und nennt die Fremdkomponenten im Paket und die nachgeladenen Pakete; NVIDIA-Bibliotheken werden nicht ausgeliefert, sondern vom Paketindex geladen (A1183, A1184).
- **Seit 0.3.76 ausserdem:** Masstreue je Bauteil (A0291), Flügel bleiben ein Haus (A0301), Grundriss ohne Doppelfläche (A0322), Grundriss schnell und ohne Wegwurf (A0327), Nichts liegt auf dem Bild (A0468), Visbox kürzt nicht (A0470), Abgleich bricht nicht ab (A0499), Knoten bleiben in ihrer Mappe (A0830), Getippter Pfad speichert nichts (A0831), Nachsehen verschiebt nichts (A0834), Kein doppelter Mappenstand (A0837).

## Stand am Gerät

Am Heim-PC (Linux) gebaut und geprüft: volle Probensammlung, Knotenansicht, Bau von `dist/`, Linux-Paket. Auf einem
fremden Linux-Rechner noch nicht installiert. Mac und iPad unverändert bei 0.3.76.

## Bekannte Grenzen (schlechte Nachrichten bleiben drin)

- Nur Linux x86_64 als Archiv; kein deb- und kein rpm-Paket.
- Die Modellgewichte liegen nicht im Paket; `visbox --selbsttest` nennt den Modellordner.
- Die Geschichte enthält bis zur Anonymisierung am 22./23.12.2026 noch alte Angaben in Commits.
