"""A1523 «Striche überleben das Schliessen» — nicht abgelegte Striche sind nach dem Schliessen,
Neuladen oder Absturz noch da.

Die Warnung aus A1483 hält niemanden auf, dem der Browser abstürzt oder der Akku leer wird, und
nicht jedes Gerät zeigt sie. Jeder fertige Strich liegt darum auch im Speicher des Browsers.

Gefahren in Chromium gegen den echten Server, mit echten Mauseingaben und echtem Beenden (SIGKILL).
"""
from __future__ import annotations

import contextlib
import json
import os
import shutil
import signal
import tempfile
import time
import urllib.parse

import pytest

import test_a0851_klick_zum_bild as a0851
from test_a1285_bericht_knopf import (_Flaeche, _mappe, _Offen, browser,  # noqa: F401
                                      server_modul)
from test_a1432_knopf_platz import GELADEN
from test_a1483_striche import (ABLEGEN, BLEIBEN, OFFEN, PUNKTE, RUHT, VERWERFEN, WAHL, _antworte,
                                _bilder, _klicke, _oeffne, _skizzen, _waehle, _zeichne, _ziehe)

ZEIGEN = ".zwischenstand button:first-of-type"
WEG = ".zwischenstand button:last-of-type"
ANGEBOTE = "document.querySelectorAll('.zwischenstand').length"
ANGEBOT = "document.getElementById('zwischenstaende').textContent"
SPEICHERSATZ = ("(() => { const s = document.getElementById('speichersatz');"
                " return s.hidden ? '' : s.textContent; })()")
#: Was im Speicher liegt, ohne die Zeichnung selbst. Ohne Datenbank (vor A1523) nichts.
GESPEICHERT = """new Promise((fertig) => {
  const auf = indexedDB.open('visbox-skizzen');
  auf.onupgradeneeded = () => auf.transaction.abort();
  auf.onerror = () => fertig([]);
  auf.onsuccess = () => {
    const alle = auf.result.transaction('striche').objectStore('striche').getAll();
    alle.onsuccess = () => { auf.result.close();
      fertig(alle.result.map((e) => ({mappe: e.mappe, bild: e.bild, zeit: e.zeit, byte: e.png.length}))); };
  };
})"""


# ================================================================================ Handgriffe

def _gespeichert(tab, zahl: int = 1, frist: float = 1.0) -> list[dict]:
    """Warten, bis ``zahl`` Zwischenstände liegen; ein Strich muss in einer Sekunde dort sein."""
    ende = time.monotonic() + frist
    while len(liste := tab.werte(GESPEICHERT)) != zahl:
        assert time.monotonic() < ende, liste
        time.sleep(0.02)
    return liste


def _bietet_nichts_an(tab) -> None:
    tab.warte_auf(RUHT)
    time.sleep(0.8)                      # die Frage an die anderen Fenster dauert 0,3 s
    assert tab.werte(ANGEBOT) == ""


def _stuerze_ab(tab) -> None:
    """Der Prozess der Seite stirbt, ohne dass sie noch etwas tun kann."""
    with contextlib.suppress(Exception):
        tab.draht.sende(json.dumps({"id": 10 ** 6, "method": "Page.crash", "params": {}}))
        time.sleep(0.5)


@contextlib.contextmanager
def _seite(chrom, adresse):
    offen = _Offen(chrom, adresse)
    tab = offen.__enter__()
    try:
        tab.warte_auf(RUHT)
        yield tab
    finally:
        offen.__exit__()


@pytest.fixture
def frisch():
    """Ein eigener Browser je Probe: Der Speicher ist am Anfang leer."""
    programm = a0851._chromium()
    if programm is None:
        pytest.skip("Kein Chromium auf diesem Rechner (CHROMIUM setzen).")
    b = a0851._Chromium(programm)
    try:
        yield b
    finally:
        b.beende()


@pytest.fixture
def dienst(server_modul, tmp_path):  # noqa: F811
    mappe = _mappe(tmp_path)
    with _Flaeche(server_modul, mappe) as adresse:
        yield adresse, mappe


# ============================================================= Satz 1: nach dem Schliessen noch da

