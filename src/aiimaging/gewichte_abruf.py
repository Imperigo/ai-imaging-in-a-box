"""Gewichte holen (A1201): Lizenzhinweis, Zustimmung, Fortschritt, Prüfsumme.

    python3 -m aiimaging.gewichte_abruf                       # zeigen, fragen, holen
    python3 -m aiimaging.gewichte_abruf --zeigen              # nur zeigen, ohne Netz
    python3 -m aiimaging.gewichte_abruf --nur qwen-image-2.1  # ausdrückliche Wahl

Visbox liefert keine Gewichte aus. Der Nutzer holt sie selbst von der offiziellen Ablage und sieht
vorher die Lizenz (O-20261222-02). Darum gilt hier:

* **Erst zeigen, dann fragen, dann holen.** Vor der ersten Anfrage stehen je Gewicht der Hinweissatz
  aus ``docs/LIZENZPRUEFUNG_GEWICHTE_2026-12.md`` (wortgleich, die Probe vergleicht), der Name der
  Lizenz und die Adresse des Lizenztexts an der festen Revision. Ohne Ja geht keine Anfrage hinaus.
* **Qwen-Image-2.1 hat eine eigene Frage.** Ein Ja zu den übrigen Gewichten holt es nie. Den Schalter
  für die 1.0 trägt ``QWEN_NUR_AUF_WAHL``, nur dort.
* **Eine Tabelle.** Quelle, Revision, Grösse und SHA-256 jeder Datei stehen in ``GEWICHTE``. Keine
  Umgebungsvariable und kein Schalter ändert eine Adresse.
* **Nur https, nur die Quelle.** ``huggingface.co`` leitet grosse Dateien auf seinen Verteiler weiter,
  gemessen am 22.12.2026: ``us.aws.cdn.hf.co``. Der vordere Teil nennt die Region und wechselt mit dem
  Standort; erlaubt ist darum die Endung ``.cdn.hf.co`` der Quelle, sonst nichts. Was ankommt,
  entscheidet in jedem Fall die Prüfsumme.
* **Halb heisst nie fertig.** Geladen wird in ``<Modellordner>/.abruf-teil/``, jede Datei als
  ``….teil``. Erst wenn alle Dateien eines Gewichts ihre Prüfsumme bestanden haben, kommt sein Ordner
  in einem Schritt an seinen Platz. Ein Abbruch lässt dort nichts zurück.
* **Ein Durchgang.** Die Prüfsumme entsteht beim Laden; 33 GB werden nicht ein zweites Mal gelesen.
* **Abgebrochen heisst nicht verloren** (A1202). Was geladen war, bleibt in der Werkstatt und zählt
  nirgends als Gewicht. Der nächste Lauf verlangt nur den Rest. Neben ``….teil`` steht in ``….stand``,
  für welche Prüfsumme das Stück gilt und bis wohin es sicher auf der Platte liegt; was darüber
  hinausgeht (Stromausfall), wird abgeschnitten. Beim Fortsetzen rechnet die Visbox alles, was schon da
  ist, noch einmal nach: Einem Rest von gestern wird nicht geglaubt. Passt er nicht, beginnt die Datei
  einmal von vorne.

Ausgang: 0 fertig oder nichts gewünscht; 2 abgewiesen, bevor etwas geladen wurde; 3 mindestens ein
Gewicht nicht geholt (Satz je Gewicht); 130 abgebrochen.
"""
from __future__ import annotations

import argparse
import contextlib
import errno
import hashlib
import http.client
import os
import re
import select
import shutil
import signal
import ssl
import stat
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from pathlib import Path

try:
    import fcntl
except ImportError:        # Windows: ohne Sperre gegen einen zweiten gleichzeitigen Abruf
    fcntl = None

#: DER SCHALTER FÜR DIE 1.0 (O-20261219-08, O-20261222-02), die einzige Stelle. ``False``:
#: Qwen-Image-2.1 gehört zum Standard-Abruf, mit eigener Frage. ``True`` (ab der öffentlichen 1.0): Es
#: fehlt dort und kommt nur mit ``--nur qwen-image-2.1``, ebenfalls mit eigener Frage.
QWEN_NUR_AUF_WAHL = False

#: Diese Fassung von diffusers liefert das Linux-Paket (``packaging/linux/anforderungen-linux.txt``), und
#: ihr fehlt die Pipeline-Klasse von Qwen-Image-2.1. Eine Probe vergleicht sie mit der Datei: Trägt das
#: Paket eine Fassung mit der Klasse, wird der Satz darunter auf "" gesetzt und fällt weg.
DIFFUSERS_OHNE_QWEN = "0.39.0"
QWEN_NICHT_RECHENBAR = ("     Wichtig: Das Linux-Paket der Visbox kann mit Qwen-Image-2.1 noch nicht rechnen. Die Dateien "
                        "nützen dort erst mit einer neueren Visbox; bis dahin belegen sie nur Platz.\n")

WERKSTATT = ".abruf-teil"
#: So oft kommt Geladenes sicher auf die Platte, und so viel muss von einem Gewicht mindestens da sein,
#: damit es nach einem Abbruch liegen bleibt. Weniger ist in Sekunden wieder geholt.
STUECK = 64 << 20
BLOCK = 1 << 20
FRIST_S = 60.0
#: Bleibt nach dem Laden mindestens frei, damit der Rechner nicht an einer vollen Platte steht.
RESERVE = 2_000_000_000
APACHE_WORTLAUT = "https://www.apache.org/licenses/LICENSE-2.0"
NEU_STARTEN = "Nächster Schritt: denselben Befehl noch einmal starten"
ORDNER_GESPERRT = ("Der Modellordner lässt sich nicht beschreiben. Nächster Schritt: prüfen, ob das Laufwerk "
                   "angeschlossen ist, ob dort wirklich ein Ordner liegt und ob du darin Dateien anlegen darfst.")
EINGEHAENGT = (f"In «{WERKSTATT}» im Modellordner liegt ein eingehängter oder verknüpfter Ordner. Die Visbox hat ihn "
               "nicht angerührt. Nächster Schritt: ihn aushängen oder die Verknüpfung entfernen, dann denselben "
               "Befehl noch einmal starten.")


@dataclass(frozen=True)
class Datei:
    pfad: str          #: relativ zum Ordner des Gewichts, gleich wie in der Ablage
    sha256: str
    groesse: int       #: Byte


@dataclass(frozen=True)
class Gewicht:
    nr: int                    #: Nummer im Lizenzbericht (G1 bis G10)
    schluessel: str            #: Name für ``--nur`` und Ordner unter der Modellwurzel
    name: str
    quelle: str                #: Kennung der Ablage
    revision: str
    lizenz: str
    lizenzdatei: str           #: Lizenztext in der Ablage; leer, wenn dort keiner liegt
    vorgabe: bool              #: gehört zu dem, was die Visbox ohne weitere Wahl benutzt
    eigene_zustimmung: bool    #: Marke «Lizenz offen»: nie durch ein Ja zu anderen Gewichten
    hinweis: str
    dateien: tuple[Datei, ...]

    @property
    def groesse(self) -> int:
        return sum(d.groesse for d in self.dateien)


