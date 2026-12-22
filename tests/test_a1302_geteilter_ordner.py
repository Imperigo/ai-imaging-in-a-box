"""«Geteilter Ordner bleibt gefunden» (A1302): das Modell in der Büroablage, die Mappe daneben.

Die Säuberung nach Regel 3 las jeden Ordner nach ``/home/`` und ``/Users/`` als Benutzernamen.
Eine gemeinsame Ablage dort wurde beim Speichern zu ``<nutzer>``, und beim nächsten Öffnen
meldete die Mappe «An diesem Pfad liegt keine Datei mehr», obwohl die Datei dalag.

Beide Hälften werden hier geprüft, nie nur eine: **der Ordner wird gefunden** und **der Name
eines Benutzers steht nicht in der Mappe**, weder der eigene noch der eines anderen Kontos.

Echte Mappen auf der Platte, echter Server auf 127.0.0.1, die Konten dieses Rechners.
"""
from __future__ import annotations

import json
import os
import socket
import struct
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from pathlib import Path

import pytest

from aiimaging import auftrag, projekt

pwd = pytest.importorskip("pwd", reason="Ohne Kontenverzeichnis (Windows) wird immer gesäubert.")

WURZEL = Path(__file__).resolve().parents[1]


def _glb(pfad: Path) -> Path:
    """Eine winzige gültige glb: ein Dreieck, im Repo erzeugt (Regel 3)."""
    ecken = struct.pack("<9f", 0, 0, 0, 4, 0, 0, 0, 3, 0)
    kopf = json.dumps({
        "asset": {"version": "2.0", "generator": "Probe"}, "scene": 0,
        "scenes": [{"nodes": [0]}], "nodes": [{"mesh": 0, "name": "Wand"}],
        "meshes": [{"primitives": [{"attributes": {"POSITION": 0}}]}],
        "accessors": [{"bufferView": 0, "componentType": 5126, "count": 3, "type": "VEC3",
                       "min": [0, 0, 0], "max": [4, 3, 0]}],
        "bufferViews": [{"buffer": 0, "byteLength": len(ecken)}],
        "buffers": [{"byteLength": len(ecken)}]}).encode()
    kopf += b" " * (-len(kopf) % 4)
    pfad.parent.mkdir(parents=True, exist_ok=True)
    pfad.write_bytes(struct.pack("<4sII", b"glTF", 2, 28 + len(kopf) + len(ecken))
                     + struct.pack("<I4s", len(kopf), b"JSON") + kopf
                     + struct.pack("<I4s", len(ecken), b"BIN\0") + ecken)
    return pfad


@pytest.fixture
def lage(tmp_path, monkeypatch):
    """Eigenes Heim, Büroablage und Datenlaufwerk als drei getrennte Bäume."""
    heim = tmp_path / "eigen" / "home" / "ich-selbst"
    heim.mkdir(parents=True)
    monkeypatch.setenv("HOME", str(heim))
    return tmp_path


def _ablage(basis: Path, eltern: str, name: str, *, geteilt: bool = True) -> Path:
    if geteilt and os.name == "posix" and os.geteuid() in (65534, 4294967294):
        pytest.skip("Als «nobody» gehört jeder eigene Ordner dem Ersatz-Besitzer.")
    ordner = basis / eltern / name
    ordner.mkdir(parents=True)
    # Eine Ablage für mehrere trägt das Gruppen-Bit samt Schreibrecht der Gruppe oder das
    # Sammelordner-Bit. Ein Heimordner kann das Gruppen-Bit erben, siehe unten.
    ordner.chmod(0o3775 if geteilt else 0o755)
    return ordner


def _runde(mappe: Path, modell: Path) -> tuple[dict, str]:
    """Anlegen, speichern, **neu öffnen**: der ganze Weg über die Platte."""
    pfad = projekt.speichere(projekt.neu(mappe, modell), mappe)
    return projekt.oeffne(mappe), pfad.read_text(encoding="utf-8")


def _gefunden(auf: dict, mappe: Path, modell: Path) -> None:
    assert auf["modell_stand"] == projekt.MODELL_UNVERAENDERT, auf["modell_grund"]
    ziel = projekt.loese_pfad(auf["projekt"]["modell"]["pfad"], mappe)
    assert ziel.samefile(modell)


