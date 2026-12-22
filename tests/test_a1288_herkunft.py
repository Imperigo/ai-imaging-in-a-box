"""A1288 «Fremde Seite startet nichts»: Der Server nimmt Aufträge nur von der eigenen Seite an.

Bis hierhin prüfte kein POST, von welcher Seite er kam. Eine fremde Webseite im selben Browser
konnte in der offenen Visbox eine Bildrechnung oder eine Frage an Lot auslösen, und das Kennwort
half nicht: Der Browser hängt die Anmeldung auch an den fremden Aufruf.

Geprüft wird am echten ``server.py`` über 127.0.0.1. Die Browser-Proben fahren Chromium wie
``test_a0851_klick_zum_bild.py`` (keine neue Abhängigkeit, E8) und überspringen ohne Chromium.
"""
from __future__ import annotations

import base64
import http.client
import json
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from test_a0851_klick_zum_bild import (  # noqa: F401 (Vorrichtungen)
    _mappe, _mappe_mit, browser, server_modul)
from test_a1284_lot_browser import _GRAPH, _Knoten, _Ollama

WURZEL = Path(__file__).resolve().parents[1]
KENNWORT = "nur-fuer-diese-probe"
#: Der Name, unter dem Tailscale Serve den Server zeigt (Beispielname, keiner von uns).
NETZNAME = "rechner.beispiel-netz.ts.net:8443"

#: Jeder POST-Weg. Dass keiner der Wegtafel fehlt, hält eine eigene Probe fest.
POST_WEGE = [
    "/api/anlegen", "/api/einstellungen", "/api/skizze", "/api/rechne", "/api/verbinden",
    "/api/benennen", "/api/abbrechen", "/api/rechne-skizze", "/api/assistent",
    "/api/assistent/anwenden", "/api/kopplung", "/api/kopplung/anfordern",
    "/knoten/graph", "/knoten/modell-laden", "/bruecke/jobs",
    "/bruecke/jobs/vis-1-abcdef/approve", "/bruecke/jobs/vis-1-abcdef/cancel",
]
GET_WEGE = [
    "/", "/index.html", "/api/projekt", "/api/fortschritt", "/bild", "/koppeln", "/api/heim",
    "/api/hallo", "/api/geraete", "/api/warteschlange", "/knoten/", "/knoten/mappe",
    "/bruecke/health",
]


class _Dienst:
    """Der echte Server auf einem freien Anschluss; schreibt mit, was ankam und was herauskam.

    Mit ``nur_tuer`` antwortet hinter der Tür eine Attrappe: So lässt sich jeder Weg fragen, ohne
    dass er etwas anlegt, und ``behandelt`` sagt, ob die Anfrage an der Tür vorbeikam.
    """

    def __init__(self, modul, *, nur_tuer=True, **angaben):
        self.server = modul.baue_server(anschluss=0, **angaben)
        self.anschluss = self.server.server_address[1]
        self.ursprung = f"http://127.0.0.1:{self.anschluss}"
        self.behandelt: list[str] = []
        self.posts: list[tuple] = []        # (Weg, Status, Köpfe)
        klasse, ich = self.server.RequestHandlerClass, self

        def attrappe(anfrage):
            ich.behandelt.append(anfrage.path)
            anfrage._sende({"erreicht": True})

        if nur_tuer:
            klasse._handeln = klasse._lies = attrappe
        echt = klasse.send_response

        def mitgeschrieben(anfrage, code, *rest):
            if anfrage.command == "POST":
                ich.posts.append((anfrage.path.split("?")[0], code, dict(anfrage.headers)))
            return echt(anfrage, code, *rest)

        klasse.send_response = mitgeschrieben

    def __enter__(self):
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        return self

    def __exit__(self, *_):
        self.server.shutdown()
        self.server.server_close()

    def frage(self, methode, weg, *koepfe, host="127.0.0.1", rumpf=b"{}"):
        """Eine Anfrage mit genau diesen Köpfen; ``host=None`` lässt ``Host`` weg."""
        leitung = http.client.HTTPConnection("127.0.0.1", self.anschluss, timeout=10)
        leitung.putrequest(methode, weg, skip_host=True, skip_accept_encoding=True)
        for wert in ([] if host is None else [host] if isinstance(host, str) else host):
            leitung.putheader("Host", wert)
        for name, wert in koepfe:
            leitung.putheader(name, wert)
        if methode == "POST":
            leitung.putheader("Content-Type", "text/plain")
            leitung.putheader("Content-Length", str(len(rumpf)))
        leitung.endheaders(rumpf if methode == "POST" else None)
        antwort = leitung.getresponse()
        roh = antwort.read()
        leitung.close()
        return antwort.status, roh.decode("utf-8")


