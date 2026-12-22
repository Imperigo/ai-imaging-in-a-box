"""A1383: Eine grosse IFC lädt zu Ende — abgebrochen wird nur, was steht.

Anlass (Heim-PC, 22.12.2026): Zwei echte Modelle starben an einer festen Frist von 300 s,
obwohl sie nach 388 s und 446 s fertig gewesen wären; die Fläche zeigte die rohe Ausnahme mit
vier Plattenpfaden.

Gefahren wird der echte Weg (Fläche, Modell laden, Importeur, Naht, Prozess). Der Umwandler
ist ein Stellvertreter-Prozess **mit dem echten Runner-Modul** (Meldezeilen, Ende mit dem
Aufrufer), dem nur ifcopenshell fehlt; die Fristen werden über den vorhandenen Zeitfaktor
gestaucht, nicht über ausgetauschte Konstanten. Gruppe G braucht das ``.venv-ifc``.
"""
from __future__ import annotations

import http.client
import importlib.util
import json
import os
import signal
import subprocess
import sys
import textwrap
import threading
import time
from pathlib import Path

import pytest

from aiimaging import abholer, importeur, kette, modellladen, seams, werkzeuge

WURZEL = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(WURZEL / "oberflaeche"))
import server as flaeche  # noqa: E402

sys.path.remove(str(WURZEL / "oberflaeche"))

IFC = ("ISO-10303-21;\nHEADER;\nFILE_SCHEMA(('IFC4'));\nENDSEC;\nDATA;\n"
       "#1=IFCPROJECT('0YvctVUKr0kugbFTf53O9L',$,'P',$,$,$,$,$,$);\nENDSEC;\n"
       "END-ISO-10303-21;\n").encode()
OBJ = b"v 0 0 0\nv 1 0 0\nv 0 1 0\nf 1 2 3\n"
FERTIG = {"status": "ok", "glb_path": "x", "up_axis": "Y", "n_elements": 9, "n_triangles": 12,
          "bbox": [[0, 0, 0], [8, 5, 3]], "warnungen": []}

#: Der Stellvertreter: das echte Runner-Modul, nur `ifc_to_glb` ist ersetzt. Der Raumleser
#: (anderes Skript an derselben Stelle) antwortet sofort.
UMWANDLER = '''\
import importlib.util, json, os, pathlib, sys, time
hier = pathlib.Path(__file__).parent
if "raeume" in sys.argv[1]:
    (hier / "raeume.pid").write_text(str(os.getpid()))
    {raeume}
    print(json.dumps({{"status": "ok", "raeume": [], "n_raeume": 0}}))
    sys.exit(0)
(hier / "umwandler.pid").write_text(str(os.getpid()))
spec = importlib.util.spec_from_file_location("runner", sys.argv[1])
runner = importlib.util.module_from_spec(spec)
spec.loader.exec_module(runner)
def lauf(ifc, glb, fortschritt=None):
    melde = fortschritt or (lambda *a: None)
{lauf}
    pathlib.Path(glb).write_bytes(b"glTF")
    return {fertig!r} | {{"glb_path": glb}}
runner.ifc_to_glb = lauf
sys.exit(runner.main(sys.argv[2:]))
'''
#: Neun Bauteile, je 0,35 s: zusammen über drei Sekunden, nie lange still.
STETIG = "for n in range(10):\n    melde('bauteile', n, 9)\n    time.sleep(0.35)"
#: Bleibt nach dem dritten Bauteil stehen.
HAENGT = "melde('oeffnen')\nfor n in range(4):\n    melde('bauteile', n, 9); time.sleep(0.25)\ntime.sleep(60)"
#: Kommt immer voran, wird nie fertig.
ENDLOS = "n = 0\nwhile True:\n    melde('bauteile', n, 10**9); n += 1; time.sleep(0.25)"


