"""A1343 «Kopie bleibt eigene Mappe»: eine kopierte Mappe rechnet und liest nur in sich.

**Der Befund (Suche als frischer Nutzer, 22.12.2026):** Mappe im Dateimanager kopiert, Kopie
geöffnet, gerechnet: «fertig, 1 Bild eingetragen», und das Bild lag im Original. Die Einträge
in ``speicher/`` nannten volle Pfade und trafen die andere Mappe.

Geprüft wird über ``arbeitsgang.rechne``, die Sicht der Web-Seite und ihre Bildausgabe. Die
Geometriestufe ist die echte, Blender und Bildmodell sind Attrappen, die zählen.
"""

import hashlib
import json
import os
import shutil
import struct
import sys
import zlib
from pathlib import Path

import pytest

from aiimaging import arbeitsgang, kette, projekt
from aiimaging.graph import ZUSAGEN_FELD, ArtefaktCache
from aiimaging.kette import ART_GEOMETRIE, ART_MULTIPASS, ART_QA, ART_RENDER

FLAECHE = Path(__file__).resolve().parents[1] / "oberflaeche"


@pytest.fixture(scope="module")
def server():
    sys.path.insert(0, str(FLAECHE))
    try:
        import server as modul
        return modul
    finally:
        sys.path.remove(str(FLAECHE))


def _png(pfad: Path, wert: int) -> str:
    def block(art, nutz):
        return (struct.pack(">I", len(nutz)) + art + nutz
                + struct.pack(">I", zlib.crc32(art + nutz) & 0xFFFFFFFF))
    pfad.write_bytes(b"\x89PNG\r\n\x1a\n"
                     + block(b"IHDR", struct.pack(">IIBBBBB", 1, 1, 8, 0, 0, 0, 0))
                     + block(b"IDAT", zlib.compress(bytes([0, wert]))) + block(b"IEND", b""))
    return str(pfad)


def _glb(pfad: Path) -> Path:
    """Ein Quader von 8 x 3 x 5 m, so weit beschrieben, wie die Geometriestufe liest."""
    punkte = struct.pack("<9f", 0, 0, 0, 8, 3, 0, 8, 3, 5)
    js = json.dumps({
        "asset": {"version": "2.0"}, "scene": 0, "scenes": [{"nodes": [0]}],
        "nodes": [{"mesh": 0, "name": "Haus"}],
        "meshes": [{"primitives": [{"attributes": {"POSITION": 0}}]}],
        "accessors": [{"bufferView": 0, "componentType": 5126, "count": 3, "type": "VEC3",
                       "min": [0, 0, 0], "max": [8, 3, 5]}],
        "bufferViews": [{"buffer": 0, "byteLength": len(punkte)}],
        "buffers": [{"byteLength": len(punkte)}]}).encode()
    js += b" " * (-len(js) % 4)
    rumpf = (struct.pack("<II", len(js), 0x4E4F534A) + js
             + struct.pack("<II", len(punkte), 0x004E4942) + punkte)
    pfad.parent.mkdir(parents=True, exist_ok=True)
    pfad.write_bytes(struct.pack("<4sII", b"glTF", 2, 12 + len(rumpf)) + rumpf)
    return pfad


