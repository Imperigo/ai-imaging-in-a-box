"""A1231 R2 «Jede Messung für sich»: statischer Wächter über den Quelltext von ``glbbox.py``.

**Warum ein Wächter über den Quelltext (G-A1231 R1, Entscheid der Steuerung):** Proben, die
von aussen messen, fangen Zustand zwischen Messungen nie ganz. Die Gegenlesung hat es
gezeigt: ein Rückgriff auf die Box des Vormodells erst nach 8000 Messungen (G4) oder nur in
einem Kindprozess über eine Datei im Temp-Ordner (G5) bleibt unter jeder Schwarzkasten-Probe
grün. Ohne veränderlichen Speicher gibt es aber keinen Zustand. Darum prüft diese Datei, dass
``glbbox.py`` **keinen Ort** hat, an dem einer leben könnte.

Der Wächter ist eine **Erlaubnisliste**, keine Sperrliste: was er nicht kennt, ist rot.

* Modulebene: nur Docstring, Importe aus der festen Liste, Zuweisungen von Konstanten (Zahl,
  Text, Tupel aus Konstanten, ``frozenset`` aus Konstanten), Funktionen, Klassen und der
  Schutz ``if __name__ == "__main__"``.
* Kein ``global``, kein ``nonlocal``, kein Dekorator, nur bekannte Knotenarten der Sprache.
* Standardargumente nur Konstanten oder Namen von Funktionen dieses Moduls und seiner Importe.
* Klassenkörper nur Docstring und Konstanten.
* Kein Schreiben in ein Attribut (``x.y = …``, ``x.y += …``), nirgends; ``x[k] = …`` nur auf
  einen Namen, der in derselben Funktion gebunden ist.
* Importe nur ``__future__.annotations``, ``json``, ``math``, ``struct``, ``time``,
  ``pathlib.Path``, ``.maske.ist_gelaende``, ``.gelaendeform`` und (für die Kommandozeile)
  ``argparse``; nie ``tempfile``, ``pickle``, ``shelve``, ``os``, ``functools``.
* Von Modulen nur die heute gebrauchten Namen (``json.loads``, ``math.isfinite`` …), an
  anderen Objekten nur die heute gebrauchten Methoden; Dunder-Namen nur ``__name__`` lesend.
* Eingebaute Namen nur aus einer Liste: kein ``open``, ``setattr``, ``globals``, ``vars``,
  ``exec``, ``eval``, ``__import__``.
* ``.open(…)`` nur als ``.open("rb")``: gelesen wird die gemessene Datei, geschrieben nie.

Der Wächter prüft sich selbst: jede verbotene Form, eingesetzt in den echten Quelltext, muss
ihn rot machen (``test_der_waechter_faengt_…``). Sonst wäre ein grüner Wächter nichts wert.
"""
from __future__ import annotations

import ast
from pathlib import Path

import pytest

QUELLE = Path(__file__).resolve().parents[1] / "src" / "aiimaging" / "glbbox.py"

#: ``(modul, name)``; ``name`` ``None`` heisst ``import modul``. Relative Module mit Punkt.
ERLAUBTE_IMPORTE = frozenset({
    ("__future__", "annotations"), ("json", None), ("math", None), ("struct", None),
    ("time", None), ("pathlib", "Path"), (".maske", "ist_gelaende"), (".", "gelaendeform"),
    ("argparse", None),
})

#: Was von einem importierten Modul gelesen werden darf (Name im Modul → erlaubte Attribute).
MODUL_ATTRIBUTE = {
    "json": {"loads", "dumps"},
    "math": {"inf", "isfinite", "sqrt", "hypot"},
    "struct": {"unpack"},
    "time": {"monotonic"},
    "gelaendeform": {"gelaende_knoten", "GelaendeformError", "BAUWERK"},
    "argparse": {"ArgumentParser"},
}

#: Methoden und Felder an anderen Objekten, die ``glbbox.py`` heute braucht. Neues ist rot.
OBJEKT_ATTRIBUTE = frozenset({
    "get", "join", "lower", "strip", "upper", "update", "read", "append", "add", "pop",
    "open", "read_bytes", "suffix", "decode", "add_argument", "parse_args",
    "glb", "nur_huellbox", "up_axis", "__name__",
})

EINGEBAUTE = frozenset({
    "Exception", "OSError", "OverflowError", "SystemExit", "ValueError", "KeyError",
    "IndexError", "TypeError", "__name__", "abs", "all", "any", "bool", "dict", "enumerate",
    "float", "int", "isinstance", "len", "list", "max", "min", "print", "range", "reversed",
    "round", "set", "sorted", "str", "sum", "tuple", "type", "zip", "frozenset",
})

