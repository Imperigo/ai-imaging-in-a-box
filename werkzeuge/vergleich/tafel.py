"""Die Tafel: eine HTML-Datei ohne Verweise nach aussen, am Handy lesbar.

Je Haus eine Zeile je Seed, eine Spalte je Weg. Geometrie und Bildqualität stehen getrennt, eine
Gesamtnote gibt es nicht. KI-Urteile heissen so, das Feld des Owners ist leer.
"""
from __future__ import annotations

import base64
import html
import io
from pathlib import Path

import regel
import wege

KANTE_MAX = 1024


def _h(wert) -> str:
    return html.escape(str(wert), quote=True)


def bild_uri(pfad) -> str:
    """Das Bild als ``data:``; mit Pillow als WebP, sonst die PNG-Datei selbst."""
    try:
        from PIL import Image
    except ImportError:
        return "data:image/png;base64," + base64.b64encode(Path(pfad).read_bytes()).decode()
    with Image.open(pfad) as quelle:
        bild = quelle.convert("RGB")
    bild.thumbnail((KANTE_MAX, KANTE_MAX))
    puffer = io.BytesIO()
    bild.save(puffer, "WEBP", quality=86, method=4)
    return "data:image/webp;base64," + base64.b64encode(puffer.getvalue()).decode()


def _zahl(wert, stellen=2) -> str:
    return "ohne Wert" if not isinstance(wert, (int, float)) or isinstance(wert, bool) else f"{wert:.{stellen}f}"


#: Ohne diesen Satz läse sich ein verputztes Dach als Fehler des Wegs.
SATZ_PROMPT = ("Das Produkt stellt dem Prompt den ersten Baustoff voran, für alle Wege gleich («made entirely of …»). Ein Dach "
               "aus dem Stoff der Wand kann darum vom Prompt kommen und nicht vom Weg. Bäume stehen nur im Prompt, nicht im Modell.")


def _zeile(name, wert, stand=None) -> str:
    klasse = {True: "gut", False: "schlecht", None: "offen"}[stand] if stand != "zahl" else "zahl"
    wort = {"gut": "hält", "schlecht": "hält nicht", "offen": "nicht gemessen", "zahl": ""}[klasse]
    return (f'<div class="wert {klasse}"><dt>{_h(name)}</dt><dd>{_h(wert)}'
            + (f' <b>{wort}</b>' if wort else "") + "</dd></div>")


def _geometrie(z: dict) -> str:
    m = z["messung"]
    if not m or m["status"] != "ok":
        return f'<p class="grund">Nicht gemessen: {_h((m or {}).get("grund") or "noch offen")}</p>'
    g = m["geometrie"]
    t, k, f = g["tiefe"], g.get("kanten") or {}, g.get("fenster")
    zeilen = [_zeile("Form (Tiefe)", f"{_zahl(t.get('score'))} von mindestens {_zahl(t.get('schwelle'))}",
                     t.get("bestanden"))]
    iou = k.get("kanten_iou")
    zeilen.append(_zeile("Kanten am Haus", f"{_zahl(iou)} von mindestens {_zahl(k.get('schwelle'))}" if k else "",
                         None if iou is None else iou >= k["schwelle"]))
    if f is None:
        zeilen.append(_zeile("Fenster", "kein Glas im Modell sichtbar", "zahl"))
    else:
        zeilen.append(_zeile("Fenster gehalten", f"{_zahl(f.get('anteil'))} von mindestens {_zahl(f.get('schwelle'))}",
                             f.get("gehalten")))
    b = regel.bauteile_der_zelle(z)
    if b["quelle"] == regel.QUELLE_SUCHE_NAME:
        zeilen.append(_zeile("Bauteile", "; ".join(b["gruende"]) or "alle messbaren gefunden",
                             {regel.BESTANDEN: True, regel.DURCHGEFALLEN: False}.get(
                                 b["stand"], "zahl" if "".join(b["gruende"]).startswith(regel.ANSEHEN) else None)))
        if b["stand"] != regel.DURCHGEFALLEN:
            zeilen.append(_zeile("Vorbehalt", regel.VORBEHALT, "zahl"))
        if b["nicht_messbar"]:
            zeilen.append(_zeile("Nicht messbar", ", ".join(b["nicht_messbar"]), "zahl"))
    else:
        zeilen.append(_zeile("Bauteile einzeln", "", None))
    return "<dl>" + "".join(zeilen) + "</dl>"