class Werkbank:
    """Zählt jede Stufe und merkt sich, aus welchen Dateien sie rechnete."""

    def __init__(self):
        self.aufrufe, self.gelesen = [], []

    def tabelle(self):
        return {ART_GEOMETRIE: self.geometrie, ART_MULTIPASS: self.multipass,
                ART_RENDER: self.render, ART_QA: self.qa}

    def geometrie(self, **kw):
        self.aufrufe.append("geometrie")
        return kette.AUSFUEHRER[ART_GEOMETRIE](**kw)

    def multipass(self, *, knoten, eingaben, out_dir):
        self.aufrufe.append("multipass")
        self.gelesen.append(eingaben[0]["glb_path"])
        return {"status": "ok", "depth_png": _png(Path(out_dir) / "tiefe.png", 10),
                "beauty_png": _png(Path(out_dir) / "beauty.png", 20),
                "bericht": {"ordner": str(out_dir), "dateien": [str(Path(out_dir) / "tiefe.png")]}}

    def render(self, *, knoten, eingaben, out_dir):
        self.aufrufe.append("render")
        self.gelesen.append(eingaben[0]["depth_png"])
        return {"status": "ok", "bild_png": _png(Path(out_dir) / "bild.png", 30)}

    def qa(self, *, knoten, eingaben, out_dir):
        self.aufrufe.append("qa")
        self.gelesen.append(eingaben[1]["bild_png"])
        return {"status": "ok", "bestanden": True, "score": 0.9,
                "schwelle": knoten.params["schwelle"]}


EINSTELLUNGEN = {"prompt": "Abendlicht", "seed": 7, "up_axis": "Y"}


@pytest.fixture
def original(tmp_path):
    """Eine gerechnete Mappe, das Modell liegt darin (wie nach «Datei laden …»)."""
    wurzel = tmp_path / "Haus am Hang"
    arbeitsgang.lege_an(wurzel, _glb(wurzel / "haus.glb"), einstellungen=EINSTELLUNGEN)
    arbeitsgang.rechne(wurzel, ausfuehrer=Werkbank().tabelle())
    return wurzel


def _abdruck(ordner: Path) -> dict:
    return {str(p.relative_to(ordner)): (hashlib.sha256(p.read_bytes()).hexdigest(),
                                         p.stat().st_mtime_ns)
            for p in sorted(ordner.rglob("*")) if p.is_file()}


def _rechne(mappe, **mehr):
    bank = Werkbank()
    return bank, arbeitsgang.rechne(mappe, ausfuehrer=bank.tabelle(), **mehr)


def _pruefe_eigenes_bild(server, mappe: Path, ergebnis: dict):
    """Das Bild liegt in dieser Mappe, und die Web-Seite zeigt es dort."""
    for name in ergebnis["bilder"]:
        datei = projekt.loese_pfad(name, mappe)
        assert not Path(name).is_absolute() and ".." not in Path(name).parts, name
        assert datei.resolve().is_relative_to(mappe.resolve())
        assert server.bildpfad(mappe, name).read_bytes() == datei.read_bytes()
    bilder = server.sicht(mappe)["bilder"]
    assert bilder and all(b["vorhanden"] is True for b in bilder), bilder


def _mache_alt(mappe: Path, *, vorher: Path | None = None):
    """Die Einträge so umschreiben, wie sie bis zum 22.12.2026 dastanden: volle Pfade."""
    ordner = mappe / arbeitsgang.SPEICHERORDNER
    for datei in ordner.glob("*.json"):
        text = datei.read_text(encoding="utf-8")
        ziel = str(vorher or mappe)
        eintrag = json.loads(text.replace("<mappe>", ziel))
        zusagen = eintrag.pop("_zusagen_der_mappe", None)
        if zusagen:
            eintrag[ZUSAGEN_FELD] = zusagen
        datei.write_text(json.dumps(eintrag), encoding="utf-8")


# ------------------------------------------------------------------ kopiert

def test_eine_kopie_zeigt_ihr_eigenes_bild_und_laesst_das_original_in_ruhe(server, original):
    kopie = original.with_name("Haus am Hang Kopie")
    shutil.copytree(original, kopie)
    vorher = _abdruck(original)

    bank, ergebnis = _rechne(kopie)

    assert ergebnis["lauf"]["status"] == "ok" and len(ergebnis["bilder"]) == 1
    _pruefe_eigenes_bild(server, kopie, ergebnis)
    assert _abdruck(original) == vorher
    assert bank.aufrufe == [], "die Kopie bringt ihre Dateien mit und muss nicht neu rechnen"


