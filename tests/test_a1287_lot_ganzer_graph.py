"""A1287 «Lot kennt den ganzen Graph»: der Assistent sieht alle Knoten oder sagt, wie viele er las.

Anlass (Gegenlesung A1284, Befund 1): Das Ergebnis von ``graph_lesen`` wurde bei 6000 Zeichen still
abgeschnitten. Ab etwa 13 Knoten fehlten die zuletzt gesetzten, ein zweiter Graph fehlte ganz, und
«Wie viele Knoten hat mein Graph?» bekam eine falsche Zahl.

Die Graphen hier haben die Form von ``graphLesen`` (``ki-werkzeuge.ts``), mit Kennungen in der
echten Länge. Dass die Form stimmt, prüft die Probe im Browser an der echten Seite.
"""
from __future__ import annotations

import json
import threading

import pytest

from aiimaging import assistent
from test_a0851_klick_zum_bild import browser, server_modul  # noqa: F401 (Vorrichtungen)
from test_a1284_lot_browser import _da, _Knoten, _Ollama

GRENZE = assistent.ERGEBNIS_HOECHSTENS
WERKZEUGE = [{"name": n, "description": n, "inputSchema": {"type": "object", "properties": {}}}
             for n in ("graph_lesen", "vis_nodeParametrieren", "vis_nodeLoeschen")]

#: typ → (Titel, Eingänge, Ausgänge, Parameter, was nur dieser Knoten trägt), aus dem echten Katalog.
TYPEN = {
    "modell": ("Modell", [], ["szene"], {}, {}),
    "kamera": ("Kamera", [], ["kameras"], {"art": "auto"}, {"blicke": []}),
    "stimmung": ("Stimmung", [], ["prompt"], {"preset": "morgen", "presets": '["morgen"]'}, {}),
    "render": ("Render", ["szene", "prompt", "treue", "samples", "kameras", "skizze"], ["bild"], {},
               {"grundlage": None, "guete": "voll"}),
}


def _graph(nr: int, knoten: int, *, gezeigt: bool = True, name: str = "Graph 1") -> dict:
    """Ein verbundener Graph: je vier Knoten Modell, Kamera, Stimmung und ihr Render-Knoten."""
    kennung = lambda art, i: f"{art}_mxy{nr}ozr{i:03d}ljzxli"  # noqa: E731
    kn, kanten = [], []
    for i in range(knoten):
        typ = list(TYPEN)[i % 4]
        titel, ein, aus, parameter, eigen = TYPEN[typ]
        n = {"nodeId": kennung("node", i), "typ": typ, "label": titel, "x": 40 + 280 * i, "y": 396,
             "eingeklappt": False,
             "eingaenge": [{"name": p, "typ": p, "label": p.title(), "kante": None} for p in ein],
             "ausgaenge": [{"name": p, "typ": p, "label": p.title(), "kanten": []} for p in aus],
             "parameter": dict(parameter), "lauf": None, **eigen}
        if typ == "render":
            for abstand, eingang in ((3, 0), (2, 4), (1, 1)):
                quelle = kn[i - abstand]
                k = {"edgeId": kennung("edge", len(kanten)), "from": quelle["nodeId"],
                     "fromPort": quelle["ausgaenge"][0]["name"], "to": n["nodeId"],
                     "toPort": ein[eingang]}
                kanten.append(k)
                n["eingaenge"][eingang]["kante"] = {"edgeId": k["edgeId"], "von": k["from"],
                                                    "port": k["fromPort"]}
                quelle["ausgaenge"][0]["kanten"].append(
                    {"edgeId": k["edgeId"], "nach": k["to"], "port": k["toPort"]})
        kn.append(n)
    return {"graphId": kennung("visgraph", 0), "name": name, "gezeigt": gezeigt, "knoten": kn,
            "kanten": kanten}


def _text(*graphen: dict, **mehr) -> str:
    return json.dumps({"graphen": list(graphen), "renderAuftrag": None, **mehr}, ensure_ascii=False,
                      separators=(",", ":"))


class _Modell:
    """Antwortet der Reihe nach und hält fest, was es zu lesen bekam."""
    modell = assistent.VORGABE_MODELL

    def __init__(self, *botschaften):
        self.botschaften = list(botschaften) or [{"content": "Der Graph hat einige Knoten."}]
        self.gesehen: list[list[dict]] = []

    def chat(self, nachrichten, werkzeuge):
        self.gesehen.append(json.loads(json.dumps(nachrichten)))
        return self.botschaften.pop(0)

    def ergebnis(self, nr: int = 0) -> str:
        return [m["content"] for m in self.gesehen[-1] if m["role"] == "tool"][nr]


