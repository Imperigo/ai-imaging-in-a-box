"""A1528 «Bildname bleibt in der Mappe» — ein seltsamer Bildname stört nur dieses eine Bild.

Nannte ein Bild der Mappe «../…», las das nächste Speichern die fremde Datei ganz, legte ihre
Prüfsumme in ``projekt.json`` und schrieb den Namen um. Ein überlanger Name nahm die ganze
Mappenliste mit, und mit einem halben Zeichen liess sich die Mappe nicht mehr speichern.

Gemessen wird an den Dateizugriffen selbst: Jeder Aufruf, der etwas öffnet, auflistet oder auch
nur nachsieht, ob es etwas gibt, wird mitgeschrieben. Gefahren gegen den echten ``server.py`` mit
synthetischen Mappen (Regel 3), ohne neue Abhängigkeit (E8).
"""
from __future__ import annotations

import contextlib
import http.client
import json
import os
import shutil
import sys
import urllib.parse
from pathlib import Path

import pytest

from aiimaging import mappenpaket, projekt
from conftest import _mini_png
from test_a1285_bericht_knopf import _Flaeche, _frage, _mappe, server_modul  # noqa: F401

FREMD = "nachbarin"
LANG = "x" * 300 + ".png"
HALB = "bild\ud800.png"
NAMEN = {"halb": HALB, "byte": "bild\udce4.png", "null": "bi\0ld.png", "lang": LANG,
         "hinaus": "../geheim.png"}
verknuepft = pytest.mark.skipif(os.name == "nt", reason="Verknüpfungen brauchen unter Windows Rechte.")

_mitschrift: list[str] | None = None


def _merke(ereignis, angaben):
    if _mitschrift is not None and ereignis in ("open", "os.listdir", "os.scandir", "shutil.copyfile"):
        _mitschrift.extend(os.fsdecode(a) for a in angaben if isinstance(a, (str, bytes, os.PathLike)))


sys.addaudithook(_merke)


# ================================================================================ Handgriffe

@pytest.fixture
def zugriffe(monkeypatch):
    """Was auf der Platte angesehen wird, auch das blosse Nachsehen (``stat``, ``readlink``)."""
    @contextlib.contextmanager
    def messen():
        global _mitschrift
        liste: list[str] = []
        with monkeypatch.context() as m:
            for name in ("stat", "lstat", "readlink", "access"):
                echt = getattr(os, name)

                def fuehle(pfad, *a, _echt=echt, **k):
                    if isinstance(pfad, (str, bytes, os.PathLike)):
                        liste.append(os.fsdecode(pfad))
                    return _echt(pfad, *a, **k)
                m.setattr(os, name, fuehle)
            _mitschrift = liste
            try:
                yield liste
            finally:
                _mitschrift = None
    return messen


def _fremde(liste) -> list[str]:
    return [z for z in liste if FREMD in z]


def _lies(mappe: Path) -> dict:
    return json.loads((mappe / projekt.PROJEKTDATEI).read_text("utf-8"))


def _schreibe(mappe: Path, p: dict) -> None:
    (mappe / projekt.PROJEKTDATEI).write_text(json.dumps(p), "utf-8")


def _benannt(mappe: Path, name) -> str:
    """Der letzte Eintrag der Mappe heisst ``name``; zurück kommt der Name eines heilen Bildes."""
    p = _lies(mappe)
    p["bilder"][-1]["bild"] = name
    _schreibe(mappe, p)
    return p["bilder"][0]["bild"]


@pytest.fixture
def lage(tmp_path):
    """Eine Mappe unter ``home/ich`` und ein fremdes Bild unter ``home/nachbarin``."""
    fremd = tmp_path / "home" / FREMD / "geheim.png"
    fremd.parent.mkdir(parents=True)
    fremd.write_bytes(_mini_png(9, 9))
    return _mappe(tmp_path / "home" / "ich", bilder=3), fremd


def _hin(art: str, mappe: Path, fremd: Path) -> str:
    """Der Bildname, der auf ``fremd`` führt."""
    if art == "aufwärts":
        return os.path.relpath(fremd, mappe)
    if art == "ganzer Pfad":
        return str(fremd)
    if art == "Umweg":
        return "bilder/../" + os.path.relpath(fremd, mappe)
    if art == "Verknüpfung":
        (mappe / "zeiger.png").symlink_to(fremd)
        return "zeiger.png"
    (mappe / "tor").symlink_to(fremd.parent, target_is_directory=True)
    return "tor/geheim.png"