def test_die_kopie_rechnet_auch_mit_neuem_prompt_nur_aus_eigenen_dateien(server, original):
    """Hier rechnet die Bildstufe neu, und die Tiefe davor kommt aus dem Speicher."""
    kopie = original.with_name("Kopie")
    shutil.copytree(original, kopie)
    vorher = _abdruck(original)

    bank, ergebnis = _rechne(kopie, prompt="Morgenlicht")

    assert "render" in bank.aufrufe and "multipass" not in bank.aufrufe
    assert all(Path(p).is_relative_to(kopie) for p in bank.gelesen), bank.gelesen
    _pruefe_eigenes_bild(server, kopie, ergebnis)
    assert _abdruck(original) == vorher


def test_die_kopie_lebt_weiter_wenn_das_original_weg_ist(server, original):
    kopie = original.with_name("Kopie")
    shutil.copytree(original, kopie)
    shutil.rmtree(original)
    bank, ergebnis = _rechne(kopie)
    assert bank.aufrufe == []
    _pruefe_eigenes_bild(server, kopie, ergebnis)


def test_fehlt_der_kopie_das_bild_rechnet_sie_es_selbst(server, original):
    """Das Original hat es noch; genommen wird es trotzdem nicht."""
    kopie = original.with_name("Kopie")
    shutil.copytree(original, kopie)
    for bild in kopie.glob("laeufe/render-*/bild.png"):
        bild.unlink()
    vorher = _abdruck(original)
    bank, ergebnis = _rechne(kopie)
    assert bank.aufrufe == ["render"]
    _pruefe_eigenes_bild(server, kopie, ergebnis)
    assert _abdruck(original) == vorher


# ------------------------------------------------------------------ umbenannt, verschoben

def _anderes_laufwerk(mappe: Path) -> Path | None:
    kandidat = Path("/dev/shm")
    if kandidat.is_dir() and os.access(kandidat, os.W_OK) \
            and kandidat.stat().st_dev != mappe.stat().st_dev:
        return kandidat
    return None


def test_umbenannt_trifft_der_speicher_weiter(server, original):
    neu = original.with_name("Haus am See")
    original.rename(neu)
    bank, ergebnis = _rechne(neu)
    assert bank.aufrufe == []
    _pruefe_eigenes_bild(server, neu, ergebnis)
    assert not original.exists()


def test_umbenannt_und_am_alten_ort_liegt_eine_andere_mappe(server, original):
    """Umbenannt, dann zurückkopiert und dort weitergearbeitet: zwei Mappen, zwei Bilder."""
    neu = original.with_name("Haus am See")
    original.rename(neu)
    shutil.copytree(neu, original)
    vorher = _abdruck(original)
    _, ergebnis = _rechne(neu)
    _pruefe_eigenes_bild(server, neu, ergebnis)
    assert _abdruck(original) == vorher


def test_auf_ein_anderes_laufwerk_verschoben(server, original):
    laufwerk = _anderes_laufwerk(original)
    if laufwerk is None:
        pytest.skip("kein zweites Laufwerk auf diesem Rechner")
    ziel = laufwerk / f"a1343-{os.getpid()}"
    try:
        shutil.move(str(original), str(ziel))
        bank, ergebnis = _rechne(ziel)
        assert bank.aufrufe == []
        _pruefe_eigenes_bild(server, ziel, ergebnis)
    finally:
        shutil.rmtree(ziel, ignore_errors=True)


# ------------------------------------------------------------------ Verweise (Symlinks)

def _verweis(von: Path, auf: Path):
    try:
        von.symlink_to(auf, target_is_directory=auf.is_dir())
    except (OSError, NotImplementedError):
        pytest.skip("Verweise sind hier nicht erlaubt")


@pytest.mark.parametrize("alt", [False, True], ids=["neu", "volle-pfade"])
def test_ueber_einen_verweis_geoeffnet_ist_es_dieselbe_mappe(server, original, tmp_path, alt):
    if alt:
        _mache_alt(original)
    weg = tmp_path / "verweis"
    _verweis(weg, original)
    bank, ergebnis = _rechne(weg)
    assert bank.aufrufe == []
    _pruefe_eigenes_bild(server, weg, ergebnis)
    bank, ergebnis = _rechne(original)
    assert bank.aufrufe == []


