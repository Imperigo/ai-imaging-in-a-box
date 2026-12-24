"""A1210 · Prüfbericht als PDF: der Bericht selbst und das Lizenztor seiner Herstellung.

Was hier bewacht wird
---------------------
**Der Bericht (Sätze 3 und 4 des Auftrags).** Aus einer Probemappe mit drei Bildern (zwei
bestanden, eins durchgefallen) entsteht ein PDF. Gelesen wird es mit einem eigenen, kleinen
Textauszug **nach der PDF-Syntax** (Seitenbaum, Inhaltsströme, ``Tj``/``TJ``), nicht mit dem
Schreiber selbst: je Bild Urteil, Begründung, Herkunft (Modell, Fassung, Seed) und Marke;
Seitenzahl gleich der vorgegebenen; keine Seite mit Messwerten (Wortliste unten). Satz 4 («ohne
die Zusatzgruppe sagt der Bericht, wie man sie installiert») hat seinen Gegenstand verloren:
der Bericht braucht keine Bibliothek. Die Probe dafür ist der Bericht in einem frischen
Interpreter, der nur ``src`` und die Standardbibliothek sieht.

**Das Lizenztor (aus Runde 1).** Die Prüfung steht in `docs/LIZENZPRUEFUNG_BERICHT_2026-12.md`:

* die Tabelle nennt je Paket Fassung, Lizenz und Urteil, und kein Urteil fehlt;
* der Fund, der **reportlab** aus dem Rennen nimmt (GPL-2.0-Schrift im Wheel), steht im Dokument;
* **was in `pyproject.toml` als Zusatzgruppe `bericht` steht, hat in der Tabelle das Urteil
  «zulässig»**; ein Paket mit anderem Urteil steht nirgends in `pyproject.toml`;
* `dependencies` bleibt leer (E8, keine Paket-Updates, kein Eintrag in den Kern).

Warum es so gebaut ist: der erste Bau dieses Auftrags hatte reportlab gewählt, die Probe am PDF
war grün, und erst das Lesen der Dateien im Wheel zeigte `DarkGarden-copying-gpl.txt` und zwei
Arial- und Adobe-Schriften ohne Lizenzdatei. Ein grünes PDF sagt nichts über die Lizenz seiner
Bibliothek; dafür gibt es dieses Tor. Runde 2 hat die Kandidaten pdfme, fpdf2 und «HTML mit
Druckvorlage» geprüft und den Weg ohne Bibliothek gewählt (Dokument, Abschnitt 7).
"""
from __future__ import annotations

import json
import re
import subprocess
import sys
import tomllib
import zlib
from pathlib import Path

import pytest

WURZEL = Path(__file__).resolve().parents[1]
DOKU = WURZEL / "docs" / "LIZENZPRUEFUNG_BERICHT_2026-12.md"

#: Die Urteile, die das Dokument kennen darf. Alles andere ist ein Tippfehler oder ein
#: unentschiedener Fall, und der gehört nicht in eine Tabelle, auf die sich ein Tor stützt.
URTEILE = ("zulässig", "nicht zulässig", "nicht weiter geprüft")


def _pyproject() -> dict:
    return tomllib.loads((WURZEL / "pyproject.toml").read_text(encoding="utf-8"))


def _tabelle() -> dict[str, list[str]]:
    """Paket (klein) → Zellen. Nur Zeilen, deren erste Zelle ein Paketname ist."""
    paket: dict[str, list[str]] = {}
    for zeile in DOKU.read_text(encoding="utf-8").splitlines():
        if not zeile.startswith("| "):
            continue
        zellen = [z.strip() for z in zeile.strip().strip("|").split("|")]
        if len(zellen) >= 5 and re.fullmatch(r"[A-Za-z0-9_.\-]+", zellen[0]) \
                and zellen[0].lower() != "paket":
            paket[zellen[0].lower()] = zellen
    return paket


def _paketname(anforderung: str) -> str:
    return re.split(r"[<>=!~\[; ]", anforderung.strip(), maxsplit=1)[0].lower()


