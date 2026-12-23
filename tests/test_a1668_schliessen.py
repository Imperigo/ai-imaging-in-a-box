"""Wer das Koppelbild auf der Web-Seite schliesst, macht damit den Link ungültig (A1668).

Gefragt wird die echte Seite im Browser gegen den echten Dienst, der weiterläuft. Ob der Link noch gilt, zeigt
ein Versuch, damit zu koppeln.
"""
from __future__ import annotations

import json
import os
import re
import signal
import threading
import time
from pathlib import Path

import pytest

from aiimaging import kopplung
from test_a0851_klick_zum_bild import browser  # noqa: F401
from test_a1529_koppelbild import (_nachher, _oeffne_bild, _weg, _PUNKTE, _tailscale, daheim, dienst, fenster,  # noqa: F401
                                   modul, seite)
from test_a1638_abbruch import _steht

SATZ = "document.getElementById('koppelsatz').textContent"
OFFEN = "document.getElementById('koppelbild').open"


def _warte(bedingung, frist=3.0):
    ende = time.monotonic() + frist
    while time.monotonic() < ende and not bedingung():
        time.sleep(0.02)
    return bedingung()


def _gilt(daheim, schluessel) -> bool:
    """Fragt nur, verbraucht nichts."""
    return kopplung.schluesselstand(daheim.klasse.schluessel_offen, schluessel) == kopplung.STAND_OFFEN


def _escape(tab):
    for art in ("keyDown", "keyUp"):
        tab.rufe("Input.dispatchKeyEvent", type=art, key="Escape", code="Escape",
                 windowsVirtualKeyCode=27, nativeVirtualKeyCode=27)


@pytest.mark.parametrize("wie", [
    lambda tab: tab.klicke("#koppelzu"), _escape, lambda tab: tab.gehe("about:blank"),
    lambda tab: tab.rufe("Page.reload"), lambda tab: tab.rufe("Page.close")],
    ids=["schliessen", "escape", "weggehen", "neu-laden", "reiter-zu"])
def test_danach_weist_der_dienst_den_schluessel_ab(browser, daheim, wie):  # noqa: F811
    tab, kennung = browser.neuer_tab()
    tab.fenster(900, 900)
    # Echt angemeldet: Ein von aussen gesetzter Kopf fehlt der Bitte, die beim Verlassen hinausgeht.
    ort = f"127.0.0.1:{daheim.anschluss}/"
    tab.gehe(f"http://{daheim.modul.BENUTZER}:{daheim.klasse.kennwort}@{ort}")
    tab.warte_auf("!!document.getElementById('koppeln')")
    tab.gehe(f"http://{ort}?")                            # im Ort steht kein Kennwort mehr
    tab.warte_auf("location.search === '' && location.href.endsWith('?') && !!document.getElementById('koppeln')")
    schluessel = _oeffne_bild(tab, daheim)
    assert _gilt(daheim, schluessel)
    wie(tab)
    assert _warte(lambda: not _gilt(daheim, schluessel)), "der Link gilt noch"
    assert daheim.verbinde(schluessel=schluessel)[0] == 403


def test_ist_es_bestaetigt_bleibt_das_fenster_zu(seite, daheim):  # noqa: F811
    schluessel = _oeffne_bild(seite, daheim)
    seite.klicke("#koppelzu")
    assert _warte(lambda: not _gilt(daheim, schluessel))
    time.sleep(1.5)
    assert not seite.werte(OFFEN) and _weg(seite, schluessel)


def test_ein_neues_bild_wartet_nicht_auf_den_neuen_link(seite, daheim, monkeypatch, tmp_path):  # noqa: F811
    """Bis der neue Schlüssel da ist, kann es dauern. Der alte gilt schon vorher nicht mehr."""
    alt = _oeffne_bild(seite, daheim)
    programm = tmp_path / "bin" / "tailscale"
    fertig = programm.read_text()
    programm.write_text(fertig.replace("#!/bin/sh\n", "#!/bin/sh\nsleep 2\n"))
    offen = daheim.klasse.schluessel_offen
    seite.klicke("#koppelneu")
    assert _warte(lambda: kopplung.schluesselstand(offen, alt) == kopplung.STAND_ABGELAUFEN, 1.5)
    assert daheim.klasse.schluessel_offen is offen, "der neue ist noch gar nicht da"
    seite.warte_auf("!!document.querySelector('#koppelcode canvas')")
    neu = daheim.klasse.schluessel_offen.wert
    time.sleep(1.5)
    assert neu != alt and _gilt(daheim, neu) and seite.werte(_PUNKTE), "der neue bleibt"


def test_der_satz_zum_alten_link_trifft_das_neue_bild_nicht(seite, daheim, monkeypatch, tmp_path):  # noqa: F811
    _oeffne_bild(seite, daheim)
    programm = tmp_path / "bin" / "tailscale"
    programm.write_text(programm.read_text().replace("#!/bin/sh\n", "#!/bin/sh\nsleep 2\n"))
    monkeypatch.setattr(kopplung, "nimm_schluessel_zurueck", kopplung.schluesselstand)
    seite.klicke("#koppelneu")
    seite.warte_auf(f"{SATZ}.includes('nicht bestätigt')", 5)
    seite.warte_auf("!!document.querySelector('#koppelcode canvas')")
    time.sleep(2.2)
    assert seite.werte(SATZ).startswith("Halt das neue Gerät vor dieses Bild") and seite.werte(_PUNKTE)