def _qualitaet(z: dict) -> str:
    werte = (z["messung"] or {}).get("bildqualitaet")
    if not werte:
        return '<p class="grund">Nicht gemessen</p>'
    namen = {"haus": "Haus", "umgebung": "Umgebung", "ganz": "Ganzes Bild"}
    koepfe = [(n, w) for n, w in werte.items() if w]
    felder = (("Schärfe", "schaerfe", 1), ("Kontrast", "kontrast", 1), ("Farbigkeit", "farbigkeit", 1),
              ("Ausgefressen", "ausgefressen", None), ("Abgesoffen", "abgesoffen", None))
    zeilen = "".join(
        f"<tr><th scope=row>{t}</th>" + "".join(
            f"<td>{_zahl(w[f] * 100, 1) + ' %' if s is None else _zahl(w[f], s)}</td>" for _, w in koepfe) + "</tr>"
        for t, f, s in felder)
    return ("<table><tr><td></td>" + "".join(f"<th scope=col>{namen[n]}</th>" for n, _ in koepfe) + "</tr>"
            + zeilen + "</table><p class=klein>Messwerte, kein Urteil.</p>")


def _ki(z: dict) -> str:
    ki = z["ki_urteil"]
    if not ki:
        return '<p class="grund">Kein KI-Urteil abgelegt.</p>'
    saetze = [f"<b>{t}:</b> {_h(ki[f])}" for t, f in (("Geometrie", "geometrie"), ("Bildqualität", "bildqualitaet"))
              if ki.get(f)]
    saetze += [f"<b>{t}:</b> {_h(', '.join(map(str, ki[f])) if isinstance(ki[f], list) else ki[f])}" for t, f in
               (("Fehlt", "fehlt"), ("Verändert", "veraendert"), ("Erfunden", "erfunden")) if ki.get(f)]
    return "".join(f"<p>{s}</p>" for s in saetze) or '<p class="grund">Ohne Angabe.</p>'


def _karte(z: dict, titel: str, kennung: str) -> str:
    kopf = f'<h4><span class=buchstabe>{z["weg"]}</span> {_h(titel)}</h4>'
    if z["status"] != "ok":
        wort = {"fehler": "Gescheitert", "nicht_gerechnet": "Nicht gerechnet", "offen": "Offen"}[z["status"]]
        return (f'<article class="karte leer">{kopf}<div class=kein><b>{wort}</b><p>{_h(z.get("grund") or "")}</p>'
                "</div></article>")
    lauf = z["lauf"]
    alt = f"{titel}, Seed {z['seed']}"
    p = lauf["pruefsummen"]
    speicher = lauf["speicher"].get("karte_reserviert_spitze_mib")
    angaben = [f"Seed {lauf['seed']}", f"{lauf['schritte_bestellt']} Schritte bestellt, "
               f"{lauf['schritte_gerechnet'] if lauf['schritte_gerechnet'] is not None else 'unbekannt viele'} gerechnet",
               f"{_zahl(lauf['dauer_s'], 1)} s", f"Karte {speicher} MiB" if speicher else "ohne Karte"]
    if z["fehlschlaege"] or z["abbrueche"]:
        angaben.append(f"vorher {z['fehlschlaege']} gescheitert, {z['abbrueche']} abgebrochen")
    return f"""<article class=karte>{kopf}
<button class=bild type=button aria-pressed=false aria-label="Zum Grundrender wechseln: {_h(alt)}"><img loading=lazy alt="{_h(alt)}" src="{bild_uri(z['ordner'] / 'bild.png')}"><span class=marke>KI-Bild</span></button>
<section><h5>Geometrie</h5>{_geometrie(z)}</section>
<section><h5>Bildqualität</h5>{_qualitaet(z)}</section>
<section class=ki><h5>KI-Urteil <span class=klein>(nicht vom Owner)</span></h5>{_ki(z)}</section>
<label class=owner>Urteil des Owners<textarea rows=2 data-feld="{_h(kennung)}"></textarea></label>
<details><summary>Prompt und Einstellungen</summary><p class=prompt>{_h(lauf['prompt'])}</p>
<p class=klein>{_h(' · '.join(angaben))}</p>
<p class="klein summe">Grundrender {p['grundrender'][:12]} · Tiefe {p['tiefe'][:12]} · Kamera {p['kamera'][:12]} · Prompt {p['prompt'][:12]} · Bild {p['bild'][:12]}</p></details>
</article>"""


