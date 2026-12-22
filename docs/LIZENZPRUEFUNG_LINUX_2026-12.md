# Lizenzprüfung Linux-Paket · was `install-linux.sh` beim Nutzer nachlädt

**Stand:** 2026-12-17 · **Auftrag:** A1183 «Linux-Paket lizenzgeprüft» · **Basis:** `fab/visbox/A1178-r3`
(Kopf `a75631d9`), Liste `packaging/linux/anforderungen-linux.txt` (60 Pakete, je `==` mit Prüfsummen)
**Nachtrag 2026-12-22 (A1347):** zwei Fassungen angehoben (Zeilen 9 und 16), drei Pakete neu (Zeilen 61
bis 63, Abschnitt 4.6), zusammen 63 Pakete
**Prüfraster:** Regel 1 aus `CLAUDE.md` (permissiv, kein GPL/AGPL, LGPL nur hinter Prozessgrenze,
Ausnahme 101 für Mitgeliefertes) und Owner-Entscheid O-20261217-01 (NVIDIA im Hinweis als «nicht
ausgeliefert, vom Paketindex»). Dies ist keine Rechtsberatung, sondern eine technische Einordnung.

---

## 0 · Was hier gemacht wurde, und was nicht

**Umfang.** Genau die Pakete, die `pip install --dry-run --report` für die Liste auflöst, mit
denselben Schaltern wie das Skript (`--require-hashes --only-binary=:all:`), unter Python 3.11
und Python 3.12 auf Linux x86_64. Beide Läufe enden mit 0 und lösen **dieselben 60 Paare
Name/Fassung** auf; es kommt kein Paket dazu, das nicht in der Liste steht (die Liste ist
vollständig gebunden). Darum hat die Tabelle in Abschnitt 2 genau 60 Zeilen.

**Prüfweg je Paket**, wie in `docs/LIZENZPRUEFUNG_BINAER_2026-08-18.md` (Weg 2):

1. **Paketmetadaten:** `License-Expression`, `License` und Lizenz-Klassifikatoren wörtlich aus
   `METADATA`, wie pip sie im Bericht `--report` liefert (PEP 658, dieselbe Datei wie im Wheel).
2. **Lizenzdatei:** jedes Wheel mit der Prüfsumme aus der Liste per HTTP-Range-Abruf als ZIP
   geöffnet, Zentralverzeichnis gelesen und **nur** die Lizenzdateien entpackt
   (`*.dist-info/licenses/…`, `LICENSE*`, `COPYING*`, `NOTICE*`, `AUTHORS*`): 194 Dateien aus
   57 Wheels, Liste mit SHA256 in der Zentrale unter `anhang/20261217-A1183/lizenzdateien.json`.
   Drei Wheels haben im `dist-info` keine Lizenzdatei; dort wurde weiter gesucht:
   `nvidia-cusparselt-cu13` (Datei liegt unter `nvidia/cusparselt/LICENSE.txt`),
   `cuda-toolkit` (Metapaket, nur `METADATA`, `WHEEL`, `RECORD`) und `tokenizers` (keine Datei im
   Wheel; Lizenzdatei aus dem Quell-Archiv mit `pip download --no-deps --no-binary=:all:`).
3. **Stichproben am Binary**, wo ein Wheel aus den Neuzugängen eigenen Maschinencode trägt:
   kein Wheel der 41 Neuzugänge hat einen Ordner `*.libs/` (mitgereiste Fremdbibliotheken);
   `PyYAML` linkt libyaml statisch ein (`readelf -d` ohne `libyaml`, Symbole `yaml_*`,
   Zeichenkette «0.2.5»), Lizenz beim Urheber gelesen:
   https://raw.githubusercontent.com/yaml/libyaml/0.2.5/License (MIT, dieselben Urheber wie PyYAML).

**Pakete aus der Binärprüfung** (19 Zeilen) verweisen auf deren Tabellenzeile; ihre Metadaten
und Lizenzdateien wurden für die hier gebundene Fassung trotzdem neu gelesen. Wo die Fassung
abweicht (tokenizers, cuda-toolkit, NVIDIA-Bibliotheken), steht die dort geprüfte Fassung dabei.

**Nicht Gegenstand:** Modellgewichte (nicht im Paket, `LIZENZPRUEFUNG_2026-08-18.md`), das Wheel
von Visbox selbst (Apache-2.0, `LICENSE` und `NOTICE` im Wheel; die darin gebündelte Knotenansicht trägt
Fremdkomponenten (React, three.js, zustand, OFL-Schriften, CC0-Bilddaten), die laut `NOTICE` geführt und im Hinweis
Abschnitt 1 genannt sind), pip und venv (kommen mit dem
Python des Nutzers, werden nicht nachgeladen). Statisch gelinkte Rust-Kisten in `tokenizers`,
`safetensors`, `hf-xet` bleiben wie in der Binärprüfung §6 ungeprüft.

## 1 · Ergebnis

| Urteil | Zahl |
|---|---|
| zulässig | 33 |
| zulässig mit Auflage | 30 |
| **zusammen** | **63** |

- **Kein GPL- oder AGPL-Fund** unter den 41 Neuzugängen. Die bekannten Funde der Binärprüfung
  (GPL-3.0-Lizenzdatei ohne Code in torch, `libgomp`/`libgfortran` mit GCC-Ausnahme,
  `libquadmath` LGPL mitgeliefert in numpy) gelten für dieselben Fassungen unverändert.
- **Neuer LGPL-Fund (Entscheid 17.12.2026: zulässig mit Auflage, Ausnahme 101):** `setuptools` 78.1.0 bettet **autocommand 2.2.2 unter
  LGPL-3.0** ein (Abschnitt 4.1).
- **Keine Lizenzangabe (Entscheid 17.12.2026: zulässig mit Auflage, wie NVIDIA):** `cuda-toolkit` 13.0.3.0, ein Metapaket von NVIDIA ohne
  eigenes Werk (Abschnitt 4.2).
- **NVIDIA:** 18 Pakete von NVIDIA. 14 tragen einen proprietären Vertrag (CUDA-Toolkit-EULA,
  SDK-Vertrag, «NVIDIA SOFTWARE LICENSE»), `nvidia-nccl-cu13` trägt einen BSD-3-Text,
  `nvidia-nvtx` und `cuda-pathfinder` einen Apache-2.0-Text, `cuda-toolkit` keine Angabe. Nach O-20261217-01 stehen die
  NVIDIA-Laufzeitpakete im Hinweis als «nicht ausgeliefert, vom Paketindex, Lizenz von NVIDIA».
