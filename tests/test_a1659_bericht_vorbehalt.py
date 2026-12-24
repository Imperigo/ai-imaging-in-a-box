"""A1659 · Der Prüfbericht nennt jeden Vorbehalt, der am Bild auf der Web-Seite steht.

Die Messlatte ist der echte Weg der Seite (``server._bild_fuer_die_flaeche``): Was er je Bild liefert,
muss auf den Seiten dieses Bildes im PDF stehen. Gelesen wird das PDF mit dem Textauszug aus A1210.
"""
from __future__ import annotations

import json
import re
import sys
import zlib
from pathlib import Path

import pytest

WURZEL = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(WURZEL / "tests"), str(WURZEL / "oberflaeche")]

from aiimaging import arbeitsgang, bericht_pdf, kette  # noqa: E402
from aiimaging import projekt as projekt_mod  # noqa: E402
import server  # noqa: E402
import test_skizze_folge as folge  # noqa: E402
from test_skizze_folge import mappe  # noqa: E402, F401
from test_a1210_bericht_pdf import _eintrag, _png, textauszug  # noqa: E402

SKIZZE = kette.HINWEIS_SKIZZE_NICHT_ANGEKOMMEN.format(backbone="z-image-turbo", beleg="Probe")
KOERPER = "Ein Körper steht vor der Kamera und verdeckt einen Teil des Hauses."

#: Je Fall, was in die Herkunft kommt.
FAELLE = {
    "skizze_nicht_angekommen": {"skizze": "s.png", "messung": {"hinweise": [SKIZZE]}},
    "koerper": {"messung": {"hinweise": [KOERPER]}},
    "nicht_verstanden": {"nicht_verstanden": ["belichtung_neu"], "messung": {"hinweise": []}},
    "nicht_verstanden_ohne_messung": {"nicht_verstanden": ["belichtung_neu"]},
    "unterlage_gestreckt": {"skizze": "s.png", "unterlage": {"gestreckt": True}, "messung": {"hinweise": []}},
    "unterlage_grau_ohne_messung": {"skizze": "s.png", "unterlage": {"bild": None, "grund": "Grau als Unterlage."}},
    "standpunkt_mappe": {"standpunkt_skizze": {"von": "mappe", "zeile": "Standpunkt der Mappe genommen."},
                         "messung": {"hinweise": []}},
    "standpunkt_vorgabe": {"standpunkt_vorgabe": {"zeile": "Kein Standpunkt bestellt, Vorgabe von Süden."},
                           "messung": {"hinweise": []}},
}


def _projekt(wurzel: Path, *herkuenfte) -> dict:
    bilder = []
    for i, zusatz in enumerate(herkuenfte):
        (wurzel / "bilder").mkdir(parents=True, exist_ok=True)
        name = "bilder/" + _png(wurzel / "bilder" / f"b{i}.png")
        e = _eintrag(name, True, "Kanten liegen auf dem Modell.", "z-image-turbo", i)
        e["herkunft"].pop("messung")
        e["herkunft"].update(zusatz)
        bilder.append(e)
    return {"schema": "visbox.projekt/v1", "name": "Probe", "modell": {"pfad": "modell.glb"}, "bilder": bilder}


def _fluss(seiten: list[str]) -> str:
    """Ohne die Marke der Bildseite und die Kopfzeilen der Folgeseiten, die einen Satz teilen können."""
    return re.sub(r"Marke: [^\n]*|Bild \d+ von \d+ · Hinweise \(Fortsetzung\)", "", "\n".join(seiten))


def _ohne_leer(text: str) -> str:
    return re.sub(r"\s+", "", text)


def _seiten(projekt: dict, wurzel: Path) -> list[str]:
    return ["\n".join(s) if isinstance(s, list) else s for s in textauszug(bericht_pdf.baue(projekt, wurzel))]


