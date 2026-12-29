# SPDX-License-Identifier: LGPL-2.1-or-later
"""FreeCAD commands and the workbench manipulator that shows them everywhere.

Section view opens the panel (and starts a section if there is none); it never
removes one. Toggle section view hides and shows the section and keeps it.
Remove section view (or Remove in the panel) is the only way to forget it.
"""

import sys

import FreeCAD as App
import FreeCADGui as Gui

from . import icon

TOGGLE = "CutPlane_ToggleSection"
# The commands change the view, never the document. Without a CmdType FreeCAD assumes they
# change the document too, and disables them while a task dialog is open (a sketch in edit,
# the Transform tool).
VIEW_ONLY = "Alter3DView"


def _active_3d_view():
    gdoc = Gui.ActiveDocument
    if gdoc is None:
        return None
    view = gdoc.ActiveView
    return view if hasattr(view, "getSceneGraph") else None


def _session():
    from .session import Session
    return Session


def _active_section():
    """The active view's section, without importing the session module (numpy, shapely)
    before anything has used it: then there is none."""
    mod = sys.modules.get(__package__ + ".session")
    if mod is None:
        return None
    try:
        return mod.Session.of(_active_3d_view())
    except Exception:
        return None


def _has_section():
    return _active_section() is not None


def sync_toggle():
    """Tick Toggle section view (menu entry, toolbar button) while the active view's
    section is shown. FreeCAD runs a checkable command on QAction.toggled, so the
    signals are blocked while the state is set; the buttons still follow it."""
    try:
        cmd = Gui.Command.get(TOGGLE)
        actions = cmd.getAction() if cmd is not None else []
    except Exception:
        return
    s = _active_section()
    on = s is not None and s.shown
    for a in actions:
        if a.isCheckable() and a.isChecked() != on:
            blocked = a.blockSignals(True)
            a.setChecked(on)
            a.blockSignals(blocked)


class SectionViewCommand:
    def GetResources(self):
        return {
            "Pixmap": icon("CutPlane_Section.svg"),
            "CmdType": VIEW_ONLY,
            "MenuText": "Section view",
            "ToolTip": ("Live section view: click a face, edge or datum to place the cutting plane, "
                        "drag its handles, see the cut faces filled and hatched. Opens the section's "
                        "panel, or starts a section if there is none."),
        }

    def IsActive(self):
        return _active_3d_view() is not None

    def Activated(self):
        _session().open()
        sync_toggle()


class EditSectionCommand(SectionViewCommand):
    """Before 0.2.0, the way back to the panel after Done. Section view does that now;
    the command stays for toolbars and shortcuts that users set up with it."""

    def GetResources(self):
        return {
            "Pixmap": icon("CutPlane_Edit.svg"),
            "CmdType": VIEW_ONLY,
            "MenuText": "Edit section view",
            "ToolTip": "Show the section view panel and handles again (same as Section view)",
        }


class ToggleSectionCommand:
    def GetResources(self):
        return {
            "Pixmap": icon("CutPlane_Toggle.svg"),
            "CmdType": VIEW_ONLY,
            "MenuText": "Toggle section view",
            "ToolTip": ("Hide or show the section and keep its planes and settings. "
                        "Starts a section if there is none."),
            "Accel": "Shift+X",
            "Checkable": False,
        }

    def IsActive(self):
        sync_toggle()                   # follows the active view (FreeCAD asks often)
        return _active_3d_view() is not None

    def Activated(self, *_checked):
        _session().toggle_shown()
        sync_toggle()


class RemoveSectionCommand:
    def GetResources(self):
        return {
            "Pixmap": icon("CutPlane_Remove.svg"),
            "CmdType": VIEW_ONLY,
            "MenuText": "Remove section view",
            "ToolTip": "End the section view of the active 3D view and forget its planes and part lists",
        }

    def IsActive(self):
        return _has_section()

    def Activated(self):
        _session().remove()
        sync_toggle()


class Manipulator:
    """Puts the commands into every workbench: View menu, View toolbar, context menus."""

    def modifyMenuBar(self):
        # each goes right after "Clipping plane", so the last one inserted comes first
        return [{"insert": cmd, "menuItem": "Std_ToggleClipPlane", "after": ""}
                for cmd in ("CutPlane_RemoveSection", TOGGLE, "CutPlane_SectionView")]

    def modifyToolBars(self):
        return [{"append": "CutPlane_SectionView", "toolBar": "View"},
                {"append": TOGGLE, "toolBar": "View"}]

    def modifyContextMenu(self, recipient):
        # After "Align to selection", which the 3D view's menu always has; the
        # entries from "Toggle visibility" on appear only with a selection.
        # FreeCAD asks each time it builds the menu: Toggle and Remove only with a section.
        if recipient != "View":
            return []
        cmds = ["CutPlane_SectionView"]
        if _has_section():
            cmds += [TOGGLE, "CutPlane_RemoveSection"]
        return [{"insert": cmd, "menuItem": "Std_AlignToSelection", "after": ""} for cmd in reversed(cmds)]


def register():
    Gui.addCommand("CutPlane_SectionView", SectionViewCommand())
    Gui.addCommand(TOGGLE, ToggleSectionCommand())
    Gui.addCommand("CutPlane_RemoveSection", RemoveSectionCommand())
    Gui.addCommand("CutPlane_EditSection", EditSectionCommand())
    Gui.addWorkbenchManipulator(Manipulator())
    try:
        from . import prefs
        prefs.register()
    except Exception as e:  # the commands work without the preference page
        App.Console.PrintWarning("CutPlane: no preference page: %s\n" % e)
