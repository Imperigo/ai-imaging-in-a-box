#!/usr/bin/env python3
"""Verrät eine IFC-Datei noch, wo das Haus steht? Nur lesend, eine einzelne Datei, läuft ohne die Visbox (A1566).

    python3 ort_pruefen.py DATEI.ifc

Gelesen wird der fertige Text, nicht das Modell: So entgeht der Prüfung keine Klasse, die ein Leser nicht kennt.
Verdächtig ist:

* ein Punkt oder eine Punktliste mehr als 10 km vom Ursprung (Formen, Platzierungen, Rahmen, Gitter), in jeder Einheit,
* ein Lagebezug: Landeskoordinaten in ``IfcMapConversion``, Längen- und Breitengrad, Parzelle oder Adresse am Grundstück,
* ein Paar aus Ost- und Nordwert oder Längen- und Breitengrad in Eigenschaften oder Texten.

Höhen, lange Achsen, Kennungen, Mengen und Zeitstempel sind für sich nicht verdächtig.

Ausgang 0 gut, 3 nicht weitergeben, 1 nicht prüfbar (auch dann nicht weitergeben). Die Ausgabe nennt Klassen und
Anzahlen, nie eine Zahl aus der Datei, einen Namen oder einen Pfad.
"""
from __future__ import annotations

import re
import sys

GRENZE_M = 10_000.0
#: So nah (km) an einer Landeskoordinate des Originals verrät eine Zahl denselben Ort.
UMKREIS_KM = 5

_ZAHL = r"[-+]?\d+(?:\.\d*)?(?:[Ee][-+]?\d+)?"
_KOPF = re.compile(r"\s*#(\d+)\s*=\s*([A-Za-z0-9_]+)\s*\(")
#: Eine Zahl ab 10 000 oder eine mit Exponent. Alles andere braucht bei Punkten keinen zweiten Blick.
_GROSS = re.compile(r"\d{5}|\d\.?[Ee]\+?\d")
_ZAHLEN = re.compile(rf"(?<![#\w.$]){_ZAHL}(?![\w$])")
_TEXT = re.compile(r"'((?:[^']|'')*)'")
_WERT = re.compile(rf"IFC([A-Z]+)\(\s*({_ZAHL})\s*\)", re.I)
_WINKEL = re.compile(r"IFCCOMPOUNDPLANEANGLEMEASURE\s*\(\s*\(([^)]*)\)", re.I)
_SATZ = re.compile(r"(?:[^';]|'(?:[^']|'')*')*;")
_VERWEIS = re.compile(r"#(\d+)")

PUNKTE = {"IFCCARTESIANPOINT", "IFCCARTESIANPOINTLIST2D", "IFCCARTESIANPOINTLIST3D"}
LAGEBEZUG = {"IFCMAPCONVERSION", "IFCMAPCONVERSIONSCALED", "IFCRIGIDOPERATION"}
SAETZE = {"IFCPROPERTYSET", "IFCELEMENTQUANTITY", "IFCCOMPLEXPROPERTY", "IFCPHYSICALCOMPLEXQUANTITY"}
WERTE = {"IFCPROPERTYSINGLEVALUE", "IFCPROPERTYLISTVALUE", "IFCPROPERTYBOUNDEDVALUE", "IFCPROPERTYENUMERATEDVALUE",
         "IFCPROPERTYTABLEVALUE", "IFCQUANTITYLENGTH", "IFCQUANTITYNUMBER"}
#: Zahlen dieser Arten können eine Koordinate sein. Fläche, Volumen, Gewicht, Zeit und Festigkeit nicht.
ZAHLARTEN = {"REAL", "INTEGER", "NUMERICMEASURE", "COUNTMEASURE", "LENGTHMEASURE", "POSITIVELENGTHMEASURE",
             "NONNEGATIVELENGTHMEASURE", "PLANEANGLEMEASURE"}
