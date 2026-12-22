"""«Kein fremder Name im Modellpfad» (A1358): auch nicht relativ, auch nicht im Firmenordner.

Liegt die Mappe im eigenen Heim und das Modell bei einem Kollegen, stand dessen Name im
relativen Pfad (``../../<name>/…``). Er steht jetzt nirgends mehr in der Mappe. Damit das Modell
am selben Rechner trotzdem gefunden wird, merkt sich die Mappe den Fingerabdruck der Datei und
sucht beim Öffnen den Ordner, in dem genau diese Datei liegt, ganz gelesen. Passt keine, heisst
es «neu wählen», nie ein geratenes Modell.

Echte Mappen auf der Platte, echter Server auf 127.0.0.1.
"""
from __future__ import annotations

import json
import os
import urllib.parse
from pathlib import Path

import pytest

from aiimaging import arbeitsgang, auftrag, mappenpaket, projekt
from test_a1302_geteilter_ordner import _ablage, _gefunden, _glb, _konto, _runde, _Server

pwd = pytest.importorskip("pwd", reason="Die Lagen brauchen ein Kontenverzeichnis.")

KOLLEGIN = "kollegin-nebenan"
PLATZ = auftrag.NUTZER_ERSATZ


@pytest.fixture
def heime(tmp_path, monkeypatch):
    """Eigenes Heim und das der Kollegin nebeneinander, wie auf einem gemeinsamen Rechner."""
    ich = tmp_path / "home" / "ich-selbst"
    sie = tmp_path / "home" / KOLLEGIN
    for o in (ich, sie):
        o.mkdir(parents=True)
    monkeypatch.setenv("HOME", str(ich))
    return ich, sie


def _konten(monkeypatch, *paare):
    alle = [*pwd.getpwall(), *(_konto(n, h, 61500 + i) for i, (n, h) in enumerate(paare))]
    monkeypatch.setattr(pwd, "getpwall", lambda: alle)


def _text(mappe: Path) -> str:
    return (mappe / projekt.PROJEKTDATEI).read_text(encoding="utf-8")


def _fehlt(auf: dict) -> None:
    assert auf["modell_stand"] == projekt.MODELL_FEHLT
    assert "neu wählen" in auf["modell_grund"]


def _anders(pfad: Path) -> Path:
    """Eine andere gültige Datei an derselben Stelle: gleiche Grösse, anderer Inhalt."""
    _glb(pfad)
    pfad.write_bytes(pfad.read_bytes().replace(b"Wand", b"Dach"))
    return pfad


# ------------------------------------------------------------ Satz 1 und 2: Heim neben Heim

def test_der_name_der_kollegin_steht_nirgends_und_das_modell_wird_gefunden(heime):
    ich, sie = heime
    modell, mappe = _glb(sie / "bauten" / "haus.glb"), ich / "projekte" / "mappe"
    auf, text = _runde(mappe, modell)
    assert KOLLEGIN not in text
    assert auf["projekt"]["modell"]["pfad"] == f"../../../{PLATZ}/bauten/haus.glb"
    assert KOLLEGIN not in json.dumps(auf["projekt"], ensure_ascii=False), "auch nicht im Speicher"
    _gefunden(auf, mappe, modell)
    assert auf["projekt"]["regel3_ersetzt"] == 1


def test_auch_nach_mehrmaligem_speichern_wird_es_gefunden(heime):
    ich, sie = heime
    modell, mappe = _glb(sie / "haus.glb"), ich / "mappe"
    auf, _ = _runde(mappe, modell)
    for _ in range(3):
        projekt.speichere(auf["projekt"], mappe)
        auf = projekt.oeffne(mappe)
        _gefunden(auf, mappe, modell)
        assert KOLLEGIN not in _text(mappe) and auf["projekt"]["regel3_ersetzt"] == 1


def test_wechselt_das_modell_ins_eigene_heim_bleibt_kein_abdruck_zurueck(heime):
    ich, sie = heime
    mappe, eigen = ich / "mappe", _glb(ich / "haus.glb")
    auf, _ = _runde(mappe, _glb(sie / "haus.glb"))
    auf["projekt"]["modell"]["pfad"] = projekt.pfad_fuer_die_mappe(eigen, mappe)
    projekt.speichere(auf["projekt"], mappe)
    assert "verborgene_wege" not in _text(mappe)


