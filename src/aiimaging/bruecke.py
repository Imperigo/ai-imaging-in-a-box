"""BRÜCKENAUFTRÄGE — das Dateiformat der fremden Warteschlange lesen und bedienen.

Was die Brücke tut, und was sie NICHT tut
------------------------------------------
Die Brücke der Designzentrale nimmt einen Auftrag entgegen, legt drei Dateien in ein
Verzeichnis und **wartet**. Sie rendert nichts. Sie erwartet, dass jemand ein
``render-result.json`` danebenlegt und den Status hochsetzt::

    <store>/vis-<zeitstempel>-<sechs Hexziffern>/
        model.glb              die Geometrie — oder model.ifc, wenn format 'ifc' ist
        render-scene.json      was gerendert werden soll
        job.json               der Laufzettel: job_id, status, scene, approval_token, …
        out/                   wohin die Ausgabe soll
        → render-result.json   was WIR danebenlegen
        → <bilder>.png         ebenfalls von uns, mit RELATIVEN Namen

Genau diese Rolle spielt ``tools/homeworker.py`` schon für unsere eigenen
Auftragsdateien. Dieses Modul ist die Übersetzung dazwischen — **die kleinste denkbare
Naht zur Demo**, und sie liegt vollständig auf unserer Seite.

Die Statusfolge ist ``queued`` → ``running`` → ``done`` (oder ``error``). Sie ist
dieselbe wie unsere (:mod:`aiimaging.jobs`), was kein Zufall ist: Beide stammen aus
demselben Vertrag.

Der Befund, der hier nicht stillschweigend durchgehen darf
-----------------------------------------------------------
**Die Brücke erzeugt den Freigabe-Token selbst.** In ihrem ``create_job`` steht::

    "approval_token": f"CONFIRMED_RENDER_{secrets.token_hex(4)}"

Jeder Auftrag kommt also mit einer Freigabe an, die **kein Mensch erteilt hat**. Der
Token sieht aus wie unserer, heisst wie unserer und bedeutet etwas anderes.

Für uns ist das kein Formfehler. Unser ``enqueue_render`` lässt einen Auftrag ohne Token
ausdrücklich auf ``awaiting_approval`` liegen und rührt die Grafikkarte nicht an — das
ist der Freeze-Schutz, und er ist der Grund, warum die Leistungsgrenze überhaupt
eingehalten wird. Wer die fremde Warteschlange bedient, hebelt ihn aus, **ohne dass
irgendwo etwas rot wird**.

Darum verlangt :func:`lies_auftrag` eine ausdrückliche Entscheidung des Betreibers
(``fremde_freigabe_gilt``). Ohne sie wird der Auftrag gelesen und als **nicht
freigegeben** gemeldet. Das ist unbequem und richtig: Eine Freigabe, die eine Maschine
sich selbst erteilt, ist keine.

Abhängigkeiten: keine ausser der Standardbibliothek. Kein ``bpy`` (Regel 2), aus Python
heraus ohne Oberfläche aufrufbar (Regel 4). Dieses Modul **rendert nicht** — es liest und
schreibt Dateien; das Rendern bleibt, wo es ist.
"""
from __future__ import annotations

import errno
import json
import os
import secrets
import shutil
from contextlib import contextmanager, suppress
from datetime import datetime, timezone
from pathlib import Path

from . import einlass
from . import kosmo_szene

#: Die Dateinamen der fremden Warteschlange, wörtlich aus ihrer ``main.py``.
DATEI_LAUFZETTEL = "job.json"
DATEI_SZENE = "render-scene.json"
DATEI_ERGEBNIS = "render-result.json"
DATEI_MODELL = "model.glb"

#: Die Geometrie einer IFC-Bestellung — **dieselbe Datei unter ihrer eigenen Endung**.
#:
#: Befund 22.09.2026 (Antwort auf auf-20260909-91, V3_V4, uebertragen am selben Tag):
#: Die fremde Bruecke schreibt die hochgeladenen Bytes **unveraendert**; nur die
#: Dateiendung folgt ``geometry.format``. Eine IFC-Bestellung — und damit jede
#: Innenraum-Bestellung, denn ``interior`` kommt nur zusammen mit ``format: 'ifc'`` —
#: liegt also als ``model.ifc`` im Ordner. Bis zu diesem Tag suchte :func:`lies_auftrag`
#: nur :data:`DATEI_MODELL`, und jede solche Bestellung blieb mit «Die Geometrie fehlt:
#: model.glb» liegen.
DATEI_MODELL_IFC = "model.ifc"

#: Das eine Format, fuer das die Geometrie NICHT :data:`DATEI_MODELL` heisst.
#:
#: Nur ``ifc`` ist belegt (auf-91 V3_V4). Was drueben aus ``format: 'gltf'`` wird, ist
#: nicht belegt — dort bleibt es beim bisherigen Namen, und ein ``model.gltf`` faellt als
#: fehlende Geometrie auf statt still gesucht zu werden.
FORMAT_IFC = "ifc"

#: Ihre Statuswerte, wörtlich aus ihrem Schema.
STATUS_AWAITING = "awaiting_approval"
STATUS_QUEUED = "queued"
STATUS_RUNNING = "running"
STATUS_DONE = "done"
STATUS_ERROR = "error"
STATUS_CANCELLED = "cancelled"
#: Wer einen Auftrag rechnet und seit wann — die Felder der Brücke dafür (ihr Zweig
#: `claude/lw-bruecke-worker-feld`, 07.10.2026). Unser Wert ist der Name, den die Brücke für
#: uns selbst ableitet, damit «gemeldet» und «abgeleitet» dasselbe Wort tragen.
FELD_WORKER = "worker"
FELD_WORKER_SEIT = "worker_seit"
WORKER_ABHOLER = "abholer"

STATUSSE = (STATUS_AWAITING, STATUS_QUEUED, STATUS_RUNNING, STATUS_DONE,
            STATUS_ERROR, STATUS_CANCELLED)

#: Vorsatz des Freigabe-Tokens — bei ihnen wie bei uns.
TOKEN_VORSATZ = "CONFIRMED_RENDER_"

#: Das Feld ihres Laufzettels für einen Wartegrund im Klartext.
#:
#: **Es steht in IHREM Vertrag, wörtlich** (``kosmo-contracts/src/render-result.ts``,
#: ``RenderJob``)::
#:
#:     /** Menschlicher Zusatztext (z. B. Abbruch-/Wartegrund), UI-lesbar. */
#:     message: z.string().optional(),
#:
#: Es ist also nicht erfunden und nicht ausgehandelt — es lag bereit und wurde von uns
#: nie beschrieben. Am 01.09.2026 stand darum 24 Durchgänge lang im Journal
#: *«Karte: NICHT frei — Auslastung 12 % (Grenze 10 %)»*, während die Oberfläche
#: *«WARTET — NICHT ABGEHOLT (GRUND UNBEKANNT)»* zeigte. Der Abholer lief und nannte
#: den Grund alle 30 Sekunden; nur stand er im Journal, und der Auftrag hatte kein
#: Feld dafür. Er hatte eines.
FELD_MELDUNG = "message"

#: Die Marke einer **menschlichen** Freigabe aus der Knotenansicht (E26, 24.09.2026).
#:
#: Die fremde Brücke schreibt dieses Feld nie. Es entsteht allein in
#: :func:`aiimaging.knotenweg.freigeben`, also wenn in der Visbox-Knotenansicht jemand
#: «Freigeben» gedrückt hat — auf einem Auftrag, der bis dahin auf ``awaiting_approval``
#: stand. Nur dann gilt der Token, ohne dass der Betreiber ``fremde_freigabe_gilt`` setzt.
#: Für jeden Auftrag der fremden Brücke ändert sich damit nichts.
FELD_FREIGABE_KNOTEN = "visbox_freigabe"

