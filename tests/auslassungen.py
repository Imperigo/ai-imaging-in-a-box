"""Welche Proben ausgelassen werden dürfen, und warum. Die EINE Stelle dafür (A1607).

Sechs Proben am echten Blender liefen monatelang nirgends: Sie suchten Blender anders als das Produkt,
fanden es nicht und liessen sich selbst aus. Der Lauf war grün und sagte nichts.

Seither nennt ``conftest.py`` am Ende jedes Laufs jede ausgelassene Probe mit ihrem Grund. Steht der
Grund hier nicht, ist der Lauf rot. Fällt eine Auslassung weg, geschieht nichts.

Eine neue Auslassung trägst du hier ein, mit dem Wortlaut ihres Grundes. «*» steht für einen Teil, der
wechselt.
"""
from __future__ import annotations

import re
from pathlib import Path

#: Ein Werkzeug oder Paket, das auf GitHub, im Container oder am Gerät fehlen darf. Gilt für jede Datei.
WERKZEUGE = (
    "Blender fehlt",
    "Blender fehlt hier",
    "Blender nicht vorhanden",
    "Blender nicht vorhanden — der Lauf über die Prozessgrenze entfällt",
    "Blender ist auf diesem Geraet nicht da: *",
    "kein Blender",
    "kein Blender auf diesem Rechner",
    "kein Blender in dieser Umgebung",
    "Blender oder .venv-ifc fehlt",
    "Blender oder .venv-ifc fehlt — der Lauf über die Prozessgrenzen entfällt",
    ".venv-ifc oder Blender fehlt",
    ".venv-ifc fehlt",
    ".venv-ifc fehlt — *",
    "kein .venv-ifc auf diesem Gerät",
    "ohne .venv-ifc kein IFC-Weg",
    "Chromium fehlt",
    "kein Chromium",
    "Kein Chromium/Chrome",
    "Kein Chromium auf diesem Rechner (CHROMIUM setzen)*",
    "kein node im PATH — *",
    "ohne Node keine Logikprobe",
    "ohne bash",
    "could not import 'PIL*",
    "could not import 'numpy*",
    "could not import 'yaml*",
    "could not import 'torch*",
    "could not import 'diffusers*",
    "could not import 'trimesh*",
    "could not import 'fcntl*",
)