def test_ein_verweis_in_der_kopie_auf_das_original_gilt_nicht(server, original):
    """Kopien «mit Verweisen erhalten» können auf das Original zeigen: das ist nicht drin."""
    kopie = original.with_name("Kopie")
    shutil.copytree(original, kopie)
    bild = next(kopie.glob("laeufe/render-*/bild.png"))
    bild.unlink()
    _verweis(bild, next(original.glob("laeufe/render-*/bild.png")))
    speicher = arbeitsgang.SpeicherDerMappe(kopie)
    verworfen = [s for s in speicher.schluessel() if speicher.hole(s) is None]
    assert len(verworfen) == 1


# ------------------------------------------------------------------ alte Mappen

def test_eine_alte_mappe_an_ihrem_ort_rechnet_nicht_neu(server, original):
    _mache_alt(original)
    bank, ergebnis = _rechne(original)
    assert bank.aufrufe == []
    _pruefe_eigenes_bild(server, original, ergebnis)


def test_eine_alte_kopie_rechnet_einmal_neu_und_dann_nie_mehr(server, original):
    kopie = original.with_name("Kopie")
    shutil.copytree(original, kopie)
    _mache_alt(original)
    _mache_alt(kopie, vorher=original)
    vorher = _abdruck(original)

    bank, ergebnis = _rechne(kopie)
    assert bank.aufrufe == ["geometrie", "multipass", "render"]
    assert all(Path(p).is_relative_to(kopie) for p in bank.gelesen), bank.gelesen
    _pruefe_eigenes_bild(server, kopie, ergebnis)
    assert _abdruck(original) == vorher

    bank, ergebnis = _rechne(kopie)
    assert bank.aufrufe == []
    _pruefe_eigenes_bild(server, kopie, ergebnis)


def test_ein_echter_alter_eintrag_des_kerns_bleibt_lesbar(tmp_path):
    """Geschrieben von ``ArtefaktCache`` selbst, nicht nachgebaut."""
    bild = tmp_path / "m" / "laeufe" / "bild.png"
    bild.parent.mkdir(parents=True)
    _png(bild, 1)
    fremd = tmp_path / "fremd.png"
    _png(fremd, 2)
    alt = ArtefaktCache(tmp_path / "m" / arbeitsgang.SPEICHERORDNER)
    alt.lege_ab("a", {"ausgaben": {"bild_png": str(bild)}}, zusagen=[bild])
    alt.lege_ab("b", {"ausgaben": {"bild_png": str(fremd)}}, zusagen=[fremd])
    alt.lege_ab("c", {"ausgaben": {"bild_png": str(fremd)}})
    alt.lege_ab("d", {"ausgaben": {"score": 0.5}})
    alt.lege_ab("e", {"ausgaben": {"karte": str(fremd)}}, zusagen=[fremd])
    speicher = arbeitsgang.SpeicherDerMappe(tmp_path / "m")
    assert speicher.hole("a")["ausgaben"]["bild_png"] == str(bild)
    assert [speicher.hole(s) for s in "bce"] == [None, None, None]
    assert speicher.hole("d")["ausgaben"] == {"score": 0.5}
    assert speicher.hole("gibt-es-nicht") is None


# ------------------------------------------------------------------ das Modell ausserhalb

def test_ein_modell_ausserhalb_der_mappe_kostet_keinen_neuen_lauf(server, tmp_path):
    """Eine durchgereichte glb bleibt an ihrem Ort: Eingabe der Mappe, kein fremdes Ergebnis."""
    mappe = tmp_path / "m"
    arbeitsgang.lege_an(mappe, _glb(tmp_path / "quelle" / "haus.glb"),
                        einstellungen=EINSTELLUNGEN)
    _rechne(mappe)
    kopie = tmp_path / "k"
    shutil.copytree(mappe, kopie)
    for ort in (mappe, kopie):
        bank, ergebnis = _rechne(ort)
        assert bank.aufrufe == []
        _pruefe_eigenes_bild(server, ort, ergebnis)