def _frage(*ergebnisse, modell=None, nachricht="Wie viele Knoten hat mein Graph?", werkzeuge=WERKZEUGE):
    """Fragt mit diesen Ergebnissen; ein Ergebnis ist ein Text oder (werkzeug, argumente, text)."""
    modell = modell or _Modell()
    schritte = [dict(zip(("werkzeug", "argumente", "ergebnis"),
                         e if isinstance(e, tuple) else ("graph_lesen", {}, e))) for e in ergebnisse]
    antwort = assistent.frage(nachricht, werkzeuge=werkzeuge, schritte=schritte, sprachmodell=modell)
    return antwort, modell


def _satz(x: int, y: int) -> str:
    return f"Der Graph ist gross; ich habe nur {x} von {y} Knoten gelesen."


def _gelesene(daten: dict) -> list[str]:
    return [k["nodeId"] for g in daten["graphen"] for k in g["knoten"]]


# ------------------------------------------------------------------------------------ Satz 1

@pytest.mark.parametrize("knoten, hoechstens", [(10, 3000), (27, GRENZE)])
def test_alle_knoten_titel_und_kanten_gehen_verdichtet_ans_modell(knoten, hoechstens):
    g = _graph(1, knoten)
    roh = _text(g)
    antwort, m = _frage(roh)
    beim_modell = m.ergebnis()
    assert len(beim_modell) <= hoechstens < len(roh)
    daten = json.loads(beim_modell)
    (graph,) = daten["graphen"]
    assert graph["anzahlKnoten"] == knoten
    assert [(k["nodeId"], k["typ"], k["label"]) for k in graph["knoten"]] == \
        [(k["nodeId"], k["typ"], k["label"]) for k in g["knoten"]]
    gelesen = {(k["nodeId"], eingang, *kante) for k in graph["knoten"]
               for eingang, kante in k.get("ein", {}).items() if kante}
    assert gelesen == {(k["to"], k["toPort"], k["from"], k["fromPort"], k["edgeId"])
                       for k in g["kanten"]}
    assert graph["knoten"][3]["ein"]["treue"] is None, "ein freier Eingang fehlt"
    assert graph["knoten"][3]["aus"] == ["bild"]
    # KEINE DOPPELTE KANTENLISTE: jede Kante steht genau einmal im Text.
    assert all(beim_modell.count(k["edgeId"]) == 1 for k in g["kanten"])
    assert "Der Graph ist gross" not in antwort["antwort"]


def test_was_ein_knoten_sonst_traegt_bleibt():
    """Parameter, Lauf, Grundlage, Güte, Blicke: Dagegen prüft der Kern die Angaben des Modells."""
    g = _graph(1, 4)
    g["knoten"][1]["blicke"] = [{"blickId": "b1", "name": "Hofblick"}]
    g["knoten"][2]["parameter"] = {"preset": "abend", "staerke": 0}
    g["knoten"][2]["zaehler"] = 0                         # ein Feld, das erst später dazukommt
    g["knoten"][3].update(lauf={"status": "fertig", "seed": 4711, "mitBild": True},
                          grundlage={"id": "gr1", "seed": 7, "kameras": 1, "ebenen": ["tiefe"]},
                          unbekannterTyp=True, eingeklappt=True)
    _, m = _frage(_text(g))
    kamera, stimmung, render = json.loads(m.ergebnis())["graphen"][0]["knoten"][1:]
    assert kamera["blicke"] == [{"blickId": "b1", "name": "Hofblick"}]
    assert stimmung["parameter"] == {"preset": "abend", "staerke": 0} and stimmung["zaehler"] == 0
    assert {f: render[f] for f in ("lauf", "grundlage", "guete", "unbekannterTyp", "eingeklappt")} \
        == {f: g["knoten"][3][f] for f in ("lauf", "grundlage", "guete", "unbekannterTyp",
                                          "eingeklappt")}


def test_eine_kante_an_einem_unbekannten_typ_geht_nicht_verloren():
    """Ein Typ ohne Katalog hat keine Eingänge: Seine Kante steht nur in der Kantenliste."""
    g = _graph(1, 4)
    g["knoten"].append({**g["knoten"][0], "nodeId": "node_alt", "typ": "alt", "label": "alt",
                        "eingaenge": [], "ausgaenge": [], "unbekannterTyp": True})
    g["kanten"].append({"edgeId": "edge_alt", "from": g["knoten"][3]["nodeId"], "fromPort": "bild",
                        "to": "node_alt", "toPort": "bild"})
    _, m = _frage(_text(g))
    assert json.loads(m.ergebnis())["graphen"][0]["weitereKanten"] == [
        [g["knoten"][3]["nodeId"], "bild", "node_alt", "bild", "edge_alt"]]


# ------------------------------------------------------------------------------------ Satz 2

