"""CutPlane on awkward geometry: what a user's model may hold (plan step B, 2026-12-20).

A forum report found an error on a whole sphere: its poles are edges without a curve,
and snapping read them on every mouse move. This suite puts CutPlane over a zoo of such
shapes: sphere, cone (apex), torus, a revolve against its axis, a loft, a Part offset,
fillets, B-splines, a STEP round trip, a mesh, an open shell, a lone face, a helix, an
ellipse, a B-spline curve and a lone vertex. For each, shown alone, it does what a user
does, with real mouse events where a user would use the mouse:
* cuts it with two planes through its centre, updates by CutPlane's own timer, and
  checks that exactly the closed ones get cut faces;
* snaps over a grid of pixels covering it, and drags the handle's head across it
  without modifiers (so snapping is on);
* clicks a visible point of each kind of face, edge and vertex with the panel open,
  which places the plane;
* builds a plane from every face, edge and vertex as a selection would.
Pass: no exception, and no "CutPlane" line or traceback in the Report view.

Run with tests/run_gui.sh tests/gui_test_zoo.py. Ends with "ZOO TEST OK".
"""
import os
import sys
import time
import traceback
import types

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
OUT = os.path.join(ROOT, "dev", "out")
# Use this working copy of freecad/CutPlane; FreeCAD has usually found it already
# through the Mod/CutPlane link, which points here.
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


def build(doc):
    """The zoo: [(object, closed solid?)], spread on a grid."""
    import FreeCAD as App
    import Part
    import Mesh
    V = App.Vector
    zoo = []

    def feature(name, shape, at, closed):
        o = doc.addObject("Part::Feature", name)
        o.Shape = shape
        o.Placement.Base = at
        zoo.append((o, closed))
        return o

    def prim(kind, name, at, closed, **props):
        o = doc.addObject(kind, name)
        for k, v in props.items():
            setattr(o, k, v)
        o.Placement.Base = at
        zoo.append((o, closed))
        return o

    prim("Part::Sphere", "Sphere", V(0, 0, 0), True, Radius=10)
    prim("Part::Cone", "Cone", V(40, 0, 0), True, Radius1=10, Radius2=0, Height=20)
    prim("Part::Torus", "Torus", V(80, 0, 0), True, Radius1=12, Radius2=4)
    # a profile with an edge on the axis: revolved, that edge becomes degenerate poles/seams
    prof = Part.Face(Part.makePolygon([V(0, 0, 0), V(8, 0, 0), V(8, 0, 6), V(4, 0, 12), V(0, 0, 12), V(0, 0, 0)]))
    feature("RevolveAxis", prof.revolve(V(0, 0, 0), V(0, 0, 1), 360), V(120, 0, 0), True)
    feature("Revolve270", prof.revolve(V(0, 0, 0), V(0, 0, 1), 270), V(160, 0, 0), True)
    sq = Part.makePolygon([V(-7, -7, 15), V(7, -7, 15), V(7, 7, 15), V(-7, 7, 15), V(-7, -7, 15)])
    circ = Part.Wire(Part.makeCircle(8, V(0, 0, 0)))
    feature("Loft", Part.makeLoft([circ, sq], True), V(0, 40, 0), True)
    box = Part.makeBox(16, 12, 10)
    feature("Offset", box.makeOffsetShape(2.0, 1e-6, join=0), V(40, 40, 0), True)
    fb = Part.makeBox(16, 16, 12)
    fil = fb.makeFillet(3, fb.Edges)
    feature("Fillet", fil, V(80, 40, 0), True)
    feature("Nurbs", fil.toNurbs(), V(120, 40, 0), True)
    # a STEP round trip of a fused shape (what an import from another CAD gives)
    fused = Part.makeCylinder(6, 16).fuse(Part.makeSphere(7, V(0, 0, 16))).removeSplitter()
    step = os.path.join(OUT, "zoo_roundtrip.step")
    fused.exportStep(step)
    feature("Step", Part.read(step), V(0, 80, 0), True)
    m = doc.addObject("Mesh::Feature", "Mesh")
    mesh = Mesh.Mesh(Part.makeSphere(9).tessellate(0.2))
    mesh.translate(40, 80, 0)                  # points in place, the placement stays zero
    m.Mesh = mesh
    zoo.append((m, True))
    # no lid: every plane through the centre crosses the opening (one parallel to it
    # would cross the walls in a closed loop, and get a cut face, rightly)
    feature("OpenShell", Part.Shell(Part.makeBox(14, 14, 10).Faces[:5]), V(80, 80, 0), False)
    prim("Part::Plane", "Plane", V(120, 80, 0), False, Length=16, Width=12)
    prim("Part::Helix", "Helix", V(0, 120, 0), False, Pitch=4, Height=12, Radius=6)
    prim("Part::Ellipse", "Ellipse", V(40, 120, 0), False, MajorRadius=10, MinorRadius=5)
    bs = Part.BSplineCurve()
    bs.interpolate([V(0, 0, 0), V(5, 8, 2), V(10, -3, 6), V(16, 4, 0)])
    feature("BSplineCurve", bs.toShape(), V(80, 120, 0), False)
    prim("Part::Vertex", "Point", V(120, 120, 0), False, X=0, Y=0, Z=0)
    doc.recompute()
    return zoo