#: Der Fortschritt eines laufenden Auftrags — ein Feld ihres Vertrags (``RenderJob.progress``,
#: additiv und optional, abgesprochen am 20.10.2026): ``{phase, pct, kamera_i?, kamera_n?,
#: vorschau?, rest_s?}``. ``phase`` ist eines von :data:`FORTSCHRITT_PHASEN`, ``pct`` liegt
#: in 0..1, ``vorschau`` ist ein flacher Artefaktname, ``rest_s`` ist ``None``, solange es
#: keine Schätzung gibt.
FELD_FORTSCHRITT = "progress"
#: ``abgebrochen`` seit 20.10.2026: der Endstand nach einem Abbruch (Geräteprobe der
#: HomeStation) — vorher blieb die letzte Phase stehen, als liefe der Auftrag noch.
FORTSCHRITT_PHASEN = ("blender", "bildmodell", "pruefung", "abgebrochen")

#: Das letzte fertige Zwischenbild eines **abgebrochenen** Auftrags (``RenderJob.teilbild``,
#: derselbe Vertrag). Nur bei ``cancelled``, ohne Gütewerte — die Oberfläche zeigt es als
#: «Teilbild (abgebrochen)».
FELD_TEILBILD = "teilbild"


class BrueckenError(ValueError):
    """Ein Auftragsverzeichnis ist unbrauchbar, oder eine Antwort passte nicht hinein."""


def _ist_auftragsordner(name: str) -> bool:
    """Heisst dieser Ordner so, wie die fremde Warteschlange ihre Aufträge benennt?

    **Hier stand bis zum 22.09.2026 eine eigene Kopie ihres Kennungsmusters** — obwohl
    dieses Modul :mod:`aiimaging.kosmo_szene` schon einführte, wo der Vertrag geprüft
    wird (Befund 22.09.2026: dieselbe Regel stand dreimal im Repo, und keine Stelle las
    eine andere).

    Was das kostete, sobald die fremde Warteschlange ihre Kennungsform weitet: Geändert
    würde ``kosmo_szene.pruefe_job_id``, denn dort wird der Vertrag geprüft.
    :func:`offene_auftraege` hätte danach weiter mit dem alten Muster gefiltert und den
    neuen Auftragsordner **stillschweigend** übersprungen — kein Fehler, keine Warnung,
    der Auftrag bleibt liegen.

    Gefragt wird darum :func:`aiimaging.kosmo_szene.ist_fremde_job_id`, und zwar bei
    jedem Aufruf: Ein einmal gebundenes Muster wäre wieder eine zweite Kopie, nur eine
    unsichtbare. Dass ein Ordnername mit einer Auftragskennung geprüft wird, ist dabei
    kein Kunstgriff — die Brücke legt den Ordner unter dem Namen des Auftrags an, der
    darin liegt.
    """
    return kosmo_szene.ist_fremde_job_id(name)


def _jetzt() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def _lies_json(pfad: Path, was: str) -> dict:
    if not pfad.is_file():
        raise BrueckenError(f"{was} fehlt: {pfad}")
    try:
        inhalt = json.loads(pfad.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError) as e:
        raise BrueckenError(f"{was} ist kein lesbares JSON ({pfad}): {e}") from e
    if not isinstance(inhalt, dict):
        raise BrueckenError(f"{was} ist kein Wörterbuch, sondern {type(inhalt).__name__}.")
    return inhalt


