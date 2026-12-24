"""Der LoRA-Versuch: Zuordnung der Gewichte, ohne torch prüfbar."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools" / "lora_versuch"))
import lora_einrechnen as le  # noqa: E402


@pytest.mark.parametrize("name", [
    "layers.3.attention.to_q.lora_{}.default.weight",
    "transformer.layers.3.attention.to_q.lora_{}.weight",
])
def test_beide_namensformen_treffen_dasselbe_gewicht(name):
    assert le.lies_paare({name.format("A"): 1, name.format("B"): 2}) == {
        "layers.3.attention.to_q": {"A": 1, "B": 2}}


def test_halbes_paar_und_fremde_eintraege_werden_nicht_still_uebergangen():
    with pytest.raises(ValueError):
        le.lies_paare({"layers.3.attention.to_q.lora_A.weight": 1})
    with pytest.raises(ValueError):
        le.lies_paare({"text_encoder.layer.x.lora_A.weight": 1})


def test_das_controlnet_behaelt_seine_eigenen_gewichte():
    """Der Transformer teilt `noise_refiner` mit dem ControlNet. Der Stil darf nur ihn treffen."""
    torch = pytest.importorskip("torch")
    nn = torch.nn

    class Teil(nn.Module):
        def __init__(self, geteilt):
            super().__init__()
            self.noise_refiner = geteilt
            self.layers = nn.ModuleList([nn.ModuleDict({"w1": nn.Linear(4, 6, bias=False)})])

    geteilt = nn.ModuleList([nn.ModuleDict({"w1": nn.Linear(4, 6, bias=False)})])
    t, c = Teil(geteilt), Teil(geteilt)
    vorher = geteilt[0]["w1"].weight.detach().clone()
    a, b = torch.randn(2, 4), torch.randn(6, 2)
    zustand = {f"{k}.0.w1.lora_{n}.default.weight": w
               for k in ("layers", "noise_refiner") for n, w in (("A", a), ("B", b))}
    haupt = t.layers[0]["w1"].weight.detach().clone()
    assert le.rechne_ein(t, zustand, 0.5, alpha=4) == 2
    assert torch.allclose(t.layers[0]["w1"].weight, haupt + 0.5 * 2 * (b @ a), atol=1e-5)
    assert torch.allclose(t.noise_refiner[0]["w1"].weight, vorher + 0.5 * 2 * (b @ a), atol=1e-5)
    assert torch.equal(c.noise_refiner[0]["w1"].weight, vorher)