def test_tabelle_nennt_je_paket_fassung_lizenz_und_ein_bekanntes_urteil():
    paket = _tabelle()
    assert {"reportlab", "pdfme", "pillow", "charset-normalizer", "pypdf"} <= set(paket), paket.keys()
    for name, zellen in paket.items():
        assert re.search(r"\d+\.\d+", zellen[1]), f"{name}: keine Fassung ({zellen[1]!r})"
        assert zellen[2], f"{name}: keine Lizenz"
        assert zellen[3].startswith(URTEILE), f"{name}: Urteil {zellen[3]!r} ist keines der {URTEILE}"
        assert zellen[4], f"{name}: kein Beleg"


def test_der_fund_der_reportlab_ausschliesst_steht_im_dokument_und_ist_nicht_zulaessig():
    text = DOKU.read_text(encoding="utf-8")
    paket = _tabelle()
    assert paket["reportlab"][3].startswith("nicht zulässig"), paket["reportlab"]
    for beleg in ("DarkGarden", "GPL-2.0", "Arial", "Regel 1", "owner_frage"):
        assert beleg in text, f"{beleg!r} fehlt im Dokument, der Fund wäre nicht belegt"
    # Der Fund gilt dem Wheel, nicht dem Code: das Dokument sagt beides getrennt.
    assert "BSD-3-Clause" in paket["reportlab"][2]


def test_was_als_gruppe_bericht_in_pyproject_steht_ist_in_der_tabelle_zulaessig():
    p = _pyproject()
    paket = _tabelle()
    gruppe = p["project"]["optional-dependencies"].get("bericht", [])
    for anforderung in gruppe:
        name = _paketname(anforderung)
        assert name in paket, f"{name} steht in der Gruppe `bericht`, aber nicht in der Lizenzprüfung"
        assert paket[name][3].startswith("zulässig"), (
            f"{name} steht in der Gruppe `bericht`, die Lizenzprüfung sagt aber {paket[name][3]!r}. "
            f"Eine nicht zulässige Bibliothek gehört nicht in pyproject.toml (Regel 1).")


def test_kein_nicht_zulaessiges_paket_steht_irgendwo_in_pyproject():
    p = _pyproject()
    text = (WURZEL / "pyproject.toml").read_text(encoding="utf-8")
    # Zeilen, die nur Kommentar sind, dürfen den Namen nennen (die Begründung steht dort).
    code = "\n".join(z for z in text.splitlines() if not z.lstrip().startswith("#"))
    for name, zellen in _tabelle().items():
        if zellen[3].startswith("nicht zulässig"):
            assert not re.search(rf"(?<![\w-]){re.escape(name)}(?![\w-])", code, re.I), (
                f"{name} ist laut Lizenzprüfung nicht zulässig und steht in pyproject.toml")
    assert p["project"]["dependencies"] == []


def test_pyproject_aendert_nichts_an_fassung_und_bestehenden_gruppen():
    p = _pyproject()
    assert p["project"]["version"] == "0.4.0"
    assert p["project"]["optional-dependencies"]["mcp"] == ["mcp>=1.27,<2"]
    assert p["project"]["optional-dependencies"]["dev"][:4] == ["pytest", "numpy", "Pillow", "PyYAML"]


# ---------------------------------------------------------------------------------------------
# Der Bericht selbst (A1210 Runde 2)
# ---------------------------------------------------------------------------------------------

#: Wörter, die auf einer Messwert-Seite stünden (Owner-Antworten 10 und 30: keine Messwert-Seite).
#: Klein geschrieben, verglichen mit dem kleingeschriebenen Seitentext.
MESSWORTE = ("score", "schwelle", "messwert", "messung", "abweichung", "iou", "gesamtwert",
             "dauer", "sekunden", "vram")

#: Zahlen, die in der Probemappe als Messwerte stehen und im Bericht nie auftauchen dürfen.
MESSZAHLEN = ("0.8731", "0.65", "0.4127", "0.9123", "33.2")


