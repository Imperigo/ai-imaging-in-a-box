"""A1597 «Seite kennt den Boden»: Die Augenhöhe am Grundriss zählt ab dem Gelände am gewählten Punkt.

Bisher rechnete die Seite Unterkante des Hauses plus Augenhöhe. Mit einem Untergeschoss oder am Hang
stand die Kamera damit im Boden. Gefahren wird die echte Seite in Chromium gegen den echten
``server.py``; am Ende geht ein so gesetzter Standpunkt durch das echte Blender, wo es eines gibt.
Alle Szenen sind erfunden und entstehen hier.
"""
from __future__ import annotations

import json
import time
import urllib.error
import urllib.parse
import urllib.request

import pytest

from aiimaging import arbeitsgang, gelaende, glbbox, kameras, projekt, seams
from test_a0851_klick_zum_bild import _Flaeche, _Offen, server_modul  # noqa: F401
from test_a1197_z_oben import _z_oben, _schreibe
from test_a1291_varianten import browser  # noqa: F401
from test_a1596_augenhoehe import _flaechen_glb, _mit_blender, _quader, _ring

#: Ein Haus mit Untergeschoss: Die Unterkante liegt 6 m unter dem Boden vor dem Haus.
HAUS = ((-6.0, -5.0, -6.0), (6.0, 5.0, 8.0))
NEIGUNG = 0.2
FENSTER = [(1440, 900), (1024, 768), (390, 844)]            # Rechner, iPad, Handy


def _hang() -> list:
    return [[(x, y, y * NEIGUNG) for x, y in ((-60, -60), (60, -60), (60, 60), (-60, 60))]]


SZENEN = {"hang": {"Wand": _quader(*HAUS), "gelaende": _hang()},
          "loch": {"Wand": _quader(*HAUS), "gelaende": _ring(12, 60, 1.5)},
          "ohne": {"Wand": _quader(*HAUS)},
          "zimmer": {"Wand": [f for lo, hi in (((-6, -5, -6), (-5.7, 5, 8)), ((5.7, -5, -6), (6, 5, 8)))
                              for f in _quader(lo, hi)], "Decke": _quader((-6, -5, -2.3), (6, 5, -2)), "gelaende": _hang()}}


@pytest.fixture
def mappe(tmp_path):
    def baue(szene, **einstellungen):
        glb = _flaechen_glb(tmp_path / "haus.glb", SZENEN.get(szene, szene))
        arbeitsgang.lege_an(tmp_path / "Haus A", glb, einstellungen={
            "prompt": "Abendlicht", "seed": 7, "up_axis": "Y", **einstellungen})
        return tmp_path / "Haus A"
    return baue


def _steht(ordner) -> dict:
    return projekt.oeffne(ordner)["projekt"]["einstellungen"]


def _setze(tab, **felder) -> None:
    """Werte in die Felder, mit demselben Ereignis wie beim Tippen."""
    for kennung, wert in felder.items():
        tab.werte(f"(() => {{ const e = document.getElementById('{kennung}'); e.value = '{wert}';"
                  " e.dispatchEvent(new Event('input', {bubbles: true})); })()")


def _punkt(tab, x, y, hoehe="1.7") -> str:
    _setze(tab, standortX=x, standortY=y, zielX=0, zielY=0, augenhoeheRiss=hoehe)
    return _boden(tab)


def _text(tab, kennung) -> str:
    return tab.werte(f"document.getElementById('{kennung}').innerText").replace("\u00a0", " ")


def _boden(tab) -> str:
    tab.warte_auf("!['', 'Der Boden wird gemessen …'].includes("
                  "document.querySelector('#rissboden > span').textContent)")
    return tab.werte("document.querySelector('#rissboden > span').textContent").replace("\u00a0", " ")


def _druecke(tab, kennung) -> str:
    tab.werte(f"document.getElementById('{kennung}').scrollIntoView({{block: 'center'}})")
    tab.klicke(f"#{kennung}")
    tab.warte_auf("!['', 'Übernimmt …'].includes(document.getElementById('rissstatus').textContent)")
    return _text(tab, "rissstatus")


def _frage(adresse, ordner, **werte):
    weg = adresse + "api/boden?" + urllib.parse.urlencode({"ordner": str(ordner), **werte})
    try:
        with urllib.request.urlopen(weg, timeout=30) as a:
            return a.status, json.load(a)
    except urllib.error.HTTPError as f:
        return f.code, json.load(f)


