# -*- coding: utf-8 -*-
"""Export the rows of the KMZ field matching page to QGIS formats.

One shapefile per row, in the folder tree of the page, with a .qgz project
beside them; or every row as one table of a single GeoPackage, styles included.
"""

import gc
import os
import sqlite3
from contextlib import suppress

from qgis.PyQt.QtXml import QDomDocument
from qgis.core import (
    QgsExpressionContext,
    QgsExpressionContextUtils,
    QgsFeature,
    QgsField,
    QgsFields,
    QgsProject,
    QgsReadWriteContext,
    QgsVectorFileWriter,
    QgsVectorLayer,
    QgsWkbTypes,
)

from .engine import _kmz_class_expression, _kmz_feature_bucket, _kmz_is_null_category
from .i18n import tr
from .shp_export import _writer_error, clip_dbf_name, safe_part


def row_fields(layer, specs, shapefile):
    """The fields one row writes: those it ticks, under their export names.

    Returns (fields, source index of each, names shortened for a shapefile,
    names dropped because the row used the same name twice).
    """
    fields = QgsFields()
    mapping = []
    used = set()
    shortened = []
    dropped = []
    for spec in specs or []:
        if not spec.get("on", True):
            continue
        source = (spec.get("source") or "").strip()
        index = layer.fields().indexFromName(source) if source else -1
        if index < 0:
            continue
        name = (spec.get("export") or "").strip() or source
        if shapefile:
            # A dBASE field name holds 10 characters at most.
            final = clip_dbf_name(name, "UTF-8", used)
            if final != name:
                shortened.append("{0} → {1}".format(name, final))
        else:
            key = name.casefold()
            if key in used:
                dropped.append(name)
                continue
            used.add(key)
            final = name
        field = QgsField(layer.fields().at(index))
        field.setName(final)
        fields.append(field)
        mapping.append(index)
    return fields, mapping, shortened, dropped


def _table_names(jobs):
    """Table names for a GeoPackage. A category named like another row gets its layer's name in front."""
    counts = {}
    for job in jobs:
        key = safe_part(job["name"], "layer").casefold()
        counts[key] = counts.get(key, 0) + 1
    used = set()
    for job in jobs:
        name = safe_part(job["name"], "layer")
        if job.get("bucket") and counts.get(name.casefold(), 0) > 1:
            name = safe_part("{0}_{1}".format(job.get("mother") or "layer", job["bucket"]), "layer")
        final = name
        number = 2
        while final.casefold() in used:
            final = "{0}_{1}".format(name, number)
            number += 1
        used.add(final.casefold())
        job["table"] = final


def _bucket_state(layer):
    """What the engine needs to tell the category of a feature, by the same rules as the KMZ export."""
    state = {"kind": None, "renderer": None, "ranges": [], "default_cat": -1, "field_exp": None, "exp_context": None}
    try:
        renderer = layer.renderer()
    except Exception:
        renderer = None
    if renderer is None:
        return state
    state["renderer"] = renderer
    kind = renderer.type() or ""
    state["kind"] = {"categorizedSymbol": "categorized", "graduatedSymbol": "graduated"}.get(kind)
    if state["kind"] is None:
        return state
    expression = _kmz_class_expression(layer, renderer.classAttribute())
    if expression is None:
        return state
    context = QgsExpressionContext()
    context.appendScopes(QgsExpressionContextUtils.globalProjectLayerScopes(layer))
    state["field_exp"] = expression
    state["exp_context"] = context
    with suppress(Exception):
        if kind == "categorizedSymbol":
            for index, category in enumerate(renderer.categories()):
                if _kmz_is_null_category(category.value()):
                    state["default_cat"] = index
        else:
            state["ranges"] = list(renderer.ranges())
    return state


def _fill(jobs, source, split_mode, notes):
    """Copy the features of one QGIS layer into the rows that export it."""
    label_of = None
    if split_mode:
        state = _bucket_state(source)
        label_of = lambda feature: _kmz_feature_bucket(state, feature, split_mode)  # noqa: E731
    pending = {id(job): [] for job in jobs}
    for feature in source.getFeatures():
        geometry = feature.geometry()
        if geometry is None or geometry.isEmpty():
            continue
        label = label_of(feature) if label_of is not None else None
        for job in jobs:
            if job["bucket"] is not None and job["bucket"] != label:
                continue
            out = QgsFeature(job["memory"].fields())
            out.setGeometry(geometry)
            out.setAttributes([feature[index] for index in job["mapping"]])
            pending[id(job)].append(out)
    for job in jobs:
        rows = pending[id(job)]
        if rows:
            job["memory"].dataProvider().addFeatures(rows)
        job["memory"].updateExtents()
        job["count"] = len(rows)


