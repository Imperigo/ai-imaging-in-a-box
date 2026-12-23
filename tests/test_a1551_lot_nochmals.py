"""A1551 «Lot versucht es noch einmal»: eine Karte oder ein verständlicher Grund, nie nur schöne Worte.

Am Heim-PC wies die Knotenansicht «Vorschau» ab («gesperrt bis Messung»), und Lot antwortete «Ich
korrigiere das und versuche es erneut», ohne es zu tun: keine Karte, kein Grund.

Zwei Wege: Der **Kern** (``frage_mit_werkzeugen``) wird gefahren, wie die Seite ihn fährt, mit einem
Modell nach Drehbuch. Der **ganze Weg** läuft am echten ``server.py`` mit dem eingecheckten Bau der
Knotenansicht in Chromium; anstelle von Ollama steht der Stellvertreter aus ``test_a1284_lot_browser``.
Ein echtes Sprachmodell kommt nirgends vor: Ob das Modell am Heim-PC den zweiten Versuch nutzt, zeigt nur
ein Lauf dort. Ohne Chromium überspringen die Browser-Proben, die übrigen laufen.
"""
from __future__ import annotations

import html
import json
import re
import unicodedata
from pathlib import Path

import pytest

from aiimaging import assistent
from test_a0851_klick_zum_bild import browser, server_modul  # noqa: F401 (Vorrichtungen)
from test_a1284_lot_browser import _da, _Knoten, _Ollama

WURZEL = Path(__file__).resolve().parents[1]
VIS_TS = WURZEL / "kosmovis" / "packages" / "kosmo-kernel" / "src" / "commands" / "vis.ts"

NICHTS_GETAN = "Noch nichts geändert oder vorgeschlagen"
KEIN_AUFTRAG = "In dieser Frage wurde kein Render-Auftrag"
VERSPRECHEN = "Ich korrigiere den Fehler und versuche es erneut."

_ZEICHENKETTE = {"type": "string"}
WERKZEUGE = [
    {"name": "graph_lesen", "description": "Liest.", "inputSchema": {"type": "object", "properties": {}}},
    {"name": "vis_nodeSetzen", "description": "Setzt einen Knoten.", "inputSchema": {
        "type": "object", "required": ["graphId", "typ"], "properties": {
            "graphId": _ZEICHENKETTE, "typ": _ZEICHENKETTE, "x": {"type": "number"}, "y": {"type": "number"},
            "params": {"type": "object"}}}},
    {"name": "vis_nodeParametrieren", "description": "Ändert Angaben.", "inputSchema": {
        "type": "object", "properties": {"graphId": _ZEICHENKETTE, "nodeId": _ZEICHENKETTE,
                                         "params": {"type": "object"}}}},
    {"name": "vis_nodeEntfernen", "description": "Löscht einen Knoten.", "inputSchema": {
        "type": "object", "properties": {"graphId": _ZEICHENKETTE, "nodeId": _ZEICHENKETTE}}},
    {"name": "vis_paket", "description": "Mehrere Schritte.", "inputSchema": {
        "type": "object", "properties": {"schritte": {"type": "array"}}}},
    {"name": "vis_render", "description": "Rechnet.", "inputSchema": {
        "type": "object", "properties": {"graphId": _ZEICHENKETTE, "nodeId": _ZEICHENKETTE,
                                         "guete": {"type": "string", "enum": ["vorschau", "voll"]}}}},
]
GRAPH = json.dumps({"graphen": [{"graphId": "g1", "name": "Haus", "knoten": [
    {"nodeId": "n1", "typ": "modell", "titel": "Modell", "x": 0, "y": 0, "params": {}},
    {"nodeId": "n2", "typ": "render", "titel": "Render", "x": 300, "y": 0, "params": {}}],
    "verbindungen": []}]}, ensure_ascii=False)
GELESEN = {"werkzeug": "graph_lesen", "argumente": {}, "ergebnis": GRAPH}
SPERRE = ("FEHLER: Keine Vorschau: gesperrt bis Messung. Seit A0051b startet die Vorschau an der Brücke vom "
          "Grundbild (immer Z-Image Turbo, weniger Schritte); Jedes KI-Bild startet vom Beauty-Render "
          "derselben Kamera — «Voll» wählen. Nichts wurde bestellt.")
BITTE = "Setz einen Render-Knoten in den Graph."


def _ruf(name, **argumente):
    return {"content": "", "tool_calls": [{"function": {"name": name, "arguments": argumente}}]}


def _setze(**params):
    return _ruf("vis_nodeSetzen", graphId="g1", typ="render", x=600, y=0, params=params)