def gleichheit(zellen: list[dict]) -> tuple[bool | None, str]:
    """Der Beleg aus den Prüfsummen der gerechneten Bilder eines Hauses, nicht aus dem Plan."""
    laeufe = [z["lauf"] for z in zellen if z["status"] == "ok"]
    if not laeufe:
        return None, "Noch kein Bild gerechnet."
    ungleich = [name for name in ("glb", "grundrender", "tiefe", "kamera", "prompt")
                if len({lauf["pruefsummen"][name] for lauf in laeufe}) != 1]
    if len({lauf["schritte_bestellt"] for lauf in laeufe}) != 1:
        ungleich.append("schritte")
    ungleich += ["seed" for z in zellen if z["status"] == "ok" and z["lauf"]["seed"] != z["seed"]][:1]
    if ungleich:
        return False, "Nicht vergleichbar, verschieden sind: " + ", ".join(ungleich) + "."
    return True, (f"Grundrender, Tiefe, Kamera, Prompt und Schritte sind in allen {len(laeufe)} Bildern gleich, "
                  "die Seeds je Zeile auch (Prüfsummen am Bild).")


def _regelteil(ergebnis: dict) -> str:
    karten = []
    for weg, e in ergebnis.items():
        punkte = ""
        for name, titel in (("bauteile", "1. Bauteile"), ("schwellen", "2. Schwellen")):
            s = e["stufen"][name]
            quelle = f" ({', '.join(s['quellen'])})" if s["quellen"] else ""
            gruende = "".join(f"<li>{_h(g)}</li>" for g in s["gruende"])
            offen = "".join(f"<li>nicht messbar: {_h(g)}</li>" for g in s["nicht_messbar"])
            punkte += (f"<li>{titel}{_h(quelle)}: <b>{s['stand']}</b>" + (
                f"<details><summary>{len(s['gruende']) + len(s['nicht_messbar'])} Angaben</summary>"
                f"<ul>{gruende}{offen}</ul></details>" if gruende or offen else "") + "</li>")
        karten.append(f"<div class=weg><h3><span class=buchstabe>{weg}</span> {_h(wege.WEGE[weg][0])}</h3>"
                      f"<p>{_h(wege.WEGE[weg][1])}</p><p class=ausgang>{_h(e['ausgang'])}"
                      f" <span class=klein>{e['gerechnet']} von {e['bilder']} Bildern</span></p><ul>{punkte}</ul></div>")
    return "".join(karten)


