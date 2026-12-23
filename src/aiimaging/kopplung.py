"""Das erste Verbinden: eine kurze Zahl für einen Augenblick, ein langes Kennwort für immer.

Das Problem, das diese Datei löst
---------------------------------
Die HomeStation schützt ihre Oberfläche im Heimnetz mit einem Kennwort aus 32 zufälligen
Zeichen (Owner-Entscheid E25). Das ist für ein Kennwort richtig
und für das **erste Verbinden** unbrauchbar: Niemand tippt 32 Zeichen auf einem Tablet ab,
und wer es doch täte, tippte sie falsch.

    *Was nur über das Eintippen erreichbar ist, wird nicht benutzt.*

Der Ausweg ist alt und bewährt: **ein kurzes, schwaches Geheimnis für einen Augenblick
tauscht man gegen ein langes, starkes für immer.** Die HomeStation zeigt eine sechsstellige
Zahl. Das iPad tippt sie **einmal** ein und bekommt dafür das richtige Kennwort, das es
danach selbst aufbewahrt. Die Zahl ist danach tot.

Warum das sicher genug ist — und woran es hängt
-----------------------------------------------
Sechs Stellen sind eine Million Möglichkeiten. Das ist **nicht** viel; es trägt nur unter
drei Auflagen, und alle drei stehen im Code und nicht in einer Absichtserklärung:

1. **Sie lebt kurz.** Zehn Minuten, gerechnet auf einer Uhr, die nicht zurückspringen
   kann (siehe unten).
2. **Sie stirbt nach fünf Fehlversuchen.** Wer raten will, bekommt fünf Versuche, nicht
   eine Million. Danach muss jemand an der HomeStation eine neue zeigen lassen — also ein
   Mensch im selben Raum.
3. **Sie wird einmal verbraucht.** Nach dem ersten erfolgreichen Verbinden ist sie tot.
   Sonst verbände sich, wer über die Schulter gesehen hat, als Zweiter mit.

Die Uhr, und warum nicht die Wanduhr
------------------------------------
Die Frist läuft auf einer **stetigen Uhr** (``time.monotonic``), nicht auf der Wanduhr.
Eine Wanduhr lässt sich stellen — von Hand, von der Zeitumstellung, von einem Zeitserver.
Wer sie zurückstellt, verlängert eine Frist, die auf ihr gerechnet wird.

    *Eine Sperre, die eine falsch gehende Uhr aufbricht, ist keine Sperre. Sie ist eine
    Verzögerung.*

Dieselbe Überlegung wie bei der Laufsperre in :mod:`aiimaging.arbeitsgang` (21.09.2026),
nur strenger: Dort werden zwei Quellen verglichen und die jüngere gewinnt; hier gibt es
gar keine zweite Quelle, an der sich drehen liesse.

Zwei Sätze, nicht einer
-----------------------
Ein abgelehnter Versuch liefert **zwei** Begründungen:

* ``grund`` — genau, für den Menschen **an der HomeStation**: abgelaufen, falsch,
  aufgebraucht, schon verbraucht. Er steht dort vor dem Gerät und muss wissen, was zu tun
  ist.
* ``satz_fuer_das_geraet`` — absichtlich **unbestimmt**, für das iPad: «Das hat nicht
  geklappt.» Wer eine Zahl rät, soll nicht erfahren, ob er an der Zahl oder an der Frist
  gescheitert ist; das halbierte sonst seine Arbeit.

    *Wer beim Raten erfährt, warum er daneben lag, rät beim nächsten Mal besser.*

Was hier NICHT drin ist
-----------------------
* **Kein Kennwort.** Dieses Modul erzeugt, prüft und verbraucht die kurze Zahl. Was nach
  dem Gelingen übergeben wird, entscheidet der Aufrufer.

  *Und es weiss auch nicht, WER der Aufrufer ist.* Regel 4 gilt in beide Richtungen: Der
  Kern nennt die Fläche nirgends, nicht einmal in einem Satz zur Erklärung. Ein Wächter
  hält das fest, und er hat diese Datei beim ersten Anlauf abgewiesen — zu Recht.
* **Keine Netzverbindung, keine Oberfläche, kein Zustand auf der Platte.** Regel 4: Alles
  hier ist aus Python heraus benutzbar, ohne dass irgendetwas läuft.
* **Kein Finden im Netz.** Wie das iPad die Adresse der HomeStation erfährt, ist eine
  andere Frage und steht in ``docs/PLAN.md`` als eigener Posten.
"""
from __future__ import annotations