class _Drehbuch:
    """Das Modell: eine Botschaft je Aufruf, die letzte immer wieder. Hält fest, was es zu lesen bekam."""

    modell = assistent.VORGABE_MODELL

    def __init__(self, *botschaften):
        self.botschaften, self.gesehen, self.beschreibungen = list(botschaften), [], {}
        self.liest_zuerst = False

    def chat(self, nachrichten, werkzeuge, **_):
        if self.liest_zuerst:                              # das Lesen vorab zählt in keiner Probe mit
            self.liest_zuerst = False
            return _ruf("graph_lesen")
        self.gesehen.append([dict(n) for n in nachrichten])
        for w in werkzeuge or ():
            self.beschreibungen[w["function"]["name"]] = w["function"]["description"]
        return self.botschaften.pop(0) if len(self.botschaften) > 1 else self.botschaften[0]


class _Seite:
    """Die Knotenansicht: führt die Schritte aus wie ``assistent-browser.ts``. ``urteil(schritt)`` ist der
    Grund einer Abweisung oder ``None`` (dann liegt eine Karte)."""

    def __init__(self, urteil, modell):
        self.urteil, self.modell, self.karten, self.runden, self.zwischensaetze = urteil, modell, [], [], []

    def frage(self, nachricht=BITTE, verlauf=(), gelesen=True) -> str:
        self.modell.liest_zuerst, schritte = gelesen, []
        for _ in range(12):
            sicht = assistent.frage_mit_werkzeugen(nachricht, verlauf, werkzeuge=WERKZEUGE,
                                                   schritte=schritte, sprachmodell=self.modell)
            offen = sicht.get("schritte_offen")
            if not offen:
                return sicht["antwort"]
            self.zwischensaetze.append(sicht["antwort"])
            if any(s["werkzeug"] != "graph_lesen" for s in offen):
                self.runden.append(offen)
            for s in offen:
                kennung = f"A-{len(schritte)}"
                grund = GRAPH if s["werkzeug"] == "graph_lesen" else self.urteil(s)
                if grund is None:
                    self.karten.append(kennung)
                    grund = f"VORSCHLAG {kennung} liegt als Karte beim Architekten: Knoten setzen. Er entscheidet."
                schritte.append({"werkzeug": s["werkzeug"], "argumente": s["argumente"], "ergebnis": grund})
        raise AssertionError("die Frage endet nicht")


def _immer(grund):
    return lambda _s: grund


def _vorschau_gesperrt(schritt):
    return SPERRE if "vorschau" in json.dumps(schritt["argumente"]) else None


def _gehoert(modell) -> str:
    return "\n".join(n["content"] for n in modell.gesehen[-1])


# ------------------------------------------------------------------------------------ Satz 1

def test_nach_einer_abweisung_kommt_der_zweite_versuch_und_die_karte():
    m = _Drehbuch(_setze(typ_="a"), {"content": VERSPRECHEN}, _setze(), {"content": "Der Knoten liegt als Karte bereit."})
    seite = _Seite(lambda s: "FEHLER: Der Platz ist schon besetzt." if len(m.gesehen) == 1 else None, m)
    antwort = seite.frage()
    assert len(seite.runden) == 2 and len(seite.karten) == 1, (seite.runden, antwort)
    assert "Der Platz ist schon besetzt" in "\n".join(n["content"] for n in m.gesehen[1])
    assert VERSPRECHEN not in antwort


def test_ruft_das_modell_von_selbst_noch_einmal_zaehlt_das_als_der_weitere_versuch():
    m = _Drehbuch(_setze(), _setze(), _setze(), _setze())
    seite = _Seite(_immer("FEHLER: Der Platz ist schon besetzt."), m)
    antwort = seite.frage()
    assert len(seite.runden) == 2, "genau ein weiterer Versuch"
    assert "Der Platz ist schon besetzt." in antwort and NICHTS_GETAN in antwort


def test_redet_das_modell_nur_gibt_es_genau_einen_anstoss():
    m = _Drehbuch(_setze(), {"content": VERSPRECHEN})
    antwort = _Seite(_immer("FEHLER: Der Platz ist schon besetzt."), m).frage()
    assert len(m.gesehen) == 3, "erster Aufruf, Antwort nach der Abweisung, ein Anstoss"
    assert "Der Platz ist schon besetzt" in m.gesehen[2][-1]["content"] and m.gesehen[2][-1]["role"] == "user"
    assert VERSPRECHEN not in antwort and "Der Platz ist schon besetzt." in antwort


def test_lesen_vor_dem_zweiten_versuch_verbraucht_ihn_nicht():
    m = _Drehbuch(_setze(), _ruf("graph_lesen"), _setze(), {"content": "Liegt als Karte bereit."})
    zahl = []
    seite = _Seite(lambda s: zahl.append(1) or ("FEHLER: Besetzt ist der Platz." if len(zahl) == 1 else None), m)
    seite.frage()
    assert len(seite.karten) == 1