def lies_auftrag(verzeichnis, *, fremde_freigabe_gilt: bool = False) -> dict:
    """Ein Auftragsverzeichnis der fremden Warteschlange lesen.

    Args:
        verzeichnis: Der Ordner ``<store>/vis-…``.
        fremde_freigabe_gilt: Ob der von der **Brücke selbst erzeugte** Freigabe-Token
            als menschliche Freigabe zählen soll. Vorgabe ``False`` — siehe Modulkopf.
            Das ist eine Entscheidung des Betreibers und keine des Programms.

    Returns:
        ``{job_id, status, verzeichnis, szene, laufzettel, modell, ausgabe,
        freigegeben, freigabe_grund, warnungen, vertragsvorgaben, maengel}``

        ``vertragsvorgaben`` steht **neben** ``warnungen`` und nicht darin: Es sind die
        Hinweise, die **jeden** Auftrag gleich treffen (siehe
        :func:`aiimaging.kosmo_szene.lies_szene`). Zusammengemischt haben sie die
        auftragsspezifischen Warnungen verdrängt.

        ``szene`` ist die bereits übersetzte Fassung aus
        :func:`aiimaging.kosmo_szene.lies_szene`; ihre ``maengel`` und ``warnungen``
        wandern hier mit hinein.

    Raises:
        BrueckenError: Verzeichnis fehlt, Laufzettel oder Szene fehlen oder sind
            unlesbar — auch dann, wenn :func:`aiimaging.kosmo_szene.lies_szene` die Szene
            als unbrauchbar abweist (seit 23.09.2026 hier umgesetzt, vorher entkam deren
            ``SzenenError``) oder an einem Feld mit einem anderen Lesefehler scheitert
            (seit der Runde 7b, 23.09.2026). Alles, was sich sinnvoll melden lässt, wird gemeldet statt
            geworfen — geworfen wird nur, wenn es gar nichts zu lesen gibt.
    """
    ordner = Path(verzeichnis)
    if not ordner.is_dir():
        raise BrueckenError(f"Kein Auftragsverzeichnis: {ordner}")

    warnungen: list[str] = []
    maengel: list[str] = []

    if not _ist_auftragsordner(ordner.name):
        warnungen.append(
            f"Der Ordnername {ordner.name!r} entspricht nicht der Form der fremden "
            f"Warteschlange (vis-<zahl>-<sechs Hexziffern>). Gelesen wird trotzdem — "
            f"aber ihre eigene Auflistung übergeht solche Ordner möglicherweise."
        )

    laufzettel = _lies_json(ordner / DATEI_LAUFZETTEL, "Laufzettel (job.json)")
    job_id = laufzettel.get("job_id")
    if not job_id:
        maengel.append("Der Laufzettel trägt keine 'job_id'. Ohne sie lässt sich kein "
                       "Ergebnis zuordnen.")

    status = laufzettel.get("status")
    if status not in STATUSSE:
        warnungen.append(
            f"Unbekannter Status {status!r}. Bekannt: {', '.join(STATUSSE)}."
        )

    # Der Pfad zur Szene steht im Laufzettel — aber absolut und von einem fremden
    # Rechner. Wir nehmen die Datei NEBEN dem Laufzettel, denn nur die liegt sicher hier.
    szene_pfad = ordner / DATEI_SZENE
    roh = _lies_json(szene_pfad, "Szene (render-scene.json)")
    # EINE UNLESBARE SZENE IST EIN FEHLER DIESES AUFTRAGS — nicht des Durchgangs
    # (Durchsicht 23.09.2026). `lies_szene` wirft `SzenenError`, wenn es nichts zu
    # rendern gibt (kein `geometry.path`, eine Kamera ohne `up_axis`), und
    # `abholer.hole_einen` faengt nur `BrueckenError`. Nachgestellt: Ein einziger solcher
    # Auftrag warf aus `hole_einen` heraus, und mit ihm `durchgang` und
    # `tools/abholen.py` — kein anderer Auftrag der Ablage wurde mehr angesehen.
    #
    # DIE ZWEITE LINIE (Durchsicht der Runde 7, 23.09.2026). Nachgestellt: `samples:
    # "viele"` warf ValueError aus `int(...)` in `lies_szene`, und das fing hier niemand
    # — derselbe Abbruch des ganzen Durchgangs. Die erste Linie ist `lies_szene` selbst
    # (jede Zahl ueber `kosmo_szene.lies_zahl`, ein Mangel mit Satz statt einer
    # Ausnahme). Diese hier faengt, was dort kuenftig uebersehen wird: die Fehlerarten,
    # die ein unlesbares Feld in Python ausloest — auch AttributeError (ein Block, der
    # keiner ist) und OverflowError (`Infinity` in eine ganze Zahl). Ein Fehler UNSERES
    # Codes ist dann ebenfalls ein Satz am Laufzettel statt eines Absturzes; der Typ
    # steht darum im Satz, damit er als solcher erkennbar bleibt.
    try:
        szene = kosmo_szene.lies_szene(roh, umgebung_der_grundlage=_umgebung_der_grundlage(
            ordner, roh))
    except kosmo_szene.SzenenError as fehler:
        raise BrueckenError(f"Szene (render-scene.json) nicht lesbar: {fehler}") from fehler
    # EINE LISTE FUER BEIDE WEGE (23.09.2026): dieselbe wie in `eigene_quelle`, aus
    # `kosmo_szene.LESEFEHLER` — zwei inline gefuehrte Listen laufen irgendwann auseinander.
    except kosmo_szene.LESEFEHLER as fehler:
        raise BrueckenError(
            f"Szene (render-scene.json) nicht lesbar: {type(fehler).__name__}: {fehler}. "
            f"Ein Feld liess sich nicht deuten, und die Pruefung in `lies_szene` hat es "
            f"nicht als Mangel benannt — das gehoert dort nachgetragen.") from fehler
    # Die Vertragsvorgaben wandern NICHT in `warnungen`. Sie treffen jeden Auftrag
    # gleich; unter die Warnungen gemischt haben sie am 26.08.2026 nachweislich die
    # auftragsspezifischen verdraengt (`kosmo_szene`, Feld `vertragsvorgaben`).
    warnungen.extend(szene["warnungen"])
    maengel.extend(szene["maengel"])

    kennung_fuer_modell = szene.get("grundlage") or szene.get("grundlage_verworfen")
    if szene.get("geometrie") is None and kennung_fuer_modell:
        # «VARIANTE ERZEUGEN» KOMMT OHNE MODELL (Fehler Test-App R48, 21.10.2026): ihr Vertrag
        # schickt mit `vis.grundlage` keine Modelldatei. Siehe `_modell_der_grundlage`.
        # N6 (22.10.2026): auch wenn die Grundlage verworfen ist, weil die Variante eine andere
        # Stimmung traegt — dann rechnet Blender neu, auf dem Modell dieser Grundlage.
        modell = _modell_der_grundlage(ordner, kennung_fuer_modell, warnungen)
    else:
        modell = _modell_der_bestellung(ordner, szene.get("format"), maengel)
    if modell is not None:
        # DER SICHTGANG, VERDRAHTET — und bis zum 19.09.2026 stand hier nur `is_file()`.
        #
        # GEMESSEN an demselben Tag: Ein Brueckenauftrag mit einer umbenannten JPG als
        # `model.glb` kam mit **null Maengeln** durch und scheiterte erst zwei Stufen
        # spaeter in Blender — dort, wo die Meldung niemand mehr liest.
        #
        # **UND HIER KEHRT SICH FAIL-CLOSED UM, das ist der Entscheid dieser Stelle.**
        # Abgewiesen wird NUR, was der Sichtgang sicher ablehnt (`brauchbar is False`).
        # Ein `None` — also «nicht erkannt» — geht **durch**.
        #
        # Warum, und es ist kein Nachlassen: Dies ist ein Tor, das **nachtraeglich** in
        # einen laufenden Weg eingezogen wird. Ein neues Tor, das etwas sperrt, was
        # gestern funktioniert hat, ist ein Rueckschritt und keine Verbesserung — und
        # «nicht erkannt» ist eine Aussage ueber unsere Kennungen, nicht ueber die Datei.
        # Der Zweck dieser Stelle ist **die bessere Meldung**, nicht die strengere Regel.
        # Wer sie zur strengeren Regel machen will, aendert das bewusst und misst vorher,
        # wieviel davon betroffen waere.
        try:
            befund = einlass.sichte(modell)
        except einlass.EinlassError as fehler:
            # Der Sichtgang selbst ist gescheitert — ein Fehler des Werkzeugs und kein
            # Urteil ueber die Datei. Er darf darum den Auftrag nicht abweisen.
            warnungen.append(f"Die Geometrie liess sich nicht ansehen: {fehler}")
        else:
            if befund["brauchbar"] is False:
                maengel.append(
                    f"{modell.name}: {befund['grund']} {befund['naechster_schritt']}")
            warnungen.extend(befund["hinweise"])

    freigegeben, grund = _freigabe(laufzettel, fremde_freigabe_gilt)
    if not freigegeben:
        maengel.append(grund)

    return {
        "job_id": job_id,
        "status": status,
        "verzeichnis": ordner,
        "laufzettel": laufzettel,
        "szene": szene,
        "modell": modell,
        "ausgabe": ordner / "out",
        "freigegeben": freigegeben,
        "freigabe_grund": grund,
        "warnungen": tuple(warnungen),
        "vertragsvorgaben": tuple(szene["vertragsvorgaben"]),
        "maengel": tuple(maengel),
        # Die Teilmenge, die kein Warten heilt (`kosmo_szene.lies_szene`, 20.10.2026).
        "maengel_endgueltig": tuple(szene.get("maengel_endgueltig") or ()),
    }


def _umgebung_der_grundlage(ordner: Path, roh):
    """Die Stimmung der bestellten Grundlage aus derselben Ablage (Befund 340) — oder
    :data:`kosmo_szene.UMGEBUNG_UNBEKANNT`. Mit ihr verwirft ``lies_szene`` eine Grundlage,
    deren Licht nicht das bestellte ist, statt dass der Abholer «umgebung weicht ab» meldet;
    unbekannt bleibt es bei dieser Pruefung im Abholer (``abholer.lies_grundlage``)."""
    vis = roh.get("vis") if isinstance(roh, dict) and isinstance(roh.get("vis"), dict) else {}
    kennung = vis.get("grundlage")
    if not (isinstance(kennung, str) and kosmo_szene.GRUNDLAGE_KENNUNG.match(kennung)):
        return kosmo_szene.UMGEBUNG_UNBEKANNT
    try:
        from . import knotenweg  # noqa: PLC0415 — knotenweg importiert dieses Modul
        return knotenweg.umgebung_der_grundlage(ordner.parent, kennung)
    except Exception:                                      # noqa: BLE001 — nur ein Zusatz
        return kosmo_szene.UMGEBUNG_UNBEKANNT


