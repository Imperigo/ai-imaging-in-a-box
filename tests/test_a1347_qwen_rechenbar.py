"""A1347 «Qwen rechnet im Linux-Paket»: Was der Abruf anbietet, kann die Rechen-Umgebung auch rechnen.

Zwei Anlässe. G-A1201, M2: Das Linux-Paket legte diffusers 0.39.0 fest, und dieser Fassung fehlt
``QwenImage21Pipeline``. Der Nutzer holte 33 GB und las danach «dieses Bildmodell ist hier nicht
rechenbar». G-A1347, M1 und M2: ``pipeline_lage`` fragte nur nach dieser Klasse. Qwen-Image-2.1 galt als
rechenbar und brach beim Laden ab, weil sein Prozessor ``torchvision`` verlangt. Passt ein Bildmodell
nicht ganz auf die Karte, lagert die Visbox aus, und das geht nur mit ``accelerate``.

Kein Netz, kein torch, kein installiertes diffusers, keine Karte: Welche Fassung welche Klassen führt,
steht in ``KLASSEN``, am 22.12.2026 an den echten Rädern vom Paketindex gelesen
(``diffusers/__init__.py``, Prüfsumme in ``RAEDER``). Pakete und Karte werden gestellt.
"""
from __future__ import annotations

import json
import os
import re
import sys
import types
from pathlib import Path

import pytest

from aiimaging import backbone, render
from aiimaging import gewichte_abruf as ga

WURZEL = Path(__file__).resolve().parents[1]
LISTE = WURZEL / "packaging" / "linux" / "anforderungen-linux.txt"
QWEN = "qwen-image-2.1"
EDIT = "qwen-image-edit-2511"
VORGABE = "z-image-turbo"

_BIS_040 = frozenset({
    "ZImagePipeline", "ZImageControlNetModel", "ZImageControlNetPipeline", "ZImageImg2ImgPipeline",
    "QwenImageEditPlusPipeline", "QwenImageControlNetModel", "QwenImageControlNetPipeline",
    "Flux2KleinPipeline"})
#: Fassung von diffusers → welche der von der Visbox gebrauchten Klassen sie führt. Eine neue Fassung
#: in der Anforderungsliste braucht hier eine Zeile, gelesen am Rad.
KLASSEN = {
    "0.39.0": _BIS_040,
    "0.40.0": _BIS_040,
    "0.41.0": _BIS_040 | {"QwenImage21Pipeline", "QwenImage21Transformer2DModel",
                          "AutoencoderKLQwenImage21"},
}
#: Die Prüfsumme des Rades, an dem die Zeile oben gelesen ist, und die kleinste huggingface-hub, die es
#: verlangt (``Requires-Dist`` in METADATA; dazu überall ``<2.0``).
RAEDER = {
    "0.39.0": ("912aca51b5787365110806e984d5555735bf8a461073bb8459029d0bca7870ef", (0, 34, 0)),
    "0.40.0": ("5b5da7c3ddb62152fa4afc577f02e050af688c797375c34fb2d01006da3f3541", (1, 23, 0)),
    "0.41.0": ("ea8918b7dfd92ce793b6db689a551b8cd25d52c6c0fcd3ade0706a5fd2a25990", (1, 32, 0)),
}
#: Wo das Register keine Klasse nennt, steht sie in der ``model_index.json`` der Gewichte. Gebunden an
#: deren Prüfsumme im Abruf: Zeigt der Abruf auf einen neuen Stand, ist die Klasse neu zu lesen.
AUS_MODEL_INDEX = {
    "flux2-klein-4b": ("51a76cb1cf3ed37423a1128c79c22faee8e6fbe7f5aaeb737f0a258930dbaac0",
                       "Flux2KleinPipeline"),
}
#: Bildmodelle erkennt man im Abruf an der ``model_index.json``; heute genau diese vier.
BILDMODELLE = {"z-image-turbo", "qwen-image-edit-2511", "flux2-klein-4b", QWEN}