def _auf_der_seite(b: dict, heutige=None) -> list[str]:
    """Jeder Satz, den die Bildkarte der Web-Seite zu diesem Bild zeigt: aus dem, was der Server liefert."""
    saetze = [b.get("skizze_hinweis"), *(b.get("hinweise") or ()), b.get("unterlage_hinweis"),
              b.get("standpunkt_vorgabe")]
    stand = (b.get("herkunft") or {}).get("modell_stand")
    if stand not in (None, "", "unveraendert"):
        saetze.append(f"Modellstand: {stand}")
    if heutige and b.get("modell_fassung") and b["modell_fassung"] != heutige and not b.get("modell_gleich") \
            and b.get("vorhanden") and b.get("lesbar") is not False and not b.get("geaendert"):
        saetze.append("Das Urteil galt dem Modell von damals.")
    u = b.get("basis")
    if u:
        urteil = u.get("geometrie_bestanden")
        wort = "bestanden" if urteil is True else "durchgefallen" if urteil is False else "nicht gemessen"
        saetze.append(f"Darunter liegt {u.get('bild') or 'ein Bild'}" + (
            " — dieses Bild fehlt." if u.get("vorhanden") is False else
            " — dieses Bild ist nicht lesbar." if u.get("lesbar") is False else
            " — dieses Bild wurde geändert." if u.get("geaendert") else f" — dessen Geometrie ist {wort}."))
        saetze.append(u.get("grund"))
        saetze.append(f"Zuordnung: {u['herkunft']}" if u.get("herkunft") else None)
    return [s for s in saetze if s]


def _bild(projekt: dict, wurzel: Path, stelle: int = -1) -> dict:
    stelle = stelle % len(projekt["bilder"])
    return {**server._bild_fuer_die_flaeche(projekt["bilder"][stelle], wurzel, bilder_der_mappe=projekt["bilder"]),
            **server._fassung_fuer_die_flaeche(projekt, stelle)}


@pytest.mark.parametrize("fall", FAELLE)
def test_was_die_seite_am_bild_zeigt_steht_im_bericht(tmp_path, fall):
    projekt = _projekt(tmp_path, FAELLE[fall])
    erwartet = _auf_der_seite(_bild(projekt, tmp_path, 0))
    assert erwartet, "der Fall trifft nichts"
    text = _ohne_leer(_fluss(_seiten(projekt, tmp_path)[1:]))
    for satz in erwartet:
        assert _ohne_leer(satz) in text, satz


def test_der_hinweis_steht_beim_eigenen_bild(tmp_path):
    projekt = _projekt(tmp_path, {"messung": {"hinweise": []}}, {"messung": {"hinweise": [KOERPER]}})
    seiten = _seiten(projekt, tmp_path)
    assert _ohne_leer(KOERPER) not in _ohne_leer(seiten[1])
    assert _ohne_leer(KOERPER) in _ohne_leer(seiten[2])


def test_nicht_gemessen_und_keine_hinweise_bleiben_unterscheidbar(tmp_path):
    seiten = _seiten(_projekt(tmp_path, {"messung": {"hinweise": []}}, {}), tmp_path)
    assert "Hinweise" not in seiten[1]
    assert "Hinweise der Bildstufe: nicht gemessen." in seiten[2]


def test_ohne_hinweise_bleiben_die_seiten_wie_bisher(tmp_path):
    projekt = _projekt(tmp_path, {"messung": {"hinweise": []}})
    seiten = _seiten(projekt, tmp_path)
    assert len(seiten) == 2 == bericht_pdf.seitenzahl(projekt, tmp_path)
    assert seiten[1].rstrip().splitlines()[-1].startswith("Marke:") and "Folgeseite" not in seiten[0]


@pytest.mark.parametrize("zahl", [1, 40])
def test_die_marke_bleibt_die_letzte_zeile_der_bildseite(tmp_path, zahl):
    projekt = _projekt(tmp_path, {"messung": {"hinweise": [f"Vorbehalt {i}." for i in range(zahl)]}})
    assert _seiten(projekt, tmp_path)[1].rstrip().splitlines()[-1].startswith("Marke:")


