"""Unsere eigene Auftragsablage als Quelle für den Abholer.

Der Befund, der dieses Modul nötig gemacht hat
----------------------------------------------
Nachgezählt am 26.08.2026: ``werkzeuge.enqueue_render`` — der MCP-Einlass, also der Weg,
den ein Knoten in KosmoOrbit nimmt — legte den Auftrag unter ``job_verzeichnis()`` ab.
``grep`` über ``src`` und ``tools`` ergab **genau einen** Leser dieses Verzeichnisses:
``query_render``, die Statusabfrage. Der Abholer las die **Brücke**, ``tools/homeworker.py``
das Repo.

    Ein Knoten in KosmoOrbit konnte einen Render bestellen, und niemand führte ihn aus.

Mit Freigabe-Token ging der Auftrag sogar auf ``queued`` — er sah also aus, als sei er
unterwegs. Das ist dieselbe Sorte Befund wie die toten Kanten dieser Woche, nur an der
Naht, die uns überhaupt erst zu einem Teil von KosmoOrbit macht.

Warum eine zweite Quelle und kein zweiter Ausführer
---------------------------------------------------
Der Abholer trägt die Riegel vor dem Render, die Kameraschleife, die Startwertauswahl und
die Doppel-QA. Ihn zur zweiten Quelle zu öffnen kostet dieses Modul; die MCP-Naht zum
zweiten Ausführer auszubauen hiesse, dieselbe Fachlogik ein zweites Mal zu bauen — mit
zwei Sätzen von Zusagen, die auseinanderlaufen, sobald einer der beiden gepflegt wird.
**Regel 4 sagt dasselbe: Die MCP-Schicht ist Übersetzung, keine Logik.**

Die Form der Ablage
-------------------
Ein Auftrag ist ein **Verzeichnis** ``<store>/<job_id>/`` mit ``<job_id>.json`` darin —
dieselbe Form wie bei der Brücke, damit Befund, Vertragsergebnis und Ausgabeordner
danebenliegen können. Vorher lagen die Auftragsdateien flach nebeneinander; ein Befund
hätte dann keinen Ort gehabt.

Was dieses Modul mit ``bruecke`` gemeinsam hat, ist kein Zufall: Beide bedienen dieselben
sechs Namen, die der Abholer braucht (``QUELLEN_FEHLER``, ``STATUS_RUNNING``,
``STATUS_ERROR``, ``offene_auftraege``, ``laufzettel_pfad``, ``lies_auftrag``,
``setze_status``, ``schreibe_ergebnis``). Das ist der ganze Vertrag einer Quelle.

Seit dem 20.10.2026 kommen vier dazu, die der Abholer **während** eines Laufs braucht:
``lies_status`` (sieht er einen Abbruch?), ``artefakt_bereitstellen``, ``setze_fortschritt``
und ``setze_teilbild``. Fehlen sie einer Quelle, rechnet der Abholer wie bisher, nur ohne
Fortschritt und ohne Teilbild.
"""
from __future__ import annotations

from pathlib import Path

from aiimaging import bruecke, einlass, jobs, kosmo_naht, kosmo_szene

#: Die Statuswerte, die der Abholer setzt. Sie kommen aus ``jobs`` und heissen dort
#: gleich wie im fremden Vertrag — eine der wenigen Stellen, an denen sich die beiden
#: Vokabulare von selbst decken.
STATUS_QUEUED = jobs.STATUS_QUEUED
STATUS_RUNNING = jobs.STATUS_RUNNING
STATUS_ERROR = jobs.STATUS_ERROR
STATUS_DONE = jobs.STATUS_DONE
STATUS_CANCELLED = jobs.STATUS_CANCELLED

#: Der Fehler, den der Abholer beim Lesen abfängt. Die Brücke nennt ihn
#: ``BrueckenError``; welcher es ist, entscheidet die Quelle, nicht der Abholer.
QUELLEN_FEHLER = jobs.JobError

