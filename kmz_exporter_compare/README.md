# KMZ Exporter & Compare

Export a QGIS layer tree to KMZ or KML, reuse icons and balloons from a reference KMZ, export with the fields of a reference KMZ, edit KMZ names and order, and compare folder counts, names, fields, and coordinates.

- **Page:** https://yuyouhui.online/tools/qgis/kmz-exporter-compare/
- **Download:** https://yuyouhui.online/tools/qgis/downloads/kmz-exporter-compare-1.0.10.zip
- **QGIS:** 3.28 through 4.99 (Qt 5 and Qt 6)
- **Version:** 1.0.10
- **License:** GNU GPL v2 (see `LICENSE`)
- **Data:** local project layers and files you choose. This plugin does not download data or sign in to a website.

## Install

In QGIS: Plugins → Manage and Install Plugins → Install from ZIP, and choose a zip whose top folder is `kmz_exporter_compare`.

Or copy that folder to:

`[QGIS profile]/python/plugins/kmz_exporter_compare`

Restart QGIS completely. The menu and toolbar entry are **KMZ Exporter & Compare**. The window title shows the version.

## What you can do

Home shows seven jobs. The window is independent on the system taskbar and can minimize on its own. Toolbar: Language, Import, Export, Help, Settings. Help opens only from the home toolbar.

1. **Export KMZ:** choose layers, export names, display fields (default **label from QGIS**), categories, optional **Note** column listing export fields, and an optional plain KML. Point icons and category colors match the QGIS map. The extent can be the full project, the current map, or a drawn area, and unchecked layers can be skipped. Schemes are a list; nothing loads until **Load scheme**.
2. **Manual styling:** select the layer to replace and a reference KMZ, pair folders when names differ, then apply icons and balloons. Geometry and attributes stay from the layer to replace. Checks and pairs are a scheme and load only from **Load scheme**.
3. **Automatic styling:** same layout; apply a reference KMZ when folder names already match.
4. **Coordinate compare:** drag-pair layers, or auto-match names. Tolerance is in **metres** (default 0.20). One-to-one pairing. Result layers list Project layer, Project name, KMZ layer, and KMZ name. Compare options are a scheme and load only from **Load scheme**. Results go into a **KMZ comparison** group unless **Add to project** is off.
5. **Layer compare:** feature counts and Name, point/line/polygon totals, or layer names and fields by folder path (table: QGIS, KMZ, type, result). Fields that were not written to the KMZ are not listed. Copy the result or save a report.
6. **KMZ field matching:** pick a reference KMZ or KML. Each QGIS layer is paired with a KMZ layer of the same geometry type, automatically or by hand. KMZ list options: hide already matched layers (default on), or show them and optionally allow one KMZ on several QGIS layers. Fields are paired by name; export field names can be changed. **Export QGIS** writes ticked rows to GeoPackage or Shapefiles with a QGIS project. Schemes load only from **Load scheme**.
7. **KMZ edit (1.0.10):** open a KMZ or KML, rename folders and layers, reorder them, toggle summary per layer, and change the display field. Icons, balloons, and feature counts stay unchanged.

**Settings** (home toolbar) hold local preferences: export note column, label warning before export, field-match list behaviour, confirmations, and **General** to restore window sizes or all saved options (language is kept).

Layer panel shortcuts such as clear data, edit mode, and copy layer are in **Layers Panel Tools**, not on this home page.

Job pages open centered on the QGIS window; Back to home or Esc returns the window to where the home page was.

## Known limits

- Very large layers are compared with a spatial index, but a big batch can still take time. Use Cancel on the progress dialog.
- If a coordinate transform fails, those features are skipped and counted in the summary.
- The language catalogs cover the main window, job pages, help, settings, and engine result messages. Non-Chinese UI falls back to English when a line is missing.
- Page: https://yuyouhui.online/tools/qgis/kmz-exporter-compare/
- Source: https://github.com/AutoFYQ323/kmz-exporter-compare
- Screenshots are optional on plugins.qgis.org and are not part of the zip.

## Pack a release zip

From the project folder (the parent of `kmz_exporter_compare`):

```text
python TEST/pack_release.py
```

The zip is written in `TEST`. The script checks `metadata.txt` and translations first.

The zip omits `__pycache__`, `.pyc` files, `check_i18n.py`, `tests/`, and this README.

## Tests without QGIS

```text
python -m unittest discover -s kmz_exporter_compare/tests -p "test_*.py"
```