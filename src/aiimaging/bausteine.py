"""Bausteine holen (A1206, A1229 Runde 2): Blender, IFC-Umgebung, Himmelsbilder, Texturen, Rhino-Leser.

Das Installationsskript ``packaging/linux/install-linux.sh`` enthält seit A1229 Runde 2 keinen
Netzbefehl mehr. ``install-linux.sh --bausteine`` ruft nur noch dieses Modul auf::

    "$ziel/bin/python" -I -m aiimaging.bausteine            # holen
    "$ziel/bin/python" -I -m aiimaging.bausteine --zeigen   # nur sagen, was fehlt; ohne Netz

«visbox --nur-bausteine» (A1341) ruft dasselbe ``main`` und fragt am Terminal vor dem Holen (A1365). Die Orte des Geholten stehen in ``umgebung.sh``;
``visbox`` liest sie bei jedem Start als Daten (``orte_lesen``) und führt die Datei nie aus.

Erlaubnisliste statt Sperrliste (Entscheid Steuerung 19.12.2026, nach G-A1229 R1):

* Geladen wird ausschliesslich aus der festen Tabelle ``DATEIEN`` unten (Adresse und SHA-256 je Datei).
  Es gibt keine Nahtstelle von aussen: keine Umgebungsvariable, keine Datei, kein Schalter ändert
  eine Adresse. Proben rufen die inneren Funktionen mit eigener Tabelle auf; ``main`` nie.
* Nur ``https`` und nur die Hosts in ``ABRUF_HOSTS``; geprüft vor dem Abruf und bei jeder Weiterleitung.
* Ein eigener ``OpenerDirector`` ohne Umgebungs-Proxy (``ProxyHandler({})``), ohne ``file:``, ``ftp:``
  und ``data:``, mit einer Weiterleitung nur auf denselben Host und dasselbe Schema.
* Einzige Ausnahme (A1238, Entscheid Steuerung): ein festes Paar, ``UMWEGE``. ambientCG leitet jede Textur
  von ``ambientcg.com`` einmal auf ``acg-download.struffelproductions.com`` weiter. Erlaubt ist genau diese eine
  Weiterleitung (https, Port 443, Pfad ``/file/ambientCG-Web/download/…`` und am Ende der Dateiname aus der
  Tabelle); danach folgt keine mehr. Keine allgemeine Erlaubnis, keine Wildcard; der Ziel-Host steht in
  keiner Host-Liste. Die Prüfsumme bleibt die einzige Vertrauensgrundlage und gilt unverändert.
* Keine Konfigurationsdatei wird gelesen (``.curlrc``, ``.wgetrc``, ``pip.conf``, ``.netrc``):
  urllib liest keine, und pip läuft für die IFC-Umgebung und den Rhino-Leser mit ``--isolated``, ``--require-hashes``,
  fester ``--index-url`` und einer Umgebung ohne Proxy- und ``PIP_*``-Variablen.
* Jede Datei wird unter ``<ziel>.teil`` geladen, gegen die Prüfsumme geprüft und erst dann unter
  ihrem Namen abgelegt; stimmt sie nicht, wird sie gelöscht, und der Baustein endet mit Fehler.

Ausgang: 0 fertig; 2 abgewiesen, bevor etwas angelegt wurde; 3 mindestens ein Baustein abgebrochen
(Satz je Baustein, ein neuer Lauf setzt fort); 130 Abbruch durch Signal (halbe Dateien entfernt).

Abbruch (A1239 Runde 2, Entscheid Steuerung nach G-A1239 M1): die Signalbehandler werfen nie. Sie setzen nur
eine Marke (das erste Signal gewinnt) und wecken, was gerade wartet (eine lesende Verbindung, einen
Kindprozess). Geprüft wird die Marke an sicheren Stellen (``_pruefe``): zwischen zwei Blöcken beim Laden, vor
und nach dem Umbenennen, zwischen zwei Einträgen beim Entpacken, vor und nach jedem Kindprozess, zwischen zwei
Bausteinen. Umbenennen und Aufräumen laufen in ``try/finally``; erst danach folgen Satz und Ausgang 130.

Abbruch sofort (A1249, Entscheid Steuerung nach G-A1239 R2 M4 und M5): jeder Netzaufruf (Namensauflösung,
Verbinden, TLS-Handschlag, Senden, Lesen) läuft in kurzen Versuchen von höchstens ``VERSUCH_S`` und prüft nach
jedem Versuch die Marke; die Frist eines Aufrufs (``FRIST_S``) bleibt dieselbe. Ab dem ersten Signal sind HUP,
INT und TERM ignoriert, bis aufgeräumt ist; danach endet ein weiteres Signal den Prozess ausdrücklich mit 130
(``_spaet``), nie über den Standard-Handler. Der Weckfaden hält nur noch Kindprozesse an.
"""
from __future__ import annotations

import argparse
import atexit
import contextlib
import ctypes
import dataclasses
import errno
import filecmp
import fcntl
import hashlib
import http.client
import importlib.util
import json
import os
import platform
import re
import secrets
import select
import shlex
import shutil
import signal
import socket
import ssl
import stat
import subprocess
import sys
import sysconfig
import tarfile
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile
import zlib
from dataclasses import dataclass
from pathlib import Path, PurePosixPath


@dataclass(frozen=True)
class Baustein:
    schluessel: str
    name: str
    fassung: str
    lizenz: str
    zustand: str      # geholt: Visbox holt ihn mit --bausteine; verlangt: der Nutzer holt ihn
    bezug: str
    satz: str


@dataclass(frozen=True)
class Datei:
    schluessel: str
    datei: str
    adresse: str
    sha256: str
    name: str
    groesse: int = 0   # erwartete Grösse in Bytes (A1240); 0 heisst: keine Angabe, es gilt MAX_DATEI


ORDNUNG = ("blender", "ifc", "himmel", "material", "rhino", "umfeld", "sprache")
GEHOLT = ("blender", "ifc", "himmel", "material", "rhino")

#: Die einzigen Hosts, von denen dieses Modul selbst lädt (``DATEIEN``). pip lädt die IFC-Umgebung und den Rhino-Leser vom
#: Standard-Paketindex (``PIP_INDEX``); dessen Host steht in ``ERLAUBTE_HOSTS``.
ABRUF_HOSTS = frozenset({"download.blender.org", "dl.polyhaven.org", "ambientcg.com"})
#: Jeder Host, den Visbox für die Bausteine nennt oder abruft (Abruf, Bezugsort), Entscheid Steuerung
#: 19.12.2026 13:05 UTC; die Probe ``tests/test_a1178_linux_paket.py`` führt dieselbe Liste.
ERLAUBTE_HOSTS = frozenset({
    "download.blender.org", "www.blender.org", "pypi.org", "polyhaven.com", "dl.polyhaven.org",
    "ambientcg.com", "ollama.com",
})


@dataclass(frozen=True)
class Umweg:
    """Ein erlaubtes Paar: von genau diesem Host und Port genau einmal auf genau diesen Host und Port weiter."""
    von: str
    von_port: int
    nach: str
    nach_port: int
    pfad: str                 #: Anfang des Pfads am Ziel, mit Schrägstrich am Ende
    schema: str = "https"


#: Die einzige erlaubte Weiterleitung auf einen anderen Host (A1238). Proben reichen eine eigene Tabelle
#: (``http``, lokale Ports) an ``oeffner`` und ``lade`` durch; ``main`` kennt nur diese.
UMWEGE = (Umweg(von="ambientcg.com", von_port=443, nach="acg-download.struffelproductions.com", nach_port=443,
                pfad="/file/ambientCG-Web/download/"),)
PIP_INDEX = "https://pypi.org/simple"
#: Was pip für die IFC-Umgebung lädt: die Summe der zehn Wheels aus ``IFC_ANFORDERUNGEN`` für Python 3.12, wie der
#: Paketindex sie am 22.12.2026 nennt. Nur für die Ansage vor dem Abruf (A1341); geprüft wird je Wheel die Prüfsumme.
IFC_GROESSE = 64_056_484
#: Dasselbe für den Rhino-Leser (A1365): das grössere der zwei Wheels aus ``RHINO_ANFORDERUNGEN``.
RHINO_GROESSE = 3_885_728
FRIST_S = 60.0
#: Längste Dauer eines einzelnen Versuchs eines Netzaufrufs (A1249). Danach prüft die Schleife die Abbruchmarke und
#: versucht es weiter, bis die Frist des Aufrufs (``FRIST_S``) abgelaufen ist: Strg+C wirkt so auch im
#: Verbindungsaufbau und bei einem tröpfelnden Server innert einer Sekunde.
VERSUCH_S = 0.25
MIN_FREI = 2 * 1024 * 1024 * 1024
MAX_KARTE = 200 * 1024 * 1024
#: Harte Obergrenze für jede geladene Datei, wenn ein Aufruf keine Grösse nennt (A1240); die echte Tabelle nennt
#: für jede Zeile die gemessene Grösse. Blender 5.2.2 ist mit 383 MB die grösste Datei.
MAX_DATEI = 1024 * 1024 * 1024
LESEPUFFER = 1 << 20
KARTEN = ("Color", "Roughness", "NormalGL", "Displacement", "AmbientOcclusion")
KARTEN_PFLICHT = ("Color", "Roughness", "Displacement")   # wie materialwahl.KARTEN_PFLICHT
SATZ_NEU = "Nächster Schritt: Netz und freien Platz prüfen und «visbox --nur-bausteine» erneut starten (Fertiges bleibt, ein neuer Lauf setzt fort). Stimmt die Prüfsumme auch dann nicht, hat die Quelle die Datei geändert: nichts davon verwenden und es melden."

# Tabelle. Fassung, Prüfsumme, Lizenz und Bezugsort stehen nur hier (und, für die IFC-Umgebung, in ihrer
# Anforderungsliste); HINWEIS-LIZENZEN.txt führt dieselben Bausteine.

BAUSTEINE = (
    Baustein('blender', 'Blender', '5.2.2', 'GPL-3.0-or-later (Binär-Release), nur als eigener Prozess', 'geholt', 'https://www.blender.org/download/', 'Blender 5.2.2 (rund 380 MB) von download.blender.org laden und entpacken.'),
    Baustein('ifc', 'IFC-Umgebung', 'IfcOpenShell 0.8.5', 'LGPL-3.0-or-later (das Wheel bindet CGAL, GPL-3.0-or-later, ein), nur im eigenen Environment', 'geholt', 'https://pypi.org/project/ifcopenshell/0.8.5/', 'IfcOpenShell 0.8.5 mit trimesh in einer eigenen Umgebung anlegen (fertige Wheels vom Paketindex, jedes mit Prüfsumme).'),
    Baustein('himmel', 'Himmelsbilder', '8 Vorgabe-Himmel in 2k und 4k (Poly Haven, Stand 22.12.2026)', 'CC0-1.0', 'geholt', 'https://polyhaven.com/hdris', 'Acht Himmelsbilder von Poly Haven laden, je in 2k (Vorschau) und 4k (volles Bild).'),
    Baustein('material', 'Texturen', '11 Materialien in 1K-JPG und 2K-JPG (ambientCG, Stand 22.12.2026)', 'CC0-1.0', 'geholt', 'https://ambientcg.com', 'Elf Materialien von ambientCG laden, je in 1K (Vorschau) und 2K (volles Bild), und die Karten ablegen.'),
    Baustein('rhino', 'Rhino-Leser', 'rhino3dm 9.2.0', 'MIT', 'geholt', 'https://pypi.org/project/rhino3dm/9.2.0/', 'rhino3dm 9.2.0 in einer eigenen Umgebung anlegen (ein fertiges Wheel vom Paketindex, mit Prüfsumme).'),
    Baustein('umfeld', 'Umfeld-Modelle', 'Poly Haven (Bäume, Büsche, Asphalt), Kenney Car Kit 3.1, ambientCG Grass004', 'CC0-1.0', 'verlangt', 'https://polyhaven.com/models', 'Bäume, Büsche, Autos, Gras und Asphalt lädt Visbox beim ersten Umfeld-Knoten selbst, mit Prüfsumme, in den Ordner AIIMAGING_UMFELD_ORDNER; das Skript holt sie nicht, weil die feste Adresse des Kenney-Pakets seit dem 19.12.2026 kein Zip mehr liefert und Poly Haven nur MD5 nennt.'),
    Baustein('sprache', 'Sprachmodell', 'qwen3:14b über Ollama', 'Apache-2.0 (qwen3:14b), MIT (Ollama)', 'verlangt', 'https://ollama.com/download', 'Das Sprachmodell für «Lot» (rund 9 GB) holt das Skript nicht: Ollama von ollama.com installieren (eigenes Programm, eigener Dienst) und danach «ollama pull qwen3:14b» ausführen.'),
)