# ───────────────────────────────────────────────────────────── Satz 1 und 2, an jedem Gerät

@pytest.mark.parametrize("fenster", FENSTER, ids=lambda f: f"{f[0]}x{f[1]}")
@pytest.mark.parametrize("szene, ort, boden, wort", [
    ("hang", (0, -30), -6.0, "Gezählt ab dem Gelände an diesem Punkt, Höhe -6,00 m."),
    ("hang", (20, 25), 5.0, "Gezählt ab dem Gelände an diesem Punkt, Höhe 5,00 m."),
    ("loch", (0, -9), 1.5, "Dieser Punkt liegt neben dem Gelände."),
    ("ohne", (0, -30), -6.0, "Im Modell ist kein Gelände zu erkennen. Gezählt ab der Unterkante des Hauses"),
])
def test_das_auge_steht_um_die_eingetragene_hoehe_ueber_dem_boden(
        browser, server_modul, mappe, szene, ort, boden, wort, fenster):
    ordner = mappe(szene)
    with _Flaeche(server_modul, ordner) as adresse, _Offen(browser, adresse, *fenster) as tab:
        satz = _punkt(tab, *ort)
        assert wort in satz, satz
        komma = f"{boden + 1.7:.2f}".replace(".", ",")
        assert f"auf der Höhe {komma} m." in satz, satz
        assert ("1,70 m über dem Boden" in satz) == (szene != "ohne"), satz
        assert _druecke(tab, "rissuebernehmen").startswith("Standpunkt übernommen")
        ueberstand = tab.werte("(() => { const r = document.getElementById('rissboden').getBoundingClientRect(),"
                               " s = document.getElementById('standpunkt').getBoundingClientRect();"
                               " return r.right - s.right; })()")
        assert ueberstand <= 0, "der Satz passt in den Abschnitt"
    assert _steht(ordner)["auge"] == pytest.approx([*ort, boden + 1.7], abs=0.001)


def test_der_satz_folgt_dem_feld_und_dem_punkt(browser, server_modul, mappe):
    with _Flaeche(server_modul, mappe("hang")) as adresse, _Offen(browser, adresse) as tab:
        assert "auf der Höhe -4,30 m" in _punkt(tab, 0, -30)
        assert "2,50 m über dem Boden, auf der Höhe -3,50 m" in _punkt(tab, 0, -30, "2.5")
        assert "Höhe -4,00 m" in _punkt(tab, 0, -20)
        tab.werte("document.getElementById('risszurueck').scrollIntoView({block: 'center'})")
        tab.klicke("#risszurueck")
        assert tab.werte("document.getElementById('rissboden').hidden")


def test_neben_dem_gelaende_bietet_die_seite_den_naechsten_punkt_an(browser, server_modul, mappe):
    ordner = mappe("hang")
    with _Flaeche(server_modul, ordner) as adresse, _Offen(browser, adresse) as tab:
        assert _punkt(tab, 0, -80).startswith("Dieser Punkt liegt neben dem Gelände.")
        assert not tab.werte("document.getElementById('rissnaechster').hidden")
        tab.werte("document.getElementById('rissnaechster').scrollIntoView({block: 'center'})")
        tab.klicke("#rissnaechster")
        assert _boden(tab).startswith("Gezählt ab dem Gelände an diesem Punkt")
        assert tab.werte("document.getElementById('rissnaechster').hidden")
        assert _druecke(tab, "rissuebernehmen").startswith("Standpunkt übernommen")
    x, y, z = _steht(ordner)["auge"]
    assert abs(x) < 1 and -60 < y < -58 and z == pytest.approx(y * NEIGUNG + 1.7, abs=0.001)


def test_ohne_antwort_zum_boden_wird_nichts_gespeichert(browser, server_modul, mappe, monkeypatch):
    ordner = mappe("hang")
    monkeypatch.setattr(server_modul, "boden_am_punkt", lambda *_a, **_k: (_ for _ in ()).throw(OSError("weg")))
    with _Flaeche(server_modul, ordner) as adresse, _Offen(browser, adresse) as tab:
        _setze(tab, standortX=0, standortY=-30, zielX=0, zielY=0)
        assert "liess sich nicht messen" in _boden(tab)
        assert _druecke(tab, "rissuebernehmen").startswith("Nicht übernommen: Der Boden")
    assert "auge" not in _steht(ordner)


# ───────────────────────────────────────────────────────────── Satz 3: gespeicherte Standpunkte