#: Wie das Vertragsergebnis heisst — derselbe Name wie bei der Brücke, weil ihn ihre
#: Oberfläche liest und ein zweiter Name nur ein zweiter Ort zum Nachsehen wäre.
DATEI_ERGEBNIS = "render-result.json"


def laufzettel_pfad(verzeichnis) -> Path:
    """Die Datei, an deren Änderungszeit ein Waisenlauf erkannt wird.

    Bei der Brücke ist es ``job.json``, hier die Auftragsdatei selbst. Der Abholer fragt
    danach, statt einen festen Dateinamen anzunehmen — sonst hätte die zweite Quelle den
    Waisenfund still ausgeschaltet, und das wäre genau die Art Lücke, gegen die dieses
    Modul gebaut ist.
    """
    ordner = Path(verzeichnis)
    return ordner / f"{ordner.name}{jobs.DATEI_ENDUNG}"


def offene_auftraege(store, *, nur_status=(STATUS_QUEUED,)) -> list[Path]:
    """Alle Auftragsverzeichnisse, die auf Arbeit warten — ältestes zuerst.

    Sortiert nach Verzeichnisnamen; die Kennung trägt den Zeitstempel, also ist das die
    Reihenfolge des Eingangs.

    Verzeichnisse ohne oder mit unlesbarer Auftragsdatei werden **übersprungen, nicht
    gemeldet** — dieselbe Entscheidung wie bei der Brücke: Sie sind der Normalfall,
    während gerade geschrieben wird.
    """
    ordner = Path(store)
    if not ordner.is_dir():
        return []
    treffer = []
    for d in sorted(ordner.iterdir()):
        if not d.is_dir():
            continue
        try:
            satz = jobs.lies_job(d.name, d)
        except (jobs.JobError, FileNotFoundError, OSError):
            continue
        if nur_status is None or satz.get("status") in nur_status:
            treffer.append(d)
    return treffer