def _eintraege() -> dict[str, tuple[str, list[str]]]:
    """``{paket: (fassung, prüfsummen)}`` aus der Anforderungsliste."""
    text = re.sub(r"^#.*\n", "", LISTE.read_text(encoding="utf-8"), flags=re.M).replace("\\\n", " ")
    aus: dict[str, tuple[str, list[str]]] = {}
    for zeile in filter(None, map(str.strip, text.splitlines())):
        treffer = re.match(r"([A-Za-z0-9._-]+)==(\S+)\s+(.*)$", zeile)
        assert treffer, f"unlesbare Zeile der Anforderungsliste: {zeile[:80]}"
        name, fassung, rest = treffer.groups()
        assert name not in aus, f"{name} steht doppelt in der Anforderungsliste"
        aus[name] = (fassung, re.findall(r"--hash=sha256:([0-9a-f]{64})(?=\s|$)", rest))
    return aus


def _diffusers() -> str:
    fassung = _eintraege()["diffusers"][0]
    assert fassung in KLASSEN, (
        f"diffusers {fassung} steht nicht in der Tabelle KLASSEN. Am Rad vom Paketindex nachlesen, "
        f"welche Klassen die Fassung führt, und die Zeile ergänzen.")
    return fassung


def _angeboten() -> dict[str, ga.Gewicht]:
    return {g.schluessel: g for g in ga.GEWICHTE if any(d.pfad == "model_index.json" for d in g.dateien)}


def _gebrauchte_klassen(name: str, leer: Path) -> tuple[str, ...]:
    klassen, _ = render._pipeline_klassen(backbone.BACKBONES[name], leer)
    if klassen:
        return klassen
    pruefsumme, klasse = AUS_MODEL_INDEX[name]
    index = next(d for d in _angeboten()[name].dateien if d.pfad == "model_index.json")
    assert index.sha256 == pruefsumme, f"{name}: neue model_index.json, Klasse neu lesen"
    return (klasse,)


def test_der_abruf_bietet_genau_diese_bildmodelle_an():
    """Kommt ein Bildmodell dazu, muss es hier geprüft werden, statt still zu fehlen."""
    assert set(_angeboten()) == BILDMODELLE
    assert BILDMODELLE <= set(backbone.BACKBONES)


@pytest.mark.parametrize("name", sorted(BILDMODELLE))
def test_satz1_die_festgelegte_fassung_kennt_jedes_angebotene_bildmodell(name, tmp_path):
    fassung = _diffusers()
    fehlend = [k for k in _gebrauchte_klassen(name, tmp_path) if k not in KLASSEN[fassung]]
    assert not fehlend, (
        f"Der Abruf bietet {name} an, aber diffusers {fassung} aus dem Linux-Paket kennt {fehlend} nicht.")


def test_satz2_pipeline_lage_sagt_rechenbar_fuer_qwen(tmp_path):
    """Dieselbe Frage, die die Visbox vor dem Lauf stellt, gegen die Namen der festgelegten Fassung."""
    fassung = _diffusers()
    modul = types.SimpleNamespace(__version__=fassung, **{k: object for k in KLASSEN[fassung]})
    lage = render.pipeline_lage(QWEN, diffusers_modul=modul, modell_wurzel=tmp_path)
    assert lage["rechenbar"] is True, lage["satz"]
    assert lage["klassen"] == ("QwenImage21Pipeline",) and lage["fassung"] == fassung


def test_die_pruefsumme_gehoert_zum_gelesenen_rad():
    """Fassung und Prüfsumme gehören zusammen: eine alte Summe unter neuer Nummer fiele erst beim Nutzer auf."""
    eintraege = _eintraege()
    assert RAEDER[_diffusers()][0] in eintraege["diffusers"][1]
    ohne = [name for name, (_, summen) in eintraege.items() if not summen]
    assert not ohne, f"ohne Prüfsumme: {ohne}"


def test_huggingface_hub_genuegt_der_festgelegten_diffusers():
    mindestens = RAEDER[_diffusers()][1]
    hub = tuple(int(t) for t in _eintraege()["huggingface-hub"][0].split("."))
    assert mindestens <= hub < (2,), (mindestens, hub)