DATEIEN = (
    Datei('blender', 'blender-5.2.2-linux-x64.tar.xz', 'https://download.blender.org/release/Blender5.2/blender-5.2.2-linux-x64.tar.xz', '84098912789dc450e95697c4184fb8a90acbe5111c2ba4aede3fecb57806a168', 'blender-5.2.2', 383295504),
    Datei('himmel', 'morgen__kloppenheim_06_puresky_2k.hdr', 'https://dl.polyhaven.org/file/ph-assets/HDRIs/hdr/2k/kloppenheim_06_puresky_2k.hdr', '99451201586489ef3288c97bfac2a2ac232a5491c51a1faf0ec8ea39f3ccd533', 'morgen', 4434394),
    Datei('himmel', 'mittag__kloofendal_43d_clear_puresky_2k.hdr', 'https://dl.polyhaven.org/file/ph-assets/HDRIs/hdr/2k/kloofendal_43d_clear_puresky_2k.hdr', '462a3cc63bfcd9fe0299137a0f33f4ade84e237f4cb6115fe46f5ab400693fe6', 'mittag', 4624289),
    Datei('himmel', 'abend__belfast_sunset_puresky_2k.hdr', 'https://dl.polyhaven.org/file/ph-assets/HDRIs/hdr/2k/belfast_sunset_puresky_2k.hdr', '273003109ca1cfb798ce6b96e09ac8440f763d0ef0c376bbe77492613540b4a3', 'abend', 4563204),
    Datei('himmel', 'blaue-stunde__qwantani_dusk_2_puresky_2k.hdr', 'https://dl.polyhaven.org/file/ph-assets/HDRIs/hdr/2k/qwantani_dusk_2_puresky_2k.hdr', '440d1b5d29c79bea0985a13777642df6829e80399602a9d5f39bc20203ae6d1b', 'blaue-stunde', 4612798),
    Datei('himmel', 'bedeckt__overcast_soil_puresky_2k.hdr', 'https://dl.polyhaven.org/file/ph-assets/HDRIs/hdr/2k/overcast_soil_puresky_2k.hdr', '5414e1ac0c35e451d28595b2a2cba05e2ca301fdeb755b0a469408443093dafc', 'bedeckt', 4568000),
    Datei('himmel', 'nebel__kloofendal_misty_morning_puresky_2k.hdr', 'https://dl.polyhaven.org/file/ph-assets/HDRIs/hdr/2k/kloofendal_misty_morning_puresky_2k.hdr', 'a59683cd08861fb18d69ee8f3938f50ec81c6feda5381e8b8576f340d5a25bb1', 'nebel', 2958072),
    Datei('himmel', 'winter__snow_field_2k.hdr', 'https://dl.polyhaven.org/file/ph-assets/HDRIs/hdr/2k/snow_field_2k.hdr', 'b805424b9703b826cf86b9b35a3935ee1fcd824af0b15b50654df028fe68780d', 'winter', 5428008),
    Datei('himmel', 'weiss__white_studio_06_2k.hdr', 'https://dl.polyhaven.org/file/ph-assets/HDRIs/hdr/2k/white_studio_06_2k.hdr', 'bc09cfa14109c988379eda025c99d2fe83552511d8a4dd7a78289ecc0f2a6f30', 'weiss', 5567699),
    Datei('himmel', 'morgen__kloppenheim_06_puresky_4k.hdr', 'https://dl.polyhaven.org/file/ph-assets/HDRIs/hdr/4k/kloppenheim_06_puresky_4k.hdr', '1bebd7cbbfb5c48a642f03d93bffbabb2c42d0b109061f37a72259d1cbdb3053', 'morgen', 17385661),
    Datei('himmel', 'mittag__kloofendal_43d_clear_puresky_4k.hdr', 'https://dl.polyhaven.org/file/ph-assets/HDRIs/hdr/4k/kloofendal_43d_clear_puresky_4k.hdr', '1f92cbf17e46659ff37c9770d065280da226896b0f56091c4c1fca071da7fbeb', 'mittag', 18429221),
    Datei('himmel', 'abend__belfast_sunset_puresky_4k.hdr', 'https://dl.polyhaven.org/file/ph-assets/HDRIs/hdr/4k/belfast_sunset_puresky_4k.hdr', 'cafc52b99ce15d84bd039826a0333f5ab0259d8c1f4feb2f7faf5fafa039108a', 'abend', 17420114),
    Datei('himmel', 'blaue-stunde__qwantani_dusk_2_puresky_4k.hdr', 'https://dl.polyhaven.org/file/ph-assets/HDRIs/hdr/4k/qwantani_dusk_2_puresky_4k.hdr', 'dbe5f750e4753f51ef8d178553318ad8550035cac0ce5cfab058e76cf8f021d2', 'blaue-stunde', 17976514),
    Datei('himmel', 'bedeckt__overcast_soil_puresky_4k.hdr', 'https://dl.polyhaven.org/file/ph-assets/HDRIs/hdr/4k/overcast_soil_puresky_4k.hdr', '717958e9dfd092fcead82ff4691f3d615088803dd1888bb638ba948669021140', 'bedeckt', 16949123),
    Datei('himmel', 'nebel__kloofendal_misty_morning_puresky_4k.hdr', 'https://dl.polyhaven.org/file/ph-assets/HDRIs/hdr/4k/kloofendal_misty_morning_puresky_4k.hdr', '604aa1d0db357a0a786b85047f0e29f73e262afc9da13b79262d9ab5e71e7307', 'nebel', 12659983),
    Datei('himmel', 'winter__snow_field_4k.hdr', 'https://dl.polyhaven.org/file/ph-assets/HDRIs/hdr/4k/snow_field_4k.hdr', 'a0996251139473e919c53190017661e78061dcf8b82e324f856f6b880d02d757', 'winter', 22449870),
    Datei('himmel', 'weiss__white_studio_06_4k.hdr', 'https://dl.polyhaven.org/file/ph-assets/HDRIs/hdr/4k/white_studio_06_4k.hdr', '191a32544a6105e73f0314464db7daf1c71722252a19a45d6dcab54a10612af4', 'weiss', 23933453),
    Datei('material', 'Concrete037_1K-JPG.zip', 'https://ambientcg.com/get?file=Concrete037_1K-JPG.zip', 'fc852504651b764b586636e1239a03d061fab0796c6dc33639f6bfd6caecc7f7', 'sichtbeton-sandgestrahlt', 10341837),
    Datei('material', 'Concrete002_1K-JPG.zip', 'https://ambientcg.com/get?file=Concrete002_1K-JPG.zip', '625d804cc77136532e4211dd92ac62fc43459bbf2abb5749014d351ecb24b905', 'sichtbeton-schalungsglatt', 4165925),
    Datei('material', 'Wood096_1K-JPG.zip', 'https://ambientcg.com/get?file=Wood096_1K-JPG.zip', '3aa0d5cddd866f5993c03a1a9bb036c1f7e82695cdf40f765cbea9faf91684ef', 'fichte', 5358165),
    Datei('material', 'Bricks101_1K-JPG.zip', 'https://ambientcg.com/get?file=Bricks101_1K-JPG.zip', '0de30f3f5e78086a6b475c38b138ae116945eb61144b51aea1e892deb9233199', 'backstein', 7820813),
    Datei('material', 'Bricks054_1K-JPG.zip', 'https://ambientcg.com/get?file=Bricks054_1K-JPG.zip', '0477cfdf106190768b599ef92f408f585cf8be98c756f331916a29cd1fc29558', 'klinker', 8173230),
    Datei('material', 'Rock004_1K-JPG.zip', 'https://ambientcg.com/get?file=Rock004_1K-JPG.zip', '92b65e63d69eddab1be06de52b9f20e1d907f1b04033f1fa94264a499fd8be7d', 'sandstein', 9152146),
    Datei('material', 'Ground104_1K-JPG.zip', 'https://ambientcg.com/get?file=Ground104_1K-JPG.zip', 'bf8d7c4522963da37d6e8defaa1d0a84dbbe3667c857d56cd70ffb844f640486', 'stampflehm', 9758643),
    Datei('material', 'Plaster002_1K-JPG.zip', 'https://ambientcg.com/get?file=Plaster002_1K-JPG.zip', '99d88bd74b8b764eb376f5bb52b5c4a432ff13b989e72882be517c9b2fa13a03', 'verputz-weiss-glatt', 7519098),
    Datei('material', 'Plaster003_1K-JPG.zip', 'https://ambientcg.com/get?file=Plaster003_1K-JPG.zip', '3a47249643273c82c53d8d31c9caef43aec940a4c926cf0c74858a8e96631bf1', 'verputz-weiss-rau', 7879772),
    Datei('material', 'Planks021_1K-JPG.zip', 'https://ambientcg.com/get?file=Planks021_1K-JPG.zip', '9a593ffe4194132bd8c881558b47107f2c3c739018bbdad12fca5d877c90746a', 'holzlattung-fichte', 7052612),
    Datei('material', 'Wood090A_1K-JPG.zip', 'https://ambientcg.com/get?file=Wood090A_1K-JPG.zip', 'bb01c66af32d6b189aea56d6c4e533555038032c335f784241adca656138e245', 'dreischichtplatte', 4606245),
    Datei('material', 'Concrete037_2K-JPG.zip', 'https://ambientcg.com/get?file=Concrete037_2K-JPG.zip', '4f4fe9e6609f691f57ad470a1206eb37233ad58abc71e27e4df0f1f9b107d8ee', 'sichtbeton-sandgestrahlt', 36025227),
    Datei('material', 'Concrete002_2K-JPG.zip', 'https://ambientcg.com/get?file=Concrete002_2K-JPG.zip', 'f87262ab70a0862ada35b2b6390a9b2a62c83c4ac8b223c0b2d7b3e4c22076e0', 'sichtbeton-schalungsglatt', 11724528),
    Datei('material', 'Wood096_2K-JPG.zip', 'https://ambientcg.com/get?file=Wood096_2K-JPG.zip', '2082aa6b88ed87e3d056970249e0bb2785e76e80e680f4f9351385969fed7d9d', 'fichte', 19620619),
    Datei('material', 'Bricks101_2K-JPG.zip', 'https://ambientcg.com/get?file=Bricks101_2K-JPG.zip', '274f9ffee6b30228717a9957d0db299b52344508a247dce3e62201445d26e2ba', 'backstein', 26589822),
    Datei('material', 'Bricks054_2K-JPG.zip', 'https://ambientcg.com/get?file=Bricks054_2K-JPG.zip', 'ff3361f036c4f8714c2253dfc5fc6bb1b68b5fadc4d8e1342254387fbd71dbbc', 'klinker', 27745852),
    Datei('material', 'Rock004_2K-JPG.zip', 'https://ambientcg.com/get?file=Rock004_2K-JPG.zip', 'a51dd2d1af85db03e29671f3c70784270f1ee9e0a9fa84f958ee6fba71007354', 'sandstein', 29125502),
    Datei('material', 'Ground104_2K-JPG.zip', 'https://ambientcg.com/get?file=Ground104_2K-JPG.zip', 'b2b8a8ed41edf6b76569d998f8034a2244fac2be1c43a9b4e507d48ecfaf8e73', 'stampflehm', 34413602),
    Datei('material', 'Plaster002_2K-JPG.zip', 'https://ambientcg.com/get?file=Plaster002_2K-JPG.zip', 'c364e72a39ea894c6455cdb2c6b584f9b94f90cd48286578427acd1be0cd489f', 'verputz-weiss-glatt', 25963880),
    Datei('material', 'Plaster003_2K-JPG.zip', 'https://ambientcg.com/get?file=Plaster003_2K-JPG.zip', '7088106ca868dab12f702c1bac8dc012f445f572a3e02d5377b42ed497be1fd8', 'verputz-weiss-rau', 28188021),
    Datei('material', 'Planks021_2K-JPG.zip', 'https://ambientcg.com/get?file=Planks021_2K-JPG.zip', '1144764c2d14b55f7f65d21c50febeaf68ae873a7d6bfcaeffa62eaaf3552735', 'holzlattung-fichte', 24271542),
    Datei('material', 'Wood090A_2K-JPG.zip', 'https://ambientcg.com/get?file=Wood090A_2K-JPG.zip', '4e12abb55ef36843ace29ae0211f2c90b49625cdbf6e2f43210b226bde2dc205', 'dreischichtplatte', 16878767),
)

#: Je Paket zuerst die Wheels für Linux x86_64, danach die für macOS arm64, beide nach Python-Fassung (3.11, 3.12, …); welches
#: wozu gehört, steht in ``tests/test_a1582_python_fassungen.py``. shapely gibt es schon für 3.15, die übrigen nicht (A1582).
IFC_ANFORDERUNGEN = """\
ifcopenshell==0.8.5 \
    --hash=sha256:612e955ab0975bbc4134fe26c4c36d71a12525fd5c4b391573e6df3cd81713ec \
    --hash=sha256:dd154b121815e25bc4890f030bf2bdd8d99b059448e0d1205ac81388a3d321f4 \
    --hash=sha256:c03c47abbfd0afddcbc91b510d984d7c017a222877460da5e0a6496d89f185e4 \
    --hash=sha256:15b488347efce0d7f5ab5b6d5561cf30428353b6ee8c7c8a53724f4b10ad4ac6 \
    --hash=sha256:7dba9a0348600bd59ceb9222333e493b9b1c49fc69251a73bc707e77a445007d \
    --hash=sha256:89e60dbe8ea7014174ab332b6caad25465c446c118a896435f594ab24602a10a \
    --hash=sha256:9444ed9b924eaa76037653c56261098846bffa2f4732eefa8b83687163addecd \
    --hash=sha256:8cf1f7fd49367aeba75eb56682f1454b2f353a979c6111a165bc05bc62148600
shapely==2.2.0 \
    --hash=sha256:5d61088e2ef71dafad0dd4fae8a521cc1f20da4a89d3096bab5b3260b39b3052 \
    --hash=sha256:650a5f4d8a8e3c96982079d8c99b6ddbe6602bbd1e34c75c2b95dbc0d28ac997 \
    --hash=sha256:f340e7f99aaee3df5acd6b247cddf723051a7c93d1e1ef09025b80d84e4c0ded \
    --hash=sha256:74f4313af38d6e49ea83532d6cedfb4fe5e6c5485d7c40202bd61b19d6ff09bf \
    --hash=sha256:fdb599ec540cea5b635ac47bf24fca4cdfd1c39730ffc0b6cf0d2666b0dd9a33 \
    --hash=sha256:7c0b262116bb75b86751440b42e19673911bc0a8f0d5ce723ce294c3d6e4d5c0 \
    --hash=sha256:c36ccbff5c3374c349c370bfdac22c7676b268b4a707c98e9031f498965aa02d \
    --hash=sha256:d75957716368f919c63016dae1977a0d007e15f06861cd178701edb91b08d2b0 \
    --hash=sha256:0a63e6b68ec785ef3aae3935c4aa9fb8edccced94e23c79d5d85276442c60859 \
    --hash=sha256:556f20346a7d96fefbb71b74640d84ca14041703d60f0d2ff47b29d9b3e0093d
numpy==2.4.6 \
    --hash=sha256:89cd468399cfd2504718f0ba50e410dca55a170b61a02ad92bb18c8a65186e93 \
    --hash=sha256:90f9849678c75fe7afa2d348ac842c168b0a4d3d61919687216dfc547976d853 \
    --hash=sha256:a7830bab239b79cda9c08c2da014761cafb48da6150e1da17ac06283f43b6089 \
    --hash=sha256:a2c306dea656c12c68f51f4cea133cbe78ca7435eb28c735eac1d3ebe73be6e8 \
    --hash=sha256:110f8b71aacb688ec69062bb7f6938a0f8acb01b7c1c4beb453c65b6d234584d \
    --hash=sha256:4cfe66903cc32a9921a6733d96b19bb6abf310397581bbad89c228f5abaf0ee8 \
    --hash=sha256:ebfb099f8dcf083deef3ac1ca4c1503f387cf76296fcb3816b66f5ecb5f54fdb \
    --hash=sha256:3213d622a0283a39a93d188f3cf72b26862df52fbb4ca3697f51705016523d41 \
    --hash=sha256:bf162abab1c1a736333192707cef898e735a5ca00f38f27eeedf44b39d9e85eb \
    --hash=sha256:043191bfa8eab18c776647b62723ac9dddece59743b13f49b2016094129c2b3f \
    --hash=sha256:38efbc8de75c7a0fc1ac190162d892787f3f47b57cc291231aafee36b80982b7 \
    --hash=sha256:d581b735e177fdcdce6fed8e7e8880a3fb6ee4e3653a3ac6af01c6f4c03effc5
isodate==0.7.2 \
    --hash=sha256:28009937d8031054830160fce6d409ed342816b543597cece116d966c6d99e15
python-dateutil==4.0.0 \
    --hash=sha256:a5e246f79eb80475e691bf93862cead98decd8a498cf53ba0516fcdc0f50dc1c
tzdata==2026.6 \
    --hash=sha256:0a10eec6e13ef16b627fabed9a5f2ba61a62b1c67f327305f4e7e412a70b4aec
six==1.17.0 \
    --hash=sha256:4721f391ed90541fddacab5acf947aa0d3dc7d27b2e1e8eda2be8970586c3274
lark==1.3.1 \
    --hash=sha256:c629b661023a014c37da873b4ff58a817398d12635d3bbb2c5a03be7fe5d1e12
typing-extensions==4.16.0 \
    --hash=sha256:481caa481374e813c1b176ada14e97f1f67a4539ce9cfeb3f350d78d6370c2e8
trimesh==5.2.5 \
    --hash=sha256:4e0bc8cfa393a2367d3a08a442f9f41e2de36537cb9f258ce7d7cba2d523f503
"""

#: Der Rhino-Leser (A1365): zuerst das Wheel für Python 3.11, dann das für Python ab 3.12 (stabile Schnittstelle).
RHINO_ANFORDERUNGEN = """\
rhino3dm==9.2.0 \
    --hash=sha256:600704a2afb84f71c733b6f1247fb09b074c03eee3f438b078218e16b43d839e \
    --hash=sha256:644ee2ef8f10102368432eee8a3590fe074e0a391cc54a237ad1632085a3a1d4
"""

#: Ausgang 0, wenn eines der zwei Wheels zu diesem Python passt; das zweite passt nicht zur Bauart ohne GIL.
RHINO_PYTHON = ("import sys, sysconfig; sys.exit(not (sys.implementation.name == 'cpython' and sys.version_info >= (3, 11) "
                "and not sysconfig.get_config_var('Py_GIL_DISABLED')))")


#: Die Python-Fassungen, für die es jedes Paket aus ``IFC_ANFORDERUNGEN`` als fertiges Wheel gibt (A1582).
IFC_FASSUNGEN = ("3.11", "3.12", "3.13", "3.14")
#: Gibt nichts aus, wenn die Wheels zu diesem Python passen, sonst seinen Namen («Python 3.15», «Python 3.14 ohne GIL»).
IFC_PYTHON = ("import sys, sysconfig; n = sys.implementation.name; f = '%d.%d' % sys.version_info[:2]; "
              "o = bool(sysconfig.get_config_var('Py_GIL_DISABLED')); print('' if n == 'cpython' and not o and f in "
              f"{IFC_FASSUNGEN} else {{'cpython': 'Python', 'pypy': 'PyPy'}}.get(n, n) + ' ' + f + ' ohne GIL' * o)")


class Fehler(Exception):
    """Ein Baustein ist gescheitert; der Text ist der Satz für den Bericht.

    ``schritt`` steht an der Stelle von ``SATZ_NEU``, wo ein neuer Lauf allein nichts ändert (A1365)."""

    def __init__(self, satz: str, schritt: str = ""):
        super().__init__(satz)
        self.schritt = schritt


class Abgewiesen(Exception):
    """Abgewiesen, bevor etwas angelegt wurde (Ausgang 2)."""


# --------------------------------------------------------------------------- Abruf

_STANDARDPORT = {"https": 443, "http": 80}


def _port(t: urllib.parse.SplitResult) -> int | None:
    """Der Port der Adresse; ohne Angabe der Standardport des Schemas. ``ValueError`` bei unlesbarem Port."""
    return t.port or _STANDARDPORT.get(t.scheme)


def _pfad_ok(pfad: str, anfang: str, datei: str) -> bool:
    """Der Pfad beginnt mit ``anfang`` und endet mit ``datei``; dazwischen nur einfache Ordnernamen (kein ``..``,
    keine Kodierung, kein leerer Teil, kein Strichpunkt)."""
    if not pfad.startswith(anfang):
        return False
    teile = pfad[len(anfang):].split("/")
    return all(t not in ("", ".", "..") and all(c.isascii() and (c.isalnum() or c in "._-") for c in t)
               for t in teile) and teile[-1] == datei


def umweg_erlaubt(start: str, ziel: str, umwege: tuple = UMWEGE) -> bool:
    """Ob die Weiterleitung von ``start`` auf ``ziel`` genau ein Paar aus ``umwege`` ist (A1238).

    Quelle und Ziel stimmen in Schema, Host und Port mit dem Paar überein (Host genau, nicht als Anfang oder
    Endung), ohne Benutzerteil; die Quelle nennt genau einen Dateinamen (``?file=``); das Ziel hat keine Abfrage
    und kein Fragment, und sein Pfad beginnt mit dem Pfadanfang des Paars und endet mit diesem Dateinamen.
    Jede andere Adresse, auch eine nicht lesbare, ist abgelehnt; die Funktion wirft nie."""
    try:
        s, z = urllib.parse.urlsplit(start), urllib.parse.urlsplit(ziel)
        s_port, z_port = _port(s), _port(z)
    except ValueError:
        return False
    if not (start.isascii() and ziel.isascii()) or any(ord(c) <= 32 or ord(c) in (92, 127) for c in start + ziel):
        return False   # fremde Zeichen, Leerraum, Steuerzeichen, Rückwärts-Schrägstrich
    if any(t.username is not None or t.password is not None for t in (s, z)) or z.query or z.fragment:
        return False
    dateien = urllib.parse.parse_qs(s.query, keep_blank_values=True).get("file", [])
    if len(dateien) != 1 or not name_ok(dateien[0]):
        return False
    datei = dateien[0]
    for u in umwege:
        if (s.scheme, s.hostname, s_port) != (u.schema, u.von, u.von_port):
            continue
        if (z.scheme, z.hostname, z_port) != (u.schema, u.nach, u.nach_port):
            continue
        if not _pfad_ok(z.path, u.pfad, datei):
            continue
        return True
    return False