def test_sechzig_knoten_werden_an_knotengrenzen_gekuerzt_und_beide_erfahren_es():
    g = _graph(1, 60)
    antwort, m = _frage(_text(g), modell=_Modell({"content": "Der Graph hat 60 Knoten."}))
    beim_modell = m.ergebnis()
    assert len(beim_modell) <= GRENZE
    daten = json.loads(beim_modell)
    x = len(_gelesene(daten))
    assert 20 < x < 60
    # In der Reihenfolge des Graphen; passt ein grosser Knoten nicht mehr, dann vielleicht der nächste.
    reihe = [k["nodeId"] for k in g["knoten"]]
    assert _gelesene(daten) == [n for n in reihe if n in _gelesene(daten)]
    assert _gelesene(daten)[:20] == reihe[:20]
    assert f"{x} von 60 Knoten" in daten["gekürzt"]
    assert daten["graphen"][0]["anzahlKnoten"] == 60
    # Jeder gezeigte Knoten ist ganz: Ein Render-Knoten hat alle sechs Eingänge.
    assert all(len(k["ein"]) == 6 for k in daten["graphen"][0]["knoten"] if k["typ"] == "render")
    assert antwort == {"antwort": f"Der Graph hat 60 Knoten. {_satz(x, 60)}"}


def test_der_offene_graph_kommt_zuerst_und_der_andere_wird_genannt():
    zu, offen = _graph(1, 40, gezeigt=False), _graph(2, 20, name="Variante Dach")
    antwort, m = _frage(_text(zu, offen))
    daten = json.loads(m.ergebnis())
    assert [(g["name"], g["anzahlKnoten"]) for g in daten["graphen"]] == [("Variante Dach", 20),
                                                                      ("Graph 1", 40)]
    assert [k["nodeId"] for k in daten["graphen"][0]["knoten"]] == [k["nodeId"] for k in offen["knoten"]]
    x = len(_gelesene(daten))
    assert 20 <= x < 60 and f"{x} von 60 Knoten" in daten["gekürzt"]
    assert antwort["antwort"].endswith(_satz(x, 60))


def test_liest_das_modell_den_zweiten_graph_nach_zaehlt_er_mit():
    a, b = _graph(1, 24), _graph(2, 24, gezeigt=False, name="Variante Dach")
    antwort, _ = _frage(_text(a, b), ("graph_lesen", {"graphId": b["graphId"]}, _text(b)))
    assert "Der Graph ist gross" not in antwort["antwort"]


def test_ein_riesiger_knoten_verdraengt_die_uebrigen_nicht():
    g = _graph(1, 8)
    g["knoten"][2]["parameter"] = {"text": "Lärche " * 2000}
    antwort, m = _frage(_text(g))
    assert _gelesene(json.loads(m.ergebnis())) == [k["nodeId"] for i, k in enumerate(g["knoten"])
                                                  if i != 2]
    assert antwort["antwort"].endswith(_satz(7, 8))


def test_der_satz_steht_auf_jedem_ausgang_genau_einmal():
    roh = _text(_graph(1, 60))
    _, m = _frage(roh)
    x = len(_gelesene(json.loads(m.ergebnis())))
    # Das Modell schreibt den Satz aus dem Verlauf mit falschen Zahlen ab.
    abgeschrieben, _ = _frage(roh, modell=_Modell({"content": f"Viele. {_satz(3, 9)}"}))
    assert abgeschrieben == {"antwort": f"Viele. {_satz(x, 60)}"}
    ohne_punkt, _ = _frage(roh, modell=_Modell({"content": f"Viele. {_satz(3, 9)[:-1]}"}))
    assert ohne_punkt == abgeschrieben
    # Kein passendes Werkzeug gefunden.
    falsch = {"content": "", "tool_calls": [{"function": {"name": "gibt_es_nicht", "arguments": {}}}]}
    ohne, _ = _frage(roh, modell=_Modell(*[falsch] * assistent.RUNDEN_HOECHSTENS))
    assert "kein passendes Werkzeug" in ohne["antwort"] and ohne["antwort"].endswith(_satz(x, 60))


def test_eine_kennung_die_das_modell_nicht_las_gilt_weiter_als_geraten():
    g = _graph(1, 60)
    ruf = lambda i: {"content": "", "tool_calls": [{"function": {  # noqa: E731
        "name": "vis_nodeLoeschen", "arguments": {"graphId": g["graphId"],
                                                  "nodeId": g["knoten"][i]["nodeId"]}}}]}
    gelesen, _ = _frage(_text(g), modell=_Modell(ruf(3)), nachricht="Lösch ihn.")
    assert gelesen["schritte_offen"][0]["argumente"]["nodeId"] == g["knoten"][3]["nodeId"]
    ungelesen, _ = _frage(_text(g), modell=_Modell(ruf(59), {"content": "Den kenne ich nicht."}),
                          nachricht="Lösch ihn.")
    assert "schritte_offen" not in ungelesen


def test_fehlt_nur_beiwerk_heisst_es_nicht_es_fehlten_knoten():
    antwort, m = _frage(_text(_graph(1, 12), renderAuftrag={"prompt": "y" * 9000}))
    daten = json.loads(m.ergebnis())
    assert len(_gelesene(daten)) == 12 and "Der Graph ist gross" not in antwort["antwort"]
    assert "Angaben zum Projekt" in daten["gekürzt"] and "von 12 Knoten" not in daten["gekürzt"]


