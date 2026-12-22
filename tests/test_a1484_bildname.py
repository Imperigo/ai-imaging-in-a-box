"""A1484: Eine Mappe geht auf, auch wenn der Name eines einzelnen Bildes beschädigt ist.

Ein Nullzeichen oder ein überlanger Name in ``projekt.json`` brach das Öffnen ab: Die Leitung riss,
ohne Satz. Gefahren gegen den echten Server; die Probe an der Seite braucht Chromium.
"""
from __future__ import annotations

import json
import time
import urllib.parse
from pathlib import Path

import pytest

from conftest import _mini_png
from test_a1285_bericht_knopf import (_abdruck, _Flaeche, _frage, _mappe, _Offen,  # noqa: F401
                                      browser, server_modul)

KAPUTT = {
    "Nullzeichen": "laeufe/bi\0ld.png",
    "zu lang": "x" * 300 + ".png",
    "Pfad zu lang": "/".join(["y" * 200] * 30) + "/bild.png",
    "halbes Zeichen": "bild\ud800.png",
    "Aufstieg": "../geheim.png",
    "Aufstieg mittendrin": "laeufe/../../geheim.png",
    "ganzer Pfad": None,                     # setzt die Probe auf die Datei neben der Mappe
}
ALLE = list(KAPUTT)


def _mit_namen(ort: Path, *faelle: str, bilder: int = 3) -> tuple[Path, list[str]]:
    """Eine Mappe, deren letzte Bilder so heissen, und eine Datei daneben; dazu die heilen Namen."""
    mappe = _mappe(ort, bilder=bilder)
    (ort / "geheim.png").write_bytes(_mini_png(11, 13))
    datei = mappe / "projekt.json"
    stand = json.loads(datei.read_text(encoding="utf-8"))
    for eintrag, fall in zip(reversed(stand["bilder"]), faelle):
        eintrag["bild"] = KAPUTT[fall] or str(ort / "geheim.png")
        eintrag["geometrie_bestanden"] = True
    datei.write_text(json.dumps(stand), encoding="utf-8")
    return mappe, [b["bild"] for b in stand["bilder"][:len(stand["bilder"]) - len(faelle)]]


def _oeffne(adresse: str, mappe: Path) -> dict:
    code, _, rumpf = _frage(adresse, "/api/projekt?ordner=" + urllib.parse.quote(str(mappe), safe=""))
    assert code == 200, rumpf
    return json.loads(rumpf)


@pytest.mark.parametrize("fall", ALLE)
def test_ein_kaputter_name_haelt_die_mappe_nicht_auf(server_modul, tmp_path, fall):  # noqa: F811
    mappe, heil = _mit_namen(tmp_path, fall)
    vorher = _abdruck(mappe)
    with _Flaeche(server_modul, mappe) as adresse:
        d = _oeffne(adresse, mappe)
    da = [b for b in d["bilder"] if b["vorhanden"]]
    assert [b["bild"] for b in da] == heil and set(d["bildmasse"]) == set(heil)
    weg = d["bilder"][-1]
    assert (weg["vorhanden"], weg["zeichen"], weg["name_unlesbar"]) == (False, "nicht-gemessen", True)
    assert weg["satz"] == ("Bild fehlt: Sein Name in der Mappe ist beschädigt oder zeigt aus ihr heraus. "
                           "Das betrifft 1 Bild dieser Mappe.")
    assert d["bilder_mit_unlesbarem_namen"] == 1 and "\0" not in weg["bild"] and len(weg["bild"]) <= 80
    assert _abdruck(mappe) == vorher, "Die Mappe bleibt, wie sie ist, Eintrag für Eintrag."


def test_mehrere_zusammen_und_die_zahl(server_modul, tmp_path):  # noqa: F811
    mappe, heil = _mit_namen(tmp_path, "Nullzeichen", "zu lang", "Aufstieg", bilder=5)
    with _Flaeche(server_modul, mappe) as adresse:
        d = _oeffne(adresse, mappe)
    assert len(d["bilder"]) == 5 and [b["bild"] for b in d["bilder"] if b["vorhanden"]] == heil
    assert d["bilder_mit_unlesbarem_namen"] == 3
    assert sum(b["satz"].endswith("Das betrifft 3 Bilder dieser Mappe.") for b in d["bilder"]) == 3


def test_ein_bild_das_nur_fehlt_zaehlt_nicht_dazu(server_modul, tmp_path):  # noqa: F811
    mappe, heil = _mit_namen(tmp_path)
    (mappe / heil[0]).rename(tmp_path / "anderswo.png")
    with _Flaeche(server_modul, mappe) as adresse:
        d = _oeffne(adresse, mappe)
    assert d["bilder_mit_unlesbarem_namen"] == 0 and d["bilder"][0]["vorhanden"] is False
    assert d["bilder"][0]["satz"] == server_modul.SATZ_BILD_FEHLT and d["bilder"][0]["bild"] == heil[0]
    assert not any("name_unlesbar" in b for b in d["bilder"])