#: Die Knotenarten der Sprache, die ``glbbox.py`` braucht. ``Global``/``Nonlocal`` fehlen mit Absicht.
KNOTENARTEN = frozenset({
    "Add", "And", "AnnAssign", "Assign", "Attribute", "AugAssign", "BinOp", "BoolOp", "Call",
    "ClassDef", "Compare", "Constant", "Dict", "Div", "Eq", "ExceptHandler", "Expr", "For",
    "FormattedValue", "FunctionDef", "GeneratorExp", "Gt", "GtE", "If", "IfExp", "Import",
    "ImportFrom", "In", "Is", "IsNot", "JoinedStr", "Lambda", "List", "ListComp", "Load",
    "Lt", "LtE", "Module", "Mult", "Name", "Not", "NotEq", "NotIn", "Or", "Pow", "Raise",
    "Return", "SetComp", "Slice", "Starred", "Store", "Sub", "Subscript", "Try", "Tuple",
    "USub", "UAdd", "UnaryOp", "While", "With", "alias", "arg", "arguments", "comprehension",
    "keyword", "withitem", "Mod", "FloorDiv", "Pass", "Continue", "Break", "Set", "DictComp",
})


def _ist_konstante(wert) -> bool:
    if isinstance(wert, ast.Constant):
        return True
    if isinstance(wert, ast.Tuple):
        return all(_ist_konstante(e) for e in wert.elts)
    if isinstance(wert, ast.UnaryOp) and isinstance(wert.op, (ast.USub, ast.UAdd)):
        return isinstance(wert.operand, ast.Constant) and type(wert.operand.value) in (int, float)
    if isinstance(wert, ast.Call) and isinstance(wert.func, ast.Name) and wert.func.id == "frozenset":
        return (not wert.keywords and len(wert.args) <= 1
                and all(isinstance(a, (ast.Set, ast.Tuple)) and all(_ist_konstante(e) for e in a.elts)
                        for a in wert.args))
    return False


def _ist_main_schutz(stmt) -> bool:
    if not isinstance(stmt, ast.If) or stmt.orelse:
        return False
    t = stmt.test
    if not (isinstance(t, ast.Compare) and isinstance(t.left, ast.Name) and t.left.id == "__name__"
            and len(t.ops) == 1 and isinstance(t.ops[0], ast.Eq)
            and isinstance(t.comparators[0], ast.Constant) and t.comparators[0].value == "__main__"):
        return False
    return ast.dump(ast.Module(body=stmt.body, type_ignores=[])) == ast.dump(
        ast.parse("raise SystemExit(_main())"))


def _import_schluessel(stmt):
    if isinstance(stmt, ast.Import):
        return [(a.name, None) for a in stmt.names]
    modul = "." * stmt.level + (stmt.module or "")
    return [(modul, a.name) for a in stmt.names]


