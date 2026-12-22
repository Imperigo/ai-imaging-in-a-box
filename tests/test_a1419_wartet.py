"""A1419: Die Probe der festen Flächen misst erst, wenn das Fenster des Assistenten steht.

Unter Last war ``test_ueber_leinwand.py`` ab und zu rot: Das Fenster stand schon, die Legende war aber
noch nicht ausgewichen. Kam das Fenster selbst zu spät, war die Probe grün und hatte es ausgelassen.
Hier läuft die echte Probe am eingecheckten Bau; ein Skript im Kopf der Seite macht nur das eine langsam.
"""
from __future__ import annotations

import shutil

import pytest

from test_ueber_leinwand import _chromium_fehlt, _probe

pytestmark = pytest.mark.skipif(_chromium_fehlt(), reason="Chromium fehlt")

FENSTER = "Karte des Assistenten"

#: Die Höhe des Fensters kommt spät bei der Legende an (wie auf einem ausgelasteten Rechner).
HOEHE_SPAET = """const R = window.ResizeObserver;
window.ResizeObserver = class extends R { constructor(f) { super((...a) => setTimeout(() => f(...a), 1500)); } };"""
#: Runde 2: Die Höhe kommt erst an, wenn der Browser dreissig Bilder gezeichnet hat. Seine Uhr läuft beim Warten im
#: Zeitraffer; eine Frist nach ihr war nach drei Bildern vorbei, und unter Last kam die Höhe später.
BILDER_SPAET = """const R = window.ResizeObserver;
const nach = (n, f) => n ? requestAnimationFrame(() => nach(n - 1, f)) : f();
window.ResizeObserver = class extends R { constructor(f) { super((...a) => nach(30, () => f(...a))); } };"""
#: Die Höhe kommt nie an: Die Legende bliebe für immer unter dem Fenster.
HOEHE_NIE = "window.ResizeObserver = class { observe() {} unobserve() {} disconnect() {} };"
_VORSCHLAG = """let ki;
Object.defineProperty(window, 'visboxKi', { configurable: true, get: () => ki, set: (v) => {
  const echt = v.rufe.bind(v);
  ki = Object.assign(Object.create(v), { rufe: (r, ...a) => r.kennung === 'UL-2' ? (%s, Promise.resolve({})) : echt(r, ...a) });
} });"""
#: Das Fenster erscheint erst nach fünf Sekunden, oder gar nicht.
FENSTER_SPAET = _VORSCHLAG % "setTimeout(() => echt(r, ...a), 5000)"
FENSTER_NIE = _VORSCHLAG % "0"


def _pruefe(tmp_path, skript: str) -> dict:
    probe = _probe()
    bau = tmp_path / "bau"
    shutil.copytree(probe.BAU, bau)
    seite = (bau / "index.html").read_text(encoding="utf-8")
    assert seite.count("<head>") == 1
    (bau / "index.html").write_text(seite.replace("<head>", f"<head><script>{skript}</script>"), encoding="utf-8")
    return probe.pruefe(bau)


@pytest.mark.parametrize("skript", [HOEHE_SPAET, BILDER_SPAET, FENSTER_SPAET],
                         ids=["Höhe spät", "Höhe nach 30 Bildern", "Fenster spät"])
def test_ein_spaetes_fenster_wird_abgewartet_und_mitgemessen(tmp_path, skript):
    ergebnis = _pruefe(tmp_path, skript)
    assert ergebnis["fehler"] == []
    assert FENSTER in ergebnis["flaechen"], "das Fenster wurde still ausgelassen"
    assert ergebnis["geprueft"] >= 5 * (len(ergebnis["flaechen"]) + 1)


@pytest.mark.parametrize("skript, satz", [
    (FENSTER_NIE, "Das Fenster des Assistenten erschien nicht"),
    (HOEHE_NIE, "die Seite meldet seine Hoehe nicht"),
], ids=["Fenster nie", "Höhe nie"])
def test_bleibt_das_fenster_aus_ist_die_probe_rot_und_sagt_es(tmp_path, skript, satz):
    ergebnis = _pruefe(tmp_path, skript)
    assert len(ergebnis["fehler"]) == 1 and satz in ergebnis["fehler"][0], ergebnis["fehler"]
    assert "gemessen wurde nichts" in ergebnis["fehler"][0]
    assert ergebnis["geprueft"] == 0


def test_eine_legende_die_nicht_ausweicht_bleibt_ein_fund(tmp_path):
    """Das Warten verdeckt nichts: Meldet die Seite die Höhe und die Legende weicht nicht, ist es rot."""
    skript = """addEventListener('DOMContentLoaded', () => { const s = document.createElement('style');
s.textContent = '[data-testid="vis-island-legende"] { bottom: 12px !important; }'; document.head.append(s); });"""
    fehler = _pruefe(tmp_path, skript)["fehler"]
    assert any("Porttyp-Legende" in f and "claude-anschluss" in f for f in fehler), fehler
