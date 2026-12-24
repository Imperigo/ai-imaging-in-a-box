"""Die Grundlage eines Hauses: Blender-Pässe, Massstab und der Bildauftrag des Produkts.

Gerechnet wird sie vom **Produktweg selbst** (``abholer.verarbeiter``): Kamera, Pässe, Masken,
Prompt-Zusätze und Bildauftrag sind darum die von heute und nicht nachgebaut. Nur zwei Nähte
sind anders besetzt: Statt des Bildmodells steht ein Fänger, der den ``RenderAuftrag`` aufhebt,
und statt der Prüfung einer, der Soll-Karte und Masken aufhebt und dann aufhört.

Alle Wege eines Hauses teilen sich diese eine Grundlage. Sie wird einmal gerechnet und abgelegt;
ihre Prüfsummen stehen später an jedem Bild.
"""
from __future__ import annotations

import array
import dataclasses
import hashlib
import json
import math
import os
import shutil
from pathlib import Path

from aiimaging import abholer, kosmo_szene, render, seams

try:                                                       # A1802, sobald eingespielt
    from aiimaging import umrisshalt
except ImportError:                                        # pragma: no cover
    umrisshalt = None
try:                                                       # A1805, sobald eingespielt
    from aiimaging import bauteilsuche
except ImportError:                                        # pragma: no cover
    bauteilsuche = None

SCHEMA = "visbox.vergleich.grundlage/v1"
DATEI = "grundlage.json"

#: Die Bestellung, für jedes Haus gleich. Die Schalter stehen ausgeschrieben, damit eine spätere
#: Änderung der Produktvorgabe den Vergleich nicht still verschiebt.
BREITE, HOEHE = 1024, 640
SAMPLES = 128
STEUERSTAERKE = 0.8
SCHALTER_HEUTE = {"material_vorne": True, "umriss_halten": "im_lauf", "himmel_sichtbar": True,
                  "bildeingang": 0.7, "variante": True}
STIMMUNG = "mittag"


class GrundlageError(RuntimeError):
    """Die Grundlage kam nicht zustande."""


class _Fertig(Exception):
    """Der Fänger hat alles; der Produktweg darf aufhören."""