def test_der_katalog_faellt_nicht_still_weg():
    katalog = [{"typ": f"typ{i}", "label": f"Typ {i}", "hilfe": "Ein langer Hilfesatz. " * 10,
                "eingaenge": ["szene:szene"], "ausgaenge": ["bilder:bilder"], "parameter": []}
               for i in range(18)]
    _, m = _frage(_text(_graph(1, 10), katalog=katalog))
    daten = json.loads(m.ergebnis())
    assert len(m.ergebnis()) <= GRENZE
    assert [t["typ"] for t in daten["katalog"]] == [t["typ"] for t in katalog]
    assert "Hilfetexte" in daten["gekürzt"]
    antwort, m = _frage(_text(_graph(1, 60), katalog=katalog * 4))
    daten = json.loads(m.ergebnis())
    # DIE KNOTEN GEHEN VOR (Runde 2): Neben 60 Knoten bleibt für den Katalog höchstens ein Rest.
    ohne = json.loads(_frage(_text(_graph(1, 60)))[1].ergebnis())
    assert len(m.ergebnis()) <= GRENZE and len(daten.get("katalog", [])) < 72
    assert _gelesene(daten) == _gelesene(ohne)
    assert "Knotentypen" in daten["gekürzt"]
    assert antwort["antwort"].endswith(_satz(len(_gelesene(daten)), 60))


# ------------------------------------------------------------------------------------ Satz 7

def _katalog(anzahl: int = 18) -> list[dict]:
    """So gross wie der echte: 18 Typen, ohne Hilfetexte rund 3300 Zeichen."""
    return [{"typ": f"typ{i}", "label": f"Typ {i}", "hilfe": "Ein langer Hilfesatz. " * 10,
             "eingaenge": ["szene:szene", "prompt:prompt", "kameras:kameras"],
             "ausgaenge": ["bilder:bilder"], "parameter": ["preset:string", "staerke:number"]}
            for i in range(anzahl)]


@pytest.mark.parametrize("knoten", [10, 16, 20, 27])
def test_mit_katalog_kommen_so_viele_knoten_an_wie_ohne(knoten):
    antwort, m = _frage(("graph_lesen", {"katalog": True}, _text(_graph(1, knoten), katalog=_katalog())))
    daten = json.loads(m.ergebnis())
    assert len(m.ergebnis()) <= GRENZE
    assert len(_gelesene(daten)) == knoten and "Der Graph ist gross" not in antwort["antwort"]
    da = len(daten.get("katalog", []))
    if da < 18:
        assert (f"nur {da} von 18 Knotentypen" if da else "ohne den Katalog der Knotentypen") \
            in daten["gekürzt"]


def test_der_katalog_verdraengt_auch_am_rand_keinen_knoten():
    """Jede Länge: Was ohne Katalog ganz hineinpasst, kommt auch mit Katalog ganz an."""
    for zeichen in range(0, 1400, 20):
        g = _graph(1, 24)
        g["knoten"][0]["parameter"] = {"text": "x" * zeichen}
        ohne, mit = (json.loads(_frage(_text(g, **k))[1].ergebnis())
                     for k in ({}, {"katalog": _katalog()}))
        assert _gelesene(mit) == _gelesene(ohne), zeichen


# ------------------------------------------------------------------------------------ Satz 8

VERLAUF = [{"von": "mensch", "text": "Wie viele Knoten hat mein Graph?"},
           {"von": "assistent", "text": f"Viele. {_satz(33, 60)}"}]


def _rueckfrage(sagt: str, verlauf=VERLAUF, nachricht="Hast du alle Knoten gelesen?", **mehr) -> str:
    return assistent.frage(nachricht, verlauf, werkzeuge=WERKZEUGE,
                           sprachmodell=_Modell({"content": sagt}), **mehr)["antwort"]


@pytest.mark.parametrize("sagt, erwartet", [
    (_satz(33, 60), _satz(33, 60)),
    (f"Nein. {_satz(33, 60)}", f"Nein. {_satz(33, 60)}"),
    (_satz(3, 9)[:-1], _satz(33, 60)),                    # falsch abgeschrieben
    (_satz(33, 60).replace("gross", "groß"), _satz(33, 60)),
    ("Nein, nur 33 von 60 Knoten.", "Nein, nur 33 von 60 Knoten."),
    ("Ja, alle.", f"Ja, alle. Beim letzten Lesen: {_satz(33, 60)}"),
], ids=["woertlich", "mit-vorsatz", "falsche-zahl", "scharfes-s", "umschrieben",
        "behauptet-alles"])
def test_die_rueckfrage_ohne_neues_lesen_nennt_die_zahl_aus_dem_letzten_lesen(sagt, erwartet):
    assert _rueckfrage(sagt) == erwartet


