"""A1354 «Kein Programmtext»: Geht an Platte, Rechten oder Datei etwas schief, steht auf der Seite
ein Satz mit dem nächsten Schritt.

Befund F8 der Suche vom 22.12.2026: Sieben Lagen zeigten Fehlernummern, Python-Wörter oder volle
Pfade; bei voller Platte riss beim Übernehmen sogar die Verbindung ab.

Gefahren gegen den echten ``server.py``. Volle Platte und fehlende Rechte meldet das Betriebssystem an
der Stelle, an der die Mappe geschrieben wird; Blender und der IFC-Umwandler sind kleine
Stellvertreter, die so scheitern wie im Befund, aufgerufen über den echten Unterprozess.
"""
from __future__ import annotations

import errno
import json
import re
import urllib.error
import urllib.parse
import urllib.request

import pytest

from aiimaging import einlass, kette, projekt
from test_a0851_klick_zum_bild import _Flaeche, _Offen, server_modul  # noqa: F401 (Vorrichtung)
from test_a1197_z_oben import SZENE_Y_OBEN, _schreibe
from test_a1198_hochachse_vorschlag import WUERFEL, _gespeichert, _mappe
from test_a1291_varianten import (  # noqa: F401 (Vorrichtungen)
    FENSTER, _bis_zum_ende, _Werk, browser)
from test_a1338_einstellungen import _post, _standpunkt, _tippe, _uebernimm
from test_a1339_gleicher_name import _lade_daneben

#: Was in keinem Satz stehen darf: Fehlernummern, Python, Pfade, Namen aus dem Programm.
PROGRAMMTEXT = re.compile(
    r"Errno|Error\b|Exception|Traceback|Warning|\bCode -?\d|\bline \d|No space|denied|projekt\.py|"
    r"up_axis|'auge'|blick_auf|\bNone\b|`|/\S+/|\\|bbox|Mesh|Szenenbox|GELAENDE_WOERTER|neu\(\)", re.I)


def _sauber(satz: str, *woerter: str) -> str:
    assert satz and not PROGRAMMTEXT.search(satz), satz
    for wort in woerter:
        assert wort in satz, satz
    return satz


@pytest.fixture
def mappe(tmp_path):
    return _mappe(tmp_path, SZENE_Y_OBEN, up_axis="Y")


def _hole(adresse, weg):
    try:
        with urllib.request.urlopen(adresse.rstrip("/") + weg, timeout=30) as antwort:
            return antwort.status, json.load(antwort)
    except urllib.error.HTTPError as fehler:
        return fehler.code, json.load(fehler)


def _oeffne(adresse, ordner):
    return _hole(adresse, "/api/projekt?ordner=" + urllib.parse.quote(str(ordner)))


def _platte(monkeypatch, nummer: int, ort) -> None:
    """Ab jetzt scheitert jedes Schreiben der Projektdatei so, wie das Betriebssystem es meldet."""
    def streikt(*_a, **_k):
        raise OSError(nummer, {errno.ENOSPC: "No space left on device",
                               errno.EACCES: "Permission denied",
                               errno.EIO: "Input/output error"}[nummer], str(ort / "tmpx.tmp"))
    monkeypatch.setattr(projekt.tempfile, "mkstemp", streikt)


# -------------------------------------------------------------- 1 und 2: die Projektdatei

def test_ordner_ohne_mappe(server_modul, mappe):
    neu = mappe.rename(mappe.parent / "Haus B")
    with _Flaeche(server_modul, neu) as adresse:
        code, daten = _oeffne(adresse, mappe)
        assert code == 404
        _sauber(daten["fehler"], "«Haus A»", "kein Projekt", "umbenannt", "öffne sie")
        # Das Nachsehen der Seite sagt dasselbe.
        code, nach = _hole(adresse, "/api/warteschlange?ordner=" + urllib.parse.quote(str(mappe)))
        assert code == 404 and nach["fehler"] == daten["fehler"]


@pytest.mark.parametrize("inhalt", ["{\"schema\": \"x\", kaputt", "", "[]"],
                         ids=["abgebrochen", "leer", "kein Objekt"])
