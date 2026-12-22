"""A1201 «Gewichte kommen geprüft»: Abruf mit Lizenzhinweis, Fortschritt und Prüfsumme.

Kein Netz ausser 127.0.0.1. Ein Stellvertreter spielt die Quelle: Er gibt kleine Probedateien
heraus und schreibt jede Anfrage in dasselbe Protokoll wie die Ausgabe des Abrufs. So ist die
Reihenfolge (erst Hinweis, dann Anfrage) gemessen und nicht behauptet.
"""
from __future__ import annotations

import dataclasses
import errno
import hashlib
import http.server
import os
import re
import signal
import socket
import ssl
import subprocess
import sys
import threading
import time
import tomllib
import urllib.error
from pathlib import Path

import pytest

from aiimaging import gewichte_abruf as ga

WURZEL = Path(__file__).resolve().parents[1]
BERICHT = (WURZEL / "docs" / "LIZENZPRUEFUNG_GEWICHTE_2026-12.md").read_text(encoding="utf-8")
QWEN = "qwen-image-2.1"
INHALT = bytes(range(256)) * 12_000          # rund 3 MB, mehrere Leseblöcke


# ------------------------------------------------------------------ der Stellvertreter

class Quelle:
    """Ein Server auf 127.0.0.1; ``antwort(handler, pfad)`` darf das Verhalten je Probe ändern."""

    def __init__(self, protokoll: list):
        self.protokoll, self.anfragen, self.inhalte, self.antwort = protokoll, [], {}, None
        quelle = self

        class H(http.server.BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_GET(self):
                quelle.anfragen.append(self.path)
                quelle.protokoll.append(("anfrage", self.path))
                if quelle.antwort and quelle.antwort(self, self.path):
                    return
                self.gib(quelle.inhalte.get(self.path.split("?")[0]))

            def gib(self, daten):
                if daten is None:
                    self.send_error(404)
                    return
                self.send_response(200)
                self.send_header("Content-Length", str(len(daten)))
                self.end_headers()
                self.wfile.write(daten)

            def leite(self, ziel, code=302):
                self.send_response(code)
                self.send_header("Location", ziel)
                self.send_header("Content-Length", "0")
                self.end_headers()

        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.server.daemon_threads = True
        self.host = f"127.0.0.1:{self.server.server_port}"
        threading.Thread(target=self.server.serve_forever, args=(0.02,), daemon=True).start()

    def zu(self):
        self.server.shutdown()
        self.server.server_close()


class Buehne:
    """Stellvertreter, kleine Einträge zu den echten zehn, Protokoll und Antworten."""

    def __init__(self, tmp_path):
        self.protokoll: list = []
        self.quelle = Quelle(self.protokoll)
        self.ordner = tmp_path / "modelle"
        self.netz = ga.Netz(basis=f"http://{self.quelle.host}", schema="http")
        # Die echten Einträge mit Namen, Lizenz und Hinweis; nur die Dateien sind klein.
        self.gewichte = tuple(self.klein(g) for g in ga.GEWICHTE)

    def klein(self, g, inhalt=INHALT):
        dateien = []
        for n, pfad in enumerate(("model_index.json", "transformer/teil-1.safetensors")
                                 if len(g.dateien) > 5 else ("model.safetensors",)):
            daten = b'{"n": %d}' % n if pfad.endswith(".json") else inhalt + g.schluessel.encode()
            self.quelle.inhalte[f"/{g.quelle}/resolve/{g.revision}/{pfad}"] = daten
            dateien.append(ga.Datei(pfad, hashlib.sha256(daten).hexdigest(), len(daten)))
        return dataclasses.replace(g, dateien=tuple(dateien))

    def eintrag(self, schluessel):
        return next(g for g in self.gewichte if g.schluessel == schluessel)

    def lauf(self, antworten, wahl=None, **kw):
        rest = list(antworten)

        def frage(text):
            self.protokoll.append(("frage", text))
            return rest.pop(0) if rest else ""
        kw = {"modellordner": self.ordner, "netz": self.netz, "gewichte": self.gewichte,
              "frage": frage, "sag": lambda t: self.protokoll.append(("aus", t)), **kw}
        rc = ga.abruf(wahl, **kw)
        self.offene_antworten = rest
        return rc

    @property
    def text(self):
        return "\n".join(t for art, t in self.protokoll if art in ("aus", "frage"))

    def vor_der_ersten_anfrage(self):
        bis = next((i for i, (art, _) in enumerate(self.protokoll) if art == "anfrage"),
                   len(self.protokoll))
        return "\n".join(t for _, t in self.protokoll[:bis])

    def dateien(self):
        """Alles, was unter dem Modellordner liegt, auch Verstecktes."""
        return sorted(str(p.relative_to(self.ordner)) for p in self.ordner.rglob("*")
                      if not p.is_dir()) if self.ordner.exists() else []

    def anfragen_fuer(self, g):
        return [p for p in self.quelle.anfragen if f"/{g.quelle}/" in p]


@pytest.fixture
def buehne(tmp_path):
    b = Buehne(tmp_path)
    yield b
    b.quelle.zu()


# ------------------------------------------------------------------ der Lizenzbericht

def _tabelle():
    zeilen = {}
    for z in BERICHT.splitlines():
        if re.match(r"\| G\d+ \|", z):
            f = [x.strip() for x in z.strip().strip("|").split("|")]
            zeilen[int(f[0][1:])] = f
    return zeilen


def _hinweise():
    funde = re.findall(r"^### G(\d+) ·.*?^- \*\*Hinweissatz vor dem Abruf:\*\* «(.*?)»$",
                       BERICHT, re.M | re.S)
    return {int(n): satz for n, satz in funde}


def test_satz4_eintraege_gleichen_dem_lizenzbericht():
    tabelle = _tabelle()
    erlaubt = {n: f for n, f in tabelle.items()
               if f[7] in ("zulässig", "zulässig mit Marke Lizenz offen")}
    assert len(erlaubt) == 10
    assert len(ga.GEWICHTE) == len(erlaubt)
    assert {g.nr for g in ga.GEWICHTE} == set(erlaubt)
    for g in ga.GEWICHTE:
        zeile = erlaubt[g.nr]
        assert zeile[2] == f"`{g.quelle}`"
        assert re.match(r"[0-9a-f]{40}", zeile[3]).group() == g.revision
        for datei, summe in re.findall(r"Datei `([^`]+)` SHA-256 ([0-9a-f]{64})", zeile[3]):
            assert {d.pfad: d.sha256 for d in g.dateien}[datei] == summe
        gb = float(zeile[4].split()[0].replace(",", "."))
        assert g.groesse / 1e9 == pytest.approx(gb, abs=0.06), g.name
        assert g.lizenz
        assert g.eigene_zustimmung == (zeile[7] == "zulässig mit Marke Lizenz offen")


def test_satz4_jede_datei_hat_pruefsumme_groesse_und_sicheren_pfad():
    for g in ga.GEWICHTE:
        assert g.dateien
        assert len({d.pfad for d in g.dateien}) == len(g.dateien)
        for d in g.dateien:
            assert re.fullmatch(r"[0-9a-f]{64}", d.sha256) and d.groesse > 0
            assert ga.pfad_ok(d.pfad), d.pfad
        assert any(d.pfad.endswith(".safetensors") for d in g.dateien)


def test_satz4_eintraege_gleichen_der_registry_und_liegen_dort_wo_die_visbox_laedt():
    from aiimaging import backbone, einbetter, tiefenschaetzer
    soll = {}
    for name, b in backbone.BACKBONES.items():
        if b.stillgelegt or not backbone.ladefreigabe(name, umgebung={})["darf"]:
            continue
        soll[b.modell_id] = b.gewichte_ordner or b.name
        if b.controlnet_id:
            soll[b.controlnet_id] = b.controlnet_ordner
        g = next(x for x in ga.GEWICHTE if x.quelle == b.modell_id)
        oben = {d.pfad.split("/")[0] for d in g.dateien}
        assert set(b.dateien) <= oben
    for m in (einbetter, tiefenschaetzer):
        soll.update({x.modell_id: x.name for x in m.waehle()})
    assert {g.quelle: g.schluessel for g in ga.GEWICHTE} == soll
    vorgabe = {backbone.VORGABE_BACKBONE,
               backbone.BACKBONES[backbone.VORGABE_BACKBONE].controlnet_ordner,
               einbetter.VORGABE_EINBETTER, tiefenschaetzer.VORGABE_TIEFENSCHAETZER}
    assert {g.schluessel for g in ga.GEWICHTE if g.vorgabe} == vorgabe


def test_die_hinweissaetze_sind_wortgleich_mit_dem_bericht():
    hinweise = _hinweise()
    assert len(hinweise) == 10
    assert {g.nr: g.hinweis for g in ga.GEWICHTE} == hinweise


def test_nur_https_zur_quelle():
    assert ga.NETZ.basis == "https://huggingface.co" and ga.NETZ.schema == "https"
    gut = ("https://huggingface.co/api/x", "https://us.aws.cdn.hf.co/a?b=c",
           "https://eu.aws.cdn.hf.co/a")
    schlecht = ("http://huggingface.co/x", "http://us.aws.cdn.hf.co/a", "https://huggingface.co:444/x",
                "https://huggingface.co.boese.example/x", "https://cdn.hf.co.example/x",
                "https://boesecdn.hf.co/x", "https://a@us.aws.cdn.hf.co/x", "file:///etc/hosts",
                "ftp://huggingface.co/x", "https://us.aws.cdn.hf.co:x/", "https://127.0.0.1/x",
                "https://huggingface.co\\@boese.example/x")
    assert [u for u in gut if not ga.NETZ.erlaubt(u)] == []
    assert [u for u in schlecht if ga.NETZ.erlaubt(u)] == []


@pytest.mark.parametrize("pfad", ["../x", "/x", "a/../x", "a//x", "", "a\\x", "a/.", "C:x", ".x"])
def test_kein_pfad_verlaesst_den_modellordner(pfad):
    assert not ga.pfad_ok(pfad)


# ------------------------------------------------------------------ Satz 1 bis 3

def test_satz1_hinweis_dann_fortschritt_dann_datei(buehne):
    g = buehne.eintrag("depth-anything-v2-small")
    assert buehne.lauf(["ja"], [g.schluessel]) == 0
    assert _hinweise()[g.nr] in buehne.vor_der_ersten_anfrage()
    ab = next(i for i, (art, _) in enumerate(buehne.protokoll) if art == "anfrage")
    danach = [t for art, t in buehne.protokoll[ab:] if art == "aus"]
    fortschritt = [t for t in danach if re.search(r"\d+ %.*\d+ MB", t)]
    assert len(fortschritt) >= 2, danach
    prozent = [int(re.search(r"(\d+) %", t).group(1)) for t in fortschritt]
    assert prozent == sorted(prozent) and prozent[-1] == 100 and prozent.count(100) == 1
    assert buehne.dateien() == ["depth-anything-v2-small/model.safetensors"]
    datei = buehne.ordner / buehne.dateien()[0]
    assert hashlib.sha256(datei.read_bytes()).hexdigest() == g.dateien[0].sha256


def test_satz1_mehrere_dateien_liegen_am_ende_vollstaendig_da(buehne):
    assert buehne.lauf(["ja"], ["z-image-turbo"]) == 0
    assert buehne.dateien() == ["z-image-turbo/model_index.json",
                                "z-image-turbo/transformer/teil-1.safetensors"]


def test_satz2_falsche_pruefsumme_wird_nicht_angenommen(buehne):
    for pfad in buehne.quelle.inhalte:
        if "Depth" in pfad:
            buehne.quelle.inhalte[pfad] = buehne.quelle.inhalte[pfad][:-1] + b"X"   # gleiche Grösse
    assert buehne.lauf(["ja"], ["depth-anything-v2-small"]) != 0
    assert buehne.dateien() == []
    assert not (buehne.ordner / "depth-anything-v2-small").exists()
    satz = next(t for a, t in buehne.protokoll if a == "aus" and "Prüfsumme" in t and "stimmt nicht" in t)
    assert "Nächster Schritt" in satz
    assert " 100 %" not in buehne.text


def test_satz2_ein_falsches_gewicht_haelt_die_uebrigen_nicht_auf(buehne):
    for pfad in buehne.quelle.inhalte:
        if "dinov2" in pfad:
            buehne.quelle.inhalte[pfad] = b"\0" * len(buehne.quelle.inhalte[pfad])
    assert buehne.lauf(["ja"], ["dinov2-base", "siglip2-base"]) == 3
    assert [p.name for p in buehne.ordner.iterdir()] == ["siglip2-base"]


@pytest.mark.parametrize("antwort", ["nein", "", "n", "vielleicht", "ja?", "Ja, aber"])
def test_satz3_ohne_ja_keine_anfrage(buehne, antwort):
    assert buehne.lauf([antwort] * 20) == 0
    assert buehne.quelle.anfragen == []
    assert buehne.dateien() == []


def test_satz3_ende_der_eingabe_heisst_nein(buehne):
    def frage(_):
        raise EOFError
    assert buehne.lauf([], frage=frage) == 0
    assert buehne.quelle.anfragen == []


# ------------------------------------------------------------------ Satz 6 bis 8

def test_satz6_lizenzname_und_adresse_stehen_vor_der_frage(buehne):
    buehne.lauf(["nein", "nein"])
    fragen = [i for i, (a, _) in enumerate(buehne.protokoll) if a == "frage"]
    assert len(fragen) == 2
    for g in buehne.gewichte:
        bis = fragen[1] if g.schluessel == QWEN else fragen[0]
        vorher = "\n".join(t for _, t in buehne.protokoll[:bis])
        assert g.hinweis in vorher
        block = vorher[vorher.index(g.hinweis):].split("\n\n")[0]
        assert g.lizenz in block
        adresse = f"{buehne.netz.basis}/{g.quelle}/resolve/{g.revision}/"
        datei = {5: "LICENSE.md", 6: "LICENSE"}.get(g.nr, "README.md")
        assert adresse + datei in block
        if datei == "README.md":
            assert "kein eigener Lizenztext" in block   # ehrlich: es gibt dort keine Lizenzdatei


def test_satz6_g6_steht_vor_der_ersten_anfrage_samt_zusatz_zur_1_0(buehne):
    assert buehne.lauf(["ja", "nein"]) == 0
    vorher = buehne.vor_der_ersten_anfrage()
    assert _hinweise()[6] in vorher
    assert "Ab der öffentlichen Visbox 1.0 ist Qwen-Image-2.1 nur auf ausdrückliche Wahl" in vorher
    assert "Qwen Research License Agreement" in vorher


@pytest.mark.parametrize("eigene", ["nein", "", "1", "alle"])
def test_satz7_ja_zu_den_uebrigen_holt_qwen_nicht(buehne, eigene):
    assert buehne.lauf(["ja"] + [eigene] * 5) == 0
    assert buehne.anfragen_fuer(buehne.eintrag(QWEN)) == []
    assert not (buehne.ordner / QWEN).exists()
    assert len(list(buehne.ordner.iterdir())) == 9


def test_satz7_nummer_6_in_der_sammelfrage_ist_kein_ja_zu_qwen(buehne):
    buehne.lauf(["1, 6", "10", "nein"])
    assert buehne.anfragen_fuer(buehne.eintrag(QWEN)) == []


def test_satz7_eigenes_ja_holt_qwen_auch_ohne_die_uebrigen(buehne):
    assert buehne.lauf(["nein", "ja"]) == 0
    assert [p.name for p in buehne.ordner.iterdir()] == [QWEN]
    assert len(buehne.quelle.anfragen) == len(buehne.eintrag(QWEN).dateien)


def test_satz8_schalter_nicht_umgelegt_qwen_im_standard(buehne, monkeypatch):
    assert ga.QWEN_NUR_AUF_WAHL is False                       # Stand vor der 1.0
    assert len(ga.standard_abruf()) == 10
    assert buehne.lauf(["nein", "ja"]) == 0
    assert buehne.anfragen_fuer(buehne.eintrag(QWEN))


def test_satz8_schalter_umgelegt_qwen_nur_auf_wahl(buehne, monkeypatch):
    monkeypatch.setattr(ga, "QWEN_NUR_AUF_WAHL", True)
    assert [g.nr for g in ga.standard_abruf()] == [1, 2, 3, 4, 5, 7, 8, 9, 10]
    assert buehne.lauf(["ja", "ja", "ja"]) == 0
    assert buehne.offene_antworten == ["ja", "ja"]             # nach Qwen wurde gar nicht gefragt
    assert buehne.anfragen_fuer(buehne.eintrag(QWEN)) == []
    assert f"--nur {QWEN}" in buehne.text                       # der Weg zur Wahl steht da
    # Ausdrücklich gewählt: Hinweis und eigenes Ja bleiben nötig.
    assert buehne.lauf(["nein"], [QWEN]) == 0
    assert buehne.anfragen_fuer(buehne.eintrag(QWEN)) == []
    assert buehne.lauf(["ja"], [QWEN]) == 0
    assert (buehne.ordner / QWEN).is_dir()


def test_satz8_der_schalter_steht_an_einer_stelle():
    quelle = Path(ga.__file__).read_text(encoding="utf-8")
    assert len(re.findall(r"^QWEN_NUR_AUF_WAHL\b.*=", quelle, re.M)) == 1
    assert quelle.count("if QWEN_NUR_AUF_WAHL") == 1


# ------------------------------------------------------------------ Auswahl und Bestand

def test_auswahl_mit_nummern(buehne):
    assert buehne.lauf(["10 und 7", "nein"]) == 0
    assert sorted(p.name for p in buehne.ordner.iterdir()) == ["depth-anything-v2-small", "siglip2-base"]


def test_unbekannter_name_wird_mit_satz_abgewiesen(buehne):
    assert buehne.lauf(["ja"], ["gibt-es-nicht"]) == 2
    assert "gibt-es-nicht" in buehne.text and buehne.quelle.anfragen == []


def test_was_schon_da_ist_wird_nicht_neu_geladen(buehne):
    wahl = ["depth-anything-v2-small"]
    assert buehne.lauf(["ja"], wahl) == 0
    n = len(buehne.quelle.anfragen)
    assert buehne.lauf(["ja"], wahl) == 0
    assert len(buehne.quelle.anfragen) == n and "liegt schon" in buehne.text


def test_ein_fremder_ordner_bleibt_unangetastet(buehne):
    ziel = buehne.ordner / "depth-anything-v2-small"
    ziel.mkdir(parents=True)
    (ziel / "model.safetensors").write_bytes(b"von Hand")
    assert buehne.lauf(["ja"], ["depth-anything-v2-small"]) == 3
    assert (ziel / "model.safetensors").read_bytes() == b"von Hand"
    assert buehne.quelle.anfragen == [] and "Nächster Schritt" in buehne.text


# ------------------------------------------------------------------ Alltag: Platz, Netz, Abbruch

def test_zu_wenig_platz_wird_vor_der_ersten_anfrage_gesagt(buehne):
    assert buehne.lauf(["ja"], ["z-image-turbo"], frei=lambda _: 1_000_000) == 2
    assert buehne.quelle.anfragen == []
    assert "GB frei" in buehne.text and "Nächster Schritt" in buehne.text


def test_platte_laeuft_waehrend_des_ladens_voll(buehne, monkeypatch):
    def voll(fd):
        raise OSError(errno.ENOSPC, "voll")
    monkeypatch.setattr(ga.os, "fsync", voll)
    assert buehne.lauf(["ja"], ["depth-anything-v2-small", "siglip2-base"]) == 3
    assert buehne.dateien() == [] and "Platte ist voll" in buehne.text
    assert len(buehne.quelle.anfragen) == 1                    # das nächste scheiterte ebenso


def test_umleitung_auf_den_verteiler_der_quelle(buehne):
    zweite = Quelle(buehne.protokoll)
    try:
        zweite.inhalte = buehne.quelle.inhalte
        buehne.quelle.antwort = lambda h, p: h.leite(f"http://{zweite.host}{p}?signatur=1") or True
        netz = dataclasses.replace(buehne.netz, verteiler=(zweite.host,))
        assert buehne.lauf(["ja"], ["depth-anything-v2-small"], netz=netz) == 0
        assert len(zweite.anfragen) == 1 and len(buehne.dateien()) == 1
    finally:
        zweite.zu()


def test_umleitung_auf_einen_unbekannten_host_gibt_einen_satz(buehne):
    fremd = Quelle(buehne.protokoll)
    try:
        buehne.quelle.antwort = lambda h, p: h.leite(f"http://{fremd.host}{p}") or True
        assert buehne.lauf(["ja"], ["depth-anything-v2-small"]) == 3
        assert fremd.anfragen == [] and buehne.dateien() == []
        assert "127.0.0.1" in buehne.text and "leitet" in buehne.text and "Nächster Schritt" in buehne.text
    finally:
        fremd.zu()


def test_umleitung_im_kreis_endet(buehne):
    buehne.quelle.antwort = lambda h, p: h.leite(p + "x") or True
    assert buehne.lauf(["ja"], ["depth-anything-v2-small"]) == 3
    assert len(buehne.quelle.anfragen) <= 6


def _abgeschnitten(h, _pfad):
    h.send_response(200)
    h.send_header("Content-Length", str(len(INHALT) + 23))
    h.end_headers()
    h.wfile.write(INHALT[: len(INHALT) // 2])
    h.close_connection = True
    return True


def _zu_gross(h, _pfad):
    h.send_response(200)
    h.end_headers()
    try:
        for _ in range(40):
            h.wfile.write(INHALT)
    except OSError:
        pass
    h.close_connection = True
    return True


def _teilantwort(h, _pfad):
    h.send_response(206)
    h.send_header("Content-Length", "3")
    h.end_headers()
    h.wfile.write(b"abc")
    return True


@pytest.mark.parametrize("antwort", [
    _abgeschnitten, _zu_gross, _teilantwort,
    lambda h, p: h.send_error(404) or True, lambda h, p: h.send_error(503) or True,
    lambda h, p: h.connection.close() or True, lambda h, p: h.leite("http://[::1/x") or True,
], ids=["abgeschnitten", "zu gross", "teilantwort", "404", "503", "aufgelegt", "unlesbare Umleitung"])
def test_eine_kaputte_antwort_hinterlaesst_nichts(buehne, antwort):
    buehne.quelle.antwort = antwort
    assert buehne.lauf(["ja"], ["depth-anything-v2-small"]) == 3
    assert buehne.dateien() == []
    assert "Nächster Schritt" in buehne.text and "Traceback" not in buehne.text
    if antwort is _zu_gross:
        assert "grösser als erwartet" in buehne.text


def test_scheitert_die_zweite_datei_sieht_das_gewicht_nicht_fertig_aus(buehne):
    from aiimaging import backbone
    buehne.quelle.antwort = lambda h, p: (h.send_error(500) or True) if "teil-1" in p else False
    assert buehne.lauf(["ja"], ["z-image-turbo"]) == 3
    assert buehne.dateien() == []
    lage = backbone.vorhandene_dateien("z-image-turbo", buehne.ordner / "z-image-turbo")
    assert lage["vorhanden"] == ()


KIND = """
import dataclasses, sys
from aiimaging import gewichte_abruf as ga
basis, ordner, summe, groesse = sys.argv[1:]
g = dataclasses.replace(next(x for x in ga.GEWICHTE if x.nr == 10),
                        dateien=(ga.Datei("model.safetensors", summe, int(groesse)),))
sys.exit(ga.mit_signalen(lambda: ga.abruf(["depth-anything-v2-small"], modellordner=ordner,
    netz=ga.Netz(basis=basis, schema="http"), gewichte=(g,), frage=lambda t: "ja")))
"""


@pytest.mark.parametrize("zeichen", [signal.SIGINT, signal.SIGTERM, signal.SIGKILL])
def test_abbruch_mitten_in_der_datei(buehne, zeichen):
    """Eine halbe Datei sieht nie wie ein Gewicht aus, auch nicht nach hartem Ende des Prozesses."""
    los, weiter = threading.Event(), threading.Event()

    def halb(h, _pfad):
        h.send_response(200)
        h.send_header("Content-Length", str(len(INHALT)))
        h.end_headers()
        h.wfile.write(INHALT[: len(INHALT) // 2])
        h.wfile.flush()
        los.set()
        weiter.wait(20)
        h.close_connection = True
        return True
    buehne.quelle.antwort = halb
    summe = hashlib.sha256(INHALT).hexdigest()
    p = subprocess.Popen([sys.executable, "-c", KIND, buehne.netz.basis, str(buehne.ordner), summe,
                          str(len(INHALT))], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                         env={**os.environ, "PYTHONPATH": str(WURZEL / "src")})
    try:
        assert los.wait(20)
        ende = time.monotonic() + 10
        while not list(buehne.ordner.rglob("*.teil")) and time.monotonic() < ende:
            time.sleep(0.02)
        assert list(buehne.ordner.rglob("*.teil"))
        assert list(buehne.ordner.rglob("*.safetensors")) == []
        assert not (buehne.ordner / "depth-anything-v2-small").exists()
        p.send_signal(zeichen)
        aus, _ = p.communicate(timeout=15)
    finally:
        weiter.set()
        p.kill()
    assert not (buehne.ordner / "depth-anything-v2-small").exists()
    assert list(buehne.ordner.rglob("*.safetensors")) == []
    if zeichen == signal.SIGKILL:
        assert buehne.dateien() != []                          # der Rest liegt noch in der Werkstatt
        buehne.quelle.antwort = None
        liegt = []                                             # der Rest zählt nicht als belegter Platz

        def frei(_):
            liegt.append(buehne.dateien())
            return 10**12
        assert buehne.lauf(["ja"], ["depth-anything-v2-small"], frei=frei) == 0
        assert liegt[0] != [] and liegt[-1] == []
        assert buehne.dateien() == ["depth-anything-v2-small/model.safetensors"]
    else:
        assert p.returncode == 130 and "abgebrochen" in aus and "Traceback" not in aus
        assert buehne.dateien() == []


def test_zwei_abrufe_gleichzeitig_stoeren_sich_nicht(buehne):
    ergebnis = []

    def waehrend(h, p):
        if not ergebnis:
            ergebnis.append(None)
            zweiter = Buehne.lauf(buehne, ["ja"], ["siglip2-base"])
            ergebnis[0] = zweiter
        return False
    buehne.quelle.antwort = waehrend
    assert buehne.lauf(["ja"], ["depth-anything-v2-small"]) == 0
    assert ergebnis == [2] and "läuft schon" in buehne.text
    assert buehne.dateien() == ["depth-anything-v2-small/model.safetensors"]


def test_werkstatt_als_verweis_fuehrt_nicht_aus_dem_modellordner(buehne, tmp_path):
    draussen = tmp_path / "draussen"
    draussen.mkdir()
    (draussen / "wichtig.txt").write_text("bleibt")
    buehne.ordner.mkdir()
    (buehne.ordner / ga.WERKSTATT).symlink_to(draussen)
    assert buehne.lauf(["ja"], ["depth-anything-v2-small"]) == 2
    assert [p.name for p in draussen.iterdir()] == ["wichtig.txt"] and buehne.quelle.anfragen == []


@pytest.mark.skipif(not hasattr(os, "geteuid") or os.geteuid() == 0, reason="als root greifen Rechte nicht")
def test_modellordner_ohne_schreibrecht(buehne):
    buehne.ordner.mkdir(mode=0o500)
    assert buehne.lauf(["ja"], ["depth-anything-v2-small"]) == 2
    assert "Nächster Schritt" in buehne.text and buehne.quelle.anfragen == []
    # Liegt er hinter einem gesperrten Ordner, gibt es denselben Satz und keinen Traceback.
    buehne.protokoll.clear()
    buehne.ordner.chmod(0o000)
    try:
        assert buehne.lauf(["ja"], ["depth-anything-v2-small"], modellordner=buehne.ordner / "a" / "b") == 2
    finally:
        buehne.ordner.chmod(0o700)
    assert "Nächster Schritt" in buehne.text and buehne.quelle.anfragen == []


def test_modellordner_ist_eine_datei(buehne):
    buehne.ordner.write_text("kein Ordner")
    assert buehne.lauf(["ja"], ["depth-anything-v2-small"]) == 2
    assert "Modellordner lässt sich nicht beschreiben" in buehne.text
    assert "Internet" not in buehne.text and buehne.quelle.anfragen == []


# ------------------------------------------------------------------ Runde 2: Satz 9 und 10, Hinweise

NETZSATZ = "erbindung zur Quelle"
ORDNERSATZ = "Modellordner lässt sich nicht"


@pytest.mark.parametrize("erste_bytes", [b"HTTP/1.1 200 OK\r\nContent-Length: 2\r\n\r\nhi",
                                         b"\x15\x03\x03\x00\x02\x02\x28", b""],
                         ids=["Klartext statt TLS", "TLS-Abbruch der Gegenseite", "aufgelegt"])
def test_satz9_gestoerte_sichere_verbindung_nennt_die_verbindung(buehne, erste_bytes):
    with socket.create_server(("127.0.0.1", 0)) as horcher:
        def antworte():
            c, _ = horcher.accept()
            with c:
                c.settimeout(5)
                c.recv(65536)
                c.sendall(erste_bytes)
        t = threading.Thread(target=antworte, daemon=True)
        t.start()
        netz = ga.Netz(basis=f"https://127.0.0.1:{horcher.getsockname()[1]}",
                       verteiler=(f"127.0.0.1:{horcher.getsockname()[1]}",))
        assert buehne.lauf(["ja"], ["depth-anything-v2-small"], netz=netz) == 3
        t.join(5)
    assert NETZSATZ in buehne.text and ORDNERSATZ not in buehne.text
    assert buehne.dateien() == []


def test_satz9_stoerung_mitten_im_laden_nennt_die_verbindung(buehne, monkeypatch):
    class Antwort:
        status, stuecke = 200, [INHALT[:1000]]

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def read(self, _n):
            if self.stuecke:
                return self.stuecke.pop()
            raise ssl.SSLError(1, "[SSL: DECRYPTION_FAILED_OR_BAD_RECORD_MAC]")
    monkeypatch.setattr(ga, "_oeffner", lambda netz: type("O", (), {"open": lambda *a, **k: Antwort()})())
    assert buehne.lauf(["ja"], ["depth-anything-v2-small"]) == 3
    assert NETZSATZ in buehne.text and ORDNERSATZ not in buehne.text
    assert buehne.dateien() == []


@pytest.mark.parametrize("fehler", [
    ssl.SSLError(1, "TLS"), ssl.SSLEOFError(8, "Ende"), urllib.error.URLError(ssl.SSLError(1, "TLS")),
    urllib.error.URLError(PermissionError(errno.EACCES, "von der Firewall abgewiesen")),
    urllib.error.URLError(PermissionError(errno.EPERM, "von der Firewall abgewiesen")),
    urllib.error.URLError(socket.gaierror(2, "Name am Mac gerade nicht auflösbar")),
], ids=["TLS", "TLS-Ende", "TLS beim Verbinden", "Firewall EACCES", "Firewall EPERM", "Namensauflösung"])
def test_satz9_fehler_des_netzes_gelten_nie_als_fehler_des_ordners(fehler):
    satz = str(ga._satz_zum_fehler(fehler))
    assert NETZSATZ in satz and "Nächster Schritt" in satz and "Modellordner" not in satz


def test_satz9_fehler_des_ordners_nennen_weiter_den_ordner():
    assert ORDNERSATZ in str(ga._satz_zum_fehler(PermissionError(errno.EACCES, "nein")))


def _diffusers_im_linux_paket():
    text = (WURZEL / "packaging" / "linux" / "anforderungen-linux.txt").read_text(encoding="utf-8")
    return re.findall(r"^diffusers==(\S+)", text, re.M)


def test_satz10_der_satz_haengt_an_der_fassung_des_linux_pakets():
    """Rot, sobald das Linux-Paket eine andere Fassung trägt. Dann prüfen, ob sie die Pipeline-Klasse von
    Qwen-Image-2.1 kennt: Wenn ja, ``QWEN_NICHT_RECHENBAR`` leeren; wenn nein, die Fassung nachführen."""
    from aiimaging import backbone
    assert backbone.BACKBONES[QWEN].pipeline_klasse == "QwenImage21Pipeline"
    if ga.QWEN_NICHT_RECHENBAR:
        assert _diffusers_im_linux_paket() == [ga.DIFFUSERS_OHNE_QWEN]
    else:
        assert _diffusers_im_linux_paket() != [ga.DIFFUSERS_OHNE_QWEN]


@pytest.mark.parametrize("wahl", [None, [QWEN]])
def test_satz10_der_satz_steht_vor_dem_eigenen_ja_zu_qwen(buehne, monkeypatch, wahl):
    satz = ga.QWEN_NICHT_RECHENBAR or "Linux-Paket kann noch nicht rechnen"   # leer nach einer neueren Fassung
    monkeypatch.setattr(ga, "QWEN_NICHT_RECHENBAR", satz)
    buehne.lauf(["nein", "nein"], wahl)
    frage = next(i for i, (a, t) in enumerate(buehne.protokoll) if a == "frage" and "Qwen-Image-2.1" in t)
    vorher = [t for _, t in buehne.protokoll[:frage]]
    assert vorher.count(satz) == 1 and "Linux-Paket" in satz and "rechnen" in satz
    assert any(_hinweise()[6] in t for t in vorher)              # G6 bleibt wörtlich


def test_satz10_ohne_qwen_und_mit_neuerer_fassung_kein_satz(buehne, monkeypatch):
    satz = "Linux-Paket kann noch nicht rechnen"
    monkeypatch.setattr(ga, "QWEN_NICHT_RECHENBAR", satz)
    buehne.lauf(["nein"], ["z-image-turbo"])
    assert satz not in buehne.text
    monkeypatch.setattr(ga, "QWEN_NICHT_RECHENBAR", "")
    buehne.lauf(["nein"], [QWEN])
    assert satz not in buehne.text and ("aus", "") not in buehne.protokoll


@pytest.mark.parametrize("antwort", ["ja.", "yes", "nein", ""])
def test_nicht_gewaehltes_qwen_wird_gesagt(buehne, antwort):
    assert buehne.lauf(["10", antwort]) == 0
    assert "Qwen-Image-2.1 wurde nicht gewählt" in buehne.text
    assert buehne.anfragen_fuer(buehne.eintrag(QWEN)) == []


def test_der_rumpf_einer_umleitung_wird_nicht_gelesen(buehne):
    geschrieben, fertig = [0], threading.Event()
    stueck, zahl = b"x" * (1 << 20), 64

    def dick(h, p):
        if p.endswith("?neu"):
            return False
        h.send_response(302)
        h.send_header("Location", p + "?neu")
        h.send_header("Content-Length", str(zahl << 20))
        h.end_headers()
        try:
            for _ in range(zahl):
                h.wfile.write(stueck)
                geschrieben[0] += 1
        except OSError:
            pass
        h.close_connection = True
        fertig.set()
        return True
    buehne.quelle.antwort = dick
    assert buehne.lauf(["ja"], ["depth-anything-v2-small"]) == 0
    assert fertig.wait(10) and geschrieben[0] < zahl // 2


def test_werkstatt_eines_anderen_kontos_wird_nicht_benutzt(buehne, monkeypatch):
    ort = buehne.ordner / ga.WERKSTATT
    ort.mkdir(parents=True)
    (ort / "fremd.txt").write_text("bleibt")
    ich = os.geteuid()
    monkeypatch.setattr(ga.os, "geteuid", lambda: ich + 1)
    assert buehne.lauf(["ja"], ["depth-anything-v2-small"]) == 2
    assert (ort / "fremd.txt").read_text() == "bleibt" and buehne.quelle.anfragen == []
    assert "anderen Konto" in buehne.text and "Nächster Schritt" in buehne.text


def test_werkstatt_gehoert_nur_dem_eigenen_konto_das_gewicht_nicht(buehne, monkeypatch):
    """Auch auf Laufwerken, die jedem Ordner einen festen Besitzer geben: Selbst angelegt gilt als eigen."""
    rechte, ich = [], os.geteuid()
    monkeypatch.setattr(ga.os, "geteuid", lambda: ich + 1)
    buehne.quelle.antwort = lambda h, p: rechte.append((buehne.ordner / ga.WERKSTATT).stat().st_mode & 0o777)
    alt = os.umask(0o022)
    try:
        assert buehne.lauf(["ja"], ["depth-anything-v2-small"]) == 0
    finally:
        os.umask(alt)
    assert rechte == [0o700]
    assert (buehne.ordner / "depth-anything-v2-small").stat().st_mode & 0o777 == 0o755


def test_geschlossene_ausgabe_endet_ohne_traceback(tmp_path):
    """Etwa «… --zeigen | head -1»: Der Leser geht, der Abruf hört still auf."""
    p = subprocess.Popen([sys.executable, "-m", "aiimaging.gewichte_abruf", "--zeigen"],
                         stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                         env={**os.environ, "PYTHONPATH": str(WURZEL / "src"),
                              "AIIMAGING_MODELLE": str(tmp_path / "leer")})
    p.stdout.close()
    fehler = p.stderr.read()
    assert p.wait(30) == 130 and fehler == ""


def test_kein_umweg_ueber_einen_proxy_der_umgebung(buehne, monkeypatch):
    for n in ("http_proxy", "https_proxy", "HTTP_PROXY", "HTTPS_PROXY", "all_proxy"):
        monkeypatch.setenv(n, "http://127.0.0.1:9")
    monkeypatch.setenv("no_proxy", "")
    assert buehne.lauf(["ja"], ["depth-anything-v2-small"]) == 0


def test_pruefsumme_entsteht_beim_laden_ohne_zweiten_durchgang(buehne, monkeypatch):
    """33 GB zweimal zu lesen kostet Minuten: keine geladene Datei wird zum Lesen geöffnet."""
    import builtins
    echt, gelesen = builtins.open, []

    def wach(datei, modus="r", *a, **kw):
        if str(buehne.ordner) in str(datei) and "r" in modus:
            gelesen.append(str(datei))
        return echt(datei, modus, *a, **kw)
    monkeypatch.setattr(builtins, "open", wach)
    monkeypatch.setattr(ga.hashlib, "file_digest", None)
    assert buehne.lauf(["ja"], ["z-image-turbo"]) == 0
    assert gelesen == []


def test_befehl_zeigen_ohne_anfrage_und_ohne_ordner(tmp_path):
    ordner = tmp_path / "leer"
    r = subprocess.run([sys.executable, "-m", "aiimaging.gewichte_abruf", "--zeigen"], text=True,
                       capture_output=True, timeout=60, stdin=subprocess.DEVNULL,
                       env={**os.environ, "PYTHONPATH": str(WURZEL / "src"), "AIIMAGING_MODELLE": str(ordner)})
    assert r.returncode == 0, r.stderr
    assert all(g.hinweis in r.stdout for g in ga.GEWICHTE)
    assert not ordner.exists()


def test_keine_neue_abhaengigkeit():
    projekt = tomllib.loads((WURZEL / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    assert projekt["dependencies"] == []
    fremd = re.findall(r"^\s*(?:import|from) (\w+)", Path(ga.__file__).read_text(encoding="utf-8"), re.M)
    assert set(fremd) <= set(sys.stdlib_module_names) | {"aiimaging", "__future__"}
