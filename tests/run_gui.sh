#!/bin/sh
# Run a FreeCAD GUI script on a private Xvfb display (no window on the desktop).
# Usage: tests/run_gui.sh [script.py]   (default: tests/gui_test.py)
#   FREECAD=/path/to/AppRun   another FreeCAD build (default: the flatpak)
#   FCVER=26.3                that build's version (the flatpak's is read from flatpak info)
#   XVFB=0                    on the desktop ($DISPLAY) instead of Xvfb
#   ISOLATE=0                 with your own FreeCAD settings and addons instead of a
#                             throw-away set in dev/out/fc-home (which has only CutPlane)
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
    home=$root/dev/out/fc-home
    mkdir -p "$home/config" "$home/cache" "$home/data/FreeCAD/$ver/Mod"
    ln -sfn "$root" "$home/data/FreeCAD/$ver/Mod/CutPlane"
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