# Angaben der Ablagen an der festen Revision, gelesen am 22.12.2026. SHA-256 grosser Dateien laut
# Ablage; die kleinen Textdateien nennt sie nur mit Git-Kennung, sie sind geladen, gegen diese Kennung
# geprüft und nachgerechnet. Enthalten ist, was ``diffusers`` und ``transformers`` zum Laden brauchen,
# also auch ``scheduler/`` und ``processor/``, die ``Backbone.dateien`` nicht nennt.
GEWICHTE = (
    Gewicht(
        nr=1, schluessel="z-image-turbo", name="Z-Image-Turbo",
        quelle="Tongyi-MAI/Z-Image-Turbo",
        revision="f332072aa78be7aecdf3ee76d5c247082da564a6",
        lizenz="Apache-2.0", lizenzdatei="", vorgabe=True, eigene_zustimmung=False,
        hinweis=(
            "Z-Image-Turbo von Tongyi-MAI, rund 32,9 GB, aus der offiziellen Ablage auf Hugging "
            "Face. Lizenz Apache-2.0: Nutzung frei, auch kommerziell; wer die Gewichte "
            "weitergibt, legt den Lizenztext bei."),
        dateien=(
            Datei("model_index.json",
                  "18a90e1bc117a29a8b7961bb200c86ff0b9704609e87c7171511dc724fcdc9d3", 467),
            Datei("scheduler/scheduler_config.json",
                  "3b979ab0956e4f5e8d02ec409ac6a4ece1555191d15bd10788fdc85fea5d13fc", 173),
            Datei("text_encoder/config.json",
                  "8ba006f74fecfaaeb392872a60f4a480e7ec9860153d2e1b769ec81f9a147f8a", 726),
            Datei("text_encoder/generation_config.json",
                  "2325da0f15bb848e018c5ae071b7943332e9f871d6b60e2ed22ca97d4cb993d2", 239),
            Datei("text_encoder/model-00001-of-00003.safetensors",
                  "328a91d3122359d5547f9d79521205bc0a46e1f79a792dfe650e99fc2d651223", 3957900840),
            Datei("text_encoder/model-00002-of-00003.safetensors",
                  "6cd087b316306a68c562436b5492edbcf6e16c6dba3a1308279caa5a58e21ca5", 3987450520),
            Datei("text_encoder/model-00003-of-00003.safetensors",
                  "7ca841ee75b9c61267c0c6148fd8d096d3d21b6d3e161256a9b878154f91fc52", 99630640),
            Datei("text_encoder/model.safetensors.index.json",
                  "6dc0981b8829fead746441f68f38f24c5ca4a3a66351f652c26c6df0efc43ab2", 32819),
            Datei("tokenizer/merges.txt",
                  "8831e4f1a044471340f7c0a83d7bd71306a5b867e95fd870f74d0c5308a904d5", 1671853),
            Datei("tokenizer/tokenizer.json",
                  "aeb13307a71acd8fe81861d94ad54ab689df773318809eed3cbe794b4492dae4", 11422654),
            Datei("tokenizer/tokenizer_config.json",
                  "d5d09f07b48c3086c508b30d1c9114bd1189145b74e982a265350c923acd8101", 9732),
            Datei("tokenizer/vocab.json",
                  "ca10d7e9fb3ed18575dd1e277a2579c16d108e32f27439684afa0e10b1440910", 2776833),
            Datei("transformer/config.json",
                  "06d49d1ae533f825c4704cc616fc8bc7826e9d449dde292cc7a95163c69af24a", 473),
            Datei("transformer/diffusion_pytorch_model-00001-of-00003.safetensors",
                  "95facd593e2549e8252acb571c653d57f7ddb7f1060d4e81712f152555a88804", 9973693184),
            Datei("transformer/diffusion_pytorch_model-00002-of-00003.safetensors",
                  "a4bbe43ee184a1fb5af4b412d27555f532893bdc3165b1149e304ed82b5d7015", 9973714824),
            Datei("transformer/diffusion_pytorch_model-00003-of-00003.safetensors",
                  "aba4e37a590e63210878160a718d916d80398f4e1f78ab6c9b2b2a00d92769fa", 4672282880),
            Datei("transformer/diffusion_pytorch_model.safetensors.index.json",
                  "182a119d8018bfc61c9a62685a384af3b7d4a2f8aabbe766e07c9e1eda5b97ab", 48969),
            Datei("vae/config.json",
                  "e80af1e64a71883a9d10c3159d2e493e5934508da57852f6a180ae6ae63b14bd", 805),
            Datei("vae/diffusion_pytorch_model.safetensors",
                  "f5b59a26851551b67ae1fe58d32e76486e1e812def4696a4bea97f16604d40a3", 167666902),
        )),
    Gewicht(
        nr=2, schluessel="z-image-controlnet-union", name="ControlNet Union 1.0 (Z-Image-Turbo)",
        quelle="alibaba-pai/Z-Image-Turbo-Fun-Controlnet-Union",
        revision="01c794d57ff16844b24d0580471fa9d686e7a465",
        lizenz="Apache-2.0", lizenzdatei="", vorgabe=True, eigene_zustimmung=False,
        hinweis=(
            "ControlNet Union für Z-Image-Turbo von alibaba-pai, rund 3,1 GB, aus der "
            "offiziellen Ablage auf Hugging Face. Lizenz Apache-2.0: Nutzung frei, auch "
            "kommerziell; wer die Gewichte weitergibt, legt den Lizenztext bei."),
        dateien=(
            Datei("Z-Image-Turbo-Fun-Controlnet-Union.safetensors",
                  "86c085c0d7853f12ce5183499934b54d08371c60f549c5a6b20615cd23989388", 3101572408),
        )),
    Gewicht(
        nr=3, schluessel="z-image-controlnet-union-2.1", name="ControlNet Union 2.1 (Z-Image-Turbo)",
        quelle="alibaba-pai/Z-Image-Turbo-Fun-Controlnet-Union-2.1",
        revision="5155fc56d17821007d6f62ac192c09e0f0e72016",
        lizenz="Apache-2.0", lizenzdatei="", vorgabe=False, eigene_zustimmung=False,
        hinweis=(
            "ControlNet Union 2.1 für Z-Image-Turbo von alibaba-pai, eine Datei von rund 6,7 GB "
            "aus der offiziellen Ablage auf Hugging Face. Lizenz Apache-2.0: Nutzung frei, auch "
            "kommerziell; wer die Gewichte weitergibt, legt den Lizenztext bei."),
        dateien=(
            Datei("Z-Image-Turbo-Fun-Controlnet-Union-2.1-2602-8steps.safetensors",
                  "d1251cc7bc3486bc61d25c3be498ef394c31c85ddf4ee9137d2e933411f4a689", 6712485600),
        )),
    Gewicht(
        nr=4, schluessel="qwen-image-edit-2511", name="Qwen-Image-Edit-2511",
        quelle="Qwen/Qwen-Image-Edit-2511",
        revision="6f3ccc0b56e431dc6a0c2b2039706d7d26f22cb9",
        lizenz="Apache-2.0", lizenzdatei="", vorgabe=False, eigene_zustimmung=False,
        hinweis=(
            "Qwen-Image-Edit-2511 von Qwen, rund 57,7 GB, aus der offiziellen Ablage auf Hugging "
            "Face. Lizenz Apache-2.0: Nutzung frei, auch kommerziell; wer die Gewichte "
            "weitergibt, legt den Lizenztext bei."),
        dateien=(
            Datei("model_index.json",
                  "5ba11ceee68457ad6a48b899b8c9493e347f4685e11e5eeca952a13f16549e35", 516),
            Datei("processor/added_tokens.json",
                  "58b54bbe36fc752f79a24a271ef66a0a0830054b4dfad94bde757d851968060b", 605),
            Datei("processor/chat_template.jinja",
                  "a0bc6f6fc7a29a80017a433e8f03a1cc1236e838a944a2d034295a60c4f2fddb", 1017),
            Datei("processor/merges.txt",
                  "8831e4f1a044471340f7c0a83d7bd71306a5b867e95fd870f74d0c5308a904d5", 1671853),
            Datei("processor/preprocessor_config.json",
                  "e98b81513c5d03209ac71194b3cd5303b90956097ffdb9e2aa64d6d1a13ae74e", 826),
            Datei("processor/special_tokens_map.json",
                  "76862e765266b85aa9459767e33cbaf13970f327a0e88d1c65846c2ddd3a1ecd", 613),
            Datei("processor/tokenizer.json",
                  "9c5ae00e602b8860cbd784ba82a8aa14e8feecec692e7076590d014d7b7fdafa", 11421896),
            Datei("processor/tokenizer_config.json",
                  "1b20115c83f30580a8c0fc330f47fad9222dccd4f739fe2d48e62ee93d28ac19", 4727),
            Datei("processor/video_preprocessor_config.json",
                  "6763a66890170c801051d721ac1679339c2f1a4f4e31076bc58661756670c32f", 910),
            Datei("processor/vocab.json",
                  "ca10d7e9fb3ed18575dd1e277a2579c16d108e32f27439684afa0e10b1440910", 2776833),
            Datei("scheduler/scheduler_config.json",
                  "7ee767e37bae4af31d4eb935e125bb20a2237eeecafd22af6610093865c6f587", 485),
            Datei("text_encoder/config.json",
                  "4a49f14a1594fd988ab301e491ac522cd9b0e8fd1c9232b806c54568f348c1fb", 3146),
            Datei("text_encoder/generation_config.json",
                  "50867494bddf9ddc8e289e6214be5a2263e68f16c127a3652c6eb9f17990e5d9", 244),
            Datei("text_encoder/model-00001-of-00004.safetensors",
                  "d725335e4ea2399be706469e4b8807716a8fa64bd03468252e9f7acf2415fee4", 4968243304),
            Datei("text_encoder/model-00002-of-00004.safetensors",
                  "b1830db6908dcc76df3a71492acbcf2b8cac130114cf1f3c2d9edae8de8c6de3", 4991495816),
            Datei("text_encoder/model-00003-of-00004.safetensors",
                  "09c1807c6d00d7cab94f7db39d4c02ebb8537225ccde383861ac48db97945aa6", 4932751040),
            Datei("text_encoder/model-00004-of-00004.safetensors",
                  "5dd068336d14d45ffb43cef374d286cc6ba9d8741b028f90a7d040d847961f4a", 1691924384),
            Datei("text_encoder/model.safetensors.index.json",
                  "4be35310ddc165e46e88de4c3fec8c1210014b0b8717f4544d82cc740814ae0c", 57655),
            Datei("tokenizer/added_tokens.json",
                  "58b54bbe36fc752f79a24a271ef66a0a0830054b4dfad94bde757d851968060b", 605),
            Datei("tokenizer/chat_template.jinja",
                  "44d5f08f3f72b837eaad09f13a54c1f9f4eb58d75240334548b7fd52a5437fa5", 2427),
            Datei("tokenizer/merges.txt",
                  "8831e4f1a044471340f7c0a83d7bd71306a5b867e95fd870f74d0c5308a904d5", 1671853),
            Datei("tokenizer/special_tokens_map.json",
                  "76862e765266b85aa9459767e33cbaf13970f327a0e88d1c65846c2ddd3a1ecd", 613),
            Datei("tokenizer/tokenizer_config.json",
                  "0a04a9d7d4a62b28482bdfe726c122756de85714fb64166ace92ae75b8f57614", 4686),
            Datei("tokenizer/vocab.json",
                  "87a257b04b17642a0688c98cd1df89c398bda4fee532d6f88b38a659ecb4ac8d", 3383407),
            Datei("transformer/config.json",
                  "43c02875ed3e0d4c1b3a1007b34505d0bd2c1607fc90b2107c5e39c53d187113", 362),
            Datei("transformer/diffusion_pytorch_model-00001-of-00005.safetensors",
                  "2a0c30c9ba44a5f11c21ca139e37951430bbde814ff4e0b5b1a68b80530e7a1a", 9973578592),
            Datei("transformer/diffusion_pytorch_model-00002-of-00005.safetensors",
                  "54ec249b07b4376e19cf16b764054f03ca03ae2cfbd9939453e2085f4e9bd259", 9987326072),
            Datei("transformer/diffusion_pytorch_model-00003-of-00005.safetensors",
                  "c55157843525653161e8f6af5acc670ba3aceff04284f7cf657199d24d065e16", 9987307440),
            Datei("transformer/diffusion_pytorch_model-00004-of-00005.safetensors",
                  "ffcfb5a4895702635890a67bad183591e0ae515d794bdcb26e217b27a7f6d12d", 9930685712),
            Datei("transformer/diffusion_pytorch_model-00005-of-00005.safetensors",
                  "2b2556b736629e10a5a0dfa14606f2057f4f81c2ba53f94103682c7ac42d4940", 982130472),
            Datei("transformer/diffusion_pytorch_model.safetensors.index.json",
                  "034f003b74493730e1c595b2e23232e99d9e28bcef3b4c10c56d1b53eee4b435", 198887),
            Datei("vae/config.json",
                  "c448160dba5ce79c965cb075ee02e18d1c42eb6424f787e5869790d577b56a65", 730),
            Datei("vae/diffusion_pytorch_model.safetensors",
                  "0c8bc8b758c649abef9ea407b95408389a3b2f610d0d10fcb054fe171d0a8344", 253806966),
        )),
    Gewicht(
        nr=5, schluessel="flux2-klein-4b", name="FLUX.2 [klein] 4B",
        quelle="black-forest-labs/FLUX.2-klein-4B",
        revision="e7b7dc27f91deacad38e78976d1f2b499d76a294",
        lizenz="Apache-2.0", lizenzdatei="LICENSE.md", vorgabe=False, eigene_zustimmung=False,
        hinweis=(
            "FLUX.2 [klein] 4B von Black Forest Labs, rund 16,0 GB, aus der offiziellen Ablage "
            "auf Hugging Face. Lizenz Apache-2.0 (nur die 4B-Fassung): Nutzung frei, auch "
            "kommerziell; wer die Gewichte weitergibt, legt den Lizenztext bei."),
        dateien=(
            Datei("model_index.json",
                  "51a76cb1cf3ed37423a1128c79c22faee8e6fbe7f5aaeb737f0a258930dbaac0", 446),
            Datei("scheduler/scheduler_config.json",
                  "067afb012cef64553a763447d1efd93daeffcc0123ca7e25b09f8de20b90762e", 486),
            Datei("text_encoder/config.json",
                  "214b4c29a0d975e9fddf9994a5673f22cb2c4c5750352f9227c2c3251ebeab40", 1536),
            Datei("text_encoder/generation_config.json",
                  "4347b1aeed2b2b78bc059920a0b7f5fec71482e1344952b76d7665d638d71f13", 214),
            Datei("text_encoder/model-00001-of-00002.safetensors",
                  "8c0506e7f4936fa7e26183a4fd8da4e2bdbc5990ba64ae441f965d51228f36ea", 4967215360),
            Datei("text_encoder/model-00002-of-00002.safetensors",
                  "82f2bd839378541b0557bfabaf37c7d3d637071fdcb73302dedd7cf61162ce07", 3077766632),
            Datei("text_encoder/model.safetensors.index.json",
                  "06b3d5319b6d76d1a4a2433419180016cfd54ed62d086a5e6567a809f8c82634", 32855),
            Datei("tokenizer/added_tokens.json",
                  "c0284b582e14987fbd3d5a2cb2bd139084371ed9acbae488829a1c900833c680", 707),
            Datei("tokenizer/chat_template.jinja",
                  "a55ee1b1660128b7098723e0abcd92caa0788061051c62d51cbe87d9cf1974d8", 4168),
            Datei("tokenizer/merges.txt",
                  "8831e4f1a044471340f7c0a83d7bd71306a5b867e95fd870f74d0c5308a904d5", 1671853),
            Datei("tokenizer/special_tokens_map.json",
                  "76862e765266b85aa9459767e33cbaf13970f327a0e88d1c65846c2ddd3a1ecd", 613),
            Datei("tokenizer/tokenizer.json",
                  "aeb13307a71acd8fe81861d94ad54ab689df773318809eed3cbe794b4492dae4", 11422654),
            Datei("tokenizer/tokenizer_config.json",
                  "443bfa629eb16387a12edbf92a76f6a6f10b2af3b53d87ba1550adfcf45f7fa0", 5404),
            Datei("tokenizer/vocab.json",
                  "ca10d7e9fb3ed18575dd1e277a2579c16d108e32f27439684afa0e10b1440910", 2776833),
            Datei("transformer/config.json",
                  "09733c74a3da6d17dd0a0472a091a8950c7c6935889c32c16cc800ede05029de", 541),
            Datei("transformer/diffusion_pytorch_model.safetensors",
                  "9f29f9edcfdae452a653ffb51a534ca4decd389952c225724ff3b94042612a6e", 7751109744),
            Datei("vae/config.json",
                  "0d6dfb69ae95a5e2ac9836284bbb63d8b38ce67b25ba2dff380752b2a10ab948", 821),
            Datei("vae/diffusion_pytorch_model.safetensors",
                  "ca70d2202afe6415bdbcb8793ba8cd99fd159cfe6192381504d6c4d3036e0f04", 168120878),
        )),
    Gewicht(
        nr=6, schluessel="qwen-image-2.1", name="Qwen-Image-2.1",
        quelle="Qwen/Qwen-Image-2.1",
        revision="d26bb61231c349cf6b7896fa83353113880e1ba3",
        lizenz="Qwen Research License Agreement", lizenzdatei="LICENSE", vorgabe=False, eigene_zustimmung=True,
        hinweis=(
            "Qwen-Image-2.1 von Qwen, rund 33,1 GB, aus der offiziellen Ablage auf Hugging Face. "
            "Lizenz offen: Qwen Research License, nur für Forschung oder Erprobung, keine "
            "kommerzielle Nutzung ohne eigene Lizenz des Herausgebers; mit dem Abruf gilt diese "
            "Lizenz als angenommen, und du stellst den Herausgeber von Ansprüchen Dritter aus "
            "deiner Nutzung frei; bei einem Verstoss endet das Recht, und die Gewichte sind zu "
            "löschen. Bilder aus diesem Modell tragen die Marke «Lizenz offen» und sind nicht "
            "zur Veröffentlichung freigegeben. Ab der öffentlichen Visbox 1.0 ist Qwen-Image-2.1 "
            "nur auf ausdrückliche Wahl und mit Lizenzhinweis abrufbar."),
        dateien=(
            Datei("model_index.json",
                  "cf1ecd104ea090855d60d8cec0895c1e9d6ee41b2f87e231b678beecd1cf7809", 447),
            Datei("processor/added_tokens.json",
                  "c0284b582e14987fbd3d5a2cb2bd139084371ed9acbae488829a1c900833c680", 707),
            Datei("processor/chat_template.jinja",
                  "3636d0f0bd6bef02654cdffdc447b79cb2cef8ab02cc75267345946291a489e4", 5292),
            Datei("processor/merges.txt",
                  "8831e4f1a044471340f7c0a83d7bd71306a5b867e95fd870f74d0c5308a904d5", 1671853),
            Datei("processor/preprocessor_config.json",
                  "93585062a80db5e8ca038efc7726a3e6411d9db948472d81d63c6303993be8c5", 782),
            Datei("processor/special_tokens_map.json",
                  "76862e765266b85aa9459767e33cbaf13970f327a0e88d1c65846c2ddd3a1ecd", 613),
            Datei("processor/tokenizer.json",
                  "aeb13307a71acd8fe81861d94ad54ab689df773318809eed3cbe794b4492dae4", 11422654),
            Datei("processor/tokenizer_config.json",
                  "81ec7bb9530159b326c0bef1d0b6c33d392090524014ea3f0123a3c1eb9c2af5", 5445),
            Datei("processor/video_preprocessor_config.json",
                  "59c5c9eb52182eb14c06ffb10ca9effd29adce5f238a95de23ca14a38dbd2cb1", 817),
            Datei("processor/vocab.json",
                  "ca10d7e9fb3ed18575dd1e277a2579c16d108e32f27439684afa0e10b1440910", 2776833),
            Datei("scheduler/scheduler_config.json",
                  "5895f3a167c14a967fe9ac70c64924ae5acc79799e0679fd12907e594a713cd1", 485),
            Datei("text_encoder/config.json",
                  "6001331949f7f86ab6d791a80b12246d4f8da5159fa08c3e62368a39f36d63a9", 1517),
            Datei("text_encoder/generation_config.json",
                  "4d9818c3d27895c0058828a5f68bc7a4de80c3ae1bcdac90936ce24178063f59", 213),
            Datei("text_encoder/model-00001-of-00004.safetensors",
                  "dde00291b5f7fb92013895310a3da0ddba78674df9f10d505d375243dc01fc6f", 4998056552),
            Datei("text_encoder/model-00002-of-00004.safetensors",
                  "9047faccc0a6d98496a52d55f27be1c94a9c259d1e283fbea0128d054a948d42", 4915962464),
            Datei("text_encoder/model-00003-of-00004.safetensors",
                  "8c54187654c0176b73ae73785bf791dc9a14c9df7fb4310083a09d42048cb57e", 4915962496),
            Datei("text_encoder/model-00004-of-00004.safetensors",
                  "5311532aaaeae3259eb6a7b2c600636be1159adf7ded35f53579f7d0e7d43cdd", 2704357976),
            Datei("text_encoder/model.safetensors.index.json",
                  "859146bff8db1d617fca8b457a5223edff963bb70076b3645f2189fe0540a147", 67795),
            Datei("transformer/config.json",
                  "56ae3281c4e6c2d1aa3658252d187488071815fd79bef15808bb0205fc1a2241", 370),
            Datei("transformer/diffusion_pytorch_model-00001-of-00002.safetensors",
                  "9e6bc2d641e67bf277895ea8777141044a38f3edb7101bc469b2961dd7c36b4b", 9968332504),
            Datei("transformer/diffusion_pytorch_model-00002-of-00002.safetensors",
                  "3aaf234dcbe128530479735854a346b5e3e66283b7c11db56f836bbd1c13ebaa", 4261951904),
            Datei("transformer/diffusion_pytorch_model.safetensors.index.json",
                  "17987f6623b1c814d0ef55a137d99142b7b3b040eb1bf241b5575dd35af803a2", 30283),
            Datei("vae/config.json",
                  "9785d527b278cb8b210e9f48a8028d92a4190968ce7e24c8fc85d9d1b82f6ba2", 2079),
            Datei("vae/diffusion_pytorch_model.safetensors",
                  "a07a1b7c4ee2966a1b3bdc37de9b4f983d56937e46619f709a80b6e490675417", 1350989512),
        )),
    Gewicht(
        nr=7, schluessel="siglip2-base", name="SigLIP 2 base",
        quelle="google/siglip2-base-patch16-224",
        revision="75de2d55ec2d0b4efc50b3e9ad70dba96a7b2fa2",
        lizenz="Apache-2.0", lizenzdatei="", vorgabe=True, eigene_zustimmung=False,
        hinweis=(
            "SigLIP 2 base von Google, rund 1,5 GB, aus der offiziellen Ablage auf Hugging Face. "
            "Lizenz Apache-2.0: Nutzung frei, auch kommerziell; wer die Gewichte weitergibt, "
            "legt den Lizenztext bei."),
        dateien=(
            Datei("config.json",
                  "fe8b5fe6d5734360678fd71c11c21e1ea3364bd8598d34295d9206335973ffd7", 253),
            Datei("model.safetensors",
                  "612923381c76ec5a9bed335d1c48827e3f2e506ac31b044b63b2031fadee6a0b", 1500800904),
            Datei("preprocessor_config.json",
                  "9b36b57ebaf20f09bf4c22100ccc21877ea6bfe5aead0c00c59f8af8ccefacfc", 394),
            Datei("special_tokens_map.json",
                  "baec30ea10906f16adb8c18af7a34023002c1746542612b8b41c9f09e1351351", 636),
            Datei("tokenizer.json",
                  "cb9140fae3ac5122c972d37adf83e1248471a38147ad76f8215c8872c6fd8322", 34363039),
            Datei("tokenizer.model",
                  "61a7b147390c64585d6c3543dd6fc636906c9af3865a5548f27f31aee1d4c8e2", 4241003),
            Datei("tokenizer_config.json",
                  "14afe629fe4959b9e0d51e1852b8d9f7ad074f90a1a7125a4fcdd17f06e78fc8", 47164),
        )),
    Gewicht(
        nr=8, schluessel="dinov2-base", name="DINOv2 base",
        quelle="facebook/dinov2-base",
        revision="f9e44c814b77203eaa57a6bdbbd535f21ede1415",
        lizenz="Apache-2.0", lizenzdatei="", vorgabe=False, eigene_zustimmung=False,
        hinweis=(
            "DINOv2 base von Meta, rund 0,35 GB, aus der offiziellen Ablage auf Hugging Face. "
            "Lizenz Apache-2.0: Nutzung frei, auch kommerziell; wer die Gewichte weitergibt, "
            "legt den Lizenztext bei."),
        dateien=(
            Datei("config.json",
                  "f7ff4cfa73d2f70647dbf6950541ad25d73082d54c2e7e9bded160c7656b2a70", 548),
            Datei("model.safetensors",
                  "d73036b56966966d07975d696bde331762f37297e2f095de8cea0040c3aa0841", 346345912),
            Datei("preprocessor_config.json",
                  "14e780d86fa1861f8751f868d7f45425b5feb55c38ca26f152ca5097ab30f828", 436),
        )),
    Gewicht(
        nr=9, schluessel="openclip-vit-b32", name="OpenCLIP ViT-B/32",
        quelle="laion/CLIP-ViT-B-32-laion2B-s34B-b79K",
        revision="1a25a446712ba5ee05982a381eed697ef9b435cf",
        lizenz="MIT", lizenzdatei="", vorgabe=False, eigene_zustimmung=False,
        hinweis=(
            "OpenCLIP ViT-B/32 von LAION, rund 0,6 GB, aus der offiziellen Ablage auf Hugging "
            "Face. Lizenz MIT: Nutzung frei, auch kommerziell; wer die Gewichte weitergibt, legt "
            "Urheberhinweis und Lizenztext bei. Die Herausgeber raten vom Einsatz in "
            "ausgelieferten Anwendungen ohne eigene Prüfung ab."),
        dateien=(
            Datei("config.json",
                  "1284cbff35169abb23a1c5525a8b0f543c7bd191d4b9aed63880c1571bc4191c", 4355),
            Datei("merges.txt",
                  "f1cd414c2d113a28b296afc0fd66ae854c0e0c34d5de373a2f5b7f62e0c02344", 524618),
            Datei("model.safetensors",
                  "74813fbcdc750f235c9784c367ca1394d2a5c25eb0aac92761752ac239db7cff", 605157884),
            Datei("preprocessor_config.json",
                  "910e70b3956ac9879ebc90b22fb3bc8a75b6a0677814500101a4c072bd7857bd", 316),
            Datei("special_tokens_map.json",
                  "f8c0d6c39aee3f8431078ef6646567b0aba7f2246e9c54b8b99d55c22b707cbf", 389),
            Datei("tokenizer.json",
                  "b556ac8c99757ffb677208af34bc8c6721572114111a6e0aaf5fa69ff0b8d842", 2224041),
            Datei("tokenizer_config.json",
                  "e19f34ef773563fb695f96cfcae1e4c7b112ab6ad532f6962061df5242d924f0", 904),
            Datei("vocab.json",
                  "5047b556ce86ccaf6aa22b3ffccfc52d391ea4accdab9c2f2407da5b742d4363", 862328),
        )),
    Gewicht(
        nr=10, schluessel="depth-anything-v2-small", name="Depth Anything V2 Small",
        quelle="depth-anything/Depth-Anything-V2-Small-hf",
        revision="5426e4f0f36572d16453bbda7a8389317b1bef99",
        lizenz="Apache-2.0", lizenzdatei="", vorgabe=True, eigene_zustimmung=False,
        hinweis=(
            "Depth Anything V2 Small, rund 0,1 GB, aus der offiziellen Ablage auf Hugging Face. "
            "Lizenz Apache-2.0: Nutzung frei, auch kommerziell; wer die Gewichte weitergibt, "
            "legt den Lizenztext bei."),
        dateien=(
            Datei("config.json",
                  "c56698d3643dde1f83ea2212759e6b31a22b8f827246a36dd007ee8a22b3ff75", 950),
            Datei("model.safetensors",
                  "3152477ce0d8d6978d76b995120de97cb5b928701fd0f817769f59e249a16b70", 99173660),
            Datei("preprocessor_config.json",
                  "d41175c0d889477ca8fc67191e540faef14baf6275157b3fdecf78469e6bbf84", 775),
        )),
)