class _NurGleicherHost(urllib.request.HTTPRedirectHandler):
    """Weiterleitung nur auf dasselbe Schema, denselben Host und denselben Port, höchstens fünfmal.

    Einzige Ausnahme: als allererste Weiterleitung eines Abrufs ein Paar aus ``umwege`` (A1238). Nach diesem Umweg
    folgt keine Weiterleitung mehr, auch keine auf denselben Host."""

    max_redirections = 5

    def __init__(self, umwege: tuple = UMWEGE):
        self.umwege = tuple(umwege)

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        alt = urllib.parse.urlsplit(req.full_url)
        neu_url = urllib.parse.urljoin(req.full_url, newurl)
        try:
            neu = urllib.parse.urlsplit(neu_url)
            gleich = (neu.scheme, neu.hostname, neu.port) == (alt.scheme, alt.hostname, alt.port) \
                and not (neu.username or neu.password)
        except ValueError:
            gleich = False
        erste = not getattr(req, "_weitergeleitet", False)
        nach_umweg = getattr(req, "_nach_umweg", False)
        if nach_umweg or not (gleich or (erste and umweg_erlaubt(req.full_url, neu_url, self.umwege))):
            raise urllib.error.HTTPError(req.full_url, code, "Weiterleitung auf einen anderen Host abgelehnt",
                                         headers, fp)
        neu_anfrage = super().redirect_request(req, fp, code, msg, headers, newurl)
        if neu_anfrage is not None:
            neu_anfrage._weitergeleitet = True
            neu_anfrage._nach_umweg = not gleich
        return neu_anfrage


def _versuche(tun, frist: float):
    """Einen Netzaufruf in kurzen Versuchen wiederholen (A1249): der Socket wartet je Versuch höchstens
    ``VERSUCH_S``; nach jedem Versuch wird die Marke geprüft (``_pruefe``). Erst wenn die ganze Frist ohne
    Ergebnis verstrichen ist, gilt der Aufruf als abgelaufen (``TimeoutError`` wie bisher)."""
    ende = time.monotonic() + frist
    while True:
        _pruefe()
        try:
            return tun()
        except TimeoutError:
            if time.monotonic() >= ende:
                raise TimeoutError("timed out") from None


class _KurzSocket(socket.socket):
    """Ein Socket, dessen Lesen und Senden in kurzen Versuchen läuft (A1249)."""

    _frist = FRIST_S

    def recv_into(self, buffer, nbytes=0, flags=0):
        return _versuche(lambda: socket.socket.recv_into(self, buffer, nbytes, flags), self._frist)

    def recv(self, bufsize, flags=0):
        return _versuche(lambda: socket.socket.recv(self, bufsize, flags), self._frist)

    def send(self, data, flags=0):
        return _versuche(lambda: socket.socket.send(self, data, flags), self._frist)

    def sendall(self, data, flags=0):
        with memoryview(data) as m, m.cast("B") as b:
            n = 0
            while n < len(b):
                n += self.send(b[n:], flags)


class _KurzSSLSocket(ssl.SSLSocket):
    """Dasselbe für TLS (A1249): Handschlag, Lesen und Senden in kurzen Versuchen. Den abgelaufenen Versuch
    wiederholt OpenSSL mit denselben Daten; das ist dort der gewöhnliche Weg eines Sockets mit Frist."""

    _frist = FRIST_S

    def do_handshake(self, block=False):
        return _versuche(lambda: ssl.SSLSocket.do_handshake(self, block), self._frist)

    def recv_into(self, buffer, nbytes=0, flags=0):
        return _versuche(lambda: ssl.SSLSocket.recv_into(self, buffer, nbytes, flags), self._frist)

    def recv(self, buflen=1024, flags=0):
        return _versuche(lambda: ssl.SSLSocket.recv(self, buflen, flags), self._frist)

    def send(self, data, flags=0):
        return _versuche(lambda: ssl.SSLSocket.send(self, data, flags), self._frist)


def _aufloesen(host: str, port: int, frist: float) -> list:
    """Namensauflösung (A1249): ``getaddrinfo`` kehrt bei einem Signal nicht zurück. Sie läuft darum in einem
    eigenen Faden, auf den der Hauptfaden in kurzen Versuchen wartet. Der Faden sperrt die Abbruchsignale (wie der
    Weckfaden): nur der Hauptfaden empfängt sie."""
    erg: dict = {}

    def tun():
        try:
            erg["a"] = socket.getaddrinfo(host, port, 0, socket.SOCK_STREAM)
        except BaseException as e:  # noqa: BLE001 - wird im Hauptfaden weitergegeben
            erg["e"] = e
    maske = signal.pthread_sigmask(signal.SIG_BLOCK, ABBRUCHSIGNALE)
    try:
        t = threading.Thread(target=tun, name="visbox-aufloesen", daemon=True)
        t.start()
    finally:
        signal.pthread_sigmask(signal.SIG_SETMASK, maske)
    ende = time.monotonic() + frist
    while True:
        _pruefe()
        t.join(VERSUCH_S)
        if not t.is_alive():
            break
        if time.monotonic() >= ende:
            raise TimeoutError("timed out")
    _pruefe()
    if "e" in erg:
        raise erg["e"]
    return erg["a"]


def _verbinde(adresse, frist=FRIST_S, quelle=None) -> _KurzSocket:
    """Verbinden in kurzen Versuchen (A1249): nicht blockierend, gewartet wird mit ``poll`` je höchstens
    ``VERSUCH_S``, dazwischen die Marke. Die Frist gilt wie bei ``socket.create_connection`` je Adresse."""
    host, port = adresse
    if not isinstance(frist, (int, float)):
        frist = FRIST_S   # ohne eigene Frist (socket._GLOBAL_DEFAULT_TIMEOUT) gilt die des Moduls
    fehler = None
    for familie, art, proto, _name, ziel in _aufloesen(host, port, frist):
        s = _KurzSocket(familie, art, proto)
        try:
            s._frist = frist
            if quelle:
                s.bind(quelle)
            s.setblocking(False)
            err = s.connect_ex(ziel)
            if err not in (0, errno.EINPROGRESS):
                raise OSError(err, os.strerror(err))
            ende = time.monotonic() + frist
            warten = select.poll()
            warten.register(s, select.POLLOUT)
            while err:
                _pruefe()
                rest = ende - time.monotonic()
                if rest <= 0:
                    raise TimeoutError("timed out")
                if warten.poll(min(VERSUCH_S, rest) * 1000):
                    err = s.getsockopt(socket.SOL_SOCKET, socket.SO_ERROR)
                    if err:
                        raise OSError(err, os.strerror(err))
                    break
            _pruefe()
            s.settimeout(VERSUCH_S)
            return s
        except OSError as e:
            s.close()
            fehler = e
        except BaseException:
            s.close()
            raise
    raise fehler or OSError("keine Adresse für den Host")


class _KurzHTTP(http.client.HTTPConnection):
    """Eine HTTP-Verbindung, deren Netzaufrufe in kurzen Versuchen laufen (A1249)."""

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self._create_connection = _verbinde


class _KurzHTTPS(http.client.HTTPSConnection):
    """Dasselbe für https: Verbinden wie ``_KurzHTTP``, der TLS-Handschlag ebenfalls in kurzen Versuchen."""

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self._create_connection = _verbinde

    def connect(self):
        http.client.HTTPConnection.connect(self)
        name = self._tunnel_host or self.host
        s = self._context.wrap_socket(self.sock, server_hostname=name, do_handshake_on_connect=False)
        self.sock = s
        s._frist = self.timeout if isinstance(self.timeout, (int, float)) else FRIST_S
        s.do_handshake()


class _KurzHTTPHandler(urllib.request.HTTPHandler):
    def http_open(self, req):
        return self.do_open(_KurzHTTP, req)


class _KurzHTTPSHandler(urllib.request.HTTPSHandler):
    def https_open(self, req):
        return self.do_open(_KurzHTTPS, req, context=self._context)


def _kontext() -> ssl.SSLContext:
    k = ssl.create_default_context()
    k.sslsocket_class = _KurzSSLSocket
    return k


def oeffner(*, http_erlaubt: bool = False, umwege: tuple = UMWEGE) -> urllib.request.OpenerDirector:
    """Der einzige Weg ins Netz: ohne Umgebungs-Proxy, nur https (http nur für lokale Proben). Jeder Netzaufruf
    läuft in kurzen Versuchen (A1249)."""
    o = urllib.request.OpenerDirector()
    handler = [urllib.request.ProxyHandler({}), urllib.request.UnknownHandler(),
               _KurzHTTPSHandler(context=_kontext()),
               urllib.request.HTTPDefaultErrorHandler(), _NurGleicherHost(umwege),
               urllib.request.HTTPErrorProcessor()]
    if http_erlaubt:
        handler.append(_KurzHTTPHandler())
    for h in handler:
        o.add_handler(h)
    return o


def adresse_pruefen(url: str, hosts: frozenset, schemata: tuple = ("https",)) -> None:
    """Rot (``Fehler``), wenn die Adresse nicht genau ein erlaubtes Schema und einen erlaubten Host hat."""
    try:
        t = urllib.parse.urlsplit(url)
        t.port
    except ValueError as e:
        raise Fehler(f"die Adresse ist nicht lesbar ({e})") from None
    if t.scheme not in schemata:
        raise Fehler(f"die Adresse hat ein nicht erlaubtes Schema «{t.scheme}»")
    if t.username is not None or t.password is not None or "\\" in t.netloc or not url.isascii():
        raise Fehler("die Adresse hat einen Benutzerteil oder fremde Zeichen")
    if (t.hostname or "") not in hosts:
        raise Fehler(f"der Host «{t.hostname}» ist nicht erlaubt")


def _endadresse_pruefen(start: str, ende: str, hosts: frozenset, schemata: tuple, umwege: tuple,
                        schritte: int | None = None) -> None:
    """Zweite Schicht nach dem Abruf: die Endadresse ist entweder das Ziel eines erlaubten Paars oder erlaubt wie
    jede Adresse (Schema und Host der Listen). Die erste Schicht, der Umleiter, verhindert schon den Kontakt.

    ``schritte`` ist die Zahl der Weiterleitungen, die der Öffner bis zur Endadresse gefolgt ist (A1240, G-A1238 B1;
    ``lade`` zählt sie mit). Ein Umweg ist nur der **eine** Schritt Ursprung → Ziel: Ursprung → fremder Host → Ziel
    endet auch mit einem freizügigen Öffner (der jeder Weiterleitung folgt) abgelehnt, obwohl die Endadresse das
    Ziel des Paars ist. Ohne Angabe (``None``) prüft die Funktion nur die Endadresse."""
    if ende != start and umweg_erlaubt(start, ende, umwege):
        if schritte is not None and schritte != 1:
            raise Fehler(f"die Weiterleitung führte über {schritte} Schritte zum Ziel des Umwegs: mehr als ein "
                         "Umweg ist nicht erlaubt")
        return
    adresse_pruefen(ende, hosts, schemata)


@contextlib.contextmanager
def _zaehle_oeffnen(op: urllib.request.OpenerDirector):
    """Zählt die Aufrufe von ``op.open`` (der erste ist der Abruf, jeder weitere eine Weiterleitung, denn jeder
    ``HTTPRedirectHandler`` folgt über ``parent.open``). Gibt eine Liste mit dem Zähler (Index 0) zurück, oder
    ``None``, wenn sich der Öffner nicht zählen lässt. Der Öffner ist danach wieder genau wie vorher."""
    echt = op.open
    vorher = getattr(op, "__dict__", {}).get("open")
    zaehler = [0]

    def zaehlend(*a, **k):
        zaehler[0] += 1
        return echt(*a, **k)
    try:
        op.open = zaehlend
    except (AttributeError, TypeError):
        yield None
        return
    try:
        yield zaehler
    finally:
        if vorher is None:
            op.__dict__.pop("open", None)
        else:
            op.open = vorher


def lade(url: str, ziel: Path, soll: str, *, hosts: frozenset = ABRUF_HOSTS, schemata: tuple = ("https",),
         frist: float = FRIST_S, op: urllib.request.OpenerDirector | None = None,
         umwege: tuple = UMWEGE, groesse: int | None = None) -> None:
    """Eine Datei laden: erst ``<ziel>.teil``, Prüfsumme, dann ``ziel``. Bei jedem Fehler bleibt nichts liegen.

    ``groesse`` ist die erwartete Grösse in Bytes aus der Tabelle (A1240, G-A1238 B2), nie aus ``Content-Length``.
    Kommt mehr, bricht das Laden ab, bevor das überzählige Stück geschrieben ist (auf der Platte liegt nie mehr als
    ``groesse``); kommt weniger, ist die Datei zu kurz. Der Satz nennt Soll und Stand. Ohne Angabe gilt als
    harte Obergrenze ``MAX_DATEI``. Die Prüfsumme bleibt die tragende Prüfung."""
    adresse_pruefen(url, hosts, schemata)
    if len(soll) != 64 or any(c not in "0123456789abcdef" for c in soll):
        raise Fehler("die Prüfsumme in der Tabelle ist keine SHA-256")
    if groesse is not None and (not isinstance(groesse, int) or isinstance(groesse, bool) or groesse < 1):
        raise Fehler("die Grösse in der Tabelle ist keine positive ganze Zahl")
    grenze = MAX_DATEI if groesse is None else groesse
    op = op or oeffner(umwege=umwege)
    teil = ziel.with_name(ziel.name + ".teil")
    try:
        ziel.parent.mkdir(parents=True, exist_ok=True)
    except OSError:
        raise Fehler(f"der Ordner für {ziel.name} liess sich nicht anlegen") from None
    h = hashlib.sha256()
    try:
        anfrage = urllib.request.Request(url, headers={"User-Agent": "visbox-bausteine/1"})
        with _zaehle_oeffnen(op) as zaehler, op.open(anfrage, timeout=frist) as q, open(teil, "wb") as o:
            schritte = None if zaehler is None else zaehler[0] - 1   # Aufrufe von open minus dem Abruf selbst
            _endadresse_pruefen(url, q.geturl(), hosts, schemata, umwege, schritte)   # nach jeder Weiterleitung
            gelesen = 0
            while True:
                _pruefe()                       # sichere Stelle: zwischen zwei Blöcken (A1239 R2)
                # nie mehr lesen als ein Byte über die Grenze (A1240); das überzählige Stück wird nicht geschrieben;
                # liest in kurzen Versuchen (A1249)
                block = q.read(min(LESEPUFFER, grenze - gelesen + 1))
                if not block:
                    break
                gelesen += len(block)
                if gelesen > grenze:
                    raise Fehler(f"die Antwort ist grösser als erwartet (Soll {grenze} Bytes, Stand {gelesen} "
                                 "Bytes); das Laden ist abgebrochen")
                h.update(block)
                o.write(block)
            if groesse is not None and gelesen < groesse:
                raise Fehler(f"die Antwort ist kürzer als erwartet (Soll {groesse} Bytes, Stand {gelesen} Bytes)")
    except BaseException as e:
        _weg(teil)
        if _MARKE:   # ein Signal kam während des Abrufs (A1239 R2, A1249): Abbruch, kein Fehler des Bausteins
            raise Abgebrochen from None
        if isinstance(e, Fehler):
            raise
        if isinstance(e, urllib.error.HTTPError):
            raise Fehler(f"die Quelle antwortet mit Zustand {e.code} ({e.msg})") from None
        if _voll(e):
            raise Fehler(SATZ_VOLL) from None
        if isinstance(e, TimeoutError) or "timed out" in str(e):
            raise Fehler(f"die Quelle antwortet nicht innerhalb von {frist:.0f} s") from None
        if isinstance(e, Exception):
            raise Fehler(f"der Abruf scheiterte ({type(e).__name__})") from None
        raise
    try:   # Umbenennen und Aufräumen (A1239 R2): die .teil-Datei ist danach in jedem Fall weg
        _pruefe()                               # sichere Stelle: vor dem Umbenennen
        if h.hexdigest() != soll:
            raise Fehler(f"die Prüfsumme stimmt nicht (erwartet {soll[:12]}…, erhalten {h.hexdigest()[:12]}…)")
        os.replace(teil, ziel)
    finally:
        _weg(teil)
    _pruefe()                                   # sichere Stelle: nach dem Umbenennen


#: Die Signale, die das Laden abbrechen (Terminal zu, Strg+C, Beenden).
ABBRUCHSIGNALE = (signal.SIGHUP, signal.SIGINT, signal.SIGTERM)


class Abgebrochen(KeyboardInterrupt):
    """Ein Abbruchsignal kam (A1239 R2). Ausgelöst nur an einer sicheren Stelle (``_pruefe``), nie im Behandler."""


#: Die Abbruchmarke eines Laufs: das erste Signal gewinnt, weitere ändern nichts (A1239 R2).
_MARKE: list = []


def _pruefe() -> None:
    """Sichere Stelle: steht die Marke, endet der Lauf hier als Abbruch (A1239 R2)."""
    if _MARKE:
        raise Abgebrochen


def _eltern(pid: int) -> int | None:
    try:
        with open(f"/proc/{pid}/stat", encoding="utf-8", errors="replace") as f:
            return int(f.read().rsplit(")", 1)[1].split()[1])
    except (OSError, ValueError, IndexError):
        return None


def _anhalten(pid: int, eigen: int) -> None:
    """Einen eigenen Kindprozess anhalten. Mit ``pidfd`` gilt das Signal sicher dem Prozess, dessen Eltern noch
    geprüft wurden, nie einem anderen, der die Nummer inzwischen bekommen hätte."""
    try:
        fd = os.pidfd_open(pid)
    except (AttributeError, OSError):
        fd = None
    try:
        if fd is None:
            if _eltern(pid) == eigen:
                os.kill(pid, signal.SIGKILL)
        elif _eltern(pid) == eigen:
            signal.pidfd_send_signal(fd, signal.SIGKILL)
    except OSError:
        pass
    finally:
        if fd is not None:
            os.close(fd)