def _modell_der_grundlage(ordner: Path, kennung: str, warnungen: list) -> Path | None:
    """Das Modell einer Variante ohne Modelldatei — das des Auftrags, der die Grundlage rechnete.

    Eine Variante (``vis.grundlage``) rechnet kein Blender; Kameras, Tiefe und Passes kommen
    aus der abgelegten Grundlage (``abholer.lies_grundlage``). Das Modell braucht der Abholer
    nur noch fuer Modellstand, Rahmungsbox und Bestand. Liegt es neben dem Auftrag selbst
    (die Variante kam doch mit Modell), gilt dieses. Sonst wird der Auftrag in derselben
    Ablage gesucht, dessen Ergebnis die Grundlage nennt (``knotenweg.modell_der_grundlage``,
    derselbe Weg wie an der Visbox-Tuer) — dessen Modell ist das, auf dem die Grundlage steht,
    und darum keine Wahl zwischen zwei Geometrien.

    ``None`` ist hier **kein Mangel**: Ohne Modell rechnet der Abholer mit dem, was die
    Grundlage abgelegt hat. Ist auch die Grundlage unbekannt, sagt es ``lies_grundlage``
    mit Satz («bitte zuerst Grundlage rendern»), bevor ein Bildmodell geladen wird.
    """
    for name in (DATEI_MODELL, DATEI_MODELL_IFC):
        if (ordner / name).is_file():
            return ordner / name
    from . import knotenweg  # noqa: PLC0415 — knotenweg importiert dieses Modul
    gefunden = knotenweg.modell_der_grundlage(ordner.parent, kennung)
    if gefunden is None:
        warnungen.append(
            f"Variante ohne Modelldatei: Das Modell des Auftrags, der die Grundlage {kennung} "
            f"gerechnet hat, liegt nicht in dieser Ablage. Gerechnet wird aus der abgelegten "
            f"Grundlage allein; Modellstand und Rahmungsbox bleiben ungeprueft.")
    return gefunden


def _modell_der_bestellung(ordner: Path, fmt, maengel: list) -> Path | None:
    """Die Geometriedatei, die DIESE Bestellung meint — oder ``None`` mit Satz in ``maengel``.

    Welcher Name gilt, sagt ``geometry.format`` und sonst nichts: ``'ifc'`` →
    :data:`DATEI_MODELL_IFC`, jedes andere Format und ein fehlendes →
    :data:`DATEI_MODELL` wie bisher.

    **Es wird nicht geraten, welche Datei gemeint ist** (22.09.2026). Liegt die andere
    Datei statt oder neben der bestellten, wird abgewiesen: Drueben gibt ein Widerspruch
    zwischen Format und Endung ein 400 statt einer stillen Wahl (auf-91 V3_V4) — bei uns
    ankommen kann er also nur, wenn jemand den Ordner von Hand fuellt, und gerade dann
    soll er einen Satz hoeren. Eine glb, die fuer eine IFC-Bestellung gerechnet wird,
    liefert ein Bild ohne Raeume, und das sieht man dem Bild nicht an.
    """
    ist_ifc = (fmt or "").lower() == FORMAT_IFC
    gemeint, andere = ((DATEI_MODELL_IFC, DATEI_MODELL) if ist_ifc
                       else (DATEI_MODELL, DATEI_MODELL_IFC))
    format_satz = f"geometry.format {fmt!r}" if fmt else "kein geometry.format"
    da_gemeint = (ordner / gemeint).is_file()
    da_andere = (ordner / andere).is_file()
    if da_gemeint and da_andere:
        maengel.append(
            f"Im Verzeichnis liegen {gemeint} UND {andere}; die Bestellung traegt "
            f"{format_satz} und meint damit {gemeint}. Welche Datei gerechnet werden soll, "
            f"wird hier nicht geraten — zwei Geometrien sind zwei moegliche Bilder.")
        return None
    if da_andere:
        maengel.append(
            f"Die Geometrie passt nicht zur Bestellung: Im Verzeichnis liegt {andere}, "
            f"die Bestellung traegt {format_satz} und verlangt {gemeint}. Es wird nicht "
            f"ersatzweise die andere Datei gerechnet — sie waere ein anderes Bild als das "
            f"bestellte.")
        return None
    if not da_gemeint:
        maengel.append(f"Die Geometrie fehlt: {gemeint} liegt nicht im Verzeichnis.")
        return None
    return ordner / gemeint


def _freigabe(laufzettel: dict, fremde_freigabe_gilt: bool) -> tuple[bool, str]:
    """Zählt der Token dieses Auftrags als Freigabe? — und warum.

    Der ganze Kern des Moduls steht in dieser Funktion. Siehe Modulkopf.
    """
    token = laufzettel.get("approval_token")
    if not token:
        return False, ("Der Auftrag trägt keinen Freigabe-Token. Er bleibt liegen — das "
                       "ist der Freeze-Schutz und kein Fehler.")
    if not isinstance(token, str) or not token.startswith(TOKEN_VORSATZ):
        return False, (f"Der Freigabe-Token hat nicht die vereinbarte Form "
                       f"({TOKEN_VORSATZ}…): {token!r}")
    marke = laufzettel.get(FELD_FREIGABE_KNOTEN)
    if (isinstance(marke, dict) and marke.get("am")
            and laufzettel.get("status") != STATUS_AWAITING):
        # WIE FREIGEGEBEN WURDE, sagt die Marke selbst (seit 20.10.2026, `durch`) — bis
        # dahin stand hier immer «per Klick», auch bei einem Aufruf ueber die API.
        return True, (f"Freigegeben am {marke['am']} ({marke.get('durch') or 'ueber /approve'}) "
                      f"— die Marke setzt die Visbox-Freigabe, nicht die Brücke.")
    if not fremde_freigabe_gilt:
        return False, (
            "Der Freigabe-Token dieses Auftrags stammt von der Brücke SELBST — ihr "
            "'create_job' erzeugt ihn mit 'secrets.token_hex'. Kein Mensch hat ihn "
            "erteilt. Er sieht aus wie unserer, heisst wie unserer und bedeutet etwas "
            "anderes.\n"
            "Unser 'enqueue_render' lässt einen Auftrag ohne menschliche Freigabe "
            "ausdrücklich liegen und rührt die Grafikkarte nicht an — das ist der Grund, "
            "warum die Leistungsgrenze eingehalten wird. Wer die fremde Warteschlange "
            "bedient, hebelt das aus, ohne dass irgendwo etwas rot wird.\n"
            "Wer das will, sagt es ausdrücklich: fremde_freigabe_gilt=True. Eine "
            "Freigabe, die eine Maschine sich selbst erteilt, ist keine."
        )
    return True, ("Der von der Brücke erzeugte Token gilt auf ausdrückliche Entscheidung "
                  "des Betreibers als Freigabe.")


#: Der Fehler, den der Abholer beim Lesen abfängt — unter dem Namen, den **jede** Quelle
#: führt. Der Abholer bedient seit dem 26.08.2026 zwei Ablagen (siehe
#: :mod:`aiimaging.eigene_quelle`); welcher Fehlertyp beim Lesen fliegt, entscheidet die
#: Quelle und nicht er.
QUELLEN_FEHLER = BrueckenError


def laufzettel_pfad(verzeichnis) -> Path:
    """Die Datei, an deren Änderungszeit ein Waisenlauf erkannt wird.

    Hier ist es der Laufzettel. Der Abholer fragt danach, statt den Namen anzunehmen —
    die zweite Quelle legt ihn anders ab, und ein angenommener Name hätte den Waisenfund
    dort still ausgeschaltet.
    """
    return Path(verzeichnis) / DATEI_LAUFZETTEL


