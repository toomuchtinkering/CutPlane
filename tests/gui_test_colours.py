# SPDX-License-Identifier: LGPL-2.1-or-later
"""The colours of the cut faces, read from the screen (run with tests/run_gui.sh).

A cut face must look the same whichever other parts are cut. Up to 0.3.0 every cut face got
a glow in the colour of the first cut part: blue beside yellow came out grey-green. Three
boxes are cut in several colour orders, with one plane and with two, and in 'One colour'.
Ends with "COLOUR TEST OK" or "COLOUR TEST FAILED".
"""
import os
import time
import traceback

failures = []
YELLOW, BLUE, GREY = (0.91, 0.77, 0.28), (0.36, 0.55, 0.82), (0.79, 0.80, 0.82)
NAME = {YELLOW: "yellow", BLUE: "blue", GREY: "grey"}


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
    import FreeCADGui as Gui
    from PySide import QtGui
    from freecad.CutPlane import reference, session as S

    doc = App.newDocument("Colours")
    boxes = []
    for i in range(3):
        b = doc.addObject("Part::Box", "Box%d" % i)
        b.Length = b.Width = b.Height = 20
        b.Placement.Base.x = 25 * i
        boxes.append(b)
    doc.recompute()
    pump()
    view = Gui.getDocument(doc.Name).mdiViewsOfType("Gui::View3DInventor")[0]
    w = view.graphicsView()
    while w is not None and not isinstance(w, QtGui.QMdiSubWindow):
        w = w.parentWidget()
    Gui.getMainWindow().findChild(QtGui.QMdiArea).setActiveSubWindow(w)
    pump()
    s = S.Session.open()
    s.show_panel(False)
    s.opts.hatch = s.opts.outline = False       # plain faces: every pixel is the fill
    s.opts.fill_mode = "part"
    front = reference.Reference(np.array((32.0, 10, 10)), np.array((0.0, -1, 0)), None, "", "")
    s.set_reference(front)
    s.view_normal()
    pump(60)                                    # the camera turns in an animation
    view.fitAll()
    pump()

    def paint(colours):
        for b, c in zip(boxes, colours):
            b.ViewObject.ShapeColor = c
        s.mark_dirty()

    def seen():
        """The colour in the middle of each cut face."""
        s._update_caps()
        view.redraw()
        pump()
        img = view.getViewer().grabFramebuffer()
        dpr = img.devicePixelRatio()
        r = []
        for i in range(3):
            x, y = s.gizmo.to_screen(np.array((25.0 * i + 6, 10, 5)))
            px = [img.pixelColor(int(x * dpr) + a, int(y * dpr) + b).getRgb()[:3]
                  for a in range(-6, 7, 3) for b in range(-6, 7, 3)]
            r.append(np.array(max(set(px), key=px.count)))
        return r

    def same(a, b):
        return int(np.abs(a - b).max()) <= 3

    orders = ((YELLOW, BLUE, GREY), (BLUE, YELLOW, GREY), (GREY, BLUE, YELLOW), (BLUE, BLUE, YELLOW))
    first = {}
    for order in orders:
        paint(order)
        faces = seen()
        out("  %s: %s" % (", ".join(NAME[c] for c in order), [tuple(int(v) for v in f) for f in faces]))
        for c, f in zip(order, faces):
            ref = first.setdefault(c, f)
            check(same(f, ref), "%s looks the same with %s first" % (NAME[c], NAME[order[0]]))
            # brighter or darker with the light, but the part's own hue
            hue = [QtGui.QColor.fromRgbF(*(float(v) for v in x)).hsvHueF() * 360 for x in (c, f / 255.0)]
            check(c is GREY or abs(hue[0] - hue[1]) < 6, "%s keeps its hue (%.0f, %.0f)" % (NAME[c], *hue))
    g = first[GREY]
    check(int(g.max() - g.min()) < 20, "grey stays grey (%s)" % (tuple(int(v) for v in g),))

    paint(orders[0])
    s.opts.fill_mode = "single"
    one = seen()
    check(same(one[0], one[1]) and same(one[0], one[2]), "'One colour' gives every cut face the same colour")
    s.opts.fill_mode = "part"
    check(all(same(f, first[c]) for c, f in zip(orders[0], seen())), "back to part colours")

    s.add_plane(reference.Reference(np.array((60.0, 10, 10)), np.array((1.0, 0, 0)), None, "", ""))
    s.set_active(0)
    pump()
    check(len(s.planes) == 2 and all(same(f, first[c]) for c, f in zip(orders[0], seen())),
          "the same colours with a second plane")
    s.close()


try:
    main()
except Exception:
    out(traceback.format_exc())
    failures.append("exception")
finally:
    out("COLOUR TEST " + ("OK" if not failures else "FAILED (%d): %s" % (len(failures), "; ".join(failures))))
    os._exit(0 if not failures else 1)