def _kinder() -> list[int]:
    """Die eigenen Kindprozesse (Prozessliste des Kerns)."""
    eigen = os.getpid()
    try:
        pids = set()
        for t in os.listdir(f"/proc/{eigen}/task"):
            with open(f"/proc/{eigen}/task/{t}/children", encoding="ascii") as f:
                pids.update(int(x) for x in f.read().split())
        return sorted(pids)
    except (OSError, ValueError):
        pass
    pids = []
    try:
        eintraege = os.listdir("/proc")
    except OSError:
        return []
    for n in eintraege:
        if n.isdigit() and _eltern(int(n)) == eigen:
            pids.append(int(n))
    return pids


def _wecken() -> None:
    """Was gerade wartet, kehrt zurück: eigene Kindprozesse werden angehalten. Netzaufrufe brauchen den Wecker seit
    A1249 nicht mehr; sie laufen in kurzen Versuchen und prüfen die Marke selbst."""
    eigen = os.getpid()
    for pid in _kinder():
        _anhalten(pid, eigen)


def _weckfaden(los: threading.Event, ende: threading.Event) -> None:
    """Wartet auf das erste Signal (``los``); weckt dann immer wieder, bis der Lauf endet (``ende``): auch was
    erst nach dem Signal zu warten beginnt (ein Kindprozess, der eben noch startete)."""
    while not los.wait(0.1):
        if ende.is_set():
            return
    while True:
        _wecken()
        if ende.wait(0.05):
            return


def _wachsam(ausfuehren):
    """Jeder Kindprozess liegt zwischen zwei sicheren Stellen (A1239 R2)."""
    def aufruf(*a, **kw):
        _pruefe()
        try:
            return ausfuehren(*a, **kw)
        finally:
            _pruefe()
    return aufruf


@contextlib.contextmanager
def _gesperrt():
    """HUP, INT und TERM sperren (``signal.pthread_sigmask``), solange aufgeräumt wird (A1239, G-A1234 B1).

    Ein weiteres Signal im Aufräumen hielt das Aufräumen an und liess die ``.teil``-Datei liegen. Gesperrte
    Signale bleiben anstehend und kommen erst nach dem Aufräumen an; vorher gesperrte bleiben gesperrt."""
    alt = signal.pthread_sigmask(signal.SIG_BLOCK, ABBRUCHSIGNALE)
    try:
        yield alt
    finally:
        signal.pthread_sigmask(signal.SIG_SETMASK, alt)


@contextlib.contextmanager
def _durchlaessig(maske):
    """Innerhalb von ``_gesperrt``: Für etwas, das lange warten kann, gelten die Signale wieder wie vorher (A1507)."""
    signal.pthread_sigmask(signal.SIG_SETMASK, maske)
    try:
        yield
    finally:
        signal.pthread_sigmask(signal.SIG_BLOCK, ABBRUCHSIGNALE)


def _voll(e: BaseException) -> bool:
    return isinstance(e, OSError) and e.errno in (errno.ENOSPC, errno.EDQUOT)


SATZ_VOLL = "auf der Platte ist kein Platz mehr; zuerst Platz schaffen"


def _weg(p: Path) -> None:
    with _gesperrt():
        try:
            p.unlink()
        except OSError:
            pass


# --------------------------------------------------------------------------- Bausteine

def name_ok(n: str) -> bool:
    return bool(n) and n.isascii() and (n[0].isalnum()) and all(c.isalnum() or c in "._-" for c in n) \
        and ".." not in n


def naechster_schritt(schluessel: str, datei: str, ordner: Path | None) -> str:
    """« Nächster Schritt: …» für ein fehlendes Bild (A1364), oder leer, wenn der Befehl es nicht brächte.

    Er bringt es nur, wenn die Datei in der Tabelle steht und Visbox im eigenen Ordner sucht (``ordner``) oder noch
    keinen kennt (``None``); dann gilt der neue Ort erst nach einem Neustart."""
    if platform.machine() not in ("x86_64", "AMD64") or not any(f.schluessel == schluessel and f.datei == datei for f in DATEIEN):
        return ""
    if ordner is None:
        return " Nächster Schritt: «visbox --nur-bausteine», danach Visbox neu starten."
    if ordner != datenordner() / "visbox" / "bausteine" / schluessel:
        return ""
    return " Nächster Schritt: «visbox --nur-bausteine»."


def datenordner() -> Path:
    """``$XDG_DATA_HOME`` (nur ein absoluter Pfad), sonst ``~/.local/share``: wie das Skript."""
    d = os.environ.get("XDG_DATA_HOME", "")
    return Path(d) if d.startswith("/") else Path.home() / ".local" / "share"


@dataclass
class Lauf:
    """Was ein Lauf braucht; ``main`` füllt es nur aus den festen Werten dieses Moduls."""
    ordner: Path
    bausteine: tuple = BAUSTEINE
    dateien: tuple = DATEIEN
    ifc_anforderungen: str = IFC_ANFORDERUNGEN
    rhino_anforderungen: str = RHINO_ANFORDERUNGEN
    hosts: frozenset = ABRUF_HOSTS
    schemata: tuple = ("https",)
    op: urllib.request.OpenerDirector | None = None
    umwege: tuple = UMWEGE
    ausfuehren: object = subprocess.run
    python: str = sys.executable
    frist: float = FRIST_S

    def b(self, k: str) -> Baustein:
        return next(x for x in self.bausteine if x.schluessel == k)

    def d(self, k: str) -> list[Datei]:
        return [x for x in self.dateien if x.schluessel == k]

    def lade(self, url: str, ziel: Path, soll: str, groesse: int | None = None) -> None:
        lade(url, ziel, soll, hosts=self.hosts, schemata=self.schemata, frist=self.frist, op=self.op,
             umwege=self.umwege, groesse=groesse)


def tabelle_pruefen(lauf: Lauf) -> None:
    schluessel = [b.schluessel for b in lauf.bausteine]
    if tuple(schluessel) != ORDNUNG:
        raise Abgewiesen("die Tabelle der Bausteine ist unvollständig oder ungeordnet")
    for b in lauf.bausteine:
        if b.zustand not in ("geholt", "verlangt") or not b.satz:
            raise Abgewiesen(f"die Tabelle der Bausteine ist fehlerhaft (Baustein «{b.schluessel}»)")
    for f in lauf.dateien:
        if f.schluessel not in GEHOLT or not name_ok(f.datei) or not name_ok(f.name):
            raise Abgewiesen(f"die Tabelle der Bausteine ist fehlerhaft (Datei «{f.datei}»)")
        if not isinstance(f.groesse, int) or isinstance(f.groesse, bool) or f.groesse < 0:
            raise Abgewiesen(f"die Tabelle der Bausteine ist fehlerhaft (Grösse der Datei «{f.datei}»)")


def _blender_pfad(lauf: Lauf) -> Path | None:
    d = lauf.d("blender")
    if not d or not d[0].datei.endswith(".tar.xz"):
        return None
    return lauf.ordner / "blender" / d[0].datei[: -len(".tar.xz")] / "blender"


def ort(lauf: Lauf, k: str) -> Path | None:
    return {"blender": _blender_pfad(lauf), "ifc": lauf.ordner / "ifc-venv" / "bin" / "python",
            "rhino": lauf.ordner / "3dm-venv" / "bin" / "python", "himmel": lauf.ordner / "himmel", "material": lauf.ordner / "material",
            "umfeld": lauf.ordner / "umfeld"}.get(k)


def _sauber_env() -> dict:
    """Für Kindprozesse: nur Suchpfad und Heim; kein Proxy, kein PIP_*, kein OLLAMA_HOST, kein PYTHON*."""
    return {"PATH": "/usr/bin:/bin", "HOME": str(Path.home()), "LANG": "C.UTF-8"}


def pip_umgebung() -> dict:
    """Die Umgebung für jeden pip-Aufruf dieses Moduls, vom Modul selbst gebaut (nie aus ``os.environ``).

    ``PIP_CONFIG_FILE=os.devnull`` ist der dokumentierte Weg von pip, keine Konfigurationsdatei zu lesen: auch
    ``--isolated`` liess die Site- und die globale ``pip.conf`` gelten (G-A1232 R2, Rest R2, A1234). Sonst
    nur das, was ``_sauber_env`` gibt; kein anderes ``PIP_*``.

    ``NETRC=os.devnull`` (A1239, G-A1234 B3): pip liest sonst die ``~/.netrc`` des Nutzers und sendet die
    gespeicherten Anmeldedaten an den Paketserver."""
    return {**_sauber_env(), "PIP_CONFIG_FILE": os.devnull, "NETRC": os.devnull}


def _karten_da(lauf: Lauf, f: Datei) -> bool:
    """Ob ein Material fertig abgelegt ist (A1364): jede Karte seines Zips, in voller Grösse.

    Ein Abbruch oder eine volle Platte beim Ablegen lässt einen halben Satz liegen. Ohne Zip zählen die Karten, ohne die
    ``materialwahl`` die Textur abweist. Eine Karte, die schon im Zip fehlt, brächte auch ein zweiter Abruf nicht."""
    basis, ordner = f.datei.removesuffix(".zip"), lauf.ordner / "material"
    da = {}
    for k in KARTEN:
        with contextlib.suppress(OSError):
            da[f"{basis}_{k}.jpg"] = (ordner / f"{f.name}__{basis}_{k}.jpg").stat().st_size
    if f"{basis}_Color.jpg" not in da:
        return False
    try:
        with zipfile.ZipFile(ordner / "_zips" / f.datei) as z:
            soll = {i.filename: i.file_size for i in z.infolist()}
        return all(da.get(m) == soll[m] for m in (f"{basis}_{k}.jpg" for k in KARTEN) if m in soll)
    except (zipfile.BadZipFile, OSError):
        return all(f"{basis}_{k}.jpg" in da for k in KARTEN_PFLICHT)


def leser_da(python: Path | str, fassung: str, ausfuehren=subprocess.run) -> bool:
    """Lädt dieses Python den Rhino-Leser, und beginnt dessen Fassung mit ``fassung`` («9.2.0» oder «9»)? (A1365)
    Leer heisst: Jede Fassung ist recht, gefragt ist nur, ob er startet (A1507).

    Geladen wird er wirklich, im eigenen Prozess: Sonst hiesse ein halb gelöschter Leser «da», und der Satz beim
    Laden einer Rhino-Datei schickte vergeblich hierher."""
    try:
        return ausfuehren([str(python), "-I", "-c", "import sys, importlib.metadata as m, rhino3dm; sys.exit(not "
                           "(m.version('rhino3dm') + '.').startswith(sys.argv[1]))", fassung and f"{fassung}."],
                          capture_output=True, env=_sauber_env(), timeout=60).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def _ifc_laedt(lauf: Lauf, python: Path) -> bool:
    """Lädt dieses Python, was der IFC-Umwandler braucht, in der verlangten Fassung? (A1406)

    Geladen wird wirklich, wie bei :func:`leser_da`: Das Paketverzeichnis nennt die Fassung auch, wenn der Ordner
    des Pakets fehlt, und der Satz beim Laden einer IFC schickte vergeblich hierher."""
    try:
        return lauf.ausfuehren([str(python), "-I", "-c", "import sys, importlib as i, importlib.metadata as m; "
                                "[i.import_module(n) for n in ('ifcopenshell.geom', 'ifcopenshell.util.placement', "
                                "'numpy', 'trimesh')]; "
                                "sys.exit(0 if m.version('ifcopenshell') == sys.argv[1] else 1)",
                                lauf.b("ifc").fassung.split()[-1]],
                               capture_output=True, env=_sauber_env(), timeout=120).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def da(lauf: Lauf, k: str) -> bool:
    if k == "rhino":
        py = ort(lauf, k)
        return py.is_file() and leser_da(py, lauf.b(k).fassung.split()[-1], lauf.ausfuehren)
    if k == "blender":
        p = _blender_pfad(lauf)
        return bool(p) and p.is_file() and os.access(p, os.X_OK)
    if k == "ifc":
        py = ort(lauf, "ifc")
        if not (py.is_file() and os.access(py, os.X_OK)):
            return False
        return _ifc_laedt(lauf, py)
    if k == "himmel":
        d = lauf.d("himmel")
        return bool(d) and all((lauf.ordner / "himmel" / f.datei).is_file() for f in d)
    if k == "material":
        d = lauf.d("material")
        return bool(d) and all(_karten_da(lauf, f) for f in d)
    if k == "sprache":
        ollama = shutil.which("ollama", path="/usr/local/bin:/usr/bin:/bin")
        if not ollama:
            return False
        try:
            r = lauf.ausfuehren([ollama, "list"], capture_output=True, text=True, env=_sauber_env(), timeout=20)
        except (OSError, subprocess.SubprocessError):
            return False
        return r.returncode == 0 and any(z.startswith("qwen3:14b") for z in r.stdout.splitlines())
    return False   # umfeld: Visbox lädt ihn selbst (verlangt)


def _entpacke_tar(archiv: Path, roh: Path) -> None:
    with tarfile.open(archiv, "r:xz") as t:
        if hasattr(tarfile, "data_filter"):
            def filt(m, pfad):
                _pruefe()   # sichere Stelle: zwischen zwei Einträgen (A1239 R2)
                return tarfile.data_filter(m, pfad)
            t.extractall(roh, filter=filt)
            return
        for m in t.getmembers():   # Python ohne Filter: nur gewöhnliche Dateien und Ordner im Ziel
            p = (roh / m.name).resolve()
            if not str(p).startswith(str(roh.resolve()) + os.sep) or not (m.isfile() or m.isdir()):
                raise tarfile.TarError(f"unsicherer Eintrag {m.name}")
        t.extractall(roh)


def _von_python(p: Path, neben: Path) -> bool:
    """Ob ``p`` bloss die Übersetzung einer mitgelieferten Quelle ist, oder der Ordner dafür (A1393).

    Blender legt beim ersten Start Hunderte davon an. ``neben`` ist derselbe Ort im entpackten Archiv."""
    if p.is_symlink():
        return False
    if p.is_dir():
        return p.name == "__pycache__" and neben.parent.is_dir()
    try:
        return p.is_file() and p.suffix == ".pyc" and Path(importlib.util.source_from_cache(neben)).is_file()
    except (ValueError, NotImplementedError):   # kein Name, wie Python ihn vergibt
        return False


def _nur_von_visbox(alt: Path, neu: Path) -> bool:
    """Ob in ``alt`` nichts liegt, was nicht genau so auch in ``neu`` steht, dem eben entpackten Archiv (A1393).

    Verglichen wird der Inhalt, nicht nur Grösse und Zeit. Was Python daraus übersetzt hat, zählt nicht."""
    from aiimaging import gewichte_abruf as regel   # erst hier: das Modul läuft sonst für sich allein
    if alt.is_symlink() or not alt.is_dir() or regel._fremder_ort(alt):
        return False
    for p in alt.rglob("*"):
        q = neu / p.relative_to(alt)
        if p.is_symlink() or q.is_symlink():
            gleich = p.is_symlink() and q.is_symlink() and os.readlink(p) == os.readlink(q)
        elif p.is_dir():
            gleich = q.is_dir()
        else:
            gleich = p.is_file() and q.is_file() and filecmp.cmp(p, q, shallow=False)
        if not gleich and not _von_python(p, q):
            return False
    return True


def _beiseite(alt: Path) -> None:
    """Einen Ordner mit Eigenem umbenennen statt löschen, und es sagen (A1393, E7)."""
    n, neu = 1, alt.with_name(f"{alt.name}.alt")
    while os.path.lexists(neu):
        n += 1
        neu = alt.with_name(f"{alt.name}.alt-{n}")
    os.rename(alt, neu)
    print(f"  Im Ordner «{alt.name}» lag etwas, das nicht von Visbox stammt. Er heisst jetzt «{neu.name}», "
          "gelöscht wurde nichts.", flush=True)


def hole_blender(lauf: Lauf) -> None:
    from aiimaging import gewichte_abruf as regel
    (f,) = lauf.d("blender")[:1] or (None,)
    if f is None or not f.datei.endswith(".tar.xz"):
        raise Fehler("die Datei in der Tabelle ist kein tar.xz")
    top = f.datei[: -len(".tar.xz")]
    endgueltig = lauf.ordner / "blender" / top
    if endgueltig.exists() and not endgueltig.is_symlink() and regel._eingehaengt(endgueltig):
        raise Fehler(f"der Ordner «{top}» ist eingehängt, dorthin schreibt Visbox nicht; bitte zuerst aushängen")
    archiv = lauf.ordner / "blender" / "_geladen" / f.datei
    lauf.lade(f.adresse, archiv, f.sha256, f.groesse or None)
    roh = Path(tempfile.mkdtemp(prefix=".entpackt-", dir=lauf.ordner / "blender"))
    try:
        try:
            _entpacke_tar(archiv, roh)
        except (tarfile.TarError, OSError, EOFError, ValueError) as e:
            raise Fehler(SATZ_VOLL if _voll(e) else f"das Archiv {f.datei} liess sich nicht entpacken") from None
        binar = roh / top / "blender"
        if not binar.is_file():
            raise Fehler(f"im Archiv {f.datei} fehlt {top}/blender")
        binar.chmod(binar.stat().st_mode | 0o100)
        if os.path.lexists(endgueltig):
            if _nur_von_visbox(endgueltig, roh / top):
                regel._entferne(endgueltig)
            else:
                _beiseite(endgueltig)
        os.replace(roh / top, endgueltig)
    finally:
        regel._entferne(roh)


@contextlib.contextmanager
def _ifc_sperre(ordner: Path):
    """Nur ein Lauf zugleich richtet die IFC-Umgebung ein (A1518). ``False``, wenn dieses Laufwerk nicht sperren kann.

    Gesperrt ist der Ordner der Bausteine selbst. Die Sperre hängt am offenen Ordner und nicht an einer Prozessnummer:
    Sie endet mit dem Prozess, auch nach KILL oder Stromausfall, und eine neu vergebene Nummer täuscht sie nicht."""
    fd = os.open(ordner, os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC)
    try:
        frei = True
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise Fehler("ein anderer Lauf von Visbox richtet die IFC-Umgebung gerade ein", "Nächster Schritt: warten, bis "
                         "er fertig ist, und «visbox --nur-bausteine» erneut starten.") from None
        except OSError:            # etwa ein Netzlaufwerk; dann räumt auch kein anderer Lauf
            frei = False
        yield frei
    finally:
        os.close(fd)