def test_nach_dem_absturz_der_seite_sind_die_striche_da(frisch, dienst):
    adresse, mappe = dienst
    with _seite(frisch, adresse) as tab:
        _waehle(tab, _bilder(mappe)[1])
        n = _zeichne(tab)
        stand, = _gespeichert(tab)
        assert (stand["mappe"], stand["bild"]) == (str(mappe), _bilder(mappe)[1])
        _stuerze_ab(tab)
    with _seite(frisch, adresse) as tab:
        tab.warte_auf(f"{ANGEBOTE} === 1")
        assert tab.werte(PUNKTE) == 0, "aufgedrängt"
        _klicke(tab, ZEIGEN)
        tab.warte_auf(f"{PUNKTE} > 0")
        assert (tab.werte(PUNKTE), tab.werte(WAHL)) == (n, _bilder(mappe)[1])
        tab.warte_auf(f"{ANGEBOTE} === 0")
        _klicke(tab, "#skizzeAblegen")
        tab.warte_auf(f"{PUNKTE} === 0")
        _gespeichert(tab, 0)
    assert [s["ueber"] for s in _skizzen(mappe)] == [_bilder(mappe)[1]]


def test_nach_hartem_beenden_des_ganzen_browsers(dienst):
    """SIGKILL für alles, dann ein neuer Browser mit demselben Profil."""
    programm = a0851._chromium()
    if programm is None:
        pytest.skip("Kein Chromium auf diesem Rechner (CHROMIUM setzen).")
    adresse, _ = dienst
    b = a0851._Chromium(programm)
    kopie = tempfile.mkdtemp(prefix="visbox-profil-")
    try:
        with contextlib.ExitStack() as am_ende:
            am_ende.callback(b.beende)
            offen = _Offen(b, adresse)
            tab = offen.__enter__()
            tab.warte_auf(RUHT)
            n = _zeichne(tab)
            _gespeichert(tab)
            for pid in b._eigene():
                with contextlib.suppress(ProcessLookupError):
                    os.kill(pid, signal.SIGKILL)
            time.sleep(0.5)
            shutil.copytree(b.profil.name, kopie, dirs_exist_ok=True,
                            ignore=shutil.ignore_patterns("Singleton*", "DevToolsActivePort", "*.sock"))
        zweiter = _mit_profil(programm, kopie)
        try:
            with _seite(zweiter, adresse) as tab:
                tab.warte_auf(f"{ANGEBOTE} === 1")
                _klicke(tab, ZEIGEN)
                tab.warte_auf(f"{PUNKTE} > 0")
                assert tab.werte(PUNKTE) == n
        finally:
            zweiter.beende()
    finally:
        shutil.rmtree(kopie, ignore_errors=True)


def _mit_profil(programm, ort: str):
    """Ein Browser, dessen Profil ``ort`` ist statt eines leeren."""
    echt = tempfile.TemporaryDirectory

    class Fertig:
        name = ort

        def cleanup(self):
            shutil.rmtree(ort, ignore_errors=True)
    tempfile.TemporaryDirectory = lambda *a, **k: Fertig()
    try:
        return a0851._Chromium(programm)
    finally:
        tempfile.TemporaryDirectory = echt


def test_neu_laden_mitten_im_strich(frisch, dienst):
    """Auch ein Strich, der noch läuft, geht beim Verlassen nicht verloren."""
    adresse, _ = dienst
    with _seite(frisch, adresse) as tab:
        _ziehe_ohne_ende(tab)
        n = tab.werte(PUNKTE)
        assert n > 0 and tab.werte(GESPEICHERT) == []
        tab.werte("Object.defineProperty(document, 'hidden', {value: true, configurable: true});"
                  "document.dispatchEvent(new Event('visibilitychange'))")
        _gespeichert(tab)
        _stuerze_ab(tab)
    with _seite(frisch, adresse) as tab:
        tab.warte_auf(f"{ANGEBOTE} === 1")
        _klicke(tab, ZEIGEN)
        tab.warte_auf(f"{PUNKTE} === {n}")


def _ziehe_ohne_ende(tab) -> None:
    tab.warte_auf(GELADEN)
    tab.werte("document.getElementById('tafel').scrollIntoView({block: 'center'})")
    x, y, b, h = tab.werte("(() => { const r = document.getElementById('tafel')"
                           ".getBoundingClientRect(); return [r.x, r.y, r.width, r.height]; })()")
    for typ, f in (("mousePressed", 0.3), ("mouseMoved", 0.5), ("mouseMoved", 0.6)):
        tab.rufe("Input.dispatchMouseEvent", type=typ, x=x + b * f, y=y + h * 0.4, button="left",
                 buttons=1, clickCount=1)


