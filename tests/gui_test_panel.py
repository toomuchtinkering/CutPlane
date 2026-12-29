# SPDX-License-Identifier: LGPL-2.1-or-later
"""Parts kept whole inside a container that moves, and labels with markup in the panel
(run with tests/run_gui.sh). Both went wrong up to 0.3.1:

* the copy of a part that is not cut was drawn again only when the sum of its matrix
  changed, so a container moved by (10, -10, 0) left it behind;
* the panel read object labels as rich text: "Shaft <2>" lost its end, and an <img> in a
  label made it open that file.

Ends with "PANEL TEST OK" or "PANEL TEST FAILED".
"""
import os
import time
import traceback

failures = []


def out(*a):
    os.write(1, (" ".join(str(x) for x in a) + "\n").encode())


def check(cond, what):
    out(("  ok   " if cond else "  FAIL ") + what)
    if not cond:
        failures.append(what)


def pump(n=8):
    from PySide import QtGui
    for _ in range(n):
        QtGui.QApplication.processEvents()
        time.sleep(0.01)


def main():
    import numpy as np
    import FreeCAD as App
    from PySide import QtCore, QtGui
    from freecad.CutPlane import reference as RF, report, session as S

    doc = App.newDocument("Panel")
    shaft = doc.addObject("Part::Box", "Shaft")
    cont = doc.addObject("App::Part", "Cont")
    inner = doc.addObject("Part::Box", "Inner")
    cont.addObject(inner)
    doc.recompute()
    pump()
    s = S.Session.open()
    s.exclude.append((doc.Name, inner.Name))
    s.mark_dirty()
    s._update_caps()

    def copy_at():
        g = s.renderer.excluded
        return [tuple(round(x, 6) + 0.0 for x in g.getChild(i).getChild(0).matrix.getValue().getValue()[3])[:3]
                for i in range(g.getNumChildren())]
    for to in ((0.0, 0.0, 0.0), (10.0, -10.0, 0.0), (0.0, 5.0, -5.0), (7.0, 0.0, 0.0)):
        cont.Placement.Base = App.Vector(*to)
        doc.recompute()
        pump(4)
        s._update_caps()
        check(copy_at() == [to], "a part kept whole is drawn where its container is: %s (%s)" % (to, copy_at()))

    def shown(lab):
        """The text of a QLabel as a reader sees it."""
        if lab.textFormat() == QtCore.Qt.PlainText:
            return lab.text()
        d = QtGui.QTextDocument()
        d.setHtml(lab.text())
        return d.toPlainText()
    pn = s.panel
    labels = (("plane's source", pn.ref_label), ("Only cut list", pn.include_label),
              ("Not cut list", pn.exclude_label), ("status line", pn.status))
    for what, lab in labels:                # Qt would guess, and show an escaped "&lt;" as it is
        check(lab.textFormat() != QtCore.Qt.AutoText, "the %s says whether it is rich text" % what)
    s.include[:] = [(doc.Name, shaft.Name), (doc.Name, inner.Name)]
    for name in ("Shaft <2>", 'A<br>B & <img src="/nowhere/x.png">'):
        shaft.Label = inner.Label = name
        s.mark_dirty()
        s._update_caps()
        name = inner.Label                  # FreeCAD may number the second of two equal labels
        pn.refresh_lists()
        s.set_reference(RF.from_selection(inner, "Face6", np.array((5.0, 5, 10)), np.array((0, 0, 1.0))))
        s._update_caps()
        s.status = "overlap: %s ↔ %s" % (name, name)
        pn.refresh_status()
        for what, lab in labels:
            check(name in shown(lab), "the %s shows the label %r as written (%r)" % (what, name, shown(lab)))

    # what an error report says comes from package.xml, read with FreeCAD's own reader
    version, url = report._package_info()
    meta = App.Metadata(os.path.join(os.path.dirname(S.__file__), "..", "..", "package.xml"))
    check(version == meta.Version and url.startswith("https://") and url.endswith("/issues"),
          "an error report has the version and the bug tracker (%s, %s)" % (version, url))
    s.close()


try:
    main()
except Exception:
    out(traceback.format_exc())
    failures.append("exception")
finally:
    out("PANEL TEST " + ("OK" if not failures else "FAILED (%d): %s" % (len(failures), "; ".join(failures))))
    os._exit(0 if not failures else 1)
