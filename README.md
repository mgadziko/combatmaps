# CombatMaps

CombatMaps is a map viewer for tabletop games with miniatures. Put a map on a TV or other display, move and zoom around the scene, and add quick visual aids without changing the source map.

## Features

- Open raster maps and PDF maps. PDF support displays the first page.
- Pan by dragging the map; zoom with the mouse wheel or choose a preset. Rotate the map in quarter turns.
- Add line, circle, oval, rectangle, and cone area-of-effect overlays. Select an overlay to move or resize it, use the mouse wheel to rotate it, choose its color, or delete it.
- Toggle Fog of War with a circular or rectangular clear opening. Move the opening, resize it with the mouse wheel, and resize rectangular openings from their corner handles.
- Open maps in separate windows, move them to another display, and use fullscreen presentation.
- CombatMaps saves each map's view, overlays, and Fog of War setup, and keeps a short recent-maps list.

## macOS

Open a map with **File → Open** or press **⌘O**. The map view opens fullscreen on a secondary display when one is available. Use **Map View** to change zoom, rotate the map, or control Fog of War; use **Area of Effect** to add and color overlays; and use **Display** to move map windows between screens.

CombatMaps opens PNG, JPEG, GIF, and PDF files. Recent maps and each map's saved view are stored in the app's user preferences. A PowerMate helper can pan the map when it sends scroll events.

## Windows

The Windows edition is in `windows/`. It opens raster maps and the first page of PDFs. It includes the same navigation, overlays, Fog of War, per-map profiles, and recent maps, plus multiple windows, display selection, and fullscreen controls.

Requirements: Python 3.10 or later. From the repository folder, install the packages with `py -3 -m pip install -r windows/requirements.txt`, then launch `windows/Start-CombatMaps.cmd`. You can also drag a map file onto the launcher, or use **File → Open Map** (**Ctrl+O**).

Map profiles and the recent-map list are stored under `%APPDATA%\CombatMaps`.
