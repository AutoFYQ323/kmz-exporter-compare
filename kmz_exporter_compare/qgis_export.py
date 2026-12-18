# -*- coding: utf-8 -*-
"""Export the rows of the KMZ field matching page to QGIS formats.

One shapefile per row, in the folder tree of the page, with a .qgz project
beside them; or every row as one table of a single GeoPackage, styles included.
"""

import gc
import os
import sqlite3
from contextlib import suppress

from qgis.PyQt.QtCore import QVariant
from qgis.PyQt.QtXml import QDomDocument
from qgis.core import (
    QgsAttributeTableConfig,
    QgsExpressionContext,
    QgsExpressionContextUtils,
    QgsFeature,
    QgsField,
    QgsFields,
    QgsProject,
    QgsReadWriteContext,
    QgsSingleSymbolRenderer,
    QgsVectorFileWriter,
    QgsVectorLayer,
    QgsWkbTypes,
)

from .engine import (
    _kmz_attr_text,
    _kmz_category_label,
    _kmz_class_expression,
    _kmz_feature_bucket,
    _kmz_feature_count,
    _kmz_is_null_category,
)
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
        name = (spec.get("export") or "").strip() or source
        index = layer.fields().indexFromName(source) if source else -1
        if index < 0:
            if not name:
                continue
            if shapefile:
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
            fields.append(QgsField(final, QVariant.String))
            mapping.append(-2)
            continue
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
    """Copy the features of one QGIS layer into the rows that export it.

    Returns {empty, excluded}. notes is unused and kept so callers stay the same.
    """
    del notes
    label_of = None
    if split_mode:
        state = _bucket_state(source)
        label_of = lambda feature: _kmz_feature_bucket(state, feature, split_mode)  # noqa: E731
    pending = {id(job): [] for job in jobs}
    empty = 0
    excluded = 0
    for feature in source.getFeatures():
        geometry = feature.geometry()
        if geometry is None or geometry.isEmpty():
            empty += 1
            continue
        label = label_of(feature) if label_of is not None else None
        placed = False
        for job in jobs:
            if job["bucket"] is not None and job["bucket"] != label:
                continue
            placed = True
            out = QgsFeature(job["memory"].fields())
            out.setGeometry(geometry)
            values = []
            for index in job["mapping"]:
                if index == -2:
                    values.append("")
                elif index < 0:
                    values.append(feature.id())
                else:
                    values.append(feature[index])
            out.setAttributes(values)
            if job.get("write_fid"):
                with suppress(Exception):
                    out.setId(feature.id())
            pending[id(job)].append(out)
        if label_of is not None and not placed:
            excluded += 1
    for job in jobs:
        rows = pending[id(job)]
        if rows:
            job["memory"].dataProvider().addFeatures(rows)
        job["memory"].updateExtents()
        job["count"] = len(rows)
    return {"empty": empty, "excluded": excluded}


def _category_symbol(source, bucket, split):
    """The one symbol a split row should keep. None when the layer has no symbol."""
    try:
        renderer = source.renderer()
    except Exception:
        renderer = None
    if renderer is None:
        return None
    symbol = None
    kind = ""
    with suppress(Exception):
        kind = renderer.type() or ""
    if split == "qgis" and bucket:
        with suppress(Exception):
            if kind == "categorizedSymbol":
                for category in renderer.categories():
                    if _kmz_category_label(category) == bucket:
                        symbol = category.symbol()
                        break
            elif kind == "graduatedSymbol":
                for rng in renderer.ranges():
                    label = (rng.label() or "").strip() or "NULL"
                    if label == bucket:
                        symbol = rng.symbol()
                        break
    if symbol is None:
        with suppress(Exception):
            symbol = renderer.symbol()
        if symbol is None:
            with suppress(Exception):
                symbol = renderer.sourceSymbol()
    if symbol is None:
        return None
    with suppress(Exception):
        return symbol.clone()
    return None


def _job_renderer(source, bucket, split):
    """A split row is one single-symbol layer. An unsplit row keeps its renderer."""
    if bucket and split:
        symbol = _category_symbol(source, bucket, split)
        if symbol is not None:
            return QgsSingleSymbolRenderer(symbol)
    try:
        renderer = source.renderer()
    except Exception:
        renderer = None
    if renderer is None:
        return None
    with suppress(Exception):
        return renderer.clone()
    return None