ARTEN = ["aufwärts", "ganzer Pfad", "Umweg", pytest.param("Verknüpfung", marks=verknuepft),
         pytest.param("Ordnerverknüpfung", marks=verknuepft)]


def _post(adresse: str, weg: str, rumpf: dict):
    leitung = http.client.HTTPConnection(urllib.parse.urlparse(adresse).netloc, timeout=30)
    try:
        leitung.request("POST", weg, json.dumps(rumpf), {"Content-Type": "application/json"})
        antwort = leitung.getresponse()
        return antwort.status, antwort.read()
    finally:
        leitung.close()


# ============================================ Satz 1: über einen Bildnamen greift nichts hinaus

@pytest.mark.parametrize("art", ARTEN)
def test_speichern_sieht_draussen_nicht_nach(lage, zugriffe, art):
    mappe, fremd = lage
    name = _hin(art, mappe, fremd)
    _benannt(mappe, name)
    p = projekt.oeffne(mappe)["projekt"]
    with zugriffe() as liste:
        projekt.speichere(p, mappe)
    assert liste and not _fremde(liste)
    danach = _lies(mappe)
    assert danach["bilder"][-1]["bild"] == name
    assert projekt.VERBORGENE_WEGE not in danach


@pytest.mark.parametrize("art", ARTEN)
def test_umbenennen_ueber_die_flaeche(server_modul, lage, zugriffe, art):  # noqa: F811
    mappe, fremd = lage
    name = _hin(art, mappe, fremd)
    heil = _benannt(mappe, name)
    with _Flaeche(server_modul, mappe) as adresse, zugriffe() as liste:
        for bild in (heil, name):                # ein heiles Bild und das seltsame selbst
            code, rumpf = _post(adresse, "/api/benennen",
                                {"ordner": str(mappe), "bild": bild, "titel": "Hof"})
            assert code == 200, rumpf
    assert liste and not _fremde(liste)
    danach = _lies(mappe)
    assert danach["bilder"][-1]["bild"] == name and danach["bilder"][-1]["titel"] == "Hof"
    assert projekt.VERBORGENE_WEGE not in danach


@pytest.mark.parametrize("feld", ["skizze", "ueber", "ergebnis", "ergebnisse", "unterlage", "eingangsbild",
                                  "lauf"])
def test_auch_die_skizze_die_herkunft_und_der_lauf(lage, zugriffe, feld):
    mappe, fremd = lage
    name = os.path.relpath(fremd, mappe)
    p = _lies(mappe)
    skizze = {"skizze": "skizze.png", "ueber": None, "stand": "offen", "ergebnis": None}
    if feld in ("unterlage", "eingangsbild"):
        p["bilder"][-1]["herkunft"] = {"unterlage": {"bild": name} if feld == "unterlage"
                                       else {"eingangsbild": name}}
    elif feld == "lauf":
        p["laeufe"] = [{"skizze": name}]
    else:
        skizze[feld.removesuffix("se")] = [name] if feld == "ergebnisse" else name
        p["skizzen"] = [skizze]
    _schreibe(mappe, p)
    with zugriffe() as liste:
        projekt.speichere(p, mappe)
    assert not _fremde(liste)
    danach = _lies(mappe)
    assert [danach.get(k) for k in ("bilder", "skizzen", "laeufe")] == [
        p.get(k) for k in ("bilder", "skizzen", "laeufe")]
    assert projekt.VERBORGENE_WEGE not in danach


@pytest.mark.parametrize("art", ARTEN)
def test_das_mappenpaket_sieht_draussen_nicht_nach(lage, zugriffe, art):
    mappe, fremd = lage
    name = _hin(art, mappe, fremd)
    heil = _benannt(mappe, name)
    with zugriffe() as liste:
        paket = mappenpaket.paket(mappe)
        eintrag, = mappenpaket.mappen_am_heim(mappe, rueckfall=mappe / "leer")["mappen"]
        with pytest.raises(mappenpaket.MappenpaketError):
            mappenpaket.datei(mappe, name)
    assert liste and not _fremde(liste)
    wege = [d["weg"] for d in paket["dateien"] if d["art"] == "bild"]
    assert heil in wege and len(wege) == eintrag["bilder"] == 2
    assert paket["projekt"]["bilder"][-1]["bild"] == name