@pytest.fixture
def ohne_rechnen(server_modul, monkeypatch):  # noqa: F811
    """Ein Lauf wird nur notiert und gleich beendet: Hier geht es um den Start, nicht das Bild."""
    laeufe = []

    def notiert(*angaben, **_):
        laeufe.append(angaben)
        server_modul.LAUFSTAND.beende()     # sonst gälte er für alle folgenden Proben als laufend

    monkeypatch.setattr(server_modul, "_rechne_im_hintergrund", notiert)
    return laeufe


def _angemeldet():
    return ("Authorization", "Basic " + base64.b64encode(f"visbox:{KENNWORT}".encode()).decode())


def _satz(text: str) -> str:
    satz = json.loads(text)["fehler"]
    assert len(satz) > 40 and satz.endswith("."), f"kein ganzer Satz: {satz!r}"
    return satz


# ==================================================================== Satz 1: die fremde Seite

def _fremde_koepfe(eigen: str) -> list[list[tuple]]:
    """Was ein Browser mitschickt, wenn eine andere Seite fragt, dazu Grenzfälle. ``eigen`` ist
    der ``Host`` der Anfrage."""
    return [
        [("Sec-Fetch-Site", "cross-site"), ("Origin", "https://fremd.example")],
        [("Sec-Fetch-Site", "same-site"), ("Origin", "http://127.0.0.1:9")],
        [("Sec-Fetch-Site", "cross-site")],
        [("Sec-Fetch-Site", "same-site")],
        [("Sec-Fetch-Site", "")],
        # Ohne Sec-Fetch-Site: so fragt ein Browser eine Adresse ohne https im Heimnetz.
        [("Origin", "https://fremd.example")],
        [("Origin", "http://127.0.0.1:9")],
        [("Origin", "null")],
        [("Origin", "")],
        [("Origin", eigen)],                                            # ohne Schema
        [("Origin", f"http://{eigen}.fremd.example")],
        [("Origin", f"http://{eigen}@fremd.example")],
        [("Origin", f"file://{eigen}")],
        # Ein guter Kopf hebt einen schlechten nicht auf.
        [("Sec-Fetch-Site", "same-origin"), ("Origin", "https://fremd.example")],
        [("Sec-Fetch-Site", "cross-site"), ("Origin", f"http://{eigen}")],
        [("Origin", f"http://{eigen}"), ("Origin", "https://fremd.example")],
        [("Sec-Fetch-Site", "same-origin"), ("Sec-Fetch-Site", "cross-site")],
    ]


def test_kein_post_weg_fehlt_in_dieser_probe(server_modul):  # noqa: F811
    assert set(server_modul.WEGTAFEL) <= set(POST_WEGE)
    assert set(server_modul.WEGTAFEL_LESEN) <= set(GET_WEGE)


@pytest.mark.parametrize("anmeldung", ["ohne Kennwort", "angemeldet", "nicht angemeldet"])
@pytest.mark.parametrize("weg", POST_WEGE)
def test_eine_fremde_seite_bekommt_403_und_loest_nichts_aus(server_modul, weg, anmeldung):  # noqa: F811
    kennwort = None if anmeldung == "ohne Kennwort" else KENNWORT
    dazu = [_angemeldet()] if anmeldung == "angemeldet" else []
    with _Dienst(server_modul, kennwort=kennwort) as d:
        eigen = f"127.0.0.1:{d.anschluss}"
        for koepfe in _fremde_koepfe(eigen):
            code, text = d.frage("POST", weg, *koepfe, *dazu, host=eigen)
            assert code == 403, (koepfe, code, text)
            assert "Webseite" in _satz(text)
        assert d.behandelt == []


@pytest.mark.parametrize("kennwort", [None, KENNWORT])
def test_eine_fremde_seite_startet_keinen_lauf(server_modul, tmp_path, ohne_rechnen, kennwort):  # noqa: F811
    """Der Befund selbst: derselbe Aufruf, einmal fremd und einmal ohne Köpfe."""
    laeufe = ohne_rechnen
    dazu = [_angemeldet()] if kennwort else []
    with _Dienst(server_modul, nur_tuer=False, ordner=str(_mappe_mit(tmp_path, 0)),
                 kennwort=kennwort) as d:
        code, text = d.frage("POST", "/api/rechne", ("Sec-Fetch-Site", "cross-site"),
                             ("Origin", "https://fremd.example"), *dazu)
        time.sleep(0.3)
        assert (code, laeufe) == (403, []), text
        # DIE GEGENPROBE: Ohne die Köpfe startet genau dieser Aufruf einen Lauf.
        code, text = d.frage("POST", "/api/rechne", *dazu)
        ende = time.monotonic() + 5
        while not laeufe and time.monotonic() < ende:
            time.sleep(0.02)
        assert code == 200 and len(laeufe) == 1, text


