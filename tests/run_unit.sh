#!/bin/sh
# Unit tests of the pure core (every tests/test_*.py), with the FreeCAD flatpak's python
# (numpy + shapely).
here=$(cd "$(dirname "$0")" && pwd)
status=0
for t in "$here"/test_*.py; do
    flatpak run --command=python3 org.freecad.FreeCAD -I "$t" -v || status=1
done
exit $status
