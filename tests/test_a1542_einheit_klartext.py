"""A1542 «Einheit in Klartext»: Fehlt in einer IFC die Längeneinheit, sagt es die Visbox
einmal und verständlich.

Geprüft wird der echte Weg des Produkts: ``arbeitsgang.lege_an`` und ``ersetze_modell`` (der
Weg von Seite und Knotenansicht) mit dem echten IFC-Umwandler. Was unter MODELL steht, ist
``import.hinweise`` der Mappe (Seite) und der Satz von ``modellladen`` (Knotenansicht).
"""
from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

import pytest

from aiimaging import arbeitsgang, modellladen, projekt, seams

REPO = Path(__file__).resolve().parents[1]
METER = "IFCSIUNIT(*,.LENGTHUNIT.,$,.METRE.)"
OHNE = "IFCSIUNIT(*,.MASSUNIT.,$,.GRAM.)"

#: Namen aus dem Inneren des Produkts: die Modulnamen und das eine Wort aus dem Befund.
INNERE_NAMEN = ({p.stem for p in (REPO / "src" / "aiimaging").rglob("*.py") if len(p.stem) > 5
                 and p.stem not in {"__init__", "projekt", "material"}}
                | {"torwaechter", "Torwächter", "ifcopenshell", "STEP-Parser", "Faktor", "mm-als-m"})


def _ifc_werkzeug() -> bool:
    try:
        seams.finde_ifc_python()
    except seams.SeamError:
        return False
    return True


braucht_ifc = pytest.mark.skipif(not _ifc_werkzeug(), reason="ohne .venv-ifc kein IFC-Weg")


@pytest.fixture(scope="module")
def haus(tmp_path_factory) -> str:
    ziel = tmp_path_factory.mktemp("a1542") / "haus.ifc"
    subprocess.run([sys.executable, str(REPO / "tools" / "make_test_ifc.py"), str(ziel)],
                   check=True, capture_output=True)
    return ziel.read_text()


def _schreibe(pfad: Path, text: str) -> Path:
    pfad.write_text(text)
    return pfad


def _ohne_einheit(haus: str) -> str:
    assert METER in haus
    return haus.replace(METER, OHNE)


def _in_millimeterzahlen(text: str) -> str:
    """Dieselben Zahlen mal tausend: ein Export in Millimetern, der die Einheit verschweigt."""
    def mal(zeile: re.Match) -> str:
        return zeile[1] + re.sub(r"(?<![#\w])-?\d+\.\d*",
                                 lambda z: str(float(z[0]) * 1000), zeile[2])
    return re.sub(r"(IFCCARTESIANPOINT|IFCRECTANGLEPROFILEDEF|IFCEXTRUDEDAREASOLID)(\(.*\);)",
                  mal, text)


def _zur_einheit(saetze) -> list[str]:
    return [s for s in saetze if "Masseinheit" in s or "Längeneinheit" in s]


@braucht_ifc
def test_ohne_einheit_ein_satz_mit_groesse_und_rat(tmp_path, haus):
    modell = _schreibe(tmp_path / "haus.ifc", _ohne_einheit(haus))
    arbeitsgang.lege_an(tmp_path / "mappe", modell)
    hinweise = projekt.oeffne(tmp_path / "mappe")["projekt"]["import"]["hinweise"]

    saetze = _zur_einheit(hinweise)
    assert len(saetze) == 1, hinweise
    satz = saetze[0]
    assert "Meter" in satz                                   # die angenommene Einheit
    assert "8 × 5 m" in satz and "3.2 m hoch" in satz, satz
    assert "stimmt das nicht" in satz and "neu laden" in satz
    assert satz.count(". ") == 0 and satz.endswith("."), "genau ein Satz"
    assert not satz.startswith("ACHTUNG")                    # 8 m sind ein plausibles Haus
    for kuerzel in ("IFC", "CAD", "SI", "1.0", "glb"):
        assert not re.search(rf"\b{re.escape(kuerzel)}\b", satz), kuerzel


@braucht_ifc
def test_millimeterzahlen_ohne_einheit_fallen_vorne_auf(tmp_path, haus):
    modell = _schreibe(tmp_path / "haus.ifc", _in_millimeterzahlen(_ohne_einheit(haus)))
    bericht = arbeitsgang.lege_an(tmp_path / "mappe", modell)["import_bericht"]

    saetze = _zur_einheit(bericht["hinweise"])
    assert len(saetze) == 1, bericht["hinweise"]
    assert saetze[0].startswith("ACHTUNG") and "8000 × 5000 m" in saetze[0], saetze[0]
    assert "Masseinheit" in modellladen._import_hinweise(bericht)[0]