def bucket_counts(layer, split):
    """(label, count) for a split, in category order. 其他 is included only when it has features."""
    split = (split or "").strip()
    if layer is None or not split:
        return []
    counts = {}
    order = []
    if split == "qgis":
        state = _bucket_state(layer)
        kind = state.get("kind")
        renderer = state.get("renderer")
        with suppress(Exception):
            if kind == "categorized" and renderer is not None:
                order = [_kmz_category_label(category) for category in renderer.categories()]
            elif kind == "graduated":
                for rng in state.get("ranges") or []:
                    try:
                        label = (rng.label() or "").strip()
                    except Exception:
                        label = ""
                    order.append(label or "NULL")
        for feature in layer.getFeatures():
            label = _kmz_feature_bucket(state, feature, "qgis") or "其他"
            counts[label] = counts.get(label, 0) + 1
        if counts.get("其他") and "其他" not in order:
            order.append("其他")
    else:
        for feature in layer.getFeatures():
            label = _kmz_attr_text(feature, split).strip() or "NULL"
            if label not in counts:
                order.append(label)
            counts[label] = counts.get(label, 0) + 1
            if len(order) >= 100:
                break
    rows = []
    seen = set()
    for label in order:
        if not label or label in seen:
            continue
        seen.add(label)
        count = counts.get(label, 0)
        if label == "其他" and count <= 0:
            continue
        rows.append((label, count))
        if len(rows) >= 100:
            break
    return rows


def _hide_fields(layer, names):
    """Hide internal key columns in the attribute table of a companion project."""
    hidden = {str(name).casefold() for name in (names or []) if name}
    if not hidden:
        return
    with suppress(Exception):
        config = layer.attributeTableConfig()
        columns = []
        fields = layer.fields()
        for index in range(fields.count()):
            name = fields.at(index).name()
            column = QgsAttributeTableConfig.ColumnConfig()
            column.name = name
            column.hidden = name.casefold() in hidden
            column.width = -1
            kind = getattr(QgsAttributeTableConfig, "Field", None)
            if kind is None:
                kind = QgsAttributeTableConfig.Type.Field
            column.type = kind
            columns.append(column)
        config.setColumns(columns)
        layer.setAttributeTableConfig(config)


def _copy_style(source, target, bucket=None, split=""):
    """Give an exported layer its symbology. A category row keeps only that one symbol."""
    with suppress(Exception):
        renderer = _job_renderer(source, bucket, split)
        if renderer is not None:
            target.setRenderer(renderer)
    with suppress(Exception):
        if source.labelsEnabled() and source.labeling() is not None:
            target.setLabeling(source.labeling().clone())
            target.setLabelsEnabled(True)
    with suppress(Exception):
        target.setOpacity(source.opacity())


def _store_style(path, table, name, source, bucket=None, split="", hide_fields=None):
    """Keep the style of one table inside the GeoPackage.

    QGIS looks there for the default style of a table when the file is opened.
    Returns "" or the reason the style could not be stored.
    """
    layer = QgsVectorLayer("{0}|layername={1}".format(path, table), name, "ogr")
    if not layer.isValid():
        return "layer_styles"
    _copy_style(source, layer, bucket, split)
    if hide_fields:
        _hide_fields(layer, hide_fields)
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


def _append_group(parent, name):
    return parent.insertGroup(len(parent.children()), name)


def _append_layer(parent, layer):
    return parent.insertLayer(len(parent.children()), layer)