def pruefe(quelltext: str) -> list[str]:
    """Alle Befunde des Wächters über einen Quelltext; leer heisst: kein Ort für Zustand."""
    befunde: list[str] = []
    baum = ast.parse(quelltext)

    def melde(knoten, satz):
        befunde.append(f"Zeile {getattr(knoten, 'lineno', '?')}: {satz}")

    # 1 · Knotenarten
    for k in ast.walk(baum):
        art = type(k).__name__
        if art not in KNOTENARTEN:
            melde(k, f"unbekannte Sprachform {art}")

    # 2 · Importe, überall (auch in Funktionen)
    modulnamen: dict[str, str] = {}
    for k in ast.walk(baum):
        if isinstance(k, (ast.Import, ast.ImportFrom)):
            for schluessel, alias in zip(_import_schluessel(k), k.names):
                if schluessel not in ERLAUBTE_IMPORTE:
                    melde(k, f"Import {schluessel} steht nicht auf der Liste")
                gebunden = alias.asname or alias.name.split(".")[0]
                if isinstance(k, ast.Import):
                    modulnamen[gebunden] = alias.name
                elif schluessel == (".", "gelaendeform"):
                    modulnamen[gebunden] = "gelaendeform"

    # 3 · Modulebene
    funktionsnamen = set()
    for stmt in baum.body:
        if isinstance(stmt, ast.Expr) and isinstance(stmt.value, ast.Constant) \
                and isinstance(stmt.value.value, str):
            continue
        if isinstance(stmt, (ast.Import, ast.ImportFrom)):
            continue
        if isinstance(stmt, ast.Assign):
            if not all(isinstance(z, ast.Name) for z in stmt.targets) or not _ist_konstante(stmt.value):
                melde(stmt, "Zuweisung auf Modulebene ist keine Konstante")
            continue
        if isinstance(stmt, ast.AnnAssign):
            if not isinstance(stmt.target, ast.Name) or stmt.value is None \
                    or not _ist_konstante(stmt.value):
                melde(stmt, "annotierte Zuweisung auf Modulebene ist keine Konstante")
            continue
        if isinstance(stmt, ast.FunctionDef):
            funktionsnamen.add(stmt.name)
            continue
        if isinstance(stmt, ast.ClassDef):
            funktionsnamen.add(stmt.name)
            if stmt.keywords or not all(isinstance(b, ast.Name) for b in stmt.bases):
                melde(stmt, f"Klasse {stmt.name}: Basen oder Schlüsselwörter")
            for teil in stmt.body:
                if isinstance(teil, ast.Pass) or (isinstance(teil, ast.Expr)
                                                  and isinstance(teil.value, ast.Constant)):
                    continue
                if isinstance(teil, ast.Assign) and _ist_konstante(teil.value) \
                        and all(isinstance(z, ast.Name) for z in teil.targets):
                    continue
                melde(teil, f"Klasse {stmt.name}: nur Docstring und Konstanten erlaubt")
            continue
        if _ist_main_schutz(stmt):
            continue
        melde(stmt, f"Anweisung {type(stmt).__name__} auf Modulebene")

    # 4 · Dekoratoren, Standardargumente, global/nonlocal
    importnamen = {a.asname or a.name.split(".")[0]
                   for k in ast.walk(baum) if isinstance(k, (ast.Import, ast.ImportFrom))
                   for a in k.names}
    for k in ast.walk(baum):
        if isinstance(k, (ast.Global, ast.Nonlocal)):
            melde(k, f"{type(k).__name__.lower()} ist verboten")
        if isinstance(k, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and k.decorator_list:
            melde(k, f"Dekorator an {k.name}")
        if isinstance(k, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)):
            for d in list(k.args.defaults) + [d for d in k.args.kw_defaults if d is not None]:
                if isinstance(d, ast.Constant) and not isinstance(d.value, (list, dict, set)):
                    continue
                if isinstance(d, ast.Name) and d.id in (funktionsnamen | importnamen):
                    continue
                melde(d, "Standardargument ist keine Konstante")

    # 5 · Schreiben: nie in ein Attribut; in ein Subskript nur auf einen lokalen Namen
    def lokale(funktion):
        namen = {a.arg for a in ast.walk(funktion.args) if isinstance(a, ast.arg)}
        params = set(namen)
        for k in ast.walk(funktion):
            if isinstance(k, ast.Name) and isinstance(k.ctx, ast.Store):
                namen.add(k.id)
        return namen - params

    for funktion in [k for k in ast.walk(baum) if isinstance(k, ast.FunctionDef)]:
        eigene = lokale(funktion)
        for k in ast.walk(funktion):
            if isinstance(k, ast.Subscript) and isinstance(k.ctx, (ast.Store, ast.Del)):
                basis = k.value
                while isinstance(basis, ast.Subscript):
                    basis = basis.value
                if not (isinstance(basis, ast.Name) and basis.id in eigene):
                    melde(k, "Schreiben in ein Subskript, das nicht lokal gebunden ist")
    for k in ast.walk(baum):
        if isinstance(k, ast.Attribute) and isinstance(k.ctx, (ast.Store, ast.Del)):
            melde(k, f"Schreiben in das Attribut .{k.attr}")
        if isinstance(k, ast.Subscript) and isinstance(k.ctx, (ast.Store, ast.Del)) \
                and not any(k in set(ast.walk(f)) for f in ast.walk(baum)
                            if isinstance(f, ast.FunctionDef)):
            melde(k, "Schreiben in ein Subskript auf Modulebene")

    # 6 · Lesen: Attribute und Namen nur aus den Listen
    for k in ast.walk(baum):
        if isinstance(k, ast.Attribute):
            if isinstance(k.value, ast.Name) and k.value.id in modulnamen:
                erlaubt = MODUL_ATTRIBUTE.get(modulnamen[k.value.id].split(".")[-1], set())
                if k.attr not in erlaubt:
                    melde(k, f"{k.value.id}.{k.attr} steht nicht auf der Liste")
            elif k.attr not in OBJEKT_ATTRIBUTE:
                melde(k, f"Attribut .{k.attr} steht nicht auf der Liste")
            if k.attr == "open":
                aufruf = [c for c in ast.walk(baum) if isinstance(c, ast.Call) and c.func is k]
                if not aufruf or len(aufruf[0].args) != 1 or aufruf[0].keywords \
                        or not isinstance(aufruf[0].args[0], ast.Constant) \
                        or aufruf[0].args[0].value != "rb":
                    melde(k, ".open nur als .open(\"rb\")")
    gebunden = set(importnamen) | funktionsnamen
    for k in ast.walk(baum):
        if isinstance(k, ast.Name) and isinstance(k.ctx, (ast.Store, ast.Del)):
            gebunden.add(k.id)
        elif isinstance(k, ast.arg):
            gebunden.add(k.arg)
        elif isinstance(k, ast.ExceptHandler) and k.name:
            gebunden.add(k.name)
        elif isinstance(k, (ast.FunctionDef, ast.ClassDef)):
            gebunden.add(k.name)                            # auch verschachtelte Funktionen
    for k in ast.walk(baum):
        if isinstance(k, ast.Name) and isinstance(k.ctx, ast.Load) \
                and k.id not in gebunden and k.id not in EINGEBAUTE:
            melde(k, f"eingebauter Name {k.id} steht nicht auf der Liste")
    return befunde