import hmac
import math
import secrets
import time
from dataclasses import dataclass, field
from datetime import datetime, timedelta

__all__ = [
    "FRIST_S", "PIN_STELLEN", "VERSUCHE",
    "DROSSEL_ANGEFORDERT_S", "DROSSEL_HOECHSTENS_S", "FRIST_ANGEFORDERT_S",
    "FRIST_SCHLUESSEL_S", "RUHE_S", "UNGENUTZT_FREI", "VERSUCHE_ANGEFORDERT",
    "SATZ_FUER_DEN_MAC_ANGEFORDERT", "drossel_nach", "naechste_anforderung_in",
    "GRUND_ABGELAUFEN", "GRUND_AUFGEBRAUCHT", "GRUND_FALSCH", "GRUND_VERBRAUCHT",
    "SATZ_FUER_DAS_GERAET",
    "SATZ_FUER_DAS_GERAET_VOM_MAC",
    "STAND_ABGELAUFEN", "STAND_AUFGEBRAUCHT", "STAND_OFFEN", "STAND_VERBRAUCHT",
    "Kopplung", "KopplungError", "Schluessel", "eroeffne", "eroeffne_schluessel", "pruefe",
    "nimm_schluessel_zurueck", "pruefe_schluessel", "schliesse", "schluessel_gilt", "schluesselstand", "stand",
    "ungenutzt_nach", "koppelbild",
]


class KopplungError(ValueError):
    """Die Kopplung selbst ist nicht brauchbar — nicht der Versuch daran.

    Derselbe Unterschied wie überall in diesem Projekt: Ein **falsch geratener** Versuch
    ist ein Befund und kommt als Antwort zurück. Eine Kopplung mit null Versuchen oder
    negativer Frist ist ein Fehler des Aufrufers und wirft.
    """


#: Wie lange eine Zahl gilt. **Zwei Minuten seit dem 20.10.2026** (Owner-Entscheid 102b, zu 99a):
#: Seit das iPad den Mac in der Naehe findet oder einen QR-Code scannt, muss niemand mehr zum
#: Tablet gehen und tippen — und der Mac zeigt und verschickt die Zahl ohnehin nur zwei Minuten.
#: Eine Frist an beiden Orten. Bis dahin galten zehn Minuten.
FRIST_S = 120.0

#: Sechs Stellen. Fünf wären bequemer und eine Zehntelmillion schwächer; acht wären
#: stärker und würden falsch abgetippt. Sechs ist die Länge, die Menschen aus dem
#: Kurzzeitgedächtnis fehlerfrei übertragen.
PIN_STELLEN = 6

#: Wie oft geraten werden darf. Fünf, und danach ist die Zahl tot — nicht «gesperrt für
#: eine Minute». Eine Sperre auf Zeit lädt zum Warten ein; eine tote Zahl verlangt einen
#: Menschen an der HomeStation.
VERSUCHE = 5

#: DIE ZAHL, DIE SICH DER MAC SELBST ANFORDERT (Owner-Entscheid 83, 13.10.2026): Der Mac
#: koppelt sich mit einer Zahl, die am Heim-PC erscheint — **fünf Minuten, einmal, drei
#: Versuche.** Strenger als die Zahl fürs iPad, weil sie **ohne Anmeldung** angefordert wird
#: (``POST /api/kopplung/anfordern``): Wer sie anfordert, beweist noch nichts. Die Werte der
#: Zahl fürs iPad (zwei Minuten seit 20.10.2026, fünf Versuche) bleiben, wie sie sind — sie werden von einem
#: angemeldeten Mac oder beim Start geholt.
FRIST_ANGEFORDERT_S = 300.0
VERSUCHE_ANGEFORDERT = 3

#: Wie oft eine neue Zahl angefordert werden darf: **höchstens eine je 30 Sekunden** —
#: gesetzt, nicht gemessen (Entscheid 83). Die Drossel ist die zweite Schranke neben den drei
#: Versuchen: Wer raten will, bekommt drei Versuche je 30 s, und jede neue Zahl erscheint
#: als Mitteilung am Bildschirm des Heim-PC — jemand im Raum sieht, dass geraten wird.
DROSSEL_ANGEFORDERT_S = 30.0