# ------------------------------------------------------------- die drei neuen Pakete in der Liste
#: Paket → Fassung und Prüfsummen der Räder für Linux x86_64 (3.11 und 3.12), am Rad gerechnet.
DREI_PAKETE = {
    "torchvision": ("0.28.0", {"7e80f543b22503d9415e126db5f0ff3917036925e38560ee6b9ae38c571a4002",
                               "028a3d481b37d785605620d7cdad897064c5a55bae2aa1f2658766333e291940"}),
    "accelerate": ("1.15.0", {"97eacca0b73e45cb867dbf8c5d5d4dc32219544300e0c8992c7334dc2ef33cec"}),
    "psutil": ("7.2.2", {"076a2d2f923fd4821644f5ba89f059523da90dc9014e85f8e45a5774ca5bc6f9"}),
}
#: ``torchvision`` verlangt genau eine Fassung von torch (``Requires-Dist`` in METADATA).
TORCH_ZU_TORCHVISION = {"0.28.0": "2.13.0"}


@pytest.mark.parametrize("paket", sorted(DREI_PAKETE))
def test_die_liste_traegt_die_pakete_fuer_prozessor_und_auslagern(paket):
    fassung, raeder = DREI_PAKETE[paket]
    assert paket in _eintraege(), f"{paket} fehlt in der Anforderungsliste"
    ist, summen = _eintraege()[paket]
    assert ist == fassung and raeder <= set(summen)


def test_torchvision_passt_zu_torch():
    eintraege = _eintraege()
    assert eintraege["torch"][0] == TORCH_ZU_TORCHVISION[eintraege["torchvision"][0]]


@pytest.mark.parametrize("name", sorted(BILDMODELLE))
@pytest.mark.parametrize("karte_gib", [24, 32])
def test_mit_der_liste_ist_jedes_angebotene_bildmodell_rechenbar(monkeypatch, tmp_path, name, karte_gib):
    """Der ganze Weg: die Dateien aus dem Abruf, die Pakete aus der Liste, eine übliche Karte."""
    for datei in _angeboten()[name].dateien:
        ziel = tmp_path / datei.pfad
        ziel.parent.mkdir(parents=True, exist_ok=True)
        ziel.write_text("{}", encoding="utf-8")
    klassen = _gebrauchte_klassen(name, tmp_path / "leer")
    (tmp_path / "model_index.json").write_text(json.dumps({"_class_name": klassen[0]}), encoding="utf-8")
    fassung, liste = _diffusers(), _eintraege()
    modul = types.SimpleNamespace(__version__=fassung, **{k: object for k in KLASSEN[fassung]})
    monkeypatch.setattr(render, "_paket_da", lambda paket: paket in liste)
    monkeypatch.setattr(render, "_karte_gesamt_mib", lambda: karte_gib * 1024)
    lage = render.pipeline_lage(name, diffusers_modul=modul, modell_wurzel=tmp_path)
    assert lage["rechenbar"] is True, lage["satz"]


# --------------------------------------------------------------- Prozessor und accelerate (Runde 2)
def _gewichte(ordner, *, prozessor=None, video_datei=False):
    """Nur die kleinen Dateien, die ``pipeline_lage`` liest."""
    index = {"_class_name": "Irgendeine"}
    if prozessor:
        index["processor"] = ["transformers", prozessor]
    (ordner / "processor").mkdir(parents=True)
    (ordner / "model_index.json").write_text(json.dumps(index), encoding="utf-8")
    if video_datei:
        (ordner / "processor" / "video_preprocessor_config.json").write_text("{}", encoding="utf-8")
    return ordner


def _diffusers_modul():
    return types.SimpleNamespace(__version__="0.41.0", **{k: object for k in (
        "ZImageControlNetModel", "ZImageControlNetPipeline", "QwenImageEditPlusPipeline",
        "QwenImage21Pipeline")})


