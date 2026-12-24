"""A1802: die Rechnung im Bildmodell, an der echten ``ZImageControlNetPipeline`` mit kleinen
Zufallsmodellen auf der CPU und über den echten Adapter (``render._pipeline_adapter``).

Was hier **nicht** geprüft werden kann: wie das Bild aussieht, und der Speicher der Karte.
Ohne torch und diffusers entfällt die Datei (so auf dem Prüfrechner ohne Bildmodell-Pakete).
"""
from __future__ import annotations

import pytest

from aiimaging import backbone, render

try:
    import diffusers  # noqa: F401
    import numpy as np
    import torch
    from PIL import Image
except ImportError as _fehlt:
    # Gesammelt wird immer: Die Testzahl im README steht unter einem exakten Wächter und darf nicht
    # davon abhängen, welche Pakete ein Rechner hat.
    pytestmark = pytest.mark.skip(reason=f"ohne Bildmodell-Pakete: {_fehlt}")
else:
    torch.set_num_threads(1)                # kleine Modelle; neben anderen Läufen sonst Minuten

B, H, N = 96, 64, 10


def _pipeline(steuereingang=4, verfeinerer=None):
    from diffusers import (AutoencoderKL, FlowMatchEulerDiscreteScheduler, ZImageControlNetModel,
                           ZImageControlNetPipeline, ZImageTransformer2DModel)

    class Klein(ZImageControlNetPipeline):
        def encode_prompt(self, prompt=None, device=None, **_):
            g = torch.Generator().manual_seed(len(prompt))
            return [torch.randn(7, 16, generator=g)], []

    torch.manual_seed(1)
    vae = AutoencoderKL(in_channels=3, out_channels=3, latent_channels=4, norm_num_groups=4,
                        block_out_channels=(4, 4, 8, 8), layers_per_block=1,
                        down_block_types=("DownEncoderBlock2D",) * 4,
                        up_block_types=("UpDecoderBlock2D",) * 4,
                        scaling_factor=0.36, shift_factor=0.11)
    masse = dict(dim=32, n_heads=2, n_kv_heads=2, n_refiner_layers=1)
    trafo = ZImageTransformer2DModel(in_channels=4, n_layers=2, cap_feat_dim=16,
                                     axes_dims=[4, 6, 6], axes_lens=[256, 64, 64], **masse)
    netz = ZImageControlNetModel(control_layers_places=[0, 1], control_in_dim=steuereingang,
                                 control_refiner_layers_places=[0] if verfeinerer else None,
                                 add_control_noise_refiner=verfeinerer, **masse)
    # Frisch sind die Ausgänge des ControlNets null; für die Probe müssen sie wirken.
    with torch.no_grad():
        for name, p in list(netz.named_parameters()) + list(trafo.named_parameters()):
            if p.abs().sum() == 0 or "after_proj" in name or "before_proj" in name:
                p.normal_(0, 0.2)
    pipe = Klein(scheduler=FlowMatchEulerDiscreteScheduler(shift=3.0), vae=vae.eval(),
                 text_encoder=None, tokenizer=None, transformer=trafo.eval(), controlnet=netz.eval())
    pipe.set_progress_bar_config(disable=True)
    return pipe


@pytest.fixture(scope="module")
def pipe():
    return _pipeline()


@pytest.fixture
def lauf(pipe, tmp_path):
    y, x = np.mgrid[0:H, 0:B]
    bilder = {"tiefe": (x * 2).astype("uint8"),
              "beauty": np.stack([x * 2, y * 3, 255 - x], -1).astype("uint8"),
              "linien": (((x == 40) | (y == 24)) * 255).astype("uint8"),
              "haus": (((x >= 32) & (x < 64) & (y >= 16) & (y < 48)) * 255).astype("uint8"),
              "alles": np.full((H, B), 255, "uint8")}
    pfad = {}
    for k, v in bilder.items():
        pfad[k] = str(tmp_path / f"{k}.png")
        Image.fromarray(v).save(pfad[k])
    zaehler = [0]

    def rechne(*, bildweg=None, pipeline=pipe, staerke=0.7, **mehr):
        zaehler[0] += 1
        a = render.RenderAuftrag(depth_png=pfad["tiefe"], beauty_png=pfad["beauty"], prompt="house",
                                 schritte=N, seed=3, bildeingang_staerke=staerke,
                                 ausgabe_png=str(tmp_path / f"aus{zaehler[0]}.png"), **mehr)
        letzte = {}
        echt = pipeline.vae.decode

        def decode(z, **kw):
            letzte["latent"] = z.detach().clone()
            return echt(z, **kw)
        pipeline.vae.decode = decode
        try:
            weg = {} if bildweg is None else {"bildweg": render.Bildwegschalter(**bildweg)}
            e = render.rendere(a, modell=render._pipeline_adapter(
                pipeline, backbone.hole("z-image-turbo"), torch), **weg)
        finally:
            del pipeline.vae.decode
        assert e["status"] == "ok", e["error"]
        return e, np.asarray(Image.open(e["bild_png"])), letzte["latent"]
    rechne.pfad = pfad
    return rechne