#: Solche Zeilen tragen grosse Zahlen, die nie eine Lage sind.
UNVERDAECHTIG = {"IFCOWNERHISTORY", "IFCQUANTITYAREA", "IFCQUANTITYVOLUME", "IFCQUANTITYWEIGHT", "IFCQUANTITYCOUNT",
                 "IFCQUANTITYTIME", "IFCMEASUREWITHUNIT", "IFCCOLOURRGB", "IFCINDEXEDPOLYGONALFACE", "IFCPIXELTEXTURE",
                 "IFCBLOBTEXTURE", "IFCTRIANGULATEDFACESET", "IFCTRIANGULATEDIRREGULARNETWORK", "IFCPROPERTYENUMERATION"}
#: Landesnetze als (Ost von, bis, Nord von, bis) in Metern.
LV95 = (2_480_000, 2_840_000, 1_070_000, 1_300_000)
LV03 = (480_000, 840_000, 70_000, 300_000)
UTM = (160_000, 840_000, 4_000_000, 7_500_000)
GAUSS_KRUEGER = (2_500_000, 5_900_000, 5_200_000, 6_150_000)
GRAD = (45.5, 55.2, 5.8, 17.3)                        # Breite, Länge: Alpen bis Nordsee
_LV95_TEXT = (re.compile(r"(?<!\d)2['’ .]{0,2}[4-8]\d\d['’ .]{0,2}\d{3}(?!\d)"), re.compile(r"(?<!\d)1['’ .]{0,2}[0-3]\d\d['’ .]{0,2}\d{3}(?!\d)"))
_GRAD_TEXT = re.compile(r"(?<![\d.])(\d{1,2}\.\d{4,})(?!\d)")

NAMEN = {n.upper(): n for n in (
    "IfcCartesianPoint", "IfcCartesianPointList2D", "IfcCartesianPointList3D", "IfcMapConversion", "IfcMapConversionScaled",
    "IfcRigidOperation", "IfcSite", "IfcPostalAddress", "IfcPropertySingleValue", "IfcPropertyListValue", "IfcPropertyBoundedValue",
    "IfcPropertyEnumeratedValue", "IfcPropertyTableValue", "IfcQuantityLength", "IfcQuantityNumber", "IfcTrimmedCurve", "IfcVector",
    "IfcDirection", "IfcBuilding", "IfcBuildingStorey", "IfcLabel")}


def _saetze(text: str):
    """Jede Zeile der Daten als (Nummer, KLASSE, Inhalt), auch wenn sie über mehrere Textzeilen geht."""
    if "/*" in text:
        text = re.sub(r"'(?:[^']|'')*'|/\*.*?\*/", lambda m: m[0] if m[0][0] == "'" else " ", text, flags=re.S)
    offen = ""
    for zeile in text.splitlines():
        if offen:
            zeile = offen + zeile
        ende = zeile.rstrip()
        if not ende.endswith(";") or ende.count("'") % 2:
            offen = zeile + ("" if ende.count("'") % 2 else " ") if ende else ""
            continue
        offen = ""
        for satz in ([ende] if ende.count(";") == 1 else _SATZ.findall(ende)):
            kopf = _KOPF.match(satz)
            if kopf:
                yield int(kopf[1]), kopf[2].upper(), satz[kopf.end():]


def _teile(inhalt: str) -> list[str]:
    """Die Angaben einer Zeile, an den Kommas der obersten Ebene getrennt."""
    teile, tiefe, von, im_text = [], 0, 0, False
    for i, z in enumerate(inhalt):
        if z == "'":
            im_text = not im_text
        elif im_text:
            continue
        elif z == "(":
            tiefe += 1
        elif z == ")":
            tiefe -= 1
            if tiefe < 0:
                return [*teile, inhalt[von:i].strip()]
        elif z == "," and not tiefe:
            teile.append(inhalt[von:i].strip())
            von = i + 1
    return [*teile, inhalt[von:].strip()]


def _zahl(text: str) -> float | None:
    try:
        return float(text)
    except ValueError:
        return None


def _stellen(zahl: float) -> int:
    """Nachkommastellen in der kürzesten Schreibweise: Manche Programme schreiben 46.95 als 46.950000000000003."""
    return len(repr(zahl).partition(".")[2])


