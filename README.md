# CombatMaps

CombatMaps is a macOS document viewer for gaming with miniatures on a tv lying flat on a table. Includes simple overlays for area of effect spells, and rudimentary Fog of War occlusion. Enjoy!

## Windows

A Windows edition is in `windows/`. It opens raster map files and the first page of PDF maps, supports pan/zoom/rotation, area-of-effect overlays, circular or rectangular Fog of War, multiple display placement, and per-map saved profiles.

Requirements: Python 3.10 or later. From the repository folder, install the packages with `py -3 -m pip install -r windows/requirements.txt`, then launch `windows/Start-CombatMaps.cmd`. You can also drag a map file onto the launcher, or use **File → Open Map** (Ctrl+O).

Map profiles and the recent map list are stored under `%APPDATA%\CombatMaps`.
