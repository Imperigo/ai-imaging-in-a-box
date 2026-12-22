"""A1371 «Bildmodell lädt ohne Netz»: Sind die Gewichte da, fragt die Visbox beim Laden niemanden mehr.

Anlass (G-A1347, B1): ``from_single_file`` holte für das ControlNet des Vorgabe-Bildmodells eine
``config.json`` von einer fremden Ablage, ohne feste Fassung und ohne Lizenzangabe. Ohne Netz und ohne
gespeicherte Kopie scheiterte das Laden.

Gefahren wird ``render.lade_modell`` mit Stellvertretern für torch und diffusers, das Netz ist gesperrt.
``from_single_file`` fragt darin ohne ``config`` im Netz, wie das Original, auch mit ``local_files_only``:
``huggingface_hub`` holt beim Bauen der Kopfzeilen eine Liste, bevor diese Sperre gilt (G-A1371, M1).
``from_pretrained`` ist strenger als das Original: Es fragt, sobald ``local_files_only`` fehlt, damit die
Sperre bei jedem Bildmodell steht. Sind die echten Pakete da (Heim-PC), laufen die letzten zwei Proben mit ihnen.
"""
from __future__ import annotations

import json
import socket
import struct
import sys
import types
from pathlib import Path

import pytest

from aiimaging import render

#: Die Werte der ``config.json``, die bisher aus dem Netz kam, gelesen am 22.12.2026.
BISHER = {
    "1.0": {"add_control_noise_refiner": None, "all_f_patch_size": [1], "all_patch_size": [2],
            "control_in_dim": 16, "control_layers_places": [0, 5, 10, 15, 20, 25],
            "control_refiner_layers_places": None, "dim": 3840, "n_heads": 30, "n_kv_heads": 30,
            "n_refiner_layers": 2, "norm_eps": 1e-05, "qk_norm": True},
    "2.0": {"add_control_noise_refiner": "control_layers", "all_f_patch_size": [1], "all_patch_size": [2],
            "control_in_dim": 33, "control_layers_places": list(range(0, 29, 2)),
            "control_refiner_layers_places": [0, 1], "dim": 3840, "n_heads": 30, "n_kv_heads": 30,
            "n_refiner_layers": 2, "norm_eps": 1e-05, "qk_norm": True},
}
BISHER["2.1"] = {**BISHER["2.0"], "add_control_noise_refiner": "control_noise_refiner"}


class NetzGesperrt(OSError):
    pass


@pytest.fixture(autouse=True)
def versuche(monkeypatch):
    """Jede Verbindung nach aussen endet hier und wird gezählt."""
    gezaehlt = []

    def _zu(*a, **k):
        gezaehlt.append(a)
        raise NetzGesperrt("Die Probe sperrt das Netz.")
    monkeypatch.setattr(socket.socket, "connect", _zu)
    monkeypatch.setattr(socket, "getaddrinfo", _zu)
    monkeypatch.setattr(socket, "create_connection", _zu)
    return gezaehlt


def _controlnet_datei(pfad: Path, fassung: str, *, bloecke=None, before_proj=None) -> Path:
    """Kopf einer Gewichtsdatei mit den Massen der echten; Inhalt nur, wo er gelesen wird."""
    werte = BISHER[fassung]
    teile = {"control_all_x_embedder.2-1.weight": [3840, werte["control_in_dim"] * 4]}
    for i in range(bloecke if bloecke is not None else len(werte["control_layers_places"])):
        teile[f"control_layers.{i}.attention.norm_q.weight"] = [128]
        teile[f"control_layers.{i}.attention.to_k.weight"] = [3840, 3840]
    for i in range(2):
        teile[f"control_noise_refiner.{i}.attention.norm_q.weight"] = [128]
    kopf = {n: {"dtype": "BF16", "shape": f, "data_offsets": [0, 0]} for n, f in teile.items()}
    kopf["__metadata__"] = {"format": "pt"}
    if before_proj is not None:
        kopf["control_noise_refiner.0.before_proj.weight"] = {
            "dtype": "BF16", "shape": [3840, 3840], "data_offsets": [4, 4 + len(before_proj)]}
    roh = json.dumps(kopf).encode()
    pfad.parent.mkdir(parents=True, exist_ok=True)
    pfad.write_bytes(struct.pack("<Q", len(roh)) + roh + b"\xff" * 4 + (before_proj or b""))
    return pfad