# ------------------------------------------------------------ 1 · der Ordner wird gefunden

@pytest.mark.parametrize("eltern, name", [("home", "gemeinsam"), ("home", "Büro Ablage"),
                                          ("Users", "Shared"), ("Users", "projekte")])
def test_modell_in_der_ablage_wird_nach_dem_speichern_gefunden(lage, eltern, name):
    modell = _glb(_ablage(lage, eltern, name) / "bauten" / "haus.glb")
    mappe = lage / "daten" / "mappe"
    auf, text = _runde(mappe, modell)
    _gefunden(auf, mappe, modell)
    assert auftrag.NUTZER_ERSATZ not in text
    assert auf["projekt"]["regel3_ersetzt"] == 0


def test_ein_modell_ohne_ordner_dazwischen_behaelt_seinen_dateinamen(lage):
    modell = _glb(lage / "home" / "haus.glb")
    mappe = lage / "daten" / "mappe"
    _gefunden(_runde(mappe, modell)[0], mappe, modell)


def test_auch_direkt_unter_home_dieses_rechners(lage):
    """Kein nachgestellter Baum: ein Ordner unter dem wirklichen ``/home``, der kein Konto ist."""
    ordner = Path("/home") / f"ablage-{uuid.uuid4().hex[:8]}"
    try:
        ordner.mkdir()
    except OSError:
        pytest.skip("Unter /home darf dieser Benutzer keinen Ordner anlegen.")
    try:
        modell = _glb(ordner / "haus.glb")
        mappe = lage / "daten" / "mappe"
        auf, _ = _runde(mappe, modell)
        _gefunden(auf, mappe, modell)
    finally:
        (ordner / "haus.glb").unlink(missing_ok=True)
        ordner.rmdir()


def test_eine_durchgereichte_glb_bringt_auch_ihre_geometrie_mit(lage):
    """Bei einer glb ist ``import.glb`` derselbe Pfad noch einmal; ohne ihn bliebe die Mappe leer."""
    from aiimaging import arbeitsgang
    modell = _glb(_ablage(lage, "home", "gemeinsam") / "haus.glb")
    mappe = lage / "daten" / "mappe"
    arbeitsgang.lege_an(mappe, modell)
    p = projekt.oeffne(mappe)["projekt"]
    assert projekt.loese_pfad(p["import"]["glb"], mappe).samefile(modell)
    assert projekt.glb_stand(p, mappe)["stand"] == projekt.GLB_UNVERAENDERT


def test_die_vorige_fassung_behaelt_ihren_weg(lage):
    ablage = _ablage(lage, "home", "gemeinsam")
    alt, neu = _glb(ablage / "a.glb"), _glb(ablage / "b.glb")
    mappe = lage / "daten" / "mappe"
    p = projekt.neu(mappe, alt)
    projekt.speichere(p, mappe)
    projekt.neue_fassung(p, mappe, neu)
    projekt.speichere(p, mappe)
    p = projekt.oeffne(mappe)["projekt"]
    assert projekt.loese_pfad(p["modell_fassungen"][0]["pfad"], mappe).samefile(alt)
    assert projekt.loese_pfad(p["modell"]["pfad"], mappe).samefile(neu)


def test_eine_getrennte_ablage_kostet_den_weg_nicht(lage):
    """Die Ablage ist gerade nicht verbunden, die Mappe wird trotzdem gespeichert."""
    ablage = _ablage(lage, "home", "gemeinsam")
    modell = _glb(ablage / "haus.glb")
    mappe = lage / "daten" / "mappe"
    p = projekt.neu(mappe, modell)
    projekt.speichere(p, mappe)
    weg = ablage.rename(lage / "getrennt")
    projekt.speichere(projekt.oeffne(mappe)["projekt"], mappe)
    assert projekt.oeffne(mappe)["modell_stand"] == projekt.MODELL_FEHLT
    weg.rename(ablage)
    _gefunden(projekt.oeffne(mappe), mappe, modell)


# ------------------------------------------------------------ 2 · der Name bleibt draussen