#: Was ``venv`` und pip in die IFC-Umgebung legen, je Ordner (A1518): gemessen an echten Umgebungen mit Python 3.11 bis
#: 3.13. Was hier nicht steht, hat jemand dazugetan; kommt ein Paket dazu, gehört es in ``IFC_PAKETE``.
IFC_PAKETE = re.compile(
    r"(ifcopenshell|shapely|numpy|isodate|(python_)?dateutil|tzdata|six|lark|typing_extensions|trimesh"
    r"|pip|setuptools|pkg_resources|_distutils_hack|distutils-precedence|__pycache__)"
    r"(\.py|\.pth|\.libs|-[0-9][0-9a-z.+]*\.dist-info)?")
IFC_BEFEHLE = re.compile(r"[Aa]ctivate(\.(csh|fish|ps1))?|(python|\U0001d70bthon|pip)[0-9.]*|f2py|numpy-config|trimesh")
IFC_EIGENES = (("ifc-venv", re.compile(r"bin|include|lib|lib64|share|pyvenv\.cfg|\.gitignore")),
               ("ifc-venv/bin", IFC_BEFEHLE), ("ifc-venv/include", re.compile(r"python[0-9.]+")),
               ("ifc-venv/include/python*", None), ("ifc-venv/share", None), ("ifc-venv/lib64", None),
               ("ifc-venv/lib", re.compile(r"python[0-9.]+")), ("ifc-venv/lib/python*", re.compile("site-packages")),
               ("ifc-venv/lib/python*/site-packages", IFC_PAKETE))


def _ifc_eigen(roh: Path, eben: bool = False) -> str | None:
    """Das Kennzeichen von Visbox in ``roh``; ``None``, wenn dort etwas liegt, das nicht nachweislich von ihr stammt (A1518).

    Geprüft wird wie beim Rhino-Leser (A1465), dazu ``bin``, ``include`` und ``share``. Leer ist das
    Kennzeichen nur, wenn der Lauf genau beim Schreiben endete; dann liegt sonst nichts da. ``eben``: Dieser Lauf hat
    die Umgebung selbst angelegt, darin ist nichts zu prüfen, nur daneben."""
    def lies(p: Path) -> str:
        fd = os.open(p, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC)   # eine Pipe wartete sonst
        with open(fd, encoding="utf-8") as f:
            return f.read(65536)
    if not (namen := set(os.listdir(roh))):
        return ""
    marke = lies(roh / RHINO_MARKE)
    if namen == {RHINO_MARKE} and not marke:
        return ""
    if not re.fullmatch(r"[0-9a-f]{32}", marke) or namen - {RHINO_MARKE, "ifc-venv"}:
        return None
    if (roh / "ifc-venv").is_symlink():
        return None
    for ort_, eigen in () if eben else IFC_EIGENES:
        for o in roh.glob(ort_):
            # Ein Verweis fällt weg, ohne dass ihm jemand folgt (``lib64`` ist einer); dahinter ist nichts zu prüfen.
            if any(q.is_symlink() for q in (o, *o.parents) if q.is_relative_to(roh)):
                continue
            try:
                inhalt = os.listdir(o)
            except FileNotFoundError:      # pip überlebt das harte Ende und räumt dort gerade selbst auf
                continue
            if any(not (eigen and eigen.fullmatch(n)) for n in inhalt):
                return None
    # Wer ``python -m venv`` noch einmal darüber laufen lässt, hat sich den Ordner genommen (A1465).
    cfg = roh / "ifc-venv" / "pyvenv.cfg"
    if os.path.lexists(cfg) and (text := lies(cfg)) and not re.search(rf"^prompt = .*/{re.escape(roh.name)}/ifc-venv['\"]$", text, re.M):
        return None
    return marke


def _ifc_rest_weg(roh: Path, eben: bool = False) -> bool:
    """Den halben Bau der IFC-Umgebung in ``roh`` entfernen; ``False``, wenn dort etwas liegen bleibt (A1518).

    Entfernt wird nur, was Visbox mit ihrem Kennzeichen angelegt hat und worin nichts Fremdes liegt. ``eben``
    gilt am Ende des eigenen Laufs: Der dauert Minuten, und was jemand inzwischen neben die Umgebung legt, bleibt."""
    from aiimaging import gewichte_abruf as regel
    try:
        if (marke := _ifc_eigen(roh, eben)) is None:
            return False
        _bau_anhalten(marke, zuerst_int=True)   # die Einrichtung von pip überlebt den Lauf, der sie gestartet hat
        if os.path.lexists(haus := roh / "ifc-venv"):
            regel._entferne(haus)
        if not os.path.lexists(haus):
            _weg(roh / RHINO_MARKE)   # DAS KENNZEICHEN ZULETZT: sonst erkennt der nächste Lauf den Rest nicht mehr
        os.rmdir(roh)
        return True
    except (OSError, ValueError):
        return False


def ifc_aufraeumen(ordner: Path) -> str:
    """Halbe Bauten der IFC-Umgebung nach einem harten Ende entfernen (A1518); ein Satz, wenn etwas liegen bleibt.

    A1406 baut sie in «.entpackt-…» im Ordner der Bausteine. Richtet gerade ein anderer Lauf ein, geschieht nichts. Der
    Ordner der Bausteine selbst darf verknüpft oder eingehängt sein: Dort hat Visbox die Reste ja angelegt."""
    bleibt = []
    try:
        with _gesperrt(), _ifc_sperre(ordner) as frei:
            for p in sorted(ordner.iterdir()):
                if re.fullmatch(r"\.entpackt-[a-z0-9_]{8}", p.name) and _betretbar(p, p) and p.is_dir():   # wie mkdtemp
                    if not frei or not _ifc_rest_weg(p):
                        bleibt.append(f"«{p.name}»")
    except (OSError, Fehler):
        return ""
    if not bleibt:
        return ""
    satz = f"Im Ordner der Bausteine liegt {' und '.join(bleibt)}, vielleicht der Rest eines früheren Abbruchs. "
    if frei:
        satz += "Nachweislich von Visbox stammt das nicht; gelöscht wird dort nichts."
    else:
        satz += ("Ob ein anderes Fenster dort gerade etwas einrichtet, lässt sich auf diesem Laufwerk nicht feststellen; "
                 "gelöscht wird dort nichts.")
    return f"{satz} Der Ordner ist {ordner}."


def _python_urteil(lauf: Lauf, python: str, vor: str = "") -> str | None:
    """Was ``IFC_PYTHON`` zu ``python`` sagt; ``None``, wenn es nicht läuft."""
    try:
        r = lauf.ausfuehren([python, "-I", "-c", vor + IFC_PYTHON], capture_output=True, text=True, env=_sauber_env(),
                            timeout=60, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError):
        return None
    return r.stdout.strip() if r.returncode == 0 else None


def ifc_python_fehlt(lauf: Lauf) -> tuple[str, str]:
    """Passt kein fertiges Wheel zu dem Python, mit dem Visbox läuft: der Grund und der nächste Schritt, sonst zweimal
    nichts (A1582). Ohne Netz. Läuft das Python gar nicht, sagt das erst das Anlegen der Umgebung."""
    hier = _python_urteil(lauf, lauf.python)
    if not hier:
        return "", ""
    # Zuerst die Fassungen, die auch ``install-linux.sh`` nimmt; ``ensurepip`` fehlt, wo das Paket python3.x-venv fehlt.
    skript = ("3.12", "3.11")
    pfad = f"/usr/local/bin:/usr/bin:/bin:{Path.home() / '.local' / 'bin'}"
    bereit = next((f for f in (*skript, *(x for x in reversed(IFC_FASSUNGEN) if x not in skript))
                   if (p := shutil.which(f"python{f}", path=pfad)) and _python_urteil(lauf, p, "import ensurepip, venv; ") == ""), "")
    if bereit in skript:
        schritt = f"Python {bereit} ist auf diesem Rechner schon da; Visbox damit neu einrichten («./install-linux.sh --python python{bereit}»)"
    elif bereit:
        schritt = f"Python {bereit} ist auf diesem Rechner schon da; Visbox in einer neuen Umgebung mit «python{bereit}» einrichten"
    else:
        schritt = "Python 3.12 installieren und Visbox damit neu einrichten («./install-linux.sh --python <Pfad>»)"
    bauart = "" if hier.startswith("Python ") and "GIL" not in hier else " in der üblichen Bauart (CPython mit GIL)"
    return (f"sie braucht Python {IFC_FASSUNGEN[0]} bis {IFC_FASSUNGEN[-1]}{bauart}, und Visbox läuft hier mit {hier}", f"Nächster Schritt: {schritt}, danach «visbox --nur-bausteine». Bis dahin lädt Visbox keine "
                                "IFC-Dateien, alles andere geht.")


def hole_ifc(lauf: Lauf) -> None:
    """Die IFC-Umgebung ``ifc-venv``. Hierher führt nur, was ``da`` als unbrauchbar kennt; sie entsteht darum immer
    neu (A1406), denn pip hielte ein Paket mit gelöschten Dateien für eingerichtet. Sie entsteht nebenan und kommt
    erst an ihren Ort, wenn sie lädt; die bisherige bleibt unter anderem Namen liegen."""
    venv = lauf.ordner / "ifc-venv"
    v = lauf.b("ifc").fassung.split()[-1]
    with tempfile.TemporaryDirectory(prefix="visbox-ifc-") as tmp, contextlib.ExitStack() as halt:
        anf = Path(tmp) / "anforderungen-ifc.txt"
        anf.write_text(lauf.ifc_anforderungen, encoding="utf-8")
        if not lauf.ifc_anforderungen.strip():
            raise Fehler("die Anforderungsliste der IFC-Umgebung ist leer")
        if "--index-url" in lauf.ifc_anforderungen or "--extra-index-url" in lauf.ifc_anforderungen \
                or "--find-links" in lauf.ifc_anforderungen or "://" in lauf.ifc_anforderungen:
            raise Fehler("die Anforderungsliste der IFC-Umgebung nennt eine Adresse")
        lauf.ordner.mkdir(parents=True, exist_ok=True)
        sperre = halt.enter_context(_ifc_sperre(lauf.ordner))
        if sperre and da(lauf, "ifc"):   # ein anderer Lauf war eben fertig
            return
        if (python := ifc_python_fehlt(lauf))[0]:
            raise Fehler(*python)
        roh = Path(tempfile.mkdtemp(prefix=".entpackt-", dir=lauf.ordner))
        neu = roh / "ifc-venv"
        py = neu / "bin" / "python"
        try:
            _kennzeichnen(roh, secrets.token_hex(16))
            eingabe = halt.enter_context(open(roh / RHINO_MARKE, "rb"))   # daran erkennt ``_bau_anhalten``, was dieser Lauf startet
            # Der Name ist der Ordner dieses Baus: Daran erkennt ``_ifc_eigen``, dass Visbox die Umgebung angelegt hat.
            r = lauf.ausfuehren([lauf.python, "-I", "-m", "venv", str(neu), "--prompt", str(neu)], capture_output=True,
                                text=True, env=_sauber_env(), timeout=600, stdin=eingabe)
            if r.returncode == 0:
                r = lauf.ausfuehren([str(py), "-I", "-m", "pip", "--version"], capture_output=True, text=True,
                                    env=pip_umgebung(), timeout=120, stdin=eingabe)
            if r.returncode != 0:
                rest = " ".join((r.stderr or "").strip().splitlines()[-2:])
                raise Fehler(f"die Umgebung ifc-venv liess sich nicht anlegen (Paket python3-venv fehlt?): {rest}")
            r = lauf.ausfuehren([str(py), "-I", "-m", "pip", "install", "--isolated", "--no-input",
                                 "--disable-pip-version-check", "--require-hashes", "--only-binary=:all:",
                                 "--index-url", PIP_INDEX, "-r", str(anf)],
                                capture_output=True, text=True, env=pip_umgebung(), timeout=3600, stdin=eingabe)
            if r.returncode != 0:
                rest = " ".join((r.stderr or r.stdout or "").strip().splitlines()[-3:])
                raise Fehler(f"pip hat die IFC-Umgebung nicht installiert (Prüfsumme, Netz oder zu wenig Platz): {rest}")
            if not _ifc_laedt(lauf, py):
                raise Fehler(f"in der IFC-Umgebung fehlt IfcOpenShell {v} nach der Installation")
            alt, n = None, 1
            if os.path.lexists(venv):
                while os.path.lexists(alt := venv.with_name("ifc-venv-alt" + (f"-{n}" if n > 1 else ""))):
                    n += 1
            with _gesperrt():             # kein Signal zwischen den zwei Umbenennungen
                if alt:
                    os.rename(venv, alt)
                try:
                    os.rename(neu, venv)
                except OSError:
                    if alt:
                        os.rename(alt, venv)
                    raise
            if alt:
                print(f"  Die bisherige IFC-Umgebung war unvollständig oder von anderer Fassung; sie liegt im Ordner "
                      f"«{alt.name}» und wird nicht mehr gebraucht.", flush=True)
        finally:
            with _gesperrt():
                _ifc_rest_weg(roh, eben=True)


def hole_himmel(lauf: Lauf) -> None:
    for f in lauf.d("himmel"):
        ziel = lauf.ordner / "himmel" / f.datei
        if ziel.is_file():
            continue
        print(f"  lade {f.datei}", flush=True)
        try:
            lauf.lade(f.adresse, ziel, f.sha256, f.groesse or None)
        except Fehler as e:
            raise Fehler(f"{f.datei}: {e}") from None


def hole_material(lauf: Lauf) -> None:
    for f in lauf.d("material"):
        basis = f.datei[:-4] if f.datei.endswith(".zip") else f.datei
        if _karten_da(lauf, f):
            continue
        print(f"  lade {f.datei}", flush=True)
        zipp = lauf.ordner / "material" / "_zips" / f.datei
        try:
            lauf.lade(f.adresse, zipp, f.sha256, f.groesse or None)
        except Fehler as e:
            raise Fehler(f"{f.datei}: {e}") from None
        try:
            z = zipfile.ZipFile(zipp)
        except (zipfile.BadZipFile, OSError):
            raise Fehler(f"{f.datei}: das Zip ist beschädigt") from None
        with z:
            namen = set(z.namelist())
            if f"{basis}_Color.jpg" not in namen:
                raise Fehler(f"{f.datei}: die Farbkarte {basis}_Color.jpg fehlt im Zip")
            karten = [f"{basis}_{k}.jpg" for k in KARTEN if f"{basis}_{k}.jpg" in namen]
            for m in karten:   # erst alle prüfen, dann ablegen: kein halber Satz Karten
                if z.getinfo(m).file_size > MAX_KARTE:
                    raise Fehler(f"{f.datei}: {m} ist grösser als 200 MB")
            for m in reversed(karten):   # die Farbe zuletzt: Liegt sie da, ist der Satz auch ohne Zip vollständig
                _pruefe()   # sichere Stelle: zwischen zwei Karten (A1239 R2)
                aus = lauf.ordner / "material" / f"{f.name}__{m}"
                teil = aus.with_name(aus.name + ".teil")
                try:
                    teil.write_bytes(z.read(m))
                    os.replace(teil, aus)
                except (zipfile.BadZipFile, zlib.error):
                    raise Fehler(f"{f.datei}: das Zip ist beschädigt") from None
                finally:
                    _weg(teil)


#: Solange ein Lauf den Rhino-Leser einrichtet, hält er diese Datei gesperrt; darin steht, wie weit er ist (A1390).
RHINO_SPERRE = ".rhino-sperre"
#: Das Kennzeichen im halben Ordner: eine Zufallszahl, die auch in der Sperrdatei steht (A1465). Name und Dateinummer
#: allein hat auch ein Ordner, den jemand nach einem harten Abbruch von Hand am selben Ort anlegt. Die Datei ist zugleich
#: die Standardeingabe jedes Prozesses, den die Einrichtung startet; seine Kinder erben sie.
RHINO_MARKE = ".visbox-angelegt"
#: Was ``venv`` zuoberst in seinen Ordner legt; danach prüft A1518 den halben Bau der IFC-Umgebung.
RHINO_EIGENES = frozenset({RHINO_MARKE, "bin", "include", "lib", "lib64", "share", "pyvenv.cfg", ".gitignore"})
#: Was ``venv``, pip und der Leser im halben Ordner anlegen, nach Art, Ort und Name (A1507); dazu kommen die Dateien der
#: Wheels von pip (``_wheel_namen``). Alles andere hat jemand dazugetan. Bringt eine neue Fassung des Lesers weitere
#: Dateien mit, gehören sie hierher; fehlt eine, bleibt nach einem harten Abbruch der eigene Rest liegen und wird genannt.
_PYTHON = r"bin/(python|\U0001d70bthon)(3(\.\d+)?)?"
RHINO_VERWEISE = re.compile(rf"lib64|{_PYTHON}")
RHINO_ORDNER = re.compile(r"bin|include(/python3\.\d+)?|lib(/python3\.\d+(/site-packages)?)?")
RHINO_DATEIEN = re.compile(rf"\{RHINO_MARKE}|pyvenv\.cfg|\.gitignore|{_PYTHON}"
                           r"|bin/(pip(3(\.\d+)?)?|activate(\.csh|\.fish)?|Activate\.ps1)(\.teil)?")
