"""**Modell laden** — eine Datei, die der Mensch wählt, wird zu einer Mappe am Heim-PC.

Owner-Entscheid 90 (14.10.2026, gezeichnet auf Blatt 21 der Entwurfsfläche): Der
Modell-Knoten der Knotenansicht bekommt «Datei laden …». Bis dahin kam ein Modell nur über
einen **Pfad** herein (``arbeitsgang.lege_an``, ``POST /api/anlegen``) — wer am Mac sass,
musste wissen, wo am Heim-PC die Datei liegt. Jetzt kommt die Datei selbst, als Bytes, und
dieses Modul entscheidet, wohin sie gehört.

Drei Entscheide, alle am Blatt
------------------------------
**90a · Die neue Mappe liegt neben der Start-Mappe.** Neben der Mappe, mit der der Server
gestartet wurde (``--ordner``), also in ihrem Elternordner. Der Name kommt aus dem
Dateinamen, bereinigt auf Buchstaben, Ziffern, ``-`` und ``_`` (:func:`mappenname`). Liegt
dort schon ein Ordner dieses Namens, der **nicht** dieselbe Datei trägt, wird ``-2``,
``-3`` … angehängt — nie in einen fremden Ordner hineingeschrieben.

**90b · Dieselbe Datei noch einmal ist eine neue Fassung, keine neue Mappe.** Gleicher
Dateiname → gleiche Mappe; das Modell wird dort ersetzt
(:func:`aiimaging.arbeitsgang.ersetze_modell`), Bilder, Skizzen und Läufe bleiben.

**Gleicher Name, anderer Inhalt wird gefragt** (A1339, 22.12.2026). Eine ``Modell.ifc`` aus einem
anderen Projekt heisst genauso wie die weitergezeichnete; am Namen allein ist es nicht zu
erkennen. Der Server ruft :func:`lade` darum mit ``antwort=None``: Dann ändert sich nichts, und
``stand`` ist ``"frage"``. Mit :data:`NEUE_FASSUNG` oder :data:`NEUE_MAPPE` geht es weiter.

**Heisst die offene Mappe anders als die Datei, wird ebenso gefragt** (A1423, 22.12.2026): Bis dahin
entstand still eine neue Mappe, und Bilder und Skizzen blieben ungesagt in der offenen. Es ist
dieselbe Rückfrage mit ``art`` :data:`ANDERE_MAPPE`; danach nennt der Satz, was wo geblieben ist.

**90c · Ein geschlossenes Format bekommt einen Satz, der weiterhilft.** Eine ArchiCAD-Datei
(``.pln``) kann niemand ausser ArchiCAD lesen. Statt «Format unbekannt» sagt
:data:`GESCHLOSSENE_FORMATE`, wie man aus ArchiCAD eine IFC macht.

Wo die Datei liegt
------------------
In der Mappe unter ``quelle/f<N>/<dateiname>`` — ``N`` ist die Fassung. Das bricht mit
dem ersten Entscheid von :mod:`aiimaging.projekt` («das Projekt schluckt das Modell
nicht»), und zwar mit Grund: Eine hochgeladene Datei **hat am Heim-PC keinen anderen
Ort.** Ihr Original liegt beim Menschen auf seinem Rechner; was hier liegt, ist die
einzige Fassung, aus der die Mappe rechnen kann. Die Dateien älterer Fassungen **bleiben liegen**
(A1339): Wer die falsche Datei zur neuen Fassung machte, hatte sonst nichts mehr, wohin er zurück
kann. Nur wenn dieselbe Datei noch einmal kommt, wird die inhaltsgleiche ältere geräumt; sie läge
sonst zweimal da.

Regel 4: alles aus reinem Python aufrufbar; der Server ruft :func:`lade` und reicht den
Zustand weiter, mehr nicht.
"""
from __future__ import annotations

import errno
import json
import logging
import os
import re
import stat
import subprocess
import tempfile
import time
import unicodedata
from pathlib import Path

from aiimaging import arbeitsgang, einlass, importeur, projekt, seams

try:
    import fcntl                        # POSIX: Heim-PC und Mac
except ImportError:
    fcntl = None

__all__ = [
    "GESCHLOSSENE_FORMATE", "angefangen", "GROESSTE_DATEI_BYTE", "ModellLadenError", "NEUE_FASSUNG",
    "NEUE_MAPPE", "QUELLORDNER",
    "anzeige_formate", "annehmen", "herkunft_von", "lade", "mappenname", "pruefe_dateiname",
    "ziel_fuer",
]


class ModellLadenError(ValueError):
    """Die Anfrage selbst taugt nicht (kein Dateiname, ein Pfad statt eines Namens, keine
    Start-Mappe) — **nicht** die Datei. Eine Datei, die nicht durchkommt, ist ein Befund
    und kommt als Zustand ``fehler`` zurück."""


#: Der Ordner in der Mappe, in dem die geladenen Dateien liegen (je Fassung ``f<N>/``).
QUELLORDNER = "quelle"

#: Wie gross eine Datei höchstens sein darf — dieselbe Grenze wie für ein Modell, das die
#: Knotenansicht zur Rechnung schickt (``knotenweg.MAX_MODELL_BYTES``). GESETZT: Die
#: grösste IFC der Messreihe vom 18.08.2026 lag deutlich darunter.
GROESSTE_DATEI_BYTE = 768 * 1024 * 1024

#: Wohin neue Mappen kommen, wenn der Server **ohne Start-Mappe** läuft (Owner-Entscheid 90d,
#: 14.10.2026: «fester Ordner als Rückfall»). Am Heim-PC lief der Dienst ohne ``--ordner``, und
#: «Datei laden» antwortete nur «ohne Start-Mappe». Mit Start-Mappe gilt weiter 90a (daneben).
MAPPEN_ORDNER_ENV = "AIIMAGING_MAPPEN_ORDNER"
MAPPEN_ORDNER_NAME = "Visbox-Mappen"


def mappen_ordner() -> Path:
    """Der Rückfall-Ordner: :data:`MAPPEN_ORDNER_ENV`, sonst ``~/Visbox-Mappen``."""
    gesetzt = os.environ.get(MAPPEN_ORDNER_ENV, "").strip()
    return Path(gesetzt).expanduser() if gesetzt else Path.home() / MAPPEN_ORDNER_NAME

#: So heisst eine Quelldatei, solange sie geschrieben wird: Bricht das ab, ist zu sehen, dass sie
#: nicht ganz ist (A1406).
_TEIL = ".teil"


def _teilname(dateiname: str) -> str:
    """``dateiname`` samt :data:`_TEIL`. Mehr als 255 Byte nimmt kaum eine Platte an; dann fehlt so viel vom
    Stamm, dass es passt, und die Endung bleibt lesbar."""
    ende = Path(dateiname).suffix + _TEIL
    stamm = Path(dateiname).stem.encode("utf-8")[:255 - len(ende.encode("utf-8"))]
    return stamm.decode("utf-8", "ignore") + ende

#: Höchstens so viele Zeichen hat ein Mappenname — ein Dateiname kann beliebig lang sein,
#: ein Ordnername auf manchen Platten nicht.
NAME_HOECHSTENS = 60

#: Formate, die kein anderes Programm lesen kann als das, das sie schreibt — mit dem Satz,
#: der sagt, wie man daraus eine Datei macht, die hier hereinkommt (Entscheid 90c).
GESCHLOSSENE_FORMATE: dict[str, str] = {
    ".pln": ("ArchiCAD-Dateien sind ein geschlossenes Format. In ArchiCAD: Ablage → "
             "Sichern unter → IFC, dann die IFC laden."),
    ".pla": ("ArchiCAD-Archive sind ein geschlossenes Format. In ArchiCAD öffnen, dann "
             "Ablage → Sichern unter → IFC, und die IFC laden."),
    ".rvt": ("Revit-Dateien sind ein geschlossenes Format. In Revit: Datei → Exportieren → "
             "IFC, dann die IFC laden."),
}

