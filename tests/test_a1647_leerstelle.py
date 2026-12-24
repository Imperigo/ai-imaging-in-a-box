"""A1647 «Lange Leerstelle bremst nicht»: Leerraum in einem Ergebnis kostet den Server keine Sekunden mehr.

Am Kopf von A1632 wuchs die Zeit im Quadrat: 40000 Leerzeichen kosteten 6 s. Dazu die Fälle, die das Gegenlesen
von A1632 ohne Browser vermisste. Gefragt wird, wo es geht, der echte ``server.py``; anstelle von Ollama steht der
Stellvertreter aus ``test_a1284_lot_browser``.
"""
from __future__ import annotations

import json
import threading
import time
import urllib.request

import pytest

from aiimaging import assistent
from test_a0851_klick_zum_bild import _mappe_mit, server_modul  # noqa: F401 (Vorrichtung)
from test_a1284_lot_browser import _Ollama
from test_a1632_lot_stand import COOP, KARTE, _liegt, _schritt

UNKLAR = "Stand unklar, bitte im Graphen nachsehen"
WERKZEUGE = [{"name": n, "description": "x", "inputSchema": {"type": "object", "properties": {}}}
             for n in ("graph_lesen", "vis_nodeSetzen")]
#: Wo der Leerraum steht, und die Zeile dazu.
STELLEN = {
    "im Satz": ("{coop}: Knoten{leer}gesetzt", "Angewendet: Knoten gesetzt"),
    "davor": ("{leer}{coop}: Knoten gesetzt", "Angewendet: Knoten gesetzt"),
    "nach dem Doppelpunkt": ("{coop}:{leer}Knoten gesetzt", "Angewendet: Knoten gesetzt"),
    "am Ende": ("{coop}: Knoten gesetzt{leer}", "Angewendet: Knoten gesetzt"),
    "vor den Kennungen": ("{coop}: Knoten gesetzt{leer}— NEUE nodeId «n9»", "Angewendet: Knoten gesetzt"),
    "nach einem Strich": ("{coop}: Knoten gesetzt —{leer}Süd", "Angewendet: Knoten gesetzt — Süd"),
    "im Unbekannten": ("etwas{leer}Neues", UNKLAR),
    "in der Karte": ("VORSCHLAG{leer}A-1 liegt als Karte beim Architekten", KARTE),
    "im Fehler": ("FEHLER:{leer}Platz besetzt", "Nichts geändert"),
    "nur Leerraum": ("{leer}", UNKLAR),
}


def _dauer(ergebnis: str) -> tuple[float, str]:
    """Die kürzeste von drei Messungen, damit eine belegte Maschine nichts vortäuscht."""
    zeiten = []
    for _ in range(3):
        beginn = time.perf_counter()
        satz = assistent.stand_der_antwort([_schritt(ergebnis)])["satz"]
        zeiten.append(time.perf_counter() - beginn)
        if zeiten[0] > 1:
            break
    return min(zeiten), satz


@pytest.mark.parametrize("zeichen", [" ", "\n", "\t"], ids=["Leerzeichen", "Umbruch", "Tabulator"])
@pytest.mark.parametrize("stelle", STELLEN)
def test_langer_leerraum_kostet_nichts_und_aendert_die_zeile_nicht(stelle, zeichen):
    muster, zeile = STELLEN[stelle]
    kurz, _ = _dauer(muster.format(coop=COOP, leer=zeichen))
    mehr = 0.0
    for laenge in (40_000, 400_000):
        dauer, satz = _dauer(muster.format(coop=COOP, leer=zeichen * laenge))
        assert satz == zeile
        mehr += dauer - kurz
        assert mehr < 0.1, f"{laenge} Zeichen: {mehr:.2f} s mehr"


@pytest.fixture
def frage(server_modul, tmp_path):  # noqa: F811
    """Fragt den echten Server; ``modell`` ist die Antwort des Stellvertreters."""
    lage = {"modell": {"content": "Erledigt."}}
    with _Ollama(lambda _: lage["modell"]) as o:
        server = server_modul.baue_server(ordner=str(_mappe_mit(tmp_path, 0)), anschluss=0,
                                          sprachmodell=assistent.Ollama(adresse=o.adresse))
        threading.Thread(target=server.serve_forever, daemon=True).start()

        def fragen(*schritte, modell=None):
            lage["modell"] = modell or {"content": "Erledigt."}
            bitte = urllib.request.Request(
                f"http://127.0.0.1:{server.server_address[1]}/api/assistent",
                json.dumps({"nachricht": "Kamera tiefer.", "werkzeuge": WERKZEUGE, "schritte": schritte}).encode(),
                {"Content-Type": "application/json"})
            with urllib.request.urlopen(bitte, timeout=60) as antwort:
                return json.load(antwort)
        try:
            yield fragen
        finally:
            server.shutdown()
            server.server_close()