@pytest.fixture
def umwandler(tmp_path, monkeypatch):
    """``umwandler(lauf)`` stellt den Stellvertreter ein und gibt seinen Ordner zurück."""
    ordner = tmp_path / "geheim xyz"
    (ordner / "mappen").mkdir(parents=True)
    monkeypatch.setenv(modellladen.MAPPEN_ORDNER_ENV, str(ordner / "mappen"))

    def stelle(lauf: str, *, raeume: str = "pass") -> Path:
        (ordner / "umwandler.py").write_text(UMWANDLER.format(
            lauf=textwrap.indent(lauf, "    "), raeume=raeume, fertig=FERTIG), encoding="utf-8")
        programm = ordner / "python"
        programm.write_text(f'#!/bin/sh\nexec "{sys.executable}" "{ordner / "umwandler.py"}" "$@"\n')
        programm.chmod(0o755)
        monkeypatch.setenv("AIIMAGING_IFC_PYTHON", str(programm))
        return ordner

    return stelle


@pytest.fixture
def ifc(tmp_path):
    datei = tmp_path / "haus.ifc"
    datei.write_bytes(IFC)
    return datei


def _lebt(ordner: Path, name="umwandler.pid") -> bool:
    try:
        os.kill(int((ordner / name).read_text()), 0)
    except ProcessLookupError:
        return False
    return True


def _warte(bis, sekunden=20.0):
    ende = time.monotonic() + sekunden
    while time.monotonic() < ende:
        wert = bis()
        if wert:
            return wert
        time.sleep(0.03)
    raise AssertionError("kam nicht")


def _klartext(satz, *geheim):
    assert "Nächster Schritt: " in satz, satz
    for verboten in ("Command", "timed out", "Traceback", "Error", "geheim", "/", "\\", "\n",
                     "seconds", "AIIMAGING", *map(str, geheim)):
        assert verboten not in satz, (verboten, satz)


# ============================================================ A · wer vorankommt, läuft weiter

def test_starttest_ein_lauf_der_vorankommt_wird_nicht_abgebrochen(umwandler, monkeypatch):
    """DER STARTTEST. Faktor 0,005: Die alte Frist von 300 s wären 1,5 s, der Lauf braucht über
    drei und ist dabei nie lange still (600 s Stille wären 3 s)."""
    monkeypatch.setenv(seams.ZEITFAKTOR_ENV, "0.005")
    umwandler(STETIG)
    ergebnis = modellladen.lade(None, "haus.ifc", IFC)
    assert ergebnis["stand"] == "geladen", ergebnis["satz"]


def test_die_fristen_decken_die_gemessenen_laeufe():
    """446 s dauerte der langsamste gemessene Lauf im Ganzen: Auch ganz still wäre er durch."""
    assert seams.STILLSTAND_IFC_S > 446
    assert seams.OBERGRENZE_IFC_S >= 3600
    assert seams.STILLSTAND_IFC_S < seams.OBERGRENZE_IFC_S
    assert seams.STILLSTAND_IFC_S < seams.STILLER_SCHRITT_IFC_S < seams.OBERGRENZE_IFC_S
    assert seams.GESAMTFRIST_IFC_S > 446


@pytest.mark.parametrize("schritt", ["oeffnen", "schreiben"])
def test_oeffnen_und_schreiben_zaehlen_nicht_als_stillstand(umwandler, ifc, tmp_path, monkeypatch,
                                                            schritt):
    """Dort gibt es keine Bauteile zu zählen. Drei Sekunden bei 1,8 s Stillstandsfrist."""
    monkeypatch.setenv(seams.ZEITFAKTOR_ENV, "0.003")
    vorher = "melde('bauteile', 9, 9)\n" if schritt == "schreiben" else ""
    umwandler(f"{vorher}melde('{schritt}'); time.sleep(3)")
    assert seams.ifc_zu_glb(ifc, tmp_path / "a.glb")["status"] == "ok"


def test_auch_oeffnen_darf_nicht_ewig_dauern(umwandler, ifc, tmp_path, monkeypatch):
    monkeypatch.setenv(seams.ZEITFAKTOR_ENV, "0.0005")         # 1,8 s je Schritt, 7,2 s in allem
    ordner = umwandler("melde('oeffnen'); time.sleep(60)")
    with pytest.raises(seams.IfcStillstand, match="beim Öffnen der Datei") as fehler:
        seams.ifc_zu_glb(ifc, tmp_path / "a.glb")
    _klartext(str(fehler.value))
    assert not _lebt(ordner)


