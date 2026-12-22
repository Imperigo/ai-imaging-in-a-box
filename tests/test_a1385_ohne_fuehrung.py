"""A1385 «Kleines Modell rechnet»: Ohne gesetzte Führung rechnet jedes angebotene Bildmodell.

Anlass (Bau A1371): Die Visbox übergab ``guidance_scale=None``. ``Flux2KleinPipeline`` vergleicht den Wert
mit einer Zahl und brach ab. Zugleich sagte der Bericht «es greift die Vorgabe von diffusers», und genau die
hebelte das ``None`` aus.

Gefahren wird ``render.rendere`` mit dem Adapter des Produkts. Die Stellvertreter tragen Signatur und Vorgabe
der echten Pipelines, gelesen in diffusers 0.41.0; bei FLUX.2 klein in 0.39.0 gleich. ``GESETZT_IST_NICHT``
unterscheidet «weggelassen» von einem übergebenen ``None``.
"""
from __future__ import annotations

import sys
import types
from pathlib import Path

import pytest

from aiimaging import backbone, render
from aiimaging import gewichte_abruf as ga

FLUX = "flux2-klein-4b"
GESETZT_IST_NICHT = object()


class _Bild:
    width = height = 64
    mode = "RGB"
    size = (64, 64)

    def convert(self, _modus):
        return self

    def save(self, ziel):
        Path(ziel).write_bytes(b"\x89PNG\r\n\x1a\n")


class _Pipeline:
    vorgabe = GESETZT_IST_NICHT

    def __init__(self):
        self.bekommen = "nie gerufen"

    def _rechne(self, wert):
        self.bekommen = wert
        wert = self.vorgabe if wert is GESETZT_IST_NICHT else wert
        self.vergleiche(wert)
        return types.SimpleNamespace(images=[_Bild()])

    def vergleiche(self, wert):
        pass


class Flux(_Pipeline):
    vorgabe = 4.0

    def __call__(self, *, image=None, prompt=None, height=None, width=None, num_inference_steps=50,
                 guidance_scale=GESETZT_IST_NICHT, generator=None, callback_on_step_end=None):
        return self._rechne(guidance_scale)

    def vergleiche(self, wert):
        wert > 1.0                         # check_inputs in pipeline_flux2_klein.py


class ZImage(_Pipeline):
    vorgabe = 5.0

    def __call__(self, *, prompt=None, negative_prompt=None, control_image=None, height=None, width=None,
                 controlnet_conditioning_scale=0.75, num_inference_steps=50, image=None, strength=0.6,
                 guidance_scale=GESETZT_IST_NICHT, generator=None, callback_on_step_end=None):
        return self._rechne(guidance_scale)

    def vergleiche(self, wert):
        wert > 0


class QwenEdit(_Pipeline):
    vorgabe = None

    def __call__(self, *, image=None, prompt=None, negative_prompt=None, true_cfg_scale=4.0, height=None,
                 width=None, num_inference_steps=50, guidance_scale=GESETZT_IST_NICHT, generator=None,
                 callback_on_step_end=None):
        return self._rechne(guidance_scale)


class Qwen21(_Pipeline):
    """Kennt ``guidance_scale`` nicht."""

    def __call__(self, *, image=None, prompt=None, negative_prompt=None, true_cfg_scale=1.0, height=None,
                 width=None, num_inference_steps=40, generator=None, callback_on_step_end=None):
        return self._rechne(GESETZT_IST_NICHT)


PIPELINES = {FLUX: Flux, "z-image-turbo": ZImage, "qwen-image-edit-2511": QwenEdit, "qwen-image-2.1": Qwen21}