# ============================================================ Satz 2: ohne Browser wie bisher

@pytest.mark.parametrize("kennwort", [None, KENNWORT])
def test_ohne_browser_koepfe_kommt_jeder_weg_an(server_modul, kennwort):  # noqa: F811
    """So fragen die Mac-App, die Werkzeuge und KosmoOrbit."""
    dazu = [_angemeldet()] if kennwort else []
    with _Dienst(server_modul, kennwort=kennwort) as d:
        for weg in POST_WEGE:
            assert d.frage("POST", weg, *dazu)[0] == 200, weg
        assert d.behandelt == POST_WEGE


def test_nicht_angemeldet_heisst_ohne_browser_koepfe_weiter_401(server_modul):  # noqa: F811
    with _Dienst(server_modul, kennwort=KENNWORT) as d:
        assert d.frage("POST", "/api/rechne")[0] == 401


# ===================================================== die eigene Seite, Satz 4: Tailscale Serve

@pytest.mark.parametrize("host, ursprung", [
    ("127.0.0.1:8731", "http://127.0.0.1:8731"),
    ("localhost:8731", "http://localhost:8731"),
    (NETZNAME, f"https://{NETZNAME}"),                              # Tailscale Serve, 8443
    (NETZNAME.upper(), f"https://{NETZNAME}"),
    ("rechner.beispiel-netz.ts.net", "https://rechner.beispiel-netz.ts.net"),
    ("rechner.beispiel-netz.ts.net:443", "https://rechner.beispiel-netz.ts.net"),
    ("192.0.2.10:8731", "http://192.0.2.10:8731"),                  # --im-heimnetz
    ("192.0.2.10:8732", "https://192.0.2.10:8732"),                 # --heimnetz
    ("[2001:db8::1]:8731", "http://[2001:db8::1]:8731"),
])
def test_mit_kennwort_gilt_derselbe_name_als_eigene_seite(server_modul, host, ursprung):  # noqa: F811
    weiter = [("X-Forwarded-For", "192.0.2.7"), ("X-Forwarded-Host", host),
              ("X-Forwarded-Proto", "https")] if ursprung.startswith("https") else []
    with _Dienst(server_modul, kennwort=KENNWORT) as d:
        for weg in POST_WEGE:
            for fetch in ([], [("Sec-Fetch-Site", "same-origin")], [("Sec-Fetch-Site", "none")]):
                code, text = d.frage("POST", weg, _angemeldet(), ("Origin", ursprung), *fetch,
                                     *weiter, host=host)
                assert code == 200, (weg, fetch, text)


@pytest.mark.parametrize("ursprung", [
    "https://anderer.beispiel-netz.ts.net:8443",        # ein anderer Rechner im selben Netz
    "https://rechner.beispiel-netz.ts.net",             # KosmoOrbit auf 443 am selben Rechner
    "http://127.0.0.1:8731",
])
def test_ueber_tailscale_ist_ein_anderer_name_oder_anschluss_fremd(server_modul, ursprung):  # noqa: F811
    with _Dienst(server_modul, kennwort=KENNWORT) as d:
        code, text = d.frage("POST", "/api/rechne", _angemeldet(), ("Origin", ursprung),
                             ("X-Forwarded-For", "192.0.2.7"), host=NETZNAME)
        assert code == 403, text
        assert d.behandelt == []


# ================================================================ Satz 5: nur eigene Adressen

@pytest.mark.parametrize("methode, wege", [("GET", GET_WEGE), ("POST", POST_WEGE)])
def test_ohne_kennwort_gilt_nur_die_eigene_adresse(server_modul, methode, wege):  # noqa: F811
    """Gegen das Umbiegen eines Namens: Zeigt ``fremd.example`` auf 127.0.0.1, ist die fremde
    Seite für den Browser die eigene, und nur der ``Host`` verrät sie noch."""
    fremd = ["fremd.example", "fremd.example:8731", "127.0.0.1.fremd.example",
             "localhost.fremd.example:8731", "127.0.0.1@fremd.example", "127.0.0.1:x", "",
             "0.0.0.0:8731", None, ["127.0.0.1", "fremd.example"]]
    with _Dienst(server_modul) as d:
        for weg in [w for w in wege if w != "/api/hallo"]:      # die eine Ausnahme, siehe unten
            for host in fremd:
                code, text = d.frage(methode, weg, host=host)
                assert code == 403, (weg, host, code)
                assert "127.0.0.1" in _satz(text), text
        assert d.behandelt == []
        for host in ("127.0.0.1", "localhost", "LOCALHOST:8731", f"127.0.0.1:{d.anschluss}"):
            for weg in wege:
                assert d.frage(methode, weg, host=host)[0] == 200, (weg, host)