#: Anzeigenamen der Endungen, für die Zeile unter dem Knopf. Was hier fehlt, erscheint mit
#: seiner Endung in Grossbuchstaben (``.abc`` → «ABC») — die Liste der Formate ist
#: :data:`aiimaging.importeur.WEGE`, nicht diese Tafel.
_ANZEIGE = {".ifc": "IFC", ".glb": "glb/glTF", ".gltf": "glb/glTF", ".dae": "Collada",
            ".usd": "USD", ".usdc": "USD", ".usda": "USD", ".abc": "Alembic"}

#: Woraus ein Modell kam, für «Szene: N Bauteile (aus …)».
_HERKUNFT = {".glb": "glb", ".gltf": "glTF", ".usdc": "USD", ".usda": "USD"}

_UMLAUTE = {"ä": "ae", "ö": "oe", "ü": "ue", "Ä": "Ae", "Ö": "Oe", "Ü": "Ue", "ß": "ss"}


def anzeige_formate() -> list[str]:
    """Die Formate, die hereinkommen — aus :data:`importeur.WEGE`, in dessen Reihenfolge,
    ohne Doppel. Die Formate, die nur manche Blender-Fassungen lesen
    (:data:`importeur.FASSUNGSABHAENGIG`), stehen am Ende."""
    vorne, hinten = [], []
    for endung in importeur.WEGE:
        name = _ANZEIGE.get(endung, endung[1:].upper())
        liste = hinten if endung in importeur.FASSUNGSABHAENGIG else vorne
        if name not in vorne and name not in hinten:
            liste.append(name)
    return vorne + hinten


def annehmen() -> str:
    """Für ``<input type="file" accept>``: alle Endungen, die hereinkommen — **und** die
    geschlossenen, damit ihr Satz (90c) überhaupt erscheinen kann. Ein Wähler, der eine
    ``.pln`` gar nicht anbietet, lässt den Menschen ratlos statt beraten."""
    return ",".join([*importeur.WEGE, *GESCHLOSSENE_FORMATE])


def herkunft_von(dateiname) -> str | None:
    """«IFC», «glb», «OBJ» … — woraus ein Modell kam. ``None`` ohne Endung."""
    endung = Path(str(dateiname or "")).suffix.lower()
    if not endung:
        return None
    return _HERKUNFT.get(endung, endung[1:].upper())


def pruefe_dateiname(dateiname) -> str:
    """Der Dateiname, wie er ankommt — geprüft, nicht umgebaut.

    Abgewiesen wird, was **kein Name** ist: leer, ein Pfad (``/``, ``\\``, ``..``), ein
    Name, der mit einem Punkt beginnt (versteckt), Steuerzeichen, oder länger als 200
    Zeichen. Der Browser schickt nur den Namen; ein Pfad an dieser Stelle hiesse, dass
    jemand anderes als der Browser schickt.

    Raises:
        ModellLadenError: mit einem Satz für den Menschen.
    """
    name = str(dateiname or "").strip()
    if not name:
        raise ModellLadenError("Die Datei kam ohne Namen an.")
    if ("/" in name or "\\" in name or name in (".", "..") or name.startswith(".")
            or any(ord(z) < 32 for z in name) or len(name) > 200):
        raise ModellLadenError(
            "Der Dateiname taugt nicht als Name einer Datei (kein Pfad, kein Punkt am "
            "Anfang, höchstens 200 Zeichen).")
    if not Path(name).suffix:
        raise ModellLadenError(
            "Die Datei hat keine Endung — woran zu erkennen wäre, was sie ist. Formate: "
            + ", ".join(anzeige_formate()) + ".")
    return name


def mappenname(dateiname) -> str:
    """Der Name der Mappe aus dem Dateinamen (Entscheid 90a): nur Buchstaben, Ziffern,
    ``-`` und ``_``.

    Umlaute werden ausgeschrieben (``Bürohaus`` → ``Buerohaus``), Akzente fallen weg,
    alles andere wird zu ``-``, mehrere hintereinander zu einem. Bleibt nichts übrig, heisst
    die Mappe ``modell``.
    """
    stamm = Path(str(dateiname or "")).stem
    stamm = "".join(_UMLAUTE.get(z, z) for z in stamm)
    # AKZENTE FALLEN WEG (é → e), jedes andere fremde Zeichen wird ein Trenner — sonst
    # klebten «Café—Entwurf» zu «CafeEntwurf» zusammen.
    stamm = "".join("" if unicodedata.combining(z) else (z if z.isascii() else "-")
                    for z in unicodedata.normalize("NFKD", stamm))
    stamm = re.sub(r"[^A-Za-z0-9_-]+", "-", stamm)
    stamm = re.sub(r"-{2,}", "-", stamm).strip("-_")
    return stamm[:NAME_HOECHSTENS].rstrip("-_") or "modell"


def _traegt_dieselbe_datei(ordner: Path, dateiname: str) -> bool:
    """Ist ``ordner`` eine Mappe, deren Modell eine Datei dieses Namens ist?"""
    try:
        p = projekt.oeffne(ordner)["projekt"]
    except projekt.ProjektError:
        return False
    pfad = (p.get("modell") or {}).get("pfad") or ""
    return Path(str(pfad).replace("\\", "/")).name.casefold() == dateiname.casefold()


def ziel_fuer(eltern, dateiname, *, ersetzbar=None) -> tuple[Path, bool]:
    """Wohin eine Datei dieses Namens gehört: ``(mappe, ersetzen)``.

    ``ersetzen`` ist ``True``, wenn dort schon eine Mappe mit **derselben Datei** liegt
    (90b). Sonst der erste freie Name aus ``<name>``, ``<name>-2``, ``<name>-3`` … —
    ein vorhandener Ordner, der nicht dieselbe Datei trägt (eine andere Mappe, ein
    fremder Ordner), wird nie angefasst.

    ``ersetzbar`` (Befund ``auf-20261021-304`` B1, 21.10.2026): ``None`` heisst wie bisher —
    jede Mappe mit derselben Datei bekommt eine neue Fassung. Eine Menge von Ordnern heisst:
    **nur** diese dürfen eine neue Fassung bekommen, jede andere gleichnamige bleibt unberührt
    und die Datei kommt in den nächsten freien Namen. So legt ein Laden aus der Mappe am Mac
    höchstens einen Zwilling an und schreibt nie in die Mappe, mit der am Heim-PC gearbeitet wird.
    """
    eltern = Path(eltern)
    dateiname = pruefe_dateiname(dateiname)
    name = mappenname(dateiname)
    erlaubt = None if ersetzbar is None else {Path(p).resolve() for p in ersetzbar}
    for nummer in range(1, 1000):
        kandidat = eltern / (name if nummer == 1 else f"{name}-{nummer}")
        if not kandidat.exists():
            return kandidat, False
        if _traegt_dieselbe_datei(kandidat, dateiname) and (
                erlaubt is None or kandidat.resolve() in erlaubt):
            return kandidat, True
    raise ModellLadenError(
        f"Neben der Start-Mappe liegen schon 999 Ordner namens «{name}…» — bitte aufräumen "
        f"oder die Datei umbenennen.")


#: Die Mappen, in die dieser Prozess gerade lädt. Sie sehen aus wie abgebrochen und sind es nicht.
_IM_GANG: set[Path] = set()

#: Was ein Laden ausser der Quelldatei in eine neue Mappe legt, bevor die Projektdatei steht.
_BEIM_LADEN = re.compile(r"modell\.glb(?:\.teil)?|modell_import\.json|tmp\w{8}\.tmp")

#: Die festen Namen darunter. Liegt beim erneuten Laden etwas unter einem davon, wird es zuerst
#: beiseitegelegt: «modell.glb» heisst dann «modell-beiseite.glb» (A1472).
_FESTE_NAMEN = ("modell.glb", "modell.glb.teil", "modell_import.json")
_BEISEITE = re.compile(r"(modell|modell_import)-beiseite(?:-\d+)?(\.glb(?:\.teil)?|\.json)")

#: Was der Dateimanager beim blossen Ansehen in einen Ordner legt. Es zählt nicht als fremder Inhalt und wird
#: nie gelöscht.
_VOM_DATEIMANAGER = (".DS_Store", ".directory")