def offene_auftraege(store, *, nur_status=(STATUS_QUEUED,)) -> list[Path]:
    """Alle Auftragsverzeichnisse eines Ablageorts, die auf Arbeit warten.

    Sortiert nach Verzeichnisnamen — der trägt den Zeitstempel, also ist das die
    Reihenfolge des Eingangs. Ein Auftrag, der zuerst kam, wird zuerst bedient; alles
    andere wäre für den Wartenden nicht nachvollziehbar.

    Verzeichnisse ohne Laufzettel und solche mit unlesbarem Laufzettel werden
    **übersprungen, nicht gemeldet** — sie sind der Normalfall, während die Brücke gerade
    schreibt. Wer sie melden wollte, bekäme bei jedem Durchlauf eine Warnung über einen
    Ordner, der eine Sekunde später in Ordnung ist.
    """
    ordner = Path(store)
    if not ordner.is_dir():
        return []
    treffer = []
    for d in sorted(ordner.iterdir()):
        if not d.is_dir() or not _ist_auftragsordner(d.name):
            continue
        zettel = d / DATEI_LAUFZETTEL
        if not zettel.is_file():
            continue
        try:
            status = json.loads(zettel.read_text(encoding="utf-8")).get("status")
        except (json.JSONDecodeError, UnicodeDecodeError, OSError):
            continue
        if nur_status is None or status in nur_status:
            treffer.append(d)
    return treffer


def setze_status(verzeichnis, status: str, *, fehler: str | None = None) -> dict:
    """Den Laufzettel fortschreiben — und nur ihn.

    Der Laufzettel ist das, worauf die fremde Oberfläche schaut. Wer ihn nicht
    fortschreibt, lässt einen Auftrag für immer auf „läuft" stehen; wer ihn zu früh auf
    ``done`` setzt, lässt eine Oberfläche ein Ergebnis suchen, das es nicht gibt.

    Geschrieben wird **atomar** (erst daneben, dann umbenannt). Die fremde Oberfläche
    liest im Sekundentakt; ein halb geschriebener Laufzettel wäre für sie ein
    JSON-Fehler, und sie hätte recht.

    Raises:
        BrueckenError: unbekannter Status, oder der Laufzettel fehlt.
    """
    if status not in STATUSSE:
        raise BrueckenError(
            f"Unbekannter Status {status!r}. Erlaubt: {', '.join(STATUSSE)}. Es wird "
            f"nicht auf einen Vorgabewert zurückgesetzt — welcher gilt, kann dieses "
            f"Modul nicht für den Aufrufer entscheiden."
        )
    ordner = Path(verzeichnis)
    ziel = ordner / DATEI_LAUFZETTEL
    with laufzettel_sperre(ziel):
        return _setze_status_gesperrt(ziel, status, fehler)


def _setze_status_gesperrt(ziel: Path, status: str, fehler) -> dict:
    laufzettel = _lies_json(ziel, "Laufzettel (job.json)")
    laufzettel["status"] = status
    laufzettel["updated_at"] = _jetzt()
    # WER RECHNET, steht seit dem 07.10.2026 im Laufzettel. Die Brücke führt dafür `worker`
    # und `worker_seit` (Zeitpunkt der Übernahme); ohne sie leitete sie für unsere Aufträge
    # «abholer» nur ab, und die Oberfläche schrieb unter das Bild «HERKUNFT UNBEKANNT»
    # (Befund der HomeStation in auf-20261006-248). `setdefault`: Hat ein anderer Weg die
    # Übernahme schon vermerkt, bleibt sie stehen — überschrieben wird nie.
    if status == STATUS_RUNNING:
        laufzettel.setdefault(FELD_WORKER, WORKER_ABHOLER)
        laufzettel.setdefault(FELD_WORKER_SEIT, laufzettel["updated_at"])
    if fehler is not None:
        laufzettel["error"] = fehler
    # Nur `running` haelt sich an ein inzwischen gesetztes `cancelled` (Geraeteprobe
    # 20.10.2026): Das ist der Uebergang, der einen Abbruch ueberschreiben konnte. Ein
    # ausdruecklich gesetzter Endzustand bleibt die Sache des Aufrufers — der Abholer sieht
    # vor `done` selbst nach (`abholer._steht_abgebrochen_in`).
    if status == STATUS_RUNNING:
        _laufzettel_zurueckschreiben(ziel, laufzettel)
    else:
        _schreibe_atomar(ziel, laufzettel)
    return laufzettel


def vermerke_grund(verzeichnis, grund: str) -> dict:
    """Warum dieser Auftrag **liegen bleibt** — in den Laufzettel, ohne den Status anzufassen.

    Der Gegenstück zu ``setze_status(..., fehler=...)`` für den Fall, der **kein Fehler
    ist**: Der Auftrag wartet zu Recht, weil die Karte belegt ist oder weil die fremde
    Freigabe nicht gilt. ``status`` bleibt darum ``queued`` — er beschreibt richtig, was
    los ist. Was fehlte, war das WARUM.

    Geschrieben wird :data:`FELD_MELDUNG`, das Feld ihres eigenen Vertrags (siehe dort).
    **Kein neues Feld, keine Vertragsänderung** — nur eine Leitung, die auf beiden Seiten
    gebaut war und in der Mitte nicht angeschlossen.

    *Ob die Oberfläche es HEUTE anzeigt, ist eine andere Frage und liegt drüben*:
    ``NodeCanvas.tsx`` liest ``j.message`` bislang nur im Zweig ``kein-render-worker``
    und beschriftet ``queued`` fest mit ``WARTET_ABHOLER_LABEL``. Das ist ihr Repo und
    ihr Handgriff; unserer ist, den Grund überhaupt erst hinzuschreiben. Eine Leitung,
    die auf unserer Seite endet, ist auf unserer Seite zu Ende gebaut.

    Args:
        grund: Klartext. Leerer Text löscht den Vermerk — ein Auftrag, der wieder läuft,
            soll nicht die Begründung von gestern tragen.

    Returns:
        Den fortgeschriebenen Laufzettel.

    Raises:
        BrueckenError: der Laufzettel fehlt oder ist unlesbar.
    """
    ordner = Path(verzeichnis)
    ziel = ordner / DATEI_LAUFZETTEL
    with laufzettel_sperre(ziel):
        laufzettel = _lies_json(ziel, "Laufzettel (job.json)")
        text = str(grund or "").strip()
        if text:
            laufzettel[FELD_MELDUNG] = text
        else:
            laufzettel.pop(FELD_MELDUNG, None)
        laufzettel["updated_at"] = _jetzt()
        _laufzettel_zurueckschreiben(ziel, laufzettel)
    return laufzettel


def pruefe_fortschritt(progress) -> dict:
    """Einen Fortschritt gegen die Abmachung prüfen und als neues Wörterbuch zurückgeben.

    Geprüft wird hier und nicht erst drüben: Ein Feld, das ihr Vertrag abweist, liesse
    dort den ganzen Laufzettel durchfallen — und dann sähe man nicht einmal mehr den
    Status. Lieber kein Fortschritt als ein unlesbarer Auftrag.

    Raises:
        BrueckenError: Form, Phase oder Wertebereich stimmen nicht.
    """
    if not isinstance(progress, dict):
        raise BrueckenError(f"Fortschritt muss ein Wörterbuch sein, war {type(progress).__name__}.")
    unbekannt = set(progress) - {"phase", "pct", "kamera_i", "kamera_n", "vorschau", "rest_s"}
    if unbekannt:
        raise BrueckenError(f"Fortschritt mit unbekannten Feldern: {sorted(unbekannt)}.")
    if progress.get("phase") not in FORTSCHRITT_PHASEN:
        raise BrueckenError(f"Unbekannte Phase {progress.get('phase')!r}. Erlaubt: "
                            f"{', '.join(FORTSCHRITT_PHASEN)}.")
    pct = progress.get("pct")
    if isinstance(pct, bool) or not isinstance(pct, (int, float)) or not 0 <= pct <= 1:
        raise BrueckenError(f"pct muss eine Zahl in 0..1 sein, war {pct!r}.")
    for feld in ("kamera_i", "kamera_n"):
        wert = progress.get(feld)
        if wert is not None and (isinstance(wert, bool) or not isinstance(wert, int)
                                 or wert < 1):
            raise BrueckenError(f"{feld} muss eine ganze Zahl ab 1 sein, war {wert!r}.")
    vorschau = progress.get("vorschau")
    if vorschau is not None and not _ist_flacher_name(vorschau):
        raise BrueckenError(f"vorschau muss ein flacher Dateiname sein, war {vorschau!r}.")
    rest = progress.get("rest_s")
    if rest is not None and (isinstance(rest, bool) or not isinstance(rest, (int, float))
                             or rest < 0):
        raise BrueckenError(f"rest_s muss None oder eine Zahl ab 0 sein, war {rest!r}.")
    return dict(progress)