def test_geschlossen_bevor_das_bild_kam(seite, daheim, tmp_path):  # noqa: F811
    programm = tmp_path / "bin" / "tailscale"
    programm.write_text(programm.read_text().replace("#!/bin/sh\n", "#!/bin/sh\nsleep 1\n"))
    seite.klicke("#koppeln")
    seite.warte_auf(OFFEN)
    seite.klicke("#koppelzu")
    assert _warte(lambda: daheim.klasse.schluessel_offen is not None, 5)
    schluessel = daheim.klasse.schluessel_offen.wert
    assert _warte(lambda: not _gilt(daheim, schluessel))
    assert not seite.werte(OFFEN) and seite.werte(_PUNKTE) is None


def test_ein_gekoppeltes_geraet_bleibt_gekoppelt_und_es_steht_da(seite, daheim):  # noqa: F811
    schluessel = _oeffne_bild(seite, daheim)
    seite.werte("(() => { clearInterval(koppeln.takt); return 1; })()")  # die Seite weiss es noch nicht
    code, zugang = daheim.verbinde(schluessel=schluessel)
    assert code == 200
    seite.klicke("#koppelzu")
    seite.warte_auf(f"{OFFEN} && {SATZ}.includes('Ein Gerät hat sich damit verbunden')", 5)
    assert zugang["kennwort"] == daheim.klasse.kennwort
    assert daheim.frage("/api/fortschritt", methode="GET", angemeldet=True)[0] == 200
    assert daheim.verbinde(schluessel=schluessel)[0] == 403


def test_ohne_bestaetigung_steht_da_wie_lange_er_noch_gilt(seite, daheim, monkeypatch):  # noqa: F811
    """Eine ältere Fassung am Dienst liest «zurueck» nicht und meldet «offen»."""
    schluessel = _oeffne_bild(seite, daheim)
    with monkeypatch.context() as alt:
        alt.setattr(kopplung, "nimm_schluessel_zurueck", kopplung.schluesselstand)
        seite.klicke("#koppelzu")
        seite.warte_auf(f"{OFFEN} && {SATZ}.includes('nicht bestätigt')", 5)
        zeiten = []
        for _ in range(2):
            minuten, sekunden = re.search(r"noch höchstens (\d):(\d\d)\.", seite.werte(SATZ)).groups()
            zeiten.append(60 * int(minuten) + int(sekunden))
            time.sleep(2.2)
        assert 0 < zeiten[1] < zeiten[0] <= kopplung.FRIST_SCHLUESSEL_S
        assert _gilt(daheim, schluessel) and _weg(seite, schluessel)
    # Sobald der Dienst wieder richtig antwortet, stimmt auch der Satz.
    seite.warte_auf(f"{SATZ} === 'Der Link gilt nicht mehr.'", 5)
    assert not _gilt(daheim, schluessel)


def _netz(tab, da: bool):
    tab.rufe("Network.emulateNetworkConditions", offline=not da, latency=0, downloadThroughput=-1,
             uploadThroughput=-1)


def test_ist_der_heim_pc_weg_nennt_auch_neues_bild_die_restzeit(seite, daheim):  # noqa: F811
    schluessel = _oeffne_bild(seite, daheim)
    _netz(seite, False)
    seite.klicke("#koppelzu")
    seite.warte_auf(f"{OFFEN} && {SATZ}.includes('nicht bestätigt')", 6)
    seite.klicke("#koppelneu")
    seite.warte_auf(f"/antwortet nicht. Der vorige Link gilt noch höchstens \\d:\\d\\d/.test({SATZ})", 5)
    seite.klicke("#koppelzu")
    time.sleep(1.5)
    assert not seite.werte(OFFEN), "geschlossen bleibt geschlossen"
    _netz(seite, True)
    assert _warte(lambda: not _gilt(daheim, schluessel), 6), "sie fragt weiter, bis es bestätigt ist"


def test_ein_stummer_dienst_haelt_den_satz_nicht_auf(seite, daheim):  # noqa: F811
    _oeffne_bild(seite, daheim)
    seite.werte("""(() => { const echt = fetch;
        globalThis.fetch = (weg, wie) => echt(weg, wie).then(() => new Promise((_, nein) =>
            wie.signal && wie.signal.addEventListener('abort', () => nein(wie.signal.reason)))); return 1; })()""")
    seite.klicke("#koppelzu")
    seite.warte_auf(f"{OFFEN} && {SATZ}.includes('nicht bestätigt')", 6)