def test_die_durchgereichte_glb_und_die_vorige_fassung_ebenso(heime):
    ich, sie = heime
    a, b, mappe = _glb(sie / "a.glb"), _anders(sie / "b.glb"), ich / "mappe"
    arbeitsgang.lege_an(mappe, a)
    arbeitsgang.ersetze_modell(mappe, b)
    p = projekt.oeffne(mappe)["projekt"]
    assert KOLLEGIN not in _text(mappe)
    assert projekt.loese_pfad(p["import"]["glb"], mappe).samefile(b)
    assert projekt.glb_stand(p, mappe)["stand"] == projekt.GLB_UNVERAENDERT
    assert projekt.loese_pfad(p["modell_fassungen"][0]["pfad"], mappe).samefile(a)


def test_andere_pfade_der_mappe_nennen_sie_auch_nicht(heime):
    """Umgebung, Notizen, Schlüssel: Der Name ist an jeder Stelle derselbe Name."""
    ich, sie = heime
    modell, mappe = _glb(sie / "haus.glb"), ich / "mappe"
    splat = sie / "umgebung.ply"
    splat.write_bytes(b"ply\n")
    p = projekt.neu(mappe, modell, einstellungen={
        "kontext_ply": projekt.pfad_fuer_die_mappe(splat, mappe),
        "notiz": f"Der Plan liegt in {sie}/plan.pdf und in {sie}.",
        f"{sie}/plan.pdf": 1})
    projekt.speichere(p, mappe)
    assert KOLLEGIN not in _text(mappe)
    q = projekt.oeffne(mappe)["projekt"]["einstellungen"]
    assert projekt.loese_pfad(q["kontext_ply"], mappe).samefile(splat)
    assert "plan.pdf" in q["notiz"]


def test_ein_anderes_modell_am_selben_ort_wird_nie_gemeldet(heime):
    ich, sie = heime
    modell, mappe = _glb(sie / "haus.glb"), ich / "mappe"
    _runde(mappe, modell)
    _anders(modell)
    auf = projekt.oeffne(mappe)
    _fehlt(auf)
    assert not projekt.loese_pfad(auf["projekt"]["modell"]["pfad"], mappe).exists()


def test_das_modell_eines_dritten_wird_nicht_genommen(heime):
    ich, sie = heime
    modell, mappe = _glb(sie / "haus.glb"), ich / "mappe"
    _runde(mappe, modell)
    _anders(sie.parent / "dritter" / "haus.glb")
    _gefunden(projekt.oeffne(mappe), mappe, modell)
    modell.unlink()
    _fehlt(projekt.oeffne(mappe))


def test_bei_zwei_gleichen_dateien_gilt_eine_davon(heime):
    """Ein abgeglichener Projektordner: Ganz gelesen und gleich heisst, es ist dasselbe Modell."""
    ich, sie = heime
    modell, mappe = _glb(sie / "haus.glb"), ich / "mappe"
    arbeitsgang.lege_an(mappe, modell)
    zweite = _glb(sie.parent / "dritter" / "haus.glb")
    for _ in range(2):
        auf = projekt.oeffne(mappe)
        assert auf["modell_stand"] == projekt.MODELL_UNVERAENDERT, auf["modell_grund"]
        assert projekt.loese_pfad(auf["projekt"]["modell"]["pfad"], mappe).read_bytes() == zweite.read_bytes()
        arbeitsgang.ersetze_modell(mappe, modell)       # neu wählen führt nie in eine Sackgasse


def _gross(pfad: Path, mitte: bytes) -> Path:
    """Gleiche Grösse, gleicher Anfang, gleiches Ende: Nur die Mitte unterscheidet zwei Varianten."""
    pfad.parent.mkdir(parents=True, exist_ok=True)
    pfad.write_bytes(b"glTF" + b"0" * 60 + mitte + b"0" * 60 + b"Ende")
    return pfad


