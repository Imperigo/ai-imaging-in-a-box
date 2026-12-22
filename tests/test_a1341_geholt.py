"""A1341 · «Geholt heisst da»: Was ``visbox --nur-bausteine`` geholt hat, findet jeder spätere Start.

Befund T02: ``bausteine`` schrieb ``umgebung.sh``, ``visbox`` las sie nicht; geholt wurden nur die 2k-Himmel,
das volle Bild verlangt 4k. Der Abruf läuft hier gegen den Stellvertreter aus ``test_a1206_bausteine``
(127.0.0.1), «ein neues Terminal» ist ein eigener Prozess, der nur ``HOME`` und ``PATH`` kennt.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest
import test_a1206_bausteine as t

from aiimaging import bausteine as B
from aiimaging import start, stimmung

server = t.server
_platz = t._platz
SRC = str(Path(B.__file__).resolve().parents[1])
NAMEN = {"AIIMAGING_BLENDER": "blender", "AIIMAGING_IFC_PYTHON": "ifc-venv/bin/python", "AIIMAGING_HIMMEL_ORDNER": "himmel",
         "AIIMAGING_MATERIAL_ORDNER": "material", "AIIMAGING_UMFELD_ORDNER": "umfeld"}
pytestmark = pytest.mark.skipif(not start._bausteine_holbar() if hasattr(start, "_bausteine_holbar")
                                else not sys.platform.startswith("linux"), reason="Bausteine nur unter Linux x86_64")

#: Steht an der Stelle der Fläche und des Abholers: schreibt, was der Prozess erbt und was der Kern damit liest.
MELDER = '''
import json, os, pathlib, sys
from aiimaging import kosmo_szene, materialwahl
def szene(**vis):
    s = kosmo_szene.lies_szene({"geometry": {"path": "/x/m.glb", "format": "glb"}, "cameras": "auto",
        "render": {"environment": {"preset": "mittag"}}, "style": {"prompt": "a quiet house"}, "vis": vis})
    return list(s["maengel"])
aus = {"env": {k: v for k, v in os.environ.items() if k.startswith("AIIMAGING_")}, "voll": szene(),
       "vorschau": szene(guete="vorschau"), "textur": materialwahl.texturen("backstein", guete="vorschau")["satz"]}
pathlib.Path(os.environ["MELDUNG"], "abholer" if "ABHOLER" in sys.argv[0] else "flaeche").write_text(json.dumps(aus))
'''


def _umgebung(heim: Path, **mehr) -> dict:
    leer = heim / "leer"
    leer.mkdir(exist_ok=True)
    return {"PATH": str(leer), "HOME": str(heim), "PYTHONPATH": SRC, "AIIMAGING_OLLAMA": "http://127.0.0.1:9", **mehr}


def _neues_terminal(heim: Path, *argv: str, **mehr) -> str:
    r = subprocess.run([sys.executable, "-c", "import sys; from aiimaging import start; sys.exit(start.main(sys.argv[1:]))",
                        *argv], env=_umgebung(heim, **mehr), capture_output=True, text=True, timeout=120, cwd=heim)
    assert r.returncode == 0 and "Traceback" not in r.stdout + r.stderr, r.stdout + r.stderr
    return r.stdout


def _visbox(heim: Path, **mehr) -> dict:
    """Ein blosses «visbox»: Fläche und Abholer sind Melder. Gibt ihre Meldungen zurück."""
    ziel = heim / "meldung"
    ziel.mkdir(exist_ok=True)
    for name in ("FLAECHE.py", "ABHOLER.py"):
        warten = "import time\nfor _ in range(200):\n    if (pathlib.Path(os.environ['MELDUNG']) / 'abholer').exists(): break\n    time.sleep(0.05)\n"
        (heim / name).write_text(MELDER + (warten if name == "FLAECHE.py" else ""))
    code = ("import sys, pathlib; from aiimaging import start; h = pathlib.Path(sys.argv[1]);"
            "start.finde_flaeche = lambda: h / 'FLAECHE.py'; start.finde_abholer = lambda: h / 'ABHOLER.py';"
            "start._anschluss_satz = lambda n: None; sys.exit(start.main([]))")
    r = subprocess.run([sys.executable, "-c", code, str(heim)], env=_umgebung(heim, MELDUNG=str(ziel), **mehr),
                       capture_output=True, text=True, timeout=120, cwd=heim)
    assert r.returncode == 0, r.stdout + r.stderr
    f, a = (json.loads((ziel / n).read_text()) for n in ("flaeche", "abholer"))
    assert f == a, "Fläche und Abholer erben dasselbe"
    return {**f, "aus": r.stdout}


def _zeile(aus: str, name: str) -> str:
    (z,) = [z.strip() for z in aus.splitlines() if z.strip().startswith(f"{name}:")]
    return z


@pytest.fixture
def heim(tmp_path, monkeypatch) -> Path:
    for n in NAMEN:
        monkeypatch.delenv(n, raising=False)
    return t._heim(monkeypatch, tmp_path)


@pytest.fixture
def geholt(server, heim, monkeypatch, capsys) -> Path:
    """``visbox --nur-bausteine`` im echten Einstieg, die Adressen der Tabelle auf den Stellvertreter gelegt."""
    echt = B.Lauf
    dateien = t._dateien(server)
    ausfuehren = t._Ausfuehren()
    monkeypatch.setattr(B, "Lauf", lambda ordner: echt(
        ordner=ordner, dateien=dateien, hosts=frozenset({"127.0.0.1"}), schemata=("http",),
        op=B.oeffner(http_erlaubt=True), ausfuehren=ausfuehren, python="/usr/bin/python3"))
    assert start.main(["--nur-bausteine"]) == 0, capsys.readouterr()
    capsys.readouterr()
    return heim


def _ordner(heim: Path) -> Path:
    return heim / ".local" / "share" / "visbox" / "bausteine"


# ------------------------------------------------------------------------------------- Satz 1
def test_ein_neues_terminal_findet_alles_was_geholt_wurde(geholt):
    m = _visbox(geholt)
    for name, teil in NAMEN.items():
        assert m["env"].get(name, "").startswith(str(_ordner(geholt) / teil)), (name, m["env"])
    assert m["textur"] is None, m["textur"]
    aus = _neues_terminal(geholt, "--selbsttest")
    for name in ("Blender", "IFC-Umgebung", "Himmelsbilder", "Texturen"):
        assert _zeile(aus, name).startswith(f"{name}: da"), aus


@pytest.mark.parametrize("name", list(NAMEN))
def test_eine_vom_nutzer_gesetzte_variable_gilt_zuerst(geholt, name):
    env = _visbox(geholt, **{name: "/eigener/ort"})["env"]
    assert env[name] == "/eigener/ort"
    assert all(env[n].startswith(str(_ordner(geholt))) for n in NAMEN if n != name)


def test_eine_leere_variable_gilt_als_nicht_gesetzt(geholt):
    assert _visbox(geholt, AIIMAGING_BLENDER="")["env"]["AIIMAGING_BLENDER"].startswith(str(_ordner(geholt)))


def test_ohne_bausteine_bleibt_alles_wie_bisher(heim):
    m = _visbox(heim)
    assert not set(m["env"]) & set(NAMEN) and "umgebung.sh" not in m["aus"]


def test_was_nicht_mehr_da_liegt_wird_nicht_eingestellt(geholt):
    """Blender von Hand gelöscht: nicht «eingestellt, aber die Datei fehlt», sondern «fehlt» mit dem Befehl."""
    next((_ordner(geholt) / "blender").glob("*/blender")).unlink()
    assert "AIIMAGING_BLENDER" not in _visbox(geholt)["env"]


def test_nach_einem_abgebrochenen_abruf_ist_das_fertige_eingetragen(server, heim, monkeypatch):
    """Der Ort steht gleich nach jedem Baustein in der Datei, nicht erst am Ende."""
    def abbruch(_lauf):
        raise KeyboardInterrupt
    monkeypatch.setitem(B.HOLER, "himmel", abbruch)
    with pytest.raises(KeyboardInterrupt):
        t._holen(t._lauf(server))
    env = _visbox(heim)["env"]
    assert "AIIMAGING_BLENDER" in env and "AIIMAGING_IFC_PYTHON" in env and "AIIMAGING_HIMMEL_ORDNER" not in env


def test_fehlt_ein_himmel_in_4k_laeuft_die_vorschau_trotzdem(server, heim):
    falsch = "winter__snow_field_4k.hdr"
    rc, _, fehler = t._holen(t._lauf(server, dateien=t._dateien(server, falsch=falsch)))
    assert rc == 3 and falsch in fehler
    m = _visbox(heim)
    assert m["vorschau"] == []


# ------------------------------------------------------------------------------------- Satz 2
SCHLECHT = {
    "befehl": "touch {spur}\n",
    "befehl_nach_ort": "export AIIMAGING_BLENDER={o}/blender/x; touch {spur}\n",
    "ersetzung": "export AIIMAGING_BLENDER=\"$(touch {spur})\"\n",
    "fremder_name": "export LD_PRELOAD={o}/himmel\n",
    "fremder_ort": "export AIIMAGING_BLENDER=/bin/sh\n",
    "hinaus": "export AIIMAGING_BLENDER={o}/../../../../../bin/sh\n",
    "aehnlicher_ordner": "export AIIMAGING_HIMMEL_ORDNER={o}-fremd/himmel\n",
    "fremdes_wort": "export FREMD AIIMAGING_BLENDER={o}/himmel\n",
    "kein_export": "readonly AIIMAGING_BLENDER={o}/himmel\n",
    "halbe_zeile": "export AIIMAGING_BLENDER='{o}/blen",
    "ohne_wert": "export AIIMAGING_BLENDER\n",
    "doppelgaenger": "export АIIMAGING_BLENDER={o}/himmel\n",      # kyrillisches А
    "nullbyte": "export AIIMAGING_BLENDER={o}/\0\n",
}


def _schlecht(geholt: Path) -> str:
    m = _visbox(geholt)
    assert not set(m["env"]) & set(NAMEN), "eine Datei gilt ganz oder gar nicht"
    (satz,) = [z for z in m["aus"].splitlines() if "umgebung.sh" in z]
    assert "Nächster Schritt: «visbox --nur-bausteine»" in satz and str(geholt) not in satz and "/" not in satz, satz
    assert "Traceback" not in m["aus"] and "Error" not in m["aus"], m["aus"]
    return satz


@pytest.mark.parametrize("fall", list(SCHLECHT))
def test_eine_kaputte_oder_fremde_zeile_gilt_nicht_und_wird_nie_ausgefuehrt(geholt, fall):
    datei, spur = _ordner(geholt) / "umgebung.sh", geholt / "spur"
    zusatz = SCHLECHT[fall].replace("{o}", str(_ordner(geholt))).replace("{spur}", str(spur))
    datei.write_text(datei.read_text(encoding="utf-8") + zusatz, encoding="utf-8")
    _schlecht(geholt)
    assert not spur.exists()


@pytest.mark.parametrize("art", ["latin1", "riesig", "ordner", "rohr", "fuer_alle"])
def test_was_keine_eigene_textdatei_ist_haelt_den_start_nicht_auf(geholt, art):
    datei = _ordner(geholt) / "umgebung.sh"
    if art == "fuer_alle":
        datei.chmod(0o666)
    elif art == "latin1":
        datei.write_bytes(b"# B\xfcro\n" + datei.read_bytes())
    else:
        datei.unlink()
        if art == "ordner":
            datei.mkdir()
        elif art == "rohr":
            os.mkfifo(datei)
        else:
            with open(datei, "wb") as f:
                f.truncate(5 << 30)
    assert {"latin1": "beschädigt", "riesig": "viel zu gross", "fuer_alle": "für alle beschreibbar"}.get(
        art, "keine gewöhnliche Datei") in _schlecht(geholt)


def test_die_datei_eines_anderen_kontos_gilt_nicht(geholt):
    if os.geteuid() != 0:
        pytest.skip("braucht root, um die Datei einem anderen Konto zu geben")
    os.chown(_ordner(geholt) / "umgebung.sh", 65534, 65534)
    _schlecht(geholt)


@pytest.mark.parametrize("name", ["Büro Heim ä", "mit 'Strich' und $HOME", "a;b #c"])
def test_ungewohnte_ordnernamen_kommen_heil_an(server, tmp_path, monkeypatch, name):
    heim = t._heim(monkeypatch, tmp_path, name)
    assert t._holen(t._lauf(server))[0] == 0
    assert _visbox(heim)["env"]["AIIMAGING_HIMMEL_ORDNER"] == str(_ordner(heim) / "himmel")


# ------------------------------------------------------------------------------------- Satz 3
@pytest.mark.parametrize("name", ["Blender", "IFC-Umgebung", "Himmelsbilder", "Texturen"])
def test_der_selbsttest_nennt_zuerst_den_befehl_der_holt(heim, name):
    if name == "Blender" and Path("/opt/blender/blender").exists():
        pytest.skip("dieser Rechner hat Blender unter /opt/blender")
    z = _zeile(_neues_terminal(heim, "--selbsttest"), name)
    assert z.startswith(f"{name}: fehlt") and "Nächster Schritt: «visbox --nur-bausteine»" in z, z


def test_zeigt_die_eigene_variable_ins_leere_nennt_der_schritt_sie(geholt):
    z = _zeile(_neues_terminal(geholt, "--selbsttest", AIIMAGING_BLENDER="/nirgends/blender"), "Blender")
    assert "AIIMAGING_BLENDER berichtigen oder entfernen" in z and "/nirgends" not in z, z


def test_anderswo_als_unter_linux_sagt_ein_satz_was_geht(monkeypatch, capsys):
    monkeypatch.setattr(start.platform, "machine", lambda: "arm64")
    monkeypatch.setattr(B, "main", lambda *_: pytest.fail("der Abruf darf hier nicht beginnen"))
    assert start.main(["--nur-bausteine"]) == 2
    assert "nur unter Linux" in capsys.readouterr().out
    assert start._schritt("Blender") == start.NAECHSTER_SCHRITT["Blender"]


# ------------------------------------------------------------------------------------- Satz 4
def test_die_acht_himmel_stehen_in_2k_und_4k_in_der_tabelle():
    soll = {stimmung.dateiname(p, e["hdri"], a) for p, e in stimmung.STIMMUNGEN.items() for a in ("2k", "4k")}
    himmel = [f for f in B.DATEIEN if f.schluessel == "himmel"]
    assert {f.datei for f in himmel} == soll and len(himmel) == 16
    for f in himmel:
        a = re.search(r"_(2k|4k)\.hdr$", f.datei).group(1)
        assert f.adresse == f"https://dl.polyhaven.org/file/ph-assets/HDRIs/hdr/{a}/{f.datei.split('__')[1]}"
        assert re.fullmatch(r"[0-9a-f]{64}", f.sha256) and f.groesse > 1_000_000
    assert len({f.sha256 for f in himmel}) == 16
    assert next(b for b in B.BAUSTEINE if b.schluessel == "himmel").lizenz == "CC0-1.0"


def test_nach_dem_abruf_wird_eine_volle_bestellung_mit_stimmung_angenommen(geholt):
    m = _visbox(geholt)
    assert m["voll"] == [] and m["vorschau"] == []
    assert "Himmelsbilder 8/8" in _neues_terminal(geholt, "--selbsttest")


# ------------------------------------------------------------------------------------- Satz 5
def _mit_groesse(server):
    return t._dateien(server, aendere=lambda f: B.dataclasses.replace(f, groesse=len(t._inhalt(f))))


def test_die_ansage_nennt_die_groesse_vor_dem_ersten_abruf(server, heim, monkeypatch):
    lauf = B.dataclasses.replace(t._lauf(server), dateien=B.DATEIEN)
    offen = B.fehlt(lauf)
    assert offen["himmel"] == (16, sum(f.groesse for f in B.DATEIEN if f.schluessel == "himmel"))
    summe = sum(f.groesse for f in B.DATEIEN) + B.IFC_GROESSE + B.RHINO_GROESSE
    assert B.umfang(lauf, offen).startswith(f"rund {-(-summe // 10**6)} MB: Blender 384 MB, IFC-Umgebung 65 MB, "
                                            "Himmelsbilder 184 MB (16 Dateien), Texturen 363 MB (22 Dateien)")

    gesehen = []
    echt = B.lade
    monkeypatch.setattr(B, "lade", lambda *a, **k: (gesehen.append(sys.stdout.getvalue()), echt(*a, **k)))
    assert t._holen(t._lauf(server, dateien=_mit_groesse(server)))[0] == 0
    assert re.match(r"Hole die Bausteine, rund \d+ MB: ", gesehen[0]), gesehen[0]


def test_wer_schon_die_2k_himmel_hat_holt_nur_die_acht_neuen(server, heim):
    """So steht es bei allen, die vor A1341 geholt haben."""
    lauf = t._lauf(server, dateien=_mit_groesse(server))
    assert t._holen(lauf)[0] == 0
    for f in (_ordner(heim) / "himmel").glob("*_4k.hdr"):
        f.unlink()
    server.log.clear()
    rc, aus, _ = t._holen(lauf)
    assert rc == 0 and len(server.log) == 8 and all("_4k.hdr" in z for z in server.log), server.log
    assert re.search(r"Hole die Bausteine, rund \d+ MB: Himmelsbilder \d+ MB \(8 Dateien\)\.", aus), aus


def test_ist_alles_da_holt_der_zweite_lauf_nichts_und_sagt_es(server, heim):
    lauf = t._lauf(server)
    t._holen(lauf)
    server.log.clear()
    rc, aus, _ = t._holen(lauf)
    assert rc == 0 and server.log == [] and aus.startswith("Alle Bausteine sind da, es wird nichts geholt."), aus


# ------------------------------------------------------------------------------------- Satz 6
def test_die_anleitung_stimmt_mit_dem_verhalten_ueberein():
    text = " ".join(t.LIESMICH.read_text(encoding="utf-8").split())
    assert "visbox --nur-bausteine" in text and "liest" in text and "bevor visbox startet" not in text
    hinweis = " ".join(t.HINWEIS.read_text(encoding="utf-8").split())
    assert "4k-Fassungen holt Visbox nicht" not in hinweis
    assert "2k und 4k" in hinweis
