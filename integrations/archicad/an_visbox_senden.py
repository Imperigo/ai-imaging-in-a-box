# /// script
# requires-python = ">=3.11"
# dependencies = []
# ///
# /// tapir
# changes = "files"
# ///
"""An Visbox senden

Speichert das offene Archicad-Projekt als IFC und schickt es an die Visbox. Gibt es dort schon ein
Modell mit diesem Namen, fragt das Skript: neue Fassung, neue Mappe oder nichts ändern.

Prototyp. Läuft in der Palette des Add-ons Tapir (MIT), das der Nutzer selbst installiert; nichts
davon liegt hier. Nur Standardbibliothek. Alles ausser :func:`main` läuft ohne Fenster (Regel 4).
"""
from __future__ import annotations

import argparse
import base64
import json
import os
import re
import ssl
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
import webbrowser
from pathlib import Path

TITEL = "An Visbox senden"
VORGABE_ADRESSE = "http://127.0.0.1:8731"
EINSTELLUNGEN = Path.home() / ".visbox" / "archicad.json"
#: Archicad antwortet erst, wenn die IFC geschrieben ist; die Visbox wandelt danach um.
FRIST_EXPORT_S = 30 * 60
FRIST_LADEN_S = 30 * 60
NEUE_FASSUNG, NEUE_MAPPE, NICHTS = "neue_fassung", "neue_mappe", "nichts"


class SendeFehler(Exception):
    """Ein Satz für den Menschen."""


class NichtAngemeldet(SendeFehler):
    """Die Visbox verlangt eine Anmeldung, oder die gemerkte gilt nicht mehr."""


class _KeineUmleitung(urllib.request.HTTPRedirectHandler):
    """Eine Umleitung trüge Anmeldung und Modell an eine Adresse, die niemand gewählt hat."""

    def redirect_request(self, *_a, **_k):
        return None


def _tls() -> ssl.SSLContext:
    kontext = ssl.create_default_context()
    # Ein mitgebrachtes Python findet am Mac die Zertifikate des Systems nicht immer.
    if not kontext.cert_store_stats()["x509_ca"] and Path("/etc/ssl/cert.pem").is_file():
        kontext.load_verify_locations("/etc/ssl/cert.pem")
    return kontext


def _oeffne(anfrage, frist: float, *, ohne_proxy: bool):
    teile = [_KeineUmleitung(), urllib.request.HTTPSHandler(context=_tls())]
    if ohne_proxy:
        teile.append(urllib.request.ProxyHandler({}))
    return urllib.request.build_opener(*teile).open(anfrage, timeout=frist)


# ---------------------------------------------------------------- Archicad

def tapir(port: int, befehl: str, angaben: dict | None = None, frist: float = 30) -> dict:
    """Ein Befehl des Tapir-Add-ons, über die JSON-Schnittstelle dieses Archicad."""
    rumpf = {"command": "API.ExecuteAddOnCommand", "parameters": {
        "addOnCommandId": {"commandNamespace": "TapirCommand", "commandName": befehl},
        "addOnCommandParameters": angaben or {}}}
    anfrage = urllib.request.Request(f"http://127.0.0.1:{port}", json.dumps(rumpf).encode(),
                                     {"Content-Type": "application/json"})
    try:
        with _oeffne(anfrage, frist, ohne_proxy=True) as a:
            antwort = json.loads(a.read())
    except (OSError, ValueError) as fehler:
        raise SendeFehler("Archicad antwortet nicht. Ist ein Projekt offen und kein anderes "
                          "Fenster von Archicad im Weg?") from fehler
    inhalt = (antwort.get("result") or {}).get("addOnCommandResponse") or {}
    fehler = antwort.get("error") or inhalt.get("error")
    if not antwort.get("succeeded") or fehler or inhalt.get("success") is False:
        grund = (fehler or {}).get("message") or "ohne Angabe"
        raise SendeFehler(f"Archicad hat «{befehl}» abgelehnt: {grund}")
    return inhalt