#: Die Obergrenze über die Zeit (A1470): Drei Versuche je 30 s, ohne Ende, treffen in rund 80 Tagen
#: mit 50 %. Nach so vielen Zahlen, die niemand gebraucht hat, wächst darum die Wartezeit.
UNGENUTZT_FREI = 10
#: Länger als eine Stunde wartet niemand. Das sind höchstens 24 Zahlen am Tag, in 30 Tagen rund 0,2 %.
DROSSEL_HOECHSTENS_S = 3600.0
#: So lange nach der letzten ausgegebenen Zahl beginnt der Zähler wieder bei null (A1482). Kürzer
#: darf es nicht sein: Nach einem Tag Pause gibt es zwölf Zahlen schneller als sonst, die Pause selbst
#: kostet aber vierundzwanzig. Wer wartet, rät also seltener und nicht öfter.
RUHE_S = 86400.0

#: DER LANGE SCHLÜSSEL FÜR DEN BESITZER (A1482). Die Zahl schliessen drei oder fünf falsche Eingaben,
#: von wem auch immer; wer stört, sperrt damit auch den Besitzer aus. 256 zufällige Bit lassen sich
#: nicht erraten, darum zählt hier niemand Fehlversuche, und keiner schliesst ihn.
FRIST_SCHLUESSEL_S = 300.0
_SCHLUESSEL_BYTES = 32

STAND_OFFEN = "offen"
STAND_ABGELAUFEN = "abgelaufen"
STAND_AUFGEBRAUCHT = "aufgebraucht"
STAND_VERBRAUCHT = "verbraucht"

GRUND_FALSCH = "Die Zahl stimmt nicht."
GRUND_ABGELAUFEN = "Die Zahl ist abgelaufen. An der HomeStation eine neue zeigen lassen."
GRUND_AUFGEBRAUCHT = ("Zu oft daneben. Die Zahl ist tot — an der HomeStation eine neue "
                      "zeigen lassen.")
GRUND_VERBRAUCHT = ("Diese Zahl hat schon ein Gerät verbunden. Für ein zweites braucht es "
                    "eine neue.")

#: Was das Gerät zu hören bekommt — **immer dasselbe, egal woran es lag.**
SATZ_FUER_DAS_GERAET = "Das hat nicht geklappt. An der HomeStation eine neue Zahl holen."

#: Derselbe Satz, wenn die Zahl über ``POST /api/kopplung`` von der Mac-App kam (Entscheid 63,
#: 01.10.2026): Dann gibt es sie am Mac, nicht an der HomeStation — der alte Satz schickte das
#: iPad unterwegs an einen Rechner, der zuhause steht (Befund ``auf-20261001-221`` B3).
SATZ_FUER_DAS_GERAET_VOM_MAC = (
    "Das hat nicht geklappt. Am Mac unter «iPad koppeln» eine neue Zahl holen.")


#: Der Satz an den Mac, wenn seine selbst angeforderte Zahl nicht angenommen wurde — sie
#: erscheint am Heim-PC, geholt wird eine neue aber **am Mac** (Entscheid 83).
SATZ_FUER_DEN_MAC_ANGEFORDERT = (
    "Das hat nicht geklappt. Am Mac «Neue Zahl anfordern» wählen — sie erscheint am Heim-PC.")


@dataclass
class Kopplung:
    """Eine offene Kopplung: die Zahl, ihre Frist und was von ihr übrig ist.

    Der Zustand liegt **im Arbeitsspeicher und nirgends sonst**. Eine Kopplung, die einen
    Neustart überlebte, wäre eine Zahl, die jemand vor drei Wochen abgelesen hat — und der
    ganze Sinn der kurzen Frist wäre dahin.

    Attributes:
        pin: Die Zahl als Zeichenkette mit führenden Nullen. Sie gehört an den Bildschirm
            der HomeStation und in **kein Protokoll** (siehe `tests/test_kopplung.py`).
        faellig: Der Zeitpunkt auf der stetigen Uhr, ab dem sie nicht mehr gilt.
        versuche_uebrig: Wie oft noch geraten werden darf.
        verbraucht: Ob schon ein Gerät damit verbunden hat.
    """

    pin: str
    faellig: float
    versuche_uebrig: int
    verbraucht: bool = False
    #: Nur zur Anzeige — die Wanduhrzeit, zu der sie erzeugt wurde. Es wird **nichts**
    #: darauf gerechnet; siehe den Modulkopf.
    gezeigt_um: str = field(default="")
    #: Nur zur Anzeige — bis wann sie gilt, als Wanduhrzeit «HH:MM» (Entscheid 83: «gültig
    #: bis …»). Gerechnet wird weiter nur auf ``faellig``; stellt jemand die Wanduhr, lügt
    #: höchstens diese Anzeige, nie die Frist.
    gilt_bis: str = field(default="")