def _inhalt(ordner: Path) -> list[Path]:
    return [p for p in ordner.iterdir() if p.name not in _VOM_DATEIMANAGER]


def _halte(ordner: Path) -> int | bool | None:
    """Den Quellordner einer Mappe für dieses Laden halten: So sieht eine zweite Visbox, dass es noch läuft.
    Das Betriebssystem gibt ihn frei, wenn der Prozess endet, auch hart. ``False``: Ein anderes Laden hält
    ihn. ``None``: Hier lässt sich nichts halten (Windows, manche Netzlaufwerke)."""
    if fcntl is None:
        return None
    griff = None
    try:
        griff = os.open(ordner, os.O_RDONLY)
        for _ in range(20):                 # wer nur nachsieht (:func:`_wird_geladen`), hält ihn kurz
            try:
                fcntl.flock(griff, fcntl.LOCK_EX | fcntl.LOCK_NB)
                return griff
            except BlockingIOError:
                time.sleep(0.05)
        os.close(griff)
        return False
    except OSError:
        if griff is not None:
            os.close(griff)
        return None


def _wird_geladen(ordner: Path) -> bool:
    if fcntl is None:
        return False
    griff = os.open(ordner, os.O_RDONLY)
    try:
        fcntl.flock(griff, fcntl.LOCK_SH | fcntl.LOCK_NB)
    except BlockingIOError:
        return True
    except OSError:
        pass
    finally:
        os.close(griff)
    return False


def _spur(datei: Path) -> tuple | None:
    """Woran sich zeigt, ob eine Datei noch dieselbe ist. ``ctime`` lässt sich nicht mitkopieren."""
    try:
        s = datei.lstat()
    except OSError:
        return None
    return (s.st_ino, s.st_ctime_ns, s.st_size) if stat.S_ISREG(s.st_mode) else None


def _vom_umwandler(mappe: Path, vorher: dict, fremd: list) -> list[Path]:
    """Was der Umwandler in diesem Versuch geschrieben hat, belegt und nicht am Namen erkannt: sein Bericht,
    die glb, die der Bericht nennt, und eine, die mitten im Schreiben abbrach. Der IFC-Umwandler legt keinen
    Bericht ab, meldet aber, wann er schreibt; ``fremd`` hält fest, was dann schon dalag (leer: nie gemeldet)."""
    glb, bericht = mappe / "modell.glb", mappe / "modell_import.json"
    spur_glb, spur_bericht = _spur(glb), _spur(bericht)
    eigene, nennt_glb = [], False
    try:
        if spur_bericht and spur_bericht != vorher.get(bericht.name):
            text = bericht.read_text(encoding="utf-8")
            inhalt = json.loads(text) if text.strip() else {"status": None, "glb_path": None}
            if isinstance(inhalt, dict) and {"status", "glb_path"} <= inhalt.keys():
                eigene.append(bericht)
                # Der Bericht entsteht nach der glb. Eine jüngere hat jemand anderes hingelegt.
                nennt_glb = inhalt["glb_path"] == str(glb) and spur_glb and spur_glb[1] <= spur_bericht[1]
    except (OSError, ValueError):
        pass
    try:
        if spur_glb and spur_glb != vorher.get(glb.name):
            with glb.open("rb") as datei:
                kopf = datei.read(12)
            halb = not kopf or (kopf[:4] == b"glTF" and int.from_bytes(kopf[8:12], "little") != spur_glb[2])
            if nennt_glb or halb or (fremd and spur_glb not in fremd):
                eigene.append(glb)
    except OSError:
        pass
    return eigene


def _lege_beiseite(mappe: Path, beiseite: dict[Path, Path]) -> None:
    """Umbenennen, was unter einem Namen liegt, den das Laden braucht (A1472): Der Umwandler schriebe darüber,
    bei einer Verknüpfung in die Datei dahinter. ``beiseite`` hält fest, was jetzt wie heisst."""
    for name in _FESTE_NAMEN:
        if os.path.lexists(mappe / name):
            stamm, _, ende = name.partition(".")
            nummer, frei = 1, mappe / f"{stamm}-beiseite.{ende}"
            while os.path.lexists(frei):
                nummer += 1
                frei = mappe / f"{stamm}-beiseite-{nummer}.{ende}"
            (mappe / name).rename(frei)
            beiseite[frei] = mappe / name


def _lege_zurueck(beiseite: dict[Path, Path]) -> str:
    """Jeder Datei ihren Namen zurückgeben, wo er frei ist. Für die anderen sagt der Satz, wie sie heissen."""
    saetze = ""
    for jetzt, frueher in beiseite.items():
        try:
            if not os.path.lexists(frueher):
                jetzt.rename(frueher)
                continue
        except OSError:
            pass
        saetze += (f" Die bisherige «{frueher.name}» liegt jetzt in der Mappe «{jetzt.parent.name}» als "
                   f"«{jetzt.name}».")
    return saetze


def _raeume_beiseite(mappe: Path) -> str:
    """Nach einem gelungenen Laden: Reste eines eigenen abgebrochenen Versuchs entfernen, alles andere behalten.
    Geschaut wird in der Mappe, denn beiseitegelegt haben kann auch ein Versuch, der selbst abbrach.

    Als eigener Rest gilt nur, was nachweislich einer ist (:func:`_eigener_rest`)."""
    beiseite = {}
    for datei in sorted(mappe.iterdir()):
        name = _BEISEITE.fullmatch(datei.name)
        frueher = mappe / (name[1] + name[2]) if name else datei
        if _eigener_rest(datei, frueher.name, mappe):
            _still(datei.unlink)
        elif frueher.name in _FESTE_NAMEN and frueher != datei:
            beiseite[datei] = frueher
    return _lege_zurueck(beiseite)


def _eigener_rest(datei: Path, name: str, mappe: Path) -> bool:
    """Ob diese Datei von einem abgebrochenen Laden derselben Quelldatei übrig ist. ``name`` hiess sie dort.

    Der Umwandler schreibt aus derselben Datei wieder dieselbe glb. Ein Rest steckt darum ganz in der neuen;
    was etwas anderes enthält, stammt von jemand anderem oder ist nicht zu belegen, und bleibt."""
    glb = mappe / "modell.glb"
    try:
        if _spur(datei) is None or datei == mappe / name and name in _FESTE_NAMEN:
            return False                                         # eine Verknüpfung, oder das neue Modell selbst
        if name == "modell_import.json":
            if _ist_anfang(datei, mappe / name):
                return True
            # Sonst nur eine Absage. Ein Bericht, in dem irgendetwas anderes steht, bleibt.
            inhalt = json.loads(datei.read_text(encoding="utf-8"))
            return (inhalt.keys() == {"status", "glb_path", "error"} and inhalt["status"] == "error"
                    and inhalt["glb_path"] is None)
        if name in _FESTE_NAMEN:
            return _ist_anfang(datei, glb) or _vor_den_merkmalen(datei, glb)
        if re.fullmatch(r"tmp\w{8}\.tmp", name):                 # die Projektdatei, bevor sie so heisst
            anfang = f'{{\n  "schema": "{projekt.SCHEMA}"'.encode()
            with datei.open("rb") as d:
                kopf = d.read(len(anfang))
            return kopf == anfang[:len(kopf)] and (kopf == anfang or datei.stat().st_size == len(kopf))
    except Exception:                              # noqa: BLE001 — eine fremde Datei kann alles enthalten
        pass
    return False


def _ist_anfang(alt: Path, neu: Path, ab_alt: int = 0, ab_neu: int = 0) -> bool:
    """Ob ``alt`` von dort an Byte für Byte in ``neu`` steht. Eine halbe Datei gilt, eine längere nicht."""
    with alt.open("rb") as a, neu.open("rb") as n:
        a.seek(ab_alt)
        n.seek(ab_neu)
        while block := a.read(1024 * 1024):
            if n.read(len(block)) != block:
                return False
    return True