def laengeneinheit(text: str) -> float:
    """Wie viele Meter die Längeneinheit des Projekts misst. Ohne Angabe gilt der Meter."""
    vorsatz = {".MILLI.": 1e-3, ".CENTI.": 1e-2, ".DECI.": 1e-1, ".KILO.": 1e3, ".MICRO.": 1e-6, ".HECTO.": 1e2, ".DECA.": 1e1}
    si, umgerechnet, masse, zuweisung = {}, {}, {}, []
    for nr, klasse, inhalt in _saetze("\n".join(z for z in text.splitlines() if "UNIT" in z.upper())):
        if klasse == "IFCSIUNIT" and ".LENGTHUNIT." in inhalt.upper():
            si[nr] = vorsatz.get(_teile(inhalt)[2].upper(), 1.0)
        elif klasse == "IFCCONVERSIONBASEDUNIT" and ".LENGTHUNIT." in inhalt.upper():
            umgerechnet[nr] = int(_teile(inhalt)[3].lstrip("#") or 0)
        elif klasse == "IFCMEASUREWITHUNIT":
            wert, einheit = _teile(inhalt)[:2]
            zahl = re.search(_ZAHL, wert)
            masse[nr] = float(zahl[0]) if zahl else 1.0, int(einheit.lstrip("#") or 0)
        elif klasse == "IFCUNITASSIGNMENT":
            zuweisung += [int(n) for n in _VERWEIS.findall(inhalt)]
    for nr in [*zuweisung, *si]:
        if nr in si:
            return si[nr]
        if nr in umgerechnet:
            zahl, einheit = masse.get(umgerechnet[nr], (1.0, 0))
            return zahl * si.get(einheit, 1.0)
    return 1.0


def ort_des_originals(text: str, skala: float | None = None) -> dict:
    """Welche Zahlen den Ort dieser Datei nennen: ``km`` (Landeskoordinaten auf den Kilometer) und ``grad``."""
    skala = laengeneinheit(text) if skala is None else skala
    km: set[int] = set()
    grad: list[float] = []
    for _nr, klasse, inhalt in _saetze(text):
        if klasse in PUNKTE and _GROSS.search(inhalt):
            km |= {round(abs(float(z)) * skala / 1000) for z in _ZAHLEN.findall(inhalt) if abs(float(z)) * skala > GRENZE_M}
        elif klasse in LAGEBEZUG:
            for z in filter(None, map(_zahl, _teile(inhalt)[2:4])):
                km |= {round(abs(z) * k / 1000) for k in (1.0, skala) if abs(z) * k > GRENZE_M}
        elif klasse == "IFCSITE":
            for teil in _teile(inhalt)[9:11]:
                werte = [float(z) for z in _ZAHLEN.findall(teil)]
                if any(werte):
                    grad.append(sum(w / t for w, t in zip(werte, (1, 60, 3600, 3.6e9), strict=False)))
    # Dasselbe im alten und im neuen Netz der Schweiz.
    km |= {k - 2000 for k in km if 2480 <= k <= 2840} | {k - 1000 for k in km if 1070 <= k <= 1300}
    km |= {k + 2000 for k in km if 480 <= k <= 840} | {k + 1000 for k in km if 70 <= k <= 300}
    nah = range(-UMKREIS_KM, UMKREIS_KM + 1)
    return {"km": {k + d for k in km for d in nah if k + d >= GRENZE_M / 1000}, "grad": grad}


def im_landesnetz(ost: float, nord: float) -> bool:
    """Liegt dieser Punkt (Meter) dort, wo ein Landesnetz Häuser hat? Sonst ist er nur weit weg."""
    return any(n[0] <= ost <= n[1] and n[2] <= nord <= n[3] for n in (LV95, LV03, UTM, GAUSS_KRUEGER))