@pytest.fixture
def stelle(monkeypatch, tmp_path):
    """``stelle(pakete, karte_gib)`` stellt Pakete und Karte und gibt die Frage zurück."""
    def _stelle(*pakete, karte_gib=None):
        monkeypatch.setattr(render, "_paket_da", lambda name: name in pakete)
        monkeypatch.setattr(render, "_karte_gesamt_mib",
                            lambda: None if karte_gib is None else int(karte_gib * 1024))
        return lambda name, ordner=tmp_path: render.pipeline_lage(
            name, diffusers_modul=_diffusers_modul(), modell_wurzel=ordner)
    return _stelle


@pytest.mark.parametrize("name,prozessor,video_datei", [
    (QWEN, "Qwen3VLProcessor", False), (QWEN, None, True), (EDIT, "Qwen2VLProcessor", True)])
def test_ohne_torchvision_ist_ein_bildmodell_mit_video_prozessor_nicht_rechenbar(
        stelle, tmp_path, name, prozessor, video_datei):
    ordner = _gewichte(tmp_path / "g", prozessor=prozessor, video_datei=video_datei)
    lage = stelle("accelerate", karte_gib=80)(name, ordner)
    assert lage["rechenbar"] is False and lage["fehlend"] == ("torchvision",)
    assert lage["satz"] == (f"{name} lädt nur mit dem Paket torchvision, und das fehlt hier. Nächster Schritt: unter "
                            f"Linux «./install-linux.sh» aus dem entpackten Paket erneut starten. "
                            f"Dieses Bildmodell ist hier nicht rechenbar.")
    assert stelle("accelerate", "torchvision", karte_gib=80)(name, ordner)["rechenbar"] is True


def test_das_vorgabe_bildmodell_braucht_kein_torchvision(stelle, tmp_path):
    ordner = _gewichte(tmp_path / "g")
    assert stelle("accelerate", karte_gib=32)(VORGABE, ordner)["rechenbar"] is True


@pytest.mark.parametrize("name,karte_gib,rechenbar", [
    (QWEN, 24, False), (QWEN, 31.8, False), (QWEN, 33.9, False), (QWEN, 34.1, True), (QWEN, 48, True),
    (VORGABE, 24, False), (VORGABE, 31.8, True), (EDIT, 48, False)])
def test_ohne_accelerate_zaehlt_ob_das_bildmodell_ganz_auf_die_karte_passt(
        stelle, name, karte_gib, rechenbar):
    lage = stelle("torchvision", karte_gib=karte_gib)(name)
    assert lage["rechenbar"] is rechenbar, lage["satz"]
    if not rechenbar:
        assert lage["fehlend"] == ("accelerate",)
        assert f"die Karte hat {karte_gib:.1f} GiB." in lage["satz"]
    assert stelle("torchvision", "accelerate", karte_gib=karte_gib)(name)["rechenbar"] is True


def test_ohne_accelerate_sagt_der_satz_was_fehlt_und_was_zu_tun_ist(stelle):
    assert stelle("torchvision", karte_gib=24)(VORGABE)["satz"] == (
        "z-image-turbo braucht 27.6 GiB Grafikspeicher, die Karte hat 24.0 GiB. Einen Teil in den "
        "Arbeitsspeicher auslagern kann die Visbox nur mit dem Paket accelerate, und das fehlt hier. Nächster "
        "Schritt: unter Linux «./install-linux.sh» aus dem entpackten Paket erneut starten. "
        "Dieses Bildmodell ist hier nicht rechenbar.")


def test_mit_24_gib_frei_lagert_das_vorgabe_bildmodell_aus(tmp_path):
    """Darum gehört accelerate ins Paket: Bei 24 GiB frei nimmt die Visbox den Weg, den diffusers nur damit geht."""
    gerufen = []

    class Pipeline:
        def to(self, geraet):
            gerufen.append(geraet)

        def enable_model_cpu_offload(self):
            gerufen.append("auslagern")

        def enable_sequential_cpu_offload(self):
            gerufen.append("auslagern")

    eintrag = backbone.BACKBONES[VORGABE]
    for frei_gib, erwartet in ((24, "auslagern"), (28, "cuda")):
        gerufen.clear()
        torch = types.SimpleNamespace(cuda=types.SimpleNamespace(
            is_available=lambda: True, mem_get_info=lambda: (frei_gib * 2**30, 32 * 2**30)))
        render._lege_auf_geraet(Pipeline(), tmp_path, torch, erwartet=render._erwarteter_bedarf(eintrag),
                                erwartet_gemessen=render._bedarf_ist_gemessen(eintrag))
        assert gerufen == [erwartet], frei_gib


