"""A1453 «Altes Urteil gilt nicht neu»: Ein Urteil ohne Prüfsumme ersetzt keines mit Prüfsumme.

**Der Befund (Gegenlesung A1369, 22.12.2026):** In einer älteren Mappe liegen Urteile ohne Prüfsumme
im Zwischenspeicher. Wer die Schwelle verstellte, rechnete, ein Bild austauschte und die Schwelle
zurückstellte, bekam für das fremde Bild das alte Urteil «bestanden».

Gefahren wie in A1369 über ``arbeitsgang.rechne`` und den echten ``server.py``.
"""

import json
import struct

import pytest

from aiimaging import arbeitsgang, bericht_pdf, kette, projekt
from aiimaging.graph import ArtefaktCache, GraphError
from test_a0851_klick_zum_bild import _glb, server_modul  # noqa: F401
from test_a1361_ohne_bild import _namen
from test_a1369_urteil_zum_bild import Auge, Bank, _eintraege, _tausche, _zeichen
from test_durchsicht_w2b_kern_server import ROT, _Modell, _skizze_ablegen
from test_saetze_am_bild import _mappe


class Zaehler(Auge):
    """Die Prüfung sieht die Datei an, und jede Messung wird gezählt."""

    def __init__(self, **mehr):
        super().__init__(**mehr)
        self.gemessen = []

    def qa(self, *, knoten, eingaben, out_dir):
        self.gemessen.append(eingaben[1]["bild_png"])
        return super().qa(knoten=knoten, eingaben=eingaben, out_dir=out_dir)


def _rechne(mappe, **mehr):
    """Ein Lauf über drei Varianten. Gibt zurück, wie oft gemessen wurde."""
    bank = Zaehler()
    arbeitsgang.rechne(mappe, ausfuehrer=bank.tabelle(), **{"varianten": 3, **mehr})
    return len(bank.gemessen)


def _speicher_wie_frueher(mappe):
    """Die Urteile im Speicher verlieren ihre Prüfsumme, wie sie vor A1369 abgelegt wurden."""
    zahl = 0
    for datei in (mappe / arbeitsgang.SPEICHERORDNER).rglob("*.json"):
        inhalt = json.loads(datei.read_text(encoding="utf-8"))
        if inhalt.get("art") == kette.ART_QA:
            del inhalt["ausgaben"][projekt.BILD_ABDRUCK]
            datei.write_text(json.dumps(inhalt), encoding="utf-8")
            zahl += 1
    assert zahl, "im Speicher lag kein Urteil"


def _ohne_summe(mappe, *nummern):
    p = projekt.oeffne(mappe)["projekt"]
    for i in nummern or range(len(p["bilder"])):
        p["bilder"][i].pop(projekt.BILD_ABDRUCK, None)
    projekt.speichere(p, mappe)


@pytest.fixture
def alte(tmp_path):
    """Eine Mappe aus der Zeit vor A1369: drei Bilder, bestanden, nirgends eine Prüfsumme."""
    wurzel = _mappe(tmp_path, _glb(tmp_path))
    _rechne(wurzel)
    _speicher_wie_frueher(wurzel)
    _ohne_summe(wurzel)
    return wurzel


# ------------------------------------------------------------------ der Befund

def test_das_getauschte_bild_erbt_kein_altes_urteil(server_modul, alte):  # noqa: F811
    assert _rechne(alte, qa_schwelle=0.8) == 3
    _tausche(alte)
    zahl = Bank.gerechnet
    assert _rechne(alte) == 3, "die alten Urteile gelten als nicht gemessen"
    assert Bank.gerechnet == zahl, "neu gemessen wird, neu gerechnet nicht"
    assert _zeichen(server_modul, alte) == ["bestanden", "durchgefallen", "bestanden"]
    assert all(projekt.bild_summe(b) for b in _eintraege(alte))


def test_danach_kommt_das_urteil_wieder_aus_dem_speicher(server_modul, alte):  # noqa: F811
    _rechne(alte, qa_schwelle=0.8)
    assert _rechne(alte) == 3
    assert _rechne(alte) == 0 and _rechne(alte, qa_schwelle=0.8) == 0
    assert _zeichen(server_modul, alte) == ["bestanden"] * 3