def test_viele_lange_hinweise_gehen_ganz_hinein_und_verdraengen_kein_bild(tmp_path):
    viele = [f"Hinweis {i}: " + "ein langer Vorbehalt zur Geometrie " * 12 + f"Ende {i}." for i in range(40)]
    projekt = _projekt(tmp_path, {"messung": {"hinweise": viele}}, {"messung": {"hinweise": []}})
    pdf = bericht_pdf.baue(projekt, tmp_path)
    seiten = _seiten(projekt, tmp_path)
    assert len(seiten) == bericht_pdf.seitenzahl(projekt, tmp_path) > 3
    # Zwischen den zwei Teilen eines Satzes stehen die Marke der Bildseite und die Kopfzeile der Folgeseite.
    fluss = "\n".join(seiten)
    text = _ohne_leer(re.sub(r"Marke: [^\n]*|Bild \d+ von \d+ · Hinweise \(Fortsetzung\)", "", fluss))
    for satz in viele:
        assert _ohne_leer(satz) in text
    assert pdf.count(b"/Im1 Do") <= 1 and pdf.count(b"/Subtype /Image") >= 2
    assert "gekürzt" not in "".join(seiten)
    assert all("Fortsetzung" in s for s in seiten[2:-1]) and seiten[-1].startswith("Bild 2 von 2")
    assert "Marke:" in seiten[1]
    assert "Folgeseiten" in seiten[0]


@pytest.mark.parametrize("roh, weg, bleibt", [
    ("Datei /home/vorname-nachname zweitwort/x/haus.png fehlt.", ("vorname", "zweitwort", "/home"), "haus.png"),
    ("Siehe C:\\Users\\jemand\\bau\\haus.blend.", ("jemand", "Users", "C:"), "haus.blend"),
    ("Von \\\\RECHNERX\\ablage\\haus.ifc geladen.", ("RECHNERX",), "haus.ifc"),
    ("Aus file:///srv/geraetx/haus.glb geladen.", ("geraetx", "file:"), "haus.glb"),
    ("Verhältnis 16/9, 3 km/h und und/oder bleiben.", (), "16/9, 3 km/h und und/oder"),
])
def test_kein_pfad_und_kein_rechnername_im_bericht(tmp_path, roh, weg, bleibt):
    text = " ".join(_seiten(_projekt(tmp_path, {"messung": {"hinweise": [roh]}}), tmp_path)[1:])
    text = " ".join(text.split())
    assert bleibt in text
    for wort in weg:
        assert wort not in text


def test_krumme_herkunft_bricht_den_bericht_nicht_ab(tmp_path):
    projekt = _projekt(tmp_path, {"messung": "x", "unterlage": 5, "skizze": "s", "nicht_verstanden": 3,
                                  "standpunkt_skizze": [], "standpunkt_vorgabe": {"zeile": 7}},
                       {"messung": {"hinweise": [None, 3, ""]}})
    assert len(_seiten(projekt, tmp_path)) == 3


@pytest.mark.parametrize("zahl", [1, 3, 8, 40])
def test_nichts_rutscht_unter_den_seitenrand(tmp_path, zahl):
    projekt = _projekt(tmp_path, {"grund": "Lange Begründung der Prüfung. " * 80,
                                  "messung": {"hinweise": [f"Vorbehalt {i}." for i in range(zahl)]}})
    pdf = bericht_pdf.baue(projekt, tmp_path)
    hoehen = []
    for strom in re.findall(rb"stream\n(.*?)\nendstream", pdf, re.S):
        try:
            hoehen += [float(y) for y in re.findall(rb" ([-\d.]+) Td ", zlib.decompress(strom))]
        except zlib.error:
            pass
    assert hoehen and min(hoehen) >= bericht_pdf._UNTEN - 0.1, min(hoehen)


# ── Runde 2: Unterlage, Modellstand, frühere Fassung, Wege mit Leerzeichen ──────────────────

def _mit_unterlage(wurzel: Path, urteil, zustand: str) -> dict:
    projekt = _projekt(wurzel, {"messung": {"hinweise": []}}, {"messung": {"hinweise": []}})
    unten, oben = projekt["bilder"]
    oben["basis"] = {"bild": unten["bild"], "geometrie_bestanden": urteil, "grund": "Die Traufe fehlt.",
                     "herkunft": "über die Skizze zugeordnet"}
    if zustand == "fehlt":
        (wurzel / unten["bild"]).unlink()
    elif zustand == "unlesbar":
        (wurzel / unten["bild"]).write_bytes(b"")
    elif zustand == "geaendert":
        unten[projekt_mod.BILD_ABDRUCK] = {"summe": "0" * 64}
    elif zustand == "draussen":
        oben["basis"]["bild"] = "../fremd.png"
    elif zustand == "ohne-namen":
        oben["basis"].pop("bild")
    return projekt