def test_der_importeur_gibt_der_ifc_keine_eigene_frist_mit(ifc, tmp_path, monkeypatch):
    """Bis A1383 reichte er die 300 s des Blender-Wegs durch; die Vorgabe der Naht galt nie."""
    monkeypatch.setenv("AIIMAGING_IFC_PYTHON", sys.executable)
    fristen = []

    def starte(cmd, frist):
        fristen.append(frist)
        return subprocess.CompletedProcess(cmd, 0, json.dumps(FERTIG), "")

    importeur.importiere(ifc, tmp_path / "a.glb", _starte=starte)
    importeur.importiere(ifc, tmp_path / "b.glb", timeout=77, _starte=starte)
    assert fristen == [seams.OBERGRENZE_IFC_S, 77]


@pytest.mark.parametrize("umweg", [False, True], ids=["importiere", "lade"])
@pytest.mark.parametrize("name,programm", [("haus.obj", "AIIMAGING_BLENDER"),
                                           ("haus.3dm", "AIIMAGING_3DM_PYTHON")])
def test_die_uebrigen_wege_behalten_ihre_frist(tmp_path, monkeypatch, name, programm, umweg):
    """Ohne eigene Angabe gilt für Blender und den Rhino-Leser die Vorgabe, nie ``None``."""
    monkeypatch.setenv(programm, sys.executable)
    monkeypatch.setenv(modellladen.MAPPEN_ORDNER_ENV, str(tmp_path / "mappen"))
    inhalt = OBJ if name.endswith(".obj") else b"3D Geometry File Format        8" + b"\0" * 64
    (tmp_path / name).write_bytes(inhalt)
    fristen = []

    def starte(cmd, frist):
        fristen.append(frist)
        raise subprocess.TimeoutExpired(cmd, frist)

    if umweg:
        assert modellladen.lade(None, name, inhalt, _starte=starte)["stand"] == "fehler"
    else:
        with pytest.raises((subprocess.TimeoutExpired, importeur.ImporteurError)):
            importeur.importiere(tmp_path / name, tmp_path / "a.glb", _starte=starte)
    assert fristen == [importeur.GESAMTFRIST_BLENDER_S]


# ================================================================ B · wer steht, wird beendet

def test_ein_haenger_wird_beendet_und_sagt_was_zu_tun_ist(umwandler, monkeypatch):
    monkeypatch.setenv(seams.ZEITFAKTOR_ENV, "0.003")          # 1,8 s Stille
    ordner = umwandler(HAENGT)
    beginn = time.monotonic()
    ergebnis = modellladen.lade(None, "haus.ifc", IFC)
    assert time.monotonic() - beginn < 20
    assert ergebnis["stand"] == "fehler"
    _klartext(ergebnis["satz"])
    assert "still (zuletzt 3 von 9 Bauteilen)" in ergebnis["satz"], ergebnis["satz"]
    assert not _lebt(ordner)
    assert list((ordner / "mappen").iterdir()) == [], "Eine halbe Mappe blieb liegen."


@pytest.mark.parametrize("lauf", [
    "import itertools\nfor i in itertools.count():\n    sys.stderr.write(f'Warnung {i}\\n'); "
    "sys.stderr.flush(); time.sleep(0.1)",
    "while True:\n    sys.stderr.write('@fortschritt {\"phase\": \"bauteile\", \"fertig\": 3, "
    "\"gesamt\": 9}\\n'); sys.stderr.flush(); time.sleep(0.1)",
    "i = 0\nwhile True:\n    i += 1; sys.stderr.write(f'@fortschritt kaputt {i}\\n'); "
    "sys.stderr.flush(); time.sleep(0.1)",
], ids=["Warnungen", "derselbe Stand", "unlesbare Meldung"])
def test_reden_ist_kein_fortschritt(umwandler, ifc, tmp_path, monkeypatch, lauf):
    monkeypatch.setenv(seams.ZEITFAKTOR_ENV, "0.003")
    ordner = umwandler(lauf)
    # Der Satz zur Stille, nicht der zur Obergrenze: Die fienge den Lauf hier nach 43 s auch.
    with pytest.raises(seams.IfcStillstand, match="steht seit"):
        seams.ifc_zu_glb(ifc, tmp_path / "a.glb")
    assert not _lebt(ordner)


