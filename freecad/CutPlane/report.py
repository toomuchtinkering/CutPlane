# SPDX-License-Identifier: LGPL-2.1-or-later
"""Error reports in the Report view.

An error in a mouse handler or in the update timer can come back on every mouse move:
a forum report showed "CutPlane handles: undefined curve type" once per move, and no
traceback to find it by. So the first time an error happens at one place in the code it
is printed in full, with what a bug report needs: the traceback, the versions of
CutPlane, FreeCAD, Python, numpy, shapely and the system, and where to report it. After
that it is only counted, and one line sums the repeats up once they have stopped for
QUIET seconds (or at flush).

An error is "the same" when it comes from the same caller (where), with the same type,
raised at the same line: its message may differ (numbers in it, say).

Nothing here needs FreeCAD or Qt at import: the unit tests give a Reporter their own
output, timer and clock.
"""

import os
import platform
import sys
import time
import traceback

QUIET = 2.0                         # seconds without a repeat that end a burst

_HERE = os.path.dirname(os.path.abspath(__file__))


def _package_info():
    """(version, bug tracker URL) from the addon's package.xml, or ("?", "")."""
    try:
        import xml.etree.ElementTree as ET
        root = ET.parse(os.path.join(_HERE, "..", "..", "package.xml")).getroot()
        ns = root.tag[:root.tag.index("}") + 1] if root.tag.startswith("{") else ""
        version = (root.findtext(ns + "version") or "?").strip()
        url = next(((u.text or "").strip() for u in root.iter(ns + "url") if u.get("type") == "bugtracker"), "")
        return version, url
    except Exception:
        return "?", ""


def versions():
    """One line: CutPlane, FreeCAD, Python, numpy, shapely and the system."""
    parts = ["CutPlane " + _package_info()[0]]
    try:
        import FreeCAD
        v = FreeCAD.Version()
        parts.append("FreeCAD " + ".".join(str(x) for x in v[:3] if str(x)))
    except Exception:
        pass
    parts.append("Python " + platform.python_version())
    for name in ("numpy", "shapely"):
        mod = sys.modules.get(name)
        if mod is None:
            try:
                mod = __import__(name)
            except Exception:
                mod = None
        parts.append("%s %s" % (name, getattr(mod, "__version__", "missing")))
    parts.append("%s %s" % (platform.system(), platform.machine()))
    return " · ".join(parts)


def _print_error(text):
    try:
        import FreeCAD
        FreeCAD.Console.PrintError(text)
    except Exception:
        sys.stderr.write(text)


def _qt_later(seconds, fn):
    from PySide import QtCore
    QtCore.QTimer.singleShot(int(seconds * 1000) + 1, fn)


class Reporter:
    def __init__(self, out=None, later=None, clock=time.monotonic, quiet=QUIET):
        self.out = out or _print_error              # text -> None
        self.later = later or _qt_later             # (seconds, fn) -> None: run fn later
        self.clock = clock
        self.quiet = quiet
        self.seen = {}                              # key -> _Entry

    def error(self, where, exc=None):
        """Report the exception being handled (or exc), from caller `where` ("handles",
        "update", ...). Call it in an except block; it never raises."""
        try:
            self._error(where, exc if exc is not None else sys.exc_info()[1])
        except Exception:
            pass

    def _error(self, where, exc):
        if exc is None:
            return
        frames = traceback.extract_tb(exc.__traceback__)
        place = (os.path.basename(frames[-1].filename), frames[-1].lineno) if frames else ("", 0)
        key = (where, type(exc).__name__, place)
        what = "%s: %s" % (type(exc).__name__, exc)
        e = self.seen.get(key)
        if e is None:
            self.seen[key] = _Entry(where, what)
            tb = "".join(traceback.format_exception(type(exc), exc, exc.__traceback__))
            url = _package_info()[1]
            self.out("CutPlane %s: %s\n%s%s\nRepeats of this error are counted, not printed.%s\n"
                     % (where, what, tb, versions(),
                        (" Please report it at %s with these lines." % url) if url else ""))
            return
        e.count += 1
        e.last = self.clock()
        if not e.pending:
            e.pending = True
            self.later(self.quiet, lambda: self._settle(key))

    def _settle(self, key):
        """A burst of repeats has been quiet for a while: sum it up; else wait more."""
        e = self.seen.get(key)
        if e is None or not e.pending:
            return
        idle = self.clock() - e.last
        if idle < self.quiet:
            self.later(self.quiet - idle, lambda: self._settle(key))
            return
        e.pending = False
        self._summary(e)

    def _summary(self, e):
        if e.count:
            self.out("CutPlane %s: the same error %d more time%s (%s)\n"
                     % (e.where, e.count, "" if e.count == 1 else "s", e.what))
            e.count = 0

    def flush(self):
        """Sum up every pending burst now (a section closing)."""
        for e in self.seen.values():
            e.pending = False
            self._summary(e)


class _Entry:
    __slots__ = ("where", "what", "count", "last", "pending")

    def __init__(self, where, what):
        self.where, self.what = where, what
        self.count, self.last, self.pending = 0, 0.0, False


_reporter = Reporter()


def error(where, exc=None):
    """Report the exception being handled (see Reporter.error)."""
    _reporter.error(where, exc)


def flush():
    _reporter.flush()