def lies_auftrag(verzeichnis, *, fremde_freigabe_gilt: bool = False) -> dict:
    """Einen eigenen Auftrag in die Form lesen, die der Abholer erwartet.

    Args:
        fremde_freigabe_gilt: **Hat hier keine Bedeutung** und wird nur angenommen, damit
            beide Quellen denselben Aufruf vertragen. Der Schalter betrifft den Token der
            fremden Brücke; unsere Ablage prägt keinen — sie führt gar keinen (siehe
            ``jobs._wehre_token_in_params_ab``), und die Freigabe steckt bereits im
            Status. Wer ihn hier setzt, bekommt das als Warnung gesagt statt einer
            stillen Nichtwirkung.

    **Führt die Ablage ein Tokenbuch** (seit 23.09.2026), genügt das Statuswort nicht:
    Ein ``queued``-Auftrag gilt dann nur als freigegeben, wenn das Buch den Abdruck
    seines Tokens als verbraucht für genau diesen Auftrag führt
    (:func:`aiimaging.jobs.freigabe_im_buch`); sonst steht der Grund unter ``maengel``,
    und der Abholer lässt ihn liegen. Ohne Buch gilt wie bisher das Statuswort.

    Returns:
        Dieselben Felder wie :func:`aiimaging.bruecke.lies_auftrag`, plus ``hochachse``
        und ``ausserhalb``: Angaben, die unser MCP-Eingang kennt und für die
        ``kosmovis.render-scene/v1`` **kein Feld hat** (siehe
        :data:`aiimaging.kosmo_naht.NICHT_IM_VERTRAG`). Sie stehen daneben statt in einem
        Feld, das drüben niemand liest.

    Raises:
        QUELLEN_FEHLER: Verzeichnis oder Auftragsdatei fehlen oder sind unlesbar — oder
            der Auftrag ergibt keine lesbare Szene.
    """
    ordner = Path(verzeichnis)
    if not ordner.is_dir():
        raise QUELLEN_FEHLER(f"Kein Auftragsverzeichnis: {ordner}")

    satz = jobs.lies_job(ordner.name, ordner)

    warnungen: list[str] = []
    maengel: list[str] = []

    if fremde_freigabe_gilt:
        warnungen.append(
            "`fremde_freigabe_gilt` wurde gesetzt, betrifft aber allein den Token der "
            "fremden Brücke. Dieser Auftrag stammt aus unserer eigenen Ablage; seine "
            "Freigabe steht im Status. Der Schalter bewirkt hier nichts."
        )

    try:
        uebersetzt = kosmo_naht.als_render_scene(satz)
    except kosmo_naht.NahtError as fehler:
        raise QUELLEN_FEHLER(f"Auftrag nicht als Szene lesbar: {fehler}") from fehler
    warnungen.extend(uebersetzt["hinweise"])

    # EINE UNLESBARE SZENE IST EIN FEHLER DIESES AUFTRAGS, nicht des Durchgangs
    # (Befund 23.09.2026). Der Abholer faengt nur QUELLEN_FEHLER; was `lies_szene` sonst
    # wirft, riss `hole_einen` und mit ihm `durchgang` heraus, und kein weiterer Auftrag
    # der Ablage wurde angesehen. Dasselbe Vorbild wie `NahtError` direkt darueber.
    #
    # BERICHTIGT IN DER RUNDE 7c (23.09.2026). Hier stand, `samples: "viele"` werde am
    # MCP-Einlass angenommen und `lies_szene` werfe dann ValueError — seit der Runde 7b
    # stimmt beides nicht mehr: Der Einlass weist ab, und `lies_szene` nennt die Zahl als
    # Mangel. Damit loeste kein Waechter diesen Fang mehr aus, und nachgestellt wurde,
    # dass er zu schmal war: `samples` mit 400 Stellen warf OverflowError aus
    # `lies_zahl`, und den fing hier niemand (die Bruecke schon). Seither faengt diese
    # Quelle `kosmo_szene.LESEFEHLER` — dieselben Fehlerarten wie die Bruecke. Bewacht in
    # tests/test_runde7b_einlass.py mit einer Attrappe fuer `lies_szene`, die auf BEIDEN
    # Wegen dieselben Fehlerarten wirft.
    try:
        szene = kosmo_szene.lies_szene(uebersetzt["szene"])
    except kosmo_szene.LESEFEHLER as fehler:
        nachsatz = "" if isinstance(fehler, kosmo_szene.SzenenError) else (
            ". Ein Feld liess sich nicht deuten, und die Pruefung in `lies_szene` hat es "
            "nicht als Mangel benannt — das gehoert dort nachgetragen.")
        raise QUELLEN_FEHLER(
            f"Szene nicht lesbar: {type(fehler).__name__}: {fehler}{nachsatz}") from fehler
    warnungen.extend(szene["warnungen"])
    maengel.extend(szene["maengel"])

    modell = Path(szene["geometrie"]) if szene.get("geometrie") else None
    if modell is None and szene.get("grundlage"):
        # Eine Variante ohne Modell (`vis.grundlage`, 21.10.2026): Sie rechnet aus der
        # abgelegten Grundlage; eine unbekannte meldet `abholer.lies_grundlage` mit Satz.
        pass
    elif modell is None or not modell.is_file():
        maengel.append(
            f"Die Geometrie fehlt: {modell} ist keine lesbare Datei. Der Auftrag nennt "
            f"einen Pfad, der zur Zeit des Laufs nicht mehr da ist — bei einem Auftrag "
            f"aus dem Cockpit ist das der Regelfall nach einem Neustart, nicht die "
            f"Ausnahme."
        )
        modell = None
    elif fremde := einlass.satz_fremde_verweise(modell):              # A1492
        maengel.append(f"{fremde} {einlass.NEU_MIT_BILDERN}")

    freigegeben = satz.get("status") == STATUS_QUEUED
    buchbefund = _freigabe_laut_buch(ordner, satz) if freigegeben else None
    if freigegeben and buchbefund is None:
        grund = (f"Der Auftrag steht auf {STATUS_QUEUED!r} — dorthin führt allein "
                 f"`jobs.freigeben` mit gültigem Token. Ein Tokenbuch gibt es in dieser "
                 f"Ablage nicht; geprüft ist damit die Form des Tokens, nicht die "
                 f"Befugnis.")
    elif freigegeben and buchbefund["belegt"]:
        grund = f"Der Auftrag steht auf {STATUS_QUEUED!r}. {buchbefund['grund']}"
    elif freigegeben:
        # DEM STATUSWORT NICHT BLIND GLAUBEN, SOBALD ES EIN BUCH GIBT (Prüfung
        # 23.09.2026). `queued` im File kann jeder schreiben, der die Ablage erreicht,
        # und bis dahin setzte `jobs.baue_job` es sogar am Buch vorbei. Wer Token
        # ausgibt, will, dass nur ausgegebene rechnen — darum bleibt ein Auftrag ohne
        # passenden Eintrag liegen, mit Satz, wie jeder andere Wartegrund hier.
        freigegeben = False
        grund = (f"Der Auftrag steht auf {STATUS_QUEUED!r}, aber diese Ablage führt ein "
                 f"Tokenbuch, und es belegt diese Freigabe nicht: {buchbefund['grund']} "
                 f"Er bleibt liegen, bis er über `jobs.freigeben` mit einem ausgegebenen "
                 f"Token und eingeschalteter Buchprüfung freigegeben ist.")
        maengel.append(grund)
    else:
        grund = (f"Der Auftrag steht auf {satz.get('status')!r} und ist nicht "
                 f"freigegeben. Nur `jobs.freigeben` mit einem {jobs.TOKEN_PRAEFIX}…-"
                 f"Token führt nach {STATUS_QUEUED!r}; ein Abholer kann sich die "
                 f"Freigabe nicht selbst erteilen.")
        maengel.append(grund)

    ausgabe = Path(szene["out"]) if szene.get("out") else ordner / "out"

    return {
        "job_id": satz.get("job_id"),
        "status": satz.get("status"),
        "verzeichnis": ordner,
        # Der Abholer liest daraus `idle_window_only` — unser Satz führt dasselbe Feld
        # unter demselben Namen, also ist der Satz selbst der Laufzettel.
        "laufzettel": satz,
        "szene": szene,
        "modell": modell,
        "ausgabe": ausgabe,
        "freigegeben": freigegeben,
        "freigabe_grund": grund,
        "hochachse": uebersetzt["ausserhalb"].get("up_axis"),
        "ausserhalb": uebersetzt["ausserhalb"],
        "warnungen": tuple(warnungen),
        "vertragsvorgaben": tuple(szene["vertragsvorgaben"]),
        "maengel": tuple(maengel),
        # Die Teilmenge, die kein Warten heilt (`kosmo_szene.lies_szene`, 20.10.2026).
        "maengel_endgueltig": tuple(szene.get("maengel_endgueltig") or ()),
    }