@pytest.fixture
def kleine_schwelle(monkeypatch):
    """Was sonst erst über 64 MB gilt, gilt hier schon für wenige Bytes."""
    vorgaben = dict(projekt.fingerabdruck.__kwdefaults__, voll_bis_byte=32, fenster_byte=16)
    monkeypatch.setattr(projekt.fingerabdruck, "__kwdefaults__", vorgaben)


def test_die_variante_eines_dritten_faellt_auch_bei_grossen_dateien_auf(heime, kleine_schwelle):
    ich, sie = heime
    modell, mappe = _gross(sie / "haus.glb", b"ORIGINAL"), ich / "mappe"
    auf, _ = _runde(mappe, modell)
    assert auf["projekt"]["modell"]["abdruck"]["art"] == "anfang_und_ende", "sonst prüft die Probe nichts"
    variante = _gross(sie.parent / "dritter" / "haus.glb", b"VARIANTE")
    assert projekt.fingerabdruck(variante) == projekt.fingerabdruck(modell)
    _gefunden(projekt.oeffne(mappe), mappe, modell)
    modell.unlink()
    _fehlt(projekt.oeffne(mappe))
    _gross(modell, b"GEAENDRT")
    _fehlt(projekt.oeffne(mappe))


def test_eine_grosse_datei_wird_je_stand_nur_einmal_ganz_gelesen(heime, kleine_schwelle, monkeypatch):
    ich, sie = heime
    modell, mappe = _gross(sie / "haus.glb", b"ORIGINAL"), ich / "mappe"
    ganz, echt = [], projekt.fingerabdruck

    def zaehle(pfad, **k):
        r = echt(pfad, **k)
        ganz.append(pfad) if r["art"] == "voll" else None
        return r
    monkeypatch.setattr(projekt, "fingerabdruck", zaehle)
    arbeitsgang.lege_an(mappe, modell)
    for _ in range(3):
        projekt.speichere(projekt.oeffne(mappe)["projekt"], mappe)
    assert len(ganz) == 1
    st = modell.stat()
    _gross(modell, b"GEAENDRT")
    os.utime(modell, ns=(st.st_atime_ns, st.st_mtime_ns))    # ein Abgleich stellt die Zeit zurück
    _fehlt(projekt.oeffne(mappe))


def test_ein_lesefehler_wird_nicht_gemerkt(heime, monkeypatch):
    ich, sie = heime
    modell, mappe = _glb(sie / "haus.glb"), ich / "mappe"
    _runde(mappe, modell)
    projekt._ganzer_abdruck.cache_clear()
    echt = projekt.fingerabdruck
    monkeypatch.setattr(projekt, "fingerabdruck", lambda p, **k: {
        "art": None, "groesse_byte": Path(p).stat().st_size if Path(p).exists() else None, "summe": None})
    assert projekt.oeffne(mappe)["modell_stand"] != projekt.MODELL_UNVERAENDERT
    monkeypatch.setattr(projekt, "fingerabdruck", echt)
    _gefunden(projekt.oeffne(mappe), mappe, modell)


def test_langes_lesen_gibt_ein_lebenszeichen_ohne_namen(heime, monkeypatch, caplog):
    ich, sie = heime
    monkeypatch.setattr(projekt, "LEBENSZEICHEN_S", 0)
    _runde(ich / "mappe", _glb(sie / "haus.glb"))
    saetze = [r.getMessage() for r in caplog.records if r.name == projekt.__name__]
    assert saetze and all("Modell" in t and "MB" in t for t in saetze)
    assert KOLLEGIN not in caplog.text


def test_kurzes_lesen_schweigt(heime, caplog):
    ich, sie = heime
    _runde(ich / "mappe", _glb(sie / "haus.glb"))
    assert not [r for r in caplog.records if r.name == projekt.__name__]


def test_der_satz_nennt_auch_die_aenderung(heime):
    ich, sie = heime
    modell, mappe = _glb(sie / "haus.glb"), ich / "mappe"
    _runde(mappe, modell)
    _anders(modell)
    assert "oder wurde geändert" in projekt.oeffne(mappe)["modell_grund"]


