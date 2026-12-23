# «An Visbox senden» aus Archicad (Prototyp)

Ein Klick in Archicad speichert das offene Projekt als IFC und schickt es an die Visbox. Blender
braucht hier niemand zu öffnen: Die Visbox ruft es selbst auf.

## Was es braucht

- Archicad mit dem freien Add-on [Tapir](https://github.com/ENZYME-APD/tapir-archicad-automation)
  (MIT). Der Nutzer installiert es selbst; die Visbox liefert es nicht mit.
- Eine laufende Visbox, auf demselben Rechner oder über Tailscale (https).

## Einrichten

1. `an_visbox_senden.py` in den Ordner `Dokumente/Tapir/custom-scripts` legen.
2. In der Tapir-Palette «Reload scripts...» wählen. Das Skript steht danach in der Liste.
3. «Run Script» drücken. Beim ersten Mal fragt es nach der Adresse der Visbox und, falls sie eine
   Anmeldung verlangt, nach der sechsstelligen Zahl zum Koppeln.

Adresse und Kennwort stehen danach in `~/.visbox/archicad.json`, nur für den eigenen Benutzer
lesbar. Wer neu verbinden will, löscht diese Datei.

## Was beim Senden geschieht

- Die Mappe heisst wie das Archicad-Projekt. Ist der Inhalt anders als beim letzten Mal, fragt das
  Skript: neue Fassung (Bilder und Skizzen bleiben), neue Mappe oder nichts ändern.
- Archicad nimmt für die IFC den Übersetzer, den sein eigenes Fenster «Sichern» anbietet.
- Die IFC liegt nur während des Sendens in einem Zwischenordner.

## Grenzen

- Gesendet wird auf Knopfdruck, nicht bei jeder Änderung.
- Das Skript aktualisiert sich nicht selbst. Eine neue Fassung ersetzt die Datei von Hand.
- Die Proben laufen gegen den echten Server der Visbox, aber gegen eine Attrappe von Archicad.