def _paare(werte: list, skala: float) -> set[int]:
    """Welche der Werte ``(Nummer, Art, Zahl)`` eines Bauteils zusammen einen Ort nennen, manche schon allein."""
    treffer: set[int] = set()

    def suche(ost, nord):
        if ost and nord:
            treffer.update(ost, nord)

    for nr, art, zahl in werte:                       # so gross ist kein Bauteil: Hier genügt eine Zahl allein
        einheiten = {skala} if art.endswith("LENGTHMEASURE") else {1.0, skala}
        if art != "INTEGER" and any(von <= abs(zahl) * k <= bis for k in einheiten for von, bis in (LV95[:2], LV95[2:], UTM[2:])):
            treffer.add(nr)
    for k in {1.0, skala, 1e-3, 1e-2, 1e3}:
        for netz in (LV95, LV03, UTM):
            passend = []
            for nr, art, zahl in werte:
                if art.endswith("LENGTHMEASURE") and k > skala and netz is not LV95:
                    continue                          # 683 m in Millimeter sind eine Länge, kein Ostwert
                if k not in (1.0, skala) and netz is not LV95 and abs(zahl - round(zahl)) <= 1e-6:
                    continue
                if k == 1e3 and _stellen(zahl) < 3:
                    continue
                passend.append((nr, abs(zahl) * k))
            suche({n for n, z in passend if netz[0] <= z <= netz[1]}, {n for n, z in passend if netz[2] <= z <= netz[3]})
    genau = [(nr, z) for nr, art, z in werte if art in ("REAL", "NUMERICMEASURE", "PLANEANGLEMEASURE") and _stellen(z) >= 3]
    suche({n for n, z in genau if GRAD[0] <= z <= GRAD[1]}, {n for n, z in genau if GRAD[2] <= z <= GRAD[3]})
    return treffer


def _text_nennt_ort(texte: list[str]) -> bool:
    zusammen = " ".join(texte)
    if all(muster.search(zusammen) for muster in _LV95_TEXT):
        return True
    grade = [float(z) for z in _GRAD_TEXT.findall(zusammen)]
    return any(GRAD[0] <= g <= GRAD[1] for g in grade) and any(GRAD[2] <= g <= GRAD[3] for g in grade)