#: Im Paket des Lesers und in seinen Angaben («.dist-info»).
LESER_DATEIEN = re.compile(r"__init__\.pyi?|_rhino3dm\.[\w-]+\.so|py\.typed")
LESER_ANGABEN = re.compile(r"METADATA|WHEEL|top_level\.txt|(licenses/)?LICENSE")
#: Was pip zu jedem Paket dazuschreibt; mit der Endung «.tmp», solange es daran schreibt.
PIP_ANGABEN = re.compile(r"(INSTALLER|RECORD|REQUESTED)(\w{8}\.tmp)?")
#: Mit dieser umask installiert Visbox den Leser: Seine Ordner heissen dann rwxr-xr--, das vergibt sonst niemand. Daran ist
#: ihre Installation zu erkennen, bis der Vermerk steht; danach bekommen sie die Rechte der übrigen Ordner.
LESER_UMASK = 0o023
UEBERSETZT = re.compile(r"([\w-]+)\.cpython-3\d+(\.opt-\d)?\.pyc(\.\d+)?")   # die Ziffern am Ende: Python schreibt noch


def _freier_name(p: Path) -> Path:
    """``p``, oder mit «-2», «-3», … der erste Name, unter dem nichts liegt."""
    n, frei = 1, p
    while os.path.lexists(frei):
        n += 1
        frei = p.with_name(f"{p.name}-{n}")
    return frei


def _vorhandener_leser(lauf: Lauf) -> tuple[str | None, Path] | None:
    """Was in ``3dm-venv`` schon liegt: die Fassung («» unbekannt, ``None`` ohne Rhino-Leser) und der freie Name, unter
    dem der Ordner liegen bleibt (A1390). Gelesen werden nur Dateinamen; auch ein Leser, der nicht mehr startet, zählt.

    Liegen mehrere Angaben darin, gilt die fremde: Die eigene von Visbox daneben macht den Ordner nicht zu ihrem."""
    venv = ort(lauf, "rhino").parents[1]
    if venv.is_symlink() or not venv.is_dir():
        return None
    with contextlib.suppress(OSError):
        if not any(venv.iterdir()):
            return None
    da_, eigen = sorted(venv.glob("lib/python*/site-packages/rhino3dm-*.dist-info")), lauf.b("rhino").fassung.split()[-1]
    namen = [p.name[len("rhino3dm-"):-len(".dist-info")] for p in da_]
    fassung = next((n for n in namen if n != eigen), eigen if namen else "")
    if not (name_ok(fassung) and len(fassung) <= 40):
        fassung = ""
    if not namen and not any(venv.glob("lib/python*/site-packages/rhino3dm")):
        fassung = None
    return fassung, _freier_name(venv.with_name(f"3dm-venv-{fassung or 'alt'}"))


def leser_wechsel(lauf: Lauf) -> str:
    """Der Satz, bevor Visbox ersetzt, was in ``3dm-venv`` liegt (A1390); leer, wenn dort nichts liegt."""
    if not (vorhanden := _vorhandener_leser(lauf)):
        return ""
    (alt, ziel), neu, python = vorhanden, lauf.b("rhino").fassung, ort(lauf, "rhino")
    if alt is None:
        satz = f"Im Ordner «3dm-venv» liegt schon eine Umgebung ohne Rhino-Leser; Visbox richtet dort {neu} ein. Die bisherige"
    elif alt == neu.split()[-1]:
        satz = f"Der eingerichtete Rhino-Leser ({neu}) startet nicht; Visbox richtet ihn neu ein. Der bisherige"
    else:
        satz = (f"Eingerichtet ist schon {f'rhino3dm {alt}' if alt else 'ein Rhino-Leser unbekannter Fassung'}; Visbox "
                f"ersetzt ihn durch {neu}. Der bisherige")
    satz += f" bleibt im Ordner «{ziel.name}» liegen"
    if leser_da(python, neu.split()[-1].split(".")[0], lauf.ausfuehren):   # startet und hat dieselbe Hauptfassung
        satz += f"; wer ihn weiter benutzen will, setzt AIIMAGING_3DM_PYTHON auf dessen «{ziel.name}/bin/python»"
    frueher = sorted(p.name for p in python.parents[2].glob("3dm-venv-*") if name_ok(p.name))
    return f"{satz}." + (f" Schon früher weggelegt: «{'», «'.join(frueher)}»." if frueher else "")


@contextlib.contextmanager
def _rhino_sperre(ordner: Path, anlegen: bool = True):
    """Nur ein Lauf zugleich richtet den Rhino-Leser ein (A1390). Die Sperre endet mit dem Prozess, auch nach KILL."""
    fd = os.open(ordner / RHINO_SPERRE, os.O_RDWR | os.O_CLOEXEC | os.O_NOFOLLOW | (os.O_CREAT if anlegen else 0), 0o600)
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise Fehler("ein anderer Lauf von Visbox richtet den Rhino-Leser gerade ein", "Nächster Schritt: warten, bis "
                         "er fertig ist, und «visbox --nur-bausteine» erneut starten.") from None
        yield fd
    finally:
        os.close(fd)


def _merken(fd: int, **stand) -> None:
    """In der Sperrdatei festhalten, was dieser Lauf angelegt hat (``bau``, ``ino``, ``marke``) und ob es fertig ist
    (``ziel``: wohin der bisherige Ordner kommt). ``zeit`` ist die letzte Änderung, die von Visbox stammt, ``leser`` heisst:
    Visbox hat den Leser darin selbst installiert (A1507). Ohne Angaben: nichts mehr offen. Ein halb geschriebener Stand
    gilt als keiner."""
    roh = json.dumps(stand).encode("ascii") if stand else b""
    os.pwrite(fd, roh, 0)
    os.ftruncate(fd, len(roh))
    os.fsync(fd)


def _gemerkt(fd: int) -> tuple[str, int, str | None, str, int, bool] | None:
    """``(bau, ino, ziel, marke, zeit, leser)``; ``marke`` ist leer, wenn eine ältere Fassung geschrieben hat."""
    try:
        d = json.loads(os.pread(fd, 4096, 0))
        bau, ino, ziel, marke = d["bau"], d["ino"], d.get("ziel"), d.get("marke", "")
        zeit = z if type(z := d.get("zeit")) is int else 0
        if type(ino) is int and all(name_ok(n) and n.startswith("3dm-venv") for n in (bau, ziel or bau)):
            return bau, ino, ziel, marke if re.fullmatch(r"[0-9a-f]{32}", marke) else "", zeit, d.get("leser") is True
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        pass
    return None


def _ino(p: Path) -> int | None:
    try:
        return os.lstat(p).st_ino
    except OSError:
        return None


def _kennzeichnen(bau: Path, marke: str) -> None:
    fd = os.open(bau / RHINO_MARKE, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC, 0o600)
    with open(fd, "w", encoding="ascii") as f:
        f.write(marke)
        f.flush()
        os.fsync(f.fileno())       # nach einem Stromausfall stünde es sonst leer da und wiese nichts mehr aus (A1518)


def _bau_anhalten(marke: str, *, zuerst_int: bool = False) -> None:
    """Was die Einrichtung selbst gestartet hat und noch in den halben Ordner schreibt, anhalten: ``venv`` startet die
    Einrichtung von pip als eigenen Prozess, und der überlebt das Ende seines Elternprozesses (A1390).

    Erkannt wird er am Kennzeichen als Standardeingabe, nicht am Pfad in seinem Aufruf: Den hat auch ein Editor, in dem
    jemand eine Datei aus dem Ordner offen hat (A1465).

    ``zuerst_int`` (A1518): pip legt Zwischendateien im Ordner des Systems ab, bis 63 MB. Nach KILL bleiben sie dort
    liegen, nach INT räumt es sie selbst weg; KILL kommt erst, wenn es nach fünf Sekunden noch läuft."""
    ende = time.monotonic() + 10
    hart = ende - 5 if zuerst_int else 0
    gebeten = set()

    def gehoert(pid: str) -> bool:
        eingabe = f"/proc/{pid}/fd/0"
        with contextlib.suppress(OSError):
            if stat.S_ISREG((s := os.stat(eingabe)).st_mode) and s.st_size == len(marke):   # nie ein Terminal, nie eine Pipe
                with open(os.open(eingabe, os.O_RDONLY | os.O_NONBLOCK | os.O_CLOEXEC), "rb") as f:
                    return f.read(len(marke)) == marke.encode("ascii")
        return False
    while marke and time.monotonic() < ende:
        try:
            laufend = [n for n in os.listdir("/proc") if n.isdigit() and int(n) != os.getpid() and gehoert(n)]
        except OSError:
            return
        if not laufend:
            return
        for n in laufend:
            with contextlib.suppress(OSError, AttributeError):
                fd = os.pidfd_open(int(n))
                try:
                    if gehoert(n):   # immer noch derselbe
                        if time.monotonic() >= hart:
                            signal.pidfd_send_signal(fd, signal.SIGKILL)
                        elif n not in gebeten:   # nur einmal: ein zweites INT unterbräche das Wegräumen
                            gebeten.add(n)
                            signal.pidfd_send_signal(fd, signal.SIGINT)
                finally:
                    os.close(fd)
        time.sleep(0.05)


def _wheel_namen() -> tuple[set[str], set[str]]:
    """Die Dateien und Ordner aus den Wheels, mit denen dieses Python pip einrichtet (A1507). Fehlen sie, gilt pip im
    halben Ordner als fremd, und er bleibt liegen."""
    dateien: set[str] = set()
    paket = importlib.util.find_spec("ensurepip")
    orte = [Path(p) / "_bundled" for p in (paket.submodule_search_locations or () if paket else ())]
    if p := sysconfig.get_config_var("WHEEL_PKG_DIR"):
        orte.append(Path(p))
    for w in (w for o in orte for n in ("pip", "setuptools") for w in o.glob(f"{n}-*.whl")):
        with contextlib.suppress(OSError, zipfile.BadZipFile), zipfile.ZipFile(w) as z:
            dateien.update(n for n in z.namelist() if not n.endswith("/"))
    return dateien, {str(o) for n in dateien for o in PurePosixPath(n).parents} - {"."}


def _im_bau(bau: Path):
    """Alles im halben Ordner, ohne einem Verweis zu folgen: ``(Name ab dem Ordner, lstat)``."""
    offen = [""]
    while offen:
        ort_ = offen.pop()
        with os.scandir(bau / ort_) as eintraege:
            for e in sorted(eintraege, key=lambda e: e.name):
                s = e.stat(follow_symlinks=False)
                yield (name := f"{ort_}{e.name}"), s
                if stat.S_ISDIR(s.st_mode):
                    offen.append(f"{name}/")


def _letzte_aenderung(bau: Path) -> int:
    """Wann sich im halben Ordner zuletzt eine Datei änderte; die Uhr dafür ist die des Dateisystems."""
    return max((s.st_ctime_ns for _, s in _im_bau(bau) if not stat.S_ISDIR(s.st_mode)), default=0)


def _fremdes_im_bau(bau: Path, marke: str, zeit: int, leser: bool) -> str | None:
    """Was im halben Ordner nicht nachweislich von Visbox stammt (A1465, A1507): der erste Fund, «» ohne einen einzelnen,
    ``None``, wenn alles eigen ist. Nur dann wird gelöscht.

    Eigen ist, was nach Ort und Name von ``venv``, pip oder dem Leser stammt und sich nach ``zeit`` nicht mehr änderte (0:
    unbekannt). Im Paket des Lesers zählt die Zeit nicht; daran schreibt pip nach dem letzten Vermerk. Hat ihn
    jemand von Hand installiert und nicht Visbox (``leser``), ist er fremd.

    Auch wer ``python -m venv`` noch einmal über denselben Ordner laufen lässt, hat ihn sich genommen: Das Kennzeichen
    bleibt dabei stehen, aber «pyvenv.cfg» nennt dann nicht mehr den Namen, den Visbox angibt."""
    def lies(name: str) -> str:
        fd = os.open(bau / name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC)   # eine Pipe wartete sonst
        with open(fd, encoding="utf-8") as f:
            return f.read(65536)
    fassung = next(b.fassung for b in BAUSTEINE if b.schluessel == "rhino").split()[-1]
    leser_, info = "rhino3dm", f"rhino3dm-{fassung}.dist-info"
    dateien, ordner = _wheel_namen()
    ordner |= {leser_, info, f"{info}/licenses"}

    def eigen(name: str, s: os.stat_result) -> bool:
        paket = re.fullmatch(r"lib/python3\.\d+/site-packages/(.+)", name)
        rel = paket[1] if paket else ""
        oben, _, blatt = rel.rpartition("/")
        if stat.S_ISLNK(s.st_mode):
            ziel = os.readlink(bau / name)
            return bool(RHINO_VERWEISE.fullmatch(name)) and (
                ziel == "lib" if name == "lib64" else os.path.basename(ziel).startswith("python"))
        if stat.S_ISDIR(s.st_mode):
            if not paket:
                return bool(RHINO_ORDNER.fullmatch(name))
            return rel in ordner or blatt == "__pycache__" and (not oben or oben in ordner)
        if not stat.S_ISREG(s.st_mode):
            return False
        if oben.rpartition("/")[2] == "__pycache__" and (u := UEBERSETZT.fullmatch(blatt)):
            quelle = f"{oben[:-len('__pycache__')]}{u[1]}.py"
            return quelle in dateien or quelle == f"{leser_}/__init__.py"
        angabe = oben in ordner and oben.endswith(".dist-info") and PIP_ANGABEN.fullmatch(blatt)
        if rel == f"{info}/RECORD":
            if not leser:
                # Zwischen dem Ende von pip und dem Vermerk: Der Ordner trägt noch die Rechte, die nur Visbox vergibt.
                return stat.S_IMODE(os.lstat((bau / name).parent).st_mode) == 0o777 & ~LESER_UMASK
        elif angabe and (oben == info or angabe[2]):
            return True
        elif oben == leser_ and LESER_DATEIEN.fullmatch(blatt) or (
                rel.startswith(f"{info}/") and LESER_ANGABEN.fullmatch(rel[len(info) + 1:])):
            return True
        elif not (RHINO_DATEIEN.fullmatch(name) or rel in dateien or angabe):
            return False
        return not zeit or s.st_ctime_ns <= zeit
    try:
        if not marke or lies(RHINO_MARKE) != marke:
            return ""
        for name, s in _im_bau(bau):
            if not eigen(name, s):
                return name
        # ``venv`` schreibt die Datei in einem Zug; leer ist sie nur nach einem Abbruch genau darin.
        if (bau / "pyvenv.cfg").exists() and (cfg := lies("pyvenv.cfg")) and "prompt = '3dm-venv'" not in cfg:
            return "pyvenv.cfg"
        return None
    except (OSError, ValueError):
        return ""


def _bau_weg(fd: int, bau: Path, ino: int, marke: str) -> str:
    """Den halben Ordner entfernen, den Visbox selbst angelegt hat, und nur diesen. Was nicht nachweislich von ihr stammt,
    bleibt; dann kommt der Satz dazu zurück (A1465)."""
    _bau_anhalten(marke)
    satz = ""
    if _ino(bau) == ino:
        zeit, leser = stand[4:] if (stand := _gemerkt(fd)) else (0, False)
        if (fund := _fremdes_im_bau(bau, marke, zeit, leser)) is None:
            # DAS KENNZEICHEN ZULETZT: Bricht das Wegräumen ab, erkennt der nächste Lauf den Rest noch.
            for p in bau.iterdir():
                if p.is_dir() and not p.is_symlink():
                    shutil.rmtree(p, ignore_errors=True)
                elif p.name != RHINO_MARKE:
                    _weg(p)
            with contextlib.suppress(OSError):
                if os.listdir(bau) == [RHINO_MARKE]:
                    os.unlink(bau / RHINO_MARKE)
                    os.rmdir(bau)
        else:
            was = ("ein Rhino-Leser, der" if any(bau.glob("lib/python*/site-packages/rhino3dm-*.dist-info/RECORD")) else
                   "eine Umgebung ohne Rhino-Leser, die" if (bau / "pyvenv.cfg").exists() else "etwas, das")
            satz = (f"Ein früherer Lauf brach beim Einrichten des Rhino-Lesers ab. Im Ordner «{bau.name}» liegt {was} "
                    "nicht nachweislich von Visbox stammt; gelöscht wird dort nichts, der Inhalt bleibt liegen."
                    + (f" Nicht von Visbox: «{fund}»." if fund and fund.isprintable() and len(fund) <= 160 else ""))
    if satz or _ino(bau) != ino:
        with contextlib.suppress(OSError):
            _merken(fd)
    return satz


def _pfade_nachfuehren(ordner: Path, von: Path, nach: Path) -> None:
    """Die Startdateien in ``bin`` (pip, activate) nennen den Ort, an dem die Umgebung entstand. Nach dem Umbenennen
    wirkte «bin/pip» des bisherigen Lesers sonst auf den neuen (A1390)."""
    muster = re.compile(re.escape(os.fsencode(von)) + rb"(?![\w.-])")
    with contextlib.suppress(OSError):
        for p in sorted((ordner / "bin").iterdir()):
            if p.is_symlink() or not p.is_file() or p.stat().st_size > 1_000_000 or b"\0" in (roh := p.read_bytes()):
                continue
            neu = muster.sub(lambda _: os.fsencode(nach), roh)
            if neu != roh:
                teil = p.with_name(p.name + ".teil")
                try:
                    teil.write_bytes(neu)
                    shutil.copymode(p, teil)
                    os.replace(teil, p)
                finally:
                    _weg(teil)


def _vertauschen(a: Path, b: Path) -> bool:
    """Zwei Ordner in einem einzigen Schritt vertauschen (``renameat2``, Linux). ``False``, wenn das Dateisystem es nicht
    kann; dann ist nichts geschehen."""
    try:
        ruf = ctypes.CDLL(None, use_errno=True).renameat2
    except (AttributeError, OSError):
        return False
    if ruf(-100, os.fsencode(a), -100, os.fsencode(b), 2) == 0:   # AT_FDCWD, RENAME_EXCHANGE
        return True
    if (nr := ctypes.get_errno()) in (errno.ENOSYS, errno.EINVAL, errno.EOPNOTSUPP):
        return False
    raise OSError(nr, os.strerror(nr))