def test_auch_auf_einer_beschaeftigten_seite_binnen_einer_sekunde(frisch, dienst):
    """Rechnet die Seite ohne Pause, wartet mancher Weg zum Bild eine ganze Sekunde auf eine."""
    adresse, _ = dienst
    with _seite(frisch, adresse) as tab:
        tab.werte("""(() => { const k = new MessageChannel();
          k.port1.onmessage = () => { const t = performance.now(); while (performance.now() - t < 20); k.port2.postMessage(0); };
          k.port2.postMessage(0); const put = IDBObjectStore.prototype.put;
          IDBObjectStore.prototype.put = function (e) { globalThis.lag = Date.now() - e.zeit; return put.call(this, e); };
          })()""")
        _zeichne(tab)
        _gespeichert(tab, frist=5)
        assert tab.werte("lag") < 500


def test_jeder_weitere_strich_kommt_dazu(frisch, dienst):
    adresse, _ = dienst
    with _seite(frisch, adresse) as tab:
        for hoehe in (0.2, 0.4, 0.6, 0.8):              # rasch hintereinander
            _ziehe(tab, hoehe=hoehe)
        n = tab.werte(PUNKTE)
        time.sleep(1)
        assert len(_gespeichert(tab)) == 1
        _stuerze_ab(tab)
    with _seite(frisch, adresse) as tab:
        tab.warte_auf(f"{ANGEBOTE} === 1")
        _klicke(tab, ZEIGEN)
        tab.warte_auf(f"{PUNKTE} === {n}")
        _stuerze_ab(tab)                                # wieder angezeigt ist noch nicht abgelegt
    with _seite(frisch, adresse) as tab:
        tab.warte_auf(f"{ANGEBOTE} === 1")


# ============================================================ Satz 2: angeboten, nicht aufgedrängt

def _hinterlasse(chrom, adresse, bild: str | None = None) -> int:
    with _seite(chrom, adresse) as tab:
        if bild:
            _waehle(tab, bild)
        n = _zeichne(tab)
        _gespeichert(tab)
        _stuerze_ab(tab)
    return n


def test_das_angebot_nennt_zeit_und_bild_und_laesst_sich_verwerfen(frisch, dienst):
    adresse, mappe = dienst
    _hinterlasse(frisch, adresse)
    with _seite(frisch, adresse) as tab:
        tab.warte_auf(f"{ANGEBOTE} === 1")
        jahr = time.strftime("%Y")
        text = tab.werte(f"document.querySelector('{ZEIGEN}').textContent")
        assert text.startswith("Nicht abgelegte Striche von ") and jahr in text
        assert text.endswith(" wieder anzeigen")
        assert tab.werte(f"document.querySelector('{WEG}').textContent") == "Verwerfen"
        assert f"Über «{_bilder(mappe)[0]}» gezeichnet." in tab.werte(ANGEBOT)
        _klicke(tab, WEG)
        tab.warte_auf(f"{ANGEBOTE} === 0")
        assert tab.werte(GESPEICHERT) == [] and tab.werte(PUNKTE) == 0
    with _seite(frisch, adresse) as tab:
        _bietet_nichts_an(tab)


def test_unter_den_strichen_liegt_ein_anderes_bild(frisch, dienst):
    adresse, mappe = dienst
    n = _hinterlasse(frisch, adresse)
    bild = mappe / _bilder(mappe)[0]
    bild.write_bytes(_anderes_png(480, 270))

    with _seite(frisch, adresse) as tab:
        tab.warte_auf(f"{ANGEBOTE} === 1")
        assert "ist nicht mehr dasselbe wie beim Zeichnen" in tab.werte(ANGEBOT)
        _klicke(tab, ZEIGEN)
        tab.warte_auf(f"{PUNKTE} === {n}")


def _anderes_png(breite: int, hoehe: int) -> bytes:
    import struct
    import zlib

    def block(typ: bytes, inhalt: bytes) -> bytes:
        return (struct.pack(">I", len(inhalt)) + typ + inhalt
                + struct.pack(">I", zlib.crc32(typ + inhalt)))
    zeilen = (b"\0" + bytes((40, 90, 160)) * breite) * hoehe
    return (b"\x89PNG\r\n\x1a\n" + block(b"IHDR", struct.pack(">IIBBBBB", breite, hoehe, 8, 2, 0, 0, 0))
            + block(b"IDAT", zlib.compress(zeilen)) + block(b"IEND", b""))


def test_das_bild_darunter_gibt_es_nicht_mehr(frisch, dienst):
    adresse, mappe = dienst
    alt, neu = _bilder(mappe)[:2]
    n = _hinterlasse(frisch, adresse)
    (mappe / alt).unlink()
    with _seite(frisch, adresse) as tab:
        tab.warte_auf(f"{ANGEBOTE} === 1")
        assert f"Das Bild «{alt}» darunter gibt es in dieser Mappe nicht mehr." in tab.werte(ANGEBOT)
        _klicke(tab, ZEIGEN)
        tab.warte_auf(f"{PUNKTE} === {n}")
        assert tab.werte(WAHL) == neu