ALT = {"auge": [0.0, 25.0, -4.3], "blick_auf": [0.0, 0.0, 1.0]}        # Unterkante + 1,7: 9,3 m im Boden


@pytest.mark.parametrize("fenster", FENSTER, ids=lambda f: f"{f[0]}x{f[1]}")
def test_ein_alter_standpunkt_unter_dem_gelaende_kommt_erst_auf_druck_auf_den_boden(
        browser, server_modul, mappe, fenster):
    ordner = mappe("hang", **ALT)
    with _Flaeche(server_modul, ordner) as adresse, _Offen(browser, adresse, *fenster) as tab:
        tab.warte_auf("!document.getElementById('rissgespeichert').hidden")
        assert "liegt 9,3 m unter dem Gelände" in _text(tab, "rissgespeichert")
        assert _steht(ordner)["auge"] == ALT["auge"], "bis zum Druck bleibt er, wie er ist"
        _setze(tab, augenhoeheRiss="1.7")
        assert _druecke(tab, "rissaufboden") == "Der Standpunkt steht jetzt 1,70 m über dem Boden."
        assert tab.werte("document.getElementById('rissgespeichert').hidden")
    assert _steht(ordner)["auge"] == pytest.approx([0, 25, 6.7]) and _steht(ordner)["blick_auf"] == ALT["blick_auf"]


@pytest.mark.parametrize("auge", [[0.0, 25.0, 6.7], [0.0, 25.0, 40.0], [0.0, 0.0, -4.0]],
                         ids=["Augenhöhe", "hoch oben", "Zimmer im Untergeschoss"])
def test_ein_richtiger_alter_standpunkt_bleibt_ohne_meldung(browser, server_modul, mappe, auge):
    ordner = mappe("zimmer", auge=auge, blick_auf=[0.0, 0.0, 1.0])
    with _Flaeche(server_modul, ordner) as adresse:
        assert _frage(adresse, ordner, x=auge[0], y=auge[1], z=auge[2], hoehe=1.7)[1]["unter"] is None
        with _Offen(browser, adresse) as tab:
            _punkt(tab, 0, -30)
            assert tab.werte("document.getElementById('rissgespeichert').hidden")
    assert _steht(ordner)["auge"] == auge


@pytest.mark.parametrize("lage, handgriff", [
    ("im Boden", "Wähle im Abschnitt «Standpunkt» den Knopf «Auf den Boden stellen»."),
    ("unlesbar", "Trage als Augenhöhe mindestens 12,7 m ein, dann stehst du 1,7 m über dem Boden."),
    ("schon verstellt", "Setze im Abschnitt «Standpunkt» Standort und Blickziel neu."),
    ("Modell weg", "Setze im Abschnitt «Standpunkt» Standort und Blickziel neu.")])
def test_die_absage_beim_rechnen_nennt_nur_was_die_seite_auch_bietet(
        browser, server_modul, mappe, monkeypatch, lage, handgriff):
    ordner = mappe("hang", **ALT | ({"auge": [0.0, 25.0, 6.7]} if lage == "schon verstellt" else {}))
    if lage == "unlesbar":
        monkeypatch.setattr(gelaende, "DREIECKE_HOECHSTENS", 1)
    if lage == "Modell weg":
        (ordner.parent / "haus.glb").rename(ordner.parent / "fort.glb")
        for glb in ordner.rglob("*.glb"):
            glb.rename(glb.with_suffix(".fort"))
    satz = kameras.satz_unter_gelaende(-4.3, 5.0, -6.0)
    gezeigt = server_modul.klartext(f"multipass: SeamError: Blender endete mit Code 1:\n{satz}\n", ordner)
    assert gezeigt == "Die Kamera stünde 9,3 m unter dem Gelände. " + handgriff
    if lage != "Modell weg":
        with _Flaeche(server_modul, ordner) as adresse, _Offen(browser, adresse) as tab:
            _punkt(tab, 0, -30)
            assert tab.werte("document.getElementById('rissgespeichert').hidden") == ("Knopf" not in handgriff)


# ───────────────────────────────────────────────────────────── während der Boden gemessen wird