def test_eine_alte_mappe_verliert_ein_gerade_fehlendes_modell_nicht(heime):
    """So schrieb die Vorgängerin: der Name im Weg, kein Feld. Beim ersten Speichern fehlt die Datei."""
    ich, sie = heime
    modell, mappe = _glb(sie / "haus.glb"), ich / "mappe"
    p = projekt.neu(mappe, modell)
    mappe.mkdir(exist_ok=True)
    (mappe / projekt.PROJEKTDATEI).write_text(json.dumps(p), encoding="utf-8")
    assert KOLLEGIN in _text(mappe)
    modell.rename(sie / "weg.glb")
    projekt.speichere(projekt.oeffne(mappe)["projekt"], mappe)
    assert KOLLEGIN not in _text(mappe)
    (sie / "weg.glb").rename(modell)
    _gefunden(projekt.oeffne(mappe), mappe, modell)


def test_ein_abdruck_von_anfang_und_ende_ist_dafuer_kein_beleg(heime, kleine_schwelle):
    ich, sie = heime
    modell, mappe = _gross(sie / "haus.glb", b"ORIGINAL"), ich / "mappe"
    p = projekt.neu(mappe, modell)
    modell.unlink()
    projekt.speichere(p, mappe)
    assert "verborgene_wege" not in _text(mappe)
    _gross(sie.parent / "dritter" / "haus.glb", b"VARIANTE")
    _fehlt(projekt.oeffne(mappe))


def test_eine_grosse_datei_die_wiederkommt_wird_gefunden(heime, kleine_schwelle):
    """Der Abdruck am Modell deckt hier nur Anfang und Ende; gemerkt ist der ganze."""
    ich, sie = heime
    modell, mappe = _gross(sie / "haus.glb", b"ORIGINAL"), ich / "mappe"
    _runde(mappe, modell)
    modell.rename(sie / "weg.glb")
    projekt.speichere(projekt.oeffne(mappe)["projekt"], mappe)
    (sie / "weg.glb").rename(modell)
    _gefunden(projekt.oeffne(mappe), mappe, modell)


def test_gelesen_wird_nur_was_gleich_gross_ist(heime, monkeypatch):
    ich, sie = heime
    modell, mappe = _glb(sie / "haus.glb"), ich / "mappe"
    _runde(mappe, modell)
    fremd = sie.parent / "dritter" / "haus.glb"
    fremd.parent.mkdir()
    fremd.write_bytes(modell.read_bytes() + b" ")
    gelesen, echt = [], projekt.fingerabdruck
    monkeypatch.setattr(projekt, "fingerabdruck", lambda q, **k: gelesen.append(Path(q)) or echt(q, **k))
    _gefunden(projekt.oeffne(mappe), mappe, modell)
    assert gelesen and fremd.resolve() not in gelesen


def test_zwei_gleich_lautende_wege_ausserhalb_der_modelle(heime):
    """Umgebung bei der einen, Eingangsbild beim anderen, gleicher Dateiname: Beide bleiben sie selbst."""
    ich, sie = heime
    mappe, a, b = ich / "mappe", sie / "u.dat", sie.parent / "dritter" / "u.dat"
    b.parent.mkdir()
    a.write_bytes(b"eins")
    b.write_bytes(b"zwei")
    p = projekt.neu(mappe, _glb(sie / "haus.glb"), einstellungen={
        "kontext_ply": projekt.pfad_fuer_die_mappe(a, mappe), "eingangsbild": projekt.pfad_fuer_die_mappe(b, mappe)})
    for _ in range(3):
        projekt.speichere(p, mappe)
        p = projekt.oeffne(mappe)["projekt"]
        e = p["einstellungen"]
        assert projekt.loese_pfad(e["kontext_ply"], mappe).samefile(a)
        assert projekt.loese_pfad(e["eingangsbild"], mappe).samefile(b)
        assert KOLLEGIN not in _text(mappe) and "dritter" not in _text(mappe)


