#!/usr/bin/env python3
"""Die Vergleichstafel (A1803): fünf Wege, drei Häuser, drei Seeds, ein Befehl.

    puls.py gpu-lauf -- python3 werkzeuge/vergleich/lauf.py rechne --ziel <ordner>

Derselbe Befehl setzt einen unterbrochenen Lauf fort, Bild für Bild. Ausgänge: 0 fertig, 3 fertig
mit gescheiterten Bildern, 10 unterbrochen (nochmals starten), 2 nicht gestartet.
Weiteres in ``LIESMICH.md``.
"""
from __future__ import annotations

import argparse
import ast
import contextlib
import datetime
import hashlib
import json
import os
import platform
import re
import signal
import sys
import time
from pathlib import Path

HIER = Path(__file__).resolve().parent
WURZEL = HIER.parents[1]
for _p in (str(WURZEL / "src"), str(HIER)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import grundlage                                           # noqa: E402
import haeuser                                             # noqa: E402
import messen                                              # noqa: E402
import tafel                                               # noqa: E402
import wege                                                # noqa: E402
from aiimaging import render, tiefenschaetzer              # noqa: E402

SCHEMA = "visbox.vergleich/v1"
SEEDS = (0, 1, 2)
VERSUCHE = 2
FERTIG, NICHT_GESTARTET, MIT_FEHLERN, UNTERBROCHEN = 0, 2, 3, 10


class LaufError(RuntimeError):
    """Der Lauf startet nicht."""


class Unterbrochen(Exception):
    """Der Owner braucht die Karte; das laufende Bild ist fertig."""


class Halt:
    """SIGINT und SIGTERM setzen nur einen Merker: Das laufende Bild wird fertig und abgelegt."""

    def __init__(self):
        self.gesetzt = False

    def __call__(self, *_):
        self.gesetzt = True
        print("Halt verlangt: Das laufende Bild wird noch fertig.", flush=True)

    def pruefe(self):
        if self.gesetzt:
            raise Unterbrochen


def _jetzt() -> str:
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _sha_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _sha_dateien(pfade) -> str:
    h = hashlib.sha256()
    for p in sorted(map(Path, pfade), key=lambda p: p.name):
        h.update(p.name.encode() + b"\0" + p.read_bytes() + b"\0")
    return h.hexdigest()


def bildquellen() -> str:
    """Prüfsumme über alles, was ein Bild ändern kann: das Produkt und die Bildteile hier.

    Ohne die Bauteilsuche: Sie sieht nur fertige Bilder an. Ändert sie sich, bleiben die Bilder gültig.
    """
    produkt = [p for p in (WURZEL / "src" / "aiimaging").rglob("*.py") if p.name not in messen.NUR_PRUEFUNG]
    h = hashlib.sha256()
    for p in sorted([*produkt, HIER / "grundlage.py", HIER / "haeuser.py", HIER / "wege.py", HIER / "ersatz.py"]):
        h.update(p.relative_to(WURZEL).as_posix().encode() + b"\0" + p.read_bytes() + b"\0")
    return h.hexdigest()


def pruefe_karte(warten_s: float = 5.0) -> None:
    """Nur unter ``puls.py gpu-lauf``: Die Sperre muss die eigene Prozessgruppe nennen."""
    sperre = Path(os.environ.get("KOSMO_GPU_SPERRE") or Path.home() / "kosmo-probe" / "gpu-sperre") / "wer.txt"
    ende = time.monotonic() + warten_s                     # gpu-lauf trägt die Gruppe erst nach dem Start ein
    while True:
        with contextlib.suppress(OSError, UnicodeDecodeError):
            text = sperre.read_text(encoding="utf-8")
            treffer = re.search(r"\bgruppe=(\d+)", text)
            if "gpu-lauf" in text and treffer and int(treffer.group(1)) == os.getpgrp():
                return
        if time.monotonic() >= ende:
            raise LaufError("Die Karte ist nicht für diesen Lauf gesperrt. Starten mit: "
                            "puls.py gpu-lauf -- python3 werkzeuge/vergleich/lauf.py rechne --ziel <ordner>")
        time.sleep(0.2)


@contextlib.contextmanager
def _allein(ordner: Path):
    """Zwei Läufe im selben Ordner schliessen sich aus."""
    import fcntl
    with open(ordner / "lauf.sperre", "a", encoding="utf-8") as f:
        try:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            raise LaufError("In diesem Ordner rechnet schon ein Lauf.") from None
        yield


# ------------------------------------------------------------------ Plan und Ordner

def baue_plan(a) -> tuple[dict, dict]:
    """``(plan, glb-Bytes je Haus)``. Der Fingerabdruck entscheidet, ob ein Lauf derselbe ist."""
    dateien, plan_haeuser = {}, {}
    eigene = dict(z.split("=", 1) for z in a.haus_glb)
    if unbekannt := set(eigene) - set(a.haeuser):
        raise LaufError(f"--haus-glb nennt unbekannte Häuser: {', '.join(sorted(unbekannt))}")
    for name in a.haeuser:
        h = haeuser.HAEUSER[name]
        fremd = name in eigene
        original = Path(eigene[name]).read_bytes() if fremd else h["bau"]()
        daten, weg = haeuser.ohne_baeume(original)
        dateien[name] = daten
        plan_haeuser[name] = {
            "titel": h["titel"], "glb_sha256": haeuser.sha256(daten),
            "original_sha256": haeuser.sha256(original), "ohne_knoten": weg,
            "herkunft": ("vorhandene Datei am Gerät" if fremd else h["herkunft"]) + (
                ", ohne die Stellvertreterbäume" if weg else ""),
            "kamera": h.get("kamera_geraet", h["kamera"]) if fremd else h["kamera"],
            "prompt": haeuser.prompt_aus_glb(original, h["form"])}
    plan = {"schema": SCHEMA, "modell": a.modell, "haeuser": plan_haeuser, "seeds": a.seeds,
            "stimmung": a.stimmung, "samples": a.samples, "wege_gewaehlt": a.wege,
            "breite": grundlage.BREITE, "hoehe": grundlage.HOEHE, "vergleich": wege.beschreibung(),
            "haus_halten": a.haus_halten, "a1802_da": grundlage.linien_da(), "bildquellen_sha256": bildquellen(),
            "regel_sha256": grundlage.datei_sha(HIER / "REGEL.md")}
    plan["fingerabdruck"] = _sha_text(json.dumps(plan, sort_keys=True, ensure_ascii=False))
    return plan, dateien


def finde_oder_lege_an(ziel: Path, plan: dict, dateien: dict, neu: bool) -> Path:
    """Den unfertigen oder fertigen Lauf mit demselben Fingerabdruck, sonst ein neuer Ordner."""
    ziel.mkdir(parents=True, exist_ok=True)
    if not neu:
        for p in sorted(ziel.glob("*-vergleich*/plan.json"), reverse=True):
            with contextlib.suppress(OSError, ValueError):
                if json.loads(p.read_text(encoding="utf-8"))["fingerabdruck"] == plan["fingerabdruck"]:
                    return p.parent
    stempel = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    nr = 1
    while True:
        ordner = ziel / (f"{stempel}-vergleich" + (f"-{nr}" if nr > 1 else ""))
        try:
            ordner.mkdir()
            break
        except FileExistsError:
            nr += 1
    (ordner / "haeuser").mkdir()
    for name, daten in dateien.items():
        (ordner / "haeuser" / f"{name}.glb").write_bytes(daten)
    # Die Regel liegt vor dem ersten Bild da; plan.json zuletzt, erst dann gilt der Ordner.
    (ordner / "REGEL.md").write_bytes((HIER / "REGEL.md").read_bytes())
    grundlage.schreibe_json(ordner / "plan.json", dict(plan, angelegt=_jetzt()))
    return ordner


def _neuer_versuch(ort: Path) -> Path:
    nr = 1 + max((int(p.name[8:]) for p in ort.glob("versuch-*") if p.name[8:].isdigit()), default=0)
    ordner = ort / f"versuch-{nr:02d}"
    ordner.mkdir(parents=True)
    return ordner


def _lies(pfad: Path) -> dict | None:
    try:
        return json.loads(pfad.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _satz(fehler: BaseException, *wurzeln) -> str:
    """Der Grund ohne Plattenpfade."""
    text = f"{type(fehler).__name__}: {fehler}"
    for w in (*wurzeln, WURZEL, Path.home()):
        text = text.replace(str(w), "@")
    return re.sub(r"(?<![\w.:/@~])/(?:[^\n/'\":,]+/)+", "@/", text)[:2000]    # auch die einer anderen Platte


# ------------------------------------------------------------------ Grundlagen

#: Aus der Bauteilsuche laufen diese zwei im Blender-Durchgang. Ihre Tabelle liegt fest in der Grundlage.
TABELLE_AUS = ("plane_bauteile", "daecher_vermessen")
#: Ihr Stand in den Läufen, deren Grundlage ihn noch nicht nennt.
TABELLE_OHNE_ANGABE = "14d33ca8b7a4c95a525a5e98a7b813cadf79b90f47c138c0f6b0086d714d6398"


def tabellenquelle(datei: Path = WURZEL / "src" / "aiimaging" / "bauteilsuche.py") -> str | None:
    """Prüfsumme über :data:`TABELLE_AUS` und alles, was sie in derselben Datei verwenden.

    Über den Wortlaut, nicht über den Syntaxbaum: Dessen Ausgabe hängt an der Python-Version.
    """
    if not datei.is_file():
        return None
    namen = {}
    text = datei.read_text(encoding="utf-8")
    for k in ast.parse(text).body:
        if isinstance(k, (ast.FunctionDef, ast.ClassDef)):
            namen[k.name] = k
        for ziel in k.targets if isinstance(k, ast.Assign) else [k.target] if isinstance(k, ast.AnnAssign) else []:
            namen.update({n.id: k for n in ast.walk(ziel) if isinstance(n, ast.Name)})
    offen, dabei = [n for n in TABELLE_AUS if n in namen], {}
    while offen:
        name = offen.pop()
        if name not in dabei:
            dabei[name] = ast.get_source_segment(text, namen[name])
            offen += [n.id for n in ast.walk(namen[name]) if isinstance(n, ast.Name) and n.id in namen]
    return _sha_text(json.dumps(dabei, sort_keys=True))


def tabelle_veraltet(ordner: Path, name: str) -> str | None:
    """Der Satz, wenn die Bauteiltabelle der Grundlage aus einem anderen Stand stammt als die Suche von heute."""
    heute = tabellenquelle()
    fertig = [v for v in sorted((ordner / "grundlagen" / name).glob("versuch-*"), reverse=True)
              if (v / grundlage.DATEI).is_file()]
    if not fertig or heute is None:
        return None
    damals = (_lies(fertig[0] / "tabelle.json") or {}).get("tabelle_sha256", TABELLE_OHNE_ANGABE)
    return None if damals == heute else ("Die Bauteiltabelle stammt aus einem älteren Stand der Bauteilsuche; "
                                         "sie entsteht nur mit neuen Grundlagen: «lauf.py rechne --neu»")


def grundlage_des_hauses(ordner: Path, name: str) -> tuple[dict | None, str]:
    """Die fertige Grundlage und sonst der letzte Grund, warum sie fehlt."""
    ort = ordner / "grundlagen" / name
    grund = "Grundlage noch nicht gerechnet"
    for v in sorted(ort.glob("versuch-*"), reverse=True):
        if (v / grundlage.DATEI).is_file():
            plan = _lies(ordner / "plan.json") or {}
            return dict(grundlage.lies(v), haus_halten=plan.get("haus_halten", wege.HAUS_HALTEN)), ""
        if grund.startswith("Grundlage noch"):
            grund = (_lies(v / "fehler.json") or {}).get("grund") or "Grundlage abgebrochen"
    return None, grund


def rechne_grundlagen(ordner: Path, plan: dict, halt: Halt, *, _multipass=None) -> None:
    for name, h in plan["haeuser"].items():
        halt.pruefe()
        ort = ordner / "grundlagen" / name
        if grundlage_des_hauses(ordner, name)[0]:
            continue
        if len(list(ort.glob("versuch-*/fehler.json"))) >= VERSUCHE:
            continue
        ort.mkdir(parents=True, exist_ok=True)
        versuch = _neuer_versuch(ort)
        versuch.rmdir()                                    # leer, eben erst angelegt: ``rechne`` legt ihn selbst an
        print(f"Grundlage {h['titel']} …", flush=True)
        beginn = time.monotonic()
        try:
            grundlage.rechne(versuch, ordner / "haeuser" / f"{name}.glb", h["kamera"], h["prompt"],
                             stimmung=plan["stimmung"], samples=plan["samples"], _multipass=_multipass)
            grundlage.schreibe_json(versuch / "tabelle.json", {"tabelle_sha256": tabellenquelle()})
        except Exception as fehler:                        # noqa: BLE001 — der Grund bleibt stehen
            halt.pruefe()                                  # Blender bekam das Halt-Zeichen mit: kein Fehlschlag
            versuch.mkdir(exist_ok=True)
            grundlage.schreibe_json(versuch / "fehler.json", {
                "grund": _satz(fehler, ordner), "zeit": _jetzt(), "dauer_s": round(time.monotonic() - beginn, 1)})
            print(f"  gescheitert: {_satz(fehler, ordner)}", flush=True)


# ------------------------------------------------------------------ Modelle laden

BILDMODELL, SCHAETZER = "Bildmodell", "Tiefenschätzer"


class NichtGeladen(Exception):
    """Ein Modell liess sich nicht laden. Der Grund steht im Laufordner."""


def _lade(ordner: Path, was: str, lade, halt: Halt):
    """Laden und den Ausgang ablegen. Ein Fehlschlag zählt nicht als Versuch eines Bildes."""
    print(f"{was} laden …", flush=True)
    eintrag, modell = {"was": was, "zeit": _jetzt(), "status": "ok", "grund": None}, None
    try:
        modell = lade()
    except Exception as fehler:                            # noqa: BLE001 — der Grund bleibt stehen
        halt.pruefe()
        eintrag.update(status="fehler", grund=_satz(fehler, ordner))
    ort = ordner / "laden"
    ort.mkdir(exist_ok=True)
    nr = 1 + max((int(p.stem) for p in ort.glob("*.json") if p.stem.isdigit()), default=0)
    grundlage.schreibe_json(ort / f"{nr:03d}.json", eintrag)
    if eintrag["status"] != "ok":
        print(f"  gescheitert: {eintrag['grund']}", flush=True)
        raise NichtGeladen(was)
    return modell


def ladefehler(ordner: Path, was: str) -> str | None:
    """Der Grund, wenn das letzte Laden scheiterte."""
    alle = [e for p in sorted((ordner / "laden").glob("*.json")) if (e := _lies(p)) and e["was"] == was]
    return f"{was} nicht geladen: {alle[-1]['grund']}" if alle and alle[-1]["status"] != "ok" else None


# ------------------------------------------------------------------ Bilder

def zellen(plan: dict):
    for haus in plan["haeuser"]:
        for seed in plan["seeds"]:
            for weg in plan["wege_gewaehlt"]:
                yield haus, seed, weg


def zellenort(ordner: Path, haus: str, seed: int, weg: str) -> Path:
    return ordner / "bilder" / haus / f"s{seed}" / weg


def lies_zelle(ordner: Path, haus: str, seed: int, weg: str) -> dict:
    """Der Stand eines Bildes: der gelungene Versuch, sonst der letzte, sonst «offen»."""
    ort = zellenort(ordner, haus, seed, weg)
    zelle = {"haus": haus, "seed": seed, "weg": weg, "status": "offen", "grund": "noch nicht gerechnet",
             "ordner": None, "messung": None, "ki_urteil": None, "fehlschlaege": 0, "abbrueche": 0}
    for v in sorted(ort.glob("versuch-*")):
        lauf = _lies(v / "lauf.json")
        if lauf is None:
            zelle["abbrueche"] += 1
            continue
        zelle["fehlschlaege"] += lauf["status"] == "fehler"
        zelle.update(status=lauf["status"], grund=lauf.get("grund"), ordner=v, lauf=lauf)
        if lauf["status"] == "ok":
            break
    if zelle["status"] == "ok":
        zelle["messung"] = _verbinde(*(lies_messung(zelle["ordner"], teil)[0] for teil in MESSUNGEN))
        zelle["ki_urteil"] = _lies(zelle["ordner"] / "ki-urteil.json")
        if (zelle["messung"] or {}).get("status") == "ok" and (warum := tabelle_veraltet(ordner, haus)):
            zelle["messung"] = {"status": "fehler", "grund": warum}
    elif zelle["status"] == "offen" and zelle["abbrueche"] >= VERSUCHE:
        # Ein Halt räumt auf; so endet nur, was das System beendet. Die anderen Bilder sollen noch drankommen.
        zelle.update(status="fehler", grund=f"{zelle['abbrueche']} Mal mitten im Rechnen beendet, "
                                            "vermutlich am Speicher")
    return zelle


def _speicher_beginn():
    torch = sys.modules.get("torch")
    if torch is not None and torch.cuda.is_available():
        torch.cuda.reset_peak_memory_stats()


def _speicher() -> dict:
    import resource
    spitze = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    aus = {"arbeitsspeicher_spitze_mib": round(spitze / (1024 if sys.platform != "darwin" else 1 << 20)),
           "karte_belegt_spitze_mib": None, "karte_reserviert_spitze_mib": None}
    torch = sys.modules.get("torch")
    if torch is not None and torch.cuda.is_available():
        aus["karte_belegt_spitze_mib"] = round(torch.cuda.max_memory_allocated() / (1 << 20))
        aus["karte_reserviert_spitze_mib"] = round(torch.cuda.max_memory_reserved() / (1 << 20))
    return aus


def _versionen() -> dict:
    aus = {"python": platform.python_version()}
    for name in ("torch", "diffusers", "transformers"):
        if name in sys.modules:
            aus[name] = getattr(sys.modules[name], "__version__", None)
    return aus


def rechne_bild(ordner: Path, grund: dict, plan: dict, haus: str, seed: int, weg: str, modell) -> dict:
    """Ein Bild in einem neuen Versuchsordner. ``lauf.json`` entsteht zuletzt, auch beim Scheitern."""
    versuch = _neuer_versuch(zellenort(ordner, haus, seed, weg))
    bild = versuch / "bild.png"
    eintrag = {"schema": SCHEMA, "haus": haus, "seed": seed, "weg": weg, "beginn": _jetzt(),
               "modell": plan["modell"], "prompt": grund["auftrag"]["prompt"]}
    grundlage.schreibe_json(versuch / "beginn.json", eintrag)
    _speicher_beginn()
    uhr = time.monotonic()
    try:
        # Aus den Dateien dieses Augenblicks, nicht aus dem Plan: Das ist der Beleg der Gleichheit.
        summen = {"glb": grundlage.datei_sha(ordner / "haeuser" / f"{haus}.glb"),
                  "grundrender": grundlage.datei_sha(grund["auftrag"]["beauty_png"]),
                  "tiefe": grundlage.datei_sha(grund["auftrag"]["depth_png"]),
                  "kamera": _sha_text(json.dumps(grund["kamera"], sort_keys=True))}
        ergebnis = wege.rechne(weg, grund, seed, bild, modell)
        parameter = ergebnis["parameter"]
        summen["prompt"] = _sha_text(parameter["prompt"])
        summen["bild"] = grundlage.datei_sha(bild)
        eintrag.update(status="ok", grund=None, prompt=parameter["prompt"], seed=parameter["seed"],
                       schritte_bestellt=parameter["schritte"], einstellungen=parameter,
                       schritte_gerechnet=ergebnis["schritte_gerechnet"],
                       modus_gerechnet=ergebnis["modus_gerechnet"], ruf=ergebnis["ruf"],
                       hinweise=ergebnis["hinweise"], pruefsummen=summen)
    except wege.WegFehlt as fehler:
        eintrag.update(status="nicht_gerechnet", grund=str(fehler))
    except Exception as fehler:                            # noqa: BLE001 — der Grund bleibt stehen
        eintrag.update(status="fehler", grund=_satz(fehler, ordner))
    eintrag.update(ende=_jetzt(), dauer_s=round(time.monotonic() - uhr, 2), speicher=_speicher(),
                   geraet=getattr(modell, "geraet", None), versionen=_versionen())
    eintrag = grundlage._relativ(eintrag, str(ordner.resolve()))
    heim = str(Path.home())
    eintrag = json.loads(json.dumps(eintrag, ensure_ascii=False, default=str).replace(heim, "~"))
    grundlage.schreibe_json(versuch / "lauf.json", eintrag)
    return eintrag


def rechne_bilder(ordner: Path, plan: dict, halt: Halt, lade) -> None:
    modell, gemerkt = None, (None, None)
    for nr, (haus, seed, weg) in enumerate(zellen(plan), 1):
        zelle = lies_zelle(ordner, haus, seed, weg)
        if zelle["status"] in ("ok", "nicht_gerechnet") or zelle["fehlschlaege"] + zelle["abbrueche"] >= VERSUCHE:
            continue
        halt.pruefe()
        if gemerkt[0] != haus:
            gemerkt = (haus, grundlage_des_hauses(ordner, haus)[0])
        if gemerkt[1] is None:
            continue
        if modell is None:
            modell = _lade(ordner, BILDMODELL, lade, halt)
            halt.pruefe()
        erg = rechne_bild(ordner, gemerkt[1], plan, haus, seed, weg, modell)
        print(f"Bild {nr}: {haus}, Seed {seed}, Weg {weg}: {erg['status']}"
              + (f" ({erg['grund']})" if erg["grund"] else f" in {erg['dauer_s']} s"), flush=True)


# ------------------------------------------------------------------ Messung

#: Zwei Messungen je Bild: Dateiname und Quelltext. Nur ``tiefe`` braucht ein Modell und die Karte.
MESSUNGEN = {"tiefe": "messung", "pruefung": "pruefung"}


def lies_messung(ort: Path, teil: str) -> tuple[dict | None, int]:
    """Der gültige Messwert zum heutigen Quelltext und die Zahl der Versuche dazu."""
    quelle = _sha_dateien(messen.quelltexte(teil))
    alle = [m for p in sorted(ort.glob(f"{MESSUNGEN[teil]}-*.json")) if (m := _lies(p))]
    heutige = [m for m in alle if m.get("messquelle_sha256") == quelle]
    gut = [m for m in heutige if m["status"] == "ok"]
    if alle and not heutige:
        return {"status": "fehler", "grund": "Seit dieser Messung hat sich das Messen geändert; neu messen mit "
                                             "«lauf.py pruefe» oder «lauf.py rechne»"}, 0
    return (gut or heutige or [None])[-1], len(heutige)


def _verbinde(tiefe: dict | None, pruefung: dict | None) -> dict | None:
    """Beide Messungen als eine. ``ok`` erst, wenn beide es sind."""
    if not tiefe and not pruefung:
        return None
    for name, m in (("Form", tiefe), ("Bildprüfung", pruefung)):
        if not m or m["status"] != "ok":
            return {"status": "fehler" if m else "offen", "grund": f"{name}: {(m or {}).get('grund') or 'noch offen'}"}
    return {"status": "ok", "grund": None, "bildqualitaet": pruefung["bildqualitaet"],
            "geometrie": {**tiefe["geometrie"], **pruefung["geometrie"]}}


def miss_bilder(ordner: Path, plan: dict, halt: Halt, teil: str, lade=None) -> None:
    """Eine der zwei Messungen an jedem fertigen Bild. Das Bild selbst bleibt, wie es ist."""
    quelle = _sha_dateien(messen.quelltexte(teil))
    modell, gemerkt, karten = None, (None, None), None
    for haus, seed, weg in zellen(plan):
        zelle = lies_zelle(ordner, haus, seed, weg)
        if zelle["status"] != "ok":
            continue
        ort = zelle["ordner"]
        stand, versuche = lies_messung(ort, teil)
        if (versuche and stand["status"] == "ok") or versuche >= VERSUCHE:
            continue
        halt.pruefe()
        if gemerkt[0] != haus:
            gemerkt = (haus, grundlage_des_hauses(ordner, haus)[0])
            karten = grundlage.messkarten(gemerkt[1])
        if modell is None and lade:
            modell = _lade(ordner, SCHAETZER, lade, halt)
        uhr = time.monotonic()
        bild = ort / "bild.png"
        eintrag = {"zeit": _jetzt(), "messquelle_sha256": quelle, "bild_sha256": zelle["lauf"]["pruefsummen"]["bild"]}
        try:
            if grundlage.datei_sha(bild) != eintrag["bild_sha256"]:
                raise RuntimeError("Das Bild ist nicht mehr das gerechnete.")
            werte = ({"geometrie": messen.messe_tiefe(bild, gemerkt[1], karten, modell)} if teil == "tiefe"
                     else messen.pruefe_bild(bild, gemerkt[1], karten))
            eintrag.update(werte, status="ok", grund=None)
        except Exception as fehler:                        # noqa: BLE001 — der Grund bleibt stehen
            eintrag.update(status="fehler", grund=_satz(fehler, ordner))
        eintrag["dauer_s"] = round(time.monotonic() - uhr, 2)
        datei = MESSUNGEN[teil]
        nr = 1 + max((int(p.stem.rsplit("-", 1)[1]) for p in ort.glob(f"{datei}-*.json")), default=0)
        grundlage.schreibe_json(ort / f"{datei}-{nr:02d}.json", grundlage._relativ(eintrag, str(ordner.resolve())))
        print(f"{'Form' if teil == 'tiefe' else 'Bildprüfung'} {haus}, Seed {seed}, Weg {weg}: {eintrag['status']}",
              flush=True)


# ------------------------------------------------------------------ Tafel und Abschluss

def baue_tafel(ordner: Path) -> tuple[Path, list[dict]]:
    plan = json.loads((ordner / "plan.json").read_text(encoding="utf-8"))
    alle, grundlagen = [], {}
    for name in plan["haeuser"]:
        g, warum = grundlage_des_hauses(ordner, name)
        grundlagen[name] = {"bild": g and g["auftrag"]["beauty_png"], "grund": warum}
    for haus, seed, weg in zellen(plan):
        zelle = lies_zelle(ordner, haus, seed, weg)
        if zelle["status"] == "offen" and grundlagen[haus]["grund"]:
            zelle["grund"] = grundlagen[haus]["grund"]
        elif zelle["status"] == "offen":
            zelle["grund"] = ladefehler(ordner, BILDMODELL) or zelle["grund"]
        elif zelle["status"] == "ok" and not lies_messung(zelle["ordner"], "tiefe")[0] and (
                warum := ladefehler(ordner, SCHAETZER)):
            zelle["messung"] = {"status": "fehler", "grund": warum}
        alle.append(zelle)
    ziel = ordner / "tafel.html"
    neben = ordner / "tafel.html.neu"
    neben.write_text(tafel.baue(plan, grundlagen, alle), encoding="utf-8")
    os.replace(neben, ziel)
    return ziel, alle


def _abschluss(alle: list[dict], plan: dict, *, nur_karte: bool = False) -> int:
    def ungemessen(z):
        if nur_karte:                                      # die Prüfung ohne Karte folgt mit «lauf.py pruefe»
            return (lies_messung(z["ordner"], "tiefe")[0] or {}).get("status") != "ok"
        return (z["messung"] or {}).get("status") != "ok"
    # Mit A1802 sind D und E zu rechnen: Fehlt dann ihr Linienbild oder ihre Maske, ist das ein Fehlschlag.
    mangel = ("fehler", "offen", "nicht_gerechnet") if plan.get("a1802_da") else ("fehler", "offen")
    schlecht = [z for z in alle if z["status"] in mangel
                or (z["status"] == "ok" and ungemessen(z))]
    gerechnet = sum(z["status"] == "ok" for z in alle)
    print(f"{gerechnet} von {len(alle)} Bildern gerechnet, {len(schlecht)} gescheitert, offen oder ungemessen.")
    if nur_karte:
        print("Die Karte ist frei. Es folgt ohne Karte: lauf.py pruefe <laufordner>")
    return MIT_FEHLERN if schlecht else FERTIG


def _lade_bildmodell(art: str):
    if art == "ersatz":
        import ersatz
        return ersatz.bildmodell
    return render.lade_modell("z-image-turbo", None, bildeingang=True)


def _lade_tiefenmodell(art: str):
    if art == "ersatz":
        import ersatz
        return ersatz.tiefenmodell
    return tiefenschaetzer.lade_modell(tiefenschaetzer.VORGABE_TIEFENSCHAETZER)


def befehl_rechne(a, *, _multipass=None) -> int:
    if a.modell == "echt":
        pruefe_karte()
    halt = Halt()
    vorher = {s: signal.signal(s, halt) for s in (signal.SIGINT, signal.SIGTERM)}
    try:
        plan, dateien = baue_plan(a)
        ordner = finde_oder_lege_an(Path(a.ziel).resolve(), plan, dateien, a.neu)
        print(f"Lauf {ordner.name}", flush=True)
        with _allein(ordner):
            unterbrochen = False
            try:
                rechne_grundlagen(ordner, plan, halt, _multipass=_multipass)
                with contextlib.suppress(NichtGeladen):    # was schon gerechnet ist, wird trotzdem gemessen
                    rechne_bilder(ordner, plan, halt, lambda: _lade_bildmodell(plan["modell"]))
                render.gib_grafikspeicher_frei()           # das Bildmodell ist fort, Platz für den Schätzer
                with contextlib.suppress(NichtGeladen):
                    miss_bilder(ordner, plan, halt, "tiefe", lambda: _lade_tiefenmodell(plan["modell"]))
                if not a.nur_karte:
                    render.gib_grafikspeicher_frei()
                    miss_bilder(ordner, plan, halt, "pruefung")
            except Unterbrochen:
                unterbrochen = True
            ziel, alle = baue_tafel(ordner)
            print(f"Tafel: {ziel}")
            if unterbrochen:
                print("Unterbrochen. Derselbe Befehl setzt beim nächsten Bild fort.")
                return UNTERBROCHEN
            return _abschluss(alle, plan, nur_karte=a.nur_karte)
    finally:
        for s, alt in vorher.items():
            signal.signal(s, alt)


def befehl_pruefe(a) -> int:
    """Ohne Karte: die Bildprüfung nachholen oder nach einer Änderung an ihr wiederholen, dann die Tafel."""
    ordner = Path(a.lauf).resolve()
    plan = json.loads((ordner / "plan.json").read_text(encoding="utf-8"))
    halt = Halt()
    vorher = {s: signal.signal(s, halt) for s in (signal.SIGINT, signal.SIGTERM)}
    try:
        with _allein(ordner):
            unterbrochen = False
            try:
                miss_bilder(ordner, plan, halt, "pruefung")
            except Unterbrochen:
                unterbrochen = True
            ziel, alle = baue_tafel(ordner)
            print(f"Tafel: {ziel}")
            return UNTERBROCHEN if unterbrochen else _abschluss(alle, plan)
    finally:
        for s, alt in vorher.items():
            signal.signal(s, alt)


def befehl_tafel(a) -> int:
    ziel, alle = baue_tafel(Path(a.lauf).resolve())
    print(f"Tafel: {ziel}")
    return _abschluss(alle, _lies(Path(a.lauf) / "plan.json") or {})


def _liste(erlaubt, umwandeln=str):
    def lies(text):
        werte = [umwandeln(t.strip()) for t in text.split(",") if t.strip()]
        if not werte or len(set(werte)) != len(werte) or (erlaubt and set(werte) - set(erlaubt)):
            raise argparse.ArgumentTypeError(f"{text!r}" + (f", möglich: {', '.join(erlaubt)}" if erlaubt else ""))
        return werte
    return lies


def _anteil(text: str) -> float:
    wert = float(text)
    if not 0.0 < wert <= 1.0:
        raise argparse.ArgumentTypeError("grösser als 0, höchstens 1")
    return wert


def leser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Vergleichstafel der KI-Bildwege A bis E")
    u = p.add_subparsers(dest="befehl", required=True)
    r = u.add_parser("rechne", help="rechnen, messen, Tafel bauen; setzt einen offenen Lauf fort")
    r.add_argument("--ziel", required=True, help="Ordner, in dem je Lauf ein Ordner mit Datum entsteht")
    r.add_argument("--modell", choices=("echt", "ersatz"), default="echt")
    r.add_argument("--haeuser", type=_liste(haeuser.HAEUSER), default=list(haeuser.HAEUSER))
    r.add_argument("--wege", type=_liste(wege.WEGE), default=list(wege.WEGE))
    r.add_argument("--seeds", type=_liste(None, int), default=list(SEEDS))
    r.add_argument("--haus-glb", action="append", default=[], metavar="HAUS=DATEI",
                   help="eine vorhandene glb statt des Nachbaus")
    r.add_argument("--stimmung", default=grundlage.STIMMUNG, type=lambda t: None if t == "keine" else t)
    r.add_argument("--haus-halten", type=_anteil, default=wege.HAUS_HALTEN,
                   help="Weg E: Anteil der Schritte, in denen das Haus am Grundrender festhält")
    r.add_argument("--samples", type=int, default=grundlage.SAMPLES)
    r.add_argument("--neu", action="store_true", help="einen neuen Ordner anlegen, auch wenn einer passt")
    r.add_argument("--nur-karte", action="store_true",
                   help="nur, was die Karte braucht; die Bildprüfung folgt mit «pruefe»")
    r.set_defaults(f=befehl_rechne)
    m = u.add_parser("pruefe", help="ohne Karte: Bauteile, Kanten, Fenster und Bildwerte der fertigen Bilder")
    m.add_argument("lauf")
    m.set_defaults(f=befehl_pruefe)
    t = u.add_parser("tafel", help="nur die Tafel eines Laufs neu bauen")
    t.add_argument("lauf")
    t.set_defaults(f=befehl_tafel)
    return p


def main(argv=None) -> int:
    a = leser().parse_args(argv)
    try:
        return a.f(a)
    except (LaufError, OSError, ValueError) as fehler:
        print(f"Nicht gestartet: {fehler}", file=sys.stderr)
        return NICHT_GESTARTET


if __name__ == "__main__":
    sys.exit(main())
