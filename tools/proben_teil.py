#!/usr/bin/env python3
"""Welche Probendateien fährt Teil ``<teil>`` von ``<von>``? Eine Datei je Zeile.

    python tools/proben_teil.py 2 22

Die Prüfstrecke (``.github/workflows/pruefung.yml``) fährt die Sammlung in gleichzeitigen Teilen;
wie viele, sagt allein ihre Matrix. Es gibt keine Liste der Probendateien: Gesammelt wird, was
unter ``tests/`` nach den Vorgabemustern von pytest heisst. GEWICHTE kennt die gemessene Dauer je
Datei; eine neue Datei wird nach der Zahl ihrer Fälle geschätzt.
"""
from __future__ import annotations

import ast
import os
import re
import sys
import xml.etree.ElementTree as ET
from fnmatch import fnmatch
from pathlib import Path

WURZEL = Path(__file__).resolve().parents[1]

#: Gewichte in Sekunden auf den Maschinen von GitHub (A1500). Je Datei gemessen in einem vollen
#: Lauf an der Kette 0.4.1 Teil 1 (Cloud, 4 Kerne, Python 3.11) und mit 1,51 auf GitHub
#: umgerechnet: Das ist der grösste Faktor je Teil zwischen den Jobzeiten des GitHub-Laufs
#: 51018951737 (84dbb7fd: 410, 634, 361, 413 s, abzüglich AUFTAKT) und demselben Stand in der
#: Cloud (344, 389, 289, 525 s). Die drei Dateien der Kette Teil 2 (a1444, a1432, a1470) stammen aus
#: der Gegenlesung (175, 30, 17 s in der Cloud, mal 1,51),
#: die fünf der Kette Teil 3 (a1465, a1406, a1423, a1494, a1483) aus der von Runde 2, ebenso umgerechnet.
#: Die Dateien der Kette Teil 4 und 5 ab 15 s sind in einem vollen Lauf an ihrem Ende gemessen, mal 1,19: So
#: verhalten sich die übrigen Einträge zu demselben Lauf.
#: Die 43 Dateien der Kette Teil 6 ab 8 s (dazu a1524 und grundriss_geschosse, die sich verändert hatten) stammen aus
#: einem vollen Lauf ohne Blender, mal 1,39, ebenso bestimmt. Ein veralteter Eintrag verschiebt
#: die Last, lässt aber nichts aus.
GEWICHTE: dict[str, float] = {
    "tests/test_a1690_rueckfrage.py": 454.4,
    "tests/test_a1592_verlaengertes_haus.py": 420.8,
    "tests/test_a1490_lauf_oben.py": 358.4,
    "tests/test_a1584_auftrag_traegt_sein_modell.py": 346.4,
    "tests/test_fenster_vorsichtig_a0291.py": 297.4,
    "tests/test_a1390_leser_restfaelle.py": 284.2,
    "tests/test_a1444_lauf_in_jedem_fenster.py": 264.2,
    "tests/test_a1507_unterordner.py": 240.1,
    "tests/test_a1632_lot_stand.py": 231.9,
    "tests/test_a1511_wechsel_sichert.py": 218.6,
    "tests/test_a1561_strich_beim_wechsel.py": 216.8,
    "tests/test_a1465_kennzeichen.py": 203.0,
    "tests/test_a1508_handy_breite.py": 186.3,
    "tests/test_a1564_landeskoordinaten.py": 184.8,
    "tests/test_a1699_neuer_link.py": 181.1,
    "tests/test_a1239_abbruch_fest.py": 169.9,
    "tests/test_a1249_abbruch_sofort.py": 156.3,
    "tests/test_a1630_felder.py": 153.7,
    "tests/test_a1627_alte_seite.py": 147.2,
    "tests/test_fenster_bauteile_runde2_a0291.py": 143.8,
    "tests/test_a1339_gleicher_name.py": 133.9,
    "tests/test_a1481_hochachse.py": 129.8,
    "tests/test_a1657_ebenen.py": 129.0,
    "tests/test_a1406_wahrer_grund.py": 128.0,
    "tests/test_a1571_viele_adressen.py": 126.6,
    "tests/test_a1423_wohin.py": 124.0,
    "tests/test_a1494_ohne_rueckweg.py": 122.0,
    "tests/test_a1578_geraet_sichert.py": 120.1,
    "tests/test_a1383_grosse_ifc.py": 114.2,
    "tests/test_a1523_striche_bleiben.py": 103.6,
    "tests/test_a1419_wartet.py": 98.8,
    "tests/test_freie_sicht.py": 96.7,
    "tests/test_a1365_rhino_leser.py": 96.1,
    "tests/test_freie_sicht_schwellen.py": 93.4,
    "tests/test_a1483_striche.py": 92.0,
    "tests/test_a1558_striche_mappe.py": 86.7,
    "tests/test_a1558_mitnehmen.py": 84.1,
    "tests/test_a1229_shell_adresse.py": 80.7,
    "tests/test_a1597_seite_kennt_den_boden.py": 80.6,
    "tests/test_a1617_achse_im_knoten.py": 79.9,
    "tests/test_a1291_varianten.py": 77.5,
    "tests/test_a1288_herkunft.py": 73.8,
    "tests/test_a1487_leitung.py": 73.2,
    "tests/test_a1285_bericht_knopf.py": 69.7,
    "tests/test_a1380_beilage.py": 69.3,
    "tests/test_a1341_geholt.py": 67.5,
    "tests/test_a1526_lage_bleibt.py": 65.3,
    "tests/test_a1364_texturen_2k.py": 64.2,
    "tests/test_a1392_zwei_fenster_standpunkt.py": 62.9,
    "tests/test_grundriss_geschosse.py": 61.5,
    "tests/test_a1485_neues_bild.py": 61.0,
    "tests/test_a1473_weggeschnitten.py": 58.5,
    "tests/test_a1521_render_knoten.py": 57.5,
    "tests/test_a1566_ort_nirgends.py": 55.6,
    "tests/test_a1180_beenden.py": 54.3,
    "tests/test_a1393_nur_eigenes.py": 53.9,
    "tests/test_a1362_abbruch_zaehlt.py": 53.3,
    "tests/test_a1212_kette.py": 52.5,
    "tests/test_a1586_schreibt_nie_hinaus.py": 52.5,
    "tests/test_a1354_klartext.py": 50.9,
    "tests/test_a1431_halbe_bauteile.py": 50.0,
    "tests/test_a1231_jede_messung.py": 49.7,
    "tests/test_a1660_grosse_ansicht.py": 49.6,
    "tests/test_a1386_frueh_beenden.py": 48.9,
    "tests/test_a1432_knopf_platz.py": 45.3,
    "tests/test_a1560_satz_steht.py": 44.6,
    "tests/test_a1284_lot_browser.py": 44.5,
    "tests/test_a1587_grosse_haeuser.py": 44.2,
    "tests/test_a1484_bildname.py": 41.8,
    "tests/test_a1353_getipptes.py": 41.3,
    "tests/test_a1509_beschlag_platzhalter.py": 40.6,
    "tests/test_a1668_schliessen.py": 40.6,
    "tests/test_a1541_schaut_nie_hinaus.py": 39.1,
    "tests/test_a1206_bausteine.py": 39.0,
    "tests/test_a1198_hochachse_vorschlag.py": 37.8,
    "tests/test_a1747_kennwort_umlaut.py": 37.1,
    "tests/test_readme.py": 36.7,
    "tests/test_a1585_frage_bei_den_knoten.py": 36.6,
    "tests/test_a1229_bausteine_erlaubnis.py": 36.5,
    "tests/test_a1551_lot_nochmals.py": 36.3,
    "tests/test_fluegel_gruppierung.py": 35.6,
    "tests/test_auftraege.py": 35.3,
    "tests/test_a0850_standpunkt_tastatur.py": 34.9,
    "tests/test_fenster_bauteile_a0291.py": 34.9,
    "tests/test_a1428_rueckfrage.py": 33.6,
    "tests/test_a1177_ein_befehl.py": 32.9,
    "tests/test_a1178_linux_paket.py": 32.0,
    "tests/test_a1593_grob_geprueft.py": 31.3,
    "tests/test_a0849_standpunkt_anleitung.py": 29.3,
    "tests/test_a1195_gescheitert.py": 29.0,
    "tests/test_a1379_zwilling.py": 29.0,
    "tests/test_a1642_schwaches_kennwort.py": 27.8,
    "tests/test_a1231_glbbox_waechter.py": 26.0,
    "tests/test_a1529_koppelbild.py": 26.0,
    "tests/test_a1470_halbe_anfrage.py": 25.7,
    "tests/test_fenster_g1_g2_a0291.py": 24.4,
    "tests/test_a1374_leeres_bild.py": 24.3,
    "tests/test_a1604_kamera_steht_frei.py": 23.9,
    "tests/test_a1387_achse_wie_gezeigt.py": 23.8,
    "tests/test_a1492_glb_verweis.py": 22.0,
    "tests/test_a1203_selbsttest.py": 21.4,
    "tests/test_a1369_urteil_zum_bild.py": 21.3,
    "tests/test_a1524_verweise_zuerst.py": 20.9,
    "tests/test_a1553_abdruck_text.py": 20.6,
    "tests/test_skizze_format_368.py": 20.4,
    "tests/test_a1544_neuladen.py": 20.3,
    "tests/test_a1356_mac_vorab.py": 20.1,
    "tests/test_a1472_eigene_glb.py": 19.6,
    "tests/test_a1528_bildname_speichern.py": 18.8,
    "tests/test_schalterprobe.py": 18.6,
    "tests/test_a1202_abruf_fortsetzen.py": 18.1,
    "tests/test_a1338_einstellungen.py": 17.4,
    "tests/test_grundriss_schnell.py": 16.9,
    "tests/test_tote_kanten_werkzeug.py": 16.7,
    "tests/test_a1234_abbruch_pip.py": 16.5,
    "tests/test_a1393_ifc_rest.py": 15.8,
    "tests/test_neustart_und_wiederverbinden.py": 15.6,
    "tests/test_a1471_nur_mappen.py": 15.3,
    "tests/test_a1236_skript_fassung.py": 15.2,
    "tests/test_a1372_urheber.py": 14.3,
    "tests/test_a1591_boden_ist_nicht_haus.py": 14.2,
    "tests/test_a1352_sperre.py": 13.3,
    "tests/test_a1638_abbruch.py": 13.1,
    "tests/test_a1457_puls_kennung.py": 12.5,
    "tests/test_a1287_lot_ganzer_graph.py": 12.2,
    "tests/test_a1515_lizenzsatz.py": 12.2,
    "tests/test_kosmovis_abgleich.py": 12.2,
    "tests/test_a1607_keine_probe_schlaeft.py": 12.1,
    "tests/test_a1549_schlange_mappe.py": 12.0,
    "tests/test_geraeteprobe_abbruch.py": 12.0,
    "tests/test_a1536_mac_fragt.py": 11.5,
    "tests/test_assistent_server.py": 11.5,
    "tests/test_realityscan.py": 11.5,
    "tests/test_a1304_fehler_melden.py": 11.3,
    "tests/test_a1292_modellknoten.py": 10.9,
    "tests/test_a1453_altes_urteil.py": 10.5,
    "tests/test_a1196_anlegen_satz.py": 10.0,
    "tests/test_stilstudie.py": 9.9,
    "tests/test_a0846_verborgen.py": 9.7,
    "tests/test_ueber_leinwand.py": 9.5,
    "tests/test_a1398_geruest_raeumt.py": 9.1,
    "tests/test_bildgroesse.py": 8.7,
    "tests/test_a0851_klick_zum_bild.py": 8.0,
    "tests/test_a1460_schreibschutz.py": 7.5,
    "tests/test_app_abschrift_server.py": 7.5,
    "tests/test_a1359_takt.py": 7.4,
    "tests/test_vorschau_guete.py": 7.3,
    "tests/test_a1201_gewichte_abruf.py": 7.2,
    "tests/test_pythonstand.py": 6.5,
    "tests/test_regel3_kennungen.py": 6.1,
    "tests/test_a0848_leerer_start.py": 6.0,
    "tests/test_vorfuehrmappe.py": 5.8,
    "tests/test_s11_hochachse_skizze.py": 5.4,
    "tests/test_a1238_weiterleitung_ambientcg.py": 4.9,
    "tests/test_a1360_grundriss_z_oben.py": 4.9,
    "tests/test_a1363_nur_geprueft.py": 4.7,
    "tests/test_mappenpaket.py": 4.7,
    "tests/test_a1299_bericht_tempo.py": 4.5,
    "tests/test_a1421_fehlende_bauteile.py": 4.5,
    "tests/test_beruehrung.py": 4.5,
    "tests/test_a1361_ohne_bild.py": 4.4,
    "tests/test_a1209_3dm.py": 4.3,
    "tests/test_prozessgrenze.py": 4.3,
    "tests/test_umfeld_rahmen.py": 4.2,
    "tests/test_fenster_gehalten_v5.py": 3.9,
    "tests/test_a1435_ersetzen_behaelt.py": 3.8,
    "tests/test_a0836_abbruch_bleibt.py": 3.7,
    "tests/test_flaeche_fuer_die_app.py": 3.7,
    "tests/test_rundruf.py": 3.6,
    "tests/test_runde11_einlass.py": 3.4,
    "tests/test_umfeld_zeilen.py": 3.4,
    "tests/test_beweise_fahren.py": 3.3,
    "tests/test_a1445_ersetzen_randfall.py": 3.2,
    "tests/test_f4_skizze_nur_am_mac.py": 3.1,
    "tests/test_kennungsform_eine_quelle.py": 3.1,
    "tests/test_vakuumprobe.py": 3.0,
    "tests/test_heimfehler_20261020.py": 2.9,
    "tests/test_a1391_eingehaengt.py": 2.8,
    "tests/test_vergabestelle.py": 2.6,
    "tests/test_arbeitsgang.py": 2.5,
    "tests/test_a0837_ein_stand.py": 2.3,
    "tests/test_a1240_obergrenze.py": 2.3,
    "tests/test_a1303_puls.py": 2.3,
    "tests/test_durchsicht_kern_server.py": 2.3,
    "tests/test_regel4_bibliothek.py": 2.3,
    "tests/test_heimfehler_auf293.py": 2.2,
    "tests/test_modell_je_auftrag.py": 2.1,
    "tests/test_r2_anwesenheit.py": 2.1,
    "tests/test_durchsicht_w2b_kern_server.py": 2.0,
    "tests/test_visbox_icon.py": 2.0,
    "tests/test_a1302_geteilter_ordner.py": 1.9,
    "tests/test_befund_raster.py": 1.9,
    "tests/test_stil_probe.py": 1.9,
    "tests/test_splat_zu_netz.py": 1.7,
    "tests/test_umriss_warnung_344.py": 1.7,
    "tests/test_a0833_graph_bleibt.py": 1.6,
    "tests/test_a1237_morph_summe.py": 1.6,
    "tests/test_mappe_fuer_die_app.py": 1.6,
    "tests/test_a0831_schreibziel.py": 1.5,
    "tests/test_a1358_kein_fremder_name.py": 1.5,
    "tests/test_a1300_ci_teile.py": 1.4,
    "tests/test_freies_bild_marke.py": 1.3,
    "tests/test_abholer.py": 1.2,
    "tests/test_heimfehler_auf294.py": 1.2,
    "tests/test_schwellenstudie.py": 1.2,
    "tests/test_generalprobe_327.py": 1.1,
    "tests/test_sichtstrahl.py": 1.1,
    "tests/test_material_und_umriss.py": 1.0,
    "tests/test_skizze_folge.py": 1.0,
    "tests/test_render.py": 0.9,
    "tests/test_runde7b_einlass.py": 0.9,
    "tests/test_skizze_reist_mit.py": 0.9,
    "tests/test_einbau_stand.py": 0.8,
    "tests/test_licht_ins_ki_bild_e117.py": 0.8,
    "tests/test_mac_kopplung.py": 0.8,
    "tests/test_modell_laden.py": 0.8,
    "tests/test_oberflaeche.py": 0.8,
    "tests/test_schwellenstudie_echt.py": 0.8,
    "tests/test_skizze_fuehrt.py": 0.8,
    "tests/test_a1210_bericht_pdf.py": 0.7,
    "tests/test_a1388_fremde_mappe.py": 0.7,
    "tests/test_ipad_geruest.py": 0.7,
    "tests/test_kette.py": 0.7,
    "tests/test_nach321.py": 0.7,
    "tests/test_steine_316.py": 0.7,
    "tests/test_tiefenschaetzer.py": 0.7,
    "tests/test_a1208_export_formate.py": 0.6,
    "tests/test_assistent.py": 0.6,
    "tests/test_gelaendeplatte.py": 0.6,
    "tests/test_graph.py": 0.6,
    "tests/test_homeworker.py": 0.6,
    "tests/test_messstand.py": 0.6,
    "tests/test_nach320.py": 0.6,
    "tests/test_skizze_anweisung_f4.py": 0.6,
    "tests/test_a1343_kopie.py": 0.5,
    "tests/test_a1425_materialknoten.py": 0.5,
    "tests/test_geometrie_qa.py": 0.5,
    "tests/test_hausanteil_312.py": 0.5,
    "tests/test_mappe_grund_lizenz_kopien.py": 0.5,
    "tests/test_raumkamera.py": 0.5,
    "tests/test_runde7_richtung.py": 0.5,
    "tests/test_vertrag_jede_kamera_spricht.py": 0.5,
    "tests/test_a0834_nachsehen.py": 0.4,
    "tests/test_a1420_je_material.py": 0.4,
    "tests/test_betriebseinheiten.py": 0.4,
    "tests/test_fortschritt_lauf.py": 0.4,
    "tests/test_heimfehler_auf291.py": 0.4,
    "tests/test_ifc_merkmale.py": 0.4,
    "tests/test_ifc_neutral.py": 0.4,
    "tests/test_interior_bestellung.py": 0.4,
    "tests/test_jobs.py": 0.4,
    "tests/test_kameras.py": 0.4,
    "tests/test_kameraspanne.py": 0.4,
    "tests/test_laufmessung_in_der_mappe.py": 0.4,
    "tests/test_mappe_am_mac_laden.py": 0.4,
    "tests/test_masstreue_a0063.py": 0.4,
    "tests/test_multipass.py": 0.4,
    "tests/test_riegel_auf_beiden_wegen.py": 0.4,
    "tests/test_runde8_reste.py": 0.4,
    "tests/test_runde9_reste.py": 0.4,
    "tests/test_skizze_auf_unterlage.py": 0.4,
    "tests/test_a0838_abbruch_kennung.py": 0.3,
    "tests/test_a1242_umfeld_glberror.py": 0.3,
    "tests/test_auftragspost.py": 0.3,
    "tests/test_fortschritt.py": 0.3,
    "tests/test_grundlage_varianten.py": 0.3,
    "tests/test_heimfehler_auf295.py": 0.3,
    "tests/test_herkunft.py": 0.3,
    "tests/test_innenansicht_mappe.py": 0.3,
    "tests/test_knoten_kamera.py": 0.3,
    "tests/test_knoten_material.py": 0.3,
    "tests/test_kosmovis_herkunft.py": 0.3,
    "tests/test_material_der_variante_337.py": 0.3,
    "tests/test_projekt.py": 0.3,
    "tests/test_runde11_zwilling.py": 0.3,
    "tests/test_runde7_kamera.py": 0.3,
    "tests/test_saetze_am_bild.py": 0.3,
    "tests/test_sprache.py": 0.3,
    "tests/test_testgeometrie.py": 0.3,
    "tests/test_a1342_halbe_datei.py": 0.2,
    "tests/test_a1384_ifc_material.py": 0.2,
    "tests/test_a1394_gruppen_rahmen.py": 0.2,
    "tests/test_a1403_alte_mappe.py": 0.2,
    "tests/test_assistent_werkzeuge.py": 0.2,
    "tests/test_auftrag.py": 0.2,
    "tests/test_auftragsbloecke.py": 0.2,
    "tests/test_backbone.py": 0.2,
    "tests/test_befund.py": 0.2,
    "tests/test_befunde_298.py": 0.2,
    "tests/test_bildlesen.py": 0.2,
    "tests/test_deckung_haus_347.py": 0.2,
    "tests/test_fenster_hinweis_im_ergebnis_a0291.py": 0.2,
    "tests/test_forschungsmodell_a0062.py": 0.2,
    "tests/test_grundlage_teilmenge_r56.py": 0.2,
    "tests/test_heimfehler_auf292.py": 0.2,
    "tests/test_ifc_bestellung.py": 0.2,
    "tests/test_ifc_stile.py": 0.2,
    "tests/test_ifc_terrain_r56.py": 0.2,
    "tests/test_kettenlauf_26august.py": 0.2,
    "tests/test_knoten_graph_sichern.py": 0.2,
    "tests/test_knoten_tafel.py": 0.2,
    "tests/test_licht_der_variante_340.py": 0.2,
    "tests/test_modell_ersetzen_mac.py": 0.2,
    "tests/test_n6_stimmung_der_variante.py": 0.2,
    "tests/test_nach322.py": 0.2,
    "tests/test_null_im_auftrag.py": 0.2,
    "tests/test_plan.py": 0.2,
    "tests/test_runde10_messschalter.py": 0.2,
    "tests/test_runde7_abholer.py": 0.2,
    "tests/test_runde9_lieferstatus.py": 0.2,
    "tests/test_runde9_mappe.py": 0.2,
    "tests/test_sammelnachprobe_230.py": 0.2,
    "tests/test_seams.py": 0.2,
    "tests/test_seedauswahl_umriss.py": 0.2,
    "tests/test_skizze_frisch_a0094.py": 0.2,
    "tests/test_standpunkt_vorgabe.py": 0.2,
    "tests/test_stil_qa.py": 0.2,
    "tests/test_umfeld.py": 0.2,
    "tests/test_variante_ohne_modell.py": 0.2,
    "tests/test_a0830_knoten_mappe.py": 0.1,
    "tests/test_a1347_qwen_rechenbar.py": 0.1,
    "tests/test_a1420_zuordnung.py": 0.1,
    "tests/test_abholen_cli.py": 0.1,
    "tests/test_abholen_drossel.py": 0.1,
    "tests/test_befunde_300.py": 0.1,
    "tests/test_befunde_301.py": 0.1,
    "tests/test_befunde_303.py": 0.1,
    "tests/test_befunde_309_310.py": 0.1,
    "tests/test_bildeingang_vorgabe_e138.py": 0.1,
    "tests/test_bildschreiben.py": 0.1,
    "tests/test_boden_bis_horizont_auf334.py": 0.1,
    "tests/test_bruecke.py": 0.1,
    "tests/test_deckungsgrad_wirkt_nur_abgeleitet.py": 0.1,
    "tests/test_demolauf12_befunde.py": 0.1,
    "tests/test_durchreichung_verarbeiter.py": 0.1,
    "tests/test_ebenen_e124.py": 0.1,
    "tests/test_eigene_quelle.py": 0.1,
    "tests/test_einbau.py": 0.1,
    "tests/test_einlass.py": 0.1,
    "tests/test_engstelle_a0065.py": 0.1,
    "tests/test_ergebnis_343.py": 0.1,
    "tests/test_fenster_baeume_346.py": 0.1,
    "tests/test_fenster_gehalten_346.py": 0.1,
    "tests/test_formbruecke.py": 0.1,
    "tests/test_formkandidaten.py": 0.1,
    "tests/test_freies_bild_e149.py": 0.1,
    "tests/test_glb_zusammenfuehren.py": 0.1,
    "tests/test_heimfehler_auf296.py": 0.1,
    "tests/test_hochachse.py": 0.1,
    "tests/test_homeworker_modus_und_umriss.py": 0.1,
    "tests/test_innenansicht.py": 0.1,
    "tests/test_innenlicht.py": 0.1,
    "tests/test_ipad_tafel.py": 0.1,
    "tests/test_kamerahoehe_341.py": 0.1,
    "tests/test_karte_freigeben.py": 0.1,
    "tests/test_knoten_kurztasten.py": 0.1,
    "tests/test_knoten_stimmung.py": 0.1,
    "tests/test_knotenweg.py": 0.1,
    "tests/test_kontext_splat.py": 0.1,
    "tests/test_kosmo_szene.py": 0.1,
    "tests/test_kosmovis_ui_gleichheit.py": 0.1,
    "tests/test_lexikon.py": 0.1,
    "tests/test_lora.py": 0.1,
    "tests/test_mac_demolauf_334.py": 0.1,
    "tests/test_macweg_varianten.py": 0.1,
    "tests/test_mappe_modell_abdruck.py": 0.1,
    "tests/test_maske.py": 0.1,
    "tests/test_masstreue_a0051.py": 0.1,
    "tests/test_masstreue_a0063_runde2.py": 0.1,
    "tests/test_messboden.py": 0.1,
    "tests/test_raeume.py": 0.1,
    "tests/test_rahmung_vor_render.py": 0.1,
    "tests/test_runde12_fuehrung.py": 0.1,
    "tests/test_schichten.py": 0.1,
    "tests/test_shift.py": 0.1,
    "tests/test_situationsmodell.py": 0.1,
    "tests/test_skizze_frisch_a0150.py": 0.1,
    "tests/test_speicher_riegel.py": 0.1,
    "tests/test_sprungordnung.py": 0.1,
    "tests/test_standpunkte.py": 0.1,
    "tests/test_studie_ersatzkalibrierung.py": 0.1,
    "tests/test_studie_standpunkte.py": 0.1,
    "tests/test_ui_befunde.py": 0.1,
    "tests/test_umriss.py": 0.1,
    "tests/test_vertrag_c17.py": 0.1,
    "tests/test_vier_nachproben_22_09_2026.py": 0.1,
    "tests/test_voll_ohne_klick.py": 0.1,
    "tests/test_werkzeuge.py": 0.1,
    "tests/test_zustellung_erste_zaehlt.py": 0.1,
    "tests/test_zwei_geraete.py": 0.1,
    "tests/test_zwischenspeicher.py": 0.1,
    "tests/test_a0269_mac_feinschliff.py": 0.0,
    "tests/test_a1197_z_oben.py": 0.0,
    "tests/test_a1228_ohne_mass.py": 0.0,
    "tests/test_a1371_ohne_netz.py": 0.0,
    "tests/test_a1385_ohne_fuehrung.py": 0.0,
    "tests/test_a1397_rahmen_z_oben.py": 0.0,
    "tests/test_abholer_puls.py": 0.0,
    "tests/test_antwort_cli.py": 0.0,
    "tests/test_augenhoehe.py": 0.0,
    "tests/test_ausgabeort.py": 0.0,
    "tests/test_b161_weg_a.py": 0.0,
    "tests/test_bauteilwaechter_naht.py": 0.0,
    "tests/test_bauwerksbox.py": 0.0,
    "tests/test_bedarf_grund_nie_leer.py": 0.0,
    "tests/test_befunde_314.py": 0.0,
    "tests/test_belichtung.py": 0.0,
    "tests/test_bestand_ohne_schrift.py": 0.0,
    "tests/test_beweisgalerie.py": 0.0,
    "tests/test_beweispaket.py": 0.0,
    "tests/test_bezug_und_rollwinkel.py": 0.0,
    "tests/test_bild_aufs_blatt.py": 0.0,
    "tests/test_bildeingang.py": 0.0,
    "tests/test_bildeingang_register.py": 0.0,
    "tests/test_bildvollstaendigkeit.py": 0.0,
    "tests/test_boden_naht_abend_auf336.py": 0.0,
    "tests/test_boden_wie_platte_auf335.py": 0.0,
    "tests/test_bodenabstand.py": 0.0,
    "tests/test_contracts.py": 0.0,
    "tests/test_controlnet_familie.py": 0.0,
    "tests/test_cpu_ist_gemessen.py": 0.0,
    "tests/test_deckelstudie.py": 0.0,
    "tests/test_deckung.py": 0.0,
    "tests/test_demolauf14_maskenweg_kommt_nicht_an.py": 0.0,
    "tests/test_doppelansicht.py": 0.0,
    "tests/test_drehung_normiert.py": 0.0,
    "tests/test_dritte_antwort_im_vertrag.py": 0.0,
    "tests/test_durchsichtiges_soll.py": 0.0,
    "tests/test_einbau_werkzeug_alter.py": 0.0,
    "tests/test_einbetter.py": 0.0,
    "tests/test_einzahl_bei_eins.py": 0.0,
    "tests/test_fenster_gehalten_v4.py": 0.0,
    "tests/test_forschung_ausnahme.py": 0.0,
    "tests/test_gate.py": 0.0,
    "tests/test_gegenprobe_328.py": 0.0,
    "tests/test_gegenprobe_330.py": 0.0,
    "tests/test_gelaende_befund.py": 0.0,
    "tests/test_gelaendeform.py": 0.0,
    "tests/test_gelaenderegel_wortgrenzen.py": 0.0,
    "tests/test_gelaendestand.py": 0.0,
    "tests/test_gelaendestand_nicht_geprueft.py": 0.0,
    "tests/test_geraetebuch.py": 0.0,
    "tests/test_geraeteweg.py": 0.0,
    "tests/test_glb_eingang_ohne_bbox.py": 0.0,
    "tests/test_glbbox.py": 0.0,
    "tests/test_glbbox_gelaenderegel_gemeinsam.py": 0.0,
    "tests/test_glbbox_instanzen.py": 0.0,
    "tests/test_grossansicht_bau.py": 0.0,
    "tests/test_habs_abdeckung.py": 0.0,
    "tests/test_hausanteil_l4_2.py": 0.0,
    "tests/test_heimfehler_auf297.py": 0.0,
    "tests/test_heimnetz_adresse.py": 0.0,
    "tests/test_himmel_zur_stimmung_auf333.py": 0.0,
    "tests/test_himmel_zustaendigkeit.py": 0.0,
    "tests/test_ifc_befund_folgen.py": 0.0,
    "tests/test_ifc_glb_filter.py": 0.0,
    "tests/test_importeur.py": 0.0,
    "tests/test_innenansicht_bestellweg.py": 0.0,
    "tests/test_ipad_gedaechtnis.py": 0.0,
    "tests/test_ipad_koppeln_naehe.py": 0.0,
    "tests/test_ipad_ueber_den_mac.py": 0.0,
    "tests/test_kamera_ausschnitt.py": 0.0,
    "tests/test_kameramodus_vorgabe.py": 0.0,
    "tests/test_kantenanteil_eichung.py": 0.0,
    "tests/test_kettenlauf_echt.py": 0.0,
    "tests/test_ki_modus_auf336.py": 0.0,
    "tests/test_knoten_bau.py": 0.0,
    "tests/test_knoten_blicke.py": 0.0,
    "tests/test_knoten_generalprobe_327.py": 0.0,
    "tests/test_knoten_neu_katalog.py": 0.0,
    "tests/test_knoten_skizze.py": 0.0,
    "tests/test_knotenfassung.py": 0.0,
    "tests/test_komposition.py": 0.0,
    "tests/test_komposition_naht.py": 0.0,
    "tests/test_komposition_produktivweg.py": 0.0,
    "tests/test_kontextmaske.py": 0.0,
    "tests/test_kontrast.py": 0.0,
    "tests/test_konversionstreue.py": 0.0,
    "tests/test_koppeln_gesperrt_kontrast_a0282.py": 0.0,
    "tests/test_kopplung.py": 0.0,
    "tests/test_kosmo_naht.py": 0.0,
    "tests/test_leere_szene.py": 0.0,
    "tests/test_lizenzquelle.py": 0.0,
    "tests/test_local_prepare.py": 0.0,
    "tests/test_mac_aktualisieren_neueste.py": 0.0,
    "tests/test_mac_claude_mcp.py": 0.0,
    "tests/test_mac_demolauf_331.py": 0.0,
    "tests/test_mac_demolauf_hang.py": 0.0,
    "tests/test_mac_glaskopf_a0156.py": 0.0,
    "tests/test_mac_identitaet_nach_update.py": 0.0,
    "tests/test_mac_katalog_0367.py": 0.0,
    "tests/test_mac_ki_bedienung.py": 0.0,
    "tests/test_mac_knoten_zuerst.py": 0.0,
    "tests/test_mac_knotenansicht_buendel.py": 0.0,
    "tests/test_mac_ohne_rechner.py": 0.0,
    "tests/test_mac_umzug.py": 0.0,
    "tests/test_massstab_verortung.py": 0.0,
    "tests/test_massstab_vor_render.py": 0.0,
    "tests/test_mcp_schemas.py": 0.0,
    "tests/test_modellstand.py": 0.0,
    "tests/test_modus_kommt_an.py": 0.0,
    "tests/test_modus_ohne_grundlagenbild.py": 0.0,
    "tests/test_n5_glas_bericht.py": 0.0,
    "tests/test_nach323.py": 0.0,
    "tests/test_naht_durchreichung.py": 0.0,
    "tests/test_negativ_prompt_lage.py": 0.0,
    "tests/test_neigung_nicht_gemessen.py": 0.0,
    "tests/test_notice.py": 0.0,
    "tests/test_oberflaeche_entwurf.py": 0.0,
    "tests/test_paarschwellen.py": 0.0,
    "tests/test_paarurteil_auskunft.py": 0.0,
    "tests/test_praesentation.py": 0.0,
    "tests/test_prompts.py": 0.0,
    "tests/test_pruefung_ohne_boden.py": 0.0,
    "tests/test_punktwolke_kein_splat.py": 0.0,
    "tests/test_rahmung.py": 0.0,
    "tests/test_rahmung_bauwerk.py": 0.0,
    "tests/test_rechnerwahl_kontrast_a0270.py": 0.0,
    "tests/test_regel_b_eingang.py": 0.0,
    "tests/test_render_umgebung.py": 0.0,
    "tests/test_richtung_nahe_null.py": 0.0,
    "tests/test_s7_wortlaut_345.py": 0.0,
    "tests/test_schritte_vorgabe.py": 0.0,
    "tests/test_sonne.py": 0.0,
    "tests/test_stimmung_preset.py": 0.0,
    "tests/test_stimmung_winter_morgen_a0064.py": 0.0,
    "tests/test_studie_innenansicht.py": 0.0,
    "tests/test_studie_nachbargebaeude.py": 0.0,
    "tests/test_studie_namensdeckung.py": 0.0,
    "tests/test_studie_paarmasse.py": 0.0,
    "tests/test_studie_richtungen.py": 0.0,
    "tests/test_torwaechter.py": 0.0,
    "tests/test_tote_kanten_zaehlung.py": 0.0,
    "tests/test_uebergabe.py": 0.0,
    "tests/test_umfeld_katalog.py": 0.0,
    "tests/test_umgebung_ausgeblendet.py": 0.0,
    "tests/test_umgebung_geglaettet.py": 0.0,
    "tests/test_union21.py": 0.0,
    "tests/test_varianten.py": 0.0,
    "tests/test_varianten_daumen.py": 0.0,
    "tests/test_varianten_nachgezogen_a0270.py": 0.0,
    "tests/test_varianten_voll_e143.py": 0.0,
    "tests/test_varianten_vorgabe_e126.py": 0.0,
    "tests/test_versionsnummer.py": 0.0,
    "tests/test_vertragsvorgaben.py": 0.0,
    "tests/test_voll_skizze_e153.py": 0.0,
    "tests/test_vom_render_a0093.py": 0.0,
    "tests/test_vorfuehrmappe_echt.py": 0.0,
}