def _uhr(jetzt) -> float:
    """Die stetige Uhr, oder der Wert, den ein Test vorgibt."""
    return time.monotonic() if jetzt is None else float(jetzt)


def eroeffne(*, jetzt=None, frist_s: float = FRIST_S, versuche: int = VERSUCHE,
             _pin: str | None = None) -> Kopplung:
    """Eine neue Zahl erzeugen und die Frist starten.

    Args:
        jetzt: Der Stand der stetigen Uhr. ``None`` heisst «jetzt». Für Tests.
        frist_s: Wie lange die Zahl gilt.
        versuche: Wie oft geraten werden darf.
        _pin: Eine vorgegebene Zahl. **Nur für Tests** — Unterstrich, weil es eine Naht
            ist und keine Einstellung. Eine selbstgewählte Zahl im Betrieb wäre eine
            ausgedachte, und ausgedachte Zahlen sind ratbar.

    Raises:
        KopplungError: Frist oder Versuche sind nicht positiv. Eine Kopplung mit null
            Versuchen ist keine Kopplung, sondern eine Attrappe — und sie sähe im
            Betrieb genauso aus wie eine echte.
    """
    if frist_s <= 0:
        raise KopplungError(
            f"Eine Frist von {frist_s} Sekunden ist keine Frist. Wer keine will, erzeugt "
            f"keine Kopplung.")
    if versuche <= 0:
        raise KopplungError(
            f"{versuche} Versuche heisst: Diese Zahl lässt sich nie eingeben. Das sieht "
            f"im Betrieb aus wie eine falsch abgetippte Zahl und ist keine.")

    pin = _pin if _pin is not None else _wuerfle()
    return Kopplung(
        pin=pin,
        faellig=_uhr(jetzt) + float(frist_s),
        versuche_uebrig=int(versuche),
        gezeigt_um=time.strftime("%Y-%m-%d %H:%M:%S"),
        gilt_bis=(datetime.now() + timedelta(seconds=float(frist_s))).strftime("%H:%M"),
    )


def _wuerfle() -> str:
    """Eine Zahl, die **niemand sich ausgedacht hat** — gleichverteilt über alle Stellen.

    ``secrets`` und nicht ``random``, aus demselben Grund wie beim Kennwort: Die Folge von
    ``random`` lässt sich aus wenigen Werten fortrechnen. *Ein Zufall, der sich
    fortrechnen lässt, ist keiner.*

    Und **nichts wird ausgeschlossen** — kein ``000000``, keine Folge, kein Geburtsjahr.
    Wer «schwache» Zahlen aussortiert, verkleinert den Vorrat und sagt dem Ratenden damit,
    wonach er nicht suchen muss.
    """
    return str(secrets.randbelow(10 ** PIN_STELLEN)).zfill(PIN_STELLEN)


def stand(kopplung: Kopplung, *, jetzt=None) -> str:
    """Woran man ist, ohne etwas zu verbrauchen.

    Die Reihenfolge ist ein Entscheid: **verbraucht** vor **abgelaufen** vor
    **aufgebraucht**. Eine Zahl, die ein Gerät verbunden hat, ist verbraucht — auch wenn
    inzwischen die Frist abgelaufen ist. Der erste Grund ist der, der zuerst eintrat, und
    der Mensch an der HomeStation will wissen, was passiert ist, nicht was zuletzt galt.
    """
    if kopplung.verbraucht:
        return STAND_VERBRAUCHT
    if _uhr(jetzt) >= kopplung.faellig:
        return STAND_ABGELAUFEN
    if kopplung.versuche_uebrig <= 0:
        return STAND_AUFGEBRAUCHT
    return STAND_OFFEN