def write_project(path, written, crs):
    """A .qgz holding the exported layers, grouped like their folders, legend order kept.

    written is a list of {path, name, folder, source, bucket, split, hide}.
    Layers are appended, so the file opens in the same order as the QGIS legend.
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
                groups[key] = _append_group(parent, part)
            parent = groups[key]
        return parent

    for item in written:
        layer = QgsVectorLayer(item["path"], item["name"], "ogr")
        if not layer.isValid():
            continue
        _copy_style(item["source"], layer, item.get("bucket"), item.get("split") or "")
        if item.get("hide"):
            _hide_fields(layer, item.get("hide"))
        project.addMapLayer(layer, False)
        _append_layer(group_for(item["folder"]), layer)
    return bool(project.write(path))


def _save_options(kind, first, table="", fid_mode="hide"):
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
    # export: the FID column is the feature id the user asked to write.
    # hide: an internal key named ogc_fid, not one of the business fields.
    # show: GeoPackage's own fid column, left visible.
    if fid_mode == "export":
        options.layerOptions = ["FID=FID"]
    elif fid_mode == "hide":
        options.layerOptions = ["FID=ogc_fid"]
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
            write_fid = bool(job.get("write_fid"))
            if write_fid and any(field.name().casefold() == "fid" for field in fields):
                notes.append(tr("已有 FID 字段，未再追加：{0}").format(job["name"]))
                write_fid = False
            job["write_fid"] = write_fid
            if write_fid:
                fields.append(QgsField("FID", QVariant.LongLong))
                mapping.append(-1)
            if write_fid:
                job["fid_mode"] = "export"
            elif job.get("hide_pk", True):
                job["fid_mode"] = "hide"
            else:
                job["fid_mode"] = "show"
            memory.dataProvider().addAttributes(list(fields))
            memory.updateFields()
            job["memory"] = memory
            job["mapping"] = mapping
            if shortened:
                notes.append(tr("SHP 字段名超过 10 个字符，已缩短：{0}").format("，".join(shortened)))
            if dropped:
                notes.append(tr("同一行里字段名重复，只保留第一个：{0}").format("，".join(dropped)))
        try:
            stats = _fill([job for job in group if not job.get("skip")], source, split_mode, notes) or {}
            group[0]["_empty"] = stats.get("empty", 0)
            group[0]["_excluded"] = stats.get("excluded", 0)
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
            options = _save_options("gpkg", first, job["table"], job.get("fid_mode") or "hide")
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
        hide = ["ogc_fid"] if job.get("fid_mode") == "hide" else []
        entry = {
            "path": path if shapefile else "{0}|layername={1}".format(os.path.basename(target), job["table"]),
            "name": job["name"],
            "folder": list(job["folder"]),
            "source": job["source"],
            "bucket": job.get("bucket"),
            "split": job.get("split") or "",
            "hide": hide,
        }
        if shapefile:
            written_items.append(entry)
        else:
            styled.append((job["table"], job["name"], job["source"], job.get("bucket"), job.get("split") or "", hide))
            if job.get("write_project"):
                written_items.append(entry)

    for table, name, source, bucket, split, hide in styled:
        reason = _store_style(target, table, name, source, bucket, split, hide)
        if reason:
            notes.append(tr("样式没有存进 GPKG：{0}").format("{0}: {1}".format(name, reason)))

    project_path = ""
    want_project = bool(written_items) and (shapefile or any(job.get("write_project") for job in jobs))
    if want_project and written:
        if shapefile:
            folder = target
            stem = os.path.basename(os.path.normpath(target)) or "export"
        else:
            folder = os.path.dirname(os.path.abspath(target)) or "."
            stem = os.path.splitext(os.path.basename(target))[0] or "export"
        project_path = os.path.join(folder, safe_part(stem, "export") + ".qgz")
        if not write_project(project_path, written_items, crs):
            notes.append(tr("写出失败：{0}").format(project_path))
            project_path = ""
    source_total = 0
    written_features = 0
    empty = 0
    excluded = 0
    seen = set()
    for job in jobs:
        written_features += int(job.get("count") or 0)
        source = job.get("source")
        source_id = source.id() if source is not None else id(job)
        if source_id in seen:
            continue
        seen.add(source_id)
        source_total += _kmz_feature_count(source)
        empty += int(job.get("_empty") or 0)
        excluded += int(job.get("_excluded") or 0)
    notes.append(tr("QGIS 要素 {0}，写出 {1}。").format(source_total, written_features))
    if empty:
        notes.append(tr("空几何未写出：{0}。").format(empty))
    if excluded:
        notes.append(tr("未写入已勾选分类的要素：{0}。").format(excluded))
    if source_total != written_features:
        notes.append(tr("数量不一致。"))
    return written, notes, project_path, False