def _vor_den_merkmalen(alt: Path, neu: Path) -> bool:
    """Der IFC-Umwandler schreibt die glb zweimal: ganz, dann mit Merkmalen an Knoten und Materialien
    (``ifc_to_glb_runner.glb_nachtragen``). Ob ``alt`` die erste ist, ganz oder irgendwo abgebrochen."""
    koepfe, stellen, offen = [], [], 0
    for datei in (alt, neu):
        with datei.open("rb") as d:
            anfang = d.read(20)
            laenge = int.from_bytes(anfang[12:16], "little")
            if anfang[:4] != b"glTF" or anfang[16:20] != b"JSON":
                return False
            text = d.read(min(laenge, datei.stat().st_size))
        if datei == alt and len(text) < laenge:
            text, offen = _ergaenzt(text.decode("utf-8", "ignore"))
        koepfe.append(json.loads(text))
        stellen.append(20 + laenge)
    # Zurückgerechnet wird nur an der neuen. Was an der alten anders ist, hat jemand anderes geschrieben (R2).
    erste, zweite = koepfe
    for knoten in zweite.get("nodes") or []:
        knoten.pop("extras", None)
    for stoff in zweite.get("materials") or []:
        stoff.pop("extras", None)
        if stoff.pop("extensions", None):                        # Glas: vorher matt und ohne Durchlass
            stoff.pop("alphaMode", None)
            stoff["pbrMetallicRoughness"]["roughnessFactor"] = 1.0
            zweite.pop("extensionsUsed", None)
    for stoff in erste.get("materials") or []:
        if "name" in stoff:                                      # der zweite «Glas» heisst vorläufig «Glas\0» und Zahl
            stoff["name"] = re.sub(r"\0[0-9]+\Z", "", stoff["name"])
    if offen:
        return _steckt_in(erste, zweite, offen)
    return erste == zweite and _ist_anfang(alt, neu, *stellen)


def _ergaenzt(text: str) -> tuple[str, int]:
    """Ein mitten abgebrochenes JSON bis zum letzten ganzen Eintrag, mit den fehlenden Klammern, und wie viele."""
    offen, ende, klammern = [], 0, ""
    for z in re.finditer(r'"(?:[^"\\]|\\.)*"|[\[\]{},]', text):
        if z[0] in "[{":
            offen.append("]" if z[0] == "[" else "}")
        elif z[0] in "]}":
            offen.pop()
        elif z[0] == ",":
            ende, klammern = z.start(), "".join(reversed(offen))
    return text[:ende] + klammern, len(klammern)


def _steckt_in(teil, ganzes, offen: int) -> bool:
    """Ob ``teil`` der Anfang von ``ganzes`` ist. Fehlen darf nur etwas, wo abgebrochen wurde: in den
    ``offen`` äussersten Klammern, jeweils hinter dem letzten Eintrag. Alles davor ist gleich."""
    if not offen:
        return teil == ganzes
    if type(teil) is not type(ganzes):
        return False
    if isinstance(teil, list):
        teil, ganzes = dict(enumerate(teil)), dict(enumerate(ganzes))
    *davor, letzter = teil
    return (teil.keys() <= ganzes.keys() and all(teil[k] == ganzes[k] for k in davor)
            and _steckt_in(teil[letzter], ganzes[letzter], offen - 1))


def angefangen(mappe) -> dict | None:
    """Eine Mappe, in der das Laden abgebrochen wurde: ``{"datei", "quelle", "satz"}``, sonst ``None``.

    Nur wenn darin nichts liegt ausser dem, was das Laden selbst angelegt hat (A1406); alles andere
    ist eine fremde Mappe. ``quelle`` ist ``None``, wenn nur ein Teil der Datei ankam."""
    mappe = Path(mappe)
    try:
        if mappe.resolve() in _IM_GANG or (mappe / QUELLORDNER).is_symlink():
            return None
        if any(p.name != QUELLORDNER and not (
                (_BEIM_LADEN.fullmatch(p.name) or _BEISEITE.fullmatch(p.name)) and p.is_file())
               for p in _inhalt(mappe)):
            return None
        (fassung,) = _inhalt(mappe / QUELLORDNER)
        (quelle,) = _inhalt(fassung)
        ganz = not quelle.name.endswith(_TEIL)
        datei = quelle.name if ganz else quelle.name[:-len(_TEIL)]
        if (fassung.name != "f1" or fassung.is_symlink() or quelle.is_symlink() or not quelle.is_file()
                or not importeur.kann_importieren(Path(datei).suffix.lower()) or _wird_geladen(fassung)):
            return None
    except (OSError, ValueError):                 # nicht genau ein Eintrag, oder nicht lesbar
        return None
    return {"datei": datei, "quelle": quelle if ganz else None, "ablage": quelle,
            "satz": importeur.satz_angefangen(mappe, datei, ganz)}


def _angefangene_mappe(eltern: Path, dateiname: str, inhalt: bytes) -> Path | None:
    """Die Mappe, in der das Laden genau dieser Datei abbrach. Eine andere Datei gleichen Namens
    bekommt ihre eigene, sonst wäre die angefangene überschrieben."""
    name = mappenname(dateiname)
    for nummer in range(1, 1000):
        mappe = eltern / (name if nummer == 1 else f"{name}-{nummer}")
        if not mappe.exists():
            return None
        offen = angefangen(mappe)
        if offen and offen["ablage"].name in (dateiname, _teilname(dateiname)):
            try:
                da = offen["ablage"].read_bytes()
            except OSError:
                continue
            if da == inhalt or (offen["quelle"] is None and inhalt.startswith(da)):
                return mappe
    return None


#: Die zwei Antworten auf «gleicher Name, anderer Inhalt» (A1339).
NEUE_FASSUNG = "neue_fassung"
NEUE_MAPPE = "neue_mappe"

#: Warum gefragt wird: gleicher Name mit anderem Inhalt (A1339), oder die offene Mappe heisst anders
#: als die Datei (A1423).
GLEICHER_NAME = "gleicher_name"
ANDERE_MAPPE = "andere_mappe"


def _gleichnamige(eltern: Path, dateiname: str, ersetzbar=None) -> list[Path]:
    """Alle Mappen neben der Start-Mappe, deren Modell so heisst und die ersetzt werden dürften."""
    name = mappenname(dateiname)
    erlaubt = None if ersetzbar is None else {Path(p).resolve() for p in ersetzbar}
    gefunden = []
    for nummer in range(1, 1000):
        kandidat = eltern / (name if nummer == 1 else f"{name}-{nummer}")
        if not kandidat.exists():
            break
        if (erlaubt is None or kandidat.resolve() in erlaubt) \
                and _traegt_dieselbe_datei(kandidat, dateiname):
            gefunden.append(kandidat)
    return gefunden


def _zu_fragen(eltern: Path, dateiname: str, auch_fragen) -> list[Path]:
    """Die Mappen aus ``auch_fragen``, deren Modell so heisst, **gleich wie ihr Ordner heisst**.

    :func:`_gleichnamige` sieht nur ``<name>``, ``<name>-2`` … und hört beim ersten fehlenden auf:
    «Haus A» mit einer Modell.glb und «Modell-2» ohne «Modell» fielen durch (A1379, Runde 2).
    """
    if auch_fragen is None:
        vorne = _gleichnamige(eltern, dateiname)
        auch_fragen = vorne + [o for o in sorted(d.parent for d in eltern.glob(
            f"*/{projekt.PROJEKTDATEI}")) if o not in vorne]
    return [m for m in map(Path, auch_fragen) if _traegt_dieselbe_datei(m, dateiname)]


def _liegt_daneben(offen: Path, eltern: Path, dateiname: str) -> bool:
    """Ginge diese Datei von selbst an der offenen Mappe vorbei (A1423)? Nicht am Namen allein: Eine
    gleichnamige an einem anderen Ort, oder eine, die inzwischen eine andere Datei trägt, träfe sie
    auch nicht."""
    return offen not in [m.resolve() for m in _gleichnamige(eltern, dateiname)]


def _ist_mappe(ordner: Path) -> bool:
    try:
        projekt.oeffne(ordner)
    except projekt.ProjektError:
        return False
    return True


