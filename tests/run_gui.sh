#!/bin/sh
# Run a FreeCAD GUI script on a private Xvfb display (no window on the desktop).
# Usage: tests/run_gui.sh [script.py]   (default: tests/gui_test.py)
#   FREECAD=/path/to/AppRun   another FreeCAD build (default: the flatpak)
#   FCVER=26.3                that build's version (the flatpak's is read from flatpak info)
#   XVFB=0                    on the desktop ($DISPLAY) instead of Xvfb
#   ISOLATE=0                 with your own FreeCAD settings and addons instead of a
#                             throw-away set in dev/out/fc-home (which has only CutPlane)
#   FCHOME=dir                another throw-away folder
#   FCTHEME="FreeCAD Dark"    a new throw-away configuration starts with this theme, and
#                             with docks instead of 26.3's overlays, in English (for the docs
#                             pictures)
here=$(cd "$(dirname "$0")" && pwd)
root=$(dirname "$here")
script=${1:-$here/gui_test.py}
case "$script" in /*) ;; *) script="$PWD/$script" ;; esac
if [ -z "$FREECAD" ]; then
    freecad="flatpak run org.freecad.FreeCAD"
    FCVER=${FCVER:-$(flatpak info org.freecad.FreeCAD 2>/dev/null | sed -n 's/^ *Version: *//p')}
else
    freecad=$FREECAD
fi
if [ "${ISOLATE:-1}" != 0 ]; then
    # FreeCAD keeps its settings per version (v1-1, v26-3, ...) and offers to copy an older
    # version's: only the running version's folder may exist here, or that dialog stops the run.
    ver=$(echo "$FCVER" | sed -n 's/^\([0-9]*\)\.\([0-9]*\).*/v\1-\2/p')
    [ -n "$ver" ] || { echo "run_gui.sh: set FCVER (for example FCVER=26.3) or ISOLATE=0" >&2; exit 2; }
    home=${FCHOME:-$root/dev/out/fc-home}
    # absolute: FreeCAD ignores relative XDG folders and would use the default ones
    case "$home" in /*) ;; *) home="$PWD/$home" ;; esac
    mkdir -p "$home/config" "$home/cache" "$home/data/FreeCAD/$ver/Mod"
    ln -sfn "$root" "$home/data/FreeCAD/$ver/Mod/CutPlane"
    cfg=$home/config/FreeCAD/$ver/user.cfg
    if [ -n "$FCTHEME" ] && [ ! -e "$cfg" ]; then       # a theme is a preference pack: a user.cfg
        mkdir -p "$(dirname "$cfg")"
        pack="Gui/PreferencePacks/$FCTHEME/$FCTHEME.cfg"
        case "$freecad" in
            flatpak*) flatpak run --command=cat org.freecad.FreeCAD "/app/share/$pack" > "$cfg" ;;
            *) cat "$(dirname "$freecad")/usr/share/$pack" > "$cfg" ;;
        esac || { rm -f "$cfg"; echo "run_gui.sh: no theme '$FCTHEME'" >&2; exit 2; }
        # 26.3 puts the Tasks panel in an overlay over the 3D view unless the overlay
        # lists are there (empty, as 1.1 wrote them)
        python3 - "$cfg" <<'PY' || { rm -f "$cfg"; exit 2; }
import sys
import xml.etree.ElementTree as ET
tree = ET.parse(sys.argv[1])
g = tree.getroot()
for name in ("Root", "BaseApp", "MainWindow", "DockWindows"):
    g = next((c for c in g if c.tag == "FCParamGroup" and c.get("Name") == name), None) \
        or ET.SubElement(g, "FCParamGroup", Name=name)
for side in ("OverlayLeft", "OverlayRight", "OverlayTop", "OverlayBottom"):
    ET.SubElement(ET.SubElement(g, "FCParamGroup", Name=side), "FCText", Name="Widgets").text = ""
# English menus whatever the computer's language: the pictures are for the README
g = tree.getroot()
for name in ("Root", "BaseApp", "Preferences", "General"):
    g = next((c for c in g if c.tag == "FCParamGroup" and c.get("Name") == name), None) \
        or ET.SubElement(g, "FCParamGroup", Name=name)
for old in [c for c in g if c.tag == "FCText" and c.get("Name") == "Language"]:
    g.remove(old)
ET.SubElement(g, "FCText", Name="Language").text = "English"
tree.write(sys.argv[1], encoding="UTF-8", xml_declaration=True)
PY
    fi
    env="XDG_CONFIG_HOME=$home/config XDG_DATA_HOME=$home/data XDG_CACHE_HOME=$home/cache"
    case "$freecad" in
        # flatpak sets its own XDG folders over --env: set them inside the sandbox
        flatpak*) freecad="flatpak run --command=env org.freecad.FreeCAD $env FreeCAD" ;;
        *) freecad="env $env $freecad" ;;
    esac
fi
if [ "${XVFB:-1}" = 0 ]; then
    run=""
elif command -v xvfb-run >/dev/null 2>&1; then
    run="xvfb-run -a -s '-screen 0 1920x1200x24'"
else
    echo "xvfb-run not found: running on the desktop" >&2
    run=""
fi
eval timeout 300 $run $freecad '"$script"' 2>&1 \
    | grep -v -E "^(Qt|libpng|QStandardPaths|Gtk-Message)"