def _png(ziel: Path, farbe=(200, 40, 40), breite=48, hoehe=32) -> str:
    from aiimaging import bildschreiben
    bildschreiben.schreibe_farb_png(ziel, [farbe] * (breite * hoehe), breite, hoehe)
    return ziel.name


def _lizenz(offen: bool) -> dict:
    return {"darf": True, "forschung": False, "lizenz_offen": offen,
            "begruendung": "Probe: Lizenzauskunft wie aus backbone.pruefe_lizenz."}


def _eintrag(bild, urteil, grund, backbone, seed, *, offen=False, score=0.8731, schwelle=0.65):
    return {"bild": bild, "schicht": "geometrielayer", "erzeugt": "2026-12-19T10:00:00Z",
            "zuletzt_vermerkt": "2026-12-19T10:00:00Z", "titel": None,
            "geometrie_bestanden": urteil, "geometrie_gemessen": urteil is not None,
            "score": score, "schwelle": schwelle, "entwurf": False, "variantengruppe": None,
            "basis": None,
            "herkunft": {"knoten": "k1", "grund": grund, "urteil_von": "qa", "backbone": backbone,
                         "prompt": "Wohnhaus am Hang, Abendlicht", "seed": seed,
                         "modell_stand": "unveraendert",
                         "messung": {"score": score, "schwelle": schwelle, "iou": 0.9123,
                                     "dauer_s": 33.2},
                         "lizenz": _lizenz(offen), "maengel": []}}


@pytest.fixture()
def mappe(tmp_path) -> tuple[dict, Path]:
    """Drei Bilder: zwei bestanden, eins durchgefallen; das dritte trägt die Marke «Lizenz offen».

    Das erste Bild entstand gegen Modellfassung 1, die beiden anderen gegen Fassung 2.
    """
    wurzel = tmp_path / "Mappe Ä"
    (wurzel / "bilder").mkdir(parents=True)
    a = "bilder/" + _png(wurzel / "bilder" / "ansicht_sued.png", (200, 40, 40))
    b = "bilder/" + _png(wurzel / "bilder" / "ansicht_west.png", (40, 160, 60))
    c = "bilder/" + _png(wurzel / "bilder" / "hof.png", (40, 60, 200))
    projekt = {
        "schema": "visbox.projekt/v1", "name": "Wohnhaus Grünegg",
        "modell": {"pfad": "modell.glb", "fassung": 2},
        "modell_fassungen": [{"fassung": 1, "pfad": "modell_alt.glb", "bilder_bis_dahin": 1,
                              "skizzen_bis_dahin": 0}],
        "bilder": [
            _eintrag(a, True, "Kanten und Öffnungen liegen auf dem Modell.", "z-image-turbo", 41),
            _eintrag(b, True, "Dachrand und Traufe stimmen mit der Vorgabe überein.",
                     "sdxl-controlnet", 42),
            _eintrag(c, False, "Das Fensterband im Obergeschoss fehlt im Bild.", "qwen-image-edit",
                     43, offen=True, score=0.4127),
        ],
    }
    return projekt, wurzel


def _objekte(pdf: bytes) -> dict[int, bytes]:
    """Objektnummer → Rohtext des Objekts, gefunden über die Querverweistabelle."""
    start = int(re.search(rb"startxref\s+(\d+)\s+%%EOF\s*$", pdf).group(1))
    assert pdf[start:start + 4] == b"xref", "startxref zeigt nicht auf die Querverweistabelle"
    kopf = re.match(rb"xref\s+0\s+(\d+)\s+", pdf[start:])
    anzahl = int(kopf.group(1))
    zeilen = pdf[start + kopf.end():start + kopf.end() + 20 * anzahl]
    objekte = {}
    for nr in range(1, anzahl):
        zeile = zeilen[20 * nr:20 * nr + 20]
        versatz = int(zeile[:10])
        assert zeile[17:18] == b"n", zeile
        assert pdf[versatz:].startswith(f"{nr} 0 obj".encode()), f"Querverweis {nr} zeigt daneben"
        ende = pdf.index(b"endobj", versatz)
        objekte[nr] = pdf[versatz:ende]
    return objekte