def test_der_server_antwortet_sofort(frage):
    def dauer(leer):
        beginn = time.perf_counter()
        assert frage(_schritt(f"{COOP}: Knoten{leer}gesetzt"))["stand"]["satz"] == "Angewendet: Knoten gesetzt"
        return time.perf_counter() - beginn
    dauer(" ")
    kurz = min(dauer(" ") for _ in range(3))
    # Grosszügig, weil hier auch das Netz und der Stellvertreter mitlaufen: Am Kopf von A1632 waren es Sekunden.
    assert dauer(" " * 40_000) - kurz < 1


def test_der_text_eines_schritts_ist_gekuerzt(frage):
    satz = frage(_schritt(f"{COOP}: {'Knoten ' * 60}"))["stand"]["satz"]
    assert satz.startswith("Angewendet: Knoten Knoten") and satz.endswith("…")
    assert len(satz) <= len("Angewendet: ") + 120


def test_dieselbe_karte_zaehlt_einmal(frage):
    assert frage(_liegt(1), _liegt(1))["stand"] == {"satz": KARTE, "fest": "", "karten": ["A-1"]}
    assert frage(_liegt(1), _liegt(2), _liegt(1))["stand"]["satz"] == "2 Vorschläge liegen bereit"


def test_neben_einer_karte_bleibt_stand_unklar_stehen(frage):
    assert frage(_schritt("etwas Neues"), _liegt(1))["stand"] == {
        "satz": f"{UNKLAR} · {KARTE}", "fest": UNKLAR, "karten": ["A-1"]}


def test_solange_schritte_offen_sind_steht_kein_stand_da(frage):
    offen = frage(_liegt(1), modell={"content": "", "tool_calls": [
        {"function": {"name": "graph_lesen", "arguments": {}}}]})
    assert offen["schritte_offen"] and "stand" not in offen
    assert frage(_liegt(1))["stand"]["satz"] == KARTE


def test_die_zeile_hat_nie_einen_umbruch(frage):
    stand = frage(_schritt(f"{COOP}: Knoten «Nord\n\nSüd»\r\n\tgesetzt\u2028hier"))["stand"]
    assert stand["satz"] == stand["fest"] == "Angewendet: Knoten «Nord Süd» gesetzt hier"


@pytest.mark.parametrize("ergebnis, zeile", [
    # Ein Teil ist angewendet, und das steht erst spät im Ergebnis: Gekürzt gelesen hiesse es «Nichts geändert».
    ("FEHLGESCHLAGEN: " + "x " * 20_000 + "teilweise angewendet", "Angewendet: ein Teil eines Schritts, dann brach er ab"),
    (f"{COOP}: — NEUE Kamera", "Angewendet: — NEUE Kamera"),
    (f"{COOP}: Weg —  NEUE nodeId «a» — NEUE nodeId «b»", "Angewendet: Weg"),
    (f"{COOP}: Weg —NEUE nodeId", "Angewendet: Weg —NEUE nodeId"),
    (f"{COOP}: Weg — betroffene Kennungen «a», «b»", "Angewendet: Weg"),
    (f"{COOP}: Weg — NEUE\tnodeId", "Angewendet: Weg — NEUE nodeId"),
    (f"{COOP}:", "Angewendet: ein Schritt"),
    (f"{COOP}: Gesetzt. Der Architektin gemeldet", "Angewendet: Gesetzt. Dem Architekten gemeldet"),
    (f"{COOP}: Gesetzt.   Der Architektin gemeldet", "Angewendet: Gesetzt. Der Architekt gemeldet"),
])
def test_die_zeile_bleibt_zeichen_fuer_zeichen(ergebnis, zeile):
    assert assistent.stand_der_antwort([_schritt(ergebnis)])["satz"] == zeile