def test_ein_umwandler_ohne_ein_einziges_zeichen_gilt_als_still(umwandler, ifc, tmp_path,
                                                                monkeypatch):
    monkeypatch.setenv(seams.ZEITFAKTOR_ENV, "0.002")
    umwandler("time.sleep(60)")
    with pytest.raises(seams.IfcStillstand, match="steht seit") as fehler:
        seams.ifc_zu_glb(ifc, tmp_path / "a.glb")
    _klartext(str(fehler.value))
    assert "Bauteilen" not in str(fehler.value), "Eine Zahl, die niemand gemeldet hat."


def test_ein_langsames_geraet_streckt_die_stille(umwandler, ifc, tmp_path, monkeypatch):
    """Drei Sekunden Stille: zu lang bei 1,8 s, in Ordnung, wenn das Gerät sich meldet."""
    umwandler("melde('bauteile', 1, 9); time.sleep(3)")
    monkeypatch.setenv(seams.ZEITFAKTOR_ENV, "0.003")
    with pytest.raises(seams.IfcStillstand, match="steht seit"):
        seams.ifc_zu_glb(ifc, tmp_path / "a.glb")
    monkeypatch.setenv(seams.ZEITFAKTOR_ENV, "0.03")
    assert seams.ifc_zu_glb(ifc, tmp_path / "a.glb")["status"] == "ok"


def test_die_obergrenze_faengt_den_der_ewig_vorankommt(umwandler, ifc, tmp_path):
    ordner = umwandler(ENDLOS)
    with pytest.raises(seams.IfcStillstand, match="Zeitlimit") as fehler:
        seams.ifc_zu_glb(ifc, tmp_path / "a.glb", timeout=1.5)
    _klartext(str(fehler.value))
    assert not _lebt(ordner)


@pytest.mark.parametrize("stille,stand,wort", [
    (601, None, "seit 10 Minuten still und"),
    (1.8, {"phase": "oeffnen", "fertig": None, "gesamt": None}, "seit einer Minute still (beim Öffnen"),
    (1200, {"phase": "schreiben", "fertig": None, "gesamt": None}, "20 Minuten still (beim Schreiben"),
    (1200, {"phase": "bauteile", "fertig": 812, "gesamt": 3755}, "(zuletzt 812 von 3755 Bauteilen)")])
def test_der_satz_zum_stillstand(stille, stand, wort):
    satz = seams._satz_stillstand(stille, stand)
    assert wort in satz, satz
    _klartext(satz)


# ================================================ C · Anzeige, und kein Umwandler bleibt zurück

@pytest.fixture
def dienst(tmp_path):
    s = flaeche.baue_server(anschluss=0, ablage=tmp_path / "ablage")
    faden = threading.Thread(target=s.serve_forever, daemon=True)
    faden.start()
    yield s.server_address[1]
    s.shutdown()
    s.server_close()


def _ruf(anschluss, art, weg, rumpf=None, typ="application/json"):
    c = http.client.HTTPConnection("127.0.0.1", anschluss, timeout=30)
    c.request(art, weg, rumpf, {"Content-Type": typ} if rumpf is not None else {})
    antwort = c.getresponse()
    daten = json.loads(antwort.read().decode("utf-8"))
    c.close()
    return antwort.status, daten


def _schicke(anschluss, name="haus.ifc", inhalt=IFC) -> dict:
    rumpf = (f'--grenze\r\nContent-Disposition: form-data; name="datei"; filename="{name}"\r\n'
             "Content-Type: application/octet-stream\r\n\r\n").encode() + inhalt + b"\r\n--grenze--\r\n"
    status, daten = _ruf(anschluss, "POST", "/knoten/modell-laden", rumpf,
                         "multipart/form-data; boundary=grenze")
    assert status == 202, daten
    return daten["laden"]


def _stand(anschluss) -> dict:
    return _ruf(anschluss, "GET", "/knoten/modell-laden")[1]["laden"]