# ------------------------------------------------------------------ was im Eintrag steht

def test_im_speicher_steht_kein_pfad_dieser_platte(original):
    for datei in (original / arbeitsgang.SPEICHERORDNER).glob("*.json"):
        assert str(original) not in datei.read_text(encoding="utf-8")


def test_ablegen_und_holen_aendert_keinen_wert(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "ok").write_text("eine Datei, die heisst wie ein Statuswort")
    ausgaben = {"status": "ok", "satz": "a//b und ./c", "leer": "", "zahl": 3, "nichts": None,
                "fremd": "/usr/bin/blender", "null": "laeufe/\0", "lang": "x/" * 9000,
                "tief": [{"pfad": str(tmp_path / "laeufe" / "x")}, "Weiter\nunten /"]}
    for wurzel in (tmp_path, Path("."), Path("m")):
        speicher = arbeitsgang.SpeicherDerMappe(wurzel)
        speicher.lege_ab("s", {"status": "ok", "ausgaben": ausgaben})
        geholt = speicher.hole("s")["ausgaben"]
        geholt["tief"][0]["pfad"] = str(Path(geholt["tief"][0]["pfad"]).absolute())
        assert geholt == ausgaben
        if wurzel == tmp_path:
            assert str(tmp_path) not in (tmp_path / arbeitsgang.SPEICHERORDNER
                                         / "s.json").read_text(encoding="utf-8")


def test_relativ_abgelegt_und_mit_vollem_ort_geholt(tmp_path, monkeypatch):
    """«ok» ist ein Statuswort, auch wenn in der Mappe eine Datei so heisst."""
    monkeypatch.chdir(tmp_path)
    (tmp_path / "ok").write_text("Datei")
    (tmp_path / "laeufe").mkdir()
    _png(tmp_path / "laeufe" / "bild.png", 1)
    ausgaben = {"status": "ok", "satz": "laeufe/fehlt", "bild_png": "laeufe/bild.png"}
    arbeitsgang.SpeicherDerMappe(".").lege_ab("s", {"ausgaben": ausgaben})
    geholt = arbeitsgang.SpeicherDerMappe(tmp_path).hole("s")["ausgaben"]
    assert geholt == {**ausgaben, "bild_png": str(tmp_path / "laeufe" / "bild.png")}


def test_eine_mappe_mit_relativem_ort(server, original, monkeypatch):
    """Vom selben Arbeitsordner aus gerufen, heissen Original und Kopie nur beim Namen."""
    monkeypatch.chdir(original.parent)
    kopie = Path("Kopie")
    shutil.copytree(original, kopie)
    for ordner in (Path(original.name), kopie):
        _rechne(ordner, prompt="Nebel")
        bank, ergebnis = _rechne(ordner, prompt="Nebel")
        assert bank.aufrufe == []
        _pruefe_eigenes_bild(server, ordner, ergebnis)


@pytest.mark.parametrize("angabe", ["<mappe>/../fremd.png", "<mappe>/fehlt.png", "<modell>",
                                    "<mappe>/schleife.png"])
def test_ein_eintrag_der_aus_der_mappe_hinausweist_gilt_nicht(tmp_path, angabe):
    mappe = tmp_path / "m"
    speicher = arbeitsgang.SpeicherDerMappe(mappe)
    _png(tmp_path / "fremd.png", 1)
    if "schleife" in angabe:
        _verweis(mappe / "schleife.png", mappe / "schleife.png")
    (mappe / arbeitsgang.SPEICHERORDNER / "x.json").write_text(
        json.dumps({"ausgaben": {"bild_png": angabe}}), encoding="utf-8")
    assert speicher.hole("x") is None