@pytest.mark.parametrize("urteil", [True, False, None])
@pytest.mark.parametrize("zustand", ["heil", "fehlt", "unlesbar", "geaendert", "draussen", "ohne-namen"])
def test_die_unterlage_steht_im_bericht_wie_auf_der_seite(tmp_path, urteil, zustand):
    projekt = _mit_unterlage(tmp_path, urteil, zustand)
    erwartet = _auf_der_seite(_bild(projekt, tmp_path))
    assert any(s.startswith("Darunter liegt") for s in erwartet)
    if zustand == "geaendert":
        assert any(s.endswith("dieses Bild wurde geändert.") for s in erwartet), erwartet
    text = _ohne_leer(_seiten(projekt, tmp_path)[2])
    for satz in erwartet:
        assert _ohne_leer(satz) in text, satz


@pytest.mark.parametrize("stand", ["veraendert", "unbekannt", "unveraendert", None])
def test_der_modellstand_steht_wie_auf_der_seite(tmp_path, stand):
    projekt = _projekt(tmp_path, {"messung": {"hinweise": []}, "modell_stand": stand})
    text = _seiten(projekt, tmp_path)[1]
    assert ("Modellstand:" in text) == (stand in ("veraendert", "unbekannt"))


@pytest.mark.parametrize("gleich", [False, True])
def test_das_urteil_von_damals_steht_wie_auf_der_seite(tmp_path, gleich):
    projekt = _projekt(tmp_path, {"messung": {"hinweise": []}, "modell_fassung": 1})
    projekt["modell"]["fassung"] = 2
    projekt["modell_fassungen"] = [{"fassung": 1, "bilder_bis_dahin": 1, "gleicher_inhalt_wie_die_naechste": gleich}]
    erwartet = _auf_der_seite(_bild(projekt, tmp_path), heutige=2)
    assert ("Das Urteil galt dem Modell von damals." in erwartet) != gleich
    assert ("galt dem Modell von damals" in " ".join(_seiten(projekt, tmp_path)[1].split())) != gleich


def test_ein_echter_skizzenlauf_steht_satz_fuer_satz_im_bericht(mappe):
    unten = folge._bild_von_hand(mappe, auge=folge.AUGE, blick_auf=folge.ZIEL)
    folge._skizze_auf(mappe, "skizze-b.png", unten)
    arbeitsgang.rechne_skizze(mappe, "skizze-b.png", anweisung="Vordach aus Holz",
                              ausfuehrer=folge._tabelle(folge._Modell()), cache=None)
    seite = server.sicht(mappe)
    erwartet = _auf_der_seite(seite["bilder"][-1], heutige=seite["modell"].get("fassung"))
    assert any(s.startswith("Darunter liegt") for s in erwartet)
    p = json.loads((mappe / "projekt.json").read_text(encoding="utf-8"))
    text = _ohne_leer(_fluss(_seiten(p, mappe)[len(p["bilder"]):]))
    for satz in erwartet:
        assert _ohne_leer(server.bericht_pdf._ohne_weg(satz)) in text, satz


#: Was die Bildkarte vom Bild liest. Im Bericht als Vorbehalt oder als eigene Angabe, oder bewusst nicht.
IM_BERICHT = {"augenhoehe_satz",                          # A1597: die Zeile «Kamera»
              "basis", "bild", "herkunft", "hinweise", "modell_fassung", "skizze_hinweis", "skizze_nicht_angekommen",
              "standpunkt_vorgabe", "titel", "unterlage_hinweis"}
KEIN_VORBEHALT = {"schicht", "schwelle", "score",             # Messzahlen: Owner-Antworten 10 und 30
                  "variantengruppe", "zuletzt_vermerkt"}