@pytest.fixture
def ersatz(monkeypatch):
    """diffusers und torch, soweit das Laden sie braucht. Gibt zurück, was geladen wurde."""
    geladen = {}
    diffusers = types.ModuleType("diffusers")
    diffusers.__version__ = "0.41.0"

    class ZImageControlNetModel:
        @classmethod
        def from_single_file(cls, pfad, *, config=None, local_files_only=None, torch_dtype=None):
            geladen["from_single_file"] = True
            if config is None:
                try:
                    socket.create_connection(("huggingface.co", 443))
                except OSError:
                    pass                    # das Original verschluckt den Fehler dieser Anfrage
                raise OSError("config.json ist nicht gespeichert")
            assert local_files_only
            geladen["bauplan"] = json.loads((Path(config) / "config.json").read_text(encoding="utf-8"))
            geladen["ordner"] = Path(config)
            return cls()

    class _Pipeline:
        @classmethod
        def from_pretrained(cls, wurzel, *, local_files_only=None, **k):
            if not local_files_only:
                socket.create_connection(("huggingface.co", 443))
            geladen["pipeline"] = cls.__name__
            return cls()

        def to(self, geraet):
            geladen["geraet"] = geraet

    diffusers.ZImageControlNetModel = ZImageControlNetModel
    for name in ("ZImageControlNetPipeline", "DiffusionPipeline", "QwenImage21Pipeline",
                 "QwenImageEditPlusPipeline", "Flux2KleinPipeline"):
        setattr(diffusers, name, type(name, (_Pipeline,), {}))
    torch = types.ModuleType("torch")
    torch.bfloat16 = "bf16"
    torch.cuda = types.SimpleNamespace(is_available=lambda: False)
    monkeypatch.setitem(sys.modules, "diffusers", diffusers)
    monkeypatch.setitem(sys.modules, "torch", torch)
    return geladen


def _wurzel(tmp_path, name):
    for teil in ("transformer", "vae", "text_encoder", "tokenizer", "processor", "scheduler"):
        (tmp_path / name / teil).mkdir(parents=True)
    (tmp_path / name / "model_index.json").write_text(
        json.dumps({"_class_name": "Flux2KleinPipeline"}), encoding="utf-8")
    return tmp_path / name


def test_satz1_das_vorgabe_bildmodell_laedt_samt_controlnet_ohne_netz(tmp_path, ersatz, versuche):
    _controlnet_datei(tmp_path / "z-image-controlnet-union" / "cn.safetensors", "1.0")
    assert callable(render.lade_modell("z-image-turbo", _wurzel(tmp_path, "z-image-turbo")))
    assert versuche == []
    assert ersatz["pipeline"] == "ZImageControlNetPipeline"
    assert {k: v for k, v in ersatz["bauplan"].items() if k != "_class_name"} == BISHER["1.0"]
    assert not ersatz["ordner"].exists(), "der Ordner mit dem Bauplan bleibt liegen"


@pytest.mark.parametrize("name", ["qwen-image-2.1", "qwen-image-edit-2511", "flux2-klein-4b"])
def test_satz2_auch_die_uebrigen_bildmodelle_fragen_nicht_im_netz(tmp_path, ersatz, versuche, name):
    assert callable(render.lade_modell(name, _wurzel(tmp_path, name)))
    assert versuche == [] and ersatz["pipeline"] == "DiffusionPipeline"


@pytest.mark.parametrize("fassung,before_proj", [
    ("1.0", None), ("2.0", None), ("2.0", b"\0" * 64), ("2.1", b"\0" * 63 + b"\1")],
    ids=["1.0", "2.0-ohne", "2.0-leer", "2.1"])
def test_satz3_der_bauplan_hat_dieselben_werte_wie_bisher(tmp_path, fassung, before_proj):
    datei = _controlnet_datei(tmp_path / "cn.safetensors", fassung, before_proj=before_proj)
    bauplan = render._z_image_controlnet_bauplan(datei)
    assert bauplan.pop("_class_name") == "ZImageControlNetModel"
    assert bauplan == BISHER[fassung]