def _verborgen(lage: Path, ordner: Path) -> None:
    modell = _glb(ordner / "haus.glb")
    auf, text = _runde(lage / "daten" / "mappe", modell)
    assert ordner.name not in text, "der Name steht in der Mappe"
    assert auftrag.NUTZER_ERSATZ in auf["projekt"]["modell"]["pfad"]
    assert auf["modell_stand"] == projekt.MODELL_FEHLT
    assert ordner.name not in auf["modell_grund"]
    assert "neu wählen" in auf["modell_grund"]


@pytest.mark.parametrize("eltern", ["home", "Users"])
def test_ein_fremdes_konto_bleibt_ungenannt(lage, eltern):
    """Das Modell liegt bei einem anderen Benutzer dieses Rechners, sogar mit Schreibrecht für alle."""
    fremd = next(k.pw_name for k in pwd.getpwall() if k.pw_uid not in (0, os.getuid()))
    _verborgen(lage, _ablage(lage, eltern, fremd))


def test_ein_konto_das_der_rechner_nicht_aufzaehlt_bleibt_ungenannt(lage, monkeypatch):
    """Ein Verzeichnisdienst im Büro zählt seine Konten nicht auf, kennt sie auf Nachfrage aber."""
    fremd = next(k.pw_name for k in pwd.getpwall() if k.pw_uid not in (0, os.getuid()))
    monkeypatch.setattr(pwd, "getpwall", lambda: [])
    _verborgen(lage, _ablage(lage, "home", fremd))


def test_der_geteilte_ordner_des_betriebssystems_braucht_keinen_beleg():
    ordner = Path("/Users") / "Shared"
    assert projekt._ist_geteilt(ordner, ordner / "haus.glb") is True


def test_ein_konto_in_anderer_schreibweise_bleibt_ungenannt(lage):
    fremd = next(k.pw_name for k in pwd.getpwall() if k.pw_uid not in (0, os.getuid()))
    _verborgen(lage, _ablage(lage, "Users", fremd.capitalize()))


def test_der_eigene_name_bleibt_ungenannt_auch_mit_umgelenktem_heim(lage, monkeypatch):
    monkeypatch.setenv("USER", "eigener-anmeldename")
    _verborgen(lage, _ablage(lage, "home", "eigener-anmeldename"))


@pytest.mark.parametrize("spur", [".bashrc", ".zshrc", ".bash_logout", ".config", ".cache",
                                  "Library/Preferences", "AppData", "NTUSER.DAT"])
def test_ein_heimordner_ohne_konto_bleibt_ungenannt(lage, spur):
    """Eine alte Platte oder ein Windows-Laufwerk: Das Konto fehlt hier, der Name ist trotzdem einer."""
    ordner = _ablage(lage, "home", "von-einer-alten-platte")
    (ordner / spur).mkdir(parents=True)
    _verborgen(lage, ordner)


def test_ein_name_mit_leerzeichen_verschwindet_ganz(lage):
    """Das Muster für freien Text endet am Leerzeichen und liesse den Nachnamen stehen."""
    ordner = _ablage(lage, "Users", "Vorname Nachname")
    (ordner / "Library" / "Preferences").mkdir(parents=True)
    _verborgen(lage, ordner)
    assert "Nachname" not in (lage / "daten" / "mappe" / projekt.PROJEKTDATEI).read_text("utf-8")


def test_ein_verweis_in_der_ablage_verraet_das_konto_dahinter_nicht(lage):
    fremd = next(k.pw_name for k in pwd.getpwall() if k.pw_uid not in (0, os.getuid()))
    modell = _glb(_ablage(lage, "home", fremd) / "haus.glb")
    ablage = _ablage(lage, "home", "gemeinsam")
    (ablage / "bauten").symlink_to(modell.parent, target_is_directory=True)
    auf, text = _runde(lage / "daten" / "mappe", ablage / "bauten" / "haus.glb")
    assert f"/home/{fremd}" not in text and auf["modell_stand"] == projekt.MODELL_FEHLT


@pytest.mark.parametrize("rechte", [0o700, 0o755, 0o777])
def test_ohne_beleg_fuer_geteilt_bleibt_der_name_ungenannt(lage, rechte):
    """Ein Netzlaufwerk zeigt fremde Heimordner oft als root und für alle beschreibbar."""
    ordner = _ablage(lage, "home", "vielleicht-ein-mensch", geteilt=False)
    ordner.chmod(rechte)
    _verborgen(lage, ordner)