def test_ein_relativer_weg_mitten_im_text_nennt_sie_auch_nicht(heime):
    ich, sie = heime
    mappe = ich / "mappe"
    p = projekt.neu(mappe, _glb(sie / "haus.glb"), einstellungen={
        "notiz": f"Plan: ../../{KOLLEGIN}/plan.pdf, siehe auch ../../{KOLLEGIN}-alt/x"})
    projekt.speichere(p, mappe)
    notiz = projekt.oeffne(mappe)["projekt"]["einstellungen"]["notiz"]
    assert notiz == f"Plan: ../../{PLATZ}/plan.pdf, siehe auch ../../{KOLLEGIN}-alt/x"


def test_zwei_personen_mit_demselben_restlichen_weg_werden_nie_verwechselt(heime):
    """Modell bei der einen, vorige Fassung beim anderen: Beide Wege lauten gleich."""
    ich, sie = heime
    alt, neu, mappe = _anders(sie.parent / "dritter" / "haus.glb"), _glb(sie / "haus.glb"), ich / "mappe"
    p = projekt.neu(mappe, alt)
    projekt.speichere(p, mappe)
    projekt.neue_fassung(p, mappe, neu)
    projekt.speichere(p, mappe)
    for _ in range(3):
        auf = projekt.oeffne(mappe)
        vorige = auf["projekt"]["modell_fassungen"][0]["pfad"]
        assert projekt.loese_pfad(vorige, mappe).samefile(alt), "die vorige Fassung zeigt auf das Modell"
        _gefunden(auf, mappe, neu)
        projekt.speichere(auf["projekt"], mappe)
    neu.unlink()
    auf = projekt.oeffne(mappe)
    _fehlt(auf)
    projekt.speichere(auf["projekt"], mappe)
    _fehlt(projekt.oeffne(mappe))


def test_dieselbe_datei_neu_gespeichert_bleibt_auffindbar(heime):
    """Modell und vorige Fassung sind derselbe Weg und dieselbe Datei: Das ist eindeutig."""
    ich, sie = heime
    modell, mappe = _glb(sie / "haus.glb"), ich / "mappe"
    arbeitsgang.lege_an(mappe, modell)
    arbeitsgang.ersetze_modell(mappe, _anders(modell))
    _gefunden(projekt.oeffne(mappe), mappe, modell)


def test_ein_verweis_auf_denselben_ordner_ist_kein_zweiter_treffer(heime):
    ich, sie = heime
    modell, mappe = _glb(sie / "haus.glb"), ich / "mappe"
    (sie.parent / "kurzname").symlink_to(sie, target_is_directory=True)
    _gefunden(_runde(mappe, modell)[0], mappe, modell)


def test_ein_verschwundenes_modell_kommt_wieder(heime):
    """Gespeichert, während die Datei fehlt: Der Fingerabdruck bleibt, die Datei wird wieder gefunden."""
    ich, sie = heime
    modell, mappe = _glb(sie / "haus.glb"), ich / "mappe"
    auf, _ = _runde(mappe, modell)
    modell.rename(sie / "weg.glb")
    projekt.speichere(projekt.oeffne(mappe)["projekt"], mappe)
    _fehlt(projekt.oeffne(mappe))
    (sie / "weg.glb").rename(modell)
    _gefunden(projekt.oeffne(mappe), mappe, modell)


def test_ohne_abdruck_in_der_mappe_wird_nicht_gesucht(heime):
    """Von Hand oder aus fremder Quelle: Ohne Beleg gibt es keinen Treffer, und nichts bricht ab."""
    ich, sie = heime
    modell, mappe = _glb(sie / "haus.glb"), ich / "mappe"
    _runde(mappe, modell)
    datei = mappe / projekt.PROJEKTDATEI
    for kaputt in (None, [], "x", {f"../../{PLATZ}/haus.glb": "x"}, {f"../../{PLATZ}/haus.glb": [1, None]},
                   {f"../../{PLATZ}/haus.glb": {}}, {f"../../{PLATZ}/haus.glb": {"summe": 1}}):
        p = json.loads(_text(mappe))
        p["verborgene_wege"] = kaputt
        datei.write_text(json.dumps(p), encoding="utf-8")
        _fehlt(projekt.oeffne(mappe))