def test_linien_mit_gewicht_null_sind_bitgleich_und_kosten_keinen_durchgang(lauf, pipe):
    _, heute, z = lauf()
    e, bild, z0 = lauf(bildweg=dict(linien_png=lauf.pfad["linien"], linien_staerke=0.0))
    assert np.array_equal(heute, bild) and torch.equal(z, z0)
    assert e["parameter"]["bildweg"]["linien_durchgaenge"] == 0


def test_tiefe_und_linien_wirken_im_selben_lauf(lauf, pipe):
    rufe = []
    haken = pipe.transformer.register_forward_pre_hook(
        lambda m, a, kw: rufe.append({k: v.clone() for k, v in kw["controlnet_block_samples"].items()}),
        with_kwargs=True)
    try:
        _, _, nur_tiefe = lauf()
        e, _, beide = lauf(bildweg=dict(linien_png=lauf.pfad["linien"], linien_staerke=0.4))
    finally:
        haken.remove()
    assert not torch.equal(nur_tiefe, beide)
    gerechnet = render.bildeingang_schritte(N, 0.7)
    assert e["parameter"]["bildweg"]["linien_durchgaenge"] == gerechnet
    assert len(rufe) == 2 * gerechnet, "der Transformer rechnet je Schritt weiter nur einmal"
    assert "forward" not in pipe.controlnet.__dict__, "die Hülle ist nach dem Lauf weg"


@pytest.mark.parametrize("steuereingang, verfeinerer", [(4, None), (9, "control_layers")])
def test_die_summe_ist_gewichtet_addiert(steuereingang, verfeinerer):
    """Von Hand nachgerechnet: Zusätze = Tiefe·a + Linien·b, auch bei der Bauart 2.x mit mehr
    Eingangskanälen."""
    p = _pipeline(steuereingang, verfeinerer)
    netz = p.controlnet
    g = torch.Generator().manual_seed(0)
    x, t = [torch.randn(4, 1, 8, 8, generator=g)], torch.tensor([0.3])
    text = [torch.randn(7, 16, generator=g)]
    tiefe, linien = (torch.randn(1, steuereingang, 1, 8, 8, generator=g) for _ in range(2))
    with torch.no_grad():
        a = netz(x, t, text, tiefe, conditioning_scale=0.8)
        b = netz(x, t, text, linien, conditioning_scale=0.3)
        zaehler = {"linien_durchgaenge": 0}
        with render._linien_dazu(p, linien, 0.3, zaehler):
            beide = netz(x, t, text, tiefe, conditioning_scale=0.8)
            doppelt = netz(x * 2, t.repeat(2), text * 2, tiefe.repeat(2, 1, 1, 1, 1),
                           conditioning_scale=0.8)
        danach = netz(x, t, text, tiefe, conditioning_scale=0.8)
    assert zaehler["linien_durchgaenge"] == 2
    for k in a:
        assert torch.equal(beide[k], a[k] + b[k]) and torch.equal(danach[k], a[k])
        assert doppelt[k].shape[0] == 2


def test_kein_zweites_laden_der_gewichte(lauf, pipe):
    vorher = {id(p) for p in pipe.controlnet.parameters()}
    lauf(bildweg=dict(linien_png=lauf.pfad["linien"], linien_staerke=0.4))
    assert {id(p) for p in pipe.controlnet.parameters()} == vorher


def test_haus_ueberall_und_null_gehalten_ist_der_heutige_bildeingang(lauf):
    """Die Gegenprobe zur Haltedauer: Ist das ganze Bild Haus und wird nur bis zum Startpunkt
    gehalten, muss dasselbe herauskommen wie heute mit dem eigenen Start."""
    _, _, heute = lauf()
    e, _, z = lauf(bildweg=dict(haus_halten_png=lauf.pfad["alles"], haus_halten=0.0))
    assert torch.allclose(z, heute, atol=1e-4)
    assert e["schritte_gerechnet"] == N
    assert e["parameter"]["bildweg"]["haus_gehalten_bis"] == N - render.bildeingang_schritte(N, 0.7)