@pytest.mark.parametrize("kennwort", [None, KENNWORT])
def test_das_hallo_antwortet_unter_jedem_namen_und_sagt_nur_drei_dinge(server_modul, kennwort):  # noqa: F811
    """Die Mac-App sucht den Heim-PC unter seinem Tailscale-Namen, auch ohne Kennwort."""
    weiter = [("X-Forwarded-For", "192.0.2.7"), ("X-Forwarded-Host", NETZNAME)]
    with _Dienst(server_modul, nur_tuer=False, kennwort=kennwort) as d:
        for host, koepfe in ((NETZNAME, weiter), (NETZNAME, []), ("fremd.example", []),
                             ("127.0.0.1", []), (None, [])):
            code, text = d.frage("GET", "/api/hallo", *koepfe, host=host)
            assert code == 200, (host, text)
            assert json.loads(text) == {
                "visbox": True, "fassung": server_modul.aiimaging.__version__,
                "name": "Visbox Heim-PC"}
        # Die Ausnahme ist genau dieser Weg: kein Anhängsel, kein POST.
        for methode, weg in (("GET", "/api/hallo/"), ("GET", "/api/hallo/x"),
                             ("POST", "/api/hallo")):
            assert d.frage(methode, weg, host=NETZNAME)[0] == (401 if kennwort else 403), weg


def test_mit_kennwort_ist_jeder_name_recht(server_modul):  # noqa: F811
    with _Dienst(server_modul, kennwort=KENNWORT) as d:
        for host in (NETZNAME, "192.0.2.10:8731", "rechner.local:8731"):
            assert d.frage("GET", "/", _angemeldet(), host=host)[0] == 200, host
            assert d.frage("GET", "/api/hallo", host=host)[0] == 200, host


def test_ueber_tailscale_ohne_kennwort_bleibt_der_satz_zur_weiterleitung(server_modul):  # noqa: F811
    with _Dienst(server_modul) as d:
        code, text = d.frage("GET", "/", ("X-Forwarded-For", "192.0.2.7"), host=NETZNAME)
        assert code == 403 and "Weiterleitung" in _satz(text)


def test_die_adresse_vom_start_gehoert_dazu(server_modul):  # noqa: F811
    server = server_modul.baue_server(anschluss=0)
    try:
        assert server.RequestHandlerClass.eigene_adressen == {"127.0.0.1", "localhost"}
    finally:
        server.server_close()


# ================================================================= Satz 3: im echten Browser

class _Tab:
    def __init__(self, browser):  # noqa: F811
        self.browser = browser

    def __enter__(self):
        self.tab, self.kennung = self.browser.neuer_tab()
        self.tab.fenster(1440, 900)
        return self.tab

    def __exit__(self, *_):
        self.browser.schliesse_tab(self.tab, self.kennung)


def _warte(bedingung, was: str, frist: float = 15.0) -> None:
    ende = time.monotonic() + frist
    while not bedingung():
        assert time.monotonic() < ende, f"nicht eingetreten: {was}"
        time.sleep(0.05)


def test_die_web_seite_startet_einen_lauf(browser, server_modul, tmp_path, ohne_rechnen):  # noqa: F811
    with _Dienst(server_modul, nur_tuer=False, ordner=str(_mappe_mit(tmp_path, 1))) as d, \
            _Tab(browser) as tab:
        tab.gehe(d.ursprung + "/")
        tab.warte_auf("(document.getElementById('rechnen') || {}).disabled === false")
        tab.klicke("#rechnen")
        _warte(lambda: ohne_rechnen and d.posts, "der Lauf")
        weg, code, koepfe = d.posts[-1]
        assert (weg, code) == ("/api/rechne", 200)
        # Der Browser schickt die Köpfe wirklich; ohne sie prüfte diese Probe nichts.
        assert koepfe["Origin"] == d.ursprung and koepfe["Sec-Fetch-Site"] == "same-origin"