# --------------------------------------------------------------------------------------
# Der echte Quelltext
# --------------------------------------------------------------------------------------

def test_glbbox_hat_keinen_ort_fuer_zustand():
    befunde = pruefe(QUELLE.read_text(encoding="utf-8"))
    assert not befunde, "\n".join(befunde)


# --------------------------------------------------------------------------------------
# Der Wächter prüft sich selbst: jede verbotene Form im echten Quelltext ist rot
# --------------------------------------------------------------------------------------

_ANKER = 'def szenenbox(pfad, *, up_axis: str = "Y"):\n'
#: Die erste Zeile im Rumpf von ``szenenbox`` nach der Achsenprüfung (genau einmal im Modul).
_ROHPUNKT = ('            f"up_axis={up_axis!r} ist keine Hochachse, die diese Box kennt (Y oder Z).")\n')

#: ``(Name, Art des Eingriffs, Text)``. «ende»: angehängt; «kopf»: Signatur von szenenbox
#: ersetzt; «rumpf»: im Rumpf von szenenbox nach der Achsenprüfung eingesetzt.
VERBOTENE_FORMEN = [
    ("G1 veraenderliches Standardargument", "kopf",
     'def szenenbox(pfad, *, up_axis: str = "Y", _merker={}):\n'),
    ("Standardargument list()", "kopf",
     'def szenenbox(pfad, *, up_axis: str = "Y", _merker=list()):\n'),
    ("Standardargument []", "kopf",
     'def szenenbox(pfad, *, up_axis: str = "Y", _merker=[]):\n'),
    ("G4 Klassenvariable, geschrieben aus der Funktion", "rumpf+ende",
     ("    _Gedaechtnis.n += 1\n", "\n\nclass _Gedaechtnis:\n    n = 0\n    letzte = None\n")),
    ("Klassenattribut ist eine Liste", "ende", "\n\nclass _Speicher:\n    letzte = []\n"),
    ("G5 Datei im Temp-Ordner", "rumpf",
     "    import os as _os, tempfile as _tf\n"
     "    Path(_tf.gettempdir()).joinpath('x').write_text(str(_os.getpid()))\n"),
    ("Modulvariable dict", "ende", "\n_CACHE = {}\n"),
    ("Modulvariable list", "ende", "\n_LETZTE = []\n"),
    ("Modulvariable set()", "ende", "\n_GESEHEN = set()\n"),
    ("Modulvariable dict() mit Annotation", "ende", "\n_MERKER: dict = dict()\n"),
    ("Modulvariable frozenset aus Liste", "ende", "\n_F = frozenset([[]])\n"),
    ("Modulvariable aus einem Aufruf", "ende", "\n_ZAEHLER = iter(range(10))\n"),
    ("global", "rumpf", "    global _X\n"),
    ("nonlocal", "ende", "\n\ndef _a():\n    x = 1\n\n    def _b():\n        nonlocal x\n        x = 2\n    return _b\n"),
    ("import pickle", "ende", "\nimport pickle\n"),
    ("import shelve", "ende", "\nimport shelve\n"),
    ("import os in der Funktion", "rumpf", "    import os\n"),
    ("import sys", "rumpf", "    import sys\n"),
    ("functools.lru_cache als Dekorator", "ende",
     "\nimport functools\n\n\n@functools.lru_cache(maxsize=None)\ndef _k(p):\n    return p\n"),
    ("from functools import cache", "ende", "\nfrom functools import cache\n"),
    ("Dekorator ohne Import", "ende", "\n\n@staticmethod\ndef _k(p):\n    return p\n"),
    ("open eingebaut", "rumpf", "    open(pfad).close()\n"),
    ("Pfad schreibend geoeffnet", "rumpf", "    Path(pfad).open(\"ab\")\n"),
    ("Pfad ohne Modus geoeffnet", "rumpf", "    Path(pfad).open()\n"),
    ("write_bytes", "rumpf", "    Path(pfad).write_bytes(b'')\n"),
    ("setattr am Funktionsobjekt", "rumpf", "    setattr(szenenbox, 'letzte', None)\n"),
    ("getattr am Funktionsobjekt", "rumpf", "    getattr(szenenbox, 'letzte', None)\n"),
    ("globals()", "rumpf", "    globals()['_L'] = 1\n"),
    ("vars()", "rumpf", "    vars(json)['_L'] = 1\n"),
    ("__dict__ eines Moduls", "rumpf", "    json.__dict__.setdefault('_L', [])\n"),
    ("__defaults__", "rumpf", "    _huelle.__defaults__\n"),
    ("Attribut eines Moduls geschrieben", "rumpf", "    math.letzte = 1\n"),
    ("Attribut der Fehlerklasse geschrieben", "rumpf", "    GlbError.letzte = 1\n"),
    ("unbekanntes Modulattribut", "rumpf", "    json.JSONDecoder\n"),
    ("unbekannte Methode setdefault", "rumpf", "    {}.setdefault(1, 2)\n"),
    ("Subskript eines Parameters geschrieben", "rumpf", "    pfad['x'] = 1\n"),
    ("Subskript einer Modulkonstante geschrieben", "rumpf", "    HOCHACHSEN[0] = 'Z'\n"),
    ("exec", "rumpf", "    exec('x = 1')\n"),
    ("eval", "rumpf", "    eval('1')\n"),
    ("__import__", "rumpf", "    __import__('os')\n"),
    ("Lambda mit veraenderlichem Standard", "rumpf", "    (lambda a, _m=[]: a)(1)\n"),
    ("Generator (yield)", "ende", "\n\ndef _g():\n    yield 1\n"),
    ("Zuweisungsausdruck", "rumpf", "    (_w := 1)\n"),
    ("Anweisung auf Modulebene", "ende", "\nprint('x')\n"),
    ("Zuweisung auf Modulebene in ein Subskript", "ende", "\nHOCHACHSEN[0] = 1\n"),
    ("async def", "ende", "\n\nasync def _a():\n    return 1\n"),
    ("Klasse mit Methode", "ende", "\n\nclass _K:\n    def m(self):\n        return 1\n"),
]