def _grund(pipe, pfad):
    from diffusers.pipelines.z_image import pipeline_z_image_controlnet as zmod
    bild = pipe.image_processor.preprocess(Image.open(pfad).convert("RGB"), height=H, width=B)
    with torch.no_grad():
        lat = zmod.retrieve_latents(pipe.vae.encode(bild), sample_mode="argmax")
    return lat          # so liegt es auch vor dem Decoder


def test_ganz_gehalten_bleibt_das_haus_der_grundrender_und_nur_das_haus(lauf, pipe):
    e, _, z = lauf(bildweg=dict(haus_halten_png=lauf.pfad["haus"], haus_halten=1.0))
    grund = _grund(pipe, lauf.pfad["beauty"])
    haus = torch.zeros(1, 1, H // 8, B // 8, dtype=torch.bool)
    haus[..., 2:6, 4:8] = True
    ab = (z - grund).abs().amax(1, keepdim=True)
    assert ab[haus].max() < 1e-4 and ab[~haus].min() > 1e-3
    assert e["parameter"]["bildweg"]["haus_gehalten_bis"] == N
    assert e["parameter"]["bildweg"]["anteil_haus"] == pytest.approx(16 / 96, abs=1e-3)


def test_die_umgebung_beginnt_bei_reinem_rauschen(lauf, pipe):
    """Ausserhalb darf vom Grundrender nichts im Start stecken: Ein anderer Grundrender mit gleichem
    Haus ergibt im ersten Schritt aussen denselben Eingang."""
    eingaenge = []
    haken = pipe.transformer.register_forward_pre_hook(
        lambda m, a, kw: eingaenge.append(a[0][0].clone()), with_kwargs=True)
    try:
        lauf(bildweg=dict(haus_halten_png=lauf.pfad["haus"], haus_halten=0.5))
    finally:
        haken.remove()
    g = torch.Generator().manual_seed(3)
    assert torch.allclose(eingaenge[0][:, 0], torch.randn(1, 4, H // 8, B // 8, generator=g)[0])
    assert len(eingaenge) == N


def test_mehr_halten_laesst_weniger_am_haus_aendern(lauf, pipe):
    grund = _grund(pipe, lauf.pfad["beauty"])
    ab = [float((lauf(bildweg=dict(haus_halten_png=lauf.pfad["haus"], haus_halten=h))[2]
                 - grund)[..., 2:6, 4:8].abs().mean()) for h in (0.0, 0.5, 1.0)]
    assert ab[0] > ab[1] > ab[2]


def test_duenne_stuetze_haelt_ihre_ganze_zelle(lauf, tmp_path):
    a = np.zeros((H, B), "uint8")
    a[10:50, 45] = 255                                   # ein Bildpunkt breit
    Image.fromarray(a).save(tmp_path / "stuetze.png")
    e, _, _ = lauf(bildweg=dict(haus_halten_png=str(tmp_path / "stuetze.png"), haus_halten=1.0))
    assert e["parameter"]["bildweg"]["anteil_haus"] == pytest.approx(6 / 96, abs=1e-3)


def test_linien_ausserhalb_des_hauses_erreichen_das_modell_nicht(lauf, tmp_path):
    """Ausserhalb rechnet das Modell frei aus Text und Tiefe; eine Linie dort ändert nichts."""
    linien = np.asarray(Image.open(lauf.pfad["linien"])).copy()
    innen = linien * (np.asarray(Image.open(lauf.pfad["haus"])) > 0)
    Image.fromarray(innen).save(tmp_path / "innen.png")
    weg = dict(haus_halten_png=lauf.pfad["haus"], haus_halten=0.5, linien_staerke=0.4)
    z = [lauf(bildweg=dict(weg, linien_png=p))[2] for p in (lauf.pfad["linien"], str(tmp_path / "innen.png"))]
    assert torch.equal(*z)


def test_ueber_der_gemessenen_spitze_bricht_der_lauf_mit_satz_ab(lauf, pipe, monkeypatch):
    monkeypatch.setattr(render, "_grafikspeicher_spitze_mib", lambda torch, eintrag: 28117)
    with pytest.raises(AssertionError, match="28117 MiB.*28116 MiB"):
        lauf(bildweg=dict(linien_png=lauf.pfad["linien"], linien_staerke=0.4))
    assert "forward" not in pipe.controlnet.__dict__
    lauf()                                               # ohne Schalter prüft niemand
