"""A1364 · «Texturen für das volle Bild»: die elf Materialien auch in 2K, sonst scheitert jede volle Bestellung.

Der Abruf läuft gegen den Stellvertreter aus ``test_a1206_bausteine`` (127.0.0.1); gelesen wird die Bestellung
mit ``kosmo_szene.lies_szene``, also dort, wo der Abholer sie vor jeder Rechnung prüft.
"""
from __future__ import annotations

import re
from pathlib import Path

import pytest
import test_a1206_bausteine as t
import test_a1341_geholt as g

from aiimaging import bausteine as B
from aiimaging import kosmo_szene, materialwahl, start, stimmung

pytestmark = g.pytestmark
server, _platz, heim, geholt = t.server, t._platz, g.heim, g.geholt
BEFEHL = "«visbox --nur-bausteine»"
ELF = sorted(materialwahl.BIBLIOTHEK)


@pytest.fixture(autouse=True)
def _orte_zurueck(monkeypatch):
    """``start._orte_der_bausteine`` schreibt in die Umgebung; nach der Probe gilt wieder die alte."""
    for n in g.NAMEN:
        monkeypatch.setenv(n, "")
    monkeypatch.setattr(start, "_GESETZTE_ORTE", set())


def _maengel(material: str | None = None, *, guete: str = "voll", himmel: dict | None = None) -> dict:
    render = {"materialien": {"fassade": {"id": material}}} if material else {"environment": himmel}
    return kosmo_szene.lies_szene({"geometry": {"path": "/x/m.glb", "format": "glb"}, "cameras": "auto", "render": render,
                                   "style": {"prompt": "a quiet house"}, "vis": {"guete": guete}})


# ------------------------------------------------------------------------------------- Satz 1
@pytest.mark.parametrize("material", ELF)
def test_nach_dem_abruf_geht_jedes_material_im_vollen_bild_und_in_der_vorschau(geholt, material):
    start._orte_der_bausteine()
    for guete, groesse in (("voll", "2K"), ("vorschau", "1K")):
        s = _maengel(material, guete=guete)
        assert s["maengel"] == () and s["materialien_dateien"]["fassade"]["groesse"] == groesse, s["maengel"]


def test_der_selbsttest_zaehlt_beide_groessen(geholt):
    assert "Texturen: da. Texturen für die Vorschau (1K) 11/11, für das volle Bild (2K) 11/11." in \
        g._neues_terminal(geholt, "--selbsttest")
    for p in (g._ordner(geholt) / "material").glob("backstein__*_2K-*"):
        p.unlink()
    z = g._zeile(g._neues_terminal(geholt, "--selbsttest"), "Texturen")
    assert z.startswith("Texturen: fehlt") and "(2K) 10/11" in z and f"Nächster Schritt: {BEFEHL}" in z, z


# ------------------------------------------------------------------------------------- Satz 2
def test_jedes_material_steht_in_1k_und_2k_in_der_tabelle():
    texturen = [f for f in B.DATEIEN if f.schluessel == "material"]
    assert {(f.name, f.datei) for f in texturen} == {
        (k, f"{e['asset']}_{a}-JPG.zip") for k, e in materialwahl.BIBLIOTHEK.items() for a in ("1K", "2K")}
    assert len(texturen) == 22 and len({f.sha256 for f in texturen}) == 22
    gross = {f.name: f.groesse for f in texturen if "_2K-" in f.datei}
    for f in texturen:
        assert f.adresse == f"https://ambientcg.com/get?file={f.datei}" and re.fullmatch(r"[0-9a-f]{64}", f.sha256)
        assert f.groesse > 0 and f.groesse <= gross[f.name]
    assert "2K-JPG" in t.HINWEIS.read_text(encoding="utf-8")


# ------------------------------------------------------------------------------------- Satz 3
def test_die_ansage_nennt_die_neue_gesamtgroesse(heim):
    lauf = B.Lauf(ordner=g._ordner(heim))
    assert B.umfang(lauf, B.fehlt(lauf)).startswith("rund 994 MB: ")


def test_wer_die_kleinen_texturen_hat_holt_nur_die_elf_grossen(server, heim):
    lauf = t._lauf(server, dateien=g._mit_groesse(server))
    assert t._holen(lauf)[0] == 0
    for p in (g._ordner(heim) / "material").glob("*_2K-*.jpg"):
        p.unlink()
    server.log.clear()
    rc, aus, _ = t._holen(lauf)
    assert rc == 0 and len(server.log) == 11 and all("_2K-JPG.zip" in z for z in server.log), server.log
    assert "(11 Dateien)" in aus


