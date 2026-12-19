"""A1210 · Prüfbericht als PDF: die Lizenzprüfung der Bibliothek ist ein Tor, kein Text.

Was hier bewacht wird
---------------------
Der Auftrag verlangt vor der Wahl der PDF-Bibliothek die Lizenzprüfung samt Abhängigkeiten
(Regel 1 in `CLAUDE.md`). Die Prüfung steht in `docs/LIZENZPRUEFUNG_BERICHT_2026-12.md`. Diese
Proben machen aus dem Dokument ein Tor:

* die Tabelle nennt je Paket Fassung, Lizenz und Urteil, und kein Urteil fehlt;
* der Fund, der **reportlab** aus dem Rennen nimmt (GPL-2.0-Schrift im Wheel), steht im Dokument;
* **was in `pyproject.toml` als Zusatzgruppe `bericht` steht, hat in der Tabelle das Urteil
  «zulässig»**; ein Paket mit anderem Urteil steht nirgends in `pyproject.toml`;
* `dependencies` bleibt leer (E8, keine Paket-Updates, kein Eintrag in den Kern).

Warum es so gebaut ist: der erste Bau dieses Auftrags hatte reportlab gewählt, die Probe am PDF
war grün, und erst das Lesen der Dateien im Wheel zeigte `DarkGarden-copying-gpl.txt` und zwei
Arial- und Adobe-Schriften ohne Lizenzdatei. Ein grünes PDF sagt nichts über die Lizenz seiner
Bibliothek; dafür gibt es dieses Tor.

Die Proben am PDF selbst (Urteil, Begründung, Herkunft, Marke, Seitenzahl, keine Messwerte, Satz
ohne Zusatzgruppe) liegen als Vorlage auf dem Zweig `vorlage-reportlab-A1210` und werden mit der
Bibliothek, die der Owner freigibt, in A1210 Runde 2 gebaut.
"""
from __future__ import annotations

import re
import tomllib
from pathlib import Path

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
    assert p["project"]["version"] == "0.3.77"
    assert p["project"]["optional-dependencies"]["mcp"] == ["mcp>=1.27,<2"]
    assert p["project"]["optional-dependencies"]["dev"][:4] == ["pytest", "numpy", "Pillow", "PyYAML"]
