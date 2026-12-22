"""A1392 «Zwei Fenster, ein Standpunkt»: Kein Fenster ersetzt still den Standpunkt eines anderen, und
der Satz neben «Standpunkt übernehmen» stimmt mit der Mappe überein.

Befund der Gegenlesung zu A0850 (22.12.2026): Als offene Eingabe zählte nur ein gesetzter Standort.
Wer mit dem Blickziel begann, bekam nach dem Neuladen keine Rückfrage mehr. Nach einem zweiten
Übernehmen sagte die Seite, die Punkte stünden noch da, und hatte sie gelöscht. Und «Standpunkt
übernommen» blieb stehen, wenn die Mappe keinen Standpunkt mehr hatte.

Gefahren in Chromium ohne Kopf gegen den echten ``server.py``, zwei Fenster auf einer Mappe.
"""
from __future__ import annotations

import pytest

from test_a0850_standpunkt_tastatur import text, tippe, werte
from test_a0851_klick_zum_bild import _Flaeche, _Offen, server_modul  # noqa: F401 (Vorrichtung)
from test_a1197_z_oben import SZENE_Y_OBEN
from test_a1198_hochachse_vorschlag import _gespeichert, _mappe
from test_a1291_varianten import FENSTER, browser  # noqa: F401 (Vorrichtung)
from test_a1338_einstellungen import _druecke_standpunkt, _standpunkt, _tippe, _uebernimm

ZIEL = {"zielX": "5", "zielY": "-4"}
STANDORT = {"standortX": "-3,5", "standortY": "-9"}
GROESSEN = pytest.mark.parametrize("fenster", FENSTER, ids=lambda f: f"{f[0]}x{f[1]}")


@pytest.fixture
def mappe(tmp_path):
    return _mappe(tmp_path, SZENE_Y_OBEN, up_axis="Y")


def _punkt(mappe) -> dict:
    e = _gespeichert(mappe)["einstellungen"]
    return {name: e.get(name) for name in ("auge", "blick_auf")}


def _schreibe_felder(tab, **felder) -> None:
    """Hineinklicken und tippen, mit echten Tasten."""
    for kennung, wert in felder.items():
        tab.werte(f"(() => {{ const e = document.getElementById('{kennung}'); e.focus(); e.select(); }})()")
        tippe(tab, wert)
        assert werte(tab)[kennung] == wert


def _verzoegere_speichern(tab) -> None:
    """Die Antwort auf das Speichern kommt erst, wenn ``window.weiter()`` gerufen wird."""
    tab.werte("""(() => { const echt = window.fetch; window.fetch = async (...a) => {
        const r = await echt(...a);
        if (String(a[0]).includes('/api/einstellungen')) await new Promise((f) => { window.weiter = f; });
        return r; }; })()""")


# ---------------------------------------------------------------------------- Satz 1

@GROESSEN
@pytest.mark.parametrize("zuerst", [ZIEL, ZIEL | {"standortX": "-3,5"}, {"zielX": "5"}, {"standortY": "-9"}],
                         ids=["Blickziel", "Blickziel und halber Standort", "halbes Blickziel",
                              "halber Standort"])
def test_wer_mit_dem_blickziel_beginnt_wird_gefragt(browser, server_modul, mappe, fenster, zuerst):
    with _Flaeche(server_modul, mappe) as adresse, _Offen(browser, adresse, *fenster) as a, \
            _Offen(browser, adresse, *fenster) as b:
        _schreibe_felder(a, **zuerst)
        assert _standpunkt(b, 0.2, 0.8).startswith("Standpunkt übernommen")
        von_b = _punkt(mappe)
        # A speichert etwas anderes, die Seite lädt dabei neu.
        _tippe(a, "seed", "11")
        assert _uebernimm(a) == "Einstellungen übernommen."
        assert {k: werte(a)[k] for k in zuerst} == zuerst, "was getippt ist, bleibt"

        _schreibe_felder(a, **{k: v for k, v in (ZIEL | STANDORT).items() if k not in zuerst})
        satz = _druecke_standpunkt(a)

        assert _punkt(mappe) == von_b, "der Standpunkt von B wurde still ersetzt"
        assert "der Standpunkt" in satz and "noch nicht übernommen" in satz
        assert "Deine zwei Punkte stehen noch da" in satz
        assert werte(a) == ZIEL | STANDORT
        # Nach der Rückfrage ist es gewollt.
        assert _druecke_standpunkt(a).startswith("Standpunkt übernommen")
        assert _punkt(mappe)["auge"][:2] == [-3.5, -9] and _punkt(mappe)["blick_auf"][:2] == [5, -4]


def test_leere_felder_fragen_nicht(browser, server_modul, mappe):
    """Wer nichts angefangen hat und den neuen Stand geladen bekam, wird nicht aufgehalten."""
    with _Flaeche(server_modul, mappe) as adresse, _Offen(browser, adresse) as a, \
            _Offen(browser, adresse) as b:
        _standpunkt(b, 0.2, 0.8)
        _tippe(a, "seed", "11")
        _uebernimm(a)
        _schreibe_felder(a, **ZIEL, **STANDORT)
        assert _druecke_standpunkt(a).startswith("Standpunkt übernommen")


def test_uebernommene_punkte_sind_keine_offene_eingabe(browser, server_modul, mappe):
    """Nach dem Neuladen sind die überholten Punkte weg: Ein neuer Standpunkt braucht keine Rückfrage."""
    with _Flaeche(server_modul, mappe) as adresse, _Offen(browser, adresse) as a, \
            _Offen(browser, adresse) as b:
        _schreibe_felder(a, **ZIEL, **STANDORT)
        _druecke_standpunkt(a)
        _standpunkt(b, 0.2, 0.8)
        _druecke_standpunkt(b)
        _tippe(a, "seed", "11")
        _uebernimm(a)
        assert set(werte(a).values()) == {""} and text(a, "rissstatus") == ""
        _schreibe_felder(a, **ZIEL, **STANDORT)
        assert _druecke_standpunkt(a).startswith("Standpunkt übernommen")