def baue(plan: dict, grundlagen: dict, zellen: list[dict]) -> str:
    ergebnis = regel.urteile(zellen, plan["wege_gewaehlt"])
    ersatz = plan["modell"] != "echt"
    teile = []
    for name, h in plan["haeuser"].items():
        seine = [z for z in zellen if z["haus"] == name]
        g = grundlagen[name]
        gleich, satz = gleichheit(seine)
        kopf = (f'<figure><img class=grund src="{bild_uri(g["bild"])}" alt="Grundrender {_h(h["titel"])}">'
                "<figcaption>Grundrender aus Blender: Massstab für alle Wege</figcaption></figure>"
                if g["bild"] else f'<p class=grund>Kein Grundrender: {_h(g["grund"])}</p>')
        zeilen = "".join(
            f'<h3 class=seed>Seed {seed}</h3><div class=zeile tabindex=0 role=group aria-label="{_h(h["titel"])}, Seed {seed}">'
            + "".join(_karte(z, wege.WEGE[z["weg"]][0], f"{h['titel']} | Seed {seed} | Weg {z['weg']}")
                      for z in seine if z["seed"] == seed) + "</div>" for seed in plan["seeds"])
        teile.append(f'<section class=haus><h2>{_h(h["titel"])}</h2><p class=klein>{_h(h["herkunft"])}</p>{kopf}'
                     f'<p class="beleg {"schlecht" if gleich is False else ""}">{_h(satz)}</p>{zeilen}</section>')
    warnung = ("<p class=ersatz><b>Ersatzmodell.</b> Diese Bilder prüfen nur den Ablauf. Es sind keine KI-Bilder, "
               "und kein Wert sagt etwas über einen Weg.</p>" if ersatz else "")
    datum = _h(plan.get("angelegt", ""))
    return f"""<!DOCTYPE html>
<html lang="de-CH"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Vergleichstafel KI-Bilder</title><style>{_CSS}</style></head>
<body data-lauf="{_h(plan['fingerabdruck'][:16])}"><header><h1>Vergleichstafel KI-Bilder</h1>
<p>Fünf Wege vom selben Haus zum KI-Bild. Seitlich wischen zeigt die Wege, Antippen wechselt zum Grundrender.</p>{warnung}
<p class=vorbehalt><b>{_h(regel.VORBEHALT)}</b></p>
<p class=klein>Lauf vom {datum} · {_h(wege.SATZ_F)}</p><p class=klein>{SATZ_PROMPT}</p></header>
<main>{''.join(teile)}
<section class=regel><h2>Welcher Weg weiterkommt</h2>
<p>Die Regel stand vor dem ersten Bild fest: Zuerst darf kein Bauteil fehlen, verändert oder erfunden sein, dann müssen die
heutigen Schwellen halten, dann entscheidet der Owner. Keine Schwelle wird gesenkt, eine Gesamtnote gibt es nicht.</p>
<div class=wege>{_regelteil(ergebnis)}</div></section>
<section class=abgabe><h2>Urteile des Owners</h2><p>Die Felder bleiben auf diesem Gerät. Zum Weitergeben kopieren.</p>
<button type=button id=kopieren>Urteile kopieren</button><p id=meldung role=status></p><textarea id=ausgabe rows=6 hidden readonly aria-label="Alle Urteile"></textarea></section>
</main><script>{_JS}</script></body></html>"""