def _freigabe_laut_buch(ordner: Path, satz: dict) -> dict | None:
    """Was das Tokenbuch zu dieser Freigabe sagt — ``None``, wenn es keines gibt.

    Gesucht wird an beiden Orten, an die ein Buch dieser Ablage gehört: in der Ablage
    selbst (``<store>/``, dorthin legt es ``werkzeuge.enqueue_render``) und im Ordner
    des Auftrags (dorthin, wenn jemand ``jobs.freigeben`` mit diesem Ordner und ohne
    ``buch_verzeichnis`` ruft). Belegt ist die Freigabe, wenn eines der vorhandenen
    Bücher sie für genau diesen Auftrag als verbraucht führt.

    ``None`` heisst **kein Buch, nicht geprüft** — dann gilt, was vor dem 23.09.2026
    galt: das Statuswort. Ein unlesbares Buch wirft ``QUELLEN_FEHLER`` (aus
    ``jobs.freigabe_im_buch``); ein Buch, über das nichts zu entscheiden ist, lässt den
    Auftrag nicht durch.
    """
    befunde = [jobs.freigabe_im_buch(satz, ort) for ort in (ordner.parent, ordner)]
    vorhanden = [b for b in befunde if b["buch"]]
    if not vorhanden:
        return None
    for befund in vorhanden:
        if befund["belegt"]:
            return befund
    return {"buch": True, "belegt": False,
            "grund": " ".join(dict.fromkeys(b["grund"] for b in vorhanden))}