def test_die_flaeche_zeigt_schritt_und_bauteile(umwandler, dienst):
    umwandler("melde('oeffnen'); time.sleep(1)\n"
              "for n in range(6):\n    melde('bauteile', n, 3755); time.sleep(0.4)\n"
              "melde('schreiben'); time.sleep(1)")
    _schicke(dienst)
    assert "geöffnet" in _warte(lambda: "geöffnet" in _stand(dienst)["satz"] and _stand(dienst))["satz"]
    erster = _warte(lambda: (_stand(dienst).get("fortschritt") or {}).get("fertig") and _stand(dienst))
    assert erster["stand"] == "laeuft"
    assert "von 3755 Bauteilen" in erster["satz"], erster
    n = erster["fortschritt"]["fertig"]
    _warte(lambda: (_stand(dienst)["fortschritt"] or {}).get("fertig", 0) > n)
    _warte(lambda: "geschrieben" in _stand(dienst)["satz"])
    ende = _warte(lambda: _stand(dienst)["stand"] != "laeuft" and _stand(dienst))
    assert ende["stand"] == "geladen" and ende["fortschritt"] is None


def test_nach_einem_fehler_rechnet_keiner_weiter_und_das_naechste_laden_geht(umwandler, dienst,
                                                                             monkeypatch):
    monkeypatch.setenv(seams.ZEITFAKTOR_ENV, "0.003")
    ordner = umwandler(HAENGT)
    _schicke(dienst)
    ende = _warte(lambda: _stand(dienst)["stand"] != "laeuft" and _stand(dienst))
    assert ende["stand"] == "fehler" and "still" in ende["satz"]
    assert ende["fortschritt"] is None, "Die alte Zahl steht noch da."
    _klartext(ende["satz"])
    assert not _lebt(ordner)
    umwandler("melde('bauteile', 1, 1)")
    _schicke(dienst, "anderes.ifc")
    assert _warte(lambda: _stand(dienst)["stand"] != "laeuft" and _stand(dienst))["stand"] == "geladen"
    assert not _lebt(ordner)


def test_ein_anderes_modell_startet_keinen_zweiten_umwandler(umwandler, dienst):
    ordner = umwandler("for n in range(8):\n    melde('bauteile', n, 8); time.sleep(0.3)")
    _schicke(dienst)
    _warte(lambda: (ordner / "umwandler.pid").exists())
    erster = (ordner / "umwandler.pid").read_text()
    rumpf = (b'--g\r\nContent-Disposition: form-data; name="datei"; filename="anderes.ifc"\r\n\r\n'
             + IFC + b"\r\n--g--\r\n")
    status, antwort = _ruf(dienst, "POST", "/knoten/modell-laden", rumpf, "multipart/form-data; boundary=g")
    assert status == 409 and "haus.ifc" in antwort["fehler"]
    assert _warte(lambda: _stand(dienst)["stand"] != "laeuft" and _stand(dienst))["stand"] == "geladen"
    assert (ordner / "umwandler.pid").read_text() == erster and not _lebt(ordner)


@pytest.mark.parametrize("zeichen", [signal.SIGINT, signal.SIGTERM, signal.SIGKILL],
                         ids=lambda z: z.name)
def test_endet_die_visbox_endet_der_umwandler_mit(umwandler, tmp_path, zeichen):
    """Der echte Dienst, das Laden über die Leitung, dann Strg+C, Abmelden oder hart beendet."""
    ordner = umwandler(ENDLOS)
    dienst = subprocess.Popen([sys.executable, "-c", (
        "import sys; sys.path[:0] = sys.argv[1:3]; import server as f\n"
        "s = f.baue_server(anschluss=0, ablage=sys.argv[3]); print(s.server_address[1], flush=True)\n"
        "try: s.serve_forever()\nexcept KeyboardInterrupt: pass"),
        str(WURZEL / "oberflaeche"), str(WURZEL / "src"), str(tmp_path / "ablage")],
        stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True,
        preexec_fn=lambda: signal.signal(signal.SIGINT, signal.default_int_handler))
    try:
        _schicke(int(dienst.stdout.readline()))
        _warte(lambda: (ordner / "umwandler.pid").exists() and _lebt(ordner))
        time.sleep(0.5)
        dienst.send_signal(zeichen)
        dienst.wait(timeout=10)
        _warte(lambda: not _lebt(ordner), 5)
    finally:
        dienst.kill()
        dienst.wait()
        dienst.stdout.close()