def _ist_flacher_name(name) -> bool:
    """Ein Segment, kein Pfad — so holt ``/jobs/{id}/artifacts/{name}`` die Datei."""
    return (isinstance(name, str) and bool(name) and "/" not in name and "\\" not in name
            and not name.startswith("."))


def lies_status(verzeichnis) -> str | None:
    """Der Status, wie er **jetzt** im Laufzettel steht — für den Blick auf einen Abbruch.

    Der Abbruch drüben ist kooperativ: ``/cancel`` setzt ``cancelled`` in den Laufzettel und
    wartet, dass der Rechnende es liest. Dies ist das Lesen.
    """
    return _lies_json(Path(verzeichnis) / DATEI_LAUFZETTEL, "Laufzettel (job.json)").get("status")


def artefakt_bereitstellen(verzeichnis, quelle, name: str) -> str:
    """Eine Datei unter einem flachen Namen in den Auftragsordner legen (atomar).

    Dieselbe Zustellung wie bei Bildern und Ebenen: Der Empfänger holt über den blossen
    Namen, also muss die Datei unter diesem Namen dort liegen.

    Raises:
        BrueckenError: kein flacher Name, oder die Quelle fehlt.
    """
    if not _ist_flacher_name(name):
        raise BrueckenError(f"Kein flacher Artefaktname: {name!r}.")
    quelle = Path(quelle)
    if not quelle.is_file():
        raise BrueckenError(f"Die Datei für {name!r} fehlt.")
    ziel = Path(verzeichnis) / name
    if quelle.resolve() != ziel.resolve():
        _kopiere_atomar(quelle, ziel)
    return name


def setze_fortschritt(verzeichnis, progress) -> dict:
    """Den Fortschritt in den Laufzettel schreiben — **ohne** den Status anzufassen.

    Wie :func:`vermerke_grund`: gelesen, ein Feld ersetzt, alles andere bleibt, atomar
    zurückgeschrieben. ``progress=None`` streicht das Feld. Die Oberfläche liest im
    Sekundentakt; ein halber Laufzettel wäre für sie ein Fehler.

    Raises:
        BrueckenError: Laufzettel fehlt, oder der Fortschritt passt nicht zur Abmachung.
    """
    ziel = Path(verzeichnis) / DATEI_LAUFZETTEL
    geprueft = None if progress is None else pruefe_fortschritt(progress)
    with laufzettel_sperre(ziel):
        laufzettel = _lies_json(ziel, "Laufzettel (job.json)")
        if geprueft is None:
            laufzettel.pop(FELD_FORTSCHRITT, None)
        else:
            laufzettel[FELD_FORTSCHRITT] = geprueft
        laufzettel["updated_at"] = _jetzt()
        _laufzettel_zurueckschreiben(ziel, laufzettel)
    return laufzettel


def setze_teilbild(verzeichnis, name: str) -> dict:
    """Das Teilbild eines abgebrochenen Auftrags nennen — nur, wenn er ``cancelled`` ist.

    Die Abmachung erlaubt das Feld allein bei ``cancelled``. Steht der Auftrag anders, wird
    nichts geschrieben und laut abgewiesen: Ein Teilbild an einem fertigen Auftrag sähe aus
    wie ein zweites Ergebnis. Die Datei muss schon unter ``name`` im Ordner liegen
    (:func:`artefakt_bereitstellen`).

    Raises:
        BrueckenError: Laufzettel fehlt, Status nicht ``cancelled``, Name nicht flach.
    """
    ordner = Path(verzeichnis)
    ziel = ordner / DATEI_LAUFZETTEL
    with laufzettel_sperre(ziel):
        return _setze_teilbild_gesperrt(ordner, ziel, name)


def _setze_teilbild_gesperrt(ordner: Path, ziel: Path, name: str) -> dict:
    laufzettel = _lies_json(ziel, "Laufzettel (job.json)")
    if laufzettel.get("status") != STATUS_CANCELLED:
        raise BrueckenError(
            f"Ein Teilbild gibt es nur bei {STATUS_CANCELLED!r}; der Auftrag steht auf "
            f"{laufzettel.get('status')!r}.")
    if not _ist_flacher_name(name) or not (ordner / name).is_file():
        raise BrueckenError(f"Teilbild {name!r} liegt nicht als Datei im Auftragsordner.")
    laufzettel[FELD_TEILBILD] = name
    laufzettel["updated_at"] = _jetzt()
    _schreibe_atomar(ziel, laufzettel)
    return laufzettel


def schreibe_ergebnis(verzeichnis, bilder, *, job_id: str | None = None,
                      geometrie_urteil=None, stil_urteil=None, zeiten=None,
                      nicht_gerendert=(), je_kamera=None,
                      status: str = STATUS_DONE, uebersprungen: bool = False,
                      engine=None, ebenen=None, grundlage=None, guete=None,
                      angewandt=None) -> dict:
    """Das Ergebnis danebenlegen und den Laufzettel fortschreiben — in dieser Reihenfolge.

    **Die Reihenfolge ist die ganze Sorgfalt dieser Funktion.** Die fremde Oberfläche
    liest den Laufzettel; steht dort ``done``, holt sie das Ergebnis. Wer den Laufzettel
    zuerst setzt, erzeugt ein Zeitfenster, in dem sie ein Ergebnis sucht, das noch nicht
    da ist — und einen Fehler meldet, den niemand nachstellen kann.

    Args:
        bilder: Pfade oder Namen der erzeugten Bilder. Sie werden auf **relative Namen**
            gekürzt: Ihre Oberfläche holt sie über einen Endpunkt, der nur den Dateinamen
            kennt (``/jobs/{id}/artifacts/{name}``). Ein absoluter Pfad ginge dort ins
            Leere — und trüge nebenbei einen Rechnernamen nach draussen (Regel 3).
        job_id: Ohne Angabe aus dem Laufzettel gelesen.
        uebersprungen: Der Auftrag trug ``skip: true``. Wird nach
            :func:`aiimaging.kosmo_szene.als_ergebnis` durchgereicht, damit im Ergebnis
            **abbestellt** steht und nicht **ungeprüft** — zwei verschiedene Lagen, und
            nur eine davon verlangt einen zweiten Lauf.

    Returns:
        Das geschriebene Ergebnis, wie es in der Datei steht.
    """
    ordner = Path(verzeichnis)
    laufzettel = _lies_json(ordner / DATEI_LAUFZETTEL, "Laufzettel (job.json)")
    kennung = job_id or laufzettel.get("job_id")
    if not kennung:
        raise BrueckenError(
            "Kein 'job_id' — weder übergeben noch im Laufzettel. Ein Ergebnis ohne "
            "Kennung lässt sich keinem Auftrag zuordnen."
        )

    # ZUERST die Bilder dorthin legen, wo der Empfaenger sie holt — siehe
    # `_bereitgestellte_namen`. Danach erst das Ergebnis, das ihre Namen nennt, und ganz
    # zuletzt der Status. Jede andere Reihenfolge nennt Namen, die noch ins Leere zeigen.
    namen = _bereitgestellte_namen(ordner, bilder)
    ergebnis = kosmo_szene.als_ergebnis(
        kennung, namen, geometrie_urteil=geometrie_urteil,
        stil_urteil=stil_urteil, zeiten=zeiten, uebersprungen=uebersprungen,
        nicht_gerendert=nicht_gerendert, je_kamera=je_kamera, engine=engine,
        grundlage=grundlage,
        # Entscheid 104: 'vorschau' | 'voll', nur wenn bestellt — auf beiden Wegen gleich.
        guete=guete,
        # Was der Heim-PC fuer Stimmung, Kamera und Oberflaeche gerechnet hat (20.10.2026).
        angewandt=angewandt,
        ebenen=ebenen_bereitstellen(ordner, ebenen))

    # WAS BEURTEILT WURDE (A1521), vor dem Ergebnis: Danach kann jemand die Datei austauschen.
    from . import knotenweg     # spaet: `knotenweg` braucht dieses Modul
    knotenweg.merke_bildstaende(ordner, [*(bilder or []), *_ebenen_dateien(ergebnis)])

    # ZUERST das Ergebnis, DANN der Laufzettel — siehe Docstring.
    _schreibe_atomar(ordner / DATEI_ERGEBNIS, kosmo_szene.nur_vertragsfelder(ergebnis))
    setze_status(ordner, status)
    return ergebnis