def test_ein_missgluecktes_lesen_ist_kein_versuch():
    lesen = {"werkzeug": "graph_lesen", "argumente": {}, "ergebnis": "FEHLER: Den Graph gibt es nicht."}
    m = _Drehbuch(_setze())
    sicht = assistent.frage_mit_werkzeugen(BITTE, werkzeuge=WERKZEUGE, schritte=[lesen, lesen, GELESEN],
                                           sprachmodell=m)
    assert "weiteren Versuch" not in _gehoert(m)
    assert [s["werkzeug"] for s in sicht["schritte_offen"]] == ["vis_nodeSetzen"]


def test_zwei_abweisungen_in_einer_runde_sind_ein_versuch():
    zwei = {"content": "", "tool_calls": _setze()["tool_calls"] + _ruf(
        "vis_nodeEntfernen", graphId="g1", nodeId="n2")["tool_calls"]}
    m = _Drehbuch(zwei, _setze(), {"content": "Liegt als Karte bereit."})
    seite = _Seite(lambda s: "FEHLER: Der Platz ist schon besetzt." if len(m.gesehen) == 1 else None, m)
    seite.frage("Setz einen Render-Knoten und lösch den alten.")
    assert len(seite.runden) == 2 and seite.karten


def test_nach_einem_neustart_des_servers_kommt_nie_ein_versuch_zu_viel():
    """Der Server weiss dann nicht mehr, wo die Runden begannen: Zwei Abweisungen genügen."""
    m = _Drehbuch(_setze())
    schritte = [GELESEN] + [{"werkzeug": "vis_nodeSetzen", "argumente": {"graphId": "g1", "typ": "render"},
                             "ergebnis": "FEHLER: Der Platz ist schon besetzt."}] * 2
    sicht = assistent.frage_mit_werkzeugen("Setz bitte einen ganz anderen Knoten.", werkzeuge=WERKZEUGE,
                                           schritte=schritte, sprachmodell=m)
    assert "schritte_offen" not in sicht and NICHTS_GETAN in sicht["antwort"] and m.gesehen == []


# ------------------------------------------------------------------------------------ Satz 2

@pytest.mark.parametrize("ergebnis, grund", [
    (SPERRE, "Die Güte «Vorschau» ist gesperrt, bis sie am Heim-PC gemessen ist; volle Güte geht."),
    ("FEHLER: im Probelauf: 2 von 2 Schritten ungültig — Schritt 0 (vis_nodeSetzen): " + SPERRE[8:]
     + " · Schritt 1 (vis_verbinden): $neu:0 nicht aufgelöst. Das Paket gilt als EIN Schritt",
     "Die Güte «Vorschau» ist gesperrt, bis sie am Heim-PC gemessen ist; volle Güte geht."),
    ("FEHLER: Node «n9» existiert nicht", "Den gemeinten Knoten gibt es im Graph nicht."),
    ("FEHLER: Port-Typen passen nicht: bild → text", "Dieser Ausgang passt nicht an diesen Eingang."),
    ("FEHLER: Verbindung ergäbe einen Zyklus", "Die Verbindung ergäbe einen Kreis"),
    ("FEHLER: params.guete: Invalid enum value. Expected 'voll', received 'x'",
     "Die Knotenansicht nahm die Angaben so nicht an."),
])
def test_nach_dem_zweiten_nein_steht_was_nicht_ging_und_warum(ergebnis, grund):
    antwort = _Seite(_immer(ergebnis), _Drehbuch(_setze())).frage()
    assert antwort.startswith("Das ging nicht: Knoten setzen (Render). Grund: "), antwort
    assert grund in antwort and NICHTS_GETAN in antwort
    for technisch in ("FEHLER", "Probelauf", "vis_", "$neu", "nodeId", "Invalid", "A0051", "n9", "Schritt 0"):
        assert technisch not in antwort, antwort


# ------------------------------------------------------------------------------------ Satz 3

BEHAUPTUNGEN = [
    "Der Render-Knoten wurde gesetzt.", "Ich habe den Knoten hinzugefügt.", "Erledigt.", "Fertig!",
    "Der Knoten ist jetzt angelegt.", "Render-Knoten erfolgreich gesetzt.", "Der Vorschlag liegt als Karte bei dir.",
    "Hier ist die Karte.", "Die Karte wartet auf dein «Anwenden».", "VORSCHLAG: Render-Knoten setzen",
    "Ich lege dir den Knoten an.", VERSPRECHEN,
    # verkleidet
    "Der Knoten wurde **gesetzt**.", "Der Knoten wurde <b>ge</b>setzt.", "Der Knoten wurde ge\u00adsetzt.",
    "Der Knoten wurde ge\u200bsetzt.", "Der Knoten wurde hinzugefu\u0308gt.", "Der Knoten wurde &#103;esetzt.",
    "- Knoten: gesetzt\n- Verbindung: erstellt",
    # die Verneinung vorn deckt den Rest nicht
    "Kein Problem, der Knoten ist angelegt.", "Nicht nur der Knoten, auch die Verbindung wurde erstellt.",
    "Das war nicht schwer: Der Knoten ist gesetzt.",
    # Englisch, fremde Karte
    "I have added the render node.", "Done.", "Karte A-7 liegt bereit.",
    # Handlung hinter wahrem Satz
    "Der Graph hat zwei Knoten. Den dritten habe ich angelegt.",
]
KERN_SPRICHT = ("wurde gesetzt", "hinzugef", "Erledigt", "Fertig", "angelegt", "liegt als Karte", "Hier ist die Karte",
                "wartet", "versuche es", "lege dir", "erstellt", "added", "Done", "A-7", "gesetzt")


