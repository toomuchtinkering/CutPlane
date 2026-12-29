"""Checks the installed addon (Mod/CutPlane) registers itself: run with tests/run_gui.sh."""
import os, time, traceback
fails = []
def out(*a): os.write(1, (" ".join(str(x) for x in a) + "\n").encode())
def check(c, what):
    out(("  ok   " if c else "  FAIL ") + what)
    if not c: fails.append(what)
def pump(n=10):
    from PySide import QtGui
    for _ in range(n): QtGui.QApplication.processEvents(); time.sleep(0.02)
try:
    import FreeCAD as App, FreeCADGui as Gui
    from PySide import QtGui, QtCore
    import sys
    import freecad.CutPlane as cp
    mod = os.path.join(App.getUserAppDataDir(), "Mod", "CutPlane")
    # FreeCAD 26.3 resolves symlinks before putting a Mod folder on sys.path, 1.1 does not
    check(os.path.realpath(cp.__file__).startswith(os.path.join(os.path.realpath(mod), "freecad", "CutPlane", "")),
          "freecad.CutPlane imported from the Mod folder (%s)" % cp.__file__)
    check("freecad.CutPlane.init_gui" in sys.modules, "FreeCAD ran freecad.CutPlane.init_gui at start-up")
    meta = App.Metadata(os.path.join(mod, "package.xml"))
    check(meta.Name == "CutPlane" and "other" in meta.Content, "package.xml: name CutPlane, content <other>")
    check(meta.supportsCurrentFreeCAD(), "package.xml: supports this FreeCAD (min %s)" % meta.FreeCADMin)
    check(os.path.exists(os.path.join(mod, meta.Icon)), "package.xml: icon exists (%s)" % meta.Icon)
    check([l["name"] for l in meta.License] == ["LGPL-2.1-or-later", "MIT"]
          and all(os.path.exists(os.path.join(mod, l["file"])) for l in meta.License),
          "package.xml: both licences declared, their files exist")
    check(sorted(d["package"] for d in meta.Depend) == ["numpy", "shapely"], "package.xml: depends on numpy, shapely")
    for name in ("CutPlane_SectionView", "CutPlane_ToggleSection", "CutPlane_RemoveSection", "CutPlane_EditSection"):
        check(Gui.Command.get(name) is not None, "command %s registered" % name)
    cmd = Gui.Command.get("CutPlane_ToggleSection")
    check(cmd is not None and cmd.getShortcut() == "Shift+X",
          "Toggle section view on Shift+X (%s)" % (cmd.getShortcut() if cmd else None))
    check(cmd is not None and all(a.isCheckable() for a in cmd.getAction()), "Toggle section view is checkable")
    check(Gui.Command.get("CutPlane_SectionView").getShortcut() == "", "Section view has no shortcut of its own")
    from freecad.CutPlane import prefs
    check(prefs._registered, "Edit > Preferences > CutPlane page registered at start-up")
    mw = Gui.getMainWindow()
    for wb in ("PartWorkbench", "PartDesignWorkbench", "AssemblyWorkbench"):
        try:
            Gui.activateWorkbench(wb)
        except Exception as e:
            out("  (could not activate %s: %s)" % (wb, e)); continue
        pump()
        # The View menu is found by what it holds, not by its text: FreeCAD translates its
        # menus, so on a German FreeCAD the menu bar reads "Datei, Bearbeiten, Ansicht, ...".
        # Its entries are read in the same pass: on 1.1.4 a QMenu kept from one statement to
        # the next was already deleted, FreeCAD having rebuilt the menu bar meanwhile.
        names = []
        for m in mw.menuBar().actions():
            sub = m.menu()
            if sub is None:
                continue
            try:
                entries = [a.objectName() for a in sub.actions()]
            except RuntimeError:                # that menu went while we were reading it
                continue
            if "Std_ToggleClipPlane" in entries:
                names = entries
                break
        check(bool(names), "%s: a menu holds Std_ToggleClipPlane" % wb)
        ours = [n for n in names if n.startswith("CutPlane_")]
        check(ours == ["CutPlane_SectionView", "CutPlane_ToggleSection", "CutPlane_RemoveSection"],
              "%s: View menu has Section view, Toggle, Remove, in that order (%s)" % (wb, ours))
        i = names.index("CutPlane_SectionView") if "CutPlane_SectionView" in names else -1
        check(i > 0 and names[i - 1] == "Std_ToggleClipPlane",       # its text changed in 26.3
              "%s: right after Std_ToggleClipPlane (%s)" % (wb, names[i - 1] if i > 0 else None))
        tbs = [tb for tb in mw.findChildren(QtGui.QToolBar) if tb.objectName() == "View"]
        check(any({"Section view", "Toggle section view"} <= {a.text().replace("&", "") for a in tb.actions()}
                  for tb in tbs), "%s: Section view and Toggle on the View toolbar" % wb)
    # right-click menu of the 3D view, with nothing selected and with a selection
    doc = App.newDocument("Ctx"); doc.addObject("Part::Box", "Box"); doc.recompute(); pump()
    view = Gui.ActiveDocument.ActiveView
    w = view.graphicsView()
    while w is not None and not isinstance(w, QtGui.QMdiSubWindow): w = w.parentWidget()
    mw.findChild(QtGui.QMdiArea).setActiveSubWindow(w); pump()
    view.fitAll(); pump()
    vp = view.graphicsView().viewport()

    def context_menu():
        seen = []
        def grab():
            m = QtGui.QApplication.activePopupWidget()
            if m is not None:
                seen.extend(a.text().replace("&", "") for a in m.actions())
                m.close()
        pos = QtCore.QPointF(vp.width() / 2, vp.height() / 2)
        QtCore.QTimer.singleShot(700, grab)
        for kind in (QtCore.QEvent.MouseButtonPress, QtCore.QEvent.MouseButtonRelease):
            ev = QtGui.QMouseEvent(kind, pos, vp.mapToGlobal(pos.toPoint()), QtCore.Qt.RightButton,
                                   QtCore.Qt.RightButton if kind == QtCore.QEvent.MouseButtonPress else QtCore.Qt.NoButton,
                                   QtCore.Qt.NoModifier)
            QtGui.QApplication.sendEvent(vp, ev)
        pump(60)
        return seen
    Gui.Selection.clearSelection()
    seen = context_menu()
    out("  context menu, nothing selected:", seen)
    check("Section view" in seen, "'Section view' in the 3D view's context menu with nothing selected")
    check("Toggle section view" not in seen and "Remove section view" not in seen,
          "no Toggle or Remove in the context menu without a section")
    Gui.Selection.addSelection(doc.Name, "Box", "Face6", 5, 5, 10)
    seen = context_menu()
    out("  context menu, a face selected:", seen)
    check(seen.count("Section view") == 1, "'Section view' once in the context menu with a selection")
    from freecad.CutPlane import session as S
    Gui.Selection.clearSelection()
    s = S.Session.open()
    pump()
    s.show_panel(False)                     # with the panel open, a right click would still open the menu
    pump()
    seen = context_menu()
    out("  context menu, with a section:", seen)
    i = seen.index("Section view") if "Section view" in seen else -1
    check(i >= 0 and seen[i + 1:i + 3] == ["Toggle section view", "Remove section view"],
          "with a section: Section view, Toggle and Remove in the context menu")
    s.close()
    pump()
    seen = context_menu()
    check("Remove section view" not in seen, "after Remove, no Remove in the context menu")
    # While a task dialog is open FreeCAD disables every command whose CmdType allows changes
    # to the document, and that is the default. Ours only change the view: they must work.
    doc.addObject("Sketcher::SketchObject", "Sketch")
    doc.recompute()
    s = S.Session.open()
    s.show_panel(False)
    names = ("CutPlane_SectionView", "CutPlane_ToggleSection", "CutPlane_RemoveSection")
    for obj, mode, what in (("Sketch", 0, "a sketch in edit"), ("Box", 1, "the Transform tool open")):
        Gui.ActiveDocument.setEdit(doc.getObject(obj), mode)
        pump(40)                            # FreeCAD updates its commands on a timer
        check(bool(Gui.Control.activeDialog()), "%s: a task dialog is open" % what)
        off = [n for n in names if not all(a.isEnabled() for a in Gui.Command.get(n).getAction())]
        check(not off, "%s: the commands stay enabled (disabled: %s)" % (what, off))
        shown = s.shown
        for want in (not shown, shown):
            Gui.Command.get("CutPlane_ToggleSection").getAction()[0].trigger()
            pump()
            check(s.shown == want, "%s: Toggle section view %s the section" % (what, "shows" if want else "hides"))
        Gui.ActiveDocument.resetEdit()
        Gui.Control.closeDialog()
        pump()
    s.close()
except Exception:
    out(traceback.format_exc()); fails.append("exception")
finally:
    out("INSTALL CHECK " + ("OK" if not fails else "FAILED: " + "; ".join(fails)))
    os._exit(0)