@pytest.fixture
def langsam(server_modul, monkeypatch):
    """Der Boden an der ersten Stelle braucht lange, wie bei einem grossen Gelände. Und kein Lauf startet."""
    echt, gerechnet = server_modul.boden_am_punkt, []

    def boden(glb, achse, x, y, **k):
        if (x, y) in ((0, -55), (0, 25)):
            time.sleep(1.5)
        return echt(glb, achse, x, y, **k)
    monkeypatch.setattr(server_modul, "boden_am_punkt", boden)

    def rechne(_selbst, wunsch):
        gerechnet.append(_steht(wunsch["ordner"]).get("auge"))
        return {"fehler": "Hier rechnet nichts."}, 200
    monkeypatch.setattr(server_modul.Flaeche, "_starte_modelllauf", rechne)
    return gerechnet


def _klick(tab, *kennungen) -> None:
    for kennung in kennungen:
        tab.werte(f"document.getElementById('{kennung}').click()")


def _ruhig(tab) -> None:
    """Länger als zwei langsame Messungen: Was danach steht, bleibt."""
    time.sleep(3.5)
    tab.warte_auf("document.getElementById('rissstatus').textContent !== 'Übernimmt …'")


def test_die_letzte_uebernahme_gilt_auch_wenn_die_erste_laenger_misst(browser, server_modul, mappe, langsam):
    ordner = mappe("hang")
    with _Flaeche(server_modul, ordner) as adresse, _Offen(browser, adresse) as tab:
        _setze(tab, standortX=0, standortY=-55, zielX=0, zielY=0, augenhoeheRiss="1.7")
        _klick(tab, "rissuebernehmen")
        _setze(tab, standortY=-30)
        _klick(tab, "rissuebernehmen")
        _ruhig(tab)
        assert _text(tab, "rissstatus").startswith("Standpunkt übernommen")
        assert _steht(ordner)["auge"] == pytest.approx([0, -30, -4.3])


def test_die_letzte_uebernahme_gilt_auch_wenn_das_speichern_der_ersten_haengt(browser, server_modul, mappe):
    ordner = mappe("hang")
    with _Flaeche(server_modul, ordner) as adresse, _Offen(browser, adresse) as tab:
        _setze(tab, standortX=0, standortY=-55, zielX=0, zielY=0, augenhoeheRiss="1.7")
        tab.werte("(() => { const echt = fetch; let n = 0; fetch = async (u, o) => {"
                  " if (u === '/api/einstellungen' && ++n === 1) await new Promise((r) => setTimeout(r, 1500));"
                  " return echt(u, o); }; })()")
        _klick(tab, "rissuebernehmen")
        time.sleep(0.7)
        _setze(tab, standortY=-30)
        _klick(tab, "rissuebernehmen")
        _ruhig(tab)
        assert _text(tab, "rissstatus").startswith("Standpunkt übernommen")
    assert _steht(ordner)["auge"] == pytest.approx([0, -30, -4.3])


def test_hat_sich_die_mappe_anderswo_geaendert_fragt_die_seite_auch_beim_zweiten_druck(
        browser, server_modul, mappe, langsam):
    ordner, fremd = mappe("hang"), {"auge": [3.0, -20.0, -2.3], "blick_auf": [0.0, 0.0, 1.0]}
    with _Flaeche(server_modul, ordner) as adresse, _Offen(browser, adresse) as tab:
        _setze(tab, standortX=0, standortY=-55, zielX=0, zielY=0, augenhoeheRiss="1.7")
        urllib.request.urlopen(urllib.request.Request(
            adresse + "api/einstellungen", json.dumps({"ordner": str(ordner), "einstellungen": fremd}).encode(),
            {"Content-Type": "application/json"}), timeout=30).close()
        assert _steht(ordner)["auge"] == fremd["auge"]
        tab.werte("(() => { const echt = fetch; let n = 0; fetch = async (u, o) => { const a = await echt(u, o);"
                  " if (u === '/api/einstellungen' && ++n === 1) await new Promise((r) => setTimeout(r, 800));"
                  " return a; }; })()")
        _klick(tab, "rissuebernehmen")
        time.sleep(1.9)                                    # die erste wartet jetzt auf die Antwort zum Speichern
        _setze(tab, standortY=-30)
        _klick(tab, "rissuebernehmen")
        _ruhig(tab)
        assert "drücke noch einmal «Standpunkt übernehmen»" in _text(tab, "rissstatus")
        assert _steht(ordner)["auge"] == fremd["auge"]
        assert _druecke(tab, "rissuebernehmen").startswith("Standpunkt übernommen")
    assert _steht(ordner)["auge"] == pytest.approx([0, -30, -4.3])