@braucht_ifc
def test_knoten_und_ersetzen_sagen_es_genau_einmal(tmp_path, haus):
    mit = _schreibe(tmp_path / "mit.ifc", haus)
    ohne = _schreibe(tmp_path / "ohne.ifc", _ohne_einheit(haus))
    arbeitsgang.lege_an(tmp_path / "mappe", mit)
    for _ in range(2):                                       # auch zweimal geladen: ein Satz
        ergebnis = arbeitsgang.ersetze_modell(tmp_path / "mappe", ohne)
        knoten = " ".join(modellladen._import_hinweise(ergebnis["import_bericht"]))
        seite = projekt.oeffne(tmp_path / "mappe")["projekt"]["import"]["hinweise"]
        assert knoten.count("Masseinheit") == 1, knoten
        assert len(_zur_einheit(seite)) == 1, seite


@braucht_ifc
@pytest.mark.parametrize("fall", ["ohne", "millimeter", "fremde_einheit", "meter"])
def test_kein_satz_nennt_einen_inneren_namen(tmp_path, haus, fall):
    text = {
        "ohne": lambda: _ohne_einheit(haus),
        "millimeter": lambda: _in_millimeterzahlen(_ohne_einheit(haus)),
        "fremde_einheit": lambda: haus.replace(
            METER, "IFCCONVERSIONBASEDUNIT($,.LENGTHUNIT.,'INCH',#9999)"),
        "meter": lambda: haus,
    }[fall]()
    modell = _schreibe(tmp_path / "haus.ifc", text)
    bericht = arbeitsgang.lege_an(tmp_path / "mappe", modell)["import_bericht"]
    if bericht["status"] != "ok":
        saetze = [bericht["grund"], bericht["naechster_schritt"]]
    else:
        saetze = projekt.oeffne(tmp_path / "mappe")["projekt"]["import"]["hinweise"]
        saetze = saetze + modellladen._import_hinweise(bericht)
    for satz in filter(None, saetze):
        treffer = [n for n in INNERE_NAMEN if re.search(rf"\b{re.escape(n)}\b", satz)]
        assert not treffer, (treffer, satz)


def test_fremde_einheit_ohne_werkzeugwoerter():
    """Der Austausch ohne Umwandler, damit auch eine Umgebung ohne .venv-ifc ihn prüft."""
    from aiimaging import herkunft
    kopf = {"meter_je_einheit": None, "laengeneinheit": "INCH",
            "warnungen": ["Längeneinheit ist eine Umrechnungseinheit ('INCH') … STEP-Parser …",
                          "FILE_SCHEMA nicht gefunden — die Schemafassung bleibt offen."]}
    neu = herkunft.einheit_in_klartext(kopf["warnungen"], kopf, {"bbox": [[0, 0, 0], [8, 5, 3]]})
    assert len(neu) == 2 and "«INCH»" in neu[0] and "STEP" not in neu[0]
    assert neu[1] == kopf["warnungen"][1]


@pytest.mark.parametrize("bericht", [None, {}, {"bbox": None}, {"bbox": [[0, 0, 0]]},
                                     {"bbox": [[0, 0, 0], [float("nan"), 1, 1]]}])
def test_ohne_masse_bleibt_der_satz_ehrlich(bericht):
    from aiimaging import herkunft
    kopf = {"meter_je_einheit": None, "laengeneinheit": None,
            "warnungen": ["Keine Längeneinheit gefunden. …"]}
    (satz,) = herkunft.einheit_in_klartext(kopf["warnungen"], kopf, bericht)
    assert "Meter" in satz and "nan" not in satz and "stimmt das nicht" in satz


@braucht_ifc
def test_einheit_hinter_dem_lesefenster_wird_nicht_als_fehlend_gemeldet(tmp_path, haus):
    """Grosse Datei, Einheit erst am Ende: Der Umwandler wendet sie an, also kein Satz."""
    from aiimaging import herkunft
    zeile = next(z for z in haus.splitlines() if METER in z)
    fuellung = "/* " + "x" * 200 + " */\n"
    text = haus.replace(zeile + "\n", "").replace(
        "DATA;\n", "DATA;\n" + fuellung * (herkunft.LESEFENSTER_BYTE // len(fuellung) + 10), 1)
    ende = text.rindex("ENDSEC;")
    modell = _schreibe(tmp_path / "haus.ifc", text[:ende] + zeile + "\n" + text[ende:])
    assert herkunft.lies_ifc_kopf(modell)["laengeneinheit"] is None     # der Fall ist gestellt
    bericht = arbeitsgang.lege_an(tmp_path / "mappe", modell)["import_bericht"]
    assert bericht["status"] == "ok"
    assert not _zur_einheit(bericht["hinweise"]), bericht["hinweise"]
    assert not [h for h in bericht["hinweise"] if h.startswith("Nur die ersten")]


def test_grosse_datei_ganz_ohne_einheit_sagt_es(tmp_path):
    from aiimaging import herkunft
    pfad = _schreibe(tmp_path / "leer.ifc", "x" * (herkunft.LESEFENSTER_BYTE + 10))
    kopf = {"vollstaendig_gelesen": False,
            "warnungen": ["Keine Längeneinheit gefunden. …",
                          "Nur die ersten 2048 kB wurden gelesen … Einheitenzuweisung …"]}
    (satz,) = herkunft.einheit_in_klartext(kopf["warnungen"], kopf, {}, pfad=pfad)
    assert "keine Masseinheit" in satz