def test_ein_neues_feld_an_der_bildkarte_faellt_auf():
    html = (WURZEL / "oberflaeche" / "seite.html").read_text(encoding="utf-8")
    ab = html.rindex("for (const b of", 0, html.index("karte.append(kopf);"))
    karte = html[ab:html.index('karte.append(benennFeld(d, "bild", b))')]
    gelesen = set(re.findall(r"\bb\.([a-z_]+)", karte))
    assert gelesen, "die Bildkarte wurde nicht gefunden"
    assert gelesen <= IM_BERICHT | KEIN_VORBEHALT, gelesen - IM_BERICHT - KEIN_VORBEHALT


def test_begruendung_titel_und_unterlage_laufen_durch_denselben_filter(tmp_path):
    projekt = _mit_unterlage(tmp_path, False, "heil")
    weg = "/home/nutzer Kunde Muster/haus.ifc"
    oben = projekt["bilder"][1]
    oben["titel"], oben["herkunft"]["grund"] = f"Stand {weg}", f"Gemessen an {weg}."
    oben["basis"]["grund"] = f"Grund aus {weg}."
    text = _seiten(projekt, tmp_path)[2]
    assert "Kunde Muster" not in text and text.count("haus.ifc") == 3


# ── A1771: der Wegfilter aus Runde 1, eine Fassungsrechnung, der Satz unter dem Urteil ──────

@pytest.mark.parametrize("roh, erwartet", [
    ("Modell /srv/a/haus.ifc im Format 16/9.", "Modell haus.ifc im Format 16/9."),
    ("Aus /srv/haus.ifc und textur/holz.png geladen.", "Aus haus.ifc und textur/holz.png geladen."),
    ("Bild Varianten/Home/kueche.png fehlt.", "Bild Varianten/Home/kueche.png fehlt."),
    ("Wahl a / b / c, 16/9, 3 km/h.", "Wahl a / b / c, 16/9, 3 km/h."),
])
def test_satzteile_und_bildnamen_bleiben_heil(roh, erwartet):
    assert bericht_pdf._ohne_weg(roh) == erwartet


def test_ein_bildtitel_mit_home_im_weg_bleibt_heil(tmp_path):
    projekt = _projekt(tmp_path, {"messung": {"hinweise": []}})
    projekt["bilder"][0]["titel"] = "Varianten/Home/kueche.png"
    assert "Varianten/Home/kueche.png" in _seiten(projekt, tmp_path)[1]


def _zweimal_gewechselt(wurzel: Path, vermerkt: str) -> dict:
    projekt = _projekt(wurzel, {"messung": {"hinweise": []}})
    projekt["modell"]["fassung"] = 3
    projekt["modell_fassungen"] = [{"fassung": 1, "bilder_bis_dahin": 1, "ersetzt": "2026-01-02"},
                                   {"fassung": 2, "bilder_bis_dahin": 1, "ersetzt": "2026-01-04"}]
    projekt["bilder"][0]["zuletzt_vermerkt"] = vermerkt
    return projekt


@pytest.mark.parametrize("vermerkt, fassung", [("2026-01-01", 1), ("2026-01-03", 2), ("2026-01-05", 3)])
def test_beide_angaben_zur_fassung_sind_die_der_web_seite(tmp_path, vermerkt, fassung):
    projekt = _zweimal_gewechselt(tmp_path, vermerkt)
    assert _bild(projekt, tmp_path)["modell_fassung"] == fassung
    text = " ".join(" ".join(_seiten(projekt, tmp_path)[1:]).split())
    assert f"Fassung: Modellfassung {fassung}" in text
    assert re.findall(r"Gehört zu Fassung (\d)", text) == ([str(fassung)] if fassung < 3 else [])


def test_der_satz_zum_alten_modell_steht_direkt_unter_dem_urteil(tmp_path):
    projekt = _zweimal_gewechselt(tmp_path, "2026-01-01")
    projekt["bilder"][0]["herkunft"]["messung"]["hinweise"] = [f"Hinweis Nummer {i} zur Messung." for i in range(80)]
    seiten = _seiten(projekt, tmp_path)
    assert len(seiten) > 2
    zeilen = seiten[1].splitlines()
    urteil = next(i for i, z in enumerate(zeilen) if z.startswith("Urteil:"))
    assert zeilen[urteil + 1].startswith("Gehört zu Fassung 1 des Modells")
    assert "galt dem Modell von damals" in " ".join(zeilen[urteil + 1:urteil + 3])