#: Sekunden je Fall für eine Datei ohne Messwert: der Schnitt über alle gemessenen Dateien.
JE_FALL = 0.313

#: GESETZT, nicht gemessen: Sekunden eines Jobs vor der ersten Probe (Stand, Python, pip).
AUFTAKT = 45

#: Ab dieser Dauer eines Teils meldet der Schritt einen Hinweis.
HINWEIS_AB = 600


def _mal(funktion: ast.AST) -> int:
    """Wie oft ``parametrize`` eine Probe fährt, soweit die Werte als Liste dastehen."""
    zahl = 1
    for d in funktion.decorator_list:
        if (isinstance(d, ast.Call) and isinstance(d.func, ast.Attribute)
                and d.func.attr == "parametrize" and len(d.args) > 1
                and isinstance(d.args[1], (ast.List, ast.Tuple))):
            zahl *= max(1, len(d.args[1].elts))
    return zahl


def faelle(datei: Path) -> int:
    """Die Zahl der Fälle einer Probendatei, gelesen ohne sie auszuführen; mindestens 1."""
    try:
        baum = ast.parse(datei.read_bytes())
    except (SyntaxError, ValueError):
        return 1  # pytest meldet den Fehler in dem Teil, in dem die Datei liegt
    knoten = list(baum.body)
    for k in baum.body:
        if isinstance(k, ast.ClassDef) and k.name.startswith("Test"):
            knoten += k.body
    proben = (k for k in knoten
              if isinstance(k, (ast.FunctionDef, ast.AsyncFunctionDef)) and k.name.startswith("test"))
    return max(1, sum(_mal(k) for k in proben))