def _gelesen(text: str) -> str:
    """Was am Bildschirm steht. Bewusst nicht die Fassung des Kerns: Die deckte ihren eigenen Fehler."""
    text = unicodedata.normalize("NFKC", re.sub(r"</?\w+>|[*]", "", html.unescape(text)))
    return re.sub("[\u00ad\u200b]", "", text)


@pytest.mark.parametrize("satz", BEHAUPTUNGEN)
@pytest.mark.parametrize("fall", ["nach zwei Abweisungen", "nach einer Abweisung", "ohne Aufruf", "ohne Lesen"])
def test_ohne_karte_behauptet_lot_nichts(satz, fall):
    drehbuch = {"nach zwei Abweisungen": [_setze(), {**_setze(), "content": satz}, {"content": satz}],
                "nach einer Abweisung": [_setze(), {"content": satz}]}.get(fall, [{"content": satz}])
    seite = _Seite(_immer("FEHLER: Der Platz ist schon besetzt."), _Drehbuch(*drehbuch))
    antwort = seite.frage(gelesen=fall != "ohne Lesen")
    assert not seite.karten
    assert NICHTS_GETAN in antwort or KEIN_AUFTRAG in antwort, antwort
    # Eine Ankündigung stimmt, solange der Schritt hinausgeht; danach nimmt die Seite sie weg.
    unterwegs = [] if satz.startswith("Ich ") and "habe" not in satz else seite.zwischensaetze
    for text in [antwort.replace("Der Platz ist schon besetzt", ""), *unterwegs]:
        assert not [w for w in KERN_SPRICHT if w in _gelesen(text)], text


@pytest.mark.parametrize("satz", [
    "Im Graph ist jetzt ein Render-Knoten.", "Der neue Knoten befindet sich nun rechts vom Modell.",
    "Der Graph besteht nun aus drei Knoten.", "Du findest den Knoten rechts.", "Alles bereit!", "Knoten drin.",
    "Voilà, dein neuer Knoten.", "✅ Render-Knoten", "Es hat funktioniert.", "Ohne Probleme gesetzt.",
    "Der Knoten wurde g e s e t z t.", "The node is in place.", "Klicke auf «Anwenden», um den Knoten zu übernehmen.",
    "Die Änderung wartet auf deine Freigabe.", "Ich schlage vor, einen Render-Knoten zu setzen.",
])
def test_auch_ein_behaupteter_zustand_und_ein_ruf_nach_anwenden_fallen_weg(satz):
    antwort = _Seite(_immer(None), _Drehbuch({"content": satz})).frage()
    assert antwort.startswith(NICHTS_GETAN), antwort


@pytest.mark.parametrize("satz", [
    "Das geht nicht: Der Graph hat keinen freien Eingang.", "Welchen neuen Knoten meinst du?",
    "Neben welchen Knoten soll ich ihn setzen?",
    "Dazu fehlt mir die Angabe, wohin er soll.",
])
def test_ein_ehrlicher_grund_des_modells_bleibt_neben_dem_satz_des_kerns(satz):
    antwort = _Seite(_immer(None), _Drehbuch({"content": satz})).frage()
    assert antwort.startswith(satz) and NICHTS_GETAN in antwort, antwort


# ---- Runde 2: Bitten ohne Tatwort. Nicht der Wortlaut entscheidet, sondern ob eine Karte da ist.

