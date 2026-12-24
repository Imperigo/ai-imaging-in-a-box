"""Rechnet ``REGEL.md``: Welcher Weg kommt weiter? Kein Messwert wird hier neu bewertet."""
from __future__ import annotations

import wege

BESTANDEN, DURCHGEFALLEN, OFFEN = "bestanden", "durchgefallen", "offen"

AUSGANG_GEGENPROBE = "nur Gegenprobe"
AUSGANG_AUS = "scheidet aus"
AUSGANG_OFFEN = "noch offen"
AUSGANG_OWNER = "wartet auf das Urteil des Owners"

QUELLE_KI = "KI-Urteil"
QUELLE_SUCHE_NAME = "Bauteilsuche"


#: So heisst ein Bild, in dem ein klar sichtbares Bauteil nicht zu beurteilen ist. Es ist nie bestanden.
ANSEHEN = "offen, bitte ansehen: "

#: Derselbe Satz wie ``bauteilsuche.VORBEHALT``; er gilt auch für Messungen, die ihn noch nicht mitbringen.
VORBEHALT = "Fassaden im Eigenschatten sind nicht geprüft, dort bitte selbst ansehen."

#: Alle drei Listen gehören zu einem KI-Urteil über Bauteile; eine leere Liste heisst «nichts».
KI_FELDER = {"fehlt": "fehlt", "veraendert": "verändert", "erfunden": "erfunden"}


def ki_liste(ki: dict, feld: str) -> list | None:
    """Die Liste eines KI-Urteils, ``None`` wenn dort keine steht."""
    wert = ki.get(feld)
    return wert if isinstance(wert, list) else None


def bauteile_der_zelle(zelle: dict) -> dict:
    """``{stand, quelle, gruende, nicht_messbar}`` eines Bildes: zuerst die Suche, sonst ein KI-Urteil."""
    b = (((zelle.get("messung") or {}).get("geometrie") or {}).get("bauteile")) or {}
    ki = zelle.get("ki_urteil")
    if b.get("gemessen"):
        funde = [f"{x.get('kennung')} {x['befund'].replace('ae', 'ä')}" for x in b["bauteile"]
                 if x["befund"] in ("fehlt", "veraendert")]
        funde += [f"erfunden: {x.get('art') or 'Bauteil'} {x.get('ort') or ''}".strip() for x in b["erfunden"]]
        unmessbar = [str(x.get("kennung")) for x in b["bauteile"] if x["befund"] == "nicht_messbar"]
        if not funde and not any(x["befund"] == "gefunden" for x in b["bauteile"]):
            return {"stand": OFFEN, "quelle": b["quelle"], "gruende": ["kein Bauteil gefunden oder messbar"],
                    "nicht_messbar": unmessbar}
        if not funde and b.get("ungeklaert"):              # A1805: im Grundrender klar, im KI-Bild nicht
            return {"stand": OFFEN, "quelle": b["quelle"], "nicht_messbar": unmessbar,
                    "gruende": [ANSEHEN + ", ".join(map(str, b["ungeklaert"]))]}
        quelle = b["quelle"]
    elif isinstance(ki, dict) and ki:
        funde = [f"{n} {wort}" for feld, wort in KI_FELDER.items() for n in ki_liste(ki, feld) or ()]
        ohne = [wort for feld, wort in KI_FELDER.items() if ki_liste(ki, feld) is None]
        if ohne and not funde:
            return {"stand": OFFEN, "quelle": QUELLE_KI, "nicht_messbar": [],
                    "gruende": [f"KI-Urteil ohne Liste dazu, was {', '.join(ohne)} ist"]}
        unmessbar, quelle = [], QUELLE_KI
    else:
        return {"stand": OFFEN, "quelle": None, "gruende": ["Bauteile nicht geprüft"], "nicht_messbar": []}
    return {"stand": DURCHGEFALLEN if funde else BESTANDEN, "quelle": quelle, "gruende": funde,
            "nicht_messbar": unmessbar}


def schwellen_der_zelle(zelle: dict) -> dict:
    """Die drei Produktschwellen an einem Bild. Fehlendes Glas ist kein Mangel, eine fehlende Messung schon."""
    g = (zelle.get("messung") or {}).get("geometrie")
    if not g:
        return {"stand": OFFEN, "gruende": ["nicht gemessen"]}
    aus, offen = [], []
    tiefe = g["tiefe"]
    if tiefe.get("bestanden") is None:
        offen.append(f"Geometrie nicht beurteilbar: {tiefe.get('begruendung') or 'kein Grund gemeldet'}")
    elif tiefe["bestanden"] is not True:
        aus.append(f"Geometriewert {_zahl(tiefe.get('score'))} unter {_zahl(tiefe.get('schwelle'))}")
    kanten = g.get("kanten")
    if not kanten or kanten.get("kanten_iou") is None:
        offen.append("Kantendeckung nicht gemessen")
    elif kanten["kanten_iou"] < kanten["schwelle"]:
        aus.append(f"Kantendeckung {_zahl(kanten['kanten_iou'])} unter {_zahl(kanten['schwelle'])}")
    fenster = g.get("fenster")
    if fenster is not None:
        if fenster.get("gehalten") is None:
            offen.append("Fenster nicht gemessen")
        elif not fenster["gehalten"]:
            aus.append(f"Fenster gehalten {_zahl(fenster.get('anteil'))}, verlangt {_zahl(fenster.get('schwelle'))}")
    return {"stand": DURCHGEFALLEN if aus else OFFEN if offen else BESTANDEN, "gruende": aus + offen}


def _zahl(wert) -> str:
    return "ohne Wert" if not isinstance(wert, (int, float)) or isinstance(wert, bool) else f"{wert:.3f}"


def urteile(zellen: list[dict], weg_namen=tuple(wege.WEGE)) -> dict:
    """Je Weg Stufe 1 und 2 über alle seine Bilder, mit Gründen."""
    aus = {}
    for weg in weg_namen:
        seine = [z for z in zellen if z["weg"] == weg]
        stufen = {}
        for name, pruefe in (("bauteile", bauteile_der_zelle), ("schwellen", schwellen_der_zelle)):
            staende, gruende, quellen, unmessbar = [], [], set(), []
            for z in seine:
                ort = f"{z['haus']}, Seed {z['seed']}"
                if z["status"] != "ok":
                    befund = {"stand": OFFEN, "gruende": [z.get("grund") or z["status"]]}
                else:
                    befund = pruefe(z)
                staende.append(befund["stand"])
                quellen.add(befund.get("quelle"))
                unmessbar += [f"{ort}: {n}" for n in befund.get("nicht_messbar") or ()]
                if befund["stand"] != BESTANDEN:
                    gruende.append(f"{ort}: " + "; ".join(befund["gruende"]))
            stand = (DURCHGEFALLEN if DURCHGEFALLEN in staende else
                     OFFEN if OFFEN in staende or not staende else BESTANDEN)
            stufen[name] = {"stand": stand, "gruende": gruende, "nicht_messbar": unmessbar,
                            "quellen": sorted(q for q in quellen if q)}
        staende = [s["stand"] for s in stufen.values()]
        ausgang = (AUSGANG_GEGENPROBE if weg in wege.GEGENPROBE else
                   AUSGANG_AUS if DURCHGEFALLEN in staende else
                   AUSGANG_OFFEN if OFFEN in staende else AUSGANG_OWNER)
        aus[weg] = {"ausgang": ausgang, "stufen": stufen, "bilder": len(seine),
                    "gerechnet": sum(z["status"] == "ok" for z in seine)}
    return aus