def test_die_rueckfrage_erfindet_keine_zahl():
    assert "Der Graph ist gross" not in _rueckfrage(f"Ja. {_satz(3, 9)}", verlauf=())
    # Nach dem grossen Graph wurde etwas ohne Lücke beantwortet: Ob neu gelesen wurde, weiss niemand.
    spaeter = [*VERLAUF, {"von": "mensch", "text": "Und jetzt?"}, {"von": "assistent", "text": "Zehn."}]
    assert _rueckfrage("Ja, alle.", verlauf=spaeter) == "Ja, alle."
    # Eine andere Frage bekommt den Satz nicht noch einmal.
    assert _rueckfrage("Morgenlicht.", nachricht="Welche Stimmung ist eingestellt?") == "Morgenlicht."
    # Den Satz aus dem Mund des Architekten nimmt der Kern nicht als Zahl.
    vom_menschen = [{"von": "mensch", "text": _satz(1, 2)}, {"von": "assistent", "text": "Gut."}]
    assert "Der Graph ist gross" not in _rueckfrage(f"Ja. {_satz(1, 2)}", verlauf=vom_menschen)


def test_fehlen_knoten_erfaehrt_das_modell_dass_auch_ihre_kanten_fehlen():
    _, m = _frage(_text(_graph(1, 60)))
    assert "Knoten, die übrigen und ihre Kanten fehlen hier" in json.loads(m.ergebnis())["gekürzt"]


# ------------------------------------------------------------------------------------ Satz 9

def _leitung(monkeypatch, antwort):
    """Hört an der Leitung zu Ollama mit; dorthin geht nichts."""
    rumpfe = []

    def oeffne(anfrage, frist):
        rumpfe.append(json.loads(anfrage.data))
        return json.dumps(antwort).encode()
    monkeypatch.setattr(assistent, "_oeffne", oeffne)
    return rumpfe


@pytest.mark.parametrize("mehr", [{}, {"werkzeuge": WERKZEUGE}], ids=["vorschlaege", "knotenansicht"])
def test_der_kern_nennt_ollama_den_kontext_und_verbietet_das_stille_kuerzen(monkeypatch, mehr):
    rumpfe = _leitung(monkeypatch, {"message": {"content": "Hallo."}, "done_reason": "stop"})
    assert assistent.frage("Hallo", sprachmodell=assistent.Ollama(), **mehr)["antwort"] == "Hallo."
    assert rumpfe[0]["options"] == {"num_ctx": assistent.KONTEXT_TOKEN}
    assert rumpfe[0]["truncate"] is False and rumpfe[0]["shift"] is False


def test_die_groesste_gewoehnliche_anfrage_und_die_antwort_passen_in_den_kontext():
    """Gemessen mit Ollama (Token): 5160 Anweisung und Mac-Liste, 4251 Frage und Graph im engsten Fall."""
    assert 5160 + 4251 + assistent.ANTWORT_TOKEN <= assistent.KONTEXT_TOKEN
    # Die nächstkleinere Stufe reicht nicht: Der Kontext kostet Grafikspeicher.
    assert 5160 + 4251 + assistent.ANTWORT_TOKEN > assistent.KONTEXT_TOKEN - 1024


def test_reicht_der_kontext_fuers_denken_nicht_kommt_ein_satz_statt_fertig(monkeypatch):
    _leitung(monkeypatch, {"message": {"content": "", "thinking": "hm"}, "done_reason": "length"})
    with pytest.raises(assistent.AssistentError, match="zu lange überlegt"):
        assistent.frage("Hallo", werkzeuge=WERKZEUGE, sprachmodell=assistent.Ollama())


#: So lang wie die echte Liste (13461 Zeichen); nur daneben wird der Platz für vier Lesungen knapp.
WERKZEUGE_LANG = [{**w, "description": "Setzt etwas am Graph der Knotenansicht. " * 100} for w in WERKZEUGE]


def _token(m) -> int:
    return assistent._token_geschaetzt(json.dumps(m, ensure_ascii=False))


@pytest.mark.parametrize("mehr", [{}, {"werkzeuge": WERKZEUGE}], ids=["vorschlaege", "knotenansicht"])
def test_ist_die_anfrage_zu_gross_faellt_der_aelteste_verlauf_weg_und_es_wird_gesagt(mehr):
    verlauf = [{"von": ("mensch", "assistent")[i % 2], "text": f"Beitrag {i}. " + "Hofseite und Dach, " * 180 + "Ende."}
               for i in range(40)]
    m = _Modell({"content": "Gut."})
    assistent.frage("Und jetzt?", verlauf, sprachmodell=m, **mehr)
    (nachrichten,) = m.gesehen
    system, *mitte, letzte = nachrichten
    assert system["role"] == "system" and letzte == {"role": "user", "content": "Und jetzt?"}
    assert 0 < len(mitte) < 40, "es bleibt, was Platz hat"
    assert [n["content"] for n in mitte] == [v["text"] for v in verlauf[-len(mitte):]]
    assert f"fehlen hier die ältesten {40 - len(mitte)} Beiträge" in system["content"]
    assert _token(nachrichten) <= assistent.KONTEXT_TOKEN - assistent.ANTWORT_TOKEN
    kurz = _Modell({"content": "Gut."})
    assistent.frage("Und jetzt?", verlauf[-2:], sprachmodell=kurz, **mehr)
    assert len(kurz.gesehen[0]) == 4 and "ältesten" not in kurz.gesehen[0][0]["content"]