def test_eine_kopierte_mappe_mit_dem_seltsamen_namen(lage, zugriffe):
    mappe, fremd = lage
    name = os.path.relpath(fremd, mappe)
    _benannt(mappe, name)
    kopie = mappe.with_name("Kopie")
    shutil.copytree(mappe, kopie)
    p = projekt.oeffne(kopie)["projekt"]
    with zugriffe() as liste:
        projekt.speichere(p, kopie)
        mappenpaket.paket(kopie)
    assert not _fremde(liste) and _lies(kopie)["bilder"][-1]["bild"] == name


def test_die_alte_pruefsumme_geht_beim_naechsten_speichern(lage):
    """Eine Mappe, die das alte Speichern schon einmal erwischt hat."""
    mappe, _ = lage
    p = _lies(mappe)
    p["bilder"][-1]["bild"] = weg = f"../../{projekt.NUTZER_ERSATZ}/geheim.png"
    p[projekt.VERBORGENE_WEGE] = {weg: {"art": "voll", "groesse_byte": 70, "summe": "ab" * 32}}
    _schreibe(mappe, p)
    projekt.speichere(projekt.oeffne(mappe)["projekt"], mappe)
    assert projekt.VERBORGENE_WEGE not in _lies(mappe)


def test_auch_einem_neu_vermerkten_namen_wird_nicht_nachgegangen(lage, zugriffe):
    mappe, fremd = lage
    p = _lies(mappe)
    projekt.vermerke_bild(p, bild=os.path.relpath(fremd, mappe), schicht="ai-imaging-layer")
    with zugriffe() as liste:
        projekt.speichere(p, mappe)
    assert not _fremde(liste) and projekt.VERBORGENE_WEGE not in _lies(mappe)


def test_ein_neu_vermerktes_bild_nennt_weiter_keinen_benutzer(lage):
    """Regel 3 gilt für alles, was die Visbox selbst dazuschreibt."""
    mappe, _ = lage
    p = _lies(mappe)
    projekt.vermerke_bild(p, bild="/home/vorname-nachname/b.png", schicht="ai-imaging-layer")
    projekt.speichere(p, mappe)
    assert _lies(mappe)["bilder"][-1]["bild"] == f"/home/{projekt.NUTZER_ERSATZ}/b.png"


# ============================================================ Satz 1: in der Mappe bleibt alles

@verknuepft
def test_wege_in_der_mappe_gehen_weiter(lage, tmp_path):
    mappe, _ = lage
    heil = _lies(mappe)["bilder"][-1]["bild"]        # genau dieses Bild bekommt die anderen Namen
    (mappe / "unter").mkdir()
    (mappe / "unter" / "tief.png").write_bytes(_mini_png(3, 3))
    (mappe / "zeiger.png").symlink_to("unter/tief.png")
    (mappe / "quer").symlink_to(mappe / "unter", target_is_directory=True)
    tuer = tmp_path / "tuer"
    tuer.symlink_to(mappe, target_is_directory=True)
    for ordner in (mappe, tuer):
        for name, ziel in ((heil, heil), (str(mappe / heil), heil), (str(ordner / heil), heil),
                           (f"../{mappe.name}/{heil}", heil), ("unter/../" + heil, heil),
                           ("zeiger.png", "unter/tief.png"), ("quer/tief.png", "unter/tief.png")):
            _benannt(mappe, name)
            assert ziel in [d["weg"] for d in mappenpaket.paket(ordner)["dateien"]], name
            assert mappenpaket.datei(ordner, ziel).read_bytes() == (mappe / ziel).read_bytes()


@verknuepft
def test_eine_verknuepfung_im_kreis_ist_ein_hinweis(lage):
    mappe, _ = lage
    (mappe / "kreis.png").symlink_to("kreis.png")
    _benannt(mappe, "kreis.png")
    eintrag, = mappenpaket.mappen_am_heim(mappe, rueckfall=mappe / "leer")["mappen"]
    assert eintrag["bilder"] == 2 and "beschädigten Namen" in eintrag["hinweis"]


# ============================================================== Satz 2: beim Modell wie bisher