def _eingriff(original, art, text):
    if art == "ende":
        return original + text
    if art == "kopf":
        assert original.count(_ANKER) == 1
        return original.replace(_ANKER, text)
    if art == "rumpf":
        assert original.count(_ROHPUNKT) == 1
        return original.replace(_ROHPUNKT, _ROHPUNKT + text)
    if art == "rumpf+ende":
        rumpf, ende = text
        assert original.count(_ROHPUNKT) == 1
        return original.replace(_ROHPUNKT, _ROHPUNKT + rumpf) + ende
    raise AssertionError(art)


@pytest.mark.parametrize("name,art,text", VERBOTENE_FORMEN, ids=[v[0] for v in VERBOTENE_FORMEN])
def test_der_waechter_faengt_die_verbotene_form(name, art, text):
    original = QUELLE.read_text(encoding="utf-8")
    veraendert = _eingriff(original, art, text)
    compile(veraendert, "glbbox_veraendert.py", "exec")      # der Eingriff ist gültiges Python
    assert pruefe(veraendert), f"{name}: der Wächter sieht nichts"


def test_die_liste_der_verbotenen_formen_ist_ernst_gemeint():
    """Mindestens die vier Wege der Gegenlesung und alle Wege aus dem Auftrag stehen darin."""
    namen = " ".join(v[0] for v in VERBOTENE_FORMEN)
    for wort in ("G1", "G4", "G5", "global", "nonlocal", "pickle", "shelve", "os",
                 "lru_cache", "cache", "open", "Klassenattribut", "Modulvariable"):
        assert wort in namen, wort
    assert len(VERBOTENE_FORMEN) >= 40