@pytest.mark.parametrize("text, token", [
    ("Dachgaubenverblechung Holzschalungsfassade Erdgeschosswohnung Lärchenlattung Sichtbetonstützmauer ", 36),
    ("XQZJ KVBWX ", 7), ("node_mxy1ozr003ljzxli ", 12)], ids=["fachwoerter", "grossbuchstaben", "kennung"])
def test_die_schaetzung_liegt_auch_bei_dichtem_text_kaum_zu_tief(text, token):
    """``token``: vom Tokenizer von Qwen3 gezählt, je Wiederholung.

    Zu tief geschätzt hiesse abgelehnt. Ab 70 % reicht der Platz, der für die Antwort frei bleibt: Der
    feste Teil (Anweisung und Werkzeugliste) ist eher zu hoch geschätzt."""
    assert assistent._token_geschaetzt(text * 50) >= 0.7 * token * 50


def test_passen_mehrere_lesungen_nicht_faellt_die_aelteste_weg_und_die_zahl_stimmt():
    a, b, c, d = (_graph(i, 24, gezeigt=i == 1, name=f"Graph {i}") for i in (1, 2, 3, 4))
    m = _Modell({"content": "Gelesen."})
    antwort, _ = _frage(*[("graph_lesen", {"graphId": g["graphId"]}, _text(g)) for g in (a, b, c, d)],
                        modell=m, nachricht="Vergleiche die vier.", werkzeuge=WERKZEUGE_LANG)
    texte = [n["content"] for n in m.gesehen[0] if n["role"] == "tool"]
    weg = [t for t in texte if "älteres Ergebnis" in t]
    assert len(texte) == 4 and 0 < len(weg) < 4 and texte[:len(weg)] == weg
    assert _gelesene(json.loads(texte[-1])) == [k["nodeId"] for k in d["knoten"]]
    assert antwort["antwort"] == f"Gelesen. {_satz(24 * (4 - len(weg)), 96)}"
    assert {"role": "user", "content": "Vergleiche die vier."} in m.gesehen[0]


#: So gross, wie der Kern die Werkzeugliste der echten Seite schätzt (rund 4700 Token).
WERKZEUGE_ECHT = WERKZEUGE_LANG + [{**WERKZEUGE[-1], "name": "vis_nodeMehr", "description": "Setzt etwas. " * 90}]
AUFTRAG = [{"von": "mensch", "text": "Setz bitte am zweiten Render-Knoten die Stimmung auf Abend."},
           {"von": "assistent", "text": "Soll ich dafür einen neuen Stimmungs-Knoten setzen?"}]


def _bestaetigt(verlauf, *graphen) -> tuple[dict, list[dict], list[str]]:
    """«Ja, mach das.» nach diesem Verlauf und diesen Lesungen: Antwort, Nachrichten, Ergebnisse."""
    m = _Modell({"content": "Gut."})
    antwort = assistent.frage(
        "Ja, mach das.", verlauf, werkzeuge=WERKZEUGE_ECHT, sprachmodell=m,
        schritte=[{"werkzeug": "graph_lesen", "argumente": {}, "ergebnis": _text(g)} for g in graphen])
    (nachrichten,) = m.gesehen
    gebraucht = _token(WERKZEUGE_ECHT) + sum(assistent._token_geschaetzt(n["content"]) for n in nachrichten)
    assert gebraucht <= assistent.KONTEXT_TOKEN - assistent.ANTWORT_TOKEN
    return antwort, nachrichten, [n["content"] for n in nachrichten if n["role"] == "tool"]


@pytest.mark.parametrize("knoten, lesungen", [(30, 2), (27, 3), (16, 4)])
def test_der_auftrag_bleibt_auch_wenn_das_modell_mehrmals_liest(knoten, lesungen):
    g = _graph(1, knoten)
    antwort, nachrichten, texte = _bestaetigt(AUFTRAG, *[g] * lesungen)
    assert [n["content"] for n in nachrichten[1:3]] == [b["text"] for b in AUFTRAG]
    assert "ältesten" not in nachrichten[0]["content"], "es fehlt kein Beitrag"
    assert "älteres Ergebnis" in texte[0], "die Probe braucht eine Anfrage, die nicht ganz passt"
    assert _gelesene(json.loads(texte[-1])) == [k["nodeId"] for k in g["knoten"]]
    assert antwort["antwort"] == "Gut.", "das letzte Lesen ist vollständig"


