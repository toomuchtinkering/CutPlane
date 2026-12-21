"""A matrix: what the section cuts and what it must leave whole (2026-12-21).

CutPlane's clip planes sit just before FreeCAD's 'ObjectGroup', so what FreeCAD draws for
an edit stays whole, and the controls that live among the objects (the Assembly
workbench's move dragger, a joint's markers) are drawn again on the removed side. Each of
those arrangements is checked where it was made; this suite checks all of them together,
against every state a section can be in, because a change to where the clip planes go, or
to the uncut copies, can free one element and cut another.

Rows: the Transform tool's dragger, a sketch in edit, a sketch that is not in edit, the
Assembly workbench's move dragger and a joint's markers. Columns: no section, one plane,
two planes, two planes with the second switched off, and the section hidden. Each cell is
a grid of ray picks around the element: how many of them reach it. An element that must
stay whole keeps its reach in every column; one that is cut (by decision: construction
geometry is model, not interface) loses it where the plane removes it. Every row puts the
planes through the element itself, so a plane always crosses it.

Run with tests/run_gui.sh tests/gui_test_ui.py. Ends with "UI MATRIX OK".
"""
import os
import time
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
OUT = os.path.join(ROOT, "dev", "out")
import freecad  # noqa: E402
if os.path.join(ROOT, "freecad") not in freecad.__path__:
    freecad.__path__.append(os.path.join(ROOT, "freecad"))