def test_ohne_jedes_bild_bleiben_sie_aufbewahrt(frisch, dienst):
    adresse, mappe = dienst
    _hinterlasse(frisch, adresse)
    for name in _bilder(mappe):
        (mappe / name).unlink(missing_ok=True)
    with _seite(frisch, adresse) as tab:
        tab.warte_auf(f"{ANGEBOTE} === 1")
        assert "liegt gerade kein Bild" in tab.werte(ANGEBOT)
        assert tab.werte("document.getElementById('zwischenstaende').getBoundingClientRect().height") > 0
        assert tab.werte(f"document.querySelector('{ZEIGEN}').disabled") is True
        assert len(tab.werte(GESPEICHERT)) == 1


def test_wer_schon_zeichnet_wird_vor_dem_anzeigen_gefragt(frisch, dienst):
    adresse, _ = dienst
    alt = _hinterlasse(frisch, adresse)
    with _seite(frisch, adresse) as tab:
        tab.warte_auf(f"{ANGEBOTE} === 1")
        _ziehe(tab, hoehe=0.2)
        _ziehe(tab, hoehe=0.7)
        n = tab.werte(PUNKTE)
        assert n > alt
        _klicke(tab, ZEIGEN)
        _antworte(tab, BLEIBEN)
        tab.warte_auf(f"!({OFFEN})")
        assert tab.werte(PUNKTE) == n and tab.werte(ANGEBOTE) == 1
        _klicke(tab, ZEIGEN)
        _antworte(tab, VERWERFEN)
        tab.warte_auf(f"{PUNKTE} === {alt}")
        tab.warte_auf(f"{ANGEBOTE} === 0")
        _gespeichert(tab, 1)


def test_die_tafel_bleibt_unter_dem_stift_liegen(frisch, dienst):
    """Das Angebot kommt erst nach dem Laden, der Satz zum Speicher erst nach dem ersten Strich."""
    adresse, _ = dienst
    ort = ("(() => { const r = document.getElementById('tafel').getBoundingClientRect();"
           " return [r.x + scrollX, r.y + scrollY, r.width, r.height]; })()")
    with _seite(frisch, adresse) as tab:
        tab.warte_auf(GELADEN)
        vorher = tab.werte(ort)
    _hinterlasse(frisch, adresse)
    with _seite(frisch, adresse) as tab:
        tab.warte_auf(f"{ANGEBOTE} === 1")
        assert tab.werte(ort) == vorher
        assert tab.werte("document.getElementById('zwischenstaende').getBoundingClientRect().top"
                         " - document.getElementById('stiftlage').getBoundingClientRect().bottom") < 20
        tab.werte(VOLL["voll"] + "; 0")
        _ziehe(tab, hoehe=0.3)
        tab.warte_auf(f"{SPEICHERSATZ} !== ''")
        assert tab.werte(ort) == vorher


# =============================================== Satz 3: danach weg, und nie in einer anderen Mappe

@pytest.mark.parametrize("wie", ["ablegen", "leeren", "ausradieren", "anderes Bild"])
def test_danach_ist_der_zwischenstand_weg(frisch, dienst, wie):
    adresse, mappe = dienst
    with _seite(frisch, adresse) as tab:
        _zeichne(tab)
        _gespeichert(tab)
        if wie == "ablegen":
            _klicke(tab, "#skizzeAblegen")
        elif wie == "leeren":
            _klicke(tab, "#leeren")
        elif wie == "ausradieren":
            _klicke(tab, "#radierer")
            tab.werte("document.getElementById('stift').value = 24")
            for hoehe in (0.38, 0.4, 0.42):
                _ziehe(tab, hoehe=hoehe)
        else:
            _waehle(tab, _bilder(mappe)[1])
            _antworte(tab, VERWERFEN)
        tab.warte_auf(f"{PUNKTE} === 0")
        _gespeichert(tab, 0)
        _stuerze_ab(tab)
    with _seite(frisch, adresse) as tab:
        _bietet_nichts_an(tab)


HAELT_ABLEGEN = """(() => { const echt = fetch; globalThis.los = null;
  globalThis.fetch = (weg, o) => String(weg) !== "/api/skizze" ? echt(weg, o)
    : new Promise((fertig) => { globalThis.los = () => fertig(echt(weg, o)); }); })()"""
