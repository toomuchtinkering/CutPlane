# SPDX-License-Identifier: LGPL-2.1-or-later
"""Coin nodes: clip planes, section caps, plane outlines, excluded parts.

Layout under FreeCAD's SoFCUnifiedSelection (the node that holds every
object):

    [0] CutPlaneRoot (separator, so nothing in it is clipped)
          excluded   parts that are not sectioned, drawn again unclipped
          uncut      FreeCAD's controls (draggers, assembly joints), drawn again
                     only where the section removes them: one piece per plane
                     that is on, i clipped to the removed side of plane i and the
                     kept side of the planes before it (A', A and B', A and B
                     and C': disjoint, so nothing is drawn twice)
          caps       one separator per plane, clipped by the *other* planes
          tools      FreeCAD's SoSkipBoundingGroup: View > Fit all leaves it out
            outline    plane outlines
            handles    the gizmo (added by gizmo.py)
    [1...] FreeCAD's own nodes: lights, dimensions, then
    [i] 'GroupOnTop' (separator: what is drawn on top when selected)
          [0] CutPlaneClip (the same group as below)
          [1...] FreeCAD's
    [j] 'EditingRoot' (separator: what FreeCAD shows for an edit)
    [k] CutPlaneClip (group, so the clip planes affect what follows)
    [k+1] 'ObjectGroup', the document's objects

FreeCAD 1.1 and 26.3 build the selection root this way. The clip planes cut the
objects and their on-top copies but not the editing root: the Transform tool's
dragger stays whole and can be grabbed, and a sketch in edit is shown whole (as
FreeCAD's own clipping plane does). Without an 'ObjectGroup' (another FreeCAD) the
clip planes go right after CutPlaneRoot and cut everything. The controls among the
objects (the Assembly workbench's move dragger in the active assembly's root, its joint
markers) can't be taken out of the clip planes' reach, so 'uncut' draws them again where
they are cut: on the kept side a click still reaches FreeCAD's own, on the removed side
the copy, which is the same node and drags the same way.

Coin keeps the side a clip plane's normal points to; the section normal
points to the removed side, so the clip plane gets the negated normal.
"""

import numpy as np
from pivy import coin

from . import geom, scene

MAX_PLANES = 3
# The cut-face outline is a strip of triangles inside the face (geom.outline_strip),
# because some OpenGL drivers draw every line 1 px wide (VMware SVGA reports a line
# width range of 1..1); a 1 px line marks the exact edge on top of it. Depth order
# on the plane, back to front: fill, hatch lines, outline strip, overlaps. Polygon
# offset scales with the slope of a tilted cap, which the small lifts along the
# normal (eps) cannot cover.
FILL_OFFSET = (2.0, 1.0)            # (factor, units)
STRIP_OFFSET = (-1.0, -1.0)
OVERLAP_OFFSET = (-2.0, -1.0)


def _skip_bounding_group():
    """A group that FreeCAD's Fit all leaves out, as it does its axis cross: Gui::SoSkipBoundingGroup
    in its default mode. Fit all sets the skip element; other bounding boxes, such as the one the
    camera's near and far planes are fitted to, still include it. A plain group elsewhere."""
    kind = coin.SoType.fromName("SoSkipBoundingGroup")
    if not kind.isBad():
        try:
            node = kind.createInstance()
            if node is not None and hasattr(node, "addChild"):
                return node
        except Exception:
            pass
    return coin.SoGroup()


def _offset(factor_units):
    po = coin.SoPolygonOffset()
    po.factor, po.units = factor_units
    return po


def _sbvec(a):
    return coin.SbVec3f(float(a[0]), float(a[1]), float(a[2]))


_NUMPY_OK = [None]          # does this pivy accept numpy arrays in setValues?


def _set_points(coord_node, pts):
    pts = np.asarray(pts, dtype=float).reshape(-1, 3)
    coord_node.point.setNum(len(pts))
    if not len(pts):
        return
    if _NUMPY_OK[0] is not False:
        try:
            coord_node.point.setValues(0, len(pts), np.ascontiguousarray(pts, dtype=np.float32))
            if _NUMPY_OK[0] is None:            # check once that the values arrived
                v = coord_node.point[len(pts) - 1].getValue()
                _NUMPY_OK[0] = bool(np.allclose(v, pts[-1], rtol=1e-5, atol=1e-5 * (1 + abs(pts[-1]).max())))
                if not _NUMPY_OK[0]:
                    coord_node.point.setValues(0, len(pts), pts.tolist())
            return
        except Exception:
            _NUMPY_OK[0] = False
    coord_node.point.setValues(0, len(pts), pts.tolist())


