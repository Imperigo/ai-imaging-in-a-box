"""Eine LoRA fest in den Transformer von Z-Image einrechnen, nur für den Versuch.

Das Produkt kennt keine LoRA beim Rendern. Damit der Versuch trotzdem den Produktweg misst und
nicht einen zweiten, hängt sich :func:`mit_lora` in ``render._lade_mit_controlnet`` ein: Geladen
wird wie immer, danach kommt auf jedes getroffene Gewicht ``W += staerke * alpha/rang * B @ A``.

Das Training trifft auch die Eingangsschichten ``noise_refiner`` und ``context_refiner``. Die teilt
sich der Transformer mit dem ControlNet (dieselben Objekte, siehe ``render._entflechte_controlnet``).
Darum bekommt der Transformer zuerst eigene Kopien: Sonst veränderte der Stil auch die
Geometriesteuerung, und die Messung sagte nichts mehr über den Stil allein.
"""
from __future__ import annotations

import contextlib
import copy
import re

PAAR = re.compile(r"^(?:.*?\.)?((?:layers|noise_refiner|context_refiner)\.\d+\..+?)\.lora_(A|B|down|up)(?:\.default)?\.weight$")


def lies_paare(zustand: dict) -> dict:
    """``{modul: {"A": …, "B": …}}``. Wirft, wenn ein Paar unvollständig ist oder nichts passt."""
    paare: dict[str, dict] = {}
    for name, wert in zustand.items():
        if not (m := PAAR.match(name)):
            raise ValueError(f"Unbekannter Eintrag in der LoRA: {name}. Nichts wird still übergangen.")
        paare.setdefault(m[1], {})[{"down": "A", "up": "B"}.get(m[2], m[2])] = wert
    halb = sorted(k for k, v in paare.items() if set(v) != {"A", "B"})
    if halb or not paare:
        raise ValueError(f"Keine brauchbare LoRA: {len(paare)} Paare, unvollständig: {halb[:5]}")
    return paare


def rechne_ein(transformer, zustand: dict, staerke: float, *, alpha: float | None = None) -> int:
    """Rechnet ein und gibt die Zahl der geänderten Gewichte zurück. Fehlt ein Ziel, wirft es."""
    paare = lies_paare(zustand)
    for teil in ("noise_refiner", "context_refiner"):
        if any(k.startswith(teil) for k in paare):
            setattr(transformer, teil, copy.deepcopy(getattr(transformer, teil)))
    gewichte = dict(transformer.named_parameters())
    fehlt = sorted(k for k in paare if f"{k}.weight" not in gewichte)
    if fehlt:
        raise ValueError(f"{len(fehlt)} von {len(paare)} Zielen fehlen im Transformer: {fehlt[:5]}")
    for name, p in paare.items():
        w = gewichte[f"{name}.weight"]
        a, b = p["A"].to(w.device).float(), p["B"].to(w.device).float()
        faktor = staerke * ((alpha / a.shape[0]) if alpha else 1.0)
        w.data = (w.data.float() + faktor * (b @ a)).to(w.dtype)
    return len(paare)


@contextlib.contextmanager
def mit_lora(pfad, staerke: float, *, alpha: float | None = None):
    """Innerhalb des Blocks lädt ``render`` Z-Image mit eingerechneter LoRA."""
    from safetensors.torch import load_file

    from aiimaging import render
    zustand, echt, bericht = load_file(str(pfad)), render._lade_mit_controlnet, {}

    def lade(eintrag, wurzel, torch):
        pipeline, weg = echt(eintrag, wurzel, torch)
        bericht["gewichte"] = rechne_ein(pipeline.transformer, zustand, staerke, alpha=alpha)
        return pipeline, f"{weg} + LoRA {staerke} auf {bericht['gewichte']} Gewichten"

    render._lade_mit_controlnet = lade
    try:
        yield bericht
    finally:
        render._lade_mit_controlnet = echt