STAND_IST_TAFEL = """imSpeicher("readonly", (s) => s.getAll())
  .then((e) => e.length === 1 && e[0].png === $("tafel").toDataURL("image/png"))"""


@pytest.mark.parametrize("davor", ["frisch gezeichnet", "wieder angezeigt"])
def test_neues_waehrend_des_ablegens_kommt_allein_zurueck(frisch, dienst, davor):
    """Abgelegt ist abgelegt: Nach dem Absturz kommt nur, was danach dazukam."""
    adresse, mappe = dienst
    if davor == "wieder angezeigt":
        _hinterlasse(frisch, adresse)
    with _seite(frisch, adresse) as tab:
        if davor == "wieder angezeigt":
            tab.warte_auf(f"{ANGEBOTE} === 1")
            _klicke(tab, ZEIGEN)
            tab.warte_auf(f"{PUNKTE} > 0")
        else:
            _zeichne(tab, hoehe=.2)
        _gespeichert(tab)
        tab.werte(HAELT_ABLEGEN)
        _klicke(tab, "#skizzeAblegen")
        tab.warte_auf("!!globalThis.los")
        vorher = tab.werte(PUNKTE)
        _ziehe(tab, hoehe=.8)
        beides = tab.werte(PUNKTE)
        tab.werte("los(); 0")
        tab.warte_auf(f"{PUNKTE} < {beides}")
        neu = tab.werte(PUNKTE)
        assert 0 < neu <= beides - vorher + 50
        time.sleep(1)
        assert len(_skizzen(mappe)) == 1
        assert tab.werte(STAND_IST_TAFEL), "im Speicher steht noch, was schon abgelegt ist"
        _stuerze_ab(tab)
    with _seite(frisch, adresse) as tab:
        tab.warte_auf(f"{ANGEBOTE} === 1")
        _klicke(tab, ZEIGEN)
        tab.warte_auf(f"{PUNKTE} === {neu}")


def test_ablegen_waehrend_noch_gesichert_wird_hinterlaesst_nichts(frisch, dienst):
    """Das Sichern ist noch unterwegs, wenn die Tafel schon leer ist."""
    adresse, _ = dienst
    with _seite(frisch, adresse) as tab:
        _zeichne(tab)
        tab.werte("zwischenstandSichern(); document.getElementById('leeren').click()")
        time.sleep(1)
        assert tab.werte(GESPEICHERT) == []


def test_verwerfen_auf_dem_weg_in_die_knotenansicht(frisch, dienst):
    adresse, _ = dienst
    with _seite(frisch, adresse) as tab:
        _zeichne(tab)
        _gespeichert(tab)
        _klicke(tab, "#knoten")
        _antworte(tab, VERWERFEN)
        tab.warte_auf("location.pathname.startsWith('/knoten')")
    with _seite(frisch, adresse) as tab:
        _bietet_nichts_an(tab)


def test_nie_in_einer_anderen_mappe(frisch, dienst):
    """Auch nicht in einer, deren Bilder gleich heissen und gleich aussehen. Eine Kopie derselben
    Mappe bekommt sie seit A1558 angeboten, siehe ``test_a1558_striche_mappe.py``."""
    adresse, mappe = dienst
    andere = mappe.with_name("Kopie")
    shutil.copytree(mappe, andere)
    datei = andere / "projekt.json"
    datei.write_text(json.dumps({**json.loads(datei.read_text(encoding="utf-8")),
                                 "angelegt": "2030-01-01T00:00:00Z"}), encoding="utf-8")
    _hinterlasse(frisch, adresse)
    with _seite(frisch, adresse) as tab:
        tab.warte_auf(f"{ANGEBOTE} === 1")
        _oeffne(tab, andere)
        tab.warte_auf(f"{ANGEBOTE} === 0")
        _bietet_nichts_an(tab)
        assert tab.werte(PUNKTE) == 0
        _oeffne(tab, mappe)
        tab.warte_auf(f"{ANGEBOTE} === 1")
        # Der Klick gilt noch der alten Mappe, die Seite zeigt inzwischen die andere.
        tab.werte("globalThis.alterKnopf = document.querySelector('.zwischenstand button')")
        _oeffne(tab, andere)
        tab.warte_auf(f"{ANGEBOTE} === 0")
        tab.werte("alterKnopf.click()")
        time.sleep(1)
        assert tab.werte(PUNKTE) == 0
    assert _skizzen(andere) == []


