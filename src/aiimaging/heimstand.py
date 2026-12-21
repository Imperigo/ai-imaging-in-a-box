"""Der **Stand des Heim-PC** für die Startzeilen der Mac-App (Plan v0.1.7, Blatt 13).

Drei Fragen, je mit einem Satz: Ist Blender da? Wie viel Grafikspeicher ist frei? Steht
der Assistent? Der Server reicht das Ergebnis unter ``GET /api/heim`` durch; die Form ist
ein **fester Vertrag** mit der Mac-App::

    {"blender":     {"da": bool, "satz": str},
     "grafikkarte": {"frei_gb": number | null, "satz": str},
     "assistent":   {"stand": "bereit"|"laedt"|"fehlt"|"aus", "modell": str | null,
                     "satz": str},
     "himmelsbilder": {"da": int, "von": 8, "fehlend": [str], "satz": str},
     "satz": str}

``himmelsbilder`` seit dem 20.10.2026 (Knoten «Stimmung», Entscheid 110): wie viele der acht
Vorgabe-Himmelsbilder in ``AIIMAGING_HIMMEL_ORDNER`` liegen — die Zeile «Himmelsbilder n/8»
im Einrichten. Zusätzlich, der bisherige Vertrag bleibt Feld für Feld.

**Ohne Pfade, ohne Rechner- und Gerätenamen** (Regel 3): Die Antwort geht über das Netz
bis auf einen Mac; wo Blender liegt und wie die Grafikkarte heisst, braucht dort niemand.

**Blender wird nur nachgesehen, nie geladen** (Regel 2): ob das Programm, das die Kette
aufrufen würde (``seams.finde_blender``), als ausführbare Datei daliegt. Kein ``import
bpy``, kein Start von Blender — der kostete Sekunden, und die Startzeile soll sofort
antworten.

Ohne Oberfläche aufrufbar (Regel 4): ``from aiimaging import heimstand;
heimstand.heimstand()``.
"""
from __future__ import annotations

import importlib.util
import shutil
import subprocess
import sys
from pathlib import Path

from aiimaging import assistent, seams, stimmung

__all__ = ["blender", "grafikkarte", "heimstand", "ifc_umgebung", "torch_umgebung",
           "FRIST_NVIDIA_SMI_S"]

#: Wie lange ``nvidia-smi`` antworten darf — **gesetzt**: Es antwortet gewöhnlich in
#: Bruchteilen einer Sekunde; hängt der Treiber, soll die Startzeile nicht mithängen.
FRIST_NVIDIA_SMI_S = 5.0


def blender() -> dict:
    """``{"da", "satz"}`` — liegt das Blender-Programm da, das die Kette aufriefe?"""
    try:
        eingestellt = seams.finde_blender()
    except seams.SeamError:
        return {"da": False,
                "satz": "Blender nicht gefunden — am Heim-PC AIIMAGING_BLENDER setzen oder "
                        "blender in den Suchpfad legen."}
    # UEBER DEN SUCHPFAD, WIE DIE KETTE (Durchsicht 01.10.2026). Steht in AIIMAGING_BLENDER
    # nur «blender», ruft die Kette es ueber den Suchpfad auf und findet es; als Pfad
    # gelesen hiess es hier «Datei fehlt». `shutil.which` loest einen Namen ueber den
    # Suchpfad auf und prueft einen Pfad direkt — beides mit «ausfuehrbar».
    gefunden = shutil.which(eingestellt)
    if gefunden is not None and Path(gefunden).is_file():
        return {"da": True, "satz": "Blender ist da."}
    # DER PFAD BLEIBT DRAUSSEN, auch hier: Er nennt den Benutzer des Heim-PC.
    return {"da": False,
            "satz": "Blender ist eingestellt, aber die Datei fehlt oder ist nicht "
                    "ausführbar."}


def grafikkarte() -> dict:
    """``{"frei_gb", "satz"}`` — freier Grafikspeicher laut ``nvidia-smi``, oder ``None``.

    ``None`` heisst **nicht gemessen**, nicht null. Gerechnet in GB zu 1024 MiB, auf eine
    Stelle — so, wie die Messungen am Heim-PC ihn nennen. Bei mehreren Karten zählt die
    erste (die, auf der gerechnet wird), und der Satz sagt es.
    """
    programm = shutil.which("nvidia-smi")
    if programm is None:
        return {"frei_gb": None,
                "satz": "nvidia-smi nicht gefunden — freier Grafikspeicher nicht gemessen."}
    try:
        lauf = subprocess.run(
            [programm, "--query-gpu=memory.free", "--format=csv,noheader,nounits"],
            capture_output=True, text=True, timeout=FRIST_NVIDIA_SMI_S, check=False)
    except (OSError, subprocess.SubprocessError):
        return {"frei_gb": None,
                "satz": "nvidia-smi antwortete nicht — freier Grafikspeicher nicht gemessen."}
    zeilen = [z.strip() for z in (lauf.stdout or "").splitlines() if z.strip()]
    try:
        mib = float(zeilen[0])
    except (IndexError, ValueError):
        return {"frei_gb": None,
                "satz": "nvidia-smi gab keine lesbare Zahl — freier Grafikspeicher nicht "
                        "gemessen."}
    if lauf.returncode != 0 or mib < 0:
        return {"frei_gb": None,
                "satz": "nvidia-smi meldete einen Fehler — freier Grafikspeicher nicht "
                        "gemessen."}
    frei = round(mib / 1024, 1)
    zusatz = f" (erste von {len(zeilen)} Karten)" if len(zeilen) > 1 else ""
    return {"frei_gb": frei, "satz": f"{frei:.1f} GB Grafikspeicher frei{zusatz}."}