def _strom(objekt: bytes) -> bytes:
    # Nach der angegebenen Länge, nicht bis zum Zeilenende: Gepackte Daten dürfen selbst mit einem enden.
    kopf, _, rest = objekt.partition(b"stream\n")
    roh = rest[:int(re.search(rb"/Length (\d+)", kopf)[1])]
    return zlib.decompress(roh) if b"/FlateDecode" in kopf else roh


def _zeichenkette(roh: bytes) -> str:
    aus, i = bytearray(), 0
    while i < len(roh):
        z = roh[i:i + 1]
        if z == b"\\":
            n = roh[i + 1:i + 2]
            if n in b"01234567" and n:
                ziffern = re.match(rb"[0-7]{1,3}", roh[i + 1:]).group(0)
                aus.append(int(ziffern, 8))
                i += 1 + len(ziffern)
                continue
            aus += {b"n": b"\n", b"r": b"\r", b"t": b"\t"}.get(n, n)
            i += 2
            continue
        aus += z
        i += 1
    return aus.decode("cp1252")


def textauszug(pdf: bytes) -> list[str]:
    """Der Text je Seite, in der Reihenfolge des Seitenbaums. Eine Zeile je ``Tj``/``TJ``."""
    objekte = _objekte(pdf)
    katalog = next(o for o in objekte.values() if b"/Type /Catalog" in o)
    seitenbaum = objekte[int(re.search(rb"/Pages (\d+) 0 R", katalog).group(1))]
    kinder = [int(n) for n in re.findall(rb"(\d+) 0 R", re.search(rb"/Kids \[([^\]]*)\]",
                                                                 seitenbaum).group(1))]
    assert int(re.search(rb"/Count (\d+)", seitenbaum).group(1)) == len(kinder)
    seiten = []
    for nr in kinder:
        seite = objekte[nr]
        assert b"/Type /Page" in seite
        inhalt = _strom(objekte[int(re.search(rb"/Contents (\d+) 0 R", seite).group(1))])
        zeilen = []
        for treffer in re.finditer(rb"\((?:\\.|[^\\)])*\)\s*Tj|\[(?:[^\]]*)\]\s*TJ", inhalt):
            teile = re.findall(rb"\(((?:\\.|[^\\)])*)\)", treffer.group(0))
            zeilen.append("".join(_zeichenkette(t) for t in teile))
        seiten.append("\n".join(zeilen))
    return seiten


def test_bericht_nennt_je_bild_urteil_begruendung_herkunft_und_marke(mappe):
    from aiimaging import bericht_pdf
    projekt, wurzel = mappe
    seiten = textauszug(bericht_pdf.baue(projekt, wurzel))
    bildseiten = seiten[bericht_pdf.SEITEN_VOR_DEN_BILDERN:]
    assert len(bildseiten) == 3
    erwartet = [
        ("bilder/ansicht_sued.png", "Urteil: Grobprüfung bestanden", "Kanten und Öffnungen liegen auf dem Modell.",
         "Modell: z-image-turbo", "Fassung: Modellfassung 1", "Seed: 41", "Marke: keine"),
        ("bilder/ansicht_west.png", "Urteil: Grobprüfung bestanden", "Dachrand und Traufe stimmen mit der Vorgabe überein.",
         "Modell: sdxl-controlnet", "Fassung: Modellfassung 2", "Seed: 42", "Marke: keine"),
        ("bilder/hof.png", "Urteil: durchgefallen", "Das Fensterband im Obergeschoss fehlt im Bild.",
         "Modell: qwen-image-edit", "Fassung: Modellfassung 2", "Seed: 43", "Marke: Lizenz offen"),
    ]
    for text, soll in zip(bildseiten, erwartet):
        einzeilig = " ".join(text.split())
        for teil in soll:
            assert teil in einzeilig, f"{teil!r} fehlt auf der Seite:\n{text}"
        assert "Begründung:" in text and "Herkunft" in text
    # Das Urteil «bestanden» steht nicht auf der Seite des durchgefallenen Bildes.
    assert "Urteil: Grobprüfung bestanden" not in bildseiten[2]
    # Jede Bildseite trägt das Bild selbst.
    pdf = bericht_pdf.baue(projekt, wurzel)
    assert pdf.count(b"/Subtype /Image") == 3