@pytest.mark.parametrize("inhalt", [b"", b"kurz", b"\xff" * 64, struct.pack("<Q", 2) + b"{}",
                                    struct.pack("<Q", 2) + b"[]"],
                         ids=["leer", "kurz", "riesig", "ohne-teile", "liste"])
def test_eine_unlesbare_datei_gibt_keinen_erfundenen_bauplan(tmp_path, inhalt):
    (tmp_path / "cn.safetensors").write_bytes(inhalt)
    assert render._z_image_controlnet_bauplan(tmp_path / "cn.safetensors") is None


def test_ein_unbekannter_aufbau_endet_mit_einem_satz_und_ohne_netz(tmp_path, ersatz, versuche):
    """Etwa die kleinen «lite»-Fassungen: andere Zahl von Blöcken, die Schichten wären geraten."""
    _controlnet_datei(tmp_path / "z-image-controlnet-union" / "cn.safetensors", "1.0", bloecke=3)
    with pytest.raises(render.RenderError, match="kennt den Aufbau von cn.safetensors nicht") as fehler:
        render.lade_modell("z-image-turbo", _wurzel(tmp_path, "z-image-turbo"))
    assert versuche == []
    assert ersatz == {}, "diffusers darf hier gar nicht gerufen werden"
    assert "Nächster Schritt: die Datei aus dem Ordner z-image-controlnet-union nehmen" in str(fehler.value)


@pytest.fixture
def echt(tmp_path, monkeypatch):
    """Die echten Pakete ohne alles, was huggingface_hub von früher gespeichert hat."""
    torch = pytest.importorskip("torch")
    diffusers = pytest.importorskip("diffusers")
    from huggingface_hub import constants
    from huggingface_hub.utils import _detect_agent
    monkeypatch.setattr(constants, "HF_HUB_CACHE", str(tmp_path / "leer"))
    monkeypatch.setattr(constants, "HF_HUB_OFFLINE", False)
    monkeypatch.setattr(constants, "AGENT_HARNESSES_PATH", str(tmp_path / "liste.json"), raising=False)
    monkeypatch.setattr(_detect_agent, "_registry", None, raising=False)
    return torch, diffusers


def _echtes_controlnet(diffusers, datei: Path, schichten):
    """Ein winziges ControlNet als gültige Gewichtsdatei."""
    from safetensors.torch import save_file
    vorlage = diffusers.ZImageControlNetModel(control_layers_places=schichten, control_in_dim=16, dim=64,
                                              n_heads=2, n_kv_heads=2)
    save_file({k: w.contiguous().clone() for k, w in vorlage.state_dict().items()}, datei)
    return vorlage


def test_mit_den_echten_paketen_fragt_ein_unbekannter_aufbau_niemanden(tmp_path, echt, versuche):
    from aiimaging import backbone
    torch, diffusers = echt
    _echtes_controlnet(diffusers, tmp_path / "cn.safetensors", [0, 10, 20])
    with pytest.raises(render.RenderError, match="kennt den Aufbau von cn.safetensors nicht"):
        render._lade_controlnet_ohne_netz(diffusers.ZImageControlNetModel, backbone.BACKBONES["z-image-turbo"],
                                          tmp_path / "cn.safetensors", torch)
    assert versuche == []


def test_mit_dem_echten_diffusers_laedt_das_controlnet_ohne_netz(tmp_path, echt, versuche):
    from aiimaging import backbone
    torch, diffusers = echt
    datei = tmp_path / "cn.safetensors"
    vorlage = _echtes_controlnet(diffusers, datei, [0, 5, 10, 15, 20, 25])
    modell = render._lade_controlnet_ohne_netz(
        diffusers.ZImageControlNetModel, backbone.BACKBONES["z-image-turbo"], datei, torch)
    assert versuche == []
    for name in BISHER["1.0"]:
        ist, soll = modell.config[name], vorlage.config[name]
        assert (list(ist) if isinstance(ist, (list, tuple)) else ist) == (
            list(soll) if isinstance(soll, (list, tuple)) else soll), name
    assert all(torch.equal(w, vorlage.state_dict()[k].to(torch.bfloat16)) for k, w in modell.state_dict().items())