def setze_status(verzeichnis, status: str, *, fehler: str | None = None) -> dict:
    """Den Auftrag fortschreiben — über den Automaten aus :mod:`aiimaging.jobs`.

    **Nicht am Automaten vorbei.** ``jobs.setze_status`` prüft den Übergang und lässt
    ``queued`` gar nicht erst setzen; dorthin führt allein ``freigeben`` mit gültigem
    Token. Diese Quelle greift also nicht selbst in die Datei, sondern benutzt dieselbe
    Tür wie jeder andere — sonst wäre der Abholer der eine Aufrufer, für den das Gate
    nicht gilt.
    """
    ordner = Path(verzeichnis)
    return jobs.setze_status(ordner.name, status, ordner, fehler=fehler)


def vermerke_grund(verzeichnis, grund: str) -> dict:
    """Warum dieser Auftrag liegen bleibt — an den Auftragssatz, ohne Statuswechsel.

    Dieselbe Naht wie :func:`aiimaging.bruecke.vermerke_grund`, damit ein liegen
    gebliebener Auftrag auf **beiden** Wegen dieselbe Auskunft trägt. Ein Auftrag aus
    dem Cockpit und einer aus der Oberfläche sollen sich darin nicht unterscheiden —
    sonst hinge die Antwort daran, welchen Weg die Bestellung genommen hat.

    Geht über :func:`aiimaging.jobs.vermerke_meldung` und damit **nicht** am Automaten
    vorbei: Der Status wird nicht angefasst, nur der Klartext.
    """
    ordner = Path(verzeichnis)
    return jobs.vermerke_meldung(ordner.name, ordner, grund)


def lies_status(verzeichnis) -> str | None:
    """Der Status, wie er **jetzt** am Auftrag steht — für den Blick auf einen Abbruch."""
    ordner = Path(verzeichnis)
    return jobs.lies_job(ordner.name, ordner).get("status")


def artefakt_bereitstellen(verzeichnis, quelle, name: str) -> str:
    """Eine Datei flach in den Auftragsordner legen — dieselbe Zustellung wie die Brücke."""
    try:
        return bruecke.artefakt_bereitstellen(verzeichnis, quelle, name)
    except bruecke.BrueckenError as fehler:
        raise QUELLEN_FEHLER(str(fehler)) from fehler


def setze_fortschritt(verzeichnis, progress) -> dict:
    """Den Fortschritt an den Auftrag heften, ohne den Status anzufassen.

    Geprüft nach derselben Abmachung wie bei der Brücke (:func:`bruecke.pruefe_fortschritt`),
    geschrieben über :func:`aiimaging.jobs.vermerke_fortschritt` — also nicht am Automaten
    vorbei.
    """
    ordner = Path(verzeichnis)
    try:
        geprueft = None if progress is None else bruecke.pruefe_fortschritt(progress)
    except bruecke.BrueckenError as fehler:
        raise QUELLEN_FEHLER(str(fehler)) from fehler
    return jobs.vermerke_fortschritt(ordner.name, ordner, geprueft)


def setze_teilbild(verzeichnis, name: str) -> dict:
    """Das Teilbild eines abgebrochenen Auftrags nennen — nur bei ``cancelled``."""
    ordner = Path(verzeichnis)
    if not bruecke._ist_flacher_name(name) or not (ordner / name).is_file():
        raise QUELLEN_FEHLER(f"Teilbild {name!r} liegt nicht als Datei im Auftragsordner.")
    return jobs.vermerke_teilbild(ordner.name, ordner, name)