class Fehler(Exception):
    """Ein Gewicht kam nicht an; der Text ist der Satz für den Nutzer.

    ``weiter``: Die übrigen Gewichte können trotzdem gelingen (falsche Datei). Bei fehlendem Netz oder
    voller Platte hört der ganze Abruf auf, statt neunmal dasselbe zu melden."""

    def __init__(self, satz: str, *, weiter: bool = False):
        super().__init__(satz)
        self.weiter = weiter


class Abgewiesen(Exception):
    """Es wurde noch nichts geladen (Ausgang 2)."""


class AusgabeZu(BrokenPipeError):
    """Niemand liest die Ausgabe mehr. Eigener Name, damit es nie als Netzfehler der Quelle gilt."""


class Abbruch(KeyboardInterrupt):
    """Strg+C, Terminal zu oder Beenden."""


# --------------------------------------------------------------------------- Netz

@dataclass(frozen=True)
class Netz:
    """Woher geladen werden darf. Der Befehl kennt nur ``NETZ``; die Proben reichen 127.0.0.1 herein."""
    basis: str
    schema: str = "https"
    verteiler: tuple[str, ...] = ()            #: Hosts genau, bei Bedarf mit Port
    verteiler_endungen: tuple[str, ...] = ()   #: Endungen mit führendem Punkt

    def erlaubt(self, url: str) -> bool:
        try:
            t = urllib.parse.urlsplit(url)
            host, port = t.hostname or "", t.port
        except ValueError:
            return False
        if t.scheme != self.schema or "@" in t.netloc or not url.isascii() or re.search(r"[\s\\\x00-\x1f\x7f]", url):
            return False
        if port is not None and port != {"https": 443, "http": 80}[self.schema]:
            host = f"{host}:{port}"
        return (host == urllib.parse.urlsplit(self.basis).netloc or host in self.verteiler
                or host.endswith(self.verteiler_endungen))

    def adresse(self, g: Gewicht, pfad: str) -> str:
        return f"{self.basis}/{g.quelle}/resolve/{g.revision}/{urllib.parse.quote(pfad)}"