def _ebenen_dateien(ergebnis: dict) -> list[str]:
    return [e["datei"] for e in ergebnis.get("ebenen") or () if isinstance(e, dict) and e.get("datei")]


def ebenen_bereitstellen(ordner, ebenen) -> list[dict] | None:
    """Die bestellten Ebenen flach in den Auftragsordner kopieren (E124, Schritt 1).

    Dieselbe Naht wie bei den Bildern (siehe :func:`_bereitgestellte_namen`): Der Empfaenger
    holt über den blossen Namen, also muss die Datei unter diesem Namen im Ordner liegen.
    Das Feld ``quelle`` — ein Pfad dieser Maschine — wird gestrichen (Regel 3). Eine Ebene,
    deren Quelle beim Kopieren fehlt, bekommt ``datei: None`` und einen Grund, statt einen
    Namen zu nennen, der ins Leere zeigt.
    """
    if not ebenen:
        return None
    ordner = Path(ordner)
    aus: list[dict] = []
    for e in ebenen:
        e = dict(e)
        quelle = e.pop("quelle", None)
        if e.get("datei"):
            if not quelle or not Path(quelle).is_file():
                e.update(datei=None, bedeutung=None,
                         grund="Die Datei war beim Zustellen nicht mehr da.")
            elif Path(quelle).resolve() != (ordner / e["datei"]).resolve():
                _kopiere_atomar(Path(quelle), ordner / e["datei"])
        aus.append(e)
    return aus


def _bereitgestellte_namen(ordner: Path, bilder) -> list[str]:
    """Die Bilder unter ihrem **blossen Namen** in den Auftragsordner legen.

    **Der Befund, aus dem das entstand (Demolauf 13, 01.09.2026).** Die Kette lief zum
    ersten Mal von der Analyse bis zum Bild durch — drei Bilder auf der Platte, Auftrag
    auf ``done`` — und der Render-Knoten der fremden Oberflaeche zeigte woertlich
    *«Bild nicht ladbar»*.

    Der Grund ist eine Naht, kein Fehler in einem Glied. Beide Seiten hatten recht:

    * :func:`schreibe_ergebnis` kuerzt die Bildpfade auf **blosse Namen**, weil der
      Endpunkt der Gegenseite nur Namen kennt (``GET /jobs/{id}/artifacts/{name}``).
      Das steht seit jeher genau so in ihrem Docstring.
    * Die Gegenseite loest diesen Namen unter **ihrem** Auftragsordner auf und weist
      jeden Namen mit ``/`` darin ausdruecklich ab (Pfadwaechter gegen Schreibziel-
      Injektion).
    * Geschrieben werden die Bilder aber **je Kamera in einem Unterordner** und seit dem
      01.09. ausserdem unter einer dauerhaften Ausgabewurzel, weil der Auftragsordner auf
      dieser Maschine im fluechtigen Speicher liegt.

    Es fehlte also nicht die Datei und nicht der Endpunkt, sondern der **Schritt
    dazwischen**. Er hat nie existiert: Auch vor der dauerhaften Ausgabewurzel lagen die
    Bilder eine Ebene tiefer, als der Name behauptete. Aufgefallen ist es erst, als ein
    Lauf weit genug kam, um danach zu fragen.

    **Kopiert, nicht verknuepft.** Ein Symlink zeigte aus dem Auftragsordner hinaus, und
    der Pfadwaechter der Gegenseite loest auf und vergleicht — ein Bild ausserhalb ihres
    Ablageortes bekaeme sie zu Recht nicht heraus. Ein harter Link ginge ueber
    Dateisystemgrenzen ohnehin nicht.

    Die Ausgabewurzel bleibt die **Ablage**; der Auftragsordner ist die **Zustellung**.
    Zwei Aufgaben, zwei Orte, und diese Funktion ist die Bruecke.

    Returns:
        Die Namen in der Reihenfolge der Eingabe — das, was ins Ergebnis geschrieben wird.

    Raises:
        BrueckenError: wenn zwei verschiedene Bilder auf denselben Namen fielen. Dann
            koennte der Empfaenger sie nicht auseinanderhalten, und eine stillschweigende
            Ueberschreibung liesse ihn ein Bild fuer ein anderes halten.
    """
    ordner = Path(ordner)
    namen: list[str] = []
    quelle_je_name: dict[str, Path] = {}
    for eintrag in (bilder or []):
        quelle = Path(eintrag)
        name = quelle.name
        frueher = quelle_je_name.get(name)
        if frueher is not None and frueher != quelle:
            raise BrueckenError(
                f"Zwei verschiedene Bilder tragen den Namen {name!r}. Der Empfaenger holt "
                f"sie ueber den blossen Namen und koennte sie nicht unterscheiden — "
                f"darum wird hier abgebrochen statt eines mit dem anderen zu ueberschreiben."
            )
        quelle_je_name[name] = quelle
        namen.append(name)

        ziel = ordner / name
        if not quelle.is_file():
            # Kein Abbruch: `render.rendere` hat die Datei bereits nachgewiesen; faellt sie
            # zwischen dort und hier weg, ist das ein Befund ueber die Platte. Der Name
            # bleibt im Ergebnis, und der Empfaenger bekommt von seinem Endpunkt ein
            # ehrliches 404 statt einer Datei, die etwas anderes zeigt.
            continue
        if quelle.resolve() == ziel.resolve():
            continue
        _kopiere_atomar(quelle, ziel)
    return namen


def _kopiere_atomar(quelle: Path, ziel: Path) -> None:
    """Erst daneben, dann umbenennen — wie :func:`_schreibe_atomar`, nur fuer Bytes.

    Die fremde Oberflaeche fragt im Sekundentakt; ein halb kopiertes PNG waere fuer sie
    ein kaputtes Bild und nicht ein fehlendes.
    """
    with open(quelle, "rb") as woher, ersetze(ziel) as wohin:
        shutil.copyfileobj(woher, wohin)