def _alten_weglegen(bau: Path, venv: Path, ziel: Path) -> Path | None:
    """Nach dem Tausch liegt der bisherige Ordner unter dem Namen des Baus; er bekommt seinen eigenen. Ein leerer fällt weg."""
    if os.path.lexists(bau):
        with contextlib.suppress(OSError):
            os.rmdir(bau)   # gelingt nur, wenn nichts darin liegt
            return None
        try:
            os.rename(bau, ziel := _freier_name(ziel))
        except OSError:
            return bau
    _pfade_nachfuehren(ziel, venv, ziel)
    return ziel


def _einsetzen(fd: int, bau: Path, venv: Path, ziel: Path, marke: str) -> Path | None:
    """Der fertige neue Leser kommt an seinen Platz (A1390). Zurück: wo der bisherige liegt."""
    _merken(fd, bau=bau.name, ino=_ino(bau), marke=marke, leser=True)   # ohne Zeit: Gleich ändert Visbox selbst etwas
    _pfade_nachfuehren(bau, bau, venv)
    _merken(fd, bau=bau.name, ino=_ino(bau), ziel=ziel.name, marke=marke, zeit=_letzte_aenderung(bau), leser=True)
    if not _vertauschen(bau, venv):   # in zwei Schritten; bricht es dazwischen ab, vollendet ihn rhino_aufraeumen
        os.rename(venv, ziel)
        try:
            os.rename(bau, venv)
        except OSError:
            os.rename(ziel, venv)
            raise
    liegt = _alten_weglegen(bau, venv, ziel)
    if liegt != bau:
        with contextlib.suppress(OSError):   # getauscht ist schon
            _merken(fd)
            _weg(venv / RHINO_MARKE)   # ERST DANACH: Solange der Vermerk steht, weist das Kennzeichen den Ordner aus
    return liegt


def rhino_aufraeumen(ordner: Path) -> str:
    """Einen hart beendeten Lauf aufräumen, damit am Platz des Lesers ein ganzer steht (A1390); der Satz dazu oder leer.

    Halbfertiges von Visbox selbst fällt weg. War der neue fertig, der Wechsel aber nicht, wird er vollendet, sofern der
    neue startet; nach einem Stromausfall kann er beschädigt sein, und dann gilt der bisherige (A1465). Läuft gerade ein
    anderer Lauf, geschieht nichts. Strg+C wirkt, solange der neue zur Probe startet; dann bleibt alles, wie es war (A1507)."""
    try:
        with _gesperrt() as maske, _rhino_sperre(ordner, anlegen=False) as fd:
            if not (stand := _gemerkt(fd)):
                return ""
            venv, bau, ino, marke = ordner / "3dm-venv", ordner / stand[0], stand[1], stand[3]
            if bau == venv and any(venv.glob("lib/python*/site-packages/rhino3dm-*.dist-info/RECORD")):
                _bau_anhalten(marke)
                _merken(fd)   # inzwischen steht ein Leser darin, vielleicht von Hand: kein halber Ordner mehr
                _weg(venv / RHINO_MARKE)
                return ""
            if stand[2] is None or (_ino(venv) != ino and os.path.lexists(venv)):
                return _bau_weg(fd, bau, ino, marke)
            ziel, getauscht = ordner / stand[2], _ino(venv) == ino
            neu, bisher = (venv, bau) if getauscht and os.path.lexists(bau) else (venv if getauscht else bau, ziel)
            if _ino(neu) != ino:
                return ""
            startet = True
            if os.path.lexists(bisher):
                with _durchlaessig(maske):
                    # Jede Fassung zählt: Der Vermerk kann aus einer Zeit stammen, als Visbox eine andere verlangte (A1507).
                    # In eigener Gruppe: Strg+C im Terminal trifft nur Visbox. Träfe es den Leser, hiesse es «startet nicht».
                    startet = leser_da(neu / "bin" / "python", "",
                                       lambda *a, **k: subprocess.run(*a, start_new_session=True, **k))
                _pruefe()
            if not startet:
                if bisher == bau:
                    if not _vertauschen(venv, bau):
                        return ""
                else:
                    if getauscht:
                        os.rename(venv, bau)
                    os.rename(ziel, venv)
                    _pfade_nachfuehren(venv, ziel, venv)
                satz = _bau_weg(fd, bau, ino, marke)
                return ("Ein früherer Lauf brach mitten im Wechsel des Rhino-Lesers ab, und der neue startet nicht. Der "
                        "bisherige steht wieder an seinem Platz." + (f" {satz}" if satz else ""))
            if not getauscht:
                os.rename(bau, venv)
            if (liegt := _alten_weglegen(bau, venv, ziel)) != bau:
                _merken(fd)
                _weg(venv / RHINO_MARKE)
            return ("Ein früherer Lauf brach mitten im Wechsel des Rhino-Lesers ab; Visbox hat ihn vollendet."
                    + (f" Der bisherige liegt im Ordner «{liegt.name}»." if liegt else ""))
    except (OSError, Fehler):
        return ""


def hole_rhino(lauf: Lauf) -> None:
    """Der Rhino-Leser in seiner eigenen Umgebung ``3dm-venv`` (A1365).

    Hierher führt nur, was ``da`` als unbrauchbar kennt. Liegt am Platz schon etwas, entsteht der neue vollständig daneben
    und wird erst eingesetzt, wenn er startet; der bisherige Ordner bleibt unter eigenem Namen liegen (A1390)."""
    def tun(argv: list[str], env: dict, frist: int, eingabe: Path | None = None, **mehr) -> str | None:
        try:
            with open(eingabe or os.devnull, "rb") as f:
                r = lauf.ausfuehren(argv, capture_output=True, text=True, env=env, timeout=frist, stdin=f, **mehr)
        except (OSError, subprocess.SubprocessError) as e:
            return type(e).__name__
        if r.returncode == 0:
            return None
        text = (r.stderr or r.stdout or "").strip()
        if "DO NOT MATCH THE HASHES" in text:
            raise Fehler("die Prüfsumme stimmt nicht; nichts davon wurde eingerichtet")
        return " ".join(text.splitlines()[-3:])
    py = ort(lauf, "rhino")
    venv = py.parents[1]
    if tun([lauf.python, "-I", "-c", RHINO_PYTHON], _sauber_env(), 60) is not None:
        raise Fehler("der Rhino-Leser braucht Python 3.11 oder neuer in der üblichen Bauart (CPython mit GIL), und "
                     "Visbox läuft hier mit einem anderen",
                     "Nächster Schritt: Python 3.12 installieren und Visbox damit neu einrichten («./install-linux.sh "
                     "--python <Pfad>»), danach «visbox --nur-bausteine». Alles andere läuft auch ohne den Leser.")
    if venv.is_symlink():
        raise Fehler("der Ordner «3dm-venv» ist eine Verknüpfung; Visbox leert keinen fremden Ordner",
                     "Nächster Schritt: die Verknüpfung entfernen und «visbox --nur-bausteine» erneut starten.")
    anlegen = ("die Umgebung 3dm-venv liess sich nicht anlegen (das Paket python3-venv fehlt, der Platz ist voll, oder der "
               "Ordner gehört einem anderen Konto): ")
    with _rhino_sperre(lauf.ordner) as sperre:
        if da(lauf, "rhino"):   # ein anderer Lauf war eben fertig
            return
        vorhanden = _vorhandener_leser(lauf)
        bau = _freier_name(venv.with_name("3dm-venv-neu")) if venv.is_dir() else venv
        try:
            os.mkdir(bau)
        except OSError as e:
            if _voll(e):
                raise
            raise Fehler(anlegen + type(e).__name__) from None
        ino, marke = _ino(bau), secrets.token_hex(16)
        try:
            _kennzeichnen(bau, marke)
        except BaseException:   # noch ist nichts darin als das Kennzeichen
            _weg(bau / RHINO_MARKE)
            with contextlib.suppress(OSError):
                os.rmdir(bau)
            raise
        try:
            _merken(sperre, bau=bau.name, ino=ino, marke=marke)
            if (grund := tun([lauf.python, "-I", "-m", "venv", str(bau), "--prompt", venv.name], _sauber_env(), 600, bau / RHINO_MARKE)) is not None:
                raise Fehler(anlegen + grund)
            with contextlib.suppress(OSError):
                _merken(sperre, bau=bau.name, ino=ino, marke=marke, zeit=_letzte_aenderung(bau))
            with tempfile.TemporaryDirectory(prefix="visbox-rhino-") as tmp:
                anf = Path(tmp) / "anforderungen-rhino.txt"
                anf.write_text(lauf.rhino_anforderungen, encoding="utf-8")
                grund = tun([str(bau / "bin" / "python"), "-I", "-m", "pip", "install", "--isolated", "--no-input",
                             "--disable-pip-version-check", "--require-hashes", "--only-binary=:all:", "--index-url", PIP_INDEX,
                             "-r", str(anf)], pip_umgebung(), 900, bau / RHINO_MARKE, umask=LESER_UMASK)
            if grund is not None:
                raise Fehler(f"pip hat den Rhino-Leser nicht installiert (Netz oder zu wenig Platz): {grund}")
            with contextlib.suppress(OSError):
                _merken(sperre, bau=bau.name, ino=ino, marke=marke, zeit=_letzte_aenderung(bau), leser=True)
                rechte = stat.S_IMODE((bau / "lib").stat().st_mode)
                for name, s in _im_bau(bau):   # folgt keinem Verweis; ein Ordner mit anderen Rechten ist nicht von Visbox
                    if stat.S_ISDIR(s.st_mode) and stat.S_IMODE(s.st_mode) == 0o777 & ~LESER_UMASK:
                        os.chmod(bau / name, rechte)
            if not leser_da(bau / "bin" / "python", lauf.b("rhino").fassung.split()[-1], lauf.ausfuehren):
                raise Fehler("der Rhino-Leser startet nach der Installation nicht")
            with _gesperrt():
                if bau == venv:
                    with contextlib.suppress(OSError):   # der Leser steht; die Sperrdatei macht daraus keinen Fehlschlag
                        _merken(sperre)
                        _weg(venv / RHINO_MARKE)
                    return
                liegt = _einsetzen(sperre, bau, venv, vorhanden[1] if vorhanden else _freier_name(venv.with_name("3dm-venv-alt")), marke)
        except BaseException:
            with _gesperrt():
                satz = _bau_weg(sperre, bau, ino, marke)
            if satz:
                print(f"  {satz}", flush=True)
            if vorhanden:
                print("  Der bisherige Rhino-Leser steht unverändert an seinem Platz.", flush=True)
            raise
        if liegt:
            print(f"  Der bisherige Rhino-Leser liegt im Ordner «{liegt.name}».", flush=True)


def fehlt(lauf: Lauf) -> dict[str, tuple[int, int]]:
    """Was ein Lauf jetzt holt (A1341): ``{baustein: (dateien, bytes)}``, nur für unvollständige Bausteine. Eine
    IFC-Umgebung, zu der das Python nicht passt, holt er nicht (A1582)."""
    offen: dict[str, tuple[int, int]] = {}
    for k in GEHOLT:
        if da(lauf, k):
            continue
        if k == "ifc" and ifc_python_fehlt(lauf)[0]:
            continue
        if k in ("ifc", "rhino"):
            offen[k] = (0, IFC_GROESSE if k == "ifc" else RHINO_GROESSE)
            continue
        d = lauf.d(k)
        if k == "himmel":
            d = [f for f in d if not (lauf.ordner / k / f.datei).is_file()]
        elif k == "material":
            d = [f for f in d if not _karten_da(lauf, f)]
        offen[k] = (len(d), sum(f.groesse for f in d))
    return offen


#: Was ein Baustein auf der Platte belegt, als Vielfaches des Geladenen (gemessen 22.12.2026). Die Archive bleiben
#: liegen: Blender 383 MB als Archiv und 1243 MB entpackt, Texturen im Zip und noch einmal als Karten; der
#: Rhino-Leser 4 MB geladen, mit pip in seiner Umgebung bis 40 MB; die Gegenlesung nennt bis 54 MB (A1390).
PLATZ_FAKTOR = {"blender": 4.3, "ifc": 4.3, "himmel": 1.0, "material": 1.7, "rhino": 15.0}


def platzbedarf(lauf: Lauf, offen: dict[str, tuple[int, int]]) -> int:
    """Bytes, die der Lauf auf der Platte braucht (A1364)."""
    return sum(round(n * PLATZ_FAKTOR[k]) for k, (_, n) in offen.items())


def _gb(n: int, auf: bool = True) -> str:
    return f"{(-(-n // 10**8) if auf else n // 10**8) / 10:.1f}".replace(".", ",")


def umfang(lauf: Lauf, offen: dict[str, tuple[int, int]]) -> str:
    """«rund 713 MB: Blender 384 MB, …» (MB zu 10^6 Bytes, aufgerundet, wie der Browser sie nennt)."""
    def mb(n: int) -> int:
        return -(-n // 1_000_000)
    teile = [f"{lauf.b(k).name} {mb(n)} MB" + (f" ({z} Dateien)" if z > 1 else "") for k, (z, n) in offen.items()]
    return f"rund {mb(sum(n for _, n in offen.values()))} MB: {', '.join(teile)}"


def angaben(lauf: Lauf, offen: dict[str, tuple[int, int]]) -> str:
    """Je Baustein, der geholt wird, eine Zeile mit Grösse, Fassung, Lizenz und Quelle (A1365); ersetzt er einen anderen
    Rhino-Leser, steht das darunter (A1390)."""
    zeilen = [f"  {b.name}: {-(-n // 1_000_000)} MB, {b.fassung}, Lizenz {b.lizenz}, Quelle {b.bezug}"
              for b, n in ((lauf.b(k), n) for k, (_, n) in offen.items())]
    wechsel = leser_wechsel(lauf) if "rhino" in offen else ""
    return "\n".join(zeilen + [f"  {wechsel}"] * bool(wechsel))


def _frage(text: str) -> bool:
    """Eine Frage am Terminal; nur ein ausdrückliches Ja zählt (A1365). Gewartet wird in kurzen Versuchen: die
    Signalbehandler werfen nie, und ``input`` bliebe nach Strg+C stehen."""
    print(text, end="", flush=True)
    while not select.select([sys.stdin], [], [], VERSUCH_S)[0]:
        _pruefe()
    try:
        return sys.stdin.readline().strip().lower() in ("j", "ja", "y", "yes")
    except (OSError, ValueError):   # Terminal zu, keine lesbaren Zeichen
        return False


HOLER = {"blender": hole_blender, "ifc": hole_ifc, "himmel": hole_himmel, "material": hole_material,
         "rhino": hole_rhino}


def bericht(k: str, zustand: str, text: str) -> None:
    print(f"  {k:<10s} {zustand:<12s} {text}", flush=True)


def zeigen(lauf: Lauf) -> int:
    tabelle_pruefen(lauf)
    print("Bausteine nach der Installation (Fassung, Lizenz und Prüfsumme: HINWEIS-LIZENZEN.txt, Abschnitt 5):")
    for k in ORDNUNG:
        b = lauf.b(k)
        if da(lauf, k):
            bericht(k, "vorhanden", f"{b.name} {b.fassung}")
        elif k == "rhino" and (wechsel := leser_wechsel(lauf)):
            bericht(k, "verlangt", f"{wechsel} Das geschieht erst mit «visbox --nur-bausteine».")
        elif k == "ifc" and (python := ifc_python_fehlt(lauf))[0]:
            bericht(k, "verlangt", f"{b.name} fehlt: {python[0]}. {python[1]}")
        elif b.zustand == "geholt":
            bericht(k, "verlangt", f"{b.name} fehlt noch. Mit «visbox --nur-bausteine» holt Visbox "
                                   f"es von {b.bezug} ({b.fassung}, {b.lizenz}).")
        else:
            bericht(k, "verlangt", f"{b.satz} Bezugsort: {b.bezug} ({b.fassung}, {b.lizenz})")
    if offen := fehlt(lauf):
        print(f"Alle auf einmal holen (ausser Umfeld-Modellen und Sprachmodell): visbox --nur-bausteine, oder beim "
              f"Installieren ./install-linux.sh --bausteine ({umfang(lauf, offen)}; Netz nur jetzt)")
    return 0


def _schreibbar(p: Path) -> bool:
    d = p
    while not d.exists():
        d = d.parent
    return d.is_dir() and os.access(d, os.W_OK)


#: Die Namen, unter denen Visbox die Orte liest. Nur diese fünf gelten in ``umgebung.sh``.
ORTSNAMEN = {"blender": "AIIMAGING_BLENDER", "ifc": "AIIMAGING_IFC_PYTHON", "himmel": "AIIMAGING_HIMMEL_ORDNER",
             "material": "AIIMAGING_MATERIAL_ORDNER", "umfeld": "AIIMAGING_UMFELD_ORDNER"}
MAX_UMGEBUNG = 64 * 1024
SATZ_UMGEBUNG = ("Die Datei «umgebung.sh» mit den Orten der Bausteine {}; sie gilt nicht, und nichts daraus wurde "
                 "ausgeführt. Nächster Schritt: «visbox --nur-bausteine» schreibt sie neu, Geholtes bleibt.")


def umgebungsdatei(lauf: Lauf) -> None:
    ziel = lauf.ordner / "umgebung.sh"
    zeilen = ["# Von Visbox geschrieben (A1206, A1229): die Orte der Bausteine.",
              "# «visbox» liest diese Datei beim Start selbst (A1341). Nur für andere Programme laden mit:",
              f"#   . {shlex.quote(str(ziel))}"]
    for k, name in ORTSNAMEN.items():
        p = ort(lauf, k)
        # Ordner mit einzelnen Bildern sind auch unvollständig brauchbar: die Vorschau braucht nur 2k.
        if k == "umfeld" or (p.is_dir() if k in ("himmel", "material") else da(lauf, k)):
            zeilen.append(f"export {name}={shlex.quote(str(p))}")
    teil = ziel.with_name(ziel.name + ".teil")
    try:
        teil.write_text("\n".join(zeilen) + "\n", encoding="utf-8")
        os.replace(teil, ziel)
    finally:
        _weg(teil)


def _umgebung_text(datei: Path) -> str | None:
    """Der Text der Datei; ``None``, wenn es keine gibt. ``ValueError`` mit dem Grund, wenn sie nicht gelten darf."""
    try:
        fd = os.open(datei, os.O_RDONLY | os.O_NONBLOCK | os.O_CLOEXEC)   # ein Rohr hält den Start nicht an
    except (FileNotFoundError, NotADirectoryError):
        return None
    except OSError:
        raise ValueError("ist nicht lesbar") from None
    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode):
            raise ValueError("ist keine gewöhnliche Datei")
        if st.st_uid != os.geteuid() or st.st_mode & stat.S_IWOTH:
            raise ValueError("gehört einem anderen Konto oder ist für alle beschreibbar")
        roh = b""
        while len(roh) <= MAX_UMGEBUNG and (stueck := os.read(fd, MAX_UMGEBUNG)):
            roh += stueck
    except OSError:
        raise ValueError("ist nicht lesbar") from None
    finally:
        os.close(fd)
    if len(roh) > MAX_UMGEBUNG:
        raise ValueError("ist viel zu gross")
    try:
        return roh.decode("utf-8")
    except UnicodeDecodeError:
        raise ValueError("ist beschädigt") from None