def _copy_style(source, target):
    """Give an exported layer the symbology and labels of the QGIS layer it came from."""
    with suppress(Exception):
        renderer = source.renderer()
        if renderer is not None:
            target.setRenderer(renderer.clone())
    with suppress(Exception):
        if source.labelsEnabled() and source.labeling() is not None:
            target.setLabeling(source.labeling().clone())
            target.setLabelsEnabled(True)
    with suppress(Exception):
        target.setOpacity(source.opacity())


def _store_style(path, table, name, source):
    """Keep the style of one table inside the GeoPackage.

    QGIS looks there for the default style of a table when the file is opened.
    Returns "" or the reason the style could not be stored.
    """
    layer = QgsVectorLayer("{0}|layername={1}".format(path, table), name, "ogr")
    if not layer.isValid():
        return "layer_styles"
    _copy_style(source, layer)
    document = QDomDocument()
    layer.exportNamedStyle(document, QgsReadWriteContext())
    style = document.toString()
    del layer
    gc.collect()
    quoted = '"' + table.replace('"', '""') + '"'
    try:
        with sqlite3.connect(path) as db:
            db.execute(
                "CREATE TABLE IF NOT EXISTS layer_styles (id INTEGER PRIMARY KEY AUTOINCREMENT, "
                "f_table_catalog TEXT, f_table_schema TEXT, f_table_name TEXT, f_geometry_column TEXT, "
                "styleName TEXT, styleQML TEXT, styleSLD TEXT, useAsDefault BOOLEAN, description TEXT, "
                "owner TEXT, ui TEXT, update_time DATETIME DEFAULT CURRENT_TIMESTAMP)"
            )
            geometry = ""
            for _cid, column, kind, *_rest in db.execute("PRAGMA table_info({0})".format(quoted)):
                if any(word in (kind or "").upper() for word in ("POINT", "LINESTRING", "POLYGON", "GEOM")):
                    geometry = column
                    break
            db.execute("DELETE FROM layer_styles WHERE f_table_name = ? AND useAsDefault = 1", (table,))
            # QGIS finds the row only when the schema is an empty text, not NULL.
            db.execute(
                "INSERT INTO layer_styles (f_table_catalog, f_table_schema, f_table_name, f_geometry_column, "
                "styleName, styleQML, styleSLD, useAsDefault, description, owner, ui) "
                "VALUES ('', '', ?, ?, ?, ?, NULL, 1, '', '', '')",
                (table, geometry, name, style),
            )
        return ""
    except Exception as exc:
        return str(exc)


def write_project(path, written, crs):
    """A .qgz holding the exported shapefiles, grouped like their folders, with their styles.

    written is a list of {path, name, folder, source}. Layer paths are stored
    relative to the project, so the whole folder can be moved.
    """
    project = QgsProject()
    if crs is not None and crs.isValid():
        project.setCrs(crs)
    project.writeEntry("Paths", "/Absolute", False)
    groups = {}

    def group_for(folder):
        parent = project.layerTreeRoot()
        key = ()
        for part in folder:
            key = key + (part,)
            if key not in groups:
                groups[key] = parent.addGroup(part)
            parent = groups[key]
        return parent

    for item in written:
        layer = QgsVectorLayer(item["path"], item["name"], "ogr")
        if not layer.isValid():
            continue
        _copy_style(item["source"], layer)
        project.addMapLayer(layer, False)
        group_for(item["folder"]).addLayer(layer)
    return bool(project.write(path))


def _save_options(kind, first, table=""):
    options = QgsVectorFileWriter.SaveVectorOptions()
    if kind == "shp":
        options.driverName = "ESRI Shapefile"
        options.fileEncoding = "UTF-8"
        options.layerOptions = ["ENCODING=UTF-8"]
        return options
    options.driverName = "GPKG"
    options.actionOnExistingFile = (
        QgsVectorFileWriter.ActionOnExistingFile.CreateOrOverwriteFile if first
        else QgsVectorFileWriter.ActionOnExistingFile.CreateOrOverwriteLayer
    )
    options.layerName = table
    return options