- **Auflagen** (MPL-2.0, PSF-2.0, CNRI, Apache-NOTICE, FreeType, Herkunft) sind in
  `packaging/linux/HINWEIS-LIZENZEN.txt` erfüllt; Abschnitt 3 nennt, wo.

## 2 · Die Tabelle

«Lizenz laut Metadaten» ist der wörtliche Bezeichner aus `METADATA` (`Expression` =
`License-Expression`, `License` = Feld `License`, erste Zeile). «Lizenzdatei» ist der gelesene
Inhalt. «Quelle» ist das Wheel vom Standard-Paketindex mit der Prüfsumme aus der Liste, Abruf
2026-12-17. Paketnamen in Normalform nach PEP 503.

| Nr | Paket | Fassung | Lizenz laut Metadaten | Lizenzdatei | Quelle | Urteil | Auflage, Verweis |
|---|---|---|---|---|---|---|---|
| 1 | annotated-doc | 0.0.5 | Expression `MIT` | MIT-Text | Wheel `annotated_doc-0.0.5-py3-none-any.whl` (METADATA, Lizenzdatei) | zulässig |  |
| 2 | anyio | 4.14.2 | Expression `MIT` | MIT-Text | Wheel `anyio-4.14.2-py3-none-any.whl` (METADATA, Lizenzdatei) | zulässig |  |
| 3 | certifi | 2026.7.22 | License `MPL-2.0`; Klassifikator `Mozilla Public License 2.0 (MPL 2.0)` | Lizenzblock MPL-2.0 (aus Mozillas `certdata.txt`), kein Volltext | Wheel `certifi-2026.7.22-py3-none-any.whl` (METADATA, Lizenzdatei) | zulässig mit Auflage | MPL-2.0 §3.2: Bezugsort der Quellform; im Hinweis Abschnitt 3 erfüllt |
| 4 | charset-normalizer | 3.5.1 | License `MIT` | MIT-Text | Wheel `charset_normalizer-3.5.1-cp311-cp311-manylinux2014_x86_64.manylinux_2_17_x86_64.manylinux_2_28_x86_64.whl` (METADATA, Lizenzdatei) | zulässig | C-Erweiterungen `cd`, `md` eigenes Werk, kein `.libs/` |
| 5 | click | 8.4.2 | Expression `BSD-3-Clause` | BSD-3-Clause-Text | Wheel `click-8.4.2-py3-none-any.whl` (METADATA, Lizenzdatei) | zulässig |  |
| 6 | cuda-bindings | 13.3.1 | Expression `LicenseRef-NVIDIA-SOFTWARE-LICENSE` | «NVIDIA SOFTWARE LICENSE» (CUDA Python), 11 076 Byte | Wheel `cuda_bindings-13.3.1-cp311-cp311-manylinux_2_24_x86_64.manylinux_2_28_x86_64.whl` (METADATA, Lizenzdatei) | zulässig mit Auflage | O-20261217-01: im Hinweis «nicht ausgeliefert, vom Paketindex, Lizenz von NVIDIA»; `docs/LIZENZPRUEFUNG_BINAER_2026-08-18.md` Z. 139 |
| 7 | cuda-pathfinder | 1.6.0 | Expression `Apache-2.0` | Apache-2.0-Volltext, Copyright NVIDIA | Wheel `cuda_pathfinder-1.6.0-py3-none-any.whl` (METADATA, Lizenzdatei) | zulässig | im Hinweis bei den NVIDIA-Paketen geführt (Apache-2.0) |
| 8 | cuda-toolkit | 13.0.3.0 | keine Angabe | keine; Wheel enthält nur `METADATA`, `WHEEL`, `RECORD` (Metapaket ohne Werk) | Wheel `cuda_toolkit-13.0.3.0-py2.py3-none-any.whl` (METADATA, Lizenzdatei) | zulässig mit Auflage | keine Lizenzangabe; Owner-Entscheid 17.12.2026: wie die NVIDIA-Pakete nach O-20261217-01 geführt (nicht ausgeliefert, vom Paketindex); `docs/LIZENZPRUEFUNG_BINAER_2026-08-18.md` Z. 131 (dort 13.3.1) |
| 9 | diffusers | 0.41.0 | License `Apache 2.0 License`; Klassifikator `Apache Software License` | Apache-2.0-Volltext | Wheel `diffusers-0.41.0-py3-none-any.whl` (METADATA, Lizenzdatei; SHA256 ea8918b7…, Abruf 2026-12-22) | zulässig | `docs/LIZENZPRUEFUNG_BINAER_2026-08-18.md` Z. 113 (dort 0.39.0); angehoben mit A1347 (O-20261222-08), Lizenzdatei Byte für Byte wie in 0.39.0 |
| 10 | filelock | 3.32.3 | Expression `MIT`; Klassifikator `MIT License` | MIT-Text | Wheel `filelock-3.32.3-py3-none-any.whl` (METADATA, Lizenzdatei) | zulässig |  |
| 11 | fsspec | 2026.7.0 | Expression `BSD-3-Clause` | BSD-3-Clause-Text | Wheel `fsspec-2026.7.0-py3-none-any.whl` (METADATA, Lizenzdatei) | zulässig |  |
| 12 | h11 | 0.16.0 | License `MIT`; Klassifikator `MIT License` | MIT-Text | Wheel `h11-0.16.0-py3-none-any.whl` (METADATA, Lizenzdatei) | zulässig |  |
| 13 | hf-xet | 1.6.0 | Expression `Apache-2.0`; Klassifikator `Apache Software License` | Apache-2.0-Volltext | Wheel `hf_xet-1.6.0-cp38-abi3-manylinux2014_x86_64.manylinux_2_17_x86_64.whl` (METADATA, Lizenzdatei) | zulässig | `docs/LIZENZPRUEFUNG_BINAER_2026-08-18.md` Z. 120; Rust-Fremdanteil dort offen (§6) |
| 14 | httpcore | 1.0.9 | Expression `BSD-3-Clause`; Klassifikator `BSD License` | BSD-3-Clause-Text | Wheel `httpcore-1.0.9-py3-none-any.whl` (METADATA, Lizenzdatei) | zulässig |  |
| 15 | httpx | 0.28.1 | License `BSD-3-Clause`; Klassifikator `BSD License` | BSD-3-Clause-Text | Wheel `httpx-0.28.1-py3-none-any.whl` (METADATA, Lizenzdatei) | zulässig |  |
| 16 | huggingface-hub | 1.32.0 | License `Apache-2.0`; Klassifikator `Apache Software License` | Apache-2.0-Volltext | Wheel `huggingface_hub-1.32.0-py3-none-any.whl` (METADATA, Lizenzdatei; SHA256 b0c7c805…, Abruf 2026-12-22) | zulässig | `docs/LIZENZPRUEFUNG_BINAER_2026-08-18.md` Z. 119 (dort 1.28.0); angehoben mit A1347 (O-20261222-08), Lizenzdatei Byte für Byte wie in 1.28.0 |
| 17 | idna | 3.19 | Expression `BSD-3-Clause` | BSD-3-Clause-Text | Wheel `idna-3.19-py3-none-any.whl` (METADATA, Lizenzdatei) | zulässig |  |
| 18 | importlib-metadata | 9.0.0 | Expression `Apache-2.0` | Apache-2.0-Volltext | Wheel `importlib_metadata-9.0.0-py3-none-any.whl` (METADATA, Lizenzdatei) | zulässig |  |
| 19 | jinja2 | 3.1.6 | Klassifikator `BSD License` | BSD-3-Clause-Text | Wheel `jinja2-3.1.6-py3-none-any.whl` (METADATA, Lizenzdatei) | zulässig |  |
| 20 | markdown-it-py | 4.2.0 | Klassifikator `MIT License` | MIT-Text, dazu `LICENSE.markdown-it` (MIT, Vorlage markdown-it) | Wheel `markdown_it_py-4.2.0-py3-none-any.whl` (METADATA, Lizenzdatei) | zulässig |  |
| 21 | markupsafe | 3.0.3 | Expression `BSD-3-Clause` | BSD-3-Clause-Text | Wheel `markupsafe-3.0.3-cp311-cp311-manylinux2014_x86_64.manylinux_2_17_x86_64.manylinux_2_28_x86_64.whl` (METADATA, Lizenzdatei) | zulässig | C-Erweiterung `_speedups` eigenes Werk |
| 22 | mdurl | 0.1.2 | Klassifikator `MIT License` | MIT-Text (zwei Urheber) | Wheel `mdurl-0.1.2-py3-none-any.whl` (METADATA, Lizenzdatei) | zulässig |  |
| 23 | mpmath | 1.3.0 | License `BSD`; Klassifikator `BSD License` | BSD-3-Clause-Text | Wheel `mpmath-1.3.0-py3-none-any.whl` (METADATA, Lizenzdatei) | zulässig |  |
| 24 | networkx | 3.6.1 | Expression `BSD-3-Clause` | BSD-3-Clause-Text | Wheel `networkx-3.6.1-py3-none-any.whl` (METADATA, Lizenzdatei) | zulässig |  |
| 25 | numpy | 2.4.6 | Expression `BSD-3-Clause AND 0BSD AND MIT AND Zlib AND CC0-1.0` | 17 Dateien (BSD-3, 0BSD, MIT, Zlib, CC0, Apache-2.0/BSD-3 highway) | Wheel `numpy-2.4.6-cp311-cp311-manylinux_2_27_x86_64.manylinux_2_28_x86_64.whl` (METADATA, Lizenzdatei) | zulässig mit Auflage | `docs/LIZENZPRUEFUNG_BINAER_2026-08-18.md` Z. 116, §4.2: `libquadmath` LGPL-2.1+ mitgeliefert (Ausnahme 101), `libgfortran` GPL-3.0+ mit GCC-Ausnahme; im Hinweis Abschnitt 4 |
| 26 | nvidia-cublas | 13.1.1.3 | Expression `LicenseRef-NVIDIA-Proprietary` | CUDA-Toolkit-EULA (59 262 Byte, `License.txt`, gleiche Datei in 9 Paketen, SHA256 ad6f5853…) | Wheel `nvidia_cublas-13.1.1.3-py3-none-manylinux_2_27_x86_64.whl` (METADATA, Lizenzdatei) | zulässig mit Auflage | O-20261217-01: im Hinweis «nicht ausgeliefert, vom Paketindex, Lizenz von NVIDIA»; `docs/LIZENZPRUEFUNG_BINAER_2026-08-18.md` Z. 133 (dort 13.6.1.10) |
| 27 | nvidia-cuda-cupti | 13.0.85 | License `LicenseRef-NVIDIA-Proprietary`; Klassifikator `Other/Proprietary License` | CUDA-Toolkit-EULA (59 262 Byte, `License.txt`, gleiche Datei in 9 Paketen, SHA256 ad6f5853…) | Wheel `nvidia_cuda_cupti-13.0.85-py3-none-manylinux_2_25_x86_64.whl` (METADATA, Lizenzdatei) | zulässig mit Auflage | O-20261217-01: im Hinweis «nicht ausgeliefert, vom Paketindex, Lizenz von NVIDIA»; `docs/LIZENZPRUEFUNG_BINAER_2026-08-18.md` Z. 134 (Sammelzeile ohne Fassung) |
| 28 | nvidia-cuda-nvrtc | 13.0.88 | License `LicenseRef-NVIDIA-Proprietary`; Klassifikator `Other/Proprietary License` | CUDA-Toolkit-EULA (59 262 Byte, `License.txt`, gleiche Datei in 9 Paketen, SHA256 ad6f5853…) | Wheel `nvidia_cuda_nvrtc-13.0.88-py3-none-manylinux2010_x86_64.manylinux_2_12_x86_64.whl` (METADATA, Lizenzdatei) | zulässig mit Auflage | O-20261217-01: im Hinweis «nicht ausgeliefert, vom Paketindex, Lizenz von NVIDIA»; `docs/LIZENZPRUEFUNG_BINAER_2026-08-18.md` Z. 134 (Sammelzeile ohne Fassung) |
| 29 | nvidia-cuda-runtime | 13.0.96 | Expression `LicenseRef-NVIDIA-Proprietary` | CUDA-Toolkit-EULA (59 262 Byte, `License.txt`, gleiche Datei in 9 Paketen, SHA256 ad6f5853…) | Wheel `nvidia_cuda_runtime-13.0.96-py3-none-manylinux2014_x86_64.manylinux_2_17_x86_64.whl` (METADATA, Lizenzdatei) | zulässig mit Auflage | O-20261217-01: im Hinweis «nicht ausgeliefert, vom Paketindex, Lizenz von NVIDIA»; `docs/LIZENZPRUEFUNG_BINAER_2026-08-18.md` Z. 132 (dort 13.3.29), Z. 134 |
| 30 | nvidia-cudnn-cu13 | 9.20.0.48 | Expression `LicenseRef-NVIDIA-Proprietary` | «License Agreement for NVIDIA Software Development Kits», 18 174 Byte | Wheel `nvidia_cudnn_cu13-9.20.0.48-py3-none-manylinux_2_27_x86_64.whl` (METADATA, Lizenzdatei) | zulässig mit Auflage | O-20261217-01: im Hinweis «nicht ausgeliefert, vom Paketindex, Lizenz von NVIDIA»; `docs/LIZENZPRUEFUNG_BINAER_2026-08-18.md` Z. 135 (dort 9.24.0.43) |
| 31 | nvidia-cufft | 12.0.0.61 | License `LicenseRef-NVIDIA-Proprietary`; Klassifikator `Other/Proprietary License` | CUDA-Toolkit-EULA (59 262 Byte, `License.txt`, gleiche Datei in 9 Paketen, SHA256 ad6f5853…) | Wheel `nvidia_cufft-12.0.0.61-py3-none-manylinux2014_x86_64.manylinux_2_17_x86_64.whl` (METADATA, Lizenzdatei) | zulässig mit Auflage | O-20261217-01: im Hinweis «nicht ausgeliefert, vom Paketindex, Lizenz von NVIDIA»; `docs/LIZENZPRUEFUNG_BINAER_2026-08-18.md` Z. 134 (Sammelzeile ohne Fassung) |
| 32 | nvidia-cufile | 1.15.1.6 | License `LicenseRef-NVIDIA-Proprietary`; Klassifikator `Other/Proprietary License` | CUDA-Toolkit-EULA (59 262 Byte, `License.txt`, gleiche Datei in 9 Paketen, SHA256 ad6f5853…) | Wheel `nvidia_cufile-1.15.1.6-py3-none-manylinux2014_x86_64.manylinux_2_17_x86_64.whl` (METADATA, Lizenzdatei) | zulässig mit Auflage | O-20261217-01: im Hinweis «nicht ausgeliefert, vom Paketindex, Lizenz von NVIDIA»; `docs/LIZENZPRUEFUNG_BINAER_2026-08-18.md` Z. 134 (Sammelzeile ohne Fassung) |
| 33 | nvidia-curand | 10.4.0.35 | License `LicenseRef-NVIDIA-Proprietary`; Klassifikator `Other/Proprietary License` | CUDA-Toolkit-EULA (59 262 Byte, `License.txt`, gleiche Datei in 9 Paketen, SHA256 ad6f5853…) | Wheel `nvidia_curand-10.4.0.35-py3-none-manylinux_2_27_x86_64.whl` (METADATA, Lizenzdatei) | zulässig mit Auflage | O-20261217-01: im Hinweis «nicht ausgeliefert, vom Paketindex, Lizenz von NVIDIA»; `docs/LIZENZPRUEFUNG_BINAER_2026-08-18.md` Z. 134 (Sammelzeile ohne Fassung) |
| 34 | nvidia-cusolver | 12.0.4.66 | License `LicenseRef-NVIDIA-Proprietary`; Klassifikator `Other/Proprietary License` | CUDA-Toolkit-EULA (59 262 Byte, `License.txt`, gleiche Datei in 9 Paketen, SHA256 ad6f5853…) | Wheel `nvidia_cusolver-12.0.4.66-py3-none-manylinux_2_27_x86_64.whl` (METADATA, Lizenzdatei) | zulässig mit Auflage | O-20261217-01: im Hinweis «nicht ausgeliefert, vom Paketindex, Lizenz von NVIDIA»; `docs/LIZENZPRUEFUNG_BINAER_2026-08-18.md` Z. 134 (Sammelzeile ohne Fassung) |
| 35 | nvidia-cusparse | 12.6.3.3 | License `LicenseRef-NVIDIA-Proprietary`; Klassifikator `Other/Proprietary License` | CUDA-Toolkit-EULA (59 262 Byte, `License.txt`, gleiche Datei in 9 Paketen, SHA256 ad6f5853…) | Wheel `nvidia_cusparse-12.6.3.3-py3-none-manylinux2014_x86_64.manylinux_2_17_x86_64.whl` (METADATA, Lizenzdatei) | zulässig mit Auflage | O-20261217-01: im Hinweis «nicht ausgeliefert, vom Paketindex, Lizenz von NVIDIA»; `docs/LIZENZPRUEFUNG_BINAER_2026-08-18.md` Z. 134 (Sammelzeile ohne Fassung) |
| 36 | nvidia-cusparselt-cu13 | 0.8.1 | License `NVIDIA Proprietary Software` | keine im `dist-info`; `nvidia/cusparselt/LICENSE.txt` = «License Agreement for NVIDIA Software Development Kits», 17 948 Byte | Wheel `nvidia_cusparselt_cu13-0.8.1-py3-none-manylinux2014_x86_64.whl` (METADATA, Lizenzdatei) | zulässig mit Auflage | O-20261217-01: im Hinweis «nicht ausgeliefert, vom Paketindex, Lizenz von NVIDIA»; `docs/LIZENZPRUEFUNG_BINAER_2026-08-18.md` Z. 136 (dort 0.9.1) |
| 37 | nvidia-nccl-cu13 | 2.29.7 | Expression `LicenseRef-NVIDIA-Proprietary` | BSD-3-Clause-Text, Copyright NVIDIA, 1 895 Byte (widerspricht `LicenseRef-NVIDIA-Proprietary` der Metadaten) | Wheel `nvidia_nccl_cu13-2.29.7-py3-none-manylinux_2_18_x86_64.whl` (METADATA, Lizenzdatei) | zulässig mit Auflage | O-20261217-01: im Hinweis «nicht ausgeliefert, vom Paketindex, Lizenz von NVIDIA»; `docs/LIZENZPRUEFUNG_BINAER_2026-08-18.md` Z. 137 (dort 2.31.2, «ungeprüft»: Lizenzdatei jetzt am Artefakt gelesen) |
| 38 | nvidia-nvjitlink | 13.5.79 | Expression `LicenseRef-NVIDIA-Proprietary` | CUDA-Toolkit-EULA, andere Fassung (82 497 Byte, `LICENSE`) | Wheel `nvidia_nvjitlink-13.5.79-py3-none-manylinux2010_x86_64.manylinux_2_12_x86_64.whl` (METADATA, Lizenzdatei) | zulässig mit Auflage | O-20261217-01: im Hinweis «nicht ausgeliefert, vom Paketindex, Lizenz von NVIDIA»; `docs/LIZENZPRUEFUNG_BINAER_2026-08-18.md` Z. 134 (Sammelzeile ohne Fassung) |
| 39 | nvidia-nvshmem-cu13 | 3.4.5 | Expression `LicenseRef-NVIDIA-Proprietary` | CUDA-Toolkit-EULA (59 262 Byte, `License.txt`, gleiche Datei in 9 Paketen, SHA256 ad6f5853…) | Wheel `nvidia_nvshmem_cu13-3.4.5-py3-none-manylinux2014_x86_64.manylinux_2_17_x86_64.whl` (METADATA, Lizenzdatei) | zulässig mit Auflage | O-20261217-01: im Hinweis «nicht ausgeliefert, vom Paketindex, Lizenz von NVIDIA»; `docs/LIZENZPRUEFUNG_BINAER_2026-08-18.md` Z. 138 (dort 3.7.2, «ungeprüft»: Lizenzdatei jetzt am Artefakt gelesen) |
| 40 | nvidia-nvtx | 13.0.85 | License `Apache 2.0`; Klassifikator `Other/Proprietary License` | Apache-2.0-Volltext, 12 262 Byte (Klassifikator sagt «Proprietary») | Wheel `nvidia_nvtx-13.0.85-py3-none-manylinux1_x86_64.manylinux_2_5_x86_64.whl` (METADATA, Lizenzdatei) | zulässig mit Auflage | O-20261217-01: im Hinweis «nicht ausgeliefert, vom Paketindex, Lizenz von NVIDIA»; `docs/LIZENZPRUEFUNG_BINAER_2026-08-18.md` Z. 134 (Sammelzeile ohne Fassung) |
| 41 | packaging | 26.3 | Expression `Apache-2.0 OR BSD-2-Clause` | `LICENSE` (Wahl), `LICENSE.APACHE`, `LICENSE.BSD` | Wheel `packaging-26.3-py3-none-any.whl` (METADATA, Lizenzdatei) | zulässig |  |
| 42 | pillow | 12.3.0 | Expression `MIT-CMU` | 70 307 Byte, 18 Fremdbibliotheken einzeln | Wheel `pillow-12.3.0-cp311-cp311-manylinux_2_27_x86_64.manylinux_2_28_x86_64.whl` (METADATA, Lizenzdatei) | zulässig mit Auflage | `docs/LIZENZPRUEFUNG_BINAER_2026-08-18.md` Z. 115, §4.3: FreeType-Nennung (FTL) im Hinweis Abschnitt 4 |
| 43 | pygments | 2.21.0 | Expression `BSD-2-Clause` | BSD-2-Clause-Text, dazu `AUTHORS` | Wheel `pygments-2.21.0-py3-none-any.whl` (METADATA, Lizenzdatei) | zulässig |  |
| 44 | pyyaml | 6.0.3 | License `MIT`; Klassifikator `MIT License` | MIT-Text | Wheel `pyyaml-6.0.3-cp311-cp311-manylinux2014_x86_64.manylinux_2_17_x86_64.manylinux_2_28_x86_64.whl` (METADATA, Lizenzdatei) | zulässig | `_yaml…so` linkt libyaml 0.2.5 statisch (am Binary: `yaml_get_version`, «0.2.5»), libyaml ist MIT mit denselben Urhebern |
| 45 | regex | 2026.7.19 | Expression `Apache-2.0 AND CNRI-Python` | Herkunftssatz CNRI Python 1.6, dann Apache-2.0-Volltext; CNRI-Text selbst fehlt | Wheel `regex-2026.7.19-cp311-cp311-manylinux2014_x86_64.manylinux_2_17_x86_64.manylinux_2_28_x86_64.whl` (METADATA, Lizenzdatei) | zulässig mit Auflage | Herkunftshinweis Secret Labs AB / CNRI und Bezugsort des CNRI-Textes (https://spdx.org/licenses/CNRI-Python.html) im Hinweis Abschnitt 4; Owner-Entscheid 17.12.2026: CNRI-Python gilt als permissiv, die Auflage ist die Nennung |
| 46 | requests | 2.34.2 | License `Apache-2.0`; Klassifikator `Apache Software License` | Apache-2.0-Volltext, dazu `NOTICE` | Wheel `requests-2.34.2-py3-none-any.whl` (METADATA, Lizenzdatei) | zulässig mit Auflage | Apache-2.0 §4d: `NOTICE`-Inhalt im Hinweis Abschnitt 4 |
| 47 | rich | 15.0.0 | License `MIT`; Klassifikator `MIT License` | MIT-Text | Wheel `rich-15.0.0-py3-none-any.whl` (METADATA, Lizenzdatei) | zulässig |  |
| 48 | safetensors | 0.8.0 | Klassifikator `Apache Software License` | Apache-2.0-Volltext | Wheel `safetensors-0.8.0-cp310-abi3-manylinux_2_17_x86_64.manylinux2014_x86_64.whl` (METADATA, Lizenzdatei) | zulässig | `docs/LIZENZPRUEFUNG_BINAER_2026-08-18.md` Z. 117; Rust-Fremdanteil dort offen (§6) |
| 49 | setuptools | 78.1.0 | Klassifikator `MIT License` | MIT-Text, dazu 18 Lizenzdateien von 16 eingebetteten Paketen unter `setuptools/_vendor/`, darunter **autocommand 2.2.2: LGPL-3.0** | Wheel `setuptools-78.1.0-py3-none-any.whl` (METADATA, Lizenzdatei) | zulässig mit Auflage | LGPL ohne Prozessgrenze (eingebettet, unverändert, nur von zwei Hilfsskripten mit Bindestrich-Namen importiert); Owner-Entscheid 17.12.2026: Ausnahme 101 «Mitgeliefert», Nennung im Hinweis und im `NOTICE`; torch verlangt `setuptools>=77.0.3` ohne Bedingung; Abschnitt 4.1 |
| 50 | shellingham | 1.5.4 | License `ISC License`; Klassifikator `ISC License (ISCL)` | ISC-Text | Wheel `shellingham-1.5.4-py2.py3-none-any.whl` (METADATA, Lizenzdatei) | zulässig mit Auflage | ISC stand nicht wörtlich in Regel 1 (BSD-artig); Lesart vom Owner am 17.12.2026 bestätigt, Regel 1 nennt ISC seither |
| 51 | sympy | 1.14.0 | License `BSD`; Klassifikator `BSD License` | BSD-3-Clause-Text, dazu `AUTHORS` | Wheel `sympy-1.14.0-py3-none-any.whl` (METADATA, Lizenzdatei) | zulässig |  |
| 52 | tokenizers | 0.22.2 | Klassifikator `Apache Software License` | keine im Wheel; Quell-Archiv `tokenizers-0.22.2.tar.gz` (`pip download --no-deps --no-binary`): `tokenizers/LICENSE` = Apache-2.0-Volltext | Wheel `tokenizers-0.22.2-cp39-abi3-manylinux_2_17_x86_64.manylinux2014_x86_64.whl` (METADATA, Lizenzdatei) | zulässig mit Auflage | `docs/LIZENZPRUEFUNG_BINAER_2026-08-18.md` Z. 118 (dort 0.23.1); Lizenztext fehlt im Artefakt, im Hinweis Apache-2.0 genannt; Rust-Fremdanteil offen (§6) |
| 53 | torch | 2.13.0 | Expression `Apache-2.0 AND Apache-2.0 WITH LLVM-exception AND BSD-2-Clause AND BSD-3-Clause AND BSL-1.0 AND MIT` | 98 Dateien (eigene + 34 Komponenten unter `third_party/`) | Wheel `torch-2.13.0-cp311-cp311-manylinux_2_28_x86_64.whl` (METADATA, Lizenzdatei) | zulässig mit Auflage | `docs/LIZENZPRUEFUNG_BINAER_2026-08-18.md` Z. 112, §4.1 (GPL-3.0-Text ohne Code), §4.2 (`libgomp` GCC-Ausnahme); im Hinweis Abschnitt 4 |
| 54 | tqdm | 4.70.0 | License `MPL-2.0 AND MIT` | `LICENCE`: MPL-2.0 (Exhibit A, kein Volltext) und MIT-Text | Wheel `tqdm-4.70.0-py3-none-any.whl` (METADATA, Lizenzdatei) | zulässig mit Auflage | MPL-2.0 §3.2: Bezugsort der Quellform; im Hinweis Abschnitt 3 erfüllt |
| 55 | transformers | 5.15.0 | License `Apache 2.0 License` | Apache-2.0-Volltext | Wheel `transformers-5.15.0-py3-none-any.whl` (METADATA, Lizenzdatei) | zulässig | `docs/LIZENZPRUEFUNG_BINAER_2026-08-18.md` Z. 114 |
| 56 | triton | 3.7.1 | Klassifikator `MIT License` | MIT-Text (Tillet/OpenAI) | Wheel `triton-3.7.1-cp311-cp311-manylinux_2_27_x86_64.manylinux_2_28_x86_64.whl` (METADATA, Lizenzdatei) | zulässig mit Auflage | `docs/LIZENZPRUEFUNG_BINAER_2026-08-18.md` Z. 140, §4.5: rund 90 MB NVIDIA-Werkzeuge ohne Lizenzdatei; im Hinweis bei NVIDIA genannt |
| 57 | typer | 0.27.1 | Expression `MIT` | MIT-Text | Wheel `typer-0.27.1-py3-none-any.whl` (METADATA, Lizenzdatei) | zulässig |  |
| 58 | typing-extensions | 4.16.0 | Expression `PSF-2.0` | PSF-2.0-Volltext (Geschichte, PSF, BeOpen, CNRI, CWI) | Wheel `typing_extensions-4.16.0-py3-none-any.whl` (METADATA, Lizenzdatei) | zulässig mit Auflage | PSF-2.0 §2: Copyright-Hinweis der PSF beibehalten; im Hinweis Abschnitt 4. PSF-2.0 stand nicht wörtlich in Regel 1: Lesart vom Owner am 17.12.2026 bestätigt, Regel 1 nennt PSF-2.0 seither |
| 59 | urllib3 | 2.7.0 | Expression `MIT` | MIT-Text | Wheel `urllib3-2.7.0-py3-none-any.whl` (METADATA, Lizenzdatei) | zulässig |  |
| 60 | zipp | 4.1.0 | Expression `MIT` | MIT-Text | Wheel `zipp-4.1.0-py3-none-any.whl` (METADATA, Lizenzdatei) | zulässig |  |
| 61 | accelerate | 1.15.0 | License `Apache`; Klassifikator `Apache Software License` | Apache-2.0-Volltext | Wheel `accelerate-1.15.0-py3-none-any.whl` (METADATA, Lizenzdatei; SHA256 97eacca0…, Abruf 2026-12-22) | zulässig | reines Python; neu mit A1347, Abschnitt 4.6 (auch zur Meldung CVE-2026-69112) |
| 62 | psutil | 7.2.2 | License `BSD-3-Clause` | BSD-3-Clause-Text | Wheel `psutil-7.2.2-cp36-abi3-manylinux2010_x86_64.manylinux_2_12_x86_64.manylinux_2_28_x86_64.whl` (METADATA, Lizenzdatei; SHA256 076a2d2f…, Abruf 2026-12-22) | zulässig | von accelerate verlangt; C-Erweiterung eigenes Werk, kein `.libs/`; neu mit A1347 |
| 63 | torchvision | 0.28.0 | License `BSD` | BSD-3-Clause-Text, nur für torchvision selbst; für sieben mitgelieferte Bibliotheken und giflib keine | Wheel `torchvision-0.28.0-cp311-cp311-manylinux_2_28_x86_64.whl` (SHA256 7e80f543…) und `…-cp312-cp312-…` (028a3d48…), METADATA, Lizenzdatei, Inhalt, Abruf 2026-12-22 | zulässig mit Auflage | gilt erst mit dem Ja des Owners; zwei Bibliotheken von NVIDIA ohne Lizenzdatei wie bei triton; Nennung im Hinweis Abschnitte 2 b und 4; Abschnitt 4.6 |

## 3 · Auflagen und wo sie erfüllt sind

| Paket | Auflage | erfüllt in `HINWEIS-LIZENZEN.txt` |
|---|---|---|
| certifi, tqdm | MPL-2.0 §3.2: wer die ausführbare Form weitergibt, nennt, wo die Quellform zu haben ist. Visbox gibt beide nicht weiter (pip holt sie), der Hinweis nennt den Bezugsort trotzdem | Abschnitt 3 «MPL-2.0» |
| typing-extensions (auch in setuptools eingebettet) | PSF-2.0 §2: Lizenz und Copyright-Hinweis der PSF bleiben erhalten | Abschnitt 4, wörtlicher Hinweis |
| regex | Herkunft aus dem `re`-Modul (Secret Labs AB, CNRI Python 1.6); der CNRI-Text liegt dem Wheel nicht bei (`regex-2026.7.19.dist-info/licenses/LICENSE.txt` enthält nur den Herkunftssatz und Apache-2.0) | Abschnitt 4: Herkunftssatz und Bezugsort des CNRI-Textes (SPDX-Verzeichnis, dort Verweis auf OSI); die Nennung ist die Auflage |
| requests | Apache-2.0 §4d: Inhalt der `NOTICE`-Datei | Abschnitt 4, wörtlich |
| pillow | FreeType License: Nennung in der Dokumentation | Abschnitt 4, wörtlicher Satz |
| numpy, torch | `libquadmath` (LGPL-2.1+, Ausnahme 101), `libgfortran` und `libgomp` (GPL-3.0+ mit GCC-Ausnahme), GPL-3.0-Text ohne Code in torch | Abschnitt 4; im Produkt-`NOTICE` schon geführt |
| triton | rund 90 MB NVIDIA-Werkzeuge ohne eigene Lizenzdatei (Binärprüfung §4.5) | Abschnitt 2 «NVIDIA» |
| torchvision | mitgelieferte Bibliotheken ohne Lizenztext im Wheel: IJG verlangt die Nennung der Independent JPEG Group, die übrigen den Erhalt ihres Hinweises; NVIDIA wie bei triton | Abschnitt 2 b (NVIDIA) und Abschnitt 4 (die übrigen, mit Bezugsort) |
| tokenizers | Lizenztext fehlt im Wheel | Abschnitt 3, Apache-2.0 genannt |
| shellingham (ISC), typing-extensions (PSF-2.0), regex (CNRI-Python) | Regel 1 nannte diese permissiven Lizenzen nicht wörtlich | Owner-Entscheid 17.12.2026: `CLAUDE.md` Regel 1 nennt sie seither (Abschnitt 5) |
| setuptools (autocommand 2.2.2, LGPL-3.0) | Ausnahme 101 «Mitgeliefert»: unverändert, austauschbar, deklariert (Entscheid 17.12.2026) | Abschnitt 4, mit `AUFLOESUNG: Mitgeliefert`; dazu im Produkt-`NOTICE` |
| cuda-toolkit | wie die NVIDIA-Pakete (Entscheid 17.12.2026) | Abschnitt 2 b |
| alle NVIDIA-Pakete | O-20261217-01 | Abschnitt 2, Formel wörtlich |

## 4 · Die Funde, einzeln

### 4.1 setuptools bettet autocommand unter LGPL-3.0 ein

`torch` 2.13.0 verlangt `setuptools>=77.0.3` **ohne Bedingung** (`Requires-Dist`), darum steht
`setuptools==78.1.0` in der Liste. Das Wheel deklariert MIT (Klassifikator `MIT License`) und
bringt unter `setuptools/_vendor/` 16 eingebettete Pakete mit eigenen Lizenzdateien mit:
MIT (backports.tarfile, inflect, jaraco.collections, jaraco.context, jaraco.functools,
jaraco.text, more_itertools, platformdirs, tomli, typeguard, wheel, zipp), Apache-2.0
(importlib_metadata), Apache-2.0 oder BSD-2 (packaging), PSF-2.0 (typing_extensions) und
**autocommand 2.2.2 mit dem Volltext der GNU Lesser General Public License Version 3**
(`setuptools/_vendor/autocommand-2.2.2.dist-info/LICENSE`; die sechs Quelldateien unter
`setuptools/_vendor/autocommand/` tragen den LGPL-Kopf «This file is part of autocommand»).

Wer es lädt: gelesen am Wheel (`pip download --no-deps`), alle `.py`-Dateien nach `autocommand`
durchsucht. Importiert wird es nur von `jaraco/text/show-newlines.py` und
`jaraco/text/strip-prefix.py`; beide Namen tragen einen Bindestrich und sind mit `import` nicht
erreichbar. setuptools selbst und Visbox laden autocommand nicht.

Einordnung nach Regel 1: Es ist eine LGPL-Komponente **ohne Prozessgrenze** im Produkt-venv.
Sie reist unverändert in einem permissiven Paket mit, niemand bindet sie direkt ein, sie ist mit
setuptools austauschbar: das ist der Fall der **Ausnahme 101** («Mitgeliefert», wie libquadmath).
Die Ausnahme war für libquadmath entschieden worden, und der Auftrag A1183 verlangte bei LGPL
ohne Prozessgrenze eine Frage an den Owner. **Entscheid 17.12.2026:** die Ausnahme 101 gilt auch
hier. Darum: **Urteil «zulässig mit Auflage»** (Nennung im Hinweis, Abschnitt 4 dort, und im
Produkt-`NOTICE` mit `AUFLOESUNG: Mitgeliefert`).

### 4.2 cuda-toolkit trägt keine Lizenzangabe

`cuda-toolkit` 13.0.3.0 hat weder `License-Expression` noch `License` noch einen
Lizenz-Klassifikator, und das Wheel enthält nur `METADATA`, `WHEEL` und `RECORD`: ein
Metapaket, das über seine Extras die `nvidia-*`-Bibliotheken nachzieht. Es liefert kein Werk,
dessen Lizenz zu prüfen wäre; nach dem Auftrag A1183 ging «keine Angabe» trotzdem an den Owner.
**Entscheid 17.12.2026:** wie die übrigen NVIDIA-Pakete nach O-20261217-01, nicht ausgeliefert, vom
Paketindex. **Urteil «zulässig mit Auflage»** (Auflage: im Hinweis unter NVIDIA geführt).

### 4.3 Metadaten und Lizenzdatei widersprechen sich bei zwei NVIDIA-Paketen

- `nvidia-nccl-cu13` 2.29.7: Metadaten `LicenseRef-NVIDIA-Proprietary`, Lizenzdatei ein
  BSD-3-Clause-Text mit Copyright NVIDIA. Die Binärprüfung führte das Paket als «ungeprüft»
  (dort ohne Lizenzdatei am Artefakt); jetzt ist die Datei gelesen.
- `nvidia-nvtx` 13.0.85: Feld `License: Apache 2.0`, Klassifikator `Other/Proprietary License`,
  Lizenzdatei der Apache-2.0-Volltext.

Beide werden wie alle NVIDIA-Laufzeitpakete behandelt (nicht ausgeliefert, vom Paketindex). Die
strengere Lesart (proprietär) ändert am Urteil nichts.

### 4.4 Drei Lizenzen stehen nicht wörtlich in Regel 1

ISC (`shellingham`), PSF-2.0 (`typing-extensions`, eingebettet auch in setuptools) und
CNRI-Python (Anteil von `regex`) sind permissiv, ohne Copyleft, OSI-anerkannt; Regel 1 zählt
aber nur MIT, Apache-2.0, BSD und MPL-2.0 auf. Der Auftrag nennt PSF-2.0 selbst als Auflage. Das
Urteil ist darum «zulässig mit Auflage»; die Lesart hat der Owner am 17.12.2026 bestätigt, und Regel 1
nennt die drei Lizenzen seither ausdrücklich.

### 4.5 Was gegenüber A1178 neu belegt ist

Die 41 im Bau A1178 als «nicht geprüft» gemeldeten Pakete stehen alle in der Tabelle; 8 davon
(`nvidia-cuda-nvrtc`, `nvidia-cufft`, `nvidia-cufile`, `nvidia-curand`, `nvidia-cusolver`,
`nvidia-cusparse`, `nvidia-nvjitlink`, `nvidia-nvtx`) stehen in der Binärprüfung nur in der
Sammelzeile Z. 134 ohne Fassung und verweisen darauf. Die Angaben aus A1178
(`anhang/20261216-A1178/fassungen.md` in der Zentrale, aus der installierten Umgebung) stimmen
mit den hier gelesenen Metadaten überein; neu ist die Lizenzdatei je Paket und der
setuptools-Fund.

### 4.6 torchvision, accelerate und psutil (A1347, 22.12.2026)

**Stand:** Der Owner hat am 22.12.2026 Ja gesagt (O-20261222-13).

**Wozu:** Der Prozessor von Qwen-Image-2.1 und Qwen-Image-Edit-2511 lädt ohne `torchvision` nicht.
`accelerate` trägt das Auslagern, wenn ein Bildmodell nicht ganz auf die Karte passt; `psutil` verlangt es
ohne Bedingung. `torchvision` 0.28.0 verlangt genau `torch==2.13.0`. Weitere Pakete ziehen die drei nicht nach.

**Was im Wheel von torchvision mitkommt**, gelesen am Artefakt (cp311 und cp312 tragen unter
`torchvision.libs/` Byte für Byte dieselben sieben Dateien). Eine Lizenzdatei liegt nur für torchvision selbst bei:

| Datei | Werk und Fassung | woran gelesen | Lizenz, Quelle | Einordnung |
|---|---|---|---|---|
| `libjpeg.5980e1e3.so.8` | libjpeg-turbo 3.1.3 | Zeichenkette «libjpeg-turbo version 3.1.3» | IJG und BSD-3-Clause, SIMD-Teil Zlib; `LICENSE.md` am Tag 3.1.3 | permissiv, wie in Pillow (Zeile 42) |
| `libpng16.1c0b398e.so.16` | libpng 1.6.56 | Zeichenkette «libpng version 1.6.56» | PNG Reference Library License version 2; `LICENSE` am Tag v1.6.56 | permissiv, wie in Pillow |
| `libwebp.4fcc8f97.so.7`, `libsharpyuv.5a6b5d87.so.0` | libwebp 1.6.0, libsharpyuv 0.4.2 | Rückgabewert von `WebPGetEncoderVersion` und `SharpYuvGetVersion` | BSD-3-Clause, dazu eine Patentzusage; `COPYING`, `PATENTS` am Tag v1.6.0 | permissiv, wie in Pillow |
| `libz.b9a71669.so.1` | zlib 1.3.2 | Zeichenkette «inflate 1.3.2» | Zlib; `LICENSE` am Tag v1.3.2 | permissiv, wie in Pillow |
| in `image.so` statisch | giflib 5.2.2 | Symbole `DGif*`; Fassung aus dem Quellrepo am Tag v0.28.0 | MIT; `giflib/README` dort | permissiv |
| `libcudart.faf08d9a.so.13` | NVIDIA CUDA Runtime 13.0 | SHA256 96c42e41…, Byte für Byte die Datei aus `nvidia-cuda-runtime` 13.0.96 (Zeile 29) | NVIDIA CUDA Toolkit EULA | proprietär, schon in der Liste |
| `libnvjpeg.36e11081.so.13` | NVIDIA nvJPEG, CUDA 13.0 | Zeichenkette «release 13.0, V13.0.85» | NVIDIA CUDA Toolkit EULA | proprietär, neu |

Kein GPL-, AGPL- oder LGPL-Fund. Das EULA im Paket `nvidia-cuda-runtime` 13.0.96 führt `libcudart.so` und
`libnvjpeg.so` in Attachment A unter den Dateien, die weitergegeben werden dürfen. Visbox gibt sie nicht
weiter: pip holt das Wheel beim Nutzer vom Paketindex. Der Fall gleicht `triton` (Zeile 56), das ebenfalls
Dateien von NVIDIA ohne Lizenzdatei mitbringt. Darum das Urteil **«zulässig mit Auflage»**.

**Bekannte Sicherheitslücken** (Paketindex und OSV, 22.12.2026): accelerate 1.15.0, psutil 7.2.2 und
torchvision 0.28.0 keine.
Darum 1.15.0 und nicht 1.14.0: Bis 1.14.0 gilt CVE-2026-69112 (GHSA-4j2p-28q2-5m79, Stufe mittel). Ein
präparierter Gewichts-Index kann dort `load_checkpoint_in_model` und `load_checkpoint_and_dispatch` dazu
bringen, fremde Dateien zu lesen oder stehen zu bleiben. Der Abschnitt, der die Namen aus dem Index liest, ist in
1.15.0 unverändert, auch wenn der Eintrag die Fassung nicht nennt. Visbox, diffusers und transformers rufen keine
der beiden Funktionen auf (Quelltext durchsucht), und der Abruf prüft jede Gewichtsdatei mit Prüfsumme.

## 5 · Entscheide des Owners vom 17.12.2026 (Owner-Tor 2 Lizenzen)

Die drei Fragen aus A1183 hat der Owner am 17.12.2026 beantwortet, jede mit der Empfehlung:

1. **setuptools/autocommand (LGPL-3.0):** «Ja, mit Hinweis». Die Ausnahme 101 «Mitgeliefert» gilt
   auch für autocommand in setuptools: unverändert, nicht eingebunden, nicht importierbar geladen,
   austauschbar; setuptools ist für torch Pflicht. Urteil **zulässig mit Auflage**; Eintrag im
   Produkt-`NOTICE` mit `AUFLOESUNG: Mitgeliefert` und im Hinweis (A1184).
2. **cuda-toolkit ohne Lizenzangabe:** «Ja, wie NVIDIA». Geführt wie die übrigen NVIDIA-Pakete nach
   O-20261217-01, nicht ausgeliefert, vom Paketindex; es enthält kein Werk. Urteil **zulässig mit
   Auflage**.
3. **ISC, PSF-2.0, CNRI-Python:** «Ja, Regel ergänzen». Sie gelten als permissiv im Sinn von
   Regel 1; `CLAUDE.md` nennt sie in Regel 1 seit A1184 ausdrücklich.

Damit trägt jede der ersten 60 Zeilen ein Urteil «zulässig» oder «zulässig mit Auflage». Die
Veröffentlichung des Linux-Pakets selbst bleibt eine Entscheidung des Owners.

## 6 · Wie die Probe zählt

`anhang/20261217-A1183/probe_lizenzbericht.py` (Zentrale) fährt `pip install --dry-run
--report` auf die Liste und vergleicht: Zahl und Paare Name/Fassung der Tabellenzeilen (erste
Zelle eine Nummer), Pflichtzellen, Urteil aus drei Werten, die 41 aus A1178, den Verweis auf
die Binärprüfung bei jedem dort geführten Paket, und im Hinweis: Visbox mit Apache-2.0, jedes
Paket, die NVIDIA-Formel und die Modellgewichte.