def orte_lesen(ordner: Path) -> tuple[dict[str, str], str | None]:
    """Die Orte aus ``umgebung.sh`` als Daten lesen (A1341): ``(orte, satz)``.

    Nichts wird ausgeführt. Es gelten nur Zeilen der Form, die ``umgebungsdatei`` schreibt: ein Name aus
    ``ORTSNAMEN`` und ein Pfad im Ordner der Bausteine. Eine einzige andere Zeile, und die ganze Datei gilt nicht;
    dann sagt ``satz``, was zu tun ist (ohne Pfad, Regel 3). Ein Ort, an dem nichts mehr liegt, fällt still weg:
    der Selbsttest nennt den Baustein dann als fehlend."""
    orte: dict[str, str] = {}
    try:
        text = _umgebung_text(ordner / "umgebung.sh")
        for zeile in (text or "").split("\n"):
            worte = shlex.split(zeile, comments=True)
            if not worte:
                continue
            name, gleich, wert = worte[-1].partition("=")
            if len(worte) != 2 or worte[0] != "export" or not gleich or name not in ORTSNAMEN.values():
                raise ValueError("ist beschädigt oder nicht von Visbox geschrieben")
            if "\0" in wert or ".." in Path(wert).parts or ordner not in Path(wert).parents:
                raise ValueError("nennt einen Ort ausserhalb des Ordners der Bausteine")
            orte[name] = wert
    except ValueError as e:   # auch shlex: offenes Anführungszeichen
        grund = str(e) if str(e).startswith(("ist ", "gehört ", "nennt ")) else "ist beschädigt"
        return {}, SATZ_UMGEBUNG.format(grund)
    return {n: w for n, w in orte.items() if os.path.exists(w)}, None


def _halbe_namen(dateien: tuple) -> list[str]:
    """Jeder Name, unter dem Visbox im Ordner der Bausteine etwas halb liegen lassen kann (A1393)."""
    namen = ["umgebung.sh.teil"]
    for f in dateien:
        if f.schluessel == "blender":
            namen.append(f"blender/_geladen/{f.datei}.teil")
        elif f.schluessel == "material":
            namen.append(f"material/_zips/{f.datei}.teil")
            namen += [f"material/{f.name}__{f.datei.removesuffix('.zip')}_{k}.jpg.teil" for k in KARTEN]
        else:
            namen.append(f"{f.schluessel}/{f.datei}.teil")
    return namen


def _betretbar(ordner: Path, ziel: Path) -> bool:
    """Ob vom Ordner der Bausteine bis ``ziel`` nichts eingehängt oder verknüpft ist, wie in A1391."""
    from aiimaging import gewichte_abruf as regel
    try:
        return not any(p.is_symlink() or regel._eingehaengt(p) for p in (ziel, *ziel.parents)
                       if p.is_relative_to(ordner))
    except OSError:            # nicht da
        return False


def _halbe_weg(ordner: Path, dateien: tuple = DATEIEN) -> None:
    """Nur entfernen, was Visbox selbst halb liegen liess; eine fremde «plan.teil» bleibt (A1393)."""
    from aiimaging import gewichte_abruf as regel
    with _gesperrt():   # A1239: kein Signal hält das Aufräumen an, bis die .teil-Dateien weg sind
        for name in _halbe_namen(dateien):
            p = ordner / name
            if p.is_file() and _betretbar(ordner, p.parent):
                _weg(p)
        with contextlib.suppress(OSError):   # noch kein Ordner, oder nicht lesbar
            for p in list((ordner / "blender").iterdir()) if _betretbar(ordner, ordner / "blender") else ():
                if re.fullmatch(r"\.entpackt-[a-z0-9_]{8}", p.name) and p.is_dir():   # so benennt sie mkdtemp
                    regel._entferne(p)


def holen(lauf: Lauf, *, fragen: bool = False) -> int:
    """Holt, was fehlt. Mit ``fragen`` erst nach einem Ja (A1365); ohne gilt der Aufruf selbst als Zustimmung."""
    lauf = dataclasses.replace(lauf, ausfuehren=_wachsam(lauf.ausfuehren))
    tabelle_pruefen(lauf)
    if not _schreibbar(lauf.ordner):
        raise Abgewiesen(f"in {lauf.ordner} kann nicht geschrieben werden. Nächster Schritt: die Rechte des "
                         "eigenen Heimordners prüfen.")
    d = lauf.ordner
    while not d.exists():
        d = d.parent
    for aufraeumen in (rhino_aufraeumen, ifc_aufraeumen):
        if satz := aufraeumen(lauf.ordner):
            print(satz, flush=True)
    offen = fehlt(lauf)
    python = ("", "") if "ifc" not in GEHOLT or "ifc" in offen or da(lauf, "ifc") else ifc_python_fehlt(lauf)
    if python[0]:   # vor dem ersten Abruf und vor der Frage (A1582)
        print(f"Die IFC-Umgebung lässt sich hier nicht einrichten, denn {python[0]}. Dafür wird nichts geladen. {python[1]}", flush=True)
    if "blender" in offen and shutil.disk_usage(d).free < MIN_FREI:   # wer nur Kleines holt, braucht keine 2 GB
        raise Abgewiesen(f"in {lauf.ordner} ist weniger als 2 GB frei; Blender und die übrigen Bausteine "
                         "brauchen zusammen rund 2 GB. Nächster Schritt: Platz schaffen und "
                         "«visbox --nur-bausteine» erneut starten.")
    platz = platzbedarf(lauf, offen)
    if shutil.disk_usage(d).free < platz:
        raise Abgewiesen(f"für das, was noch fehlt, braucht es {_gb(platz)} GB, frei sind "
                         f"{_gb(shutil.disk_usage(d).free, auf=False)} GB. Nächster Schritt: Platz schaffen und "
                         "«visbox --nur-bausteine» erneut starten.")
    try:
        (lauf.ordner / "umfeld").mkdir(parents=True, exist_ok=True)
    except OSError:
        raise Abgewiesen(f"{lauf.ordner} liess sich nicht anlegen. Nächster Schritt: die Rechte des eigenen "
                         "Heimordners prüfen.") from None
    if offen and fragen:
        print(f"Zu holen: {umfang(lauf, offen)}\n{angaben(lauf, offen)}")
        if not _frage("Jetzt holen? (j/N) "):
            _pruefe()
            print("Nichts geholt. «visbox --nur-bausteine» fragt jederzeit wieder.")
            return 0
    if offen:
        print(f"Hole die Bausteine, {umfang(lauf, offen)}. Das Netz wird nur jetzt gebraucht; jede Datei wird gegen "
              "ihre Prüfsumme geprüft.", flush=True)
        if not fragen:
            print(angaben(lauf, offen), flush=True)
    else:
        print("Alle anderen Bausteine sind da, es wird nichts geholt." if python[0] else
              "Alle Bausteine sind da, es wird nichts geholt.", flush=True)
    status: dict[str, tuple[str, str]] = {}
    fehler = 0
    for k in GEHOLT:
        _pruefe()   # sichere Stelle: zwischen zwei Bausteinen (A1239 R2)
        b = lauf.b(k)
        if da(lauf, k):
            status[k] = ("vorhanden", f"{b.name} {b.fassung}")
            continue
        if k == "ifc" and python[0]:   # der ganze Satz steht oben
            fehler += 1
            status[k] = ("abgebrochen", f"{b.name}: {python[0]}")
            continue
        print(f"{b.name} ...", flush=True)
        try:
            try:
                HOLER[k](lauf)
            except OSError as e:   # die Platte, nicht die Quelle: ein Satz statt eines Python-Fehlers (A1364)
                raise Fehler(SATZ_VOLL if _voll(e) else
                             f"der Zugriff auf eine Datei scheiterte ({type(e).__name__})") from None
            status[k] = ("geholt", f"{b.name} {b.fassung}, {b.lizenz}")
            with contextlib.suppress(OSError):   # gleich eintragen: ein späterer Abbruch nimmt den Ort nicht mit
                umgebungsdatei(lauf)
        except Fehler as e:
            _pruefe()   # ein vom Wecker angehaltener Kindprozess ist ein Abbruch, kein Fehler des Bausteins
            fehler += 1
            status[k] = ("abgebrochen", f"{b.name}: {e}")
            print(f"Visbox-Bausteine: Baustein {b.name} abgebrochen: {e}. {e.schritt or SATZ_NEU}", file=sys.stderr, flush=True)
        finally:
            _halbe_weg(lauf.ordner, lauf.dateien)
    try:
        umgebungsdatei(lauf)
    except OSError as e:
        print(f"Visbox-Bausteine: die Datei {lauf.ordner}/umgebung.sh liess sich nicht schreiben. Nächster "
              f"Schritt: {'Platz schaffen' if _voll(e) else 'die Rechte prüfen'} und «visbox --nur-bausteine» erneut starten.", file=sys.stderr)
    print("Bausteine:")
    for k in GEHOLT:
        bericht(k, *status[k])
    for k in ("umfeld", "sprache"):
        b = lauf.b(k)
        bericht(k, "verlangt", f"{b.satz} Bezugsort: {b.bezug} ({b.fassung}, {b.lizenz})")
    if (lauf.ordner / "umgebung.sh").is_file():
        print(f"Die Orte für Visbox stehen in {lauf.ordner}/umgebung.sh; «visbox» liest sie beim Start selbst, auch "
              "in einem neuen Terminal. Nur für andere Programme laden mit:  "
              f". {shlex.quote(str(lauf.ordner / 'umgebung.sh'))}")
    return 3 if fehler else 0


def main(argv: list[str] | None = None) -> int:
    """Der Einstieg für ``install-linux.sh``; nimmt nur die feste Tabelle dieses Moduls."""
    ap = argparse.ArgumentParser(prog="python -I -m aiimaging.bausteine",
                                 description="Bausteine von Visbox holen (nur aus der festen Tabelle).")
    ap.add_argument("--zeigen", action="store_true", help="nur sagen, was fehlt; ohne Netz, ändert nichts")
    ap.add_argument("--fragen", action="store_true", help="erst zeigen, was geholt wird, und auf ein Ja warten")
    a = ap.parse_args(argv)
    lauf = Lauf(ordner=datenordner() / "visbox" / "bausteine")
    # HUP (Terminal geschlossen), INT und TERM gleich: aufräumen, Satz, Ausgang 130 (A1234, G-A1232 R2 Rest R1)
    alt = {s: signal.getsignal(s) for s in ABBRUCHSIGNALE}
    _MARKE.clear()
    los, ende = threading.Event(), threading.Event()
    # Der Wecker steht bereit, bevor ein Signal kommen kann; der Behandler startet nichts. Der Faden erbt eine
    # Maske mit gesperrten Abbruchsignalen: der Kern stellt sie dann nur dem Hauptfaden zu. Träfe eines den
    # Weckfaden, kehrte der Hauptfaden aus einem wartenden ``select`` nicht zurück und der Behandler liefe erst,
    # wenn das Warten von selbst endet (Fund A1239 R2: pip lief 60 s weiter).
    maske = signal.pthread_sigmask(signal.SIG_BLOCK, ABBRUCHSIGNALE)
    try:
        threading.Thread(target=_weckfaden, args=(los, ende), name="visbox-wecker", daemon=True).start()
    except RuntimeError:
        pass   # kein Faden möglich: es bleiben die sicheren Stellen
    finally:
        signal.pthread_sigmask(signal.SIG_SETMASK, maske)

    def abbruch(s, _f):
        # A1239 R2: der Behandler wirft nie (ein Wurf mitten im Aufräumen liess die .teil-Datei liegen). Er setzt
        # nur die Marke, das erste Signal gewinnt, und gibt dem Wecker das Zeichen; weitere Signale ändern nichts.
        # A1249: ab dem ersten Signal sind HUP, INT und TERM ignoriert, bis aufgeräumt ist.
        if not _MARKE:
            _MARKE.append(s)
            for t in ABBRUCHSIGNALE:
                signal.signal(t, signal.SIG_IGN)
            los.set()
    for s in ABBRUCHSIGNALE:
        if s == signal.SIGHUP and alt[s] == signal.SIG_IGN:
            continue   # unter nohup geerbt: bewusst ignoriert, wird nicht überschrieben (A1239 B5)
        signal.signal(s, abbruch)
    try:
        try:
            rc = zeigen(lauf) if a.zeigen else holen(lauf, fragen=True) if a.fragen else holen(lauf)
        except Abgewiesen as e:
            _pruefe()
            print(f"Visbox-Bausteine: {e}", file=sys.stderr)
            return 2
        _pruefe()   # sichere Stelle: am Ende des Laufs
        return rc
    except KeyboardInterrupt:
        _halbe_weg(lauf.ordner)
        _satz_abbruch()
        return 130
    finally:
        ende.set()
        abgebrochen = bool(_MARKE)
        for s, h in alt.items():
            # A1249 (G-A1239 R2 M5): nach einem Abbruch durch ein Signal endet ein weiteres Signal den Prozess
            # ausdrücklich mit 130 (``_spaet``), nie über den Standard-Handler. Ein eigener Behandler des Aufrufers
            # und ein geerbtes SIG_IGN kommen zurück wie vorher; ohne Abbruch alles wie vorher.
            signal.signal(s, _spaet if abgebrochen and h in _STANDARD else h)
        if abgebrochen and not _ENDE_IGNORIERT:
            _ENDE_IGNORIERT.append(True)
            atexit.register(_am_ende_ignorieren)
        _MARKE.clear()


def _spaet(_s, _f) -> None:
    """Ein Abbruchsignal nach dem Aufräumen eines abgebrochenen Laufs (A1249): der Lauf ist schon mit 130 zu Ende,
    nur der Prozess noch nicht. Er endet jetzt ausdrücklich mit 130, nie mit dem Standard-Handler (-1, -2, -15)."""
    for strom in (sys.stdout, sys.stderr):
        try:
            strom.flush()
        except Exception:  # noqa: BLE001 - das Terminal kann zu sein; der Ausgang bleibt 130
            pass
    os._exit(130)


#: Die Standard-Behandler, an deren Stelle nach einem Abbruch ``_spaet`` tritt (A1249).
_STANDARD = (signal.SIG_DFL, signal.default_int_handler, _spaet)
#: Nach einem Abbruch einmal gesetzt: der Schritt beim Ende des Interpreters ist angemeldet (A1249).
_ENDE_IGNORIERT: list = []


def _am_ende_ignorieren() -> None:
    """Beim Ende des Interpreters (``atexit``): wo nach einem Abbruch ``_spaet`` steht, gilt jetzt SIG_IGN (A1249).

    Python setzt beim Ende jeden eigenen Behandler auf SIG_DFL zurück (``_PySignal_Fini``), nur SIG_IGN bleibt.
    Ohne diesen Schritt träfe ein Signal in den letzten Augenblicken des Prozesses den Standard-Handler (Ausgang
    -1, -2, -15 statt 130; G-A1239 R2 M5, gestreckter Sturm). Ein eigener Behandler bleibt unberührt."""
    for s in ABBRUCHSIGNALE:
        if signal.getsignal(s) is _spaet:
            signal.signal(s, signal.SIG_IGN)


def _satz_abbruch() -> None:
    """Den Abbruchssatz sagen; ist das Terminal schon zu, scheitert das Schreiben still (A1239 B2).

    Der Ausgang bleibt 130: die Ströme, die nicht mehr schreiben können, werden durch ``os.devnull`` ersetzt,
    sonst scheitert ihr Leeren beim Ende des Interpreters und macht daraus 120."""
    try:
        print("Visbox-Bausteine: abgebrochen (Signal). Halbe Dateien dieses Laufs sind entfernt; ein neuer Lauf "
              "mit «visbox --nur-bausteine» setzt fort.", file=sys.stderr, flush=True)
    except (OSError, ValueError):
        pass
    for name in ("stdout", "stderr"):
        try:
            getattr(sys, name).flush()
        except (OSError, ValueError):
            setattr(sys, name, open(os.devnull, "w", encoding="utf-8"))


if __name__ == "__main__":
    sys.exit(main())