def pruefe(kopplung: Kopplung, eingabe, *, jetzt=None) -> dict:
    """Einen Versuch prüfen — und ihn zählen.

    Returns:
        ``{angenommen, stand, grund, satz_fuer_das_geraet, versuche_uebrig}``.
        ``grund`` ist leer, wenn es geklappt hat.

    **Der Vergleich läuft über** :func:`hmac.compare_digest` **und nicht über** ``==``.
    Ein gewöhnlicher Vergleich bricht bei der ersten abweichenden Stelle ab und braucht
    darum für «1xxxxx» messbar länger als für «9xxxxx», wenn die Zahl mit 1 beginnt. Über
    ein Heimnetz ist dieser Unterschied klein — *aber eine Vorsichtsmassnahme, die nur
    dort greift, wo man sie für nötig hält, greift irgendwann nicht mehr.*

    **Ein Versuch wird auch dann gezählt, wenn die Zahl stimmt und die Frist abgelaufen
    ist.** Sonst liesse sich über eine tote Zahl beliebig oft raten, ohne dass der Zähler
    sich bewegte — und der Zähler ist die einzige Schranke, die nicht von der Uhr abhängt.
    """
    lage = stand(kopplung, jetzt=jetzt)
    if lage != STAND_OFFEN:
        gruende = {STAND_VERBRAUCHT: GRUND_VERBRAUCHT,
                   STAND_ABGELAUFEN: GRUND_ABGELAUFEN,
                   STAND_AUFGEBRAUCHT: GRUND_AUFGEBRAUCHT}
        return _antwort(False, lage, gruende[lage], kopplung.versuche_uebrig)

    kopplung.versuche_uebrig -= 1
    gegeben = eingabe if isinstance(eingabe, str) else ""
    # Vor dem Vergleich wird Leerraum weggenommen — ein Tablet haengt beim Einfuegen gern
    # ein Leerzeichen an, und daran soll niemand scheitern. Mehr NICHT: Wer «1 2 3 4 5 6»
    # zusammenzoege, machte aus zwei verschiedenen Eingaben dieselbe.
    gegeben = gegeben.strip()
    # NUR ASCII KOMMT IN DEN VERGLEICH (Sicherheitsdurchsicht vom 01.10.2026): Mit einem
    # Zeichen ausserhalb von ASCII («١٢٣٤٥٦», breite Ziffern) wirft `compare_digest` einen
    # TypeError — die Anfrage brach dann ohne Antwort ab, und der Versuch war schon gezaehlt.
    # Die Zahl der HomeStation ist reines ASCII; was es nicht ist, ist ein falscher Versuch.
    # Dass hier frueher entschieden wird, verraet nichts: Es haengt nur an der Eingabe.
    stimmt = gegeben.isascii() and hmac.compare_digest(gegeben, kopplung.pin)

    if not stimmt:
        rest = kopplung.versuche_uebrig
        return _antwort(False, stand(kopplung, jetzt=jetzt),
                        GRUND_FALSCH if rest > 0 else GRUND_AUFGEBRAUCHT, rest)

    kopplung.verbraucht = True
    return _antwort(True, STAND_VERBRAUCHT, "", kopplung.versuche_uebrig)


def naechste_anforderung_in(letzte_um, *, jetzt=None,
                            drossel_s: float = DROSSEL_ANGEFORDERT_S) -> float:
    """Wie viele Sekunden noch, bis wieder eine neue Zahl angefordert werden darf — ``0.0``,
    wenn jetzt.

    Args:
        letzte_um: Wann zuletzt eine Zahl angefordert **und erzeugt** wurde, auf der stetigen
            Uhr — oder ``None``: noch nie.
        jetzt: Der Stand der stetigen Uhr; ``None`` heisst «jetzt». Für Tests.

    Auf der stetigen Uhr aus demselben Grund wie die Frist: Eine Drossel, die eine
    zurückgestellte Wanduhr aufhebt, drosselt nichts.
    """
    if letzte_um is None:
        return 0.0
    rest = float(letzte_um) + float(drossel_s) - _uhr(jetzt)
    return max(0.0, rest)


def drossel_nach(ungenutzt: int) -> float:
    """Die Drossel nach so vielen angeforderten Zahlen, die seit der letzten gebrauchten kamen.

    Zuerst :data:`DROSSEL_ANGEFORDERT_S`. Ab :data:`UNGENUTZT_FREI` beginnt sie bei der Frist einer
    angeforderten Zahl und verdoppelt sich je weitere, bis :data:`DROSSEL_HOECHSTENS_S`. Weil sie
    dann nie kürzer ist als die Frist, ersetzt auch keine angeforderte Zahl mehr eine, die noch gilt.
    """
    darueber = int(ungenutzt) - UNGENUTZT_FREI
    if darueber < 0:
        return DROSSEL_ANGEFORDERT_S
    # Der Exponent ist begrenzt: 2.0 ** 1100 wäre ein OverflowError.
    return min(DROSSEL_HOECHSTENS_S, FRIST_ANGEFORDERT_S * 2.0 ** min(darueber, 16))