failures = []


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
    from PySide import QtGui
    from pivy import coin
    import Part
    import Sketcher                                     # noqa: F401
    import JointObject
    import UtilsAssembly
    import freecad.CutPlane.commands
    from freecad.CutPlane import session as S, reference as RF, scene as SC

    os.makedirs(OUT, exist_ok=True)
    freecad.CutPlane.commands.register()
    mw = Gui.getMainWindow()
    dragger_t = coin.SoType.fromName("SoDragger")
    rv = mw.findChild(QtGui.QTextEdit, "Report view")
    rv_mark = len(rv.toPlainText()) if rv is not None else 0

    def view_of(doc):
        """The document's 3D view, made the active one (taken by name: right after another
        view closed, Gui.ActiveDocument.ActiveView can still be the closed one)."""
        view = Gui.getDocument(doc.Name).mdiViewsOfType("Gui::View3DInventor")[0]
        w = view.graphicsView()
        while w is not None and not isinstance(w, QtGui.QMdiSubWindow):
            w = w.parentWidget()
        if w is not None:
            mw.findChild(QtGui.QMdiArea).setActiveSubWindow(w)
            pump(10)
        view.getCameraNode().orientation.setValue(coin.SbRotation(0.424708, 0.17592, 0.339851, 0.820473))
        pump(4)
        view.fitAll()
        pump(10)
        return view

    # ------------------------------------------------------------------ the scenes
    # A sphere, because its placement origin is its centre: the Transform tool's dragger
    # appears there, so a plane through the origin cuts the model, the sketch and the
    # dragger alike. (A box's origin is a corner, and the dragger would sit outside the cut.)
    doc = App.newDocument("CutUI")
    ball = doc.addObject("Part::Sphere", "Ball")
    ball.Radius = 22
    sk = doc.addObject("Sketcher::SketchObject", "Sketch")
    for a, b in (((-30, -30), (30, -30)), ((30, -30), (30, 30)),
                 ((30, 30), (-30, 30)), ((-30, 30), (-30, -30))):
        sk.addGeometry(Part.LineSegment(App.Vector(a[0], a[1], 0), App.Vector(b[0], b[1], 0)), False)
    # FreeCAD's Measure tool makes a document object whose nodes go into the selection root
    # after 'ObjectGroup', so the clip planes reach them. It measures a block of its own,
    # beside the rest: in the GUI a measurement on a sketch stays at "0,00 mm: Could not get
    # shape" (MeasureDistanceHandler does not resolve a sketch vertex, though the same
    # measurement computes headless), and a measurement across the ball would run pole to
    # pole, along the first plane itself, which is no test of whether it is cut.
    blk = doc.addObject("Part::Box", "Block")
    blk.Length = blk.Width = blk.Height = 30
    blk.Placement.Base = App.Vector(40, -15, -15)
    meas = doc.addObject("Measure::MeasureDistance", "M")
    meas.Element1 = (blk, ["Vertex1"])
    meas.Element2 = (blk, ["Vertex7"])
    BLOCK_MIDDLE = (55.0, 0.0, 0.0)             # where its diagonal, and the measurement, cross
    doc.recompute()
    pump(10)

    # The assembly goes in a document of its own, made now: a view made right after another
    # view closed can come back as a dead PySide wrapper (gui_test.py section 12b).
    doc2 = App.newDocument("CutUIAsm")
    asm = doc2.addObject("Assembly::AssemblyObject", "Assembly")
    jb = doc2.addObject("Part::Box", "Box1")
    jb.Length, jb.Width, jb.Height = 30, 20, 20
    jc = doc2.addObject("Part::Cylinder", "Cyl")
    jc.Radius, jc.Height = 12, 20
    jc.Placement.Base = App.Vector(60, 10, 0)
    asm.addObject(jb)
    asm.addObject(jc)
    doc2.recompute()
    jg = UtilsAssembly.getJointGroup(asm)
    # Box1 alone is grounded: a grounded part cannot be moved, and FreeCAD leaves its move
    # dragger's switch off, so the dragger row selects Cyl, which it does show.
    gnd = jg.newObject("App::FeaturePython", "GroundedJoint")
    JointObject.GroundedJoint(gnd, jb)
    JointObject.ViewProviderGroundedJoint(gnd.ViewObject)
    jt = jg.newObject("App::FeaturePython", "Joint")
    JointObject.Joint(jt, 0)                            # Fixed
    JointObject.ViewProviderJoint(jt.ViewObject)
    ctop = "Cyl.Edge%d" % (1 + max((k for k, e in enumerate(jc.Shape.Edges) if hasattr(e.Curve, "Center")),
                                   key=lambda k: jc.Shape.Edges[k].Curve.Center.z))
    # the first marker in the middle of Box1's top face
    jt.Proxy.setJointConnectors(jt, [[asm, ["Box1.Face6", "Box1.Face6"]], [asm, [ctop, ctop]]])
    doc2.recompute()
    pump(10)

    key_anchor = {}

    # ------------------------------------------------------------------ the matrix
    def matrix(view, rows):
        """Measure every row against every column in this view, and check it."""
        vp = view.graphicsView().viewport()
        rm = view.getViewer().getSoRenderManager()
        er = SC.editing_root(view)                      # Sketcher moves a sketch's nodes in here
        er_ptr = int(er.this) if er is not None else 0
        check(er is not None, "FreeCAD's 'EditingRoot' is there")
        s = S.Session.open()
        pump()
        s.show_panel(False)                             # no handle in the way of the picks

        def reaches(x, y, key, ptr):
            """Does a ray through (x, y) reach the element. The picked paths belong to the
            action: read them while it lives (one that outlives it crashes FreeCAD)."""
            rp = coin.SoRayPickAction(rm.getViewportRegion())
            rp.setPoint(coin.SbVec2s(int(x), int(vp.height() - 1 - y)))
            rp.setRadius(3)                             # a few pixels, as a user's click has
            rp.setPickAll(True)
            rp.apply(rm.getSceneGraph())
            pps = rp.getPickedPointList()
            for i in range(pps.getLength()):
                path = pps[i].getPath()
                nodes = [path.getNode(k) for k in range(path.getLength())]
                if ptr == "dragger":
                    if any(n.isOfType(dragger_t) for n in nodes):
                        return True
                elif ptr == "editing root":
                    if er_ptr and er_ptr in {int(n.this) for n in nodes}:
                        return True
                elif ptr in {int(n.this) for n in nodes}:
                    return True
            return False

        def reach(key, ptr, anchor, span, points):
            """How many sample points reach the element: the points of the row, projected to
            the screen, or else a 21 x 21 grid of span pixels around the anchor. Thin
            geometry needs its own points; a square grid misses a wireframe, and how much of
            one it happens to catch differs from one FreeCAD to the next."""
            if points is not None:
                return sum(1 for q in (s.gizmo.to_screen(np.asarray(p, float)) for p in points())
                           if reaches(q[0], q[1], key, ptr))
            c = s.gizmo.to_screen(np.asarray(anchor, float))
            step = max(span // 10, 1)
            return sum(1 for dy in range(-span, span + 1, step) for dx in range(-span, span + 1, step)
                       if reaches(c[0] + dx, c[1] + dy, key, ptr))

        def planes_through(anchor, second):
            """A plane through the anchor along +X, and a second along +Y, on or off."""
            s.set_shown(True)
            s.show_panel(False)
            while len(s.planes) > 1:
                s.remove_plane()
            s.active = 0
            s.set_reference(RF.Reference(np.asarray(anchor, float), np.array((1.0, 0, 0)),
                                         None, "x", "default plane"))
            s.planes[0].enabled = True
            if second is not None:
                s.add_plane(RF.Reference(np.asarray(anchor, float), np.array((0.0, 1.0, 0.0)),
                                         None, "y", "default plane"))
                s.planes[1].enabled = second
            s.plane_changed()
            s._update_caps()
            pump(6)

        columns = [("no section", None), ("one plane", "one"), ("two planes", "two"),
                   ("2nd plane off", "off"), ("hidden", None)]
        out("  %-38s %s" % ("", " ".join("%13s" % name for name, _ in columns)))
        for key, ptr, label, start, stop, whole, span, points in rows:
            start()
            anchor = key_anchor[key]() if key in key_anchor else (0.0, 0.0, 0.0)
            counts = []
            for name, what in columns:
                if what is None:
                    s.set_shown(False)
                else:
                    planes_through(anchor, {"one": None, "two": True, "off": False}[what])
                pump(4)
                counts.append(reach(key, ptr, anchor, span, points))
            out("  %-38s %s" % (label, " ".join("%13d" % n for n in counts)))
            view.getViewer().grabFramebuffer().save(
                os.path.join(OUT, "ui_%s.png" % label.replace(" ", "_").replace("'", "")))
            stop()
            base = max(counts[0], counts[-1])           # no section, and the section hidden
            check(base > 10, "%s: the picks reach it without a section (%d)" % (label, base))
            if whole:
                check(min(counts) >= 0.9 * base,
                      "%s stays whole under a section (%s of %d)" % (label, counts[1:4], base))
            else:
                check(max(counts[1:4]) <= 0.75 * base,
                      "%s is cut, as decided (%s of %d)" % (label, counts[1:4], base))
            check(abs(counts[0] - counts[-1]) <= 0.1 * base,
                  "%s: hiding the section gives back what it was without one (%d, %d)"
                  % (label, counts[0], counts[-1]))
        s.set_shown(True)
        s.close()
        pump(4)

    # ------------------------------------------------------------------ rows, the first scene
    view1 = view_of(doc)

    def start_transform():
        Gui.ActiveDocument.setEdit(ball.Name, 1)        # Transform, as from the context menu
        pump(10)

    def stop_edit():
        Gui.ActiveDocument.resetEdit()
        pump(10)

    def start_sketch_edit():
        Gui.ActiveDocument.setEdit(sk.Name)
        pump(10)

    def sketch_points():
        """Points along the sketch's own edges: it is a wireframe, and a square grid of
        picks catches a different share of it on each FreeCAD."""
        return [(v.x, v.y, v.z) for e in sk.Shape.Edges for v in e.discretize(12)]

    out("  the measurement reads %s" % meas.Distance)
    key_anchor[int(meas.ViewObject.RootNode.this)] = lambda: BLOCK_MIDDLE
    # The sketch's edit is the last row: while a sketch is in edit FreeCAD cannot give its
    # shape, so a measurement on it goes to "0,00 mm: Could not get shape" and stays there.
    matrix(view1, [
        ("dragger", "dragger", "the Transform tool's dragger",
         start_transform, stop_edit, True, 140, None),
        ("sketch", int(sk.ViewObject.RootNode.this), "a sketch that is not in edit",
         lambda: None, lambda: None, False, 140, sketch_points),
        (int(meas.ViewObject.RootNode.this), int(meas.ViewObject.RootNode.this),
         "a measurement", lambda: None, lambda: None, True, 140, None),
        ("editing root", "editing root", "a sketch in edit",
         start_sketch_edit, stop_edit, True, 140, None),
    ])

    # ------------------------------------------------------------------ rows, the assembly
    view2 = view_of(doc2)
    Gui.getDocument(doc2.Name).setEdit(asm.Name)        # active from here on: joints are shown
    pump(10)
    jcs = jt.ViewObject.Proxy.switch_JCS1
    marker = np.array(jcs.transform.translation.getValue().getValue(), dtype=float)
    asm_dragger = [marker]
    jroot = int(jt.ViewObject.RootNode.this)

    def select_part():
        """One part of the active assembly: that is when FreeCAD shows its move dragger.
        Its own translation is the anchor, so the planes go through the dragger itself."""
        Gui.Selection.clearSelection()
        Gui.Selection.addSelection(doc2.Name, asm.Name, "Cyl.")
        pump(10)
        sa = coin.SoSearchAction()
        sa.setType(dragger_t, True)
        sa.setSearchingAll(True)
        sa.apply(asm.ViewObject.RootNode)
        path = sa.getPath()
        node = path.getTail() if path is not None else None
        if node is not None and hasattr(node, "translation"):
            asm_dragger[0] = np.array(node.translation.getValue().getValue(), dtype=float)
        out("     the move dragger sits at %s" % np.round(asm_dragger[0], 1))

    def deselect():
        Gui.Selection.clearSelection()
        pump(8)

    key_anchor["dragger"] = lambda: asm_dragger[0]
    key_anchor[jroot] = lambda: marker
    matrix(view2, [
        ("dragger", "dragger", "the Assembly workbench's move dragger",
         select_part, deselect, True, 140, None),
        (jroot, jroot, "a joint's markers", deselect, lambda: None, True, 60, None),
    ])
    Gui.getDocument(doc2.Name).resetEdit()
    pump(6)
    App.closeDocument(doc2.Name)
    pump(10)
    App.closeDocument(doc.Name)
    pump(6)
    # What was printed while the suite ran. FreeCAD says a few things of its own here (a
    # measurement on a sketch that goes into edit, and the assembly's joint graph); none of
    # it may come from CutPlane.
    if rv is not None:
        lines = [ln for ln in rv.toPlainText()[rv_mark:].splitlines() if ln.strip()]
        ours = [ln for ln in lines if "CutPlane" in ln or "Traceback" in ln]
        for ln in lines:
            out("     FreeCAD said: %s" % ln.strip())
        check(not ours, "nothing from CutPlane in the Report view (%s)" % ours[:2])


try:
    main()
except Exception:
    out(traceback.format_exc())
    failures.append("exception")
finally:
    out("UI MATRIX " + ("OK" if not failures else "FAILED (%d): %s" % (len(failures), "; ".join(failures))))
    os._exit(0 if not failures else 1)