def ifc_umgebung() -> dict:
    """``{"da", "satz"}`` — liegt das Python der IFC-Umgebung (``.venv-ifc``) da? (A1203)

    Nur nachgesehen: ob ``seams.finde_ifc_python`` eine ausführbare Datei findet. Das
    Programm wird nicht gestartet, ``ifcopenshell`` nicht geladen (LGPL, hinter der
    Prozessgrenze, Regel 1). **Ohne Pfad im Satz** (Regel 3), auch dann nicht, wenn
    ``AIIMAGING_IFC_PYTHON`` auf eine Datei zeigt, die es nicht gibt.
    """
    try:
        eingestellt = seams.finde_ifc_python()
    except seams.SeamError:
        return {"da": False,
                "satz": "Die IFC-Umgebung (.venv-ifc) ist nicht angelegt — ohne sie bleibt "
                        "der Import von IFC-Modellen aus."}
    gefunden = shutil.which(eingestellt)
    if gefunden is not None and Path(gefunden).is_file():
        return {"da": True, "satz": "Die IFC-Umgebung ist da."}
    return {"da": False,
            "satz": "Die IFC-Umgebung ist eingestellt, aber ihr Python fehlt oder ist nicht "
                    "ausführbar."}


def torch_umgebung() -> dict:
    """``{"da", "satz"}`` — kennt die Rechen-Umgebung dieses Prozesses ``torch``? (A1203)

    **Nachgesehen, nicht geladen**: ``importlib.util.find_spec`` fragt den Suchpfad, ohne
    das Paket auszuführen (``import torch`` kostet Sekunden und holt den GPU-Stack in den
    Kern, der ihn bewusst erst beim Rechnen lädt, ``render.py``). Ist ``torch`` schon
    geladen, gilt das als «da».
    """
    geladen = sys.modules.get("torch")
    if geladen is not None:
        return {"da": True, "satz": "torch ist da."}
    # ``sys.modules["torch"] = None`` sperrt den Import («import torch» wirft ImportError):
    # das ist «fehlt», nicht «da». Ein leerer Ordner «torch» im Suchpfad ist ein Namensraum-
    # Paket ohne Herkunftsdatei und kein torch.
    spec = None
    if "torch" not in sys.modules:
        try:
            spec = importlib.util.find_spec("torch")
        except (ImportError, ValueError):
            spec = None
    if spec is not None and spec.origin not in (None, "namespace"):
        return {"da": True, "satz": "torch ist da."}
    return {"da": False,
            "satz": "torch ist in dieser Rechen-Umgebung nicht installiert — ohne torch "
                    "entstehen keine Bilder."}


_ASSISTENT_WORT = {
    assistent.STAND_BEREIT: "Assistent bereit",
    assistent.STAND_LAEDT: "Assistent wartet auf das Bild",
    assistent.STAND_FEHLT: "Assistent fehlt",
    assistent.STAND_AUS: "Assistent aus",
}


def heimstand(*, sprachmodell=None, bild_rechnet: bool = False,
              bildmodell_geladen: bool = False) -> dict:
    """Die Antwort von ``GET /api/heim`` — siehe Modulkopf für die Form.

    Args:
        sprachmodell: wie bei :func:`aiimaging.assistent.stand` (Vorgabe: Ollama aus der
            Umgebung).
        bild_rechnet: Rechnet gerade ein Bild? Dann steht der Assistent auf ``laedt``.
        bildmodell_geladen: Liegt das Bildmodell nach einem Lauf noch auf der Karte? Dann
            ebenso — mit eigenem Satz (:data:`aiimaging.assistent.SATZ_BILDMODELL_GELADEN`).
            Wissen kann das nur der Prozess, der gerechnet hat; der Server fragt es bei
            :func:`aiimaging.render.grafikspeicher_des_prozesses`.
    """
    b = blender()
    g = grafikkarte()
    a = assistent.stand(sprachmodell=sprachmodell, bild_rechnet=bild_rechnet,
                        bildmodell_geladen=bildmodell_geladen)
    wort = _ASSISTENT_WORT[a["stand"]]
    if a["stand"] == assistent.STAND_LAEDT and not bild_rechnet:
        wort = "Assistent wartet, bis das Bildmodell die Grafikkarte freigibt"
    teile = ["Blender da" if b["da"] else "Blender fehlt",
             f"{g['frei_gb']:.1f} GB Grafikspeicher frei" if g["frei_gb"] is not None
             else "Grafikspeicher nicht gemessen",
             wort]
    h = stimmung.himmelsbilder_stand()
    teile.append(f"Himmelsbilder {h['da']}/{h['von']}")
    return {"blender": b, "grafikkarte": g, "assistent": a, "himmelsbilder": h,
            "satz": "Heim-PC antwortet: " + ", ".join(teile) + "."}