def test_ohne_karte_haelt_ein_fehlendes_accelerate_nichts_an(stelle):
    """Keine Karte: Die CPU rechnet ohne Auslagern. Unbekannte Karte: ungeprüft ist nicht «nein»."""
    assert stelle("torchvision")(QWEN)["rechenbar"] is True


def test_fehlt_beides_nennt_der_satz_beides(stelle, tmp_path):
    ordner = _gewichte(tmp_path / "g", prozessor="Qwen3VLProcessor")
    lage = stelle(karte_gib=24)(QWEN, ordner)
    assert lage["fehlend"] == ("torchvision", "accelerate")
    assert "torchvision" in lage["satz"] and "accelerate" in lage["satz"]


def test_die_fehlende_klasse_kommt_zuerst(stelle, monkeypatch, tmp_path):
    stelle(karte_gib=8)
    lage = render.pipeline_lage(QWEN, diffusers_modul=types.SimpleNamespace(__version__="0.39.0"),
                                modell_wurzel=tmp_path)
    assert lage["rechenbar"] is False and lage["fehlend"] == ("QwenImage21Pipeline",)


def test_nachsehen_laedt_das_paket_nicht(tmp_path, monkeypatch):
    (tmp_path / "a1347_paket.py").write_text("raise RuntimeError('geladen')", encoding="utf-8")
    monkeypatch.syspath_prepend(str(tmp_path))
    assert render._paket_da("a1347_paket") is True and "a1347_paket" not in sys.modules
    assert render._paket_da("a1347_gibt_es_nicht") is False
    monkeypatch.setitem(sys.modules, "a1347_paket", None)       # so sperrt Python einen Import
    assert render._paket_da("a1347_paket") is False


@pytest.mark.skipif(os.name == "nt", reason="Stellvertreter ist ein Shell-Skript")
@pytest.mark.parametrize("skript,erwartet", [
    ("echo 32607; echo 8192", 32607), ("echo '[N/A]'", None), ("exit 9", None), ("echo 24576; exit 1", None)])
def test_die_karte_wird_ueber_nvidia_smi_gelesen(tmp_path, monkeypatch, skript, erwartet):
    werkzeug = tmp_path / "nvidia-smi"
    werkzeug.write_text(f"#!/bin/sh\n{skript}\n", encoding="utf-8")
    werkzeug.chmod(0o755)
    monkeypatch.setenv("PATH", str(tmp_path))
    assert render._karte_gesamt_mib() == erwartet


def test_der_ladeweg_weist_ab_bevor_die_gewichte_gelesen_werden(tmp_path, monkeypatch):
    """Der echte Weg: ``lade_modell`` endet mit dem Satz, nicht mit dem Fehler aus transformers."""
    ordner = _gewichte(tmp_path / "g", prozessor="Qwen3VLProcessor")
    for teil in ("transformer", "vae", "text_encoder"):
        (ordner / teil).mkdir()
    gelesen = []
    modul = types.ModuleType("diffusers")
    modul.__version__ = "0.41.0"
    modul.QwenImage21Pipeline = object
    modul.DiffusionPipeline = types.SimpleNamespace(from_pretrained=lambda *a, **k: gelesen.append(a))
    monkeypatch.setitem(sys.modules, "diffusers", modul)
    monkeypatch.setitem(sys.modules, "torch", types.ModuleType("torch"))
    monkeypatch.setattr(render, "_paket_da", lambda name: name != "torchvision")
    with pytest.raises(render.RenderError, match="lädt nur mit dem Paket torchvision"):
        render.lade_modell(QWEN, ordner)
    assert gelesen == []
