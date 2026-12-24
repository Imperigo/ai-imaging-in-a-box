"""Werkbank für A1806: beide Wege des Produkts mit den Probebildern aus A1805. Selbst ohne Proben.

Ersetzt sind nur Blender (die Pässe liegen als Datei da), das Bildmodell (das Bild liegt als Datei da) und der
Tiefenschätzer. Der lobt jedes Bild mit 0,954, wie er am 24.12.2026 das falsche Schrägdach lobte.
"""
from __future__ import annotations

import json
import shutil
import struct
from pathlib import Path

from aiimaging import abholer, arbeitsgang, bruecke, kette, projekt, seams, tiefenschaetzer
from aiimaging.kette import ART_GEOMETRIE, ART_MULTIPASS, ART_QA, ART_RENDER
from test_a1805_echte_bilder import PROBEN, _bericht
from test_kettenlauf_26august import BBOX_BAUWERK, BBOX_SZENE, _auftragsordner, _kamerablock

HEIL, DACH, FENSTER = "voll-20261024", "schraegdach-20261224", "vorschau-20261024"


def tiefenlob(*_a, schwelle=0.65, **_k) -> dict:
    return {"status": "ok", "score": 0.954, "schwelle": schwelle, "bestanden": True, "gemessen": True,
            "geom_iou": 0.95, "spearman": -0.96, "begruendung": "Score 0.954 über der Schwelle."}


def paesse(haus="flachdach", **anders) -> dict:
    return {**_bericht(haus), "bbox": BBOX_SZENE, "bbox_bauwerk": BBOX_BAUWERK, "status": "ok",
            "sonne": {"weg": "vorgabe", "konvention": "von_sueden"}, **anders}


def bestellung(tmp_path, bilder, *, vis=None, bericht=None, haus="flachdach", qa=tiefenlob, **kw):
    """Ein Auftrag durch den Abholer, je Bild eine Kamera. ``(ordner, antwort)``."""
    ordner = _auftragsordner(tmp_path)
    szene = json.loads((ordner / bruecke.DATEI_SZENE).read_text(encoding="utf-8"))
    szene["vis"] = {"skip": False, **(vis or {})}
    (ordner / bruecke.DATEI_SZENE).write_text(json.dumps(szene), encoding="utf-8")
    offen, karte = list(bilder), iter(range(1, 99))

    def multipass(glb, aus, **k):
        Path(aus).mkdir(parents=True, exist_ok=True)
        return dict(bericht or paesse(haus), kamera=_kamerablock(k.get("kamera")))

    def rendere(a, **_k):
        Path(a.ausgabe_png).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(PROBEN / f"{offen.pop(0)}.png", a.ausgabe_png)
        return {"status": "ok", "bild_png": a.ausgabe_png, "hinweise": (),
                "geraeteweg": {"geraet": "cuda", "ladeweg": None, "gemeldet": True, "grund": ""}}

    verarbeite = abholer.verarbeiter(
        out_wurzel=tmp_path / "aus", nullprobe=False, seeds=(0,), vogelschau_auto=False,
        auto_richtungen=abholer.AUTO_RICHTUNGEN[:len(bilder)],
        _multipass=multipass, _rendere=rendere, _qa=qa, _soll=lambda *a, **k: ([[float(next(karte))]], 1, 1), **kw)
    return ordner, abholer.hole_einen(ordner, fremde_freigabe_gilt=True, verarbeite=verarbeite)


def mappe(tmp_path, monkeypatch, bild, *, bericht=None, haus="flachdach", qa=tiefenlob):
    """Ein Bild durch die Mappe: Kette, Eintrag, Datei. Gibt den Ordner der Mappe."""
    monkeypatch.setattr(tiefenschaetzer, "qa_gegen_soll", qa)
    monkeypatch.setattr("aiimaging.bildlesen.tiefen_aus_report", lambda *_a, **_k: ([1.0], 1, 1))
    js = json.dumps({"asset": {"version": "2.0", "generator": "Probe"}}).encode()
    js += b" " * (-len(js) % 4)
    glb = tmp_path / "haus.glb"
    glb.write_bytes(struct.pack("<4sII", b"glTF", 2, 20 + len(js)) + struct.pack("<II", len(js), 0x4E4F534A) + js)

    def geometrie(*, knoten, eingaben, out_dir):
        ziel = Path(out_dir) / "modell.glb"
        shutil.copyfile(glb, ziel)
        return {"glb_path": str(ziel), "up_axis": "Y", "bbox": [[0, 0, 0], [8, 5, 3]]}

    def render(*, knoten, eingaben, out_dir):
        shutil.copyfile(PROBEN / f"{bild}.png", Path(out_dir) / "bild.png")
        return {"status": "ok", "bild_png": str(Path(out_dir) / "bild.png")}

    wurzel = tmp_path / "mappe"
    arbeitsgang.lege_an(wurzel, glb, name="Probehaus", einstellungen={"prompt": "Probe", "up_axis": "Y"})
    arbeitsgang.rechne(wurzel, cache=None, ausfuehrer={
        ART_GEOMETRIE: geometrie, ART_RENDER: render, ART_QA: kette.qa_ausfuehrer(),
        ART_MULTIPASS: lambda **_k: dict(bericht or paesse(haus))})
    return wurzel


def eintraege(wurzel) -> list:
    return projekt.oeffne(wurzel)["projekt"]["bilder"]