def test_seitenzahl_ist_die_vorgegebene(mappe):
    from aiimaging import bericht_pdf
    projekt, wurzel = mappe
    seiten = textauszug(bericht_pdf.baue(projekt, wurzel))
    assert bericht_pdf.seitenzahl(projekt) == bericht_pdf.SEITEN_VOR_DEN_BILDERN + 3 == 4
    assert len(seiten) == 4
    # Die erste Seite fasst zusammen: Projekt, Zahl der Bilder, wie viele bestanden.
    deckblatt = " ".join(seiten[0].split())
    for teil in ("Prüfbericht", "Wohnhaus Grünegg", "3 Bilder", "2 bestanden", "1 durchgefallen"):
        assert teil in deckblatt, (teil, deckblatt)


def test_keine_seite_traegt_messwerte(mappe):
    from aiimaging import bericht_pdf
    projekt, wurzel = mappe
    for nummer, text in enumerate(textauszug(bericht_pdf.baue(projekt, wurzel)), 1):
        klein = text.lower()
        for wort in MESSWORTE:
            assert wort not in klein, f"Seite {nummer} nennt {wort!r}:\n{text}"
        for zahl in MESSZAHLEN:
            assert zahl not in text, f"Seite {nummer} nennt den Messwert {zahl}:\n{text}"


def test_bericht_braucht_keine_bibliothek_und_keine_zusatzgruppe(mappe, tmp_path):
    """Satz 4, dem Weg angepasst: ein frischer Interpreter mit ``-I`` sieht nur ``src`` und die
    Standardbibliothek; ein Import von Pillow, numpy oder einer PDF-Bibliothek schlüge fehl."""
    projekt, wurzel = mappe
    (wurzel / "projekt.json").write_text(json.dumps(projekt, ensure_ascii=False), encoding="utf-8")
    sperre = tmp_path / "sperre"
    sperre.mkdir()
    for name in ("PIL", "numpy", "reportlab", "pdfme", "fpdf", "pypdf"):
        (sperre / f"{name}.py").write_text(f"raise ImportError('{name} gesperrt')\n", encoding="utf-8")
    skript = (
        "import sys; sys.path[:0] = [sys.argv[1], sys.argv[2]]\n"
        "from aiimaging import bericht_pdf\n"
        "ziel = bericht_pdf.erzeuge(sys.argv[3])\n"
        "mods = sorted(m for m in sys.modules if m.split('.')[0] in "
        "('PIL', 'numpy', 'reportlab', 'pdfme', 'fpdf', 'pypdf'))\n"
        "print(ziel.name, mods)\n")
    lauf = subprocess.run([sys.executable, "-I", "-c", skript, str(sperre), str(WURZEL / "src"),
                           str(wurzel)], capture_output=True, text=True, timeout=120)
    assert lauf.returncode == 0, lauf.stderr
    assert lauf.stdout.strip() == "pruefbericht.pdf []", lauf.stdout
    assert len(textauszug((wurzel / "pruefbericht.pdf").read_bytes())) == 4