def gewicht(datei: str, wurzel: Path = WURZEL) -> float:
    """Gemessen, wenn die Datei in GEWICHTE steht; sonst aus der Zahl ihrer Fälle geschätzt."""
    if datei in GEWICHTE:
        return GEWICHTE[datei]
    return JE_FALL * faelle(wurzel / datei)


def _weiterwerfen(fehler: OSError) -> None:
    raise fehler


def probendateien(wurzel: Path = WURZEL) -> list[str]:
    """Alle Probendateien unter ``tests/``, in der Reihenfolge, in der pytest sie sammelt.

    Verborgene Ordner lässt pytest aus, also auch hier. Ein unlesbarer Ordner bricht ab,
    statt still ohne seine Dateien weiterzurechnen.
    """
    funde = []
    for ordner, unter, namen in os.walk(wurzel / "tests", onerror=_weiterwerfen):
        unter[:] = [u for u in unter if not u.startswith(".") and u != "__pycache__"]
        funde += [
            (Path(ordner) / n).relative_to(wurzel)
            for n in namen
            if fnmatch(n, "test_*.py") or fnmatch(n, "*_test.py")
        ]
    return [p.as_posix() for p in sorted(funde, key=lambda p: p.parts)]


def teile(von: int, wurzel: Path = WURZEL) -> list[list[str]]:
    """Die Aufteilung: Schwerste Datei zuerst, jeweils in den bisher leichtesten Teil."""
    dateien = probendateien(wurzel)
    faecher: list[set[str]] = [set() for _ in range(von)]
    last = [0.0] * von
    gewichte = {d: gewicht(d, wurzel) for d in dateien}
    for datei in sorted(dateien, key=lambda d: (-gewichte[d], d)):
        nr = min(range(von), key=lambda i: (last[i], i))
        faecher[nr].add(datei)
        last[nr] += gewichte[datei]
    return [[d for d in dateien if d in fach] for fach in faecher]