@pytest.mark.parametrize("bilder", [True, False], ids=["mit Bild", "ohne Bild"])
def test_beschaedigte_projektdatei(server_modul, mappe, capsys, inhalt, bilder):
    if bilder:
        (mappe / "laeufe" / "l1").mkdir(parents=True)
        (mappe / "laeufe" / "l1" / "bild.png").write_bytes(b"x")
    datei = mappe / projekt.PROJEKTDATEI
    datei.write_text(inhalt, encoding="utf-8")
    vorher = sorted((p, p.stat().st_mtime_ns) for p in mappe.rglob("*"))
    with _Flaeche(server_modul, mappe) as adresse:
        for code, daten in (_oeffne(adresse, mappe), _hole(adresse, "/api/warteschlange"),
                            _post(adresse, {"ordner": str(mappe), "einstellungen": {"seed": 3},
                                            "gesehen": {}})):
            assert code == 404
            satz = _sauber(daten["fehler"], "«Haus A»", "beschädigt", "Sicherung", "neue Mappe")
            assert ("Bilder liegen noch im Ordner" in satz) is bilder, satz
    assert datei.read_text(encoding="utf-8") == inhalt, "nichts wird überschrieben"
    assert sorted((p, p.stat().st_mtime_ns) for p in mappe.rglob("*")) == vorher
    if inhalt.startswith("{"):
        assert "JSONDecodeError" in capsys.readouterr().err, "die Einzelheiten stehen im Protokoll"


def test_projektdatei_die_man_nicht_lesen_darf(server_modul, mappe, monkeypatch):
    echt = type(mappe).read_text

    def gesperrt(pfad, *a, **k):
        if pfad.name == projekt.PROJEKTDATEI:
            raise PermissionError(errno.EACCES, "Permission denied", str(pfad))
        return echt(pfad, *a, **k)
    monkeypatch.setattr(type(mappe), "read_text", gesperrt)
    with _Flaeche(server_modul, mappe) as adresse:
        satz = _sauber(_oeffne(adresse, mappe)[1]["fehler"], "nicht lesen", "Prüfe")
    assert "beschädigt" not in satz, "von einer Sperre auf einen Schaden zu schliessen wäre falsch"


# ----------------------------------------------------------------- 3: die IFC mit kaputtem Kopf

IFC = b"ISO-10303-21;\nHEADER;\nENDSEC;\nDATA;\nENDSEC;\nEND-ISO-10303-21;\n"


def _stellvertreter(tmp_path, name, rumpf) -> str:
    datei = tmp_path / name
    datei.write_text("#!/bin/sh\n" + rumpf + "\n", encoding="utf-8")
    datei.chmod(0o755)
    return str(datei)


@pytest.mark.parametrize("rumpf, wort", [
    ("echo 'Traceback (most recent call last):' >&2; echo \"  File $0, line 3\" >&2;"
     " echo 'KeyError: 404872384' >&2; exit 1", "beschädigt"),
    ("echo '{\"error\": \"Error: Unable to parse IFC SPF header\"}';"
     " echo 'KeyError: 404872384' >&2; exit 1", "beschädigt"),
    ("echo '{\"error\": \"keine Geometrie im IFC\"}'; exit 1", "kein Bauteil"),
], ids=["Traceback", "Kopf", "leer"])
def test_kaputte_ifc_in_der_knotenansicht(server_modul, mappe, tmp_path, monkeypatch, caplog,
                                          rumpf, wort):
    monkeypatch.setenv("AIIMAGING_IFC_PYTHON", _stellvertreter(tmp_path, "ifcpython", rumpf))
    with _Flaeche(server_modul, mappe) as adresse:
        laden = _lade_daneben(adresse, IFC, "Neubau.ifc")
    assert laden["stand"] == "fehler"
    _sauber(laden["satz"], "IFC", wort, "im CAD neu ausgeben")
    assert "IFC→glb fehlgeschlagen" in caplog.text
    assert not (mappe.parent / "Neubau").exists()


@pytest.mark.parametrize("zeile, wort", [
    ("OSError: [Errno 28] No space left on device", "Speicherplatz ist voll"),
    ("PermissionError: [Errno 13] Permission denied: '/x/y.glb'", "keine Rechte"),
    ("ModuleNotFoundError: No module named 'ifcopenshell'", "visbox --selbsttest"),
    ("KeyError: 'Tuer'", "gescheitert"),
], ids=["voll", "Rechte", "Paket fehlt", "Fehler im Umwandler"])
@pytest.mark.parametrize("weg", ["Knoten", "Anlegen"])
def test_eine_heile_ifc_heisst_nie_beschaedigt(server_modul, mappe, tmp_path, monkeypatch,
                                               zeile, wort, weg):
    """Gegenlesung F1: Dem Umwandler fehlt der Platz oder ein Paket. Wer dann «beschädigt» liest,
    sucht den Fehler im CAD."""
    monkeypatch.setenv("AIIMAGING_IFC_PYTHON", _stellvertreter(
        tmp_path, "ifcpython", f'echo "{zeile}" >&2; exit 1'))
    with _Flaeche(server_modul, mappe) as adresse:
        if weg == "Knoten":
            satz = _lade_daneben(adresse, IFC, "Neubau.ifc")["satz"]
        else:
            (tmp_path / "Neubau.ifc").write_bytes(IFC)
            anfrage = urllib.request.Request(
                adresse.rstrip("/") + "/api/anlegen", json.dumps(
                    {"ordner": str(tmp_path / "Neu"), "modell": str(tmp_path / "Neubau.ifc")}
                ).encode(), {"Content-Type": "application/json"})
            with pytest.raises(urllib.error.HTTPError) as fehler:
                urllib.request.urlopen(anfrage, timeout=30)
            satz = json.load(fehler.value)["fehler"]
    _sauber(satz.replace("./install-linux.sh", ""), wort, "Nächster Schritt")
    assert "beschädigt" not in satz
    if wort != "gescheitert":
        assert "im CAD" not in satz, "an der Datei liegt es nicht"