#: Alles Übrige gilt nur in den genannten Dateien.
JE_DATEI = {
    "* gibt es auf diesem System nicht": ("test_rundruf.py",),
    "* gibt es hier nicht": ("test_a1352_sperre.py",),
    "* ist auf diesem Geraet nicht installiert.": ("test_betriebseinheiten.py",),
    "* nicht gesetzt (Umgebung mit torch, gsplat, open3d)": ("test_splat_zu_netz.py",),
    "AIIMAGING_PROBE_BPY nennt kein Python mit bpy":
        ("test_a1420_je_material.py", "test_a1420_zuordnung.py"),
    "Als «nobody» gehört jeder eigene Ordner dem Ersatz-Besitzer.": ("test_a1302_geteilter_ordner.py",),
    "Auftrag vorher abgelehnt: *": ("test_speicher_riegel.py",),
    "Bausteine nur unter Linux x86_64": ("test_a1341_geholt.py", "test_a1365_rhino_leser.py"),
    "Bildbelege nur mit --basetemp (Ablage der Belege)": ("test_a0851_klick_zum_bild.py",),
    "Der 3DM-Leser (rhino3dm) ist hier nicht eingerichtet.": ("test_a1209_3dm.py",),
    "Die Beweis-glb liegt nicht im Arbeitsbaum.": ("test_oberflaeche.py",),
    "Die Lagen brauchen ein Kontenverzeichnis.": ("test_a1358_kein_fremder_name.py",),
    "Diese Node-Fassung streift keine Typen ab": ("test_knoten_kurztasten.py",),
    "Dateirechte und Verknüpfungen": ("test_a1712_kopie.py",),
    "Dieses Dateisystem kennt den Namen nicht.": ("test_a1528_bildname_speichern.py",),
    "Dieses Dateisystem kennt keine Verweise.": ("test_oberflaeche.py",),
    "Dieses Dateisystem vererbt das Gruppen-Bit nicht.": ("test_a1302_geteilter_ordner.py",),
    "Dieses Python hat rhino3dm.": ("test_a1209_3dm.py", "test_a1365_rhino_leser.py"),
    "Dieses System erlaubt keine symbolischen Verknüpfungen: *": ("test_lora.py",),
    "Dieses System legt hier keine Verweise an.": ("test_a1484_bildname.py",),
    "Fuer * gibt es (noch) keinen Prompt-Block.": ("test_auftragsbloecke.py",),
    "Junctions gibt es nur unter Windows": ("test_a1391_eingehaengt.py",),
    "Kein Git-Repo unter * — die Liste des Versionierten ist nicht feststellbar, und geraten wird nicht.":
        ("test_regel3_kennungen.py",),
    "Kein offener local-Auftrag im Repo — diese Probe misst echte Dateien und hat gerade "
    "keine. Kein Mangel, sondern ein leerer Rueckstand.":
        ("test_homeworker.py",),
    "KosmoOrbit liegt nicht daneben (KOSMO_ORBIT)":
        ("test_kosmovis_abgleich.py", "test_kosmovis_ui_gleichheit.py"),
    "NumPy ist nicht installiert und nicht deklariert — diese vier Prüfungen sind damit NICHT "
    "GEMESSEN, nicht durchgefallen.":
        ("test_render.py",),
    "Nur root kann einen Ordner verschenken.": ("test_a1358_kein_fremder_name.py",),
    "Ohne Kontenverzeichnis (Windows) wird immer gesäubert.": ("test_a1302_geteilter_ordner.py",),
    "POSIX-Signale und Prozessgruppen gibt es dort so nicht": ("test_a1386_frueh_beenden.py",),
    "Pillow fehlt — diese vier Prüfungen sind NICHT GEMESSEN.": ("test_render.py",),
    "Prozessgruppen gibt es dort so nicht": ("test_a1177_ein_befehl.py",),
    "Prozessgruppen gibt es nur unter Linux und macOS": ("test_a1398_geruest_raeumt.py",),
    "Prozessgruppen und POSIX-Signale gibt es dort so nicht": ("test_a1180_beenden.py",),
    "Prozessgruppen und SIGINT gibt es dort so nicht": ("test_a1177_ein_befehl.py",),
    "Prozessgruppen und Signale gibt es dort so nicht": ("test_a1177_ein_befehl.py",),
    "Rhino-Leser nicht vorhanden: *": ("test_a1394_gruppen_rahmen.py",),
    "SO_REUSEPORT gibt es auf diesem System nicht": ("test_durchsicht_kern_server.py",),
    "Signale und Ersatz-Blender sind POSIX": ("test_a1303_puls.py",),
    "Signale und Prozessgruppen sind POSIX": ("test_a1359_takt.py", "test_a1457_puls_kennung.py"),
    "Stellvertreter ist ein Shell-Skript": ("test_a1347_qwen_rechenbar.py",),
    "Unter /home darf dieser Benutzer keinen Ordner anlegen.": ("test_a1302_geteilter_ordner.py",),
    "Verknüpfungen brauchen unter Windows Rechte.":
        ("test_a1528_bildname_speichern.py", "test_a1586_schreibt_nie_hinaus.py"),
    "Verweise sind hier nicht erlaubt": ("test_a1343_kopie.py", "test_a1352_sperre.py"),
    "Wheel nicht baubar (setuptools dieser Umgebung): *":
        ("test_a1203_selbsttest.py", "test_a1304_fehler_melden.py"),
    "als root greifen Rechte nicht": ("test_a1201_gewichte_abruf.py",),
    "aufgelöst oder kein Copyleft": ("test_notice.py",),
    "braucht root und setpriv, um als nobody zu laufen": ("test_a1206_bausteine.py",),
    "braucht root, um die Datei einem anderen Konto zu geben": ("test_a1341_geholt.py",),
    "braucht root, um zu nobody zu wechseln": ("test_a1203_selbsttest.py",),
    "chown braucht root.": ("test_a1302_geteilter_ordner.py",),
    "der Schritt nennt Linux-Befehle": ("test_a1203_selbsttest.py",),
    "der Wechsel auf «nobody» braucht root; sonst gilt der eigene Benutzer": ("test_a1177_ein_befehl.py",),
    "der Wächter braucht Linux": ("test_a1524_verweise_zuerst.py",),
    "die Schicht selbst": ("test_regel4_bibliothek.py",),
    "die Zeile der Vorlage ist für Linux und macOS": ("test_a1304_fehler_melden.py",),
    "dieser Rechner hat Blender unter /opt/blender": ("test_a1341_geholt.py",),
    "dieser Rechner hat Blender unter /opt/blender; «alles fehlt» ist hier nicht herstellbar":
        ("test_a1203_selbsttest.py",),
    "dieses Blender liest das Format nicht":
        ("test_a1524_verweise_zuerst.py", "test_a1562_bild_daneben.py"),
    "dieses Python (mit venv) ist hier nicht da": ("test_a1365_rhino_leser.py",),
    "geht hier nur relativ zu einem offenen Ordner": ("test_a1586_schreibt_nie_hinaus.py",),
    "git fehlt": ("test_kosmovis_abgleich.py",),
    # Kein Grundmodell trägt zurzeit eine Spannung zu Regel 1. Das prüft dort eine eigene Probe.
    "got empty parameter set for (basis)": ("test_lora.py",),
    "hier darf die Probe nichts einhängen":
        ("test_a1363_nur_geprueft.py", "test_a1391_eingehaengt.py", "test_a1393_nur_eigenes.py"),
    "hier gibt es kein zweites Laufwerk": ("test_a1391_eingehaengt.py",),
    "hier wäre das dieselbe Datei": ("test_a1363_nur_geprueft.py",),
    "hier wäre das dieselbe Datei, oder das Laufwerk kennt keine harten Verknüpfungen":
        ("test_a1363_nur_geprueft.py",),
    "hält das Verhalten des Linux-Kerns fest; auf * verteilt das System direkte Pakete nach "
    "eigenen Regeln":
        ("test_durchsicht_kern_server.py",),
    "kein /bin/sh": ("test_neustart_und_wiederverbinden.py",),
    "kein Git-Checkout": ("test_a1380_beilage.py",),
    "kein Swift-Uebersetzer": ("test_a1536_mac_fragt.py", "test_a1585_frage_bei_den_knoten.py"),
    "kein git-Klon mit dem Integrator-Zweig: *": ("test_kosmovis_abgleich.py",),
    "kein pty": ("test_a1202_abruf_fortsetzen.py",),
    "kein zweites Laufwerk auf diesem Rechner": ("test_a1343_kopie.py",),
    "keine Copyleft-Lizenz in diesem Block": ("test_notice.py",),
    "keine Messung, kein Urteil": ("test_schwellenstudie.py",),
    "keine Speichergrenze des Kerns zu setzen": ("test_a1406_wahrer_grund.py",),
    "keine Swift-Kette (weder im PATH noch unter /opt/swift) — Anleitung in ipad/LIESMICH.md":
        ("test_ipad_geruest.py",),
    "kosmovis/node_modules ist nicht eingerichtet (npm ci)": ("test_a1372_urheber.py",),
    "läuft mit Rechten, die Modus 0 überstimmen": ("test_a1208_export_formate.py",),
    "läuft mit Rechten, die jedes Verzeichnis beschreiben (root)": ("test_a1178_linux_paket.py",),
    "macOS: *; die kanonische Lesung (bash --pretty-print) läuft unter Linux":
        ("test_a1229_shell_adresse.py",),
    "nobody darf diesen Python oder den Quellordner nicht lesen": ("test_a1203_selbsttest.py",),
    "nur POSIX": ("test_realityscan.py",),
    "nur auf einem Laufwerk nachzustellen, das Gross und Klein unterscheidet":
        ("test_a1363_nur_geprueft.py",),
    "openssl fehlt": ("test_a1529_koppelbild.py",),
    "openssl fehlt hier":
        ("test_mac_kopplung.py", "test_a1470_halbe_anfrage.py", "test_a1471_nur_mappen.py",
         "test_a1487_leitung.py"),
    "vor * erstellt — die Regel galt noch nicht": ("test_auftraege.py",),
    "zxing-cpp liegt nicht bereit; der eigene Leser las schon": ("test_a1529_koppelbild.py",),
    "zählt über /proc": ("test_a1487_leitung.py",),
    "«<» steht in keinem Collada": ("test_a1562_bild_daneben.py",),
}


def _passt(muster: str, grund: str) -> bool:
    return re.fullmatch(".*".join(map(re.escape, muster.split("*"))), grund, re.DOTALL) is not None


def mangel(datei: str, grund: str, *, blender_fehlt: bool, ifc_fehlt: bool) -> str | None:
    """``None``, wenn die Auslassung gelten darf, sonst der Satz, warum nicht.

    Args:
        datei: Name der Probendatei, ohne Ordner.
        grund: Der Grund, den die Probe nennt.
        blender_fehlt, ifc_fehlt: Was das PRODUKT auf diesem Rechner findet.
    """
    if any(_passt(m, grund) for m in WERKZEUGE):
        # Ein Grund, der nicht stimmt, ist der Fall, für den es diese Datei gibt.
        fehlt = [weg for wort, weg in (("Blender", blender_fehlt), (".venv-ifc", ifc_fehlt))
                 if wort in grund]
        if fehlt and not any(fehlt):
            return "der Grund stimmt nicht: Das Produkt findet Blender und IFC-Python hier"
        return None
    if any(_passt(m, grund) and Path(datei).name in dateien for m, dateien in JE_DATEI.items()):
        return None
    return "steht nicht in tests/auslassungen.py"