def export_rows(jobs, target, kind, include_empty, on_progress=None):
    """Write every row to a shapefile folder ("shp") or to one GeoPackage ("gpkg").

    jobs is a list of {name, folder, bucket, fields, source, mother}. Returns
    (written count, notes, project path or "", canceled).
    """
    shapefile = kind == "shp"
    notes = []
    if not shapefile:
        _table_names(jobs)
    by_source = {}
    for job in jobs:
        by_source.setdefault(job["source"].id(), []).append(job)
    for source_id, group in by_source.items():
        source = group[0]["source"]
        split_mode = group[0].get("split") or ""
        mixed = QgsWkbTypes.geometryType(source.wkbType()) not in (
            QgsWkbTypes.GeometryType.PointGeometry,
            QgsWkbTypes.GeometryType.LineGeometry,
            QgsWkbTypes.GeometryType.PolygonGeometry,
        )
        for job in group:
            job["count"] = 0
            if mixed and shapefile:
                notes.append(tr("图层同时含有点、线、面，无法存成一个 SHP：{0}").format(job["name"]))
                job["skip"] = True
                continue
            geometry = QgsWkbTypes.displayString(source.wkbType())
            memory = QgsVectorLayer(geometry, job["name"], "memory")
            if not memory.isValid():
                notes.append(tr("写出失败：{0}").format(job["name"]))
                job["skip"] = True
                continue
            if source.crs().isValid():
                memory.setCrs(source.crs())
            fields, mapping, shortened, dropped = row_fields(source, job["fields"], shapefile)
            memory.dataProvider().addAttributes(list(fields))
            memory.updateFields()
            job["memory"] = memory
            job["mapping"] = mapping
            if shortened:
                notes.append(tr("SHP 字段名超过 10 个字符，已缩短：{0}").format("，".join(shortened)))
            if dropped:
                notes.append(tr("同一行里字段名重复，只保留第一个：{0}").format("，".join(dropped)))
        try:
            _fill([job for job in group if not job.get("skip")], source, split_mode, notes)
        except Exception as exc:
            notes.append(tr("写出失败：{0}").format(exc))
            continue

    written = 0
    used_paths = set()
    first = True
    written_items = []
    styled = []
    crs = None
    for index, job in enumerate(jobs):
        if job.get("skip"):
            continue
        if on_progress and on_progress(index + 1, len(jobs), job["name"]) is False:
            return written, notes, "", True
        if not job["count"] and not include_empty:
            notes.append(tr("没有要素，已跳过：{0}").format(job["name"]))
            continue
        if shapefile:
            folder = target
            for part in job["folder"]:
                folder = os.path.join(folder, safe_part(part, "group"))
            os.makedirs(folder, exist_ok=True)
            stem = safe_part(job["name"], "layer")
            path = os.path.join(folder, stem + ".shp")
            number = 2
            while path.casefold() in used_paths:
                path = os.path.join(folder, "{0}_{1}.shp".format(stem, number))
                number += 1
            used_paths.add(path.casefold())
            options = _save_options("shp", True)
        else:
            path = target
            options = _save_options("gpkg", first, job["table"])
        result = QgsVectorFileWriter.writeAsVectorFormatV3(
            job["memory"], path, QgsProject.instance().transformContext(), options,
        )
        error = _writer_error(result)
        if error:
            notes.append(tr("写出失败：{0}").format("{0}: {1}".format(job["name"], error)))
            continue
        first = False
        written += 1
        if crs is None:
            crs = job["memory"].crs()
        if shapefile:
            written_items.append({"path": path, "name": job["name"], "folder": list(job["folder"]), "source": job["source"]})
        else:
            styled.append((job["table"], job["name"], job["source"]))

    for table, name, source in styled:
        reason = _store_style(target, table, name, source)
        if reason:
            notes.append(tr("样式没有存进 GPKG：{0}").format("{0}: {1}".format(name, reason)))

    project_path = ""
    if shapefile and written:
        name = os.path.basename(os.path.normpath(target)) or "export"
        project_path = os.path.join(target, safe_part(name, "export") + ".qgz")
        if not write_project(project_path, written_items, crs):
            notes.append(tr("写出失败：{0}").format(project_path))
            project_path = ""
    return written, notes, project_path, False