def test_ein_heim_ausserhalb_von_home_bleibt_ungenannt(heime, tmp_path, monkeypatch):
    """Das Heim liegt auf einer eigenen Platte, der Ordner darüber heisst irgendwie."""
    ich, _ = heime
    fern = tmp_path / "platte" / "leute" / "vorname-nachname"
    modell, mappe = _glb(fern / "haus.glb"), ich / "mappe"
    _konten(monkeypatch, ("vnachname", fern))
    auf, text = _runde(mappe, modell)
    assert "nachname" not in text
    _gefunden(auf, mappe, modell)
    projekt.speichere(auf["projekt"], mappe)
    assert projekt.oeffne(mappe)["projekt"]["regel3_ersetzt"] == 1, "die Mappe sagt weiter, dass etwas fehlt"


def test_ein_verweis_als_heim_verraet_den_ordner_dahinter_nicht(heime, tmp_path, monkeypatch):
    ich, _ = heime
    fern = tmp_path / "platte" / "leute" / "vorname-nachname"
    modell, mappe = _glb(fern / "haus.glb"), ich / "mappe"
    verweis = tmp_path / "home" / "platte" / "kurz"
    verweis.parent.mkdir()
    verweis.symlink_to(fern, target_is_directory=True)
    _konten(monkeypatch, ("vnachname", verweis))
    auf, text = _runde(mappe, verweis / "haus.glb")
    assert "nachname" not in text
    _gefunden(auf, mappe, modell)
    # Von Hand eingetragen, geht der Weg über den Verweis selbst: Auch der ist ein Name.
    assert "kurz" not in projekt._saeubere_modellpfad("../../platte/kurz/haus.glb", mappe)[0]


# ------------------------------------------------------------ Satz 3: der Firmenordner

def _firma(tmp_path, monkeypatch, *, aufgezaehlt: bool) -> Path:
    heim = tmp_path / "home" / "firma-ag" / "vorname-nachname"
    heim.mkdir(parents=True)
    if aufgezaehlt:
        _konten(monkeypatch, ("vnachname", heim))
    else:                                   # der Verzeichnisdienst kennt nur den Besitzer
        monkeypatch.setattr(pwd, "getpwuid", lambda uid: _konto("vnachname", heim))
    return heim


@pytest.mark.parametrize("aufgezaehlt", [True, False])
def test_im_firmenordner_steht_weder_die_firma_noch_die_person(heime, tmp_path, monkeypatch, aufgezaehlt):
    heim = _firma(tmp_path, monkeypatch, aufgezaehlt=aufgezaehlt)
    auf, text = _runde(tmp_path / "daten" / "mappe", _glb(heim / "haus.glb"))
    assert "nachname" not in text and "firma-ag" not in text
    assert auf["projekt"]["modell"]["pfad"].endswith(f"home/{PLATZ}/{PLATZ}/haus.glb")
    _fehlt(auf)


def test_im_firmenordner_verraten_auch_die_spuren_die_person(heime, tmp_path):
    heim = tmp_path / "home" / "firma-ag" / "vorname-nachname"
    (heim / ".ssh").mkdir(parents=True)
    (tmp_path / "home" / "firma-ag").chmod(0o2775)
    _, text = _runde(tmp_path / "daten" / "mappe", _glb(heim / "haus.glb"))
    assert "nachname" not in text


@pytest.mark.skipif(os.name == "nt" or os.geteuid() != 0, reason="Nur root kann einen Ordner verschenken.")
def test_im_firmenordner_ist_ein_unbekannter_besitzer_ein_zweifel(heime, tmp_path):
    """Das Konto ist gelöscht oder der Verzeichnisdienst nicht da: Der Name fehlt, das Modell nicht."""
    heim = _ablage(tmp_path, "home", "firma-ag") / "vorname-nachname"
    heim.mkdir()
    os.chown(heim, 61234, -1)
    modell, mappe = _glb(heim / "haus.glb"), tmp_path / "daten" / "mappe"
    auf, text = _runde(mappe, modell)
    assert "nachname" not in text
    _gefunden(auf, mappe, modell)