def verdaechtig(text: str, skala: float | None = None, ort: dict | None = None) -> dict[int, tuple[str, int]]:
    """Jede Zeile, die den Ort verrät: ``{Nummer: (KLASSE, Anzahl Zahlen)}``.

    ``ort`` (aus :func:`ort_des_originals`) schärft die Prüfung: Dann genügt eine einzelne Zahl nahe am bekannten Ort.
    """
    skala = laengeneinheit(text) if skala is None else skala
    km, grad = (ort or {}).get("km") or set(), (ort or {}).get("grad") or []
    funde: dict[int, tuple[str, int]] = {}
    werte: dict[int, list] = {}
    klassen: dict[int, str] = {}
    saetze: dict[int, list[int]] = {}
    am_bauteil: dict[str, list[int]] = {}
    texte: dict[int, list[str]] = {}
    for nr, klasse, inhalt in _saetze(text):
        if klasse in PUNKTE:
            if _GROSS.search(inhalt):
                n = sum(abs(float(z)) * skala > GRENZE_M for z in _ZAHLEN.findall(inhalt))
                if n:
                    funde[nr] = klasse, n
        elif klasse in LAGEBEZUG:
            n = sum(bool(_zahl(z)) for z in _teile(inhalt)[2:4])
            if n:
                funde[nr] = klasse, n
        elif klasse == "IFCSITE":
            teile = _teile(inhalt)
            n = sum(any(float(z) for z in _ZAHLEN.findall(t)) for t in teile[9:11])
            n += len(teile) > 12 and teile[12] not in ("$", "''", "*")
            if n:
                funde[nr] = klasse, n
        elif klasse == "IFCPOSTALADDRESS":
            n = sum(bool(t.strip()) for t in _TEXT.findall(inhalt))
            if n:
                funde[nr] = klasse, n
        elif klasse in SAETZE:
            saetze[nr] = [int(n) for n in _VERWEIS.findall(_teile(inhalt)[-1])]
        elif klasse == "IFCRELDEFINESBYPROPERTIES":
            for bauteil in _VERWEIS.findall(_teile(inhalt)[4]):
                am_bauteil.setdefault(bauteil, []).extend(int(n) for n in _VERWEIS.findall(_teile(inhalt)[5]))
        elif klasse in WERTE:
            klassen[nr] = klasse
            ohne = _TEXT.sub("''", inhalt)
            if klasse.startswith("IFCQUANTITY"):
                gelesen = [("LENGTHMEASURE", z) for z in _ZAHLEN.findall(ohne)]
            else:
                gelesen = [(a.upper(), z) for a, z in _WERT.findall(ohne) if a.upper() in ZAHLARTEN]
                n = sum(any(float(z) for z in _ZAHLEN.findall(w)) for w in _WINKEL.findall(ohne))
                if n:
                    funde[nr] = klasse, n
            werte[nr] = [(nr, a, float(z)) for a, z in gelesen]
            if "'" in inhalt:
                texte[nr] = _TEXT.findall(inhalt)
            n = sum(any(round(abs(z) * k / 1000) in km for k in (1.0, skala)) or
                    (a in ("REAL", "NUMERICMEASURE", "PLANEANGLEMEASURE") and _stellen(z) >= 3
                     and any(abs(z - g) < 0.02 for g in grad))
                    for _n, a, z in werte[nr])
            if n:
                funde[nr] = klasse, n
        else:
            if "'" in inhalt:
                gefunden = _TEXT.findall(inhalt)
                if any(len(t) > 5 for t in gefunden) and _text_nennt_ort(gefunden):
                    funde[nr] = klasse, 1
            if klasse == "IFCTRIMMEDCURVE" or (km and klasse not in UNVERDAECHTIG and _GROSS.search(inhalt)):
                n = 0
                for z in _ZAHLEN.findall(_TEXT.sub("''", inhalt)):
                    z = abs(float(z)) * skala
                    n += z > GRENZE_M and (klasse == "IFCTRIMMEDCURVE" or round(z / 1000) in km)
                if n:
                    funde[nr] = klasse, n
    # Einzeln unverdächtig, als Paar ein Ort: im selben Satz oder verteilt auf Sätze desselben Bauteils.
    # Eine Eigenschaft ohne Satz steht für sich.
    im_satz = {n for s in saetze.values() for n in s}
    verteilt = {tuple(sorted(set(s))) for s in am_bauteil.values() if len(set(s)) > 1}
    for satz in [*saetze.values(), *([n for s in gruppe for n in saetze.get(s, ())] for gruppe in verteilt),
                 *([n] for n in klassen if n not in im_satz)]:
        eigene = [n for n in satz if n in klassen]
        for n in _paare([w for n in eigene for w in werte[n]], skala):
            funde.setdefault(n, (klassen[n], 1))
        mit_text = [n for n in eigene if n in texte]
        if mit_text and _text_nennt_ort([t for n in mit_text for t in texte[n]]):
            for n in mit_text:
                if any(any(m.search(t) for m in (*_LV95_TEXT, _GRAD_TEXT)) for t in texte[n]):
                    funde.setdefault(n, (klassen[n], 1))
    return funde


def zusammenzaehlen(funde: dict[int, tuple[str, int]]) -> dict[str, int]:
    """``{Klasse: Anzahl Zahlen}``, in der üblichen Schreibweise der Klassen."""
    zahl: dict[str, int] = {}
    for klasse, n in funde.values():
        name = NAMEN.get(klasse, klasse)
        zahl[name] = zahl.get(name, 0) + n
    return dict(sorted(zahl.items()))


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if len(argv) != 1:
        print("Aufruf: ort_pruefen.py DATEI.ifc", file=sys.stderr)
        return 1
    try:
        with open(argv[0], encoding="latin-1") as f:
            text = f.read()
    except OSError:
        print("nicht prüfbar: Die Datei lässt sich nicht lesen.")
        return 1
    if "DATA;" not in text or "END-ISO-10303-21" not in text[-400:]:
        print("nicht prüfbar: Das ist keine vollständige IFC-Datei.")
        return 1
    funde = zusammenzaehlen(verdaechtig(text))
    for klasse, n in funde.items():
        print(f"VERRÄT DEN ORT: {klasse} ×{n}")
    print("NICHT WEITERGEBEN" if funde else "gut")
    return 3 if funde else 0


if __name__ == "__main__":
    raise SystemExit(main())