def test_ein_melder_der_wirft_haelt_nichts_an(umwandler, ifc, tmp_path):
    umwandler("melde('bauteile', 1, 2); time.sleep(0.5)")

    def wirft(_):
        raise RuntimeError("x")

    with seams.aufsicht(wirft):
        assert seams.ifc_zu_glb(ifc, tmp_path / "a.glb")["status"] == "ok"
    assert seams._MELDER.get() is None, "Der Melder blieb am Faden hängen."


def test_endet_der_aufrufer_hart_endet_der_umwandler_mit(umwandler, ifc, tmp_path):
    """Dienst beendet, Fenster zu, SIGKILL: Es bleibt kein Umwandler zurück."""
    ordner = umwandler("melde('oeffnen'); time.sleep(60)")
    kind = subprocess.Popen([sys.executable, "-c", (
        "import sys; from aiimaging import seams; seams.ifc_zu_glb(sys.argv[1], sys.argv[2])"),
        str(ifc), str(tmp_path / "a.glb")],
        env={**os.environ, "PYTHONPATH": str(WURZEL / "src")})
    try:
        _warte(lambda: (ordner / "umwandler.pid").exists() and _lebt(ordner))
        time.sleep(0.5)
    finally:
        kind.send_signal(signal.SIGKILL)
        kind.wait()
    _warte(lambda: not _lebt(ordner), 5)


def test_die_seite_zeigt_den_stand_ohne_knopf():
    seite = (WURZEL / "oberflaeche" / "seite.html").read_text(encoding="utf-8")
    assert seite.count(f'fetch("{flaeche.WEG_KNOTEN_MODELL_LADEN}")') == 1
    assert seite.count('id="ladesatz"') == 1 and '$("ladesatz")' in seite
    assert "Laden abbrechen" not in seite


# ======================================================= D · kein Rohtext, auch im Unerwarteten

def test_das_unerwartete_nennt_keinen_pfad_und_steht_im_protokoll(umwandler, dienst, monkeypatch,
                                                                  caplog):
    umwandler(STETIG)

    def wirft(*a, **k):
        raise RuntimeError("Command '['/opt/geheim/python']' timed out after 300 seconds")

    monkeypatch.setattr(modellladen, "ziel_fuer", wirft)
    _schicke(dienst)
    ende = _warte(lambda: _stand(dienst)["stand"] != "laeuft" and _stand(dienst))
    assert ende["satz"] == importeur.SATZ_UNERWARTET
    _klartext(ende["satz"])
    assert "timed out after 300 seconds" in caplog.text and "Traceback" in caplog.text


@pytest.mark.parametrize("text,bleibt", [
    ("In der Mappe läuft gerade eine Rechnung.", True),
    ("Tiefe und/oder Masken fehlen.", True),
    ("Die Projektdatei liess sich nicht lesen: [Errno 13] '/opt/geheim xyz/projekt.json'", False),
    ("Liegt in C:\\Nutzer\\geheim", False)])
def test_ein_satz_der_bibliothek_bleibt_ausser_er_traegt_einen_pfad(umwandler, monkeypatch, caplog,
                                                                   text, bleibt):
    from aiimaging import arbeitsgang
    umwandler(STETIG)

    def wirft(*a, **k):
        raise arbeitsgang.ArbeitsgangError(text)

    monkeypatch.setattr(arbeitsgang, "lege_an", wirft)
    satz = modellladen.lade(None, "haus.ifc", IFC)["satz"]
    assert satz == (text if bleibt else importeur.SATZ_UNERWARTET)
    assert text in caplog.text


@pytest.mark.parametrize("wirft,wort", [
    ("OSError(28, 'No space left on device', '/geheim xyz/a.glb')", "Der Speicherplatz ist voll"),
    ("OSError(122, 'Disk quota exceeded')", "Der Speicherplatz ist voll"),
    ("PermissionError(13, 'Permission denied', '/geheim xyz/a.glb')", "keine Rechte"),
    ("OSError(5, 'Input/output error')", "nicht lesen oder ablegen."),
    ("MemoryError('Unable to allocate 9 GiB for an array')", "zu gross für den Arbeitsspeicher")])