def ungenutzt_nach(ungenutzt: int, letzte_um, *, jetzt=None) -> int:
    """Der Zähler für :func:`drossel_nach`: null, wenn seit der letzten Zahl :data:`RUHE_S` vergingen.

    ``letzte_um`` ist die stetige Uhr bei der letzten **ausgegebenen** Zahl, gleich wer sie holte.
    """
    if letzte_um is not None and _uhr(jetzt) - float(letzte_um) >= RUHE_S:
        return 0
    return int(ungenutzt)


@dataclass
class Schluessel:
    """Ein langer Schlüssel zum Verbinden: gilt kurz und einmal, nur im Arbeitsspeicher."""

    #: Steht nicht in ``repr``, damit ihn auch keine Fehlermeldung nennt.
    wert: str = field(repr=False)
    faellig: float
    verbraucht: bool = False


def eroeffne_schluessel(*, jetzt=None) -> Schluessel:
    return Schluessel(wert=secrets.token_urlsafe(_SCHLUESSEL_BYTES),
                      faellig=_uhr(jetzt) + FRIST_SCHLUESSEL_S)


def schluessel_gilt(schluessel: Schluessel | None, *, jetzt=None) -> bool:
    return schluessel is not None and not schluessel.verbraucht and _uhr(jetzt) < schluessel.faellig


def pruefe_schluessel(schluessel: Schluessel | None, eingabe, *, jetzt=None) -> bool:
    """Stimmt er? Dann ist er damit verbraucht. Ein falscher Versuch ändert nichts."""
    if (not schluessel_gilt(schluessel, jetzt=jetzt) or not isinstance(eingabe, str)
            or not eingabe.isascii() or not hmac.compare_digest(eingabe, schluessel.wert)):
        return False
    schluessel.verbraucht = True
    return True


def schluesselstand(schluessel: Schluessel | None, wert, *, jetzt=None) -> str:
    """Wie es um **diesen** Schlüssel steht: offen, verbraucht oder abgelaufen (auch: ersetzt).

    Danach verschwindet sein Bild. Einen Versuch kostet die Frage nicht.
    """
    if (schluessel is None or not isinstance(wert, str) or not wert.isascii()
            or not hmac.compare_digest(wert, schluessel.wert)):
        return STAND_ABGELAUFEN
    if schluessel.verbraucht:
        return STAND_VERBRAUCHT
    return STAND_OFFEN if schluessel_gilt(schluessel, jetzt=jetzt) else STAND_ABGELAUFEN


def nimm_schluessel_zurueck(schluessel: Schluessel | None, wert, *, jetzt=None) -> str:
    """**Diesen** Schlüssel sofort ablaufen lassen (A1638); die Antwort ist sein Stand danach.

    Ein neuerer bleibt, wie er ist. Hat sich schon ein Gerät damit verbunden, sagt der Stand das.
    """
    if schluesselstand(schluessel, wert, jetzt=jetzt) == STAND_OFFEN:
        schluessel.faellig = -math.inf
    return schluesselstand(schluessel, wert, jetzt=jetzt)


def schliesse(kopplung: Kopplung) -> None:
    """Die Zahl von Hand für ungültig erklären.

    Gebraucht, wenn jemand sie versehentlich gezeigt hat und nicht zwei Minuten warten
    will. *Eine Sperre, die man nur durch Abwarten wieder los wird, wartet niemand ab.*
    """
    kopplung.verbraucht = True


def _antwort(angenommen: bool, lage: str, grund: str, rest: int) -> dict:
    return {
        "angenommen": angenommen,
        "stand": lage,
        # FUER DEN MENSCHEN AN DER HOMESTATION: genau.
        "grund": grund,
        # FUER DAS GERAET: immer derselbe Satz, damit das Raten nicht billiger wird.
        "satz_fuer_das_geraet": "" if angenommen else SATZ_FUER_DAS_GERAET,
        "versuche_uebrig": max(0, rest),
    }


# ================================================================== das Koppelbild (A1529)
#
# EIN QR-CODE OHNE FREMDES PAKET: ISO/IEC 18004, nur was ein Link braucht. Bytes, Fehlerkorrektur L
# (am Bildschirm wird nichts schmutzig, und L ergibt das kleinste Bild), Fassungen 1 bis 15.

#: Je Fassung: Prüfbytes je Block und Zahl der Blöcke (Stufe L).
_QR_BLOECKE = ((7, 1), (10, 1), (15, 1), (20, 1), (26, 1), (18, 2), (20, 2), (24, 2), (30, 2),
               (18, 4), (20, 4), (24, 4), (26, 4), (30, 4), (22, 6))