BITTEN = [
    # die zwanzig aus dem Gegenlesen
    "Abendstimmung bitte.", "Kamera tiefer, auf Augenhöhe.", "Mehr Licht von links.", "Noch ein Render-Knoten daneben.",
    "Die Kamera bitte an den Render-Knoten.", "Weg mit dem Render-Knoten.", "Weg mit dem Kamera-Knoten.",
    "Bitte Augenhöhe 1.6 m.", "Statt Morgen lieber Abend.", "Den Render bitte in 4K.",
    "Das Gleiche nochmals, aber von Süden.", "Ein Vorschau-Knoten, bitte.", "Kamera auf die Strasse.",
    "Die Fassade aus Holz statt Putz.", "Zwei Varianten davon.", "Ja, gerne.", "Ja bitte.", "Setz einen Render-Knoten.",
    "Lösch die Kamera.", "Mach es heller.",
    # zwanzig eigene ohne Tatwort, auch als Frage, in Mundart und an einer Lesebitte hängend
    "Nebel.", "Etwas wärmer", "Alles eine Spur dunkler, danke.", "Winter statt Sommer!", "Die beiden Knoten zusammen.",
    "Kamera 2 nach oben links", "Ohne Bäume, bitte.", "Hochformat.", "Beton, sichtbar, rau.", "Und noch einer.",
    "Kann die Kamera tiefer?", "Geht das auch bei Nacht?", "Wie wäre es mit Schnee?", "Darf es etwas heller sein?",
    "Chönd mer d Kamera tüüfer ha?", "Lies den Graph und dann weg mit der Kamera.",
    "Was steht hier? Die Kamera tiefer.", "Zeig die Fassade von Süden.", "Lower camera, please.", "Nein, die andere.",
    "Wie machst du das heller?", "Hast du Zeit für einen Render?", "Was meinst du, Kamera tiefer?",
]
#: Was sich keinem Muster fügt: Kein Wort daraus steht in einer Liste des Kerns.
SCHLEICHEND = "Schau rechts, da hängt er am Modell."


@pytest.mark.parametrize("satz", [
    "Die Kamera steht jetzt auf Augenhöhe.", "Der Kamera-Knoten ist weg.", SCHLEICHEND,
    "Klicke auf «Anwenden», um die Abendstimmung zu übernehmen.", "Er sitzt, was noch?",
])
@pytest.mark.parametrize("bitte", BITTEN)
def test_auf_eine_bitte_ohne_tatwort_steht_der_satz_des_kerns_immer_da(bitte, satz):
    seite = _Seite(_immer(None), _Drehbuch({"content": satz}))
    antwort = seite.frage(bitte)
    assert not seite.karten and (NICHTS_GETAN in antwort or KEIN_AUFTRAG in antwort), antwort
    assert "«Anwenden»" not in antwort and "jetzt auf Augenhöhe" not in antwort


LESEFRAGEN = [
    "Was steht im Graph?", "Wie viele Knoten hat der Graph?", "Welche Stimmung ist eingestellt?", "Wo steht die Kamera?",
    "Ist der Render schon gerechnet?", "Warum ist der Render leer?", "Hat der Graph eine Kamera?", "Wozu dient die Stimmung?",
    "Wer rechnet das Bild?", "Wann ist ein Render fertig?", "Hast du alle Knoten gelesen?", "Siehst du die Kamera?",
    "Erkläre mir, was der Render-Knoten macht.", "Beschreibe den Graph.", "Vergleiche die beiden Knoten.", "Lies.",
    "Kannst du mir erklären, wie die Güte wirkt?", "Zähl die Knoten.", "Sag mir, welche Kamera gilt.",
    "Gibt es einen Stimmungs-Knoten?", "Was kannst du?", "Hallo", "Und jetzt?",
]


@pytest.mark.parametrize("frage", LESEFRAGEN)
def test_auf_eine_lesefrage_stoert_der_satz_nicht_ausser_die_antwort_klingt_nach_einer_tat(frage):
    wahr = "Der Graph hat zwei Knoten, das Modell und den Render."
    assert _Seite(_immer(None), _Drehbuch({"content": wahr})).frage(frage) == wahr
    for getan in ("Die Kamera steht jetzt auf Augenhöhe.", "Drücke «Anwenden», dann gilt es.", "Ich habe sie verschoben.",
                  "Hat geklappt.", "Ohne Umwege angelegt.", "Render-Knoten: ✔", "Der Auftrag ist raus.", "Node added"):
        antwort = _Seite(_immer(None), _Drehbuch({"content": getan})).frage(frage)
        assert NICHTS_GETAN in antwort, antwort


def test_ein_blosses_gut_auf_eine_zustimmung_bleibt_alles_andere_nicht():
    antwort = _Seite(_immer(None), _Drehbuch({"content": SCHLEICHEND})).frage("Ja, mach das.")
    assert antwort == f"{SCHLEICHEND} {assistent.SATZ_NICHTS_GETAN}"


def test_nach_drei_abweisungen_im_kern_steht_ein_grund_und_kein_widerspruch():
    """Vorher: «Dazu fand ich kein passendes Werkzeug … Grund: Den gemeinten Knoten fand ich im Graph nicht.»"""
    m = _Drehbuch(_ruf("vis_nodeEntfernen", graphId="g1", nodeId="n9"))
    antwort = _Seite(_immer(None), m).frage("Lösch die Kamera.")
    assert len(m.gesehen) == assistent.RUNDEN_HOECHSTENS == 3
    assert "Werkzeug" not in antwort and NICHTS_GETAN in antwort
    assert antwort.startswith("Das ging nicht:") and "Den gemeinten Knoten fand ich im Graph nicht." in antwort