def datei_sha(pfad) -> str:
    h = hashlib.sha256()
    with open(pfad, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def schreibe_json(ziel, inhalt) -> None:
    """Ganz oder gar nicht: neben das Ziel schreiben, auf die Platte bringen, umbenennen."""
    ziel = Path(ziel)
    neben = ziel.with_name(ziel.name + ".neu")
    with open(neben, "w", encoding="utf-8") as f:
        json.dump(inhalt, f, ensure_ascii=False, indent=1, sort_keys=True, default=str)
        f.flush()
        os.fsync(f.fileno())
    os.replace(neben, ziel)


def linien_da() -> bool:
    """Ob diese Fassung die Schalter der Wege D und E kennt (A1802)."""
    return hasattr(render, "Bildwegschalter") and hasattr(umrisshalt, "starte_mit_linien")


def bauteile_da() -> bool:
    """Ob diese Fassung den Bauteilpass bestellen kann (A1805)."""
    return hasattr(bauteilsuche, "starte_mit_bauteilen")


def bestellung(glb_name: str, kamera: dict, prompt: str, *, stimmung: str | None = STIMMUNG,
               samples: int = SAMPLES) -> dict:
    """Die Bestellung eines Hauses. Ohne ``stimmung`` (Rechner ohne Himmelsbilder) entfällt der
    sichtbare Himmel; das steht dann in der abgelegten Bestellung."""
    schalter = {k: v for k, v in SCHALTER_HEUTE.items() if stimmung or k != "himmel_sichtbar"}
    return {
        "schema": "kosmovis.render-scene/v1",
        "geometry": {"path": glb_name, "format": "glb", "up_axis": "Y"},
        "cameras": [{"name": "vergleich", **kamera, "up_axis": "Y"}],
        "render": {"resolution": [BREITE, HOEHE], "samples": samples, "faithful": STEUERSTAERKE,
                   **({"environment": {"preset": stimmung}} if stimmung else {})},
        "style": {"prompt": prompt},
        "vis": {"backbone": "z-image-turbo", **schalter},
    }


def _relativ(wert, wurzel: str):
    """Pfade unter der Wurzel relativ schreiben: kein Rechnerpfad in den Belegen, und der
    Ordner bleibt nach einem Umzug lesbar."""
    if isinstance(wert, dict):
        return {str(k): _relativ(v, wurzel) for k, v in wert.items()}
    if isinstance(wert, (list, tuple)):
        return [_relativ(v, wurzel) for v in wert]
    if isinstance(wert, Path):
        wert = str(wert)
    if isinstance(wert, str):
        return wert.replace(wurzel + os.sep, "@/")
    if isinstance(wert, float) and not math.isfinite(wert):
        return None
    return wert


def absolut(wert, wurzel: str):
    if isinstance(wert, dict):
        return {k: absolut(v, wurzel) for k, v in wert.items()}
    if isinstance(wert, list):
        return [absolut(v, wurzel) for v in wert]
    if isinstance(wert, str):
        return wert.replace("@/", wurzel + os.sep)
    return wert


def rechne(ordner, glb, kamera: dict, prompt: str, *, stimmung: str | None = STIMMUNG,
           samples: int = SAMPLES, _multipass=None) -> dict:
    """Die Grundlage eines Hauses rechnen und unter ``ordner`` ablegen.

    ``ordner`` muss neu sein. ``grundlage.json`` entsteht zuletzt: Fehlt sie, gilt der Ordner als
    abgebrochen und wird nie weiterverwendet.
    """
    ordner = Path(ordner).resolve()
    ordner.mkdir(parents=True)
    auftragsordner = ordner / "auftrag"
    auftragsordner.mkdir()
    modell = auftragsordner / "haus.glb"
    shutil.copyfile(glb, modell)
    fremd = bestellung(modell.name, kamera, prompt, stimmung=stimmung, samples=samples)
    schreibe_json(auftragsordner / "bestellung.json", fremd)
    szene = kosmo_szene.lies_szene(fremd, streng=False)
    if szene.get("maengel"):
        raise GrundlageError("Bestellung mit Mängeln: " + "; ".join(szene["maengel"]))

    gefangen: dict = {}
    mit_linien = _multipass is None and linien_da()
    mit_bauteilen = _multipass is None and bauteile_da()

    def multipass(glb_pfad, aus, **einstellungen):
        if mit_bauteilen:
            einstellungen["_starte"] = bauteilsuche.starte_mit_bauteilen(einstellungen.get("_starte"))
        if mit_linien:
            einstellungen["_starte"] = umrisshalt.starte_mit_linien(einstellungen.get("_starte"))
        bericht = (_multipass or seams.glb_zu_multipass)(glb_pfad, aus, **einstellungen)
        gefangen["bericht"] = bericht
        gefangen["einstellungen"] = {k: v for k, v in einstellungen.items() if k != "_starte"}
        return bericht

    def bildschritt(auftrag, modell=None):
        gefangen["auftrag"] = auftrag
        shutil.copyfile(auftrag.beauty_png, auftrag.ausgabe_png)
        return {"status": "ok", "bild_png": auftrag.ausgabe_png, "seed": auftrag.seed,
                "modus_gerechnet": render.MODUS_BILD_UND_TIEFE, "parameter": {}, "hinweise": ()}

    def pruefung(png, soll, **argumente):
        gefangen["pruefung"] = dict(argumente, soll=soll)
        raise _Fertig

    verarbeite = abholer.verarbeiter(
        out_wurzel=str(ordner / "paesse"), seeds=(0,), nullprobe=False, up_axis="Y",
        _multipass=multipass, _rendere=bildschritt, _qa=pruefung,
        _melde=lambda *a, **k: None, _abgebrochen=lambda *a, **k: False)
    try:
        ergebnis = verarbeite({
            "job_id": "vergleich", "verzeichnis": str(auftragsordner), "szene": szene,
            "modell": str(modell), "hochachse": "Y", "ausgabe": None})
    except _Fertig:
        ergebnis = None
    if "auftrag" not in gefangen or "pruefung" not in gefangen:
        gruende = [str(u.get("grund")) for u in ((ergebnis or {}).get("kameras") or [])
                   if isinstance(u, dict)]
        raise GrundlageError("Der Produktweg kam nicht bis zum Bildschritt. "
                             + (" ".join(gruende) or "Kein Grund gemeldet."))
    return _ablegen(ordner, gefangen, szene, fremd, mit_linien)


def _ablegen(ordner: Path, gefangen: dict, szene: dict, fremd: dict, mit_linien: bool) -> dict:
    pruefung = gefangen["pruefung"]
    masse = ordner / "masse"
    masse.mkdir()
    with open(masse / "soll.f32", "wb") as f:
        array.array("f", pruefung["soll"]).tofile(f)
    karten = {}
    for name in ("maske", "ausblenden", "trennhilfe"):
        if pruefung.get(name) is not None:
            (masse / f"{name}.u8").write_bytes(bytes(bool(v) for v in pruefung[name]))
            karten[name] = f"@/masse/{name}.u8"

    auftrag = dataclasses.asdict(gefangen["auftrag"])
    auftrag.update(seed=None, ausgabe_png=None, modell_wurzel=None)
    schalter = {"linien": None, "haus_halten": None, "grund": None}
    if mit_linien:
        schalter = _steuerbilder_a1802(ordner, gefangen, pruefung)
    wurzel = str(ordner)
    inhalt = _relativ({
        "schema": SCHEMA, "breite": pruefung["breite"], "hoehe": pruefung["hoehe"],
        "schwelle": pruefung["schwelle"], "auftrag": auftrag, "bericht": gefangen["bericht"],
        "kamera": fremd["cameras"][0], "bestellung": fremd,
        "schalter": szene.get("messschalter"), "karten": karten, "a1802": schalter,
    }, wurzel)
    dateien = sorted(p for p in ordner.rglob("*") if p.is_file())
    inhalt["dateien"] = {p.relative_to(ordner).as_posix(): datei_sha(p) for p in dateien}
    schreibe_json(ordner / DATEI, inhalt)
    return lies(ordner)


def _steuerbilder_a1802(ordner: Path, gefangen: dict, pruefung: dict) -> dict:
    """Linienbild am Haus und Haltemaske, nach ``anhang/20261224-A1802/schalter.md``."""
    from aiimaging import maske as maske_modul
    aus = {"linien": None, "haus_halten": None, "grund": None}
    bericht, breite, hoehe = gefangen["bericht"], pruefung["breite"], pruefung["hoehe"]
    ziel = ordner / "a1802"
    ziel.mkdir()
    try:
        befund = maske_modul.maske_aus_bericht(bericht)
        umrisshalt.schreibe_linien_am_haus(
            str(ziel / "linien_am_haus.png"), bericht["linien"]["png"], befund["maske"], breite, hoehe)
        aus["linien"] = str(ziel / "linien_am_haus.png")
        umrisshalt.schreibe_haus_halten_png(str(ziel / "haus_halten.png"), befund, breite, hoehe, bericht=bericht)
        aus["haus_halten"] = str(ziel / "haus_halten.png")
    except Exception as fehler:                            # noqa: BLE001 — Grund steht am Weg
        aus["grund"] = f"{type(fehler).__name__}: {fehler}"
    return aus


def lies(ordner) -> dict:
    """Eine abgelegte Grundlage, Pfade wieder absolut. Prüft jede Prüfsumme."""
    ordner = Path(ordner).resolve()
    roh = json.loads((ordner / DATEI).read_text(encoding="utf-8"))
    for name, summe in roh["dateien"].items():
        if not (ordner / name).is_file() or datei_sha(ordner / name) != summe:
            raise GrundlageError(f"Grundlage verändert oder unvollständig: {name}")
    return dict(absolut(roh, str(ordner)), ordner=str(ordner), dateien=roh["dateien"])


def messkarten(grund: dict) -> dict:
    """Soll-Karte und Masken im Speicher, in der Form von ``qa_gegen_soll``."""
    soll = array.array("f")
    datei = Path(grund["ordner"]) / "masse" / "soll.f32"
    with open(datei, "rb") as f:
        soll.fromfile(f, datei.stat().st_size // 4)
    aus = {"soll": soll.tolist()}
    for name, pfad in grund["karten"].items():
        aus[name] = [bool(b) for b in Path(pfad).read_bytes()]
    return aus