def test_aelterer_verlauf_faellt_vor_einem_ergebnis_und_fuellt_den_freien_platz():
    alt = [{"von": ("mensch", "assistent")[i % 2], "text": f"Beitrag {i}. " + "Hofseite und Dach, " * 60 + "Ende."}
           for i in range(24)]
    auftrag = [{**AUFTRAG[0], "text": AUFTRAG[0]["text"] + " Am Hof." * 300}, AUFTRAG[1]]
    _, nachrichten, texte = _bestaetigt(alt + auftrag, *[_graph(1, 8)] * 2)
    verlauf = [n["content"] for n in nachrichten[1:] if n["role"] in ("user", "assistant") and n["content"]][:-1]
    assert verlauf == [b["text"] for b in (alt + auftrag)[-len(verlauf):]] and 2 < len(verlauf) < 26
    assert f"die ältesten {26 - len(verlauf)} Beiträge" in nachrichten[0]["content"]
    assert not [t for t in texte if "älteres Ergebnis" in t]
    frei = assistent.KONTEXT_TOKEN - assistent.ANTWORT_TOKEN - _token(WERKZEUGE_ECHT) - sum(
        assistent._token_geschaetzt(n["content"]) for n in nachrichten)
    assert frei < 2 * assistent._token_geschaetzt(alt[0]["text"]), "der freie Platz ist genutzt"


def test_ungewoehnliche_angaben_eines_schritts_stoeren_das_schaetzen_nicht():
    for angaben in ({"x": float("nan")}, {"name": "\ud800"}):
        assert _frage(("vis_nodeParametrieren", angaben, "Gesetzt."))[0]["antwort"]


def test_eine_karte_bleibt_vor_einem_alten_lesen_stehen():
    karte = "VORSCHLAG A-1 liegt als Karte beim Architekten: Knoten «Render» löschen. " + "x" * 900
    g = _text(_graph(1, 27))
    m = _Modell({"content": "Vorgeschlagen."})
    _frage(("vis_nodeLoeschen", {}, karte), *[g] * 4, modell=m, nachricht="Lösch ihn.",
           werkzeuge=WERKZEUGE_LANG)
    texte = [n["content"] for n in m.gesehen[0] if n["role"] == "tool"]
    assert texte[0].startswith(karte) and "älteres Ergebnis" in texte[1]


# ------------------------------------------------------------------------------------ Satz 3

@pytest.mark.parametrize("werkzeug, text", [
    ("vis_nodeParametrieren", "Gesetzt: " + "x" * 9000),
    ("graph_lesen", "kein JSON " * 900),
    ("graph_lesen", '{"graphen": [{"anders": "' + "x" * 9000 + '"}]}'),
], ids=["anderes-werkzeug", "kein-json", "andere-form"])
def test_auch_ein_anderes_langes_ergebnis_sagt_dem_modell_dass_etwas_fehlt(werkzeug, text):
    antwort, m = _frage((werkzeug, {}, text))
    beim_modell = m.ergebnis()
    assert len(beim_modell) == GRENZE
    anfang, _, ansage = beim_modell.partition(" … [gekürzt: ")
    assert text.startswith(anfang)
    assert ansage == f"{len(anfang)} von {len(text)} Zeichen, der Rest fehlt]"
    assert "Der Graph ist gross" not in antwort["antwort"]


@pytest.mark.parametrize("text", ["x" * GRENZE, "{}", '{"graphen": []}', '{"graphen": [null]}',
                                  '{"graphen": [{"graphId": "g", "knoten": [{"nodeId": 1}]}]}',
                                  "[" * 5000, "Kein Render-Graph im Projekt"],
                         ids=["genau-die-grenze", "leer", "ohne-graph", "null", "kennung-ist-zahl",
                              "tief-verschachtelt", "satz"])
def test_was_kein_graph_ist_und_passt_bleibt_wie_es_ist(text):
    assert _frage(text)[1].ergebnis() == text


# ------------------------------------------------------------------------------------ Satz 4

def test_ollama_aus_und_modell_fehlt_sagen_den_naechsten_schritt_ohne_technikwissen():
    class Ohne:
        modell = assistent.VORGABE_MODELL

        def vorhandene(self):
            return []

    class Aus(Ohne):
        def vorhandene(self):
            raise assistent.NichtErreichbar("aus")
    assert assistent.stand(sprachmodell=Aus())["satz"] == (
        "Der Assistent ist aus, weil das Programm Ollama am Heim-PC nicht läuft. Starte Ollama am "
        "Heim-PC; fehlt es, hol es auf ollama.com. Das Eingabefeld kommt dann von selbst. Bilder "
        "gehen auch ohne Assistent.")
    assert assistent.stand(sprachmodell=Ohne())["satz"] == (
        "Dem Assistenten fehlt noch sein Sprachmodell. Öffne am Heim-PC ein Terminal, gib «ollama "
        "pull qwen3:14b» ein und warte, bis der Download fertig ist (rund 9 GB). Das Eingabefeld "
        "kommt dann von selbst.")
    # Die Grösse gilt der Vorgabe; für ein anderes Modell wird keine behauptet.
    Ohne.modell = "qwen3:30b"
    satz = assistent.stand(sprachmodell=Ohne())["satz"]
    assert "«ollama pull qwen3:30b»" in satz and "GB" not in satz