_CSS = """
[hidden]{display:none!important}
:root{color-scheme:light dark;--g:#f4f3f0;--f:#fff;--t:#1d1f21;--l:#5b6066;--r:#d5d3cd;--gut:#1d6b3a;--schlecht:#a3271b;--offen:#7a5a00;--a:#1f4e79}
@media(prefers-color-scheme:dark){:root{--g:#17191b;--f:#212427;--t:#eceae5;--l:#a5abb1;--r:#3a3f44;--gut:#7ccf97;--schlecht:#ff9c8f;--offen:#e3bf5c;--a:#9cc6ee}}
*{box-sizing:border-box}body{margin:0;background:var(--g);color:var(--t);font:16px/1.5 system-ui,sans-serif}
header,main>section{max-width:1800px;margin:0 auto;padding:16px}header p,.regel>p{max-width:70ch}
h1{font-size:1.6rem;line-height:1.2;margin:.2em 0}h2{font-size:1.35rem;margin:1.2em 0 .1em}h3{font-size:1.05rem;margin:.9em 0 .4em}
h4{font-size:1rem;margin:0;padding:10px 12px}h5{font-size:.9rem;margin:0 0 4px}
.klein{font-size:.82rem;color:var(--l);font-weight:400}.haus{border-top:1px solid var(--r)}
figure{margin:10px 0}figcaption{font-size:.85rem;color:var(--l)}.grund img,img.grund{display:block;width:100%;max-width:640px;height:auto}
.zeile{display:grid;grid-auto-flow:column;grid-auto-columns:min(86vw,340px);gap:12px;overflow-x:auto;scroll-snap-type:x proximity;padding-bottom:12px}
@media(min-width:1500px){.zeile{grid-auto-columns:minmax(0,1fr)}}
.karte{scroll-snap-align:start;background:var(--f);border:1px solid var(--r);border-radius:6px;overflow:hidden;min-width:0}
.karte section,.karte details,.owner{display:block;padding:8px 12px;border-top:1px solid var(--r)}
.buchstabe{display:inline-block;min-width:1.6em;text-align:center;border:1px solid currentColor;border-radius:4px;font-weight:700}
.bild{display:block;position:relative;padding:0;border:0;width:100%;background:none;cursor:pointer}.bild img{display:block;width:100%;height:auto}
.bild:focus-visible,.zeile:focus-visible{outline:3px solid var(--a);outline-offset:-3px}
.marke{position:absolute;left:8px;bottom:8px;background:#000b;color:#fff;font-size:.8rem;padding:2px 8px;border-radius:4px}
dl{margin:0}.wert{padding:3px 0}.wert dt{font-size:.85rem;color:var(--l)}.wert dd{margin:0;overflow-wrap:anywhere}
.gut b{color:var(--gut)}.schlecht b,.beleg.schlecht{color:var(--schlecht)}.offen b{color:var(--offen)}
table{border-collapse:collapse;width:100%;font-size:.88rem;font-variant-numeric:tabular-nums}td,th{text-align:right;padding:2px 0 2px 8px;font-weight:400}th[scope=row]{text-align:left;padding-left:0;color:var(--l)}
.ki p,.kein p{margin:.2em 0;overflow-wrap:anywhere}p.grund{color:var(--l);margin:.2em 0;overflow-wrap:anywhere}.kein{padding:12px}
textarea{display:block;width:100%;margin-top:4px;font:inherit;color:inherit;background:var(--g);border:1px solid var(--l);border-radius:4px;padding:6px}
summary{cursor:pointer;padding:6px 0}.prompt,.summe{overflow-wrap:anywhere}
.ersatz{border:2px solid var(--schlecht);padding:10px 12px;border-radius:6px}
.wege{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,300px),1fr));gap:12px}.weg{background:var(--f);border:1px solid var(--r);border-radius:6px;padding:4px 14px 10px}
.ausgang{font-weight:700}.weg ul{padding-left:1.1em}.weg li{overflow-wrap:anywhere}
#kopieren{font:inherit;min-height:44px;padding:8px 18px;border:1px solid var(--a);border-radius:6px;background:var(--a);color:var(--f);cursor:pointer}
"""

_JS = """
(function(){
var lauf=document.body.dataset.lauf,felder=[].slice.call(document.querySelectorAll('[data-feld]'));
function speicher(k,v){try{if(v===undefined)return localStorage.getItem(k);localStorage.setItem(k,v)}catch(e){return null}}
felder.forEach(function(f){var k='tafel|'+lauf+'|'+f.dataset.feld;f.value=speicher(k)||'';f.addEventListener('input',function(){speicher(k,f.value)})});
document.querySelectorAll('.haus').forEach(function(h){var g=h.querySelector('img.grund');if(!g)return;
h.querySelectorAll('.bild').forEach(function(b){var i=b.querySelector('img'),ki=i.src,m=b.querySelector('.marke');
b.addEventListener('click',function(){var an=b.getAttribute('aria-pressed')!=='true';b.setAttribute('aria-pressed',an);i.src=an?g.src:ki;m.textContent=an?'Grundrender':'KI-Bild'})})});
document.getElementById('kopieren').addEventListener('click',function(){
var t=felder.filter(function(f){return f.value.trim()}).map(function(f){return f.dataset.feld+': '+f.value.trim()}).join('\\n'),m=document.getElementById('meldung'),a=document.getElementById('ausgabe');
if(!t){m.textContent='Noch kein Urteil eingetragen.';return}
a.hidden=false;a.value=t;a.select();
var ok=function(){m.textContent='Kopiert.'},nein=function(){m.textContent='Bitte den Text unten von Hand kopieren.'};
if(navigator.clipboard&&navigator.clipboard.writeText)navigator.clipboard.writeText(t).then(ok,nein);else{try{document.execCommand('copy')?ok():nein()}catch(e){nein()}}
});})();
"""