def darker(c, f):
    return tuple(max(0.0, min(1.0, x * f)) for x in c)


def line_color(c, f=0.3):
    """Colour for hatch and outline lines on a cap of colour c: dark on light parts,
    light on dark ones, so the lines always show."""
    lum = 0.299 * c[0] + 0.587 * c[1] + 0.114 * c[2]
    if lum > 0.28:
        return darker(c, f)
    return tuple(min(1.0, 0.55 + 0.45 * x) for x in c)


class PlaneCaps:
    """Nodes of one plane's caps: fill, overlap fill, hatch, outline."""

    def __init__(self):
        self.sep = coin.SoSeparator()
        self.clips = coin.SoGroup()          # the other planes' clip nodes
        self.sep.addChild(self.clips)

        hints = coin.SoShapeHints()
        hints.vertexOrdering = coin.SoShapeHints.COUNTERCLOCKWISE
        hints.shapeType = coin.SoShapeHints.UNKNOWN_SHAPE_TYPE   # two-sided lighting
        self.sep.addChild(hints)

        # fill: one material and one face set per colour (_fill), over shared points
        fill = coin.SoSeparator()
        self.sep.addChild(fill)
        fill.addChild(_offset(FILL_OFFSET))
        self.normal = coin.SoNormal()
        fill.addChild(self.normal)
        nb = coin.SoNormalBinding()
        nb.value = coin.SoNormalBinding.OVERALL
        fill.addChild(nb)
        self.fill_coords = coin.SoCoordinate3()
        fill.addChild(self.fill_coords)
        self.fills = coin.SoGroup()
        self._filled = []                    # (colour, first point, triangles) per face set in it
        fill.addChild(self.fills)

        # lines and overlaps: unlit
        lines = coin.SoSeparator()
        self.sep.addChild(lines)
        lm = coin.SoLightModel()
        lm.model = coin.SoLightModel.BASE_COLOR
        lines.addChild(lm)

        ov = coin.SoSeparator()
        lines.addChild(ov)
        ov.addChild(_offset(OVERLAP_OFFSET))
        self.ov_color = coin.SoBaseColor()
        self.ov_color.rgb.setValue(0.95, 0.1, 0.1)
        ov.addChild(self.ov_color)
        self.ov_coords = coin.SoCoordinate3()
        ov.addChild(self.ov_coords)
        self.ov = coin.SoIndexedFaceSet()
        ov.addChild(self.ov)

        hatch = coin.SoSeparator()
        lines.addChild(hatch)
        hs = coin.SoDrawStyle()
        hs.lineWidth = 1.0
        hatch.addChild(hs)
        self.hatch_color = coin.SoBaseColor()
        hatch.addChild(self.hatch_color)
        hb = coin.SoMaterialBinding()
        hb.value = coin.SoMaterialBinding.PER_FACE        # for line sets: one colour per polyline
        hatch.addChild(hb)
        self.hatch_coords = coin.SoCoordinate3()
        hatch.addChild(self.hatch_coords)
        self.hatch = coin.SoLineSet()
        hatch.addChild(self.hatch)

        strip = coin.SoSeparator()
        lines.addChild(strip)
        strip.addChild(_offset(STRIP_OFFSET))
        self.strip_color = coin.SoBaseColor()
        strip.addChild(self.strip_color)
        sb = coin.SoMaterialBinding()
        sb.value = coin.SoMaterialBinding.PER_PART       # triangle strips: one colour per strip
        strip.addChild(sb)
        self.strip_coords = coin.SoCoordinate3()
        strip.addChild(self.strip_coords)
        self.strip = coin.SoTriangleStripSet()
        strip.addChild(self.strip)

        outl = coin.SoSeparator()
        lines.addChild(outl)
        self.outline_style = coin.SoDrawStyle()
        self.outline_style.lineWidth = 1.0
        outl.addChild(self.outline_style)
        self.outline_color = coin.SoBaseColor()
        outl.addChild(self.outline_color)
        ob = coin.SoMaterialBinding()
        ob.value = coin.SoMaterialBinding.PER_FACE        # PER_PART would be per segment
        outl.addChild(ob)
        self.outline_coords = coin.SoCoordinate3()
        outl.addChild(self.outline_coords)
        self.outline = coin.SoLineSet()
        outl.addChild(self.outline)
        self.clear()

    def clear(self):
        for c in (self.fill_coords, self.ov_coords, self.hatch_coords, self.strip_coords, self.outline_coords):
            c.point.setNum(0)
        self.fills.removeAllChildren()
        self._filled = []
        self.ov.coordIndex.setNum(0)
        for ls in (self.hatch, self.strip, self.outline):
            ls.numVertices.setNum(0)

    def set_clips(self, clip_nodes):
        self.clips.removeAllChildren()
        for c in clip_nodes:
            self.clips.addChild(c)

    @staticmethod
    def _index(faceset, first, m):
        """Make faceset draw m triangles from consecutive points, starting at point first."""
        idx = np.full((m, 4), -1, dtype=np.int64)
        idx[:, :3] = first + np.arange(3 * m).reshape(m, 3)
        faceset.coordIndex.setNum(4 * m)
        if m:
            faceset.coordIndex.setValues(0, 4 * m, idx.reshape(-1).tolist())

    def _fill(self, fills):
        """The cut faces: one material and one face set per colour. A single face set with a
        list of colours does not do: Coin takes only the diffuse colour per face, and the
        first emissive (and ambient) one for all, which tinted every cut face with the
        colour of the first part. What has not changed since the last call is left alone: in
        a drag that is every colour and, for prismatic parts, every index."""
        by_color = {}
        for t, c in fills:
            if len(t):
                by_color.setdefault(tuple(float(x) for x in c), []).append(t)
        n = len(by_color)
        while self.fills.getNumChildren() > 2 * n:
            self.fills.removeChild(self.fills.getNumChildren() - 1)
        while self.fills.getNumChildren() < 2 * n:
            self.fills.addChild(coin.SoMaterial())
            self.fills.addChild(coin.SoIndexedFaceSet())
        old = self._filled[:n] + [(None, None, None)] * (n - len(self._filled))
        self._filled = []
        if not n:
            self.fill_coords.point.setNum(0)
            return
        _set_points(self.fill_coords, np.concatenate([t for ts in by_color.values() for t in ts]).reshape(-1, 3))
        first = 0
        for k, (c, ts) in enumerate(by_color.items()):
            m = sum(len(t) for t in ts)
            if old[k][0] != c:
                # lit with the plane normal like a face, plus some ambient and emissive light
                # so a cap turned away from the light still reads clearly
                mat = self.fills.getChild(2 * k)
                mat.diffuseColor.setValue(*c)
                mat.ambientColor.setValue(*(x * 0.35 for x in c))
                mat.emissiveColor.setValue(*(x * 0.3 for x in c))
                mat.specularColor.setValue(0.08, 0.08, 0.08)
            if old[k][1:] != (first, m):
                self._index(self.fills.getChild(2 * k + 1), first, m)
            self._filled.append((c, first, m))
            first += 3 * m

    def show(self, normal, fills, overlap, hatches, outlines, strips=()):
        """fills: [(tris3d (m,3,3), color)], overlap: tris3d, hatches: [(segs3d (k,2,3), color)],
        outlines: [(loops3d list, color)], strips: [(points3d (N,3), counts, color)], the wide
        outline as triangle strips (geom.outline_strip)."""
        self.normal.vector.setValue(_sbvec(normal))
        self._fill(fills)

        ov = overlap if overlap is not None else np.zeros((0, 3, 3))
        _set_points(self.ov_coords, ov.reshape(-1, 3))
        self._index(self.ov, 0, len(ov))

        segs, cols = [], []
        for s, c in hatches:
            if len(s):
                segs.append(s)
                cols += [c] * len(s)
        if segs:
            alls = np.concatenate(segs)
            _set_points(self.hatch_coords, alls.reshape(-1, 3))
            self.hatch.numVertices.setNum(len(alls))
            self.hatch.numVertices.setValues(0, len(alls), [2] * len(alls))
            self.hatch_color.rgb.setNum(len(cols))
            self.hatch_color.rgb.setValues(0, len(cols), [list(c) for c in cols])
        else:
            self.hatch_coords.point.setNum(0)
            self.hatch.numVertices.setNum(0)

        strips = [(V, n, c) for V, n, c in strips if len(n)]
        if strips:
            _set_points(self.strip_coords, np.concatenate([V for V, _, _ in strips]))
            counts = np.concatenate([n for _, n, _ in strips]).tolist()
            self.strip.numVertices.setNum(len(counts))
            self.strip.numVertices.setValues(0, len(counts), counts)
            cols = [list(c) for _, n, c in strips for _ in range(len(n))]
            self.strip_color.rgb.setNum(len(cols))
            self.strip_color.rgb.setValues(0, len(cols), cols)
        else:
            self.strip_coords.point.setNum(0)
            self.strip.numVertices.setNum(0)

        pts, counts, ocols = [], [], []
        for loops, c in outlines:
            for L in loops:
                if len(L) < 2:
                    continue
                pts.append(np.concatenate((L, L[:1])))
                counts.append(len(L) + 1)
                ocols.append(c)
        if pts:
            _set_points(self.outline_coords, np.concatenate(pts))
            self.outline.numVertices.setNum(len(counts))
            self.outline.numVertices.setValues(0, len(counts), counts)
            self.outline_color.rgb.setNum(len(ocols))
            self.outline_color.rgb.setValues(0, len(ocols), [list(c) for c in ocols])
        else:
            self.outline_coords.point.setNum(0)
            self.outline.numVertices.setNum(0)