def test_wer_die_mappe_vorher_verlaesst_erfaehrt_es(browser, server_modul, mappe, langsam, tmp_path):
    ordner = mappe("hang")
    arbeitsgang.lege_an(tmp_path / "Haus B", _flaechen_glb(tmp_path / "b.glb", SZENEN["hang"]))
    with _Flaeche(server_modul, ordner) as adresse, _Offen(browser, adresse) as tab:
        _setze(tab, standortX=0, standortY=-55, zielX=0, zielY=0, augenhoeheRiss="1.7", ordner=tmp_path / "Haus B")
        _klick(tab, "rissuebernehmen", "laden")
        _ruhig(tab)
        assert "in der Mappe «Haus A» ist nicht übernommen" in _text(tab, "stand")
    assert "auge" not in _steht(ordner) and "auge" not in _steht(tmp_path / "Haus B")


def test_rechnen_wartet_auf_den_standpunkt(browser, server_modul, mappe, langsam):
    ordner = mappe("hang", auge=[0.0, -20.0, -2.3], blick_auf=[0.0, 0.0, 1.0])
    with _Flaeche(server_modul, ordner) as adresse, _Offen(browser, adresse) as tab:
        _setze(tab, standortX=0, standortY=-55, zielX=0, zielY=0, augenhoeheRiss="1.7")
        _klick(tab, "rissuebernehmen", "rechnen", "rechnen")
        assert "Wartet" in _text(tab, "stand")
        tab.warte_auf("document.getElementById('stand').textContent === 'Hier rechnet nichts.'")
    assert langsam == [pytest.approx([0, -55, -9.3])], "einmal, vom neuen Standpunkt"


def test_ohne_uebernommenen_standpunkt_rechnet_auch_nichts(browser, server_modul, mappe, langsam, monkeypatch):
    def weg(*_a, **_k):
        time.sleep(0.5)
        raise OSError("weg")
    monkeypatch.setattr(server_modul, "boden_am_punkt", weg)
    ordner = mappe("hang")
    with _Flaeche(server_modul, ordner) as adresse, _Offen(browser, adresse) as tab:
        _setze(tab, standortX=0, standortY=-55, zielX=0, zielY=0)
        _klick(tab, "rissuebernehmen", "rechnen")
        _ruhig(tab)
        tab.warte_auf("document.getElementById('stand').textContent.startsWith('Nicht gerechnet. Der Boden')")
    assert langsam == [] and "auge" not in _steht(ordner)


def test_auch_der_knopf_auf_den_boden_haelt_die_reihe_ein(browser, server_modul, mappe, langsam):
    ordner = mappe("hang", **ALT)
    with _Flaeche(server_modul, ordner) as adresse, _Offen(browser, adresse) as tab:
        tab.warte_auf("!document.getElementById('rissgespeichert').hidden")
        _setze(tab, augenhoeheRiss="1.7")
        _klick(tab, "rissaufboden", "rechnen")
        tab.warte_auf("document.getElementById('stand').textContent === 'Hier rechnet nichts.'")
        assert langsam == [pytest.approx([0, 25, 6.7])]
    assert _steht(ordner)["blick_auf"] == ALT["blick_auf"]


def test_ein_neuer_standpunkt_schlaegt_den_knopf_auf_den_boden(browser, server_modul, mappe, langsam):
    ordner = mappe("hang", **ALT)
    with _Flaeche(server_modul, ordner) as adresse, _Offen(browser, adresse) as tab:
        tab.warte_auf("!document.getElementById('rissgespeichert').hidden")
        _setze(tab, standortX=0, standortY=-30, zielX=0, zielY=0, augenhoeheRiss="1.7")
        _klick(tab, "rissaufboden", "rissuebernehmen")
        assert tab.werte("document.getElementById('rissaufboden').disabled")
        _ruhig(tab)
        assert _text(tab, "rissstatus").startswith("Standpunkt übernommen")
        assert not tab.werte("document.getElementById('rissaufboden').disabled")
    assert _steht(ordner)["auge"] == pytest.approx([0, -30, -4.3])


# ───────────────────────────────────────────────────────────── die Abfrage