@pytest.mark.skipif(os.name != "posix" or os.geteuid() != 0, reason="chown braucht root.")
def test_ein_ordner_eines_unbekannten_besitzers_bleibt_ungenannt(lage):
    ordner = _ablage(lage, "home", "geloeschtes-konto")
    benutzt = {k.pw_uid for k in pwd.getpwall()}
    os.chown(ordner, next(u for u in range(61000, 64000) if u not in benutzt), -1)
    _verborgen(lage, ordner)


# Runde 2 (Gegenlesung): geerbtes Bit, Ersatz-Besitzer, und die Regeln ohne eigene Probe.

@pytest.mark.parametrize("umask", [0o022, 0o002])
def test_ein_geerbtes_gruppenbit_ist_kein_beleg(lage, umask):
    """Trägt ``home`` auf dem Server das Gruppen-Bit, erbt es jeder neue Heimordner darin; mit
    umask 002 samt Schreibrecht für die Gruppe."""
    oben = lage / "server" / "home"
    oben.mkdir(parents=True)
    oben.chmod(0o2755)
    ordner = oben / "kollegin-ohne-konto"
    vorher = os.umask(umask)
    try:
        ordner.mkdir()
    finally:
        os.umask(vorher)
    if not ordner.stat().st_mode & 0o2000:
        pytest.skip("Dieses Dateisystem vererbt das Gruppen-Bit nicht.")
    _verborgen(lage, ordner)


def test_das_gruppenbit_ohne_schreibrecht_der_gruppe_ist_kein_beleg(lage):
    ordner = _ablage(lage, "home", "kollegin-ohne-konto", geteilt=False)
    ordner.chmod(0o2755)
    _verborgen(lage, ordner)


@pytest.mark.parametrize("rechte", [0o2770, 0o1777])
def test_jedes_der_beiden_bits_genuegt_fuer_eine_ablage(lage, rechte):
    ablage = _ablage(lage, "home", "gemeinsam")
    ablage.chmod(rechte)
    modell = _glb(ablage / "haus.glb")
    mappe = lage / "daten" / "mappe"
    _gefunden(_runde(mappe, modell)[0], mappe, modell)


@pytest.mark.skipif(os.name != "posix" or os.geteuid() != 0, reason="chown braucht root.")
@pytest.mark.parametrize("uid", [65534, 4294967294])
def test_der_ersatzbesitzer_eines_netzlaufwerks_ist_kein_beleg(lage, uid):
    """``nobody`` heisst auf einem Netzlaufwerk «Besitzer hier unbekannt», auch direkt unter /home."""
    ordner = Path("/home") / f"kollegin-{uuid.uuid4().hex[:8]}"
    ordner.mkdir()
    try:
        ordner.chmod(0o3775)
        os.chown(ordner, uid, -1)
        _verborgen(lage, ordner)
    finally:
        (ordner / "haus.glb").unlink(missing_ok=True)
        ordner.rmdir()


def test_ein_ersatzbesitzer_mit_anderer_nummer_ist_kein_beleg(lage, monkeypatch):
    """Ältere Systeme führen ``nobody`` unter 99."""
    ordner = _ablage(lage, "home", "kollegin-ohne-konto")
    monkeypatch.setattr(pwd, "getpwuid", lambda uid: _konto("nobody", "/", uid))
    _verborgen(lage, ordner)


def _konto(name: str, heim, uid: int = 61500):
    return pwd.struct_passwd((name, "x", uid, uid, "", str(heim), "/bin/sh"))


@pytest.mark.skipif(os.name != "posix" or os.geteuid() != 0, reason="chown braucht root.")
def test_der_ersatzbesitzer_zaehlt_auch_unter_anderem_namen(lage, monkeypatch):
    ordner = _ablage(lage, "home", "kollegin-ohne-konto")
    os.chown(ordner, 65534, -1)
    ordner.chmod(0o3775)
    monkeypatch.setattr(pwd, "getpwuid", lambda uid: _konto("anonym", "/", uid))
    _verborgen(lage, ordner)