@pytest.fixture
def rechne(tmp_path, monkeypatch):
    """``rechne(name, fuehrung=…)`` gibt Ergebnis und Pipeline zurück."""
    pil, bild, ops = (types.ModuleType(n) for n in ("PIL", "PIL.Image", "PIL.ImageOps"))
    bild.open, ops.invert = lambda _pfad: _Bild(), lambda b: b
    pil.Image, pil.ImageOps = bild, ops
    for name, modul in (("PIL", pil), ("PIL.Image", bild), ("PIL.ImageOps", ops)):
        monkeypatch.setitem(sys.modules, name, modul)
    torch = types.SimpleNamespace(
        cuda=types.SimpleNamespace(is_available=lambda: False),
        Generator=lambda device=None: types.SimpleNamespace(manual_seed=lambda seed: seed))
    for datei in ("tiefe.png", "beauty.png"):
        (tmp_path / datei).write_bytes(b"\x89PNG")

    def _rechne(name, **extra):
        pipeline = PIPELINES[name]()
        auftrag = render.RenderAuftrag(
            depth_png=str(tmp_path / "tiefe.png"), beauty_png=str(tmp_path / "beauty.png"), prompt="a house",
            backbone=name, schritte=8, seed=7, ausgabe_png=str(tmp_path / "bild.png"), **extra)
        return render.rendere(auftrag, _lader=lambda n, _wurzel: render._pipeline_adapter(
            pipeline, backbone.hole(n), torch)), pipeline
    return _rechne


def test_geprueft_wird_jedes_angebotene_bildmodell():
    assert set(PIPELINES) == {g.schluessel for g in ga.GEWICHTE
                              if any(d.pfad == "model_index.json" for d in g.dateien)}


def test_satz1_flux2_klein_rechnet_ohne_gesetzte_fuehrung(rechne):
    ergebnis, pipeline = rechne(FLUX)
    assert ergebnis["status"] == render.STATUS_OK, ergebnis["error"]
    assert pipeline.bekommen is GESETZT_IST_NICHT, "die Vorgabe der Pipeline muss greifen"


@pytest.mark.parametrize("name", sorted(PIPELINES))
def test_satz2_kein_bildmodell_bekommt_none(rechne, name):
    ergebnis, pipeline = rechne(name)
    assert ergebnis["status"] == render.STATUS_OK, ergebnis["error"]
    wert = backbone.hole(name).fuehrung
    assert pipeline.bekommen == (GESETZT_IST_NICHT if wert is None else wert)
    assert pipeline.bekommen is not None


def test_satz3_der_record_und_der_bericht_sagen_dass_keine_fuehrung_gesetzt_war(rechne):
    ergebnis, _ = rechne(FLUX)
    assert ergebnis["parameter"]["fuehrung"] is None
    assert any("keine Führung (guidance_scale) bestimmt" in h and "Es greift die Vorgabe von diffusers" in h
               for h in ergebnis["hinweise"])


def test_der_hinweis_nennt_die_vorgabe_bei_flux2_klein_nicht_falsch(rechne):
    """Nachtrag: Die Pipeline übergeht den Wert bei diesem Modell, das Bild stimmt also."""
    hinweis, = [h for h in rechne(FLUX)[0]["hinweise"] if "keine Führung (guidance_scale) bestimmt" in h]
    assert "falsch" not in hinweis
    assert "Am Bild ändert das nichts" in hinweis


def test_bei_anderen_bildmodellen_bleibt_die_warnung(rechne):
    """Nur für FLUX.2 klein ist belegt, dass der Wert nichts ausrichtet."""
    hinweis, = [h for h in rechne("qwen-image-2.1")[0]["hinweise"] if "keine Führung (guidance_scale) bestimmt" in h]
    assert "nachweislich falsch" in hinweis and "Am Bild ändert das nichts" not in hinweis


@pytest.mark.parametrize("name", [FLUX, "z-image-turbo", "qwen-image-edit-2511"])
@pytest.mark.parametrize("wert", [0.0, 1.0, 3.5])
def test_satz3_ein_gesetzter_wert_kommt_unveraendert_an(rechne, name, wert):
    ergebnis, pipeline = rechne(name, fuehrung=wert)
    assert ergebnis["status"] == render.STATUS_OK, ergebnis["error"]
    assert pipeline.bekommen == wert and ergebnis["parameter"]["fuehrung"] == wert
    assert not any("keine Führung (guidance_scale) bestimmt" in h for h in ergebnis["hinweise"])