# --------------------------------------------------------------------- 4 und 6: beim Rechnen

@pytest.fixture
def werk(monkeypatch):
    w = _Werk({})
    for art, schritt in w.tabelle().items():
        monkeypatch.setitem(kette.AUSFUEHRER, art, schritt)
    monkeypatch.setattr(kette, "render_ausfuehrer", lambda **_k: w.render)
    return w


def _grund_des_laufs(tab) -> str:
    """Der Satz zum gescheiterten Lauf **dieser** Mappe; der Laufstand gilt im ganzen Prozess."""
    tab.warte_auf("""/fehlgeschlagen/.test(document.getElementById('laufzeichen').textContent)
        && !/^In der anderen/.test(document.getElementById('laufsatz').textContent)""", frist=60)
    return tab.werte("document.getElementById('laufsatz').textContent")


@pytest.mark.parametrize("nummer, woerter", [
    (errno.ENOSPC, ("kein Platz mehr", "Schaffe Platz")),
    (errno.EACCES, ("lässt sich nichts schreiben", "Prüfe")),
    (errno.EIO, ("liess sich nicht lesen oder schreiben", "Prüfe")),
], ids=["voll", "nur lesbar", "sonst"])
@pytest.mark.parametrize("wo", ["Mappe", "Knoten"])
def test_platte_beim_rechnen(browser, server_modul, mappe, werk, monkeypatch, capsys,
                             nummer, woerter, wo):
    """Die Platte streikt beim Schreiben der Mappe oder mitten in einem Schritt der Kette."""
    with _Flaeche(server_modul, mappe) as adresse, _Offen(browser, adresse) as tab:
        if wo == "Mappe":
            _platte(monkeypatch, nummer, mappe)
        else:
            def voll(**_k):
                raise OSError(nummer, "x", str(mappe / "laeufe" / "tiefe.exr"))
            monkeypatch.setitem(kette.AUSFUEHRER, "geometrie", voll)
        tab.klicke("#rechnen")
        satz = _grund_des_laufs(tab)
    _sauber(satz, *woerter)
    assert "[Errno" in capsys.readouterr().err, "die Einzelheiten stehen im Protokoll"


# ----------------------------------------------------------------------- 5: beim Übernehmen

@pytest.mark.parametrize("fenster", FENSTER, ids=lambda f: f"{f[0]}x{f[1]}")
@pytest.mark.parametrize("nummer, wort", [(errno.ENOSPC, "kein Platz mehr"),
                                          (errno.EACCES, "lässt sich nichts schreiben")])
def test_platte_beim_uebernehmen_gibt_eine_antwort(browser, server_modul, mappe, monkeypatch,
                                                   nummer, wort, fenster):
    vorher = (mappe / projekt.PROJEKTDATEI).read_bytes()
    with _Flaeche(server_modul, mappe) as adresse, _Offen(browser, adresse, *fenster) as tab:
        with monkeypatch.context() as m:
            _platte(m, nummer, mappe)
            _tippe(tab, "prompt", "Morgenlicht im Nebel")
            _sauber(_uebernimm(tab), "nicht gespeichert", wort)
            assert tab.werte("document.querySelector('[data-name=\"prompt\"]').value") \
                == "Morgenlicht im Nebel", "die Eingabe bleibt stehen"
        assert (mappe / projekt.PROJEKTDATEI).read_bytes() == vorher
        # Ist wieder Platz, geht derselbe Knopf.
        assert "übernommen" in _uebernimm(tab)
    assert _gespeichert(mappe)["einstellungen"]["prompt"] == "Morgenlicht im Nebel"