def test_erzeuge_schreibt_neben_die_mappe_und_ohne_plattenpfad(mappe):
    from aiimaging import bericht_pdf
    projekt, wurzel = mappe
    (wurzel / "projekt.json").write_text(json.dumps(projekt, ensure_ascii=False), encoding="utf-8")
    ziel = bericht_pdf.erzeuge(wurzel)
    assert ziel == wurzel / "pruefbericht.pdf"
    roh = ziel.read_bytes()
    assert roh.startswith(b"%PDF-1.4") and roh.rstrip().endswith(b"%%EOF")
    text = "\n".join(textauszug(roh))
    assert str(wurzel) not in text and str(wurzel.parent) not in text
    assert str(wurzel).encode() not in roh
    # Zweimal erzeugt ist byte-gleich: kein Zeitstempel, keine Zufallskennung.
    assert bericht_pdf.erzeuge(wurzel).read_bytes() == roh


# ---------------------------------------------------------------------------------------------
# Gegenprobe (A0970-Kategorien), am Bericht selbst
# ---------------------------------------------------------------------------------------------

def _rgba16_png(ziel: Path, breite=8, hoehe=6) -> None:
    """Ein 16-Bit-RGBA-PNG aus der Standardbibliothek (Farbtyp 6, halbdurchsichtig)."""
    import struct

    zeile = b"\x00" + (b"\x12\x34\xab\xcd\x56\x78\x80\x00") * breite
    def block(art, daten):
        return struct.pack(">I", len(daten)) + art + daten + struct.pack(
            ">I", zlib.crc32(art + daten) & 0xFFFFFFFF)
    ziel.write_bytes(b"\x89PNG\r\n\x1a\n" + block(b"IHDR", struct.pack(
        ">IIBBBBB", breite, hoehe, 16, 6, 0, 0, 0)) + block(b"IDAT", zlib.compress(
        zeile * hoehe)) + block(b"IEND", b""))


def test_kaputte_fehlende_und_fremde_bilder_ergeben_einen_satz_ohne_plattenpfad(mappe, tmp_path):
    from aiimaging import bericht_pdf
    projekt, wurzel = mappe
    (wurzel / "bilder" / "kaputt.png").write_bytes(b"\x89PNG\r\n\x1a\nkein Bild")
    draussen = tmp_path / "draussen.png"
    _png(draussen)
    fremd = [("bilder/kaputt.png", "kein lesbares PNG"), ("bilder/weg.png", "fehlt in der Mappe"),
             ("../draussen.png", "nicht in der Mappe"), (str(draussen), "nicht in der Mappe"),
             (None, "nennt keine Bilddatei")]
    for name, _ in fremd:
        projekt["bilder"].append(_eintrag(name, None, "", "z-image-turbo", 7, score=None,
                                          schwelle=None))
    pdf = bericht_pdf.baue(projekt, wurzel)
    seiten = textauszug(pdf)
    assert len(seiten) == bericht_pdf.seitenzahl(projekt) == 1 + 3 + len(fremd)
    for text, (_, satz) in zip(seiten[4:], fremd):
        assert "Bild nicht lesbar:" in text and satz in " ".join(text.split()), text
        assert "Urteil: nicht gemessen" in text
    assert str(tmp_path).encode() not in pdf and b"draussen" not in pdf.replace(b"../draussen", b"")


def test_zahl_statt_urteil_und_entwurf_werden_nicht_zu_bestanden(mappe):
    from aiimaging import bericht_pdf
    projekt, wurzel = mappe
    projekt["bilder"][0]["geometrie_bestanden"] = 1
    projekt["bilder"][1]["entwurf"] = True
    projekt["bilder"][1]["geometrie_bestanden"] = None
    seiten = textauszug(bericht_pdf.baue(projekt, wurzel))
    assert "Urteil: unklar" in seiten[1] and "bestanden" not in seiten[1].split("Begründung")[0]
    assert "Urteil: Entwurf, nicht geprüft" in seiten[2]
    assert "0 bestanden, 1 durchgefallen, 2 ohne Urteil" in " ".join(seiten[0].split())