def _freier_name(eltern: Path, dateiname: str, offen: Path | None = None) -> Path:
    """Der nächste freie Name, nie der der offenen Mappe: Zwei «haus» könnte niemand auseinanderhalten."""
    frei = ziel_fuer(eltern, dateiname, ersetzbar=())[0]
    if offen is None or frei.name.casefold() != offen.name.casefold():
        return frei
    name = mappenname(dateiname)
    return next(k for n in range(2, 1000) if not (k := eltern / f"{name}-{n}").exists()
                and k.name.casefold() != offen.name.casefold())


def _angefangene_neben(offen: Path, eltern: Path, dateiname: str, inhalt: bytes) -> Path | None:
    """Wie :func:`_angefangene_mappe`, nur nie eine, die heisst wie die offene (A1423)."""
    mappe = _angefangene_mappe(eltern, dateiname, inhalt)
    return mappe if mappe and mappe.name.casefold() != offen.name.casefold() else None


def _abdruck(inhalt: bytes) -> dict:
    """Der Fingerabdruck dieser Bytes, so gebildet wie der in der Mappe."""
    with tempfile.TemporaryDirectory() as ort:
        datei = Path(ort) / "datei"
        datei.write_bytes(inhalt)
        return projekt.fingerabdruck(datei)


def _gleicher_inhalt(mappe: Path, inhalt: bytes, abdruck: dict) -> bool:
    """Ist das Modell dieser Mappe genau diese Datei? Im Zweifel ``False``: Dann wird gefragt."""
    modell = projekt.oeffne(mappe)["projekt"].get("modell") or {}
    if not abdruck["summe"] or (modell.get("abdruck") or {}).get("summe") != abdruck["summe"]:
        return False
    if abdruck["art"] == "voll":
        return True
    # GROSSE DATEIEN: Der Abdruck kennt nur Anfang und Ende. Verglichen wird die Datei selbst.
    try:
        with projekt.loese_pfad(modell["pfad"], mappe).open("rb") as datei:
            stelle = 0
            while block := datei.read(1024 * 1024):
                if block != inhalt[stelle:stelle + len(block)]:
                    return False
                stelle += len(block)
            return stelle == len(inhalt)
    except (OSError, KeyError, projekt.ProjektError):
        return False


def _frage(mappe: Path, dateiname: str, fassung: int, abdruck: dict, frei: Path,
           herkunft) -> dict:
    # DAS WICHTIGE ZUERST: Eine ältere Knotenansicht zeigt davon höchstens vier Zeilen.
    satz = (f"Nichts geändert. Entscheide auf der Web-Seite der Visbox: «{dateiname}» gibt es in "
            f"der Mappe «{mappe.name}» schon, mit anderem Inhalt.")
    return {"stand": "frage", "satz": satz, "mappe": mappe, "ersetzt": False, "fassung": fassung,
            "herkunft": herkunft, "abdruck": abdruck["summe"], "neue_mappe": frei.name,
            "art": GLEICHER_NAME, "vorhanden": None}


def _frage_andere_mappe(offen: Path, eltern: Path, dateiname: str, inhalt: bytes, herkunft) -> dict:
    """Die Rückfrage, wenn die offene Mappe anders heisst als die Datei (A1423). ``mappe`` ist die
    offene; ``vorhanden`` die Mappe, die diese Datei bisher als neue Fassung bekommen hätte."""
    abdruck = _abdruck(inhalt)
    namensgleich = _gleichnamige(eltern, dateiname)
    namensgleich = [m for m in namensgleich if m.name.casefold() != offen.name.casefold()]
    vorhanden = next((m for m in namensgleich if _gleicher_inhalt(m, inhalt, abdruck)),
                     next(iter(namensgleich), None))

    def naechste(mappe: Path) -> int:
        return projekt.modellfassung(projekt.oeffne(mappe)["projekt"]) + 1

    neue = (_angefangene_neben(offen, eltern, dateiname, inhalt)
            or _freier_name(eltern, dateiname, offen))
    frage = _frage(offen, dateiname, naechste(offen), abdruck, neue, herkunft)
    return {**frage, "art": ANDERE_MAPPE,
            "satz": f"Nichts geändert. Entscheide auf der Web-Seite der Visbox: Kommt «{dateiname}» "
                    f"in die offene Mappe «{offen.name}» oder in eine neue?",
            "vorhanden": vorhanden and {"mappe": vorhanden, "fassung": naechste(vorhanden)}}


def satz_dateifehler(fehler: OSError) -> str:
    """Warum sich eine Datei nicht ablegen liess, ohne den Pfad, den das Betriebssystem nennt."""
    if fehler.errno in (errno.ENOSPC, errno.EDQUOT):
        return ("Auf dem Heim-PC ist kein Speicherplatz mehr frei. Nichts ist geändert. Schaffe "
                "Platz und lade die Datei noch einmal.")
    return ("Die Datei liess sich am Heim-PC nicht ablegen. Nichts ist geändert. Prüfe dort, ob "
            "der Ordner der Mappen beschreibbar ist.")


def _fehler(satz: str, **mehr) -> dict:
    return {"stand": "fehler", "satz": satz, "mappe": None, "ersetzt": False, **mehr}


def protokolliere(fehler: BaseException) -> None:
    """Die Einzelheiten eines gescheiterten Ladens ins Protokoll (die Fehlerausgabe von Visbox;
    im Dienstbetrieb das Journal) — der Satz für den Menschen nennt sie nicht (A1383)."""
    logging.getLogger(__name__).warning("Laden gescheitert", exc_info=fehler)


def _nennt_pfad(satz: str) -> bool:
    return re.search(r"(?<![\w.])(?:~|\.{1,2}|[A-Za-z]:)?[/\\]\w", satz) is not None