def test_modell_und_umgebung_draussen_gehen_weiter(lage):
    mappe, fremd = lage
    for name in ("haus.glb", "umgebung.ply"):
        (fremd.parent / name).write_bytes(b"glTF" + name.encode())
    p = projekt.neu(mappe.with_name("Neu"), fremd.parent / "haus.glb", einstellungen={
        "kontext_ply": os.path.relpath(fremd.parent / "umgebung.ply", mappe),
        "eingangsbild": os.path.relpath(fremd, mappe)})
    p["import"] = {"glb": os.path.relpath(fremd.parent / "haus.glb", mappe)}
    neu = mappe.with_name("Neu")
    for _ in range(2):
        projekt.speichere(p, neu)
        auf = projekt.oeffne(neu)
        p = auf["projekt"]
        assert auf["modell_stand"] == projekt.MODELL_UNVERAENDERT
        assert mappenpaket.paket(neu)["dateien"][0]["art"] == "modell"
        for feld, datei in (("kontext_ply", fremd.parent / "umgebung.ply"), ("eingangsbild", fremd)):
            assert projekt.loese_pfad(p["einstellungen"][feld], neu).samefile(datei)


# ================================================== Satz 3: eine beschädigte hält keine auf

def _liste(adresse) -> dict:
    code, _, rumpf = _frage(adresse, "/knoten/mappen")
    assert code == 200, rumpf
    return {m["mappe"]: m for m in json.loads(rumpf)["mappen"]}


@pytest.mark.parametrize("name", NAMEN.values(), ids=NAMEN)
def test_die_liste_mit_einer_beschaedigten_mappe(server_modul, tmp_path, name):  # noqa: F811
    kaputt, heil = _mappe(tmp_path, "Kaputt"), _mappe(tmp_path, "Heil")
    _benannt(kaputt, name)
    with _Flaeche(server_modul, kaputt) as adresse:
        liste = _liste(adresse)
        assert liste["Kaputt"]["bilder"] == 2 and liste["Heil"]["bilder"] == 3
        assert liste["Kaputt"]["hinweis"] == ("Ein Bild oder eine Skizze hat einen beschädigten "
                                              "Namen und fehlt.")
        assert liste["Heil"]["hinweis"] is None
        for mappe, bilder in (("Heil", 3), ("Kaputt", 2)):
            code, _, rumpf = _frage(adresse, f"/knoten/mappe-paket?mappe={mappe}")
            wege = [d["weg"] for d in json.loads(rumpf)["dateien"] if d["art"] == "bild"]
            assert code == 200 and len(wege) == bilder
            code, _, rumpf = _frage(adresse, f"/knoten/mappe-datei?mappe={mappe}&weg="
                                    + urllib.parse.quote(wege[0]))
            assert code == 200 and rumpf == (tmp_path / mappe / wege[0]).read_bytes()
    assert heil.is_dir()


def _zerstoere(art: str, mappe: Path) -> None:
    p = _lies(mappe)
    if art == "keine Liste":
        p["bilder"] = 7
    elif art == "abgebrochen":
        (mappe / projekt.PROJEKTDATEI).write_text('{"schema": ', "utf-8")
        return
    elif art == "fremdes Format":
        p["schema"] = "anders/v9"
    elif art == "Modell keine Angabe":
        p["modell"] = ["haus.glb"]
    _schreibe(mappe, p)


def test_eine_mappe_mit_verbogener_bilderliste_oeffnet_und_sagt_was_fehlt(server_modul, tmp_path):  # noqa: F811
    """Bis A1630 R2 stand hier «lässt sich nicht lesen», obwohl sich die Mappe öffnen lässt."""
    kaputt, heil = _mappe(tmp_path, "Kaputt"), _mappe(tmp_path, "Heil")
    _zerstoere("keine Liste", kaputt)
    with _Flaeche(server_modul, heil) as adresse:
        liste = _liste(adresse)
        assert liste["Kaputt"]["hinweis"] == mappenpaket.SATZ_BILDERLISTE
        assert liste["Heil"]["hinweis"] is None


@pytest.mark.parametrize("art", ["abgebrochen", "fremdes Format", "Modell keine Angabe"])
def test_eine_unlesbare_mappe_steht_mit_hinweis_da(server_modul, tmp_path, art):  # noqa: F811
    kaputt, heil = _mappe(tmp_path, "Kaputt"), _mappe(tmp_path, "Heil")
    _zerstoere(art, kaputt)
    with _Flaeche(server_modul, heil) as adresse:
        liste = _liste(adresse)
        assert liste["Kaputt"]["hinweis"] == mappenpaket.SATZ_NICHT_LESBAR
        assert liste["Heil"]["bilder"] == 3 and liste["Heil"]["hinweis"] is None
        assert _frage(adresse, "/knoten/mappe-paket?mappe=Heil")[0] == 200