def dateiname(projekt: dict) -> str:
    """Der Name der IFC. Er entscheidet, welche Mappe der Visbox gemeint ist, und bleibt darum
    bei jedem Senden desselben Projekts gleich."""
    if projekt.get("isUntitled"):
        raise SendeFehler("Das Projekt hat noch keinen Namen. Speichere es in Archicad und "
                          "sende es dann noch einmal.")
    name = re.sub(r"\.pl[nap]$", "", str(projekt.get("projectName") or "").strip(), flags=re.I)
    name = re.sub(r'[\x00-\x1f\x7f"\\/:*?<>|]', "_", name).strip(" .")
    if not name:
        raise SendeFehler("Archicad nennt keinen Projektnamen.")
    return name[:80].rstrip(" .") + ".ifc"


def speichere_ifc(port: int, ordner) -> Path:
    ziel = Path(ordner) / dateiname(tapir(port, "GetProjectInfo"))
    tapir(port, "IFCFileOperation",
          {"method": "save", "ifcFilePath": str(ziel), "fileType": "ifc"}, FRIST_EXPORT_S)
    # Archicads Ja allein genügt nicht: gesendet wird nur, was wirklich da liegt.
    try:
        with ziel.open("rb") as datei:
            anfang = datei.read(64)
    except OSError:
        anfang = b""
    if b"ISO-10303-21" not in anfang:
        raise SendeFehler("Archicad hat keine lesbare IFC geschrieben. Gesendet ist nichts.")
    return ziel


# ---------------------------------------------------------------- Visbox

def pruefe_adresse(adresse: str) -> str:
    """Unverschlüsselt nur auf dem eigenen Rechner: Sonst lesen andere im Netz Kennwort und
    Modell mit."""
    adresse = adresse.strip().rstrip("/")
    try:
        teile = urllib.parse.urlsplit(adresse)
        teile.port                                      # wirft bei einem unlesbaren Anschluss
    except ValueError:
        teile = urllib.parse.urlsplit("")
    if (teile.scheme not in ("http", "https") or not teile.hostname or teile.username
            or teile.path or teile.query or teile.fragment):
        raise SendeFehler("Die Adresse der Visbox sieht so aus: https://name:8443 "
                          f"oder {VORGABE_ADRESSE}")
    if teile.scheme == "http" and teile.hostname not in ("127.0.0.1", "localhost", "::1"):
        raise SendeFehler("Zu einem anderen Rechner geht es nur verschlüsselt, also mit https.")
    return adresse