def wache(von: int, wurzel: Path = WURZEL) -> int:
    """Rot, wenn die Matrix der Prüfstrecke nicht genau die Teile 1 bis ``von`` nennt.

    Jeder Teil fragt das selbst: Die Proben, die die Aufteilung prüfen, liegen in einem der Teile,
    und gerade der könnte fehlen.
    """
    text = (wurzel / ".github" / "workflows" / "pruefung.yml").read_text(encoding="utf-8")
    listen = re.findall(r"^\s*teil:\s*\[([0-9, ]*)\]\s*$", text, re.M)
    if len(listen) == 1 and [t.strip() for t in listen[0].split(",")] == [str(n) for n in range(1, von + 1)]:
        return 0
    print(f"Die Matrix der Prüfstrecke nennt nicht genau die Teile 1 bis {von}: {listen}", file=sys.stderr)
    return 1


def hinweis(xml: str, sekunden: int) -> int:
    """Eine Zeile für GitHub, wenn der Teil samt Auftakt länger als zehn Minuten dauerte.

    Sie nennt die langsamsten Dateien ohne Messwert: die, die GEWICHTE nachtragen muss.
    Nie rot; die Zeit allein ist kein Fehler.
    """
    dauer = AUFTAKT + sekunden
    if dauer <= HINWEIS_AB:
        return 0
    zeiten: dict[str, float] = {}
    try:
        for fall in ET.parse(xml).iter("testcase"):
            datei = fall.get("file")
            if datei and datei not in GEWICHTE:
                zeiten[datei] = zeiten.get(datei, 0.0) + float(fall.get("time") or 0)
    except (OSError, ValueError, ET.ParseError):
        namen = "Zeiten je Datei nicht lesbar"
    else:
        langsam = sorted(zeiten.items(), key=lambda z: (-z[1], z[0]))[:5]
        namen = ", ".join(f"{d} {s:.0f} s" for d, s in langsam) or "keine"
    print(f"::warning::Dieser Teil dauerte rund {dauer} s, mehr als {HINWEIS_AB} s. "
          f"Langsamste Dateien ohne Messwert: {namen}")
    return 0


def main(argumente: list[str]) -> int:
    if len(argumente) == 3 and argumente[0] == "hinweis" and argumente[2].isdigit():
        return hinweis(argumente[1], int(argumente[2]))
    if len(argumente) == 2 and argumente[0] == "wache" and argumente[1].isdigit():
        return wache(int(argumente[1]))
    try:
        teil, von = (int(a) for a in argumente)
    except ValueError:
        teil = von = 0
    if not 1 <= teil <= von:
        print("Aufruf: proben_teil.py <teil> <von>, mit 1 <= teil <= von", file=sys.stderr)
        return 2
    dateien = teile(von)[teil - 1]
    if not dateien:
        # Eine leere Liste hiesse für pytest «alles»; das darf nie stillschweigend geschehen.
        print(f"Teil {teil} von {von} hätte keine Probendatei", file=sys.stderr)
        return 1
    print("\n".join(dateien))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