# ---------------------------------------------------------------------------- Satz 2

@GROESSEN
def test_nach_dem_zweiten_uebernehmen_stehen_die_punkte_wirklich_da(
        browser, server_modul, mappe, fenster):
    with _Flaeche(server_modul, mappe) as adresse, _Offen(browser, adresse, *fenster) as a, \
            _Offen(browser, adresse, *fenster) as b:
        _schreibe_felder(a, **ZIEL, **STANDORT)
        assert _druecke_standpunkt(a).startswith("Standpunkt übernommen")
        von_a = _punkt(mappe)
        _standpunkt(b, 0.2, 0.8)
        assert _druecke_standpunkt(b).startswith("Standpunkt übernommen")
        von_b = _punkt(mappe)
        assert von_b != von_a

        satz = _druecke_standpunkt(a)

        assert "Deine zwei Punkte stehen noch da" in satz and _punkt(mappe) == von_b
        assert werte(a) == ZIEL | STANDORT
        assert a.werte("document.getElementById('rissuebernehmen').disabled") is False
        assert _druecke_standpunkt(a).startswith("Standpunkt übernommen")
        assert _punkt(mappe) == von_a


@pytest.mark.parametrize("anderes_fenster", [False, True], ids=["gespeichert", "Rückfrage"])
def test_zuruecksetzen_waehrend_des_speicherns(browser, server_modul, mappe, anderes_fenster):
    """Die Punkte sind weg: Kein Satz sagt, sie stünden da, und keiner verlangt den gesperrten Knopf."""
    with _Flaeche(server_modul, mappe) as adresse, _Offen(browser, adresse) as a, \
            _Offen(browser, adresse) as b:
        _schreibe_felder(a, **ZIEL, **STANDORT)
        if anderes_fenster:
            _standpunkt(b, 0.2, 0.8)
        _verzoegere_speichern(a)
        a.werte("document.getElementById('rissuebernehmen').click()")
        a.warte_auf("!!window.weiter")
        a.werte("document.getElementById('risszurueck').click(); window.weiter()")
        a.warte_auf("document.getElementById('rissstatus').textContent !== ''")
        satz = text(a, "rissstatus")
        assert "stehen noch da" not in satz + text(a, "stand") + text(a, "uebernahmestand")
        assert "drücke noch einmal" not in satz and "setze Standort und Blickziel" in satz
        assert ("Gespeichert ist" in satz) is not anderes_fenster, satz
        assert (_punkt(mappe)["auge"][:2] == [-3.5, -9]) is not anderes_fenster


def test_eine_andere_mappe_liest_nicht_uebernommen(browser, server_modul, mappe, tmp_path):
    (tmp_path / "b").mkdir()
    andere = _mappe(tmp_path / "b", SZENE_Y_OBEN, up_axis="Y")
    with _Flaeche(server_modul, mappe) as adresse, _Offen(browser, adresse) as a:
        _schreibe_felder(a, **ZIEL, **STANDORT)
        _verzoegere_speichern(a)
        a.werte("document.getElementById('rissuebernehmen').click()")
        a.warte_auf("!!window.weiter")
        a.werte(f"laden({str(andere)!r})")
        a.warte_auf(f"offenerOrdner === {str(andere)!r} && document.getElementById('zielX').value === ''")
        a.werte("window.weiter()")
        a.warte_auf("/^Einstellungen übernommen/.test(document.getElementById('stand').textContent)")
        assert a.werte("new Promise((f) => setTimeout(() => "
                       "f(document.getElementById('rissstatus').textContent), 200))") in ("", None)
        assert text(a, "rissstatus") == ""
    assert _punkt(mappe)["auge"] and not _punkt(andere)["auge"]


# ---------------------------------------------------------------------------- Satz 3

@GROESSEN
@pytest.mark.parametrize("wer", ["hier", "anderes Fenster"])
def test_ohne_standpunkt_in_der_mappe_steht_nicht_uebernommen(
        browser, server_modul, mappe, fenster, wer):
    with _Flaeche(server_modul, mappe) as adresse, _Offen(browser, adresse, *fenster) as a:
        _schreibe_felder(a, **ZIEL, **STANDORT)
        assert _druecke_standpunkt(a).startswith("Standpunkt übernommen")
        with _Offen(browser, adresse, *fenster) as b:
            tab = a if wer == "hier" else b
            _tippe(tab, "auge", "")
            _tippe(tab, "blick_auf", "")
            assert _uebernimm(tab) == "Einstellungen übernommen."
        assert _punkt(mappe) == {"auge": None, "blick_auf": None}
        if wer != "hier":
            _tippe(a, "seed", "11")
            _uebernimm(a)
        assert text(a, "rissstatus") == ""
        assert set(werte(a).values()) == {""}, "die Punkte gelten nicht mehr"


def test_uebernommen_bleibt_solange_es_stimmt(browser, server_modul, mappe):
    with _Flaeche(server_modul, mappe) as adresse, _Offen(browser, adresse) as a:
        _schreibe_felder(a, **ZIEL, **STANDORT)
        _druecke_standpunkt(a)
        _tippe(a, "seed", "11")
        _uebernimm(a)
        assert text(a, "rissstatus").startswith("Standpunkt übernommen")
        assert werte(a) == ZIEL | {"standortX": "-3,5", "standortY": "-9"}