def test_ein_umweg_durch_ein_heim_mit_anderem_namen_verraet_es_nicht(lage, monkeypatch):
    """Der Weg führt nur hindurch: Hier greift allein der Vergleich mit dem Heim des Kontos."""
    ordner = _ablage(lage, "home", "vorname-nachname")
    _glb(_ablage(lage, "home", "gemeinsam") / "haus.glb")
    konten = [*pwd.getpwall(), _konto("vnachname", ordner)]
    monkeypatch.setattr(pwd, "getpwall", lambda: konten)
    assert "nachname" not in _speichere_mit_pfad(
        lage, "../../home/vorname-nachname/../gemeinsam/haus.glb", schon_dort=False)


def test_ein_neuer_weg_zu_einem_ordner_der_fehlt_bleibt_ungenannt(lage):
    """Nur was schon in der Mappe steht, übersteht eine getrennte Ablage; Neues ist ungeprüft."""
    assert "nachname" not in _speichere_mit_pfad(
        lage, "../../home/vorname-nachname/haus.glb", schon_dort=False)


def test_ein_heim_das_anders_heisst_als_sein_konto_bleibt_ungenannt(lage, monkeypatch):
    """Im Büro häufig: Anmeldename kurz, Ordner mit vollem Namen."""
    ordner = _ablage(lage, "home", "vorname-nachname")
    konten = [*pwd.getpwall(), _konto("vnachname", ordner)]
    monkeypatch.setattr(pwd, "getpwall", lambda: konten)
    _verborgen(lage, ordner)


def test_das_heim_seines_besitzers_bleibt_ungenannt(lage, monkeypatch):
    """Dasselbe, wenn der Verzeichnisdienst das Konto nicht aufzählt: Der Besitzer verrät es."""
    ordner = _ablage(lage, "home", "vorname-nachname")
    monkeypatch.setattr(pwd, "getpwuid", lambda uid: _konto("vnachname", ordner, uid))
    _verborgen(lage, ordner)


def test_der_ordner_ueber_dem_heim_eines_kontos_ist_keine_ablage(lage, monkeypatch):
    """``/home/<firma>/<konto>``: Was über einem Heim liegt, bleibt gesäubert wie bisher."""
    firma = _ablage(lage, "home", "firma-im-verzeichnisdienst")
    (firma / "x").mkdir()
    konten = [*pwd.getpwall(), _konto("vnachname", firma / "x")]
    monkeypatch.setattr(pwd, "getpwall", lambda: konten)
    auf, text = _runde(lage / "daten" / "mappe", _glb(firma / "x" / "haus.glb"))
    assert firma.name not in text and auf["modell_stand"] == projekt.MODELL_FEHLT


def test_eine_ablage_mit_einem_ordner_library_wird_gefunden(lage):
    """Texturen und Bauteile liegen im Büro oft unter ``Library``; ein Heim am Mac hat mehr."""
    ablage = _ablage(lage, "home", "gemeinsam")
    (ablage / "Library").mkdir()
    modell = _glb(ablage / "haus.glb")
    mappe = lage / "daten" / "mappe"
    _gefunden(_runde(mappe, modell)[0], mappe, modell)


def test_eine_spur_die_sich_nicht_lesen_laesst_gilt_als_spur(lage, monkeypatch):
    """``Library`` am Mac ist für andere gesperrt: Der Blick hinein scheitert, statt zu fehlen."""
    ordner = _ablage(lage, "home", "von-einer-alten-platte")
    echt = os.lstat

    def gesperrt(pfad, **k):
        if str(pfad).endswith("Preferences"):
            raise PermissionError(13, "Permission denied", str(pfad))
        return echt(pfad, **k)

    monkeypatch.setattr(os, "lstat", gesperrt)
    assert projekt._ist_geteilt(ordner, ordner / "haus.glb") is False


