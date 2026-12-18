# KMZ Exporter & Compare

QGIS plugin that exports layer groups to KMZ or KML with the same point icons and category colors as the map, applies icons and balloons from a reference KMZ, exports with the fields and balloon of a reference KMZ, edits KMZ folder and layer names, and compares folder counts, names, fields, and coordinates.

- **Page:** https://yuyouhui.online/tools/qgis/kmz-exporter-compare/
- **Download:** https://yuyouhui.online/tools/qgis/downloads/kmz-exporter-compare-1.0.10.zip
- **QGIS:** 3.28 through 4.99 (Qt 5 and Qt 6)
- **Version:** 1.0.10
- **License:** GNU GPL v2 (`kmz_exporter_compare/LICENSE`)
- **Languages:** English, 中文, Español, Français, العربية, Italiano, Deutsch, 日本語, 한국어. The menu shows each name in that language. The first open follows the QGIS interface language, then the choice is remembered.
- **Data:** local project layers and files you choose. This plugin does not download data or sign in to a website.

Install the folder `kmz_exporter_compare` from a release zip, or copy it to `[QGIS profile]/python/plugins/kmz_exporter_compare`. Quit QGIS completely and open it again.

The main window and dialogs are independent taskbar windows with minimize, so you can still drop KMZ files while QGIS is minimized. Home shows seven jobs. Layer panel shortcuts such as clear data and copy layer live in the **Layers Panel Tools** plugin.

**1.0.10** adds **KMZ edit** (rename folders and layers, reorder, summary and display field) and refreshes the interface (settings, help, export note column, field-match KMZ list options). Export, KMZ field matching, manual styling, and coordinate compare keep named schemes. A scheme is applied only when **Load scheme** is clicked. The KMZ field matching page can also export its ticked rows to a GeoPackage or to Shapefiles with a QGIS project (**Export QGIS**).