@pytest.mark.parametrize("angehalten", [False, True], ids=["gescheitert", "angehalten"])
def test_auch_nach_einem_lauf_ohne_urteil(server_modul, alte, angehalten):  # noqa: F811
    """Dazwischen ein Lauf, der nicht bis zum Urteil kam: Der Eintrag verliert seine Prüfsumme,
    aber nicht das Wissen, dass er eine hatte."""
    _rechne(alte, qa_schwelle=0.8)
    _tausche(alte, 0)

    class Kaputt(Bank):
        def qa(self, *, knoten, eingaben, out_dir):
            return {"status": "fehler", "error": "Die Karte ist voll."}
    knoten = []
    for _ in range(2):
        arbeitsgang.rechne(
            alte, ausfuehrer=Kaputt().tabelle(), qa_schwelle=0.7, varianten=3,
            melder=lambda e: knoten.append(e.get("knotenart")),
            abbrechen=(lambda: kette.ART_RENDER in knoten) if angehalten else None)
        assert _eintraege(alte)[0]["geometrie_bestanden"] is None
        assert projekt.BILD_ABDRUCK not in _eintraege(alte)[0]
        assert _zeichen(server_modul, alte)[0] == "nicht-gemessen"
    _rechne(alte)
    assert _zeichen(server_modul, alte)[0] == "durchgefallen"
    assert set(_eintraege(alte)[0]) == set(_eintraege(alte)[1]), "die Spur ist wieder weg"


def test_auch_mit_eigenem_speicher(server_modul, tmp_path):  # noqa: F811
    wurzel = _mappe(tmp_path, _glb(tmp_path))
    speicher = ArtefaktCache(wurzel / arbeitsgang.SPEICHERORDNER)
    _rechne(wurzel, cache=speicher)
    _speicher_wie_frueher(wurzel)
    _tausche(wurzel)
    assert _rechne(wurzel, cache=speicher) == 3
    assert _zeichen(server_modul, wurzel) == ["bestanden", "durchgefallen", "bestanden"]


@pytest.mark.parametrize("art", ["fehlt", "unlesbar"])
def test_unbekanntes_bild_wird_gemessen(tmp_path, art):
    """Gibt der Speicher das Bild nicht her, weiss niemand, wozu das alte Urteil gehört."""
    class Ohne(ArtefaktCache):
        def hole(self, schluessel):
            eintrag = super().hole(schluessel)
            if (eintrag or {}).get("art") != kette.ART_RENDER:
                return eintrag
            if art == "unlesbar":
                raise GraphError("Der Eintrag lässt sich nicht lesen.")
            return None
    wurzel = _mappe(tmp_path, _glb(tmp_path))
    speicher = Ohne(wurzel / arbeitsgang.SPEICHERORDNER)
    _rechne(wurzel, cache=speicher)
    _speicher_wie_frueher(wurzel)
    assert _rechne(wurzel, cache=speicher) == 3


def test_auch_das_bild_aus_einer_skizze(tmp_path):
    wurzel = _mappe(tmp_path, _glb(tmp_path))
    _skizze_ablegen(wurzel, "skizze.png", {(0, 0): (*ROT, 255)}, ueber=None)

    def rechne():
        bank = Zaehler()
        arbeitsgang.rechne_skizze(wurzel, "skizze.png", ausfuehrer={
            **bank.tabelle(), kette.ART_BILDQUELLE: kette.AUSFUEHRER[kette.ART_BILDQUELLE],
            kette.ART_NACHRENDER: kette.nachrender_ausfuehrer(modell=_Modell())})
        return bank.gemessen
    assert len(rechne()) == 1 and rechne() == []
    _speicher_wie_frueher(wurzel)
    datei, _ = _tausche(wurzel, 0)
    assert rechne() == [str(datei)]
    assert _eintraege(wurzel)[0][projekt.BILD_ABDRUCK] == projekt.bild_abdruck(datei)


# ------------------------------------------------------------------ nicht mehr als nötig

