# Vergleichstafel

Rechnet dieselben drei synthetischen Häuser auf fünf Wegen und stellt die Bilder nebeneinander.
Das ist ein Messwerkzeug: Nichts unter `src/` ruft es auf, und die Sperre «Masstreue» bleibt im
Produkt unberührt.

| Weg | Was das Modell bekommt |
|---|---|
| A | nur den Prompt aus den Modelldaten (Gegenprobe) |
| B | nur die Tiefe (Gegenprobe) |
| C | Grundrender und Tiefe, wie heute im Produkt |
| D | wie C, dazu die Kanten aus dem 3D-Modell |
| E | wie D, aber das Haus hält am Grundrender fest, die Umgebung ist frei |

Weg F (Normalen) entfällt: Das ControlNet kennt keine Normalen. D und E brauchen die Schalter aus
A1802; fehlen sie, steht auf der Tafel «Nicht gerechnet» mit dem Grund.

## Starten

    python3 <puls.py> gpu-lauf -- python3 werkzeuge/vergleich/lauf.py rechne --ziel <ordner>

- **Derselbe Befehl setzt fort.** Braucht der Owner die Karte, wird das laufende Bild fertig, dann
  endet der Lauf. Gerechnete Bilder bleiben, gerechnet wird beim nächsten weiter.
- **Ausgänge:** 0 fertig, 3 fertig mit gescheiterten Bildern, 10 unterbrochen (nochmals starten),
  2 nicht gestartet. 75 bis 77 gehören `gpu-lauf`.
- Ohne `gpu-lauf` startet der echte Lauf nicht.
- `--haus-glb am-hang=<datei.glb>` nimmt das vorhandene Haus statt des Nachbaus.
- **Ohne Kegelbäume:** Knoten, die `Baum_…`, `Hecke_…`, `Strauch_…` oder `Busch_…` heissen, werden bei jedem
  Haus weggelassen, für alle Wege gleich. Die Datei selbst bleibt unberührt; der Laufordner trägt die Kopie,
  `plan.json` die Prüfsummen beider und die Namen der Knoten. Im Prompt steht weiter «trees».
- **Kein «roof» im Prompt:** Das Wort liess das Modell ein Schrägdach auf ein Flachdach malen.
- **Lässt sich ein Modell nicht laden**, endet der Lauf mit Ausgang 3, die Tafel nennt den Grund, und derselbe
  Befehl versucht es wieder. Kein Bild verliert dadurch einen Versuch.
- **Bild und Messung sind getrennt.** `rechne --nur-karte` rechnet die Bilder und misst ihre Form, dann ist die Karte
  frei. `lauf.py pruefe <laufordner>` misst danach Bauteile, Kanten, Fenster und Bildwerte, ohne Karte und ohne
  `gpu-lauf`. Ändert sich die Bauteilsuche, bleiben alle Bilder gültig; nur `pruefe` läuft nochmals. Bis dahin
  steht auf der Tafel «Nicht gemessen». Ohne `--nur-karte` macht `rechne` beides.
- **Art, Lage und Dachform der Bauteile** entstehen im Blender-Durchgang und liegen fest in der Grundlage. Ändert
  sich dieser Teil der Bauteilsuche, sagt es die Tafel, und `pruefe` meldet nie «ok» mit der alten Tabelle.
- **Beendet das System den Lauf zweimal mitten im selben Bild** (Speicher), steht dieses Bild als gescheitert da und
  der nächste Start rechnet mit dem folgenden weiter.
- `--haus-halten 0.5` ist bei Weg E der Anteil der Schritte, in denen das Haus am Grundrender festhält.
- `--modell ersatz --stimmung keine` prüft den Ablauf ohne Karte; die Tafel sagt es gross.
- `--neu` beginnt einen zweiten Lauf. Ändern sich Einstellungen oder Quelltext, geschieht das von selbst.
- `lauf.py tafel <laufordner>` baut nur die Tafel neu, zum Beispiel nach einem KI-Urteil.

## Was entsteht

    <datum>-vergleich/
      plan.json, REGEL.md, haeuser/       vor dem ersten Bild
      grundlagen/<haus>/versuch-NN/       Grundrender, Tiefe, Masken, Prüfsummen
      bilder/<haus>/s<seed>/<weg>/versuch-NN/
        beginn.json, bild.png             bild.png fehlt, wenn der Versuch scheiterte
        lauf.json                         Einstellungen, Seed, Prüfsummen, Zeiten, Speicher, Grund
        messung-NN.json                   Form des Hauses, gemessen mit der Karte
        pruefung-NN.json                  Bauteile, Kanten, Fenster, Bildwerte, ohne Karte
        ki-urteil.json                    nur wenn eines abgelegt wird
      tafel.html                          eine Datei, am Handy lesbar

Kein Versuch überschreibt einen anderen. Ein gescheitertes Bild wird einmal wiederholt.
Ein KI-Urteil hat die Felder `geometrie`, `bildqualitaet` (Text) und `fehlt`, `veraendert`,
`erfunden` (Listen, leer heisst «nichts»). Fehlt eine der drei, bleibt die Bauteilstufe offen. Die Tafel nennt es immer KI-Urteil.

Welcher Weg weiterkommt, steht in [REGEL.md](REGEL.md), festgelegt vor dem ersten Bild.