def test_volle_platte_und_voller_speicher_stehen_im_klartext(umwandler, wirft, wort):
    """Gemeldet vom Umwandler selbst; neu ausgeben hülfe hier nichts."""
    ordner = umwandler(f"melde('schreiben'); raise {wirft}")
    ergebnis = modellladen.lade(None, "haus.ifc", IFC)
    assert ergebnis["stand"] == "fehler" and wort in ergebnis["satz"], ergebnis["satz"]
    _klartext(ergebnis["satz"], "Errno", "device", "denied", "allocate", "exceeded", "output",
              "im CAD neu ausgeben")
    assert list((ordner / "mappen").iterdir()) == []


def test_der_raumleser_an_der_frist_wird_zum_satz(umwandler, ifc):
    ordner = umwandler("pass", raeume="time.sleep(60)")
    with pytest.raises(seams.IfcStillstand, match="Das Lesen der Räume hat das Zeitlimit"):
        seams.ifc_raeume(ifc, timeout=1)
    assert not _lebt(ordner, "raeume.pid")


def test_ein_gescheiterter_lauf_steht_mit_einzelheiten_im_protokoll(umwandler, caplog):
    umwandler("raise RuntimeError('ganz genau dies')")
    ergebnis = modellladen.lade(None, "haus.ifc", IFC)
    assert ergebnis["stand"] == "fehler" and "gescheitert" in ergebnis["satz"]
    assert "ganz genau dies" in caplog.text


# ========================================================== E · dieselbe Regel auf allen Wegen

def _abholer(ifc, ziel):
    with pytest.raises(abholer.AbholerError) as fehler:
        abholer._ifc_umwandeln(ifc, ziel)
    return str(fehler.value)


def _kette(ifc, ziel):
    with pytest.raises(seams.SeamError) as fehler:
        kette._fuehre_geometrie(knoten=type("K", (), {"params": {"ifc_path": str(ifc)}})(),
                                eingaben=[], out_dir=ziel)
    return str(fehler.value)


def _werkzeug(ifc, ziel):
    antwort = werkzeuge.enqueue_render({"ifc_path": str(ifc), "out_dir": str(ziel)})
    return json.dumps(antwort, ensure_ascii=False)


@pytest.mark.parametrize("weg", [_abholer, _kette, _werkzeug])
def test_auf_jedem_weg_wird_der_haenger_beendet_und_gesagt(umwandler, ifc, tmp_path, monkeypatch, weg):
    monkeypatch.setenv(seams.ZEITFAKTOR_ENV, "0.003")
    ordner = umwandler(HAENGT)
    ziel = tmp_path / "aus"
    ziel.mkdir()
    text = weg(ifc, ziel)
    assert "zuletzt 3 von 9 Bauteilen" in text, text
    assert "timed out" not in text and "geheim" not in text, text
    assert not _lebt(ordner)


@pytest.mark.parametrize("weg", ["abholer", "kette"])
def test_auf_jedem_weg_laeuft_wer_vorankommt_zu_ende(umwandler, ifc, tmp_path, monkeypatch, weg):
    monkeypatch.setenv(seams.ZEITFAKTOR_ENV, "0.005")
    umwandler(STETIG)
    if weg == "abholer":
        antwort = abholer._ifc_umwandeln(ifc, tmp_path)
    else:
        antwort = kette._fuehre_geometrie(
            knoten=type("K", (), {"params": {"ifc_path": str(ifc)}})(), eingaben=[], out_dir=tmp_path)
        antwort = antwort.get("ausgaben") or antwort
    assert antwort["n_elements"] == 9, antwort


# ============================================================================ F · die Meldezeile

def _runner():
    spec = importlib.util.spec_from_file_location("runner_a1383", seams.IFC_RUNNER)
    modul = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modul)
    return modul