# ================================================================ an der echten Seite

def _liest_und_zaehlt(nachrichten):
    if not any(n["role"] == "tool" for n in nachrichten):
        return {"content": "", "tool_calls": [{"function": {"name": "graph_lesen", "arguments": {}}}]}
    return {"content": "Das ist dein Graph."}


def test_der_startgraph_und_ein_grosser_graph_an_der_echten_seite(
        browser, server_modul, tmp_path):  # noqa: F811
    with _Ollama(_liest_und_zaehlt) as o, _Knoten(browser, server_modul, tmp_path, o.adresse) as k:
        def frage_und_lies(text, beitraege):
            k.frage(text)
            k.tab.warte_auf("document.querySelectorAll('[data-testid=\"assistent-beitrag\"]')"
                            f".length === {beitraege}")
            return [n["content"] for n in o.fragen[-1]["messages"] if n["role"] == "tool"][-1]

        echt = json.loads(k.graph())
        # Die Graphen dieser Datei haben die Form der Seite.
        nachbau = {n["typ"]: n for n in _graph(1, 4)["knoten"]}
        for n in echt["graphen"][0]["knoten"]:
            if n["typ"] in ("modell", "kamera", "stimmung"):
                assert set(n) == set(nachbau[n["typ"]])
        assert set(echt["graphen"][0]) == set(_graph(1, 4))

        beim_modell = frage_und_lies("Was steht hier?", 2)
        assert len(beim_modell) <= 3000
        assert _gelesene(json.loads(beim_modell)) == _gelesene(echt)
        assert "Der Graph ist gross" not in k.beitraege()[-1][1]

        graph = echt["graphen"][0]["graphId"]
        k.tab.werte(f"""(() => {{ for (let i = 0; i < 50; i += 1) window.visboxKi.rufe({{
            kennung: 'P' + i, werkzeug: 'vis_nodeSetzen',
            argumente: {{graphId: {json.dumps(graph)}, typ: 'render', x: 100 * i, y: 900}}}}, 'coop');
        }})()""")
        alle = len(_gelesene(json.loads(k.graph())))
        assert alle == 60
        gelesen = len(_gelesene(json.loads(frage_und_lies("Und jetzt?", 4))))
        assert 0 < gelesen < alle
        assert k.beitraege()[-1] == ["assistent", f"Das ist dein Graph. {_satz(gelesen, alle)}"]


#: Die Seite leert ihr Feld einen Arbeitsschritt NACHDEM der Beitrag erschien. Unter Last liegt Zeit
#: dazwischen; hier ist sie erzwungen (A1414): Jeder Schritt von React kommt eine halbe Sekunde später.
_TRAEGE = """(() => { const echt = MessagePort.prototype.postMessage;
  MessagePort.prototype.postMessage = function (...a) { setTimeout(() => echt.apply(this, a), 500); };
})()"""


@pytest.mark.parametrize("traege", [False, True], ids=["wie sie ist", "träge Seite"])
def test_scheitert_die_frage_nach_dem_weitertippen_bleiben_beide_texte(
        browser, server_modul, tmp_path, traege):  # noqa: F811
    """Satz 5 am echten Eingabefeld: Es überschreibt nie, was der Architekt inzwischen schrieb."""
    weiter = threading.Event()

    def scheitert(_):
        weiter.wait(20)
        return None                                       # Ollama antwortet ohne Botschaft

    with _Ollama(scheitert) as o, _Knoten(browser, server_modul, tmp_path, o.adresse) as k:
        try:
            if traege:
                k.tab.werte(_TRAEGE)
            k.frage("Wie viele Knoten hat mein Graph?")
            k.tab.warte_auf("document.querySelectorAll('[data-testid=\"assistent-beitrag\"]')"
                            ".length === 1")
            k.tab.warte_auf("document.querySelector('[data-testid=\"kosmo-input\"]').value === ''")
            k.tab.klicke('[data-testid="kosmo-input"]')
            k.tab.rufe("Input.insertText", text="Und die Kamera?")
        finally:
            weiter.set()
        k.tab.warte_auf(_da("assistent-hinweis"))
        assert "«Wie viele Knoten hat mein Graph?»" in k.text("assistent-hinweis")
        assert k.tab.werte("document.querySelector('[data-testid=\"kosmo-input\"]').value") == \
            "Und die Kamera?"