def test_zeichen_ausserhalb_von_winansi_und_steuerzeichen_brechen_nichts(mappe):
    from aiimaging import bericht_pdf
    projekt, wurzel = mappe
    projekt["name"] = "Haus\u4e2d\x00\x1b «Ost» – Öl"
    projekt["bilder"][0]["herkunft"]["grund"] = "Kante\u200b ok; Fenster (EG) \\ OG) fehlt nicht"
    projekt["bilder"][0]["herkunft"]["backbone"] = "z-image-turbo\u0131"   # dotloses i
    seiten = textauszug(bericht_pdf.baue(projekt, wurzel))
    assert "Projekt: Haus? «Ost» – Öl" in seiten[0]
    assert "Kante? ok" in seiten[1]
    assert "Fenster (EG) \\ OG) fehlt nicht" in seiten[1]
    assert "Modell: z-image-turbo?" in seiten[1]


def test_16_bit_rgba_bild_wird_mit_maske_eingebettet(mappe):
    from aiimaging import bericht_pdf
    projekt, wurzel = mappe
    _rgba16_png(wurzel / "bilder" / "alpha.png")
    projekt["bilder"][0]["bild"] = "bilder/alpha.png"
    pdf = bericht_pdf.baue(projekt, wurzel)
    assert pdf.count(b"/Subtype /Image") == 4 and pdf.count(b"/SMask") == 1
    objekte = _objekte(pdf)
    bild = next(o for o in objekte.values() if b"/SMask" in o)
    farbe = _strom(bild)
    assert farbe[:3] == b"\x12\xab\x56" and len(farbe) == 8 * 6 * 3


def test_zweihundert_bilder_in_kurzer_zeit_und_mit_einer_seite_je_bild(tmp_path):
    import time

    from aiimaging import bericht_pdf
    (tmp_path / "b").mkdir()
    name = "b/" + _png(tmp_path / "b" / "x.png", breite=320, hoehe=200)
    projekt = {"schema": "visbox.projekt/v1", "name": "Last", "modell": {"fassung": 1},
               "bilder": [_eintrag(name, i % 2 == 0, "Probe", "z-image-turbo", i)
                          for i in range(200)]}
    anfang = time.monotonic()
    seiten = textauszug(bericht_pdf.baue(projekt, tmp_path))
    assert time.monotonic() - anfang < 60
    assert len(seiten) == 201 and "200 Bilder. Grobprüfung: 100 bestanden, 100 durchgefallen" in seiten[0]


def test_abbruch_beim_schreiben_laesst_den_alten_bericht_stehen(mappe, monkeypatch):
    from aiimaging import bericht_pdf
    projekt, wurzel = mappe
    (wurzel / "projekt.json").write_text(json.dumps(projekt, ensure_ascii=False), encoding="utf-8")
    (wurzel / "pruefbericht.pdf").write_bytes(b"alter Bericht")

    def bricht(*_a, **_k):
        raise KeyboardInterrupt
    monkeypatch.setattr(bericht_pdf.os, "replace", bricht)
    with pytest.raises(KeyboardInterrupt):
        bericht_pdf.erzeuge(wurzel)
    assert (wurzel / "pruefbericht.pdf").read_bytes() == b"alter Bericht"
    assert sorted(p.name for p in wurzel.iterdir()) == ["bilder", "projekt.json",
                                                         "pruefbericht.pdf"]


def test_ziel_in_einem_fehlenden_ordner_gibt_einen_satz(mappe, tmp_path):
    from aiimaging import bericht_pdf
    projekt, wurzel = mappe
    (wurzel / "projekt.json").write_text(json.dumps(projekt, ensure_ascii=False), encoding="utf-8")
    with pytest.raises(bericht_pdf.BerichtError, match="lässt sich nicht"):
        bericht_pdf.erzeuge(wurzel, tmp_path / "gibt-es-nicht" / "b.pdf")
    assert bericht_pdf.main([str(wurzel), str(tmp_path / "gibt-es-nicht" / "b.pdf")]) == 1
    assert bericht_pdf.main([str(wurzel)]) == 0 and (wurzel / "pruefbericht.pdf").is_file()