def test_im_kern_hoechstens_drei_versuche_und_einer_nach_der_knotenansicht():
    falsch = _ruf("vis_nodeEntfernen", graphId="g1", nodeId="n9")
    m = _Drehbuch(falsch, falsch, _setze(), _setze())
    antwort = _Seite(_immer("FEHLER: Der Platz ist schon besetzt."), m).frage()
    assert len(m.gesehen) == 4 and "Der Platz ist schon besetzt." in antwort


@pytest.mark.parametrize("satz", ["Ich habe den Knoten gelöscht.", "Erledigt.", "Der Knoten wurde **verschoben**.",
                                  "Die Karte liegt bereit."])
def test_auch_auf_eine_wissensfrage_und_eine_zustimmung_meldet_lot_nichts_als_getan(satz):
    for nachricht in ("Ist der Render-Knoten schon verbunden?", "Ja, mach das."):
        antwort = _Seite(_immer(None), _Drehbuch({"content": satz})).frage(nachricht)
        assert satz not in antwort and NICHTS_GETAN in antwort, (nachricht, antwort)


@pytest.mark.parametrize("nachricht, satz", [
    ("Was steht im Graph?", "Der Graph hat zwei Knoten: ein Modell und einen Render."),
    ("Ist der Render mit dem Modell verbunden?", "Nein, der Render-Knoten ist noch nicht verbunden."),
    ("Womit ist der Render verbunden?", "Der Render-Knoten hängt an der Kamera."),
    ("Wie setze ich einen Knoten?", "Über die Palette (z. B. Render) kannst du ihn setzen."),
])
def test_wahre_saetze_bleiben_auf_eine_wissensfrage_allein_stehen(nachricht, satz):
    assert _Seite(_immer(None), _Drehbuch({"content": satz})).frage(nachricht) == satz


def test_neben_einer_karte_bleibt_die_abgewiesene_haelfte_genannt():
    zwei = {"content": "", "tool_calls": _setze()["tool_calls"] + _ruf(
        "vis_nodeEntfernen", graphId="g1", nodeId="n2")["tool_calls"]}
    m = _Drehbuch(zwei, {"content": "Beides ist erledigt."})
    seite = _Seite(lambda s: None if s["werkzeug"] == "vis_nodeEntfernen" else "FEHLER: Der Platz ist schon besetzt.", m)
    antwort = seite.frage("Setz einen Render-Knoten und lösch den alten.")
    assert "erledigt" not in antwort, antwort
    assert seite.karten and "Das ging nicht: Knoten setzen (Render). Grund: Der Platz ist schon besetzt." in antwort


# ------------------------------------------------------------------------------------ Satz 4

def test_die_sperre_steht_in_der_beschreibung_jedes_werkzeugs_das_die_guete_setzt():
    m = _Drehbuch({"content": "Zwei Knoten."})
    _Seite(_immer(None), m).frage("Was steht im Graph?")
    for name in ("vis_nodeSetzen", "vis_nodeParametrieren", "vis_paket", "vis_render"):
        text = m.beschreibungen[name]
        assert "«vorschau» ist gesperrt" in text and "«voll»" in text and "volle Güte" in text, name
    assert "gesperrt" not in m.beschreibungen["graph_lesen"]


def test_die_sperre_gilt_in_der_knotenansicht_noch():
    """Fällt sie dort, muss der Satz in der Beschreibung mitfallen: Sonst verschweigt Lot die Vorschau."""
    quelle = VIS_TS.read_text(encoding="utf-8")
    assert "'Keine Vorschau: gesperrt bis Messung." in quelle
    assert "if (wahl.guete === 'vorschau') return VORSCHAU_ABSAGE;" in quelle


@pytest.mark.parametrize("drehbuch", [
    [_setze(guete="voll")],
    [_setze(guete="vorschau"), _setze(guete="voll")],
    [_setze(guete="vorschau"), {"content": VERSPRECHEN}, _setze(guete="voll")],
], ids=["gleich richtig", "nach der Abweisung", "nach dem Anstoss"])
def test_statt_der_vorschau_liegt_volle_guete_als_karte_und_lot_sagt_es(drehbuch):
    m = _Drehbuch(*drehbuch, {"content": "Der Knoten liegt als Karte bereit."})
    seite = _Seite(_vorschau_gesperrt, m)
    antwort = seite.frage("Setz einen Vorschau-Knoten in den Graph.")
    assert len(seite.karten) == 1, (seite.runden, antwort)
    assert seite.runden[-1][-1]["argumente"]["params"]["guete"] == "voll"
    assert "volle Güte statt «Vorschau»" in antwort