def test_ein_bild_in_neuer_groesse_nimmt_die_striche_nicht_mit(frisch, dienst):
    """Scheitert das Laden des Bildes und kommt es dann grösser, ist die Tafel leer. Schon bisher
    waren die Striche damit weg; jetzt stehen sie im Angebot."""
    adresse, mappe = dienst
    with _seite(frisch, adresse) as tab:
        _zeichne(tab)
        _gespeichert(tab)
        (mappe / _bilder(mappe)[0]).write_bytes(_anderes_png(640, 360))
        tab.werte("document.getElementById('unterlagenbild').src = "
                  "tafel.unterlagenWeg.replace(/&stand=[^&]*/, '') + '&neu=1'")
        tab.warte_auf(f"{PUNKTE} === 0")
        tab.warte_auf(f"{ANGEBOTE} === 1")
        assert "nicht mehr dasselbe" in tab.werte(ANGEBOT)
        _klicke(tab, ZEIGEN)
        tab.warte_auf(f"{PUNKTE} > 0 && {ANGEBOTE} === 0")
        _gespeichert(tab, 1)


def test_wieder_geholte_striche_wachsen_mit_dem_ausgetauschten_bild(frisch, dienst):
    """Naht A1485 und A1523: Geholte Striche stehen nur als Bild auf der Tafel. Kommt das Bild darunter
    in anderer Grösse, bleiben sie trotzdem, zusammen mit dem, was seither dazukam."""
    adresse, mappe = dienst
    n = _hinterlasse(frisch, adresse)
    with _seite(frisch, adresse) as tab:
        tab.warte_auf(f"{ANGEBOTE} === 1")
        _klicke(tab, ZEIGEN)
        tab.warte_auf(f"{PUNKTE} === {n} && {ANGEBOTE} === 0")
        breite = tab.werte("document.getElementById('tafel').width")
        (mappe / _bilder(mappe)[0]).write_bytes(_anderes_png(2 * breite, 2 * breite))
        tab.werte("bilderPruefen()")
        tab.warte_auf(f"document.getElementById('tafel').width === {2 * breite}")
        assert tab.werte(PUNKTE) > n and tab.werte("stricheOffen()") is True


def test_ein_strich_waehrend_noch_geschrieben_wird_kommt_dazu(frisch, dienst):
    adresse, _ = dienst
    with _seite(frisch, adresse) as tab:
        _zeichne(tab)
        _gespeichert(tab)
        assert tab.werte("""(async () => {
          const t = $("tafel"); zwischenstandSichern();
          t.getContext("2d").fillRect(0, 0, 40, 40); zwischenstandSichern();
          await new Promise((f) => setTimeout(f, 1000));
          return (await imSpeicher("readonly", (s) => s.getAll()))[0].png === t.toDataURL("image/png"); })()""")


def test_ein_abgebrochener_strich_liegt_auch_im_speicher(frisch, dienst):
    """Mitten im Strich eine andere Mappe geöffnet, die es nicht gibt: Der halbe Strich bleibt stehen."""
    adresse, mappe = dienst
    with _seite(frisch, adresse) as tab:
        _ziehe_ohne_ende(tab)
        assert tab.werte(PUNKTE) > 0 and tab.werte(GESPEICHERT) == []
        # Ohne Klick, wie mit Enter: Die Maus hält noch den Strich.
        tab.werte(f"document.getElementById('ordner').value = {json.dumps(str(mappe.with_name('Gibt es nicht')))};"
                  "oeffnen(); 0")
        tab.warte_auf(OFFEN)
        tab.werte("document.getElementById('frageVerwerfen').click()")
        tab.warte_auf(RUHT)
        _gespeichert(tab)


def test_ein_gescheiterter_wechsel_behaelt_den_zwischenstand(frisch, dienst):
    adresse, mappe = dienst
    with _seite(frisch, adresse) as tab:
        n = _zeichne(tab)
        _gespeichert(tab)
        _oeffne(tab, mappe.with_name("Gibt es nicht"))
        _antworte(tab, VERWERFEN)
        tab.warte_auf(RUHT)
        time.sleep(0.5)
        assert tab.werte(PUNKTE) == n and len(tab.werte(GESPEICHERT)) == 1


# ==================================================== Satz 4: zwei Fenster, voller Speicher