def test_eine_aeltere_mappe_misst_nicht_mehr_als_bisher(server_modul, alte):  # noqa: F811
    vorher = _eintraege(alte)
    _tausche(alte)
    assert _rechne(alte) == 0
    nachher = _eintraege(alte)
    for b in vorher + nachher:
        b.pop("zuletzt_vermerkt")
    assert [set(b) for b in nachher] == [set(b) for b in vorher]
    assert _zeichen(server_modul, alte) == ["bestanden"] * 3


def test_gemessen_wird_nur_das_bild_mit_pruefsumme(server_modul, alte):  # noqa: F811
    _rechne(alte, qa_schwelle=0.8)
    _ohne_summe(alte, 0, 2)
    _tausche(alte)
    bank = Zaehler()
    arbeitsgang.rechne(alte, ausfuehrer=bank.tabelle(), varianten=3)
    assert [alte / _namen(alte)[1]] == [type(alte)(b) for b in bank.gemessen]
    assert _zeichen(server_modul, alte) == ["bestanden", "durchgefallen", "bestanden"]


def test_ein_urteil_mit_pruefsumme_kommt_weiter_aus_dem_speicher(tmp_path):
    wurzel = _mappe(tmp_path, _glb(tmp_path))
    assert _rechne(wurzel) == 3
    assert _rechne(wurzel) == 0


# ------------------------------------------------------------------ die Wächter aus der Gegenlesung

@pytest.mark.parametrize("melder", [None, lambda ereignis: None], ids=["ohne Melder", "mit Melder"])
def test_auch_im_echten_betrieb_legt_die_pruefung_ihre_summe_dazu(tmp_path, monkeypatch, melder):
    """Ohne eigenen Ausführer, so wie Fläche und Befehlszeile rechnen."""
    bank = Zaehler()
    monkeypatch.setattr(kette, "AUSFUEHRER", bank.tabelle())
    monkeypatch.setattr(kette, "render_ausfuehrer", lambda **_: bank.render)
    wurzel = _mappe(tmp_path, _glb(tmp_path))
    arbeitsgang.rechne(wurzel, melder=melder)
    (b,) = _eintraege(wurzel)
    assert len(bank.gemessen) == 1 and b["geometrie_bestanden"] is True
    assert b[projekt.BILD_ABDRUCK] == projekt.bild_abdruck(wurzel / b["bild"])


def _graues_jpeg(kante):
    """Ein heiles graues JPEG mit ``kante`` mal ``kante`` Bildblöcken. Sein Datenstrom besteht zu
    Recht nur aus Nullen: Beide Codetafeln kennen ein Zeichen, sechzehn Nullen lang."""
    def block(marke, inhalt):
        return b"\xff" + bytes([marke]) + struct.pack(">H", len(inhalt) + 2) + inhalt
    tafel = bytes(15) + b"\x01" + b"\x00"
    return (b"\xff\xd8" + block(0xDB, b"\x00" + b"\x01" * 64)
            + block(0xC0, struct.pack(">BHHB", 8, 8 * kante, 8 * kante, 1) + b"\x01\x11\x00")
            + block(0xC4, b"\x00" + tafel) + block(0xC4, b"\x10" + tafel)
            + block(0xDA, b"\x01\x01\x00\x00\x3f\x00") + bytes(4 * kante * kante) + b"\xff\xd9")


def test_ein_grosses_heiles_jpeg_gilt_als_heil(server_modul, alte):  # noqa: F811
    """Über der Grenze wird nicht nachgezählt. Dann ist eine lange Nullfolge kein Beweis."""
    klein, gross = _graues_jpeg(20), _graues_jpeg(2100)
    assert bericht_pdf._inhalt_mangel(klein) is None, "nachgezählt: Das Muster ist heil"
    assert bericht_pdf._inhalt_mangel(klein[:-300] + klein[-2:]) is not None, "und wird gezählt"
    assert len(gross) > bericht_pdf._JPEG_NACHRECHNEN_BIS
    (alte / _namen(alte)[1]).write_bytes(gross)
    assert _zeichen(server_modul, alte) == ["bestanden"] * 3