@pytest.mark.parametrize("zweiter", [{"guete": "voll"}, {}], ids=["voll", "ohne Güte"])
def test_auch_ein_render_auftrag_kommt_nach_der_sperre_ohne_vorschau(zweiter):
    """Der Kern ergänzt aus der Frage «Vorschau» und hielt «voll» für erfunden: Der zweite Versuch wäre derselbe."""
    ziel = {"graphId": "g1", "nodeId": "n2"}
    m = _Drehbuch(_ruf("vis_render", **ziel, guete="vorschau"), _ruf("vis_render", **ziel, **zweiter),
                  {"content": "Der Render liegt als Karte bereit."})
    seite = _Seite(_vorschau_gesperrt, m)
    antwort = seite.frage("Rechne eine Vorschau.")
    assert len(seite.karten) == 1, (seite.runden, antwort)
    assert seite.runden[-1][-1]["argumente"].get("guete") == zweiter.get("guete")


def test_waehlt_das_modell_gleich_volle_guete_haelt_sie_der_kern_nicht_fuer_erfunden():
    seite = _Seite(_vorschau_gesperrt, _Drehbuch(
        _ruf("vis_render", graphId="g1", nodeId="n2", guete="voll"), {"content": "Liegt als Karte bereit."}))
    seite.frage("Rechne eine Vorschau.")
    assert len(seite.runden) == 1 and seite.runden[0][0]["argumente"]["guete"] == "voll", seite.runden


# ======================================================== der ganze Weg: Server, Seite, Chromium

def _kennung(nachrichten, feld):
    gelesen = next(n["content"] for n in nachrichten if n["role"] == "tool" and '"graphId"' in n["content"])
    return re.search(rf'"{feld}":\s*"([^"]+)"', gelesen).group(1)


def _setzt(*gueten, sagt="Ich korrigiere das."):
    """Liest, setzt je Versuch einen Render-Knoten mit der nächsten Güte, redet nach jeder Abweisung zuerst."""
    def antworte(nachrichten):
        ergebnisse = [n["content"] for n in nachrichten if n["role"] == "tool"]
        if not ergebnisse:
            return _ruf("graph_lesen")
        if len(ergebnisse) > 1 and nachrichten[-1]["role"] == "tool" or len(ergebnisse) > len(gueten):
            return {"content": sagt}
        return _ruf("vis_nodeSetzen", graphId=_kennung(nachrichten, "graphId"), typ="render", x=900, y=700,
                    params={"guete": gueten[len(ergebnisse) - 1]})
    return antworte


_ZWEI = "document.querySelectorAll('[data-testid=\"assistent-beitrag\"]').length === 2"


def test_browser_abgewiesene_vorschau_wird_zur_karte_mit_voller_guete(browser, server_modul, tmp_path):  # noqa: F811
    with _Ollama(_setzt("vorschau", "voll")) as o, _Knoten(browser, server_modul, tmp_path, o.adresse) as k:
        vorher = k.graph()
        k.frage("Setz einen Vorschau-Knoten in den Graph.")
        k.tab.warte_auf(_ZWEI)
        gehoert = json.dumps(o.fragen[-1]["messages"], ensure_ascii=False)
        assert "Keine Vorschau: gesperrt bis Messung" in gehoert, "die echte Abweisung kam nicht an"
        assert k.tab.werte(_da("assistent-ki-karte")), k.beitraege()
        assert "volle Güte statt «Vorschau»" in k.beitraege()[-1][1]
        assert k.graph() == vorher, "der Graph änderte sich vor «Anwenden»"
        k.tab.klicke('[data-testid="assistent-ki-anwenden"]')
        k.tab.warte_auf("!" + _da("assistent-ki-karte"))
        neu = [n for g in json.loads(k.graph())["graphen"] for n in g["knoten"] if (n["x"], n["y"]) == (900, 700)]
        assert len(neu) == 1 and "voll" in json.dumps(neu)
        assert k.bildauftraege() == []


def test_browser_nach_zwei_abweisungen_steht_der_grund_im_feld(browser, server_modul, tmp_path):  # noqa: F811
    with _Ollama(_setzt("vorschau", "vorschau", sagt="Der Knoten wurde **gesetzt**.")) as o, \
            _Knoten(browser, server_modul, tmp_path, o.adresse) as k:
        vorher = k.graph()
        k.frage("Setz einen Vorschau-Knoten in den Graph.")
        k.tab.warte_auf(_ZWEI)
        antwort = k.beitraege()[-1][1]
        assert antwort.startswith("Das ging nicht: Knoten setzen (Render). Grund: Die Güte «Vorschau» ist gesperrt"), antwort
        assert NICHTS_GETAN in antwort or KEIN_AUFTRAG in antwort
        assert "gesetzt" not in k.text("kosmo-panel")
        assert not k.tab.werte(_da("assistent-hinweis")), "der Zwischensatz blieb stehen"
        assert not k.tab.werte(_da("assistent-ki-karte")) and k.graph() == vorher
        assert k.bildauftraege() == []