class Visbox:
    def __init__(self, adresse: str, benutzer: str = "visbox", kennwort: str | None = None):
        self.adresse = pruefe_adresse(adresse)
        self.eigener_rechner = self.adresse.startswith("http://")
        self.koepfe = {}
        if kennwort:
            wer = base64.b64encode(f"{benutzer}:{kennwort}".encode()).decode()
            self.koepfe["Authorization"] = f"Basic {wer}"

    def _ruf(self, weg: str, daten: bytes | None = None, typ: str = "application/json",
             frist: float = 60) -> dict:
        anfrage = urllib.request.Request(self.adresse + weg, daten,
                                         {**self.koepfe, "Content-Type": typ})
        try:
            with _oeffne(anfrage, frist, ohne_proxy=self.eigener_rechner) as a:
                antwort = json.loads(a.read())
        except urllib.error.HTTPError as fehler:
            if fehler.code == 401:
                raise NichtAngemeldet("Die Visbox verlangt eine Anmeldung.") from fehler
            try:
                d = json.loads(fehler.read())
                satz = d.get("fehler") or d.get("satz")
            except (OSError, ValueError, AttributeError):
                satz = None
            raise SendeFehler(satz or f"Die Visbox antwortet mit Fehler {fehler.code}.") from fehler
        except ValueError as fehler:
            raise SendeFehler("Unter dieser Adresse antwortet etwas anderes als die "
                              "Visbox.") from fehler
        except OSError as fehler:
            if isinstance(getattr(fehler, "reason", None), ssl.SSLError):
                raise SendeFehler("Die verschlüsselte Verbindung kommt nicht zustande. Nimm die "
                                  "Adresse über Tailscale, nicht die im WLAN.") from fehler
            raise SendeFehler(f"Die Visbox ist unter {self.adresse} nicht erreichbar. "
                              "Läuft sie?") from fehler
        if not isinstance(antwort, dict):
            raise SendeFehler("Unter dieser Adresse antwortet etwas anderes als die Visbox.")
        return antwort

    def verbinde(self, zahl: str) -> dict:
        """Die sechsstellige Zahl gegen Benutzer und Kennwort tauschen."""
        d = self._ruf("/api/verbinden", json.dumps({"pin": zahl.strip()}).encode())
        if not d.get("verbunden") or not d.get("kennwort"):
            raise SendeFehler(d.get("satz") or "Das Verbinden hat nicht geklappt.")
        return {"adresse": self.adresse, "benutzer": d["benutzer"], "kennwort": d["kennwort"]}

    def pruefe(self) -> None:
        """Vor dem Export: ist sie da, und darf ich herein?"""
        if "laden" not in self._ruf("/knoten/modell-laden"):
            raise SendeFehler("Unter dieser Adresse antwortet etwas anderes als die Visbox.")

    def _warte(self, kennung: str) -> dict:
        ende = time.monotonic() + FRIST_LADEN_S
        while time.monotonic() < ende:
            d = self._ruf("/knoten/modell-laden")
            laden = d.get("laden") or {}
            if laden.get("kennung") != kennung:
                raise SendeFehler("Inzwischen lädt ein anderes Gerät ein Modell. Schau in der "
                                  "Visbox nach, ob deines angekommen ist.")
            if laden.get("stand") != "laeuft":
                return d
            time.sleep(0.5)
        raise SendeFehler("Die Visbox lädt nach 30 Minuten noch immer. Schau dort nach.")

    def sende(self, datei: Path, frage) -> dict | None:
        """Die IFC schicken und warten, bis sie geladen ist.

        ``frage(rueckfrage)`` wird nur gerufen, wenn es den Namen dort schon mit anderem Inhalt
        gibt, und antwortet mit einer der drei Konstanten. ``None``: Es bleibt, wie es war.
        """
        grenze = "visbox-" + os.urandom(16).hex()
        rumpf = b"".join((
            f'--{grenze}\r\nContent-Disposition: form-data; name="datei"; '
            f'filename="{datei.name}"\r\nContent-Type: application/octet-stream\r\n\r\n'.encode(),
            datei.read_bytes(), f"\r\n--{grenze}--\r\n".encode()))
        d = self._ruf("/knoten/modell-laden", rumpf, f"multipart/form-data; boundary={grenze}",
                      FRIST_LADEN_S)
        d = self._warte(d["laden"]["kennung"])
        offen = d.get("rueckfrage")
        if offen and d["laden"].get("frage") == offen["kennung"]:
            antwort = frage(offen)
            wahl = urllib.parse.urlencode({"kennung": offen["kennung"], "antwort": antwort})
            d = self._ruf("/knoten/modell-laden?" + wahl, b"")
            if antwort == NICHTS:
                return None
            d = self._warte(d["laden"]["kennung"])
        laden = d["laden"]
        if laden["stand"] != "geladen":
            raise SendeFehler(laden.get("satz") or "Die Visbox konnte das Modell nicht laden.")
        return laden


# ---------------------------------------------------------------- Einstellungen

def lies_einstellungen(pfad: Path = EINSTELLUNGEN) -> dict:
    try:
        d = json.loads(pfad.read_text("utf-8"))
    except (OSError, ValueError):
        return {}
    return d if isinstance(d, dict) else {}