def schreibe_ergebnis(verzeichnis, bilder, *, job_id: str | None = None,
                      geometrie_urteil=None, stil_urteil=None, zeiten=None,
                      nicht_gerendert=(), je_kamera=None,
                      status: str = STATUS_DONE, uebersprungen: bool = False,
                      engine=None, ebenen=None, grundlage=None, guete=None,
                      angewandt=None) -> dict:
    """Das Vertragsergebnis danebenlegen und den Auftrag fortschreiben — in dieser Reihenfolge.

    Die Reihenfolge ist dieselbe Sorgfalt wie bei der Brücke: Wer den Status zuerst setzt,
    erzeugt ein Zeitfenster, in dem ein Leser ein Ergebnis sucht, das noch nicht da ist.

    Geschrieben wird **derselbe** Vertrag (``kosmovis.render-result/v2``) unter demselben
    Dateinamen wie bei der Brücke. Ein Auftrag aus dem Cockpit und einer aus der
    Oberfläche sollen sich im Ergebnis nicht unterscheiden — sonst hinge die Form der
    Antwort daran, welchen Weg die Bestellung genommen hat.
    """
    ordner = Path(verzeichnis)
    satz = jobs.lies_job(ordner.name, ordner)
    kennung = job_id or satz.get("job_id")
    if not kennung:
        raise QUELLEN_FEHLER(
            "Kein 'job_id' — weder übergeben noch im Auftrag. Ein Ergebnis ohne Kennung "
            "lässt sich keinem Auftrag zuordnen."
        )

    namen = [Path(b).name for b in (bilder or [])]
    ergebnis = kosmo_szene.als_ergebnis(
        kennung, namen, geometrie_urteil=geometrie_urteil,
        stil_urteil=stil_urteil, zeiten=zeiten, uebersprungen=uebersprungen,
        nicht_gerendert=nicht_gerendert, je_kamera=je_kamera, engine=engine,
        grundlage=grundlage,
        # Entscheid 104: 'vorschau' | 'voll', nur wenn bestellt — auf beiden Wegen gleich.
        guete=guete,
        # Was der Heim-PC fuer Stimmung, Kamera und Oberflaeche gerechnet hat (20.10.2026).
        angewandt=angewandt,
        # Dieselbe flache Ablage wie bei der Bruecke — ein Ergebnis, zwei Wege, eine Form.
        ebenen=bruecke.ebenen_bereitstellen(ordner, ebenen))

    from . import knotenweg     # spaet, wie in `bruecke.schreibe_ergebnis` (A1521)
    knotenweg.merke_bildstaende(ordner, [*(bilder or []), *bruecke._ebenen_dateien(ergebnis)])

    # ZUERST das Ergebnis, DANN der Status — siehe Docstring.
    _schreibe_atomar(ordner / DATEI_ERGEBNIS, kosmo_szene.nur_vertragsfelder(ergebnis))
    # Das Ergebnis wandert zusätzlich IN den Auftragssatz: `query_render` liest ihn, und
    # ein MCP-Aufrufer soll die Bilder finden, ohne den Dateinamen der Brücke zu kennen.
    jobs.setze_status(ordner.name, status, ordner,
                      ergebnis={"images": namen,
                                "depth_exr": (satz.get("ergebnis") or {}).get("depth_exr")})
    return ergebnis


def _schreibe_atomar(ziel: Path, inhalt: dict) -> None:
    """Erst daneben schreiben, dann umbenennen — dieselbe Vorsicht wie in ``jobs``."""
    import json

    ziel.parent.mkdir(parents=True, exist_ok=True)
    neben = ziel.with_suffix(ziel.suffix + ".neu")
    neben.write_text(json.dumps(inhalt, ensure_ascii=False, indent=2) + "\n",
                     encoding="utf-8")
    neben.replace(ziel)


__all__ = [
    "DATEI_ERGEBNIS", "QUELLEN_FEHLER",
    "STATUS_CANCELLED", "STATUS_DONE", "STATUS_ERROR", "STATUS_QUEUED", "STATUS_RUNNING",
    "artefakt_bereitstellen", "laufzettel_pfad", "lies_auftrag", "lies_status",
    "offene_auftraege", "schreibe_ergebnis", "setze_fortschritt", "setze_status",
    "setze_teilbild",
]