def main():
    import numpy as np
    import FreeCAD as App
    import FreeCADGui as Gui
    from PySide import QtCore, QtGui
    from pivy import coin
    import freecad.CutPlane.commands
    from freecad.CutPlane import session as S, reference as RF

    os.makedirs(OUT, exist_ok=True)
    freecad.CutPlane.commands.register()
    mw = Gui.getMainWindow()
    rv = mw.findChild(QtGui.QTextEdit, "Report view")
    check(rv is not None, "FreeCAD's Report view is there")
    mark = [len(rv.toPlainText()) if rv else 0]

    def report_lines():
        """CutPlane lines and tracebacks in the Report view since the last call."""
        if rv is None:
            return []
        text = rv.toPlainText()
        new, mark[0] = text[mark[0]:], len(text)
        return [ln for ln in new.splitlines() if "CutPlane" in ln or "Traceback" in ln]

    doc = App.newDocument("CutZoo")
    zoo = build(doc)
    pump(10)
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
    built = report_lines()
    check(not built, "building the zoo printed nothing from CutPlane (%s)" % built[:2])
    s = S.Session.open()
    pump()
    g = s.gizmo
    vp = g.widget
    L, NB = QtCore.Qt.LeftButton, QtCore.Qt.NoButton

    def send(kind, x, y, buttons, button=NB):
        pos = QtCore.QPointF(x, y)
        QtGui.QApplication.sendEvent(vp, QtGui.QMouseEvent(kind, pos, vp.mapToGlobal(pos.toPoint()),
                                                           button, buttons, QtCore.Qt.NoModifier))

    def settle(limit=3.0):
        """Let CutPlane's own timer do the update, as for a user."""
        t_end = time.time() + limit
        pump(2)
        while time.time() < t_end and (s.timer.isActive() or s.scene_dirty):
            pump(2)
        pump(2)

    def info_at(x, y):
        dpr = vp.devicePixelRatioF()
        try:
            return view.getObjectInfo((int(x * dpr), int((vp.height() - 1 - y) * dpr))) or {}
        except Exception:
            return {}

    def pixel_for(obj, elem, pts):
        """A pixel where FreeCAD's pick gives obj.elem, from candidate 3D points on it."""
        for p in pts:
            q = g.to_screen(np.asarray(p, dtype=float))
            if not (5 <= q[0] < vp.width() - 5 and 5 <= q[1] < vp.height() - 5):
                continue
            # a few pixels around it as well: on 1.1.4 a lone vertex answered at none of the
            # five pixels a projected point and its neighbours give
            for dx, dy in sorted(((a, b) for a in range(-3, 4) for b in range(-3, 4)),
                                 key=lambda d: (abs(d[0]) + abs(d[1]), d)):
                info = info_at(q[0] + dx, q[1] + dy)
                if info.get("Object") == obj.Name and info.get("Component") == elem:
                    return (q[0] + dx, q[1] + dy)
        return None

    def candidates(shape, kind, i):
        """3D points on face/edge/vertex i of shape (global)."""
        if kind == "Face":
            f = shape.Faces[i]
            u0, u1, v0, v1 = f.ParameterRange
            pts = []
            for a in (0.5, 0.3, 0.7, 0.15, 0.85):
                for b in (0.5, 0.3, 0.7, 0.15, 0.85):
                    try:
                        p = f.valueAt(u0 + a * (u1 - u0), v0 + b * (v1 - v0))
                        if f.isInside(p, 1e-6, True):
                            pts.append((p.x, p.y, p.z))
                    except Exception:
                        pass
            return pts
        if kind == "Edge":
            e = shape.Edges[i]
            if e.Degenerated:
                return []
            return [tuple(e.valueAt(e.FirstParameter + t * (e.LastParameter - e.FirstParameter)))
                    for t in (0.5, 0.35, 0.65, 0.2, 0.8)]
        v = shape.Vertexes[i].Point
        return [(v.x, v.y, v.z)]

    def type_of(shape, kind, i):
        try:
            if kind == "Face":
                return type(shape.Faces[i].Surface).__name__
            if kind == "Edge":
                e = shape.Edges[i]
                return "degenerate" if e.Degenerated else type(e.Curve).__name__
        except Exception as ex:
            return "unreadable (%s)" % type(ex).__name__
        return "vertex"

    cam_right = None
    for obj, closed in zoo:
        t_obj = time.time()
        out("--", obj.Name)
        for o, _ in zoo:
            o.ViewObject.Visibility = o is obj
        settle()                        # CutPlane's timer re-reads the scene: its plane frame
        view.fitAll()                   # spans the shown objects only, as Fit all sees them
        pump(6)
        if cam_right is None:
            r = view.getCameraNode().orientation.getValue()
            cam_right = np.array(r.multVec(coin.SbVec3f(1, 0, 0)).getValue(), dtype=float)
            toward = np.array(r.multVec(coin.SbVec3f(0, 0, 1)).getValue(), dtype=float)
        bb = obj.Mesh.BoundBox if obj.TypeId.startswith("Mesh") else obj.Shape.BoundBox
        c = np.array((bb.Center.x, bb.Center.y, bb.Center.z), dtype=float)
        diag = max(float(bb.DiagonalLength), 1.0)
        key = (doc.Name, obj.Name)
        far = RF.Reference(c + cam_right * 3 * diag, cam_right, None, "far", "default plane")
        errors = []
        s.show_panel(True)

        # 1. cut through the centre, square and tilted; CutPlane's timer updates
        for n in ((1.0, 0, 0), (0.6, 0.5, 0.62)):
            s.set_reference(RF.Reference(c, n, None, "centre", "default plane"))
            settle()
            cut = key in set(s.cut_keys.get(0, []))
            check(cut == closed, "%s: cut faces with the plane %s: %s (expected %s)"
                  % (obj.Name, n, cut, closed))

        # 2. snapping over the object: as each mouse move of a drag does
        corners = [(x, y, z) for x in (bb.XMin, bb.XMax) for y in (bb.YMin, bb.YMax) for z in (bb.ZMin, bb.ZMax)]
        scr = np.array([g.to_screen(np.asarray(p, dtype=float)) for p in corners])
        x0, y0 = np.maximum(scr.min(axis=0), 2)
        x1, y1 = np.minimum(scr.max(axis=0), (vp.width() - 3, vp.height() - 3))
        step = max(9.0, float(np.sqrt((x1 - x0) * (y1 - y0) / 400.0)))   # about 400 points a pass
        snaps = tried = 0
        for plane in (far, None):              # whole, then cut through the centre
            if plane is not None:
                s.set_reference(plane)
            else:
                s.set_reference(RF.Reference(c, (1.0, 0, 0), None, "centre", "default plane"))
            settle()
            for y in np.arange(y0, y1, step):
                for x in np.arange(x0, x1, step):
                    tried += 1
                    try:
                        if s.inference_point(float(x), float(y), vp) is not None:
                            snaps += 1
                    except Exception as e:
                        errors.append("snap at (%d, %d): %r" % (x, y, e))
        out("     snapping: %d of %d pixels snapped (%.1f s)" % (snaps, tried, time.time() - t_obj))

        # 3. real drags without a modifier (snapping on), as in the forum report: the stem
        # turned 20 degrees from the view, the head dragged out until the object is whole
        # and to and fro there, then the small white ball dragged across the whole object.
        # (The cursor over the removed side sees nothing: picks pass the clipped part and
        # stop on the cap.)
        R = diag / 2
        n = toward * np.cos(np.radians(20)) + cam_right * np.sin(np.radians(20))
        s.set_reference(RF.Reference(c, n, None, "centre", "default plane"))
        settle()
        p0 = s.planes[0]

        def head_at(t):
            return g.to_screen(g.head_point(types.SimpleNamespace(origin=c + n * t, n=n)))

        def drag(path):
            send(QtCore.QEvent.MouseMove, path[0][0], path[0][1], NB)
            pump(2)
            send(QtCore.QEvent.MouseButtonPress, path[0][0], path[0][1], L, L)
            pump(2)
            for p, q in zip(path, path[1:]):
                for t in np.linspace(0, 1, 4)[1:]:
                    m = p + (q - p) * t
                    send(QtCore.QEvent.MouseMove, m[0], m[1], L)
                    pump(1)
            send(QtCore.QEvent.MouseButtonRelease, path[-1][0], path[-1][1], NB, L)
            settle()

        drag([head_at(t * R) for t in np.r_[np.linspace(0, 1.5, 7), np.linspace(1.5, 1.05, 4)[1:],
                                            np.linspace(1.05, 1.5, 4)[1:], 1.2]])
        off = s.planes[0].offset()
        check(off > 0.8 * R, "%s: the head drag moves the plane (offset %.2f)" % (obj.Name, off))
        s.set_reference(RF.Reference(c + n * 1.3 * R, n, None, "outside", "default plane"))
        settle()
        o0 = g.to_screen(s.planes[0].origin)
        zig = [o0]
        for k, y in enumerate(np.linspace(y0, y1, 4)):
            zig += [np.array((x0, y)), np.array((x1, y))][::1 if k % 2 == 0 else -1]
        drag(zig)
        moved = np.linalg.norm(s.planes[0].origin - (c + n * 1.3 * R))
        check(moved > 1e-3 * R, "%s: the white ball's drag moves the plane (by %.2f)" % (obj.Name, moved))

        out("     drags done (%.1f s)" % (time.time() - t_obj))
        # 4. every face, edge and vertex as a selection would give it
        shape = None if obj.TypeId.startswith("Mesh") else obj.Shape
        kinds = (("Face", len(shape.Faces)), ("Edge", len(shape.Edges)), ("Vertex", len(shape.Vertexes))) \
            if shape is not None else ()
        made = total = 0
        none = []
        for kind, count in kinds:
            for i in range(count):
                total += 1
                sub = "%s%d" % (kind, i + 1)
                pts = candidates(shape, kind, i)
                picked = np.array(pts[0]) if pts else None
                try:
                    ref = RF.from_selection(obj, sub, picked, s.toward(), None)
                    made += ref is not None
                    if ref is None and type_of(shape, kind, i) != "degenerate":
                        none.append(sub)
                except Exception as e:
                    errors.append("from_selection %s: %r" % (sub, e))
        if shape is not None:
            out("     from a selection: %d of %d elements give a plane" % (made, total))
            check(not none, "%s: every element but a degenerate edge gives a plane (none from %s)"
                  % (obj.Name, none[:4]))

        # 5. real clicks with the panel open: one visible element of each kind and type
        clicked, placed = 0, 0
        groups = {}                     # (kind, type) -> element indices
        if shape is not None:
            for kind, count in kinds:
                for i in range(count):
                    groups.setdefault((kind, type_of(shape, kind, i)), []).append(i)
        else:
            groups[("Facet", "mesh facet")] = [0]
        for (kind, typ), idx in groups.items():
            s.set_reference(far)        # the last click placed it: the whole object again
            settle()
            xy = None
            for i in idx[:12]:          # the first one visible from here
                if kind == "Facet":
                    q = g.to_screen(c)
                    info = info_at(q[0], q[1])
                    xy = q if info.get("Object") == obj.Name else None
                    elem = info.get("Component", "")
                else:
                    elem = "%s%d" % (kind, i + 1)
                    xy = pixel_for(obj, elem, candidates(shape, kind, i))
                if xy is not None:
                    break
            if xy is None:
                if typ != "degenerate":
                    out("     no %s (%s) visible from here" % (kind.lower(), typ))
                continue
            clicked += 1
            send(QtCore.QEvent.MouseMove, xy[0], xy[1], NB)
            pump(2)
            send(QtCore.QEvent.MouseButtonPress, xy[0], xy[1], L, L)
            pump(2)
            send(QtCore.QEvent.MouseButtonRelease, xy[0], xy[1], NB, L)
            settle()
            lab = s.planes[0].ref.label
            ok = lab != "far"
            placed += ok
            out("     click on %s (%s): %s" % (elem, typ, "plane %r" % lab if ok else "no plane"))
        if clicked == 0 and shape is not None and not shape.Faces and not shape.Edges:
            # a lone Part::Vertex: on 1.1.4 FreeCAD's own pick reports nothing anywhere on it,
            # so there is nothing to click. Its other checks (no exception, nothing in the
            # Report view, snapping, the drags) still hold. On 26.3 it is clickable.
            out("     nothing to click: this FreeCAD does not pick a lone vertex")
        else:
            check(clicked > 0, "%s: something to click on" % obj.Name)
        lines = report_lines()
        check(not errors and not lines, "%s: no error (%d raised: %s; Report view: %s)"
              % (obj.Name, len(errors), errors[:2], lines[:3]))
        s.set_reference(RF.Reference(c, (1.0, 0, 0), None, "centre", "default plane"))
        settle()
        view.getViewer().grabFramebuffer().save(os.path.join(OUT, "zoo_%s.png" % obj.Name))
        out("     %.1f s" % (time.time() - t_obj))

    s.close()
    App.closeDocument(doc.Name)
    pump(6)
    lines = report_lines()
    check(not lines, "closing printed nothing from CutPlane (%s)" % lines[:2])


try:
    main()
except Exception:
    out(traceback.format_exc())
    failures.append("exception")
finally:
    out("ZOO TEST " + ("OK" if not failures else "FAILED (%d): %s" % (len(failures), "; ".join(failures))))
    os._exit(0 if not failures else 1)