def lade(start_mappe, dateiname, inhalt: bytes, *, melder=None, timeout: float | None = None,
         ersetzbar=None, am_mac: bool = False, antwort: str | None = NEUE_FASSUNG,
         bevorzugt=None, auch_fragen=(), wieder_in=None, offen=None, ziel=None, _starte=None) -> dict:
    """Eine geladene Datei zu einer Mappe machen — neu (90a) oder als neue Fassung (90b).

    Args:
        start_mappe: Die Mappe, mit der der Server gestartet wurde. Die neue Mappe kommt
            in ihren **Elternordner**; ohne Start-Mappe in :func:`mappen_ordner` (90d).
        dateiname: Der Name der Datei, wie der Browser ihn schickt.
        inhalt: Die Bytes.
        melder: Bekommt ``{"schritt": …, "satz": …}`` vor jedem Schritt — für den Knoten. Beim
            Umwandeln einer IFC laufend, mit ``fortschritt: {"fertig", "gesamt"}`` (A1383).
        timeout: Gesamtfrist der Umwandlung; ``None`` ist die Vorgabe des Wegs.
        ersetzbar: Welche Mappen eine neue Fassung bekommen dürfen (:func:`ziel_fuer`);
            ``None`` wie bisher alle mit derselben Datei.
        am_mac: Das Laden kommt aus einer Mappe am Mac (A0261): Die neue Mappe ist dann nur der
            Zwilling am Heim-PC, und der Satz sagt es. Sonst ändert sich nichts.
        antwort: Was gilt, wenn der Name gleich und der Inhalt anders ist (A1339):
            :data:`NEUE_FASSUNG`, :data:`NEUE_MAPPE` oder ``None``, dann wird gefragt.
        bevorzugt: Die offene Mappe. Heissen mehrere gleich, geht es um sie.
        auch_fragen: Mappen, die keine Fassung bekommen dürfen und trotzdem dieselbe Frage auslösen
            (A1379), gleich wie ihr Ordner heisst; ``None`` heisst alle neben der Start-Mappe.
            Mit einer Antwort entsteht dann immer eine eigene Mappe.
        wieder_in: Eine angefangene Mappe (:func:`angefangen`), die mit dieser Datei fertig wird.
            Ohne Angabe wird sie gefunden, wenn dieselbe Datei noch einmal kommt.
        offen: Die Mappe, die der Mensch vor sich hat (A1423). Ginge die Datei an ihr vorbei, wird
            gefragt (nur mit ``antwort=None``); landet das Modell woanders, sagt der Satz, was in ihr
            geblieben ist, und ``vorher`` nennt sie. ``None``: Es ist keine offen.
        ziel: Die Mappe, der die Antwort gilt (A1423), gleich wie sie heisst: Mit
            :data:`NEUE_FASSUNG` bekommt genau sie das Modell, mit :data:`NEUE_MAPPE` entsteht immer
            eine eigene.

    Returns:
        ``{stand, satz, mappe, ersetzt, fassung, herkunft, import, vorher}``. ``stand`` ist
        ``"geladen"``, ``"fehler"`` oder ``"frage"`` (nur mit ``antwort=None``; geändert ist dann
        nichts, ``neue_mappe`` nennt den freien Namen); ``mappe`` der Pfad der Mappe (oder ``None``).
        **Eine Datei, die nicht durchkommt, wirft nicht** — sie ist ein Befund, und ihr
        Satz steht in ``satz``. Eine neu angelegte Mappe wird dann wieder entfernt: Eine
        leere Mappe, die nur eine Absage enthält, sähe neben den anderen aus wie eine
        Arbeit.

    Raises:
        ModellLadenError: der Dateiname taugt nicht, die Datei ist zu gross.
    """
    dateiname = pruefe_dateiname(dateiname)
    if len(inhalt) > GROESSTE_DATEI_BYTE:
        raise ModellLadenError(
            f"Die Datei ist zu gross — angenommen werden Modelle bis "
            f"{GROESSTE_DATEI_BYTE // (1024 * 1024)} MB.")
    endung = Path(dateiname).suffix.lower()
    herkunft = herkunft_von(dateiname)

    if endung in GESCHLOSSENE_FORMATE:
        return _fehler(GESCHLOSSENE_FORMATE[endung], herkunft=herkunft)
    if not importeur.kann_importieren(endung):
        return _fehler(
            f"Für {endung} hat Visbox keinen Weg. Es kommen herein: "
            f"{', '.join(anzeige_formate())}. Die meisten CAD-Programme können IFC oder "
            f"glTF (.glb) ausgeben.", herkunft=herkunft)
    if not inhalt:
        return _fehler("Die Datei ist leer.", herkunft=herkunft)
    satz = _durchgereicht_untauglich(endung, inhalt)
    if satz:
        return _fehler(satz, herkunft=herkunft)

    # 90a: neben die Start-Mappe; 90d: ohne Start-Mappe in den festen Rückfall-Ordner.
    if start_mappe:
        eltern = Path(start_mappe).resolve().parent
    else:
        eltern = mappen_ordner()
        try:
            eltern.mkdir(parents=True, exist_ok=True)
        except OSError as fehler:
            return _fehler(importeur.satz_zum_fehlschlag(dateiname, fehler), herkunft=herkunft)
    offen = Path(offen).resolve() if offen and _ist_mappe(Path(offen)) else None
    if offen and antwort is None and _liegt_daneben(offen, eltern, dateiname):
        return _frage_andere_mappe(offen, eltern, dateiname, inhalt, herkunft)
    mappe, ersetzen = ziel_fuer(eltern, dateiname, ersetzbar=ersetzbar)
    gewaehlt = wieder_in
    if wieder_in is None and not ersetzen:
        wieder_in = _angefangene_mappe(eltern, dateiname, inhalt)
    gleich = False
    # EINE FASSUNG FUER DEN MAC, HIER EINE EIGENE MAPPE (A1379): Der Satz darf dann nicht sagen, am
    # Mac bleibe alles, wie es ist.
    fuer_den_mac = am_mac and not ersetzen and ersetzbar is not None and antwort == NEUE_FASSUNG
    fragen = [] if ersetzen or antwort is not None else _zu_fragen(eltern, dateiname, auch_fragen)
    if ziel is not None:
        mappe, ersetzen = (Path(ziel), True) if antwort == NEUE_FASSUNG else (
            _freier_name(eltern, dateiname, Path(ziel)), False)
        gleich = ersetzen and _gleicher_inhalt(mappe, inhalt, _abdruck(inhalt))
        # EINE ANGEFANGENE (A1406) wird nur fertig, wo eine neue Mappe verlangt ist.
        wieder_in = None if ersetzen else _angefangene_neben(Path(ziel), eltern, dateiname, inhalt)
    elif ersetzen or fragen:
        abdruck = _abdruck(inhalt)
        namensgleich = fragen or _gleichnamige(eltern, dateiname, ersetzbar)
        inhaltsgleich = [m for m in namensgleich if _gleicher_inhalt(m, inhalt, abdruck)]
        # DIE MAPPE, DIE DIESE DATEI SCHON TRAEGT, geht vor; sonst die offene, sonst die erste.
        # Ist keine zu ersetzen, zählt umgekehrt jede ANDERE (A1379): Welche der Mac meint, weiss hier
        # niemand, und in seiner Mappe kann das andere Haus liegen.
        if fragen and len(inhaltsgleich) < len(fragen):
            namensgleich = [m for m in fragen if m not in inhaltsgleich]
            inhaltsgleich = []
        wahl = inhaltsgleich or namensgleich
        erste_wahl = Path(bevorzugt).resolve() if bevorzugt else None
        gemeint = next((m for m in wahl if m.resolve() == erste_wahl), wahl[0])
        if not inhaltsgleich and antwort is None:
            return _frage(gemeint, dateiname,
                          projekt.modellfassung(projekt.oeffne(gemeint)["projekt"]) + 1, abdruck,
                          _freier_name(eltern, dateiname), herkunft)
        if ersetzen:
            mappe, gleich = gemeint, bool(inhaltsgleich)
        if ersetzen and not gleich and antwort == NEUE_MAPPE:
            mappe, ersetzen = _freier_name(eltern, dateiname), False
    sperre = None
    if ersetzen or wieder_in is not None:
        # VOR DEM ERSTEN SCHREIBEN, auch vor der Sperre: Eine fremde Mappe kann hinauszeigen (A1586).
        try:
            arbeitsgang.pruefe_modellablage(mappe if ersetzen else wieder_in)
        except arbeitsgang.ArbeitsgangError as fehler:
            return _fehler(str(fehler), herkunft=herkunft)
    if wieder_in is not None:
        # NOCH EINMAL NACHSEHEN, jetzt mit der Sperre: Eine andere Visbox kann eben begonnen haben oder fertig sein.
        sperre = _halte(Path(wieder_in) / QUELLORDNER / "f1")
        if sperre is False or (Path(wieder_in) / projekt.PROJEKTDATEI).exists():
            if sperre:
                os.close(sperre)
            if gewaehlt is not None:
                return _fehler("Diese Mappe lädt gerade eine andere Visbox, oder sie ist eben fertig geworden. "
                               "Öffne sie in ein paar Minuten noch einmal.", herkunft=herkunft)
            wieder_in = sperre = None
        else:
            mappe, ersetzen = Path(wieder_in), False
    fassung = (projekt.modellfassung(projekt.oeffne(mappe)["projekt"]) + 1) if ersetzen else 1
    neu_angelegt = False
    ablage: Path | None = None
    quellen_da = os.path.lexists(mappe / QUELLORDNER)
    vorher = {} if wieder_in is None else {p.name: _spur(p) for p in mappe.iterdir()}
    beiseite: dict[Path, Path] = {}
    bleibt = ""
    geschrieben: dict[Path, tuple | None] = {}
    fremd: list[tuple | None] = []

    def raeume() -> str:
        return raeume_eigenes() + _lege_zurueck(beiseite)

    def raeume_eigenes() -> str:
        """Nur, was dieser Versuch selbst geschrieben hat (A1435, A1406), und nichts, sobald in der Mappe die
        Projektdatei eines anderen liegt. Beim erneuten Laden bleibt die Quelldatei. Bleibt darum eine neue
        Mappe liegen, kommt der Satz dazu zurück (A1496: immer, auch wenn sie leer oder schon fertig ist)."""
        if ersetzen and ablage and _zeigt_auf(mappe, ablage):    # die Mappe braucht sie schon (A1445)
            return (f" Ob die neue Fassung in der Mappe «{mappe.name}» schon gilt, ist nicht sicher. Öffne die Mappe "
                    f"und sieh nach.")
        weg = [d for d, spur in geschrieben.items() if spur and _spur(d) == spur]
        if not ersetzen:
            projektdatei = mappe / projekt.PROJEKTDATEI
            if projektdatei.exists() and projektdatei not in weg:
                if ablage and _fertig_mit(mappe, ablage / dateiname):      # das Speichern meldete einen Fehler
                    return (f" Die Mappe «{mappe.name}» ist trotzdem fertig geworden und bleibt. Öffne sie und "
                            f"sieh nach, ob alles da ist.")
                return liegt(projektdatei) if neu_angelegt or wieder_in else ""
            weg += _vom_umwandler(mappe, vorher, fremd) if ablage else []
            offen = {mappe / "modell.glb", mappe / "modell_import.json"} - set(weg)
            if wieder_in is not None or any(d.exists() for d in offen):
                weg = [d for d in weg if d.parent == mappe]      # die Quelldatei bleibt, es lässt sich nachholen
        for datei in weg:
            _still(datei.unlink)
        if wieder_in is None:
            quellen = [mappe / QUELLORDNER] if ablage or neu_angelegt or (ersetzen and not quellen_da) else []
            for ordner in [*([ablage] if ablage else []), *quellen, *([mappe] if neu_angelegt else [])]:
                _still(ordner.rmdir)                             # nur, wenn sonst nichts darin liegt
        ort = mappe if neu_angelegt else ablage if ersetzen else None
        if ort is None or not ort.exists():
            return ""
        reste = sorted((p for p in ort.rglob("*") if p.is_file() and p.name not in _VOM_DATEIMANAGER
                        and (p not in geschrieben or _spur(p) != geschrieben[p])), key=lambda p: p.name)
        if reste:
            return liegt(reste[0])
        return f" Die Mappe «{mappe.name}» bleibt liegen. Ein fertiges Modell ist nicht darin." if neu_angelegt else ""

    def liegt(datei: Path) -> str:
        was = (f"In der Mappe «{mappe.name}» bleibt «{datei.name}» liegen. Ob" if ersetzen else
               f"Die Mappe «{mappe.name}» bleibt liegen: Darin ist «{datei.name}», und ob")
        return f" {was} das von Visbox stammt, ist nicht sicher."

    def melde(schritt: str, satz: str, **mehr) -> None:
        if melder is not None:
            try:
                melder({"schritt": schritt, "satz": satz, **mehr})
            except Exception:                      # noqa: BLE001 — ein Melder haelt nichts an
                pass

    def schritte(ereignis: dict) -> None:
        if ereignis.get("schritt") == "umwandeln":
            melde("umwandeln", "IFC wird gelesen — Bauteile und Räume, das dauert länger."
                  if endung == ".ifc" else "Das Modell wird übernommen …"
                  if importeur.weg_fuer_endung(endung) == importeur.WEG_DURCHGEREICHT
                  else "Das Modell wird umgewandelt …")
        elif ereignis.get("schritt") == "raeume":
            melde("raeume", "Die Räume der IFC werden gelesen …")

    def umwandlung(stand: dict) -> None:
        if stand["phase"] == "schreiben" and not fremd:
            # Die Meldung kommt einen Augenblick nach dem Beginn an: Eine eben entstandene glb ist die eigene.
            spur = _spur(mappe / "modell.glb")
            fremd.append(spur if spur and spur[1] < time.time_ns() - 10**9 else None)
        fertig, gesamt = stand["fertig"], stand["gesamt"]
        if stand["phase"] == "bauteile" and gesamt:
            melde("umwandeln", f"IFC wird umgewandelt: {fertig} von {gesamt} Bauteilen fertig.",
                  fortschritt={"fertig": fertig, "gesamt": gesamt})
        elif stand["phase"] == "oeffnen":
            melde("umwandeln", "Die IFC-Datei wird geöffnet; bei einer grossen Datei dauert das "
                               "Minuten …")
        elif stand["phase"] == "schreiben":
            melde("umwandeln", "Alle Bauteile sind umgewandelt, das Modell wird geschrieben; "
                               "bei einer grossen Datei dauert das Minuten …")

    beginn = time.monotonic()
    melde("ablegen", "Die Datei wird in die Mappe gelegt …")
    im_gang = None
    try:
        mappe.parent.mkdir(parents=True, exist_ok=True)
        while not ersetzen and wieder_in is None and not neu_angelegt:
            try:
                mappe.mkdir()
                neu_angelegt = True
            except FileExistsError:                 # eine andere Visbox war schneller
                frei = _freier_name(eltern, dateiname, ziel and Path(ziel))
                if frei == mappe:                   # ein Verweis ins Leere: Das Anlegen nennt gleich den Grund
                    break
                mappe = frei
        ablage = (arbeitsgang.neuer_ordner(mappe / QUELLORDNER, f"f{fassung}") if wieder_in is None
                  else mappe / QUELLORDNER / f"f{fassung}")
        if wieder_in is None:
            sperre = _halte(ablage)
        else:
            _lege_beiseite(mappe, beiseite)
        im_gang = mappe.resolve()
        _IM_GANG.add(im_gang)
        quelle = ablage / dateiname
        if wieder_in is None or not quelle.exists():
            teil = ablage / _teilname(dateiname)
            try:
                teil.write_bytes(inhalt)
            finally:
                geschrieben[teil] = _spur(teil)
            teil.replace(quelle)
            geschrieben[quelle] = _spur(quelle)
        with seams.aufsicht(umwandlung):
            if ersetzen:
                ergebnis = arbeitsgang.ersetze_modell(mappe, quelle, timeout=timeout,
                                                      melder=schritte, _starte=_starte)
                angenommen = ergebnis["ersetzt"]
            else:
                ergebnis = arbeitsgang.lege_an(mappe, quelle, name=mappe.name, timeout=timeout,
                                               melder=schritte, _starte=_starte)
                angenommen = ergebnis["import_bericht"]["status"] == "ok"
                geschrieben[mappe / projekt.PROJEKTDATEI] = _spur(mappe / projekt.PROJEKTDATEI)
        # EIN WEG, DER «FERTIG» SAGT UND IM EIGENEN BERICHT «FEHLER»: nicht angenommen.
        # (Nur bei einer neuen Mappe: eine ersetzte ist dann schon geschrieben, und ihr
        # die Datei unter den Fuessen wegzuziehen, waere schlimmer.)
        innen = (ergebnis["import_bericht"].get("bericht") or {}).get("status")
        verworfen = angenommen and not ersetzen and innen not in (None, "ok")
        if verworfen or not angenommen:
            bleibt = raeume()                       # solange die Sperre noch hält
        elif wieder_in is not None:
            try:
                bleibt = _raeume_beiseite(mappe)
            except OSError:                         # das Modell ist da; was danebenliegt, bleibt
                pass
    except (arbeitsgang.ArbeitsgangError, projekt.ProjektError) as fehler:
        bleibt = raeume()
        protokolliere(fehler)
        satz = str(fehler).replace(str(mappe), f"«{mappe.name}»")
        return _fehler((importeur.SATZ_UNERWARTET if _nennt_pfad(satz) else satz) + bleibt,
                       herkunft=herkunft)
    except (importeur.ImporteurError, seams.SeamError, OSError, UnicodeError,
            subprocess.SubprocessError) as fehler:
        # A1292: derselbe Satz wie bei «Anlegen» (A1196), auch bei Fristablauf (dort blieb die
        # halbe Mappe liegen). UnicodeError: eine Ausgabe des Werkzeugs, die kein UTF-8 ist.
        bleibt = raeume()
        protokolliere(fehler)
        if isinstance(fehler, OSError) and fehler.errno in (errno.ENOSPC, errno.EDQUOT):
            satz = satz_dateifehler(fehler)                                           # A1339: volle Platte
            return _fehler((satz.replace(" Nichts ist geändert.", "") if bleibt else satz) + bleibt,
                           herkunft=herkunft)
        satz = importeur.satz_zum_fehlschlag(dateiname, fehler)
        if importeur.NEU_AUSGEBEN.split(":")[0] not in satz:
            satz = f"{satz}. {importeur.NEU_AUSGEBEN}"
        return _fehler(satz + bleibt, herkunft=herkunft)
    finally:
        _IM_GANG.discard(im_gang)
        if sperre:
            os.close(sperre)

    if verworfen:
        return _fehler(str((ergebnis["import_bericht"].get("bericht") or {}).get("error")
                           or "Die Umwandlung hat kein Modell ergeben.") + bleibt, herkunft=herkunft)
    if not angenommen:
        bericht = ergebnis["import_bericht"]
        satz = " ".join(t for t in (bericht.get("grund"), bericht.get("naechster_schritt")) if t)
        return _fehler((satz or "Die Datei kam nicht durch.") + bleibt, herkunft=herkunft)

    # NUR DIE INHALTSGLEICHE VORIGE RAEUMEN (A1339); jede andere Fassung bleibt liegen.
    if gleich:
        # DIESELBE DATEI: Was an der vorigen Fassung geprüft wurde, gilt auch für diese.
        try:
            p = projekt.oeffne(mappe)["projekt"]
            vorige = p["modell_fassungen"][-1]
            vorige["gleicher_inhalt_wie_die_naechste"] = True
            alt = projekt.loese_pfad(vorige["pfad"], mappe).resolve()
            # GERÄUMT WIRD NUR DIE DATEI, und nur, wenn sie wirklich gleich ist (A1435): Eine von
            # Hand ersetzte trägt noch den alten Abdruck. Der Verlauf zeigt danach auf die neue.
            doppelt = (alt.is_relative_to((mappe / QUELLORDNER).resolve()) and alt.is_file()
                       and alt != quelle.resolve() and alt.read_bytes() == inhalt)
            if doppelt:
                for v in p["modell_fassungen"]:
                    if v.get("pfad") and projekt.loese_pfad(v["pfad"], mappe).resolve() == alt:
                        v["pfad"] = projekt.pfad_fuer_die_mappe(quelle, mappe)
            projekt.speichere(p, mappe)
            if doppelt:
                alt.unlink()
                alt.parent.rmdir()              # nur, wenn sonst nichts darin liegt
        except (projekt.ProjektError, OSError, KeyError, IndexError):
            pass                       # ohne den Vermerk gelten die Urteile nicht, das ist sicher
    satz = (f"Neue Fassung {fassung} in der Mappe «{mappe.name}» — Bilder und Skizzen "
            f"bleiben." if ersetzen
            else f"Neue Fassung für die Mappe am Mac. Am Heim-PC liegt sie als eigene Mappe "
                 f"«{mappe.name}»." if fuer_den_mac
            else f"Mappe «{mappe.name}» am Heim-PC angelegt — am Mac bleibt alles, wie es ist."
            if am_mac else f"Mappe «{mappe.name}» angelegt.")
    andere = offen if offen and offen != mappe.resolve() and _ist_mappe(offen) else None
    if andere:
        satz = (f"{satz} Die Mappe «{andere.name}» ist unverändert." if ersetzen else
                f"{satz} Bilder und Skizzen bleiben in der Mappe «{andere.name}».")
        satz += (f" Wieder öffnen: auf der Visbox-Seite oben im Feld den Ordner von «{andere.name}» "
                 f"eintragen und «Öffnen» klicken, danach die Knotenansicht neu laden.")
    return {
        "stand": "geladen",
        "satz": " ".join([satz + bleibt, *_import_hinweise(ergebnis["import_bericht"])]),
        "mappe": mappe,
        "ersetzt": ersetzen,
        "fassung": fassung,
        "herkunft": herkunft,
        "dauer_s": round(time.monotonic() - beginn, 1),
        "import": ergebnis["projekt"].get("import"),
        "vorher": andere,
    }


