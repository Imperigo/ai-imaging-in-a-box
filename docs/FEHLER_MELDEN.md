# Einen Fehler melden

[English](FEHLER_MELDEN.en.md)

## Wo

Auf der GitHub-Seite von Visbox: Reiter «Issues», Knopf
[«New issue»](../../../issues/new/choose). Dort «Fehler melden» wählen, auf Deutsch oder
Englisch. Für eine Idee gibt es «Wunsch oder Vorschlag». Sie brauchen ein GitHub-Konto, und
alles, was Sie schreiben, ist öffentlich.

Eine **Sicherheitslücke** melden Sie nicht dort, sondern vertraulich:
[`SECURITY.md`](../SECURITY.md).

## Was mitschicken

1. Was Sie erwartet haben und was stattdessen passiert ist, die Meldung im Wortlaut.
2. Die Schritte bis zum Fehler, so wenige wie möglich.
3. Betriebssystem und Grafikkarte.
4. Die Fassung: `visbox --version`
5. Den Selbsttest, er startet nichts und sagt, was fehlt. Diese Zeile (Linux, macOS)
   ersetzt Ihren Heimordner durch `~` und Ihren Benutzernamen in anderen Pfaden:

   ```
   visbox --selbsttest | sed "s#$HOME#~#g; s#/$(id -un)#/<nutzer>#g"
   ```

   Unter Windows: `visbox --selbsttest`, und den Benutzernamen von Hand durch `<nutzer>`
   ersetzen.

## Was nicht

- Keine Pfade mit Benutzernamen. Kopieren Sie nur die Ausgabe, nicht die Eingabezeile (dort
  stehen Benutzer- und Rechnername), und lesen Sie sie durch, bevor Sie sie absenden.
- Keine echten Projektdaten: keine Modelle, Pläne oder Bilder aus Aufträgen, keine Namen
  von Büros, Kunden oder Projekten, auch nicht in Dateinamen oder auf Bildschirmfotos.
