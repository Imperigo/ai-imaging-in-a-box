"""Die Vorführkette eines Projekts in einem Befehl: ``visbox --kette MAPPE`` (A1212).

Modell öffnen, je Standpunkt eine Variantenreihe samt Urteil rechnen, den Bericht als PDF
schreiben. Ohne Rückfrage; beim ersten Fehler endet der Lauf mit dem Schritt und dem Grund.

**Kein zweiter Rechenweg.** Gerechnet und geurteilt wird mit :func:`aiimaging.arbeitsgang.rechne`,
dem Weg von «Rechnen» auf der Fläche; der Bericht kommt aus :func:`aiimaging.bericht_pdf.erzeuge`.
Der Abholer legt seine Bilder neben die Mappe, der Bericht liest aber nur die Mappe, darum geht
die Kette nicht über ihn. Seine Umrechnung der Kameraknoten (``kosmo_szene``, ``abholer``) benutzt sie.

**Woher die Standpunkte kommen** (:func:`standpunkte`), die erste Quelle mit einem Fund gilt:

1. von Hand gesetzt am Knoten «Kamera» (Reiter «Manuell» und «Blick»), wenn er am Render hängt;
2. Richtungen, die an diesem Knoten eingestellt sind (Reiter «Auto»);
3. der Standpunkt in den Einstellungen der Mappe und die gesetzten Blicke ihrer Bilder;
4. sonst die drei Richtungen, die der Heim-PC ohne Angabe rechnet.

**Das Protokoll** (:data:`PROTOKOLLDATEI` in der Mappe) wächst mit jedem Lauf hinten an. Jede Zeile
gehört zu einem Schritt oder einem Bild und nennt Beginn (UTC), Dauer und Ergebnis. Namen und
Plattenpfade stehen keine darin (Regel 3), damit man es zitieren kann.
"""
from __future__ import annotations

import json
import os
import re
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

from aiimaging import (abholer, arbeitsgang, assistent, auftrag, bericht_pdf, haustreue, kette, knotenweg,
                       kosmo_szene,
                       projekt)
from aiimaging.graph import ArtefaktCache, GraphError

PROTOKOLLDATEI = "kettenprotokoll.txt"
VORGABE_VARIANTEN = 3
#: Ausgang nach Strg+C oder einem Beende-Signal, wie beim Selbsttest.
AUSGANG_ABGEBROCHEN = 130

#: Was zusammen den Standpunkt festlegt. Jede Angabe, die ein Standpunkt nicht nennt, geht als
#: ``None`` mit, sonst mischte sich der Standpunkt aus den Einstellungen der Mappe hinein.
_FELDER = tuple(f for f in projekt.STANDPUNKT_FELDER_BILD if f != "rahmung") + ("abstand_fest_m", "shift_y")

_VON = {"n": "Norden", "e": "Osten", "s": "Süden", "w": "Westen"}


class KettenlaufError(ValueError):
    """Ein Schritt der Vorführkette ist gescheitert; der Text ist für einen Menschen."""


# ------------------------------------------------------------------------------- Standpunkte

def _richtung(kuerzel) -> str:
    if kuerzel in _VON:
        return f"von {_VON[kuerzel]}"
    return f"aus {knotenweg.RICHTUNGSNAMEN.get(kuerzel, (str(kuerzel), ''))[0]}"


def _kameraknoten(wurzel) -> list[dict]:
    """Die Einstellungen der Kameraknoten, die an einem Render hängen."""
    gelesen = knotenweg.lies_graph(wurzel)
    if gelesen["satz"]:
        raise KettenlaufError(gelesen["satz"] + " Darin können deine Standpunkte stehen, darum rechnet die "
                              "Kette nicht mit anderen weiter. Nächster Schritt: die Knotenansicht dieser "
                              "Mappe öffnen und den Kameraknoten neu setzen.")
    aus = []
    for g in gelesen["graphen"]:
        nach_id = {n.get("id"): n for n in g["nodes"] if isinstance(n, dict)}
        for e in g["edges"]:
            if not isinstance(e, dict) or e.get("toPort") != "kameras":
                continue
            knoten = nach_id.get(e.get("from")) or {}
            if knoten.get("typ") == "kamera":
                params = knoten.get("params")
                aus.append(params if isinstance(params, dict) else {})
    return aus


def _json(text):
    try:
        return json.loads(text) if isinstance(text, str) and text.strip() else None
    except ValueError:
        return None