def test_zwei_personen_derselben_firma(heime, tmp_path, monkeypatch):
    firma = tmp_path / "home" / "firma-ag"
    ich, sie = firma / "ich-selbst", firma / "vorname-nachname"
    modell, mappe = _glb(sie / "haus.glb"), ich / "mappe"
    monkeypatch.setenv("HOME", str(ich))
    _konten(monkeypatch, ("ich", ich), ("vnachname", sie))
    auf, text = _runde(mappe, modell)
    assert "nachname" not in text
    _gefunden(auf, mappe, modell)


def test_die_person_im_firmenordner_steht_auch_in_keinem_freien_text(heime, tmp_path, monkeypatch):
    heim = _firma(tmp_path, monkeypatch, aufgezaehlt=True)
    mappe = tmp_path / "daten" / "mappe"
    p = projekt.neu(mappe, _glb(heim / "haus.glb"), einstellungen={
        "notiz": f"siehe {heim}/plan.pdf", "kontext_ply": f"../../home/{heim.parent.name}/{heim.name}/k.ply"})
    projekt.speichere(p, mappe)
    assert "nachname" not in _text(mappe)


# ------------------------------------------------------------ Satz 4: was gefunden wird, bleibt

def test_eine_ablage_bleibt_mit_namen_stehen(heime, tmp_path):
    ablage = _ablage(tmp_path, "home", "gemeinsam")
    modell, mappe = _glb(ablage / "bauten" / "haus.glb"), heime[0] / "mappe"
    auf, text = _runde(mappe, modell)
    _gefunden(auf, mappe, modell)
    assert PLATZ not in text and "verborgene_wege" not in text


@pytest.mark.parametrize("ordner", [".cache", ".config"])
def test_ein_projekt_mit_werkzeugordner_macht_die_ablage_nicht_zum_heim(heime, tmp_path, ordner):
    """Viele Programme legen «.cache» neben die Arbeit; ein Heim hat mehr."""
    modell = _glb(_ablage(tmp_path, "home", "gemeinsam") / "projekt" / "haus.glb")
    (modell.parent / ordner).mkdir()
    mappe = tmp_path / "daten" / "mappe"
    auf, text = _runde(mappe, modell)
    _gefunden(auf, mappe, modell)
    assert PLATZ not in text


def test_dasselbe_im_eigenen_heim(heime, tmp_path):
    modell, mappe = _glb(heime[0] / "projekt" / "haus.glb"), tmp_path / "daten" / "mappe"
    (modell.parent / ".ssh").mkdir()
    auf, _ = _runde(mappe, modell)
    assert auf["projekt"]["modell"]["pfad"] == "~/projekt/haus.glb"
    _gefunden(auf, mappe, modell)


@pytest.mark.skipif(os.name == "nt" or os.geteuid() != 0, reason="Nur root kann einen Ordner verschenken.")
def test_ein_netzlaufwerk_mit_fremden_nummern_behaelt_seine_ordner(heime, tmp_path):
    """Dort kennt der Rechner oft keinen Besitzer: Ausserhalb von «home» sagt das nichts."""
    ablage = tmp_path / "nas" / "projekte"
    ablage.mkdir(parents=True)
    os.chown(ablage, 61234, -1)
    auf, _ = _runde(tmp_path / "daten" / "mappe", _glb(ablage / "haus.glb"))
    assert auf["projekt"]["modell"]["pfad"] == "../../nas/projekte/haus.glb"


def test_der_ordner_eines_systemkontos_bleibt_stehen(heime, tmp_path, monkeypatch):
    netz = tmp_path / "srv" / "www"
    konten = [*pwd.getpwall(), _konto("www-data", netz, 33)]
    monkeypatch.setattr(pwd, "getpwall", lambda: konten)
    auf, _ = _runde(tmp_path / "daten" / "mappe", _glb(netz / "haus.glb"))
    assert auf["projekt"]["modell"]["pfad"] == "../../srv/www/haus.glb"