@pytest.mark.parametrize("fall", ALLE)
def test_auch_als_unterlage_eines_andern_bildes(server_modul, tmp_path, fall):  # noqa: F811
    """Derselbe Name steht auch dort, wo ein Bild sagt, worauf es beruht und was vorher war."""
    mappe, _ = _mit_namen(tmp_path, fall)
    datei = mappe / "projekt.json"
    stand = json.loads(datei.read_text(encoding="utf-8"))
    kaputt = stand["bilder"][-1]["bild"]
    stand["bilder"][0]["basis"] = {"bild": kaputt, "geometrie_bestanden": True}
    stand["bilder"][0]["herkunft"] = {"unterlage": {"bild": kaputt}}
    datei.write_text(json.dumps(stand), encoding="utf-8")
    with _Flaeche(server_modul, mappe) as adresse:
        erstes = _oeffne(adresse, mappe)["bilder"][0]
    assert erstes["vorhanden"] is True and erstes["vorher"] is None
    assert erstes["basis"]["vorhanden"] is False and erstes["basis"]["geometrie_bestanden"] is None


# ============================================================ Satz 2: nichts ausserhalb der Mappe

@pytest.mark.parametrize("fall", ALLE)
def test_kein_name_oeffnet_etwas_ausserhalb(server_modul, tmp_path, monkeypatch, fall):  # noqa: F811
    """Gelesen wird beim Öffnen nur in der Mappe, und auch ``/bild`` gibt nichts heraus."""
    mappe, _ = _mit_namen(tmp_path, fall)
    gelesen, echt = [], Path.open
    monkeypatch.setattr(Path, "open", lambda p, *a, **k: (gelesen.append(Path(p)), echt(p, *a, **k))[1])
    with _Flaeche(server_modul, mappe) as adresse:
        _oeffne(adresse, mappe)
        name = json.loads((mappe / "projekt.json").read_text(encoding="utf-8"))["bilder"][-1]["bild"]
        code, _, rumpf = _frage(adresse, "/bild?" + urllib.parse.urlencode(
            {"ordner": str(mappe), "name": name}, errors="surrogatepass"))
    assert code >= 400 and b"PNG" not in rumpf and "fehler" in json.loads(rumpf)
    assert not [p for p in gelesen if p.name == "geheim.png"]


def test_ein_verweis_aus_der_mappe_heraus(server_modul, tmp_path):  # noqa: F811
    mappe, _ = _mit_namen(tmp_path)
    datei = mappe / "projekt.json"
    stand = json.loads(datei.read_text(encoding="utf-8"))
    try:
        (mappe / "harmlos.png").symlink_to(tmp_path / "geheim.png")
        (mappe / "kreis.png").symlink_to(mappe / "kreis.png")
    except OSError:
        pytest.skip("Dieses System legt hier keine Verweise an.")
    stand["bilder"][-1]["bild"], stand["bilder"][-2]["bild"] = "harmlos.png", "kreis.png"
    datei.write_text(json.dumps(stand), encoding="utf-8")
    with _Flaeche(server_modul, mappe) as adresse:
        d = _oeffne(adresse, mappe)
    assert [b["vorhanden"] for b in d["bilder"]] == [True, False, False]
    assert d["bilder"][-1]["name_unlesbar"] is True and "harmlos.png" not in d["bildmasse"]


def test_viele_kaputte_namen_kosten_keine_zeit(server_modul, tmp_path):  # noqa: F811
    """Gezählt wird einmal je Öffnen, nicht einmal je Bild."""
    mappe, _ = _mit_namen(tmp_path, "Nullzeichen")
    datei = mappe / "projekt.json"
    stand = json.loads(datei.read_text(encoding="utf-8"))
    stand["bilder"] += [dict(stand["bilder"][-1], bild=f"{n}\0.png") for n in range(1500)]
    datei.write_text(json.dumps(stand), encoding="utf-8")
    with _Flaeche(server_modul, mappe) as adresse:
        t = time.monotonic()
        d = _oeffne(adresse, mappe)
        t = time.monotonic() - t
    assert d["bilder_mit_unlesbarem_namen"] == 1501 and t < 8


# ============================================================ an der Seite

def test_die_seite_zeigt_die_uebrigen_und_nennt_die_zahl(browser, server_modul, tmp_path):  # noqa: F811
    mappe, heil = _mit_namen(tmp_path, *ALLE, bilder=8)
    with _Flaeche(server_modul, mappe) as adresse, _Offen(browser, adresse) as tab:
        assert tab.werte("document.querySelectorAll('#bilder .bild').length") == 8
        assert tab.werte("Array.from(document.querySelectorAll('#bilder .bild img'), (i) => i.alt)") == heil
        karten = tab.werte("Array.from(document.querySelectorAll('#bilder .bild'), (k) => k.innerText)")
        kaputt = [k for k in karten if "Das betrifft 7 Bilder dieser Mappe." in k]
        assert len(kaputt) == 7 and not any("bestanden" in k or "0.91" in k for k in kaputt)
        assert tab.werte("Array.from(document.getElementById('unterlage').options, (o) => o.value)") == heil