def _gesetzte_am_knoten(params: dict) -> list[dict]:
    """«Manuell» und «Blick»: feste Standpunkte, umgerechnet wie eine mitgesandte Kamera im Auftrag."""
    art = params.get("art")
    if art == "manuell":
        specs = _json(params.get("kameras"))
    elif art == "blick":
        specs = [_json(params.get("blickKamera"))]
    else:
        return []
    if not isinstance(specs, list) or not specs:
        raise KettenlaufError("Am Knoten «Kamera» ist kein Standpunkt gesetzt. Nächster Schritt: dort einen "
                              "Blick wählen oder Standpunkte setzen.")
    aus = []
    for nr, spec in enumerate(specs, start=1):
        try:
            if not isinstance(spec, dict) or "fov" not in spec:
                raise ValueError("Auge, Blickpunkt oder Bildwinkel fehlen")
            if spec.get("position") == spec.get("target"):
                raise ValueError("Auge und Blickpunkt sind derselbe Punkt")
            k = abholer.senkrecht_gestellt(kosmo_szene.spec_zu_kamera({
                "name": None, "position": spec.get("position"), "target": spec.get("target"), "fov": spec["fov"],
                "up_axis": kosmo_szene.HOCHACHSE_GLTF,
                "perspektive": "frei" if params.get("perspektive") == "frei" else "senkrecht"}))
        except (ValueError, TypeError) as fehler:
            raise KettenlaufError(f"Der Standpunkt {nr} am Knoten «Kamera» ist nicht lesbar ({fehler}). "
                                  "Nächster Schritt: ihn dort neu setzen.") from fehler
        aus.append({"auge": list(k["auge"]), "blick_auf": list(k["blick_auf"]),
                    "brennweite": k["brennweite_mm"], "shift_y": k.get("shift_y")})
    return aus


def _richtungen_am_knoten(params: dict) -> list[dict]:
    """«Auto»: gelesen wie auf der Fläche (``kameraAutoAusParams``), geprüft wie ``cameras_auto`` im Auftrag.

    Wie dort fällt weg, was ausserhalb der Spanne liegt; dafür gilt die Vorgabe des Heim-PCs.
    """
    from aiimaging.kameras import RICHTUNGSFOLGE

    def zahl(feld, von, bis):
        w = params.get(feld)
        return w if isinstance(w, (int, float)) and not isinstance(w, bool) and von <= w <= bis else None
    gewaehlt = _json(params.get("richtungen"))
    gewaehlt = gewaehlt if isinstance(gewaehlt, list) else []
    fuellt, meter = zahl("fuellt", 0.2, 0.95), zahl("abstandM", 2, 2000)
    abstand = ({"art": "fest", "meter": meter} if params.get("abstandArt") == "fest" and meter is not None
               else {"art": "auto", "fuellt": fuellt} if fuellt is not None else None)
    maengel: list = []
    auto = kosmo_szene.kameras_auto_aus_szene({
        "richtungen": ([r for r in RICHTUNGSFOLGE if r in gewaehlt] or list(abholer.AUTO_RICHTUNGEN))[
            :kosmo_szene.KAMERAS_AUTO_HOECHSTENS],
        "augenhoehe_m": zahl("augenhoehe", 0.5, 50), "abstand": abstand,
        "brennweite_mm": next((b for b in kosmo_szene.KAMERAS_AUTO_BRENNWEITEN if b == params.get("brennweite")), None),
        "perspektive": params.get("perspektive") if params.get("perspektive") in kosmo_szene.PERSPEKTIVEN else None,
    }, maengel=maengel)
    if maengel:
        raise KettenlaufError("Die Richtungen am Knoten «Kamera» stimmen nicht: " + " ".join(maengel))
    w = abholer.kamerawerte_des_auftrags({"kameras_auto": auto}, auto_richtungen=(), brennweite_mm=None,
                                         kamera_modus=None, deckungsgrad=None, augenhoehe=None)
    return [{"kamera": r, "kamera_modus": w["kamera_modus"], "brennweite": w["brennweite_mm"],
             "deckungsgrad": w["deckungsgrad"], "augenhoehe": w["augenhoehe"],
             "abstand_fest_m": w["abstand_fest_m"]} for r in w["richtungen"]]