def _import_hinweise(bericht: dict) -> list[str]:
    """Was der Import zu sagen hat, für den Satz nach dem Laden (A1209): Die Knotenansicht zeigt
    nur diesen Satz, was hier fehlt, sieht dort niemand.

    Der Knoten zeigt den Anfang, der Hinweis beim Überfahren alles. Darum steht vorne, was fehlt
    («ACHTUNG»), dann was die Umwandlung meldet, zuletzt was schon der Blick auf die Datei ergab.
    """
    gemeldet = [str(h) for h in (bericht.get("bericht") or {}).get("warnungen") or ()]
    alle = dict.fromkeys(str(h).strip() for h in bericht.get("hinweise") or () if str(h).strip())
    if bericht.get("weg") == importeur.WEG_DURCHGEREICHT:    # nichts umgewandelt, nichts verloren
        alle = [h for h in alle if h.startswith("ACHTUNG")]
    geordnet = sorted(alle, key=lambda h: (not h.startswith("ACHTUNG"), h not in gemeldet))
    return [h if h.endswith((".", "!", "?", ")", "»")) else f"{h}." for h in geordnet]


def _durchgereicht_untauglich(endung: str, inhalt: bytes) -> str | None:
    """Ein glb/glTF wird **nicht umgewandelt** (``importeur.WEG_DURCHGEREICHT``) — also prüft
    hier niemand ausser uns, ob es überhaupt eines ist. Ohne diesen Blick entstünde aus einer
    Textdatei namens ``haus.glb`` eine Mappe, deren Modell sich nicht zeigen lässt.

    Und ein ``.gltf`` mit **getrennten Dateien** (``.bin``, Bilder) kommt als einzelne Datei
    nicht vollständig an — die anderen liegen beim Menschen und nicht hier.
    """
    if endung == ".glb" and inhalt[:4] != b"glTF":
        return ("Die Datei heisst .glb, ist aber keine glb (sie beginnt nicht mit «glTF»). "
                "Aus dem Programm, das sie geschrieben hat, noch einmal als glTF 2.0 (.glb) "
                "ausgeben.")
    if endung == ".glb":
        satz = einlass.satz_fremde_verweise(inhalt, name="Die Datei", ordner=mappen_ordner() / "neu")
        return satz and f"{satz} {einlass.NEU_MIT_BILDERN}"
    if endung == ".gltf":
        try:
            js = json.loads(inhalt.decode("utf-8"))
        except (UnicodeDecodeError, ValueError, RecursionError):
            return "Die Datei heisst .gltf, ist aber kein glTF (kein lesbarer Text)."
        if not isinstance(js, dict) or "asset" not in js:
            return "Die Datei heisst .gltf, ist aber kein glTF (es fehlt die Angabe «asset»)."
        fremd = einlass._gltf_verweise(inhalt)
        if fremd:
            return (f"Diese glTF-Datei verweist auf {len(fremd)} weitere Datei(en) "
                    f"(etwa «{fremd[0]}»), die nicht mitkommen. Als eine Datei ausgeben: "
                    f"glTF 2.0 binär (.glb).")
    return None


def _zeigt_auf(mappe: Path, ordner: Path) -> bool:
    """Liegt das Modell der Mappe in ``ordner``? Lässt sie sich nicht lesen, gilt es als ja."""
    try:
        pfad = projekt.oeffne(mappe)["projekt"]["modell"]["pfad"]
        return projekt.loese_pfad(pfad, mappe).resolve().is_relative_to(ordner.resolve())
    except (projekt.ProjektError, OSError, KeyError, TypeError):
        return True


def _fertig_mit(mappe: Path, quelle: Path) -> bool:
    """Ist die Mappe gespeichert, mit einem Modell aus genau dieser Quelldatei? Unlesbar gilt als nein."""
    try:
        p = projekt.oeffne(mappe)["projekt"]
        return (p["import"]["status"] == "ok"
                and projekt.loese_pfad(p["modell"]["pfad"], mappe).resolve() == quelle.resolve())
    except (projekt.ProjektError, OSError, KeyError, TypeError):
        return False


def _still(tu) -> None:
    try:
        tu()
    except OSError:
        pass