class Renderer:
    def __init__(self, sel_root):
        self.sel = sel_root
        self.root = coin.SoSeparator()
        self.root.setName("CutPlaneRoot")
        self.excluded = coin.SoSeparator()
        self.uncut = coin.SoSeparator()
        self.caps_root = coin.SoSeparator()
        self.outline_root = coin.SoSeparator()
        self.handles = coin.SoSeparator()
        tools = _skip_bounding_group()      # the frame and the handle: not part of the model
        tools.addChild(self.outline_root)
        tools.addChild(self.handles)
        for n in (self.excluded, self.uncut, self.caps_root, tools):
            self.root.addChild(n)

        self.clip_group = coin.SoGroup()
        self.clip_group.setName("CutPlaneClip")
        self.clips = []
        self.flipped = []                   # the same planes keeping the removed side
        for _ in range(MAX_PLANES):
            c = coin.SoClipPlane()
            c.on = False
            self.clips.append(c)
            self.clip_group.addChild(c)
            f = coin.SoClipPlane()
            f.on = False
            self.flipped.append(f)
        self.uncut_items = coin.SoGroup()   # shared by the pieces of 'uncut'
        self._uncut_keys = None
        self._pieces_on = None

        self.caps = []
        for _ in range(MAX_PLANES):
            pc = PlaneCaps()
            self.caps.append(pc)
            self.caps_root.addChild(pc.sep)

        self._build_outline()
        self._excluded_keys = None
        self.attach()

    def _on_top(self):
        i = scene.named_child(self.sel, "GroupOnTop")
        return self.sel.getChild(i) if i >= 0 else None

    def _build_outline(self):
        lm = coin.SoLightModel()
        lm.model = coin.SoLightModel.BASE_COLOR
        self.outline_root.addChild(lm)
        pick = coin.SoPickStyle()
        pick.style = coin.SoPickStyle.UNPICKABLE
        self.outline_root.addChild(pick)
        ds = coin.SoDrawStyle()
        ds.lineWidth = 1.0              # dashed as geometry (set_frame): no linePattern, see there
        self.outline_root.addChild(ds)
        self.outline_color = coin.SoBaseColor()
        self.outline_color.rgb.setValue(1.0, 0.55, 0.0)
        self.outline_root.addChild(self.outline_color)
        self.outline_coords = coin.SoCoordinate3()
        self.outline_root.addChild(self.outline_coords)
        self.outline_lines = coin.SoLineSet()
        self.outline_root.addChild(self.outline_lines)
        self.outline_lines.numVertices.setNum(0)

    def remove(self):
        """Take the section out of the scene (also to hide it: attach puts it back)."""
        for parent, n in ((self.sel, self.root), (self.sel, self.clip_group),
                          (self._on_top(), self.clip_group)):
            try:
                idx = parent.findChild(n) if parent is not None else -1
                if idx >= 0:
                    parent.removeChild(idx)
            except Exception:
                pass

    def attach(self):
        """Put the section into the scene (see the module notes for where)."""
        if self.sel.findChild(self.root) < 0:
            self.sel.insertChild(self.root, 0)
        if self.sel.findChild(self.clip_group) >= 0:
            return
        objects = scene.named_child(self.sel, "ObjectGroup")
        if objects < 0:
            self.sel.insertChild(self.clip_group, self.sel.findChild(self.root) + 1)
            return
        self.sel.insertChild(self.clip_group, objects)
        top = self._on_top()
        if top is not None and self.sel.findChild(top) < objects and top.findChild(self.clip_group) < 0:
            top.insertChild(self.clip_group, 0)

    # -- clip planes -------------------------------------------------------
    def set_planes(self, planes, slack):
        """planes: objects with origin, n and enabled. slack moves each plane a hair to the
        removed side. A plane that is off clips nothing and has no cap."""
        on = [k < len(planes) and getattr(planes[k], "enabled", True) for k in range(len(self.clips))]
        for k, (c, f) in enumerate(zip(self.clips, self.flipped)):
            if on[k]:
                p = planes[k]
                d = float(np.dot(p.n, p.origin)) + slack
                c.plane.setValue(coin.SbPlane(_sbvec(-p.n), -d))        # keeps n.x <= d
                f.plane.setValue(coin.SbPlane(_sbvec(p.n), d))          # keeps n.x >= d
            c.on = on[k]
            f.on = on[k]
        for k, pc in enumerate(self.caps):
            pc.set_clips([self.clips[j] for j in range(len(self.clips)) if j != k and on[j]])
            if not on[k]:
                pc.clear()
        self._set_pieces([k for k in range(len(self.clips)) if on[k]])

    def _set_pieces(self, on):
        """The removed region, the union of the planes' removed sides, as disjoint pieces:
        piece i keeps the removed side of plane on[i] and the kept side of the planes before."""
        on = tuple(on)
        if on == self._pieces_on:
            return
        self._pieces_on = on
        self.uncut.removeAllChildren()
        for i, k in enumerate(on):
            piece = coin.SoSeparator()
            for j in on[:i]:
                piece.addChild(self.clips[j])
            piece.addChild(self.flipped[k])
            piece.addChild(self.uncut_items)
            self.uncut.addChild(piece)

    # -- outlines of the planes --------------------------------------------
    def set_frame(self, dashes):
        """The plane frame: dashes (m, 2, 3) from geom.dash_polygon, or None. VMware's SVGA
        driver draws stippled lines (SoDrawStyle.linePattern) in the wrong place once the
        view turns, further off the more it turns; plain segments it draws right."""
        if dashes is not None and len(dashes):
            _set_points(self.outline_coords, np.asarray(dashes, dtype=float).reshape(-1, 3))
            m = len(dashes)
            self.outline_lines.numVertices.setNum(m)
            self.outline_lines.numVertices.setValues(0, m, [2] * m)
        else:
            self.outline_coords.point.setNum(0)
            self.outline_lines.numVertices.setNum(0)

    # -- what is not cut ------------------------------------------------------
    def set_uncut(self, items):
        """items: [(key, node, 4x4 matrix)] (scene.SceneMeshes.controls), drawn again where
        the section removes them."""
        keys = tuple((k, tuple(np.round(M, 9).reshape(-1))) for k, _, M in items)
        if keys == self._uncut_keys:
            return
        self._uncut_keys = keys
        self.uncut_items.removeAllChildren()
        for _key, node, M in items:
            sep = coin.SoSeparator()
            mt = coin.SoMatrixTransform()
            mt.matrix.setValue(coin.SbMatrix(*[float(x) for x in M.T.reshape(-1)]))
            sep.addChild(mt)
            sep.addChild(node)
            self.uncut_items.addChild(sep)

    # -- excluded parts ------------------------------------------------------
    def set_excluded(self, items):
        """items: [(key, node, 4x4 matrix)] parts drawn unclipped over their clipped original."""
        keys = tuple((k, tuple(np.round(M, 9).reshape(-1))) for k, _, M in items)
        if keys == self._excluded_keys:
            return
        self._excluded_keys = keys
        self.excluded.removeAllChildren()
        for _key, node, M in items:
            sep = coin.SoSeparator()
            mt = coin.SoMatrixTransform()
            mt.matrix.setValue(coin.SbMatrix(*[float(x) for x in M.T.reshape(-1)]))
            sep.addChild(mt)
            sep.addChild(node)
            self.excluded.addChild(sep)


def box_section(lo, hi, origin, n, grow=0.04):
    """Polygon where the plane cuts the box [lo, hi] (grown a little), or an empty array."""
    lo, hi = np.asarray(lo, float), np.asarray(hi, float)
    pad = (hi - lo) * grow + 1e-9
    lo, hi = lo - pad, hi + pad
    n = geom.unit(n)
    d = float(np.dot(n, origin))
    corners = np.array([[x, y, z] for x in (lo[0], hi[0]) for y in (lo[1], hi[1]) for z in (lo[2], hi[2])])
    s = corners @ n - d
    edges = [(0, 1), (2, 3), (4, 5), (6, 7), (0, 2), (1, 3), (4, 6), (5, 7), (0, 4), (1, 5), (2, 6), (3, 7)]
    pts = []
    for a, b in edges:
        if (s[a] >= 0) != (s[b] >= 0):
            t = s[a] / (s[a] - s[b])
            pts.append(corners[a] + t * (corners[b] - corners[a]))
    if len(pts) < 3:
        return np.zeros((0, 3))
    P = np.array(pts)
    c = P.mean(axis=0)
    u, v = geom.frame_from_normal(n)
    ang = np.arctan2((P - c) @ v, (P - c) @ u)
    return P[np.argsort(ang)]