def standpunkte(p: dict, wurzel) -> tuple[str, list[dict]]:
    """``(woher, [{name, angaben}])``: alle Standpunkte der Mappe, jeder einmal.

    ``angaben`` nennt jedes Feld aus :data:`_FELDER`, das Ungesagte mit ``None``. Die Reihenfolge ist
    bei jedem Lauf dieselbe, auch wenn der Lauf davor neue Bilder in die Mappe gelegt hat.
    """
    knoten = _kameraknoten(wurzel)
    woher, funde = "von Hand gesetzt am Kameraknoten", [a for k in knoten for a in _gesetzte_am_knoten(k)]
    if not funde:
        woher = "Richtungen am Kameraknoten"
        # Ein unberührter Auto-Knoten steht in jedem neuen Graphen; er ist keine Wahl.
        funde = [a for k in knoten if k.get("art") == "auto" and set(k) - {"art"} for a in _richtungen_am_knoten(k)]
    if not funde:
        woher = "Einstellungen und Bilder der Mappe"
        e = p.get("einstellungen") or {}
        if any(e.get(f) for f in arbeitsgang.STANDPUNKT_ANGABEN):
            funde.append({f: e.get(f) for f in _FELDER})
        blicke = knotenweg.blicke_der_mappe(p, hoechstens=len(p.get("bilder") or []))
        # Der Blick eines Bildes nennt nur Auge, Ziel und Brennweite. Trägt der Standpunkt der Einstellungen
        # mehr (Objektiv-Shift), sähe er sonst nach dem ersten Lauf wie ein zweiter Standpunkt aus.
        eigene = {_marke(_nur_blick(f)) for f in funde}
        # Der älteste zuerst: Die Bilder dieses Laufs sind immer die jüngsten.
        funde += [f for f in ({"auge": b["auge"], "blick_auf": b["blick_auf"], "brennweite": b["brennweite_mm"]}
                              for b in reversed(blicke)) if _marke(_nur_blick(f)) not in eigene]
    if not funde:
        woher = "keiner gesetzt, darum die drei Richtungen der Vorgabe"
        gross = ({"rahmung": kette.RAHMUNG_HAUS}
                 if arbeitsgang.vorgabe_stellt_haus_gross(p.get("einstellungen") or {}) else {})
        funde = [{"kamera": r, **gross} for r in abholer.AUTO_RICHTUNGEN]
    aus, gesehen = [], set()
    for f in funde:
        angaben = {n: f.get(n) for n in _FELDER}
        if f.get("rahmung") == kette.RAHMUNG_HAUS:
            angaben["rahmung"] = f["rahmung"]
        marke = _marke(angaben)
        if marke in gesehen:
            continue
        gesehen.add(marke)
        aus.append({"name": _richtung(angaben["kamera"]) if angaben["kamera"] else
                    "innen" if angaben["innenraum"] else "von Hand gesetzt", "angaben": angaben})
    return woher, aus


def _nur_blick(fund: dict) -> dict:
    return {n: fund.get(n) if n in ("auge", "blick_auf", "brennweite") else None for n in _FELDER}


def _marke(angaben: dict) -> str:
    """Woran man denselben Standpunkt erkennt: auf den Millimeter, die fehlende Brennweite als Vorgabe."""
    from aiimaging.kameras import BRENNWEITE_MM
    a = dict(angaben)
    if a["auge"] and a["brennweite"] is None:
        a["brennweite"] = BRENNWEITE_MM

    def rund(w):
        if isinstance(w, (list, tuple)):
            return [rund(x) for x in w]
        return round(float(w), 3) if isinstance(w, (int, float)) and not isinstance(w, bool) else w
    return json.dumps({k: rund(v) for k, v in a.items()}, sort_keys=True, default=str)


# --------------------------------------------------------------------------------- Protokoll

def _einzeilig(text, wurzel: Path) -> str:
    """Ein Satz als eine Zeile, ohne Plattenpfade und ohne das Trennzeichen des Protokolls."""
    text = str(text)
    for ort in sorted({str(wurzel), str(wurzel.absolute()), str(wurzel.resolve())}, key=len, reverse=True):
        if len(ort) > 1:
            text = text.replace(ort, "Mappe")
    text = auftrag.ohne_kennungen(text)[0]
    text = re.sub(r"(?<![\w.:/])(?:~|[A-Za-z]:)?[/\\](?:[^\s/\\'\"«»|]+[/\\])+", "", text)
    return " ".join("".join(z if z.isprintable() else " " for z in text).replace("|", "/").split())