NETZ = Netz(basis="https://huggingface.co", verteiler_endungen=(".cdn.hf.co",))


class _Umleiter(urllib.request.HTTPRedirectHandler):
    max_redirections = 4

    def __init__(self, netz: Netz):
        self.netz = netz

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        fp.close()                 # sonst läse urllib den Rumpf der Umleitung ganz in den Speicher
        if not self.netz.erlaubt(newurl):
            try:
                host = urllib.parse.urlsplit(newurl).hostname
            except ValueError:
                host = None
            raise Fehler(
                f"Die Quelle leitet neu auf einen anderen Rechner weiter ({host or 'nicht lesbar'}), den diese "
                "Visbox nicht kennt. Zur Sicherheit wurde von dort nichts geladen. Nächster Schritt: nach einer "
                "neueren Visbox schauen; gibt es keine, diesen Satz mit dem Namen des Rechners melden.")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _oeffner(netz: Netz) -> urllib.request.OpenerDirector:
    """Ohne Umgebungs-Proxy und ohne ``file:`` oder ``ftp:``, wie :mod:`aiimaging.bausteine`."""
    o = urllib.request.OpenerDirector()
    zugang = (urllib.request.HTTPSHandler(context=ssl.create_default_context()) if netz.schema == "https"
              else urllib.request.HTTPHandler())
    for h in (urllib.request.ProxyHandler({}), urllib.request.UnknownHandler(), zugang, _Umleiter(netz),
              urllib.request.HTTPDefaultErrorHandler(), urllib.request.HTTPErrorProcessor()):
        o.add_handler(h)
    return o