def test_zwei_fenster_ueberschreiben_einander_nicht(frisch, dienst):
    adresse, _ = dienst
    with _seite(frisch, adresse) as eins:
        a = _zeichne(eins)
        _gespeichert(eins)
        with _seite(frisch, adresse) as zwei:
            _bietet_nichts_an(zwei)                     # das erste lebt, seine Striche gehören ihm
            _ziehe(zwei, hoehe=0.2)
            _ziehe(zwei, hoehe=0.7)
            b = zwei.werte(PUNKTE)
            _gespeichert(zwei, 2)
            _klicke(eins, "#skizzeAblegen")
            eins.warte_auf(f"{PUNKTE} === 0")
            _gespeichert(eins, 1)
            assert zwei.werte(PUNKTE) == b
            a = _zeichne(eins)
            _gespeichert(eins, 2)
            _stuerze_ab(zwei)
        _stuerze_ab(eins)
    assert a != b
    with _seite(frisch, adresse) as tab:
        tab.warte_auf(f"{ANGEBOTE} === 2")
        _klicke(tab, ".zwischenstand:last-child button")
        tab.warte_auf(f"{PUNKTE} > 0")
        erste = tab.werte(PUNKTE)
        tab.warte_auf(f"{ANGEBOTE} === 1")
        _klicke(tab, ZEIGEN)
        _antworte(tab, ABLEGEN)
        tab.warte_auf(f"{ANGEBOTE} === 0 && {PUNKTE} > 0")
        assert {erste, tab.werte(PUNKTE)} == {a, b}


def test_stirbt_das_andere_fenster_erst_danach_kommt_das_angebot_nach(frisch, dienst):
    adresse, _ = dienst
    with _seite(frisch, adresse) as eins:
        n = _zeichne(eins)
        _gespeichert(eins)
        with _seite(frisch, adresse) as zwei:
            time.sleep(0.6)                             # es hat gefragt, und das erste lebte noch
            assert zwei.werte(ANGEBOTE) == 0
            _stuerze_ab(eins)
            zwei.warte_auf(f"{ANGEBOTE} === 1")
            zwei.werte(f"document.querySelector('{ZEIGEN}').focus()")
            zwei.werte("laden()")                       # etwa am Ende eines Laufs
            time.sleep(1)
            assert zwei.werte(f"document.activeElement === document.querySelector('{ZEIGEN}')")
            _klicke(zwei, ZEIGEN)
            zwei.warte_auf(f"{PUNKTE} === {n}")


def test_zwei_fenster_holen_dieselben_striche(frisch, dienst):
    adresse, _ = dienst
    _hinterlasse(frisch, adresse)
    with _seite(frisch, adresse) as eins, _seite(frisch, adresse) as zwei:
        for tab in (eins, zwei):
            tab.warte_auf(f"{ANGEBOTE} === 1")
        _klicke(eins, ZEIGEN)
        eins.warte_auf(f"{ANGEBOTE} === 0")
        _klicke(zwei, ZEIGEN)
        zwei.warte_auf(f"/nicht mehr da/.test({ANGEBOT})")
        assert zwei.werte(PUNKTE) == 0 and eins.werte(PUNKTE) > 0
        assert len(eins.werte(GESPEICHERT)) == 1


VOLL = {
    "voll": "IDBObjectStore.prototype.put = () => { throw new DOMException('', 'QuotaExceededError'); }",
    "gesperrt": "IDBFactory.prototype.open = () => { throw new DOMException('', 'SecurityError'); }",
    "keiner": "Object.defineProperty(window, 'indexedDB', {value: undefined})",
}


@pytest.mark.parametrize("lage", VOLL)
def test_ein_voller_speicher_wird_einmal_gesagt(frisch, dienst, lage):
    adresse, mappe = dienst
    with _seite(frisch, adresse) as tab:
        tab.werte(VOLL[lage] + "; 0")
        assert tab.werte(SPEICHERSATZ) == ""
        _ziehe(tab, hoehe=0.3)
        tab.warte_auf(f"/voll oder gesperrt/.test({SPEICHERSATZ})")
        tab.werte("document.getElementById('speichersatz').hidden = true")
        _ziehe(tab, hoehe=0.6)
        time.sleep(0.5)
        assert tab.werte(SPEICHERSATZ) == "", "zum zweiten Mal gesagt"
        assert tab.werte("(() => { const e = new Event('beforeunload', {cancelable: true});"
                         " dispatchEvent(e); return e.defaultPrevented; })()") is True
        _klicke(tab, "#skizzeAblegen")
        tab.warte_auf(f"{PUNKTE} === 0")
    assert len(_skizzen(mappe)) == 1


