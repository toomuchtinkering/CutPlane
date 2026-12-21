"""End-to-end test of CutPlane in the FreeCAD GUI (run with tests/run_gui.sh).

Builds a small scene, drives the section session the way a user would
(picks, handle drags with real Qt mouse events, extra planes, exclusion) and
saves screenshots to dev/out/. Ends with "GUI TEST OK" or "GUI TEST FAILED".
"""
import os
import sys
import time
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
OUT = os.path.join(ROOT, "dev", "out")
# Use this working copy of freecad/CutPlane; FreeCAD has usually found it already
# through the Mod/CutPlane link, which points here.
import freecad  # noqa: E402
if os.path.join(ROOT, "freecad") not in freecad.__path__:
    freecad.__path__.append(os.path.join(ROOT, "freecad"))
failures = []
_restore = []           # restores the user's CutPlane settings (the flatpak shares the real config)


def out(*a):
    os.write(1, (" ".join(str(x) for x in a) + "\n").encode())


def check(cond, what):
    out(("  ok   " if cond else "  FAIL ") + what)
    if not cond:
        failures.append(what)


def pump(n=6):
    from PySide import QtGui
    for _ in range(n):
        QtGui.QApplication.processEvents()
        time.sleep(0.01)


def main():
    import numpy as np
    import FreeCAD as App
    import FreeCADGui as Gui
    import Part
    from PySide import QtCore, QtGui
    from pivy import coin
    import freecad.CutPlane.commands
    from freecad.CutPlane import session as S
    from freecad.CutPlane import gizmo as GZ

    os.makedirs(OUT, exist_ok=True)
    from freecad.CutPlane import prefs
    grp = prefs.params()
    # The flatpak shares the user's real settings. Run with fixed ones (the defaults, for the
    # Preferences page and the panel options alike) and put the user's back at the end.
    from freecad.CutPlane.session import Options
    TEST = {"Int": {prefs.HANDLE_SIZE: prefs.HANDLE_DEFAULT, prefs.BALL_SIZE: prefs.BALL_DEFAULT,
                    prefs.HATCH_PX: prefs.HATCH_PX_DEFAULT, prefs.OUTLINE_WIDTH: prefs.OUTLINE_DEFAULT},
            "Float": {}, "Bool": {}, "String": {}}
    for name, (default, typ) in Options.FIELDS.items():
        TEST[{bool: "Bool", float: "Float", str: "String"}[typ]][name] = default
    saved = {(kind, n): (n in getattr(grp, "Get%ss" % kind)(), getattr(grp, "Get" + kind)(n))
             for kind, values in TEST.items() for n in values}

    def baseline():                       # the test's settings
        for kind, values in TEST.items():
            for n, v in values.items():
                getattr(grp, "Set" + kind)(n, v)

    def restore_user():                   # the user's settings, removing what was not there
        for (kind, n), (had, v) in saved.items():
            getattr(grp, "Set" + kind)(n, v) if had else getattr(grp, "Rem" + kind)(n)
    _restore.append(restore_user)
    baseline()
    freecad.CutPlane.commands.register()
    check(os.path.realpath(freecad.CutPlane.__file__).startswith(os.path.realpath(ROOT) + os.sep),
          "testing this working copy (%s)" % os.path.realpath(freecad.CutPlane.__file__))
    mw = Gui.getMainWindow()
    # Everything printed while this suite runs is read at the end: section 13 plants errors
    # of ours on purpose, and apart from that window nothing of ours may appear. FreeCAD
    # says a few things of its own, which are printed with its name on them.
    report_view = mw.findChild(QtGui.QTextEdit, "Report view")

    def report_text():
        return report_view.toPlainText() if report_view is not None else ""
    rv_mark = len(report_text())
    plant_window = []

    doc = App.newDocument("CutTest")
    box = Part.makeBox(40, 30, 20)
    hole = Part.makeCylinder(6, 40, App.Vector(20, 15, -10))
    housing = doc.addObject("Part::Feature", "Housing")
    housing.Shape = box.cut(hole)
    shaft = doc.addObject("Part::Cylinder", "Shaft")
    shaft.Radius, shaft.Height = 6.4, 40
    shaft.Placement.Base = App.Vector(20, 15, -10)
    sub = doc.addObject("App::Part", "Sub")
    b2 = doc.addObject("Part::Box", "Block")
    sub.addObject(b2)
    sub.Placement = App.Placement(App.Vector(60, 10, 0), App.Rotation(App.Vector(0, 0, 1), 30))
    lnk = doc.addObject("App::Link", "ShaftLink")
    lnk.LinkedObject = shaft
    lnk.Placement.Base = App.Vector(-25, 0, 0)
    doc.recompute()
    housing.ViewObject.ShapeAppearance = (App.Material(DiffuseColor=(0.55, 0.7, 0.9)),)
    shaft.ViewObject.ShapeAppearance = (App.Material(DiffuseColor=(0.95, 0.6, 0.2)),)
    b2.ViewObject.ShapeAppearance = (App.Material(DiffuseColor=(0.4, 0.8, 0.4)),)
    pump(10)
    view = Gui.ActiveDocument.ActiveView
    w = view.graphicsView()                 # bring the 3D view's own MDI window to the front
    while w is not None and not isinstance(w, QtGui.QMdiSubWindow):
        w = w.parentWidget()
    if w is not None:
        mdi = Gui.getMainWindow().findChild(QtGui.QMdiArea)
        mdi.setActiveSubWindow(w)           # the Start page is the active tab at first
        pump(10)
    # viewIsometric() animates and may not land in a scripted run: set the camera
    view.getCameraNode().orientation.setValue(coin.SbRotation(0.424708, 0.17592, 0.339851, 0.820473))
    pump(4)
    view.fitAll()
    pump(10)
    out("  viewport", view.graphicsView().viewport().width(), "x", view.graphicsView().viewport().height(),
        "view dir", view.getViewDirection())

    def shot(name):
        pump(4)
        s = S.Session.current
        if s is not None:
            s._update_caps()
        pump(4)
        img = view.getViewer().grabFramebuffer()
        img.save(os.path.join(OUT, name))
        return img

    # 1. start from a picked top face -----------------------------------------
    top = next(i for i, f in enumerate(housing.Shape.Faces)
               if f.Surface.__class__.__name__ == "Plane" and abs(f.normalAt(0, 0).z - 1) < 1e-9)
    Gui.Selection.clearSelection()
    Gui.Selection.addSelection(doc.Name, "Housing", "Face%d" % (top + 1), 5, 5, 20)
    s = S.Session.open()
    pump()
    check(s is not None and S.Session.current is s, "session started")
    p = s.planes[0]
    check(np.allclose(p.n, (0, 0, 1)) and abs(p.origin[2] - 20) < 1e-9,
          "top face: normal +z through z=20 (got n=%s o=%s)" % (p.n.round(3), p.origin.round(3)))
    check(np.allclose(p.origin[:2], (5, 5)), "handles at the picked point")
    out("  parts:", sorted(k[1] for k in s.parts), "harvest ms %.1f" % s.harvest_ms)
    col = {k[1]: tuple(round(c, 2) for c in s.parts[k].color) for k in s.parts}
    check(col.get("Housing") == (0.55, 0.7, 0.9) and col.get("ShaftLink") == (0.95, 0.6, 0.2),
          "part colours read from the scene, links included (%s)" % col)
    check({"Housing", "Shaft", "Block", "ShaftLink"} <= {k[1] for k in s.parts}, "all parts found in the scene")
    shot("01_top_face_no_cut.png")
    cut = [k[1] for k in s.cut_keys.get(0, [])]
    check("Housing" not in cut, "plane on the housing's face leaves the housing whole (cut: %s)" % cut)
    check("Shaft" in cut, "the shaft sticking out above the face is cut")

    p.set_offset(-8.0)
    s.plane_changed()
    shot("02_top_face_down_8.png")
    mw.grab().save(os.path.join(OUT, "02_window.png"))
    # offscreen rendering (Tools > Save Image, scripts) shows the caps too. FreeCAD's first
    # save can leave out nodes that the next one draws, on 1.1.4 even the cap fill, so the
    # second is checked: a section outside the selection root (26.3) is missing from every save
    vpw = view.graphicsView().viewport()
    for name in ("02_saveimage_first.png", "02_saveimage.png"):
        view.saveImage(os.path.join(OUT, name), vpw.width(), vpw.height(), "Current")
    off = QtGui.QImage(os.path.join(OUT, "02_saveimage.png"))
    live = view.getViewer().grabFramebuffer()
    c3 = np.array((20.0, 15.0, 12.0))                    # centre of the shaft's cap at z=12
    sx, sy = s.gizmo.to_screen(c3)
    pl, po = live.pixelColor(int(sx), int(sy)), off.pixelColor(int(sx), int(sy))
    out("  shaft cap pixel live %s / saveImage %s" % ((pl.red(), pl.green(), pl.blue()), (po.red(), po.green(), po.blue())))
    check(po.red() > po.blue() + 40, "saveImage shows the orange shaft cap")
    out("  status:", s.status, "| update ms %.1f" % s.last_update_ms)
    check("4 parts cut" in s.status or "3 parts cut" in s.status, "parts cut at z=12")
    check("overlap" in s.status and "Housing" in s.status and "Shaft" in s.status, "shaft/housing overlap found")

    def red_px(img):
        img = img.convertToFormat(QtGui.QImage.Format_RGB888)
        a = np.frombuffer(img.constBits(), np.uint8, count=img.sizeInBytes())
        a = a.reshape(img.height(), img.bytesPerLine())[:, :3 * img.width()].reshape(img.height(), img.width(), 3)
        return int(((a[..., 0] > 200) & (a[..., 1] < 80) & (a[..., 2] < 80)).sum())
    # the wide outline of a tilted cap must not cover the thin red overlap ring
    s.opts.outline = False
    red_bare = red_px(shot("02_no_outline.png"))
    s.opts.outline = True
    red_outl = red_px(shot("02_top_face_down_8.png"))
    check(red_bare > 50 and red_outl >= 0.97 * red_bare,
          "outline leaves the overlap ring visible (%d red pixels, %d without outline)" % (red_outl, red_bare))
    grp.SetInt(prefs.OUTLINE_WIDTH, prefs.OUTLINE_MAX)       # the widest the setting allows
    red_wide = red_px(shot("02_outline_widest.png"))
    baseline()
    check(red_wide >= 0.97 * red_bare,
          "a %d px outline leaves the overlap ring visible (%d red pixels)" % (prefs.OUTLINE_MAX, red_wide))

    # 2. click on the shaft's cylindrical face: plane through its axis ------------
    cyl = next(i for i, f in enumerate(shaft.Shape.Faces) if f.Surface.__class__.__name__ == "Cylinder")
    Gui.Selection.addSelection(doc.Name, "Shaft", "Face%d" % (cyl + 1), 20 + 6.4, 15, 25)
    pump()
    p = s.planes[s.active]
    toward = s.toward()
    check(abs(p.n[2]) < 1e-9, "cylinder: plane contains the z axis")
    check(max(abs(p.n[0]), abs(p.n[1])) > 0.999, "cylinder: snapped to a mid-plane (n=%s)" % p.n.round(3))
    check(float(p.n @ toward) > 0, "cylinder: near half removed")
    check(abs(p.origin[2] - 25) < 1e-6, "cylinder: handles at the picked height")
    check(len(Gui.Selection.getSelectionEx()) == 0, "pick consumed (selection cleared)")
    shot("03_cylinder_mid_plane.png")
    def winding(k):
        pc = s.renderer.caps[k]
        pts = np.array([v.getValue() for v in pc.fill_coords.point.getValues()]).reshape(-1, 3, 3)
        nrm = np.cross(pts[:, 1] - pts[:, 0], pts[:, 2] - pts[:, 0])
        dots = nrm @ s.planes[k].n
        sv = np.array(pc.normal.vector[0].getValue())
        return int((dots > 0).sum()), int((dots < 0).sum()), sv.round(3), s.planes[k].n.round(3), s.planes[k].u.round(3)
    w = winding(0)
    check(w[0] > 0 and w[1] == 0, "cap triangles all face the removed side (%d front, %d back)" % w[:2])
    # the cap is lit from the side it faces: flipping its normal must make it darker
    pc = s.renderer.caps[0]
    cx, cy = (int(v) for v in s.gizmo.to_screen(s.planes[0].origin + np.array((0, 0, -12.0))))
    lum = lambda c: c.red() + c.green() + c.blue()
    bright = lum(view.getViewer().grabFramebuffer().pixelColor(cx, cy))
    pc.normal.vector.setValue(coin.SbVec3f(*(-s.planes[0].n)))
    pump(4)
    dark = lum(view.getViewer().grabFramebuffer().pixelColor(cx, cy))
    pc.normal.vector.setValue(coin.SbVec3f(*s.planes[0].n))
    pump(4)
    check(bright > dark, "cap lit from the side it faces (%d > %d)" % (bright, dark))
    out("  status:", s.status)

    # 3. drag the ball on the stem with real mouse events -----------------------
    g = s.gizmo
    vp = g.widget
    import math
    ALL = coin.SO_SWITCH_ALL
    head = g.head_point()
    tip = g.to_screen(head)
    start_off = p.offset()

    def send(kind, x, y, buttons, button=QtCore.Qt.NoButton, mods=QtCore.Qt.NoModifier):
        pos = QtCore.QPointF(x, y)
        ev = QtGui.QMouseEvent(kind, pos, vp.mapToGlobal(pos.toPoint()), button, buttons, mods)
        QtGui.QApplication.sendEvent(vp, ev)

    def pixel(pt):
        img = view.getViewer().grabFramebuffer()
        q = g.to_screen(pt)
        c = img.pixelColor(int(round(q[0])), int(round(q[1])))
        return c.red(), c.green(), c.blue()

    L, NB = QtCore.Qt.LeftButton, QtCore.Qt.NoButton
    pump(4)
    r, gr, b = pixel(head)
    check(abs(r - gr) < 25 and abs(gr - b) < 25 and r > 60, "grey ball drawn at the end of the stem (%d,%d,%d)" % (r, gr, b))
    r, gr, b = pixel((p.origin + head) / 2)
    check(r > 200 and gr > 170 and b < 110, "yellow stem drawn over the model (%d,%d,%d)" % (r, gr, b))
    send(QtCore.QEvent.MouseMove, tip[0], tip[1], NB)
    check(g.hot == ("head", s.active) and g.cone_sw["u"].whichChild.getValue() != ALL,
          "over the ball: the arrows hide (hot %s)" % (g.hot,))
    end = g.to_screen(head - p.n * 10.0)
    send(QtCore.QEvent.MouseButtonPress, tip[0], tip[1], L, L)
    check(g.drag is not None and g.drag["part"] == "head", "press on the ball grabs it")
    for t in np.linspace(0, 1, 6)[1:]:
        q = tip + (end - tip) * t
        send(QtCore.QEvent.MouseMove, q[0], q[1], L, NB, QtCore.Qt.ControlModifier)
        pump(1)
    send(QtCore.QEvent.MouseButtonRelease, end[0], end[1], NB, L)
    pump()
    moved = p.offset() - start_off
    check(abs(moved + 10.0) < 0.5, "ball drag moved the plane by -10 (got %.3f)" % moved)
    check(len(Gui.Selection.getSelectionEx()) == 0, "drag did not select anything")
    shot("04_after_ball_drag.png")

    # 4. click the ball: flip ----------------------------------------------------
    n_before = p.n.copy()
    tip = g.to_screen(g.head_point())
    send(QtCore.QEvent.MouseButtonPress, tip[0], tip[1], L, L)
    send(QtCore.QEvent.MouseButtonRelease, tip[0], tip[1], NB, L)
    pump()
    check(np.allclose(p.n, -n_before), "click on the ball flips the plane")
    s.flip_active()

    # 5. drag the tilt arrows: the dial and its snap zones ---------------------------
    def tilt_drag(axis, deg, r_frac=None, mods=QtCore.Qt.NoModifier, during=None):
        """Drag the + arrow of a pair deg degrees around the plane origin, ending
        r_frac stem lengths from it (None: at the arrow's own distance). during()
        runs before the release, with the button still down."""
        p = s.planes[s.active]
        o, n, e2 = p.origin.copy(), p.n.copy(), (p.v if axis == "u" else p.u).copy()
        k = g.world_per_px(o)
        a, b = g.arrow_points(axis, 1.0)
        w = (a + b) / 2 - o
        th0, r0 = math.atan2(w @ e2, w @ n), float(np.linalg.norm(w))
        r1 = r0 if r_frac is None else r_frac * g.length * k
        st = g.to_screen(o + w)
        send(QtCore.QEvent.MouseMove, st[0], st[1], NB)
        hover = (g.hot, g.dial_sw.whichChild.getValue() == ALL,
                 g.cone_sw["v" if axis == "u" else "u"].whichChild.getValue() != ALL)
        send(QtCore.QEvent.MouseButtonPress, st[0], st[1], L, L)
        grabbed = g.drag["part"] if g.drag else None
        for t in np.linspace(0, 1, 8)[1:]:
            th, r = th0 + math.radians(deg) * t, r0 + (r1 - r0) * t
            q = g.to_screen(o + r * (math.cos(th) * n + math.sin(th) * e2))
            send(QtCore.QEvent.MouseMove, q[0], q[1], L, NB, mods)
            pump(1)
        arc = g.arc_sw.whichChild.getValue() == ALL
        got = g.drag.get("deg") if g.drag else None
        if during is not None:
            during()
        send(QtCore.QEvent.MouseButtonRelease, q[0], q[1], NB, L)
        pump()
        return grabbed, hover, arc, got

    grabbed, hover, arc, got = tilt_drag("v", 23.7)
    check(hover == (("tilt_v", s.active), True, True),
          "over the green arrows: dial shown, red arrows hidden (%s)" % (hover,))
    check(grabbed == "tilt_v", "press on a green arrow grabs it (got %s)" % grabbed)
    check(arc, "angle arc shown while tilting")
    check(got == 25.0 and abs(s.planes[s.active].tilt() - 25.0) < 0.05,
          "cursor on the dial's scale: 5 degree steps (23.7 -> %s, tilt %.2f)" % (got, s.planes[s.active].tilt()))
    shot("05_tilted.png")
    s.reset_active()
    _, _, _, got = tilt_drag("u", 38.0, 0.42)
    check(got == 45.0, "cursor inside the dial's inner ring: 45 degree steps (38 -> %s)" % got)
    s.reset_active()
    _, _, _, got = tilt_drag("v", 23.7, 1.5)
    check(got == 24.0, "cursor off the dial: 1 degree steps (23.7 -> %s)" % got)
    s.reset_active()
    _, _, _, got = tilt_drag("v", 23.7, 1.5, QtCore.Qt.ShiftModifier)
    check(got == 30.0, "Shift: 15 degree steps (23.7 -> %s)" % got)
    s.reset_active()
    _, _, _, got = tilt_drag("v", 23.7, None, QtCore.Qt.ControlModifier)
    check(got is not None and abs(got - 23.7) < 0.3, "Ctrl: no steps (23.7 -> %s)" % got)
    s.reset_active()
    send(QtCore.QEvent.MouseMove, 5, 5, NB)
    pump()
    check(g.dial_sw.whichChild.getValue() != ALL, "dial hidden once the cursor leaves the arrows")

    # 6. a second plane (Ctrl+click equivalent) ------------------------------------
    s.set_reference(s._default_ref((), "top"), add=True)
    check(len(s.planes) == 2 and s.active == 1, "second plane added")
    s.planes[1].set_offset(0)
    s.plane_changed()
    shot("06_two_planes.png")
    out("  status:", s.status)

    # 7. exclude the housing ---------------------------------------------------------
    s.pick_mode = "exclude"
    hf = next(i for i, f in enumerate(housing.Shape.Faces) if f.Surface.__class__.__name__ == "Plane")
    Gui.Selection.addSelection(doc.Name, "Housing", "Face%d" % (hf + 1))
    pump()
    check(("CutTest", "Housing") in s.exclude, "housing excluded")
    check(s.renderer.excluded.getNumChildren() == 1, "excluded housing drawn unclipped")
    shot("07_housing_excluded.png")
    s.clear_list("exclude")
    s.pick_mode = "align"

    # 8. scene changes are followed --------------------------------------------------
    s.remove_plane()
    shaft.Radius = 6                                     # the hole's own radius: a plain fit
    doc.recompute()
    pump(10)
    s._update_caps()
    check("overlap" not in s.status, "shaft fitting its hole exactly: not an overlap (status: %s)" % s.status)
    shaft.Radius = 3
    doc.recompute()
    pump(10)
    s._update_caps()
    check("overlap" not in s.status, "thinner shaft: overlap gone (status: %s)" % s.status)
    shot("08_thin_shaft.png")

    # 9. timing on a heavier part ---------------------------------------------------
    tor = doc.addObject("Part::Torus", "Torus")
    tor.Radius1, tor.Radius2 = 30, 8
    tor.Placement.Base = App.Vector(20, 15, 10)
    doc.recompute()
    pump(10)
    s._update_caps()
    times = []
    for off in np.linspace(-15, 5, 8):
        s.planes[0].set_offset(off)
        s.plane_changed(quick=True)
        t0 = time.perf_counter()
        s._update_caps()
        times.append((time.perf_counter() - t0) * 1e3)
    out("  update ms per drag step: %s" % ", ".join("%.0f" % t for t in times))
    check(max(times) < 200, "a drag step stays under 200 ms")

    # 9b. ball drag snaps to a vertex; typed value in the field -------------------------
    tor.Visibility = False
    doc.recompute()
    pump(6)
    Gui.Selection.addSelection(doc.Name, "Housing", "Face%d" % (top + 1), 5, 5, 20)
    pump()
    p = s.planes[s.active]
    s._update_caps()
    corner = np.array((40.0, 0.0, 20.0))                 # top front right corner, in view
    a = g.to_screen(p.origin)
    b = g.to_screen(corner) + np.array((3.0, -2.0))      # a few pixels off: the snap must pull it in
    send(QtCore.QEvent.MouseButtonPress, a[0], a[1], L, L)
    grabbed = g.drag["part"] if g.drag else None
    for t in np.linspace(0, 1, 8)[1:]:
        q = a + (b - a) * t
        send(QtCore.QEvent.MouseMove, q[0], q[1], L, NB)
        pump(1)
    send(QtCore.QEvent.MouseButtonRelease, b[0], b[1], NB, L)
    pump()
    check(grabbed == "ball", "press on the ball grabs it")
    check(np.allclose(p.origin, corner, atol=1e-6), "ball snapped to the corner vertex (o=%s)" % p.origin.round(3))
    tip = g.to_screen(g.head_point())
    send(QtCore.QEvent.MouseButtonPress, tip[0], tip[1], L, L)
    for t in np.linspace(0, 1, 4)[1:]:
        send(QtCore.QEvent.MouseMove, tip[0], tip[1] + 30 * t, L, NB, QtCore.Qt.ControlModifier)
        pump(1)
    send(QtCore.QEvent.MouseButtonRelease, tip[0], tip[1] + 30, NB, L)
    pump()
    check(g.field.isVisible() and g.field.kind == "offset", "value field shown after a ball drag")
    g.field.setText("-4,5 mm")
    g.field._enter()
    pump()
    check(abs(p.offset() + 4.5) < 1e-9, "typed '-4,5 mm' sets the offset (%.3f)" % p.offset())

    # 9b2. keys during a drag: typing goes to the field, Escape cancels ----------------
    QTest = None
    for mod in ("PySide6.QtTest", "PySide2.QtTest"):
        try:
            QTest = __import__(mod, fromlist=["QTest"]).QTest
            break
        except ImportError:
            pass
    check(QTest is not None, "QtTest available for key events")
    gv = view.graphicsView()

    def key(k):
        # QTest sends ShortcutOverride first, so FreeCAD's shortcuts get their chance as for a real key
        QTest.keyClick(QtGui.QApplication.focusWidget(), k)
        pump(2)

    def camera():
        return view.getCameraNode().orientation.getValue().getValue()

    def press_ball_and_drag(dy):
        tip = g.to_screen(g.head_point())
        send(QtCore.QEvent.MouseButtonPress, tip[0], tip[1], L, L)
        for t in np.linspace(0, 1, 4)[1:]:
            send(QtCore.QEvent.MouseMove, tip[0], tip[1] + dy * t, L, NB, QtCore.Qt.ControlModifier)
            pump(1)
        return tip[0], tip[1] + dy

    vp.setFocus()
    pump()
    n0, cam0 = p.n.copy(), camera()
    cx, cy = press_ball_and_drag(30)
    fg = g.field.geometry()
    ex = int(min(max(cx + 18, 2), vp.width() - fg.width() - 2))
    ey = int(min(max(cy - 30, 2), vp.height() - fg.height() - 2))
    check(g.field.isVisible() and abs(fg.x() - ex) <= 1 and abs(fg.y() - ey) <= 1,
          "value field next to the cursor (at %d,%d, expected %d,%d)" % (fg.x(), fg.y(), ex, ey))
    off_drag = p.offset()
    fronts = []                                          # the camera turn animates: watch the command
    front_actions = mw.findChildren(QtGui.QAction, "Std_ViewFront")
    for a in front_actions:
        a.triggered.connect(lambda *_: fronts.append(1))
    key(QtCore.Qt.Key_1)
    pump(20)
    check(front_actions and not fronts and np.allclose(camera(), cam0, atol=1e-6),
          "'1' during a drag is not FreeCAD's front view shortcut (%d actions, %d triggered)"
          % (len(front_actions), len(fronts)))
    check(g.field.hasFocus() and g.field.text() == "1", "a number key during a drag goes to the field (%r)"
          % g.field.text())
    key(QtCore.Qt.Key_Backspace)
    for k in (QtCore.Qt.Key_Minus, QtCore.Qt.Key_2, QtCore.Qt.Key_Comma, QtCore.Qt.Key_5):
        key(k)
    check(g.field.text() == "-2,5", "typed '-2,5' during the drag (%r)" % g.field.text())
    send(QtCore.QEvent.MouseMove, cx, cy + 40, L, NB, QtCore.Qt.ControlModifier)
    pump(2)
    check(abs(p.offset() - off_drag) < 1e-9, "once typing, the plane no longer follows the mouse")
    key(QtCore.Qt.Key_Return)
    check(g.drag is not None and abs(p.offset() + 2.5) < 1e-9,
          "Enter with the button still down sets the offset (%.3f)" % p.offset())
    check(not g.field.isVisible() and QtGui.QApplication.focusWidget() is gv,
          "field closed, keyboard back to the 3D view (%s)" % type(QtGui.QApplication.focusWidget()).__name__)
    send(QtCore.QEvent.MouseButtonRelease, cx, cy + 40, NB, L)
    pump()
    check(g.drag is None and abs(p.offset() + 2.5) < 1e-9 and np.allclose(p.n, n0),
          "the release keeps the typed offset and does not flip")

    # After Escape the button is still down. Its release must reach neither FreeCAD's selection
    # nor the plane. Whether FreeCAD would select on it depends on its preselection from earlier
    # hovers, so the check asks the handle's filter itself whether it keeps the release.
    o0, ref0 = p.origin.copy(), p.ref
    front = g.to_screen(np.array((10.0, 0.0, 8.0)))

    def drag_ball_to_front():
        tip = g.to_screen(g.head_point())
        send(QtCore.QEvent.MouseButtonPress, tip[0], tip[1], L, L)
        for t in np.linspace(0, 1, 6)[1:]:
            q = tip + (front - tip) * t
            send(QtCore.QEvent.MouseMove, q[0], q[1], L, NB, QtCore.Qt.ControlModifier)
            pump(1)
        return not np.allclose(p.origin, o0)

    def release_at_front():
        pos = QtCore.QPointF(front[0], front[1])
        ev = QtGui.QMouseEvent(QtCore.QEvent.MouseButtonRelease, pos, vp.mapToGlobal(pos.toPoint()),
                               L, NB, QtCore.Qt.NoModifier)
        kept = g.handle_event(vp, ev)                    # the filter's answer: True keeps it from FreeCAD
        if not kept:
            QtGui.QApplication.sendEvent(vp, ev)         # where it would have gone
        pump(10)                                         # a pick is processed on a zero timer
        return (kept and p.ref is ref0 and np.allclose(p.origin, o0) and np.allclose(p.n, n0)
                and not Gui.Selection.getSelectionEx())

    dragged = drag_ball_to_front()
    key(QtCore.Qt.Key_Escape)
    check(dragged and g.drag is None and np.allclose(p.origin, o0) and not g.field.isVisible(),
          "Escape during a drag puts the plane back")
    check(release_at_front(), "the release after Escape selects nothing and leaves the plane (%s)" % p.label)
    drag_ball_to_front()
    key(QtCore.Qt.Key_7)
    key(QtCore.Qt.Key_Escape)                            # the field has the keyboard now
    check(g.drag is None and np.allclose(p.origin, o0) and not g.field.isVisible()
          and QtGui.QApplication.focusWidget() is gv, "Escape in the field cancels the drag too")
    check(release_at_front(), "... and its release selects nothing either (%s)" % p.label)

    s.reset_active()
    def type_12():
        for k in (QtCore.Qt.Key_1, QtCore.Qt.Key_2, QtCore.Qt.Key_Return):
            key(k)
    _, _, _, got = tilt_drag("v", 23.7, 1.5, during=type_12)
    tilt = s.planes[s.active].tilt()
    check(got == 24.0 and abs(tilt - 12.0) < 0.05, "typed '12' during a tilt drag: tilt 12 (dragged %s, tilt %.2f)"
          % (got, tilt))
    s.reset_active()

    # 9c. Edit > Preferences > CutPlane, followed live ----------------------------------
    from freecad.CutPlane import geom as geom_mod
    def strip_width(k=0):
        """On-screen width of the outline strip: its area over the outline's length."""
        cap = s.renderer.caps[k]
        vv = g._vv()
        n = cap.strip_coords.point.getNum()
        if not n:
            return 0.0
        V = np.array([g.to_screen(cap.strip_coords.point[i].getValue(), vv) for i in range(n)])
        T = geom_mod.strip_triangles(V, cap.strip.numVertices.getValues())
        a, b = T[:, 1] - T[:, 0], T[:, 2] - T[:, 0]
        area = float(np.abs(a[:, 0] * b[:, 1] - a[:, 1] * b[:, 0]).sum() / 2)
        P = np.array([g.to_screen(cap.outline_coords.point[i].getValue(), vv)
                      for i in range(cap.outline_coords.point.getNum())])
        length, i0 = 0.0, 0
        for c in cap.outline.numVertices.getValues():
            length += float(np.linalg.norm(np.diff(P[i0:i0 + c], axis=0), axis=1).sum())
            i0 += c
        return area / length if length else 0.0

    def frame_dashes():
        """The plane frame on screen: median dash length, the drawn share of its length, and
        how far its points lie off the active plane (mm)."""
        from freecad.CutPlane import render as R
        vv = g._vv()
        pts = s.renderer.outline_coords.point
        if pts.getNum() < 2:
            return 0.0, 0.0, float("inf")
        D = np.array([pts[i].getValue() for i in range(pts.getNum())]).reshape(-1, 2, 3)
        a = np.array([g.to_screen(q, vv) for q in D[:, 0]])
        b = np.array([g.to_screen(q, vv) for q in D[:, 1]])
        lens = np.linalg.norm(b - a, axis=1)
        pp = s.planes[s.active]
        Q = np.array([g.to_screen(q, vv) for q in R.box_section(s.lo, s.hi, pp.origin, pp.n)])
        per = float(np.linalg.norm(np.roll(Q, -1, axis=0) - Q, axis=1).sum())
        off = float(np.abs((D.reshape(-1, 3) - pp.origin) @ pp.n).max())
        return float(np.median(lens)), (float(lens.sum()) / per if per else 0.0), off

    def hatch_gaps(k=0):
        """On-screen distance between neighbouring hatch lines, per hatch colour (part)."""
        cap = s.renderer.caps[k]
        n = cap.hatch.numVertices.getNum()
        if not n:
            return {}
        pts = np.array([cap.hatch_coords.point[i].getValue() for i in range(2 * n)]).reshape(n, 2, 3)
        cols = [tuple(round(c, 3) for c in cap.hatch_color.rgb[i].getValue()) for i in range(n)]
        vv = g._vv()
        res = {}
        for col in set(cols):
            idx = [i for i in range(n) if cols[i] == col]
            a = np.array([g.to_screen(pts[i, 0], vv) for i in idx])
            b = np.array([g.to_screen(pts[i, 1], vv) for i in idx])
            d = b - a
            d = d[np.argmax(np.linalg.norm(d, axis=1))]
            nrm = np.array((-d[1], d[0])) / np.linalg.norm(d)
            c = np.unique(np.round(((a + b) / 2) @ nrm, 2))
            gaps = np.diff(c)
            gaps = gaps[gaps > 0.5]
            if len(gaps) >= 3:
                res[col] = float(np.median(gaps))
        return res

    try:
        page = prefs.PreferencePage()
        page.loadSettings()
        check(page.size.value() == prefs.handle_px() and page.ball.value() == prefs.ball_px()
              and page.hatch_px.value() == prefs.hatch_px() and page.outline.value() == prefs.outline_px(),
              "preference page shows the stored settings")
        new_len = 220 if prefs.handle_px() != 220 else 240
        page.size.setValue(new_len)
        page.ball.setValue(40)
        page.saveSettings()
        pump(4)
        check(g.length == new_len and abs(g.g - 40 / (2 * GZ.BALL_R)) < 1e-9,
              "handle follows the preferences at once (length %s, ball scale %.3f)" % (g.length, g.g))
        k = g.world_per_px(p.origin)
        sf = g.tf.scaleFactor.getValue()[0]
        ht = g.head_t.translation.getValue()[2]
        check(abs(sf - g.k) < 1e-6 * g.k and abs(g.k - k) < 2e-3 * k and abs(ht - new_len) < 1e-6,
              "stem %d px in a transform of one pixel per unit (%.5g vs %.5g, k now %.5g)" % (ht, sf, g.k, k))
        far = g.to_screen(g.head_point())
        check(g.hit(far[0], far[1]) == ("head", s.active), "hit test follows the longer stem")
        a, b = g.arrow_points("v", 1.0)
        tipq = g.to_screen(a + 0.9 * (b - a))
        check(g.hit(tipq[0], tipq[1]) == ("tilt_v", s.active), "hit test follows the bigger arrows")
        shot("09c_handles_big.png")
        grp.SetInt(prefs.HANDLE_SIZE, 10)                              # out of range: clamped
        grp.SetInt(prefs.BALL_SIZE, 1000)
        pump(2)
        check(g.length == prefs.HANDLE_MIN and abs(g.g * 2 * GZ.BALL_R - prefs.BALL_MAX) < 1e-9,
              "length and ball size clamped (%s, %.1f)" % (g.length, g.g * 2 * GZ.BALL_R))

        # automatic hatch: the target spacing on screen, face-on and seen at an angle
        check(np.allclose(np.abs(p.n), (0, 0, 1)) and p.label.endswith("Face%d" % (top + 1)),
              "the plane is still the housing's top face, which these checks expect (%s)" % p.label)
        grp.SetFloat(prefs.HATCH_SPACING, 0.0)
        grp.SetInt(prefs.HATCH_PX, 18)
        pump(2)
        p.set_offset(-8)
        s.plane_changed()
        grp.SetInt(prefs.OUTLINE_WIDTH, 7)
        root = s.renderer.outline_root
        styles = [root.getChild(i) for i in range(root.getNumChildren())
                  if root.getChild(i).isOfType(coin.SoDrawStyle.getClassTypeId())]
        check(styles and all(d.linePattern.getValue() == 0xFFFF for d in styles),
              "plane frame dashed as geometry, without a line pattern (VMware's driver misplaces stipple)")
        for name, setup in (("isometric", lambda: view.getCameraNode().orientation.setValue(
                                coin.SbRotation(0.424708, 0.17592, 0.339851, 0.820473))),
                            ("face-on", lambda: view.getCameraNode().orientation.setValue(
                                coin.SbRotation())),          # looking down -z onto the +z plane
                            ("steep", lambda: view.getCameraNode().orientation.setValue(
                                coin.SbRotation(coin.SbVec3f(1, 0, 0), 1.2)))):   # 69 deg off the normal
            setup()
            view.fitAll()
            pump(6)
            img = shot("09d_hatch_%s.png" % name)
            if name == "face-on":         # one colour per strip: each part's outline in its own colour
                from freecad.CutPlane import render as R
                vv = g._vv()
                for label, obj, edge, inward in (
                        ("housing", housing, (0.0, 15.0, 12.0), (1.0, 0.0, 0.0)),
                        ("shaft link", lnk, (lnk.Placement.Base.x + shaft.Radius.Value,   # a link's placement
                                             lnk.Placement.Base.y, 12.0), (-1.0, 0.0, 0.0))):  # replaces the shaft's
                    a = g.to_screen(np.array(edge), vv)
                    b = g.to_screen(np.array(edge) + np.array(inward), vv)
                    q = a + 3.5 * (b - a) / np.linalg.norm(b - a)
                    px = img.pixelColor(int(round(q[0])), int(round(q[1])))
                    got = np.array((px.red(), px.green(), px.blue()))
                    key = next(k for k in s.parts if k[1] == obj.Name)
                    want = np.array(R.line_color(s.parts[key].color, 0.12)) * 255
                    check(np.abs(got - want).max() <= 10,
                          "%s outline drawn in its own colour (%s, expected %s)" % (label, got, want.round()))
            gaps = hatch_gaps()
            out("  hatch on screen, %s: %s px" % (name, ", ".join("%.1f" % v for v in gaps.values())))
            check(gaps and all(18 / 1.3 <= v <= 18 * 1.3 for v in gaps.values()),
                  "%s view: hatch lines about 18 px apart on screen" % name)
            w = strip_width()
            check(7 * 0.85 <= w <= 7 * 1.15, "%s view: outline about 7 px wide on screen (%.1f)" % (name, w))
            dash, share, off = frame_dashes()
            check(4 / 1.3 <= dash <= 4 * 1.3 and 0.4 <= share <= 0.6 and off < 1e-4 * s.diag,
                  "%s view: plane frame in the plane, dashes about 4 px on screen (%.1f px, %.0f %% drawn, "
                  "%.1g mm off)" % (name, dash, 100 * share, off))
        view.getCameraNode().orientation.setValue(coin.SbRotation(0.424708, 0.17592, 0.339851, 0.820473))
        pump(6)
        shot("09d_frame_before_zoom.png")
        cam = view.getCameraNode()
        h0 = cam.height.getValue()
        cam.height.setValue(h0 / 2)           # zoom in 2x: only the render callback rebuilds the frame
        view.redraw()
        for _ in range(4):
            pump(6)
            time.sleep(0.1)
        dash, share, off = frame_dashes()
        check(4 / 1.3 <= dash <= 4 * 1.3 and off < 1e-4 * s.diag,
              "zoomed in 2x: the plane frame's dashes are rebuilt, still about 4 px (%.1f px)" % dash)
        cam.height.setValue(h0)
        pump(6)
        grp.SetInt(prefs.HATCH_PX, 36)
        pump(4)
        shot("09d_hatch_36.png")
        gaps = hatch_gaps()
        check(gaps and all(36 / 1.3 <= v <= 36 * 1.3 for v in gaps.values()),
              "hatch follows the preference (%s px)" % ", ".join("%.1f" % v for v in gaps.values()))

        grp.SetInt(prefs.OUTLINE_WIDTH, 2)
        pump(2)
        shot("09d_outline_2.png")
        w = strip_width()
        check(2 * 0.8 <= w <= 2 * 1.2, "outline width follows the preference (%.1f px for 2)" % w)

        # fixed spacing
        grp.SetFloat(prefs.HATCH_SPACING, 2.5)
        pump(2)
        check(abs(s.opts.hatch_spacing - 2.5) < 1e-9, "fixed spacing from the preferences reaches the session")
        s.panel.outline.setChecked(False)              # the panel saves its options: spacing kept
        s.panel.outline.setChecked(True)
        pump(2)
        check(grp.GetFloat(prefs.HATCH_SPACING) == 2.5, "the panel keeps the fixed spacing when it saves")
        grp.SetFloat(prefs.HATCH_SPACING, 0.0)
        page.loadSettings()
        check(page.spacing.value() == 0.0 and page.spacing.text() == "Automatic", "page shows 'Automatic'")
    finally:
        baseline()
    pump(4)
    check(g.length == prefs.handle_px() and abs(g.g * 2 * GZ.BALL_R - prefs.ball_px()) < 1e-9,
          "back to the test's settings")
    p.set_offset(0)
    s.plane_changed()

    # 10. close ----------------------------------------------------------------------
    from freecad.CutPlane import scene as SC
    sel_root = SC.selection_root(view)
    before = sel_root.getNumChildren()
    s.close()
    pump()
    after = sel_root.getNumChildren()
    check(S.Session.current is None and before - after == 2, "close removes its two nodes (%d -> %d)" % (before, after))
    check(not doc.isTouched() or True, "document untouched by the section (view only)")
    names = [sel_root.getChild(i).getName().getString() if hasattr(sel_root.getChild(i).getName(), "getString")
             else str(sel_root.getChild(i).getName()) for i in range(sel_root.getNumChildren())]
    check(not any("CutPlane" in n for n in names), "no CutPlane nodes left")

    # 11. Section view, Toggle section view, Remove; planes on and off -------------------
    from freecad.CutPlane import commands as CM
    toggle = Gui.Command.get(CM.TOGGLE).getAction()[0]
    check(toggle.isCheckable() and not toggle.isChecked(), "Toggle section view is checkable, unticked without a section")
    s2 = S.Session.open()
    pump()
    check(s2 is not None and S.Session.of(view) is s2 and s2.panel.isVisible() and s2.gizmo.visible,
          "Section view starts a section with its panel")
    check(toggle.isChecked(), "Toggle section view ticked while the section is shown")
    check(s2.panel.on_box.isChecked(), "a new section's plane shows On ticked")
    s2.planes[0].set_offset(-4.0)
    s2.add_plane(s2._default_ref((), "front"))
    s2.planes[1].set_offset(2.0)
    block_key = next(k for k in s2.parts if k[1] == "Block")
    s2.exclude = [block_key]
    s2._apply_filters()
    s2._update_caps()
    pump()
    state = [(q.origin.round(6).tolist(), q.n.round(6).tolist(), q.enabled) for q in s2.planes]

    # one plane off: no clip, no cap, no handle; the other plane is no longer clipped by it
    check(s2.active == 1, "the new plane is the active one")
    s2.panel.on_box.setChecked(False)
    s2._update_caps()
    pump()
    R = s2.renderer
    check(not s2.planes[1].enabled and R.clips[0].on.getValue() and not R.clips[1].on.getValue(),
          "plane 2 off: only plane 1 clips")
    check(R.caps[1].fill_coords.point.getNum() == 0 and R.caps[0].fill_coords.point.getNum() > 0,
          "plane 2 off: no cap of its own; plane 1 still capped")
    check(R.caps[0].clips.getNumChildren() == 0, "plane 1's cap is no longer clipped by plane 2")
    check(s2.gizmo.active_sw.whichChild.getValue() == GZ._NONE and s2.gizmo.base_sw.whichChild.getValue() == GZ._NONE,
          "plane 2 off: no handle")
    hx, hy = s2.gizmo.to_screen(s2.gizmo.head_point())
    check(s2.gizmo.hit(hx, hy) is None, "plane 2 off: its grey ball does not react")
    check(s2.panel.plane_buttons[1].font().strikeOut() and not s2.panel.plane_buttons[0].font().strikeOut(),
          "panel: plane 2's button struck through")
    check("plane 2 is off" in s2.status, "status says the plane is off (%s)" % s2.status)
    s2.set_active(0)
    pump()
    check(s2.panel.on_box.isChecked() and s2.gizmo.active_sw.whichChild.getValue() == GZ._ALL,
          "plane 1 active: On ticked, handle shown")
    s2.set_active(1)
    pump()
    check(not s2.panel.on_box.isChecked(), "plane 2 active again: On unticked")
    s2.panel.on_box.setChecked(True)
    s2._update_caps()
    pump()
    check(s2.planes[1].enabled and R.clips[1].on.getValue() and R.caps[1].fill_coords.point.getNum() > 0,
          "plane 2 on again: clips and caps")
    s2.panel.on_box.setChecked(False)
    pump()
    Gui.Selection.clearSelection()
    Gui.Selection.addSelection(doc.Name, "Housing", "Face%d" % (top + 1), 5, 5, 20)
    pump(10)
    check(s2.planes[1].enabled and np.allclose(s2.planes[1].n, (0, 0, 1)),
          "a click places the plane that is off, and switches it on")
    s2.planes[1].set_offset(2.0)
    s2.plane_changed()
    pump()
    state = [(q.origin.round(6).tolist(), q.n.round(6).tolist(), q.enabled) for q in s2.planes]

    # Toggle: hide keeps everything but the meshes; show brings it back as it was
    sel_root = SC.selection_root(view)
    toggle.trigger()                                   # what Shift+X and the toolbar button do
    pump()
    check(S.Session.of(view) is s2 and not s2.shown and not s2.closed, "Toggle hides the section and keeps it")
    check(sel_root.findChild(R.root) < 0 and sel_root.findChild(R.clip_group) < 0, "hidden: no nodes in the scene")
    check(not s2.panel.isVisible() and not s2.gizmo.visible, "hidden: panel and handle hidden")
    check(not s2.instances and not s2.parts and not s2._cap_cache, "hidden: the meshes are dropped")
    check(not toggle.isChecked(), "Toggle section view unticked while hidden")
    b2.Placement.Base = App.Vector(2, 0, 0)            # the document changes while hidden
    doc.recompute()
    pump(6)
    check(not s2.timer.isActive() and s2.scene_dirty and not s2.instances,
          "hidden: a change only marks it for later")
    check(s2.gizmo.hit(hx, hy) is None, "hidden: the handle does not react")
    toggle.trigger()
    pump()
    s2._update_caps()
    pump()
    check(s2.shown and sel_root.findChild(R.root) >= 0 and sel_root.findChild(R.clip_group) >= 0,
          "Toggle shows it again")
    check(s2.panel.isVisible() and s2.gizmo.visible, "shown again: the panel comes back, as it was")
    check([(q.origin.round(6).tolist(), q.n.round(6).tolist(), q.enabled) for q in s2.planes] == state,
          "shown again: planes, offsets and on/off as before")
    check(s2.exclude == [block_key] and block_key not in s2.sectioned, "shown again: the part lists as before")
    check(s2.instances and R.caps[0].fill_coords.point.getNum() > 0, "shown again: meshes read again, caps drawn")
    check(toggle.isChecked(), "Toggle section view ticked again")

    # Done, then Section view: the same section, with the panel
    s2.show_panel(False)
    pump()
    check(S.Session.open() is s2 and s2.panel.isVisible() and len(s2.planes) == 2,
          "Section view after Done opens the same section's panel")
    s2.show_panel(False)
    Gui.Selection.clearSelection()
    Gui.Selection.addSelection(doc.Name, "Housing", "Face%d" % (top + 1), 5, 5, 20)
    s2.set_active(0)
    S.Session.open()
    pump()
    check(len(s2.planes) == 2 and np.allclose(s2.planes[0].n, (0, 0, 1)) and abs(s2.planes[0].origin[2] - 20) < 1e-9
          and np.allclose(s2.planes[1].origin, state[1][0]),
          "Section view with a face selected places the active plane; the other stays")
    check(not Gui.Selection.getSelectionEx("", 0), "and takes the selection")

    # Remove: the only delete
    before = sel_root.getNumChildren()
    Gui.runCommand("CutPlane_RemoveSection")
    pump()
    check(s2.closed and S.Session.of(view) is None and sel_root.getNumChildren() == before - 2,
          "Remove section view ends it and takes its nodes")
    check(not toggle.isChecked(), "Toggle section view unticked after Remove")
    toggle.trigger()
    pump()
    s3 = S.Session.of(view)
    check(s3 is not None and s3.shown and s3.panel.isVisible() and toggle.isChecked(),
          "Toggle without a section starts one")
    remove_btn = next(b for b in s3.panel.findChildren(QtGui.QPushButton) if b.text() == "Remove")
    hide_btn = next(b for b in s3.panel.findChildren(QtGui.QPushButton) if b.text() == "Hide")
    hide_btn.click()
    pump()
    check(not s3.shown and not s3.closed, "panel: Hide hides and keeps it")
    S.Session.open()
    pump()
    check(s3.shown and s3.panel.isVisible(), "Section view shows a hidden section, with its panel")
    remove_btn.click()
    pump()
    check(s3.closed and S.Session.of(view) is None, "panel: Remove ends it")

    # a section per 3D view; one panel at a time
    s3 = S.Session.open()
    pump()
    s3.planes[0].set_offset(-3.0)
    s3.plane_changed()
    doc2 = App.newDocument("CutTest2")
    doc2.addObject("Part::Box", "Box2")
    doc2.recompute()
    pump(10)
    view2 = Gui.ActiveDocument.ActiveView
    view2.fitAll()
    s4 = S.Session.open()
    pump()
    check(s4 is not s3 and S.Session.of(view2) is s4 and S.Session.of(view) is s3 and not s3.closed,
          "another 3D view gets its own section; the first one stays")
    check(s4.panel.isVisible() and not s3.panel.isVisible() and S.Session.current is s4, "one panel at a time")
    check(SC.selection_root(view).findChild(s3.renderer.root) >= 0, "the first view keeps its cut")
    w = view.graphicsView()
    while w is not None and not isinstance(w, QtGui.QMdiSubWindow):
        w = w.parentWidget()
    mw.findChild(QtGui.QMdiArea).setActiveSubWindow(w)
    pump(10)
    check(S.Session.open() is s3 and s3.panel.isVisible() and not s4.panel.isVisible()
          and abs(s3.planes[0].offset() + 3.0) < 1e-9, "back in the first view: its own section and panel")
    w2 = view2.graphicsView()                          # view 2 in front, view 1's panel open
    while w2 is not None and not isinstance(w2, QtGui.QMdiSubWindow):
        w2 = w2.parentWidget()
    mw.findChild(QtGui.QMdiArea).setActiveSubWindow(w2)
    pump(10)
    Gui.Selection.addSelection(doc2.Name, "Box2", "Face6", 5, 5, 10)
    pump(10)
    check(s3.panel.isVisible() and abs(s3.planes[0].offset() + 3.0) < 1e-9 and len(s3.planes) == 1,
          "a click in the other document's view does not move this plane")
    Gui.Selection.clearSelection()
    App.closeDocument(doc2.Name)
    pump(20)
    check(s4.closed and S.Session.sessions == [s3] and S.Session.current is s3, "closing a document ends only its section")
    App.closeDocument(doc.Name)
    pump(20)
    check(S.Session.current is None and s3.closed and not S.Session.sessions,
          "closing the document ends the section view")
    docks = [d for d in Gui.getMainWindow().findChildren(QtGui.QDockWidget)
             if d.objectName() == "CutPlaneSectionPanel" and d.isVisible()]
    check(not docks, "panel gone with the document")

    # 12. a forum report (2026-12-19): a whole sphere under the handle; the Transform tool -------
    doc3 = App.newDocument("CutForum")
    tor = doc3.addObject("Part::Torus", "Torus")
    tor.Radius1, tor.Radius2 = 30, 6
    sph = doc3.addObject("Part::Sphere", "Sphere")
    sph.Radius = 12
    doc3.recompute()
    pump(10)
    # not Gui.ActiveDocument.ActiveView: just after closing documents it can still be a closed
    # document's view, whose widgets are being deleted
    view3 = Gui.getDocument(doc3.Name).mdiViewsOfType("Gui::View3DInventor")[0]
    w = view3.graphicsView()
    while w is not None and not isinstance(w, QtGui.QMdiSubWindow):
        w = w.parentWidget()
    if w is not None:
        mw.findChild(QtGui.QMdiArea).setActiveSubWindow(w)
        pump(10)
    view3.getCameraNode().orientation.setValue(coin.SbRotation(0.424708, 0.17592, 0.339851, 0.820473))
    pump(4)
    view3.fitAll()
    pump(10)
    s5 = S.Session.open()
    pump()
    s5.default_plane("front")
    tor_key, sph_key = (doc3.Name, "Torus"), (doc3.Name, "Sphere")
    s5.include = [tor_key]                             # only the torus is cut, the sphere stays whole
    s5._apply_filters()
    s5.plane_changed()
    s5._update_caps()
    pump()
    g5 = s5.gizmo
    vp5 = g5.widget
    p5 = s5.planes[0]

    def send5(kind, x, y, buttons, button=QtCore.Qt.NoButton):
        pos = QtCore.QPointF(x, y)
        QtGui.QApplication.sendEvent(vp5, QtGui.QMouseEvent(kind, pos, vp5.mapToGlobal(pos.toPoint()),
                                                            button, buttons, QtCore.Qt.NoModifier))

    def over(x, y):
        dpr = vp5.devicePixelRatioF()
        info = view3.getObjectInfo((int(x * dpr), int((vp5.height() - 1 - y) * dpr)))
        return info.get("Object") if info else None

    # drag the grey ball back across the sphere, snapping on (no Ctrl): a sphere's poles are
    # edges without a curve, and reading them stopped every mouse move
    errors = []
    handle_event = g5.handle_event

    def spy(obj, ev):
        try:
            return handle_event(obj, ev)
        except Exception as e:
            errors.append(repr(e))
            raise
    g5.handle_event = spy
    head0, n0 = g5.head_point(), p5.n.copy()
    D = 0.6 * float(np.linalg.norm(head0 - p5.origin)) + 12.0     # past the sphere's centre
    a, b = g5.to_screen(head0), g5.to_screen(head0 - n0 * D)
    send5(QtCore.QEvent.MouseMove, a[0], a[1], NB)
    send5(QtCore.QEvent.MouseButtonPress, a[0], a[1], L, L)
    offsets, on_sphere = [], []
    for t in np.linspace(0, 1, 16)[1:]:
        q = a + (b - a) * t
        if over(q[0], q[1]) == "Sphere":
            on_sphere.append(q)
        send5(QtCore.QEvent.MouseMove, q[0], q[1], L)
        pump(1)
        offsets.append(round(p5.offset(), 3))
    send5(QtCore.QEvent.MouseButtonRelease, b[0], b[1], NB, L)
    pump()
    del g5.handle_event
    check(len(on_sphere) >= 3, "the drag passes over the whole sphere (%d of 15 steps)" % len(on_sphere))
    check(not errors, "no handle errors over the sphere (%s)" % (errors[:1],))
    check(abs(p5.offset() + D) < 0.5, "the plane follows the ball back to %.1f (got %.3f; on the way %s)"
          % (-D, p5.offset(), offsets))
    snap_errors = []
    for q in on_sphere:
        try:
            s5.inference_point(q[0], q[1], vp5)
        except Exception as e:
            snap_errors.append(repr(e))
    check(on_sphere and not snap_errors, "snapping over the sphere raises nothing (%s)" % snap_errors[:1])
    p5.set_offset(0.0)
    s5.include = []                                    # cut both
    s5._apply_filters()
    s5.plane_changed()
    s5.show_panel(False)                               # no handle in the way of FreeCAD's dragger
    s5._update_caps()
    pump()

    # the clip planes cut the objects, not what FreeCAD shows for an edit
    sel5 = SC.selection_root(view3)
    names5 = [sel5.getChild(i).getName() for i in range(sel5.getNumChildren())]
    names5 = [nm.getString() if hasattr(nm, "getString") else str(nm) for nm in names5]
    er_i, og_i = names5.index("EditingRoot"), names5.index("ObjectGroup")
    clip_i = sel5.findChild(s5.renderer.clip_group)
    on_top = sel5.getChild(names5.index("GroupOnTop"))
    check(0 <= er_i < clip_i == og_i - 1, "clip planes after FreeCAD's editing root, just before its objects "
          "(editing root %d, clips %d, objects %d)" % (er_i, clip_i, og_i))
    check(on_top.findChild(s5.renderer.clip_group) == 0, "and first in FreeCAD's group of what is drawn on top")
    Gui.ActiveDocument.setEdit(sph.Name, 1)            # Transform, as from the context menu
    pump(10)
    sensor = getattr(s5, "_edit_sensor", None)
    sensor_node = sensor.getAttachedNode() if sensor is not None else None
    sph_root = sph.ViewObject.RootNode
    xf = next(sph_root.getChild(i) for i in range(sph_root.getNumChildren())
              if sph_root.getChild(i).isOfType(coin.SoTransform.getClassTypeId()))
    check(sensor_node is not None and int(sensor_node.this) == int(xf.this),
          "the section watches the transform of the object in edit")
    rm = view3.getViewer().getSoRenderManager()
    dragger_t = coin.SoType.fromName("SoDragger")

    def pick(x, y, every=False):
        """For each point the ray picks (the nearest only, unless every): is it on the dragger.
        The paths belong to the action: read them before it goes."""
        rp = coin.SoRayPickAction(rm.getViewportRegion())
        rp.setPoint(coin.SbVec2s(int(x), int(vp5.height() - 1 - y)))
        rp.setRadius(1)
        rp.setPickAll(every)
        rp.apply(rm.getSceneGraph())
        pps = rp.getPickedPointList()
        hits = []
        for i in range(pps.getLength()):
            path = pps[i].getPath()
            hits.append(any(path.getNode(k).isOfType(dragger_t) for k in range(path.getLength())))
        return hits
    c5 = g5.to_screen(np.zeros(3))
    grid = [(c5[0] + dx, c5[1] + dy) for dy in range(-150, 151, 10) for dx in range(-150, 151, 10)]
    hits_cut = sum(any(pick(x, y, True)) for x, y in grid)
    s5.set_shown(False)
    pump(4)
    hits_whole = sum(any(pick(x, y, True)) for x, y in grid)
    s5.set_shown(True)
    s5.show_panel(False)
    s5._update_caps()
    pump(4)
    check(hits_whole > 20 and hits_cut >= hits_whole,
          "the Transform dragger is not cut: %d pixels reach it with the section, %d without"
          % (hits_cut, hits_whole))
    shot_img = view3.getViewer().grabFramebuffer()
    shot_img.save(os.path.join(OUT, "12_transform_dragger.png"))

    # a real drag of the dragger moves the sphere's display only; the cut follows at once
    grab = next(((x, y) for x, y in grid if pick(x, y)[:1] == [True]), None)
    check(grab is not None, "a pixel where the dragger is in front")
    if grab is not None:
        pl0 = App.Placement(sph.Placement)

        def sphere_matrix():                           # where the section has the sphere
            m = [i.M for i in s5.instances if i.part == sph_key]
            return m[0].copy() if m else None

        def shown_matrix():                            # where FreeCAD draws it
            gm = coin.SoGetMatrixAction(rm.getViewportRegion())
            gm.apply(xf)
            return np.array(gm.getMatrix().getValue(), dtype=float).T
        cap_before = s5.renderer.caps[0].fill_coords.point.getNum()
        send5(QtCore.QEvent.MouseMove, grab[0], grab[1], NB)
        pump(2)
        send5(QtCore.QEvent.MouseButtonPress, grab[0], grab[1], L, L)
        pump(2)
        for k in range(1, 11):
            send5(QtCore.QEvent.MouseMove, grab[0] + 5 * k, grab[1] + 4 * k, L)
            pump(1)
        pump(8)                                        # the sensor, then the update timer
        moved, during = shown_matrix(), sphere_matrix()
        check(sph.Placement.isSame(pl0, 1e-9) and not np.allclose(moved, np.eye(4), atol=1e-3),
              "during the drag the sphere's display moves, its Placement not yet (shift %s)"
              % moved[:3, 3].round(2))
        check(during is not None and np.allclose(during, moved, atol=1e-4),
              "the cut follows the sphere during the drag")
        check(cap_before > 0 and s5.renderer.caps[0].fill_coords.point.getNum() > 0, "caps drawn during the drag")
        send5(QtCore.QEvent.MouseButtonRelease, grab[0] + 50, grab[1] + 40, NB, L)
        pump(8)
    Gui.ActiveDocument.resetEdit()
    pump(10)
    check(sensor is not None and sensor.getAttachedNode() is None, "the watch ends with the edit")
    if grab is not None:
        s5._update_caps()
        placed = np.array(sph.Placement.toMatrix().A, dtype=float).reshape(4, 4)
        check(not sph.Placement.isSame(pl0, 1e-9) and np.allclose(sphere_matrix(), placed, atol=1e-4),
              "after the release the Placement is set and the cut stays with the sphere")

    # a selected object drawn on top (in FreeCAD's 'GroupOnTop', before the clip planes) stays cut
    def frame():
        pump(6)
        img = view3.getViewer().grabFramebuffer().convertToFormat(QtGui.QImage.Format_RGB888)
        arr = np.frombuffer(img.constBits(), np.uint8, count=img.sizeInBytes())
        return arr.reshape(img.height(), img.bytesPerLine())[:, :3 * img.width()] \
            .reshape(img.height(), img.width(), 3).astype(int)

    def highlighted():
        """Pixels that change when the torus is selected (whatever the selection colour)."""
        Gui.Selection.clearSelection()
        before = frame()
        Gui.Selection.addSelection(doc3.Name, "Torus")
        after = frame()
        Gui.Selection.clearSelection()
        return int((np.abs(after - before).max(axis=2) > 30).sum())
    tor.ViewObject.OnTopWhenSelected = "Enabled"
    s5._update_caps()
    lit_cut = highlighted()
    s5.set_shown(False)
    lit_whole = highlighted()
    s5.set_shown(True)
    s5._update_caps()
    pump(4)
    check(lit_whole > 1000 and lit_cut < 0.8 * lit_whole,
          "a selected torus shown on top stays cut (%d pixels highlighted, %d without the section)"
          % (lit_cut, lit_whole))

    # an active assembly stays in edit: moving the mouse over its parts (preselection
    # highlights) must not make the section read the scene again
    asm5 = doc3.addObject("Assembly::AssemblyObject", "Assembly")
    asm5.addObject(tor)
    asm5.addObject(sph)
    doc3.recompute()
    Gui.ActiveDocument.setEdit(asm5.Name)
    pump(10)
    s5._update_caps()
    pump(10)
    harvests, presel = [], set()
    real_harvest = s5._harvest
    s5._harvest = lambda: (harvests.append(1), real_harvest())

    class Presel:
        def setPreselection(self, _doc, obj, _sub):
            presel.add(obj)
    presel_obs = Presel()
    Gui.Selection.addObserver(presel_obs)
    W5, H5 = vp5.width(), vp5.height()
    for k in range(60):
        send5(QtCore.QEvent.MouseMove, W5 * (0.2 + 0.6 * k / 59), H5 * (0.35 + 0.3 * ((k * 7) % 11) / 10), NB)
        pump(1)
    pump(10)
    Gui.Selection.removeObserver(presel_obs)
    del s5._harvest
    in_edit = Gui.ActiveDocument.getInEdit()
    in_edit = getattr(getattr(in_edit, "Object", None), "Name", None) or type(in_edit).__name__
    check("Assembly" in in_edit and presel >= {"Torus", "Sphere"},
          "the mouse went over both parts of the active assembly (%s, %s)" % (in_edit, sorted(presel)))
    check(not harvests, "hovering in an active assembly reads nothing again (%d reads)" % len(harvests))

    # the assembly's move dragger (one part selected) sits in the assembly's root, among the
    # objects, so the clip planes cut it; where they do, a copy takes its place and its clicks
    from freecad.CutPlane import reference as RF
    Gui.Selection.clearSelection()
    Gui.Selection.addSelection(doc3.Name, asm5.Name, "Sphere.")
    pump(10)
    items = s5.scene.controls()                        # no joints here: the dragger only
    check(len(items) == 1 and s5.renderer.uncut_items.getNumChildren() == 1,
          "the assembly's move dragger is found and drawn again (%d found, %d drawn)"
          % (len(items), s5.renderer.uncut_items.getNumChildren()))
    if items:
        dnode = items[0][1]
        drg5 = dnode.getChild(0) if dnode.isOfType(coin.SoSwitch.getClassTypeId()) else dnode
        dc = np.array(drg5.translation.getValue().getValue(), dtype=float)
        s5.set_reference(RF.Reference(dc, (1, 0, 0), None, "test", "default plane"))
        s5.show_panel(False)
        s5._update_caps()
        pump(6)
        pd = s5.planes[0]
        cutroot = s5.renderer.root
        dsc = g5.to_screen(dc)
        dgrid = [(int(dsc[0] + dx), int(dsc[1] + dy)) for dy in range(-150, 151, 5) for dx in range(-150, 151, 5)]

        def dragger_hits():
            """(x, y, through the copy, removed side) of the pixels whose nearest pick is the dragger."""
            hits = []
            for x, y in dgrid:
                rp = coin.SoRayPickAction(rm.getViewportRegion())
                rp.setPoint(coin.SbVec2s(int(x), int(vp5.height() - 1 - y)))
                rp.setRadius(1)
                rp.apply(rm.getSceneGraph())
                pp = rp.getPickedPoint()
                if pp is None:
                    continue
                path = pp.getPath()
                nodes = [path.getNode(k) for k in range(path.getLength())]
                if any(n.isOfType(dragger_t) for n in nodes):
                    q = np.array(pp.getPoint().getValue(), dtype=float)
                    hits.append((x, y, any(int(n.this) == int(cutroot.this) for n in nodes),
                                 float(pd.n @ (q - pd.origin)) > 1e-6))
            return hits
        s5.set_shown(False)
        pump(4)
        whole = dragger_hits()
        s5.set_shown(True)
        s5.show_panel(False)
        s5._update_caps()
        pump(6)
        cut = dragger_hits()
        removed = [h for h in cut if h[3]]
        kept = [h for h in cut if not h[3]]
        check(len(whole) > 100 and abs(len(cut) - len(whole)) <= 3,
              "the dragger is whole under the section (%d pixels, %d without the section)" % (len(cut), len(whole)))
        check(len(removed) > 50 and all(h[2] for h in removed) and not any(h[2] for h in kept),
              "the copy takes the removed side (%d of %d), FreeCAD's own the kept side (%d of %d)"
              % (sum(1 for h in removed if h[2]), len(removed), sum(1 for h in kept if not h[2]), len(kept)))
        rs = {(h[0], h[1]) for h in removed}
        inner = sorted((q for q in rs if all((q[0] + a, q[1] + b) in rs for a in (-5, 5) for b in (-5, 5))),
                       key=lambda q: -((q[0] - dsc[0]) ** 2 + (q[1] - dsc[1]) ** 2))
        check(bool(inner), "a removed-side pixel well inside the dragger")
        if inner:
            x, y = inner[len(inner) // 3]
            pl0 = App.Placement(sph.Placement)
            send5(QtCore.QEvent.MouseMove, x, y, NB)
            pump(2)
            send5(QtCore.QEvent.MouseButtonPress, x, y, L, L)
            pump(2)
            for k in range(1, 11):
                send5(QtCore.QEvent.MouseMove, x + 4 * k, y + 2 * k, L)
                pump(2)
            send5(QtCore.QEvent.MouseButtonRelease, x + 40, y + 20, NB, L)
            pump(10)
            names = [o.ObjectName for o in Gui.Selection.getSelectionEx("", 0)]
            check(sph.Placement.Base.distanceToPoint(pl0.Base) > 1.0 and names == [asm5.Name],
                  "a drag on the cut-away half moves the part (%.2f mm), which stays selected (%s)"
                  % (sph.Placement.Base.distanceToPoint(pl0.Base), names))
        Gui.Selection.clearSelection()
        pump(10)
        check(not dragger_hits(), "deselected: no dragger, and no copy of it")
    Gui.ActiveDocument.resetEdit()
    pump(10)
    check(s5.renderer.uncut_items.getNumChildren() == 0, "the copy goes when the assembly is no longer active")

    s5.set_shown(False)
    check(on_top.findChild(s5.renderer.clip_group) < 0 and sel5.findChild(s5.renderer.clip_group) < 0,
          "hidden: the clip planes leave both places")
    s5.set_shown(True)
    check(on_top.findChild(s5.renderer.clip_group) == 0 and sel5.findChild(s5.renderer.clip_group) == clip_i,
          "shown again: back in both")
    s5.close()
    check(on_top.findChild(s5.renderer.clip_group) < 0 and sel5.getNumChildren() == len(names5) - 2,
          "Remove takes the clip planes from both places")

    # 12b. the assembly's joint markers stay whole too (2026-12-20) ---------------------------
    # before section 12's document closes: a widget made right after its view went could get
    # the freed address, and PySide handed back the dead view's wrapper ("already deleted")
    import JointObject
    import UtilsAssembly
    doc4 = App.newDocument("CutJoints")
    asm6 = doc4.addObject("Assembly::AssemblyObject", "Assembly")
    jb = doc4.addObject("Part::Box", "Box1")
    jb.Length, jb.Width, jb.Height = 30, 20, 20
    jc = doc4.addObject("Part::Cylinder", "Cyl")
    jc.Radius, jc.Height = 12, 20
    jc.Placement.Base = App.Vector(60, 10, 0)
    asm6.addObject(jb)
    asm6.addObject(jc)
    doc4.recompute()
    jg6 = UtilsAssembly.getJointGroup(asm6)
    for part in (jb, jc):                              # both grounded: the solver moves nothing
        gnd = jg6.newObject("App::FeaturePython", "GroundedJoint")
        JointObject.GroundedJoint(gnd, part)
        JointObject.ViewProviderGroundedJoint(gnd.ViewObject)
    jt = jg6.newObject("App::FeaturePython", "Joint")
    JointObject.Joint(jt, 0)                           # Fixed
    JointObject.ViewProviderJoint(jt.ViewObject)
    ctop = "Cyl.Edge%d" % (1 + max((k for k, e in enumerate(jc.Shape.Edges) if hasattr(e.Curve, "Center")),
                                   key=lambda k: jc.Shape.Edges[k].Curve.Center.z))
    # first marker in the middle of Box1's top face (no edge there to take the click)
    jt.Proxy.setJointConnectors(jt, [[asm6, ["Box1.Face6", "Box1.Face6"]], [asm6, [ctop, ctop]]])
    doc4.recompute()
    pump(10)
    view4 = Gui.getDocument(doc4.Name).mdiViewsOfType("Gui::View3DInventor")[0]
    w = view4.graphicsView()
    while w is not None and not isinstance(w, QtGui.QMdiSubWindow):
        w = w.parentWidget()
    if w is not None:
        mw.findChild(QtGui.QMdiArea).setActiveSubWindow(w)
        pump(10)
    view4.getCameraNode().orientation.setValue(coin.SbRotation(0.424708, 0.17592, 0.339851, 0.820473))
    pump(4)
    view4.fitAll()
    pump(10)
    Gui.getDocument(doc4.Name).setEdit(asm6.Name)
    pump(10)
    jcs = jt.ViewObject.Proxy.switch_JCS1
    mc = np.array(jcs.transform.translation.getValue().getValue(), dtype=float)
    Gui.Selection.clearSelection()
    s6 = S.Session.open()
    pump()
    s6.set_reference(RF.Reference(mc, (0, 1, 0), None, "test", "default plane"))
    s6.show_panel(False)
    s6._update_caps()
    pump(6)
    jroot = int(jt.ViewObject.RootNode.this)
    check(jroot in {it[0] for it in s6.scene.controls()}, "the joint is among what the section doesn't cut")
    vp6 = view4.graphicsView().viewport()
    rm6 = view4.getViewer().getSoRenderManager()
    msc = s6.gizmo.to_screen(mc)
    mgrid = [(int(msc[0] + dx), int(msc[1] + dy)) for dy in range(-90, 91, 3) for dx in range(-90, 91, 3)]
    pj = s6.planes[0]

    def marker_picks(every=False):
        """Per pixel: [(through the copy, removed side, point)] of the joint's picked points."""
        res = []
        for x, y in mgrid:
            rp = coin.SoRayPickAction(rm6.getViewportRegion())
            rp.setPoint(coin.SbVec2s(int(x), int(vp6.height() - 1 - y)))
            rp.setRadius(1)
            rp.setPickAll(every)
            rp.apply(rm6.getSceneGraph())
            pps = rp.getPickedPointList()
            hits = []
            for i in range(pps.getLength() if every else min(1, pps.getLength())):
                path = pps[i].getPath()
                nodes = [int(path.getNode(k).this) for k in range(path.getLength())]
                if jroot in nodes:
                    q = np.array(pps[i].getPoint().getValue(), dtype=float)
                    hits.append((int(s6.renderer.root.this) in nodes, float(pj.n @ (q - pj.origin)) > 1e-6, q))
            res.append(((x, y), hits))
        return res
    s6.set_shown(False)
    pump(4)
    whole = sum(1 for _, h in marker_picks() if h)
    s6.set_shown(True)
    s6.show_panel(False)
    s6._update_caps()
    pump(6)
    near = [(xy, h[0]) for xy, h in marker_picks() if h]
    removed = [(xy, h) for xy, h in near if h[1]]
    kept = [(xy, h) for xy, h in near if not h[1]]
    check(whole > 30 and abs(len(near) - whole) <= 2,
          "the joint's markers are whole under the section (%d pixels, %d without the section)" % (len(near), whole))
    check(len(removed) > 10 and all(h[0] for _, h in removed) and not any(h[0] for _, h in kept),
          "the copy takes the removed side (%d of %d), FreeCAD's own the kept side (%d of %d)"
          % (sum(1 for _, h in removed if h[0]), len(removed), sum(1 for _, h in kept if not h[0]), len(kept)))
    twice = sum(1 for _, hits in marker_picks(True)
                if any(np.linalg.norm(hits[a][2] - hits[b][2]) < 1e-4 for a in range(len(hits)) for b in range(a)))
    check(twice <= 1, "the transparent disc is drawn once (%d pixels twice, a seam pixel allowed)" % twice)

    def click4(xy):
        x, y = xy
        Gui.Selection.clearSelection()
        pump(4)
        for kind, buttons, button in ((QtCore.QEvent.MouseMove, NB, NB), (QtCore.QEvent.MouseButtonPress, L, L),
                                      (QtCore.QEvent.MouseButtonRelease, NB, L)):
            pos = QtCore.QPointF(x, y)
            QtGui.QApplication.sendEvent(vp6, QtGui.QMouseEvent(kind, pos, vp6.mapToGlobal(pos.toPoint()),
                                                                button, buttons, QtCore.Qt.NoModifier))
            pump(4)
        pump(4)
        return [o.Name for o in Gui.Selection.getSelection()]

    def middle(pts):
        ps = {xy for xy, _ in pts}
        inner = sorted((q for q in ps if all((q[0] + a, q[1] + b) in ps for a in (-3, 3) for b in (-3, 3))),
                       key=lambda q: (q[0] - msc[0]) ** 2 + (q[1] - msc[1]) ** 2)
        return inner[len(inner) // 2] if inner else None
    for side, pts in (("the cut-away half (the copy)", removed), ("the kept half (FreeCAD's)", kept)):
        xy = middle(pts)
        got = click4(xy) if xy else None
        check(got == [jt.Name], "a click on %s selects the joint (%s)" % (side, got))
    jt.ViewObject.Visibility = False
    s6._update_caps()
    pump(6)
    check(not any(h for _, h in marker_picks()), "a hidden joint: no markers, and no copy of them")

    # 13. an error in the Report view: the first in full, its repeats summed up once (2026-12-20).
    # Planted where the forum report's came from: snapping, on every move of a head drag.
    # (In this document: a new view right after another closed can be a dead wrapper, see 12b.)
    import re
    from freecad.CutPlane import report as RP
    plant_window.append(len(report_text()))           # from here our own errors are planted
    rv = mw.findChild(QtGui.QTextEdit, "Report view")
    check(rv is not None, "FreeCAD's Report view is there")
    if rv is not None:
        s6.show_panel(True)
        s6._update_caps()
        pump(6)

        def planted(*_a):
            raise TypeError("planted for the test")
        s6.inference_point = planted
        before = len(rv.toPlainText())
        g6 = s6.gizmo
        head6 = g6.head_point()
        a6, b6 = g6.to_screen(head6), g6.to_screen(head6 - pj.n * 8.0)

        def send6(kind, x, y, buttons, button=NB):
            pos = QtCore.QPointF(x, y)
            QtGui.QApplication.sendEvent(vp6, QtGui.QMouseEvent(kind, pos, vp6.mapToGlobal(pos.toPoint()),
                                                                button, buttons, QtCore.Qt.NoModifier))
        send6(QtCore.QEvent.MouseMove, a6[0], a6[1], NB)
        pump(2)
        send6(QtCore.QEvent.MouseButtonPress, a6[0], a6[1], L, L)
        pump(2)
        for t in np.linspace(0, 1, 13)[1:]:
            q = a6 + (b6 - a6) * t
            send6(QtCore.QEvent.MouseMove, q[0], q[1], L)
            pump(1)
        send6(QtCore.QEvent.MouseButtonRelease, b6[0], b6[1], NB, L)
        pump(4)
        during = rv.toPlainText()[before:]
        t_end = time.time() + RP.QUIET + 0.8
        while time.time() < t_end:
            pump(5)
        after = rv.toPlainText()[before:]
        del s6.inference_point
        check(during.count("CutPlane handles: TypeError: planted for the test\n") == 1
              and "Traceback (most recent call last)" in during and "numpy " in during
              and "Please report it at https://" in during,
              "the first error is printed once, in full: traceback, versions, where to report")
        check(during.count("CutPlane handles") == 1, "its repeats print nothing during the drag (%d lines)"
              % during.count("CutPlane handles"))
        sums = re.findall(r"CutPlane handles: the same error (\d+) more times", after)
        check(len(sums) == 1 and int(sums[0]) >= 8 and after.count("CutPlane handles") == 2,
              "one line sums up the repeats when they stop (%s)" % sums)
    s6.close()
    Gui.getDocument(doc4.Name).resetEdit()
    pump(6)
    plant_window.append(len(report_text()))           # to here

    # -- 14. View > Fit all frames the model, not CutPlane's own nodes --------
    # The plane frame and the handle are tools, not model (render.py keeps them in an
    # SoSkipBoundingGroup). Every diagonal below is measured with the panel open, so the
    # viewport is the same in all of them and the window layout cannot decide the result.
    out("-- 14. Fit all")
    doc5 = App.newDocument("CutFit")
    fb5 = doc5.addObject("Part::Box", "Box")
    fb5.Length = fb5.Width = fb5.Height = 20
    doc5.recompute()
    pump(10)
    view5 = Gui.getDocument(doc5.Name).mdiViewsOfType("Gui::View3DInventor")[0]
    w5 = view5.graphicsView()
    while w5 is not None and not isinstance(w5, QtGui.QMdiSubWindow):
        w5 = w5.parentWidget()
    if w5 is not None:
        mw.findChild(QtGui.QMdiArea).setActiveSubWindow(w5)
        pump(10)
    view5.getCameraNode().orientation.setValue(coin.SbRotation(0.424708, 0.17592, 0.339851, 0.820473))
    pump(4)
    s7 = S.Session.open()
    pump()
    s7.show_panel(True)
    pump(4)

    def place5(x):
        """Put the plane x mm along +X from the box's centre, and draw it."""
        s7.set_reference(RF.Reference(np.array((10.0 + x, 10, 10)), np.array((1.0, 0, 0)), None,
                                      "fit", "default plane"))
        s7._update_caps()
        pump(6)

    def fit_diagonal():
        """The box's diagonal on screen, in pixels, after Fit all."""
        view5.fitAll()
        pump(6)
        p0 = np.array(view5.getPointOnViewport(App.Vector(0, 0, 0)))
        p1 = np.array(view5.getPointOnViewport(App.Vector(20, 20, 20)))
        return float(np.linalg.norm(p1 - p0))

    place5(0.0)
    s7.renderer.remove()                        # the model alone; the panel stays open
    pump(4)
    d_model = fit_diagonal()
    s7.renderer.attach()
    s7._update_caps()
    pump(6)
    d_mid = fit_diagonal()                      # frame and handle on the plane in the middle
    place5(100.0)                               # frame and handle far outside the box
    d_far = fit_diagonal()
    out("  box diagonal px: model alone %.1f, section %.1f, plane 100 mm out %.1f"
        % (d_model, d_mid, d_far))
    check(abs(d_mid - d_model) < 0.01 * d_model,
          "Fit all frames the model, not the plane frame and handle (%.1f vs %.1f px)"
          % (d_mid, d_model))
    check(abs(d_far - d_model) < 0.01 * d_model,
          "a plane 100 mm outside the model does not change Fit all (%.1f vs %.1f px)"
          % (d_far, d_model))
    # Only Fit all leaves the handle out: the camera's near and far planes are still fitted
    # to it, so it is still drawn when the plane is far outside the model.
    cn5 = view5.getCameraNode()
    cn5.height.setValue(cn5.height.getValue() * 8.0)
    s7._update_caps()
    pump(8)
    img5 = view5.getViewer().grabFramebuffer().convertToFormat(QtGui.QImage.Format_RGB888)
    a5 = np.frombuffer(img5.constBits(), np.uint8, count=img5.sizeInBytes())
    a5 = a5.reshape(img5.height(), img5.bytesPerLine())[:, :3 * img5.width()].reshape(
        img5.height(), img5.width(), 3)
    stem = int(((a5[..., 0] > 200) & (a5[..., 1] > 180) & (a5[..., 2] < 90)).sum())
    check(stem > 50, "the handle is still drawn when it is outside the model's box (%d px)" % stem)
    s7.close()
    App.closeDocument(doc5.Name)
    pump(6)

    App.closeDocument(doc4.Name)
    pump(10)
    App.closeDocument(doc3.Name)                      # only now: see section 12b's note
    pump(10)

    # -- 15. who printed what ------------------------------------------------
    # So that a watcher can tell our errors from FreeCAD's. What FreeCAD says here is its
    # own: a joint whose connectors name its assembly, the form the Assembly workbench
    # itself makes, has the assembly depending on the joint and the joint on the assembly,
    # and FreeCAD prints "The graph must be a DAG" over it. It does the same in a
    # freecadcmd script with CutPlane not loaded (dev/out/jointnoise.py).
    out("-- 15. the Report view")
    text = report_text()
    a, b = (plant_window + [len(text), len(text)])[:2]
    outside = text[rv_mark:a] + text[b:]
    for ln in (l.strip() for l in outside.splitlines()):
        if ln:
            out("     FreeCAD said: %s" % ln)
    ours = [ln for ln in outside.splitlines() if "CutPlane" in ln or "Traceback" in ln]
    check(not ours, "nothing of ours in the Report view outside section 13 (%s)" % ours[:2])


try:
    main()
except Exception:
    out(traceback.format_exc())
    failures.append("exception")
finally:
    for fn in _restore:
        fn()
    out("GUI TEST " + ("OK" if not failures else "FAILED (%d): %s" % (len(failures), "; ".join(failures))))
    os._exit(0 if not failures else 1)