def test_zuruecknehmen_kann_nur_wer_angemeldet_ist_und_ihn_nennt(daheim, capfd):  # noqa: F811
    schluessel = daheim.hole()["schluessel"]
    weg = daheim.modul.WEG_KOPPLUNG
    assert daheim.frage(weg, {"stand": schluessel, "zurueck": True})[0] == 401
    for falsch in (None, "", 7, schluessel[:-1], schluessel + "x"):
        assert daheim.frage(weg, {"stand": falsch, "zurueck": True}, angemeldet=True)[1] == {"stand": "abgelaufen"}
    assert _gilt(daheim, schluessel)
    assert daheim.frage(weg, {"stand": schluessel, "zurueck": True}, angemeldet=True)[1] == {"stand": "abgelaufen"}
    assert not _gilt(daheim, schluessel)
    protokoll = "".join(capfd.readouterr())
    assert schluessel not in protokoll


def test_die_bitte_ueberlebt_das_verlassen_der_seite(modul):  # noqa: F811
    """Auf dieser Leitung ist sie immer schneller draussen; über eine langsame bräche der Browser sie sonst ab."""
    text = (Path(modul.__file__).parent / "seite.html").read_text("utf-8")
    assert re.search(r"zurueck: true\},\s+\{keepalive: true,", text)


def test_die_seite_schreibt_den_schluessel_nirgends_hin(seite, daheim, capfd):  # noqa: F811
    schluessel = _oeffne_bild(seite, daheim)
    seite.klicke("#koppelzu")
    assert _warte(lambda: not _gilt(daheim, schluessel))
    assert schluessel not in "".join(capfd.readouterr())
    assert schluessel not in seite.werte("location.href + JSON.stringify({...localStorage, ...sessionStorage})")


# ================================================================== im Fenster am Heim-PC

def test_im_fenster_geht_zuerst_der_link_dann_das_bild(modul, monkeypatch):  # noqa: F811
    folge = []

    class Schirm:
        def write(self, text):
            folge.append("bild weg" if "1049l" in text else "")

        def flush(self):
            pass

        def fileno(self):
            return 1

    monkeypatch.setattr(modul.os, "get_terminal_size", lambda _=1: modul.os.terminal_size((100, 60)))
    antwort = {"link": "https://x/koppeln#y", "bild": kopplung.koppelbild("x"), "gilt_noch_s": 300, "rechner": "x",
               "zeichen": None}

    def abbruch():
        raise KeyboardInterrupt

    with pytest.raises(KeyboardInterrupt):
        modul._zeige_koppelbild(antwort, abbruch, Schirm(), lambda: folge.append("link weg"))
    assert [f for f in folge if f] == ["link weg", "bild weg"]


def test_mit_angehaltener_ausgabe_gilt_der_link_trotzdem_nicht_mehr(daheim, fenster):  # noqa: F811
    """Strg+S hält das Fenster an: Das Wegnehmen des Bildes wartet, das Zurücknehmen nicht."""
    f = fenster()
    schluessel = _steht(f)
    os.write(f.meister, b"\x13")
    time.sleep(0.2)
    f.lauf.send_signal(signal.SIGTERM)
    try:
        assert _warte(lambda: not _gilt(daheim, schluessel), 2)
    finally:
        os.write(f.meister, b"\x11")                    # Strg+Q
    assert f.lauf.wait(10) == 0


@pytest.mark.parametrize("wie", ["hängt", "scheitert"])
def test_ohne_bestaetigung_geht_das_bild_trotzdem_innert_einer_sekunde(daheim, fenster, monkeypatch, wie):  # noqa: F811
    f = fenster()
    schluessel = _steht(f)
    halt = threading.Event()

    def stoerung(*_, **__):
        halt.wait(20 if wie == "hängt" else 0)
        raise RuntimeError("Probe")

    monkeypatch.setattr(kopplung, "nimm_schluessel_zurueck", stoerung)
    try:
        beginn = time.monotonic()
        f.lauf.send_signal(signal.SIGINT)
        f.bis(lambda t: "\x1b[?1049l" in t, frist=5)
        assert time.monotonic() - beginn <= 1.0
        text = f.bis(lambda t: "nicht bestätigt" in t, frist=5)
        assert f.lauf.wait(10) == 0 and "█" not in _nachher(text) and "läuft spätestens nach" in text
        assert _gilt(daheim, schluessel), "der Satz ist wahr"
    finally:
        halt.set()


def test_strg_backslash_beendet_hart_und_der_kommentar_sagt_es(modul, daheim, fenster):  # noqa: F811
    f = fenster()
    schluessel = _steht(f)
    f.lauf.send_signal(signal.SIGQUIT)
    assert f.lauf.wait(10) == -signal.SIGQUIT
    assert _gilt(daheim, schluessel)
    text = modul._koppeln_am_heim_pc.__doc__
    assert "Strg+\\ und SIGKILL beenden hart" in text and "bis zu seiner Frist" in " ".join(text.split())


def test_das_protokoll_nennt_das_zuruecknehmen(modul):  # noqa: F811
    text = (Path(modul.__file__).parents[1] / "docs/VISBOX_PROTOKOLL.md").read_text("utf-8")
    zeile = next(z for z in text.splitlines() if z.startswith("| Zurücknehmen"))
    assert json.dumps({"stand": "<schluessel>", "zurueck": True}) in zeile and "nur angemeldet" in zeile