def _proxy_eingetragen() -> bool:
    return any(k in urllib.request.getproxies() for k in ("https", "all"))


def _satz_zum_fehler(e: Exception) -> Fehler:
    """Aus einer technischen Ausnahme ein Satz mit nächstem Schritt."""
    if isinstance(e, urllib.error.HTTPError):
        if e.code in (401, 403, 404, 410):
            return Fehler(f"Die Quelle gibt die Datei nicht mehr heraus (Antwort {e.code}). Nächster Schritt: nach "
                          "einer neueren Visbox schauen; gibt es keine, diesen Satz melden.", weiter=True)
        return Fehler(f"Die Quelle antwortet gerade nicht wie erwartet (Antwort {e.code}). {NEU_STARTEN}, am "
                      "besten in einer Stunde.")
    grund = e.reason if isinstance(e, urllib.error.URLError) and isinstance(e.reason, Exception) else e
    if isinstance(grund, ssl.SSLCertVerificationError):
        return Fehler("Die sichere Verbindung zur Quelle liess sich nicht prüfen. Nächster Schritt: Datum und "
                      "Uhrzeit des Rechners prüfen; im Büronetz die Person fragen, die das Netz betreut.")
    if isinstance(grund, ssl.SSLError):
        return Fehler(f"Die sichere Verbindung zur Quelle wurde gestört. {NEU_STARTEN}. Kommt dieser Satz wieder: im "
                      "Gästenetz (Hotel, Zug) zuerst im Browser anmelden, im Büronetz die Person fragen, die das "
                      "Netz betreut.")
    # Die Nummern unten gelten nur für den Ordner. Was urllib beim Verbinden meldet, ist immer das Netz, auch
    # wenn eine Firewall mit «nicht erlaubt» abweist oder die Namensauflösung eigene Nummern benutzt.
    nummer = None if isinstance(e, urllib.error.URLError) else getattr(grund, "errno", None)
    if nummer in (errno.ENOSPC, getattr(errno, "EDQUOT", errno.ENOSPC)):
        return Fehler("Die Platte ist voll. Nächster Schritt: Platz schaffen und denselben Befehl noch einmal starten.")
    if nummer == errno.EFBIG:
        return Fehler("Das Laufwerk mit dem Modellordner nimmt keine so grossen Dateien an (meist ein mit FAT32 "
                      "eingerichteter Datenträger). Nächster Schritt: den Modellordner auf ein anderes Laufwerk legen.")
    if nummer in (errno.EACCES, errno.EPERM, errno.EROFS, errno.EIO, errno.ENOENT, errno.ENOTDIR):
        return Fehler(ORDNER_GESPERRT)
    if _proxy_eingetragen():       # Büronetz: «sobald das Internet geht» schickte den Nutzer in die Irre (H4)
        return Fehler("Die Verbindung zur Quelle kam nicht zustande oder brach ab. Auf diesem Rechner ist ein Proxy "
                      "eingetragen; der Abruf benutzt ihn nicht, er braucht einen direkten Weg ins Internet. "
                      "Nächster Schritt: denselben Befehl in einem Netz ohne Proxy starten oder die Person fragen, "
                      "die das Netz betreut.")
    return Fehler(f"Die Verbindung zur Quelle kam nicht zustande oder brach ab. {NEU_STARTEN}, sobald das "
                  "Internet wieder geht.")


# --------------------------------------------------------------------------- eine Datei, ein Gewicht

