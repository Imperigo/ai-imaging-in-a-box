"""A1203: «visbox --selbsttest» nennt jeden Baustein und für jede Lücke den nächsten Schritt.

Sieben Bausteine, je eine Zeile mit «da» oder «fehlt»: Blender, IFC-Umgebung, torch,
Grafikkarte, Gewichte, Assistent, Himmelsbilder. Jede «fehlt»-Zeile trägt «Nächster Schritt:».
Gefahren wird der Befehl in einem eigenen Prozess mit ``XDG_DATA_HOME`` auf ``tmp_path`` und
Stellvertretern; Netz nur an 127.0.0.1 (ein Stellvertreter für Ollama), nichts wird geladen
oder geholt.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest

WURZEL = Path(__file__).resolve().parents[1]
SRC = WURZEL / "src"

BAUSTEINE = ("Blender", "IFC-Umgebung", "torch", "Grafikkarte", "Gewichte", "Assistent",
             "Himmelsbilder", "Texturen", "Rhino-Leser")
SCHRITT = "Nächster Schritt:"

#: Die Gewichte-Zeile aus A1178, Wortlaut vor dem neuen Zusatz. Sie steht unverändert da.
GEWICHTE_A1178 = ("Gewichte: fehlen. Das Bildmodell {name} gehört nach {ordner}; die Gewichte "
                  "sind nicht im Paket. Ohne sie laufen Fläche und Selbsttest, Bilder noch nicht.")

_CODE = ("import sys; sys.path.insert(0, %r)\n"
         "from aiimaging import start\n"
         "sys.exit(start.main(['--selbsttest']))\n" % str(SRC))


def _kern():
    sys.path.insert(0, str(SRC))
    from aiimaging import assistent, render, stimmung
    return assistent, render, stimmung


def _grundumgebung(tmp_path: Path) -> dict:
    """Nichts vom Rechner des Entwicklers lenkt die Probe: nur das Nötigste, leerer Suchpfad."""
    leer = tmp_path / "leerer-pfad"
    leer.mkdir(exist_ok=True)
    (tmp_path / "heim").mkdir(exist_ok=True)
    return {"PATH": str(leer), "XDG_DATA_HOME": str(tmp_path / "daten"),
            "HOME": str(tmp_path / "heim"), "PYTHONUNBUFFERED": "1",
            # kein Umweg ueber einen fremden Ollama oder fremde Ordner
            "AIIMAGING_OLLAMA": "http://127.0.0.1:9"}


def _selbsttest(env: dict) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, "-c", _CODE], env=env, capture_output=True,
                          text=True, timeout=120, cwd=env["HOME"] if Path(env["HOME"]).is_dir() else None)


def _zeile(ausgabe: str, baustein: str) -> list[str]:
    return [z.strip() for z in ausgabe.splitlines() if z.strip().startswith(f"{baustein}:")]


def _ausfuehrbar(pfad: Path, inhalt: str = "#!/bin/sh\nexit 0\n") -> Path:
    pfad.parent.mkdir(parents=True, exist_ok=True)
    pfad.write_text(inhalt)
    pfad.chmod(0o755)
    return pfad


class _Ollama(BaseHTTPRequestHandler):
    modell = ""

    def do_GET(self):  # noqa: N802
        koerper = {"/api/tags": {"models": [{"name": self.modell}]},
                   "/api/ps": {"models": []}}.get(self.path, {})
        daten = json.dumps(koerper).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(daten)))
        self.end_headers()
        self.wfile.write(daten)

    def log_message(self, *_a):  # still
        pass


@pytest.fixture
def ollama_stellvertreter():
    assistent, _, _ = _kern()
    _Ollama.modell = assistent.VORGABE_MODELL
    server = HTTPServer(("127.0.0.1", 0), _Ollama)
    faden = threading.Thread(target=server.serve_forever, daemon=True)
    faden.start()
    yield f"http://127.0.0.1:{server.server_address[1]}"
    server.shutdown()
    server.server_close()


def _alles_da(tmp_path: Path, ollama: str) -> dict:
    """Stellvertreter für alle neun Bausteine; keiner startet je etwas Echtes."""
    _, render, stimmung = _kern()
    env = _grundumgebung(tmp_path)
    bin_ = tmp_path / "bin"
    _ausfuehrbar(bin_ / "blender")
    _ausfuehrbar(bin_ / "nvidia-smi", "#!/bin/sh\necho 8192\n")
    env["PATH"] = str(bin_)
    env["AIIMAGING_BLENDER"] = str(bin_ / "blender")
    _ausfuehrbar(tmp_path / "ifc" / "bin" / "python")
    env["AIIMAGING_IFC_PYTHON"] = str(tmp_path / "ifc" / "bin" / "python")
    env["AIIMAGING_3DM_PYTHON"] = str(_ausfuehrbar(tmp_path / "3dm" / "bin" / "python"))
    # torch als Attrappe, die beim Laden laut scheitert: der Selbsttest darf nur nachsehen
    torch = tmp_path / "pp" / "torch"
    torch.mkdir(parents=True)
    (torch / "__init__.py").write_text("raise RuntimeError('torch darf nicht geladen werden')\n")
    env["PYTHONPATH"] = str(tmp_path / "pp")
    himmel = tmp_path / "himmel"
    himmel.mkdir()
    for preset, eintrag in stimmung.STIMMUNGEN.items():
        for g in ("2k", "4k"):
            (himmel / stimmung.dateiname(preset, eintrag["hdri"], g)).write_bytes(b"0")
    env[stimmung.HIMMEL_ORDNER_ENV] = str(himmel)
    from aiimaging import materialwahl
    material = tmp_path / "material"
    material.mkdir()
    for kennung, eintrag in materialwahl.BIBLIOTHEK.items():
        for groesse in ("1K", "2K"):
            for karte in materialwahl.KARTEN:
                (material / f"{kennung}__{eintrag['asset']}_{groesse}-JPG_{karte}.jpg").write_bytes(b"0")
    env[materialwahl.MATERIAL_ORDNER_ENV] = str(material)
    modelle = tmp_path / "modelle"
    gew = modelle / render.VORGABE_BACKBONE / "transformer"
    gew.mkdir(parents=True)
    (gew / "teil.safetensors").write_bytes(b"0")
    env[render.UMGEBUNG_MODELLE] = str(modelle)
    env["AIIMAGING_OLLAMA"] = ollama
    return env


# ------------------------------------------------------------------------------- Satz 1

def test_jeder_baustein_hat_genau_eine_zeile_mit_da_oder_fehlt(tmp_path):
    r = _selbsttest(_grundumgebung(tmp_path))
    assert r.returncode == 0, r.stdout + r.stderr
    for baustein in BAUSTEINE:
        zeilen = _zeile(r.stdout, baustein)
        assert len(zeilen) == 1, (baustein, r.stdout)
        assert re.search(r"\b(da|fehlt|fehlen)\b", zeilen[0]), zeilen[0]


def test_alles_da_nennt_in_keiner_zeile_fehlt_und_endet_mit_null(tmp_path, ollama_stellvertreter):
    r = _selbsttest(_alles_da(tmp_path, ollama_stellvertreter))
    assert r.returncode == 0, r.stdout + r.stderr
    assert "Traceback" not in r.stdout + r.stderr
    for baustein in BAUSTEINE:
        zeilen = _zeile(r.stdout, baustein)
        assert len(zeilen) == 1, (baustein, r.stdout)
        assert re.search(rf"^{re.escape(baustein)}: da\b", zeilen[0]), zeilen[0]
    assert not re.search(r"\bfehl", r.stdout), r.stdout
    assert SCHRITT not in r.stdout, "ein Baustein ist da, also braucht er keinen nächsten Schritt"


# ------------------------------------------------------------------------------- Satz 2, 3

def test_alles_fehlt_jede_luecke_traegt_einen_naechsten_schritt_und_der_ausgang_ist_null(tmp_path):
    if Path("/opt/blender/blender").exists():
        pytest.skip("dieser Rechner hat Blender unter /opt/blender; «alles fehlt» ist hier nicht herstellbar")
    r = _selbsttest(_grundumgebung(tmp_path))
    assert r.returncode == 0, r.stdout + r.stderr
    assert "Traceback" not in r.stdout + r.stderr
    for baustein in BAUSTEINE:
        zeilen = _zeile(r.stdout, baustein)
        assert len(zeilen) == 1, (baustein, r.stdout)
        zeile = zeilen[0]
        assert re.search(rf"^{re.escape(baustein)}: (fehlt|fehlen)\b", zeile), zeile
        assert SCHRITT in zeile, f"{baustein}: kein nächster Schritt in «{zeile}»"
        schritt = zeile.split(SCHRITT, 1)[1].strip()
        assert len(schritt) >= 12, (baustein, zeile)


def test_die_neuen_zeilen_nennen_keinen_pfad_des_nutzers(tmp_path):
    """IFC-Umgebung und torch: Sätze ohne Plattenpfad (Regel 3), auch mit eingestelltem Python."""
    env = _grundumgebung(tmp_path)
    env["AIIMAGING_IFC_PYTHON"] = str(tmp_path / "nirgends" / "bin" / "python")
    r = _selbsttest(env)
    assert r.returncode == 0, r.stdout + r.stderr
    for baustein in ("IFC-Umgebung", "torch"):
        zeile = _zeile(r.stdout, baustein)[0]
        assert str(tmp_path) not in zeile, zeile
        assert "/home/" not in zeile and "/Users/" not in zeile, zeile


def test_eine_eingestellte_ifc_umgebung_ohne_datei_heisst_fehlt(tmp_path):
    """Die Umgebungsvariable zeigt ins Leere: nicht «da», mit nächstem Schritt."""
    env = _grundumgebung(tmp_path)
    env["AIIMAGING_IFC_PYTHON"] = str(tmp_path / "nirgends" / "bin" / "python")
    r = _selbsttest(env)
    zeile = _zeile(r.stdout, "IFC-Umgebung")[0]
    assert zeile.startswith("IFC-Umgebung: fehlt"), zeile
    assert SCHRITT in zeile, zeile


def test_torch_wird_nur_nachgesehen_nicht_geladen(tmp_path):
    """Die Attrappe scheitert beim Laden; der Selbsttest sagt trotzdem «da» und endet mit 0."""
    env = _grundumgebung(tmp_path)
    torch = tmp_path / "pp" / "torch"
    torch.mkdir(parents=True)
    (torch / "__init__.py").write_text("raise RuntimeError('geladen')\n")
    env["PYTHONPATH"] = str(tmp_path / "pp")
    r = _selbsttest(env)
    assert r.returncode == 0, r.stdout + r.stderr
    assert _zeile(r.stdout, "torch")[0].startswith("torch: da"), r.stdout
    assert "geladen" not in r.stdout + r.stderr


# ------------------------------------------------------------------------------- Satz 4

def test_die_gewichte_zeile_aus_a1178_steht_im_wortlaut_da(tmp_path):
    _, render, _ = _kern()
    r = _selbsttest(_grundumgebung(tmp_path))
    zeile = _zeile(r.stdout, "Gewichte")[0]
    ordner = render.wurzel_fuer(render.VORGABE_BACKBONE)
    # der Ordner hängt an XDG_DATA_HOME bzw. AIIMAGING_MODELLE; hier den Satz ohne Pfad prüfen
    muster = re.escape(GEWICHTE_A1178).replace(r"\{name\}", re.escape(render.VORGABE_BACKBONE))
    muster = muster.replace(r"\{ordner\}", r"\S+")
    assert re.match(muster, zeile), (zeile, GEWICHTE_A1178, ordner)
    assert os.path.isabs(re.search(r"gehört nach (\S+);", zeile).group(1))


# --------------------------------------------------------------------------- Gegenprobe (A0970)
# Die sieben Kategorien, je mindestens ein Fall. Funde der Bau-Sitzung, nach dem Beheben als
# Proben festgehalten: torch gesperrt oder leerer Ordner «torch» hiess «da»; ein Verzeichnis
# «x.safetensors» hiess «Gewichte: da»; ein unlesbarer Ordner nahm vier Zeilen mit; Strg+C
# endete mit Traceback.

def _ifc_zeile(env: dict) -> str:
    r = _selbsttest(env)
    assert r.returncode == 0, r.stdout + r.stderr
    return _zeile(r.stdout, "IFC-Umgebung")[0]


@pytest.mark.parametrize("wert", ["", "/tmp", "/tmp/pyth\u043en"],  # leer, Verzeichnis, kyrillisches «о»
                         ids=["leer", "verzeichnis", "doppelgaenger"])
def test_gegenprobe_kaputte_und_gespiegelte_ifc_eingaben_heissen_fehlt(tmp_path, wert):
    env = _grundumgebung(tmp_path)
    env["AIIMAGING_IFC_PYTHON"] = wert
    zeile = _ifc_zeile(env)
    assert zeile.startswith("IFC-Umgebung: fehlt"), zeile
    assert SCHRITT in zeile, zeile


def test_gegenprobe_torch_gesperrt_oder_leerer_ordner_ist_kein_torch(tmp_path):
    """``sys.modules['torch'] = None`` sperrt den Import; ein Ordner ``torch`` ohne Inhalt ist kein Paket."""
    gesperrt = _CODE.replace("from aiimaging import start", "sys.modules['torch'] = None\nfrom aiimaging import start")
    env = _grundumgebung(tmp_path)
    r = subprocess.run([sys.executable, "-c", gesperrt], env=env, capture_output=True, text=True,
                       timeout=120, cwd=tmp_path)
    assert r.returncode == 0, r.stdout + r.stderr
    assert _zeile(r.stdout, "torch")[0].startswith("torch: fehlt"), r.stdout
    (tmp_path / "pp" / "torch").mkdir(parents=True)
    env["PYTHONPATH"] = str(tmp_path / "pp")
    r = _selbsttest(env)
    assert _zeile(r.stdout, "torch")[0].startswith("torch: fehlt"), r.stdout


def test_gegenprobe_ein_verzeichnis_namens_safetensors_sind_keine_gewichte(tmp_path):
    _, render, _ = _kern()
    (tmp_path / "m" / render.VORGABE_BACKBONE / "transformer" / "x.safetensors").mkdir(parents=True)
    env = _grundumgebung(tmp_path)
    env[render.UMGEBUNG_MODELLE] = str(tmp_path / "m")
    r = _selbsttest(env)
    zeile = _zeile(r.stdout, "Gewichte")[0]
    assert zeile.startswith("Gewichte: fehlen."), zeile
    assert SCHRITT in zeile, zeile


def test_gegenprobe_haengt_nvidia_smi_endet_der_selbsttest_trotzdem_mit_null(tmp_path):
    """Zeitgrenze: die Frist von nvidia-smi (5 s) hält; der Selbsttest wartet nicht die 30 s des Stellvertreters."""
    import time
    bin_ = tmp_path / "bin"
    _ausfuehrbar(bin_ / "nvidia-smi", "#!/bin/sh\n/bin/sleep 30\n")
    env = _grundumgebung(tmp_path)
    env["PATH"] = str(bin_)
    beginn = time.monotonic()
    r = _selbsttest(env)
    assert r.returncode == 0, r.stdout + r.stderr
    assert time.monotonic() - beginn < 25, "der Selbsttest hat auf nvidia-smi gewartet"
    assert _zeile(r.stdout, "Grafikkarte")[0].startswith("Grafikkarte: fehlt"), r.stdout


def test_gegenprobe_ein_grosser_modellordner_ohne_gewichte_antwortet_schnell(tmp_path):
    import time
    _, render, _ = _kern()
    ordner = tmp_path / "m" / render.VORGABE_BACKBONE
    ordner.mkdir(parents=True)
    for i in range(5000):
        (ordner / f"f{i}.txt").write_bytes(b"")
    env = _grundumgebung(tmp_path)
    env[render.UMGEBUNG_MODELLE] = str(tmp_path / "m")
    beginn = time.monotonic()
    r = _selbsttest(env)
    assert time.monotonic() - beginn < 30
    assert _zeile(r.stdout, "Gewichte")[0].startswith("Gewichte: fehlen."), r.stdout


def test_gegenprobe_strg_c_mitten_im_nachsehen_endet_ohne_traceback(tmp_path):
    import signal
    import time
    bin_ = tmp_path / "bin"
    _ausfuehrbar(bin_ / "nvidia-smi", "#!/bin/sh\n/bin/sleep 30\n")
    env = _grundumgebung(tmp_path)
    env["PATH"] = str(bin_)
    # Ein aus einem Hintergrundlauf (`&`) gestarteter Prozess erbt SIGINT als «ignoriert»; dann
    # löste Strg+C keinen KeyboardInterrupt aus. Wie in einem Terminal: Standardbehandlung setzen.
    code = "import signal; signal.signal(signal.SIGINT, signal.default_int_handler)\n" + _CODE
    p = subprocess.Popen([sys.executable, "-c", code], env=env, stdout=subprocess.PIPE,
                         stderr=subprocess.PIPE, text=True, cwd=tmp_path)
    try:
        assert "Selbsttest" in p.stdout.readline()
        time.sleep(1.0)
        p.send_signal(signal.SIGINT)
        err = p.stderr.read()
        rc = p.wait(timeout=20)
    finally:
        if p.poll() is None:
            p.kill()
    assert "Traceback" not in err, err
    assert rc == 130, rc


def test_gegenprobe_als_nobody_mit_unlesbaren_ordnern_bleiben_alle_zeilen_da(tmp_path):
    """Rechte als nobody: ein unlesbarer Ordner nimmt nur seine eigene Zeile mit, der Ausgang bleibt 0."""
    import shutil
    import tempfile
    if not hasattr(os, "setuid") or os.getuid() != 0:
        pytest.skip("braucht root, um zu nobody zu wechseln")
    wurzel = Path(tempfile.mkdtemp(prefix="a1203-nobody-", dir="/tmp"))
    try:
        wurzel.chmod(0o755)

        def nobody():
            os.setgid(65534)
            os.setuid(65534)

        vorab = subprocess.run([sys.executable, "-c", f"import sys; sys.path.insert(0, {str(SRC)!r}); import aiimaging"],
                               preexec_fn=nobody, capture_output=True, cwd=wurzel)
        if vorab.returncode != 0:
            pytest.skip("nobody darf diesen Python oder den Quellordner nicht lesen")
        _, render, stimmung = _kern()
        for unter in ("leer", "d", "h"):
            (wurzel / unter).mkdir()
            (wurzel / unter).chmod(0o755)
        modell = wurzel / "m" / render.VORGABE_BACKBONE
        modell.mkdir(parents=True)
        himmel = wurzel / "himmel"
        himmel.mkdir()
        for p in (wurzel / "m", modell, himmel):
            p.chmod(0o000)
        env = {"PATH": str(wurzel / "leer"), "XDG_DATA_HOME": str(wurzel / "d"), "HOME": str(wurzel / "h"),
               render.UMGEBUNG_MODELLE: str(wurzel / "m"), stimmung.HIMMEL_ORDNER_ENV: str(himmel),
               "AIIMAGING_OLLAMA": "http://127.0.0.1:9"}
        r = subprocess.run([sys.executable, "-c", _CODE], env=env, capture_output=True, text=True,
                           timeout=120, cwd=wurzel, preexec_fn=nobody)
        assert r.returncode == 0, r.stdout + r.stderr
        assert "Traceback" not in r.stdout + r.stderr
        for baustein in ("Blender", "IFC-Umgebung", "torch", "Grafikkarte", "Assistent"):
            assert len(_zeile(r.stdout, baustein)) == 1, (baustein, r.stdout)
        himmelzeile = _zeile(r.stdout, "Himmelsbilder")[0]
        gewichtezeile = _zeile(r.stdout, "Gewichte")[0]
        for zeile in (himmelzeile, gewichtezeile):
            assert "nicht geprüft" in zeile and SCHRITT in zeile, zeile
    finally:
        for p in (wurzel / "m", wurzel / "m" / "z-image-turbo", wurzel / "himmel"):
            try:
                p.chmod(0o755)
            except OSError:
                pass
        shutil.rmtree(wurzel, ignore_errors=True)


# --- Runde 2: der Schritt der IFC-Umgebung wirkt im installierten Paket --------------------------
# Mangel 1 der Gegenlesung: «.venv-ifc im Visbox-Ordner» sucht ``seams`` im installierten Paket
# nicht (es sucht unter der aktiven Umgebung). Die Probe baut ein echtes Wheel, installiert es in
# eine frische venv, liest den Schritt aus der Ausgabe und spielt ihn nach.

def _wheel_installieren(tmp_path: Path) -> Path:
    import shutil
    quelle = tmp_path / "quelle"
    quelle.mkdir()
    for name in ("pyproject.toml", "README.md", "LICENSE", "src"):
        p = WURZEL / name
        if p.is_dir():
            shutil.copytree(p, quelle / name, ignore=shutil.ignore_patterns("__pycache__"))
        elif p.exists():
            shutil.copy2(p, quelle / name)
    rad = tmp_path / "rad"
    bau = subprocess.run([sys.executable, "-m", "pip", "wheel", "--no-deps",
                          "--no-build-isolation", "--no-index", "-q", "-w", str(rad),
                          str(quelle)], timeout=600, capture_output=True, text=True)
    if bau.returncode != 0:
        # Kein Netz in den Proben: gebaut wird mit dem setuptools dieser Umgebung. Ein zu altes
        # setuptools (Distributionspaket gegen neue Python-Fassung) baut kein Wheel: das ist ein
        # Mangel der Umgebung, nicht des Schritts; die Probe nennt es und läuft dort nicht.
        pytest.skip("Wheel nicht baubar (setuptools dieser Umgebung): " + bau.stderr[-300:])
    wheel = next(rad.glob("*.whl"))
    venv = tmp_path / "aktive-venv"
    subprocess.run([sys.executable, "-m", "venv", str(venv)], check=True, timeout=300)
    subprocess.run([str(venv / "bin" / "python"), "-m", "pip", "install", "--no-deps",
                    "--no-index", "-q", str(wheel)], check=True, timeout=300,
                   capture_output=True)
    return venv / "bin" / "python"


@pytest.mark.skipif(os.name == "nt", reason="der Schritt nennt Linux-Befehle")
def test_der_ifc_schritt_fuehrt_im_installierten_wheel_zu_da(tmp_path):
    py = _wheel_installieren(tmp_path)
    env = _grundumgebung(tmp_path)
    r = subprocess.run([str(py), "-c", "from aiimaging import start, seams; import sys; "
                        "sys.exit(start.main(['--selbsttest']))"], env=env, capture_output=True,
                       text=True, timeout=120, cwd=env["HOME"])
    assert r.returncode == 0, r.stdout + r.stderr
    zeile = _zeile(r.stdout, "IFC-Umgebung")[0]
    assert zeile.startswith("IFC-Umgebung: fehlt"), zeile
    schritt = zeile.split(SCHRITT, 1)[1]
    # der Schritt nennt das Anlegen UND das dauerhafte Setzen der Variablen
    anlegen = re.search(r"python3 -m venv (\S+)", schritt)
    setzen = re.search(r"export AIIMAGING_IFC_PYTHON=(\S+?)[»\"']", schritt)
    assert anlegen and setzen, schritt
    assert "Visbox-Ordner" not in schritt, schritt
    ziel = anlegen.group(1).replace("$HOME", env["HOME"])
    # nachgespielt: Umgebung anlegen (ohne pip, kein Netz) und die Variable setzen
    subprocess.run([sys.executable, "-m", "venv", "--without-pip", ziel], check=True, timeout=300)
    env2 = dict(env)
    env2["AIIMAGING_IFC_PYTHON"] = setzen.group(1).replace("$HOME", env["HOME"])
    r2 = subprocess.run([str(py), "-c", "from aiimaging import start; import sys; "
                         "sys.exit(start.main(['--selbsttest']))"], env=env2,
                        capture_output=True, text=True, timeout=120, cwd=env["HOME"])
    assert r2.returncode == 0, r2.stdout + r2.stderr
    assert _zeile(r2.stdout, "IFC-Umgebung")[0].startswith("IFC-Umgebung: da"), r2.stdout