def test_runner_und_naht_schreiben_dieselbe_zeile(capfd):
    runner = _runner()
    assert runner.FORTSCHRITT_ZEILE == seams.FORTSCHRITT_ZEILE
    melde = runner._ausgabe_melder()
    for n in range(1001):
        melde("bauteile", n, 1000)
    aus, fehler = capfd.readouterr()
    staende = [seams._lies_fortschritt(z) for z in fehler.splitlines()]
    assert aus == "" and None not in staende
    assert staende[0]["fertig"] == 0 and staende[-1]["fertig"] == 1000
    assert len(staende) < 50, "Jedes Bauteil eine Zeile bremst grosse Dateien."


@pytest.mark.parametrize("rest", ["", "{}", "[]", "null", "3", '{"phase": "x", "fertig": -1}',
                                  '{"phase": "x", "fertig": true}', '{"phase": "x", "gesamt": "9"}',
                                  '{"fertig": 1}', '{"phase": "x", "fertig": 1.5}'])
def test_eine_kaputte_meldung_ist_keine(rest):
    assert seams._lies_fortschritt(seams.FORTSCHRITT_ZEILE + rest) is None


def test_meldezeilen_stehen_nicht_in_der_fehlermeldung(umwandler, ifc, tmp_path):
    umwandler("melde('bauteile', 1, 9); sys.stderr.write('etwas anderes\\n'); sys.exit(3)")
    with pytest.raises(seams.SeamError) as fehler:
        seams.ifc_zu_glb(ifc, tmp_path / "a.glb")
    assert "etwas anderes" in str(fehler.value) and "@fortschritt" not in str(fehler.value)


def test_ein_enkel_an_der_ausgabe_haelt_das_ergebnis_nicht_fest(umwandler, ifc, tmp_path):
    """Ein Unterprozess des Umwandlers, der die Ausgabe geerbt hat, lebt länger als dieser."""
    umwandler("import subprocess; subprocess.Popen(['sleep', '40'])")
    beginn = time.monotonic()
    assert seams.ifc_zu_glb(ifc, tmp_path / "a.glb")["status"] == "ok"
    assert time.monotonic() - beginn < 30


def test_viel_ausgabe_blockiert_den_lauf_nicht(umwandler, ifc, tmp_path):
    umwandler("sys.stderr.write('x' * 3_000_000 + '\\n'); sys.stdout.write(' ' * 3_000_000)")
    assert seams.ifc_zu_glb(ifc, tmp_path / "a.glb", timeout=30)["status"] == "ok"


# ================================================================ G · mit der echten IFC-Umgebung

def _ifc_python():
    try:
        return seams.finde_ifc_python()
    except seams.SeamError:
        return None


@pytest.mark.skipif(_ifc_python() is None, reason="kein .venv-ifc auf diesem Gerät")
@pytest.mark.parametrize("schema", ["IFC4", "IFC2X3"])
def test_der_echte_umwandler_zaehlt_seine_bauteile(tmp_path, schema):
    datei = tmp_path / "bau.ifc"
    subprocess.run([_ifc_python(), str(WURZEL / "tools" / "make_test_ifc.py"), str(datei), schema,
                    "--hochbau"], check=True, capture_output=True)
    ohne = subprocess.run([_ifc_python(), str(seams.IFC_RUNNER), str(datei), str(tmp_path / "a.glb")],
                          capture_output=True, text=True, check=True)
    assert seams.FORTSCHRITT_ZEILE not in ohne.stderr
    mit = subprocess.Popen([_ifc_python(), str(seams.IFC_RUNNER), str(datei), str(tmp_path / "b.glb"),
                            "--fortschritt"], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                           stderr=subprocess.PIPE, text=True)
    aus, fehler = mit.stdout.read(), mit.stderr.read()
    assert mit.wait() == 0
    mit.stdin.close()
    a, b = json.loads(ohne.stdout), json.loads(aus)
    a.pop("glb_path"), b.pop("glb_path")
    assert a == b and (tmp_path / "a.glb").read_bytes() == (tmp_path / "b.glb").read_bytes()
    staende = [s for s in map(seams._lies_fortschritt, fehler.splitlines()) if s]
    assert [s["phase"] for s in (staende[0], staende[-1])] == ["oeffnen", "schreiben"]
    bauteile = [s for s in staende if s["phase"] == "bauteile"]
    assert bauteile[-1]["fertig"] == bauteile[-1]["gesamt"] == b["n_elements"]