def test_scheitert_eine_grosse_textur_geht_die_vorschau_trotzdem(server, heim):
    """Auch dann, wenn der Abruf mitten in den grossen Dateien abbricht: die kleinen kommen zuerst."""
    erste = next(f.datei for f in B.DATEIEN if "_2K-JPG" in f.datei)
    rc, _, fehler = t._holen(t._lauf(server, dateien=t._dateien(server, falsch=erste)))
    assert rc == 3 and erste in fehler
    start._orte_der_bausteine()
    assert all(_maengel(m, guete="vorschau")["maengel"] == () for m in ELF)


def test_zu_wenig_platz_fuer_das_fehlende_wird_vor_dem_abruf_gesagt(server, heim, monkeypatch):
    platte = t.namedtuple("Platte", "total used free")
    lauf = t._lauf(server, dateien=B.DATEIEN)
    monkeypatch.setattr(B.shutil, "disk_usage", lambda p: platte(0, 0, 2_500_000_000))
    with pytest.raises(B.Abgewiesen, match=r"braucht es 2,\d GB, frei sind 2,5 GB\. Nächster Schritt"):
        t._holen(lauf)
    assert server.log == [] and not g._ordner(heim).exists()


# ------------------------------------------------------------------------------------- Satz 4
def test_eine_fehlende_textur_nennt_vor_der_rechnung_den_befehl(geholt):
    start._orte_der_bausteine()
    for p in (g._ordner(geholt) / "material").glob("backstein__*_2K-*_Roughness.jpg"):
        p.unlink()
    s = _maengel("backstein")
    satz = f"Textur 'backstein' (2K, Roughness) fehlt am Rechner. Nächster Schritt: {BEFEHL}."
    assert satz in s["maengel_endgueltig"], s["maengel_endgueltig"]
    offen = B.fehlt(B.dataclasses.replace(B.Lauf(ordner=g._ordner(geholt)), ausfuehren=t._Ausfuehren()))
    assert offen["material"][0] == 1, "der genannte Befehl holt diese Textur wirklich"


def test_ein_fehlender_himmel_nennt_den_befehl(geholt):
    start._orte_der_bausteine()
    next((g._ordner(geholt) / "himmel").glob("mittag__*_4k.hdr")).unlink()
    assert f"(4k) fehlt am Rechner. Nächster Schritt: {BEFEHL}." in _maengel(himmel={"preset": "mittag"})["maengel_endgueltig"][0]


def test_wer_noch_nichts_geholt_hat_liest_auch_vom_neustart(heim):
    for s in (_maengel("backstein"), _maengel(himmel={"preset": "mittag"})):
        assert s["maengel_endgueltig"][0].endswith(f"Nächster Schritt: {BEFEHL}, danach Visbox neu starten."), s["maengel"]


@pytest.mark.parametrize("fall", ["eigener_ordner", "eigenes_bild", "anderes_system"])
def test_der_befehl_steht_nur_wo_er_hilft(geholt, tmp_path, monkeypatch, fall):
    if fall == "eigener_ordner":
        for n in g.NAMEN:
            monkeypatch.setenv(n, str(tmp_path / "eigen"))
        saetze = [_maengel("backstein"), _maengel(himmel={"preset": "mittag"})]
    elif fall == "eigenes_bild":
        start._orte_der_bausteine()
        saetze = [_maengel(himmel={"preset": "mittag", "hdri": "mein_himmel"})]
    else:
        monkeypatch.setattr("platform.machine", lambda: "arm64")
        saetze = [_maengel("backstein"), _maengel(himmel={"preset": "mittag"})]
    for s in saetze:
        assert "fehlt am Rechner" in s["maengel_endgueltig"][0] and "nur-bausteine" not in s["maengel_endgueltig"][0]


def test_kein_satz_nennt_einen_pfad(heim):
    for s in (materialwahl.texturen("backstein"), materialwahl.texturen("backstein", ordner=g._ordner(heim) / "material"),
              stimmung.himmel_datei("mittag", stimmung.STIMMUNGEN["mittag"]["hdri"], ordner=Path(g._ordner(heim) / "himmel"))):
        assert "/" not in s["satz"], s["satz"]


def test_der_abruf_kennt_dieselben_pflichtkarten_wie_die_materialwahl():
    assert B.KARTEN_PFLICHT == materialwahl.KARTEN_PFLICHT and B.KARTEN == materialwahl.KARTEN


@pytest.mark.parametrize("zip_da", [True, False])
def test_eine_geloeschte_karte_wird_nachgeholt_auch_ohne_zip(server, heim, zip_da):
    lauf = t._lauf(server, dateien=g._mit_groesse(server))
    assert t._holen(lauf)[0] == 0
    karte = next((g._ordner(heim) / "material").glob("backstein__*_2K-*_Displacement.jpg"))
    karte.unlink()
    if not zip_da:
        for z in (g._ordner(heim) / "material" / "_zips").glob("*_2K-JPG.zip"):
            z.unlink()
    assert t._holen(lauf)[0] == 0 and karte.is_file()