class _Protokoll:
    """Eine Zeile je Schritt und je Bild, sofort auf der Platte. Hält die Mappe für diese Kette besetzt."""

    def __init__(self, wurzel: Path):
        self.wurzel = wurzel
        self.datei = projekt.oeffne_zum_anhaengen(wurzel, PROTOKOLLDATEI)
        try:
            self._besetze()
            self.datei.seek(0)
            alt = self.datei.read()
            self.lauf = 1 + max((int(n) for n in re.findall(r"^Lauf (\d{1,9}) \|", alt, re.M)), default=0)
            if alt and not alt.endswith("\n"):      # ein Stromausfall mitten in der letzten Zeile
                self.datei.write("\n")
        except BaseException:
            self.datei.close()
            raise

    def _besetze(self) -> None:
        try:
            import fcntl
        except ImportError:                         # Windows: dort sperrt nur arbeitsgang je Schritt
            return
        try:
            fcntl.flock(self.datei, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise KettenlaufError("In dieser Mappe läuft schon eine Vorführkette. Nächster Schritt: warten, bis "
                                  "sie fertig ist.") from None
        except OSError:                             # ein Laufwerk ohne Sperren
            pass

    def zeile(self, wer: str, beginn: datetime, dauer: float, ergebnis: str, was: str) -> None:
        self.datei.write(" | ".join((f"Lauf {self.lauf}", wer, beginn.strftime("%Y-%m-%dT%H:%M:%SZ"),
                                     f"{max(0.0, dauer):.1f} s", ergebnis, _einzeilig(was, self.wurzel))) + "\n")
        self.datei.flush()
        os.fsync(self.datei.fileno())

    def zu(self) -> None:
        self.datei.close()


# -------------------------------------------------------------------------------------- Lauf

def _sag(text: str) -> None:
    """Auf den Bildschirm, wenn es einen gibt. Ein geschlossenes Fenster hält keine Rechnung an."""
    try:
        print(text, flush=True)
    except (OSError, ValueError):
        pass


def _wort(eintrag: dict) -> str:
    """Das Urteil im Terminal und im Protokoll. Gemessen ohne Urteil heisst auch hier nicht «nicht gemessen»."""
    wort = bericht_pdf._urteilswort(eintrag)
    return {bericht_pdf.BESTANDEN: "bestanden", bericht_pdf.DURCHGEFALLEN: "nicht bestanden"}.get(wort, wort)


def _mehrzahl(n: int, eins: str, viele: str) -> str:
    return f"{n} {eins if n == 1 else viele}"


#: So heisst ein Eintrag, den die Kette angelegt hat: :func:`aiimaging.graph.inhalts_hash`.
_EIGENER_EINTRAG = re.compile(r"[0-9a-f]{64}")


class _NeuerSpeicher(ArtefaktCache):
    """Der Speicher für ``--neu``: Er kennt nur, was dieser Lauf rechnete, und führt den der Mappe nach.

    Die Rechnung überschreibt die Bilddateien der Mappe. Darum fällt dort jedes Bild weg, bevor es neu
    entsteht, und jedes Urteil schon zu Beginn: Bricht der Lauf zwischen Bild und Urteil ab, bekäme das
    neue Bild sonst beim nächsten Mal das alte Urteil. Neu urteilen kostet Sekunden, neu rechnen Minuten.

    **Weg kommt nur, was die Kette selbst angelegt hat** (A1586): Dateien, die nach einem Inhalts-Hash
    heissen. Eine andere JSON-Datei in diesem Ordner bleibt; die Rechnung liest sie nie.
    """

    def __init__(self, leer, mappe: ArtefaktCache):
        super().__init__(leer)
        self.mappe = mappe
        for schluessel in filter(_EIGENER_EINTRAG.fullmatch, mappe.schluessel()):
            try:
                # DER EINTRAG, WIE ER DASTEHT: Der Speicher der Mappe verschweigt einen, dessen Datei fehlt.
                urteil = (ArtefaktCache.hole(mappe, schluessel) or {}).get("art") == kette.ART_QA
            except (GraphError, AttributeError):    # unlesbar: wird neu gerechnet
                urteil = True
            if urteil:
                mappe.verwirf(schluessel)

    def hole(self, schluessel):
        eintrag = super().hole(schluessel)
        if eintrag is None:
            self.mappe.verwirf(schluessel)
        return eintrag

    def lege_ab(self, schluessel, ergebnis, *, zusagen=()):
        self.mappe.lege_ab(schluessel, ergebnis, zusagen=zusagen)
        return super().lege_ab(schluessel, ergebnis, zusagen=zusagen)


def _haus_im_bild(lauf: dict) -> dict:
    """Was der Grundbild-Schritt zum Standpunkt sagt (``kameras.haus_ins_bild``), leer ohne Auskunft."""
    ausgaben = ((lauf.get("knoten") or {}).get(kette.KNOTEN_MULTIPASS) or {}).get("ausgaben") or {}
    return (ausgaben.get("kamera") or {}).get("haus_im_bild") or {}


def _trifft_nichts(lauf: dict) -> bool:
    """Scheiterte das Grundbild daran, dass die Kamera nichts vom Modell sieht?"""
    ausgaben = ((lauf.get("knoten") or {}).get(kette.KNOTEN_MULTIPASS) or {}).get("ausgaben") or {}
    return "keinen einzigen Geometriepixel" in str(ausgaben.get("depth_png_fehler"))


class _Lauf:
    """Ein Lauf der Kette: zählt Schritte und Bilder und schreibt sie auf."""

    def __init__(self, wurzel: Path, varianten: int, neu: bool, protokoll: _Protokoll):
        self.wurzel, self.varianten, self.neu, self.protokoll = wurzel, varianten, neu, protokoll
        self.nr, self.von, self.was = 0, None, ""
        self.bilder: list[dict] = []                # die Einträge der Mappe, die dieser Lauf rechnete
        self.beginn, self.uhr = datetime.now(timezone.utc), time.monotonic()
        self.bericht, self.leer = False, 0
        self.stand, self.geaendert = "", False

    def schritt(self, was: str) -> None:
        self.nr += 1
        self.was, self.seit, self.t0 = was, datetime.now(timezone.utc), time.monotonic()

    @property
    def wer(self) -> str:
        return f"Schritt {self.nr}" + (f" von {self.von}" if self.von else "")

    def fertig(self, was: str) -> None:
        dauer = time.monotonic() - self.t0
        self.protokoll.zeile(self.wer, self.seit, dauer, "fertig", was)
        _sag(f"{self.wer}: {_einzeilig(was, self.wurzel)} ({dauer:.1f} s)")

    def alles(self, cache) -> None:
        plan = self._oeffnen()
        for i, s in enumerate(plan, start=1):
            self._standpunkt(i, len(plan), s, cache)
        if self.leer == len(plan):
            self.was = "alle Standpunkte"
            raise KettenlaufError("Aus keiner Richtung ist etwas vom Modell zu sehen. Nächster Schritt: auf der Fläche "
                                  "einen Standpunkt von Hand setzen.")
        self._bericht()

    def _oeffnen(self) -> list[dict]:
        self.schritt("Modell öffnen")
        auf = projekt.oeffne(self.wurzel)
        p = auf["projekt"]
        if auf["modell_stand"] in (projekt.MODELL_VERAENDERT, projekt.MODELL_FEHLT):
            raise KettenlaufError(f"{auf['modell_grund']} Nächster Schritt: die Mappe auf der Fläche öffnen und dort "
                                  "das Modell neu laden.")
        if not (p.get("import") or {}).get("glb"):
            raise KettenlaufError("In dieser Mappe liegt kein gelesenes Modell. Nächster Schritt: die Mappe auf der "
                                  "Fläche aus der Modelldatei neu anlegen.")
        prompt = (p.get("einstellungen") or {}).get("prompt")
        if not isinstance(prompt, str) or not prompt.strip():
            raise KettenlaufError("In den Einstellungen dieser Mappe steht kein Prompt, also nicht, wie das Bild "
                                  "aussehen soll. Nächster Schritt: ihn auf der Fläche unter «Einstellungen» eintragen.")
        self.stand = self._stand(p)
        woher, plan = standpunkte(p, self.wurzel)
        self.von = len(plan) + 3
        self.fertig(f"Modell geöffnet, {_mehrzahl(len(plan), 'Standpunkt', 'Standpunkte')} ({woher}), "
                    f"je {self.varianten} Bilder")
        return plan

    @staticmethod
    def _stand(p: dict) -> str:
        """Wovon jedes Bild abhängt und was die Fläche während des Laufs ändern kann."""
        return json.dumps([p.get("einstellungen"), p.get("import")], sort_keys=True, default=str)

    def _unveraendert(self, p: dict) -> None:
        """``arbeitsgang.rechne`` liest die Mappe je Standpunkt neu; der Bericht soll nicht zwei Stände mischen."""
        if self._stand(p) != self.stand:
            self.geaendert = True
            raise KettenlaufError("Die Einstellungen dieser Mappe wurden während des Laufs geändert, die Bilder "
                                  "passen darum nicht mehr zusammen. Nächster Schritt: denselben Befehl noch einmal "
                                  "fahren und die Mappe so lange nicht ändern.")

    def _standpunkt(self, i: int, n: int, s: dict, cache) -> None:
        wer = f"Standpunkt {i} von {n} ({s['name']})"
        self.schritt(wer)
        _sag(f"{self.wer}: {wer} beginnt.")
        gescheitert: list[str] = []
        hinweise: list[str] = []

        def melder(ereignis: dict) -> None:
            if ereignis.get("art") == "variante_beginnt":
                self.was = f"{wer}, Bild {ereignis['nummer']} von {ereignis['von']}"
                _sag(f"  {self.was} rechnet.")
            elif ereignis.get("art") == "knoten_fertig" and ereignis.get("status") not in (
                    kette.STATUS_OK, kette.STATUS_UEBERSPRUNGEN, kette.STATUS_ABGEBROCHEN):
                gescheitert.append(ereignis["knoten"])
            elif ereignis.get("hinweis") and not hinweise:
                hinweise.append(ereignis["hinweis"])        # einmal je Standpunkt, nicht je Bild
                _sag(f"  {ereignis['hinweis']}")

        # Nach dem ersten Fehler keine weitere Variante: Sie kostete Minuten und änderte nichts am Ausgang.
        # ``qa=True``, weil die Kette ein Urteil je Bild verspricht, auch wo die Mappe es abgestellt hat.
        t = datetime.now(timezone.utc)
        zusatz = {} if cache is None else {"cache": cache}
        r = arbeitsgang.rechne(self.wurzel, varianten=self.varianten, melder=melder,
                               abbrechen=lambda: bool(gescheitert), qa=True, **zusatz, **s["angaben"])
        self.was = wer
        self._unveraendert(r["projekt"])
        # Aus der Mappe und nicht aus dem Rückgabewert der Rechnung: Der Bericht liest dieselben Einträge.
        gruppe = {b["variantengruppe"]["nummer"]: b for b in r["projekt"]["bilder"]
                  if (b.get("variantengruppe") or {}).get("id") == r["variantengruppe"]}
        for nummer, lauf in enumerate(r["laeufe"], start=1):
            gezeigt = _haus_im_bild(lauf).get("richtung")       # A1588: wich die Kamera aus, heisst das Bild danach
            von = f"Standpunkt {i} von {n} ({_richtung(gezeigt)})" if gezeigt else wer
            eintrag, wo = gruppe.get(nummer), f"{von}, Bild {nummer} von {self.varianten}"
            self.was = wo
            if s["angaben"].get("rahmung") == kette.RAHMUNG_HAUS and lauf.get("gescheitert") and _trifft_nichts(lauf):
                # A1588: Eine Richtung, die niemand bestellt hat, hält die anderen nicht auf.
                self.leer += 1
                self.fertig(f"{wer} ausgelassen: Aus dieser Richtung ist nichts vom Modell zu sehen. Nächster "
                            "Schritt: einen Standpunkt von Hand setzen.")
                return
            if lauf.get("gescheitert"):
                raise KettenlaufError(lauf.get("error") or "Die Rechnung nannte keinen Grund.")
            if lauf.get("status") != kette.STATUS_OK or eintrag is None:
                raise KettenlaufError("Die Rechnung lieferte kein Bild.")
            mangel = bericht_pdf._bild_lesen(self.wurzel, eintrag["bild"])[1]
            if mangel:
                raise KettenlaufError(f"Das Bild ist nicht brauchbar: {mangel}. Nächster Schritt: denselben "
                                      "Befehl mit --neu fahren.")
            self.bilder.append(eintrag)
            urteil, dauer = _wort(eintrag), float(lauf.get("dauer_s") or 0.0)
            kurz = bericht_pdf.kurzer_grund(eintrag)
            render = (lauf.get("knoten") or {}).get(kette.KNOTEN_RENDER) or {}
            herkunft = "aus dem Speicher der Mappe" if render.get("aus_cache") else "gerechnet"
            self.protokoll.zeile(f"Bild {len(self.bilder)}", t, dauer, urteil,
                                 f"{wo}, Startwert {eintrag['variantengruppe'].get('seed')}, {herkunft}: "
                                 f"{eintrag['bild']}" + (f". {kurz}" if kurz else ""))
            t = datetime.fromtimestamp(t.timestamp() + dauer, timezone.utc)
            _sag(f"  {wo}: {urteil} ({dauer:.1f} s, {herkunft})")
        self.was = wer
        if len(r["laeufe"]) != self.varianten:
            raise KettenlaufError(f"Die Reihe ist nicht vollständig: {len(r['laeufe'])} von {self.varianten} Bildern.")
        satz = _haus_im_bild(r["laeufe"][0]).get("satz")
        self.fertig(f"{wer}: {self.varianten} Bilder" + (f". {satz}" if satz else ""))

    def _bericht(self) -> None:
        self.schritt("Bericht schreiben")
        p = projekt.oeffne(self.wurzel)["projekt"]
        self._unveraendert(p)
        da = {b.get("bild") for b in p.get("bilder") or [] if isinstance(b, dict)}
        fehlen = [b["bild"] for b in self.bilder if b["bild"] not in da]
        if fehlen:
            raise KettenlaufError(f"{len(fehlen)} Bilder dieses Laufs stehen nicht mehr in der Mappe; ein anderes "
                                  "Programm hat sie während des Laufs geändert. Nächster Schritt: denselben Befehl "
                                  "noch einmal fahren.")
        for b in self.bilder:
            mangel = bericht_pdf._bild_lesen(self.wurzel, b["bild"])[1]
            if mangel:
                raise KettenlaufError(f"Ein Bild dieses Laufs ist nicht mehr brauchbar: {mangel}. Nächster Schritt: "
                                      "denselben Befehl noch einmal fahren, hilft das nicht, mit --neu.")
        ziel = bericht_pdf.erzeuge(self.wurzel)
        self.bericht = True
        self.fertig(f"Bericht geschrieben: {ziel.name}, {bericht_pdf.seitenzahl(p, self.wurzel)} Seiten")

    def abschluss(self, ergebnis: str, was: str) -> None:
        """Die letzte Zeile: ihr Beginn und ihre Dauer sind die des ganzen Laufs."""
        self.nr = self.von or self.nr + 1
        self.protokoll.zeile(self.wer, self.beginn, time.monotonic() - self.uhr, ergebnis, f"Ganzer Lauf: {was}")

    def bilanz(self) -> str:
        urteile = [_wort(b) for b in self.bilder]
        vorweg = (bericht_pdf.STUFENWORT.values() if any(map(haustreue.stufe_von, self.bilder))
                  else ("bestanden", "nicht bestanden"))
        return f"{_mehrzahl(len(urteile), 'Bild', 'Bilder')}, davon " + ", ".join(
            f"{urteile.count(u)} {u}" for u in dict.fromkeys([*vorweg, *urteile]))


def fahre(mappe, *, varianten: int | None = None, neu: bool = False) -> int:
    """Die Kette fahren. Gibt den Ausgang zurück: 0 vollständig, 1 gescheitert, 130 abgebrochen. Wirft nie.

    Args:
        mappe: Der Projektordner.
        varianten: Bilder je Standpunkt (2 bis :data:`arbeitsgang.VARIANTEN_HOECHSTENS`).
        neu: Alles neu rechnen, statt schon Gerechnetes aus dem Speicher der Mappe zu nehmen. Der Speicher
            der Mappe bekommt die neuen Ergebnisse.
    """
    wurzel = Path(mappe).expanduser()
    varianten = VORGABE_VARIANTEN if varianten is None else varianten
    try:
        if isinstance(varianten, int) and not 2 <= varianten <= arbeitsgang.VARIANTEN_HOECHSTENS:
            raise KettenlaufError(f"Eine Reihe hat 2 bis {arbeitsgang.VARIANTEN_HOECHSTENS} Bilder je Standpunkt, "
                                  f"bestellt waren {varianten}. Nächster Schritt: --varianten 3 angeben.")
        arbeitsgang.pruefe_varianten(varianten, arbeitsgang.VARIANTEN_STARTWERTE)
        if not (wurzel / projekt.PROJEKTDATEI).is_file():
            raise KettenlaufError(
                "Das ist eine Datei und kein Projektordner. Nächster Schritt: aus dem Modell zuerst auf der Fläche "
                "eine Mappe anlegen und deren Ordner angeben." if wurzel.is_file() else
                "In diesem Ordner liegt kein Projekt. Nächster Schritt: den Ordner einer Mappe angeben, wie er auf "
                "der Fläche steht.")
        # VOR DEM ERSTEN SCHREIBEN UND LÖSCHEN: Eine fremde Mappe kann hinauszeigen (A1586).
        projekt.pruefe_schreibwege(wurzel, PROTOKOLLDATEI, arbeitsgang.EINGANGSORDNER, arbeitsgang.LAUFORDNER,
                                   arbeitsgang.SPEICHERORDNER)
        protokoll = _Protokoll(wurzel)
    except (ValueError, OSError) as fehler:
        grund = f"Das Protokoll lässt sich nicht schreiben ({fehler.strerror or fehler}). Nächster Schritt: " \
                "Schreibrechte und Platz im Projektordner prüfen." if isinstance(fehler, OSError) else str(fehler)
        _sag(f"Die Vorführkette ist nicht gestartet. {_einzeilig(grund, wurzel)}")
        return 1
    except KeyboardInterrupt:
        _sag("Die Vorführkette ist abgebrochen, bevor sie begann.")
        return AUSGANG_ABGEBROCHEN

    lauf, bericht_da = _Lauf(wurzel, varianten, neu, protokoll), (wurzel / bericht_pdf.BERICHTSDATEI).exists()
    ausgang, art, grund = 0, "vollständig", ""
    try:
        _sag(f"Vorführkette, Lauf {protokoll.lauf}. Protokoll: {PROTOKOLLDATEI} in der Mappe.")
        # Die Karte gehört dem Bild (Owner-Entscheid 127), wie vor jedem Lauf der Fläche. Wirft nie.
        assistent.gib_karte_frei()
        if neu:
            with tempfile.TemporaryDirectory(prefix="visbox-kette-") as leer:
                lauf.alles(_NeuerSpeicher(leer, arbeitsgang.SpeicherDerMappe(wurzel)))
        else:
            lauf.alles(None)
        lauf.abschluss(art, lauf.bilanz())
    except KeyboardInterrupt:
        ausgang, art, grund = AUSGANG_ABGEBROCHEN, "abgebrochen", "Der Lauf wurde abgebrochen."
    except Exception as fehler:  # noqa: BLE001 — jeder Fehler wird ein Satz mit dem Schritt
        eigene = isinstance(fehler, (KettenlaufError, arbeitsgang.ArbeitsgangError, projekt.ProjektError,
                                     kette.KettenError, bericht_pdf.BerichtError))
        ausgang, art = 1, "gescheitert"
        grund = str(fehler) if eigene else f"{type(fehler).__name__}: {fehler}"
    if ausgang:
        satz = f"{lauf.was}: {grund}" if lauf.was else grund
        wo = f" in {lauf.wer}, " if lauf.nr else ": "       # vor dem Abschluss, der weiterzählt
        try:
            if lauf.nr:
                lauf.protokoll.zeile(lauf.wer, lauf.seit, time.monotonic() - lauf.t0, art, satz)
            lauf.abschluss(art, "kein vollständiger Bericht")
        except (OSError, ValueError, KeyboardInterrupt):
            pass                                    # der Satz unten sagt es trotzdem
        _sag(f"Die Vorführkette ist {art}{wo}{_einzeilig(satz, wurzel)}")
        if not lauf.bericht:
            _sag("Dieser Lauf hat keinen Bericht geschrieben." + (
                f" {bericht_pdf.BERICHTSDATEI} in der Mappe ist von früher." if bericht_da else ""))
        if lauf.bilder and not lauf.bericht:
            _sag("Fertige Bilder bleiben in der Mappe" + (
                "." if lauf.geaendert else "; ohne --neu nimmt derselbe Befehl sie wieder auf." if neu else
                "; derselbe Befehl nimmt sie wieder auf."))
    else:
        _sag(f"Fertig nach {time.monotonic() - lauf.uhr:.0f} s: {lauf.bilanz()}. "
             f"Bericht: {bericht_pdf.BERICHTSDATEI} in der Mappe.")
    try:
        protokoll.zu()
    except OSError:
        pass
    return ausgang