def test_ein_beschaedigter_weg_zum_modell(tmp_path):
    mappe = _mappe(tmp_path, "Kaputt")
    p = _lies(mappe)
    p["import"] = {"glb": "x" * 300 + ".glb"}
    p["bilder"][0]["bild"] = p["bilder"][1]["bild"] = LANG
    p["name"] = ["Haus"]
    _schreibe(mappe, p)
    eintrag, = mappenpaket.mappen_am_heim(mappe, rueckfall=tmp_path / "leer")["mappen"]
    assert (eintrag["name"], eintrag["modell"], eintrag["bilder"]) == ("Kaputt", False, 1)
    assert eintrag["hinweis"] == ("Der Weg zum Modell ist beschädigt; das Modell fehlt. "
                                  "2 Bilder oder Skizzen haben einen beschädigten Namen und fehlen.")


def test_eine_fehlende_datei_ist_kein_beschaedigter_name(tmp_path):
    mappe = _mappe(tmp_path, "Hof")
    _benannt(mappe, "ordner/geloescht.png")
    eintrag, = mappenpaket.mappen_am_heim(mappe, rueckfall=tmp_path / "leer")["mappen"]
    assert eintrag["bilder"] == 2 and eintrag["hinweis"] is None


@verknuepft
@pytest.mark.parametrize("ordner", ["y" * 61, "hof\udce4", "a\\b", " hof"])
def test_ein_ordnername_den_der_mac_abweist_nimmt_die_liste_nicht_mit(tmp_path, ordner):
    heil = _mappe(tmp_path, "Heil")
    try:
        shutil.copytree(heil, tmp_path / ordner)
    except OSError:
        pytest.skip("Dieses Dateisystem kennt den Namen nicht.")
    liste = mappenpaket.mappen_am_heim(heil, rueckfall=tmp_path / "leer")["mappen"]
    assert [m["mappe"] for m in liste] == ["Heil"]
    assert mappenpaket.finde("Heil", heil, rueckfall=tmp_path / "leer") == heil


def test_ein_gesperrter_ordner_nimmt_die_liste_nicht_mit(tmp_path, monkeypatch):
    heil = _mappe(tmp_path, "Heil")
    (tmp_path / "Gesperrt").mkdir()
    echt = Path.is_file

    def ist_datei(p, **k):
        if p.parent.name == "Gesperrt":
            raise PermissionError(13, "gesperrt")
        return echt(p, **k)
    monkeypatch.setattr(Path, "is_file", ist_datei)
    liste = mappenpaket.mappen_am_heim(heil, rueckfall=tmp_path / "leer")["mappen"]
    assert [m["mappe"] for m in liste] == ["Heil"]


# ============================================================= Satz 4: ein halbes Zeichen

@pytest.mark.parametrize("name", [HALB, "bild\udce4.png", "\udfff\ud83d.png"])
def test_mit_halbem_zeichen_speichern(server_modul, tmp_path, name):  # noqa: F811
    mappe = _mappe(tmp_path)
    heil = _benannt(mappe, "platzhalter.png")
    projekt.speichere(projekt.oeffne(mappe)["projekt"], mappe)
    datei = mappe / projekt.PROJEKTDATEI
    datei.write_bytes(datei.read_bytes().replace(b"platzhalter.png", json.dumps(name)[1:-1].encode()))
    vorher = datei.read_bytes().splitlines()
    with _Flaeche(server_modul, mappe) as adresse:
        code, rumpf = _post(adresse, "/api/benennen",
                            {"ordner": str(mappe), "bild": heil, "titel": "Hof für alle"})
        assert code == 200, rumpf
    nachher = datei.read_bytes().splitlines()
    assert len(vorher) == len(nachher)
    anders = [b.strip().split(b":")[0] for a, b in zip(vorher, nachher) if a != b]
    # Die Zeit zählt Sekunden und bleibt gleich, wenn es schnell geht.
    assert set(anders) - {b'"zuletzt_gespeichert"'} == {b'"stand_nr"', b'"titel"'} and len(anders) <= 3
    danach = _lies(mappe)
    assert danach["bilder"][-1]["bild"] == name and danach["bilder"][0]["titel"] == "Hof für alle"