def test_auch_benennen_und_zeichnen_bekommen_eine_antwort(server_modul, mappe, monkeypatch):
    projekt.vermerke_skizze(p := _gespeichert(mappe), skizze="s.png")
    (mappe / "s.png").write_bytes(b"x")
    projekt.speichere(p, mappe)

    def sende(adresse, weg, rumpf):
        anfrage = urllib.request.Request(adresse.rstrip("/") + weg, json.dumps(rumpf).encode(),
                                         {"Content-Type": "application/json"})
        with pytest.raises(urllib.error.HTTPError) as f:
            urllib.request.urlopen(anfrage, timeout=30)
        return json.load(f.value)["fehler"]

    punkt = ("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9Q"
             "DwADhgGAWjR9awAAAABJRU5ErkJggg==")
    with _Flaeche(server_modul, mappe) as adresse:
        _platte(monkeypatch, errno.ENOSPC, mappe)
        _sauber(sende(adresse, "/api/benennen", {"ordner": str(mappe), "skizze": "s.png",
                                                 "titel": "Hof"}), "Name", "kein Platz mehr")
        _sauber(sende(adresse, "/api/skizze", {"ordner": str(mappe), "png_base64": punkt}),
                "Zeichnung", "kein Platz mehr")


# --------------------------------------------------------------- 7: Blender ohne Grafik

@pytest.mark.parametrize("rumpf, wort", [
    ("echo 'libEGL.so.1: cannot open shared object file' >&2;"
     " echo \"$0: DeprecationWarning\" >&2; kill -ABRT $$", "Grafiktreiber"),
    ("echo \"$0: Segmentation fault\" >&2; exit 11", "abgebrochen"),
], ids=["libEGL", "Absturz"])
def test_blender_scheitert(browser, server_modul, mappe, tmp_path, monkeypatch, capsys, rumpf, wort):
    monkeypatch.setenv("AIIMAGING_BLENDER", _stellvertreter(tmp_path, "blender", rumpf))
    with _Flaeche(server_modul, mappe) as adresse, _Offen(browser, adresse) as tab:
        tab.klicke("#rechnen")
        satz = _grund_des_laufs(tab)
    _sauber(satz, "Blender", wort, "visbox --selbsttest")
    assert "Blender endete mit Code" in capsys.readouterr().err


def test_blender_auf_voller_platte_heisst_nicht_rechne_noch_einmal(
        browser, server_modul, mappe, tmp_path, monkeypatch):
    monkeypatch.setenv("AIIMAGING_BLENDER", _stellvertreter(
        tmp_path, "blender", "echo 'OSError: [Errno 28] No space left on device' >&2; exit 1"))
    with _Flaeche(server_modul, mappe) as adresse, _Offen(browser, adresse) as tab:
        tab.klicke("#rechnen")
        satz = _grund_des_laufs(tab)
    _sauber(satz, "kein Platz mehr", "Schaffe Platz")


def test_was_niemand_kennt_wird_nicht_verschluckt(server_modul):
    """Ein unvorhergesehener Fehler bleibt lesbar; ein leerer Satz hülfe niemandem."""
    for text in ("render: RuntimeError: CUDA out of memory", "In dieser Mappe läuft schon eine Rechnung",
                 "ConnectionRefusedError: [Errno 111] Connection refused", None, ""):
        assert server_modul.klartext(text) == text


def test_eine_brauchbare_diagnose_bleibt_im_satz(server_modul):
    text = "multipass: SeamError: Blender endete mit Code 1:\nKamera ausserhalb der Szene\nBlender 5.2"
    assert server_modul.klartext(text) == "Blender konnte nicht rechnen: Kamera ausserhalb der Szene."


# ------------------------------------------------- weitere Stellen, an denen Programmtext stand

def test_der_satz_unter_dem_grundriss(browser, server_modul, tmp_path):
    for name, szene, wort in (("a", SZENE_Y_OBEN, "Gelände"), ("b", WUERFEL, "kein Gelände")):
        ort = tmp_path / name
        ort.mkdir()
        with _Flaeche(server_modul, _mappe(ort, szene, up_axis="Y")) as adresse, \
                _Offen(browser, adresse) as tab:
            _sauber(tab.werte("document.getElementById('risssatz').textContent"), wort)
            _standpunkt(tab, 0.2, 0.9)
            satz = tab.werte("document.getElementById('risssatz').textContent")
            _sauber(satz, "Abstand", "Standort und Blickziel in der Mappe", wort)