def test_die_knotenansicht_fragt_lot(browser, server_modul, tmp_path):  # noqa: F811
    with _Ollama(lambda _: {"content": "Der Graph beginnt beim Modell."}) as o, \
            _Knoten(browser, server_modul, tmp_path, o.adresse) as k:
        k.frage("Womit beginnt der Graph?")
        k.tab.warte_auf("document.querySelectorAll('[data-testid=\"assistent-beitrag\"]')"
                        ".length === 2")
        assert k.beitraege()[-1] == ["assistent", "Der Graph beginnt beim Modell."]


def test_die_knotenansicht_startet_und_gibt_frei(browser, server_modul, tmp_path):  # noqa: F811
    sys.path.insert(0, str(WURZEL / "tools"))
    try:
        from make_test_glb import baue_glb, situationsszene
    finally:
        sys.path.remove(str(WURZEL / "tools"))
    haus = tmp_path / "quelle" / "haus.glb"
    haus.parent.mkdir()
    haus.write_bytes(baue_glb(situationsszene()))
    with _Dienst(server_modul, nur_tuer=False, ordner=str(_mappe(tmp_path, haus))) as d, \
            _Tab(browser) as tab:
        tab.gehe(d.ursprung + "/knoten/")
        tab.warte_auf(f"window.visboxKi && {_GRAPH} !== null", frist=30)
        for knopf in ("render-grundlage", "render-freigeben"):
            tab.warte_auf(f"(document.querySelector('[data-testid=\"{knopf}\"]') || {{}})"
                          ".disabled === false", frist=30)
            tab.klicke(f'[data-testid="{knopf}"]')
        _warte(lambda: any(w.endswith("/approve") for w, _, _ in d.posts), "die Freigabe")
        assert [c for w, c, _ in d.posts if w == "/bruecke/jobs"] == [200], d.posts
        assert [c for w, c, _ in d.posts if w.endswith("/approve")] == [200], d.posts


@pytest.mark.parametrize("kennwort", [None, KENNWORT])
def test_eine_seite_von_einem_anderen_anschluss_bekommt_403(
        browser, server_modul, tmp_path, ohne_rechnen, kennwort):  # noqa: F811
    class Fremd(BaseHTTPRequestHandler):
        def do_GET(self):  # noqa: N802
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.end_headers()
            self.wfile.write(b"<!doctype html><title>fremd</title><body>fremd</body>")

        def log_message(self, *_):
            pass

    fremd = ThreadingHTTPServer(("127.0.0.1", 0), Fremd)
    threading.Thread(target=fremd.serve_forever, daemon=True).start()
    wege = ["/api/rechne", "/api/assistent", "/bruecke/jobs/vis-1-abcdef/approve"]
    try:
        with _Dienst(server_modul, nur_tuer=False, ordner=str(_mappe_mit(tmp_path, 0)),
                     kennwort=kennwort) as d, _Tab(browser) as tab:
            if kennwort:                    # der Architekt ist angemeldet
                tab.gehe(d.ursprung.replace("://", f"://visbox:{kennwort}@") + "/")
                tab.warte_auf("!!document.getElementById('rechnen')")
            tab.gehe(f"http://127.0.0.1:{fremd.server_address[1]}/")
            tab.warte_auf("document.title === 'fremd'")
            for weg in wege:
                tab.werte(f"fetch('{d.ursprung}{weg}', {{method: 'POST', mode: 'no-cors', "
                          "credentials: 'include', body: '{}'}).then(() => 1, () => 0)")
            # Und als Formular: Das braucht kein Skript, das eine Antwort lesen will.
            tab.werte(f"""(() => {{ const f = document.createElement('form');
                f.method = 'POST'; f.enctype = 'text/plain'; f.action = '{d.ursprung}/api/rechne';
                document.body.append(f); f.submit(); }})()""")
            _warte(lambda: len(d.posts) == 4, "vier Anfragen")
            time.sleep(0.3)
            assert [(w, c) for w, c, _ in d.posts] == [
                (w, 403) for w in (*wege, "/api/rechne")]
            assert ohne_rechnen == []
            if kennwort:                    # die Anmeldung reiste mit, sie öffnet nur nichts
                assert all("Authorization" in k for _, _, k in d.posts[:3]), d.posts
    finally:
        fremd.shutdown()
        fremd.server_close()


def test_die_eigene_seite_zeigt_unter_fremdem_namen_nichts(server_modul, tmp_path):  # noqa: F811
    """Ohne Attrappe: Die Mappe geht unter einem fremden Namen nicht hinaus."""
    with _Dienst(server_modul, nur_tuer=False, ordner=str(_mappe_mit(tmp_path, 0))) as d:
        assert d.frage("GET", "/api/projekt")[0] == 200
        code, text = d.frage("GET", "/api/projekt", host="fremd.example")
        assert code == 403 and list(json.loads(text)) == ["fehler"]
