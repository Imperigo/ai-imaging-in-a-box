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


def test_halbes_paar_und_geteilte_schichten_werden_nicht_still_uebergangen():
    with pytest.raises(ValueError):
        le.lies_paare({"layers.3.attention.to_q.lora_A.weight": 1})
    with pytest.raises(ValueError):
        le.lies_paare({"noise_refiner.layers.0.x.lora_A.weight": 1, "noise_refiner.layers.0.x.lora_B.weight": 1})
