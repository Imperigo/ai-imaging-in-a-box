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
* Seit A1235 (G-A1231 R2, W1 bis W6): ein Name gilt nur in dem Gültigkeitsbereich als
  gebunden, in dem er gebunden ist; das Binden eines eingebauten Namens oder eines
  Dunder-Namens ist selbst rot. Lesen (``open``, ``.open``, ``.read_bytes``, ``.read_text``)
  steht an genau einer Stelle, in ``lies_gltf_json``, an dem Namen aus ``Path(pfad)``;
  ``.read`` nur an dessen Griff. Damit ist auch ``/proc/self/…`` zu.

Der Wächter prüft sich selbst: jede verbotene Form, eingesetzt in den echten Quelltext, muss
ihn rot machen (``test_der_waechter_faengt_…``). Sonst wäre ein grüner Wächter nichts wert.
"""
from __future__ import annotations

import ast
import builtins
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
    "open", "suffix", "decode", "add_argument", "parse_args",
    "glb", "nur_huellbox", "up_axis", "__name__",
})

EINGEBAUTE = frozenset({
    "Exception", "OSError", "OverflowError", "SystemExit", "ValueError", "KeyError",
    "IndexError", "TypeError", "RecursionError", "__name__", "abs", "all", "any", "bool", "dict", "enumerate",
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
    # 7 · Eingebaute Namen (A1235, Rest A der G-A1231 R2): Ein Name gilt nur in dem
    #     Gültigkeitsbereich als gebunden, in dem er gebunden ist (W1: ``globals`` als
    #     Laufvariable einer Comprehension in ``_w1`` macht ``globals()`` in ``szenenbox`` nicht
    #     zu einem eigenen Namen). Was in keinem sichtbaren Bereich gebunden ist, ist ein
    #     eingebauter Name und muss auf der Liste stehen. Ausserdem ist das Binden eines
    #     eingebauten Namens oder eines Dunder-Namens selbst rot (W2 bis W4: ``vars``/``open``
    #     als Parametername).
    for bereich, name, knoten in _bindungen(baum):
        if name in ALLE_EINGEBAUTEN or (name.startswith("__") and name.endswith("__")):
            melde(knoten, f"bindet den eingebauten Namen {name} (in {bereich})")
    for name, knoten, bereich in _freie_namen(baum):
        if name not in EINGEBAUTE:
            melde(knoten, f"eingebauter Name {name} steht nicht auf der Liste (in {bereich})")

    # 8 · Lesen von Dateien (A1235): ``open``, ``.open``, ``.read_bytes``, ``.read_text`` nur an
    #     genau EINER Stelle, in ``lies_gltf_json``, an dem Namen aus ``<name> = Path(pfad)``
    #     (W4 bis W6: Temp-Datei, ``/proc/self/io``, ``/proc/self/environ``). ``.read`` nur am
    #     Griff dieser einen Stelle.
    for satz, knoten in _lese_befunde(baum):
        melde(knoten, satz)
    return befunde


#: Jeder Name des Moduls ``builtins``: wer einen davon bindet, verdeckt ihn (A1235).
ALLE_EINGEBAUTEN = frozenset(dir(builtins))

_BEREICHE = (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda, ast.ClassDef,
             ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp)


class _Bereich:
    """Ein Gültigkeitsbereich: Modul, Funktion, Lambda, Klasse oder Comprehension."""

    def __init__(self, knoten, eltern):
        self.knoten, self.eltern = knoten, eltern
        self.gebunden: dict[str, list] = {}
        self.gelesen: list = []
        self.klasse = isinstance(knoten, ast.ClassDef)

    def binde(self, name, knoten):
        self.gebunden.setdefault(name, []).append(knoten)

    def titel(self):
        k = self.knoten
        if isinstance(k, ast.Module):
            return "Modul"
        return f"{type(k).__name__} {getattr(k, 'name', '')} Zeile {k.lineno}".replace("  ", " ")

    def sieht(self, name) -> bool:
        """Wie Python auflöst: eigener Bereich, umschliessende Funktionen (nie eine Klasse
        ausser der eigenen), zuletzt das Modul."""
        b = self
        while b is not None:
            if (b is self or not b.klasse) and name in b.gebunden:
                return True
            b = b.eltern
        return False


def _bereiche(baum):
    """Alle Bereiche des Moduls, jeder mit seinen Bindungen und gelesenen Namen."""
    alle = []

    def neu(knoten, eltern):
        b = _Bereich(knoten, eltern)
        alle.append(b)
        return b

    def argumente(args, bereich):
        for a in args.posonlyargs + args.args + args.kwonlyargs + [args.vararg, args.kwarg]:
            if a is not None:
                bereich.binde(a.arg, a)

    def kopf_der_argumente(args, bereich):
        """Standardwerte und Annotationen werden im umschliessenden Bereich ausgewertet."""
        for d in list(args.defaults) + [d for d in args.kw_defaults if d is not None]:
            besuche(d, bereich)
        for a in args.posonlyargs + args.args + args.kwonlyargs + [args.vararg, args.kwarg]:
            if a is not None and a.annotation is not None:
                besuche(a.annotation, bereich)

    def besuche(k, b):
        if isinstance(k, (ast.FunctionDef, ast.AsyncFunctionDef)):
            b.binde(k.name, k)
            for d in k.decorator_list:
                besuche(d, b)
            kopf_der_argumente(k.args, b)
            if k.returns is not None:
                besuche(k.returns, b)
            innen = neu(k, b)
            argumente(k.args, innen)
            for s in k.body:
                besuche(s, innen)
        elif isinstance(k, ast.Lambda):
            kopf_der_argumente(k.args, b)
            innen = neu(k, b)
            argumente(k.args, innen)
            besuche(k.body, innen)
        elif isinstance(k, ast.ClassDef):
            b.binde(k.name, k)
            for d in k.decorator_list + k.bases + [kw.value for kw in k.keywords]:
                besuche(d, b)
            innen = neu(k, b)
            for s in k.body:
                besuche(s, innen)
        elif isinstance(k, (ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp)):
            besuche(k.generators[0].iter, b)              # das erste Iterable gehört aussen
            innen = neu(k, b)
            for i, g in enumerate(k.generators):
                besuche(g.target, innen)
                if i:
                    besuche(g.iter, innen)
                for bedingung in g.ifs:
                    besuche(bedingung, innen)
            for teil in ((k.key, k.value) if isinstance(k, ast.DictComp) else (k.elt,)):
                besuche(teil, innen)
        elif isinstance(k, ast.Name):
            if isinstance(k.ctx, ast.Load):
                b.gelesen.append(k)
            else:
                b.binde(k.id, k)
        elif isinstance(k, (ast.Import, ast.ImportFrom)):
            for a in k.names:
                b.binde(a.asname or a.name.split(".")[0], k)
        elif isinstance(k, ast.ExceptHandler):
            if k.name:
                b.binde(k.name, k)
            for kind in ast.iter_child_nodes(k):
                besuche(kind, b)
        else:
            for kind in ast.iter_child_nodes(k):
                besuche(kind, b)

    modul = neu(baum, None)
    for s in baum.body:
        besuche(s, modul)
    return alle


def _bindungen(baum):
    """``(Bereich, Name, Knoten)`` für jede Bindung eines Namens, in jedem Bereich."""
    for b in _bereiche(baum):
        for name, knoten in b.gebunden.items():
            for k in knoten:
                yield b.titel(), name, k


def _freie_namen(baum):
    """``(Name, Knoten, Bereich)`` jedes gelesenen Namens, den kein sichtbarer Bereich bindet."""
    for b in _bereiche(baum):
        for k in b.gelesen:
            if not b.sieht(k.id):
                yield k.id, k, b.titel()


#: Die Methoden, die eine Datei öffnen oder lesen. Erlaubt genau einmal, in ``lies_gltf_json``.
LESE_METHODEN = frozenset({"open", "read_bytes", "read_text"})


def _lese_befunde(baum):
    """Befunde zum Lesen von Dateien; leer heisst: genau eine Stelle liest, und sie liest ``pfad``."""
    stellen = [k for k in ast.walk(baum) if isinstance(k, ast.Attribute) and k.attr in LESE_METHODEN]
    if len(stellen) != 1:
        for k in stellen:
            yield (f"Lesen über .{k.attr}: erlaubt ist genau eine lesende Stelle im Modul, "
                   f"gefunden {len(stellen)}"), k
    lies = [s for s in baum.body if isinstance(s, ast.FunctionDef) and s.name == "lies_gltf_json"]
    bindungen_path = [n for _b, n, _k in _bindungen(baum) if n == "Path"]
    path_import = [s for s in baum.body if isinstance(s, ast.ImportFrom) and s.module == "pathlib"
                   and s.level == 0 and [(a.name, a.asname) for a in s.names] == [("Path", None)]]
    if len(bindungen_path) != 1 or len(path_import) != 1:
        yield "Path ist nicht genau einmal gebunden, und zwar als from pathlib import Path", baum
    if len(lies) != 1:
        yield "lies_gltf_json fehlt oder steht mehrfach auf Modulebene", baum
        return
    funktion = lies[0]
    innen = set(ast.walk(funktion))
    params = {a.arg for a in funktion.args.posonlyargs + funktion.args.args + funktion.args.kwonlyargs}
    gebunden: dict[str, list] = {}
    for k in ast.walk(funktion):
        if isinstance(k, ast.Name) and not isinstance(k.ctx, ast.Load):
            gebunden.setdefault(k.id, []).append(k)
        elif isinstance(k, ast.ExceptHandler) and k.name:
            gebunden.setdefault(k.name, []).append(k)
        elif isinstance(k, ast.arg) and k is not None and k not in funktion.args.args:
            gebunden.setdefault(k.arg, []).append(k)
    if "pfad" not in params or "pfad" in gebunden:
        yield "lies_gltf_json: 'pfad' ist kein Parameter oder wird umgebunden", funktion

    def aus_pfad(name) -> bool:
        """Der Name ist genau einmal gebunden, und zwar als ``name = Path(pfad)``."""
        if len(gebunden.get(name, ())) != 1:
            return False
        for s in ast.walk(funktion):
            if isinstance(s, ast.Assign) and len(s.targets) == 1 \
                    and isinstance(s.targets[0], ast.Name) and s.targets[0].id == name:
                v = s.value
                return (isinstance(v, ast.Call) and isinstance(v.func, ast.Name)
                        and v.func.id == "Path" and not v.keywords and len(v.args) == 1
                        and isinstance(v.args[0], ast.Name) and v.args[0].id == "pfad")
        return False

    griffe = set()
    for k in stellen:
        aufrufe = [c for c in ast.walk(funktion) if isinstance(c, ast.Call) and c.func is k]
        if k not in innen or not aufrufe:
            yield f"Lesen über .{k.attr} ausserhalb eines Aufrufs in lies_gltf_json", k
            continue
        if not (isinstance(k.value, ast.Name) and aus_pfad(k.value.id)):
            yield (f"Lesen über .{k.attr} an etwas, das nicht genau einmal als "
                   "Path(pfad) gebunden ist"), k
        if k.attr == "open":
            for w in ast.walk(funktion):
                if isinstance(w, ast.With):
                    for item in w.items:
                        if item.context_expr is aufrufe[0] and isinstance(item.optional_vars, ast.Name):
                            griffe.add(item.optional_vars.id)
    for name in list(griffe):
        if len(gebunden.get(name, ())) != 1:
            griffe.discard(name)
    for k in ast.walk(baum):
        if isinstance(k, ast.Attribute) and k.attr == "read":
            if k not in innen or not (isinstance(k.value, ast.Name) and k.value.id in griffe):
                yield ".read nur am Griff der einen lesenden Stelle in lies_gltf_json", k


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


#: A1235: die sechs Wege der G-A1231 R2 (``anhang/20261219-A1231-gegenlesen-r2/sab_w.py``),
#: dieselben Hilfsfunktionen und dieselben Zugriffe, als Formen. Dazu die eigenen Formen der
#: Bau-Sitzung. ``(Name, Art, Text, verlangte Befundwörter)``: jeder Befund, den die Form
#: auslösen MUSS, nicht nur irgendeiner, damit jede Regel für sich trägt.
_W_HILFEN = {
    "W1": "\n\ndef _w1():\n    return [0 for globals in ()]\n",
    "W2": "\n\ndef _w2(vars=None):\n    return vars\n",
    "W3": "\n\ndef _w3(vars=None):\n    return vars\n",
    "W4": "\n\ndef _w4(open=None):\n    return open\n",
    "W5": ('\n\ndef _w5_gelesen():\n    t = Path("/proc/self/io").read_bytes().decode()\n    n = 0\n'
           '    for c in t[7:]:\n        if c == "\\n":\n            break\n        n = n * 10 + int(c)\n'
           '    return n\n'),
    "W6": '\n\ndef _w6_alt():\n    return b"VISBOX_ALT=1" in Path("/proc/self/environ").read_bytes()\n',
}
#: Der Anker in ``lies_gltf_json`` (genau einmal im Modul).
_LIESPUNKT = "    p = Path(pfad)\n"

SCHATTEN_UND_LESEN = [
    ("W1 globals() ueber eine Laufvariable in einem anderen Bereich", "rumpf+ende",
     ('    g = globals()\n    g["_L"] = 1\n', _W_HILFEN["W1"]),
     ("bindet den eingebauten Namen globals", "eingebauter Name globals steht nicht")),
    ("W2 vars(szenenbox) ueber vars als Parametername", "rumpf+ende",
     ('    d = vars(szenenbox)\n    d["cache"] = 1\n', _W_HILFEN["W2"]),
     ("bindet den eingebauten Namen vars", "eingebauter Name vars steht nicht")),
    ("W3 vars(json)['__builtins__'] ueber vars als Parametername", "rumpf+ende",
     ('    b = vars(json)["__builtins__"]\n    b["_glb_l"] = 1\n', _W_HILFEN["W3"]),
     ("bindet den eingebauten Namen vars", "eingebauter Name vars steht nicht")),
    ("W4 print(file=open(...)) und Lesen einer Temp-Datei", "rumpf+ende",
     ('    print(json.dumps(1), file=open("/tmp/w4_glbbox_l.txt", "w"))\n'
      '    json.loads(Path("/tmp/w4_glbbox_l.txt").read_bytes())\n', _W_HILFEN["W4"]),
     ("bindet den eingebauten Namen open", "eingebauter Name open steht nicht", "Lesen über .read_bytes")),
    ("W5 /proc/self/io ohne Schattennamen", "rumpf+ende",
     ("    _w5_gelesen()\n", _W_HILFEN["W5"]), ("Lesen über .read_bytes",)),
    ("W6 /proc/self/environ ohne Schattennamen", "rumpf+ende",
     ("    _w6_alt()\n", _W_HILFEN["W6"]), ("Lesen über .read_bytes",)),
    # Eigene Formen der Bau-Sitzung (A1235, Fertig-Satz 3)
    ("Eigen 1 Schattenname in innerem Bereich: ein Lambda bindet getattr, szenenbox liest getattr", "rumpf",
     "    (lambda getattr=None: getattr)()\n    getattr(szenenbox, 'letzte', None)\n",
     ("bindet den eingebauten Namen getattr", "eingebauter Name getattr steht nicht")),
    ("Eigen 1b Schattenname in verschachtelter Funktion, gelesen in der aeusseren", "rumpf",
     "    def _innen(setattr):\n        return setattr\n    setattr(szenenbox, 'letzte', _innen)\n",
     ("bindet den eingebauten Namen setattr", "eingebauter Name setattr steht nicht")),
    ("Eigen 1c Schattenname im Klassenkoerper, gelesen in einer Funktion", "rumpf+ende",
     ("    vars(szenenbox)\n",
      "\n\nclass _K:\n    vars = 1\n"),
     ("bindet den eingebauten Namen vars", "eingebauter Name vars steht nicht")),
    ("Eigen 1d Dunder-Name gebunden", "ende", "\n__builtins__ = 1\n", ("bindet den eingebauten Namen __builtins__",)),
    ("Eigen 1e __builtins__ gelesen", "rumpf", "    __builtins__\n", ("eingebauter Name __builtins__ steht nicht",)),
    ("Eigen 2 Path.read_bytes(x) ueber die Klasse", "rumpf",
     '    Path.read_bytes(Path("/proc/self/io"))\n', ("Lesen über .read_bytes",)),
    ("Eigen 2b read_text am Pfad der gemessenen Datei, aber ausserhalb lies_gltf_json", "rumpf",
     "    Path(pfad).read_text()\n", ("Lesen über .read_text",)),
    ("Eigen 2c der Pfadname in lies_gltf_json umgebunden", "lies",
     '    p = Path(pfad)\n    p = Path("/proc/self/environ")\n', ("nicht genau einmal als Path(pfad)",)),
    ("Eigen 2d pfad in lies_gltf_json umgebunden", "lies",
     '    pfad = "/proc/self/environ"\n    p = Path(pfad)\n', ("'pfad' ist kein Parameter oder wird umgebunden",)),
    ("Eigen 2e zweiter Griff ueber .read eines fremden Objekts", "rumpf",
     "    json.loads(pfad.read())\n", (".read nur am Griff",)),
    ("Eigen 2f Path neu gebunden", "ende",
     "\n\ndef Path(x):\n    return x\n", ("Path ist nicht genau einmal gebunden",)),
]


def _eingriff(original, art, text):
    if art == "lies":
        assert original.count(_LIESPUNKT) == 1
        return original.replace(_LIESPUNKT, text)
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


@pytest.mark.parametrize("name,art,text,woerter", SCHATTEN_UND_LESEN,
                         ids=[v[0].split()[0] + " " + v[0].split()[1] for v in SCHATTEN_UND_LESEN])
def test_der_waechter_faengt_schattennamen_und_fremdes_lesen(name, art, text, woerter):
    """A1235: W1 bis W6 und die eigenen Formen; jede verlangte Regel schlägt für sich an."""
    original = QUELLE.read_text(encoding="utf-8")
    veraendert = _eingriff(original, art, text)
    compile(veraendert, "glbbox_veraendert.py", "exec")
    befunde = pruefe(veraendert)
    for wort in woerter:
        assert any(wort in b for b in befunde), f"{name}: kein Befund «{wort}» in {befunde}"


def test_die_w_formen_der_gegenlesung_stehen_alle_darin():
    namen = " ".join(v[0] for v in SCHATTEN_UND_LESEN)
    for wort in ("W1", "W2", "W3", "W4", "W5", "W6", "Eigen 1 ", "Eigen 2 "):
        assert wort in namen, wort


def test_der_echte_quelltext_liest_genau_an_einer_stelle():
    """Gegenstück: die erlaubte Form selbst ist grün, sonst prüfte Regel 8 nichts Echtes."""
    baum = ast.parse(QUELLE.read_text(encoding="utf-8"))
    stellen = [k for k in ast.walk(baum) if isinstance(k, ast.Attribute) and k.attr in LESE_METHODEN]
    assert len(stellen) == 1 and stellen[0].attr == "open"
    assert not list(_lese_befunde(baum))