def _speichere_mit_pfad(lage: Path, pfad: str, *, schon_dort: bool) -> str:
    mappe = lage / "daten" / "mappe"
    p = projekt.neu(mappe, _glb(lage / "daten" / "x.glb"))
    datei = projekt.speichere(p, mappe)
    p = projekt.oeffne(mappe)["projekt"]
    p["modell"]["pfad"] = pfad
    if schon_dort:
        datei.write_text(json.dumps(p), encoding="utf-8")
    projekt.speichere(p, mappe)
    return json.loads(datei.read_text(encoding="utf-8"))["modell"]["pfad"]


def test_ein_umweg_durch_ein_fremdes_heim_verraet_es_nicht(lage):
    ablage = _ablage(lage, "home", "gemeinsam")
    _glb(ablage / "haus.glb")
    fremd = next(k.pw_name for k in pwd.getpwall() if k.pw_uid not in (0, os.getuid()))
    assert fremd not in _speichere_mit_pfad(
        lage, f"{lage}/home/{fremd}/../gemeinsam/haus.glb", schon_dort=False)


def test_auch_als_letzter_teil_bleibt_ein_heimordner_ungenannt(lage):
    ordner = _ablage(lage, "home", "kollegin-ohne-konto", geteilt=False)
    assert "kollegin" not in _speichere_mit_pfad(lage, str(ordner), schon_dort=False)


def test_ein_windows_pfad_im_geteilten_weg_wird_weiter_gesaeubert(lage):
    ablage = _ablage(lage, "home", "gemeinsam")
    assert "kollegin" not in _speichere_mit_pfad(
        lage, f"{ablage}/C:\\Users\\kollegin\\haus.glb", schon_dort=False)


@pytest.mark.parametrize("eltern", ["home", "Users"])
def test_ein_voller_pfad_aus_fremder_quelle_wird_auch_beim_zweiten_mal_ersetzt(lage, eltern):
    """Visbox schreibt relativ; ein voller Pfad in der Mappe ist nicht von uns geprüft."""
    assert "kollegin" not in _speichere_mit_pfad(
        lage, f"/{eltern}/" + "kollegin-anderswo/haus.glb", schon_dort=True)


def test_ein_name_aus_runde_1_verschwindet_beim_naechsten_speichern(lage):
    """Ist das Modell erreichbar und der Beleg fehlt, zählt nicht, was schon in der Datei steht."""
    ordner = _ablage(lage, "home", "kollegin-ohne-konto", geteilt=False)
    modell = _glb(ordner / "haus.glb")
    pfad = os.path.relpath(modell, lage / "daten" / "mappe")
    assert "kollegin" not in _speichere_mit_pfad(lage, pfad, schon_dort=True)


def test_nur_der_modellpfad_ist_ausgenommen(lage):
    """Jeder andere Text der Mappe wird gesäubert wie bisher, auch mit demselben Ordner darin."""
    ablage = _ablage(lage, "home", "gemeinsam")
    modell = _glb(ablage / "haus.glb")
    mappe = lage / "daten" / "mappe"
    p = projekt.neu(mappe, modell, einstellungen={"notiz": f"siehe {ablage}/plan.pdf"})
    projekt.speichere(p, mappe)
    q = projekt.oeffne(mappe)["projekt"]
    assert "gemeinsam" not in q["einstellungen"]["notiz"]
    assert q["regel3_ersetzt"] == 1


# ------------------------------------------------------------ 3 · was bleibt

def test_eigenes_heim_bleibt_heimrelativ_und_ohne_namen(lage):
    modell = _glb(Path.home() / "bauten" / "haus.glb")
    mappe = lage / "daten" / "mappe"
    auf, text = _runde(mappe, modell)
    assert auf["projekt"]["modell"]["pfad"] == "~/bauten/haus.glb"
    assert "ich-selbst" not in text
    _gefunden(auf, mappe, modell)


def test_im_selben_baum_bleibt_der_pfad_relativ(lage):
    ablage = _ablage(lage, "home", "gemeinsam")
    modell = _glb(ablage / "haus.glb")
    mappe = ablage / "mappe"
    auf, _ = _runde(mappe, modell)
    assert auf["projekt"]["modell"]["pfad"] == os.path.join("..", "haus.glb")
    _gefunden(auf, mappe, modell)