def test_ein_ordner_ohne_beleg_wird_ersetzt_und_trotzdem_gefunden(tmp_path, monkeypatch):
    """Zwei Projektordner nebeneinander auf einem Laufwerk, dessen oberster Ordner «home» heisst."""
    monkeypatch.setenv("HOME", str(tmp_path / "ich"))
    a, b = tmp_path / "home" / "projekt-a", tmp_path / "home" / "projekt-b"
    auf, _ = _runde(a / "mappe", _glb(b / "haus.glb"))
    _gefunden(auf, a / "mappe", b / "haus.glb")


@pytest.mark.parametrize("weg", ["daten/haus.glb", "daten/backup/haus.glb", "daten/mail/haus.glb"])
def test_gewoehnliche_ordner_bleiben_unberuehrt(heime, tmp_path, weg):
    """Ein Systemkonto heisst «backup» oder «mail»: Das macht einen Ordner nicht zur Person."""
    mappe = tmp_path / "anders" / "mappe"
    auf, text = _runde(mappe, _glb(tmp_path / weg))
    assert auf["projekt"]["modell"]["pfad"] == f"../../{weg}" and PLATZ not in text


# ------------------------------------------------------------ Satz 6: «home» im eigenen Heim

@pytest.mark.parametrize("eltern", ["home", "Users"])
def test_ein_ordner_namens_home_im_eigenen_heim(heime, tmp_path, eltern):
    ich, _ = heime
    modell = _glb(ich / eltern / "entwurf" / "haus.glb")
    mappe = tmp_path / "daten" / "mappe"
    auf, text = _runde(mappe, modell)
    assert auf["projekt"]["modell"]["pfad"] == f"~/{eltern}/entwurf/haus.glb"
    _gefunden(auf, mappe, modell)
    assert "ich-selbst" not in text


def test_dasselbe_mit_der_mappe_im_eigenen_heim(heime):
    ich, _ = heime
    modell, mappe = _glb(ich / "home" / "entwurf" / "haus.glb"), ich / "mappe"
    _gefunden(_runde(mappe, modell)[0], mappe, modell)


def test_die_sicherung_eines_fremden_heims_im_eigenen_nennt_es_nicht(heime, tmp_path):
    ich, _ = heime
    sicherung = ich / "home" / "vorname-nachname"
    (sicherung / ".config").mkdir(parents=True)
    _, text = _runde(tmp_path / "daten" / "mappe", _glb(sicherung / "haus.glb"))
    assert "nachname" not in text


@pytest.mark.parametrize("heim", ["/", "eltern"])
def test_ein_heim_ueber_allem_macht_fremde_ordner_nicht_zu_eigenen(heime, tmp_path, monkeypatch, heim):
    """Dienste laufen oft mit ``HOME=/``: Dann läge jeder Ordner «im eigenen Heim»."""
    ich, sie = heime
    monkeypatch.setenv("HOME", "/" if heim == "/" else str(sie.parent))
    _, text = _runde(tmp_path / "home" / "dienst" / "mappe", _glb(sie / "haus.glb"))
    assert KOLLEGIN not in text


# ------------------------------------------------------------ der Weg des Produkts

def test_das_paket_fuer_den_mac_nennt_sie_nicht(heime):
    ich, sie = heime
    modell, mappe = _glb(sie / "haus.glb"), ich / "mappe"
    arbeitsgang.lege_an(mappe, modell)
    paket = mappenpaket.paket(mappe)
    assert KOLLEGIN not in json.dumps(paket, ensure_ascii=False)
    assert mappenpaket.datei(mappe, mappenpaket.MODELL_WEG).samefile(modell)


def test_der_echte_server_findet_das_modell_nach_einem_neustart(heime):
    ich, sie = heime
    modell, mappe = _glb(sie / "haus.glb"), ich / "mappe"
    frage = "/api/projekt?" + urllib.parse.urlencode({"ordner": str(mappe)})
    with _Server(ich) as s:
        assert s.frage("/api/anlegen", {"ordner": str(mappe), "modell": str(modell)})["angelegt"]
    with _Server(ich) as s:
        antwort = s.frage(frage)
    assert antwort["modell"]["stand"] == projekt.MODELL_UNVERAENDERT, antwort["modell"]["grund"]
    assert KOLLEGIN not in antwort["modell"]["pfad"] and KOLLEGIN not in _text(mappe)