def pfad_ok(pfad: str) -> bool:
    """Nur einfache Namen, durch ``/`` getrennt: Kein Eintrag führt aus dem Modellordner hinaus."""
    return all(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", t) for t in pfad.split("/"))


class _VonVorne(Exception):
    """Das angefangene Stück passt nicht zur Quelle; der Text sagt warum."""


def _teil(ziel: Path) -> Path:
    return ziel.with_name(ziel.name + ".teil")


def _standdatei(ziel: Path) -> Path:
    return ziel.with_name(ziel.name + ".stand")


def _stand_lesen(ziel: Path, d: Datei) -> int:
    """Bis wohin ``<ziel>.teil`` gilt. 0, wenn der Stand fehlt, unlesbar ist oder zu einer anderen Datei gehört."""
    try:
        if not _teil(ziel).is_file():
            return 0
        with open(_standdatei(ziel), encoding="ascii") as f:
            m = re.fullmatch(r"([0-9a-f]{64}) ([0-9]{1,15})\n", f.read(100))
        if m and m[1] == d.sha256 and int(m[2]) <= min(d.groesse, _teil(ziel).stat().st_size):
            return int(m[2])
    except (OSError, ValueError):
        pass
    return 0


def _stand_schreiben(ziel: Path, d: Datei, o, stand: int) -> None:
    """Erst die Daten sicher auf die Platte, dann der Stand: Er verspricht nie mehr, als dort liegt."""
    o.flush()
    os.fsync(o.fileno())
    neu = _standdatei(ziel).with_name(ziel.name + ".stand-neu")
    with open(neu, "w", encoding="ascii") as f:
        f.write(f"{d.sha256} {stand}\n")
        f.flush()
        os.fsync(f.fileno())
    os.replace(neu, _standdatei(ziel))


def _einlesen(ort: Path, menge: int, geladen):
    """Die Prüfsumme über die ersten ``menge`` Bytes von ``ort``; ``geladen(n)`` zählt mit."""
    summe, offen = hashlib.sha256(), menge
    with contextlib.suppress(OSError), open(ort, "rb") as f:     # unlesbare Stelle: gleich wie zu kurz
        while offen and (block := f.read(min(BLOCK, offen))):
            summe.update(block)
            offen -= len(block)
            geladen(len(block))
    if offen:
        raise _VonVorne("Ein Teil davon liess sich nicht mehr lesen.")
    return summe


def _lade_datei(url: str, d: Datei, ziel: Path, op, geladen, sag) -> None:
    """Eine Datei holen oder fortsetzen, prüfen, dann umbenennen.

    Passt das angefangene Stück nicht, beginnt die Datei genau einmal von vorne; ein zweiter Fehler
    liegt dann an der Quelle und nicht am Rest von gestern."""
    ziel.parent.mkdir(parents=True, exist_ok=True)
    stand = 0
    for versuch in (1, 2):
        gezaehlt = [0]

        def zaehle(n):
            gezaehlt[0] += n
            geladen(n)
        try:
            if versuch == 1 and _fertig(ziel, d):          # geprüft in einem früheren Lauf, jetzt noch einmal
                if _einlesen(ziel, d.groesse, zaehle).hexdigest() == d.sha256:
                    return
                raise _VonVorne("Die Datei hat sich seither verändert.")
            stand = _stand_lesen(ziel, d) if versuch == 1 else 0
            _lade_ab(url, d, ziel, stand, op, zaehle)
            return
        except _VonVorne as e:
            sag(f"  {ziel.name}: Das Angefangene lässt sich nicht fortsetzen. {e} Diese Datei beginnt von vorne.")
            geladen(-gezaehlt[0])
            for p in (ziel, _teil(ziel), _standdatei(ziel)):
                p.unlink(missing_ok=True)
    raise AssertionError("ohne angefangenes Stück gibt es kein «von vorne»")


def _lade_ab(url: str, d: Datei, ziel: Path, stand: int, op, geladen) -> None:
    """``<ziel>.teil`` ab ``stand`` füllen. Bricht es ab, sagt ``….stand``, bis wohin es gilt."""
    teil, fortgesetzt, ab = _teil(ziel), stand > 0, stand
    summe = _einlesen(teil, stand, geladen) if fortgesetzt else hashlib.sha256()
    kopf = {"User-Agent": "visbox-gewichte/1"}
    if fortgesetzt:
        kopf["Range"] = f"bytes={stand}-"
    if not fortgesetzt:
        _standdatei(ziel).unlink(missing_ok=True)
    with open(teil, "r+b" if fortgesetzt else "wb") as o:
        o.truncate(stand)          # was nach dem gesicherten Stand kam, gilt nicht
        o.seek(stand)
        gesichert = stand
        try:
            if stand < d.groesse:  # sonst fehlte nur noch die Prüfung
                with _oeffne(op, urllib.request.Request(url, headers=kopf), fortgesetzt) as q:
                    if fortgesetzt:
                        _pruefe_bereich(q, ab, d)
                    elif q.status != 200:    # etwa 206: ein Stück statt der ganzen Datei
                        raise Fehler(f"Die Quelle antwortet gerade nicht wie erwartet (Antwort {q.status}). "
                                     f"{NEU_STARTEN}.")
                    # Nie mehr als ein Byte über die erwartete Grösse: Eine falsche Antwort füllt nicht die Platte.
                    while block := q.read(min(BLOCK, d.groesse - stand + 1)):
                        if stand + len(block) > d.groesse:
                            _standdatei(ziel).unlink(missing_ok=True)
                            raise Fehler("Die Datei der Quelle ist grösser als erwartet, das Laden wurde angehalten. "
                                         "Nächster Schritt: nichts davon verwenden und diesen Satz melden.",
                                         weiter=True)
                        o.write(block)
                        summe.update(block)
                        stand += len(block)
                        geladen(len(block))
                        if stand - gesichert >= STUECK:
                            _stand_schreiben(ziel, d, o, stand)
                            gesichert = stand
                if stand < d.groesse:
                    raise ConnectionError("zu kurz")
            # Vor dem Umbenennen wirklich auf die Platte: Sonst stünde nach einem Stromausfall unter dem
            # fertigen Namen eine Datei mit Lücken.
            o.flush()
            os.fsync(o.fileno())
        except (_VonVorne, Fehler):
            raise
        except BaseException:      # Netz weg, Platte voll, Strg+C: festhalten, was da ist
            with contextlib.suppress(OSError):
                if stand > gesichert:
                    _stand_schreiben(ziel, d, o, stand)
            raise
    if summe.hexdigest() != d.sha256:
        if fortgesetzt:
            raise _VonVorne("Die Prüfsumme passt nicht zusammen.")
        for p in (teil, _standdatei(ziel)):
            p.unlink(missing_ok=True)
        raise Fehler("Die Prüfsumme stimmt nicht: Was angekommen ist, ist nicht die geprüfte Datei. Sie wurde "
                     f"nicht übernommen. {NEU_STARTEN}. Stimmt die Prüfsumme auch dann nicht, hat die Quelle "
                     "die Datei geändert; dann diesen Satz melden.", weiter=True)
    os.replace(teil, ziel)
    _standdatei(ziel).unlink(missing_ok=True)


def _oeffne(op, anfrage, fortgesetzt: bool):
    try:
        return op.open(anfrage, timeout=FRIST_S)
    except urllib.error.HTTPError as e:
        if fortgesetzt and e.code == 416:      # hinter dem Ende: Die Datei der Quelle ist kürzer als das Stück
            e.close()
            raise _VonVorne("Die Quelle hat an dieser Stelle nichts mehr.") from None
        raise


def _pruefe_bereich(q, ab: int, d: Datei) -> None:
    """Nur anhängen, was genau dort weitergeht. Alles andere ergäbe eine falsch zusammengesetzte Datei."""
    if q.status == 200:
        raise _VonVorne("Die Quelle gibt gerade nur ganze Dateien heraus.")
    if q.status != 206:
        raise Fehler(f"Die Quelle antwortet gerade nicht wie erwartet (Antwort {q.status}). {NEU_STARTEN}.")
    m = re.fullmatch(r"bytes ([0-9]{1,15})-[0-9]{1,15}/([0-9]{1,15}|\*)", (q.headers.get("Content-Range") or "").strip())
    if not m or int(m[1]) != ab or m[2] not in ("*", str(d.groesse)):
        raise _VonVorne("Die Quelle schickt ein anderes Stück als verlangt.")


def _fertig(ziel: Path, d: Datei) -> bool:
    try:
        return ziel.is_file() and ziel.stat().st_size == d.groesse
    except OSError:
        return False


def angefangen(g: Gewicht, wurzel: Path) -> int:
    """So viele Bytes dieses Gewichts liegen brauchbar in der Werkstatt; 0, wenn der nächste Lauf neu beginnt."""
    halb = wurzel / WERKSTATT / g.schluessel
    try:
        if halb.parent.is_symlink() or not halb.is_dir() or any(
                p.is_symlink() for p in (halb, *halb.rglob("*"))):
            return 0               # ein Verweis führte hinaus; so etwas legt der Abruf nie an
    except OSError:
        return 0
    da = sum(d.groesse if _fertig(halb / d.pfad, d) else _stand_lesen(halb / d.pfad, d) for d in g.dateien)
    return da if da >= min(STUECK, g.groesse) else 0


def _zahl(n: float) -> str:
    return f"{n:,.0f}".replace(",", " ")


def _mb(n: int, g: Gewicht) -> str:
    return f"{_zahl(n // 1_000_000)} von {_zahl(g.groesse // 1_000_000)} MB"


def _gb(n: int) -> str:
    return f"{n / 1e9:.1f}".replace(".", ",") + " GB"


class _Fortschritt:
    """Eine Zeile je neuem Prozent, spätestens alle zehn Sekunden. 100 % heisst: geprüft und abgelegt."""

    def __init__(self, g: Gewicht, sag):
        self.g, self.sag, self.stand, self.prozent, self.zeit = g, sag, 0, -1, 0.0
        self(0)

    def __call__(self, n: int) -> None:
        self.stand += n
        if n < 0:                  # eine Datei beginnt von vorne; der Satz dazu steht schon da
            self.prozent = min(self.prozent, self.stand * 100 // self.g.groesse)
        prozent, jetzt = min(99, self.stand * 100 // self.g.groesse), time.monotonic()
        if prozent > self.prozent or jetzt - self.zeit >= 10:
            self.prozent, self.zeit = prozent, jetzt
            self._zeile(prozent)

    def fertig(self) -> None:
        self._zeile(100, ", geprüft und abgelegt")

    def _zeile(self, prozent: int, zusatz: str = "") -> None:
        self.sag(f"  {self.g.name}: {prozent} % ({_mb(self.stand, self.g)}){zusatz}")


def _hole(g: Gewicht, wurzel: Path, werkstatt: Path, netz: Netz, op, sag) -> None:
    """Ein Gewicht ganz oder gar nicht: Sein Ordner erscheint erst, wenn jede Datei geprüft ist."""
    for pfad in (g.schluessel, *(d.pfad for d in g.dateien)):
        if not pfad_ok(pfad):      # ein Fehler in der Tabelle, kein Fall für den Nutzer
            raise ValueError(f"unzulässiger Pfad in der Tabelle: {pfad!r}")
    halb, ziel = werkstatt / g.schluessel, wurzel / g.schluessel
    try:
        if _fremder_ort(halb):     # vor dem Laden: Umziehen dürfte das Gewicht so nicht
            raise Fehler(EINGEHAENGT, weiter=True)
        if da := angefangen(g, wurzel):
            sag(f"{g.name}: {_mb(da, g)} liegen schon da. Die Visbox prüft sie und lädt nur den Rest.")
        fortschritt = _Fortschritt(g, sag)
        for d in g.dateien:
            _lade_datei(netz.adresse(g, d.pfad), d, halb / d.pfad, op, fortschritt, sag)
        if zustand(g, wurzel) != "fehlt":
            raise Fehler("Während des Ladens ist im Modellordner ein gleichnamiger Ordner entstanden. Er blieb "
                         f"unverändert. {NEU_STARTEN}.", weiter=True)
        if ziel.is_dir():
            ziel.rmdir()           # leer, sonst wäre er oben nicht «fehlt»
        # Der ganze Ordner zieht um: nur Geprüftes darf mit, und nichts Eingehängtes.
        if not _nur_dateien(halb, {d.pfad for d in g.dateien}):
            raise Fehler(EINGEHAENGT, weiter=True)
        if not all(_fertig(halb / d.pfad, d) for d in g.dateien):
            raise Fehler("Während des Ladens wurde das Angefangene von aussen verändert: Eine geprüfte Datei fehlt. "
                         f"Das Gewicht kam nicht in den Modellordner. {NEU_STARTEN}.", weiter=True)
        os.rename(halb, ziel)
        _ordner_sichern(wurzel)
        fortschritt.fertig()
    except (Fehler, AusgabeZu):
        raise
    except ValueError as e:        # urllib kann die Adresse einer Umleitung nicht lesen
        raise Fehler(f"Die Quelle antwortet gerade nicht wie erwartet. {NEU_STARTEN}, am besten in einer "
                     "Stunde.") from e
    except (OSError, http.client.HTTPException) as e:
        raise _satz_zum_fehler(e) from e
    finally:
        if not angefangen(g, wurzel):
            _entferne(halb)


def _nur_dateien(ordner: Path, erlaubt: set[str], oben: Path | None = None) -> bool:
    """Alles aus ``ordner`` entfernen, was nicht unter ``erlaubt`` steht, samt den leeren Unterordnern (A1363).

    **Der einzige Weg, auf dem der Abruf ganze Ordner räumt** (A1391). Eingehängtes und Verknüpftes betritt er
    nicht: Es bleibt liegen, mit den Ordnern darüber, und die Antwort ist ``False``. Ein Verweis darin wird
    entfernt, sein Ziel nicht. Was sich nicht entfernen lässt, hält das Übrige nicht auf und ist am Ende ein
    ``OSError``."""
    if ordner.is_symlink() or _eingehaengt(ordner):
        return False
    oben, sauber, fehler = oben or ordner, True, None
    for p in list(ordner.iterdir()):
        try:
            if p.is_symlink():
                os.unlink(p)
            elif p.is_dir():
                if not _nur_dateien(p, erlaubt, oben):
                    sauber = False
                elif not any(p.iterdir()):
                    os.rmdir(p)
            elif _eingehaengt(p):
                sauber = False
            elif not _bekannt(p, oben, erlaubt):
                os.unlink(p)
        except OSError as e:
            fehler = fehler or e
    if fehler:
        raise fehler
    return sauber


def _bekannt(p: Path, ordner: Path, erlaubt: set[str]) -> bool:
    """Ob ``p`` eine der erlaubten Dateien ist, auch wenn das Laufwerk sie anders geschrieben zeigt.

    Wo Gross und Klein nicht zählen, meint «Transformer/a» dieselbe Datei wie «transformer/a». Wo sie
    zählen, sind es zwei, und die unbekannte muss weg."""
    pfad = p.relative_to(ordner).as_posix()
    if pfad in erlaubt:
        return True
    for e in erlaubt:
        if e.casefold() == pfad.casefold():
            with contextlib.suppress(OSError):
                # Eine zweite harte Verknüpfung wäre auch «dieselbe Datei», aber ein eigener Name.
                return os.path.samefile(ordner / e, p) and os.stat(p).st_nlink < 2
    return False


def _eingehaengt(p: Path) -> bool:
    """Ob an ``p`` ein anderer Ort beginnt, ohne dass Python es einen Verweis nennt."""
    st = os.lstat(p)
    kennung = getattr(st, "st_reparse_tag", 0)
    if kennung & 0x20000000 and not stat.S_ISLNK(st.st_mode):
        return True                # Windows: Junction oder eingehängtes Laufwerk; Cloud-Ordner haben das Bit nicht
    if hasattr(os, "O_PATH"):      # Linux: ismount übersieht, was vom selben Laufwerk eingehängt ist
        with contextlib.suppress(OSError):
            # Der Ordner darüber darf ein Verweis sein, etwa ein Modellordner auf der grossen Platte.
            return _einhaengung(p) != _einhaengung(p.parent.resolve())
    return os.path.ismount(p)


def _einhaengung(p: Path) -> str:
    fd = os.open(p, os.O_PATH | os.O_NOFOLLOW)
    try:
        with open(f"/proc/self/fdinfo/{fd}", encoding="ascii") as f:
            for zeile in f:
                if zeile.startswith("mnt_id:"):
                    return zeile
    finally:
        os.close(fd)
    raise OSError("ohne mnt_id")


def _fremder_ort(ordner: Path) -> bool:
    """Ob ``ordner`` selbst oder etwas darin eingehängt ist. Betreten wird es dabei nicht."""
    offen = [ordner]
    while offen:
        p = offen.pop()
        try:
            if _eingehaengt(p):
                return True
            if p.is_dir() and not p.is_symlink():
                offen += p.iterdir()
        except OSError:            # eben verschwunden, oder unlesbar und damit auch nicht löschbar
            continue
    return False


def _entferne(ordner: Path) -> None:
    """Einen Ordner der Werkstatt löschen, soweit :func:`_nur_dateien` darf."""
    with contextlib.suppress(OSError):
        if _nur_dateien(ordner, set()):
            ordner.rmdir()


def _ordner_sichern(ordner: Path) -> None:
    with contextlib.suppress(OSError):         # Windows öffnet keine Ordner
        fd = os.open(ordner, os.O_RDONLY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)


# --------------------------------------------------------------------------- Modellordner

def zustand(g: Gewicht, wurzel: Path) -> str:
    """``da``, ``fehlt`` oder ``anders`` (etwas liegt dort, aber nicht dieses Gewicht vollständig).

    Verglichen werden Namen und Grössen. Die Prüfsumme eines vorhandenen Gewichts wird nicht neu
    gerechnet; das läse die 33 GB noch einmal."""
    ordner = wurzel / g.schluessel
    try:
        if not os.path.lexists(ordner):
            return "fehlt"
        if ordner.is_dir() and not ordner.is_symlink() and not any(ordner.iterdir()):
            return "fehlt"
        return "da" if all((ordner / d.pfad).stat().st_size == d.groesse for d in g.dateien) else "anders"
    except OSError:
        return "anders"


def _frei(ordner: Path) -> int:
    """Freier Platz dort, wo der Modellordner liegt oder entstehen wird."""
    ort = next(p for p in (ordner.absolute(), *ordner.absolute().parents) if os.path.isdir(p))
    return shutil.disk_usage(ort).free


@contextlib.contextmanager
def _werkstatt(wurzel: Path, gewichte: tuple[Gewicht, ...]):
    """Der eine Ort für Halbes, gesperrt gegen einen zweiten Abruf. Vorher und nachher liegt dort nur, was
    ein nächster Lauf fortsetzen kann."""
    ort, sperre = wurzel / WERKSTATT, None
    try:
        while True:
            wurzel.mkdir(parents=True, exist_ok=True)
            if ort.is_symlink() or (ort.exists() and _eingehaengt(ort)):
                raise Abgewiesen(f"Im Modellordner führt «{WERKSTATT}» an einen anderen Ort. Dorthin schreibt die "
                                 "Visbox nicht. Nächster Schritt: diesen Verweis entfernen oder den Ordner aushängen, "
                                 "dann neu starten.")
            try:
                ort.mkdir(mode=0o700)      # kein anderes Konto tauscht hier eine geprüfte Datei aus
            except FileExistsError:
                # Nur eine vorgefundene Werkstatt wird befragt: Manche Laufwerke geben jedem Ordner einen
                # festen Besitzer, auch dem eben selbst angelegten.
                if hasattr(os, "geteuid") and ort.stat().st_uid != os.geteuid():
                    raise Abgewiesen(
                        f"Im Modellordner liegt «{WERKSTATT}» von einem anderen Konto dieses Rechners: Es lädt gerade, "
                        "oder sein Abruf ist unterbrochen. Nächster Schritt: Das andere Konto muss den Abruf mit «visbox "
                        "--gewichte» fortsetzen oder den Ordner löschen. Wer nicht warten will, wählt einen anderen "
                        "Modellordner (AIIMAGING_MODELLE).") from None
                with contextlib.suppress(OSError):
                    ort.chmod(0o700)
            if fcntl is None:
                break
            sperre = os.open(ort, os.O_RDONLY)
            try:
                fcntl.flock(sperre, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                raise Abgewiesen("Ein anderer Abruf läuft schon. Nächster Schritt: warten, bis er fertig "
                                 "ist.") from None
            if os.path.exists(ort) and os.path.samestat(os.fstat(sperre), os.stat(ort)):
                break              # sonst hat der andere Abruf den Ordner eben weggeräumt: noch einmal
            os.close(sperre)
            sperre = None
        _aufraeumen(ort, wurzel, gewichte)     # Reste eines Laufs, den Stromausfall oder Absturz beendet hat
        try:
            yield ort
        finally:
            _aufraeumen(ort, wurzel, gewichte)
            with contextlib.suppress(OSError):
                ort.rmdir()
    except PermissionError:
        raise Abgewiesen("Im Modellordner darf die Visbox nichts anlegen. Nächster Schritt: die Rechte am Ordner "
                         "ändern oder einen anderen Modellordner wählen (AIIMAGING_MODELLE).") from None
    finally:
        if sperre is not None:
            os.close(sperre)


def _aufraeumen(ort: Path, wurzel: Path, gewichte: tuple[Gewicht, ...]) -> None:
    """Weg kommt, was niemand fortsetzt: Unbekanntes, zu Kleines und was im Modellordner schon da ist.

    Auch in einem angefangenen Gewicht bleibt nur, was seine Tabelle kennt; eine alte Aufteilung belegte sonst Platz."""
    behalten = {g.schluessel for g in gewichte if zustand(g, wurzel) != "da" and angefangen(g, wurzel)}
    erlaubt = {f"{g.schluessel}/{d.pfad}{endung}" for g in gewichte if g.schluessel in behalten
               for d in g.dateien for endung in ("", ".teil", ".stand")}
    with contextlib.suppress(OSError):         # vor dem Umziehen wird noch einmal streng geräumt
        _nur_dateien(ort, erlaubt)


# --------------------------------------------------------------------------- zeigen und fragen

def standard_abruf(gewichte: tuple[Gewicht, ...] | None = None) -> tuple[Gewicht, ...]:
    """Was ohne ``--nur`` angeboten wird. Hier und nur hier wirkt der Schalter für die 1.0."""
    gewichte = GEWICHTE if gewichte is None else gewichte
    if QWEN_NUR_AUF_WAHL:
        return tuple(g for g in gewichte if not g.eigene_zustimmung)
    return gewichte


def _hinweisblock(g: Gewicht, netz: Netz) -> str:
    if g.lizenzdatei:
        lizenz = f"Lizenz: {g.lizenz}\n     Lizenztext: {netz.adresse(g, g.lizenzdatei)}"
    else:
        lizenz = (f"Lizenz: {g.lizenz}. In der Ablage liegt kein eigener Lizenztext; die Lizenz nennt die "
                  f"Modellkarte:\n     {netz.adresse(g, 'README.md')}")
        if g.lizenz == "Apache-2.0":
            lizenz += f"\n     Wortlaut der Lizenz: {APACHE_WORTLAUT}"
    return (f"{g.nr:>3}  {g.name}\n     {g.hinweis}\n     {lizenz}\n"
            f"     Quelle: {netz.basis}/{g.quelle}, Revision {g.revision}\n")


def _frage(text: str) -> str:
    """Wie ``input``, nur geht am Terminal kein Signal verloren.

    Trifft eines genau zwischen der gezeigten Frage und dem Warten auf die Taste ein, bliebe ``input``
    stehen, bis jemand tippt (gemessen mit SIGTERM). Hier wird jede halbe Sekunde nachgesehen."""
    if os.name != "posix" or not sys.stdin or not sys.stdin.isatty():
        return input(text)
    print(text, end="", flush=True)
    while not select.select([sys.stdin], [], [], 0.5)[0]:
        pass
    if not (zeile := sys.stdin.readline()):
        raise EOFError
    return zeile


def _antwort(frage, text: str) -> str:
    try:
        return frage(text).strip().casefold()
    except EOFError:               # niemand da, der antworten kann: kein Ja
        return ""


def _frage_auswahl(gewichte: list[Gewicht], frage, sag) -> list[Gewicht]:
    """«ja» für alle gezeigten, Nummern für einzelne, alles andere holt nichts."""
    nummern = {str(g.nr): g for g in gewichte}
    anfang = [n for n, g in nummern.items() if g.vorgabe]
    if anfang and len(anfang) < len(nummern):
        sag(f"Für den Anfang genügen die Nummern {', '.join(anfang)} "
            f"({_gb(sum(nummern[n].groesse for n in anfang))}).")
    for _ in range(3):
        a = _antwort(frage, f"Diese {len(gewichte)} Gewichte holen ({_gb(sum(g.groesse for g in gewichte))})? «ja» für "
                            "alle, Nummern für einzelne (zum Beispiel «1, 2»), «nein» für keines: "
                     if len(gewichte) > 1 else f"{gewichte[0].name} holen? «ja» oder «nein»: ")
        if a in ("ja", "j"):
            return gewichte
        if a in ("", "nein", "n"):
            return []
        teile = [t for t in re.split(r"[\s,;]+|\bund\b", a) if t]
        if teile and all(t in nummern for t in teile):
            return [g for n, g in nummern.items() if n in teile]
        sag("Das habe ich nicht verstanden. Möglich sind «ja», «nein» oder die Nummern "
            f"{', '.join(nummern)}. Für ein Gewicht mit eigener Lizenz kommt eine eigene Frage.")
    return []


def _sag_angefangen(halb: dict[Gewicht, int], mit_nummern: bool, sag) -> None:
    for g, da in halb.items():
        sag(f"{g.name} ist angefangen: {_mb(da, g)} liegen schon da. Ein Ja lädt nur den Rest.")
    if halb and mit_nummern:
        sag(f"Zum Fortsetzen genügt: {', '.join(str(g.nr) for g in halb)}.")


def _drucke(text: str) -> None:
    try:
        print(text, flush=True)
    except BrokenPipeError:
        raise AusgabeZu from None


def _sag_liegt_noch(gewichte: list[Gewicht], wurzel: Path, sag) -> None:
    for g in gewichte:
        if zustand(g, wurzel) == "fehlt" and (da := angefangen(g, wurzel)):
            sag(f"{g.name}: {_mb(da, g)} bleiben in «{WERKSTATT}» im Modellordner liegen, der nächste Abruf setzt "
                "dort fort. Benutzt wird davon nichts, bis alles da und geprüft ist.")


def abruf(wahl: list[str] | None = None, *, modellordner, frage=_frage, sag=None, netz: Netz = NETZ,
          gewichte: tuple[Gewicht, ...] | None = None, frei=_frei, nur_zeigen: bool = False) -> int:
    """Der ganze Weg. ``wahl``: Namen aus ``--nur``; ``None`` heisst Standard-Abruf. Gibt den Ausgang zurück."""
    sag = sag or _drucke
    gewichte = GEWICHTE if gewichte is None else gewichte
    wurzel = Path(modellordner).expanduser()
    if wahl is None:
        kandidaten = standard_abruf(gewichte)
    else:
        namen = {g.schluessel: g for g in gewichte}
        if fremd := [n for n in wahl if n not in namen]:
            sag(f"Diesen Namen kennt die Visbox nicht: {', '.join(fremd)}. Nächster Schritt: einen dieser Namen "
                f"nehmen: {', '.join(namen)}.")
            return 2
        kandidaten = tuple(g for n, g in namen.items() if n in wahl)

    sag("Gewichte sind die grossen Dateien, mit denen die Visbox Bilder rechnet. Sie liegen nicht im Paket; du "
        f"holst sie selbst bei den Herausgebern.\nModellordner: {wurzel}\nFrei auf der Platte: {_gb(frei(wurzel))}\n")
    lage = {g: zustand(g, wurzel) for g in kandidaten}
    anders = [g for g in kandidaten if lage[g] == "anders"]
    for g in kandidaten:
        if lage[g] == "da":
            sag(f"{g.name} liegt schon im Modellordner (Namen und Grössen stimmen, die Prüfsumme wurde jetzt nicht "
                "neu gerechnet).")
    for g in anders:
        sag(f"{g.name}: Im Modellordner liegt unter «{g.schluessel}» schon etwas anderes oder Unvollständiges. Die "
            "Visbox überschreibt es nicht. Nächster Schritt: diesen Ordner umbenennen und denselben Befehl noch "
            "einmal starten.")
    fehlend = [g for g in kandidaten if nur_zeigen or lage[g] == "fehlt"]
    halb = {g: da for g in fehlend if lage[g] == "fehlt" and (da := angefangen(g, wurzel))}

    gewaehlt: list[Gewicht] = []
    if uebrige := [g for g in fehlend if not g.eigene_zustimmung]:
        for g in uebrige:
            sag(_hinweisblock(g, netz))
        if not nur_zeigen:
            _sag_angefangen({g: halb[g] for g in uebrige if g in halb}, len(uebrige) > 1, sag)
            gewaehlt += _frage_auswahl(uebrige, frage, sag)
    for g in fehlend:              # einzeln, nie mit den übrigen zusammen
        if g.eigene_zustimmung:
            sag(f"\n{g.name} hat eine eigene Lizenz mit Einschränkungen und braucht darum ein eigenes Ja.")
            sag(_hinweisblock(g, netz))
            if QWEN_NICHT_RECHENBAR and g.schluessel == "qwen-image-2.1":
                sag(QWEN_NICHT_RECHENBAR)
            if nur_zeigen:
                continue
            _sag_angefangen({g: halb[g]} if g in halb else {}, False, sag)
            if _antwort(frage, f"Ich habe die Lizenz gelesen und will {g.name} holen. «ja» oder «nein»: ") in ("ja", "j"):
                gewaehlt.append(g)
            else:
                sag(f"{g.name} wurde nicht gewählt; dafür zählt nur «ja».")
    if wahl is None:
        for g in gewichte:
            if g not in kandidaten:
                sag(f"Nicht dabei ist {g.name}, wegen seiner eigenen Lizenz. Wer es ausdrücklich will, startet "
                    f"denselben Befehl mit --nur {g.schluessel}.")
    if nur_zeigen:
        return 0
    if not gewaehlt:
        if fehlend:
            sag("Es wurde nichts geholt. Derselbe Befehl fragt später noch einmal.")
        return 3 if anders else 0

    gescheitert: list[Gewicht] = []
    try:
        with _werkstatt(wurzel, gewichte) as werkstatt:
            # Angefangenes belegt seinen Platz schon; nötig ist nur noch der Rest.
            noetig, platz = sum(g.groesse - angefangen(g, wurzel) for g in gewaehlt) + RESERVE, frei(wurzel)
            if platz < noetig:
                raise Abgewiesen(f"Der Platz reicht nicht: {_gb(platz)} frei, nötig sind {_gb(noetig)}. Es wurde "
                                 "nichts geladen. Nächster Schritt: Platz schaffen oder weniger Gewichte wählen.")
            namen = {g.schluessel for g in gewaehlt}         # bei diesen sagt es _hole
            if any(p.name not in namen and _fremder_ort(p) for p in werkstatt.iterdir()):
                sag(EINGEHAENGT)
            op = _oeffner(netz)
            for n, g in enumerate(gewaehlt):
                try:
                    _hole(g, wurzel, werkstatt, netz, op, sag)
                except Fehler as e:
                    sag(f"{g.name} wurde nicht geholt. {e}")
                    gescheitert.append(g)
                    if not e.weiter:
                        gescheitert += gewaehlt[n + 1:]
                        break
    except Abgewiesen as e:
        sag(str(e))
        return 2
    except AusgabeZu:
        raise
    except OSError:                # ausserhalb von _hole gibt es kein Netz, nur den Ordner
        sag(ORDNER_GESPERRT)
        return 2
    except KeyboardInterrupt:
        with contextlib.suppress(OSError, ValueError):     # das Terminal ist vielleicht schon zu
            sag("")                # neben dem «^C» des Terminals beginnt eine neue Zeile
            _sag_liegt_noch(gewaehlt, wurzel, sag)
        raise
    if gescheitert:
        _sag_liegt_noch(gescheitert, wurzel, sag)
        sag(f"Noch nicht da: {', '.join(g.name for g in gescheitert)}. Was fertig ist, bleibt.")
    else:
        sag("Fertig. Alle gewählten Gewichte liegen geprüft im Modellordner.")
    return 3 if gescheitert or anders else 0


# --------------------------------------------------------------------------- Befehl

def mit_signalen(tun, gemeldet=lambda nr: None) -> int:
    """Strg+C, Beenden und ein geschlossenes Terminal enden gleich: aufräumen, ein Satz, Ausgang 130.

    ``gemeldet(nr)`` erfährt, welches Signal es war; ``visbox`` startet nach Strg+C noch, nach den anderen nicht."""
    zeichen = [getattr(signal, n) for n in ("SIGINT", "SIGTERM", "SIGHUP") if hasattr(signal, n)]

    def halt(nr, _rahmen):
        gemeldet(nr)
        for s in zeichen:          # ein zweites Strg+C stört das Aufräumen nicht
            signal.signal(s, signal.SIG_IGN)
        raise Abbruch
    for s in zeichen:
        signal.signal(s, halt)
    try:
        return tun()
    except KeyboardInterrupt:
        with contextlib.suppress(OSError, ValueError):
            _drucke("\nDer Abruf ist abgebrochen. Fertige Gewichte bleiben.")
        return 130
    except AusgabeZu:
        # Sonst meldete Python beim Beenden noch einmal, dass es nicht schreiben kann.
        os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())
        return 130


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="python3 -m aiimaging.gewichte_abruf",
                                description="Die Gewichte der Visbox holen: erst die Lizenz, dann die Frage, dann "
                                            "der Abruf mit Prüfsumme.")
    p.add_argument("--zeigen", action="store_true", help="nur zeigen, was es gibt; nichts holen, kein Netz")
    p.add_argument("--nur", nargs="+", metavar="NAME", help="nur diese Gewichte: "
                                                            + ", ".join(g.schluessel for g in GEWICHTE))
    a = p.parse_args(argv)
    from aiimaging import render   # nur für die eine Rechnung, wo der Modellordner liegt
    return mit_signalen(lambda: abruf(a.nur, modellordner=render.modellwurzel()[0], nur_zeigen=a.zeigen))


if __name__ == "__main__":
    sys.exit(main())