def test_wieder_voll_wird_wieder_gesagt(frisch, dienst):
    """Dazwischen war Platz, und es wurde gesichert: Dann ist «voll» eine neue Nachricht."""
    adresse, _ = dienst
    with _seite(frisch, adresse) as tab:
        tab.werte("globalThis.echt = IDBObjectStore.prototype.put; 0")
        tab.werte(VOLL["voll"] + "; 0")
        _ziehe(tab, hoehe=.2)
        tab.warte_auf(f"/voll oder gesperrt/.test({SPEICHERSATZ})")
        tab.werte("IDBObjectStore.prototype.put = globalThis.echt; 0")
        _ziehe(tab, hoehe=.5)
        tab.warte_auf(f"{SPEICHERSATZ} === ''")
        _gespeichert(tab)
        tab.werte(VOLL["voll"] + "; 0")
        _ziehe(tab, hoehe=.8)
        tab.warte_auf(f"/voll oder gesperrt/.test({SPEICHERSATZ})")


def test_die_warnung_bleibt_auch_wenn_gesichert_ist(frisch, dienst):
    adresse, _ = dienst
    with _seite(frisch, adresse) as tab:
        _zeichne(tab)
        _gespeichert(tab)
        assert tab.werte("(() => { const e = new Event('beforeunload', {cancelable: true});"
                         " dispatchEvent(e); return e.defaultPrevented; })()") is True


def test_lassen_sie_sich_nicht_neu_sichern_bleibt_der_alte_stand(frisch, dienst):
    """Wieder angezeigt, aber der Speicher ist inzwischen voll: Der alte Eintrag darf nicht gehen."""
    adresse, _ = dienst
    _hinterlasse(frisch, adresse)
    with _seite(frisch, adresse) as tab:
        tab.warte_auf(f"{ANGEBOTE} === 1")
        tab.werte(VOLL["voll"] + "; 0")
        _klicke(tab, ZEIGEN)
        tab.warte_auf(f"{PUNKTE} > 0 && {SPEICHERSATZ} !== ''")
        time.sleep(0.5)
        assert len(tab.werte(GESPEICHERT)) == 1


# ================================================================= Satz 5: nichts verlässt das Gerät

def test_die_striche_gehen_erst_mit_dem_ablegen_hinaus(frisch, dienst):
    adresse, mappe = dienst
    _hinterlasse(frisch, adresse)
    with _seite(frisch, adresse) as tab:
        tab.warte_auf(f"{ANGEBOTE} === 1")
        tab.werte("""(() => { globalThis.hinaus = []; const echt = fetch;
          globalThis.fetch = (w, o) => { hinaus.push([String(w), o && o.method || 'GET']); return echt(w, o); };
          for (const [t, n] of [[XMLHttpRequest, 'open'], [Navigator, 'sendBeacon']]) {
            t.prototype[n] = () => { hinaus.push([n, 'POST']); }; }
          globalThis.WebSocket = function () { hinaus.push(['WebSocket', 'POST']); }; })()""")
        _klicke(tab, ZEIGEN)
        tab.warte_auf(f"{PUNKTE} > 0")
        _ziehe(tab, hoehe=0.7)
        time.sleep(1)
        gegangen = tab.werte("hinaus")
        assert [g for g in gegangen if g[1] != "GET"] == []
        assert all(len(g[0]) < 400 for g in gegangen), gegangen
        geladen = tab.werte("performance.getEntriesByType('resource').map((e) => e.name)")
        assert all(urllib.parse.urlparse(g).netloc == urllib.parse.urlparse(adresse).netloc
                   or g.startswith("data:") for g in geladen), geladen
        assert _skizzen(mappe) == []
        _klicke(tab, "#skizzeAblegen")
        tab.warte_auf(f"{PUNKTE} === 0")
        assert [g for g in tab.werte("hinaus") if g[1] != "GET"] == [["/api/skizze", "POST"]]


# ===================================================================== am Telefon lesbar

@pytest.mark.parametrize("bilder", ["da", "eines weg", "alle weg"])
def test_am_telefon_steht_das_angebot_im_fenster(frisch, dienst, bilder):
    adresse, mappe = dienst
    _hinterlasse(frisch, adresse)
    # Fehlt eines, ist der Satz lang; fehlen alle, steht das Angebot ausserhalb der Tafel.
    for name in _bilder(mappe)[:{"da": 0, "eines weg": 1, "alle weg": 99}[bilder]]:
        (mappe / name).unlink(missing_ok=True)
    offen = _Offen(frisch, adresse, 390, 844)
    tab = offen.__enter__()
    try:
        tab.warte_auf(f"{ANGEBOTE} === 1")
        for x, rechts in tab.werte("[...document.querySelectorAll('.zwischenstand *')].map((e) => {"
                                   " const r = e.getBoundingClientRect(); return [r.x, r.right]; })"):
            assert x >= 0 and rechts <= 390
    finally:
        offen.__exit__()