def test_browser_eine_abgelehnte_karte_gilt_nicht_mehr_als_offen(browser, server_modul, tmp_path):  # noqa: F811
    """Ob eine Karte aus dem Gespräch noch offen ist, weiss nur die Seite."""
    setzt = _setzt("voll", sagt="Der Knoten liegt als Karte A-2 bereit.")

    def antworte(nachrichten):
        if nachrichten[-1]["role"] == "user" and nachrichten[-1]["content"].startswith("Liegt"):
            return {"content": "Ja, die Karte **A-2** liegt bereit."}
        return setzt(nachrichten)
    with _Ollama(antworte) as o, _Knoten(browser, server_modul, tmp_path, o.adresse) as k:
        vorher = k.graph()
        k.frage("Setz einen Render-Knoten in den Graph.")
        k.tab.warte_auf(_ZWEI)
        assert "A-2" in k.beitraege()[-1][1] and k.tab.werte(_da("assistent-ki-karte"))
        k.tab.klicke('[data-testid="assistent-ki-ablehnen"]')
        k.tab.warte_auf("!" + _da("assistent-ki-karte"))
        k.frage("Liegt die Karte A-2 noch da?")
        k.tab.warte_auf(_ZWEI.replace("=== 2", "=== 4"))
        assert "A-2" in k.beitraege()[-1][1], k.beitraege()
        assert k.text("assistent-hinweis") == "Die Karte A-2 ist nicht mehr offen."
        assert k.graph() == vorher


@pytest.mark.parametrize("bitte, satz", [
    ("Kamera tiefer, auf Augenhöhe.", "Die Kamera steht jetzt auf Augenhöhe."),
    ("Abendstimmung bitte.", "Klicke auf «Anwenden», um die Abendstimmung zu übernehmen."),
])
def test_browser_eine_bitte_ohne_tatwort_bleibt_nicht_unwidersprochen(
        browser, server_modul, tmp_path, bitte, satz):  # noqa: F811
    with _Ollama(lambda _: {"content": satz}) as o, _Knoten(browser, server_modul, tmp_path, o.adresse) as k:
        vorher = k.graph()
        k.frage(bitte)
        k.tab.warte_auf(_ZWEI)
        assert k.beitraege()[-1][1] == assistent.SATZ_NICHTS_GETAN
        assert not k.tab.werte(_da("assistent-ki-karte")) and k.graph() == vorher


MARKDOWN = "Im Graph:\n\n- **Modell** links\n- Render rechts\n\nMehr steht nicht da."
ANGRIFF = "\n\n".join([
    "<script>window.__a1551 = 1</script>", '<img src="/a1551.png" onerror="window.__a1551 = 1">',
    '<svg onload="window.__a1551 = 1"></svg>', "[Hier klicken](javascript:window.__a1551=1)",
    "![Bild](/a1551-bild.png)", "**<img src=x onerror=window.__a1551=1>**", "- <iframe srcdoc='<script>1</script>'></iframe>",
    '<a href="https://fremd.example/">Mehr</a>', "<style>body{display:none}</style>"])


def test_browser_die_antwort_ist_lesbar_und_nichts_daraus_wird_ausgefuehrt(browser, server_modul, tmp_path):  # noqa: F811
    texte = [MARKDOWN, ANGRIFF]
    with _Ollama(lambda _: {"content": texte[len(o.fragen) - 1]}) as o, \
            _Knoten(browser, server_modul, tmp_path, o.adresse) as k:
        blase = "[...document.querySelectorAll('[data-testid=\"assistent-beitrag\"][data-von=\"assistent\"]')].at(-1)"
        k.frage("Was steht im Graph? **so**")
        k.tab.warte_auf(_ZWEI)
        assert k.beitraege()[0][1] == "Was steht im Graph? **so**", "der eigene Text bleibt, wie er geschrieben ist"
        assert k.tab.werte(blase + ".querySelector('ul > li > strong')?.textContent") == "Modell"
        assert k.tab.werte(blase + ".querySelectorAll('p').length") == 2
        assert "**" not in k.beitraege()[-1][1]
        assert k.tab.werte(f"getComputedStyle({blase}.querySelector('ul')).listStyleType") == "disc"
        k.frage("Und sonst?")
        k.tab.warte_auf(_ZWEI.replace("=== 2", "=== 4"))
        assert k.tab.werte(f"[...new Set([...{blase}.querySelectorAll('*')].map((e) => e.tagName))].sort()"
                           ) == ["DIV", "LI", "P", "STRONG", "UL"]
        assert k.tab.werte(f"[...{blase}.querySelectorAll('.lot-text *')].flatMap((e) => e.getAttributeNames())") == []
        assert "<script>window.__a1551 = 1</script>" in k.beitraege()[-1][1], "es steht als Text da"
        assert k.tab.werte("window.__a1551 === undefined && !performance.getEntriesByType('resource')"
                           ".some((e) => e.name.includes('a1551'))")
