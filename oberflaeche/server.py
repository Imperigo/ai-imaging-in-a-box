#!/usr/bin/env python3
"""Die Oberfläche der App (Webseite und Server für das iPad) — **eine dünne Schicht, und
sie bleibt dünn.** Wie die App heisst, steht nicht hier, sondern in :data:`NAME`.

Sie liegt ausserhalb von ``src/aiimaging/``, weil Regel 4 jeden Oberflächen-Import im Kern
verbietet. Warum das keine Ordnungsfrage ist, steht in ``LIESMICH.md`` daneben.

Womit sie gebaut ist, und warum mit so wenig
--------------------------------------------
Mit ``http.server`` aus der Standardbibliothek und einer HTML-Seite, die nebenan liegt.
Kein Web-Rahmenwerk, kein Fenster-Werkzeugkasten, kein Skript von einem fremden Server.

* **Regel 1** schliesst die naheliegenden Fenster-Werkzeugkästen aus: PyQt ist GPL,
  PySide ist LGPL — und eine Oberfläche hinter einer Prozessgrenze ist keine.
* **Das Ziel ist ein Ein-Klick-Download.** Was zum Start eine Netzverbindung braucht,
  ist keiner. Eine Schriftart von einem fremden Server ist eine Netzverbindung.
* **Und jedes Rahmenwerk ist eine Abhängigkeit**, die mit installiert, gepflegt und
  lizenzgeprüft sein will. Für eine Fläche, die vier Dinge anzeigt, ist das ein
  schlechter Tausch.

Was dieses Modul ausdrücklich NICHT tut
---------------------------------------
Es rechnet nicht, misst nicht und urteilt nicht. **Jede Antwort, die es gibt, hat eine
Funktion aus** :mod:`aiimaging` **geliefert.** Stünde hier eine Schwelle, ein Urteil oder
eine Umrechnung, wäre dieselbe Fähigkeit an zwei Stellen — und eine davon ohne Oberfläche
nicht erreichbar. ``tests/test_oberflaeche.py`` hält das fest.

Sie hört nur auf ``127.0.0.1``
------------------------------
Hier liegen die Gebäudemodelle von jemandem. Eine Fläche, die von aussen erreichbar ist,
gibt sie weiter — auch wenn niemand das wollte. Der Vorgabewert ist darum die eigene
Maschine, und eine andere Adresse muss ausdrücklich gesetzt werden.

    python3 oberflaeche/server.py --ordner <projektordner>
"""
from __future__ import annotations

import os
import signal
import sys
import time


class _Ende:
    """Strg+C, SIGTERM und SIGHUP beenden die Fläche in jedem Abschnitt mit «Beendet.» (A1386).

    Vorher druckte ein Strg+C während der Importe einen Traceback. Je Abschnitt (``stufe``):

    * ``laden`` (Importe): Es ist nichts offen; Satz und Ausgang 0, sofort.
    * ``start`` (:func:`main` bis zum Lauschen): Das Signal wird vermerkt und wirkt in :meth:`bereit`, damit kein
      Zuhörer und keine Ankündigung zurückbleibt. Hängt der Start, endet ein weiteres Signal nach 3 s sofort.
    * ``laeuft``: Das erste Signal löst ``KeyboardInterrupt`` aus, ``main`` räumt auf; weitere stören das nicht.
    * ``fertig``: Aufgeräumt ist; ein weiteres Signal endet sofort und still.
    """

    def __init__(self):
        self.stufe, self.nr, self.seit, self.gesagt = "laden", None, 0.0, False

    def anmelden(self) -> None:
        for name in ("SIGINT", "SIGTERM", "SIGHUP"):
            nr = getattr(signal, name, None)        # SIGHUP fehlt unter Windows
            # Ein geerbtes «HUP ignorieren» (nohup) bleibt: Die Fläche überlebt dann das Terminal.
            if nr is not None and not (name == "SIGHUP" and signal.getsignal(nr) == signal.SIG_IGN):
                signal.signal(nr, self)

    def __call__(self, nr, _rahmen):
        erstes = self.nr is None
        if erstes:
            self.nr, self.seit = nr, time.monotonic()
        haengt = self.stufe == "start" and time.monotonic() - self.seit > 3
        if self.stufe in ("laden", "fertig") or haengt:
            self.sage()
            os._exit(0)
        if self.stufe == "laeuft" and erstes:
            raise KeyboardInterrupt

    def bereit(self) -> None:
        """Ab jetzt räumt ``main`` auf; ein vermerktes Signal wirkt hier."""
        self.stufe = "laeuft"
        if self.nr is not None:
            raise KeyboardInterrupt

    def sage(self) -> None:
        """Der Satz, einmal. Ist das Terminal schon zu, geht er verloren und stört das Aufräumen nicht."""
        if self.gesagt:
            return
        try:
            sys.stdout.flush()
        except Exception:  # noqa: BLE001 — auch «reentrant call», wenn das Signal mitten in eine Ausgabe fiel
            pass
        try:
            os.write(1, b"\nBeendet.\n")
        except OSError:
            pass
        self.gesagt = True


# VOR DEN IMPORTEN UNTEN: Sie dauern einige Zehntelsekunden, kalt länger, und genau dort fiel das Signal hinein.
if __name__ == "__main__":
    _ENDE = _Ende()
    _ENDE.anmelden()

import argparse
import base64
import binascii
import collections
import contextlib
import errno
import hashlib
import hmac
import html
import http.client
import io
import itertools
import math
import importlib.util
import ipaddress
import json
import re
import secrets
import shutil
import socket
import ssl
import stat
import struct
import subprocess
import tempfile
import threading
import unicodedata
import urllib.parse
from collections import OrderedDict
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

# DER KERN WIRD IMPORTIERT, NICHT UMGEKEHRT. Diese Richtung ist die ganze Regel 4: Die
# Bibliothek weiss von dieser Datei nichts und laeuft ohne sie vollstaendig.
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import inspect                                                  # noqa: E402

import aiimaging                                                # noqa: E402
from aiimaging import (arbeitsgang, assistent, bericht_pdf, contracts,  # noqa: E402
                       gelaende, geraetebuch, glbbox, haustreue, heimnetz, heimstand, hochachse, importeur,
                       kameras, kette, knotenweg, kopplung, kosmo_szene, mappenpaket, modellladen,
                       projekt, render, seams)

#: Nur die eigene Maschine. Siehe Modulkopf.
VORGABE_ADRESSE = "127.0.0.1"

#: Eine Zahl ohne Bedeutung, weit weg von allem Üblichen — damit sie nicht zufällig
#: auf einem Anschluss landet, auf dem schon etwas anderes lauscht.
VORGABE_ANSCHLUSS = 8731

SEITE = Path(__file__).resolve().parent / "seite.html"

#: Die Koppelseite (Entscheid 26) — **ohne Anmeldung erreichbar, darum ohne jeden Inhalt
#: aus dem Projekt.** Ein Zahlenfeld, ein Knopf, ein Satz. Sie schickt die Zahl an
#: ``POST /api/verbinden`` und zeigt, was zurückkommt: im Erfolgsfall Benutzer und
#: Kennwort, **einmal** — der Browser fragt danach beim Öffnen der Fläche, und dort
#: werden sie eingetragen.
#:
#: Sie steht hier und nicht in einer Datei daneben, damit an ihr nichts nachgeladen werden
#: kann: kein Skript, keine Schrift, kein Bild — auch nicht von diesem Server. Eine Seite
#: vor der Tür, die etwas hinter der Tür nachlädt, bekäme es nicht (401) oder, schlimmer,
#: bekäme es doch.
#:
#: **``__NAME__`` wird beim Ausliefern durch :data:`NAME` ersetzt** (Befund der
#: Durchsicht D-SERVER, 22.09.2026): Hier stand der Name der App fest eingeschrieben —
#: die Stelle, die beim Umbenennen in KosmoSketch (Entscheid 34) niemand findet.
#:
#: **Und sie sagt nur, was im Browser stimmt** (derselbe Befund): Der Erfolgssatz lautete
#: «Dieses Gerät merkt sich die Anmeldung» — ein Browser merkt sich nichts, was ihm
#: niemand zu merken gibt. Hier steht darum, was der Mensch jetzt tun muss.
KOPPELSEITE = """<!DOCTYPE html>
<html lang="de">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>__NAME__ — Gerät verbinden</title>
<style>
  :root { --grund: #14161a; --feld: #1c1f26; --rand: #2b3038; --schrift: #e6e8ec;
          --leise: #9aa2ae; --bestanden: #4ea373; --durchgefallen: #e2776f; }
  body { margin: 0; background: var(--grund); color: var(--schrift);
         font: 16px/1.5 system-ui, -apple-system, "Segoe UI", sans-serif; }
  main { max-width: 420px; margin: 12vh auto; padding: 24px; background: var(--feld);
         border: 1px solid var(--rand); border-radius: 10px; }
  h1 { font-size: 18px; margin: 0 0 8px; }
  p { color: var(--leise); margin: 0 0 16px; }
  input { font: 600 28px/1 ui-monospace, Menlo, monospace; letter-spacing: .3em;
          width: 100%; box-sizing: border-box; padding: 12px; text-align: center;
          background: var(--grund); color: var(--schrift); border: 1px solid var(--rand);
          border-radius: 8px; }
  button { margin-top: 12px; width: 100%; min-height: 60px; font: inherit; font-weight: 600;
           background: var(--grund); color: var(--schrift); border: 1px solid var(--leise);
           border-radius: 8px; cursor: pointer; }
  #satz { margin-top: 14px; min-height: 1.5em; }
  .gut { color: var(--bestanden); } .schlecht { color: var(--durchgefallen); }
  dl { display: grid; grid-template-columns: auto 1fr; gap: 4px 12px; margin: 12px 0; }
  dt { color: var(--leise); } dd { margin: 0; font-family: ui-monospace, Menlo, monospace;
                                   overflow-wrap: anywhere; }
  a { color: var(--schrift); }
</style>
</head>
<body>
<main>
  <h1>Dieses Gerät verbinden</h1>
  <p id="woher">Die sechsstellige Zahl steht im Fenster, in dem __NAME__ auf dem Rechner gestartet wurde.</p>
  <input id="zahl" inputmode="numeric" autocomplete="one-time-code" maxlength="6"
         pattern="[0-9]*" aria-label="Sechsstellige Zahl">
  <button id="los" type="button">Verbinden</button>
  <div id="satz" role="status"></div>
  <div id="zugang" hidden>
    <dl><dt>Benutzer</dt><dd id="benutzer"></dd><dt>Kennwort</dt><dd id="kennwort"></dd></dl>
    <p>Hier erscheinen sie nur dieses eine Mal. Jetzt aufschreiben oder im Browser
       speichern lassen: Beim Öffnen der Fläche fragt er danach. Ob er sie sich merkt,
       entscheidet der Browser, nicht diese Seite.</p>
    <a href="/">Zur Fläche</a>
  </div>
</main>
<script>
"use strict";
const $ = (id) => document.getElementById(id);
// Der lange Schlüssel steht im Link hinter «#». Diesen Teil schickt der Browser nie an den Server;
// hier kommt er auch aus der Adresszeile und dem Verlauf.
// Nach «&» steht der Fingerabdruck fürs Heimnetz (A1529): Den prüft die Mac-App, nicht der Browser.
const schluessel = location.hash.slice(1).split("&")[0];
// Ein neuer Link im selben Fenster ändert nur den Teil hinter «#»; von selbst lädt da nichts neu.
addEventListener("hashchange", () => location.reload());
if (schluessel) {
  history.replaceState(null, "", location.pathname);
  $("zahl").hidden = true;
  $("woher").textContent = "Der Link enthält alles Nötige. Er gilt kurz und für ein Gerät.";
}
async function verbinden() {
  $("satz").className = ""; $("satz").textContent = "prüft …";
  try {
    const antwort = await fetch("/api/verbinden", {
      method: "POST", headers: {"Content-Type": "application/json"},
      body: JSON.stringify(schluessel ? {schluessel} : {pin: $("zahl").value}),
    });
    const d = await antwort.json();
    const gut = d.verbunden === true;
    $("satz").className = gut ? "gut" : "schlecht";
    $("satz").textContent = d.satz || d.fehler || "Keine Antwort.";
    if (gut) {
      $("benutzer").textContent = d.benutzer; $("kennwort").textContent = d.kennwort;
      $("zugang").hidden = false; $("los").disabled = true;
    }
  } catch (f) {
    $("satz").className = "schlecht";
    $("satz").textContent = "Der Rechner antwortet nicht: " + f;
  }
}
$("los").addEventListener("click", verbinden);
$("zahl").addEventListener("keydown", (e) => { if (e.key === "Enter") verbinden(); });
</script>
</body>
</html>
"""

#: Endungen, die diese Fläche als Bild ausliefert, mit ihrem Medientyp.
#:
#: **Eine Positivliste und keine Sperrliste.** Eine Sperrliste ist immer unvollständig —
#: sie kennt nur, woran jemand schon gedacht hat. Diese hier sagt, was hinausgeht, und
#: alles andere geht nicht hinaus, auch wenn es im Projektordner liegt.
BILDTYPEN = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
}


#: Wie gross eine Zeichnung höchstens sein darf, die über die Fläche hereinkommt.
#:
#: **Zwei Megabyte, und die Zahl ist eine Setzung mit Begründung.** Eine
#: Bildschirmzeichnung im iPad-Format (2048 x 1536) als PNG mit wenigen Strichen liegt
#: weit darunter; ein versehentlich hereingereichtes Foto liegt darüber. Der Riegel
#: trennt genau diese zwei Fälle.
#:
#: *Er greift, BEVOR geschrieben wird.* Ein Riegel, der erst beim Schreiben greift, hat
#: schon geschrieben.
SKIZZE_GROESSENRIEGEL = 2 * 1024 * 1024

#: Was an jeder abgelegten Skizze mitgeht: **abgelegt ist nicht gerechnet.**
#:
#: **Er steht hier und nicht in der Seite**, weil er eine Aussage über die Bibliothek ist
#: und keine über die Anzeige. *Eine Bestellung, die angenommen und nicht ausgeliefert
#: wird, ist schlimmer als eine abgelehnte: Die Ablehnung sieht man.* Angenommen wird sie
#: trotzdem — die Zeichnung ist das, was der Mensch getan hat, und sie geht nicht
#: verloren, nur weil die Maschine sie noch nicht einlösen kann.
#:
#: **Seit dem 22.09.2026 gibt es den Weg zum Rechnen** (``POST /api/rechne-skizze``, über
#: :func:`aiimaging.arbeitsgang.rechne_skizze`). Nichts rechnet von selbst (Entscheid 11);
#: und auf dem Vorgabe-Bildmodell kommt die Zeichnung beim Rechnen **nicht an** — das steht
#: dann als Hinweis am Bild, nicht nur hier.
HINWEIS_SKIZZE_OHNE_WEG = (
    "Abgelegt, aber NICHT gerechnet: Die Zeichnung liegt in der Mappe und wartet, bis "
    "jemand «Rechnen lassen» wählt. Auf dem Vorgabe-Bildmodell kommt sie dabei nicht an "
    "(gemessen, auf-20260919-123) — das Bild trägt dann den Hinweis «Skizze nicht "
    "angekommen».")


#: Die acht Byte, an denen ein PNG erkennbar ist. **Am Inhalt, nicht an der Endung** —
#: derselbe Grundsatz wie am Einlass für die Modelldateien: Der Name kommt von aussen,
#: was wirklich da ist, sagen die Bytes.
PNG_KENNUNG = b"\x89PNG\r\n\x1a\n"


def pruefe_skizzenbytes(roh_base64: str) -> bytes:
    """Aus dem, was der Browser schickt, die Bytes der Zeichnung — oder eine Absage.

    **Eigene Funktion, damit eine Probe sie rufen kann.** Der erste Wurf hatte diese drei
    Prüfungen im Anfragebehandler stehen, und die Probe darüber verglich nur die
    Reihenfolge im Quelltext. Eine Mutationsprobe hat den Grössenriegel danach
    ausgeschaltet — **die Probe blieb grün**, denn die Zeile stand ja noch da, sie tat nur
    nichts mehr.

        *Ein Wächter, der die Stellung einer Zeile prüft statt ihrer Wirkung, prüft den
        Text und nicht das Programm.*

    Raises:
        FlaechenError: mit dem Satz, der dem Menschen gesagt wird.
    """
    try:
        bytes_ = base64.b64decode(roh_base64, validate=True)
    except (ValueError, binascii.Error):
        raise FlaechenError(
            "Die Zeichnung liess sich nicht lesen — sie kam nicht als gültiges "
            "Base64 an.") from None

    if not bytes_.startswith(PNG_KENNUNG):
        raise FlaechenError(
            "Was ankam, ist kein PNG. Die Fläche legt nur ab, was sie auch erkennt.")

    if len(bytes_) > SKIZZE_GROESSENRIEGEL:
        raise FlaechenError(
            f"Die Zeichnung ist {len(bytes_) // 1024} KB gross, erlaubt sind "
            f"{SKIZZE_GROESSENRIEGEL // 1024}. Ein Riegel, der erst beim Schreiben "
            f"greift, hat schon geschrieben.")

    return bytes_


def _bemerkung(bemerkung, gewuenschter_name) -> str:
    """Die Bemerkung des Menschen — **samt dem Namen, den er der Zeichnung geben wollte.**

    Der Wunschname taugt nicht als Dateiname (siehe :func:`_skizzenname`), aber er ist
    das Einzige, was jemand über seine eigene Zeichnung gesagt hat. *Ihn wegzuwerfen,
    weil er an einer Stelle unbrauchbar ist, wirft ihn auch an der Stelle weg, an der er
    etwas sagt.*
    """
    teile = [str(bemerkung).strip() if bemerkung else ""]
    if gewuenschter_name and str(gewuenschter_name).strip():
        teile.append(f"gewünschter Name: {str(gewuenschter_name).strip()}")
    return " · ".join(t for t in teile if t)


def _stempel() -> str:
    """Der Zeitpunkt im Dateinamen einer Skizze (Weltzeit, auf die Sekunde).

    Eine eigene Funktion, damit eine Probe zwei Skizzen **in dieselbe Sekunde** legen
    kann — der Fall, um den es in :func:`_skizzenname` geht, ist sonst Glückssache.
    """
    return time.strftime("%Y%m%d-%H%M%S", time.gmtime())


def _skizzenname(gewuenscht, belegt=()) -> str:
    """Ein Dateiname für eine Zeichnung — **aus dem Zeitpunkt, nie aus dem Wunsch.**

    Der Wunsch kommt aus einem Browser und damit von aussen. Ihn als Dateinamen zu
    nehmen hiesse, jemand anderem zu erlauben, zu bestimmen, wo geschrieben wird —
    dieselbe Lücke, die :func:`bildpfad` beim Lesen schliesst, nur in die andere
    Richtung.

    Er geht darum **nicht verloren, sondern in die Bemerkung**: Was der Mensch gemeint
    hat, bleibt lesbar; was auf die Platte geschrieben wird, bestimmt diese Funktion.

    **Und der Name ist eindeutig** (Befund 22.09.2026): Bis dahin hiess jede Skizze einer
    Sekunde gleich, und die zweite überschrieb die erste **still** — Datei weg, Mappe mit
    zwei Einträgen auf dieselbe Zeichnung. Ist der Name in ``belegt``, bekommt er eine
    Nummer (``skizze-…-2.png``). Dass die Datei nicht schon auf der Platte liegt, sichert
    erst das Schreiben selbst (:func:`_lege_skizze_ab`) — ein Nachsehen vorher wäre ein
    Blick, zwischen dem und dem Schreiben ein anderer schreiben kann.
    """
    grund = f"skizze-{_stempel()}"
    name, nummer = f"{grund}.png", 2
    while name in belegt:
        name, nummer = f"{grund}-{nummer}.png", nummer + 1
    return name


def _lege_skizze_ab(ordner: Path, bytes_: bytes, belegt) -> Path:
    """Die Zeichnung unter einem **neuen** Namen schreiben — nie über eine vorhandene.

    Geschrieben wird mit ``"xb"``: Das Betriebssystem legt die Datei nur an, wenn es sie
    noch nicht gibt, und sagt es sonst (``FileExistsError``). Dann kommt die nächste
    Nummer. *Ein Nachsehen, ob der Name frei ist, und ein Schreiben danach sind zwei
    Schritte; «anlegen, wenn frei» ist einer.*
    """
    belegt = set(belegt)
    for _ in range(1000):
        ziel = ordner / _skizzenname(None, belegt)
        try:
            with open(ziel, "xb") as datei:
                datei.write(bytes_)
        except FileExistsError:
            belegt.add(ziel.name)
            continue
        return ziel
    raise OSError("Für diese Sekunde gibt es schon tausend Skizzen — kein freier Name.")


def _belegte_namen(p: dict) -> set:
    """Was die Mappe schon nennt — Skizzen und Bilder. Auch eine Datei, die fehlt, bleibt
    belegt: Ihr Name zeigt in der Mappe weiter auf sie."""
    namen = {str(e.get("skizze")) for e in (p.get("skizzen") or []) if isinstance(e, dict)}
    namen |= {str(e.get("bild")) for e in (p.get("bilder") or []) if isinstance(e, dict)}
    return namen


#: Welche Form ein Schlüssel gegen Doppelsendung haben darf: 8 bis 128 Zeichen aus
#: Buchstaben, Ziffern, Punkt, Bindestrich, Unterstrich. Eine UUID der App passt; ein
#: Schlüssel wie «1» nicht — er wäre nicht eindeutig, und genau das ist seine Aufgabe.
SCHLUESSEL_FORM = re.compile(r"[A-Za-z0-9._-]{8,128}")


class Eingangsbuch:
    """Welche Skizzen-Schlüssel schon angekommen sind — **und was ihnen geantwortet wurde.**

    **Der Anlass** (Entscheid 12/28, Parkfach der App): Das iPad schickt eine Skizze, die
    Verbindung reisst, bevor die Antwort ankommt. Das Gerät weiss nicht, ob sie drüben
    liegt, und schickt sie noch einmal. Ohne dieses Buch lägen dann zwei Dateien in der
    Mappe, und der Mensch sähe dieselbe Zeichnung doppelt in der Warteschlange.

    Mit ihm gilt: **Derselbe Schlüssel zweimal → dieselbe Antwort, keine zweite Datei.**
    Derselbe Schlüssel mit einer **anderen** Zeichnung wird abgewiesen — sonst ginge die
    zweite Zeichnung still verloren, weil sie für eine Wiederholung gehalten wurde.

    **Was es NICHT leistet, und es steht hier, damit es niemand für geleistet hält:** Das
    Buch liegt im Arbeitsspeicher. Nach einem Neustart des Servers erkennt es keinen
    Schlüssel wieder, und eine Wiederholung legt dann eine zweite Datei an. Dafür müsste
    der Schlüssel in der Mappe stehen — an der Skizze, über
    :func:`aiimaging.projekt.vermerke_skizze`, also in der Bibliothek und nicht hier
    (offener Posten an den Kern, 22.09.2026). Es behält die letzten
    :data:`HOECHSTENS` Schlüssel.
    """

    HOECHSTENS = 512

    def __init__(self):
        # EINE SPERRE UEBER DAS GANZE ABLEGEN, nicht nur ueber das Nachschlagen: Sonst
        # saehen zwei gleichzeitige Wiederholungen beide «noch nicht da» und legten beide ab.
        self.sperre = threading.Lock()
        self._eintraege: OrderedDict = OrderedDict()

    @staticmethod
    def _schluessel(ordner, schluessel: str) -> tuple:
        return (str(Path(ordner).resolve()), schluessel)

    def nachsehen(self, ordner, schluessel: str):
        """``(abdruck, antwort)`` des ersten Eingangs, oder ``None``."""
        return self._eintraege.get(self._schluessel(ordner, schluessel))

    def vermerke(self, ordner, schluessel: str, abdruck: str, antwort: dict) -> None:
        k = self._schluessel(ordner, schluessel)
        self._eintraege[k] = (abdruck, dict(antwort))
        self._eintraege.move_to_end(k)
        while len(self._eintraege) > self.HOECHSTENS:
            self._eintraege.popitem(last=False)


#: Das eine Eingangsbuch dieser Fläche — wie der Laufstand für alle Anfragen dasselbe.
EINGANG = Eingangsbuch()


#: Der Name, unter dem sich ein Mensch anmeldet. Ein Name allein schützt nichts — er
#: steht hier, weil ein Browser bei der einfachen Anmeldung nach beidem fragt.
#: Der Weg, über den ein Gerät zum ersten Mal hereinkommt — der einzige ohne Anmeldung.
WEG_VERBINDEN = "/api/verbinden"

# DIE UEBRIGEN WEGE, je als Konstante. Sie stehen hier, damit die Gegenseite (die
# iPad-App, `ipad/VisboxKern/.../Wege.swift`) gegen das MODUL geprueft werden kann und
# nicht gegen einen Suchtreffer im Quelltext (`tests/test_ipad_geruest.py`).
WEG_SEITE = "/"
WEG_SEITE_LANG = "/index.html"
WEG_PROJEKT = "/api/projekt"
#: Das Nachsehen der Webseite (A0834, 27.11.2026) — **nur die Seite fragt ihn**, darum steht
#: er nicht in :data:`WEGTAFEL_LESEN` (die Tafel ist der Vertrag mit der iPad-App,
#: ``tests/test_ipad_geruest.py``). Siehe :func:`warteschlange`.
WEG_WARTESCHLANGE = "/api/warteschlange"
#: Der Prüfbericht als PDF (A1285) — ebenfalls nur für die Webseite, darum auch nicht in der Tafel.
WEG_BERICHT = "/api/bericht"
#: Der Boden an einem Punkt des Grundrisses (A1597), nur für die Webseite, darum nicht in der Tafel.
WEG_BODEN = "/api/boden"
WEG_FORTSCHRITT = "/api/fortschritt"
WEG_BILD = "/bild"
WEG_ANLEGEN = "/api/anlegen"
WEG_EINSTELLUNGEN = "/api/einstellungen"
WEG_SKIZZE = "/api/skizze"
WEG_RECHNE = "/api/rechne"
# SEIT DEM 22.09.2026 — die Faehigkeiten, die die Bibliothek fuer die App bekommen hat
# (Entscheide 19, 30, 31, 32). Jeder ruft genau eine Funktion aus `aiimaging`.
WEG_BENENNEN = "/api/benennen"
WEG_ABBRECHEN = "/api/abbrechen"
WEG_RECHNE_SKIZZE = "/api/rechne-skizze"
#: Die Koppelseite (Entscheid 26) — neben ``WEG_VERBINDEN`` der einzige Weg, der ohne
#: Anmeldung durchkommt, und nur, solange eine Kopplung offen ist. Siehe ``_darf_herein``.
WEG_KOPPELN = "/koppeln"
# SEIT DEM 01.10.2026 (Plan v0.1.7, Strom D) — der Assistent und die Startzeilen der
# Mac-App. Jeder ruft genau eine Funktion aus `aiimaging.assistent` bzw.
# `aiimaging.heimstand`; der Mac spricht nur mit diesem Server, nie direkt mit Ollama.
WEG_HEIM = "/api/heim"
WEG_ASSISTENT = "/api/assistent"
WEG_ASSISTENT_ANWENDEN = "/api/assistent/anwenden"
# SEIT DEM 01.10.2026 (Owner-Entscheid 63) — eine Zahl zum Koppeln, zur Laufzeit geholt.
# Unterwegs spricht das iPad ueber Tailscale direkt mit dem Heim-PC; der Dienst dort laeuft
# dauerhaft ohne `--kopplung`, und die Zahl holt der angemeldete Mac auf diesem Weg.
WEG_KOPPLUNG = "/api/kopplung"
# SEIT DEM 13.10.2026 (Owner-Entscheid 83) — der Mac koppelt sich SELBST mit einer Zahl.
# Beide Wege kommen OHNE Anmeldung durch (der Mac hat noch keine) und geben darum nichts
# heraus, was ein Geheimnis waere: `hallo` sagt nur «hier ist ein Visbox-Heim-PC» (ohne
# Rechnernamen), `anfordern` laesst die Zahl am Bildschirm des Heim-PC erscheinen und gibt
# sie NIE in der Antwort zurueck. Eingetauscht wird sie wie bisher ueber `WEG_VERBINDEN`.
WEG_HALLO = "/api/hallo"
WEG_KOPPLUNG_ANFORDERN = "/api/kopplung/anfordern"
# SEIT DEM 20.10.2026 (Owner-Befund an 0.2.11) — das Gerätebuch (`aiimaging.geraetebuch`):
# ob ein iPad gekoppelt ist, wann es sich zuletzt meldete und über welchen Weg. Mit
# Anmeldung; der Mac fragt es für seine Zeile «iPad» ab.
WEG_GERAETE = "/api/geraete"
#: Der Kopf, in dem ein Gerät seine ART sagt (``ipad`` oder ``mac``) — ohne Geheimnis, ohne
#: Namen. Gesetzt von ``Anfragen`` im Kern der App. Die Proben der HomeStation sagen
#: ``ipad-probe`` (Befund 308 B1): an der Tuer wie ein iPad, im Geraetebuch ein eigener Eintrag.
KOPF_GERAET = "X-Geraet"
#: Der Kopf, den die Vermittlung des Mac an jede weitergereichte Anfrage des iPad hängt
#: (``mac``). Fehlt er, kam das iPad direkt — und wird seit Entscheid 118a mit 410 abgewiesen.
KOPF_WEG = "X-Geraet-Weg"
#: Höchstens so viele Bytes liest `POST /api/verbinden` — der einzige Weg, der ohne Anmeldung
#: einen Rumpf annimmt. Gleich der Grenze der Vermittlung am Mac (`koppelRumpfGrenze`).
VERBINDEN_HOECHSTENS = 1024
#: So lange darf eine Anfrage **still stehen**, bevor sie endet (A1470), gleich :data:`HEIMNETZ_FRIST_S`.
#: Gezählt wird die Stille, nicht die Dauer: Ein langsames Hochladen, das vorankommt, läuft weiter.
ANFRAGE_FRIST_S = 30.0
#: So lange darf eine Anfrage **im Ganzen** brauchen, bis sie da ist (A1487): Sonst hielte, wer alle paar
#: Sekunden ein Zeichen schickt, seine Leitung für immer. Ein Rumpf bekommt dazu die Zeit, die er bei
#: :data:`LANGSAMSTES_LADEN` Byte je Sekunde braucht. Das ist wenig, damit auch ein iPad unterwegs
#: fertig wird; einen grossen Rumpf nimmt ohnehin nur die Tür herein.
ANFRAGE_GESAMT_S = 60.0
LANGSAMSTES_LADEN = 10_000
#: So viele Verbindungen ohne Anmeldung dürfen zugleich offen sein, an beiden Servern zusammen (A1487).
#: Sechs Fenster mit je sechs Leitungen haben mehrfach Platz, und für Mappen bleiben Dateien übrig.
LEITUNGEN_HOECHSTENS = 96
#: So lange und so viel liest der Server nach einer Absage noch weg, damit sie ankommt (A1529).
ABSAGE_WARTET_S, ABSAGE_LIEST_HOECHSTENS = 2.0, 2 ** 20
#: So lange behält eine neue Verbindung ihren Platz auch im Andrang, um sich anzumelden. Dafür wartet die
#: Annahme je Verbindung nur den Bruchteil, der auf einen Platz fällt (A1571).
LEITUNG_SCHONFRIST_S = 0.1
#: Wer im Andrang weicht, hat am meisten offen oder zuletzt verbraucht (A1571): Verbindungen, die weichen
#: mussten oder ohne Antwort endeten. Wer eine Absage bekam, gehört nicht dazu, sonst
#: sperrte eine vergessene offene Seite den Besitzer aus. Gezählt werden höchstens so viele, und in so
#: vielen Sekunden sind sie verfallen, laufend und nicht erst nach Ruhe.
VERBRAUCHT_HOECHSTENS, VERBRAUCHT_ZEIT_S = 20, 10.0
#: Dieser Teil aller Plätze zählt nicht, bei 96 sind es acht: Ein Browser öffnet sechs vor der Anmeldung.
UEBLICHER_TEIL = 12
#: Wer so lange offen hält, ohne sich anzumelden, zählt wie einer mit so vielen Verbindungen mehr. Eine
#: Anmeldung ist auch über eine träge verschlüsselte Leitung vorher da.
LEITUNG_ALT_S, LEITUNG_ALT_ZAEHLT = 3.0, 8
#: Von einer Adresse, die sich so kurz zuvor angemeldet hat, weichen so viele Verbindungen zuletzt.
BEWAEHRT_S, BEWAEHRT_HOECHSTENS = 3600.0, 12
#: Ab so vielen Adressen zugleich nennt das Protokoll die Verzögerung.
VIELE_ADRESSEN = 60

# DIE KNOTENANSICHT (E26, 24.09.2026) — und warum ihre Wege NICHT in den Tafeln stehen.
#
# Die Knotenansicht ist das aus KosmoOrbit kopierte Vis-Werkzeug (`kosmovis/`) und laeuft
# nur im Browser (Owner-Antwort «Im Browser»). Die Tafeln unten sind der Vertrag mit der
# iPad-App (`tests/test_ipad_geruest.py` gleicht sie mit `Wege.swift` ab); ein Weg, den
# nur der Browser kennt, gehoert dort nicht hinein. Die Knotenwege werden darum ueber ihre
# VORSILBE erkannt, vor den Tafeln, und haben dieselbe Anmeldung wie alles andere.
#
# `WEG_BRUECKE` traegt die Schnittstelle, die `vis-jobs.ts` in KosmoOrbit anspricht
# (`/health`, `/jobs`, `/jobs/{id}`, `/approve`, `/cancel`, `/artifacts/{name}`) — die
# Knotenansicht zeigt mit `localStorage['kosmo.bridge']` hierher. Was dahinter passiert,
# entscheidet `aiimaging.knotenweg`.
WEG_KNOTEN = "/knoten"
WEG_KNOTEN_MAPPE = "/knoten/mappe"
WEG_KNOTEN_MODELL = "/knoten/modell.glb"
#: Entscheid 90 (14.10.2026, Blatt 21): «Datei laden …» am Modell-Knoten. ``POST`` nimmt die
#: Datei an (Formular, Feld ``datei``) und beginnt das Laden im Hintergrund; ``GET`` sagt,
#: welche Formate hereinkommen und wie weit das Laden ist. Kein Tafelweg — die App ruft
#: ihn nicht, nur die Knotenansicht im Browser (siehe oben).
WEG_KNOTEN_MODELL_LADEN = "/knoten/modell-laden"
#: Entscheid 95 (14.10.2026, Blatt 25): das Bild einer Skizze der Mappe für den Knoten «Skizze
#: vom iPad» — ``?name=`` aus ``/knoten/mappe`` (``skizzen``), dieselbe Pfadregel wie ``/bild``.
WEG_KNOTEN_SKIZZE = "/knoten/skizze"
#: Der Graph der Knotenansicht, je Mappe gesichert (15.10.2026, auf-20261015-286: nach dem
#: Neuladen war er weg). ``GET`` liest, ``POST`` ersetzt — Inhalt: die Render-Graphen.
WEG_KNOTEN_GRAPH = "/knoten/graph"
#: Knoten «Kamera» (20.10.2026): die Standpunkte mit den Parametern des Knotens —
#: ``?richtungen=…&augenhoehe=…&brennweite=…&fuellt=…|abstand=…&perspektive=…``, gerechnet
#: wie der Auftrag (``knotenweg.standpunkte_abfrage``). Liest nur, wie ``/knoten/mappe``.
WEG_KNOTEN_STANDPUNKTE = "/knoten/standpunkte"
#: «Visbox eigenständig», Schritt 3 (21.10.2026): «An den Mac holen». Die Mac-App fragt, welche
#: Mappen hier liegen (``/knoten/mappen``, nur Namen), was in einer steckt
#: (``/knoten/mappe-paket?mappe=…``) und holt jede Datei einzeln
#: (``/knoten/mappe-datei?mappe=…&weg=…``, nur Wege aus dem Paket). Alles liest nur
#: (:mod:`aiimaging.mappenpaket`); die Mappe bleibt hier liegen.
WEG_KNOTEN_MAPPEN = "/knoten/mappen"
WEG_KNOTEN_MAPPE_PAKET = "/knoten/mappe-paket"
WEG_KNOTEN_MAPPE_DATEI = "/knoten/mappe-datei"
#: Schritt 3: Die Mac-App nennt bei einem Auftrag aus einer Mappe AM MAC deren Namen
#: (``X-Mappe-Am-Mac``) und, wenn die Mappe vom Heim-PC geholt wurde, die Zwillingsmappe hier
#: (``X-Mappe-Heim``) — nur sie braucht der Heim-PC, und nur für eine Skizze.
KOPF_MAPPE_AM_MAC = "X-Mappe-Am-Mac"
KOPF_MAPPE_HEIM = "X-Mappe-Heim"
WEG_BRUECKE = "/bruecke"

#: Angaben, die nur zusammen einen Sinn haben (A1338): Wer eine davon setzt, muss auch die andere
#: so gesehen haben, wie sie in der Mappe steht. Sonst entstünde aus zwei Fenstern ein Standpunkt,
#: den niemand gewählt hat.
ZUSAMMENGEHOERIG = (("auge", "blick_auf"),)

#: Eine Seite von vor A1338 schickt beim Übernehmen immer alle Felder und sagt nicht, was sie
#: gesehen hat. Ist sie noch in einem Fenster offen, löschte sie still, was andere gesetzt haben.
SATZ_ALTE_SEITE = ("Diese Seite ist älter als das Programm und könnte Einstellungen aus einem "
                   "anderen Fenster überschreiben. Nichts ist übernommen. Merke dir deine Eingabe "
                   "und lade die Seite neu.")
SATZ_GLEICHZEITIG = ("Die Mappe wurde im selben Moment an anderer Stelle geändert. "
                     "Deine Angabe ist noch nicht übernommen.")


def _inzwischen_geaendert(jetzt: dict, werte: dict, gesehen: dict) -> list[str]:
    """Die Felder, die seit dem Laden der Seite jemand anders gesetzt hat und die diese Anfrage
    überschriebe (A1338). Steht der neue Wert schon da, ist nichts zu überschreiben."""
    felder = []
    for name in werte:
        paar = next((p for p in ZUSAMMENGEHOERIG if name in p), (name,))
        for f in paar:
            if (f in gesehen and jetzt.get(f) != gesehen[f]
                    and not (f in werte and jetzt.get(f) == werte[f]) and f not in felder):
                felder.append(f)
    return felder


def _satz_inzwischen_geaendert(felder: list[str], jetzt: dict) -> str:
    """Was sich geändert hat, für jemanden, der die Feldnamen nicht kennen muss."""
    teile = []
    for f in felder:
        if f in ("auge", "blick_auf"):
            wer, wert = "der Standpunkt", None
        else:
            wer = {"prompt": "der Prompt", "up_axis": "was oben ist"}.get(f, f"«{f}»")
            wert = jetzt.get(f)
        if any(t.startswith(wer) for t in teile):
            continue
        if f in ("auge", "blick_auf") or isinstance(wert, (dict, list)):
            teile.append(wer)
        elif wert is None:
            teile.append(f"{wer} (jetzt leer)")
        else:
            text = str(wert)
            teile.append(f"{wer} (jetzt «{text if len(text) <= 80 else text[:79] + '…'}»)")
    was = teile[0] if len(teile) == 1 else ", ".join(teile[:-1]) + " und " + teile[-1]
    return (f"Inzwischen an anderer Stelle geändert: {was}. "
            f"Deine Angabe ist noch nicht übernommen.")


#: Der Platzhalter, mit dem ``/api/einstellungen`` die Kette PROBEHALBER baut, wenn die Mappe keinen
#: Prompt traegt (Generalprobe 373, S11/B9). Er wird nie gespeichert und nie gerechnet.
PROBE_PROMPT = "Probe der Einstellungen"

# ------------------------------------------------------------- Klartext statt Programmtext (A1354)
#
# DIE BIBLIOTHEK BEHAELT IHREN WORTLAUT: Rueckgabewert, Traceback und Pfad sind bei einem Absturz
# die einzige Spur, und Abholer und Proben lesen sie. Uebersetzt wird hier, wo ein Mensch liest;
# was die Bibliothek sagte, steht im Protokoll (:func:`_protokoll`).
SATZ_PLATTE_VOLL = ("Auf der Festplatte ist kein Platz mehr. Schaffe Platz und versuche es dann noch "
                    "einmal.")
SATZ_NICHT_BESCHREIBBAR = ("In den Ordner der Mappe lässt sich nichts schreiben. Prüfe, ob du ihn "
                           "ändern darfst und ob er schreibgeschützt ist.")
SATZ_DATEI_SONST = ("Eine Datei der Mappe liess sich nicht lesen oder schreiben. Prüfe, ob der Ordner "
                    "noch am selben Ort liegt, und versuche es noch einmal.")
SATZ_BLENDER_GRAFIK = ("Blender kann hier nicht rechnen, weil auf diesem Rechner ein Teil der "
                       "Grafiktreiber fehlt. Richte Blender nach der Installationsanleitung ein und "
                       "prüfe es mit «visbox --selbsttest».")
SATZ_BLENDER_ABSTURZ = ("Blender ist beim Rechnen abgebrochen. Rechne noch einmal. Geschieht es "
                        "wieder, prüfe Blender mit «visbox --selbsttest».")
SATZ_BLENDER_START = ("Blender startet nicht: Das Programm fehlt am eingestellten Ort oder darf nicht "
                      "ausgeführt werden. Prüfe es mit «visbox --selbsttest».")
SATZ_PROMPT_FEHLT = ("prompt fehlt noch. Beschreibe im Feld «prompt», was entstehen soll: Material, "
                     "Licht und Stimmung.")

_VOLL = {errno.ENOSPC, errno.EDQUOT}
_GESPERRT = {errno.EACCES, errno.EPERM, errno.EROFS}
#: Woran man erkennt, dass ein Satz nicht für einen Menschen geschrieben ist.
_ROH = re.compile(r"Traceback|Errno|Warning|Exception|[A-Za-z]Error\b|[/\\]\S+[/\\]|\bCode -?\d")
_zuletzt_protokolliert = None


def _protokoll(text) -> None:
    """Die Einzelheiten ins Fenster des Dienstes, dasselbe zweimal hintereinander nur einmal:
    Die Seite sieht alle zehn Sekunden nach."""
    global _zuletzt_protokolliert
    if text and text != _zuletzt_protokolliert:
        _zuletzt_protokolliert = text
        try:
            print(f"  Protokoll: {text}", file=sys.stderr, flush=True)
        except (OSError, ValueError):
            pass                       # das Protokoll liegt auf derselben vollen Platte


def satz_dateifehler(nummer: int | None) -> str:
    """Drei Sätze für die Platte: voll, nicht beschreibbar, sonst."""
    return (SATZ_PLATTE_VOLL if nummer in _VOLL else
            SATZ_NICHT_BESCHREIBBAR if nummer in _GESPERRT else SATZ_DATEI_SONST)


def _diagnose(text: str) -> str:
    """Die erste Zeile unter der Überschrift, wenn sie ein Satz ist und kein Programmtext."""
    zeilen = text.splitlines()
    zeile = zeilen[1].strip() if len(zeilen) > 1 else ""
    return "" if not zeile or _ROH.search(zeile) else zeile[:200].rstrip(".")


def _satz_zum_pfad(text: str, nummer: int, ordner) -> str:
    """Der Satz zur Fehlernummer. Von der Mappe ist nur die Rede, wenn die Datei in ihr liegt."""
    fund = re.search(r"\[Errno \d+\][^\n]*?: '([^'\n]+)'", text)
    if nummer in _VOLL or not fund:
        return satz_dateifehler(nummer)
    pfad = Path(fund[1])
    try:
        blender = seams.finde_blender()
    except seams.SeamError:
        blender = None
    if blender and pfad == Path(blender):
        return SATZ_BLENDER_START
    if ordner is None or not pfad.is_absolute() \
            or pfad.resolve().is_relative_to(Path(ordner).resolve()):
        return satz_dateifehler(nummer)
    return (f"Die Datei «{pfad.name}» ausserhalb der Mappe liess sich nicht lesen oder schreiben. "
            "Prüfe, ob sie noch am selben Ort liegt und du darauf zugreifen darfst, und versuche es "
            "noch einmal.")


def _satz_standpunkt(satz: str | None, ordner=None) -> str | None:
    """Der Satz des Runners zum Standpunkt, mit dem Handgriff, den die Seite hier wirklich bietet (A1597).

    Der Runner nennt eine Augenhöhe ab der Unterkante des Hauses. Die Seite zählt seit A1597 ab dem
    Gelände: Dieselbe Zahl hier eingetragen stellte das Auge weit über den Boden. Nur wo die Seite das
    Gelände nicht lesen kann, zählt sie wie der Runner. Dann gilt seine Zahl, und der Knopf fehlt.
    """
    if not satz or " unter dem Gelände. " not in satz:
        return satz                       # A1604: mitten in einem Teil, der Satz gilt auch hier
    lage, boden = satz.split(". ")[0], None
    try:
        auge = _einstellungen_der_mappe(ordner).get("auge") if ordner else None
        if auge:
            boden = _boden_der_mappe(ordner, *auge[:2], augenhoehe=kameras.AUGENHOEHE_M, auge_z=auge[2])
    except (projekt.ProjektError, glbbox.GlbError, OSError, TypeError, ValueError, IndexError) as fehler:
        _protokoll(f"Boden: {type(fehler).__name__}: {fehler}")
    if boden and boden["gelaende"] == "unlesbar":
        return satz
    if boden and boden["unter"] is not None:
        return lage + ". Wähle im Abschnitt «Standpunkt» den Knopf «Auf den Boden stellen»."
    return lage + ". Setze im Abschnitt «Standpunkt» Standort und Blickziel neu."


def klartext(text: str | None, ordner=None) -> str | None:
    """Ein Grund aus Bibliothek oder Kette, so wie ihn ein Architekt liest.

    Übersetzt werden nur die bekannten Lagen; alles andere geht unverändert hinaus. Ein Fehler,
    den niemand vorhergesehen hat, soll nicht hinter einem Satz verschwinden, der nichts sagt.
    """
    if not text:
        return text
    satz = None
    nummer = re.search(r"\[Errno (\d+)\]", text)
    # DIE PLATTE ZUERST, auch wenn Blender sie meldet: Noch einmal zu rechnen hilft dann nicht.
    # Verbindungen (Nummern ab 100) sind keine Dateien: Dafür passt keiner der Sätze.
    if nummer and (int(nummer[1]) < 100 or int(nummer[1]) in _VOLL):
        satz = _satz_zum_pfad(text, int(nummer[1]), ordner)
    elif "Blender endete mit Code" in text or "Blender schrieb keinen Report" in text:
        diagnose = _diagnose(text)
        satz = (SATZ_BLENDER_GRAFIK if re.search(r"lib(EGL|GL|X\w*)\b", text) else
                _satz_standpunkt(kameras.satz_zum_standpunkt(text), ordner)   # A1596: kein Fehler von Blender
                or (f"Blender konnte nicht rechnen: {diagnose}." if diagnose else SATZ_BLENDER_ABSTURZ))
    if satz is None:
        return text
    _protokoll(text)
    return satz


def _satz_der_kette(fehler: BaseException) -> str:
    """Die Absage der Kette; fehlt nur der Prompt, der Satz ohne Python-Wert."""
    text = str(fehler)
    return SATZ_PROMPT_FEHLT if text.startswith("prompt fehlt") else text


def _satz_falscher_wert(glb, werte: dict) -> str:
    """Welcher Wert keine Zahl ist: gefragt wird die Kette, Feld für Feld."""
    for name, wert in werte.items():
        if name in ("prompt", "up_axis") or wert is None:
            continue
        try:
            kette.baue_kette(**{"glb_path": glb, "prompt": PROBE_PROMPT, "up_axis": "Y", name: wert})
        except kette.KettenError:
            pass
        except (TypeError, ValueError):
            return f"«{name}» ({wert}) passt nicht: Hier gehört eine Zahl hin. Gespeichert ist nichts."
    return "Eine Einstellung braucht eine Zahl. Gespeichert ist nichts."

#: Wo der Bau der Knotenansicht liegt. Er ist erzeugt und nicht im Repo
#: (``cd kosmovis && npm install && npm run build``).
KNOTEN_BAU = Path(__file__).resolve().parents[1] / "kosmovis" / "apps" / "visbox-knoten" / "dist"

#: Was der Bau enthält, mit dem Typ, den der Browser braucht. Alles andere wird nicht
#: ausgeliefert — auch nicht, wenn es im Bauordner liegt.
KNOTEN_TYPEN = {
    ".html": "text/html; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".woff2": "font/woff2",
    ".svg": "image/svg+xml",
    ".png": "image/png",
    ".txt": "text/plain; charset=utf-8",
    ".md": "text/plain; charset=utf-8",
}

#: Die Wege der Brücke, die es in Visbox NICHT gibt — mit Satz statt «Unbekannter Weg».
BRUECKE_NICHT_IN_VISBOX = {
    "/jobs/blender-sim": "Blender-Simulationen",
    "/jobs/bake": "Textur-Backen",
    "/jobs/video-splat": "Video zu Splat",
}

BENUTZER = "visbox"

#: Wie lang ein selbst erzeugtes Kennwort ist. 32 Zeichen aus ``secrets`` sind mehr, als
#: ein Heimnetz je erraten würde, und kurz genug, um es einmal abzutippen.
KENNWORTLAENGE = 32

#: So lang muss ein selbst gesetztes Kennwort sein, sobald andere Rechner es ausprobieren können (A1642).
MINDESTLAENGE = 12


def kennwort_zu_kurz(kennwort) -> bool:
    """Leerzeichen am Rand zählen nicht: Sie verlängern ein Wort, ohne es schwerer erratbar zu machen. Gezählt werden
    Zeichen, nicht Bytes, und ein «ö» ist in jeder Schreibweise eines (A1747)."""
    return bool(kennwort) and len(unicodedata.normalize("NFC", kennwort.strip())) < MINDESTLAENGE


def satz_kennwort_zu_kurz(in_datei: bool, im_netz: bool) -> str:
    """Grund und Weg zu einem erzeugten Kennwort. Weder das Kennwort noch seine Länge stehen darin."""
    weg = ("ruf denselben Befehl einmal zusätzlich mit --kennwort-erneuern auf und starte neu, dann steht ein "
           "sicheres in der Datei." if in_datei else
           "starte mit --kennwort-erzeugen statt --kennwort, dann bekommst du ein sicheres.")
    if im_netz:
        return f"Nicht gestartet: Dein Kennwort hat weniger als zwölf Zeichen und wäre im Netz schnell erraten; {weg}"
    return ("Dein Kennwort hat weniger als zwölf Zeichen, das genügt für diesen Rechner allein, aber nicht über "
            f"Tailscale Serve; {weg}")


def nur_dieser_rechner(adresse: str) -> bool:
    """Ist die Adresse nur von diesem Rechner aus zu erreichen? Was unklar ist, gilt als Netz."""
    try:
        return adresse == "localhost" or ipaddress.ip_address(adresse).is_loopback
    except ValueError:
        return False


def erzeuge_kennwort() -> str:
    """Ein Kennwort, das **niemand sich ausgedacht hat.**

    ``secrets`` und nicht ``random``: Der zweite erzeugt Zahlen, die für ein Würfelspiel
    genügen und für ein Kennwort nicht — seine Folge lässt sich aus wenigen Werten
    fortrechnen. *Ein Zufall, der sich fortrechnen lässt, ist keiner.*
    """
    return secrets.token_urlsafe(KENNWORTLAENGE)[:KENNWORTLAENGE]


def _lies_kennwort(pfad: Path) -> str:
    """Der Inhalt der Kennwortdatei. Die Marke, die manche Editoren an den Anfang setzen, gehört nicht dazu."""
    try:
        wert = pfad.read_text(encoding="utf-8-sig").strip()
    except UnicodeDecodeError:
        wert = "\0"
    if "\0" in wert:                                    # UTF-16 ist bei reinem ASCII gültiges UTF-8
        raise FlaechenError(
            f"Die Kennwortdatei {pfad.name!r} ist nicht als UTF-8 gespeichert. Speichere sie im Editor als UTF-8, "
            f"oder lösche sie, dann legt {NAME} ein neues Kennwort an.")
    return wert


def kennwort_aus(datei) -> tuple[str, bool]:
    """Das Kennwort aus ``datei`` — oder ein neues, dort abgelegt (``(kennwort, neu)``).

    Für den Dauerbetrieb hinter einer Weiterleitung (``auf-20261001-213``): Ein bei jedem
    Start neu erzeugtes Kennwort hiesse, jedes Gerät nach jedem Neustart neu zu koppeln.
    Die Datei liegt beim Betreiber, **nie im Repo**; angelegt wird sie nur für den eigenen
    Benutzer lesbar (0600). Eine leere Datei ist ein Fehler, kein «ohne Kennwort».
    """
    pfad = Path(datei)
    if pfad.exists():
        wert = _lies_kennwort(pfad)
        if not wert:
            raise FlaechenError(
                f"Die Kennwortdatei {pfad.name!r} ist leer. Ein leeres Kennwort ist kein "
                f"Kennwort — Datei löschen, dann legt {NAME} ein neues an.")
        return wert, False
    wert = erzeuge_kennwort()
    pfad.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(pfad, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(wert + "\n")
    return wert, True


def erneuere_kennwort(datei) -> None:
    """Ein neues Kennwort in eine **vorhandene** Kennwortdatei schreiben (``--kennwort-erneuern``).

    Der Weg, ein verlorenes Gerät auszusperren (A1471): Alle Geräte melden sich mit demselben
    Kennwort an, also gilt danach jede Kopplung nicht mehr, sobald der Dienst neu gestartet ist.
    Fehlt die Datei, wird nichts angelegt: Sonst meldete ein Tippfehler im Pfad Erfolg, und das
    verlorene Gerät käme weiter herein.
    """
    pfad = Path(datei).expanduser().resolve()
    if not pfad.is_file():
        raise FlaechenError(f"Die Kennwortdatei {Path(datei).name!r} gibt es nicht. Erneuert wurde "
                            f"nichts. Den richtigen Pfad nennt die Zeile ExecStart des Dienstes.")
    neben = pfad.with_name(pfad.name + ".neu")
    try:
        fd = os.open(neben, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(erzeuge_kennwort() + "\n")
        os.chmod(neben, 0o600)
        os.replace(neben, pfad)
    except OSError as fehler:
        raise FlaechenError(f"Das Kennwort ist nicht erneuert ({fehler.strerror}). Es gilt weiter "
                            f"das alte.") from fehler


SATZ_SCHLUESSEL_GILT_NICHT = "Das hat nicht geklappt. Hol am Heim-PC einen neuen Link."
#: Die Antwort an einen Aufruf, den ein späterer überholt hat (A1699).
SATZ_LINK_UEBERHOLT = ("Inzwischen wurde ein neuerer Link geholt. Dieser Aufruf gab darum keinen heraus. "
                       "Für einen neuen ruf noch einmal auf.")
SATZ_NICHTS_OFFEN = "Das hat nicht geklappt. Hol am Heim-PC eine neue Zahl oder einen neuen Link."
#: Warum es keinen ganzen Link gibt, und damit kein Bild.
SATZ_OHNE_ADRESSE = ("Der Heim-PC weiss nicht, unter welcher Adresse andere Geräte diesen Rechner erreichen. "
                     "Richte Tailscale Serve oder --heimnetz ein (betrieb/README.md), dann erscheint hier "
                     "ein Bild zum Abfilmen.")


def tailscale_adresse(anschluss: int, starte=subprocess.run) -> str | None:
    """Unter welcher https-Adresse Tailscale Serve diesen Dienst zeigt, oder ``None``.

    Gelesen wird ``tailscale serve status --json``: Es zählt nur ein Eintrag, dessen Wurzel auf unseren
    Anschluss an diesem Rechner führt. Fehlt Tailscale oder antwortet es nicht, gibt es keine Adresse.
    """
    try:
        antwort = starte(["tailscale", "serve", "status", "--json"], capture_output=True, text=True,
                         timeout=3, stdin=subprocess.DEVNULL)
        stand = json.loads(antwort.stdout)
        for ort, eintrag in (stand.get("Web") or {}).items():
            ziel = ((eintrag.get("Handlers") or {}).get("/") or {}).get("Proxy") or ""
            teile = urllib.parse.urlparse(ziel if "://" in ziel else f"http://{ziel}")
            aussen = ((stand.get("TCP") or {}).get(ort.rpartition(":")[2]) or {})
            if (aussen.get("HTTPS") is True and re.fullmatch(r"[A-Za-z0-9.-]+:\d+", ort)
                    and teile.hostname in ("127.0.0.1", "localhost") and teile.port == anschluss):
                return f"https://{ort}"
    except (OSError, ValueError, AttributeError, subprocess.SubprocessError):
        pass
    return None


def hole_koppel_link(datei, anschluss: int) -> dict:
    """Den laufenden Dienst um einen Schlüssel bitten (``--koppel-link``, A1482).

    Wer die Kennwortdatei lesen darf, sitzt am Heim-PC. Der Dienst selbst zeigt den Schlüssel nie an:
    Sein Fenster ist ein Protokoll.
    """
    code, antwort = _frage_kopplung(datei, anschluss, {"schluessel": True})
    if code == 401:
        raise FlaechenError("Der Dienst nimmt dieses Kennwort nicht an. Ist es die Datei, mit der er "
                            "läuft, und ist er seit dem letzten Erneuern neu gestartet?")
    if code == 409 and antwort.get("fehler"):
        raise FlaechenError(antwort["fehler"])
    if "pfad" not in antwort:
        raise FlaechenError(f"{NAME} gab keinen Schlüssel heraus (Antwort {code}). Läuft dort eine ältere "
                            f"Fassung?")
    return antwort


def _frage_kopplung(datei, anschluss: int, wunsch: dict) -> tuple[int, dict]:
    """``POST /api/kopplung`` am laufenden Dienst, angemeldet mit der Kennwortdatei."""
    try:
        kennwort = _lies_kennwort(Path(datei).expanduser())
    except (OSError, ValueError) as fehler:
        raise FlaechenError(f"Die Kennwortdatei {Path(datei).name!r} fehlt oder ist nicht lesbar.") from fehler
    wer = base64.b64encode(f"{BENUTZER}:{kennwort}".encode()).decode()
    leitung = http.client.HTTPConnection("127.0.0.1", anschluss, timeout=10)
    try:
        leitung.request("POST", WEG_KOPPLUNG, json.dumps(wunsch),
                        {"Authorization": f"Basic {wer}", "Content-Type": "application/json"})
        antwort = leitung.getresponse()
        code, roh = antwort.status, antwort.read()
    except (OSError, http.client.HTTPException) as fehler:
        raise FlaechenError(f"{NAME} antwortet nicht unter 127.0.0.1:{anschluss}. Läuft der Dienst, und dort?") from fehler
    finally:
        leitung.close()
    try:
        inhalt = json.loads(roh)
    except ValueError:
        inhalt = None
    return code, inhalt if isinstance(inhalt, dict) else {}


#: Heller Rand um das Bild, in Punkten. Weniger, und die Kamera findet den Anfang nicht.
_BILDRAND = 4


def _bild_aus_zeichen(bild: list[str]) -> list[str]:
    """Das Koppelbild für ein Fenster aus Zeichen: zwei Punkte übereinander sind ein Zeichen. Schwarz auf
    Weiss ausdrücklich, sonst wäre es in einem dunklen Fenster umgekehrt."""
    leer, seite = "0" * (len(bild) + 2 * _BILDRAND), "0" * _BILDRAND
    punkte = [leer] * _BILDRAND + [seite + zeile + seite for zeile in bild] + [leer] * (_BILDRAND + 1)
    return ["\x1b[38;5;16;48;5;231m"
            + "".join({"00": " ", "10": "▀", "01": "▄", "11": "█"}[o + u] for o, u in zip(oben, unten))
            + "\x1b[0m" for oben, unten in zip(punkte[::2], punkte[1::2])]


def _heim_pc(antwort: dict) -> str:
    """Mit denselben Worten nennt die Mac-App den Heim-PC vor dem Klick (``Koppellink.kennung``)."""
    return f"Heim-PC: {antwort['rechner']}" + (f", Zeichen {antwort['zeichen']}" if antwort["zeichen"] else "")


def _zeige_koppelbild(antwort: dict, frage_stand, schirm, nimm_zurueck=lambda: None) -> str:
    """Bild und Link zeigen, bis der Link gebraucht oder abgelaufen ist, und beides wieder wegnehmen.

    Gezeichnet wird auf dem zweiten Blatt des Fensters: Danach ist davon auch beim Zurückblättern nichts
    mehr da. Ist das Fenster zu klein, bittet es um das nötige Mass und zeichnet, sobald es passt.

    Endet es vorzeitig, läuft zuerst ``nimm_zurueck``, erst dann geht das Bild (A1668): Ist die Ausgabe mit
    Strg+S angehalten, wartet das Wegnehmen auf Strg+Q. Der Link gilt dann schon nicht mehr.
    """
    link, ende = antwort["link"], time.monotonic() + antwort["gilt_noch_s"]
    bild = _bild_aus_zeichen(antwort["bild"])
    breite, gezeichnet = len(antwort["bild"]) + 2 * _BILDRAND, None
    satz = f"Der Link gilt {_dauer(antwort['gilt_noch_s'])} und für ein Gerät. Abbrechen mit Strg+C."
    wer = _heim_pc(antwort)

    def hoehe_bei(spalten: int) -> int:
        """Bild, Leerzeile und die Texte, wie sie in dieser Breite umbrechen, und eine Zeile Luft."""
        return len(bild) + 2 + sum(math.ceil(len(text) / spalten) for text in (link, wer, satz))

    schirm.write("\x1b[?1049h")
    try:
        while True:
            mass = os.get_terminal_size(schirm.fileno())
            passt = mass.columns >= breite and mass.lines >= hoehe_bei(mass.columns)
            if gezeichnet is None and not passt:
                spalten = max(breite, mass.columns)                      # manche Fenster folgen der Bitte
                schirm.write(f"\x1b[8;{max(hoehe_bei(spalten), mass.lines)};{spalten}t")
            if mass != gezeichnet:
                kopf = bild if passt else [f"Zieh das Fenster auf {breite} mal {hoehe_bei(breite)} Zeichen auf, dann "
                                           f"erscheint hier das Bild zum Abfilmen."]
                schirm.write("\x1b[2J\x1b[H" + "\n".join([*kopf, "", link, wer, satz]))
                schirm.flush()
                gezeichnet = mass
            if time.monotonic() >= ende:
                return "Der Link ist abgelaufen. Für einen neuen ruf den Befehl noch einmal auf."
            try:
                stand = frage_stand()
            except FlaechenError:
                stand = kopplung.STAND_OFFEN           # der Dienst startet gerade neu: die Frist entscheidet
            if stand == kopplung.STAND_VERBRAUCHT:
                return "Verbunden. Der Link ist damit verbraucht."
            if stand != kopplung.STAND_OFFEN:
                return "Der Link gilt nicht mehr. Für einen neuen ruf den Befehl noch einmal auf."
            time.sleep(1)
    except BaseException:
        nimm_zurueck()
        raise
    finally:
        try:
            _nimm_blatt_weg(schirm)
        except KeyboardInterrupt:                      # das Signal fiel genau in das Wegnehmen
            _nimm_blatt_weg(schirm)
            raise


def _nimm_blatt_weg(schirm) -> None:
    schirm.write("\x1b[?1049l")
    schirm.flush()


#: So lange wartet das abgebrochene Koppeln höchstens auf den Dienst.
RUECKNAHME_S = 0.7


def _nimm_link_zurueck(datei, anschluss: int, antwort: dict) -> str:
    """Den Schlüssel am Dienst sofort ungültig machen und sagen, was daraus wurde (A1638).

    Gefragt wird nebenher: Auch ein Dienst, der hängt, hält das Ende nicht auf. Eine ältere Fassung liest
    nur ``stand`` und meldet «offen»; dann steht hier, dass der Link noch gilt.
    """
    stand = []

    def frage():
        with contextlib.suppress(FlaechenError):
            stand.append(_frage_kopplung(datei, anschluss, {"stand": antwort["schluessel"],
                                                            "zurueck": True})[1].get("stand"))

    faden = threading.Thread(target=frage, daemon=True)
    faden.start()
    faden.join(RUECKNAHME_S)
    if stand == [kopplung.STAND_ABGELAUFEN]:
        return "Abgebrochen. Der Link gilt nicht mehr."
    if stand == [kopplung.STAND_VERBRAUCHT]:
        return "Der Link war schon verbraucht: Ein Gerät hat sich damit verbunden."
    return (f"Abgebrochen. {NAME} hat nicht bestätigt, dass der Link ungültig ist. Er läuft spätestens nach "
            f"{_dauer(kopplung.FRIST_SCHLUESSEL_S)} ab. Ein neuer Aufruf macht ihn sofort ungültig.")


def _koppeln_am_heim_pc(datei, anschluss: int, ende: _Ende | None) -> int:
    """``--koppel-link``: den Link zeigen. Bei Strg+C, SIGTERM und einem geschlossenen Fenster gilt er danach
    nicht mehr (A1638).

    **Strg+\\ und SIGKILL beenden hart:** Niemand räumt auf, das Bild bleibt stehen, und der Link gilt bis zu
    seiner Frist. **Strg+S** hält nur die Ausgabe an, siehe :func:`_zeige_koppelbild`.
    """
    antwort, zurueck = {}, []

    def nimm_zurueck() -> None:
        zurueck.append(_nimm_link_zurueck(datei, anschluss, antwort))

    try:
        if ende is not None:
            ende.bereit()                              # ab hier wirkt Strg+C sofort (A1386)
        antwort = hole_koppel_link(datei, anschluss)
        print(_zeige_koppel_link(datei, anschluss, antwort, nimm_zurueck), flush=True)
    except FlaechenError as fehler:
        print(str(fehler))
        return 2
    except BaseException as grund:
        if antwort and not zurueck:
            nimm_zurueck()
        satz = zurueck[-1] if zurueck else "Abgebrochen."      # ohne Antwort hat niemand einen Link gesehen
        try:
            print(satz, flush=True)
        except OSError:                                # das Fenster ist zu
            sys.stdout = open(os.devnull, "w", encoding="utf-8")
        if not isinstance(grund, (KeyboardInterrupt, OSError)):
            raise
    return 0


def _zeige_koppel_link(datei, anschluss: int, antwort: dict, nimm_zurueck) -> str:
    """Der Link als Bild, bis er gebraucht oder abgelaufen ist, oder zum Abschreiben. Zurück kommt der Schluss."""
    dauer = _dauer(kopplung.FRIST_SCHLUESSEL_S)
    if not antwort.get("link"):
        return (f"{SATZ_OHNE_ADRESSE}\n"
                f"Bis dahin: Öffne am neuen Gerät die Adresse, unter der es {NAME} erreicht, und häng das an:\n"
                f"    {antwort['pfad']}\n"
                f"Der Link gilt {dauer} und für ein Gerät.")
    try:
        os.get_terminal_size(sys.stdout.fileno())
    except (OSError, ValueError):
        return (f"Kopier diesen Link auf das neue Gerät:\n    {antwort['link']}\n{_heim_pc(antwort)}\n"
                f"Er gilt {dauer} und für ein Gerät.")
    return _zeige_koppelbild(antwort, lambda: _frage_kopplung(
        datei, anschluss, {"stand": antwort["schluessel"]})[1].get("stand"), sys.stdout, nimm_zurueck)


def _vergleichbar(wort: str) -> bytes:
    """Zeichen ausserhalb von ASCII nimmt ``compare_digest`` nur als Bytes. Ein «ö» gibt es als ein Zeichen und als
    Buchstabe mit Punkten, je nach Tastatur und Datei; beide sind dasselbe Kennwort (A1747)."""
    return unicodedata.normalize("NFC", wort).encode("utf-8", "surrogatepass")


#: So viele Zeichen «Benutzer:Kennwort» werden mindestens verglichen, damit die Grenze über ein übliches Kennwort nichts
#: verrät. Nur ein längeres eigenes hebt sie an.
ANMELDUNG_HOECHSTENS = 256


def _anmeldung_zu_lang(angabe: str, kennwort: str) -> bool:
    """Ob ``angabe`` länger ist als jede Schreibweise der richtigen (A1747). Vereinheitlichen kostet je nach
    Python-Fassung im Quadrat der Länge, und schicken darf hier jeder. Ganz zerlegt (NFD) ist die Schreibweise mit den
    meisten Zeichen: Was darüber liegt, kann nicht stimmen, und kein gesetztes Kennwort fällt weg."""
    richtig = f"{BENUTZER}:{kennwort}"
    return len(angabe) > max(ANMELDUNG_HOECHSTENS, len(unicodedata.normalize("NFD", richtig)))


def pruefe_anmeldung(kopfzeile, kennwort: str | None) -> bool:
    """Darf diese Anfrage herein?

    Args:
        kopfzeile: Der ``Authorization``-Kopf der Anfrage, oder ``None``.
        kennwort: Das erwartete Kennwort. ``None`` heisst **keine Anmeldung verlangt** —
            das ist der Zustand auf ``127.0.0.1``, wo ohnehin nur diese Maschine
            herankommt.

    **Verglichen wird mit** ``hmac.compare_digest`` **und nicht mit** ``==``. Ein
    gewöhnlicher Vergleich bricht beim ersten falschen Zeichen ab und braucht dadurch
    messbar unterschiedlich lange — daraus lässt sich ein Kennwort Zeichen für Zeichen
    erraten, ohne es je ganz zu kennen. *Ein Vergleich, dessen Dauer vom Inhalt abhängt,
    verrät den Inhalt.*

    **Was diese Anmeldung NICHT leistet, und es steht hier, damit es niemand für geleistet
    hält:** Sie läuft über gewöhnliches HTTP. Kennwort und Bilder gehen **unverschlüsselt**
    durch das Netz; wer im selben WLAN mitliest, liest mit. Sie hält Geräte fern, die
    zufällig im selben Netz sind — nicht jemanden, der dort mithört.
    """
    if kennwort is None:
        return True
    if not str(kennwort).strip():
        # NICHT «dann eben keine Anmeldung». Ein leeres Kennwort als «keines» zu lesen
        # macht aus einem Tippfehler eine offene Tuer — und zwar lautlos.
        #
        #     *Die gefaehrlichste Abkuerzung ist die, die aus einem Fehler einen
        #     zulaessigen Zustand macht.*
        #
        # `baue_server` faengt den Fall heute schon. Er steht hier trotzdem, weil diese
        # Funktion auch allein gerufen werden kann — und ein Riegel, der nur an einer von
        # zwei Tueren haengt, bewacht die andere nicht.
        raise FlaechenError(
            "Ein leeres Kennwort ist kein Kennwort. Entweder keines verlangen (None) "
            "oder eines setzen — beides zugleich gibt es nicht.")
    if not kopfzeile or not kopfzeile.startswith("Basic "):
        return False
    try:
        roh = base64.b64decode(kopfzeile[6:], validate=True)
    except (ValueError, binascii.Error):
        return False
    try:
        roh = roh.decode("utf-8")
    except UnicodeDecodeError:                         # verlangt ist UTF-8, manche Browser schicken Latin-1
        roh = roh.decode("latin-1")
    if _anmeldung_zu_lang(roh, kennwort):              # dieselbe Absage wie bei einem falschen
        return False
    name, _, gegeben = roh.partition(":")
    # BEIDE VERGLEICHE LAUFEN IMMER. Ein `and` waere hier eine Abkuerzung, die bei
    # falschem Namen frueher zurueckkaeme — und damit wieder eine Dauer, die etwas verraet.
    stimmt_name = hmac.compare_digest(_vergleichbar(name), _vergleichbar(BENUTZER))
    stimmt_wort = hmac.compare_digest(_vergleichbar(gegeben), _vergleichbar(kennwort))
    return stimmt_name and stimmt_wort


#: So heisst im Ergebnis ein Lauf oder eine Reihe, die jemand angehalten hat (A1362).
STAND_ANGEHALTEN = "angehalten"


class Laufstand:
    """Was ein laufender Auftrag von sich preisgibt — **und was er ausdrücklich nicht weiss.**

    **Der Anlass:** Ein Lauf über die Kette dauert Minuten und meldete bis zum 21.09.2026
    gar nichts, bis er fertig war. Die Seite stand still.

        *Ein Fortschritt, den niemand sieht, sieht aus wie ein Absturz.*

    **Die Auflage, um die es dabei geht, ist aber eine andere**, und sie ist die
    eigentliche Arbeit an dieser Klasse: Es gibt in diesem Projekt **zwei** Sorten von
    Lebenszeichen, und sie dürfen nie gleich aussehen.

    ``belegt``
        Gezählte Diffusionsschritte. Es steht fest, wie viele es insgesamt sind, und jeder
        einzelne wurde wirklich gerechnet. Hier ist ein Anteil ehrlich.

    ``unbelegt``
        Ein Knoten läuft — mehr ist nicht bekannt. Ein Blender-Lauf meldet ein
        *Lebens*zeichen und keinen Fortschritt; wie weit er ist, weiss niemand.

    **Darum gibt es hier keinen Prozentsatz über den ganzen Lauf.** Er müsste die Dauer
    der Knoten gegeneinander gewichten, und die ist nicht bekannt — eine Zahl, die
    aussähe wie eine Messung und geraten wäre. *Ein erfundener Balken ist dasselbe wie
    ein grünes Abzeichen an einem ungeprüften Bild.*
    """

    def __init__(self):
        self.sperre = threading.Lock()
        self.laeuft = False
        self.ordner = None
        self.ort = None
        self.begonnen = None
        self.knoten = None
        self.knotenart = None
        self.nummer = None
        self.von = None
        self.knoten_begonnen = None
        self.schritt = None
        self.schritte_gesamt = None
        self.fertige = []
        self.ergebnis = None
        self.fehler = None
        # ABGEBROCHEN WIRD ZWISCHEN ZWEI KNOTEN (Entscheid 31). Das Feld sagt nur, dass es
        # VERLANGT ist; ob es gewirkt hat, steht nach dem Lauf in `ergebnis.abgebrochen`.
        # Kam der Wunsch nach dem letzten Knoten, lief der Lauf regulaer zu Ende — und das
        # darf nicht aussehen wie ein Abbruch.
        self.abbruch = False
        # JEDER LAUF HAT SEINE KENNUNG (A0838, Befund V6). Ein Abbruch nennt sie, und nur
        # der Lauf mit dieser Kennung haelt an: Endete Lauf A und begann B, traf ein
        # verspaeteter Druck auf «Lauf abbrechen» sonst B — einen Lauf, den niemand sah.
        self.kennung = None
        #: Bei einer Variantenreihe: ``{nummer, von, gruppe}`` der laufenden Variante.
        self.variante = None
        #: Was bestellt ist: ``{art, entwurf, varianten, skizzen}`` — zur Anzeige.
        self.bestellung = None

    # ------------------------------------------------------------------ schreiben
    def beginne(self, ordner, schritte_gesamt=None, bestellung=None) -> None:
        with self.sperre:
            self._setze_beginn(ordner, schritte_gesamt, bestellung)

    def _setze_beginn(self, ordner, schritte_gesamt, bestellung) -> None:
        """Nur unter ``self.sperre`` zu rufen."""
        sperre = self.sperre
        self.__init__()
        # DIESELBE SPERRE BEHALTEN. `__init__` legte eine neue an — und wer die alte
        # gerade haelt (dieser Aufruf), gaebe danach eine Sperre frei, die niemand mehr
        # benutzt.
        self.sperre = sperre
        self.laeuft = True
        # GESCHRIEBEN WIE IN `sicht` (A1291): Die Seite vergleicht beide, um zu wissen, ob der
        # Lauf zur offenen Mappe gehoert. «haus/» und «haus» sind dieselbe.
        self.ordner = str(Path(ordner))
        self.ort = _mappe_kennung(ordner)
        self.kennung = secrets.token_hex(8)
        self.begonnen = time.time()
        self.schritte_gesamt = schritte_gesamt
        self.bestellung = dict(bestellung) if bestellung else None

    def beginne_wenn_frei(self, ordner, schritte_gesamt=None, bestellung=None) -> bool:
        """:meth:`beginne`, **nur wenn gerade nichts läuft** — Prüfen und Beginnen in einem
        Griff unter der Sperre. ``False``: Es lief schon einer, und nichts wurde geändert.

        **Der Anlass** (Durchsicht 01.10.2026): Die Startwege fragten ``sicht()["laeuft"]``
        und riefen danach ``beginne`` — zwei Griffe. Seit der Server Anfragen nebeneinander
        bedient, laege zwischen beiden Platz für einen zweiten Start; die Reihe des Servers
        (``Flaeche.reihe``) schliesst ihn heute aus, und diese Methode schliesst ihn auch
        dann aus, wenn einmal ein Weg ausserhalb der Reihe startet.
        """
        with self.sperre:
            if self.laeuft:
                return False
            self._setze_beginn(ordner, schritte_gesamt, bestellung)
            return True

    def verlange_abbruch(self) -> bool:
        """Den Abbruch verlangen. ``False``, wenn gar nichts läuft."""
        with self.sperre:
            if not self.laeuft:
                return False
            self.abbruch = True
            return True

    def verlange_abbruch_fuer(self, kennung, mappe=None):
        """Den Abbruch verlangen, **nur für den Lauf mit dieser Kennung** (A0838).

        Rückgabe ``(wirkt, jetzt)``: ``wirkt`` ist ``None``, wenn nichts läuft, ``False``,
        wenn ein anderer Lauf rechnet oder die bestätigte Mappe nicht seine ist (dann bleibt
        er unberührt), sonst ``True``. ``jetzt`` nennt Kennung und Mappe des laufenden
        Laufs. Prüfen und Setzen in einem Griff unter der Sperre: Dazwischen darf kein
        neuer Lauf beginnen.
        """
        with self.sperre:
            if not self.laeuft:
                return None, None
            jetzt = {"lauf": self.kennung, "mappe": self._mappenname()}
            if kennung != self.kennung or (mappe is not None and mappe != jetzt["mappe"]):
                return False, jetzt
            self.abbruch = True
            return True, jetzt

    def _mappenname(self):
        """Nur der Name der Mappe, **kein Plattenpfad** (Regel 3). Unter der Sperre."""
        return Path(self.ordner).name if self.ordner else None

    def abbruch_verlangt(self) -> bool:
        """Die Frage, die die Kette vor jedem Knoten stellt (``abbrechen`` in
        :func:`aiimaging.arbeitsgang.rechne`)."""
        with self.sperre:
            return self.abbruch

    def melde(self, ereignis: dict) -> None:
        """Ein Ereignis aus der Kette. Wird aus dem Rechenfaden gerufen."""
        with self.sperre:
            art = ereignis.get("art")
            if art == "knoten_beginnt":
                self.knoten = ereignis.get("knoten")
                self.knotenart = ereignis.get("knotenart")
                self.nummer = ereignis.get("nummer")
                self.von = ereignis.get("von")
                self.knoten_begonnen = time.time()
                self.schritt = None
            elif art == "knoten_fertig":
                self.fertige.append({
                    "knoten": ereignis.get("knoten"),
                    "knotenart": ereignis.get("knotenart"),
                    # AUCH «abgebrochen» (Entscheid 31): ein Knoten, der wegen des Abbruchs
                    # nicht mehr begann. Er meldet sich fertig, ohne je begonnen zu haben.
                    "status": ereignis.get("status"),
                    "aus_cache": ereignis.get("aus_cache"),
                    "dauer_s": ereignis.get("dauer_s"),
                    "variante": (self.variante or {}).get("nummer"),
                    # WAS ZUM STANDPUNKT ZU SAGEN IST (A1588), bevor das Bildmodell rechnet.
                    **{n: ereignis[n] for n in ("hinweis", "zu_klein", "naeher") if n in ereignis},
                })
                self.schritt = None
            elif art == "schritt":
                self.schritt = ereignis.get("schritt")
            elif art == "variante_beginnt":
                # EINE NEUE VARIANTE: Die Knotennummern beginnen wieder bei eins, und der
                # Schrittzaehler auch. Ohne dieses Feld saehe die zweite Variante aus wie
                # ein Lauf, der rueckwaerts geht.
                self.variante = {"nummer": ereignis.get("nummer"),
                                 "von": ereignis.get("von"),
                                 "gruppe": ereignis.get("gruppe")}
                self.knoten = None
                self.knotenart = None
                self.nummer = None
                self.von = None
                self.schritt = None

    def beende(self, ergebnis=None, fehler=None) -> None:
        with self.sperre:
            self.laeuft = False
            self.ergebnis = ergebnis
            self.fehler = fehler
            self.knoten = None
            self.schritt = None

    # ---------------------------------------------------------------------- lesen
    def sicht(self) -> dict:
        """Was die Seite anzeigt — **mit der Herkunft jeder Angabe.**"""
        with self.sperre:
            jetzt = time.time()
            belegt = self.schritt is not None and bool(self.schritte_gesamt)
            return {
                "laeuft": self.laeuft,
                "ordner": self.ordner,
                "mappe_kennung": self.ort,
                # WELCHER LAUF (A0838): Die Seite schickt beides beim Abbruch zurück.
                "lauf": self.kennung,
                "mappe": self._mappenname(),
                "seit_s": round(jetzt - self.begonnen, 1) if self.begonnen else None,
                "knoten": self.knoten,
                "knotenart": self.knotenart,
                "nummer": self.nummer,
                "von": self.von,
                "knoten_seit_s": (round(jetzt - self.knoten_begonnen, 1)
                                  if self.knoten_begonnen and self.laeuft else None),
                "schritt": self.schritt,
                "schritte_gesamt": self.schritte_gesamt,
                # DIE HERKUNFT DES LEBENSZEICHENS, und sie steht als eigenes Feld da.
                # Eine Anzeige, die «laeuft» und «ist bei Schritt 5 von 8» gleich
                # darstellt, behauptet Fortschritt, wo nur Leben ist.
                "art_des_zeichens": "belegt" if belegt else "unbelegt",
                "fertige": list(self.fertige),
                "ergebnis": self.ergebnis,
                "fehler": self.fehler,
                "abbruch_verlangt": self.abbruch,
                "variante": dict(self.variante) if self.variante else None,
                "bestellung": dict(self.bestellung) if self.bestellung else None,
            }


#: Der eine Laufstand dieser Fläche. Es gibt **einen** Lauf zur Zeit, und das ist eine
#: Entscheidung: Zwei gleichzeitige Läufe auf derselben Mappe schrieben beide in dieselbe
#: Projektdatei, und der zweite überschriebe die Bilder des ersten.
LAUFSTAND = Laufstand()


class FlaechenError(Exception):
    """Eine Anfrage, die diese Fläche nicht beantwortet — mit einem Satz für einen Menschen."""


class BildnameUnlesbar(FlaechenError):
    """Der Name selbst taugt nicht: Er ist beschädigt oder zeigt aus der Mappe heraus (A1484)."""


class BildAusserhalb(BildnameUnlesbar):
    """Der Name ist heil, aber eine Verknüpfung in der Mappe führt aus ihr hinaus (A1541)."""


#: So lehnt das Dateisystem einen Namen ab. Jeder andere Fehler, etwa eine Freigabe, die nicht
#: antwortet, sagt nichts über den Namen.
_NAME_ABGELEHNT = (errno.ENAMETOOLONG, errno.EINVAL, errno.EILSEQ, errno.ELOOP)


def _liegt_am_namen(fehler: Exception) -> bool:
    return not isinstance(fehler, OSError) or fehler.errno in _NAME_ABGELEHNT


def bildpfad(ordner, name: str) -> Path:
    """Den Pfad zu einem Bild **innerhalb** des Projektordners — oder eine Absage.

    **Warum diese Funktion so viel Text hat für drei Zeilen Arbeit.** Von dem Augenblick
    an, in dem diese Fläche Dateien ausliefert, entscheidet sie darüber, was von der
    Platte dieses Rechners in einen Browser geht. Sie hört zwar nur auf ``127.0.0.1`` —
    aber *eine zweite Sperre, die nur dann nötig wird, wenn die erste fällt, ist genau die
    Sperre, die man baut, solange nichts passiert ist.*

    Vier Absagen, und jede fängt etwas anderes:

    **1 · Kein absoluter Pfad.** ``/etc/passwd`` als Name wäre sonst ein gültiger Name.
    ``Path.joinpath`` ersetzt bei einem absoluten Teil den ganzen bisherigen Pfad —
    aus ``ordner / "/etc/passwd"`` wird ``/etc/passwd``, ohne dass irgendetwas auffällt.

    **2 · Kein Aufstieg.** ``..`` in irgendeinem Teil führt aus dem Ordner heraus.

    **3 · Danach trotzdem noch einmal nachsehen, wohin es wirklich zeigt.** Die ersten
    beiden Prüfungen lesen den *Namen*; ein Verweis (Symlink) im Ordner kann trotzdem
    irgendwohin zeigen. :func:`aiimaging.projekt.ziel_in_der_mappe` folgt ihm Schritt für
    Schritt und hört an der Grenze der Mappe auf: Draussen wird nicht nachgesehen (A1541).
    *Ein Name sagt, wie etwas heisst, nicht wo es liegt.*

    .. important::
       **Die dritte ist die tragende, und die ersten beiden fangen nichts, was sie
       durchliesse.** Das ist gemessen und nicht vermutet: Eine Mutationsprobe am
       21.09.2026 hat Prüfung 1 und 2 ausgeschaltet — **alle Proben blieben grün**, weil
       die dritte sowohl den absoluten Pfad als auch den Aufstieg aus dem Ordner
       herausfallen lässt.

       Sie bleiben trotzdem stehen, und zwar aus **einem** Grund: für die **Meldung**.
       Wer ``/etc/passwd`` eingibt, bekommt «zeigt aus dem Projektordner heraus» statt
       eines Satzes über Verweise, die hier keine Rolle spielen.

       *Ein Wächter, der nichts fängt, was der nächste nicht auch fängt, ist kein zweiter
       Wächter. Hier ist er eine bessere Auskunft — und das steht dran, damit ihn niemand
       für Sicherheit hält, die er nicht leistet.*

    **4 · Nur die Endungen aus** :data:`BILDTYPEN`. Die Projektdatei liegt im selben
    Ordner, und sie ist kein Bild.

    Raises:
        FlaechenError: mit dem Satz, der dem Benutzer gesagt wird.
    """
    roh = Path(name)

    if roh.is_absolute() or ".." in roh.parts:
        raise BildnameUnlesbar(
            f"{name!r} zeigt aus dem Projektordner heraus. Diese Fläche liefert nur, was "
            f"im Projekt selbst liegt.")

    # NULLZEICHEN, HALBES ZEICHEN, 300 ZEICHEN: Solche Namen nimmt das Dateisystem gar nicht erst
    # an. Das ist ein kaputter Name und kein kaputter Dienst (A1484).
    kein_name = f"{str(name)[:60]!r} ist kein Name, den es als Datei geben kann."
    if any("\ud800" <= z <= "\udfff" for z in str(name)):
        raise BildnameUnlesbar(kein_name)            # Linux naehme es an, aber keine Antwort kann es nennen
    fehlt = (f"{name!r} steht in der Mappe, die Datei gibt es nicht (mehr). Das Projekt "
             f"nennt sie weiter — gelöscht wird hier nichts hinter dem Rücken.")
    # Vor der Endung, denn einem abgeschnittenen überlangen Namen fehlt sie.
    try:
        ziel = projekt.ziel_in_der_mappe(Path(ordner), str(name))
        da = ziel is not None and stat.S_ISREG(ziel.lstat().st_mode)
    except (ValueError, OSError, RuntimeError) as fehler:
        if _liegt_am_namen(fehler):
            raise BildnameUnlesbar(kein_name) from None
        ziel, da = roh, False
    if ziel is None:
        raise BildAusserhalb(
            f"{name!r} liegt nicht in der Mappe. (Eine Verknüpfung darin zeigt hinaus. Draussen "
            f"wird nicht nachgesehen.)")

    if ziel.suffix.lower() not in BILDTYPEN:
        raise FlaechenError(
            f"{ziel.suffix or 'ohne Endung'} wird nicht als Bild ausgeliefert. "
            f"Erlaubt sind: {', '.join(sorted(BILDTYPEN))}.")

    if not da:
        raise FlaechenError(fehlt)

    return ziel


def _zeigbar(name) -> str:
    """Ein beschädigter Name, wie ihn jede Seite anzeigen kann: ohne Steuerzeichen, gekürzt.

    Der Name ist auch die Kennung, unter der die Seite das Bild benennt. Was sich zeigen lässt, bleibt
    darum, wie es ist, auch ein langer ganzer Pfad.
    """
    text = "".join("\ufffd" if unicodedata.category(z) in ("Cc", "Cs", "Zl", "Zp") else z for z in str(name))
    if text == str(name) and len(text) <= 1024 and all(len(t) <= 255 for t in re.split(r"[/\\]", text)):
        return text
    return text if len(text) <= 80 else text[:79] + "…"


#: So viele Abschnitte liest die Suche nach den Massen höchstens. Eine echte Datei hat vor den
#: Bilddaten wenige Dutzend; eine kaputte mit Millionen leerer hielte sonst das Öffnen auf.
KOPF_ABSCHNITTE = 10_000


def _exif_gedreht(tiff: bytes) -> bool:
    """Ob der Drehvermerk Breite und Höhe tauscht. Ein kaputter Vermerk gilt nicht."""
    reihe = {b"II": "<", b"MM": ">"}.get(tiff[:2])
    if reihe is None:
        return False
    try:
        ort = struct.unpack_from(reihe + "I", tiff, 4)[0]
        for k in range(struct.unpack_from(reihe + "H", tiff, ort)[0]):
            marke, wert = struct.unpack_from(reihe + "H6xH", tiff, ort + 2 + 12 * k)
            if marke == 0x0112:
                return 5 <= wert <= 8
    except struct.error:
        pass
    return False


def _jpeg_masse(datei) -> tuple[int, int] | None:
    """Breite und Höhe eines JPEG, so gedreht, wie der Browser es zeigt (EXIF)."""
    gedreht = False
    datei.seek(2)
    for _ in range(KOPF_ABSCHNITTE):
        if datei.read(1) != b"\xff":
            return None
        art = datei.read(1)
        if art == b"\xff":                                # Füllbyte vor der Marke
            datei.seek(-1, os.SEEK_CUR)
            continue
        laenge = int.from_bytes(datei.read(2), "big") - 2
        if laenge < 0 or art == b"\xda":                  # keine Länge, oder schon die Bilddaten
            return None
        ende = datei.tell() + laenge
        if b"\xc0" <= art <= b"\xcf" and art not in (b"\xc4", b"\xc8", b"\xcc"):
            hoehe, breite = struct.unpack(">xHH", datei.read(5))
            return (hoehe, breite) if gedreht else (breite, hoehe)
        if art == b"\xe1" and laenge > 6 and datei.read(6) == b"Exif\0\0":
            gedreht = _exif_gedreht(datei.read(laenge - 6))
        datei.seek(ende)
    return None


def _png_masse(datei) -> tuple[int, int] | None:
    """Breite und Höhe eines PNG, so gedreht, wie der Browser es zeigt (``eXIf``)."""
    datei.seek(16)
    masse = struct.unpack(">II", datei.read(8))
    datei.seek(33)
    for _ in range(KOPF_ABSCHNITTE):
        kopf = datei.read(8)
        laenge = int.from_bytes(kopf[:4], "big")
        if len(kopf) < 8 or kopf[4:] == b"IDAT":
            break
        if kopf[4:] == b"eXIf":
            return masse[::-1] if _exif_gedreht(datei.read(min(laenge, 2**16))) else masse
        datei.seek(laenge + 4, os.SEEK_CUR)
    return masse


def bildmasse(pfad) -> tuple[int, int] | None:
    """``(breite, hoehe)`` aus dem Kopf einer Bilddatei, oder ``None``, wenn er sie nicht hergibt.

    Die Seite hält damit den Platz eines Bildes frei, bevor es geladen ist (A1432). Erkannt wird
    am Inhalt, nicht an der Endung, wie in :func:`aiimaging.bericht_pdf.bild_mangel`.
    """
    try:
        with open(pfad, "rb") as datei:
            kopf = datei.read(30)
            if kopf[:8] == b"\x89PNG\r\n\x1a\n":
                masse = _png_masse(datei)
            elif kopf[:2] == b"\xff\xd8":
                masse = _jpeg_masse(datei)
            elif kopf[8:16] == b"WEBPVP8 ":
                masse = tuple(z & 0x3FFF for z in struct.unpack_from("<HH", kopf, 26))
            elif kopf[8:16] == b"WEBPVP8L":
                z = struct.unpack_from("<I", kopf, 21)[0]
                masse = (z & 0x3FFF) + 1, (z >> 14 & 0x3FFF) + 1
            elif kopf[8:16] == b"WEBPVP8X" and len(kopf) == 30:
                masse = tuple(int.from_bytes(kopf[i:i + 3], "little") + 1 for i in (24, 27))
            else:
                masse = None
    except Exception:                                     # noqa: BLE001
        # GLEICH WAS: Es geht nur um den freien Platz. Ein beschädigtes Bild darf nie die ganze
        # Mappe am Öffnen hindern (Gegenlesung A1432, H1).
        return None
    return masse if masse and all(masse) else None


def _masse_der_bilder(ordner, eintraege) -> dict:
    """Je Bild der Mappe ``[breite, hoehe]``; was fehlt oder sie nicht hergibt, steht nicht da."""
    masse = {}
    for eintrag in eintraege:
        if not eintrag.get("bild"):
            continue
        name = str(eintrag["bild"])
        try:
            gelesen = bildmasse(bildpfad(ordner, name))
        except FlaechenError:
            continue
        if gelesen:
            masse[name] = list(gelesen)
    return masse



# ======================================================================================
# Was die Fläche zu sehen bekommt — und es kommt vollständig aus der Bibliothek
# ======================================================================================

def _knotenbaum(graph) -> list[dict]:
    """Der Knotenbaum in der Reihenfolge, in der gerechnet wird.

    **Die Reihenfolge kommt aus dem Graphen selbst** (``topologische_reihenfolge``) und
    nicht aus einer Sortierung hier. Eine eigene Reihenfolge wäre eine zweite Wahrheit
    darüber, was wann gerechnet wird — und sie sähe genauso plausibel aus.
    """
    return [{"id": kid,
             "art": graph.knoten[kid].art,
             "eingaenge": list(graph.knoten[kid].eingaenge),
             # Die Parameter werden GEZEIGT und nicht gedeutet. Was davon eine Einstellung
             # ist und was eine Ableitung, weiss die Bibliothek; hier steht es, wie es ist.
             "params": {k: v for k, v in sorted(graph.knoten[kid].params.items())}}
            for kid in graph.topologische_reihenfolge()]


#: Was der Aufrufer **nicht** einstellt, weil das Projekt es selbst weiss.
#:
#: Sie kommen aus dem Import und stehen in der Mappe. Sie hier anzubieten hiesse, zwei
#: Quellen für dieselbe Angabe zu haben — und die falsche gewänne genau dann, wenn
#: jemand sie einmal angefasst und danach vergessen hat.
#:
#: **Der Splat (Entscheid 76, 08.10.2026) steht vorerst auch hier** — nicht, weil das
#: Projekt ihn wüsste, sondern weil sein Bedienfeld noch nicht gezeichnet ist (CLAUDE.md:
#: erst zeichnen, dann bauen). Ein rohes Textfeld für einen Pfad schriebe ihn absolut in
#: die Mappe (Regel 3), und eine Lage aus sechzehn Zahlen tippt niemand von Hand. Gesetzt
#: wird er heute in den Einstellungen der Mappe (``arbeitsgang.lege_an``) oder im Aufruf.
#:
#: **``nutze_beauty`` steht seit A0051b hier** (Owner-Entscheid 31.10.2026 «Immer vom Render»): Jedes
#: KI-Bild startet vom Beauty-Render; ``False`` weist die Kette ab. Ein Schalter, dessen einzige
#: andere Stellung gesperrt ist, ist kein Bedienfeld. **Seit A0051c ebenso ``beauty``** (der
#: Beauty-Pass in Blender): ohne ihn gibt es kein Grundbild, ``False`` weist die Kette ab.
NICHT_EINSTELLBAR = ("ifc_path", "glb_path", "bbox", "kontext_ply", "kontext_matrix",
                     "nutze_beauty", "beauty")


def _angeboten(name: str, einstellungen: dict) -> bool:
    """Ob die Flaeche ein Feld der Kette anbietet.

    Die Messschalter (:data:`aiimaging.kette.MESSSCHALTER`) erschienen am 23.09.2026 von
    selbst als gewoehnliche Felder, weil diese Datei die Felder aus der Kette liest. Sie
    sind fuer Messungen, nicht fuer den Alltag — **aber ein gesetzter Schalter bleibt
    sichtbar.** Eine Mappe, die anders rechnet, als ihre Anzeige sagt, waere schlimmer
    als ein Feld zu viel.
    """
    if name in NICHT_EINSTELLBAR:
        return False
    return name not in kette.MESSSCHALTER or name in einstellungen


def _probewert(vorgabe, annotation=""):
    """Ein Wert, mit dem sich ausprobieren lässt, wo ein Feld landet.

    Er wird nie gespeichert und nie gerechnet — er dient einem Bau, der sofort verworfen
    wird. Der Typ folgt der Vorgabe; ist sie ``None``, folgt er der **Annotation**, denn
    ``baue_kette`` rechnet manche Felder beim Bauen um (``float(hintergrund)``), und ein
    Text scheitert dort.
    """
    if isinstance(vorgabe, bool):
        return not vorgabe
    if isinstance(vorgabe, (int, float)):
        return vorgabe + 1
    if isinstance(vorgabe, str):
        return vorgabe + " " if vorgabe else "probe"
    if vorgabe is None:
        text = str(annotation)
        if "bool" in text:
            return True
        if "float" in text:
            return 0.5
        if "int" in text:
            return 2
    return "probe"


#: Ein Feld wirkt auf **einen** Knoten — dort steht seine Knoten-ID.
WIRKT_AUF_KNOTEN = "knoten"
#: Es entscheidet, **welche Knoten es gibt** (``qa`` schaltet die Prüfung ab).
WIRKT_AUF_BAU = "bau"
#: Die Probe hat **nichts** gesehen. *Weder ja noch nein* — die dritte Antwort, angewandt
#: auf die Frage, wo ein Bedienfeld hingehört.
WIRKT_UNBEKANNT = "unbekannt"


def _wo_landet(einstellungen: dict, graph, glb: str | None) -> dict[str, tuple]:
    """Welches Feld wirkt wo — **ausprobiert, am Wert erkannt, und ehrlich, wenn nicht.**

    Drei Anläufe waren nötig, und alle drei Fehlschläge sind dieselbe Familie:

    **1 · Den gebauten Graphen ablesen.** Zu schwach: Ein Feld, das noch nicht gesetzt
    ist, steht in keinem Knoten. **16 von 34** landeten im Sammelbecken, darunter der
    Sonnenstand — *und das Unbenutzte ist genau das, was jemand als Nächstes sucht.*

    **2 · Je Feld bauen und die Parameter-NAMEN vergleichen.** Besser (16 → 4), aber blind
    für jedes Feld, das im Knoten anders heisst: ``qa_schwelle`` landet dort als
    ``schwelle``.

    **3 · Die Werte vergleichen.** Findet auch die umbenannten — und deckte dabei zwei
    eigene Fehler auf, die bis dahin unter «kein Knoten» verschwunden waren:

    * ``up_axis`` wurde mit dem Probewert ``"Y "`` gebaut, und die Prüfung normalisiert ihn
      zu ``"Y"`` zurück. **Es änderte sich nichts**, und das Feld galt als wirkungslos.
      *Eine Probe, deren Wert unterwegs zurückverwandelt wird, misst nicht die Wirkung,
      sondern die Normalisierung.*
    * ``qa=False`` **entfernt den Prüfknoten**. Ein Vergleich, der nur die vorhandenen
      Knoten ansieht, bemerkt einen entfallenen nicht.

    Beides steht jetzt als eigene Antwort da (:data:`WIRKT_AUF_BAU`,
    :data:`WIRKT_UNBEKANNT`) statt in einem Sammelbecken, in dem drei verschiedene Gründe
    gleich aussahen.

    Returns:
        ``{name: (wohin, knoten_id_oder_None)}``.
    """
    if graph is None or not glb:
        return {}

    grund = kette.trenne_einstellungen(einstellungen)[0]
    grund.pop("ifc_path", None)

    def bild(g) -> dict[str, dict]:
        return {kid: dict(g.knoten[kid].params) for kid in g.knoten}

    vorher = bild(graph)
    wo: dict[str, tuple] = {}
    for name, p in inspect.signature(kette.baue_kette).parameters.items():
        if not _angeboten(name, einstellungen):
            continue
        vorgabe = None if p.default is inspect.Parameter.empty else p.default
        probe = dict(grund)
        probe[name] = _probewert(einstellungen.get(name, vorgabe), p.annotation)
        try:
            nachher = bild(kette.baue_kette(glb_path=glb, **probe))
        except Exception:
            # Ein Feld, dessen Probebau nicht durchgeht, bleibt unbekannt. Es zu raten
            # waere schlimmer als es offenzulassen.
            wo[name] = (WIRKT_UNBEKANNT, None)
            continue

        if set(nachher) != set(vorher):
            # ES GIBT DANACH ANDERE KNOTEN. Das Feld bestimmt die Form des Baums, nicht
            # den Inhalt eines Knotens — und das ist eine eigene Auskunft, keine fehlende.
            wo[name] = (WIRKT_AUF_BAU, None)
            continue

        geaendert = [kid for kid in nachher if nachher[kid] != vorher.get(kid)]
        if len(geaendert) == 1:
            wo[name] = (WIRKT_AUF_KNOTEN, geaendert[0])
        else:
            # KEINE ODER MEHRERE. Wirkt ein Feld auf mehrere Knoten, gehoert es an keinen
            # einzelnen — es unter einen zu schreiben hiesse, die anderen zu verschweigen.
            # Wirkt es auf keinen, hat diese Probe nichts gesehen, und genau das steht da.
            #
            # DER FALL «MEHRERE» IST HEUTE NICHT BELEGT, und das gehoert hierhin statt in
            # eine Zusage: In der jetzigen Kette aendert **kein einziges** Feld mehr als
            # einen Knoten. Die Mutationsprobe dazu faellt darum nicht — `len(...) == 1`
            # durch `if geaendert:` zu ersetzen aendert an keinem Ergebnis etwas.
            #
            #     *Ein Zweig ohne Fall ist kein bewachter Zweig. Er ist eine Vorkehrung,
            #     und sie hier als geprueft auszugeben waere dieselbe Sorte Beruhigung,
            #     gegen die an diesem Tag schon dreimal etwas stand.*
            #
            # Er bleibt trotzdem: Ein Feld, das zwei Knoten anfasst, ist jederzeit
            # baubar, und dann waere die Alternative, es willkuerlich einem zuzuschlagen.
            wo[name] = (WIRKT_AUF_BAU if geaendert else WIRKT_UNBEKANNT, None)
    return wo


def bedienfelder(einstellungen: dict, graph=None, glb: str | None = None) -> list[dict]:
    """Was sich einstellen lässt — **gelesen aus der Bibliothek, nicht hier aufgezählt.**

    Die Namen, die Vorgaben und die Zuordnung zu den Knoten kommen aus
    :func:`aiimaging.kette.baue_kette` und aus dem gebauten Graphen. Eine Liste an dieser
    Stelle wäre in dem Augenblick veraltet, in dem die Bibliothek etwas dazubekommt.

        *Genau so ist am 21.09.2026 die Lücke entstanden, in der elf Bestellungen über
        einen der beiden Wege nicht erreichbar waren.* Eine Oberfläche mit einer
        handgeschriebenen Feldliste macht denselben Fehler ein drittes Mal — und diesmal
        sähe ihn niemand, weil er nur fehlt und nichts kaputtmacht.

    Returns:
        Je Feld ``{name, vorgabe, wert, gesetzt, knoten}``. ``knoten`` ist die Knoten-ID,
        in deren Parametern der Name im **gebauten** Graphen auftaucht, oder ``None`` —
        *dann wirkt das Feld auf den Bau des Graphen und nicht auf einen einzelnen
        Knoten*, und die Fläche sagt das so.
    """
    wo = _wo_landet(einstellungen, graph, glb)

    felder = []
    for name, p in inspect.signature(kette.baue_kette).parameters.items():
        if not _angeboten(name, einstellungen):
            continue
        vorgabe = None if p.default is inspect.Parameter.empty else p.default
        felder.append({
            "name": name,
            "vorgabe": vorgabe if isinstance(vorgabe, (str, int, float, bool, type(None)))
                       else str(vorgabe),
            "wert": einstellungen.get(name),
            # GESETZT IST NICHT DASSELBE WIE «hat einen Wert». Ein Feld, das der Vorgabe
            # entspricht, aber ausdruecklich gesetzt wurde, bleibt gesetzt — sonst
            # verschwaende ein bewusster Entscheid beim naechsten Speichern.
            "gesetzt": name in einstellungen,
            "knoten": wo.get(name, (WIRKT_UNBEKANNT, None))[1],
            # DREI ANTWORTEN STATT EINES SAMMELBECKENS. «Kein Knoten» hiess bisher
            # dreierlei: es formt den Baum, es wirkt auf mehrere, oder wir wissen es
            # nicht. Sie sahen gleich aus, und das ist genau die Verwechslung, gegen die
            # dieses Projekt ueberall sonst anschreibt.
            "wirkt_auf": wo.get(name, (WIRKT_UNBEKANNT, None))[0],
        })
    return felder


def _fassung_des_bildes(p: dict, stelle: int) -> int:
    """Zu welcher Fassung des Modells das Bild an dieser Stelle gehört (A1339).

    Gelesen wie im Prüfbericht (:func:`aiimaging.bericht_pdf._fassung`), damit Seite und PDF
    dasselbe sagen. Eine Angabe kommt dazu: Wurde das Bild nach dem Wechsel noch einmal gerechnet,
    steht es weiter an seiner alten Stelle, gehört aber zum neuen Modell.
    """
    eintrag = p["bilder"][stelle]
    fassung = int(bericht_pdf._fassung(p, stelle, eintrag.get("herkunft") or {}).split()[-1])
    if (eintrag.get("herkunft") or {}).get("modell_fassung") is None:
        ersetzt = {v.get("fassung"): v.get("ersetzt") for v in (p.get("modell_fassungen") or [])
                   if isinstance(v, dict)}
        vermerkt = eintrag.get("zuletzt_vermerkt")
        while isinstance(vermerkt, str) and isinstance(ersetzt.get(fassung), str) \
                and vermerkt > ersetzt[fassung]:
            fassung += 1
    return fassung


def _fassung_fuer_die_flaeche(p: dict, stelle: int) -> dict:
    """Die Fassung des Bildes, und ob das heutige Modell dieselbe Datei ist: Dann gilt das Urteil
    weiter. Verglichen hat :func:`modellladen.lade`, hier steht nur sein Vermerk."""
    fassung = _fassung_des_bildes(p, stelle)
    gleich = {v.get("fassung") for v in (p.get("modell_fassungen") or [])
              if isinstance(v, dict) and v.get("gleicher_inhalt_wie_die_naechste") is True}
    return {"modell_fassung": fassung,
            "modell_gleich": all(f in gleich for f in range(fassung, projekt.modellfassung(p)))}


def _bild_fuer_die_flaeche(eintrag: dict, ordner=None, *, bilder_der_mappe=None) -> dict:
    """Ein Bildeintrag, wie ihn die Seite braucht — **samt seinem Vorbehalt.**

    Hier steht die einzige Stelle, an der diese Datei etwas *entscheidet*, und sie
    entscheidet nichts über die Sache, sondern über die **Anzeige**: welches der drei
    Zeichen ein Bild bekommt.

        Ein ungeprüftes Bild darf nie aussehen wie ein bestandenes — und auch nicht wie
        gar nichts.

    Der UI-Worker hat am 03.09.2026 genau das gemeldet: Die Bildkachel zeigte bei
    fehlender Prüfung **kein** Abzeichen. *Kein Abzeichen sieht aus wie kein Problem.*

    ``bilder_der_mappe`` sind die Einträge unter ``bilder`` derselben Mappe. Ohne sie
    (und ohne ``ordner``) bleibt ``vorher`` ``None`` — siehe :func:`_vorher`.
    """
    urteil = eintrag.get("geometrie_bestanden")
    basis = eintrag.get("basis") or None
    # Die Stufe (A1592), nur zu ihrem eigenen Urteil. `zeichen` behaelt seine Werte, damit aeltere
    # Apps es lesen; das Wort macht die Flaeche aus beidem.
    stufe = haustreue.stufe_von(eintrag)
    if stufe is not None and {haustreue.GUT: True, haustreue.UNSICHER: None,
                              haustreue.ANDERES_HAUS: False}[stufe] is not urteil:
        stufe = None

    # OB ES DIE DATEI UEBERHAUPT GIBT, und zwar als eigene Angabe.
    #
    # Seit die Flaeche Bilder ZEIGT, gibt es einen Zustand, den es vorher nicht gab: Die
    # Mappe nennt ein Bild, und die Datei ist weg — verschoben, geloescht, ein Ordner
    # umbenannt. In einer Liste aus Namen sah das aus wie jedes andere Bild.
    #
    #     *Ein Name ohne Datei sieht in einer Liste genauso aus wie einer mit.*
    #
    # `None` heisst hier UNBEKANNT und nicht «weg»: Ohne Ordner ist die Frage nicht
    # gestellt worden. Das ist dieselbe Dreiteilung wie ueberall sonst.
    vorhanden = lesbar = None
    geaendert = False
    name_kaputt = ausserhalb = False
    if ordner is not None and eintrag.get("bild"):
        try:
            datei = bildpfad(ordner, str(eintrag["bild"]))
            befund = bericht_pdf.bild_befund(eintrag, datei)
            vorhanden, lesbar = True, befund != "unlesbar"
            geaendert = befund == "geaendert" and (urteil is not None or stufe is not None)
        except BildnameUnlesbar as fehler:
            vorhanden, name_kaputt = False, True
            ausserhalb = isinstance(fehler, BildAusserhalb)
        except FlaechenError:
            vorhanden = False
    if name_kaputt:
        urteil, zeichen, satz = None, "nicht-gemessen", (
            SATZ_BILD_AUSSERHALB if ausserhalb else SATZ_BILDNAME_UNLESBAR)
    elif vorhanden is False:
        # OHNE BILD KEIN URTEIL (A1361): In der Mappe bleibt es stehen und gilt wieder, sobald
        # die Datei an ihrem Ort liegt. Kein neues Zeichen, damit aeltere Apps es lesen.
        urteil, zeichen, satz = None, "nicht-gemessen", SATZ_BILD_FEHLT
    elif lesbar is False and (urteil is not None or stufe is not None):    # leer oder beschaedigt (A1374), ebenso
        urteil, zeichen, satz = None, "nicht-gemessen", SATZ_BILD_NICHT_LESBAR
    elif geaendert:                  # heil, aber nicht die Datei, zu der das Urteil gehoert (A1369)
        urteil, zeichen, satz = None, "nicht-gemessen", SATZ_BILD_GEAENDERT
    elif urteil is True:
        zeichen, satz = "bestanden", "Grobprüfung bestanden."
        if stufe is not None:
            satz = haustreue.KOPF[haustreue.GUT]
    elif urteil is False:
        zeichen, satz = "durchgefallen", "Die Geometrieprüfung ist nicht bestanden."
        if stufe is not None:
            satz = (eintrag.get("herkunft") or {}).get("grund") or satz
    else:
        # NICHT BEURTEILBAR IST NICHT «NICHT GEMESSEN» (Entscheid 70, Blatt 16, 08.10.2026):
        # Unter 20 % Gebaeudeanteil hat die Pruefung gemessen, aber der Gesamtwert durfte
        # nicht urteilen. Erkannt an der Angabe der Pruefung am Bild
        # (`herkunft.messung.gesamtwert_anwendbar`), nicht am Satz — und nur bei `False`,
        # nie bei einem fehlenden Feld. Ein Entwurf hat keine Pruefung; er bleibt, was er ist.
        zeichen = ("nicht-beurteilbar"
                   if _gesamtwert_nicht_anwendbar(eintrag) and eintrag.get("entwurf") is not True
                   else "nicht-gemessen")
        # DER GRUND KOMMT AUS DEM EINTRAG, nicht aus einem Satz hier. Ein allgemeiner
        # Satz an dieser Stelle waere bequem und in der Haelfte der Faelle falsch.
        satz = (eintrag.get("herkunft") or {}).get("grund") or "NICHT GEMESSEN."
    # Der Score ist seit A1592 nur ein Teil des Urteils. Neben «anderes Haus» laese sich «0.83, Schwelle
    # 0.65» wie ein Widerspruch: Die Zahl steht nur da, wo sie dasselbe sagt. In der Mappe bleibt sie.
    zahl, grenze = (_zahl_oder_nichts(eintrag.get(f)) for f in ("score", "schwelle"))
    zahl_gilt = (urteil is True or urteil is False) and (
        stufe is None or zahl is None or grenze is None or (zahl >= grenze) is urteil)
    return {
        "bild": _zeigbar(eintrag["bild"]) if name_kaputt else eintrag.get("bild"),
        "schicht": eintrag.get("schicht"),
        "zeichen": zeichen,
        **({"stufe": stufe} if stufe is not None and vorhanden is not False and lesbar is not False
           and not geaendert and eintrag.get("entwurf") is not True else {}),
        "satz": satz,
        "erzeugt": eintrag.get("erzeugt"),
        # WANN ZULETZT VERMERKT (A0851 Runde 2, Mangel 2): ein Neuvermerk laesst den Eintrag an
        # seiner Stelle und setzt nur diese Zeit neu. Die Seite waehlt danach das juengste Bild;
        # ohne das Feld bliebe es starr die letzte Karte. `None`: aelterer Eintrag ohne das Feld.
        "zuletzt_vermerkt": eintrag.get("zuletzt_vermerkt"),
        "herkunft": eintrag.get("herkunft") or {},
        "vorhanden": vorhanden,
        **({"lesbar": False} if lesbar is False else {}),
        **({"geaendert": True} if geaendert else {}),
        **({"name_unlesbar": True} if name_kaputt else {}),
        # DAS GEERBTE URTEIL BLEIBT EIN EIGENES FELD (E20). Es in `zeichen` zu mischen
        # hiesse, ein Bild der zweiten Stufe als geprueft anzuzeigen — genau der Fehler,
        # gegen den dieses Projekt seit Wochen anschreibt.
        "basis": _basis_ohne_datei(basis, ordner, bilder_der_mappe),
        # DIE ZAHL ZUM ZEICHEN (Entscheid 16: «Farbe, Wort und Zahl»), aus der Pruefung,
        # die das Urteil gefaellt hat — gelesen, nicht gerechnet. `None` heisst nicht
        # gemessen, auch bei einem aelteren Eintrag, der die Felder nicht fuehrt; nie 0.
        #
        # UND NUR NEBEN EINEM URTEIL (Befund der Durchsicht D-KERN, 22.09.2026): Die
        # Bibliothek schreibt seither keine Zahl mehr ohne Urteil an ein Bild; eine Mappe
        # aus der Zeit davor kann sie aber tragen. Neben «nicht gemessen» laese sie sich
        # wie eine Messung.
        "score": zahl if zahl_gilt else None,
        "schwelle": grenze if zahl_gilt else None,
        # DER EIGENE NAME (Entscheid 19). `None`: benannt nach der Zeit, wie die Datei.
        "titel": eintrag.get("titel"),
        # ENTWURF — NICHT GEPRUEFT (Entscheid 30). Ein eigenes Feld und KEIN viertes
        # Zeichen: `zeichen` bleibt «nicht-gemessen», denn gemessen wurde nicht. Das blaue
        # Zeichen der App entsteht an diesem Feld, nicht an einem Satz, den sie deuten
        # muesste. Aeltere Eintraege fuehren es nicht — dann `None`, nicht «kein Entwurf».
        "entwurf": eintrag.get("entwurf") if isinstance(eintrag.get("entwurf"), bool)
                   else None,
        "variantengruppe": eintrag.get("variantengruppe") or None,
        # DAS VORHER ZUM VERGLEICH (Entscheid 17): das Bild, ueber das skizziert wurde.
        # Seit dem 23.09.2026; die App liest das Feld (`Mappenbild.vorher`).
        "vorher": _vorher(eintrag, ordner, bilder_der_mappe),
        # VON WO GERECHNET, WENN NIEMAND ES SAGTE (Entscheid 73, Blatt 16, 08.10.2026): die
        # Zeile der Bibliothek, oder `None` — dann steht unter dem Bild nichts. Ein eigenes
        # Feld, damit Seite und App nicht in der Herkunft suchen muessen.
        "standpunkt_vorgabe": _standpunkt_zeile(eintrag),
        # AB WELCHER HÖHE DIE AUGENHÖHE ZÄHLT (A1597), derselbe Satz wie im PDF.
        "augenhoehe_satz": bericht_pdf.satz_augenhoehe(eintrag.get("herkunft")),
        **_gezeigte_richtung(eintrag),
        **_haus_im_bild(eintrag, urteil, vorhanden is not False and lesbar is not False),
        **_hinweise_zum_bild(eintrag),
    }


#: Der Satz am Bild, dessen Datei fehlt (A1361). Kein Wort darin klingt nach einem Urteil.
SATZ_BILD_FEHLT = ("Bild fehlt: Die Datei liegt nicht in der Mappe. Liegt sie wieder an ihrem "
                   "Ort, gilt wieder, was in der Mappe zu ihm steht.")


#: Ebenso, wenn schon der Name in der Mappe nicht taugt (A1484). :func:`sicht` hängt die Zahl an.
SATZ_BILDNAME_UNLESBAR = "Bild fehlt: Sein Name in der Mappe ist beschädigt oder zeigt aus ihr heraus."


#: Ebenso, wenn der Name heil ist, aber eine Verknüpfung aus der Mappe hinausführt (A1541).
SATZ_BILD_AUSSERHALB = ("Bild fehlt: Die Datei liegt nicht in der Mappe. Eine Verknüpfung zeigt hinaus, "
                        "und dort wird nicht nachgesehen.")


#: Ebenso, wenn die Datei da ist, aber leer oder beschaedigt (A1374).
SATZ_BILD_NICHT_LESBAR = ("Bild nicht lesbar: Die Datei ist leer oder beschädigt. Liegt sie wieder "
                          "heil an ihrem Ort, gilt wieder, was in der Mappe zu ihm steht.")


#: Ebenso, wenn die Datei heil ist, aber nicht mehr die, zu der das Urteil gehoert (A1369).
SATZ_BILD_GEAENDERT = ("Bild geändert, Urteil gilt nicht: Die Datei ist nicht mehr dieselbe wie "
                       "beim Urteil. Liegt die ursprüngliche wieder an ihrem Ort, gilt es wieder.")


#: Für ein Bild, das während der Antwort ausgetauscht wurde: Zu diesem Stand gibt es keine Datei.
STAND_WECHSELT = "wechselt"


def _stand_der_bytes(roh: bytes) -> str:
    """Der Stand eines Bildes aus seinem Inhalt; gleich gerechnet wie in :func:`bildstaende`."""
    summe = hashlib.sha256(roh)
    summe.update(str(len(roh)).encode("ascii"))
    return summe.hexdigest()[:16]


def bildstaende(p: dict, ordner) -> dict:
    """``{Name: Stand}`` für jedes Bild und jede Skizze der Mappe (A1485).

    Der Stand kommt aus dem Inhalt der Datei. Er steht in der Adresse des Bildes, darum zeigt die
    offene Seite nach einem Austausch nicht mehr das alte. ``None``: Es gibt keine lesbare Datei.
    Eine unveränderte Datei wird nicht noch einmal gelesen (``bericht_pdf._bild_stand``).
    """
    soll, weitere = {}, []
    for b in p.get("bilder") or []:
        if isinstance(b, dict):
            if isinstance(b.get("bild"), str):          # ein beschädigter Name kann auch eine Liste sein (A1484)
                soll[b["bild"]] = projekt.bild_summe(b)
            weitere.append((b.get("herkunft") or {}).get("skizze"))
    weitere += [s.get("skizze") for s in p.get("skizzen") or [] if isinstance(s, dict)]
    for name in weitere:
        if isinstance(name, str):
            soll.setdefault(name)
    staende = {}
    for name, summe in soll.items():
        if not name:
            continue
        try:
            # MIT DER SUMME DES URTEILS: Sonst zweifelte der erste Blick ein beurteiltes JPEG an.
            stand = bericht_pdf._bild_stand(bildpfad(ordner, name), summe)[1]
        except BildnameUnlesbar:
            continue
        except FlaechenError:
            stand = None
        staende[name] = stand and stand[:16]
    return staende


def _urteil_ohne_seine_datei(p: dict, bilder: list, staende: dict) -> set:
    """Die Bilder, deren Satz nicht zu ihrem Stand passt: Die Datei wechselte hin und zurück,
    während ihr Urteil gelesen wurde (A1485)."""
    eintraege, schief = p.get("bilder") or [], set()
    soll = {b["bild"]: projekt.bild_summe(b) for b in reversed(eintraege)       # bei zweien gilt der erste
            if isinstance(b.get("bild"), str)}
    for eintrag, b in zip(eintraege, bilder):
        basis = b["basis"] if isinstance(b["basis"], dict) else {}
        for e, summe, urteil in ((b, projekt.bild_summe(eintrag), b["zeichen"] in ("bestanden", "durchgefallen") or "stufe" in b),
                                 (basis, soll.get(str(basis.get("bild"))), basis.get("geometrie_bestanden") is not None)):
            if not isinstance(e.get("bild"), str):
                continue
            stand, geaendert = staende.get(e.get("bild")), e.get("geaendert") is True
            if summe and stand and (urteil or geaendert) and (stand == summe[:16]) is geaendert:
                schief.add(e["bild"])
    return schief


def _bilder_mit_stand(p: dict, ordner) -> dict:
    """Die Bilder mit ihrem Urteil und der Stand, zu dem es gehört (A1485).

    Wird eine Datei dazwischen ausgetauscht, wird noch einmal gelesen. Bleibt es unruhig, trägt das
    Bild :data:`STAND_WECHSELT`: ``/bild`` gibt dazu nichts her, und die Seite fragt neu.
    """
    vorher = bildstaende(p, ordner)
    for _ in range(4):
        # DIE FASSUNG AN JEDEM BILD (A1339): Ein Urteil gilt für das Modell, gegen das geprüft
        # wurde. `zeichen` bleibt, wie es ist; ob es zum heutigen Modell gehört, steht daneben.
        bilder = [{**_bild_fuer_die_flaeche(b, ordner, bilder_der_mappe=p.get("bilder") or []),
                   **_fassung_fuer_die_flaeche(p, i)}
                  for i, b in enumerate(p.get("bilder") or [])]
        nachher = bildstaende(p, ordner)
        unruhig = {n for n in nachher if nachher[n] != vorher.get(n)} | _urteil_ohne_seine_datei(p, bilder, nachher)
        if not unruhig:
            break
        vorher = nachher
    else:
        nachher = {n: STAND_WECHSELT if n in unruhig else s for n, s in nachher.items()}
    kaputt = [b for b in bilder if b.get("name_unlesbar")]
    n_unlesbar = len(kaputt)
    for b in kaputt:
        b["satz"] += (" Das betrifft 1 Bild dieser Mappe." if n_unlesbar == 1
                      else f" Das betrifft {n_unlesbar} Bilder dieser Mappe.")
    return {"bilder": bilder, "bildstaende": nachher}


def _basis_ohne_datei(basis, ordner, bilder_der_mappe=None):
    """Die Unterlage, und ohne ihr geerbtes Urteil, wenn ihre Datei fehlt, kaputt oder nicht
    mehr die beurteilte ist. Die Pruefsumme steht am eigenen Eintrag der Unterlage."""
    if ordner is None or not isinstance(basis, dict) or not basis.get("bild"):
        return basis
    try:
        datei = bildpfad(ordner, str(basis["bild"]))
    except FlaechenError:
        return {**basis, "vorhanden": False, "geometrie_bestanden": None,
                "grund": SATZ_BILD_FEHLT}
    eigener = next((b for b in bilder_der_mappe or [] if isinstance(b, dict)
                    and b.get("bild") == basis["bild"]), None)
    befund = bericht_pdf.bild_befund(eigener, datei)
    if befund == "unlesbar":
        return {**basis, "vorhanden": True, "lesbar": False, "geometrie_bestanden": None,
                "grund": SATZ_BILD_NICHT_LESBAR}
    if befund == "geaendert":
        return {**basis, "vorhanden": True, "geaendert": True, "geometrie_bestanden": None,
                "grund": SATZ_BILD_GEAENDERT}
    return basis


def _gesamtwert_nicht_anwendbar(eintrag: dict) -> bool:
    """Ob die Prüfung am Bild sagte, dass ihr Gesamtwert **nicht** urteilen durfte —
    ``herkunft.messung.gesamtwert_anwendbar`` ist ``False``, genau das und nichts anderes."""
    herkunft = eintrag.get("herkunft") or {}
    messung = herkunft.get("messung") if isinstance(herkunft, dict) else None
    return isinstance(messung, dict) and messung.get("gesamtwert_anwendbar") is False


def _haus_im_bild(eintrag: dict, urteil, bild_da: bool) -> dict:
    """``{kurz, standpunkt_satz, naeher}`` (A1588), nur was es gibt.

    ``kurz``: warum das Bild kein Urteil hat, ein Satz. ``standpunkt_satz``: was die Vorgabe-Kamera tat.
    ``naeher``: Standort und Blickziel im Grundriss, von wo das Haus gross genug wäre."""
    aus: dict = {}
    if not bild_da:
        return aus
    kurz = bericht_pdf.kurzer_grund(eintrag) if urteil is None else None
    if kurz:
        aus["kurz"] = kurz
    herkunft = eintrag.get("herkunft") or {}
    haus = herkunft.get("haus_im_bild") if isinstance(herkunft, dict) else None
    if not isinstance(haus, dict):
        return aus
    if isinstance(haus.get("satz"), str) and haus["satz"]:
        aus["standpunkt_satz"] = haus["satz"]
    anteil = bericht_pdf.hausanteil(eintrag)
    naeher = kameras.naeher_heran(haus.get("auge"), haus.get("blick_auf"), anteil)
    if naeher is not None:
        aus["naeher"] = naeher
    return aus


def _gezeigte_richtung(eintrag: dict) -> dict:
    """``{standpunkt_richtung}``, der Buchstabe im Kreis, wenn die Kamera der Vorgabe auswich (A1588)."""
    herkunft = eintrag.get("herkunft") or {}
    vorgabe = herkunft.get("standpunkt_vorgabe") if isinstance(herkunft, dict) else None
    richtung = vorgabe.get("gezeigt") if isinstance(vorgabe, dict) else None
    return {"standpunkt_richtung": kameras.VON_RICHTUNG[richtung][0]} if richtung in kameras.VON_RICHTUNG else {}


def _standpunkt_zeile(eintrag: dict):
    """Die Zeile «Kein Standpunkt bestellt — …» aus ``herkunft.standpunkt_vorgabe.zeile`` —
    oder ``None``: Standpunkt bestellt, ein älterer Eintrag ohne das Feld, oder keine Zeile
    darin. **Kein Satz von hier:** Steht keine Zeile da, wird keine erfunden."""
    herkunft = eintrag.get("herkunft") or {}
    vorgabe = herkunft.get("standpunkt_vorgabe") if isinstance(herkunft, dict) else None
    zeile = vorgabe.get("zeile") if isinstance(vorgabe, dict) else None
    return zeile if isinstance(zeile, str) and zeile.strip() else None


def _vorher(eintrag: dict, ordner, bilder_der_mappe):
    """Der Name des Bildes, **über das skizziert wurde** — oder ``None``.

    Gelesen aus ``herkunft.unterlage.bild``: Dort legt ``_eingangsbild`` in
    ``src/aiimaging/arbeitsgang.py`` die Unterlage ab, auf die die Skizze gesetzt wurde
    (``skizzen[].ueber`` zur Zeit des Laufs). ``herkunft.skizze`` allein ist **nicht** das Vorher — das wäre die Zeichnung,
    nicht das Bild.

    **Nur der Name eines Bildes, das in dieser Mappe liegt** — sonst ``None``:

    * es steht unter ``bilder`` der Mappe (ein Name, den die Mappe nicht mehr führt, ist
      kein Bild dieser Mappe, auch wenn die Datei noch liegt);
    * :func:`bildpfad` nimmt ihn an — im Projektordner, eine Bildendung, die Datei ist da;
    * er ist nicht das Bild selbst.

    **Nie ein Pfad**: Zurück geht genau der Name, wie er in der Mappe steht, und die App
    holt die Bytes unter ihm über ``GET /bild``. ``None`` heisst: keine Unterlage (auch
    «ohne Unterlage auf Grau»), ein älteres Bild ohne ``herkunft.unterlage``, oder die
    Unterlage ist nicht (mehr) zu haben. Ohne ``ordner`` wird nicht nachgesehen — dann
    ebenfalls ``None`` statt eines ungeprüften Namens.
    """
    herkunft = eintrag.get("herkunft") or {}
    unterlage = herkunft.get("unterlage") if isinstance(herkunft, dict) else None
    name = unterlage.get("bild") if isinstance(unterlage, dict) else None
    if not isinstance(name, str) or not name.strip() or name == eintrag.get("bild"):
        return None
    if ordner is None or not any(isinstance(b, dict) and b.get("bild") == name
                                 for b in (bilder_der_mappe or [])):
        return None
    try:
        bildpfad(ordner, name)
    except FlaechenError:
        return None
    return name


def _zahl_oder_nichts(wert):
    """Eine endliche Zahl, oder ``None``. Ein Wahrheitswert ist hier keine Zahl."""
    if isinstance(wert, bool) or not isinstance(wert, (int, float)):
        return None
    return float(wert) if math.isfinite(float(wert)) else None


#: Der feste Anfang des Satzes, mit dem der Nachrender sagt, dass die Skizze beim Modell
#: nicht ankam — **aus der Bibliothek gelesen**, nicht hier abgeschrieben. Sie hat ihm
#: dafür einen festen Anfang gegeben, «damit eine Anzeige ihn erkennen kann, ohne den
#: Rest zu deuten».
SKIZZE_NICHT_ANGEKOMMEN = kette.HINWEIS_SKIZZE_NICHT_ANGEKOMMEN.split(":")[0]


def _hinweise_zum_bild(eintrag: dict) -> dict:
    """Die Hinweise der Bildstufe am Bild — und ob die Skizze beim Modell ankam.

    ``hinweise`` ist die Liste aus ``herkunft.messung.hinweise``, oder ``None``, wenn der
    Eintrag keine Messung trägt (älter als der 22.09.2026, oder der Knoten meldete
    nichts). **Leer heisst gemessen und ohne Hinweis; ``None`` heisst nicht gemessen.**

    ``skizze_hinweis`` ist der Satz der Bibliothek dazu, oder ``None``.
    ``skizze_nicht_angekommen`` hat drei Antworten:

    * ``True`` — das Bild kam aus einer Skizze, und die Bildstufe sagt, sie kam nicht an
      (Befund ``auf-20260919-123``: Das Vorgabemodell nimmt kein Ausgangsbild an). Das Bild
      ist dann aus Tiefenkarte und Text gerechnet, **was hineingezeichnet war, steckt
      nicht darin** — und genau das muss neben dem Bild stehen.
    * ``False`` — aus einer Skizze, gemessen, und kein solcher Hinweis.
    * ``None`` — kein Skizzenbild, oder nicht gemessen. Die Frage stellt sich nicht bzw.
      ist nicht beantwortet.
    """
    herkunft = eintrag.get("herkunft") or {}
    messung = herkunft.get("messung") if isinstance(herkunft.get("messung"), dict) else None
    roh = (messung or {}).get("hinweise")
    hinweise = [str(h) for h in roh] if isinstance(roh, (list, tuple)) else None
    angekommen, satz = None, None
    if herkunft.get("skizze") and hinweise is not None:
        satz = next((h for h in hinweise if h.startswith(SKIZZE_NICHT_ANGEKOMMEN)), None)
        angekommen = satz is not None
    unterlage = _unterlage_hinweis(herkunft)
    standpunkt = _standpunkt_hinweis(herkunft)
    if standpunkt is not None and hinweise is not None and standpunkt not in hinweise:
        # ENTSCHEID 96b: Ein Skizzenbild vom Standpunkt der MAPPE sagt, warum — hinten an die
        # Liste, VOR dem Satz zur Unterlage (der steht zuletzt, darauf verlaesst sich die Seite).
        # Kein eigenes Feld: Die Felder der Flaeche liest auch die App (`FELDER_DER_FLAECHE`).
        hinweise = hinweise + [standpunkt]
    if unterlage is not None and hinweise is not None and unterlage not in hinweise:
        # HINTEN ANGEHAENGT, nicht vorne: Der Satz «SKIZZE NICHT ANGEKOMMEN» steht
        # zuvorderst, und die App verlaesst sich darauf nicht, aber die Webseite zeigt die
        # Liste in dieser Reihenfolge.
        #
        # UND NUR AN EINE LISTE, NIE AN `None`: `hinweise: null` heisst «die Bildstufe
        # hat nichts gemeldet». Ein Satz vom Server machte daraus eine Liste, und die
        # Anzeige sagte nicht mehr «nicht gemessen». Dann traegt ihn `unterlage_hinweis`
        # allein.
        hinweise = hinweise + [unterlage]
    # DER SATZ SELBST GEHT MIT (`skizze_hinweis`), damit die Anzeige ihn nicht an seinem
    # Anfang wiedererkennen muss — der Anfang stuende sonst ein zweites Mal in der Seite.
    # MIT UNBEKANNTER EINSTELLUNG GERECHNET (A1641): Das steht auch dann, wenn die Bildstufe nichts meldete.
    # NUR AN EINE LISTE, NIE AN `None` (siehe oben): Ohne Messung trägt `unterlage_hinweis` den Satz, den die
    # Seite auch dann zeigt.
    fremd = herkunft.get("nicht_verstanden")
    if isinstance(fremd, list) and fremd:
        nicht_verstanden = kette.satz_nicht_verstanden(fremd, am_bild=True)
        if hinweise is not None:
            hinweise = hinweise + [nicht_verstanden]
        else:
            unterlage = " ".join(s for s in (unterlage, nicht_verstanden) if s)
    return {"hinweise": hinweise, "skizze_nicht_angekommen": angekommen,
            "skizze_hinweis": satz, "unterlage_hinweis": unterlage}


def _standpunkt_hinweis(herkunft: dict):
    """Owner-Entscheid 96b (15.10.2026): von wo ein Bild aus einer Skizze gerechnet wurde — der
    Satz der Bibliothek (``herkunft.standpunkt_skizze.zeile``), **nur wenn es der Standpunkt der
    Mappe war**: Dann ist er womöglich nicht der des Bildes darunter, und das soll man sehen.
    Vom Bild unter der Skizze ist der gemeinte Fall; dazu steht nichts. Kein Satz von hier."""
    woher = herkunft.get("standpunkt_skizze") if isinstance(herkunft, dict) else None
    if not isinstance(woher, dict) or woher.get("von") != "mappe":
        return None
    zeile = woher.get("zeile")
    return zeile if isinstance(zeile, str) and zeile.strip() else None


def _unterlage_hinweis(herkunft: dict):
    """Der Satz zur Unterlage eines Skizzenbilds — **nur, wenn er etwas zu sagen hat.**

    Die Bibliothek legt an jedes Bild aus einer Skizze ``herkunft.unterlage`` mit einem
    ``grund`` (``_eingangsbild`` in ``src/aiimaging/arbeitsgang.py``). Bis zum 23.09.2026
    zeigte ihn niemand (Durchsicht der Welle 2): Dass eine Skizze **gestreckt** auf ihr Bild gesetzt wurde oder
    **ohne Unterlage auf Grau** gerechnet, stand nur in der Mappe. Beides ändert, was das
    Bild bedeutet — ein verzerrter Balkon, ein Haus vor einem Grau statt vor seinem Bild.

    Zurück kommt der ``grund`` der Bibliothek, unverändert (derselbe Grundsatz wie beim
    Satz zum Zeichen: *der Grund kommt aus dem Eintrag*), in zwei Fällen:

    * ``gestreckt`` ist ``True``;
    * ``bild`` ist ``None`` — ohne Unterlage, auf Grau.

    Sonst ``None``: kein Skizzenbild, ein älteres ohne ``herkunft.unterlage``, oder Blatt
    auf Bild ohne Streckung — dann gibt es nichts, was neben dem Bild stehen müsste.
    Fehlt der ``grund``, steht ein Satz von hier da, damit der Fall nicht verschwindet.
    """
    u = herkunft.get("unterlage") if herkunft.get("skizze") else None
    if not isinstance(u, dict):
        return None
    grund = u.get("grund") if isinstance(u.get("grund"), str) and u.get("grund") else None
    if u.get("gestreckt") is True:
        return grund or ("Die Skizze wurde auf ihre Unterlage GESTRECKT — sie hat nicht "
                         "dasselbe Seitenverhältnis wie das Bild.")
    if "bild" in u and u.get("bild") is None:
        return grund or "Ohne Unterlage gezeichnet — gerechnet auf neutralem Grau."
    return None


SATZ_GRUNDRISS_UNLESBAR = ("Die Geometrie dieser Mappe lässt sich nicht lesen, darum gibt es keinen "
                           "Grundriss. Lade das Modell noch einmal.")


def _satz_zum_grundriss(befund: dict) -> str:
    """Der Vorbehalt zum Grundriss in Klartext (A1354); die Lagen sind die von ``note``.

    ``note`` ist für den geschrieben, der die Geländeregel pflegt. Hier liest es, wer seinen
    Standpunkt anklickt: Er muss wissen, was er sieht und was er an seinem Modell tun kann.
    """
    if not befund.get("n_knoten"):
        return "Das Modell enthält keinen Körper, darum gibt es keinen Grundriss."
    if not befund.get("bbox_bauwerk"):
        return ("Im Modell ist nur Gelände zu erkennen und kein Haus, darum gibt es keinen Grundriss. "
                "Prüfe, ob das Haus beim Export dabei war.")
    if not befund.get("n_gelaende"):
        return "Im Modell ist kein Gelände zu erkennen. Der Grundriss zeigt das ganze Modell."
    if befund.get("entschieden_durch") == "form":
        return "Das Gelände ist an seiner flachen Form erkannt. Der Grundriss zeigt nur das Haus."
    groesster = befund.get("groesster_bauwerksknoten")
    if groesster:
        return (f"Der Grundriss ist vielleicht zu gross: «{groesster['name']}» ist "
                f"{groesster['breite_m']:.0f} m breit und zählt als Teil des Hauses. Ist das Gelände, "
                f"nenne es im CAD «Gelände» und lade das Modell noch einmal.")
    return ""


def grundriss(glb, up_axis) -> dict:
    """Die Hüllbox des **Bauwerks** — damit ein Mensch den Standpunkt anklicken kann.

    Bis zum 21.09.2026 war der Standpunkt über diese Fläche nur als **drei getippte
    Zahlen** erreichbar. Das ist derselbe Satz wie immer, nur von der anderen Seite:

        *Was nur über das Eintippen von Koordinaten erreichbar ist, wird nicht benutzt.*

    Gelesen wird mit :func:`aiimaging.glbbox.grundrissbox` — **ohne Blender**, hier, in
    Sekundenbruchteilen. Zurück kommt die Box in Weltkoordinaten mit Z oben; der Grundriss
    ist damit die X/Y-Ebene und die Höhe Z.

    Returns:
        ``{bbox, grund, schrumpfung}``. ``bbox`` ist ``None``, wenn sich nichts lesen
        liess — **und ``grund`` sagt dann warum.** Eine leere Fläche ohne Grund sähe aus
        wie ein Fehler der Anzeige.
    """
    if not glb:
        return {"bbox": None, "grund": "Dieses Projekt hat keine umgewandelte Geometrie.",
                "schrumpfung": None}
    if not up_axis:
        return {"bbox": None, "schrumpfung": None,
                "grund": ("Welche Achse oben ist, steht für dieses Modell nicht fest — "
                          "ohne das lässt sich kein Grundriss zeichnen. Wähle oben unter "
                          "«Modell», was oben ist.")}
    try:
        befund = glbbox.grundrissbox(glb, up_axis=up_axis)
    except (glbbox.GlbError, OSError) as fehler:
        _protokoll(f"Grundriss: {type(fehler).__name__}: {fehler}")
        return {"bbox": None, "grund": SATZ_GRUNDRISS_UNLESBAR, "schrumpfung": None}

    return {
        "bbox": befund.get("bbox_bauwerk"),
        # DIE SZENENBOX WIRD NICHT ERSATZWEISE GENOMMEN. Sie enthaelt das Gelaende, und
        # ein Grundriss, in dem das Bauwerk ein Fleck in einer Wiese ist, laedt zu einem
        # Standpunkt ein, der am Haus vorbeisieht.
        "grund": _satz_zum_grundriss(befund),
        "schrumpfung": befund.get("schrumpfung"),
    }


def _unter_dem_gelaende(g: dict, auge, boden: dict) -> float | None:
    """Wie :func:`aiimaging.kameras.steht_unter_gelaende`. Ein Bauteil über dem Auge macht es zum Zimmer."""
    unter = kameras.steht_unter_gelaende(g["dreiecke"], auge, boden)
    if unter is None:
        return None
    x, y, z = auge
    darueber = {name for name, lo, hi in g["haus"]
                if lo[0] <= x <= hi[0] and lo[1] <= y <= hi[1] and hi[2] > z}
    if not darueber:
        return unter
    bauteile = gelaende.dreiecke_der_knoten(g["glb"], darueber, g["achse"])
    if bauteile is None:
        return None                       # nicht zu klären, also kein Vorschlag; der Lauf prüft selbst
    decke = next((lage for lage, _ in kameras._schichten(bauteile, x, y) if lage > z), None)
    return kameras.steht_unter_gelaende(g["dreiecke"], auge, boden, decke)


def _auf_dem_gelaende(dreiecke, x: float, y: float) -> list | None:
    """Der nächste Punkt, unter dem Gelände liegt, auf Zentimeter und ein Stück vom Rand weg."""
    flach = [d for d in dreiecke if not kameras._steil(d)]
    nah = kameras.gelaende_naechster_punkt(flach, x, y)
    if nah is None:
        return None
    (px, py), weit = nah["punkt"], nah["abstand_m"] or 1.0
    # Zuerst geradeaus weiter hinein. An einer spitzen Ecke führt das wieder hinaus, dann ringsum.
    vor = math.atan2(py - y, px - x)
    for schritt in (0.5, 0.1, 0.02):
        for k in (0, 1, -1, 2, -2, 3, -3, 4):
            w = vor + k * math.pi / 4
            punkt = [round(px + schritt * math.cos(w), 2), round(py + schritt * math.sin(w), 2)]
            if kameras.gelaende_hoehe_am_punkt(flach, *punkt) is not None:
                return punkt
    return [px, py]


def boden_am_punkt(glb, achse, x: float, y: float, *, augenhoehe: float, auge_z: float | None = None) -> dict:
    """Ab welcher Höhe die Augenhöhe an diesem Punkt des Grundrisses zählt (A1597).

    Dieselbe Rechnung wie beim Rechnen (:func:`aiimaging.kameras.boden_fuer_standpunkt`), hier ohne
    Blender. Mit ``auge_z`` dazu, ob ein gespeichertes Auge unter dem Gelände steht.

    Returns:
        ``{gelaende, z, darauf, abstand_m, naechster, unter}``. ``gelaende`` ist ``"da"``, ``"keines"``
        oder ``"unlesbar"``. Ohne Gelände ist ``z`` die Unterkante des Hauses wie bisher.
        ``naechster`` nennt neben dem Gelände den nächsten Punkt darauf, ``unter`` die Höhe des
        Geländes über einem gespeicherten Auge.
    """
    g = gelaende.lies(glb, achse)
    ohne = {"z": g["unterkante"], "darauf": False, "abstand_m": None, "naechster": None, "unter": None}
    if g["dreiecke"] is None:
        return {"gelaende": "unlesbar", **ohne}
    boden = (kameras.boden_fuer_standpunkt(g["dreiecke"], x, y, g["box"], augenhoehe_m=augenhoehe,
                                          gesetzt=True)
             if g["dreiecke"] else None)
    if boden is None:
        return {"gelaende": "keines", **ohne}
    darauf = boden["bezug"] == "terrain_an_kamera"
    return {"gelaende": "da", "z": boden["z"], "darauf": darauf, "abstand_m": boden["abstand_m"],
            "naechster": None if darauf else _auf_dem_gelaende(g["dreiecke"], x, y),
            "unter": None if auge_z is None else _unter_dem_gelaende(g, (x, y, auge_z), boden)}


def _boden_der_mappe(ordner, x: float, y: float, **angaben) -> dict | None:
    """:func:`boden_am_punkt` am Modell der Mappe, oder ``None``, wenn sie keinen Grundriss hat."""
    p = projekt.oeffne(ordner)["projekt"]
    einfuhr = p.get("import") or {}
    achse = _achse_der_mappe(einfuhr, p.get("einstellungen") or {})
    if not einfuhr.get("glb") or not achse:
        return None
    return boden_am_punkt(str(projekt.loese_pfad(einfuhr["glb"], ordner)), achse, x, y, **angaben)


#: Warum sich nicht messen liess, was oben ist, je ``grund`` aus :mod:`aiimaging.hochachse`.
#: Eigene Sätze, weil die der Messung für den geschrieben sind, der sie nachrechnet.
SAETZE_NICHT_MESSBAR = {
    hochachse.KEINE_KNOTEN: "Es enthält keinen Körper.",
    hochachse.OHNE_GRENZEN: "Bei einem Teil der Körper fehlen die Abmessungen.",
    hochachse.KEINE_AUSDEHNUNG: "Es ist in einer Richtung ganz flach.",
    hochachse.KEIN_GELAENDE: "Es fehlt eine flache Geländeplatte, an der man es erkennt.",
    hochachse.MEHRDEUTIG: "Es hat grosse Platten in verschiedenen Richtungen, und welche davon "
                          "das Gelände ist, zeigt die Form nicht.",
    hochachse.AUSSERHALB_DES_VERTRAGS: "Die grösste flache Platte steht darin so, dass weder Y "
                                       "noch Z oben wäre.",
}
SATZ_NICHT_LESBAR = "Die Datei liess sich dafür nicht lesen."
SATZ_WAHL = ("Wähle, was oben ist. Rhino und SketchUp arbeiten mit Z oben, manche Exporte drehen "
             "das Modell aber auf Y oben.")
SATZ_WAND_TAEUSCHT = "Hat das Modell kein Gelände, kann eine grosse Wand die Messung täuschen."
#: Beim Rechnen, im Knotenbaum und am Grundriss, solange niemand gesagt hat, was oben ist.
SATZ_ZUERST_OBEN = "Wähle zuerst unter «Modell», was oben ist. Vorher wird nicht gerechnet."
SATZ_BAUM_OHNE_OBEN = ("Wähle zuerst unter «Modell», was oben ist. Danach steht hier, was "
                       "gerechnet würde.")
SATZ_GRUNDRISS_OHNE_OBEN = "Wähle zuerst oben unter «Modell», was oben ist."


def _achse_der_mappe(einfuhr: dict, einstellungen: dict) -> str | None:
    """``"Y"``, ``"Z"`` oder ``None``: womit diese Mappe rechnet, wenn jetzt jemand rechnet.

    Die Angabe geht vor, wie in :func:`aiimaging.arbeitsgang.rechne`; gedeutet wird sie von
    :func:`aiimaging.contracts.normalize_up_axis`. Eine unbrauchbare gilt als keine.
    """
    angabe = einstellungen.get("up_axis")
    if not angabe and einfuhr.get("hochachse_steht_fest"):
        angabe = einfuhr.get("hochachse")
    try:
        return contracts.normalize_up_axis(angabe) if angabe else None
    except contracts.ContractError:
        return None


def _hoehensatz(glb) -> str:
    """«Mit Y oben ist das Modell 15.5 m hoch, mit Z oben 30 m.», oder nichts.

    Die Höhe seines Hauses kennt ein Architekt, die Achsen einer Datei nicht. Sind beide
    Höhen gleich, hilft der Satz nicht und fällt weg.
    """
    try:
        hoehen = [f"{box[1][2] - box[0][2]:.1f}".removesuffix(".0")
                  for box in (glbbox.szenenbox(glb, up_axis=a) for a in ("Y", "Z")) if box]
    except (glbbox.GlbError, OSError):
        return ""
    if len(hoehen) != 2 or hoehen[0] == hoehen[1]:
        return ""
    # Festes Leerzeichen: Zahl und Einheit brechen in der schmalen Spalte nicht auseinander.
    return f"Mit Y oben ist das Modell {hoehen[0]}\u00a0m hoch, mit Z oben {hoehen[1]}\u00a0m."


def oben(glb, einfuhr: dict, einstellungen: dict) -> dict | None:
    """Was die Seite zur Frage «Was ist oben?» zeigt (A1198): Vorschlag, Wahl oder Angabe.

    Gemessen wird in :mod:`aiimaging.hochachse`; hier entsteht nur der Satz. **Der Vorschlag
    entscheidet nichts:** Er steht nirgends als Einstellung, bis ihn jemand bestätigt. Eine
    grosse Wand ohne Gelände täuscht die Messung nämlich, und das sagt der Satz dazu.

    Returns:
        ``None``, wenn es nichts zu fragen gibt: keine Geometrie, oder die Achse steht durch die
        Umwandlung fest und es wird auch mit ihr gerechnet (A1387). Sonst ``{achse, vorschlag, satz, knoepfe}``: ``achse`` ist die angegebene,
        ``vorschlag`` die gemessene, wenn noch keine angegeben ist, ``knoepfe`` eine Liste aus
        ``{achse, text}``.
    """
    achse = _achse_der_mappe(einfuhr, einstellungen)
    fest = _achse_der_mappe(einfuhr, {})
    umgewandelt = einfuhr.get("hochachse_quelle") != "erzeuger"
    # WAS VOR DEM ERSETZEN GALT (A1481); weg, sobald jemand wählt.
    vorher = einfuhr.get("hochachse_vorher")
    if not glb or (fest and achse == fest and not vorher):
        return None
    try:
        befund = hochachse.hochachse_aus_geometrie(glb)
        gemessen = befund["achse"]
        warum = SAETZE_NICHT_MESSBAR.get(befund["grund"], "")
    except (glbbox.GlbError, OSError):
        gemessen, warum = None, SATZ_NICHT_LESBAR

    if vorher and achse:
        return _oben_nach_dem_ersetzen(achse, vorher, gemessen, fest, umgewandelt)
    if achse:
        andere = "Z" if achse == "Y" else "Y"
        if fest:
            # DIE ANGABE WEICHT VON DER UMWANDLUNG AB (A1387) und gilt trotzdem: Sie ist der
            # einzige Weg, wenn schon der Export die Achse falsch nannte. Darum steht sie da.
            saetze = [f"Gerechnet wird mit {achse} oben, wie angegeben. "
                      + (f"Beim Umwandeln wurde das Modell mit {fest} oben gespeichert." if umgewandelt
                         else f"Die Datei nennt {fest} oben."),
                      # OHNE GELÄNDE nimmt die Messung eine grosse Wand für die Platte und bestärkt
                      # dann die falsche Angabe. Von der Form her ist beides nicht zu trennen.
                      f"Die Messung am Gelände spricht für deine Angabe. {SATZ_WAND_TAEUSCHT} "
                      f"Steht das Haus im Bild nicht aufrecht, wechsle zu {fest} oben."
                      if gemessen == achse else
                      f"Hast du {achse} nicht bewusst gewählt, wechsle zu {fest} oben: "
                      "Sonst liegt das Haus im Bild auf der Seite."]
            return {"achse": achse, "vorschlag": None, "satz": " ".join(saetze),
                    "warnung": gemessen != achse,
                    "knoepfe": [{"achse": fest, "text": f"Zu {fest} oben wechseln"}]}
        saetze = [f"Gerechnet wird mit {achse} oben, wie angegeben."]
        if gemessen == achse:
            saetze.append("Die Messung am Gelände sagt dasselbe.")
        elif gemessen:
            saetze.append(f"Gemessen am Gelände ist aber {gemessen} oben.")
        return {"achse": achse, "vorschlag": None, "satz": " ".join(saetze),
                "knoepfe": [] if gemessen == achse else
                           [{"achse": andere, "text": f"Zu {andere} oben wechseln"}]}
    if gemessen:
        andere = "Z" if gemessen == "Y" else "Y"
        saetze = [f"Vorschlag: {gemessen} ist oben. So liegt das Gelände im Modell flach.",
                  _hoehensatz(glb),
                  SATZ_WAND_TAEUSCHT,
                  "Gerechnet wird erst, wenn du bestätigst."]
        knoepfe = [{"achse": gemessen, "text": f"Ja, {gemessen} ist oben"},
                   {"achse": andere, "text": f"Nein, {andere} ist oben"}]
    else:
        saetze = ["Was oben ist, lässt sich an diesem Modell nicht messen.", warum,
                  _hoehensatz(glb), SATZ_WAHL]
        knoepfe = [{"achse": a, "text": f"{a} ist oben"} for a in ("Y", "Z")]
    if vorher:
        saetze.insert(0, f"Beim bisherigen Modell war {vorher} oben, die neue Datei nennt keine Hochachse.")
    return {"achse": None, "vorschlag": gemessen, "satz": " ".join(t for t in saetze if t),
            "knoepfe": knoepfe}


def _oben_nach_dem_ersetzen(achse: str, vorher: str, gemessen: str | None, fest: str | None,
                            umgewandelt: bool) -> dict:
    """Der Teil von :func:`oben` nach dem Ersetzen des Modells (A1481).

    Nennt die neue Datei eine andere Achse als der Architekt, gilt ihre, und es wird gefragt
    (``aus_der_datei``). Nennt sie keine, gilt seine Angabe weiter, und es steht da; gefragt wird dann
    nur, wenn die Messung widerspricht.
    """
    andere = "Z" if achse == "Y" else "Y"
    if fest:
        saetze = [f"Beim bisherigen Modell hast du {vorher} oben gewählt. Die neue Datei "
                  + (f"wurde beim Umwandeln mit {achse} oben gespeichert" if umgewandelt
                     else f"nennt {achse} oben") + ", und so wird jetzt gerechnet."]
    else:
        saetze = [f"Gerechnet wird weiter mit {achse} oben, wie beim bisherigen Modell angegeben. "
                  "Die neue Datei nennt keine Hochachse."]
    if gemessen == achse:
        saetze.append(f"Die Messung am Gelände sagt auch {achse} oben.")
    elif gemessen:
        saetze.append(f"Gemessen am Gelände ist aber {gemessen} oben. {SATZ_WAND_TAEUSCHT}")
    saetze.append(f"Steht das Haus im Bild nicht aufrecht, wechsle zu {andere} oben.")
    frage = bool(fest) or gemessen not in (None, achse)
    return {"achse": achse, "vorschlag": None, "satz": " ".join(saetze),
            "warnung": frage, "frage": frage, "aus_der_datei": bool(fest),
            "knoepfe": [{"achse": achse, "text": f"{achse} oben behalten"},
                        {"achse": andere, "text": f"Zu {andere} oben wechseln"}]}


def oben_fuer_knoten(ordner) -> dict | None:
    """Dieselbe Frage für die Knotenansicht (A1481): derselbe Satz, dieselben Knöpfe wie auf der Seite.

    Nur nach einem Ersetzen und solange die Angabe von der Umwandlung abweicht. ``angabe`` ist, was
    in den Einstellungen steht; die Ansicht schickt es beim Wählen als ``gesehen`` zurück.
    """
    p = projekt.oeffne(ordner)["projekt"]
    einfuhr, einstellungen = p.get("import") or {}, p.get("einstellungen") or {}
    if not (einfuhr.get("hochachse_vorher") or _achse_der_mappe(einfuhr, {})):
        return None
    glb = projekt.loese_pfad(einfuhr["glb"], ordner) if einfuhr.get("glb") else None
    frage = oben(str(glb) if glb else None, einfuhr, einstellungen)
    return {**frage, "angabe": einstellungen.get("up_axis")} if frage else None


def _fehlende_bauteile(ordner) -> str:
    """Der Satz zu fehlenden Bauteilen, wie er seit dem Laden in der Mappe steht, sonst ``""``."""
    einfuhr = projekt.oeffne(ordner)["projekt"].get("import") or {}
    return next((h for h in einfuhr.get("hinweise") or () if isinstance(h, str)
                 and h.startswith(seams.FEHLT_ANFANG) and seams.FEHLT_ENDE in h), "")


def _mit_grenze(einfuhr: dict, glb) -> dict:
    """Der Import mit dem Satz, dass ein älteres Modell hier nicht zu prüfen ist (A1519).

    Einmal je Mappe, bei den Hinweisen zum Modell. Er steht nicht in der Mappe; nach dem Neuladen
    ist er weg."""
    satz = kette.satz_nicht_geprueft(glb)
    return {**einfuhr, "hinweise": [*(einfuhr.get("hinweise") or ()), satz]} if satz else einfuhr


def _mit_nicht_verstandenem(einfuhr: dict, p: dict) -> dict:
    """Die Einstellungen der Mappe, die diese Fassung nicht kennt, als Hinweis (A1641). Nur in der Antwort."""
    satz = kette.satz_nicht_verstanden(kette.trenne_einstellungen(p.get("einstellungen"))[1])
    return {**einfuhr, "hinweise": [*(einfuhr.get("hinweise") or ()), satz]} if satz else einfuhr


def _ohne_achsenhinweise(einfuhr: dict) -> dict:
    """Der Import ohne die zwei Sätze zur Achse, die :func:`oben` ersetzt.

    Sie stehen seit dem Anlegen in der Mappe und kommen aus dem Einlass: einer nennt das
    fehlende Feld im Dateiformat, der andere sagt noch einmal, dass die Achse offen ist.
    """
    hinweise = [h for h in einfuhr.get("hinweise") or []
                if "Up-Achsen-Feld" not in h
                and not h.startswith("Welche Achse oben ist, steht in dieser Datei nicht fest")]
    return {**einfuhr, "hinweise": hinweise} if "hinweise" in einfuhr else einfuhr


def _fehlt_oben(ordner, einstellungen: dict) -> bool:
    """Ob dieser Lauf an der offenen Achse scheitern müsste, gefragt **vor** dem Lauf.

    Sonst räumt der Dienst die Grafikkarte, startet, und erst dann kommt die Absage.
    """
    try:
        p = projekt.oeffne(Path(ordner))["projekt"]
    except projekt.ProjektError:
        return False                     # den Grund dafür sagt der Lauf selbst
    einfuhr = p.get("import") or {}
    gemischt = {**(p.get("einstellungen") or {}), **einstellungen}
    return bool(einfuhr.get("glb")) and not _achse_der_mappe(einfuhr, gemischt)


def sicht(ordner) -> dict:
    """Alles, was die Seite über ein Projekt zeigt — in einem Stück.

    Raises:
        projekt.ProjektError: Kein Projekt an diesem Ort. Der Satz geht unverändert an die
            Seite; er ist für einen Menschen geschrieben und braucht hier keine zweite
            Fassung.
    """
    auf = projekt.oeffne(ordner)
    p = auf["projekt"]
    einfuhr = p.get("import") or {}

    # DER KNOTENBAUM WIRD GEBAUT, NICHT GESPEICHERT. Er ist keine Eigenschaft des
    # Projekts, sondern eine der Einstellungen — und er soll zeigen, was beim NAECHSTEN
    # Lauf gerechnet wuerde, nicht was beim letzten gerechnet wurde.
    # DIE ANGABE IN DER MAPPE IST RELATIV — hier wird sie wieder zu einem Pfad auf
    # dieser Platte. Siehe `projekt.loese_pfad`.
    glb = str(projekt.loese_pfad(einfuhr.get("glb"), ordner)) if einfuhr.get("glb") else None

    baum, baum_fehler, graph = [], None, None
    if glb:
        args = kette.trenne_einstellungen(p.get("einstellungen"))[0]
        args.pop("ifc_path", None)
        if not args.get("up_axis") and einfuhr.get("hochachse_steht_fest"):
            args["up_axis"] = einfuhr["hochachse"]
        try:
            graph = kette.baue_kette(glb_path=glb, **args)
            baum = _knotenbaum(graph)
        except kette.KettenError as fehler:
            # NUR DER SATZ, OHNE DEN TYPNAMEN. Die Fehler der Bibliothek sind fuer einen
            # Menschen geschrieben — «prompt fehlt oder ist leer … ohne ihn ist nicht
            # beschrieben, was entstehen soll». Ein vorangestelltes `KettenError:` macht
            # daraus wieder eine Programmmeldung, und die Zielgruppe hoert bei
            # Programmmeldungen auf zu lesen.
            #
            # FEHLT NUR, WAS OBEN IST (A1198), steht der Weg dorthin da statt des Feldnamens.
            baum_fehler = (SATZ_BAUM_OHNE_OBEN
                           if not _achse_der_mappe(einfuhr, args) and "up_axis" in str(fehler)
                           else _satz_der_kette(fehler))
        except Exception as fehler:
            # ALLES ANDERE MIT TYPNAMEN, und das ist kein Widerspruch: Ein Fehler, den
            # dieses Projekt nicht vorhergesehen hat, ist fuer niemanden geschrieben. Dann
            # ist der Typ die einzige Spur, und sie wegzulassen hiesse, die Fehlersuche
            # gegen die Lesbarkeit einer Meldung zu tauschen, die ohnehin nicht hilft.
            baum_fehler = f"{type(fehler).__name__}: {fehler}"

    achse = _achse_der_mappe(einfuhr, p.get("einstellungen") or {})
    riss = grundriss(glb, achse)
    if glb and not achse:
        riss["grund"] = SATZ_GRUNDRISS_OHNE_OBEN
    bericht_pdf.bilder_vorauslesen(p.get("bilder"), ordner)
    mit_stand = _bilder_mit_stand(p, ordner)

    return {
        "name": p.get("name"),
        "ordner": str(ordner),
        "mappe_kennung": _mappe_kennung(ordner),
        # WORAN NICHT ABGELEGTE STRICHE IHRE MAPPE FINDEN (A1558): Der Zeitpunkt wird beim Anlegen
        # geschrieben und nie geaendert, uebersteht also das Umbenennen. Eine Kopie traegt denselben.
        "angelegt": p.get("angelegt") if isinstance(p.get("angelegt"), str) and p["angelegt"] else None,
        # DIE STANDNUMMER DER MAPPE (22.09.2026). Wer benennt, schickt sie als `von_stand`
        # zurueck — dann wird abgewiesen statt ueberschrieben, wenn inzwischen jemand
        # anderes geschrieben hat (`projekt.benenne`). `None`: eine Mappe von vorher.
        "stand_nr": p.get("stand_nr") if isinstance(p.get("stand_nr"), int) else None,
        "modell": {
            "pfad": (p.get("modell") or {}).get("pfad"),
            "stand": auf["modell_stand"],
            "grund": auf["modell_grund"],
            "einlass": (p.get("modell") or {}).get("einlass") or {},
            "fassung": projekt.modellfassung(p),
        },
        "import": _mit_nicht_verstandenem(_mit_grenze(_ohne_achsenhinweise(einfuhr), glb), p),
        # WAS IST OBEN? (A1198) Der Vorschlag vor dem ersten Rechnen, mit seinen Knoepfen.
        "oben": oben(glb, einfuhr, p.get("einstellungen") or {}),
        # Geht mit der Wahl der Hochachse zurueck (A1617).
        "glb_abdruck": knotenweg.abdruck_fuer_ansicht(glb, einfuhr.get("glb_abdruck")) if glb else None,
        "einstellungen": p.get("einstellungen") or {},
        "knotenbaum": baum,
        "knotenbaum_fehler": baum_fehler,
        "bedienfelder": [{**f, "achse": achse, "fest": _achse_der_mappe(einfuhr, {})} if f["name"] == "up_axis" else f
                         for f in bedienfelder(p.get("einstellungen") or {}, graph, glb=glb)],
        **mit_stand,
        # DIE SKIZZEN, unveraendert aus der Mappe. Kein Urteil, keine Umrechnung — die
        # Flaeche reicht durch, was die Bibliothek fuehrt.
        "skizzen": p.get("skizzen") or [],
        # DER GRUNDRISS, damit der Standpunkt anklickbar wird statt tippbar.
        "grundriss": riss,
        "laeufe": p.get("laeufe") or [],
        # BREITE UND HOEHE JE BILD, neben den Bildern und nicht als Feld an ihnen:
        # Deren Felder liest auch die App.
        "bildmasse": _masse_der_bilder(ordner, p.get("bilder") or []),
        "bilder_mit_unlesbarem_namen": sum("name_unlesbar" in b for b in mit_stand["bilder"]),
        # WAS DIESE FLAECHE NICHT KANN, steht in ihr selbst und nicht nur im LIESMICH.
        # Eine Flaeche, die ihre Grenzen nur in einer Datei daneben nennt, hat sie fuer
        # ihren Benutzer nicht genannt.
        "formate": sorted(importeur.WEGE),
    }


def warteschlange(ordner, *, alle_bilder: bool = False) -> dict:
    """Was ``nachsehen()`` der Seite braucht — **und nichts, was Rechnen kostet** (A0834).

    Die Seite sieht alle zehn Sekunden nach, ob vom iPad eine Skizze kam. Über
    :func:`sicht` baute das jedes Mal die Kette (46 Aufrufe von ``baue_kette``), den
    Grundriss und den Abdruck des Modells — für eine Liste, die sich fast nie ändert. Hier
    wird nur die Projektdatei gelesen: kein :func:`aiimaging.projekt.oeffne` (das rechnet den
    Abdruck), kein Knotenbaum, kein Grundriss.

    Die Skizzen gehen **unverändert** hinaus, wie in :func:`sicht` — die Seite vergleicht
    ihren Stand (``skizzenStand``) mit dem vom Öffnen; anders geliefert, zeichnete sie die
    Schlange bei jedem Nachsehen neu. Von den Bildern nur die, die eine Skizze als Ergebnis
    nennt, und nur die Felder, die die Schlange liest.

    Dazu der Stand jedes Bildes (:func:`bildstaende`, A1485). Weicht einer von dem ab, was die Seite
    zeigt, oder die Nummer der Mappe, fragt sie mit ``alle_bilder`` noch einmal und bekommt die Bilder
    wie in :func:`sicht`, samt der heutigen Fassung des Modells.

    Raises:
        projekt.ProjektError: Kein Projekt an diesem Ort oder eine unlesbare Projektdatei —
            dieselben Fälle wie beim Öffnen, ohne die Frage nach dem Modell.
    """
    pfad = Path(ordner) / projekt.PROJEKTDATEI
    try:
        p = json.loads(pfad.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise projekt.ProjektError(projekt.satz_kein_projekt(ordner)) from None
    except (OSError, ValueError) as fehler:
        raise projekt.ProjektError(projekt.satz_unlesbar(ordner, fehler)) from fehler
    if not isinstance(p, dict):
        raise projekt.ProjektError(projekt.satz_unlesbar(ordner))
    if p.get("schema") != projekt.SCHEMA:
        raise projekt.ProjektError(
            f"Unbekanntes Projektformat. Diese Fassung kennt {projekt.SCHEMA!r}.")

    skizzen = p.get("skizzen") or []
    ergebnisse = set()
    for s in skizzen:
        erg = s.get("ergebnis") if isinstance(s, dict) else None
        ergebnisse.update(erg if isinstance(erg, list) else [erg])
    bilder = []
    for b in p.get("bilder") or []:
        if isinstance(b, dict) and b.get("bild") and b.get("bild") in ergebnisse:
            hinweise = _hinweise_zum_bild(b)
            bilder.append({"bild": b.get("bild"),
                           "skizze_nicht_angekommen": hinweise["skizze_nicht_angekommen"],
                           "skizze_hinweis": hinweise["skizze_hinweis"]})
    return {
        "ordner": str(ordner),
        "stand_nr": p.get("stand_nr") if isinstance(p.get("stand_nr"), int) else None,
        **({**_bilder_mit_stand(p, ordner), "fassung": projekt.modellfassung(p)} if alle_bilder else
           {"bilder": bilder, "bildstaende": bildstaende(p, ordner)}),
        "skizzen": skizzen,
    }


# ======================================================================================
# Der Anschluss — die Wege, und jeder ruft genau eine Funktion der Bibliothek
# ======================================================================================

#: Welcher POST-Weg welche Methode von :class:`Flaeche` ruft — **eine Tafel statt einer
#: Kette aus ``if``/``elif``.**
#:
#: Der Anlass ist kein Stil, sondern die Arbeitsteilung (22.09.2026): Mehrere Einheiten
#: bekommen neue Wege, und jede davon haette dieselbe Kette an derselben Stelle
#: verlaengert. Zwei solche Aenderungen stossen beim Zusammenfuehren zusammen, und die
#: haeufigste Aufloesung verliert einen Zweig — der Weg ist dann gebaut und antwortet
#: 404. *Genau das ist diesem Projekt mit dem ersten Verbinden schon einmal passiert.*
#: Eine Tafel bekommt je Weg **eine eigene Zeile**; zwei neue Zeilen stossen nicht
#: zusammen.
#:
#: Eingetragen wird der **Methodenname** und nicht die Methode selbst: So bleibt die Tafel
#: oberhalb der Klasse lesbar, und ``tests/test_ipad_geruest.py`` prueft, dass jeder Name
#: wirklich eine Methode ist.
WEGTAFEL = {
    WEG_ANLEGEN: "_anlegen",
    WEG_EINSTELLUNGEN: "_einstellungen",
    WEG_SKIZZE: "_skizze",
    WEG_RECHNE: "_rechne",
    WEG_VERBINDEN: "_verbinden",
    WEG_BENENNEN: "_benennen",
    WEG_ABBRECHEN: "_abbrechen",
    WEG_RECHNE_SKIZZE: "_rechne_skizze",
    WEG_ASSISTENT: "_assistent",
    WEG_ASSISTENT_ANWENDEN: "_assistent_anwenden",
    WEG_KOPPLUNG: "_kopplung_oeffnen",
    WEG_KOPPLUNG_ANFORDERN: "_kopplung_anfordern",
}

#: Dasselbe fuer die lesenden Wege (GET). Jede Methode bekommt den zerlegten Weg
#: (``urllib.parse.urlparse``) und liest daraus, was sie braucht.
WEGTAFEL_LESEN = {
    WEG_SEITE: "_seite",
    WEG_SEITE_LANG: "_seite",
    WEG_PROJEKT: "_projekt",
    WEG_FORTSCHRITT: "_fortschritt",
    WEG_BILD: "_bild_anfrage",
    WEG_KOPPELN: "_koppelseite",
    WEG_HEIM: "_heim",
    WEG_HALLO: "_hallo",
    WEG_GERAETE: "_geraete",
}

#: Die zwei Wege, die **neben** den anderen laufen — alle übrigen gehen hintereinander
#: (``Flaeche.reihe``). Siehe :meth:`Flaeche._bediene`.
#:
#: * ``POST /api/assistent`` wartet auf das Sprachmodell, gemessen 4 bis 30 s, im
#:   schlimmsten Fall bis :data:`aiimaging.assistent.FRIST_FRAGE_GESAMT_S`. Bis zum
#:   01.10.2026 hielt er in dieser Zeit den ganzen Server fest: ``/api/fortschritt``, die
#:   Webfläche und die Vermittlung zum iPad hingen, und die Mac-App fiel nach etwa 18 s in
#:   den Vorführmodus. Er hat eine eigene Sperre — eine Frage zur Zeit.
#: * ``GET /api/heim`` **liest nur** (geprüft 01.10.2026): ob Blender daliegt, was
#:   ``nvidia-smi`` sagt, was Ollama meldet, den Laufstand (eigene Sperre) und den
#:   Grafikspeicher dieses Prozesses — nichts davon schreibt, und nichts davon teilt er
#:   mit einem anderen Weg ausser über Sperren. Er darf nebenher laufen, und er soll es:
#:   ``nvidia-smi`` und Ollama dürfen zusammen bis etwa 9 s brauchen.
WEGE_NEBENHER = frozenset({("POST", WEG_ASSISTENT), ("GET", WEG_HEIM)})


def _brueckenteile(pfad: str) -> list[str]:
    """«/bruecke/jobs/<id>/approve» → ``["jobs", "<id>", "approve"]``, ein Schrägstrich am Ende zählt
    nicht. So zerlegt auch :meth:`Flaeche._knotenweg_handeln`: Wer hier anders vergliche, läse in
    der Reihe (A1470)."""
    return [t for t in pfad[len(WEG_BRUECKE):].split("/") if t] \
        if pfad.startswith(WEG_BRUECKE + "/") else []


def ausserhalb_der_reihe(methode: str, pfad: str) -> bool:
    """Geht dieser Weg **ohne** die Reihe — und nimmt sie nur für seinen kurzen Schritt?

    **Anlass (20.10.2026):** «Der Heim-PC ist nicht erreicht: Er hat nicht rechtzeitig
    geantwortet.» bei jeder Variante. Unter der Reihe lief für ``POST /bruecke/jobs`` das
    Lesen des ganzen Rumpfs (bis 768 MB über die Leitung), das Zerlegen und das Schreiben
    des Modells — und in dieser Zeit stand der ganze Server: Fortschritt, Bilder, Mappe.

    * ``POST /bruecke/jobs`` und ``POST /knoten/modell-laden``: Der Rumpf wird **draussen**
      gelesen und zerlegt (die Datei geht unmittelbar auf die Platte); die Reihe gilt nur
      für das Anlegen des Auftrags bzw. den Start des Ladens.
    * ``GET /knoten/modell.glb``, ``GET /knoten/mappe``, ``GET /knoten/skizze``,
      ``GET /bild`` und die Bilder eines Auftrags (``/bruecke/jobs/<id>/artifacts/<name>``)
      **lesen nur** — eine Datei oder die Projektdatei, die atomar geschrieben wird
      (``projekt.speichere``: daneben, dann umbenannt). Sie laufen ganz draussen.
    * ``GET /api/bericht`` (A1285) liest ebenfalls nur, rechnet aber je Bild bis zu
      einigen Sekunden. Unter der Reihe stünde der Server so lange.
    * ``GET /api/warteschlange`` (A1485) liest nur. Sind viele Bilder neu oder der Server frisch
      gestartet, liest es jedes einmal ganz, und Fortschritt und Abbrechen warten nicht darauf.
    * ``GET /api/boden`` (A1597) liest nur das Modell, bei grossem Gelände ebenso lange.

    Die Tür läuft für diese Wege ebenfalls draussen: Sie vergleicht für sie nur Kopf und
    Kennwort, und das Gerätebuch hat eine eigene Sperre (siehe :meth:`Flaeche._bediene`).
    """
    if methode == "POST":
        return pfad == WEG_KNOTEN_MODELL_LADEN or _brueckenteile(pfad) == ["jobs"]
    if methode != "GET":
        return False
    if pfad in (WEG_KNOTEN_MODELL, WEG_KNOTEN_MAPPE, WEG_KNOTEN_SKIZZE, WEG_BILD,
                WEG_KNOTEN_STANDPUNKTE, WEG_KNOTEN_MAPPEN, WEG_KNOTEN_MAPPE_PAKET,
                WEG_KNOTEN_MAPPE_DATEI, WEG_BERICHT, WEG_WARTESCHLANGE, WEG_BODEN):
        return True
    teile = _brueckenteile(pfad)
    return len(teile) == 4 and teile[0] == "jobs" and teile[2] == "artifacts"

#: Der Satz, wenn schon eine Frage läuft. **Abgewiesen, nicht gewartet:** Eine zweite
#: Frage, die wartet, hielte einen Faden und die Leitung der Mac-App bis zu vier Minuten
#: fest — und wer zweimal fragt, hat meist einmal zu oft gedrückt.
SATZ_FRAGE_LAEUFT = (
    "Der Assistent beantwortet gerade eine andere Frage — eine zur Zeit. Bitte warten, bis "
    "die Antwort da ist, dann noch einmal fragen.")

#: Der Satz, wenn während einer Frage gerechnet werden soll.
SATZ_RECHNEN_WAEHREND_FRAGE = (
    "Gerade beantwortet der Assistent eine Frage. Sprachmodell und Bildmodell passen nicht "
    "zugleich auf die Grafikkarte — gerechnet werden kann, sobald die Antwort da ist.")

SATZ_SCHON_EIN_LAUF = ("Es läuft schon einer. Zwei Läufe auf derselben Mappe schrieben "
                       "beide in dieselbe Projektdatei — der zweite überschriebe die Bilder "
                       "des ersten.")


def _einstellungen_der_mappe(ordner) -> dict:
    """Die Einstellungen der Mappe, über die sich ein Lauf legt — ``{}``, wenn keine da ist.

    Aus :func:`aiimaging.projekt.oeffne`, wie :func:`_schritte_gesamt` und wie
    :func:`aiimaging.arbeitsgang.rechne` sie liest (``{**mappe, **lauf}``).
    """
    if not ordner:
        return {}
    try:
        return dict(projekt.oeffne(Path(ordner))["projekt"].get("einstellungen") or {})
    except projekt.ProjektError:
        return {}


def _mappenname_aus_kopf(wert) -> str | None:
    """Der Name einer Mappe am Mac aus ``X-Mappe-Am-Mac`` — nur ein kurzer, flacher Name.

    Er geht nur in den Laufzettel (``mappe``), nie in einen Pfad. Was nicht passt, gilt als
    nicht gesagt: Dann bleibt alles wie vor Schritt 3.
    """
    if not isinstance(wert, str):
        return None
    try:
        return mappenpaket.pruefe_kennung(urllib.parse.unquote(wert))
    except mappenpaket.MappenpaketError:
        return None


def _ist_knotenweg(pfad: str) -> bool:
    """Gehört dieser Weg der Knotenansicht? Über die Vorsilbe, mit Grenze.

    ``/knotenwerk`` gehört nicht dazu — ein reiner ``startswith`` hielte es dafür.
    """
    return any(pfad == v or pfad.startswith(v + "/") for v in (WEG_KNOTEN, WEG_BRUECKE))


def lies_formular(inhaltstyp: str, rumpf: bytes) -> dict:
    """Ein ``multipart/form-data``-Rumpf → ``{feldname: (dateiname, bytes)}``.

    Über :func:`aiimaging.knotenweg.teile_formular` — ``cgi`` ist abgekündigt, und ein
    fremdes Paket wäre für ein Formular eine Abhängigkeit.

    Raises:
        knotenweg.KnotenwegError: kein Formular.
    """
    # SEIT DEM 20.10.2026 DER STREAMENDE TEILER (`knotenweg.teile_formular`) — derselbe, mit
    # dem die zwei grossen Wege ihre Datei unmittelbar auf die Platte legen. Der E-Mail-Leser
    # war fuer ein 100-MB-Modell langsam und lief unter der Reihe.
    import io
    return knotenweg.teile_formular(io.BytesIO(rumpf), len(rumpf), inhaltstyp,
                                    hoechstens_feld=len(rumpf) + 1)


#: Die Koepfe, an denen eine weitergeleitete Anfrage erkennbar bleibt. Tailscale Serve setzt
#: ``X-Forwarded-For`` und die ``Tailscale-User-*``-Koepfe; die uebrigen setzen gewoehnliche
#: Weiterleitungen. Ein einziger genuegt.
WEITERLEITUNGS_KOEPFE = ("X-Forwarded-For", "X-Forwarded-Host", "X-Forwarded-Proto",
                         "Forwarded", "Tailscale-User-Login", "Tailscale-User-Name")


def _ueber_weiterleitung(koepfe) -> bool:
    """Trägt die Anfrage einen Kopf, den eine Weiterleitung setzt?"""
    for name in WEITERLEITUNGS_KOEPFE:
        wert = koepfe.get(name) if koepfe is not None else None
        if wert is None and isinstance(koepfe, dict):
            wert = next((v for k, v in koepfe.items() if k.lower() == name.lower()), None)
        if wert:
            return True
    return False


# ============================================================ von welcher Seite kommt das? (A1288)
#
# EINE FREMDE WEBSEITE IM SELBEN BROWSER konnte bis zum 22.12.2026 an jeden POST schicken und
# eine Bildrechnung oder eine Frage an Lot ausloesen. Lesen kann sie die Antwort nicht, aber
# rechnen liess sie. Das Kennwort half nicht: Der Browser haengt die Anmeldung auch an den
# fremden Aufruf. Woher er kommt, sagt der Browser selbst, in `Sec-Fetch-Site` und `Origin`;
# eine Seite kann beide nicht faelschen. Die Mac-App, KosmoOrbit und die Werkzeuge schicken
# keinen davon, fuer sie aendert sich nichts.

def _alle_koepfe(koepfe, name: str) -> list[str]:
    """Jeder Wert dieses Kopfs, ohne auf die Schreibung zu achten. Leer: Er fehlt.

    Alle und nicht der erste: Zwei verschiedene ``Host`` sind keine Angabe, sondern eine Frage,
    welcher gilt.
    """
    return [str(wert).strip() for kopf, wert in (koepfe.items() if koepfe is not None else ())
            if kopf.lower() == name.lower() and wert is not None]


def _ort(text: str, schema: str = "http") -> tuple[str, int] | None:
    """``name[:anschluss]`` → ``(name, anschluss)``, sonst ``None``.

    Ohne Anschluss gilt der des Schemas: Der Browser lässt 80 und 443 weg.
    """
    treffer = re.fullmatch(r"(\[[0-9a-f:.]+\]|[a-z0-9._-]+)(?::([0-9]{1,5}))?", text.lower())
    if treffer is None:
        return None
    return treffer[1], int(treffer[2] or (443 if schema == "https" else 80))


def _von_fremder_seite(koepfe) -> bool:
    """Sagt der Browser, dass eine andere Seite fragt? Fehlen beide Köpfe: nein.

    Über Tailscale Serve steht in ``Host`` und ``Origin`` derselbe Name, die Weiterleitung
    reicht ``Host`` unverändert durch. Verglichen wird darum nur mit ``Host``.
    """
    if any(wert.lower() not in ("same-origin", "none")
           for wert in _alle_koepfe(koepfe, "Sec-Fetch-Site")):
        return True
    rechner = _alle_koepfe(koepfe, "Host")
    for ursprung in _alle_koepfe(koepfe, "Origin"):
        schema, _, ort = ursprung.lower().partition("://")
        gefragt = _ort(rechner[0], schema) if len(rechner) == 1 else None
        if schema not in ("http", "https") or gefragt is None or _ort(ort, schema) != gefragt:
            return True
    return False


def _an_eigene_adresse(koepfe, eigene) -> bool:
    """Steht im ``Host`` genau eine der eigenen Adressen? Der Anschluss zählt nicht mit.

    **Gegen das Umbiegen eines Namens:** Lässt eine fremde Seite ihren eigenen Namen auf
    ``127.0.0.1`` zeigen, hält der Browser unseren Server für ihren, und sie liest mit. In
    ``Host`` steht dann immer noch ihr Name.
    """
    rechner = _alle_koepfe(koepfe, "Host")
    ort = _ort(rechner[0]) if len(rechner) == 1 else None
    return ort is not None and ort[0] in eigene


# ============================================================ der Name des Berichts (A1285)

def berichtsname(ordner) -> str:
    """``Pruefbericht <Mappenname>.pdf`` — gültig unter Windows, macOS und Linux.

    Der Mappenname ist der Ordnername und damit fremder Text. Zeichen, die ein Dateisystem nicht
    annimmt, und alle unsichtbaren (Zeilenumbruch, umgedrehte Schreibrichtung) werden ``_``.
    """
    name = Path(os.path.abspath(ordner)).name or "Mappe"
    name = "".join("_" if z in '"*/:<>?\\|' or not z.isprintable() else z for z in name)
    # 255 Bytes fasst ein Dateiname; 200 lassen Platz für den Rest und ein « (1)» des Browsers.
    name = name.encode("utf-8")[:200].decode("utf-8", errors="ignore")
    return f"Pruefbericht {name}.pdf"


def _als_datei(name: str) -> str:
    """Die Kopfzeile ``Content-Disposition`` (RFC 6266): der Name in ASCII für alte Programme
    und dahinter ganz, kodiert. Beides ist reines ASCII ohne Anführungszeichen."""
    schlicht = "".join(z if z.isascii() and z.isprintable() and z not in '"\\' else "_"
                       for z in name)
    return (f'attachment; filename="{schlicht}"; '
            f"filename*=UTF-8''{urllib.parse.quote(name, safe='')}")


class _AnfrageSteht(Exception):
    """Der Rumpf kam :data:`ANFRAGE_FRIST_S` lang nicht weiter.

    Kein ``OSError``: Den läse mancher Weg als Fehler der Platte."""


class _Platz:
    """Eine offene Verbindung (A1487). ``fest``: angemeldet, sie wird nie beendet, um Platz zu machen."""

    def __init__(self, leitung, adresse=""):
        self.leitung, self.adresse, self.seit = leitung, adresse, time.monotonic()
        self.fest = self.am_rechner = self.beantwortet = self.beendet = False


class _Leitungen:
    """Die offenen Verbindungen beider Server. Kommt eine zu viel, weicht eine ohne Anmeldung.

    Es ist die älteste des Geräts, das am meisten offen hat oder zuletzt verbraucht hat. So hat der
    Besitzer Zeit, sich anzumelden, auch über eine träge verschlüsselte Leitung und neben vielen Adressen,
    die je nur wenige halten (A1571). Über Tailscale kommt jede Anfrage von 127.0.0.1; dort ist es die
    älteste von allen, und sicher ist nur, wer angemeldet ist.
    """

    def __init__(self):
        self._sperre, self._plaetze = threading.Lock(), {}
        self._gemeldet = self._gezaehlt = self._viele_zuletzt = -math.inf
        #: Je Adresse: wie viele Verbindungen zuletzt verbraucht waren, und wann die letzte.
        self._verbraucht: dict = {}
        #: Je Adresse: wann zuletzt eine angemeldete Verbindung endete.
        self._bewaehrt: dict = {}

    def nimm(self, leitung, adresse="") -> None:
        """Einen Platz belegen. Läuft beim Annehmen: Die kurze Pause bremst nur den Andrang."""
        with self._sperre:
            self._plaetze[leitung] = _Platz(leitung, adresse)
            voll = self._wer_weicht() is not None
        if voll:
            time.sleep(LEITUNG_SCHONFRIST_S / LEITUNGEN_HOECHSTENS)
            with self._sperre:
                if platz := self._wer_weicht():      # in der Pause ist vielleicht einer gegangen
                    self._beende(platz)

    def _wer_weicht(self) -> _Platz | None:
        """Die nächste, die Platz macht; ``None``, solange alle Platz haben."""
        fremde = [p for p in self._plaetze.values() if not (p.fest or p.beendet)]
        if len(fremde) <= LEITUNGEN_HOECHSTENS:
            return None
        jetzt, offen = time.monotonic(), collections.Counter(p.adresse for p in fremde)
        bewaehrt = {a for a, zahl in offen.items() if zahl <= BEWAEHRT_HOECHSTENS
                    and jetzt - self._bewaehrt.get(a, -math.inf) < BEWAEHRT_S}
        last = {a: max(0, zahl + self._zuletzt_verbraucht(a, jetzt) - LEITUNGEN_HOECHSTENS // UEBLICHER_TEIL)
                for a, zahl in offen.items()}
        return min(fremde, key=lambda p: (
            p.adresse in bewaehrt,
            -last[p.adresse] - LEITUNG_ALT_ZAEHLT * (jetzt - p.seit >= LEITUNG_ALT_S), p.seit))

    def _zuletzt_verbraucht(self, adresse, jetzt: float) -> int:
        zahl, zuletzt = self._verbraucht.get(adresse, (0, jetzt))
        return max(0, math.ceil(zahl - (jetzt - zuletzt) * VERBRAUCHT_HOECHSTENS / VERBRAUCHT_ZEIT_S))

    def _merke(self, platz: _Platz) -> None:
        """Was von dieser Verbindung für die nächsten ihrer Adresse zählt."""
        jetzt = time.monotonic()
        if platz.fest:
            self._bewaehrt[platz.adresse] = jetzt
        if platz.fest or platz.beantwortet and not platz.beendet:
            return
        if len(self._verbraucht) >= 4096:            # sonst füllt den Speicher, wer Adressen erfindet
            self._verbraucht = {a: w for a, w in self._verbraucht.items() if jetzt - w[1] < 1.0}
        zahl = min(self._zuletzt_verbraucht(platz.adresse, jetzt) + 1, VERBRAUCHT_HOECHSTENS)
        self._verbraucht[platz.adresse] = zahl, jetzt

    def _beende(self, platz: _Platz) -> None:
        platz.beendet = True
        with contextlib.suppress(OSError):
            # Am TLS vorbei: Dessen `shutdown` nähme dem lesenden Faden die Verschlüsselung weg.
            socket.socket.shutdown(platz.leitung, socket.SHUT_RDWR)
        jetzt = time.monotonic()
        if jetzt - self._gemeldet > 60:
            self._gemeldet = jetzt
            _protokoll("Sehr viele offene Verbindungen ohne Anmeldung. Die ältesten werden beendet, "
                       "angemeldete Geräte haben weiter Platz.")
        if jetzt - self._gezaehlt > 1:               # Zählen kostet, und einmal je Sekunde reicht
            self._gezaehlt = jetzt
            self._melde_viele(jetzt)

    def _melde_viele(self, jetzt: float) -> None:
        """Einmal je Andrang. Ein neuer ist es erst nach zehn Minuten Ruhe."""
        adressen = {p.adresse for p in self._plaetze.values() if not p.fest}
        adressen.update(a for a, (_, zuletzt) in self._verbraucht.items() if jetzt - zuletzt < VERBRAUCHT_ZEIT_S)
        if len(adressen) < VIELE_ADRESSEN:
            return
        if jetzt - self._viele_zuletzt > 600:
            _protokoll(f"Die Verbindungen kommen von {len(adressen)} Adressen zugleich. Bis das nachlässt, kann "
                       "eine Anmeldung länger dauern oder erst nach mehreren Versuchen gelingen.")
        self._viele_zuletzt = jetzt

    def platz(self, leitung) -> _Platz | None:
        with self._sperre:
            return self._plaetze.get(leitung)

    def tausche(self, alt, neu) -> bool:
        """Dieselbe Verbindung, jetzt verschlüsselt. ``False``, wenn sie inzwischen beendet ist."""
        with self._sperre:
            platz = self._plaetze.pop(alt)
            platz.leitung = neu
            self._plaetze[neu] = platz
            return not platz.beendet

    def gib(self, leitung) -> None:
        """Vor dem Schliessen. Danach kann :meth:`_beende` keine fremde Verbindung mehr treffen."""
        with self._sperre:
            if platz := self._plaetze.pop(leitung, None):
                self._merke(platz)


class _MitPlatz:
    """Die Annahme für beide Server: Jede Verbindung bekommt einen Platz in :class:`_Leitungen`."""

    daemon_threads = True

    def get_request(self):
        try:
            return super().get_request()
        except OSError:                              # keine Datei mehr frei: nicht sofort wieder fragen
            time.sleep(0.05)
            raise

    def process_request(self, request, client_address):
        self.leitungen.nimm(request, client_address[0])
        super().process_request(request, client_address)

    def shutdown_request(self, request):
        self.leitungen.gib(request)
        super().shutdown_request(request)

    def handle_error(self, request, client_address):
        platz = self.leitungen.platz(request)
        if platz is None or not platz.beendet:       # sonst haben wir sie selbst beendet
            super().handle_error(request, client_address)


class _Rohr(io.RawIOBase):
    """Liest eine Anfrage und zählt dabei die Stille **und** die Gesamtzeit (A1487)."""

    def __init__(self, anfrage):
        self.anfrage = anfrage

    def readable(self) -> bool:
        return True

    def readinto(self, puffer) -> int:
        anfrage = self.anfrage
        rest = anfrage._ende - time.monotonic()
        if rest <= 0:
            raise TimeoutError("Gesamtzeit")
        anfrage.connection.settimeout(min(ANFRAGE_FRIST_S, rest))
        zahl = anfrage.connection.recv_into(puffer)
        platz = anfrage._platz
        if platz is not None:
            if platz.beendet:                        # das Ende kam von uns: Der Kopf ist nicht fertig
                raise TimeoutError("beendet")
            if platz.am_rechner:
                platz.seit = time.monotonic()
        return zahl


class _NurMappen(Exception):
    """Ein gekoppeltes Gerät nannte etwas, das in keiner bekannten Mappe liegt (A1471)."""


#: Was ein gekoppeltes Gerät dann liest. **Ein** Satz, gleich ob dort etwas liegt oder nichts, und
#: ohne den Pfad: Sonst liesse sich die Platte damit abfragen.
SATZ_NUR_MAPPEN = ("Das liegt in keiner bekannten Mappe. Ein gekoppeltes Gerät öffnet nur, was in den "
                   "Mappen am Heim-PC liegt. Öffne die Mappe am Heim-PC selbst, dann findet sie auch "
                   "dieses Gerät.")

#: Diese Einstellungen sind Pfade auf der Platte. Ein gekoppeltes Gerät setzt keine davon, auch nicht
#: auf eine Datei in der Mappe: Zwei sind JSON und nennen selbst wieder Dateien. Die Liste führt die
#: Kette, damit ein neues Feld hier nicht vergessen geht.
PFAD_EINSTELLUNGEN = tuple(feld for felder in kette.EINGABEDATEIEN.values() for feld in felder)


def _kameraname_mangel(name: str, nummer: int) -> str | None:
    """Der Satz zu :func:`kosmo_szene.kameraname_mangel`. Er nennt die Nummer, nie den Namen (A1471)."""
    grund = kosmo_szene.kameraname_mangel(name)
    return grund and (f"Der Name der {nummer}. Kamera {grund}. Benenne sie um und schick den Auftrag "
                      f"noch einmal.")


def _liegt_in(datei: Path, ordner: Path) -> bool:
    """Liegt diese Datei in diesem Ordner, auch nachdem jeder Verweis aufgelöst ist?"""
    try:
        return datei.resolve().is_relative_to(ordner.resolve())
    except (OSError, RuntimeError, ValueError):
        return False


def _dauer(sekunden: float) -> str:
    """«25 s» oder «5 Minuten», aufgerundet."""
    return f"{math.ceil(sekunden)} s" if sekunden <= 120 else f"{math.ceil(sekunden / 60)} Minuten"


class Flaeche(BaseHTTPRequestHandler):
    """Übersetzt Anfragen in Bibliotheksaufrufe. Mehr tut sie nicht."""

    ordner: Path | None = None
    kennwort: str | None = None
    #: Unter welchen Namen dieser Server ohne Kennwort antwortet (A1288). Gesetzt in
    #: :func:`baue_server`, dem einzigen Weg, auf dem :func:`main` einen Server baut; erst dort
    #: steht die Adresse fest. ``None`` heisst: kein gebauter Server, nichts zu vergleichen.
    eigene_adressen: frozenset | None = None
    #: Wohin die Aufträge der Knotenansicht kommen (siehe ``aiimaging.knotenweg``).
    ablage: Path | None = None
    #: Die Mappe, in der die Ablage liegt; ``None``, wenn sie ausdrücklich genannt ist (A1586).
    ablage_in: Path | None = None
    #: Die offene Kopplung fuer das erste Verbinden, oder ``None``.
    #:
    #: Sie liegt auf der KLASSE und nicht in einer Anfrage: Alle Anfragen teilen sie
    #: sich, und genau das ist gewollt — der Versuchszaehler ist nur dann eine Schranke,
    #: wenn er fuer alle derselbe ist. *Ein Zaehler je Verbindung zaehlt nichts.*
    #:
    #: Gesetzt beim Start (``--kopplung``) **oder zur Laufzeit** ueber
    #: ``POST /api/kopplung`` (seit 01.10.2026) — dann auf der Klasse des Servers und
    #: **nur unter der Reihe**, wie jeder Weg, der sie liest.
    kopplung_offen = None
    #: Ob die offene Zahl über ``POST /api/kopplung`` (Mac-App) kam — dann sagt die
    #: Ablehnung, dass es eine neue am Mac gibt, nicht an der HomeStation.
    kopplung_vom_mac = False
    #: Ob die offene Zahl sich ein Mac über ``POST /api/kopplung/anfordern`` **selbst**
    #: angefordert hat (Entscheid 83) — dann gelten fünf Minuten und drei Versuche, und die
    #: Ablehnung schickt ihn an «Neue Zahl anfordern».
    kopplung_angefordert = False
    #: Die zuletzt auf der Seite geöffnete Mappe (``/api/projekt?ordner=``) — die Knotenansicht
    #: ohne ``?ordner=`` zeigt sie (Entscheid 85 B, 14.10.2026: die Mac-App öffnet zuerst die
    #: Knoten). Auf der Klasse, weil jede Anfrage ein neues Objekt ist.
    zuletzt_geoeffnet = None
    #: Jede Mappe, die seit dem Start am Rechner selbst geöffnet wurde (A1471).
    am_rechner_geoeffnet = frozenset()
    #: Die offene Mappe, wenn sie am Rechner selbst geöffnet wurde. Nur von ihr und von der Mappe beim
    #: Start zählen auch die Nachbarn als bekannt: Was ein Gerät öffnet, gibt nichts daneben frei (A1530).
    zuletzt_am_rechner = None
    #: Das Laden einer Datei am Modell-Knoten (Entscheid 90): der Stand des letzten oder
    #: laufenden, oder ``None``. Auf der Klasse wie ``zuletzt_geoeffnet`` — und nur EINES zur
    #: Zeit: Zwei Umwandlungen, die beide eine Mappe anlegen oder ersetzen, gäben zwei Stände.
    modell_laden = None
    #: Die offene Rückfrage «gleicher Name, anderer Inhalt» (A1339), oder ``None``. Die Datei liegt
    #: solange in einem Zwischenordner. Gelesen und gesetzt wird sie **nur unter der Reihe**, den
    #: Ordner räumt danach :func:`_raeume_rueckfrage` (A1428).
    modell_frage = None
    #: Mappenordner → zufälliges Kennzeichen, das die Ansicht statt des Pfads nennt (A1423).
    orte: dict[str, str] = {}
    #: Kennzeichen aus dem Ordner gerechnet → Ordner, für das Sichern des Graphen (A1511).
    plaetze: dict[str, str] = {}
    #: Der Faden, in dem das Laden läuft (für die Proben, die auf sein Ende warten).
    modell_faden = None
    #: Wann zuletzt eine Zahl angefordert und erzeugt wurde, auf der stetigen Uhr — für die
    #: Drossel (``kopplung.naechste_anforderung_in``). Auf der Klasse wie die Kopplung: Eine
    #: Drossel je Verbindung drosselte nichts.
    kopplung_angefordert_um = None
    #: Wie viele angeforderte Zahlen seit der letzten gebrauchten kamen (``kopplung.drossel_nach``).
    kopplung_ungenutzt = 0
    #: Wann zuletzt eine Zahl ausgegeben wurde, gleich wem (``kopplung.ungenutzt_nach``, A1482).
    kopplung_ausgegeben_um = None
    #: Der lange Schlüssel des Besitzers, neben der Zahl und unabhängig von ihr (A1482).
    schluessel_offen = None
    #: Zählt die Aufrufe, die einen Link verlangen, in der Reihenfolge ihres Eintreffens, und die Nummer
    #: dessen, der den letzten bekam: Ein Aufruf, der an Tailscale hing, überholt keinen späteren (A1699).
    linkaufrufe = itertools.count(1)
    letzter_linkaufruf = 0
    #: Die letzten verbrauchten Schlüssel. Auch nach einem neuen Link sagt der Stand noch, dass sich mit
    #: dem vorigen ein Gerät verbunden hat (A1699).
    schluessel_verbraucht: tuple = ()
    #: Wann das Fenster zuletzt «gerade gilt nichts» sagte (:meth:`_nichts_offen`, A1529).
    nichts_offen_gemeldet_um = None
    #: Der Anschluss des Hauptservers, auf den Tailscale Serve weiterleitet.
    hauptanschluss = None
    #: Adresse und Fingerabdruck des Zuhörers im Heimnetz, wenn es ihn gibt (``--heimnetz``).
    zugang_im_heimnetz = None
    #: Womit der Link zum Koppeln beginnt, vor der Reihe gesucht (:meth:`_suche_adresse`).
    _anfang = None, ""
    #: Der wievielte Aufruf für einen Link diese Anfrage ist.
    _linkaufruf = 0
    #: Der schon gelesene Rumpf dieser Anfrage, oder ``None`` (:meth:`_lies_rumpf_voraus`).
    _rumpf = None
    #: Ob die Kopfzeilen da sind. Danach meldet eine Frist der Leitung keine halbe Anfrage mehr.
    _kopf_da = False
    #: Die Zeitgrenze der Leitung, wie der Server sie übergab: Sie gilt wieder beim Antworten.
    _frist_der_leitung = None
    #: Der Platz dieser Verbindung und wann die Anfrage da sein muss (A1487).
    _platz: _Platz | None = None
    _ende = math.inf
    #: Wie eine angeforderte Zahl am Heim-PC erscheint — ``zeige(kopplung)``. ``None`` heisst
    #: nur im Fenster (:func:`zeige_zahl_im_fenster`); :func:`baue_server` setzt mit
    #: ``mitteilung=True`` die Fassung, die zusätzlich eine Mitteilung am Bildschirm zeigt.
    #: Die Proben setzen eine Attrappe — am Heim-PC soll keine Probe Mitteilungen aufpoppen
    #: lassen.
    zeige_zahl = None
    #: Das Sprachmodell des Assistenten (``aiimaging.assistent.Ollama``), gesetzt mit
    #: ``--assistent-adresse``/``--sprachmodell`` — oder ``None``: dann nimmt der Kern
    #: Adresse und Modell bei jeder Anfrage aus der Umgebung (oder die Vorgaben).
    sprachmodell = None
    #: Ob das Kennwort aus `--kennwort-datei` kommt (Dienstbetrieb) — dann sagt die Tür,
    #: dass es dort steht, und nicht «im Fenster» (siehe :func:`satz_nicht_angemeldet`).
    kennwort_in_datei: bool = False
    #: Wohin das Gerätebuch geschrieben wird (``geraete.json`` neben der Kennwortdatei), oder
    #: ``None``: nur im Arbeitsspeicher. Das Buch selbst liegt je Server auf der Klasse
    #: (``_geraetebuch``), angelegt beim ersten Gebrauch.
    geraetebuch_datei: Path | None = None
    #: Das Gerätebuch wird auch von den Wegen nebenher (:data:`WEGE_NEBENHER`) berührt —
    #: darum eine eigene kleine Sperre, nicht die Reihe.
    geraete_sperre = threading.Lock()
    sys_version = ""
    #: **Die Reihe** (01.10.2026): Seit der Server Anfragen in eigenen Fäden bedient
    #: (``ThreadingHTTPServer``), gehen alle Wege ausser :data:`WEGE_NEBENHER` trotzdem
    #: **hintereinander** — unter dieser einen Sperre. Kopplungszähler, Eingangsbuch,
    #: Laufstart und Projektdatei waren für einen Server gebaut, der eine Anfrage nach der
    #: anderen nimmt; unter der Reihe bleibt das wahr, und keiner davon muss neu gedacht
    #: werden. *Was nebeneinander laufen darf, wird einzeln freigegeben, nicht alles auf
    #: einmal.* Sie liegt auf der Klasse, damit alle Anfragen dieselbe teilen.
    reihe = threading.Lock()
    #: Eine Frage an den Assistenten zur Zeit. Genommen wird sie **unter der Reihe**,
    #: zusammen mit dem Blick auf den Laufstand — so kann zwischen «läuft ein Lauf?» und
    #: «die Frage beginnt» kein Lauf starten, und umgekehrt.
    frage_laeuft = threading.Lock()
    #: Ein Bericht zur Zeit (A1285): Jeder hält die Bilder seiner Mappe entpackt im Speicher.
    #: Wer danach kommt, wartet und bekommt seinen; der übrige Server wartet nicht mit.
    bericht_laeuft = threading.Lock()

    @property
    def server_version(self) -> str:
        """Der Kopf ``Server`` jeder Antwort — der Name aus :data:`NAME`, nicht fest
        eingeschrieben (Durchsicht der Welle 2, 22.09.2026). Eine Eigenschaft statt eines
        Klassenfelds, weil :data:`NAME` erst weiter unten in dieser Datei entsteht."""
        return NAME

    # ------------------------------------------------------------------- die Tuer
    def _darf_herein(self) -> bool:
        """Jede Anfrage geht hier durch — **auch die nach der Seite selbst.**

        Eine Anmeldung, die nur die Daten schützt und die Seite freigibt, schützt nichts:
        Die Seite fragt die Daten ja gerade ab. *Eine Tür, die nur einen von zwei Wegen
        bewacht, ist keine Tür.*
        """
        # UEBER EINE WEITERLEITUNG NIE OHNE KENNWORT (Befund auf-20261001-213, 01.10.2026).
        #
        # Ohne Kennwort laesst die Tuer jeden herein — das war fuer `127.0.0.1` gedacht, wo
        # nur diese Maschine fragt. Hinter einer Weiterleitung (Tailscale Serve, wie sie
        # KosmoOrbit benutzt) kommt aber JEDE Anfrage von `127.0.0.1`, auch die eines
        # fremden Geraets im eigenen Tailscale-Netz. Woran sie erkennbar bleibt: an den
        # Koepfen, die eine Weiterleitung setzt. Traegt eine Anfrage einen davon und ist
        # kein Kennwort verlangt, bleibt die Tuer zu — mit dem Satz, was zu tun ist.
        #
        #     *Eine Adresse sagt, woher die Leitung kommt, nicht wer am anderen Ende sitzt.*
        weg = urllib.parse.urlparse(self.path).path
        # DIE FREMDE SEITE ZUERST (A1288), vor Anmeldung und Kopplung: Auch die Wege, die ohne
        # Kennwort offen sind, loesen etwas aus, und eine 401 oeffnete ihr ein Anmeldefenster.
        # Der Bericht ist ein GET, rechnet aber: Auch ihn bestellt nur die eigene Seite (A1285).
        if (self.command == "POST" or weg == WEG_BERICHT) and _von_fremder_seite(self.headers):
            self._fehler(f"Diese Anfrage kam von einer anderen Webseite. {NAME} nimmt Aufträge "
                         f"nur von der eigenen Seite an: Öffne {NAME} in einem eigenen Tab und "
                         f"starte dort.", 403)
            return False
        # DAS HALLO VOR ALLEM ANDEREN (Entscheid 83, 13.10.2026): Es traegt kein Geheimnis
        # und keinen Rechnernamen, nur «hier ist ein Visbox-Heim-PC» — der Mac erkennt daran
        # bei der Suche, wen er vor sich hat, auch hinter einer Weiterleitung ohne Kennwort.
        if self.command == "GET" and weg == WEG_HALLO:
            return True
        # DER DIREKTE WEG DES IPAD ENDET (Entscheid 118a, 21.10.2026): Ein iPad spricht nur
        # noch ueber den Mac (dessen Vermittlung setzt `X-Geraet-Weg: mac`). Kommt es direkt,
        # bekommt es 410 mit dem Satz, was zu tun ist — vor Anmeldung und Kopplung, damit auch
        # ein altes Koppeln direkt am Heim-PC nicht mehr geht. Ohne Geraetekopf (Mac-App,
        # Visbox-Seite, KosmoOrbit, Werkzeuge der HomeStation) aendert sich nichts.
        # Es steht auch vor der Host-Regel: Ueber Tailscale ohne Kennwort las es sonst den Satz
        # zur Weiterleitung, der erst im zweiten Schritt zum Mac fuehrt (A1285).
        if geraetebuch.direkt_vom_ipad(self._kopf(KOPF_GERAET), self._kopf(KOPF_WEG)):
            self._fehler(geraetebuch.SATZ_DIREKT_BEENDET, 410)
            return False
        # OHNE KENNWORT NUR UNTER DER EIGENEN ADRESSE (A1288), auch beim Lesen. Das Hallo oben ist
        # ausgenommen: Der Mac findet damit einen Heim-PC unter dessen Tailscale-Namen. Eine
        # weitergeleitete Anfrage bekommt den Satz, der dort weiterhilft.
        if (self.kennwort is None and self.eigene_adressen is not None
                and not _an_eigene_adresse(self.headers, self.eigene_adressen)):
            if _ueber_weiterleitung(self.headers):
                self._fehler_weiterleitung()
            else:
                self._fehler(f"Unter dieser Adresse antwortet {NAME} ohne Kennwort nicht. Öffne "
                             f"http://127.0.0.1:{self.server.server_address[1]} an dem Rechner, "
                             f"auf dem {NAME} läuft, oder starte den Server mit "
                             f"--kennwort-erzeugen.", 403)
            return False
        if self.kennwort is None and _ueber_weiterleitung(self.headers):
            self._fehler_weiterleitung()
            return False
        if pruefe_anmeldung(self.headers.get("Authorization"), self.kennwort):
            # ANGEMELDET: Sagt die Anfrage, sie komme von einem iPad, steht das im Gerätebuch
            # (nur mit Kennwort — ohne Kennwort sagt eine Anmeldung nichts).
            if self.kennwort:
                self._vermerke_geraet()
            return True

        # DER EINE WEG, DER UNANGEMELDET DURCHDARF — und er ist der Weg HINEIN.
        #
        # Ohne ihn gaebe es kein erstes Verbinden: Wer das Kennwort noch nicht hat, kommt
        # an nichts heran, was es ihm geben koennte. Die Oeffnung ist darum so eng wie
        # moeglich gefasst und an vier Bedingungen gebunden:
        #
        #   1. nur dieser eine Pfad,
        #   2. nur POST — ein Aufruf aus der Adresszeile erreicht ihn nicht,
        #   3. nur, solange eine Kopplung offen ist (ohne `--kopplung` gibt es sie nicht),
        #   4. und was dahinter liegt, zaehlt jeden Versuch (`aiimaging.kopplung`).
        #
        # *Eine Tuer, die man zum Hereinkommen braucht, laesst sich nicht abschaffen —
        # aber sie laesst sich auf die Breite eines Menschen bringen.*
        #
        # «OFFEN» HEISST: ES GILT (A1529). Vorher genuegte, dass seit dem Start einmal etwas offen
        # war. Danach nahm dieser Weg bis zum Neustart Anfragen an und schrieb zu jeder eine Zeile.
        if self.command == "POST" and weg == WEG_VERBINDEN:
            if self._etwas_gilt():
                return True
            if self.kopplung_offen is not None or type(self).schluessel_offen is not None:
                self._nichts_offen()
                return False
        # DIE ZWEITE OEFFNUNG, und sie fuehrt zur ersten (Entscheid 26, 22.09.2026): die
        # Koppelseite fuer einen Browser, der das Kennwort noch nicht hat. Ohne sie haette
        # die Webflaeche kein erstes Verbinden — der Browser fragt nach einem Kennwort, das
        # er nur ueber `WEG_VERBINDEN` bekommt, und dorthin fuehrt ihn nichts.
        #
        # Enger als die erste: nur GET, nur genau dieser Pfad, und nur, solange die Zahl
        # wirklich noch gilt (`kopplung.stand` sagt «offen»). Eine verbrauchte oder
        # abgelaufene Kopplung zeigt keine Seite mehr, auf der man eine tote Zahl eingibt.
        # Die Seite selbst traegt keine Daten — nur ein Zahlenfeld.
        if (self.command == "GET"
                and urllib.parse.urlparse(self.path).path == WEG_KOPPELN
                and self._etwas_gilt()):
            return True
        # DIE DRITTE OEFFNUNG (Entscheid 83, 13.10.2026): Der Mac fordert eine Zahl an, die
        # AM BILDSCHIRM DES HEIM-PC erscheint. Er bekommt sie nicht zurueck — wer sie kennt,
        # sitzt dort oder hat sie dort abgelesen. Nur POST, nur dieser Pfad; gedrosselt
        # (eine neue Zahl je 30 s) in `_kopplung_anfordern`.
        if self.command == "POST" and weg == WEG_KOPPLUNG_ANFORDERN:
            return True
        # DER NAME AUS `NAME`, in Satz und Bereich (Durchsicht der Welle 2, 22.09.2026):
        # Hier stand «Visbox» fest — die Stelle, die beim Umbenennen niemand findet.
        roh = json.dumps({"fehler": satz_nicht_angemeldet(self.kennwort_in_datei)},
                         ensure_ascii=False).encode("utf-8")
        self.send_response(401)
        # DER BROWSER FRAGT ERST, WENN ER DAS HIER SIEHT. Ohne diesen Kopf bekaeme der
        # Benutzer eine Fehlermeldung statt eines Anmeldefensters.
        self.send_header("WWW-Authenticate", f'Basic realm="{_bereich()}", charset="UTF-8"')
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(roh)))
        self.end_headers()
        self.wfile.write(roh)
        return False

    def _fehler_weiterleitung(self) -> None:
        self._fehler(
            f"Diese Anfrage kam über eine Weiterleitung (z. B. Tailscale Serve). So ist "
            f"{NAME} nur mit Kennwort erreichbar — den Server mit --kennwort-erzeugen "
            f"starten und Benutzer und Kennwort aus seinem Fenster nehmen.", 403)

    # ------------------------------------------------- was ein gekoppeltes Gerät öffnen darf (A1471)
    def _am_rechner(self) -> bool:
        """Kommt die Anfrage von diesem Rechner selbst? Sonst von einem gekoppelten Gerät.

        Es entscheidet die Leitung, nicht was die Anfrage von sich sagt: Im Heimnetz und über eine
        Weiterleitung ist es immer ein Gerät. Tailscale Serve setzt die Köpfe selbst, ein Gerät
        kann sie nicht weglassen.
        """
        gegenueber = getattr(self, "client_address", None)
        # Ohne Gegenüber gibt es keine Leitung: So rufen nur die Proben einen Weg direkt auf.
        if (_ueber_weiterleitung(getattr(self, "headers", None))
                or hasattr(getattr(self, "server", None), "heimnetz_zugang")):
            return False
        if gegenueber is None:
            return True
        return (gegenueber[0].startswith("127.")
                or gegenueber[0] == self.connection.getsockname()[0])

    @classmethod
    def _offene_mappen(cls) -> dict:
        """Wovon Liste, Paket und Freigabe ausgehen (:func:`aiimaging.mappenpaket.mappen_am_heim`)."""
        return {"start": cls.ordner, "zuletzt": cls.zuletzt_am_rechner, "offen": cls.zuletzt_geoeffnet}

    @classmethod
    def _merke_offene(cls, mappe, am_rechner: bool) -> None:
        """Diese Mappe ist jetzt die zuletzt geöffnete, am Rechner auf Dauer auch für die Geräte bekannt (A1471)."""
        cls.zuletzt_geoeffnet = str(mappe)
        cls.zuletzt_am_rechner = str(mappe) if am_rechner else None
        if am_rechner:
            cls.am_rechner_geoeffnet |= {str(Path(mappe).resolve())}

    def _bekannte_mappen(self) -> list[Path]:
        """Die Mappen, die auch «An den Mac holen» zeigt, und jede, die seit dem Start des Servers
        am Rechner selbst geöffnet wurde."""
        klasse = type(self)
        return (mappenpaket._orte(rueckfall=mappenpaket._rueckfall(), **klasse._offene_mappen())
                + [Path(m) for m in sorted(klasse.am_rechner_geoeffnet)])

    def _in_bekannter_mappe(self, datei, *weitere) -> bool:
        """Liegt diese Datei in einer bekannten Mappe (oder in einem der Ordner ``weitere``)?"""
        return isinstance(datei, str) and any(
            _liegt_in(Path(datei), ordner) for ordner in (*self._bekannte_mappen(), *weitere))

    def _bekannte_mappe(self, ordner) -> Path:
        """Die bekannte Mappe an diesem Ort.

        Zurück kommt sie so, **wie der Heim-PC sie nennt**. Ein Umweg über einen Verweis würde
        sonst zur zuletzt geöffneten, und deren Nachbarn gälten dann auch als bekannt.
        """
        try:
            gemeint = Path(ordner).resolve()
            for mappe in self._bekannte_mappen():
                if mappe.resolve() == gemeint:
                    return self._ohne_verweis_hinaus(mappe)
        except (OSError, RuntimeError, TypeError, ValueError):
            pass
        raise _NurMappen

    def _ohne_verweis_hinaus(self, mappe: Path) -> Path:
        """Diese Mappe, wenn die Dateien, die sie ausmachen, wirklich in ihr liegen."""
        if not all(_liegt_in(mappe / name, mappe)
                   for name in (projekt.PROJEKTDATEI, knotenweg.GRAPH_DATEI)):
            raise _NurMappen
        return mappe

    def _nur_mappen_lesen(self, weg):
        """Die Adresse einer Leseanfrage, ``ordner`` darin geprüft. Am Rechner unverändert.

        **An einer Stelle für alle Wege** (:meth:`_lies`, :meth:`_handeln`): Ein neuer Weg, der
        einen Ordner nimmt, ist damit schon geprüft.
        """
        frage = urllib.parse.parse_qs(weg.query)
        felder = [f for f in ("ordner", "weiter") if f in frage]      # «weiter»: noch einmal laden (A1406)
        if not felder or self._am_rechner():
            return weg
        for feld in felder:
            frage[feld] = [str(self._bekannte_mappe(o)) for o in frage[feld]]
        return weg._replace(query=urllib.parse.urlencode(frage, doseq=True))

    def _nur_mappen_schreiben(self, wunsch, weg: str):
        """Dasselbe für den Rumpf eines POST, dazu die zwei anderen Orte, an denen ein Pfad steht:
        ``modell`` beim Anlegen und :data:`PFAD_EINSTELLUNGEN`. Der vierte steht in der Szene eines
        Auftrags (:meth:`_szene_nur_aus_mappen`)."""
        if not isinstance(wunsch, dict) or self._am_rechner():
            return wunsch
        if wunsch.get("ordner"):
            wunsch = {**wunsch, "ordner": str(self._bekannte_mappe(wunsch["ordner"]))}
        einstellungen = wunsch.get("einstellungen")
        if isinstance(einstellungen, dict) and any(
                einstellungen.get(feld) is not None for feld in PFAD_EINSTELLUNGEN):
            raise _NurMappen
        if (weg == WEG_ANLEGEN and wunsch.get("modell")
                and not self._in_bekannter_mappe(wunsch["modell"])):
            raise _NurMappen
        return wunsch

    def _szene_nur_aus_mappen(self, szene, ablage: Path) -> None:
        """Was in der Szene eines Auftrags zum Pfad wird, bleibt bei einem Gerät in den Mappen.

        Die Umgebung (``context``) nennt Dateien mit Pfad: Es gelten nur solche aus einer bekannten
        Mappe oder aus der Auftragsablage. Und aus dem **Namen einer Kamera** macht der Abholer den
        Ordner ihrer Bilder: Mit ``../`` oder einem ganzen Pfad schriebe er anderswohin.
        """
        if not isinstance(szene, dict) or self._am_rechner():
            return
        kameras = szene.get("cameras")
        for nummer, kamera in enumerate(kameras if isinstance(kameras, list) else (), 1):
            name = kamera.get("name") if isinstance(kamera, dict) else None
            mangel = _kameraname_mangel(str(name), nummer) if name else None
            if mangel:
                raise knotenweg.KnotenwegError(mangel)
        umgebung = szene.get("context")
        if not isinstance(umgebung, dict):
            return
        for feld in ("ply", "verortung"):
            if umgebung.get(feld) and not self._in_bekannter_mappe(umgebung[feld], ablage):
                raise _NurMappen

    def _modell_darf_hinaus(self, glb: Path, ordner) -> bool:
        """Führt das Modell über einen **Verweis** aus der Mappe, geht es an kein Gerät.

        Nennt die Projektdatei selbst einen Ort ausserhalb, ist das in Ordnung: Eine glb wird beim
        Anlegen nicht kopiert, und angelegt wird mit einem solchen Ort nur am Rechner.
        """
        glb, ordner = Path(os.path.abspath(glb)), Path(os.path.abspath(ordner))
        if self._am_rechner() or not glb.is_relative_to(ordner) or _liegt_in(glb, ordner):
            return True
        self._fehler("Das Modell dieser Mappe ist ein Verweis auf eine Datei ausserhalb und geht "
                     "darum an kein gekoppeltes Gerät. Lade es am Heim-PC neu in die Mappe.", 404)
        return False

    @contextlib.contextmanager
    def _in_der_reihe(self):
        """In der Reihe arbeiten und die Antwort **erst danach** hinausgeben (A1471).

        Nimmt ein Gerät seine Antwort nicht ab, blieb der Server beim Senden stehen und die Reihe
        gesperrt. Im WLAN genügten 0,1 MB. Jetzt wartet nur diese eine Anfrage.
        """
        leitung, self.wfile = self.wfile, io.BytesIO()
        try:
            # Wer Platz machen musste, wartet nicht weiter: Er hielte sonst seine Datei (A1487).
            while not Flaeche.reihe.acquire(timeout=0.05 if self._verdraengbar() else -1):
                if self._beendet():
                    raise _AnfrageSteht
            try:
                yield
            finally:
                Flaeche.reihe.release()
        finally:
            antwort, self.wfile = self.wfile.getvalue(), leitung
            # In Stücken: Die Frist im Heimnetz (HEIMNETZ_FRIST_S) gilt je Schreibvorgang.
            for ab in range(0, len(antwort), 1024 * 1024):
                leitung.write(antwort[ab:ab + 1024 * 1024])

    def _kopplung_gilt(self) -> bool:
        """Ob gerade eine Zahl gilt — nicht nur, ob es eine Kopplung gibt."""
        offen = type(self).kopplung_offen
        return offen is not None and kopplung.stand(offen) == kopplung.STAND_OFFEN

    def _etwas_gilt(self) -> bool:
        """Ob sich gerade ein Gerät verbinden kann, mit der Zahl oder mit dem Schlüssel."""
        return self._kopplung_gilt() or kopplung.schluessel_gilt(type(self).schluessel_offen)

    def _satz_zur_zahl(self) -> str:
        """Was ein Gerät hört, dessen Zahl nicht gilt: wo es die nächste holt, nicht was falsch war."""
        return (kopplung.SATZ_FUER_DEN_MAC_ANGEFORDERT if type(self).kopplung_angefordert else
                kopplung.SATZ_FUER_DAS_GERAET_VOM_MAC if type(self).kopplung_vom_mac else
                kopplung.SATZ_FUER_DAS_GERAET)

    def _nichts_offen(self) -> None:
        """Schon an der Tür: Es gilt nichts mehr. Den Rumpf wertet niemand aus, und ins Fenster kommt
        höchstens eine Zeile je Minute, gleich wie oft jemand fragt (A1529)."""
        klasse, jetzt = type(self), time.monotonic()
        if klasse.nichts_offen_gemeldet_um is None or jetzt - klasse.nichts_offen_gemeldet_um >= 60:
            klasse.nichts_offen_gemeldet_um = jetzt
            print("  Verbinden abgelehnt: Gerade gilt weder eine Zahl noch ein Link.")
        self._sende({"verbunden": False, "satz": SATZ_NICHTS_OFFEN if klasse.schluessel_offen
                     else self._satz_zur_zahl()}, 403)

    # -------------------------------------------------------------- kleine Handgriffe
    def _sende(self, nutzlast: dict, code: int = 200) -> None:
        # EIN HALBES ZEICHEN aus einer Mappe reisst keine Antwort ab, wo immer es steht (A1484).
        roh = json.dumps(nutzlast, ensure_ascii=False, indent=2).encode("utf-8", "replace")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(roh)))
        self.end_headers()
        self.wfile.write(roh)

    def _fehler(self, satz: str, code: int = 400) -> None:
        """Ein Fehlschlag ist ein **Satz**, kein Zustandscode.

        Wer einen Stacktrace liest, hört auf; wer einen Satz liest, weiss, woran er ist.
        Der Satz kommt aus der Bibliothek — sie hat ihn für einen Menschen geschrieben.
        """
        ursache = getattr(sys.exc_info()[1], "__cause__", None)
        if isinstance(ursache, (OSError, ValueError)):
            _protokoll(f"{satz} Ursache: {type(ursache).__name__}: {ursache}")
        self._sende({"fehler": satz}, code)

    def _dateifehler(self, fehler: OSError, davor: str = "") -> None:
        """Die Platte hat nicht mitgemacht: eine Antwort statt einer abgerissenen Verbindung."""
        _protokoll(f"{type(fehler).__name__}: {fehler}")
        self._fehler(davor + satz_dateifehler(fehler.errno), 500)

    def send_response(self, code, message=None) -> None:
        """Wer eine Antwort bekommt, auch eine Absage, hat nicht gedrängelt (A1571)."""
        if self._platz is not None:
            self._platz.beantwortet = code != 408    # 408: Die Anfrage kam nie ganz
        super().send_response(code, message)

    def end_headers(self) -> None:
        """**Keine fremde Seite zeigt diese Fläche in einem Rahmen** (A1285): Ein Klick in einem
        unsichtbaren Rahmen käme für den Browser von der eigenen Seite, und die Sperre aus A1288
        griffe nicht. Hier, weil jede Antwort hier durchkommt, auch die der Basisklasse. Die
        eigene Seite darf sich einbetten, sie könnte ohnehin alles, was der Rahmen kann."""
        self.send_header("X-Frame-Options", "SAMEORIGIN")
        self.send_header("Content-Security-Policy", "frame-ancestors 'self'")
        super().end_headers()

    def log_message(self, format, *args):           # noqa: A002 — Signatur der Basisklasse
        """Still. Eine Oberfläche, die bei jedem Klick eine Zeile ins Terminal schreibt,
        macht das Terminal unbrauchbar für das, wofür man es offen hat."""

    # --------------------------------------------------------- die halbe Anfrage (A1470)
    def setup(self) -> None:
        """Ab hier zählt die Zeitgrenze, auch für die Kopfzeilen."""
        super().setup()
        self._frist_der_leitung = self.connection.gettimeout()
        self.connection.settimeout(ANFRAGE_FRIST_S)
        leitungen = getattr(self.server, "leitungen", None)     # ein fremder Server hat keine
        self._platz = leitungen and leitungen.platz(self.connection)
        self._ende = time.monotonic() + ANFRAGE_GESAMT_S
        self.rfile.close()
        self.rfile = io.BufferedReader(_Rohr(self), 65536)

    def log_error(self, format, *args):             # noqa: A002 — Signatur der Basisklasse
        """Die Basisklasse meldet hier den Kopf, der nicht fertig kam. Eine Leitung, auf der noch gar
        nichts stand, ist keine Anfrage: Browser öffnen solche auf Vorrat."""
        if (args and isinstance(args[0], TimeoutError) and not self._kopf_da
                and getattr(self, "raw_requestline", None) and not self._beendet()):
            _protokoll(f"Eine Anfrage {self._warum_beendet()}")

    def _beendet(self) -> bool:
        """Musste diese Verbindung einer neueren Platz machen?"""
        return self._platz is not None and self._platz.beendet

    def _verdraengbar(self) -> bool:
        return self._platz is not None and not self._platz.fest

    def finish(self) -> None:
        try:
            super().finish()
        finally:                    # Anfrage und Rohr halten einander, der Rumpf bliebe im Speicher
            self.rfile, self._rumpf = io.BytesIO(), None

    def _warum_beendet(self) -> str:
        return ("kam nicht vollständig an und wurde " + (
            "beendet, weil sie zu lange brauchte." if time.monotonic() >= self._ende
            else f"nach {ANFRAGE_FRIST_S:g} s ohne Fortschritt beendet."))

    @contextlib.contextmanager
    def _mit_zeitgrenze(self):
        """Solange aus der Leitung gelesen wird: Steht sie still, kommt :class:`_AnfrageSteht`."""
        leitung = getattr(self, "connection", None)
        if leitung is None:                          # eine Anfrage ohne Leitung (Proben)
            yield
            return
        leitung.settimeout(ANFRAGE_FRIST_S)
        self._ende = time.monotonic() + ANFRAGE_GESAMT_S + self._rumpflaenge() / LANGSAMSTES_LADEN
        try:
            yield
        except TimeoutError as fehler:
            raise _AnfrageSteht from fehler
        finally:
            leitung.settimeout(self._frist_der_leitung)

    def _rumpflaenge(self) -> int:
        try:
            return max(0, int(self.headers.get("Content-Length") or 0))
        except ValueError:
            return 0

    def _sichere_platz(self) -> None:
        """Der Kopf ist da: Ist sie angemeldet, behält diese Verbindung ihren Platz (A1487).

        Hier und nicht erst an der Tür, denn dorthin wartet sie vielleicht in der Reihe. Ohne Kennwort
        ist niemand angemeldet; am eigenen Rechner zählt dann, dass sie vorankommt.
        """
        platz = self._platz
        if platz is None:
            return
        if self.kennwort:
            platz.fest = pruefe_anmeldung(self.headers.get("Authorization"), self.kennwort)
        elif not _ueber_weiterleitung(self.headers):
            platz.am_rechner, platz.fest = True, not self._rumpflaenge()

    def _nimm_rumpf(self, laenge: int) -> bytes:
        """Der Rumpf: schon vor der Reihe gelesen, sonst jetzt."""
        if self._rumpf is not None:
            return self._rumpf
        with self._mit_zeitgrenze():
            return self.rfile.read(laenge)

    def _lies_rumpf_voraus(self, weg: str) -> None:
        """Den Rumpf lesen, **bevor** die Anfrage in die Reihe geht: Bleibt er aus, wartet nur sie.

        Was der Weg gar nicht liest (falsche Länge, zu gross, unbekannter Knotenweg), bleibt
        ungelesen; die Antwort darauf gibt er selbst.
        """
        try:
            laenge = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            return
        hoechstens = laenge
        if weg in (WEG_VERBINDEN, WEG_KOPPLUNG_ANFORDERN):
            hoechstens = VERBINDEN_HOECHSTENS
        elif weg == WEG_KNOTEN_GRAPH:
            hoechstens = knotenweg.GRAPH_HOECHSTENS
        elif _ist_knotenweg(weg) and _brueckenteile(weg)[2:] not in (["approve"], ["cancel"]):
            return
        if 0 <= laenge <= hoechstens:
            self._rumpf = self._nimm_rumpf(laenge)

    def _leere_leitung(self) -> None:
        """Nach einer Absage den Rest der Anfrage wegwerfen, ausserhalb der Reihe (A1529).

        Schliesst der Server, während noch etwas ungelesen ist oder gleich eintrifft, verwirft das
        Betriebssystem die Verbindung samt der Absage. Das trifft jeden, der Kopf und Rumpf getrennt sendet.
        """
        rest = min(self._rumpflaenge(), ABSAGE_LIEST_HOECHSTENS)
        if not rest or getattr(self, "connection", None) is None:
            return
        self._ende = time.monotonic() + ABSAGE_WARTET_S
        with contextlib.suppress(OSError, ValueError):       # sie ging, oder sie musste Platz machen
            self.wfile.flush()
            while rest > 0 and (stueck := self.rfile.read1(min(rest, 65536))):
                rest -= len(stueck)

    def _anfrage_steht(self, weg: str) -> None:
        self.close_connection = True
        if self._beendet():                          # da hört niemand mehr zu
            return
        satz = f"Die Anfrage an {weg} {self._warum_beendet()}"
        _protokoll(satz)
        self._sende({"fehler": satz}, 408)

    # ------------------------------------------------------------------- die Reihe
    def _bediene(self, handeln) -> None:
        """Tür, dann Weg — **in der Reihe**, ausser für :data:`WEGE_NEBENHER`.

        Der Rumpf eines POST wird zwischen Tür und Weg gelesen, **ausserhalb** der Reihe (A1470):
        nach der Tür, damit ein Fremder nichts Grosses schickt, und vor dem Weg, damit niemand auf
        eine Leitung wartet, auf der nichts mehr kommt.

        Für die zwei Wege nebenher läuft auch die Tür ausserhalb der Reihe. Das ist
        sicher, weil sie für sie nichts Geteiltes anfasst: Die Kopplung fragt sie nur auf
        ``POST /api/verbinden`` und ``GET /koppeln``; für alle anderen Wege vergleicht sie
        nur Kopfzeile und Kennwort.
        """
        weg = urllib.parse.urlparse(self.path).path
        self._kopf_da, self._rumpf = True, None
        if getattr(self, "connection", None) is not None:
            self.connection.settimeout(self._frist_der_leitung)
        self._sichere_platz()
        try:
            if (self.command, weg) in WEGE_NEBENHER or ausserhalb_der_reihe(self.command, weg):
                if self._darf_herein():
                    handeln()
                else:
                    self._leere_leitung()
                return
            with self._in_der_reihe():
                herein = self._darf_herein()
                if herein and self.command != "POST":
                    handeln()
                    return
            if not herein:
                self._leere_leitung()
                return
            self._lies_rumpf_voraus(weg)
            if weg == WEG_KOPPLUNG:
                self._suche_adresse()
            if self._platz is not None and self._platz.am_rechner:
                self._platz.fest = True
            with self._in_der_reihe():
                handeln()
        except _AnfrageSteht:
            self._anfrage_steht(weg)
        except _NurMappen:
            self._fehler(SATZ_NUR_MAPPEN, 404)

    # -------------------------------------------------------------------------- lesen
    def do_GET(self) -> None:                        # noqa: N802 — Name der Basisklasse
        self._bediene(self._lies)

    def _lies(self) -> None:
        weg = self._nur_mappen_lesen(urllib.parse.urlparse(self.path))
        if _ist_knotenweg(weg.path):
            self._knotenweg_lesen(weg.path, urllib.parse.parse_qs(weg.query))
            return
        if weg.path == WEG_WARTESCHLANGE:
            self._warteschlange(weg)
            return
        if weg.path == WEG_BERICHT:
            self._bericht(weg)
            return
        if weg.path == WEG_BODEN:
            self._boden(weg)
            return
        methode = WEGTAFEL_LESEN.get(weg.path)
        if methode is None:
            self._fehler(f"Unbekannter Weg: {weg.path}", 404)
            return
        getattr(self, methode)(weg)

    def _seite(self, weg) -> None:
        roh = SEITE.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(roh)))
        self.end_headers()
        self.wfile.write(roh)

    def _koppelseite(self, weg) -> None:
        """Die Koppelseite — **nur, solange eine Zahl gilt.**

        Unangemeldet kommt hierher nur, wer die Tür mit geltender Zahl durchlassen hat.
        Angemeldet ohne geltende Zahl: 404 mit Satz — es gibt nichts zu koppeln, und eine
        Seite mit einem Zahlenfeld, in das keine Zahl passt, wäre ein Bedienelement ohne
        Wirkung.
        """
        if not self._etwas_gilt():
            self._fehler(f"Auf dieser HomeStation ist gerade kein Verbinden offen. {NAME} "
                         f"mit --kopplung starten, dann gilt die angezeigte Zahl zehn "
                         f"Minuten.", 404)
            return
        roh = KOPPELSEITE.replace("__NAME__", html.escape(NAME)).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(roh)))
        # NICHT AUFHEBEN. Eine Koppelseite aus dem Speicher des Browsers stuende auch
        # dann noch da, wenn die Zahl laengst tot ist.
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(roh)

    def _projekt(self, weg) -> None:
        frage = urllib.parse.parse_qs(weg.query)
        # OHNE ANGABE DIE ZULETZT GEOEFFNETE (Entscheid 90, 14.10.2026): Nach «Datei laden …»
        # an den Knoten zeigt die Visbox-Seite dieselbe Mappe wie die Knoten — sonst stuende
        # dort weiter die vom Start. Die Seite traegt die Mappe danach in ihr Feld ein, damit
        # Rechnen und Benennen dieselbe treffen.
        ordner = ((frage.get("ordner") or [None])[0] or type(self).zuletzt_geoeffnet
                  or self.ordner)
        if not ordner:
            self._fehler("Kein Projektordner angegeben — mit --ordner starten oder "
                         "oben einen eintragen.", 404)
            return
        try:
            self._sende(sicht(Path(ordner)))
        except projekt.ProjektError as fehler:
            offen = modellladen.angefangen(Path(ordner))
            if offen:                   # HIER WURDE DAS LADEN ABGEBROCHEN (A1406)
                self._sende({"fehler": offen["satz"], "angefangen": {
                    "ordner": str(ordner), "datei": offen["datei"],
                    "ganz": offen["quelle"] is not None}}, 404)
                return
            self._fehler(str(fehler), 404)
            return
        # DIE ZULETZT GEOEFFNETE MAPPE (Entscheid 85 B, 14.10.2026): Die Mac-App oeffnet die
        # Knoten ohne `?ordner=`; sie sollen die Mappe zeigen, die zuletzt auf der Seite offen
        # war. Gemerkt nur, was sich oeffnen liess — eine Fehleingabe verschiebt nichts.
        #
        # DIE SEITE AM RECHNER FOLGT DEM GERAET (A1530): Ohne Angabe zeigt sie, was ein Geraet zuletzt
        # oeffnete, und fragt es danach mit Ort ab. Gewaehlt hat es dort niemand, also gibt es nichts frei.
        #
        # NACHSEHEN IST KEIN ÖFFNEN (A1544): Lädt ein Fenster von selbst nach, etwa nach dem Lauf eines
        # Geräts, hat am Rechner niemand etwas geöffnet.
        if frage.get("nachsehen"):
            return
        klasse = type(self)
        folgt = klasse.zuletzt_geoeffnet and Path(ordner).resolve() == Path(klasse.zuletzt_geoeffnet).resolve()
        if not folgt:
            klasse._merke_offene(ordner, self._am_rechner())

    def _warteschlange(self, weg) -> None:
        """``GET /api/warteschlange?ordner=[&bilder=1]`` — das Nachsehen der Seite (A0834, A1485).

        **Verschiebt nichts:** ``zuletzt_geoeffnet`` merkt sich nur, was jemand öffnet
        (Entscheide 85 B und 90). Ein Fenster, das nachsieht, stellte sonst die Mappe eines
        anderen Fensters oder der Mac-App um. Darum auch **ohne** Rückgriff auf die zuletzt
        geöffnete: ohne Angabe die vom Start, sonst keine.
        """
        frage = urllib.parse.parse_qs(weg.query)
        ordner = (frage.get("ordner") or [None])[0] or self.ordner
        if not ordner:
            self._fehler("Kein Projektordner angegeben.", 404)
            return
        try:
            self._sende(warteschlange(Path(ordner), alle_bilder="bilder" in frage))
        except projekt.ProjektError as fehler:
            self._fehler(str(fehler), 404)

    def _bericht(self, weg) -> None:
        """``GET /api/bericht?ordner=`` — der Prüfbericht der Mappe als PDF (A1285).

        Gebaut wird er in :func:`aiimaging.bericht_pdf.baue`, das nur Bytes zurückgibt: Der
        Download schreibt nichts in die Mappe. Ohne Angabe gilt wie bei :meth:`_warteschlange`
        die Mappe vom Start, und ``zuletzt_geoeffnet`` bleibt.

        **Eigene Sätze statt der aus der Bibliothek:** Deren Fehler nennen den Plattenpfad der
        Mappe, und der gehört in keine Antwort (Regel 3).
        """
        ordner = (urllib.parse.parse_qs(weg.query).get("ordner") or [None])[0] or self.ordner
        if not ordner:
            self._fehler("Es ist keine Mappe offen. Öffne zuerst eine.", 404)
            return
        try:
            with Flaeche.bericht_laeuft:
                roh = bericht_pdf.baue(projekt.oeffne(ordner)["projekt"], ordner)
        except projekt.ProjektError:
            self._fehler("Die Mappe ist nicht mehr da oder ihre Projektdatei lässt sich nicht "
                         "lesen. Öffne die Mappe neu.", 404)
            return
        except Exception as fehler:  # noqa: BLE001 — ein Satz statt einer abgerissenen Leitung
            self._fehler(f"Beim Erstellen ist ein Fehler aufgetreten ({type(fehler).__name__}). "
                         f"Versuche es noch einmal.", 500)
            return
        self._sende_datei(roh, "application/pdf", name=berichtsname(ordner))

    def _boden(self, weg) -> None:
        """``GET /api/boden?ordner=&x=&y=&hoehe=[&z=]``: der Boden an einem Punkt (A1597)."""
        frage = urllib.parse.parse_qs(weg.query)
        ordner = (frage.get("ordner") or [None])[0] or self.ordner
        try:
            x, y, hoehe = (float(frage[n][0]) for n in ("x", "y", "hoehe"))
            z = float(frage["z"][0]) if frage.get("z") else None
            if not all(math.isfinite(w) for w in (x, y, hoehe, z or 0.0)):
                raise ValueError
        except (KeyError, ValueError):
            self._fehler("Für den Boden braucht es x, y und die Augenhöhe in Metern.", 400)
            return
        if not ordner:
            self._fehler("Es ist keine Mappe offen. Öffne zuerst eine.", 404)
            return
        try:
            boden = _boden_der_mappe(ordner, x, y, augenhoehe=hoehe, auge_z=z)
            if boden is None:
                self._fehler("Für diese Mappe gibt es keinen Grundriss.", 404)
                return
            self._sende(boden)
        except projekt.ProjektError:
            self._fehler("Die Mappe ist nicht mehr da oder ihre Projektdatei lässt sich nicht "
                         "lesen. Öffne die Mappe neu.", 404)
        except (glbbox.GlbError, OSError) as fehler:
            _protokoll(f"Boden: {type(fehler).__name__}: {fehler}")
            self._fehler(SATZ_GRUNDRISS_UNLESBAR, 404)

    def _knoten_ordner(self, frage: dict | None):
        """Die Mappe der Knotenansicht: die genannte, sonst die zuletzt auf der Seite
        geöffnete (Entscheid 85 B), sonst die vom Start.

        Seit Schritt 3 (21.10.2026) auch **beim Namen** (``?mappe=…``): So fragt die Mac-App für
        eine geholte Mappe die Standpunkte der Zwillingsmappe hier ab, ohne einen Pfad zu kennen.
        """
        am_ort = self._ordner_zum_ort(((frage or {}).get("ort") or [None])[0])
        if am_ort:
            return am_ort
        kennung = ((frage or {}).get("mappe") or [None])[0]
        if kennung:
            return str(self._mappe_beim_namen(kennung))
        return (((frage or {}).get("ordner") or [None])[0]
                or type(self).zuletzt_geoeffnet or self.ordner)

    def _ort_fuer(self, ordner) -> str:
        """Das Kennzeichen dieser Mappe, ohne Pfad (A1423)."""
        return type(self).orte.setdefault(str(Path(ordner).resolve()), secrets.token_hex(8))

    def _ordner_zum_ort(self, ort) -> str | None:
        """Die Mappe zum Kennzeichen; ``None``, wenn es keines oder eines von vor dem Neustart ist."""
        # Eine Abschrift: ``/knoten/mappe`` trägt ausserhalb der Reihe neue ein.
        for ordner, sein_ort in list(type(self).orte.items()):
            if ort and sein_ort == ort:
                return ordner
        return None

    def _platz_fuer(self, ordner) -> str:
        """Wo der Graph hingehört (A1511), ohne Pfad. Anders als der ``ort`` aus A1423 gilt er auch
        nach einem Neustart: Er ist aus dem Ordner gerechnet, der Server rät nie nach dem Namen."""
        platz = hashlib.sha256(str(Path(ordner).resolve()).encode("utf-8", "surrogateescape")).hexdigest()[:16]
        type(self).plaetze[platz] = str(Path(ordner).resolve())
        return platz

    def _mappe_beim_sichern(self, kennung, platz) -> str | None:
        """Die Mappe, in die der Graph gehört (A1511): die am ``platz``, den die Ansicht beim Lesen
        bekam, auch wenn sie anderswo liegt oder eine zweite gleich heisst. Ohne ``platz`` wie bisher."""
        if not platz:
            return self._knoten_ordner({"mappe": [kennung]} if kennung else None)
        ordner = type(self).plaetze.get(platz)
        if not ordner:
            # Ohne Rat zum Neuladen: Das Getippte steht nur in der Ansicht.
            for kandidat in mappenpaket._orte(self.ordner, type(self).zuletzt_geoeffnet,
                                              modellladen.mappen_ordner()):
                if self._platz_fuer(kandidat) == platz:
                    return self._fuer_dieses_geraet(kandidat)
            raise knotenweg.KnotenwegError(
                f"Die {NAME} ist neu gestartet und findet die Mappe dieser Ansicht nicht. Nichts ist "
                f"gesichert. Öffne sie auf der {NAME}-Seite und tippe hier weiter.", 409)
        # NUR IN EINE MAPPE: Der Ordner kann inzwischen umbenannt, verschoben oder durch einen Verweis
        # ersetzt sein. Dann wird nirgends geschrieben.
        if not self._ist_noch_da(ordner):
            raise knotenweg.KnotenwegError(
                f"Eine Mappe «{Path(ordner).name}» gibt es auf diesem Heim-PC nicht. Nichts ist gesichert.", 404)
        return self._fuer_dieses_geraet(ordner)

    def _fuer_dieses_geraet(self, ordner) -> str:
        """Ein gekoppeltes Gerät schreibt nur, wo es auch lesen darf (A1471). Der ``platz`` ist aus dem
        Pfad gerechnet und darum kein Geheimnis."""
        return str(ordner if self._am_rechner() else self._bekannte_mappe(ordner))

    @staticmethod
    def _ist_noch_da(ordner) -> bool:
        """Liegt an diesem Ort selbst (nicht über einen Verweis) noch eine Mappe?"""
        ort = Path(ordner)
        return ort.resolve() == ort and (ort / projekt.PROJEKTDATEI).is_file()

    def _mappe_beim_namen(self, kennung) -> Path:
        """Die Mappe mit dieser Kennung (:func:`aiimaging.mappenpaket.finde`)."""
        try:
            mappe = mappenpaket.finde(kennung, **type(self)._offene_mappen())
        except mappenpaket.MappenpaketError as fehler:
            raise knotenweg.KnotenwegError(str(fehler), fehler.code) from fehler
        return mappe if self._am_rechner() else self._ohne_verweis_hinaus(mappe)

    def _mappenpaket_lesen(self, pfad: str, frage: dict) -> None:
        """Die drei Wege von «An den Mac holen» (Schritt 3) — lesen nur."""
        if pfad == WEG_KNOTEN_MAPPEN:
            self._sende(mappenpaket.mappen_am_heim(**type(self)._offene_mappen()))
            return
        kennung = (frage.get("mappe") or [None])[0]
        ordner = self._mappe_beim_namen(kennung)
        try:
            if pfad == WEG_KNOTEN_MAPPE_PAKET:
                self._sende(mappenpaket.paket(ordner))
                return
            ziel = mappenpaket.datei(ordner, (frage.get("weg") or [None])[0])
        except mappenpaket.MappenpaketError as fehler:
            raise knotenweg.KnotenwegError(str(fehler), fehler.code) from fehler
        if not self._modell_darf_hinaus(ziel, ordner):
            return
        typ = "model/gltf-binary" if ziel.suffix.lower() == ".glb" else BILDTYPEN.get(
            ziel.suffix.lower(), "application/octet-stream")
        self._sende_datei_strom(ziel, typ)

    def _fortschritt(self, weg) -> None:
        self._sende(LAUFSTAND.sicht())

    def _bild_anfrage(self, weg) -> None:
        self._bild(urllib.parse.parse_qs(weg.query))

    def _bild(self, frage: dict, *, auch_neuer: bool = False) -> None:
        """Ein Bild aus dem Projektordner ausliefern — und sonst nichts von der Platte.

        Die ganze Entscheidung steht in :func:`bildpfad`; hier wird sie nur befolgt. Eine
        zweite Prüfung an dieser Stelle wäre dieselbe Regel zum zweiten Mal, und die
        zweite veraltet.

        **Mit ``?stand=`` nur dieser Stand** (A1485, :func:`bildstaende`): Neben dem Bild steht sein
        Urteil, und das gilt für genau diese Datei. Liegt inzwischen eine andere da, gibt es 409, und
        die Seite fragt neu. ``auch_neuer`` gibt sie trotzdem, für Bilder ohne Urteil daneben.
        """
        ordner = (frage.get("ordner") or [None])[0] or self.ordner
        name = (frage.get("name") or [None])[0]
        stand = (frage.get("stand") or [None])[0]
        if not ordner or not name:
            self._fehler("Es fehlt der Projektordner oder der Bildname.", 404)
            return
        try:
            ziel = bildpfad(Path(ordner), name)
            roh = ziel.read_bytes()
        except FlaechenError as fehler:
            self._fehler(str(fehler), 404)
            return
        except OSError as fehler:
            _protokoll(f"{type(fehler).__name__}: {fehler}")
            self._fehler("Das Bild liess sich nicht lesen. Liegt es noch im Ordner der Mappe?", 404)
            return
        genau = stand is not None and stand == _stand_der_bytes(roh)
        if stand is not None and not genau and not auch_neuer:
            self._fehler("Das Bild wurde inzwischen ausgetauscht.", 409)
            return

        self.send_response(200)
        self.send_header("Content-Type", BILDTYPEN[ziel.suffix.lower()])
        self.send_header("Content-Length", str(len(roh)))
        if stand is not None and not genau:
            self.send_header("X-Bild-Neuer", "1")      # gilt nicht für diese Adresse
        # NICHT ZWISCHENSPEICHERN, ausser die Adresse nennt den Inhalt (A1485): Dann ist sie nach
        # einem Austausch eine andere. Ein neuer Lauf schreibt unter denselben Namen, und ein
        # Browser, der das alte Bild behaelt, zeigt ein Ergebnis, das es nicht mehr gibt —
        # neben einem Urteil, das zum neuen gehoert. Das ist schlimmer als langsam.
        self.send_header("Cache-Control", ("private, max-age=31536000, immutable"
                                           if genau else "no-store"))
        self.end_headers()
        self.wfile.write(roh)

    # --------------------------------------------------------------- die Knotenansicht
    def _ablage(self) -> Path:
        """Wohin die Aufträge der Knotenansicht kommen — oder ein Satz, warum nirgendwohin."""
        ablage = type(self).ablage
        if ablage is None:
            raise knotenweg.KnotenwegError(
                "Keine Auftragsablage: mit --ordner (dann liegt sie in der Mappe) oder "
                "--auftragsablage starten.", 503)
        # LIEGT SIE IN DER MAPPE, kann eine fremde Mappe sie hinauszeigen lassen (A1586). Eine
        # ausdrücklich genannte Ablage darf liegen, wo sie will.
        if type(self).ablage_in is not None:
            try:
                projekt.pruefe_schreibwege(type(self).ablage_in, Path(ablage).name, tief=False)
            except projekt.SchreibtHinaus as fehler:
                raise knotenweg.KnotenwegError(str(fehler), 409) from fehler
        return Path(ablage)

    def _ablage_oder_keine(self) -> Path | None:
        """Wie :meth:`_ablage`, für Wege, die auch ohne Ablage gehen."""
        try:
            return self._ablage()
        except knotenweg.KnotenwegError:
            return None

    def _artefakt(self, job_id: str, name: str) -> None:
        """Ein Bild eines Laufs, mit seinem Stand gegenüber dem Urteil (A1521).

        Fragt die Knotenansicht mit der Marke, die sie schon hat, und ist nichts anders, gibt es 304
        ohne Inhalt: Sie fragt alle paar Sekunden.
        """
        roh, stand, marke = knotenweg.bild_mit_stand(self._ablage(), job_id, name)
        koepfe = {"X-Bild-Stand": stand, "ETag": marke} if stand else {}
        if stand and self.headers.get("If-None-Match") == marke:
            self.send_response(304)
            for kopf, wert in koepfe.items():
                self.send_header(kopf, wert)
            self.end_headers()
            return
        self._sende_datei(roh, BILDTYPEN.get(Path(name).suffix.lower(), "application/octet-stream"),
                          koepfe=koepfe)

    def _sende_datei(self, roh: bytes, typ: str, name: str | None = None, *, koepfe=None) -> None:
        """Bytes ausliefern; mit ``name`` als Datei zum Herunterladen."""
        self.send_response(200)
        for kopf, wert in (koepfe or {}).items():
            self.send_header(kopf, wert)
        self.send_header("Content-Type", typ)
        if name is not None:
            self.send_header("Content-Disposition", _als_datei(name))
        self.send_header("Content-Length", str(len(roh)))
        # Wie bei den Bildern: ein neuer Lauf, ein neuer Bau — nichts aus dem Speicher.
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        # In Stücken: Die Frist im Heimnetz (HEIMNETZ_FRIST_S) gilt je Schreibvorgang.
        for ab in range(0, len(roh), 1024 * 1024):
            self.wfile.write(roh[ab:ab + 1024 * 1024])

    def _sende_datei_strom(self, pfad: Path, typ: str) -> None:
        """Eine Datei in Stücken ausliefern — für Modelle, die nicht in den Speicher gehören."""
        groesse = Path(pfad).stat().st_size
        with Path(pfad).open("rb") as quelle:
            self.send_response(200)
            self.send_header("Content-Type", typ)
            self.send_header("Content-Length", str(groesse))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            shutil.copyfileobj(quelle, self.wfile, 1024 * 1024)

    def _knotenweg_lesen(self, pfad: str, frage: dict | None = None) -> None:
        try:
            if pfad.startswith(WEG_BRUECKE):
                rest = pfad[len(WEG_BRUECKE):]
                teile = [t for t in rest.split("/") if t]
                if rest in ("", "/health"):
                    self._sende(knotenweg.gesundheit(self._ablage_oder_keine()))
                elif teile == ["voll"]:
                    # ENTSCHEID 146 (24.10.2026): wie viele Laeufe ohne Klick die letzte Stunde
                    # hatte, ueber alle Geraete — die Mac-App fragt vor jedem Aufruf in «Voll».
                    self._sende(knotenweg.voll_stand(self._ablage()))
                elif teile == ["jobs"]:
                    self._sende(knotenweg.liste(self._ablage()))
                elif len(teile) == 2 and teile[0] == "jobs":
                    self._sende(knotenweg.lies(self._ablage(), teile[1]))
                elif len(teile) == 4 and teile[0] == "jobs" and teile[2] == "artifacts":
                    self._artefakt(teile[1], urllib.parse.unquote(teile[3]))
                else:
                    self._fehler(f"Diesen Weg der Brücke gibt es in {NAME} nicht: {rest}", 404)
            elif pfad == WEG_KNOTEN_MAPPE:
                # WIE `_projekt`: der Ordner aus der Anfrage, sonst der zuletzt geoeffnete,
                # sonst der vom Start (Entscheid 85 B).
                ordner = self._knoten_ordner(frage)
                if not ordner:
                    self._fehler("Kein Projektordner — mit --ordner starten oder auf der "
                                 f"{NAME}-Seite einen öffnen.", 404)
                    return
                antwort = knotenweg.mappe_fuer_knoten(ordner)
                # DER PFAD BLEIBT HIER: Die Seite braucht nur, OB es ein Modell gibt. Ein
                # Plattenpfad im Browser traegt den Rechnernamen nach aussen (Regel 3).
                antwort["glb"] = bool(antwort["glb"])
                # DER STAND JEDER SKIZZE (A1485): Er steht in der Adresse ihres Bildes, damit der
                # Knoten eine ausgetauschte Skizze beim nächsten Nachfragen neu holt.
                staende = bildstaende({"skizzen": [{"skizze": z["name"]} for z in antwort["skizzen"]]},
                                      ordner)
                antwort["skizzen"] = [{**z, "bildstand": staende.get(z["name"])}
                                      for z in antwort["skizzen"]]
                # WAS DEM MODELL FEHLT (A1421), steht am Knoten auch nach dem Neuladen. Wurde die
                # glb inzwischen ersetzt, gilt der Satz dazu und nicht mehr der vom Laden.
                if antwort["glb"] and not antwort["glb_stand"]["satz"]:
                    antwort["glb_stand"]["satz"] = _fehlende_bauteile(ordner)
                knotenweg.mit_mappe_hinweis(antwort)
                # WELCHE MAPPE ES IST, ohne Pfad (A1423): Zwei an verschiedenen Orten können gleich
                # heissen, und beim Laden muss die Antwort an diese gehen.
                antwort["ort"] = self._ort_fuer(ordner)
                antwort["oben"] = oben_fuer_knoten(ordner) if antwort["glb"] else None
                self._sende(antwort)
            elif pfad == WEG_KNOTEN_MODELL_LADEN:
                stand = type(self).modell_laden
                sicht = modell_laden_sicht(stand, type(self).zuletzt_geoeffnet)
                if stand and stand.get("mappe_pfad"):
                    # WELCHE MAPPE GELADEN IST (A1584): Bis die Ansicht sie liest, kann hier schon
                    # wieder eine andere offen sein, oder eine zweite heisst gleich. Mit dem Kennzeichen
                    # liest man sie, darum bekommt es ein Gerät nur, wenn die Mappe für Geräte offen ist.
                    try:
                        sicht["laden"]["ort"] = self._ort_fuer(self._fuer_dieses_geraet(stand["mappe_pfad"]))
                    except _NurMappen:
                        pass
                self._sende({**sicht, "rueckfrage": _rueckfrage_sicht(type(self).modell_frage)})
            elif pfad in (WEG_KNOTEN_MAPPEN, WEG_KNOTEN_MAPPE_PAKET, WEG_KNOTEN_MAPPE_DATEI):
                self._mappenpaket_lesen(pfad, frage or {})
            elif pfad == WEG_KNOTEN_STANDPUNKTE:
                ordner = self._knoten_ordner(frage)
                if not ordner:
                    self._fehler("Kein Projektordner — mit --ordner starten oder auf der "
                                 f"{NAME}-Seite einen öffnen.", 404)
                    return
                self._sende(knotenweg.standpunkte_abfrage(ordner, frage or {}))
            elif pfad == WEG_KNOTEN_GRAPH:
                ordner = self._knoten_ordner(frage)
                if not ordner:
                    self._sende({"graphen": [], "satz": None})
                    return
                # MIT DER KENNUNG DER MAPPE (§231): Die Seite sichert spaeter mit `?mappe=` genau
                # in diese — nicht in die, die bis dahin ein anderes Geraet geoeffnet hat.
                # UND MIT DEM STAND (§231 Nachtrag): Sichert inzwischen ein anderes Geraet in
                # dieselbe Mappe, weist das Sichern dieser Seite ab statt still zu ueberschreiben.
                # UND MIT DEM PLATZ (A1511): Der Name allein findet eine Mappe nicht, die anderswo
                # liegt, und trennt zwei gleichnamige nicht.
                # EINEN PLATZ NUR FÜR EINE MAPPE: `?ordner=` nennt jeden beliebigen Ordner, und in den
                # wird nie geschrieben.
                platz = ({"platz": self._platz_fuer(ordner)}
                         if (Path(ordner) / projekt.PROJEKTDATEI).is_file() else {})
                self._sende({**knotenweg.lies_graph_mit_stand(ordner), "mappe": Path(ordner).name, **platz})
            elif pfad == WEG_KNOTEN_SKIZZE:
                # DIE MAPPE DER KNOTENANSICHT, nicht die vom Start: `_knoten_ordner`. Den
                # Namen prueft `bildpfad` (in `_bild`), wie bei jedem Bild.
                ordner = self._knoten_ordner(frage)
                name = ((frage or {}).get("name") or [None])[0]
                self._bild({"ordner": [ordner] if ordner else [], "name": [name] if name else [],
                            "stand": (frage or {}).get("stand") or []}, auch_neuer=True)
            elif pfad == WEG_KNOTEN_MODELL:
                ordner = self._knoten_ordner(frage)
                if not ordner:
                    self._fehler("Kein Projektordner — mit --ordner starten oder auf der "
                                 f"{NAME}-Seite einen öffnen.", 404)
                    return
                # NUR DER PFAD, NICHT DIE GANZE MAPPE (20.10.2026): `mappe_fuer_knoten` rechnet
                # Huellbox und Standpunkte ueber das ganze glb — fuer eine Datei, die hier
                # nur ausgeliefert wird. Und gestreamt statt ganz in den Speicher.
                glb = knotenweg.glb_der_mappe(ordner)
                if glb is None:
                    self._fehler("Die Mappe hat noch kein glb.", 404)
                    return
                if self._modell_darf_hinaus(glb, ordner):
                    self._sende_datei_strom(glb, "model/gltf-binary")
            else:
                self._knotenseite(pfad)
        except knotenweg.KnotenwegError as fehler:
            self._fehler(str(fehler), fehler.code)
        except projekt.ProjektError as fehler:
            self._fehler(str(fehler), 404)

    def _knotenseite(self, pfad: str) -> None:
        """Der Bau der Knotenansicht — nur Dateien darin, nur bekannte Typen."""
        if pfad == WEG_KNOTEN:
            # Die Seite laedt ihre Teile relativ (`./assets/…`); ohne den Schraegstrich
            # suchte der Browser sie eine Ebene zu hoch.
            self.send_response(301)
            self.send_header("Location", WEG_KNOTEN + "/")
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        if not (KNOTEN_BAU / "index.html").is_file():
            self._fehler("Die Knotenansicht ist nicht gebaut. Einmal im Ordner kosmovis/: "
                         "npm install, dann npm run build.", 404)
            return
        rest = pfad[len(WEG_KNOTEN) + 1:] or "index.html"
        ziel = (KNOTEN_BAU / rest)
        try:
            ziel.resolve().relative_to(KNOTEN_BAU.resolve())
        except ValueError:
            self._fehler(f"Unbekannter Weg: {pfad}", 404)
            return
        typ = KNOTEN_TYPEN.get(ziel.suffix.lower())
        if typ is None or not ziel.is_file():
            self._fehler(f"Unbekannter Weg: {pfad}", 404)
            return
        self._sende_datei(ziel.read_bytes(), typ)

    def _modell_laden(self, laenge: int) -> None:
        """``POST /knoten/modell-laden`` — die Datei annehmen, das Laden im Hintergrund
        beginnen, sofort antworten.

        **Warum im Hintergrund und nicht «Antwort, wenn fertig»** (Entscheid zur Frist,
        14.10.2026): Alle Wege gehen hintereinander unter :attr:`reihe`. Eine IFC kann
        Minuten brauchen (Umwandlung und Raumleser, je eigene Frist im ``.venv-ifc``); eine
        Antwort erst danach hielte so lange den ganzen Server fest — Fortschritt, Seite,
        iPad. Dazu kommt, dass eine Webansicht oder Weiterleitung eine stumme Leitung nach
        einer Minute kappt. Darum: annehmen, Faden starten, mit dem Stand antworten; die
        Knotenansicht fragt mit ``GET`` nach, bis er nicht mehr «läuft».
        """
        klasse = type(self)
        # DIE ANTWORT AUF DIE RUECKFRAGE (A1339) kommt ohne Datei, denn die liegt schon hier.
        frage = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
        if "antwort" in frage:
            self._modell_antwort({k: v[0] for k, v in frage.items()})
            return
        if "weiter" in frage:
            with Flaeche.reihe:
                self._laden_fertigstellen(Path(frage["weiter"][0]))
            return
        laufend = klasse.modell_laden
        if laufend and laufend.get("stand") == "laeuft":
            self._fehler(f"Es wird schon eine Datei geladen («{laufend.get('datei')}»). "
                         "Eine zur Zeit — bitte warten, bis sie da ist.", 409)
            return
        if laenge > modellladen.GROESSTE_DATEI_BYTE + 1024 * 1024:
            self._fehler("Die Datei ist zu gross — angenommen werden Modelle bis "
                         f"{modellladen.GROESSTE_DATEI_BYTE // (1024 * 1024)} MB.", 413)
            return
        # AUSSERHALB DER REIHE GELESEN (20.10.2026, :func:`ausserhalb_der_reihe`): Eine
        # grosse IFC braucht ueber die Leitung Minuten; in der Reihe hielt das den Server an.
        try:
            with self._mit_zeitgrenze():
                felder = knotenweg.teile_formular(
                    self.rfile, laenge, self.headers.get("Content-Type", ""),
                    hoechstens_feld=modellladen.GROESSTE_DATEI_BYTE + 1024 * 1024)
        except knotenweg.KnotenwegError as fehler:
            if fehler.code == 413:
                self._fehler(str(fehler), 413)
            else:
                self._fehler("Eine Datei kommt als Formular (multipart/form-data) mit dem "
                             "Feld «datei».")
            return
        with Flaeche.reihe:
            self._modell_laden_starten(felder)

    def _modell_laden_starten(self, felder: dict) -> None:
        """Der kurze Schritt von ``POST /knoten/modell-laden`` — **in** der Reihe."""
        klasse = type(self)
        laufend = klasse.modell_laden
        if laufend and laufend.get("stand") == "laeuft":
            self._fehler(f"Es wird schon eine Datei geladen («{laufend.get('datei')}»). "
                         "Eine zur Zeit — bitte warten, bis sie da ist.", 409)
            return
        if "datei" not in felder:
            self._fehler("Im Formular fehlt das Feld «datei».")
            return
        dateiname, inhalt = felder["datei"]
        try:
            dateiname = modellladen.pruefe_dateiname(dateiname)
        except modellladen.ModellLadenError as fehler:
            self._fehler(str(fehler))
            return
        # OHNE START-MAPPE kein Fehler mehr (Entscheid 90d): die Bibliothek legt die Mappe
        # dann im festen Rueckfall-Ordner an (`modellladen.mappen_ordner`).
        # DIE START-MAPPE VOR DEM STAND BESTIMMEN (auf-20261014-283 T5): Bis dahin stand hier
        # `Path(self.ordner)` erst beim Anlegen des Fadens — ohne `--ordner` warf das, NACHDEM der
        # Stand schon «laeuft» hiess, und jedes weitere Laden bekam 409 bis zum Neustart.
        start = Path(self.ordner) if self.ordner else None
        # AUS DER MAPPE AM MAC (Befund auf-20261021-304 B1, 21.10.2026): Bis dahin machte jedes
        # Laden die neue Mappe zur zuletzt geoeffneten — fuer ALLE Geraete, auch wenn die Datei
        # nur in eine Mappe am Mac sollte. Nennt die App ihre Mappe (`X-Mappe-Am-Mac`), entsteht
        # hier nur ein Zwilling: neu angelegt oder eine neue Fassung NUR im Zwilling, den der Mac
        # nennt (`X-Mappe-Heim`); die zuletzt geoeffnete Mappe bleibt, wie sie war.
        am_mac = _mappenname_aus_kopf(self.headers.get(KOPF_MAPPE_AM_MAC))
        ersetzbar, auch_fragen = None, ()
        if am_mac:
            ersetzbar, auch_fragen = set(), None
            heim = (self.headers.get(KOPF_MAPPE_HEIM) or "").strip()
            if heim:
                try:
                    ersetzbar.add(Path(mappenpaket.finde(
                        urllib.parse.unquote(heim), **klasse._offene_mappen())).resolve())
                except mappenpaket.MappenpaketError:
                    pass
            # GEFRAGT WIRD TROTZDEM (A1379): Auch ein Zwilling, der gleich wegfällt, ist der, den der
            # Mac meint. Nennt er keinen, zählt jede gleichnamige Mappe, denn der Mac holt sich
            # danach, was hier entsteht.
            if ersetzbar:
                auch_fragen = set(ersetzbar)
            # Die Mappe, mit der hier gearbeitet wird, bekommt nie eine Fassung vom Mac.
            for offen in (self.ordner, klasse.zuletzt_geoeffnet):
                if offen:
                    ersetzbar.discard(Path(offen).resolve())
        try:
            offen = None if am_mac else self._offen_beim_laden(felder)
        except knotenweg.KnotenwegError as fehler:
            self._fehler(str(fehler), fehler.code)
            return
        self._starte_laden(start, dateiname, inhalt, am_mac, ersetzbar, auch_fragen=auch_fragen,
                           offen=offen)

    def _offen_beim_laden(self, felder: dict):
        """Die Mappe, aus der geladen wird (A1423): die, deren ``ort`` die Ansicht mit
        ``/knoten/mappe`` bekam. Ohne ``ort`` (ältere Ansicht) die im Feld «mappe» beim Namen genannte,
        sonst die der Knotenansicht. Vom Mac keine, dort ist die Mappe am Mac offen. Tragen mehrere den
        Namen oder ist der ``ort`` älter als der Start des Servers, wird nicht geraten."""
        def feld(name: str) -> str:
            return felder[name][1].decode("utf-8", "replace") if name in felder else ""

        # Eine Abschrift: ``/knoten/mappe`` trägt ausserhalb der Reihe neue ein.
        for ordner, ort in list(type(self).orte.items()):
            if ort == feld("ort"):
                # Bei einem Gerät nur, solange die Mappe für Geräte offen ist (A1530).
                return ordner if self._am_rechner() else str(self._bekannte_mappe(ordner))
        if feld("ort"):
            raise knotenweg.KnotenwegError(
                f"Die {NAME} ist neu gestartet und kennt die offene Mappe dieser Ansicht nicht mehr. "
                f"Nichts ist geändert. Öffne die Mappe auf der {NAME}-Seite, lade diese Ansicht neu und dann "
                f"die Datei noch einmal.", 409)
        hier, name = self._knoten_ordner(None), feld("mappe")
        if not name or (hier and Path(hier).name == name):
            return hier
        passend = [o for o in mappenpaket._orte(rueckfall=modellladen.mappen_ordner(),
                                                **type(self)._offene_mappen()) if o.name == name]
        if len(passend) > 1:
            raise knotenweg.KnotenwegError(
                f"Es gibt mehrere Mappen namens «{name}». Nichts ist geändert. Öffne die richtige auf "
                f"der {NAME}-Seite und lade die Datei dann noch einmal.", 409)
        return str(passend[0]) if passend else hier

    def _modell_antwort(self, wunsch: dict) -> None:
        """``POST /knoten/modell-laden?kennung=…&antwort=…``: «neue Fassung», «neue Mappe» oder «nichts ändern» (A1339).

        ``kennung`` nennt die Rückfrage, die die Seite zeigte: Ist inzwischen eine andere offen,
        gilt die Antwort ihr nicht. Geladen wird im Hintergrund, wie bei ``modell-laden``.

        Die abgelegte Datei hat bis 768 MB: Gelesen und weggeräumt wird sie **ausserhalb** der Reihe,
        sonst wartet so lange jede andere Anfrage (A1428).
        """
        klasse, inhalt = type(self), None
        with Flaeche.reihe:
            gemeint = klasse.modell_frage
        if (gemeint and gemeint["kennung"] == wunsch.get("kennung")
                and wunsch.get("antwort") in (modellladen.NEUE_FASSUNG, modellladen.NEUE_MAPPE, "vorhandene")):
            try:
                inhalt = gemeint["ablage"].joinpath("datei").read_bytes()
            except OSError:
                pass                       # weg oder nicht lesbar: unten steht, dass neu zu laden ist
        erledigt = False
        try:
            with Flaeche.reihe:
                try:
                    self._modell_antwort_in_der_reihe(wunsch, inhalt)
                finally:               # auch wenn die Verbindung beim Antworten abreisst
                    erledigt = klasse.modell_frage is not gemeint
        finally:
            if erledigt:
                _raeume_rueckfrage(gemeint)

    def _modell_antwort_in_der_reihe(self, wunsch: dict, inhalt: bytes | None) -> None:
        """Der kurze Schritt von :meth:`_modell_antwort`. ``inhalt`` ist die Datei der Rückfrage."""
        klasse = type(self)
        frage, antwort = klasse.modell_frage, wunsch.get("antwort")
        if not frage or frage["kennung"] != wunsch.get("kennung"):
            self._fehler("Diese Frage ist nicht mehr offen. Lade die Datei noch einmal.", 409)
            return
        if antwort == "nichts":
            klasse.modell_frage = None
            self._sende({"laden": None})
            return
        vorhanden = frage["vorhanden"]
        if antwort not in (modellladen.NEUE_FASSUNG, modellladen.NEUE_MAPPE) \
                and not (antwort == "vorhandene" and vorhanden):
            self._fehler("Zur Wahl stehen: neue Fassung, neue Mappe, nichts ändern.")
            return
        # DIE MAPPE, DER DIE ANTWORT GILT (A1423): die offene, oder die, die schon so heisst.
        gemeint = vorhanden if antwort == "vorhandene" else frage
        if not self._am_rechner():
            self._bekannte_mappe(gemeint["mappe"])       # sie kann seit der Frage zugegangen sein (A1530)
        if (klasse.modell_laden or {}).get("stand") == "laeuft":
            self._fehler("Es wird gerade eine andere Datei geladen. Warte, bis sie da ist.", 409)
            return
        try:
            heute = projekt.modellfassung(projekt.oeffne(gemeint["mappe"])["projekt"])
        except (projekt.ProjektError, OSError):
            heute = None
        if heute is None or inhalt is None or heute + 1 != gemeint["fassung"]:
            klasse.modell_frage = None
            self._fehler(f"Die Mappe «{gemeint['mappe'].name}» hat sich seither geändert. "
                         "Lade die Datei noch einmal.", 409)
            return
        am_mac, ersetzbar = frage["am_mac"], frage["ersetzbar"]
        # Stand sie schon beim Fragen nicht zum Ersetzen (A1379), entsteht so oder so eine eigene.
        if ersetzbar and any(
                offen and Path(offen).resolve() == frage["mappe"].resolve()
                for offen in (self.ordner, klasse.zuletzt_geoeffnet)):
            klasse.modell_frage = None
            self._fehler(f"Die Mappe «{frage['mappe'].name}» ist inzwischen am Heim-PC offen. "
                         "Lade die Datei am Mac noch einmal.", 409)
            return
        klasse.modell_frage = None
        # EINE NEUE MAPPE GEHT NICHT IN DIE OFFENE AM MAC: Ohne `am_mac` holt der Mac sie nicht
        # ab, sonst stünde dort doch das andere Haus.
        nur_heim = ersetzbar is not None and antwort == modellladen.NEUE_MAPPE
        if antwort == "vorhandene":
            antwort = modellladen.NEUE_FASSUNG
        self._starte_laden(frage["start"], frage["datei"], inhalt, None if nur_heim else am_mac,
                           ersetzbar, nur_am_heim_pc=nur_heim, antwort=antwort,
                           bevorzugt=frage["mappe"], offen=frage["offen"],
                           ziel=gemeint["mappe"] if frage["art"] == modellladen.ANDERE_MAPPE
                           else None)

    def _laden_fertigstellen(self, mappe: Path) -> None:
        """``POST /knoten/modell-laden?weiter=<Mappe>``: ein abgebrochenes Laden noch einmal, mit der
        Datei, die schon in der Mappe liegt (A1406)."""
        klasse = type(self)
        if (klasse.modell_laden or {}).get("stand") == "laeuft":
            self._fehler("Es wird gerade eine andere Datei geladen. Warte, bis sie da ist.", 409)
            return
        offen = modellladen.angefangen(mappe)
        if not offen or offen["quelle"] is None:
            self._fehler("In dieser Mappe liegt keine Datei mehr, deren Laden offen ist. Öffne die "
                         "Mappe noch einmal, oder lade die Datei in der Knotenansicht.", 409)
            return
        try:
            inhalt = offen["quelle"].read_bytes()
        except OSError as fehler:
            self._dateifehler(fehler)
            return
        self._starte_laden(Path(self.ordner) if self.ordner else None, offen["datei"], inhalt,
                           None, None, wieder_in=mappe)

    def _starte_laden(self, start, dateiname: str, inhalt: bytes, am_mac, ersetzbar, *,
                      nur_am_heim_pc: bool = False, **wahl) -> None:
        """Den Stand auf «läuft» setzen, den Faden starten, antworten."""
        klasse = type(self)
        stand = {"kennung": secrets.token_hex(6), "stand": "laeuft", "datei": dateiname,
                 "schritt": "ablegen", "satz": f"«{dateiname}» wird geladen …",
                 "begonnen": time.monotonic()}
        if am_mac:
            stand["am_mac"] = am_mac
        if nur_am_heim_pc:
            stand["nur_am_heim_pc"] = True
        klasse.modell_laden = stand
        faden = threading.Thread(target=_lade_modell_im_hintergrund, name="modell-laden",
                                 args=(klasse, start, dateiname, inhalt, stand["kennung"]),
                                 kwargs={"ersetzbar": ersetzbar, "am_rechner": self._am_rechner(), **wahl},
                                 daemon=True)
        klasse.modell_faden = faden
        faden.start()
        self._sende(modell_laden_sicht(stand), 202)

    def _mappe_der_bestellung(self) -> str | None:
        """Die Mappe, deren Modell bestellt wird (A1584): die am ``ort``, den die Ansicht nennt.

        Brach dort ein Wechsel ab, ist hier schon die neue Mappe die zuletzt geöffnete, das Modell in
        der Bestellung aber das der bisherigen. **Wer einen ``ort`` nennt, bekommt diese Mappe oder
        eine Absage**, nie die zuletzt geöffnete. Ohne ``ort`` (ältere Ansicht, Mac-App) wie bisher.
        """
        frage = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query, keep_blank_values=True)
        if "ort" not in frage:
            return self._knoten_ordner(None)
        ordner = self._ordner_zum_ort(frage["ort"][0])
        if ordner and self._ist_noch_da(ordner):
            try:
                return self._fuer_dieses_geraet(ordner)
            except _NurMappen:
                pass            # derselbe Satz: Die Absage verrät nicht, dass es sie gibt
        # 410 gibt es nur hier: Daran erkennt die Knotenansicht die Absage und zeigt ihren Satz.
        raise knotenweg.KnotenwegError(
            "Nichts bestellt: Die Mappe dieser Ansicht ist auf dem Heim-PC nicht mehr zu finden. Öffne sie "
            f"auf der {NAME}-Seite und von dort die Knotenansicht.", 410)

    def _auftrag_annehmen(self, laenge: int) -> None:
        """``POST /bruecke/jobs`` — **ausserhalb der Reihe** gelesen und zerlegt, nur das
        Anlegen in ihr (:func:`ausserhalb_der_reihe`).

        Die Modelldatei geht unmittelbar in eine Datei der Ablage (:func:`knotenweg.teile_formular`)
        und von dort in den Auftrag. **Ohne** ``model`` nimmt :func:`knotenweg.lege_an` eine
        Variante (``vis.grundlage``) an und holt das Modell aus der Grundlage — fehlt sie, kommt
        ein Satz (409) statt Warten.
        """
        if laenge > knotenweg.MAX_MODELL_BYTES + 16 * 1024 * 1024:
            raise knotenweg.KnotenwegError(
                "Der Auftrag ist zu gross — angenommen werden Modelle bis "
                f"{knotenweg.MAX_MODELL_BYTES // (1024 * 1024)} MB.", 413)
        try:
            ablage = self._ablage()
        except knotenweg.KnotenwegError:
            # ERST DEN RUMPF WEGLESEN: Sonst reisst die Verbindung bei einem grossen Modell ab, und
            # der Satz kommt nie an (Gegenlesung A1586).
            with self._mit_zeitgrenze():
                while laenge > 0 and (teil := self.rfile.read(min(laenge, 1 << 20))):
                    laenge -= len(teil)
            raise
        with self._mit_zeitgrenze():
            felder = knotenweg.teile_formular(
                self.rfile, laenge, self.headers.get("Content-Type", ""), ordner=ablage,
                datei_felder=("model",), hoechstens_datei=knotenweg.MAX_MODELL_BYTES)
        try:
            if "scene" not in felder:
                raise knotenweg.KnotenwegError(
                    "Ein Auftrag braucht das Feld «scene» (und «model», ausser bei einer "
                    "Variante mit vis.grundlage).")
            try:
                szene = json.loads(felder["scene"][1] or b"{}")
            except ValueError as fehler:
                raise knotenweg.KnotenwegError(f"Die Szene ist kein JSON: {fehler}") \
                    from fehler
            self._szene_nur_aus_mappen(szene, ablage)
            dateiname, modell = felder.get("model", (None, None))
            # DIE SKIZZE REIST MIT (Demobefund 25.10.2026): nur gelesen; ob sie gilt, entscheidet
            # `lege_an` — und nur mit Mappe am Mac.
            anlage = knotenweg.lies_skizzen_anlage(felder)
            # DIE HOCHACHSE, DIE DIE ANSICHT ZEIGT (A1617): Mit ihr wird gerechnet.
            achse = felder["hochachse"][1].decode("utf-8", "replace") if "hochachse" in felder else None
            with Flaeche.reihe:
                # DIE EINE ABLAGE, UND DER AUFTRAG NENNT SEINE MAPPE (14.10.2026): die
                # Ablage bleibt die vom Start, die der Abholer liest — auch fuer eine Mappe,
                # die «Datei laden …» erst danach angelegt hat. Der Laufzettel traegt den
                # Namen der Mappe, aus der bestellt wurde (`knotenweg.lege_an`).
                # SCHRITT 3 (21.10.2026): DIE MAPPE LIEGT AM MAC. Dann nennt der Laufzettel
                # IHREN Namen, und eine Skizze rechnet in der Zwillingsmappe hier (falls der Mac
                # sie nennt) — nie in der, die hier zuletzt offen war.
                am_mac = _mappenname_aus_kopf(self.headers.get(KOPF_MAPPE_AM_MAC))
                aus_mappe = None if am_mac else self._mappe_der_bestellung()
                if am_mac:
                    heim = (self.headers.get(KOPF_MAPPE_HEIM) or "").strip()
                    if heim:
                        try:
                            aus_mappe = str(mappenpaket.finde(
                                heim, **type(self)._offene_mappen()))
                        except mappenpaket.MappenpaketError:
                            aus_mappe = None
                # ENTSCHEID 96 (15.10.2026): eine Skizze wird in IHRER Mappe gerechnet — der
                # Pfad geht an `lege_an` und von dort in eine Datei neben dem Auftrag, nie in
                # die Antwort an den Browser (Regel 3, `knotenweg.DATEI_MAPPE`).
                # ENTSCHEID 146 (24.10.2026): «Voll» sagt nur die Mac-App an (die Seite kann diesen
                # Kopf nicht setzen). Ob der Auftrag ohne Klick in die Reihe geht, entscheidet
                # `lege_an` HIER — Grenze je Stunde und Lizenz, gleich fuer jedes Geraet.
                ohne_klick = ((self.headers.get(knotenweg.KOPF_OHNE_KLICK) or "").strip().lower()
                              == knotenweg.WERT_OHNE_KLICK)
                zettel = knotenweg.lege_an(
                    ablage, szene, modell, dateiname,
                    mappe=am_mac or (Path(aus_mappe).name if aus_mappe else None),
                    mappe_pfad=aus_mappe or None, am_mac=am_mac, ohne_klick=ohne_klick,
                    skizze_anlage=anlage if am_mac else None,
                    hochachse=achse)
        finally:
            knotenweg.raeume_formular(felder)
        self._sende(zettel)

    def _knotenweg_handeln(self, pfad: str, laenge: int) -> None:
        if pfad == WEG_KNOTEN_MODELL_LADEN:
            self._modell_laden(laenge)
            return
        if pfad == WEG_KNOTEN_GRAPH:
            # DER GRAPH DER MAPPE (15.10.2026): sichern, damit er das Neuladen uebersteht.
            try:
                if laenge > knotenweg.GRAPH_HOECHSTENS:
                    raise knotenweg.KnotenwegError("Der Graph ist zu gross, um ihn zu sichern.", 413)
                # DIE MAPPE, DIE DIE SEITE GELESEN HAT (Mac-Befund 0.3.33, 22.10.2026, Protokoll 74
                # §231): `?mappe=<Kennung>` aus der Antwort von GET — nicht die, die JETZT zuletzt
                # geoeffnet ist. Der Heim-PC hat EINE «zuletzt geoeffnete» Mappe fuer alle Geraete;
                # oeffnet ein anderes Geraet eine Mappe, sicherte eine schon offene Knotenansicht
                # ihren Graph sonst in DIESE. Nur die Kennung (`?mappe=`), kein Pfad (`?ordner=`):
                # Ein Pfad im Rumpf einer schreibenden Anfrage schriebe irgendwohin.
                frage = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
                kennung = (frage.get("mappe") or [None])[0]
                stand = (frage.get("stand") or [None])[0]
                ordner = self._mappe_beim_sichern(kennung, (frage.get("platz") or [None])[0])
                if not ordner:
                    raise knotenweg.KnotenwegError("Keine Mappe offen — nichts zu sichern.", 404)
                try:
                    daten = json.loads(self._nimm_rumpf(laenge) or b"{}")
                except ValueError as fehler:
                    raise knotenweg.KnotenwegError(f"Der Graph ist kein JSON: {fehler}") from fehler
                self._sende(knotenweg.schreibe_graph(ordner, (daten or {}).get("graphen"),
                                                     stand=stand))
            except knotenweg.KnotenwegError as fehler:
                self._fehler(str(fehler), fehler.code)
            return
        rest = pfad[len(WEG_BRUECKE):] if pfad.startswith(WEG_BRUECKE) else None
        teile = [t for t in (rest or "").split("/") if t]
        try:
            if rest is None:
                self._fehler(f"Unbekannter Weg: {pfad}", 404)
            elif rest in BRUECKE_NICHT_IN_VISBOX:
                self._fehler(f"{BRUECKE_NICHT_IN_VISBOX[rest]} gibt es in {NAME} nicht — "
                             f"das bleibt bei KosmoOrbit.", 404)
            elif teile == ["jobs"]:
                self._auftrag_annehmen(laenge)
            elif len(teile) == 3 and teile[0] == "jobs" and teile[2] in ("approve", "cancel"):
                roh = self._nimm_rumpf(laenge) if laenge else b""
                if teile[2] == "approve":
                    try:
                        wunsch = json.loads(roh or b"{}")
                    except ValueError:
                        wunsch = {}
                    # DIE HERKUNFT EHRLICH (Geraeteprobe 20.10.2026): nur, was der Kopf sagt
                    # (`X-Geraet`, `X-Geraet-Weg`); sonst neutral. Ein Klick in der
                    # Knotenansicht und ein Aufruf ueber die API sehen hier gleich aus.
                    art = self._geraeteart()
                    durch = (f"freigegeben ueber /approve, Geraet {art} "
                             f"({self._geraeteweg()})" if art else None)
                    self._sende(knotenweg.freigeben(self._ablage(), teile[1],
                                                    (wunsch or {}).get("approval_token"),
                                                    durch=durch))
                else:
                    self._sende(knotenweg.abbrechen(self._ablage(), teile[1]))
            else:
                self._fehler(f"Diesen Weg der Brücke gibt es in {NAME} nicht: {rest}", 404)
        except knotenweg.KnotenwegError as fehler:
            self._fehler(str(fehler), fehler.code)

    # ------------------------------------------------------------------------ handeln
    def do_POST(self) -> None:                       # noqa: N802 — Name der Basisklasse
        self._bediene(self._handeln)

    def _handeln(self) -> None:
        try:
            laenge = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            laenge = -1
        if laenge < 0:
            self._fehler("Die Anfrage war nicht lesbar: Content-Length ist keine Länge.")
            return
        # DAS ERSTE VERBINDEN KOMMT OHNE ANMELDUNG herein (§2) — also liest es höchstens, was
        # eine Zahl braucht. Bis zum 01.10.2026 las der Server hier jeden Rumpf ganz, auch von
        # einem Gerät, das noch nichts darf (Befund der Vermittler-Durchsicht; die Mac-Seite
        # begrenzt schon seit `c61fe3c` am Kopf auf 1 KiB).
        if (urllib.parse.urlparse(self.path).path in (WEG_VERBINDEN, WEG_KOPPLUNG_ANFORDERN)
                and laenge > VERBINDEN_HOECHSTENS):
            self._fehler("Zum Verbinden genügt eine Zahl — die Anfrage ist zu gross.", 413)
            return
        # DER KNOTENWEG ZUERST: Sein Auftrag kommt als Formular mit einer Modelldatei, nicht
        # als JSON — die Zeile darunter wuerde ihn als unlesbar abweisen.
        weg_knoten = urllib.parse.urlparse(self.path).path
        if _ist_knotenweg(weg_knoten):
            self._nur_mappen_lesen(urllib.parse.urlparse(self.path))
            self._knotenweg_handeln(weg_knoten, laenge)
            return
        try:
            wunsch = json.loads(self._nimm_rumpf(laenge) or b"{}")
        except ValueError as fehler:
            self._fehler(f"Die Anfrage war nicht lesbar: {fehler}")
            return

        weg = urllib.parse.urlparse(self.path).path
        # DIE TAFEL STATT DER KETTE — siehe `WEGTAFEL`. Wer einen Weg ergaenzt, schreibt
        # dort eine Zeile und hier nichts.
        methode = WEGTAFEL.get(weg)
        if methode is None:
            self._fehler(f"Unbekannter Weg: {weg}", 404)
            return
        getattr(self, methode)(self._nur_mappen_schreiben(wunsch, weg))

    def _verbinden(self, wunsch: dict) -> None:
        """Das erste Verbinden: eine kurze Zahl gegen das lange Kennwort.

        Was hier passiert, entscheidet :mod:`aiimaging.kopplung` — diese Methode reicht
        nur durch und gibt im Erfolgsfall das Kennwort heraus. **Die Fläche urteilt
        nicht**, sie kennt weder die Frist noch den Versuchszähler.

        **Das Kennwort geht genau einmal über diesen Weg**, und danach ist die Zahl tot.
        Ein Gerät, das es hat, benutzt von da an die gewöhnliche Anmeldung.

        *Ein Weg, über den ein Geheimnis zweimal herauskommt, ist kein Austausch, sondern
        eine Ausgabestelle.*
        """
        if not isinstance(wunsch, dict):
            self._fehler("Zum Verbinden braucht es die Zahl oder den Schlüssel in einem JSON-Objekt.")
            return
        if "schluessel" in wunsch:
            if not kopplung.pruefe_schluessel(type(self).schluessel_offen, wunsch["schluessel"]):
                print("  Verbinden abgelehnt: Der Schlüssel gilt nicht.")
                self._sende({"verbunden": False, "satz": SATZ_SCHLUESSEL_GILT_NICHT}, 403)
                return
            print("  Ein Gerät hat sich verbunden. Der Schlüssel ist damit verbraucht.")
            self._sende_verbunden(self._geraeteart())
            return
        offen = type(self).kopplung_offen
        if offen is None:
            # Kann nur erreicht werden, wenn zwischen Tuer und hier die Kopplung
            # geschlossen wurde. Dann ist Ablehnen richtig, nicht Abstuerzen.
            self._fehler("Auf dieser HomeStation ist gerade kein Verbinden offen.", 403)
            return

        antwort = kopplung.pruefe(offen, wunsch.get("pin"))
        if not antwort["angenommen"]:
            # DAS GERAET HOERT DEN UNBESTIMMTEN SATZ, nicht den genauen Grund — sonst
            # halbierte sich die Arbeit dessen, der raet. Der genaue Grund geht an die
            # HomeStation, also in das Fenster, in dem die Flaeche gestartet wurde.
            print(f"  Verbinden abgelehnt: {antwort['grund']} "
                  f"(noch {antwort['versuche_uebrig']} Versuche)")
            satz = self._satz_zur_zahl()
            if antwort["stand"] == kopplung.STAND_AUFGEBRAUCHT:
                print("  Koppeln:    Die Zahl ist nach den Fehlversuchen geschlossen.")
            self._sende({"verbunden": False, "satz": satz}, 403)
            return

        print("  Ein Gerät hat sich verbunden. Die Zahl ist damit verbraucht.")
        self._sende_verbunden(self._art_der_zahl())

    def _sende_verbunden(self, art) -> None:
        """Gelungen, mit Zahl oder Schlüssel: Der Zähler beginnt neu, und das Kennwort geht hinaus."""
        type(self).kopplung_ungenutzt = 0
        self._vermerke_kopplung(art)
        # DER SATZ SAGT NUR, WAS DER SERVER WEISS (Befund der Durchsicht D-SERVER,
        # 22.09.2026): Hier stand «Dieses Gerät merkt sich die Anmeldung». Die App legt
        # sie in den Schluesselbund, ein Browser auf der Koppelseite nicht von selbst —
        # und ob irgendwer sie aufhebt, kann der Server nicht wissen. Wahr ist fuer beide:
        # Sie kommen nur dieses eine Mal.
        self._sende({"verbunden": True, "benutzer": BENUTZER,
                     "kennwort": self.kennwort,
                     "satz": SATZ_VERBUNDEN,
                     "zugang": self._zugang()})

    def _zugang(self) -> dict:
        """Unter welcher Adresse das Gerät den Heim-PC **künftig** erreicht (Entscheid 83).

        * Kam die Anfrage über den verschlüsselten Zuhörer im Heimnetz (``--heimnetz``):
          seine Adresse und der Fingerabdruck seines Zertifikats — der Mac heftet ihn an.
        * Sonst (über Tailscale Serve, oder direkt): ``adresse`` ist ``None`` und heisst
          **«dieselbe, unter der gefragt wurde»**. Der Server weiss nicht, unter welchem Namen
          ihn Tailscale Serve erreichbar macht; der Mac weiss es — er hat dort gefragt.
        """
        zugang = getattr(getattr(self, "server", None), "heimnetz_zugang", None)
        if zugang:
            return {"weg": "heimnetz", "adresse": zugang["adresse"],
                    "zertifikat_sha256": zugang["zertifikat_sha256"]}
        return {"weg": "wie_gefragt", "adresse": None, "zertifikat_sha256": None}

    def _adresse_fuer_andere(self) -> tuple[str | None, str]:
        """Womit der Link für ein anderes Gerät beginnt, und was hinter dem Schlüssel steht.

        Über Tailscale prüft das Gerät das Zertifikat selbst. Im Heimnetz ist es selbst unterschrieben:
        Dort steht sein Fingerabdruck mit im Link, damit der Mac den Schlüssel niemand anderem schickt.
        """
        adresse = tailscale_adresse(type(self).hauptanschluss)
        if adresse:
            return adresse, ""
        zugang = type(self).zugang_im_heimnetz
        if zugang:
            return zugang["adresse"], f"&zertifikat={zugang['zertifikat_sha256']}"
        return None, ""

    def _suche_adresse(self) -> None:
        """Wird ein Link verlangt, die Adresse dazu suchen, **vor** der Reihe: Tailscale lässt sich
        manchmal Zeit, und darauf soll keine andere Anfrage warten (A1529)."""
        try:
            wunsch = json.loads(self._rumpf or b"")
        except ValueError:
            return
        if isinstance(wunsch, dict) and wunsch.get("schluessel") is True:
            self._linkaufruf = next(type(self).linkaufrufe)
            self._anfang = self._adresse_fuer_andere()

    # ------------------------------------------------------------- das Gerätebuch
    def _kopf(self, name: str):
        """Ein Kopf der Anfrage, ohne auf die Schreibung zu achten — auch, wenn eine Probe
        statt der Kopfzeilen ein gewöhnliches Wörterbuch hereingibt."""
        koepfe = getattr(self, "headers", None)
        if koepfe is None:
            return None
        wert = koepfe.get(name)
        if wert is None and isinstance(koepfe, dict):
            wert = next((v for k, v in koepfe.items() if k.lower() == name.lower()), None)
        return wert

    def _geraeteart(self):
        """Die Art des fragenden Geräts aus ``X-Geraet`` — nur eine aus
        :data:`aiimaging.geraetebuch.BUCHARTEN` (``ipad`` oder der Probename ``ipad-probe``,
        Befund 308 B1: die Probe steht in einem eigenen Eintrag), sonst ``None``."""
        art = (self._kopf(KOPF_GERAET) or "").strip().lower()
        return art if art in geraetebuch.BUCHARTEN else None

    def _geraeteweg(self) -> str:
        return "mac" if (self._kopf(KOPF_WEG) or "").strip().lower() == "mac" else "direkt"

    @classmethod
    def _buch(cls) -> dict:
        """Das Gerätebuch **dieses Servers** — beim ersten Gebrauch von der Platte gelesen.

        Über ``cls.__dict__`` und nicht über die Vererbung: Jeder Server (und jede Probe) baut
        sich eine eigene Klasse, und ein Buch auf der Grundklasse teilten sie alle.
        """
        if "_geraetebuch" not in cls.__dict__:
            cls._geraetebuch = geraetebuch.lies(cls.geraetebuch_datei)
        return cls._geraetebuch

    def _schreibe_buch(self, art: str) -> None:
        """Das Buch auf die Platte, wenn es eine Datei hat. **Ein Fehler hält nichts auf**: Die
        Anfrage geht weiter, im Fenster steht der Grund (ohne Inhalt des Buchs)."""
        klasse = type(self)
        if klasse.geraetebuch_datei is None:
            return
        buch = klasse._buch()
        try:
            geraetebuch.schreibe(klasse.geraetebuch_datei, geraetebuch.zum_schreiben(buch))
            geraetebuch.gemerkt(buch, art)
        except OSError as fehler:
            print(f"  Gerätebuch: nicht geschrieben ({fehler.strerror or fehler}).")

    def _vermerke_geraet(self) -> None:
        """Eine angemeldete Anfrage eines iPad vermerken (``X-Geraet: ipad``)."""
        art = self._geraeteart()
        if art is None:
            return
        with Flaeche.geraete_sperre:
            if geraetebuch.vermerke_anfrage(type(self)._buch(), art, weg=self._geraeteweg()):
                self._schreibe_buch(art)

    def _art_der_zahl(self):
        """Welchem Gerät die Zahl galt, für das Gerätebuch: einem iPad oder ``None``.

        Woran das erkennbar ist: am Kopf ``X-Geraet: ipad`` (ab 0.2.12). Fehlt er (ein
        älteres iPad), galt die Zahl einem iPad, wenn der Mac sie über ``POST /api/kopplung``
        geholt hat («iPad koppeln»). Eine Zahl, die sich ein Mac **selbst** angefordert hat,
        ist nie eine fürs iPad.
        """
        art = self._geraeteart()
        if art is None and self._kopf(KOPF_GERAET) is None:
            if type(self).kopplung_vom_mac and not type(self).kopplung_angefordert:
                art = "ipad"
        return art

    def _vermerke_kopplung(self, art) -> None:
        """Ein gelungenes Koppeln ins Gerätebuch, wenn es einem iPad galt."""
        if art is None:
            return
        with Flaeche.geraete_sperre:
            geraetebuch.vermerke_kopplung(type(self)._buch(), art, weg=self._geraeteweg())
            self._schreibe_buch(art)

    def _geraete(self, weg) -> None:
        """``GET /api/geraete`` — **mit Anmeldung**: was das Gerätebuch über das iPad weiss.

        ``{"ipad": {"gekoppelt", "gekoppelt_vor_s", "zuletzt_gesehen_s", "weg"}}`` — ohne
        Geheimnis, ohne Namen, ohne Adresse. Was der Mac daraus macht, entscheidet sein Kern
        (``Ipadzeile``).
        """
        with Flaeche.geraete_sperre:
            self._sende(geraetebuch.antwort(type(self)._buch()))

    def _hallo(self, weg) -> None:
        """``GET /api/hallo`` — **ohne Anmeldung, ohne Geheimnis, ohne Rechnernamen.**

        Der Mac fragt bei der Suche jeden Kandidaten (Tailscale-Gerät, Bonjour-Fund); wer so
        antwortet, ist ein Heim-PC dieser App und darf in die Liste. Mehr verrät der Weg nicht:
        nicht, ob gerade eine Zahl offen ist, nicht, wie der Rechner heisst.
        """
        # DER SCHLUESSEL IST DER NAME (heute «visbox»), wie der Benutzer: Der Mac liest ihn aus
        # `Marke.name` — nach der Umbenennung (Entscheid 34) gehen beide Seiten zusammen mit.
        self._sende({NAME.lower(): True, "fassung": aiimaging.__version__,
                     "name": f"{NAME} Heim-PC"})

    def _kopplung_anfordern(self, wunsch: dict) -> None:
        """``POST /api/kopplung/anfordern`` — eine Zahl für einen Mac, **am Heim-PC gezeigt.**

        **Der Anlass** (Owner-Entscheid 83, 13.10.2026): Der Mac koppelt sich selbst. Er
        fordert hier eine Zahl an; sie erscheint im Fenster des Dienstes und als Mitteilung
        (83a). Der Mensch tippt sie am Mac ein, und ``POST /api/verbinden`` gibt dafür
        Benutzer und Kennwort heraus — wie bei jeder Kopplung. Es gelten fünf Minuten, einmal,
        drei Versuche (``kopplung.FRIST_ANGEFORDERT_S``, ``VERSUCHE_ANGEFORDERT``).

        **Die Antwort trägt die Zahl nie** — nur, dass sie angezeigt wurde und bis wann sie
        gilt. Sonst bekäme sie jeder, der fragen kann.

        **Gedrosselt:** höchstens eine neue Zahl je ``kopplung.DROSSEL_ANGEFORDERT_S``. Kommt
        die Anforderung früher und gilt die letzte angeforderte noch, **bleibt sie** (die
        Antwort sagt «steht schon da»); gilt sie nicht mehr, kommt 429 mit der Wartezeit.
        Eine neue Zahl ersetzt die vorige angeforderte, sonst gälten zwei zugleich.

        **Obergrenze** (A1470): Nach ``kopplung.UNGENUTZT_FREI`` Zahlen, die niemand brauchte,
        wächst die Wartezeit (``kopplung.drossel_nach``), bis ein Koppeln gelingt, ein Tag ohne neue
        Zahl vergeht (``kopplung.ungenutzt_nach``) oder der Server neu startet. **Die Zahl des Besitzers bleibt:** Solange eine gilt, die er angemeldet
        (``POST /api/kopplung``) oder beim Start (``--kopplung``) holte, gibt es hier 429.

        **Das Fenster des Dienstes ist ein Protokoll**, und hier steht die Zahl darin —
        anders als bei ``POST /api/kopplung``. Das ist Entscheid 83a: Der Heim-PC muss sie
        zeigen, sonst kann niemand sie ablesen. Sie gilt fünf Minuten und einmal; im
        Protokoll von gestern ist sie tot.
        """
        if not self.kennwort:
            self._fehler(f"{NAME} läuft am Heim-PC ohne Kennwort — es gibt nichts, was eine "
                         f"Zahl übergeben könnte. Dort mit --kennwort-datei starten "
                         f"(betrieb/README.md).")
            return
        klasse = type(self)
        klasse.kopplung_ungenutzt = kopplung.ungenutzt_nach(klasse.kopplung_ungenutzt,
                                                            klasse.kopplung_ausgegeben_um)
        warten = kopplung.naechste_anforderung_in(
            klasse.kopplung_angefordert_um,
            drossel_s=kopplung.drossel_nach(klasse.kopplung_ungenutzt))
        offen = klasse.kopplung_offen
        if self._kopplung_gilt() and not klasse.kopplung_angefordert:
            warten = max(warten, offen.faellig - time.monotonic())
            self._sende({"angezeigt": False, "warten_s": math.ceil(warten),
                         "satz": f"Es gilt gerade eine andere Zahl. Eine neue gibt es in "
                                 f"{_dauer(warten)}."}, 429)
            return
        if warten > 0:
            if (offen is not None and klasse.kopplung_angefordert
                    and kopplung.stand(offen) == kopplung.STAND_OFFEN):
                self._sende({"angezeigt": True, "neu": False, "gilt_bis": offen.gilt_bis,
                             "gilt_noch_s": int(max(0.0, offen.faellig - time.monotonic())),
                             "versuche": offen.versuche_uebrig,
                             "satz": f"Die Zahl steht schon am Heim-PC, gültig bis "
                                     f"{offen.gilt_bis}. Eine neue gibt es in "
                                     f"{_dauer(warten)}."})
                return
            satz = f"Eine neue Zahl gibt es in {_dauer(warten)}."
            if klasse.kopplung_ungenutzt >= kopplung.UNGENUTZT_FREI:
                satz += (f" Zu viele Zahlen blieben ungenutzt. Wer nicht warten will, kann am "
                         f"Heim-PC mit --koppel-link einen Link holen oder {NAME} dort neu starten.")
            self._sende({"angezeigt": False, "warten_s": math.ceil(warten), "satz": satz}, 429)
            return
        if offen is not None:
            kopplung.schliesse(offen)
        neu = kopplung.eroeffne(frist_s=kopplung.FRIST_ANGEFORDERT_S,
                                versuche=kopplung.VERSUCHE_ANGEFORDERT)
        klasse.kopplung_offen = neu
        klasse.kopplung_vom_mac = False
        klasse.kopplung_angefordert = True
        klasse.kopplung_angefordert_um = klasse.kopplung_ausgegeben_um = time.monotonic()
        klasse.kopplung_ungenutzt += 1
        (klasse.zeige_zahl or zeige_zahl_im_fenster)(neu)
        self._sende({"angezeigt": True, "neu": True, "gilt_bis": neu.gilt_bis,
                     "gilt_noch_s": int(kopplung.FRIST_ANGEFORDERT_S),
                     "versuche": kopplung.VERSUCHE_ANGEFORDERT,
                     "satz": f"Zahl am Heim-PC angezeigt, gültig bis {neu.gilt_bis} — "
                             f"einmal, {kopplung.VERSUCHE_ANGEFORDERT} Versuche."})

    def _kopplung_oeffnen(self, wunsch: dict) -> None:
        """Eine neue Zahl zum Koppeln — **nur angemeldet**, nur mit Kennwort am Server.

        **Der Anlass** (Owner-Entscheid 63, 01.10.2026): Unterwegs spricht das iPad über
        Tailscale direkt mit dem Heim-PC. Der Dienst dort läuft dauerhaft mit
        ``--kennwort-datei`` und ohne ``--kopplung`` — eine offene Zahl gab es also nie.
        Der Mac, der angemeldet ist, holt sie hier und zeigt sie; das iPad tippt sie ein
        und bekommt über ``POST /api/verbinden`` Benutzer und Kennwort, wie beim Start mit
        ``--kopplung``.

        **Dieselben Regeln wie** ``--kopplung``: :func:`aiimaging.kopplung.eroeffne`, also
        120 s (seit 20.10.2026, Entscheid 102b; vorher 600 s), fünf Versuche, verbraucht nach dem ersten Erfolg. Eine noch offene Zahl wird
        **ersetzt** und vorher geschlossen — sonst gälten zwei Zahlen zugleich, und wer die
        alte abgelesen hat, käme damit noch herein.

        **Keine Ausnahme an der Tür**: Wer die Zahl holen will, ist schon angemeldet.
        **Die Zahl geht nur in diese Antwort** — kein ``print``, kein Protokoll. Sie ist
        ein Geheimnis von zwei Minuten, und das Fenster des Dienstes ist ein Protokoll.

        Ohne Kennwort am Server gäbe es nichts zu übergeben (wie in :func:`baue_server`):
        Satz statt Kopplung.

        **Mit** ``{"schluessel": true}`` (A1482) gibt es statt der Zahl einen langen Schlüssel, den
        kein Fehlversuch schliesst. Eine offene Zahl bleibt dabei, wie sie ist. Dazu kommen der
        ganze Link und sein Bild (A1529), wenn der Server seine Adresse kennt.

        **Mit** ``{"stand": "<schluessel>"}`` sagt die Antwort nur, ob dieser Schlüssel noch offen,
        verbraucht oder abgelaufen ist: Danach verschwindet das Bild. Steht ``"zurueck": true`` dabei,
        läuft er vorher ab: So macht ein abgebrochenes Koppeln seinen Link ungültig (A1638).

        **Es gilt der Link des letzten Aufrufs** (A1699), auch wenn Tailscale einen früheren länger warten
        liess. Der frühere bekommt dann 409 mit Satz und keinen Schlüssel.
        """
        if not self.kennwort:
            self._fehler(f"{NAME} läuft ohne Kennwort — es gibt nichts, was eine Zahl "
                         f"übergeben könnte. Mit --kennwort-datei oder --kennwort-erzeugen "
                         f"starten, dann gibt es hier eine Zahl.")
            return
        if isinstance(wunsch, dict) and "stand" in wunsch:
            frage = (kopplung.nimm_schluessel_zurueck if wunsch.get("zurueck") is True
                     else kopplung.schluesselstand)
            stand = frage(type(self).schluessel_offen, wunsch["stand"])
            if any(kopplung.schluesselstand(alt, wunsch["stand"]) == kopplung.STAND_VERBRAUCHT
                   for alt in type(self).schluessel_verbraucht):
                stand = kopplung.STAND_VERBRAUCHT
            self._sende({"stand": stand})
            return
        if isinstance(wunsch, dict) and wunsch.get("schluessel") is True:
            klasse = type(self)
            if self._linkaufruf < klasse.letzter_linkaufruf:
                self._fehler(SATZ_LINK_UEBERHOLT, 409)
                return
            klasse.letzter_linkaufruf = self._linkaufruf
            anfang, zusatz = self._anfang
            alt, neu = klasse.schluessel_offen, kopplung.eroeffne_schluessel()
            if alt is not None and alt.verbraucht:
                klasse.schluessel_verbraucht = (*klasse.schluessel_verbraucht, alt)[-8:]
            klasse.schluessel_offen = neu
            pfad = f"{WEG_KOPPELN}#{neu.wert}"
            link = anfang and f"{anfang}{pfad}{zusatz}"
            self._sende({"schluessel": neu.wert, "pfad": pfad, "link": link,
                         "bild": link and kopplung.koppelbild(link),
                         "ohne_bild": None if link else SATZ_OHNE_ADRESSE,
                         "rechner": anfang and anfang.partition("://")[2],
                         "zeichen": heimnetz.zeichen(zusatz.partition("=")[2]) if zusatz else None,
                         "gilt_noch_s": int(kopplung.FRIST_SCHLUESSEL_S),
                         "satz": f"Der Schlüssel gilt {_dauer(kopplung.FRIST_SCHLUESSEL_S)} für EIN "
                                 f"Gerät. Ein neuer ersetzt ihn."})
            return
        alt = type(self).kopplung_offen
        if alt is not None:
            kopplung.schliesse(alt)
        neu = kopplung.eroeffne()
        type(self).kopplung_offen = neu
        type(self).kopplung_vom_mac = True
        type(self).kopplung_angefordert = False
        type(self).kopplung_ausgegeben_um = time.monotonic()
        minuten = int(kopplung.FRIST_S // 60)
        self._sende({"zahl": neu.pin, "gilt_noch_s": int(kopplung.FRIST_S),
                     "satz": f"Diese Zahl gilt {minuten} Minuten für EIN Gerät: auf dem "
                             f"iPad eintippen. Danach ist sie verbraucht, nach "
                             f"{kopplung.VERSUCHE} Fehlversuchen tot; eine neue Zahl "
                             f"ersetzt sie."})

    def _anlegen(self, wunsch: dict) -> None:
        """Ruft :func:`aiimaging.arbeitsgang.lege_an` — und sonst nichts."""
        ordner, modell = wunsch.get("ordner"), wunsch.get("modell")
        if not ordner or not modell:
            self._fehler("Es fehlt der Projektordner oder die Modelldatei.")
            return
        if not (isinstance(ordner, str) and isinstance(modell, str)
                and isinstance(wunsch.get("einstellungen") or {}, dict)
                and "\0" not in ordner + modell):
            self._fehler("Ordner und Modell sind Text ohne Nullzeichen, "
                         "Einstellungen ein Objekt.")
            return
        # EIN TIPPFEHLER BEIM ANLEGEN IST KEINE «NEUERE FASSUNG» (A1641): Was neu kommt, muss bekannt sein.
        fremd = kette.trenne_einstellungen(wunsch.get("einstellungen"))[1]
        if fremd:
            self._fehler(f"Diese Einstellung kennt das Programm nicht: {', '.join(f'«{n}»' for n in fremd)}. "
                         "Die Mappe wurde nicht angelegt.")
            return
        try:
            ergebnis = arbeitsgang.lege_an(
                Path(ordner), Path(modell), name=wunsch.get("name"),
                einstellungen=wunsch.get("einstellungen") or {})
        except (arbeitsgang.ArbeitsgangError, projekt.ProjektError) as fehler:
            self._fehler(str(fehler))
            return
        except (importeur.ImporteurError, seams.SeamError, OSError,
                subprocess.SubprocessError) as fehler:
            if isinstance(fehler, OSError) and (fehler.errno in _VOLL | _GESPERRT):
                self._dateifehler(fehler)
                return
            # A1196: auch ohne Werkzeug eine ganze Antwort, mit Satz und ohne Pfad.
            self._fehler(importeur.satz_zum_fehlschlag(modell, fehler))
            return
        # ABGELEHNT IST KEIN FEHLER, sondern ein Befund — und er steht im Projekt. Ihn
        # hier zu einem Fehler zu machen hiesse, dem Benutzer die Mappe wegzunehmen, in
        # der die Begruendung steht.
        self._sende({"angelegt": True, "import": ergebnis["projekt"]["import"]})

    def _einstellungen(self, wunsch: dict) -> None:
        """Einstellungen ändern — **und vorher die Kette damit bauen lassen.**

        Die Fläche prüft die Werte nicht selbst. Sie legt sie der Bibliothek vor und lässt
        **die** urteilen: Baut :func:`aiimaging.kette.baue_kette` damit einen Graphen, sind
        sie brauchbar; wirft sie, kommt ihr Satz zurück und **es wird nichts gespeichert.**

            *Eine Oberfläche, die eigene Regeln über zulässige Werte kennt, hat dieselbe
            Regel zweimal — und die zweite veraltet, ohne dass jemand es merkt.*

        **Und warum nichts gespeichert wird, wenn es nicht baut:** Ein Projekt, dessen
        Einstellungen keine Kette ergeben, sieht in der Mappe aus wie jedes andere. Der
        Fehler fiele erst beim nächsten Lauf auf — und dann an einer Stelle, die mit ihm
        nichts zu tun hat.

        **Zwei Fenster überschreiben sich nicht (A1338).** Die Seite schickt nur, was geändert
        wurde, und zu jedem Feld in ``gesehen``, welchen Wert sie beim Laden sah (``null``: nicht
        gesetzt). Steht dort inzwischen etwas anderes, wird **nichts** gespeichert: 409 mit einem
        Satz und ``geaendert`` (den Feldern). Wer verschiedene Felder ändert, stört sich nicht.

        Ohne ``gesehen`` (das iPad, ein eigenes Skript) gilt wie bisher genau das, was die Anfrage
        nennt; sie nennt nur, was sie setzen will. Nur eine Seite von vor A1338 schickt alle
        Felder, und die wird abgewiesen (:data:`SATZ_ALTE_SEITE`).

        Die Knotenansicht kennt keinen Pfad und nennt ihre Mappe mit ``ort`` (A1481).
        """
        ordner = wunsch.get("ordner") or self.ordner
        if "ort" in wunsch:
            ordner = self._ordner_zum_ort(wunsch["ort"])
            if not ordner:
                self._fehler(f"Die {NAME} ist neu gestartet und kennt diese Ansicht nicht mehr. Nichts "
                             "ist geändert.", 409)
                return
            ordner = self._fuer_dieses_geraet(ordner)
        if not ordner:
            self._fehler("Kein Projektordner angegeben.")
            return
        neu_werte = wunsch.get("einstellungen")
        if not isinstance(neu_werte, dict):
            self._fehler("Es fehlen die Einstellungen.")
            return
        gesehen = wunsch.get("gesehen")
        if gesehen is not None and not isinstance(gesehen, dict):
            self._fehler("'gesehen' nennt je Feld den Wert, den die Seite zeigte.")
            return

        try:
            auf = projekt.oeffne(Path(ordner))
        except projekt.ProjektError as fehler:
            self._fehler(str(fehler), 404)
            return

        p = auf["projekt"]
        einfuhr = p.get("import") or {}
        # DIE ACHSE GILT DEM MODELL, DAS DIE ANSICHT ZEIGT (A1617, M1): Wurde es inzwischen ersetzt,
        # setzt sie nichts. Fehlt `modell` ganz (ein eigenes Skript), wie bisher.
        if "up_axis" in neu_werte and "modell" in wunsch \
                and not knotenweg.ist_modell_der_mappe(ordner, wunsch.get("modell")):
            self._fehler("Das Modell dieser Mappe ist inzwischen ein anderes oder fehlt. Nichts ist geändert."
                         + ("" if "ort" in wunsch else " Lade die Seite neu."), 409)     # der Knoten sagt es selbst
            return
        # WAS AUF `None` GESETZT WIRD, WIRD ENTFERNT und nicht als `None` gespeichert.
        # Der Unterschied ist derselbe wie ueberall in diesem Projekt: «nicht gesetzt»
        # heisst «es gilt die Vorgabe», `None` hiesse «ausdruecklich nichts».
        gemischt = dict(p.get("einstellungen") or {})
        if gesehen is None:
            alle = {name for name in inspect.signature(kette.baue_kette).parameters
                    if _angeboten(name, {})}
            if alle <= set(neu_werte):
                self._fehler(SATZ_ALTE_SEITE, 409)
                return
        else:
            felder = _inzwischen_geaendert(gemischt, neu_werte, gesehen)
            if felder:
                self._sende({"fehler": _satz_inzwischen_geaendert(felder, gemischt),
                             "geaendert": felder}, 409)
                return
        for name, wert in neu_werte.items():
            if wert is None:
                gemischt.pop(name, None)
            else:
                gemischt[name] = wert

        if einfuhr.get("glb"):
            # WAS SCHON IN DER MAPPE STAND UND HIER NIEMAND KENNT, HÄLT DAS SPEICHERN NICHT AUF (A1641).
            # Neu Geschicktes wird weiter geprüft.
            fremd = kette.trenne_einstellungen(p.get("einstellungen"))[1]
            probe = {n: w for n, w in gemischt.items() if n not in fremd or n in neu_werte}
            probe.pop("ifc_path", None)
            if not probe.get("up_axis") and einfuhr.get("hochachse_steht_fest"):
                probe["up_axis"] = einfuhr["hochachse"]
            # EINE MAPPE OHNE PROMPT DARF IHRE HOCHACHSE BEKOMMEN (Generalprobe 373, S11/B9). Die
            # Kette prueft den Prompt vor allem anderen; eine Mappe der Knotenansicht traegt ihn
            # aber am Prompt-Knoten, nicht in den Einstellungen — und «Hochachse setzen» kam mit
            # «prompt fehlt» zurueck. Fuer die PROBE steht dann ein Platzhalter da; gespeichert
            # wird er nicht. Wer ausdruecklich einen leeren Prompt setzt, bleibt abgewiesen.
            # UND SIE DARF IHREN PROMPT BEKOMMEN, BEVOR JEMAND SAGT, WAS OBEN IST (A1198). Auch hier
            # steht der Platzhalter nur in der Probe: Gerechnet wird ohne Angabe nicht
            # (`_fehlt_oben`), und eine gespeicherte, die niemand deuten kann, bleibt, wie sie ist.
            # Schickt jemand an der Seite vorbei eine unlesbare Achse, sagt es die Bibliothek.
            if not _achse_der_mappe(einfuhr, probe) and not neu_werte.get("up_axis"):
                probe["up_axis"] = "Y"
            if "prompt" not in neu_werte and not str(probe.get("prompt") or "").strip():
                probe["prompt"] = PROBE_PROMPT
            try:
                kette.baue_kette(glb_path=einfuhr["glb"], **probe)
            except kette.KettenError as fehler:
                self._fehler(_satz_der_kette(fehler))
                return
            except (TypeError, ValueError) as fehler:
                if "unexpected keyword" not in str(fehler):
                    self._fehler(_satz_falscher_wert(einfuhr["glb"], probe))
                    return
                # EIN UNBEKANNTER FELDNAME landet hier — `baue_kette` kennt ihn nicht.
                # Das ist keine Programmmeldung fuer den Benutzer, sondern eine Auskunft
                # ueber seine Eingabe, und sie wird als solche formuliert.
                self._fehler(f"Diese Einstellung kennt das Programm nicht: {fehler}")
                return

        achse_vorher = knotenweg.hochachse_der_mappe(p) or "Y"
        p["einstellungen"] = gemischt
        if (knotenweg.hochachse_der_mappe(p) or "Y") != achse_vorher:
            p.setdefault("hochachse_zuerst", achse_vorher)        # für die Bilder von vorher (A1617)
        if "up_axis" in neu_werte:
            einfuhr.pop("hochachse_vorher", None)            # beantwortet (A1481)
        try:
            projekt.speichere(p, Path(ordner))
        except projekt.ProjektKollision as fehler:
            # HIER WIRD NICHT WIEDERHOLT, und das ist der Unterschied zur Skizze.
            #
            # Eine Skizze kommt DAZU — sie laesst sich auf dem neuen Stand noch einmal
            # eintragen, ohne dass jemandem etwas fehlt. Eine Einstellung ERSETZT: Wer
            # sie auf dem neuen Stand wiederholte, wuerfe die Einstellung des anderen
            # weg, und genau davor soll diese Sperre schuetzen.
            #
            # *Wiederholen darf, was hinzufuegt. Was ersetzt, muss fragen.*
            if gesehen is not None:
                self._sende({"fehler": SATZ_GLEICHZEITIG, "geaendert": []}, 409)
                return
            self._fehler(f"{fehler} Die Seite neu laden zeigt den neuen Stand.")
            return
        except projekt.ProjektError as fehler:
            self._fehler(str(fehler))
            return
        except OSError as fehler:
            self._dateifehler(fehler, "Die Einstellungen sind nicht gespeichert. ")
            return
        self._sende({"gespeichert": True, "einstellungen": gemischt})

    def _skizze(self, wunsch: dict) -> None:
        """Eine Zeichnung ablegen und in der Mappe vermerken — **die Eingabe von E23.**

        Die Fläche schreibt die Datei und ruft
        :func:`aiimaging.projekt.vermerke_skizze`. Sie entscheidet dabei **nichts** über
        die Skizze: nicht, ob sie etwas taugt, und nicht, was daraus wird.

        **Warum die Bildpunkte hier hereinkommen und nicht ein Pfad.** Bei allem anderen
        gilt in diesem Projekt der umgekehrte Satz — *was als Absicht ankommt, lässt sich
        später anders ausführen.* Eine Zeichnung **ist** aber die Absicht; sie hat vor
        diesem Augenblick keine Datei, weil sie im Browser entstanden ist. Ein Pfad wäre
        hier ein Pfad auf etwas, das es noch nicht gibt.

        **Der Schlüssel gegen Doppelsendung** (``schluessel``, freiwillig, seit dem
        22.09.2026): Kommt derselbe zweimal, geht die erste Antwort noch einmal hinaus, und
        es entsteht keine zweite Datei. Siehe :class:`Eingangsbuch` — auch dafür, was er
        nach einem Neustart nicht mehr weiss.
        """
        ordner = wunsch.get("ordner") or self.ordner
        roh = wunsch.get("png_base64") or ""
        if not ordner or not roh:
            self._fehler("Es fehlt der Projektordner oder die Zeichnung.")
            return
        schluessel = wunsch.get("schluessel")
        if schluessel is not None and (not isinstance(schluessel, str)
                                       or not SCHLUESSEL_FORM.fullmatch(schluessel)):
            self._fehler("Der Schlüssel gegen Doppelsendung hat 8 bis 128 Zeichen aus "
                         "Buchstaben, Ziffern, Punkt, Bindestrich und Unterstrich. Ohne "
                         "Schlüssel schicken geht auch — dann schützt nichts vor einer "
                         "zweiten Datei.")
            return

        try:
            bytes_ = pruefe_skizzenbytes(roh)
        except FlaechenError as fehler:
            self._fehler(str(fehler))
            return

        with EINGANG.sperre:
            abdruck = hashlib.sha256(bytes_).hexdigest()
            if schluessel is not None:
                frueher = EINGANG.nachsehen(ordner, schluessel)
                if frueher is not None and frueher[0] != abdruck:
                    # DERSELBE SCHLUESSEL, EINE ANDERE ZEICHNUNG. Als Wiederholung
                    # behandelt, ginge die zweite Zeichnung still verloren.
                    self._fehler("Dieser Schlüssel ist schon mit einer ANDEREN Zeichnung "
                                 "angekommen. Eine neue Zeichnung braucht einen neuen "
                                 "Schlüssel — abgelegt wurde nichts.")
                    return
                if frueher is not None:
                    self._sende(dict(frueher[1]))
                    return
            antwort = self._lege_ab(Path(ordner), bytes_, wunsch)
            if antwort is None:
                return
            if schluessel is not None:
                antwort["schluessel"] = schluessel
                EINGANG.vermerke(ordner, schluessel, abdruck, antwort)
        self._sende(antwort)

    def _lege_ab(self, ordner: Path, bytes_: bytes, wunsch: dict):
        """Datei schreiben, in der Mappe vermerken, speichern. ``None`` heisst: Die Absage
        ist schon hinausgegangen."""
        try:
            p = projekt.oeffne(ordner)["projekt"]
            ziel = _lege_skizze_ab(ordner, bytes_, _belegte_namen(p))
            bemerkung = _bemerkung(wunsch.get("bemerkung"), wunsch.get("name"))
            projekt.vermerke_skizze(
                p, skizze=ziel.name, ueber=wunsch.get("ueber") or None,
                bemerkung=bemerkung)
            try:
                projekt.speichere(p, ordner)
            except projekt.ProjektKollision:
                # EINMAL WIEDERHOLEN, UND ZWAR HIER UND NICHT BEIM BENUTZER.
                #
                # Die Datei liegt an diesem Punkt schon auf der Platte. Wer jetzt nur
                # meldete «geht nicht», liesse eine Zeichnung zurueck, die es gibt und
                # die in keiner Mappe steht — unsichtbar, und beim naechsten Aufraeumen
                # weg. *Eine Zeichnung, die niemand mehr findet, ist verloren, auch wenn
                # ihre Datei noch da ist.*
                #
                # Wiederholen ist hier unbedenklich, weil ein Vermerk HINZUFUEGT: Auf dem
                # neuen Stand steht danach beides, die Arbeit des anderen und diese
                # Skizze. Genau EINMAL — kommt es zweimal in Folge, laeuft drueben etwas,
                # das schneller schreibt als wir, und dann ist Melden die richtige
                # Antwort.
                frisch = projekt.oeffne(ordner)["projekt"]
                projekt.vermerke_skizze(
                    frisch, skizze=ziel.name, ueber=wunsch.get("ueber") or None,
                    bemerkung=bemerkung)
                projekt.speichere(frisch, ordner)
        except projekt.ProjektError as fehler:
            self._fehler(str(fehler))
            return None
        except OSError as fehler:
            self._dateifehler(fehler, "Die Zeichnung ist nicht gespeichert. ")
            return None
        return {"abgelegt": True, "skizze": ziel.name, "hinweis": HINWEIS_SKIZZE_OHNE_WEG}

    def _benennen(self, wunsch: dict) -> None:
        """Ruft :func:`aiimaging.projekt.benenne` — ein eigener Name für ein Bild oder eine
        Skizze (Entscheid 19). Die Datei behält ihren Namen nach der Zeit.

        **``titel`` muss im Rumpf stehen**, auch als ``null`` (das nimmt den Namen
        zurück). Ein fehlendes Feld als «zurücknehmen» zu lesen hiesse, dass ein
        vergessenes Feld einen Namen löscht.

        **Bei einer Kollision wird nicht wiederholt** — ein Name ersetzt einen anderen,
        und *was ersetzt, muss fragen* (wie bei den Einstellungen).
        """
        ordner = wunsch.get("ordner") or self.ordner
        if not ordner:
            self._fehler("Kein Projektordner angegeben.")
            return
        if "titel" not in wunsch:
            self._fehler("Es fehlt der Name (titel). Mit null wird ein Name "
                         "zurückgenommen — dann gilt wieder der Name nach der Zeit.")
            return
        try:
            ergebnis = projekt.benenne(
                Path(ordner), titel=wunsch.get("titel"), bild=wunsch.get("bild"),
                skizze=wunsch.get("skizze"), von_stand=wunsch.get("von_stand"))
        except projekt.ProjektKollision as fehler:
            self._fehler(f"{fehler} Die Seite neu laden zeigt den neuen Stand.")
            return
        except projekt.ProjektError as fehler:
            self._fehler(str(fehler))
            return
        except OSError as fehler:
            self._dateifehler(fehler, "Der Name ist nicht gespeichert. ")
            return
        self._sende({"benannt": True, "eintrag": ergebnis["eintrag"],
                     "stand_nr": ergebnis["projekt"].get("stand_nr")})

    def _abbrechen(self, wunsch: dict) -> None:
        """Den laufenden Lauf anhalten (Entscheid 31) — **zwischen zwei Knoten.**

        Die Fläche setzt nur ein Zeichen; gefragt wird es von
        :func:`aiimaging.kette.fuehre_aus` vor jedem Knoten (``abbrechen``). **Der Knoten,
        der gerade rechnet, rechnet zu Ende** — ein Blender-Lauf oder eine Bildstufe lässt
        sich von aussen nicht mitten im Schritt anhalten, ohne ein halbes Ergebnis zu
        hinterlassen. Was fertig ist, bleibt in der Mappe (Entscheid 14).

        Es gibt **einen** Lauf zur Zeit auf diesem Server — **aber nicht immer denselben**
        (A0838, Befund V6): Der Wunsch nennt ``lauf`` (die Kennung aus
        ``/api/fortschritt``) und ``mappe``, und angehalten wird nur, wenn beides zum
        laufenden Lauf passt. Sonst 409 mit einem Satz, welche Mappe rechnet; der Lauf
        bleibt unberührt.

        **Übergang bis A0840:** Ein Wunsch ohne Kennung (``{}``, heute das iPad) hält wie
        bisher den laufenden Lauf an, und die Antwort sagt es (``ohne_kennung``).
        """
        if not isinstance(wunsch, dict):
            wunsch = {}
        kennung, mappe = wunsch.get("lauf"), wunsch.get("mappe")
        verlangt = {"abbruch_verlangt": True,
                    "satz": "Abbruch verlangt. Der Schritt, der gerade rechnet, rechnet zu "
                            "Ende; danach beginnt keiner mehr. Was fertig ist, bleibt in "
                            "der Mappe."}
        if kennung is None and mappe is None:
            if not LAUFSTAND.verlange_abbruch():
                self._fehler("Es läuft gerade kein Lauf — es gibt nichts abzubrechen.")
                return
            self._sende({**verlangt, "ohne_kennung": True,
                         "hinweis": "Ohne Kennung angehalten: Dieser Weg hält jeden laufenden "
                                    "Lauf an, auch einen, den du nicht siehst, und wird "
                                    "geschlossen. Schick die Kennung aus dem Fortschritt "
                                    "(«lauf») und die Mappe mit."})
            return
        wirkt, jetzt = LAUFSTAND.verlange_abbruch_fuer(kennung, mappe)
        if wirkt is None:
            self._fehler("Es läuft gerade kein Lauf — es gibt nichts abzubrechen.")
            return
        if not wirkt:
            self._sende({"fehler": f"Dieser Abbruch galt einem Lauf, der nicht mehr rechnet. "
                                   f"Jetzt rechnet die Mappe «{jetzt['mappe']}», und die "
                                   f"bleibt unberührt. Willst du auch diesen Lauf anhalten, "
                                   f"drück «Lauf abbrechen» noch einmal.",
                         "abbruch_verlangt": False,
                         "lauf": jetzt["lauf"], "mappe": jetzt["mappe"]}, 409)
            return
        self._sende(verlangt)

    def _rechne(self, wunsch: dict) -> None:
        """Ruft :func:`aiimaging.arbeitsgang.rechne` — **mit den echten Ausführern.**

        Fehlen Blender, Gewichte oder die Grafikkarte, scheitert der Lauf, und der
        Fehlschlag kommt als Satz zurück. **Eine Attrappe einzusetzen, damit hier etwas
        erscheint, wäre die schlimmste Zeile dieser Datei:** Es entstünden Bilder und
        Urteile, die nichts gemessen haben, und niemand sähe ihnen das an.

        Seit dem 22.09.2026 auch als **Entwurf** (``entwurf``, Entscheid 30) und als
        **Reihe von Startwerten** (``varianten``, Entscheid 32). Ebenen-Varianten entstehen
        aus Skizzen und gehen über ``WEG_RECHNE_SKIZZE``.
        """
        nutzlast, code = self._starte_modelllauf(wunsch)
        self._sende(nutzlast, code)

    def _starte_modelllauf(self, wunsch: dict) -> tuple[dict, int]:
        """Der Weg von ``POST /api/rechne`` — ``(antwort, code)``, ohne zu senden.

        **Eine Methode für zwei Wege** (01.10.2026): ``POST /api/assistent/anwenden``
        startet über genau diese, damit ein Vorschlag des Assistenten dieselben Prüfungen,
        dieselbe Laufsperre und dieselben Sätze bekommt wie ein Knopfdruck auf «Rechnen».
        *Ein zweiter Startweg wäre ein zweiter Ort, an dem eine Prüfung fehlen kann.*
        """
        ordner = wunsch.get("ordner") or self.ordner
        if not ordner:
            return {"fehler": "Kein Projektordner angegeben."}, 400
        # NICHT NEBEN EINER FRAGE (01.10.2026): Der Lauf laedt das Bildmodell, die Frage
        # haelt das Sprachmodell — beide passen nicht zugleich auf die Karte. Gefragt
        # unter der Reihe; die Frage nimmt ihre Sperre ebenfalls nur unter der Reihe.
        if Flaeche.frage_laeuft.locked():
            return {"fehler": SATZ_RECHNEN_WAEHREND_FRAGE}, 400
        if LAUFSTAND.sicht()["laeuft"]:
            return {"fehler": SATZ_SCHON_EIN_LAUF}, 400
        try:
            b = _lies_bestellung(wunsch, skizzenlauf=False)
        except FlaechenError as fehler:
            return {"fehler": str(fehler)}, 400
        if _fehlt_oben(ordner, b["einstellungen"]):
            return {"fehler": SATZ_ZUERST_OBEN}, 400

        # WIE VIELE SCHRITTE ES INSGESAMT WERDEN, muss VOR dem Lauf feststehen — sonst
        # gibt es einen Zaehler ohne Nenner, und ein Zaehler ohne Nenner ist eine Zahl
        # ohne Auskunft. Bei einer Reihe: je Variante, denn jede zaehlt von vorn.
        gesamt = _schritte_gesamt(Path(ordner), b["einstellungen"], entwurf=b["entwurf"])

        # PRUEFEN UND BEGINNEN IN EINEM GRIFF — der Blick oben war nur fuer den Satz vor
        # den Formfehlern. Zwischen ihm und hier vergeht Zeit (die Mappe wird gelesen).
        if not LAUFSTAND.beginne_wenn_frei(ordner, schritte_gesamt=gesamt, bestellung={
                "art": "modell", "entwurf": b["entwurf"], "varianten": b["varianten"],
                "skizzen": None}):
            return {"fehler": SATZ_SCHON_EIN_LAUF}, 400
        faden = threading.Thread(
            target=_rechne_im_hintergrund,
            args=(Path(ordner), b["trotz_aenderung"], b["einstellungen"]),
            kwargs={"entwurf": b["entwurf"], "varianten": b["varianten"]},
            daemon=True)
        faden.start()

        # SOFORT ANTWORTEN. Bis zum 21.09.2026 blieb diese Anfrage offen, bis der ganze
        # Lauf fertig war — Minuten. Ein Browser zeigt in der Zeit nichts an und laeuft
        # irgendwann in seine eigene Frist.
        return {"gestartet": True, "schritte_gesamt": gesamt,
                "entwurf": b["entwurf"], "varianten": b["varianten"]}, 200

    # ------------------------------------------------- der Assistent (Plan v0.1.7, D2)
    def _heim(self, weg) -> None:
        """Die Startzeilen der Mac-App: Blender, Grafikkarte, Assistent — aus
        :func:`aiimaging.heimstand.heimstand`. Ohne Pfade und ohne Rechnernamen."""
        laeuft = LAUFSTAND.sicht()["laeuft"]
        # NUR GEMESSEN, NICHT FREIGEGEBEN: Dieser Weg liest nur (er laeuft nebenher).
        # Freigegeben wird nach jedem Lauf und vor jeder Frage.
        geladen = (not laeuft
                   and render.grafikspeicher_des_prozesses()["haelt_bildmodell"])
        self._sende(heimstand.heimstand(sprachmodell=type(self).sprachmodell,
                                        bild_rechnet=laeuft, bildmodell_geladen=geladen))

    def _assistent(self, wunsch: dict) -> None:
        """Eine Bitte an den Assistenten → ``{antwort, vorschlag?}``. **Rechnet nie** —
        :func:`aiimaging.assistent.frage` kennt keinen Weg dorthin.

        Mit ``werkzeuge`` (Stufe 5 «KI-Bedienung», 21.10.2026) → ``{antwort, schritte_offen? | stand}``:
        der Assistent ruft die Werkzeuge der Knotenansicht; ausgefuehrt werden sie in der
        Mac-App, die mit ``schritte`` weiterfragt (:func:`aiimaging.assistent.frage_mit_werkzeugen`).

        Während ein Bild rechnet, antwortet er nicht: Sein Modell passte nicht neben das
        Bildmodell auf die Grafikkarte (der Satz kommt aus dem Kern). Ebenso nicht, wenn
        das Bildmodell nach einem Lauf noch auf der Karte liegt und sich nicht freigeben
        lässt (``auf-20261001-218``).

        **Läuft nebenher** (:data:`WEGE_NEBENHER`), unter der eigenen Sperre
        ``frage_laeuft``: eine Frage zur Zeit, eine zweite wird mit Satz abgewiesen. Die
        Sperre wird **vor** dem Senden der Antwort zurückgegeben — wer die Antwort hat und
        sofort «Anwenden» drückt, soll nicht an der eigenen, schon beantworteten Frage
        scheitern.
        """
        ordner = wunsch.get("ordner") or self.ordner
        with Flaeche.reihe:
            if not Flaeche.frage_laeuft.acquire(blocking=False):
                self._fehler(SATZ_FRAGE_LAEUFT)
                return
            bild_rechnet = LAUFSTAND.sicht()["laeuft"]
            # DIE MAPPE UNTER DER REIHE GELESEN: Ein Weg in der Reihe koennte sie gerade
            # schreiben (`/api/einstellungen`).
            mappe = _einstellungen_der_mappe(ordner)
        ergebnis = satz = None
        code = 400
        try:
            # WAS EIN FRUEHERER LAUF AUF DER KARTE LIESS, ZUERST FREIGEBEN. Liegt das
            # Bildmodell danach noch da, fragt der Kern nicht (eigener Satz).
            geladen = (not bild_rechnet
                       and render.gib_grafikspeicher_frei()["haelt_bildmodell"])
            # DIE MARKE FUER DEN ABHOLER (Owner-Auflage zu Entscheid 106d): Er ist ein
            # anderer Prozess und entlaedt das Sprachmodell nur, wenn keine Frage laeuft.
            with assistent.frage_vermerkt(self._ablage_oder_keine()):
                ergebnis = assistent.frage(
                    wunsch.get("nachricht"), wunsch.get("verlauf") or (),
                    sprachmodell=type(self).sprachmodell, bild_rechnet=bild_rechnet,
                    bildmodell_geladen=geladen, mappe=mappe,
                    # STUFE 5 (KI-Bedienung): mit der Werkzeugliste der Knotenansicht, wenn die
                    # Mac-App sie mitschickt; die Schritte fuehrt die App aus, nie dieser Server.
                    werkzeuge=wunsch.get("werkzeuge"), schritte=wunsch.get("schritte") or ())
        except assistent.NichtErreichbar as fehler:
            satz, code = str(fehler), 503
        except assistent.AssistentError as fehler:
            satz = str(fehler)
        finally:
            Flaeche.frage_laeuft.release()
        if ergebnis is None:
            self._fehler(satz, code)
            return
        if wunsch.get("werkzeuge") is not None and not ergebnis.get("schritte_offen"):
            # UNTER JEDER ANTWORT DER STAND (A1632): aus den Schritten, nie aus Frage oder Antwort. Ohne
            # Werkzeuge fragt nur eine alte App; ihre Antwort behält die Form, die sie kennt.
            ergebnis = {**ergebnis, "stand": assistent.stand_der_antwort(wunsch.get("schritte") or ())}
        self._sende(ergebnis)

    def _assistent_anwenden(self, wunsch: dict) -> None:
        """«Anwenden» auf der Karte: erst das Sprachmodell entladen, dann **derselbe
        Start wie** ``POST /api/rechne`` (:meth:`_starte_modelllauf`) — dieselbe Antwort,
        dieselben Fehler («Es läuft schon einer» …).

        Der Vorschlag kommt über das Netz zurück; der Kern prüft ihn neu
        (:func:`aiimaging.assistent.pruefe_vorschlag`), **gegen die Einstellungen der
        Mappe**, über die er sich legt, bevor etwas entladen wird.
        """
        ordner = wunsch.get("ordner")
        # VOR DEM ENTLADEN: Laeuft eine Frage, naehme das Entladen ihr das Modell weg —
        # und der Start danach wiese ohnehin ab.
        if Flaeche.frage_laeuft.locked():
            self._fehler(SATZ_RECHNEN_WAEHREND_FRAGE)
            return

        def starte(einstellungen, varianten):
            return self._starte_modelllauf({"ordner": ordner, "einstellungen": einstellungen,
                                            "varianten": varianten})

        modell = type(self).sprachmodell
        try:
            nutzlast, code = assistent.anwenden(
                wunsch.get("vorschlag"), starte=starte,
                entlade=None if modell is None else modell.entlade,
                mappe=_einstellungen_der_mappe(ordner or self.ordner))
        except assistent.AssistentError as fehler:
            self._fehler(str(fehler))
            return
        self._sende(nutzlast, code)

    def _rechne_skizze(self, wunsch: dict) -> None:
        """Ruft :func:`aiimaging.arbeitsgang.rechne_skizze` — eine abgelegte Skizze
        **rechnen lassen** (Entscheid 11: nichts rechnet von selbst).

        ``skizze`` ist ein Dateiname aus der Mappe oder eine Liste von zweien bis acht:
        Dann entsteht je Skizze ein Lauf, als **Ebenen-Reihe** (Entscheid 32). Was die
        Bibliothek an einer Skizze abweist (unbekannt, verworfen, Datei fehlt, keine
        Anweisung), kommt als Satz im Laufstand (``fehler``) — geprüft wird es dort, unter
        der Laufsperre, und nicht ein zweites Mal hier.
        """
        ordner = wunsch.get("ordner") or self.ordner
        if not ordner:
            self._fehler("Kein Projektordner angegeben.")
            return
        if Flaeche.frage_laeuft.locked():
            self._fehler(SATZ_RECHNEN_WAEHREND_FRAGE)
            return
        if LAUFSTAND.sicht()["laeuft"]:
            self._fehler(SATZ_SCHON_EIN_LAUF)
            return
        try:
            b = _lies_bestellung(wunsch, skizzenlauf=True)
        except FlaechenError as fehler:
            self._fehler(str(fehler))
            return
        if _fehlt_oben(ordner, b["einstellungen"]):
            self._fehler(SATZ_ZUERST_OBEN)
            return

        gesamt = _schritte_gesamt(Path(ordner), b["einstellungen"], entwurf=b["entwurf"])
        skizzen = b["skizze"] if isinstance(b["skizze"], list) else [b["skizze"]]
        if not LAUFSTAND.beginne_wenn_frei(ordner, schritte_gesamt=gesamt, bestellung={
                "art": "skizze", "entwurf": b["entwurf"],
                "varianten": len(skizzen) if len(skizzen) > 1 else None,
                "skizzen": skizzen}):
            self._fehler(SATZ_SCHON_EIN_LAUF)
            return
        faden = threading.Thread(
            target=_rechne_im_hintergrund,
            args=(Path(ordner), b["trotz_aenderung"], b["einstellungen"]),
            kwargs={"entwurf": b["entwurf"], "skizze": b["skizze"],
                    "anweisung": b["anweisung"]},
            daemon=True)
        faden.start()
        self._sende({"gestartet": True, "schritte_gesamt": gesamt,
                     "entwurf": b["entwurf"], "skizzen": skizzen})


def _lies_bestellung(wunsch: dict, *, skizzenlauf: bool) -> dict:
    """Was ein Rechenauftrag bestellt — **in der Form geprüft, nicht im Inhalt.**

    Geprüft wird hier nur, was die Leitung verfälschen kann: ob ein Wahrheitswert einer
    ist (``"nein"`` wäre für Python wahr), ob die Einstellungen ein Objekt sind und nur
    Felder von :func:`aiimaging.kette.baue_kette` tragen. **Was zulässig ist, entscheidet
    die Bibliothek**; die Grenzen einer Reihe werden bei ihr erfragt
    (``arbeitsgang.pruefe_varianten``), damit die Absage sofort kommt und nicht erst im
    Laufstand.

    **Und warum nur Felder der Kette:** ``rechne`` nimmt neben den Kettenfeldern auch
    Ausführer, Speicher und Melder. Über die Einstellungen kämen sie aus dem Netz — ein
    leerer Speicher oder eine fremde Ausführertafel wären dann eine Bestellung von
    aussen, und genau das darf diese Fläche nie weiterreichen.

    Raises:
        FlaechenError: mit dem Satz für den Menschen.
    """
    einstellungen = wunsch.get("einstellungen")
    if einstellungen is None:
        einstellungen = {}
    if not isinstance(einstellungen, dict):
        raise FlaechenError("Die Einstellungen sind ein Objekt aus Namen und Werten.")
    kettenfelder = set(inspect.signature(kette.baue_kette).parameters) - set(NICHT_EINSTELLBAR)
    fremd = sorted(set(einstellungen) - kettenfelder)
    if fremd:
        raise FlaechenError(f"Diese Einstellung kennt das Programm nicht: {', '.join(fremd)}")

    for feld in ("entwurf", "trotz_aenderung"):
        if feld in wunsch and not isinstance(wunsch[feld], bool):
            raise FlaechenError(
                f"{feld} ist wahr oder falsch (true/false) — war {wunsch[feld]!r}.")
    b = {"einstellungen": dict(einstellungen),
         "entwurf": wunsch.get("entwurf", False),
         "trotz_aenderung": wunsch.get("trotz_aenderung", False),
         "varianten": None, "skizze": None, "anweisung": None}

    if not skizzenlauf:
        varianten = wunsch.get("varianten")
        try:
            arbeitsgang.pruefe_varianten(varianten, arbeitsgang.VARIANTEN_STARTWERTE)
        except arbeitsgang.ArbeitsgangError as fehler:
            raise FlaechenError(str(fehler)) from None
        b["varianten"] = varianten
        return b

    if "varianten" in wunsch:
        # NICHT STILL UEBERGANGEN: Wer drei Startwerte einer Skizze bestellt, bekaeme
        # sonst ein Bild und haelt es fuer die erste von dreien.
        raise FlaechenError(
            "Varianten einer Skizze entstehen als Ebenen — eine Liste von Skizzen unter "
            "«skizze», je Skizze ein Lauf. Startwert-Reihen kennt die Bibliothek nur für "
            "das Bild aus dem Modell (POST /api/rechne mit «varianten»).")
    skizze = wunsch.get("skizze")
    if isinstance(skizze, list):
        if not skizze or not all(isinstance(s, str) and s.strip() for s in skizze):
            raise FlaechenError("«skizze» ist ein Dateiname oder eine Liste von "
                                "Dateinamen aus der Mappe.")
        if len(skizze) > 1:
            try:
                arbeitsgang.pruefe_varianten(len(skizze), arbeitsgang.VARIANTEN_EBENEN)
            except arbeitsgang.ArbeitsgangError as fehler:
                raise FlaechenError(str(fehler)) from None
        else:
            skizze = skizze[0]
    elif not isinstance(skizze, str) or not skizze.strip():
        raise FlaechenError("Welche Skizze gerechnet werden soll, ist nicht gesagt "
                            "(«skizze»: ein Dateiname aus der Mappe).")
    anweisung = wunsch.get("anweisung")
    if anweisung is not None and not isinstance(anweisung, str):
        raise FlaechenError("Die Anweisung ist ein Text — was sich am Bild ändern soll.")
    b["skizze"], b["anweisung"] = skizze, anweisung
    return b


def _schritte_gesamt(ordner, einstellungen: dict, *, entwurf: bool = False):
    """Wie viele Diffusionsschritte dieser Lauf rechnen wird — oder ``None``.

    Gelesen wird, was der Lauf wirklich benutzt: erst die Einstellungen der Mappe, dann
    die des Aufrufs — **dieselbe Reihenfolge wie in** :func:`aiimaging.arbeitsgang.rechne`.
    Eine eigene Regel hier wäre dieselbe Regel zweimal, und die zweite veraltet. Beim
    Entwurf rechnet die Bibliothek die Deckelung selbst
    (``arbeitsgang.entwurfsargumente``) — auch sie wird dort geholt, nicht hier
    nachgebaut.

    ``None`` heisst **unbekannt** und nicht null: Ohne Nenner zeigt die Fläche keinen
    Anteil an. *Ein Zähler ohne Nenner ist eine Zahl ohne Auskunft.*

    **Nennt weder Mappe noch Aufruf eine Schrittzahl, gilt die Vorgabe der Kette**
    (Befund ``auf-20261001-218``): Bis zum 01.10.2026 hiess das hier ``None``, obwohl der
    Lauf mit der Vorgabe von :func:`aiimaging.kette.baue_kette` rechnet. «Anwenden» (ein
    Vorschlag nennt nie Schritte) meldete darum keinen Nenner, ``/api/rechne`` mit Schritten
    in den Einstellungen einen. Die Vorgabe wird an derselben Stelle geholt wie in
    :func:`aiimaging.arbeitsgang.entwurfsargumente` — an der Kette, nicht hier.
    """
    zusammen = {**_einstellungen_der_mappe(ordner), **einstellungen}
    if entwurf:
        try:
            zusammen = arbeitsgang.entwurfsargumente(zusammen, einstellungen)
        except arbeitsgang.ArbeitsgangError:
            return None
    wert = zusammen.get("schritte")
    if wert is None:
        wert = inspect.signature(kette.baue_kette).parameters["schritte"].default
    return wert if isinstance(wert, int) and not isinstance(wert, bool) and wert > 0 else None


def _mappe_kennung(ordner) -> str | None:
    """Woran die Seite dieselbe Mappe erkennt, auch über eine Verknüpfung geöffnet (A1362): der aufgelöste Ort als
    Prüfwert, nicht als Pfad."""
    if not ordner:
        return None
    return hashlib.sha256(os.fsencode(os.path.realpath(ordner))).hexdigest()[:16]


def _hat_bild(lauf: dict) -> bool:
    """Ob aus diesem Lauf ein Bild in die Mappe kam. Die Bildquelle reicht nur die Skizze herein."""
    return any((k.get("ausgaben") or {}).get("bild_png")
               for k in (lauf.get("knoten") or {}).values()
               if k.get("art") in (kette.ART_RENDER, kette.ART_NACHRENDER))


def _gruende(laeufe, ordner=None) -> str | None:
    """Warum Läufe scheiterten — jeder Grund **einmal**, in der Reihenfolge der Läufe.

    Eine volle Grafikkarte trifft meist alle Varianten einer Reihe; achtmal derselbe Satz
    läse sich wie acht Fehler. Verschiedene Gründe stehen alle da. ``None``: keiner.
    """
    return "; ".join(dict.fromkeys(
        klartext(lauf["error"], ordner) for lauf in laeufe if lauf.get("error"))) or None


def _rechne_im_hintergrund(ordner, trotz_aenderung: bool, einstellungen: dict, *,
                           entwurf: bool = False, varianten=None, skizze=None,
                           anweisung=None) -> None:
    """Der Lauf selbst — in einem eigenen Faden, damit die Seite währenddessen antwortet.

    Mit ``skizze`` über :func:`aiimaging.arbeitsgang.rechne_skizze`, sonst über
    :func:`aiimaging.arbeitsgang.rechne`. Beide bekommen den Laufstand als Melder **und
    als Frage nach dem Abbruch** (Entscheid 31).

    **Er fängt alles.** Eine Ausnahme in einem Hintergrundfaden verschwindet sonst
    spurlos: Der Faden endet, der Laufstand bliebe für immer auf «läuft», und die Anzeige
    zeigte bis zum Neustart einen Lauf, den es nicht mehr gibt.

        *Ein Fehler, den niemand sieht, ist schlimmer als einer, der eine Meldung macht.*

    **Und er gibt die Grafikkarte frei, bevor er «fertig» meldet** (Befund
    ``auf-20261001-218``): Nach einem Lauf hielt der Dienst das Bildmodell weiter auf der
    Karte (25,3 GB), und der Assistent hielt sich für bereit. Freigegeben wird **vor**
    ``beende`` — sonst sähe eine Frage für einen Augenblick «kein Lauf» und eine noch
    volle Karte.
    """
    ergebnis_fuer_den_stand = fehler_fuer_den_stand = None
    # DIE KARTE GEHOERT DEM BILD (Owner-Entscheid 127, 22.10.2026): vor dem Lauf alle Modelle
    # freigeben, die Ollama haelt — auch die eines anderen Programms. Wirft nie; fehlt
    # Ollama, rechnet der Lauf wie bisher.
    freigabe = assistent.gib_karte_frei()
    try:
        gemeinsam = {"trotz_aenderung": trotz_aenderung, "melder": LAUFSTAND.melde,
                     "abbrechen": LAUFSTAND.abbruch_verlangt, "entwurf": entwurf}
        if skizze is not None:
            ergebnis = arbeitsgang.rechne_skizze(
                ordner, skizze, anweisung=anweisung, **gemeinsam, **einstellungen)
        else:
            ergebnis = arbeitsgang.rechne(
                ordner, varianten=varianten, **gemeinsam, **einstellungen)
        # AUCH WER WAEHREND DES ABBRUCHS SCHEITERT (A1362): Sein Lauf heisst «abgebrochen», weil
        # danach noch Schritte ausfielen; gescheitert ist er trotzdem.
        laeufe = ergebnis.get("laeufe") or [ergebnis["lauf"]]
        rote = [lauf for lauf in laeufe
                if lauf.get("status") == kette.STATUS_FEHLER or lauf.get("gescheitert")]
        reihe = bool(ergebnis.get("variantengruppe"))
        status = ergebnis["lauf"].get("status")
        ergebnis_fuer_den_stand = {
            # DIE REIHE IST SO GUT WIE IHRE SCHLECHTESTE VARIANTE (A1291, Befund 1 aus G-A1195):
            # `lauf` ist nur der letzte. Scheiterte die erste von dreien, stand hier «ok», und
            # die Seite zeigte ein gruenes «fertig» ohne Grund.
            # ANGEHALTEN GEHT VOR (A1362): Das iPad schreibt dieses Feld nach «Letzter Lauf:»; dort
            # stand «fehler» und darunter «Abgebrochen.».
            "status": (STAND_ANGEHALTEN if ergebnis.get("abgebrochen") else
                       kette.STATUS_FEHLER if rote and status == kette.STATUS_OK else status),
            "vermerkt": ergebnis["vermerkt"],
            "modell_stand": ergebnis["modell_stand"],
            "error": _gruende([*rote, ergebnis["lauf"]], ordner),
            # ANGEHALTEN IST NICHT GESCHEITERT (Entscheid 31) — und nicht fertig. Dazu,
            # wie viele Varianten gar nicht erst begannen: Sie fehlen, und das soll man
            # sehen, statt eine Reihe von zwei fuer eine Reihe von drei zu halten.
            "abgebrochen": ergebnis.get("abgebrochen"),
            "bilder": list(ergebnis.get("bilder") or []),
            "variantengruppe": ergebnis.get("variantengruppe"),
            "varianten_nicht_begonnen": ergebnis.get("varianten_nicht_begonnen"),
            # `None` heisst: keine Reihe. Gefragt wird die Gruppe und nicht die Zahl der Laeufe,
            # denn eine nach der ersten Variante angehaltene Reihe hat auch nur einen.
            "varianten_gescheitert": len(rote) if reihe else None,
            # DAMIT DIE ZAHLEN DIE REIHE ERGEBEN (A1362): Scheiterte nur die Pruefung, ist das Bild
            # trotzdem eingetragen. Und wer vor seinem Bild angehalten wurde, hat begonnen.
            "varianten_gescheitert_mit_bild": sum(map(_hat_bild, rote)) if reihe else None,
            "varianten_nicht_fertig": sum(
                1 for lauf in laeufe if lauf.get("status") == kette.STATUS_ABGEBROCHEN
                and not lauf.get("gescheitert") and not _hat_bild(lauf)) if reihe else None,
            # DER STANDPUNKT, DEN NIEMAND BESTELLT HAT (auf-20261007-262, Befund 1): Die
            # Bibliothek sagte ihn seit dem 07.10.2026 im Rueckgabewert — und hier fiel er
            # weg. `None`, wenn ein Standpunkt bestellt war.
            "standpunkt_vorgabe": ergebnis.get("standpunkt_vorgabe"),
            # Was vor dem Lauf von der Grafikkarte genommen wurde (Entscheid 127).
            "freigegeben": freigabe,
        }
    except (arbeitsgang.ArbeitsgangError, projekt.ProjektError,
            kette.KettenError) as fehler:
        # DIE FEHLER DER BIBLIOTHEK OHNE TYPNAMEN — sie sind fuer einen Menschen
        # geschrieben.
        fehler_fuer_den_stand = (_satz_der_kette(fehler) if isinstance(fehler, kette.KettenError)
                                 else klartext(str(fehler), ordner))
    except Exception as fehler:                    # noqa: BLE001 — siehe Docstring
        fehler_fuer_den_stand = klartext(f"{type(fehler).__name__}: {fehler}", ordner)
    finally:
        render.gib_grafikspeicher_frei()           # wirft nie
        LAUFSTAND.beende(ergebnis=ergebnis_fuer_den_stand, fehler=fehler_fuer_den_stand)


#: Der Satz, wenn der Stand des Ladens nicht mehr die offene Mappe meint (Befund 307 B1).
SATZ_LADEN_VERALTET = ("Dieses Laden ist vorbei — seither ist eine andere Mappe offen. Der Stand "
                       "zeigt das letzte Laden, nicht die offene Mappe.")


def modell_laden_sicht(stand: dict | None, zuletzt_geoeffnet=None) -> dict:
    """Was ``GET /knoten/modell-laden`` sagt: die Formate (aus :mod:`aiimaging.modellladen`,
    also aus ``importeur.WEGE``) und der Stand des Ladens — **ohne Plattenpfad**: Die Mappe
    steht nur mit ihrem Namen da (Regel 3, ein Pfad traegt den Rechnernamen nach aussen).

    **Veraltet, nicht geloescht** (Befund ``auf-20261021-307`` B1): Der Stand ist einer fuer alle
    Geraete. Hat ein geladenes Modell die Mappe zur zuletzt geoeffneten gemacht und ist seither
    eine andere offen (``zuletzt_geoeffnet``), steht ``veraltet: true`` mit
    :data:`SATZ_LADEN_VERALTET` dabei und ``zuletzt_geoeffnet`` sagt ``false`` — sonst hielte man
    ihn fuer die offene Mappe. Ein Laden aus der Mappe am Mac war nie die offene (``false``)."""
    sicht = None
    if stand:
        sicht = {k: v for k, v in stand.items() if k not in ("begonnen", "mappe_pfad")}
        # DER EXPORTWEG AUS RHINO nennt das Feld der Kette beim Namen; hier liest ihn ein Mensch.
        for a in ("Y", "Z"):
            sicht["satz"] = str(sicht.get("satz") or "").replace(f"up_axis='{a}'", f"«{a} oben»")
        sicht["seit_s"] = round(time.monotonic() - stand["begonnen"], 1)
        geladen = stand.get("mappe_pfad")
        veraltet = bool(geladen and stand.get("zuletzt_geoeffnet")
                        and (not zuletzt_geoeffnet
                             or Path(zuletzt_geoeffnet).resolve() != Path(geladen).resolve()))
        if stand.get("stand") != "laeuft":
            sicht["veraltet"] = veraltet
        if veraltet:
            sicht["zuletzt_geoeffnet"] = False
            sicht["satz_veraltet"] = SATZ_LADEN_VERALTET
    return {"formate": modellladen.anzeige_formate(), "annehmen": modellladen.annehmen(),
            "hoechstens_mb": modellladen.GROESSTE_DATEI_BYTE // (1024 * 1024), "laden": sicht}


def _rueckfrage_sicht(frage: dict | None) -> dict | None:
    """Was die Knöpfe brauchen, ohne Plattenpfad. ``am_mac`` nennt die Mappe am Mac, aus der die
    Datei kam."""
    if not frage:
        return None
    return {"kennung": frage["kennung"], "datei": frage["datei"], "mappe": frage["mappe"].name,
            "fassung": frage["fassung"], "neue_mappe": frage["neue_mappe"],
            "am_mac": frage["am_mac"], "art": frage["art"],
            "vorhanden": frage["vorhanden"] and {**frage["vorhanden"],
                                                 "mappe": frage["vorhanden"]["mappe"].name}}


def _raeume_rueckfrage(frage: dict | None) -> None:
    """Den Zwischenordner einer Rückfrage wegräumen, die nicht mehr offen ist (A1428).

    **Ausdrücklich, und erst nachdem sie ersetzt ist.** Bis dahin räumte ihn Python nebenbei, sobald
    das Klassenattribut überschrieben wurde. Python 3.11 und 3.12 geben in dieser Zeit noch die alte,
    schon freigegebene Rückfrage heraus; eine gleichzeitige Nachfrage brachte den Server zum Absturz.
    Nie unter der Reihe rufen: Bei einer grossen Datei dauert es.
    """
    if frage:
        frage["halter"].cleanup()


def _lade_oder_frage(klasse, start, dateiname: str, inhalt: bytes, *, ersetzbar, antwort=None,
                     bevorzugt=None, offen=None, **mehr) -> dict:
    """:func:`modellladen.lade`, und bei gleichem Namen mit anderem Inhalt die Rückfrage (A1339),
    ebenso, wenn die offene Mappe anders heisst als die Datei (A1423).

    **Noch einmal laden ist nie eine Antwort.** Wer dieselbe Datei wieder schickt, sah die Frage
    vielleicht nie: Die Verbindung brach ab, sie stand an einem anderen Gerät, oder die Anfrage
    kam doppelt. Er bekommt dieselbe Frage noch einmal. Ersetzt wird nur über
    :meth:`Flaeche._modell_antwort`, mit der Kennung der gezeigten Frage. Der Stand heisst
    «fehler», denn ein anderes Wort kennt eine ältere Knotenansicht oder Mac-App nicht.
    """
    ergebnis = modellladen.lade(
        start, dateiname, inhalt, ersetzbar=ersetzbar, am_mac=ersetzbar is not None,
        bevorzugt=bevorzugt or offen or klasse.zuletzt_geoeffnet or start, antwort=antwort,
        offen=offen, **mehr)
    if ergebnis["stand"] != "frage":
        return ergebnis
    am_mac = (klasse.modell_laden or {}).get("am_mac")
    neu = {"am_mac": am_mac, "ersetzbar": ersetzbar, "offen": offen, "datei": dateiname,
           **{k: ergebnis[k] for k in ("mappe", "fassung", "abdruck", "art", "vorhanden")}}
    with Flaeche.reihe:
        gestellt = klasse.modell_frage
    if not gestellt or any(gestellt[k] != neu[k] for k in neu):
        halter = tempfile.TemporaryDirectory(prefix="visbox-modell-", ignore_cleanup_errors=True)
        ablage = Path(halter.name)
        (ablage / "datei").write_bytes(inhalt)
        gestellt = {
            **neu, "kennung": secrets.token_hex(6), "halter": halter, "ablage": ablage,
            "start": start, "neue_mappe": ergebnis["neue_mappe"]}
        with Flaeche.reihe:
            # `bisher` hält die alte fest, bis sie ersetzt ist.
            bisher, klasse.modell_frage = klasse.modell_frage, gestellt
        _raeume_rueckfrage(bisher)
    # EIN EIGENES FELD FUER A1423: Eine ältere Knotenansicht (in der Mac-App) stellte sonst die Frage
    # mit dem Text aus A1339, und der wäre hier falsch. So zeigt sie den Satz.
    feld = "frage" if gestellt["art"] == modellladen.GLEICHER_NAME else "frage_mappe"
    return {**ergebnis, "stand": "fehler", "mappe": None, "fassung": None,
            feld: gestellt["kennung"]}


def _lade_modell_im_hintergrund(klasse, start: Path | None, dateiname: str, inhalt: bytes,
                                kennung: str, *, ersetzbar=None, am_rechner=False, **wahl) -> None:
    """Der Faden hinter ``POST /knoten/modell-laden``: ruft :func:`modellladen.lade` und
    schreibt den Stand zurück. Gelingt es, ist die Mappe danach die **zuletzt geöffnete**
    (Entscheid 85 B) — Knoten und Seite zeigen sie beide.

    **Ausser aus der Mappe am Mac** (``ersetzbar`` gesetzt, Befund ``auf-20261021-304`` B1):
    Dann ist die neue Mappe nur ein Zwilling, den der Mac holt; die zuletzt geöffnete bleibt,
    und der Stand sagt es (``zuletzt_geoeffnet: false``)."""

    def gilt() -> bool:
        return bool(klasse.modell_laden) and klasse.modell_laden.get("kennung") == kennung

    def melder(ereignis: dict) -> None:
        if gilt():
            klasse.modell_laden = {**klasse.modell_laden,
                                   "schritt": ereignis.get("schritt"),
                                   "satz": ereignis.get("satz") or klasse.modell_laden["satz"],
                                   "fortschritt": ereignis.get("fortschritt")}

    try:
        ergebnis = _lade_oder_frage(klasse, start, dateiname, inhalt, ersetzbar=ersetzbar,
                                    melder=melder, **wahl)
    except modellladen.ModellLadenError as fehler:
        ergebnis = {"stand": "fehler", "satz": str(fehler), "mappe": None}
    except OSError as fehler:
        ergebnis = {"stand": "fehler", "satz": modellladen.satz_dateifehler(fehler), "mappe": None}
    except Exception as fehler:                    # noqa: BLE001 — der Faden sagt es, statt zu sterben
        # OHNE DEN TEXT DER AUSNAHME (A1383): Er trug vier Plattenpfade auf die Fläche.
        modellladen.protokolliere(fehler)
        ergebnis = {"stand": "fehler", "mappe": None, "satz": importeur.SATZ_UNERWARTET}

    ende = {**(klasse.modell_laden or {}), "stand": ergebnis["stand"],
            "satz": ergebnis["satz"], "schritt": None, "fortschritt": None,
            "dauer_s": ergebnis.get("dauer_s"), "herkunft": ergebnis.get("herkunft"),
            "ersetzt": bool(ergebnis.get("ersetzt")), "fassung": ergebnis.get("fassung"),
            "frage": ergebnis.get("frage"), "frage_mappe": ergebnis.get("frage_mappe"),
            "mappe": None, "bauteile": None, "zuletzt_geoeffnet": ersetzbar is None,
            "vorher": None}
    # DIE MAPPE, DIE VORHER OFFEN WAR (A1423): nur ihr Name, der Satz sagt, wie man sie öffnet.
    if ergebnis.get("vorher"):
        ende["vorher"] = ergebnis["vorher"].name
    mappe = ergebnis.get("mappe")
    if ergebnis["stand"] == "geladen" and mappe:
        ende["mappe"] = Path(mappe).name
        # DER PFAD NUR FUER DEN VERGLEICH (307 B1) — die Sicht laesst ihn weg (Regel 3).
        ende["mappe_pfad"] = str(mappe)
        try:
            ende["bauteile"] = knotenweg.mappe_fuer_knoten(mappe)["bauteile"]
        except (projekt.ProjektError, OSError):
            pass
    with Flaeche.reihe:
        if gilt():
            if ergebnis["stand"] == "geladen" and mappe and ersetzbar is None:
                klasse._merke_offene(mappe, am_rechner)
            klasse.modell_laden = ende


def satz_nicht_angemeldet(kennwort_in_datei: bool = False) -> str:
    """Der Satz der Tür bei 401 — **er sagt, wo das Kennwort steht.**

    Im Dienstbetrieb (`--kennwort-datei`, `betrieb/visbox-flaeche.service`) gibt es kein
    Fenster, in dem es stünde; der alte Satz schickte dort ins Leere (Befund `auf-214`,
    01.10.2026). Ohne Datei bleibt der Satz wortgleich — die Mac-App führt ihn als Abschrift
    (`Kern/Vermittlung.swift`, bewacht in `tests/test_ipad_geruest.py`).
    """
    if kennwort_in_datei:
        return (f"Nicht angemeldet. {NAME} läuft am Heim-PC als Dienst; Benutzername "
                f"«{BENUTZER}», das Kennwort steht dort in der Kennwortdatei "
                f"(siehe betrieb/README.md).")
    return (f"Nicht angemeldet. Benutzername und Kennwort stehen im Fenster, "
            f"in dem {NAME} gestartet wurde.")


def _zahl_lesbar(pin: str) -> str:
    """«123456» als «123 456» — zwei Dreiergruppen liest man fehlerfrei ab."""
    return f"{pin[:3]} {pin[3:]}" if len(pin) == 6 else pin


def zeige_zahl_im_fenster(offen) -> None:
    """Die angeforderte Zahl im Fenster des Dienstes — **gut sichtbar** (Entscheid 83a)."""
    print("")
    print("  ┌─ Mac koppeln ─────────────────────────────────────────────")
    print(f"  │  Zahl  {_zahl_lesbar(offen.pin)}   gültig bis {offen.gilt_bis}, einmal, "
          f"{offen.versuche_uebrig} Versuche")
    print("  │  Am Mac eintippen. Wer sie nicht angefordert hat: nichts tun — sie verfällt.")
    print("  └───────────────────────────────────────────────────────────")
    sys.stdout.flush()


def zeige_zahl_mit_mitteilung(offen, *, starter=None, wo=None) -> str | None:
    """Fenster **und** Mitteilung am Bildschirm (Entscheid 83a) — ``None``, wenn beides ging.

    Fehlt ``notify-send`` oder scheitert es, steht der Grund im Fenster, unter der Zahl.
    """
    zeige_zahl_im_fenster(offen)
    kw = {"starter": starter}
    if wo is not None:
        kw["wo"] = wo
    grund = heimnetz.mitteile(f"{NAME}: Mac koppeln",
                              f"Zahl {_zahl_lesbar(offen.pin)} — gültig bis "
                              f"{offen.gilt_bis}, einmal.",
                              gueltig_s=kopplung.FRIST_ANGEFORDERT_S, **kw)
    if grund is not None:
        print(f"     Mitteilung: {grund}")
    return grund


def baue_server(*, ordner=None, adresse: str = VORGABE_ADRESSE,
                anschluss: int = VORGABE_ANSCHLUSS, kennwort=None,
                kopplung_offen=None, ablage=None, sprachmodell=None,
                kennwort_in_datei: bool = False,
                mitteilung: bool = False, geraetebuch_datei=None) -> ThreadingHTTPServer:
    """Den Server bauen, **ohne ihn zu starten** — damit ein Test ihn prüfen kann.

    *Eine Funktion, die baut und sofort losläuft, ist von aussen nicht prüfbar* — und
    was nicht prüfbar ist, wird nicht geprüft.

    **Fail-closed an der einzigen Stelle, an der es zählt** (21.09.2026, Owner-Entscheid
    E25): Wer eine andere Adresse als ``127.0.0.1`` wählt, macht diese Fläche im Netz
    erreichbar — und hier liegen die Gebäudemodelle von jemandem. Ohne Kennwort wird sie
    dann **nicht gebaut**.

        *Eine Sperre, die man vergessen kann, ist im entscheidenden Augenblick vergessen.*

    Raises:
        FlaechenError: Nicht-lokale Adresse ohne Kennwort, oder mit einem unter :data:`MINDESTLAENGE`.
    """
    if adresse != VORGABE_ADRESSE and not kennwort:
        raise FlaechenError(
            f"Diese Fläche soll auf {adresse!r} hören und damit im Netz erreichbar sein — "
            f"ohne Kennwort wird das nicht gebaut. Hier liegen Gebäudemodelle, und jedes "
            f"Gerät im selben Netz käme heran.\n"
            f"Mit --kennwort ein eigenes setzen, oder --kennwort-erzeugen und das "
            f"angezeigte verwenden.")
    if kennwort_zu_kurz(kennwort) and not nur_dieser_rechner(adresse):
        raise FlaechenError(satz_kennwort_zu_kurz(kennwort_in_datei, im_netz=True))

    if kopplung_offen is not None and not kennwort:
        # OHNE KENNWORT GAEBE ES NICHTS ZU TAUSCHEN, und der Weg waere eine Tuer, die ins
        # Leere fuehrt. Abgelehnt statt stillschweigend ignoriert: Wer `--kopplung`
        # schreibt, erwartet, dass es wirkt.
        raise FlaechenError(
            "Verbinden per Zahl ergibt ohne Kennwort keinen Sinn — es gäbe nichts zu "
            "übergeben. Entweder --kennwort/--kennwort-erzeugen dazu, oder --kopplung "
            "weglassen.")

    # DIE AUFTRAGSABLAGE DER KNOTENANSICHT liegt ohne ausdrueckliche Angabe IN DER MAPPE:
    # Bilder, Urteile und die Auftraege, aus denen sie wurden, bleiben so beisammen.
    ablage_in = None
    if ablage is None and ordner:
        ablage_in, ablage = Path(ordner), Path(ordner) / "knotenweg"
    klasse = type("FlaecheMitOrdner", (Flaeche,),
                  {"ordner": Path(ordner) if ordner else None,
                   # JE SERVER, nicht in der Grundklasse (Entscheid 85 B).
                   "zuletzt_geoeffnet": None,
                   "am_rechner_geoeffnet": frozenset(),
                   "zuletzt_am_rechner": None,
                   # DAS LADEN AM MODELL-KNOTEN je Server (Entscheid 90), wie oben.
                   "modell_laden": None,
                   "modell_faden": None,
                   "kennwort": kennwort or None,
                   # DIE EIGENEN NAMEN (A1288), wirksam nur ohne Kennwort.
                   "eigene_adressen": frozenset({VORGABE_ADRESSE, "localhost", adresse}),
                   "kopplung_offen": kopplung_offen,
                   "ablage": Path(ablage) if ablage else None,
                   "ablage_in": ablage_in,
                   "sprachmodell": sprachmodell,
                   "kennwort_in_datei": bool(kennwort_in_datei),
                   # MIT MITTEILUNG NUR IM BETRIEB (`main`): Eine Probe, die einen Server
                   # baut, soll am Heim-PC nichts aufpoppen lassen.
                   "zeige_zahl": (staticmethod(zeige_zahl_mit_mitteilung) if mitteilung
                                  else None),
                   # DAS GERAETEBUCH (20.10.2026): je Server, und mit Datei nur im Betrieb.
                   "geraetebuch_datei": (Path(geraetebuch_datei) if geraetebuch_datei
                                         else None),
                   # EIGENE DROSSEL UND KOPPLUNGSART JE SERVER, nicht die der Grundklasse.
                   "kopplung_angefordert": False,
                   "kopplung_angefordert_um": None,
                   "kopplung_ungenutzt": 0,
                   "kopplung_ausgegeben_um": None,
                   "schluessel_offen": None,
                   "linkaufrufe": itertools.count(1),
                   "letzter_linkaufruf": 0,
                   "schluessel_verbraucht": (),
                   "nichts_offen_gemeldet_um": None,
                   "zugang_im_heimnetz": None})
    # JEDE ANFRAGE IN EINEM EIGENEN FADEN (01.10.2026) — damit eine Frage an den
    # Assistenten den Server nicht festhaelt. Hintereinander laeuft trotzdem alles ausser
    # `WEGE_NEBENHER`, unter `Flaeche.reihe`. Die Faeden sind Daemonen: Ein Strg-C wartet
    # nicht auf eine Frage, die noch Minuten denken koennte.
    server = Hauptserver((adresse, anschluss), klasse)
    klasse.hauptanschluss = server.server_address[1]
    return server


class Visboxserver(_MitPlatz, ThreadingHTTPServer):
    """Der Server der Fläche, mit Platz für viele neue Verbindungen auf einmal (A1447).

    Python lässt nur fünf anstehen. Die nächste verwirft das Betriebssystem, und der Browser versucht
    es erst nach einer Sekunde wieder. Drängelt jemand, stehen mehrere hundert an (A1571). macOS lässt von
    sich aus höchstens 128 zu und kürzt die Zahl selbst.
    """

    request_queue_size = 1024


#: Der Anschluss des verschlüsselten Zuhörers im Heimnetz (``--heimnetz``, Entscheid 83b) —
#: neben :data:`VORGABE_ANSCHLUSS`. Gefunden wird er über Bonjour, wo der Anschluss
#: mitkommt; eintippen muss ihn niemand.
VORGABE_HEIMNETZ_ANSCHLUSS = 8732

#: Wie lange ein Gerät im Heimnetz für den TLS-Handschlag und eine Anfrage hat, bevor die
#: Verbindung fällt — **gesetzt.** Ohne Frist hielte ein stummes Gerät einen Faden für immer.
HEIMNETZ_FRIST_S = 30.0


class Hauptserver(Visboxserver):
    """Der Server auf ``127.0.0.1`` oder der gewählten Adresse."""

    def __init__(self, adresse, klasse):
        self.leitungen = _Leitungen()
        super().__init__(adresse, klasse)


class Heimnetzserver(Visboxserver):
    """Der verschlüsselte Zuhörer im Heim-WLAN — **nur TLS, nie Klartext** (Entscheid 83b).

    Er teilt die Klasse der Anfragen mit dem Hauptserver: dieselbe Tür, dieselbe Kopplung,
    derselbe Versuchszähler. Was ihn unterscheidet, steht auf ihm selbst
    (``heimnetz_zugang``: Adresse und Fingerabdruck) und geht in die Antwort von
    ``POST /api/verbinden``.

    **Der Handschlag geschieht im Faden der Anfrage**, nicht beim Annehmen: Ein Gerät, das
    die Verbindung öffnet und schweigt, hielte sonst die ganze Annahme fest.
    """

    def __init__(self, adresse, klasse, *, kontext: ssl.SSLContext, zugang: dict,
                 leitungen: _Leitungen | None = None):
        self.kontext = kontext
        self.leitungen = leitungen or _Leitungen()
        self.heimnetz_zugang = zugang
        super().__init__(adresse, klasse)

    def finish_request(self, request, client_address):
        request.settimeout(HEIMNETZ_FRIST_S)
        try:
            geschuetzt = self.kontext.wrap_socket(request, server_side=True,
                                                  do_handshake_on_connect=False)
        except (ssl.SSLError, OSError):
            return
        try:
            if self.leitungen.tausche(request, geschuetzt) and self._begruesst(geschuetzt):
                super().finish_request(geschuetzt, client_address)
        except OSError:
            platz = self.leitungen.platz(geschuetzt)
            if platz is None or not platz.beendet:   # sonst haben wir sie selbst beendet
                raise
        finally:
            self.leitungen.gib(geschuetzt)
            with contextlib.suppress(OSError):
                geschuetzt.close()

    @staticmethod
    def _begruesst(geschuetzt) -> bool:
        """Der Handschlag. KEIN TLS, KEINE ANTWORT: Wer Klartext schickt, bekommt nicht einmal einen
        Satz im Klartext zurück, sonst ginge doch etwas unverschlüsselt durch das WLAN."""
        try:
            geschuetzt.do_handshake()
        except OSError:
            return False
        return True


def baue_heimnetz_server(haupt: ThreadingHTTPServer, *, adresse: str,
                         anschluss: int = VORGABE_HEIMNETZ_ANSCHLUSS,
                         zertifikat, schluessel) -> Heimnetzserver:
    """Den verschlüsselten Zuhörer neben ``haupt`` bauen, **ohne ihn zu starten.**

    Raises:
        FlaechenError: Der Hauptserver hat kein Kennwort, keine Adresse im Heimnetz wurde
            ermittelt, oder Zertifikat/Schlüssel fehlen. **Ohne TLS wird nichts gebaut.**
    """
    klasse = haupt.RequestHandlerClass
    if not getattr(klasse, "kennwort", None):
        raise FlaechenError("Der Zuhörer im Heimnetz braucht ein Kennwort am Server "
                            "(--kennwort-datei).")
    # EINE ADRESSE, NICHT ALLE: Auf 0.0.0.0 hoerte der Zuhoerer auch auf der Tailscale-
    # Schnittstelle und jeder anderen — gemeint ist das Heim-WLAN. (`127.0.0.1` lassen die
    # Proben zu; im Betrieb faengt `starte_heimnetz` sie ab.)
    if not adresse or adresse in (ALLE_ADRESSEN, ""):
        raise FlaechenError(
            f"Für --heimnetz wurde keine Adresse im Heimnetz ermittelt ({NICHT_ERMITTELT}). "
            f"Ohne sie hört der verschlüsselte Zuhörer nirgends, wo der Mac ihn findet.")
    if zertifikat is None or schluessel is None:
        raise FlaechenError("Ohne Zertifikat hört im Heimnetz nichts — Klartext mit "
                            "Kennwort im WLAN ist ausgeschlossen (Entscheid 83b).")
    if kennwort_zu_kurz(klasse.kennwort) and not nur_dieser_rechner(adresse):
        raise FlaechenError(satz_kennwort_zu_kurz(klasse.kennwort_in_datei, im_netz=True))
    try:
        kontext = heimnetz.tls_kontext(zertifikat, schluessel)
        abdruck = heimnetz.fingerabdruck(zertifikat)
    except (heimnetz.HeimnetzError, OSError, ValueError) as fehler:
        raise FlaechenError(str(fehler)) from fehler
    zugang = {"adresse": f"https://{adresse}:{anschluss}", "zertifikat_sha256": abdruck}
    server = Heimnetzserver((adresse, anschluss), klasse, kontext=kontext, zugang=zugang,
                            leitungen=haupt.leitungen)
    # DER WIRKLICHE ANSCHLUSS (bei 0 waehlt ihn das System).
    zugang["adresse"] = f"https://{adresse}:{server.server_address[1]}"
    klasse.zugang_im_heimnetz = zugang
    return server


def starte_heimnetz(haupt, *, ordner, anschluss: int, adresse=None):
    """``--heimnetz``: Zertifikat, Zuhörer, Ankündigung — ``(server, ankuendigung, saetze)``.

    Wirft :class:`FlaechenError`, wenn der Zuhörer nicht verschlüsselt starten kann; eine
    fehlende **Ankündigung** dagegen hält nichts auf (Satz in ``saetze``).
    """
    adresse = adresse or heimnetz_adresse()
    if adresse is None or adresse.startswith("127."):
        raise FlaechenError(
            f"Für --heimnetz wurde keine Adresse im Heimnetz ermittelt ({NICHT_ERMITTELT}). "
            f"Ohne sie hört der verschlüsselte Zuhörer nirgends, wo der Mac ihn findet.")
    try:
        pem, schluessel, neu = heimnetz.zertifikat(ordner, NAME)
    except heimnetz.HeimnetzError as fehler:
        raise FlaechenError(str(fehler)) from fehler
    server = baue_heimnetz_server(haupt, adresse=adresse, anschluss=anschluss,
                                  zertifikat=pem, schluessel=schluessel)
    abdruck = server.heimnetz_zugang["zertifikat_sha256"]
    saetze = [f"  Heimnetz:   verschlüsselt auf {server.heimnetz_zugang['adresse']}  "
              f"(Zertifikat {'eben erzeugt' if neu else 'vorhanden'})",
              f"              Zeichen des Heim-PC: {heimnetz.zeichen(abdruck)}  — steht beim "
              f"Koppeln auch am Mac"]
    ankuendigung, satz = heimnetz.kuendige_an(
        name=NAME, dienst=_rundruf_modul().DIENST, anschluss=server.server_address[1],
        texte=(f"fassung={_rundruf_modul().FASSUNG}", "tls=1"))
    saetze.append(f"  Finden:     {satz}")
    return server, ankuendigung, saetze


# ALLE ADRESSEN DIESES RECHNERS. Man kann auf ihr hoeren, aber sie nicht eintippen: Ein
# iPad, das `http://0.0.0.0:8731` aufruft, spricht mit sich selbst (Befund 22.09.2026).
ALLE_ADRESSEN = "0.0.0.0"

# EINE DOKUMENTATIONSADRESSE (RFC 5737, TEST-NET-1). Sie gehoert niemandem und wird nie
# angesprochen — sie dient nur dazu, das Betriebssystem zu fragen, ueber welche eigene
# Adresse es ins Netz ginge.
_FRAGEZIEL = ("192.0.2.1", 9)

# DER SATZ, WENN DIE ADRESSE NICHT ERMITTELT WURDE. Die dritte Antwort: nicht gemessen ist
# weder 0.0.0.0 noch 127.0.0.1 noch eine geratene Zahl.
NICHT_ERMITTELT = "Adresse im Heimnetz nicht ermittelt — am Rechner nachsehen"


def heimnetz_adresse():
    """Die eigene Adresse auf dem **Standardweg** ins Netz — oder ``None``.

    Im Heimnetz ist das meist die Adresse, unter der ein anderes Gerät diesen Rechner
    erreicht. **Nicht immer:** Mit VPN oder mehreren Netzkarten kann der Standardweg über
    eine andere Karte gehen. Am Gerät unbestätigt (Auftrag an die HomeStation).

    Befund 22.09.2026: ``--im-heimnetz`` druckte ``http://0.0.0.0:…`` — eine Adresse, die
    man nirgends eintippen kann. Wer die Zeile abliest, kam nicht an und wusste nicht warum.

    Gefragt wird das Betriebssystem, nicht das Netz: ``connect`` auf einem UDP-Socket
    **sendet nichts**, es legt nur fest, über welche eigene Adresse ein Paket hinausginge.
    ``getsockname`` liest sie ab.

    ``None`` heisst **nicht ermittelt** — kein Netz, keine Route, oder nur die eigene
    Maschine (``127.…``), die ein iPad nie erreicht. Es wird **nie** geraten.
    """
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(_FRAGEZIEL)
            adresse = s.getsockname()[0]
    except OSError:
        return None
    if not adresse or adresse == ALLE_ADRESSEN or adresse.startswith("127."):
        return None
    return adresse


def startzeile(adresse: str, anschluss: int) -> str:
    """Die Zeile, die ein Mensch abliest und ins iPad tippt.

    Hört die Fläche auf allen Adressen, wird die **erreichbare** genannt, nicht die, auf
    der sie hört (Befund 22.09.2026). Lässt sie sich nicht ermitteln, sagt die Zeile das.
    """
    if adresse in (ALLE_ADRESSEN, ""):
        erreichbar = heimnetz_adresse()
        if erreichbar is None:
            return (f"{NAME} läuft auf allen Adressen, Anschluss {anschluss} — "
                    f"{NICHT_ERMITTELT}  (Strg-C beendet)")
        return (f"{NAME} läuft auf http://{erreichbar}:{anschluss}  "
                f"(im Heimnetz; Strg-C beendet)")
    return f"{NAME} läuft auf http://{adresse}:{anschluss}  (Strg-C beendet)"


RUNDRUF_DATEI = Path(__file__).resolve().parent / "rundruf.py"

#: Der Erfolgssatz von ``POST /api/verbinden``. Siehe :meth:`Flaeche._verbinden`.
SATZ_VERBUNDEN = ("Verbunden. Benutzer und Kennwort kommen nur dieses eine Mal über die "
                  "Leitung.")


def _rundruf_modul():
    """``rundruf.py`` von nebenan — geladen **über den Pfad**, nicht über ``import``.

    Diese Datei läuft als Programm (``python3 oberflaeche/server.py``) und wird in den
    Proben als Modul geladen; ein ``import rundruf`` fände die Nachbardatei nur im ersten
    Fall. Und ``tests/test_oberflaeche.py`` lässt in dieser Datei nur Importe aus der
    Standardbibliothek und aus ``aiimaging`` zu — ``rundruf`` ist keines von beiden, obwohl
    es selbst nur die Standardbibliothek benutzt (bewacht in ``tests/test_rundruf.py``).
    """
    geladen = sys.modules.get("rundruf")
    if geladen is not None and Path(getattr(geladen, "__file__", "")).resolve() == RUNDRUF_DATEI:
        return geladen
    spez = importlib.util.spec_from_file_location("rundruf", RUNDRUF_DATEI)
    modul = importlib.util.module_from_spec(spez)
    spez.loader.exec_module(modul)
    return modul


#: Der Name der App, wie ein Mensch ihn sieht — **aus** ``rundruf.NAME`` und nicht ein
#: zweites Mal eingeschrieben. ``rundruf.NAME`` ist gegen ``Marke.name`` in
#: ``ipad/Visbox.swiftpm/Kern/Marke.swift`` bewacht (``tests/test_rundruf.py``); diese
#: Konstante zusätzlich (``tests/test_durchsicht_kern_server.py``). Seit der Durchsicht
#: D-SERVER (22.09.2026) auf der Koppelseite und in ihrer Absage, seit der Durchsicht der
#: Welle 2 (23.09.2026) auch im Satz und im Bereich der Abweisung (401), im Kopf
#: ``Server``, in der Startzeile und in den Sätzen beim Start — bewacht an der Wirkung in
#: ``tests/test_durchsicht_w2b_kern_server.py``. **Nicht** umgestellt: der Benutzername
#: :data:`BENUTZER` (die App übernimmt ihn aus der Antwort, siehe Protokoll §2) und der
#: Dienstname im Rundruf (``rundruf.DIENST``, gegen ``Marke.dienst`` bewacht).
NAME = _rundruf_modul().NAME


def _bereich() -> str:
    """:data:`NAME` als Wert von ``realm="…"``: Anführungszeichen und Rückstrich
    maskiert, damit ein Name mit ``"`` den Kopf nicht zerbricht."""
    return NAME.replace("\\", "\\\\").replace('"', '\\"')


def starte_rundruf(anschluss: int):
    """Den Rundruf für ``--im-heimnetz`` starten (Entscheid 27) — ``(rundruf, satz)``.

    ``rundruf`` ist ``None``, wenn er nicht läuft; ``satz`` sagt dann **warum**. Ein
    Rundruf, der nicht startet, hält die Fläche nicht auf: Sie ist weiter erreichbar, nur
    muss die Adresse dann am iPad eingetippt werden — und genau das sagt der Satz.

    Die Adresse kommt aus :func:`heimnetz_adresse` — derselben, die die Startzeile nennt.
    """
    modul = _rundruf_modul()
    adresse = heimnetz_adresse()
    try:
        r = modul.starte(anschluss=anschluss, adresse=adresse)
    except modul.RundrufError as fehler:
        return None, (f"  Finden:     kein Rundruf — {fehler} Die Adresse am iPad "
                      f"eintippen.")
    return r, (f"  Finden:     Rundruf läuft ({modul.DIENST}, Anschluss {anschluss}) — "
               f"ein iPad im selben Netz kann die HomeStation suchen statt die Adresse "
               f"einzutippen (am Gerät unbestätigt).")


class _Schalter(argparse.ArgumentParser):
    """``argparse`` nennt im Fehlersatz, was es nicht versteht. Hier kann das ein Kennwort sein (A1747)."""

    def error(self, message):
        fund = re.match(r"argument (--[a-z-]+): ", message)
        self.print_usage(sys.stderr)
        self.exit(2, (f"Bei {fund[1]} stimmt die Angabe nicht. " if fund else "Eine Angabe gehört zu keinem Schalter. ")
                  + "Sie steht hier nicht, denn sie könnte Teil deines Kennworts sein. Ein Kennwort mit Leerzeichen "
                    "gehört in Anführungszeichen, besser in eine Datei: --kennwort-datei. Alle Schalter nennt --help.\n")


def main(argv=None, *, ende: _Ende | None = None) -> int:
    ap = _Schalter(description=f"Die Oberfläche von {NAME}.")
    ap.add_argument("--ordner", default=None, help="Projektordner, der beim Start gezeigt wird")
    # KEINE VORGABE IM PARSER: Nur so ist zu unterscheiden, ob jemand --adresse
    # ausdruecklich geschrieben hat (Befund 22.09.2026, siehe unten).
    ap.add_argument("--adresse", default=None,
                    help="Vorgabe 127.0.0.1 — nur die eigene Maschine. Siehe LIESMICH.")
    ap.add_argument("--anschluss", type=int, default=VORGABE_ANSCHLUSS)
    ap.add_argument("--auftragsablage", default=None,
                    help="Wohin die Knotenansicht ihre Aufträge legt. Vorgabe: <ordner>/"
                         "knotenweg. Rechnen lässt sie der Abholer: tools/abholen.py "
                         "--store <diese Ablage>.")
    ap.add_argument("--kennwort", default=None,
                    help="Kennwort für die Anmeldung. Pflicht, sobald --adresse nicht "
                         "127.0.0.1 ist.")
    ap.add_argument("--kennwort-erzeugen", action="store_true",
                    help="Ein zufälliges Kennwort erzeugen und anzeigen.")
    ap.add_argument("--kennwort-datei", default=None,
                    help="Kennwort aus dieser Datei lesen; fehlt sie, wird eines erzeugt "
                         "und dort abgelegt (nur für den eigenen Benutzer lesbar). Für den "
                         "Dauerbetrieb hinter einer Weiterleitung — das Kennwort übersteht "
                         "einen Neustart.")
    ap.add_argument("--kennwort-erneuern", action="store_true",
                    help="Ein Gerät ist verloren: in die Datei von --kennwort-datei ein neues "
                         "Kennwort schreiben und aufhören. Danach den Dienst neu starten, dann "
                         "ist jedes Gerät ausgesperrt, bis es neu gekoppelt ist. Siehe "
                         "betrieb/README.md, «Gerät verloren?».")
    ap.add_argument("--koppel-link", action="store_true",
                    help="Am Heim-PC, während der Dienst läuft: einen Link zum Koppeln als QR-Code anzeigen, "
                         "bis er gebraucht oder abgelaufen ist. Er geht auch, wenn ein fremdes Gerät die Zahlen verbraucht. "
                         "Verlangt --kennwort-datei.")
    ap.add_argument("--kopplung", action="store_true",
                    help="Eine sechsstellige Zahl anzeigen, mit der sich ein Gerät "
                         "EINMAL verbinden darf. Sie gilt zwei Minuten.")
    ap.add_argument("--im-heimnetz", action="store_true",
                    help="Auf allen Adressen hören, damit ein iPad herankommt. Verlangt "
                         "ein Kennwort — und zeigt an, was das bedeutet.")
    ap.add_argument("--heimnetz", action="store_true",
                    help="Zusätzlich im Heim-WLAN hören, NUR verschlüsselt (selbst "
                         "unterschriebenes Zertifikat neben der Kennwortdatei) und per "
                         "Bonjour auffindbar — damit sich ein Mac ohne Tailscale koppeln "
                         "kann. Verlangt --kennwort-datei. Siehe betrieb/README.md.")
    ap.add_argument("--heimnetz-anschluss", type=int, default=VORGABE_HEIMNETZ_ANSCHLUSS)
    ap.add_argument("--assistent-adresse", default=None,
                    help="Wo Ollama für den Assistenten antwortet. Vorgabe: "
                         f"{assistent.VORGABE_ADRESSE} (oder die Umgebungsvariable "
                         f"{assistent.UMGEBUNG_ADRESSE}).")
    ap.add_argument("--sprachmodell", default=None,
                    help="Das Sprachmodell des Assistenten, nur eines der nach Regel 1 "
                         f"geprüften: {', '.join(assistent.ERLAUBTE_MODELLE)}. Vorgabe: "
                         f"{assistent.VORGABE_MODELL}.")
    a = ap.parse_args(argv)

    # ZWEI ANGABEN FUER DIESELBE SACHE WERDEN ABGEWIESEN, nicht still geordnet (Befund
    # 22.09.2026): `--im-heimnetz` ueberschrieb eine ausdrueckliche `--adresse`, und wer
    # `--adresse 127.0.0.1` schrieb, stand im Netz, ohne dass gesagt wurde, dass seine
    # Angabe verworfen war. Sagen beide dasselbe (auch `''` heisst «alle Adressen»),
    # gibt es nichts abzuweisen.
    if a.im_heimnetz and a.adresse is not None and a.adresse not in (ALLE_ADRESSEN, ""):
        print(f"--im-heimnetz und --adresse {a.adresse} widersprechen sich: das eine heisst "
              f"«auf allen Adressen hören», das andere nur auf {a.adresse}. "
              f"Bitte nur eines von beiden angeben.")
        return 2
    if a.im_heimnetz:
        adresse = ALLE_ADRESSEN
    else:
        adresse = a.adresse if a.adresse is not None else VORGABE_ADRESSE
    if a.kennwort_erneuern:
        if not a.kennwort_datei:
            print("--kennwort-erneuern verlangt --kennwort-datei mit der Datei, die der Dienst "
                  "benutzt. Erneuert wurde nichts.")
            return 2
        try:
            erneuere_kennwort(a.kennwort_datei)
        except FlaechenError as fehler:
            print(str(fehler))
            return 2
        print("Das Kennwort ist erneuert. Es gilt erst, wenn der Dienst neu startet. Jetzt neu starten:\n"
              "    systemctl --user restart visbox-flaeche\n"
              "Danach ist jedes Gerät ausgesperrt. Kopple die, die du noch hast, mit einer neuen Zahl.")
        return 0
    if a.koppel_link:
        if not a.kennwort_datei:
            print("--koppel-link verlangt --kennwort-datei mit der Datei, die der Dienst benutzt.")
            return 2
        if not sys.stdout.isatty():
            print("Den Link gibt es nur am Bildschirm, nicht in einer Datei oder einem Protokoll.")
            return 2
        return _koppeln_am_heim_pc(a.kennwort_datei, a.anschluss, ende)
    kennwort = a.kennwort
    kennwort_aus_datei = None
    if getattr(a, "kennwort_datei", None):
        if kennwort:
            print("--kennwort und --kennwort-datei widersprechen sich: bitte nur eines.")
            return 2
        try:
            kennwort, neu = kennwort_aus(a.kennwort_datei)
        except FlaechenError as fehler:
            print(str(fehler))
            return 2
        kennwort_aus_datei = (a.kennwort_datei, neu)
    if getattr(a, "kennwort_erzeugen", False) and not kennwort:
        kennwort = erzeuge_kennwort()

    # DER ASSISTENT WIRD BEIM START GEPRUEFT, nicht erst bei der ersten Frage: Ein Modell,
    # das Regel 1 nicht besteht, oder eine Adresse, die keine ist, soll den Start
    # aufhalten — mit Satz —, statt spaeter am Mac als «Assistent fehlt» zu erscheinen.
    # Ohne die zwei Schalter bleibt es bei `None`: Dann liest der Kern die Umgebung.
    sprachmodell = None
    if a.assistent_adresse is not None or a.sprachmodell is not None:
        try:
            sprachmodell = assistent.Ollama(adresse=a.assistent_adresse,
                                            modell=a.sprachmodell)
        except assistent.AssistentError as fehler:
            print(str(fehler))
            return 2

    offen = kopplung.eroeffne() if a.kopplung else None
    # DER ZUHOERER IM HEIMNETZ NUR MIT KENNWORTDATEI: Das Zertifikat liegt neben ihr, im
    # Dienstordner ausserhalb des Repos — und ein Kennwort, das bei jedem Start neu ist,
    # entkoppelte jeden Mac bei jedem Neustart.
    if a.heimnetz and kennwort_aus_datei is None:
        print("--heimnetz verlangt --kennwort-datei: Das Zertifikat liegt neben dem Kennwort "
              "im Dienstordner (betrieb/README.md).")
        return 2
    if a.heimnetz and kennwort_zu_kurz(kennwort):       # bevor ein Zertifikat entsteht (A1642)
        print(satz_kennwort_zu_kurz(True, im_netz=True))
        return 2

    try:
        server = baue_server(ordner=a.ordner, adresse=adresse, anschluss=a.anschluss,
                             kennwort=kennwort, kopplung_offen=offen,
                             ablage=a.auftragsablage, sprachmodell=sprachmodell,
                             kennwort_in_datei=kennwort_aus_datei is not None,
                             mitteilung=True,
                             # DAS GERAETEBUCH NEBEN DER KENNWORTDATEI (20.10.2026): im
                             # Dienstordner, ausserhalb des Repos, 0600 — und nur dort, wo
                             # das Kennwort einen Neustart ueberlebt. Sonst nur im Speicher.
                             geraetebuch_datei=(
                                 Path(kennwort_aus_datei[0]).expanduser().parent
                                 / geraetebuch.DATEINAME
                                 if kennwort_aus_datei is not None else None))
        heim_server, ankuendigung, heim_saetze = None, None, []
        if a.heimnetz:
            heim_server, ankuendigung, heim_saetze = starte_heimnetz(
                server, ordner=Path(kennwort_aus_datei[0]).expanduser().parent,
                anschluss=a.heimnetz_anschluss)
    except FlaechenError as fehler:
        # KEIN STACKTRACE. Das ist der eine Fehler, den ein Mensch beim Start wirklich
        # sieht, und er ist fuer ihn geschrieben.
        print(str(fehler))
        return 2

    rundruf = heim_faden = None
    try:
        # DER WIRKLICHE ANSCHLUSS, nicht der verlangte: Bei `--anschluss 0` waehlt das
        # Betriebssystem einen, und die Zeile nannte bisher die 0.
        print(startzeile(adresse, server.server_address[1]))
        if kennwort_aus_datei is not None:
            # DAS KENNWORT NICHT INS PROTOKOLL. Im Dauerbetrieb landet diese Ausgabe im
            # Systemprotokoll; dort hat ein Kennwort nichts zu suchen. Wer es braucht, liest die
            # Datei — oder koppelt ein Gerät mit --kopplung.
            datei, neu = kennwort_aus_datei
            print(f"  Anmeldung:  Benutzer {BENUTZER!r}   Kennwort in der Datei "
                  f"{'(eben neu angelegt)' if neu else '(vorhanden)'}: {Path(datei).name}")
        elif a.kennwort:                                # wer es selbst setzt, kennt es (A1642)
            print(f"  Anmeldung:  Benutzer {BENUTZER!r}   Kennwort: das von --kennwort")
            print("  Tipp:       Hinter --kennwort liest es jeder mit, der an diesem Rechner ein Konto hat. Sicherer "
                  "ist es in einer Datei: --kennwort-datei.")
        elif kennwort:
            print(f"  Anmeldung:  Benutzer {BENUTZER!r}   Kennwort {kennwort}")
        if kennwort_zu_kurz(kennwort):
            print(f"  ACHTUNG: {satz_kennwort_zu_kurz(kennwort_aus_datei is not None, im_netz=False)}")
        if offen is not None:
            minuten = int(kopplung.FRIST_S // 60)
            print(f"  Verbinden:  Zahl {offen.pin}   — gilt {minuten} Minuten, für EIN Gerät")
            print(f"              Auf dem iPad eintippen. Danach ist sie verbraucht; für ein "
                  f"zweites Gerät\n"
                  f"              {NAME} mit --kopplung neu starten. Nach "
                  f"{kopplung.VERSUCHE} Fehlversuchen ist sie tot.")
        if adresse != VORGABE_ADRESSE:
            print("  ACHTUNG: Diese Fläche ist im Netz erreichbar. Sie läuft über "
                  "gewöhnliches HTTP —\n"
                  "  Kennwort und Bilder gehen UNVERSCHLÜSSELT durch das Netz. Das Kennwort "
                  "hält\n"
                  "  Geräte fern, die zufällig im selben Netz sind, nicht jemanden, der dort "
                  "mithört.")
        # DER RUNDRUF NUR IM HEIMNETZ. Auf 127.0.0.1 kann kein anderes Geraet herein; ein
        # Rundruf luede dann zu einer Verbindung ein, die nicht zustande kommt.
        if a.im_heimnetz:
            rundruf, satz = starte_rundruf(server.server_address[1])
            print(satz)
        for satz in heim_saetze:
            print(satz)
        if heim_server is not None:
            heim_faden = threading.Thread(target=heim_server.serve_forever, daemon=True,
                                          name="heimnetz")
            heim_faden.start()
        if ende is not None:
            ende.bereit()
        server.serve_forever()
    except KeyboardInterrupt:
        (ende or _Ende()).sage()
    except OSError:
        # Das Terminal ging zu, während die Zeilen oben noch kamen: Auch dann wird unten aufgeräumt (A1386).
        if ende is None or ende.nr is None:
            raise
        sys.stdout = open(os.devnull, "w", encoding="utf-8")
    finally:
        # DIE ANKUENDIGUNG ZUERST: Kein Mac soll einen Heim-PC finden, der gleich weg ist.
        if ankuendigung is not None:
            ankuendigung.beende()
        if heim_server is not None:
            if heim_faden is not None:      # ``shutdown`` wartet sonst ewig auf einen Zuhörer, der nie lief
                heim_server.shutdown()
            heim_server.server_close()
        # ERST DER RUNDRUF, DANN DIE FLAECHE: Er verabschiedet sich im Netz (Gueltigkeit
        # 0), damit kein iPad eine Stunde lang auf eine HomeStation zeigt, die weg ist.
        if rundruf is not None:
            rundruf.beende()
        server.server_close()
    return 0


if __name__ == "__main__":
    _ENDE.stufe = "start"
    _AUSGANG = main(ende=_ENDE)
    _ENDE.stufe = "fertig"
    sys.exit(_AUSGANG)