def test_mit_z_oben_ist_es_derselbe_boden(server_modul, tmp_path):
    szene = (("Haus", (-6, -6, -5), (6, 8, 5)), ("Terrain", (-60, 1, 9), (60, 2, 60)))
    y = _schreibe(tmp_path / "y.glb", szene)
    z = _schreibe(tmp_path / "z.glb", _z_oben(szene))
    for ort in ((0, -30), (0, 30), (80, -30)):
        a, b = (server_modul.boden_am_punkt(str(p), achse, *ort, augenhoehe=1.7) for p, achse in ((y, "Y"), (z, "Z")))
        assert a["gelaende"] == b["gelaende"] == "da" and a["darauf"] == b["darauf"] == (ort == (0, -30))
        assert a["z"] == pytest.approx(b["z"]) == pytest.approx(2.0)
        assert a["naechster"] == b["naechster"]


def test_gleichnamige_gelaendeteile_zaehlen_alle(server_modul, tmp_path):
    glb = _flaechen_glb(tmp_path / "m.glb", {"Wand": _quader(*HAUS), "gelaende": _hang(), "gelaendX": _ring(70, 90, 0)})
    roh = glb.read_bytes().replace(b'"gelaendX"', b'"gelaende"')
    glb.write_bytes(roh)
    for ort, z in (((0, -30), -6.0), ((0, -80), 0.0)):
        assert server_modul.boden_am_punkt(str(glb), "Y", *ort, augenhoehe=1.7)["z"] == pytest.approx(z)


def test_unlesbares_gelaende_heisst_auch_so(server_modul, mappe, monkeypatch):
    monkeypatch.setattr(gelaende, "DREIECKE_HOECHSTENS", 1)
    glb = projekt.loese_pfad(projekt.oeffne(ordner := mappe("loch"))["projekt"]["import"]["glb"], ordner)
    d = server_modul.boden_am_punkt(str(glb), "Y", 0, -30, augenhoehe=1.7, auge_z=-9.0)
    assert (d["gelaende"], d["z"], d["unter"]) == ("unlesbar", -6.0, None)


def test_ein_ersetztes_modell_wird_neu_gelesen(server_modul, tmp_path):
    glb = tmp_path / "m.glb"
    for szene, z in (("hang", -6.0), ("loch", 1.5)):
        _flaechen_glb(glb, SZENEN[szene])
        assert server_modul.boden_am_punkt(str(glb), "Y", 0, -30, augenhoehe=1.7)["z"] == pytest.approx(z)


def test_die_abfrage_lehnt_falsche_angaben_mit_einem_satz_ab(server_modul, mappe, tmp_path):
    ordner = mappe("hang")
    with _Flaeche(server_modul, ordner) as adresse:
        for werte in ({"x": 1, "y": 2}, {"x": "nan", "y": 0, "hoehe": 1}, {"x": "a", "y": 0, "hoehe": 1}):
            code, d = _frage(adresse, ordner, **werte)
            assert code == 400 and "in Metern" in d["fehler"]
        code, d = _frage(adresse, tmp_path / "leer", x=0, y=0, hoehe=1.7)
        assert code == 404 and str(tmp_path) not in d["fehler"]


# ───────────────────────────────────────────────────────────── durch das echte Blender

@pytest.mark.skipif(not _mit_blender(), reason="kein Blender in dieser Umgebung")
@pytest.mark.parametrize("szene, ort", [("hang", (0, -30)), ("hang", (20, 25)), ("loch", (0, -30)), ("loch", (9, -9)),
                                        ("zimmer", (0, 0))])
def test_echt_der_gesetzte_standpunkt_rechnet_und_steht_ueber_dem_boden(server_modul, tmp_path, szene, ort):
    glb = _flaechen_glb(tmp_path / "m.glb", SZENEN[szene])
    alt = glbbox.grundrissbox(glb, up_axis="Y")["bbox_bauwerk"][0][2] + 1.7
    boden = server_modul.boden_am_punkt(str(glb), "Y", *ort, augenhoehe=1.7, auge_z=alt)

    def rechne(z):
        return seams.glb_zu_multipass(glb, tmp_path / "aus", up_axis="Y", aufloesung=128, samples=1,
                                      auge=(*ort, z), blick_auf=(0, 0, 4) if ort != (0, 0) else (6, 0, z))["kamera"]
    assert rechne(boden["z"] + 1.7)["augenhoehe_ab"]["z"] == pytest.approx(boden["z"], abs=0.001)
    # Seite und Runner sind sich auch einig, welcher alte Standpunkt unter dem Gelände steht.
    if boden["unter"] is None:
        rechne(alt)
    else:
        with pytest.raises(seams.SeamError, match="unter dem Gelände"):
            rechne(alt)