#: Kann dieses System relativ zu einem geöffneten Ordner arbeiten? Linux und macOS ja, Windows nicht.
_IM_ORDNER = os.open in os.supports_dir_fd and hasattr(os, "O_NOFOLLOW")


@contextmanager
def _offener_ordner(ordner: Path, *, auch_verweis: bool = False, unter: str | None = None):
    """Den Ordner öffnen und festhalten: Wird er danach ausgetauscht, trifft es uns nicht (A1491).

    ``unter`` ist ein Ordner direkt darin; er entsteht, wenn er fehlt, und gilt dann statt ``ordner``.

    Raises:
        OSError: Er fehlt, oder an seiner Stelle liegt ein Verweis.
    """
    if not _IM_ORDNER:                     # pragma: no cover  (Windows, siehe :func:`ersetze`)
        if not auch_verweis and (ordner.is_symlink() or getattr(os.path, "isjunction", bool)(ordner)):
            raise OSError(errno.ELOOP, "Der Ordner ist ein Verweis")
        if unter:
            (ordner / unter).mkdir(exist_ok=True)
            with _offener_ordner(ordner / unter):
                yield None
            return
        yield None
        return
    griff = os.open(ordner, os.O_RDONLY | os.O_DIRECTORY | (0 if auch_verweis else os.O_NOFOLLOW))
    try:
        if unter:
            with suppress(FileExistsError):
                os.mkdir(unter, dir_fd=griff)
            oben, griff = griff, os.open(unter, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=griff)
            os.close(oben)
        yield griff
    finally:
        os.close(griff)


@contextmanager
def ersetze(ziel, *, unter: str | None = None):
    """Eine Datei im Auftragsordner als Ganzes ersetzen: ``with ersetze(ziel) as datei`` (Bytes).

    ``unter``: Sie kommt in diesen Ordner neben ``ziel``. Als Teil von ``ziel`` dürfte er es nicht
    heissen, denn geprüft wird nur der Ordner, in dem eine Datei liegt, nicht der Weg dorthin.

    **Folgt nie einem Verweis (A1491, B5).** Im Auftragsordner schreibt vielleicht noch jemand, etwa
    über einen geteilten Ordner. Die Zwischendatei hat darum jedes Mal einen neuen Namen und wird nur
    angelegt, wenn es ihn noch nicht gibt; danach nimmt sie den Platz des Ziels ein. Lag dort ein
    Verweis, ist er weg, und worauf er zeigte, bleibt heil.

    Unter Windows geht das nicht relativ zum geöffneten Ordner. Tauscht dort jemand den Ordner genau
    zwischen Prüfen und Schreiben aus, hilft das nicht.
    """
    ziel = Path(ziel)
    with (_offener_ordner(ziel.parent, unter=unter) as ordner,
          ersetze_im(ordner, ziel.parent / (unter or ""), ziel.name) as datei):
        yield datei


@contextmanager
def ersetze_im(ordner, pfad: Path, name: str):
    """Der Kern von :func:`ersetze`: im geöffneten ``ordner``, unter Windows (``None``) in ``pfad``."""
    def ort(n: str):
        return n if ordner is not None else pfad / n
    zwischen = ort(f".{secrets.token_hex(8)}.teil")
    griff = os.open(zwischen, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0)
                    | getattr(os, "O_BINARY", 0), 0o666, dir_fd=ordner)
    try:
        with open(griff, "wb") as datei:
            yield datei
        os.replace(zwischen, ort(name), src_dir_fd=ordner, dst_dir_fd=ordner)
    except BaseException:
        with suppress(OSError):
            os.unlink(zwischen, dir_fd=ordner)
        raise


#: Neben dem Laufzettel: die Datei, auf die sich alle Schreiber des Laufzettels sperren.
SPERRE_ENDUNG = ".sperre"


@contextmanager
def laufzettel_sperre(ziel):
    """Exklusiv schreiben: Lesen–Ändern–Zurückschreiben des Laufzettels unter einer Sperre.

    **Anlass (Geräteprobe der HomeStation, 20.10.2026):** ``knotenweg.abbrechen`` und
    :func:`setze_fortschritt` schrieben beide den ganzen Laufzettel, ohne Sperre. Fiel der
    Abbruch zwischen Lesen und Zurückschreiben des Fortschritts, schrieb der Fortschritt
    ``running`` über ``cancelled`` — der Abbruch war weg. Gesperrt wird über ``flock`` auf
    einer Nebendatei (der Laufzettel selbst wird atomar ersetzt, eine Sperre auf ihm
    hielte nicht). Ohne ``fcntl`` (kein POSIX) bleibt nur die Wache in
    :func:`_laufzettel_zurueckschreiben`.
    """
    try:
        import fcntl                       # POSIX: HomeStation und Mac
    except ImportError:                    # pragma: no cover — Windows
        yield
        return
    pfad = Path(ziel).with_name(Path(ziel).name + SPERRE_ENDUNG)
    # Die Ablage selbst darf ein Verweis sein, der Ordner eines Auftrags nicht.
    with (_offener_ordner(pfad.parent, auch_verweis=Path(ziel).name != DATEI_LAUFZETTEL) as ordner,
          _sperrdatei(pfad.name, ordner) as griff):
        fcntl.flock(griff.fileno(), fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(griff.fileno(), fcntl.LOCK_UN)


def _sperrdatei(name: str, ordner: int):
    """Die Sperrdatei öffnen. Liegt an ihrer Stelle ein Verweis, kommt er weg, nicht sein Ziel (A1491)."""
    for versuch in range(3):
        try:
            return open(os.open(name, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o666, dir_fd=ordner), "r+b",
                        buffering=0)
        except OSError as fehler:
            if fehler.errno != errno.ELOOP or versuch == 2:
                raise
            with suppress(FileNotFoundError):
                os.unlink(name, dir_fd=ordner)


def _laufzettel_zurueckschreiben(ziel: Path, laufzettel: dict) -> None:
    """Zurückschreiben — und ein ``cancelled``, das inzwischen dasteht, **behalten**.

    Die zweite Hälfte der Sicherung neben :func:`laufzettel_sperre`: Steht auf der Platte
    ``cancelled`` und will dieser Schreiber etwas anderes, bleibt ``cancelled`` mit seiner
    Meldung. Ein Abbruch ist ein Endzustand (wie in ``jobs``); kein Fortschritt, kein
    ``running`` und kein ``done`` hebt ihn auf.
    """
    try:
        jetzt = json.loads(Path(ziel).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        jetzt = {}
    if (isinstance(jetzt, dict) and jetzt.get("status") == STATUS_CANCELLED
            and laufzettel.get("status") != STATUS_CANCELLED):
        laufzettel["status"] = STATUS_CANCELLED
        if jetzt.get(FELD_MELDUNG):
            laufzettel[FELD_MELDUNG] = jetzt[FELD_MELDUNG]
    _schreibe_atomar(ziel, laufzettel)


def _schreibe_atomar(ziel: Path, inhalt: dict) -> None:
    """Erst daneben schreiben, dann umbenennen.

    Die fremde Oberfläche liest im Sekundentakt. Ein halb geschriebenes JSON wäre für sie
    ein Fehler, und sie hätte recht — dieselbe Vorsicht wie in ``aiimaging.jobs``.
    """
    with ersetze(ziel) as datei:
        datei.write(json.dumps(inhalt, indent=2, ensure_ascii=False).encode("utf-8"))