@pytest.mark.parametrize("befund, wort", [
    ({"n_knoten": 0}, "keinen Körper"),
    ({"n_knoten": 2, "n_gelaende": 2, "bbox_bauwerk": None}, "nur Gelände"),
    ({"n_knoten": 2, "n_gelaende": 1, "bbox_bauwerk": [1], "entschieden_durch": "name",
      "groesster_bauwerksknoten": {"name": "Umgebung", "breite_m": 131.4}}, "«Umgebung» ist 131 m"),
])
def test_jede_lage_des_grundrisses_hat_ihren_satz(server_modul, befund, wort):
    _sauber(server_modul._satz_zum_grundriss(befund), wort)


@pytest.mark.parametrize("feld, wert", [("seed", "elf"), ("denoise", "halb"), ("schritte", [1])])
def test_ein_wort_statt_einer_zahl_bekommt_eine_antwort(server_modul, mappe, feld, wert):
    vorher = (mappe / projekt.PROJEKTDATEI).read_bytes()
    with _Flaeche(server_modul, mappe) as adresse:
        code, daten = _post(adresse, {"ordner": str(mappe), "einstellungen": {feld: wert},
                                      "gesehen": {}})
    assert code == 400
    _sauber(daten["fehler"], f"«{feld}» (", "gehört eine Zahl hin", "Gespeichert ist nichts")
    assert (mappe / projekt.PROJEKTDATEI).read_bytes() == vorher


def test_der_fehlende_prompt_ohne_python_wert(server_modul, tmp_path):
    mappe = _mappe(tmp_path, SZENE_Y_OBEN, up_axis="Y")
    p = _gespeichert(mappe)
    p["einstellungen"].pop("prompt")
    projekt.speichere(p, mappe)
    _sauber(server_modul.sicht(mappe)["knotenbaum_fehler"], "prompt fehlt", "Beschreibe")


def test_der_exportweg_aus_rhino_sagt_was_zu_waehlen_ist():
    _sauber(einlass.EXPORTWEG_RHINO, "Wähle vor dem Rechnen unter «Modell»", "«Z oben»", "«Y oben»")


# --------------------------------------------------- Runde 2: das Protokoll und fremde Programme

def test_ein_protokoll_das_nicht_schreiben_kann_reisst_nichts_mit(server_modul, mappe, monkeypatch):
    """Geht die Ausgabe des Dienstes in eine Datei auf derselben vollen Platte, scheitert auch sie."""
    class _VollePlatte:
        def write(self, _text):
            raise OSError(errno.ENOSPC, "No space left on device")

        def flush(self):
            raise OSError(errno.ENOSPC, "No space left on device")

    with _Flaeche(server_modul, mappe) as adresse:
        _platte(monkeypatch, errno.ENOSPC, mappe)
        monkeypatch.setattr(server_modul, "_zuletzt_protokolliert", None)
        with monkeypatch.context() as m:
            m.setattr(server_modul.sys, "stderr", _VollePlatte())
            code, daten = _post(adresse, {"ordner": str(mappe), "einstellungen": {"seed": 3},
                                          "gesehen": {}})
    assert code == 500
    _sauber(daten["fehler"], "nicht gespeichert", "kein Platz mehr")


@pytest.mark.parametrize("ausfuehrbar", [None, False], ids=["fehlt", "nicht ausführbar"])
def test_ein_blender_das_nicht_startet_ist_keine_datei_der_mappe(
        browser, server_modul, mappe, tmp_path, monkeypatch, capsys, ausfuehrbar):
    blender = tmp_path / "blender"
    if ausfuehrbar is False:
        blender.write_text("#!/bin/sh\n", encoding="utf-8")
        blender.chmod(0o644)
    monkeypatch.setenv("AIIMAGING_BLENDER", str(blender))
    with _Flaeche(server_modul, mappe) as adresse, _Offen(browser, adresse) as tab:
        tab.klicke("#rechnen")
        satz = _grund_des_laufs(tab)
    _sauber(satz, "Blender", "visbox --selbsttest")
    assert "Mappe" not in satz, satz
    assert "[Errno" in capsys.readouterr().err


def test_nur_was_in_der_mappe_liegt_heisst_datei_der_mappe(server_modul, mappe):
    def satz(pfad, nummer=errno.ENOENT):
        return server_modul.klartext(f"render: FileNotFoundError: [Errno {nummer}] x: '{pfad}'", mappe)
    assert "Datei der Mappe" in satz(mappe / "laeufe" / "tiefe.exr")
    for nummer in (errno.ENOENT, errno.EACCES):
        fremd = _sauber(satz(mappe.parent / "haus.glb", nummer), "«haus.glb» ausserhalb der Mappe")
        assert "Datei der Mappe" not in fremd and "Ordner der Mappe" not in fremd
    assert "kein Platz mehr" in satz("/tmp/x", errno.ENOSPC), "voll ist voll, gleich wo"