def test_auftrag_und_fehlertext_werden_weiter_gesaeubert():
    satz, n = auftrag.regel3_saeubern({"grund": "Fehler in /home/" + "gemeinsam/haus.glb",
                                       "ort": "/Users/" + "Shared/haus.glb"})
    assert n == 2 and "gemeinsam" not in str(satz) and "Shared" not in str(satz)


def test_eine_alte_mappe_mit_ersetztem_namen_oeffnet_und_sagt_was_zu_tun_ist(lage):
    modell = _glb(_ablage(lage, "home", "gemeinsam") / "haus.glb")
    mappe = lage / "daten" / "mappe"
    pfad = projekt.speichere(projekt.neu(mappe, modell), mappe)
    p = json.loads(pfad.read_text(encoding="utf-8"))
    p["modell"]["pfad"] = f"../../home/{auftrag.NUTZER_ERSATZ}/haus.glb"
    pfad.write_text(json.dumps(p), encoding="utf-8")
    auf = projekt.oeffne(mappe)
    assert auf["modell_stand"] == projekt.MODELL_FEHLT
    satz = auf["modell_grund"]
    assert "neu wählen" in satz and satz.rstrip(".").count(". ") == 0, satz
    # Und sie lässt sich weiter speichern, ohne dass sich an der Angabe etwas ändert.
    projekt.speichere(auf["projekt"], mappe)
    q = projekt.oeffne(mappe)["projekt"]
    assert q["regel3_ersetzt"] == 1
    assert q["modell"]["pfad"] == p["modell"]["pfad"]


# ------------------------------------------------------------ 4 · über den echten Server

class _Server:
    def __init__(self, heim: Path):
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            self.port = s.getsockname()[1]
        env = {**os.environ, "HOME": str(heim), "PYTHONPATH": str(WURZEL / "src")}
        self.prozess = subprocess.Popen(
            [sys.executable, str(WURZEL / "oberflaeche" / "server.py"), "--anschluss", str(self.port)],
            env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def frage(self, weg: str, rumpf: dict | None = None) -> dict:
        bitte = urllib.request.Request(
            f"http://127.0.0.1:{self.port}{weg}",
            data=None if rumpf is None else json.dumps(rumpf).encode(),
            headers={"Content-Type": "application/json"})
        oeffner = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        for _ in range(150):
            assert self.prozess.poll() is None, "der Server ist beendet"
            try:
                with oeffner.open(bitte, timeout=30) as a:
                    return json.loads(a.read())
            except urllib.error.HTTPError:
                raise
            except OSError:
                time.sleep(0.1)
        raise AssertionError("der Server antwortet nicht")

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.prozess.terminate()
        self.prozess.wait(20)


def test_der_echte_server_findet_das_modell_nach_einem_neustart(lage):
    modell = _glb(_ablage(lage, "home", "gemeinsam") / "haus.glb")
    mappe = lage / "daten" / "mappe"
    frage = "/api/projekt?" + urllib.parse.urlencode({"ordner": str(mappe)})
    with _Server(Path.home()) as s:
        assert s.frage("/api/anlegen", {"ordner": str(mappe), "modell": str(modell)})["angelegt"]
    with _Server(Path.home()) as s:
        antwort = s.frage(frage)
    assert antwort["modell"]["stand"] == projekt.MODELL_UNVERAENDERT, antwort["modell"]["grund"]
    assert auftrag.NUTZER_ERSATZ not in json.dumps(antwort, ensure_ascii=False)


def test_der_echte_server_nennt_kein_fremdes_konto(lage):
    fremd = next(k.pw_name for k in pwd.getpwall() if k.pw_uid not in (0, os.getuid()))
    modell = _glb(_ablage(lage, "home", fremd) / "haus.glb")
    mappe = lage / "daten" / "mappe"
    frage = "/api/projekt?" + urllib.parse.urlencode({"ordner": str(mappe)})
    with _Server(Path.home()) as s:
        s.frage("/api/anlegen", {"ordner": str(mappe), "modell": str(modell)})
        antwort = s.frage(frage)
    assert antwort["modell"]["stand"] == projekt.MODELL_FEHLT
    assert f"/home/{fremd}" not in json.dumps(antwort, ensure_ascii=False)
    assert f"/home/{fremd}" not in (mappe / projekt.PROJEKTDATEI).read_text(encoding="utf-8")