_QR_MASKEN = (lambda x, y: (x + y) % 2, lambda x, y: y % 2, lambda x, y: x % 3,
              lambda x, y: (x + y) % 3, lambda x, y: (x // 3 + y // 2) % 2,
              lambda x, y: x * y % 2 + x * y % 3, lambda x, y: (x * y % 2 + x * y % 3) % 2,
              lambda x, y: ((x + y) % 2 + x * y % 3) % 2)


def koppelbild(text: str) -> list[str]:
    """Der Text als QR-Code: Zeilen aus ``1`` (dunkel) und ``0`` (hell), **ohne** hellen Rand.

    Der Rand gehört dazu, mindestens vier Punkte breit: Ohne ihn findet die Kamera den Anfang nicht.

    Raises:
        KopplungError: Der Text ist zu lang für ein Bild, das man vom Bildschirm liest.
    """
    roh = text.encode("utf-8")
    for fassung, (pruefbytes, bloecke) in enumerate(_QR_BLOECKE, 1):
        nutzbytes = _qr_punkte(fassung) // 8 - pruefbytes * bloecke
        laengenbits = 8 if fassung < 10 else 16
        if 4 + laengenbits + 8 * len(roh) <= 8 * nutzbytes:
            break
    else:
        raise KopplungError(f"Der Link ist mit {len(roh)} Zeichen zu lang für ein Bild.")
    bits = "0100" + format(len(roh), f"0{laengenbits}b") + "".join(format(b, "08b") for b in roh)
    bits += "0" * min(4, 8 * nutzbytes - len(bits))
    bits += "0" * (-len(bits) % 8)
    daten = [int(bits[i:i + 8], 2) for i in range(0, len(bits), 8)]
    daten += [(0xEC, 0x11)[i % 2] for i in range(nutzbytes - len(daten))]

    folge = _qr_verschraenke(daten, pruefbytes, bloecke)
    feld, fest = _qr_geruest(fassung)
    _qr_lege_ein(feld, fest, folge)
    masken = [_qr_maskiere(feld, fest, nummer) for nummer in range(8)]
    bestes = min(masken, key=_qr_strafe)
    return ["".join("1" if p else "0" for p in zeile) for zeile in bestes]


def _qr_punkte(fassung: int) -> int:
    """Wie viele Punkte für Daten und Prüfbytes bleiben."""
    punkte = (16 * fassung + 128) * fassung + 64
    if fassung >= 2:
        muster = fassung // 7 + 2
        punkte -= (25 * muster - 10) * muster - 55
        if fassung >= 7:
            punkte -= 36
    return punkte


def _qr_mal(a: int, b: int) -> int:
    """Malnehmen im Körper mit 256 Elementen."""
    ergebnis = 0
    while b:
        if b & 1:
            ergebnis ^= a
        a = a << 1 ^ (0x11D if a & 0x80 else 0)
        b >>= 1
    return ergebnis


def _qr_verschraenke(daten: list[int], pruefbytes: int, bloecke: int) -> list[int]:
    """In Blöcke teilen, je Block die Prüfbytes nach Reed und Solomon, dann reihum auslegen."""
    teiler, wurzel = [0] * (pruefbytes - 1) + [1], 1
    for _ in range(pruefbytes):
        teiler = [_qr_mal(t, wurzel) ^ n for t, n in zip(teiler, teiler[1:] + [0])]
        wurzel = _qr_mal(wurzel, 2)
    kurz, lange = divmod(len(daten), bloecke)
    nutz, pruef, ab = [], [], 0
    for nummer in range(bloecke):
        bis = ab + kurz + (nummer >= bloecke - lange)
        block, rest = daten[ab:bis], [0] * pruefbytes
        for byte in block:
            faktor = byte ^ rest[0]
            rest = [r ^ _qr_mal(t, faktor) for r, t in zip(rest[1:] + [0], teiler)]
        nutz.append(block)
        pruef.append(rest)
        ab = bis
    return ([b[i] for i in range(kurz + 1) for b in nutz if i < len(b)]
            + [p[i] for i in range(pruefbytes) for p in pruef])


def _qr_geruest(fassung: int) -> tuple[list[list[int]], list[list[bool]]]:
    """Die festen Muster und welche Punkte ihnen gehören."""
    n = 17 + 4 * fassung
    feld, fest = [[0] * n for _ in range(n)], [[False] * n for _ in range(n)]

    def setze(x, y, dunkel):
        if 0 <= x < n and 0 <= y < n:
            feld[y][x], fest[y][x] = int(dunkel), True

    for i in range(n):
        setze(6, i, i % 2 == 0)
        setze(i, 6, i % 2 == 0)
    if fassung > 1:
        zahl = fassung // 7 + 2
        schritt = (fassung * 8 + zahl * 3 + 5) // (zahl * 4 - 4) * 2
        orte = [6] + [n - 7 - i * schritt for i in range(zahl - 1)][::-1]
        ecken = {(6, 6), (6, n - 7), (n - 7, 6)}
        for mx, my in ((x, y) for x in orte for y in orte if (x, y) not in ecken):
            for dx in range(-2, 3):
                for dy in range(-2, 3):
                    setze(mx + dx, my + dy, max(abs(dx), abs(dy)) != 1)
    for mx, my in ((3, 3), (n - 4, 3), (3, n - 4)):
        for dx in range(-4, 5):
            for dy in range(-4, 5):
                setze(mx + dx, my + dy, max(abs(dx), abs(dy)) not in (2, 4))
    if fassung >= 7:
        rest = fassung
        for _ in range(12):
            rest = rest << 1 ^ (rest >> 11) * 0x1F25
        angabe = fassung << 12 | rest
        for i in range(18):
            setze(n - 11 + i % 3, i // 3, angabe >> i & 1)
            setze(i // 3, n - 11 + i % 3, angabe >> i & 1)
    for x, y in _qr_formatorte(n):       # frei halten; gefüllt wird mit der Maske
        setze(x, y, 0)
    setze(8, n - 8, 1)
    return feld, fest


def _qr_formatorte(n: int) -> list[tuple[int, int]]:
    """Wo die 15 Punkte der Formatangabe stehen, zweimal, je ab dem niedrigsten."""
    innen = ([(8, i) for i in range(6)] + [(8, 7), (8, 8), (7, 8)] + [(14 - i, 8) for i in range(9, 15)])
    aussen = [(n - 1 - i, 8) for i in range(8)] + [(8, n - 15 + i) for i in range(8, 15)]
    return innen + aussen


def _qr_lege_ein(feld, fest, folge: list[int]) -> None:
    """Die Bits im Zickzack einlegen, von rechts unten, je zwei Spalten."""
    n, nummer = len(feld), 0
    for rechts in (x for x in range(n - 1, 0, -2)):
        rechts -= rechts <= 6                       # die Taktspalte wird übersprungen
        aufwaerts = (rechts + 1) & 2 == 0
        for hoehe in range(n):
            y = n - 1 - hoehe if aufwaerts else hoehe
            for x in (rechts, rechts - 1):
                if not fest[y][x] and nummer < 8 * len(folge):
                    feld[y][x] = folge[nummer >> 3] >> 7 - (nummer & 7) & 1
                    nummer += 1


def _qr_maskiere(feld, fest, nummer: int) -> list[list[int]]:
    """Das Feld unter einer der acht Masken, mit der Formatangabe dazu (Stufe L)."""
    n, maske = len(feld), _QR_MASKEN[nummer]
    neu = [[p ^ (not fest[y][x] and maske(x, y) == 0) for x, p in enumerate(zeile)]
           for y, zeile in enumerate(feld)]
    angabe = rest = 1 << 3 | nummer
    for _ in range(10):
        rest = rest << 1 ^ (rest >> 9) * 0x537
    angabe = (angabe << 10 | rest) ^ 0x5412
    for i, (x, y) in enumerate(_qr_formatorte(n)):
        neu[y][x] = angabe >> i % 15 & 1
    return neu


def _qr_strafe(feld) -> int:
    """Wie schlecht sich das Bild liest: lange Reihen, volle Vierecke, falsche Ecken, Schieflage."""
    n, strafe = len(feld), 0
    for zeilen in (feld, list(zip(*feld))):
        for zeile in zeilen:
            text = "".join("1" if p else "0" for p in zeile)
            for reihe in text.replace("10", "1 0").replace("01", "0 1").split():
                strafe += len(reihe) - 2 if len(reihe) >= 5 else 0
            strafe += 40 * sum(text.startswith(("00001011101", "10111010000"), i) for i in range(n - 10))
    strafe += 3 * sum(feld[y][x] == feld[y][x + 1] == feld[y + 1][x] == feld[y + 1][x + 1]
                      for y in range(n - 1) for x in range(n - 1))
    dunkel = sum(map(sum, feld))
    return strafe + 10 * int(abs(20 * dunkel - 10 * n * n) / (n * n))