def merke_einstellungen(angaben: dict, pfad: Path = EINSTELLUNGEN) -> None:
    """Nur für den eigenen Benutzer lesbar, denn das Kennwort steht darin."""
    pfad.parent.mkdir(parents=True, exist_ok=True)
    neu = pfad.with_name(pfad.name + ".neu")
    neu.unlink(missing_ok=True)
    with os.fdopen(os.open(neu, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w",
                   encoding="utf-8") as datei:
        json.dump(angaben, datei, ensure_ascii=False)
    os.replace(neu, pfad)


def uebertrage(port: int, visbox: Visbox, frage) -> dict | None:
    """Der ganze Weg ohne Fenster. Die IFC liegt nur so lange auf der Platte, wie er dauert."""
    visbox.pruefe()
    with tempfile.TemporaryDirectory(prefix="visbox-archicad-") as ordner:
        return visbox.sende(speichere_ifc(port, ordner), frage)


# ---------------------------------------------------------------- Fenster

def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=TITEL)
    ap.add_argument("--port", type=int, default=19723, help="gibt die Tapir-Palette mit")
    ap.add_argument("--neu-verbinden", action="store_true", help="Adresse und Zahl neu fragen")
    angaben, _ = ap.parse_known_args(argv)

    import tkinter
    from tkinter import messagebox, simpledialog
    fenster = tkinter.Tk()
    fenster.withdraw()
    fenster.attributes("-topmost", True)

    def frage(offen: dict) -> str:
        wahl = messagebox.askyesnocancel(
            TITEL, f"Die Visbox kennt «{offen['mappe']}» schon, mit anderem Inhalt.\n\n"
            f"Ja: neue Fassung {offen['fassung']}, Bilder und Skizzen bleiben\n"
            f"Nein: neue Mappe «{offen['neue_mappe']}»\n"
            "Abbrechen: nichts ändern", parent=fenster)
        return NICHTS if wahl is None else NEUE_FASSUNG if wahl else NEUE_MAPPE

    def verbinde(adresse: str) -> Visbox | None:
        zahl = simpledialog.askstring(
            TITEL, "Sechsstellige Zahl, die die Visbox beim Koppeln zeigt:", parent=fenster)
        if not zahl:
            return None
        gemerkt = Visbox(adresse).verbinde(zahl)
        merke_einstellungen(gemerkt)
        return Visbox(**gemerkt)

    try:
        gemerkt = lies_einstellungen()
        if angaben.neu_verbinden or not gemerkt.get("adresse"):
            adresse = simpledialog.askstring(
                TITEL, "Adresse der Visbox:", parent=fenster,
                initialvalue=gemerkt.get("adresse") or VORGABE_ADRESSE)
            if not adresse:
                return 0
            gemerkt = {"adresse": pruefe_adresse(adresse)}
        visbox = Visbox(gemerkt["adresse"], gemerkt.get("benutzer") or "visbox",
                        gemerkt.get("kennwort"))
        try:
            visbox.pruefe()
            merke_einstellungen(gemerkt)
        except NichtAngemeldet:
            visbox = verbinde(gemerkt["adresse"])
            if visbox is None:
                return 0
        print("Archicad speichert die IFC, danach lädt die Visbox. Das kann Minuten dauern.",
              flush=True)
        laden = uebertrage(angaben.port, visbox, frage)
    except SendeFehler as fehler:
        print(fehler, file=sys.stderr)
        messagebox.showerror(TITEL, str(fehler), parent=fenster)
        return 1
    finally:
        fenster.destroy()
    if laden is None:
        print("Nichts geändert.")
        return 0
    print(laden["satz"])
    webbrowser.open(visbox.adresse + "/knoten/")
    return 0


if __name__ == "__main__":
    sys.exit(main())
