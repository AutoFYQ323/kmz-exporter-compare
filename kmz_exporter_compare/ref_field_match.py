# -*- coding: utf-8 -*-
"""KMZ 字段匹配：按参考 KMZ/KML 的字段导出，不改 QGIS 工程。"""

import html
import os
import re
import xml.etree.ElementTree as ET  # nosec B405
import zipfile
from contextlib import suppress

from qgis.PyQt.QtCore import QEvent, QObject, QRect, QSize, Qt, QTimer
from qgis.PyQt.QtGui import QColor, QFont, QPainter, QPalette
from qgis.PyQt.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QFileDialog,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMenu,
    QMessageBox,
    QProgressDialog,
    QPushButton,
    QSizePolicy,
    QSplitter,
    QStyle,
    QStyleOptionButton,
    QStyleOptionViewItem,
    QTableWidget,
    QTableWidgetItem,
    QToolButton,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)
from qgis.core import QgsProject, QgsVectorLayer, QgsWkbTypes

from .button_marks import fit_button_label, styled_button
from .engine import (
    _export_vector_tree,
    _get_all_styles_by_id,
    _kmz_feature_count,
    _kmz_get_kml_root,
    _kmz_layer_classified,
    _kmz_path_key,
    _kmz_stamp_tree,
    _kmz_value_text,
    _kml_find_document,
    _kml_find_folders,
    _kml_find_placemarks,
    _kml_folder_name,
    _kml_has_geometry,
    _kml_local_tag,
    _serialize_kml,
    export_project_kmz,
)
from .fid_choice import fid_field_name, ref_display_path
from .fid_dialog import edit_fid
from .i18n import language_changed, tr
from .prefs import load_fid, pref, save_fid
from .qgis_export import bucket_counts, export_rows
from .ref_profile import (
    auto_match_fields,
    auto_match_layers,
    _geom_compatible,
    load_reference,
)
from .schemes import SchemeBar
from .wheelbox import NoWheelComboBox

_BAD = QColor(198, 40, 40)
_GOOD = QColor(27, 94, 32)
_DISABLED_TEXT = QColor(158, 158, 158)
# Light selection colours: names stay readable on them, unlike on the dark system highlight.
_SELECT_STYLE = (
    "QTreeWidget::item:selected { background: #cfe3f7; color: #17324d; }"
    "QTreeWidget::item:selected:active { background: #cfe3f7; color: #17324d; }"
    "QTreeWidget::item:selected:!active { background: #e4eef8; color: #17324d; }"
    "QTreeWidget::branch:selected, QTreeWidget::branch:selected:active { background: #cfe3f7; }"
    "QTreeWidget::branch:selected:!active { background: #e4eef8; }"
    "QTreeWidget::item:hover { background: #f1f6fb; }"
)
_TREE_CHECK = getattr(QStyle.PrimitiveElement, "PE_IndicatorItemViewItemCheck", None) or QStyle.PrimitiveElement.PE_IndicatorViewItemCheck


def _title_palette(base, enabled):
    """Palette for a checkbox title. It is grey when the option cannot be used."""
    palette = QPalette(base)
    if not enabled:
        palette.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.WindowText, _DISABLED_TEXT)
    return palette


class _TreeCheck(QCheckBox):
    """A checkbox whose box is the same one the tree draws for folders."""

    def paintEvent(self, event):
        proxy = self.style()
        option = QStyleOptionButton()
        self.initStyleOption(option)
        painter = QPainter(self)
        width = proxy.pixelMetric(QStyle.PixelMetric.PM_IndicatorWidth, None, None)
        height = proxy.pixelMetric(QStyle.PixelMetric.PM_IndicatorHeight, None, None)
        box = QStyleOptionViewItem()
        box.rect = QRect(option.rect.left(), option.rect.center().y() - height // 2, width, height)
        enabled = self.isEnabled()
        # State_None is 0: the box is then drawn the way a disabled item's box is.
        box.state = QStyle.StateFlag.State_Enabled if enabled else QStyle.StateFlag.State_None
        if option.state & QStyle.StateFlag.State_On:
            box.state |= QStyle.StateFlag.State_On
        proxy.drawPrimitive(_TREE_CHECK, box, painter, None)
        text = proxy.subElementRect(QStyle.SubElement.SE_CheckBoxContents, option, self)
        palette = _title_palette(option.palette, enabled)
        proxy.drawItemText(
            painter, text, int(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft),
            palette, enabled, option.text, QPalette.ColorRole.WindowText,
        )


def _local(el):
    return _kml_local_tag(el)


class _EqualHeights(QObject):
    """Keeps a row of buttons as tall as the one whose label needs the most lines."""

    def __init__(self, buttons):
        super(_EqualHeights, self).__init__(buttons[0])
        self._buttons = list(buttons)
        for button in self._buttons:
            button.installEventFilter(self)

    def eventFilter(self, watched, event):
        if event.type() in (QEvent.Type.Resize, QEvent.Type.Show):
            if not getattr(watched, "_height_pending", False):
                watched._height_pending = True

                def _run():
                    watched._height_pending = False
                    self.apply()

                QTimer.singleShot(0, _run)
        return False

    def apply(self):
        if getattr(self, "_applying", False):
            return
        self._applying = True
        try:
            tallest = 0
            for button in self._buttons:
                fit_button_label(button)
                tallest = max(tallest, button.minimumHeight(), button.sizeHint().height())
            if tallest < 28:
                tallest = 28
            if tallest > 72:
                tallest = 72
            if all(
                button.minimumHeight() == tallest and button.maximumHeight() == tallest
                for button in self._buttons
            ):
                return
            for button in self._buttons:
                button.setFixedHeight(tallest)
        finally:
            self._applying = False


def _geom_label(layer):
    if layer is None or not isinstance(layer, QgsVectorLayer):
        return "—"
    try:
        kind = layer.geometryType()
    except Exception:
        return "—"
    if kind == QgsWkbTypes.GeometryType.PointGeometry:
        return "点"
    if kind == QgsWkbTypes.GeometryType.LineGeometry:
        return "线"
    if kind == QgsWkbTypes.GeometryType.PolygonGeometry:
        return "面"
    return "—"


def _layer_fields(layer):
    try:
        return [field.name() for field in layer.fields()]
    except Exception:
        return []


def _split_buckets(layer, split):
    if not layer or not isinstance(layer, QgsVectorLayer):
        return []
    split = (split or "").strip()
    if not split:
        return []
    if split == "qgis":
        try:
            renderer = layer.renderer()
            kind = renderer.type() if renderer is not None else ""
        except Exception:
            return []
        if kind not in ("categorizedSymbol", "graduatedSymbol"):
            return []
        labels = []
        try:
            if kind == "categorizedSymbol":
                for cat in renderer.categories():
                    try:
                        label = (cat.label() or "").strip()
                    except Exception:
                        label = ""
                    if not label:
                        try:
                            value = cat.value()
                        except Exception:
                            value = None
                        label = _kmz_value_text(value).strip() or "NULL"
                    labels.append(label)
            elif kind == "graduatedSymbol":
                for rng in renderer.ranges():
                    try:
                        label = (rng.label() or "").strip()
                    except Exception:
                        label = ""
                    labels.append(label or "NULL")
        except Exception:
            return []
        labels = [label for label in labels if label]
        for extra in ("其他", "NULL"):
            if extra not in labels:
                labels.append(extra)
        return labels[:100]
    values = []
    seen = set()
    try:
        for feature in layer.getFeatures():
            try:
                value = _kmz_value_text(feature.attribute(split)).strip() or "NULL"
            except Exception:
                value = "NULL"
            if value not in seen:
                seen.add(value)
                values.append(value)
            if len(values) >= 100:
                break
    except Exception:
        return []
    return values


def _split_export_value(data):
    data = (data or "").strip()
    if not data or data == "qgis":
        return data
    if data.startswith("f:"):
        return data[2:]
    return data


def _summary_html(pairs):
    if not pairs:
        return ""
    rows = []
    for export, value, spec in pairs:
        # The reference table shows display names, such as 名称 rather than name.
        label = ((spec.get("display") if isinstance(spec, dict) else "") or "").strip() or export
        rows.append(
            '<tr><td style="color:#1a1a1a;font-weight:bold;white-space:nowrap;'
            'padding-right:8px;">{0}</td><td>{1}</td></tr>'.format(
                html.escape(str(label)), html.escape(str(value))
            )
        )
    return '<table border="1" style="border-collapse:collapse;">{0}</table>'.format("".join(rows))


def _fill_template(template, mapping, name_text, summary_html):
    def repl(match):
        raw = (match.group(1) or "").strip()
        if raw.startswith("ExtendedData/"):
            raw = raw.split("/", 1)[1]
        low = raw.casefold()
        if low == "name":
            return html.escape(str(name_text or ""))
        if low == "description":
            return summary_html or ""
        for key, value in mapping.items():
            if key.casefold() == low:
                return html.escape(str(value))
        return ""
    try:
        return _PLACEHOLDER_RE.sub(repl, template or "")
    except Exception:
        return template or ""


_PLACEHOLDER_RE = __import__("re").compile(r"\$\[([^\]]+)\]")


def _extended_values(pm):
    values = {}
    for el in pm.iter():
        local = _local(el)
        if local == "ExtendedData":
            for child in list(el):
                cl = _local(child)
                if cl == "Data":
                    name = (child.get("name") or "").strip()
                    val = ""
                    for sub in child:
                        if _local(sub) == "value":
                            val = sub.text or ""
                            break
                    if name:
                        values[name] = val
                elif cl == "SimpleData":
                    name = (child.get("name") or "").strip()
                    if name:
                        values[name] = child.text or ""
                elif cl == "SchemaData":
                    for sub in child:
                        if _local(sub) == "SimpleData":
                            name = (sub.get("name") or "").strip()
                            if name:
                                values[name] = sub.text or ""
    return values


def _set_description(pm, inner_html):
    for child in list(pm):
        if _local(child) == "description":
            pm.remove(child)
    if not inner_html:
        return
    desc = pm.makeelement(_kml_ns() + "description", {})
    desc.text = inner_html
    index = 0
    for i, child in enumerate(list(pm)):
        if _local(child) == "name":
            index = i + 1
            break
    pm.insert(index, desc)


def _kml_ns():
    from .engine import KML_NS
    return KML_NS


def _rewrite_placemark(pm, unit, default_summary):
    """Give one exported placemark the fields, description and balloon of its row.

    The first pass writes every field under its own name. This pass keeps the
    fields the row ticks, under the names typed for it, whether or not the row
    is matched to a reference layer. default_summary is the user's 显示摘要
    choice; a row matched to a reference layer follows that reference instead.
    """
    ref_layer = unit.get("ref_layer")
    use_ref = bool(unit.get("use_ref_style")) and ref_layer is not None
    specs = [spec for spec in (unit.get("fields") or []) if spec.get("on", True)]
    values = _extended_values(pm)
    pairs = []
    seen = set()
    mapping = {}
    for spec in specs:
        source = (spec.get("source") or "").strip()
        export = (spec.get("export") or spec.get("display") or spec.get("ref") or source).strip()
        if not export:
            continue
        key = export.casefold()
        if key in seen:
            continue
        seen.add(key)
        value = values.get(source, "") if source else ""
        pairs.append((export, value, spec))
        for alias in {source, spec.get("ref"), spec.get("display"), export}:
            if alias:
                mapping[str(alias)] = value
    for child in list(pm):
        if _local(child) == "ExtendedData":
            pm.remove(child)
    ext = None
    if pairs:
        ext = pm.makeelement(_kml_ns() + "ExtendedData", {})
        for export, value, spec in pairs:
            data = pm.makeelement(_kml_ns() + "Data", {"name": export})
            display = spec.get("display") or spec.get("ref") or export
            dn = pm.makeelement(_kml_ns() + "displayName", {})
            dn.text = str(display or export)
            data.append(dn)
            val = pm.makeelement(_kml_ns() + "value", {})
            val.text = str(value)
            data.append(val)
            ext.append(data)
    name_text = ""
    for child in pm:
        if _local(child) == "name":
            name_text = child.text or ""
            break
    if use_ref:
        # Follow the reference: its balloon text and whether that balloon shows a field table.
        show_summary = bool(ref_layer.get("has_summary"))
        template = ref_layer.get("desc_template") or ""
    else:
        show_summary = bool(default_summary)
        template = ""
    summary = _summary_html(pairs) if show_summary else ""
    if template and "$[" in template:
        desc_html = _fill_template(template, mapping, name_text, summary)
    elif template:
        desc_html = template
    else:
        desc_html = summary
    _set_description(pm, desc_html)
    if ext is not None:
        pm.append(ext)
    return pairs


def _folder_path(folder, parent_path):
    name = _kml_folder_name(folder) or ""
    return parent_path + ((name,) if name else ())


def _placemark_style_id(pm):
    for child in pm:
        if _local(child) == "styleUrl":
            text = (child.text or "").strip()
            return text.rsplit("#", 1)[1].strip() if "#" in text else ""
    return ""


def _balloon_style_ids(pm, all_styles):
    """Ids of the plain Style elements that give this placemark its look.

    A styleUrl names either a Style or a StyleMap whose pairs lead to styles.
    """
    style_id = _placemark_style_id(pm)
    el = all_styles.get(style_id)
    if el is None:
        return []
    if "stylemap" not in (el.tag or "").lower():
        return [style_id]
    out = []
    for pair in el:
        if _local(pair) != "Pair":
            continue
        for child in pair:
            if _local(child) != "styleUrl":
                continue
            ref = (child.text or "").strip().rsplit("#", 1)[-1].strip()
            target = all_styles.get(ref)
            if target is not None and ref not in out and "stylemap" not in (target.tag or "").lower():
                out.append(ref)
    return out


def _apply_balloon(pm, balloon, shared):
    """Give one placemark the reference BalloonStyle.

    It goes on the shared styles the placemark uses. When it has none, or when
    another layer already put a different balloon on them, it goes inline.
    """
    targets = _balloon_style_ids(pm, shared["styles"])
    if targets and all(shared["balloons"].get(sid) in (None, balloon) for sid in targets):
        for sid in targets:
            shared["balloons"][sid] = balloon
        return
    style = None
    for child in pm:
        if _local(child) == "Style":
            style = child
            break
    if style is None:
        style = pm.makeelement(_kml_ns() + "Style", {})
        position = len(pm)
        for i, child in enumerate(pm):
            if _local(child) in ("name", "description", "ExtendedData", "Point", "LineString", "LinearRing", "Polygon", "MultiGeometry", "Track", "Model"):
                position = i
                break
        pm.insert(position, style)
    for child in list(style):
        if _local(child) == "BalloonStyle":
            style.remove(child)
    try:
        style.append(ET.fromstring(ET.tostring(balloon)))  # nosec B314
    except Exception:
        return


def _process_output(path, mapping, default_summary, on_progress=None):
    root, _raw = _kmz_get_kml_root(path)
    if root is None:
        raise ValueError(tr("输出文件无法重新读取。"))
    doc = _kml_find_document(root)
    if doc is None:
        doc = root
    index = []
    for item in mapping.get("index") or []:
        index.append((tuple(item.get("base_path") or ()), item))
    index.sort(key=lambda pair: len(pair[0]), reverse=True)
    units = mapping.get("units") or {}
    report = {"matched": 0, "unmatched": 0, "rewritten": 0, "balloons": {}, "styles": _get_all_styles_by_id(doc)}

    def find_unit(folder_path):
        for base, item in index:
            if not base:
                continue
            if folder_path == base:
                bucket = ""
            elif item.get("split") and len(folder_path) == len(base) + 1 and folder_path[:-1] == base:
                bucket = folder_path[-1]
            else:
                continue
            key = item["layer_id"] + "|" + (bucket or "")
            unit = units.get(key) or units.get(item["layer_id"] + "|") or {}
            return unit, key
        return {}, ""

    def find_folder(path):
        """The Folder element at a path under the document, or None."""
        node = doc
        for name in path:
            node = next((f for f in _kml_find_folders(node) if (_kml_folder_name(f) or "") == name), None)
            if node is None:
                return None
        return node

    def shape_rows():
        """Leave out the rows that are not ticked.

        An unticked layer row is only the folder its category rows sit in.
        A ticked layer row is written as one layer: the whole layer goes into
        its folder, and the ticked category rows stay below it as subfolders.
        """
        for base, item in index:
            if not item.get("split"):
                continue
            folder = find_folder(base)
            if folder is None:
                continue
            subs = _kml_find_folders(folder)
            if item.get("layer_checked"):
                whole = []
                for sub in subs:
                    whole.extend(
                        ET.fromstring(ET.tostring(pm))  # nosec B314
                        for pm in _kml_find_placemarks(sub) if _kml_has_geometry(pm)
                    )
                position = len(folder)
                for i, child in enumerate(folder):
                    if _local(child) == "Folder":
                        position = i
                        break
                for offset, pm in enumerate(whole):
                    folder.insert(position + offset, pm)
            keep = set(item.get("buckets") or [])
            for sub in subs:
                if (_kml_folder_name(sub) or "") not in keep:
                    folder.remove(sub)
            if not item.get("layer_checked") and not _kml_find_folders(folder):
                parent = find_folder(base[:-1]) if len(base) > 1 else doc
                if parent is not None:
                    parent.remove(folder)

    shape_rows()

    def walk(parent, prefix):
        for folder in _kml_find_folders(parent):
            fpath = _folder_path(folder, prefix)
            pms = [pm for pm in _kml_find_placemarks(folder) if _kml_has_geometry(pm)]
            if pms:
                unit, key = find_unit(fpath)
                if unit:
                    if unit.get("ref_layer") is not None:
                        report["matched"] += 1
                    else:
                        report["unmatched"] += 1
                    # None means the reference has no BalloonStyle: Google Earth's default balloon stays.
                    balloon = unit["ref_layer"].get("balloon") if unit.get("use_ref_style") and unit.get("ref_layer") is not None else None
                    for pm in pms:
                        _rewrite_placemark(pm, unit, default_summary)
                        if balloon is not None:
                            _apply_balloon(pm, balloon, report)
                    report["rewritten"] += len(pms)
            walk(folder, fpath)

    walk(doc, ())
    if report["balloons"]:
        for sid, balloon in report["balloons"].items():
            style_el = report["styles"].get(sid)
            if style_el is None:
                continue
            for child in list(style_el):
                if _local(child) == "BalloonStyle":
                    style_el.remove(child)
            with suppress(Exception):
                style_el.append(ET.fromstring(ET.tostring(balloon)))  # nosec B314
    data = _serialize_kml(root)
    low = path.lower()
    if low.endswith(".kmz"):
        tmp = path + ".tmp"
        with zipfile.ZipFile(path, "r") as zin, zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as zout:
            for info in zin.infolist():
                payload = zin.read(info.filename)
                if info.filename.lower().endswith("doc.kml"):
                    payload = data
                zout.writestr(info, payload)
        os.replace(tmp, path)
    else:
        with open(path, "wb") as handle:
            handle.write(data)
    return report


class KmzRefMatchPage(QWidget):
    """KMZ 字段匹配页：左匹配表 + 右字段对比。"""

    def __init__(self, host, parent=None):
        super(KmzRefMatchPage, self).__init__(parent)
        self.host = host
        self.ref_path = getattr(host, "_refmap_path", "") or ""
        self.profile = None
        self.ref_layers = []
        self._units = {}
        self._layer_items = {}
        self._bucket_items = {}
        self._unit_items = {}
        self._dirty = set()
        self._block = False
        self._batch = 0
        self._status_stale = False
        self._status_busy = False
        self._fields_stale = False
        self._current_unit = None
        self._field_mode = "plain"
        # The user's own choices, kept while the reference decides both switches.
        self._style_wanted = True
        self._summary_wanted = True
        self._tree_ratio = 0.6
        self._field_ratios = None
        self._sizing = False
        self._columns_ready = False
        self._tree_view_w = 0
        self._field_view_w = 0
        self._unmatched_item = None
        self.fid = load_fid("refmap")
        self._build()
        self._fill_tree()
        language_changed().connect(self._on_language)
        self._load_options()
        if self.ref_path and os.path.isfile(self.ref_path):
            self._set_reference(self.ref_path, restore=True)

    # ---------- UI ----------

    def _build(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(8, 8, 8, 8)
        root.setSpacing(6)
        top = QHBoxLayout()
        top.setSpacing(8)
        left_box = QGroupBox(tr("方案"))
        left_lay = QVBoxLayout(left_box)
        left_lay.setContentsMargins(6, 6, 6, 6)
        self.scheme = SchemeBar("refmap", self._scheme_data, self, stacked=True)
        self._schemes = self.scheme
        self.scheme.loadRequested.connect(self.load_scheme_data)
        left_lay.addWidget(self.scheme, 1)
        left_box.setMinimumHeight(72)
        right_box = QGroupBox(tr("KMZ 字段匹配"))
        right_lay = QVBoxLayout(right_box)
        right_lay.setContentsMargins(6, 6, 6, 6)
        right_lay.setSpacing(4)
        opt = QHBoxLayout()
        self.chk_fuzzy = _TreeCheck(tr("模糊匹配"))
        self.chk_fuzzy.setChecked(True)
        self.chk_fuzzy.setToolTip(tr("勾选后自动匹配使用更宽松的名称相似度。"))
        self.chk_fuzzy.stateChanged.connect(self._on_fuzzy_changed)
        self.chk_style = _TreeCheck(tr("参考气球"))
        self.chk_summary = _TreeCheck(tr("显示摘要"))
        self.chk_empty = _TreeCheck(tr("导出空图层"))
        self.chk_style.setChecked(True)
        self.chk_summary.setChecked(True)
        self.chk_summary.setToolTip(tr("勾选后，说明里放一张字段表，供 Google Earth 左侧列表使用。"))
        self.chk_style.setToolTip(tr("勾选后，气球样式和是否显示摘要都跟随参考 KMZ；图标仍用导出 KMZ 的样式。"))
        self.chk_empty.setToolTip(tr("勾选：没有要素的图层也写成空文件夹。不勾选：跳过这些图层。"))
        self.chk_style.stateChanged.connect(self._on_style_changed)
        self.chk_style.stateChanged.connect(self._sync_summary_enabled)
        self.chk_summary.stateChanged.connect(self._on_summary_changed)
        self._sync_summary_enabled()
        for chk in (self.chk_fuzzy, self.chk_style, self.chk_summary, self.chk_empty):
            chk.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            opt.addWidget(chk, 1)
        fid_wrap = QWidget()
        fid_wrap.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        fid_row = QHBoxLayout(fid_wrap)
        fid_row.setContentsMargins(0, 0, 0, 0)
        fid_row.setSpacing(4)
        self.btn_fid = QPushButton("FID")
        self.btn_fid.setFixedWidth(52)
        self.btn_fid.setFixedHeight(28)
        self.btn_fid.setToolTip("只列出已有 FID 字段的图层。勾选后写出该字段；不勾选则不写出。关掉再打开，勾选回到 0。")
        self.btn_fid.setProperty("tip", "只列出已有 FID 字段的图层。勾选后写出该字段；不勾选则不写出。关掉再打开，勾选回到 0。")
        self.btn_fid.setStyleSheet(
            "QPushButton { background: #f4fbfe; color: #023e8a; border: 1px solid #0277bd;"
            " border-radius: 6px; padding: 2px 6px; min-width: 0px; font-weight: bold; }"
            "QPushButton:hover { background: #d7f4fb; }"
        )
        self.btn_fid.clicked.connect(self._edit_fid)
        from .icons import tool_icon
        self.btn_fid_settings = QToolButton()
        self.btn_fid_settings.setAutoRaise(True)
        self.btn_fid_settings.setIcon(tool_icon("mActionOptions.svg", "设", "#01579b"))
        self.btn_fid_settings.setIconSize(QSize(18, 18))
        self.btn_fid_settings.setFixedSize(28, 28)
        self.btn_fid_settings.setToolTip("设置")
        self.btn_fid_settings.setProperty("tip", "设置")
        self.btn_fid_settings.setStyleSheet(
            "QToolButton { background: #e0f7fa; border: 1px solid #0277bd; border-radius: 6px; }"
            "QToolButton:hover { background: #b3e5fc; }"
        )
        self.btn_fid_settings.clicked.connect(self._open_refmap_settings)
        fid_row.addWidget(self.btn_fid)
        fid_row.addWidget(self.btn_fid_settings)
        opt.addWidget(fid_wrap, 0)
        right_lay.addLayout(opt)
        btns = QHBoxLayout()
        self.btn_ref = styled_button("更换参考")
        self.btn_layer_auto = styled_button("图层自动匹配")
        self.btn_ok = styled_button("导出KMZ")
        self.btn_qgis = styled_button("导出QGIS")
        self.btn_ref.clicked.connect(self._pick_reference)
        self.btn_layer_auto.clicked.connect(self._on_auto_layers)
        self.btn_ok.clicked.connect(self._start_export)
        self.btn_qgis.clicked.connect(self._on_export_qgis)
        for btn in (self.btn_ref, self.btn_layer_auto, self.btn_ok, self.btn_qgis):
            btns.addWidget(btn, 1)
        right_lay.addLayout(btns)
        self._button_heights = _EqualHeights((self.btn_ref, self.btn_layer_auto, self.btn_ok, self.btn_qgis))
        right_box.setMinimumHeight(72)
        top.addWidget(left_box, 2)
        top.addWidget(right_box, 3)
        root.addLayout(top)

        self.left_box = QGroupBox(tr("匹配"))
        left = QVBoxLayout(self.left_box)
        left.setContentsMargins(6, 6, 6, 6)
        self.tree = QTreeWidget()
        self.tree.setColumnCount(2)
        self.tree.setHeaderLabels([tr("QGIS图层"), tr("KMZ图层")])
        self.tree.setUniformRowHeights(False)
        self.tree.setRootIsDecorated(True)
        self.tree.setStyleSheet(_SELECT_STYLE)
        self.tree.itemSelectionChanged.connect(self._on_selection_changed)
        self.tree.itemChanged.connect(self._on_item_changed)
        header = self.tree.header()
        header.setStretchLastSection(False)
        header.sectionResized.connect(self._on_tree_resized)
        left.addWidget(self.tree, 1)
        self.left_box.setMinimumHeight(160)

        self.right_box = QGroupBox(tr("字段匹配"))
        right = QVBoxLayout(self.right_box)
        right.setContentsMargins(6, 6, 6, 6)
        self.right_hint = QLabel(tr("点击左侧图层后，这里显示它的字段对比。"))
        self.right_hint.setWordWrap(True)
        right.addWidget(self.right_hint)
        self.field_table = QTableWidget()
        self.field_table.setColumnCount(3)
        self.field_table.setHorizontalHeaderLabels([tr("导出"), tr("原字段"), tr("导出字段名")])
        self.field_table.verticalHeader().setVisible(False)
        self.field_table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        right.addWidget(self.field_table, 1)
        self.field_table.horizontalHeader().sectionResized.connect(self._on_field_resized)
        fbtns = QHBoxLayout()
        self.btn_fauto = styled_button("字段自动匹配")
        self.btn_fadd = styled_button("加入 QGIS 字段")
        self.btn_fauto.clicked.connect(self._auto_current_fields)
        self.btn_fadd.clicked.connect(self._add_current_field)
        fbtns.addWidget(self.btn_fauto, 4)
        fbtns.addStretch(2)
        fbtns.addWidget(self.btn_fadd, 4)
        right.addLayout(fbtns)
        self.right_box.setMinimumHeight(160)

        self.split = QSplitter(Qt.Orientation.Horizontal)
        self.split.setChildrenCollapsible(False)
        self.split.addWidget(self.left_box)
        self.split.addWidget(self.right_box)
        self.split.setStretchFactor(0, 3)
        self.split.setStretchFactor(1, 2)
        root.addWidget(self.split, 1)
        self.status = QLabel("")
        self.status.setWordWrap(True)
        root.addWidget(self.status)
        self._refresh_ref_label()

    def _on_language(self, *_args):
        self.left_box.setTitle(tr("匹配"))
        self.right_box.setTitle(tr("字段匹配"))
        self.tree.setHeaderLabels([tr("QGIS图层"), tr("KMZ图层")])
        self.right_hint.setText(tr("点击左侧图层后，这里显示它的字段对比。"))
        self.btn_ref.setText(tr("更换参考"))
        self.btn_layer_auto.setText(tr("图层自动匹配"))
        self.btn_ok.setText(tr("导出KMZ"))
        self.btn_qgis.setText(tr("导出QGIS"))
        self.btn_fid.setText("FID")
        if getattr(self, "btn_fid_settings", None) is not None:
            self.btn_fid_settings.setToolTip(tr("设置"))
        self.btn_fauto.setText(tr("字段自动匹配"))
        self.btn_fadd.setText(tr("加入 QGIS 字段"))
        self.chk_fuzzy.setText(tr("模糊匹配"))
        self.chk_summary.setText(tr("显示摘要"))
        self.chk_style.setText(tr("参考气球"))
        self.chk_empty.setText(tr("导出空图层"))
        self._refresh_ref_label()
        self._refresh_status()
        unit = self._current_unit
        if unit is not None:
            self._refresh_fields_panel()

    def _followed_refs(self):
        """Reference layers that an exported row is matched to.

        A reference without a BalloonStyle counts as well: Google Earth shows
        its default balloon for it, so the export simply keeps its own balloon.
        """
        return [unit["ref_layer"] for unit in self._units.values()
                if unit.get("checked", True) and unit.get("ref_layer") is not None]

    def _sync_style_enabled(self):
        """参考气球 needs a reference layer behind some exported row.

        Only then is there an effect to copy. Otherwise the box is greyed out
        and the export keeps its default balloon.
        """
        readable = bool(self._followed_refs())
        wanted = bool(getattr(self, "_style_wanted", True))
        was = self._block
        self._block = True
        try:
            self.chk_style.setEnabled(readable)
            self.chk_style.setChecked(readable and wanted)
        finally:
            self._block = was
        self._sync_summary_enabled()

    def _on_style_changed(self, _state):
        if not self._block:
            self._style_wanted = self.chk_style.isChecked()

    def _on_summary_changed(self, _state):
        if not self._block and self.chk_summary.isEnabled():
            self._summary_wanted = self.chk_summary.isChecked()

    def _sync_summary_enabled(self, *_args):
        """With 参考气球 on, the summary follows the reference and its switch is greyed out."""
        follow = self.chk_style.isChecked() and bool(self._followed_refs())
        was = self._block
        self._block = True
        try:
            self.chk_summary.setEnabled(not follow)
            if follow:
                # Greyed out: it only shows whether the reference balloon has a field table.
                self.chk_summary.setChecked(any(ref.get("has_summary") for ref in self._followed_refs()))
            else:
                self.chk_summary.setChecked(bool(getattr(self, "_summary_wanted", True)))
        finally:
            self._block = was
        self.chk_summary.setToolTip(
            tr("跟随参考 KMZ：参考气球显示摘要时才显示。") if follow
            else tr("勾选后，说明里放一张字段表，供 Google Earth 左侧列表使用。")
        )

    def _refresh_ref_label(self):
        pass

    def showEvent(self, event):
        super(KmzRefMatchPage, self).showEvent(event)
        self._apply_default_columns()

    def _on_tree_resized(self, *_args):
        if self._sizing:
            return
        total = self.tree.columnWidth(0) + self.tree.columnWidth(1)
        if total > 40:
            self._tree_ratio = self.tree.columnWidth(0) / float(total)

    def _on_field_resized(self, *_args):
        if self._sizing:
            return
        widths = [self.field_table.columnWidth(index) for index in range(3)]
        total = sum(widths)
        if total > 40:
            self._field_ratios = [width / float(total) for width in widths]

    def _apply_default_columns(self):
        """First show only. Later drags stay as the user left them."""
        if self._columns_ready or self._sizing:
            return
        self._sizing = True
        try:
            applied = False
            try:
                width = self.tree.viewport().width()
            except Exception:
                width = 0
            if width > 80:
                left = int(width * 0.6)
                self.tree.setColumnWidth(0, left)
                self.tree.setColumnWidth(1, max(1, width - left))
                self._tree_view_w = width
                self._tree_ratio = 0.6
                applied = True
            try:
                field_width = self.field_table.viewport().width()
            except Exception:
                field_width = 0
            if field_width > 80:
                ratios = (0.3, 0.3, 0.4) if self._field_mode == "match" else (0.2, 0.4, 0.4)
                widths = [int(field_width * part) for part in ratios]
                widths[2] = field_width - widths[0] - widths[1]
                for index, column in enumerate(widths):
                    self.field_table.setColumnWidth(index, max(1, column))
                self._field_view_w = field_width
                self._field_ratios = list(ratios)
                applied = True
            if applied:
                self._columns_ready = True
        finally:
            self._sizing = False

    def _scale_columns(self):
        """Window resize keeps the user's current proportions. Small popup changes are ignored."""
        if not self._columns_ready or self._sizing:
            return
        self._sizing = True
        try:
            try:
                width = self.tree.viewport().width()
            except Exception:
                width = 0
            previous = self._tree_view_w
            if width > 80 and previous > 80 and abs(width - previous) >= 8:
                scale = width / float(previous)
                self.tree.setColumnWidth(0, max(1, int(self.tree.columnWidth(0) * scale)))
                self.tree.setColumnWidth(1, max(1, int(self.tree.columnWidth(1) * scale)))
                self._tree_view_w = width
                total = self.tree.columnWidth(0) + self.tree.columnWidth(1)
                if total:
                    self._tree_ratio = self.tree.columnWidth(0) / float(total)
            try:
                field_width = self.field_table.viewport().width()
            except Exception:
                field_width = 0
            previous_field = self._field_view_w
            if field_width > 80 and previous_field > 80 and abs(field_width - previous_field) >= 8:
                scale = field_width / float(previous_field)
                count = self.field_table.columnCount()
                for index in range(count):
                    self.field_table.setColumnWidth(index, max(1, int(self.field_table.columnWidth(index) * scale)))
                self._field_view_w = field_width
                total = sum(self.field_table.columnWidth(index) for index in range(count))
                if total:
                    self._field_ratios = [self.field_table.columnWidth(index) / float(total) for index in range(count)]
        finally:
            self._sizing = False

    def _open_refmap_settings(self):
        from .settings_dialog import show_settings

        show_settings(self.host, "refmap")

    def _edit_fid(self):
        layers = []
        seen = set()
        for unit in self._units.values():
            layer_id = unit.get("layer_id") or ""
            if not layer_id or layer_id in seen or unit.get("bucket"):
                continue
            layer = unit.get("layer")
            names = []
            if layer is not None:
                try:
                    names = [field.name() for field in layer.fields()]
                except Exception:
                    names = []
            if not fid_field_name(names):
                continue
            seen.add(layer_id)
            layers.append((layer_id, unit.get("legend") or layer_id, int(unit.get("count") or 0)))
        self.fid.prune([layer_id for layer_id, _name, _count in layers])
        edit_fid(self, self.fid, layers)
        save_fid("refmap", self.fid)

    def _row_title(self, unit):
        name = unit.get("bucket") or unit.get("legend") or ""
        if name == "其他":
            name = tr("其他")
        return "{0}  {1}".format(int(unit.get("count") or 0), name)

    def resizeEvent(self, event):
        super(KmzRefMatchPage, self).resizeEvent(event)
        if not self._columns_ready:
            self._apply_default_columns()
        else:
            self._scale_columns()

    # ---------- reference ----------

    def _pick_reference(self):
        start = os.path.dirname(self.ref_path) if self.ref_path else ""
        path, _selected = QFileDialog.getOpenFileName(
            self, tr("选择参考 KMZ/KML"), start, "KMZ/KML (*.kmz *.kml)"
        )
        if path:
            self._set_reference(path)

    def _set_reference(self, path, restore=False):
        path = (path or "").strip()
        if not path or not os.path.isfile(path):
            return
        try:
            profile = load_reference(path)
        except Exception as exc:
            QMessageBox.warning(self, tr("KMZ 字段匹配"), str(exc))
            return
        if not profile.get("layers"):
            QMessageBox.warning(self, tr("KMZ 字段匹配"), tr("参考中没有可匹配的图层。"))
            return
        self.ref_path = path
        if hasattr(self.host, "_set_refmap"):
            self.host._set_refmap(path)
        else:
            self.host._refmap_path = path
        self.ref_path = getattr(self.host, "_refmap_path", "") or path
        self.profile = profile
        self.ref_layers = profile.get("layers") or []
        self._begin_batch()
        try:
            self._rebuild_all_combos()
            self._auto_all_layers()
            self._auto_all_fields()
        finally:
            self._end_batch()
        self._refresh_all()

    def _rebuild_all_combos(self):
        for unit in self._units.values():
            unit["ref_layer"] = None
            unit["ref_path"] = None
            unit["manual"] = False
            unit["specs"] = []
            unit["use_ref_style"] = False
            if unit.get("style_box") is not None:
                unit["style_box"].setChecked(False)
            self._reload_combo(unit)
            self._ref_changed(unit)

    def _match_rules(self):
        """Hide matched KMZ names from other lists. Repeat matching needs that hide switch off."""
        from .prefs import pref

        hide = bool(pref("refmap.hide_matched", True))
        multi = bool(pref("refmap.allow_multi", False)) and not hide
        return hide, multi

    def _taken_ids(self, unit):
        """KMZ layers already chosen on a different QGIS layer."""
        taken = set()
        for other in self._units.values():
            if other is unit or other.get("layer_id") == unit.get("layer_id"):
                continue
            ref = other.get("ref_layer")
            if ref is not None:
                taken.add(id(ref))
        return taken

    def _ref_options(self, unit):
        """Reference layers this row may pick.

        Lines are offered to line layers, points to point layers and so on;
        mixed or unknown types go with anything. With 隐藏已匹配图层 on, a layer
        matched on another row is left out, except for this row's own match.
        Rows split from one QGIS layer share that layer's match.
        """
        hide, _multi = self._match_rules()
        own = unit.get("ref_layer")
        taken = self._taken_ids(unit)
        geom = unit.get("geom")
        out = []
        for index, ref in enumerate(self.ref_layers):
            if ref is own:
                out.append(index)
                continue
            if hide and id(ref) in taken:
                continue
            if _geom_compatible(geom, ref.get("geom")):
                out.append(index)
        return out

    def _reload_combo(self, unit):
        """Refill one KMZ layer list: 不匹配, the current match, then the layers still free."""
        combo = unit.get("combo")
        if combo is None:
            return
        current = unit.get("ref_layer")
        _hide, multi = self._match_rules()
        taken = self._taken_ids(unit)
        was = self._block
        self._block = True
        try:
            combo.blockSignals(True)
            combo.clear()
            combo.addItem(tr("（不匹配）"), None)
            chosen = 0
            for index in self._ref_options(unit):
                ref = self.ref_layers[index]
                label = ref_display_path(ref.get("path"), ref.get("name") or "")
                combo.addItem(label, index)
                row = combo.count() - 1
                blocked = (not multi) and ref is not current and id(ref) in taken
                tip = tr("已经匹配，不能再选。") if blocked else label
                combo.setItemData(row, tip, Qt.ItemDataRole.ToolTipRole)
                if blocked:
                    item = combo.model().item(row) if combo.model() is not None else None
                    if item is not None:
                        item.setEnabled(False)
                if ref is current:
                    chosen = combo.count() - 1
            combo.setCurrentIndex(chosen)
            current_tip = combo.itemData(chosen, Qt.ItemDataRole.ToolTipRole) or combo.currentText()
            combo.setToolTip(str(current_tip or ""))
        finally:
            combo.blockSignals(False)
            self._block = was

    def _reload_all_combos(self):
        for unit in self._units.values():
            self._reload_combo(unit)

    # ---------- tree / units ----------

    def _unit_key(self, layer_id, bucket=""):
        return layer_id + "|" + (bucket or "")

    def _panel_fields(self, fields):
        return [
            {"source": name, "export": name, "on": True, "ref": "", "display": "", "missing": False}
            for name in (fields or [])
        ]

    def _make_unit(self, layer_id, legend, layer, fields, base_path, bucket="", split="", match_name=""):
        key = self._unit_key(layer_id, bucket)
        unit = {
            "key": key,
            "checked": True,
            "layer_id": layer_id,
            "layer": layer,
            "legend": legend,
            "match_name": match_name or legend,
            "manual": False,
            "bucket": bucket,
            "split": split,
            "base_path": list(base_path),
            "geom": _geom_label(layer),
            "fields": list(fields or []),
            "count": _kmz_feature_count(layer) if not bucket else 0,
            "panel_fields": self._panel_fields(fields),
            "plain_specs": None,
            "name_field": "Name",
            "ref_path": None,
            "specs": [],
            "use_ref_style": False,
            "ref_layer": None,
        }
        self._units[key] = unit
        return unit

    def _fill_tree(self):
        self._block = True
        self.tree.clear()
        self._units.clear()
        self._layer_items.clear()
        self._bucket_items.clear()
        self._unit_items.clear()
        nodes = _kmz_stamp_tree(_export_vector_tree())

        def add(nodes, parent, group_path):
            for item in nodes or []:
                kind = item.get("type")
                if kind == "group":
                    legend = item.get("name") or "组"
                    node_item = QTreeWidgetItem(parent)
                    node_item.setText(0, legend)
                    path_key = _kmz_path_key(item.get("path"))
                    node_item.setData(0, Qt.ItemDataRole.UserRole, ("group", path_key))
                    node_item.setData(0, Qt.ItemDataRole.UserRole + 1, "group")
                    node_item.setData(0, Qt.ItemDataRole.UserRole + 7, legend)
                    node_item.setFlags((node_item.flags() | Qt.ItemFlag.ItemIsUserCheckable | Qt.ItemFlag.ItemIsEnabled) & ~Qt.ItemFlag.ItemIsEditable)
                    node_item.setCheckState(0, Qt.CheckState.Checked)
                    font = node_item.font(0)
                    font.setBold(True)
                    node_item.setFont(0, font)
                    add(item.get("children") or [], node_item, group_path + (legend,))
                    continue
                layer = item.get("layer")
                if not isinstance(layer, QgsVectorLayer):
                    continue
                try:
                    layer_id = layer.id() or ""
                except Exception:
                    layer_id = ""
                if not layer_id:
                    continue
                legend = item.get("name") or layer.name() or "图层"
                fields = _layer_fields(layer)
                base_path = tuple(group_path + (legend,))
                node_item = QTreeWidgetItem(parent)
                node_item.setData(0, Qt.ItemDataRole.UserRole, ("layer", layer_id))
                node_item.setData(0, Qt.ItemDataRole.UserRole + 1, "layer")
                node_item.setData(0, Qt.ItemDataRole.UserRole + 2, layer_id)
                node_item.setData(0, Qt.ItemDataRole.UserRole + 3, fields)
                node_item.setData(0, Qt.ItemDataRole.UserRole + 7, legend)
                node_item.setFlags((node_item.flags() | Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable) & ~Qt.ItemFlag.ItemIsEditable & ~Qt.ItemFlag.ItemIsUserCheckable)
                unit = self._make_unit(layer_id, legend, layer, fields, base_path)
                self._layer_items[layer_id] = node_item
                self._attach_layer_row(node_item, unit)
                self._sync_buckets(node_item, unit)

        add(nodes, self.tree.invisibleRootItem(), ())
        self.tree.expandAll()
        self._unmatched_item = None
        self._block = False
        self._refresh_all()

    def _name_label(self, text):
        label = QLabel(text)
        label.setWordWrap(True)
        return label

    def _split_combo(self, unit):
        combo = NoWheelComboBox()
        combo.addItem(tr("（不拆分）"), "")
        combo.addItem(tr("按QGIS分类"), "qgis")
        classified = False
        try:
            classified = bool(_kmz_layer_classified(unit.get("layer")))
        except Exception:
            classified = False
        combo.model().item(1).setEnabled(classified)
        for fname in unit.get("fields") or []:
            combo.addItem(fname, "f:" + fname)
        combo.setCurrentIndex(0)
        combo.currentIndexChanged.connect(lambda _i, u=unit, c=combo, it=None: self._split_changed(u, c))
        combo.setToolTip(tr("默认不拆分。按 QGIS 分类：用符号化里的分类或分级做子文件夹，没有分类时不可选。选某个字段：用这个字段的不同值做子文件夹。"))
        return combo

    def _row_check(self, unit, item, handler):
        # Rows use this box only; the tree's own box would sit under it and show twice.
        check = _TreeCheck()
        check.setChecked(bool(unit.get("checked", True)))
        check.stateChanged.connect(lambda state, u=unit, it=item: handler(u, it, state))
        unit["check_box"] = check
        return check

    def _layer_check(self, unit, item):
        return self._row_check(unit, item, self._layer_check_changed)

    def _bucket_check(self, unit, item):
        """Category rows are exported one by one, so each has its own box, ticked by default."""
        return self._row_check(unit, item, self._bucket_check_changed)

    def _layer_check_changed(self, unit, item, state):
        if self._block or unit is None:
            return
        self._sync_check_box(unit["layer_id"], state)
        self._refresh_after_check(item)

    def _bucket_check_changed(self, unit, item, state):
        if self._block or unit is None:
            return
        self._set_bucket_checked(unit, Qt.CheckState(state) == Qt.CheckState.Checked)
        self._refresh_after_check(item)

    def _refresh_after_check(self, item):
        self._update_group_states(item)
        self._sync_style_enabled()
        self._refresh_status()

    def _set_bucket_checked(self, unit, checked):
        box = unit.get("check_box")
        if box is not None:
            box.blockSignals(True)
            box.setChecked(bool(checked))
            box.blockSignals(False)
        unit["checked"] = bool(checked)

    def _row_exported(self, unit):
        """A layer leaves something in the file when the layer row or a category row is ticked."""
        return bool(unit.get("checked")) or any(b.get("checked") for b in self._bucket_units(unit))

    def _sync_check_box(self, layer_id, state):
        unit = self._units.get(self._unit_key(layer_id))
        box = unit.get("check_box") if unit else None
        checked = Qt.CheckState(state) == Qt.CheckState.Checked
        if box is not None:
            box.blockSignals(True)
            box.setChecked(checked)
            box.blockSignals(False)
        if unit is not None:
            unit["checked"] = checked
        # The layer row itself has no check state: its box is the widget above.

    def _set_item_check(self, item, state):
        was = self._block
        self._block = True
        try:
            item.setCheckState(0, state)
        finally:
            self._block = was

    def _update_group_states(self, item):
        parent = item.parent() if item is not None else None
        while parent is not None:
            states = []
            self._collect_layer_states(parent, states)
            if states:
                # Folders are either ticked or not, never half ticked: ticked when any layer is.
                state = Qt.CheckState.Checked if any(states) else Qt.CheckState.Unchecked
                self._set_item_check(parent, state)
            parent = parent.parent()

    def _collect_layer_states(self, item, states):
        for i in range(item.childCount()):
            child = item.child(i)
            data = child.data(0, Qt.ItemDataRole.UserRole)
            if isinstance(data, tuple) and data[0] == "layer":
                unit = self._units.get(self._unit_key(data[1]))
                if unit is not None:
                    states.append(self._row_exported(unit))
            self._collect_layer_states(child, states)

    def _ref_combo(self, unit):
        combo = NoWheelComboBox()
        unit["combo"] = combo
        combo.currentIndexChanged.connect(lambda _idx, u=unit: self._on_ref_combo(u))
        self._reload_combo(unit)
        return combo

    def _attach_layer_row(self, item, unit):
        box = QWidget()
        lay = QHBoxLayout(box)
        lay.setContentsMargins(2, 1, 2, 1)
        lay.setSpacing(4)
        lay.addWidget(self._layer_check(unit, item), 0)
        label = self._name_label(self._row_title(unit))
        unit["name_label"] = label
        split = self._split_combo(unit)
        unit["split_combo"] = split
        lay.addWidget(label, 3)
        lay.addWidget(split, 2)
        self.tree.setItemWidget(item, 0, box)
        ref_combo = self._ref_combo(unit)
        self.tree.setItemWidget(item, 1, ref_combo)
        unit["combo"] = ref_combo
        self._unit_items[unit["key"]] = item

    def _attach_bucket_row(self, parent_item, unit):
        item = QTreeWidgetItem(parent_item)
        item.setData(0, Qt.ItemDataRole.UserRole, ("unit", unit["key"]))
        item.setFlags(item.flags() | Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable)
        box = QWidget()
        lay = QHBoxLayout(box)
        lay.setContentsMargins(2, 1, 2, 1)
        lay.setSpacing(4)
        lay.addWidget(self._bucket_check(unit, item), 0)
        label = self._name_label(self._row_title(unit))
        unit["name_label"] = label
        lay.addWidget(label, 1)
        self.tree.setItemWidget(item, 0, box)
        ref_combo = self._ref_combo(unit)
        self.tree.setItemWidget(item, 1, ref_combo)
        unit["combo"] = ref_combo
        self._unit_items[unit["key"]] = item
        self._bucket_items[unit["key"]] = item
        self._refresh_unit(unit)
        return item

    def _split_changed(self, unit, combo):
        if self._block:
            return
        self._block = True
        try:
            layer_item = self._layer_items.get(unit["layer_id"])
            if layer_item is not None:
                self._sync_buckets(layer_item, unit)
            self._auto_all_layers()
            self._auto_all_fields()
            self._refresh_all()
        finally:
            self._block = False

    def _sync_buckets(self, layer_item, unit):
        split_data = ""
        combo = unit.get("split_combo")
        if combo is not None:
            split_data = combo.currentData() or ""
        split = _split_export_value(split_data)
        was_split = bool(unit.get("split"))
        counted = bucket_counts(unit.get("layer"), split) if split else []
        if split and not pref("refmap.other_bucket", True):
            counted = [(label, count) for label, count in counted if label != "其他"]
        buckets = [label for label, _count in counted]
        counts = {label: count for label, count in counted}
        # remove old bucket rows
        for i in range(layer_item.childCount() - 1, -1, -1):
            child = layer_item.child(i)
            data = child.data(0, Qt.ItemDataRole.UserRole)
            if isinstance(data, tuple) and data[0] == "unit":
                key = data[1]
                self._units.pop(key, None)
                self._bucket_items.pop(key, None)
                self._unit_items.pop(key, None)
                layer_item.removeChild(child)
        unit["split"] = split
        unit["buckets"] = buckets
        for bucket in buckets:
            legend = unit["legend"] + " / " + bucket
            bunit = self._make_unit(unit["layer_id"], legend, unit["layer"], unit["fields"], unit["base_path"], bucket, split, unit["match_name"])
            bunit["count"] = counts.get(bucket, 0)
            bunit["split_combo"] = None
            self._attach_bucket_row(layer_item, bunit)
        layer_item.setExpanded(True)
        # Turning a split on ticks every category row and unticks the layer row, which then
        # only holds them. Turning it off ticks the layer row again. Later changes are the user's.
        if split and not was_split:
            self._sync_check_box(unit["layer_id"], Qt.CheckState.Unchecked)
        elif not split and was_split:
            self._sync_check_box(unit["layer_id"], Qt.CheckState.Checked)
        self._update_group_states(layer_item)

    # ---------- match ----------

    def _ref_for_combo(self, combo):
        if combo is None:
            return None
        index = combo.currentData()
        if isinstance(index, int) and 0 <= index < len(self.ref_layers):
            return self.ref_layers[index]
        return None

    def _set_unit_ref(self, unit, ref, manual=False):
        """Point one row at a reference layer (None = 不匹配)."""
        combo = unit.get("combo")
        if combo is None:
            return
        # Kept in the list first: it is the row's own match and always stays selectable.
        unit["ref_layer"] = ref
        self._reload_combo(unit)
        self._ref_changed(unit, manual=manual)
        if not self._batch:
            # Another row may have lost or regained this reference layer.
            for other in self._units.values():
                if other is not unit:
                    self._reload_combo(other)
            self._sync_style_enabled()

    def _on_ref_combo(self, unit):
        """The user picked a KMZ layer in one row."""
        if self._block:
            return
        self._set_unit_ref(unit, self._ref_for_combo(unit.get("combo")), manual=True)
        self._push_mother(unit)

    def _copy_settings(self, source, target):
        target["specs"] = [dict(spec) for spec in source.get("specs") or []]
        target["panel_fields"] = [dict(spec) for spec in source.get("panel_fields") or []]
        plain = source.get("plain_specs")
        target["plain_specs"] = [dict(spec) for spec in plain] if plain is not None else None
        target["name_field"] = source.get("name_field", "Name")
        self._dirty.discard(target["key"])

    def _push_mother(self, unit):
        """A change made on a layer row replaces the settings of every category row split from it.

        The reference layer, the field pairs, the export names and the ticked
        fields are all copied. A category row can then be changed on its own,
        until the layer row is changed again.
        """
        if unit.get("bucket"):
            return
        buckets = self._bucket_units(unit)
        if not buckets:
            return
        self._begin_batch()
        moved = False
        try:
            for bucket in buckets:
                bucket["manual"] = True
                if bucket.get("ref_layer") is not unit.get("ref_layer"):
                    self._set_unit_ref(bucket, unit.get("ref_layer"))
                    moved = True
                self._copy_settings(unit, bucket)
                self._refresh_unit(bucket)
        finally:
            self._end_batch()
        # The field table on the right is left alone, so typing in it is not interrupted.
        if moved:
            self._reload_all_combos()
            self._sync_style_enabled()
        self._refresh_status()

    def _ref_changed(self, unit, manual=False):
        ref = self._ref_for_combo(unit.get("combo"))
        if manual:
            unit["manual"] = True
        if unit.get("ref_layer") is not ref:
            unit["specs"] = auto_match_fields(unit["fields"], ref.get("fields") or []) if ref else []
            self._dirty.discard(unit["key"])
        unit["ref_layer"] = ref
        unit["ref_path"] = tuple(ref.get("path") or ()) if ref else None
        self._refresh_unit(unit)
        self._refresh_status()
        self._refresh_fields_panel()

    def _bucket_units(self, unit):
        return [other for other in self._units.values()
                if other.get("bucket") and other.get("layer_id") == unit.get("layer_id")]

    def _on_auto_layers(self):
        """The 图层自动匹配 button: match every row again, manual choices included."""
        manual = [unit for unit in self._units.values() if unit.get("manual")]
        if manual:
            answer = QMessageBox.question(
                self, tr("图层自动匹配"),
                tr("自动匹配会覆盖 {0} 行手动改动过的匹配，是否继续？").format(len(manual)),
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if answer != QMessageBox.StandardButton.Yes:
                return
            for unit in manual:
                unit["manual"] = False
        self._auto_all_layers()

    def _auto_all_layers(self):
        """Match every row to a reference layer, best pair first, one reference layer each.

        A category row is matched by its own category name. Rows changed by hand
        keep their match. Only ticked rows reserve their reference layer, because
        only those are written to the file; the others are matched afterwards
        with what is left.
        """
        units = [unit for unit in self._units.values() if unit.get("combo") is not None]
        fuzzy = self.chk_fuzzy.isChecked()

        def info(unit):
            if unit.get("bucket"):
                return {"key": unit["key"], "name": unit["bucket"],
                        "path": list(unit["base_path"]) + [unit["bucket"]], "geom": unit["geom"]}
            return {"key": unit["key"], "name": unit["match_name"], "path": unit["base_path"], "geom": unit["geom"]}

        taken = {id(unit["ref_layer"]) for unit in units
                 if unit.get("manual") and unit.get("checked", True) and unit.get("ref_layer") is not None}
        wanted = {}
        for exported in (True, False):
            group = [unit for unit in units if not unit.get("manual") and bool(unit.get("checked", True)) == exported]
            found = auto_match_layers(
                [info(unit) for unit in group],
                [ref for ref in self.ref_layers if id(ref) not in taken],
                fuzzy,
            )
            wanted.update(found)
            taken.update(id(ref) for ref in found.values())
        self._begin_batch()
        try:
            for unit in units:
                if unit.get("manual"):
                    continue
                ref = wanted.get(unit["key"])
                if ref is not unit.get("ref_layer"):
                    self._set_unit_ref(unit, ref)
        finally:
            self._end_batch()
        exported = [unit for unit in units if unit.get("checked", True)]
        matched = sum(1 for unit in exported if unit.get("ref_layer") is not None)
        self._refresh_all()
        if fuzzy and matched == 0 and exported:
            self.status.setText(tr("自动匹配未找到合适的 KMZ 图层，请尝试手动选择。"))
        else:
            self._refresh_status()

    def _on_fuzzy_changed(self, _state):
        if self._block:
            return
        self._auto_all_layers()

    def _auto_all_fields(self):
        for unit in self._units.values():
            ref = unit.get("ref_layer")
            if ref is None or unit["key"] in self._dirty or unit.get("specs"):
                continue
            unit["specs"] = auto_match_fields(unit["fields"], ref.get("fields") or [])
            self._refresh_unit(unit)
        self._refresh_status()

    def _auto_current_fields(self):
        unit = self._current_unit
        ref = unit.get("ref_layer") if unit else None
        if unit is None or ref is None:
            return
        unit["specs"] = auto_match_fields(unit["fields"], ref.get("fields") or [])
        self._dirty.discard(unit["key"])
        self._refresh_unit(unit)
        self._push_mother(unit)
        self._refresh_fields_panel()
        self._refresh_status()

    def _unit_state(self, unit):
        ref = unit.get("ref_layer")
        if ref is None:
            return "none"
        by_ref = {}
        for spec in unit.get("specs") or []:
            by_ref[(spec.get("ref") or "").strip().casefold()] = spec
        for field in ref.get("fields") or []:
            key = (field.get("name") or "").strip().casefold()
            spec = by_ref.get(key)
            if spec is None:
                return "partial"
            src = (spec.get("source") or "").strip()
            exp = (spec.get("export") or src).strip()
            auto_exp = (field.get("display") or field.get("name") or "").strip()
            ok = bool(src) and src.casefold() == key and exp in (src, auto_exp, key) and bool(spec.get("on", True))
            if not ok:
                return "partial"
        return "ok"

    def _refresh_unit(self, unit):
        label = unit.get("name_label")
        if label is None:
            return
        state = self._unit_state(unit)
        color = {"none": "#c62828", "partial": "#1565c0", "ok": "#2e7d32"}.get(state, "#c62828")
        label.setStyleSheet("color:{0};{1}".format(color, "font-weight:bold;" if state == "none" else ""))
        label.setToolTip(self._preview_text(unit))

    def _preview_text(self, unit):
        ref = unit.get("ref_layer")
        if ref is None:
            return tr("未匹配")
        path = ref_display_path(ref.get("path"), ref.get("name") or "")
        fields = ref.get("fields") or []
        names = [f.get("display") or f.get("name") or "" for f in fields[:6]]
        text = path + "\n" + ", ".join([n for n in names if n])
        if len(fields) > 6:
            text += " …"
        return text

    def _refresh_all(self):
        for unit in self._units.values():
            self._refresh_unit(unit)
        self._reload_all_combos()
        self._sync_style_enabled()
        self._refresh_status()
        self._refresh_fields_panel()

    def _refresh_status(self):
        if self._batch:
            self._status_stale = True
            return
        if self._status_busy:
            return
        self._status_busy = True
        try:
            self._refresh_status_body()
        finally:
            self._status_busy = False

    def _refresh_status_body(self):
        bad = sum(1 for unit in self._units.values() if self._unit_state(unit) != "ok")
        total = len(self._units)
        unmatched = self._unmatched_count()
        features = 0
        seen = set()
        for unit in self._units.values():
            if unit.get("bucket") or unit.get("layer_id") in seen:
                continue
            if self._row_exported(unit):
                seen.add(unit.get("layer_id"))
                features += int(unit.get("count") or 0)
        self._refresh_unmatched()
        self.status.setText(tr("已匹配 {0}/{1} 个图层；未匹配 KMZ {2} 个；勾选要素 {3}。红色表示未匹配或字段不完整。").format(
            total - bad, total, unmatched, features
        ))

    def _unmatched_count(self):
        used = set()
        for unit in self._units.values():
            ref = unit.get("ref_layer")
            if ref is not None:
                used.add(id(ref))
        return sum(1 for ref in self.ref_layers if id(ref) not in used)

    def _refresh_unmatched(self):
        was = self._block
        self._block = True
        try:
            self._fill_unmatched()
        finally:
            self._block = was

    def _fill_unmatched(self):
        root = self.tree.invisibleRootItem()
        if self._unmatched_item is not None:
            index = root.indexOfChild(self._unmatched_item)
            if index >= 0:
                root.takeChild(index)
            self._unmatched_item = None
        if not self.ref_layers:
            return
        used = set()
        for unit in self._units.values():
            ref = unit.get("ref_layer")
            if ref is not None:
                used.add(id(ref))
        left = [ref for ref in self.ref_layers if id(ref) not in used]
        header = QTreeWidgetItem(root)
        header.setText(0, tr("未匹配的 KMZ 图层 ({0})").format(len(left)))
        header.setData(0, Qt.ItemDataRole.UserRole, ("unmatched", ""))
        header.setFlags((header.flags() | Qt.ItemFlag.ItemIsEnabled) & ~Qt.ItemFlag.ItemIsUserCheckable & ~Qt.ItemFlag.ItemIsSelectable)
        font = header.font(0)
        font.setBold(True)
        header.setFont(0, font)
        for ref in left:
            row = QTreeWidgetItem(header)
            full = ref_display_path(ref.get("path"), ref.get("name") or "")
            title = ref.get("name") or ""
            if not title:
                path = tuple(ref.get("path") or ())
                title = path[-1] if path else full
            kind = ref.get("geom") or ""
            row.setText(0, "{0}  {1}  {2}".format(int(ref.get("count") or 0), kind, title))
            row.setToolTip(0, full)
            row.setFlags((row.flags() | Qt.ItemFlag.ItemIsEnabled) & ~Qt.ItemFlag.ItemIsUserCheckable)
            row.setData(0, Qt.ItemDataRole.UserRole, ("unmatched", title))
        header.setExpanded(True)
        self._unmatched_item = header

    def _on_item_changed(self, item, _column):
        if self._block:
            return
        data = item.data(0, Qt.ItemDataRole.UserRole)
        if isinstance(data, tuple) and data[0] == "group":
            state = item.checkState(0)
            if state in (Qt.CheckState.Checked, Qt.CheckState.Unchecked):
                self._block = True
                try:
                    self._set_children(item, state)
                finally:
                    self._block = False
                self._update_group_states(item)
        # Layer rows have no check state of their own: their box is the widget on the row.
        self._refresh_status()

    def _set_children(self, item, state):
        for i in range(item.childCount()):
            child = item.child(i)
            data = child.data(0, Qt.ItemDataRole.UserRole)
            if child.flags() & Qt.ItemFlag.ItemIsUserCheckable:
                child.setCheckState(0, state)
            if isinstance(data, tuple) and data[0] == "layer":
                self._sync_check_box(data[1], state)
                # Ticking a folder ticks or unticks the category rows of each layer in it as well.
                unit = self._units.get(self._unit_key(data[1]))
                checked = state == Qt.CheckState.Checked
                for bucket in (self._bucket_units(unit) if unit is not None else ()):
                    self._set_bucket_checked(bucket, checked)
            if child.childCount():
                self._set_children(child, state)

    def _begin_batch(self):
        self._batch += 1

    def _end_batch(self):
        self._batch -= 1
        if self._batch:
            return
        if self._fields_stale:
            self._fields_stale = False
            self._refresh_fields_panel()
        if self._status_stale:
            self._status_stale = False
            self._refresh_status()

    # ---------- right field panel ----------

    def _on_selection_changed(self):
        self._refresh_status()
        items = self.tree.selectedItems()
        unit = None
        if items:
            item = items[0]
            data = item.data(0, Qt.ItemDataRole.UserRole)
            if isinstance(data, tuple):
                if data[0] == "layer":
                    unit = self._units.get(self._unit_key(data[1]))
                elif data[0] == "unit":
                    unit = self._units.get(data[1])
        self._current_unit = unit
        self._refresh_fields_panel()

    def _refresh_fields_panel(self):
        if self._batch:
            self._fields_stale = True
            return
        unit = self._current_unit
        self.field_table.blockSignals(True)
        self.field_table.setRowCount(0)
        if unit is None:
            self.right_hint.setVisible(True)
            self.field_table.setVisible(False)
            self.field_table.blockSignals(False)
            return
        self.right_hint.setVisible(False)
        self.field_table.setVisible(True)
        ref = unit.get("ref_layer")
        self.field_table.setColumnCount(3)
        if ref is None:
            self._field_mode = "plain"
            specs = unit.get("plain_specs")
            if specs is None:
                specs = unit["plain_specs"] = self._panel_fields(unit["fields"])
            self.field_table.setHorizontalHeaderLabels([tr("导出"), tr("原字段"), tr("导出字段名")])
            self.field_table.setRowCount(len(specs))
            for row, spec in enumerate(specs):
                on_box = _TreeCheck()
                on_box.setChecked(bool(spec.get("on", True)))
                on_box.stateChanged.connect(lambda _s, u=unit, r=row: self._field_on_changed(u, r))
                self.field_table.setCellWidget(row, 0, on_box)

                source_name = spec.get("source") or ""
                item1 = QTableWidgetItem(source_name)
                item1.setFlags(item1.flags() & ~Qt.ItemFlag.ItemIsEditable)
                item1.setForeground(_GOOD)
                self.field_table.setItem(row, 1, item1)

                export_edit = QLineEdit(spec.get("export") or source_name)
                export_edit.textChanged.connect(lambda text, u=unit, r=row: self._field_export_changed(u, r, text))
                self.field_table.setCellWidget(row, 2, export_edit)
        else:
            self._field_mode = "match"
            specs = unit.get("specs")
            if not specs:
                specs = unit["specs"] = auto_match_fields(unit["fields"], ref.get("fields") or [])
            self.field_table.setHorizontalHeaderLabels([tr("KMZ字段"), tr("QGIS字段"), tr("导出字段名")])
            self.field_table.setRowCount(len(specs))
            for row, spec in enumerate(specs):
                kmz_label = spec.get("display") or spec.get("ref") or ""
                item0 = QTableWidgetItem(kmz_label)
                if spec.get("missing"):
                    item0.setForeground(_BAD)
                item0.setFlags(item0.flags() & ~Qt.ItemFlag.ItemIsEditable)
                self.field_table.setItem(row, 0, item0)

                source_combo = NoWheelComboBox()
                source_combo.addItem("")
                for name in unit["fields"]:
                    source_combo.addItem(name)
                cur = spec.get("source") or ""
                idx = source_combo.findText(cur)
                if idx >= 0:
                    source_combo.setCurrentIndex(idx)
                self.field_table.setCellWidget(row, 1, source_combo)
                source_combo.currentIndexChanged.connect(
                    lambda _idx, u=unit, r=row, c=source_combo: self._field_source_changed(u, r, c.currentText())
                )

                cell = QWidget()
                lay = QHBoxLayout(cell)
                lay.setContentsMargins(2, 1, 2, 1)
                lay.setSpacing(4)
                on_box = _TreeCheck()
                on_box.setChecked(bool(spec.get("on", True)))
                on_box.stateChanged.connect(lambda _s, u=unit, r=row: self._field_on_changed(u, r))
                export_edit = QLineEdit(spec.get("export") or spec.get("source") or kmz_label)
                export_edit.textChanged.connect(
                    lambda text, u=unit, r=row: self._field_export_changed(u, r, text)
                )
                lay.addWidget(on_box, 0)
                lay.addWidget(export_edit, 1)
                cell._spec_widgets = (on_box, export_edit)
                self.field_table.setCellWidget(row, 2, cell)
        self.field_table.blockSignals(False)

    def _current_specs(self, unit):
        if unit.get("ref_layer") is None:
            return unit.get("plain_specs") or unit.get("panel_fields") or []
        return unit.get("specs") or []

    def _field_source_changed(self, unit, row, text):
        specs = self._current_specs(unit)
        if row >= len(specs):
            return
        specs[row]["source"] = (text or "").strip()
        self._sync_spec_row(unit, row)

    def _field_export_changed(self, unit, row, text):
        specs = self._current_specs(unit)
        if row >= len(specs):
            return
        specs[row]["export"] = (text or "").strip()
        self._sync_spec_row(unit, row)

    def _field_on_changed(self, unit, row):
        specs = self._current_specs(unit)
        if row >= len(specs):
            return
        if self._field_mode == "plain":
            box = self.field_table.cellWidget(row, 0)
            if box is not None:
                specs[row]["on"] = bool(box.isChecked())
        else:
            cell = self.field_table.cellWidget(row, 2)
            widgets = getattr(cell, "_spec_widgets", None) if cell is not None else None
            if widgets:
                specs[row]["on"] = bool(widgets[0].isChecked())
        self._sync_spec_row(unit, row)

    def _sync_spec_row(self, unit, row):
        self._dirty.add(unit["key"])
        self._refresh_unit(unit)
        self._push_mother(unit)
        self._refresh_status()

    def _add_current_field(self):
        unit = self._current_unit
        if unit is None:
            return
        ref = unit.get("ref_layer")
        if ref is None:
            QMessageBox.information(self, tr("提示"), tr("未匹配 KMZ 图层时，已显示所有 QGIS 字段。"))
            return
        specs = unit.setdefault("specs", [])
        used = {s.get("source") for s in specs}
        for name in unit["fields"]:
            if name not in used:
                specs.append({
                    "ref": "", "display": "", "source": name, "export": name,
                    "on": False, "missing": False,
                })
                self._dirty.add(unit["key"])
                self._push_mother(unit)
                self._refresh_fields_panel()
                self._refresh_status()
                return
        QMessageBox.information(self, tr("提示"), tr("没有可加入的 QGIS 字段。"))

    # ---------- selection / export ----------

    def selection(self):
        layers = {}
        groups = {}
        checked_groups = []

        def walk(item):
            for i in range(item.childCount()):
                child = item.child(i)
                data = child.data(0, Qt.ItemDataRole.UserRole)
                if isinstance(data, tuple) and data[0] == "group":
                    path_key = data[1]
                    groups[path_key] = child.data(0, Qt.ItemDataRole.UserRole + 7) or ""
                    if child.checkState(0) != Qt.CheckState.Unchecked:
                        checked_groups.append(path_key)
                    walk(child)
                    continue
                if isinstance(data, tuple) and data[0] == "layer":
                    layer_id = data[1]
                    unit = self._units.get(self._unit_key(layer_id))
                    if unit is None or not self._row_exported(unit):
                        continue
                    fields = child.data(0, Qt.ItemDataRole.UserRole + 3) or []
                    legend = child.data(0, Qt.ItemDataRole.UserRole + 7) or ""
                    layers[layer_id] = {
                        "export_name": legend,
                        "name_field": "Name",
                        "split": self._export_split(unit),
                        "buckets": [bucket["bucket"] for bucket in self._bucket_units(unit) if bucket.get("checked", True)] if self._export_split(unit) else None,
                        "bucket_names": {
                            bucket["bucket"]: bucket["bucket"]
                            for bucket in self._bucket_units(unit) if bucket.get("checked", True)
                        },
                        # Every field is written first. The second pass then keeps, for each
                        # row, the fields that row ticks, under the names typed for it.
                        "fields": [{"source": name, "export": name, "on": True} for name in fields],
                    }
        walk(self.tree.invisibleRootItem())
        return {
            "layers": layers,
            "groups": groups,
            "checked_groups": checked_groups,
            "other_bucket": bool(pref("refmap.other_bucket", True)),
            "fid_layers": sorted(self.fid.exported_ids()),
            "fid_mode": "field",
        }

    def _export_split(self, unit):
        """How a layer is written: split when a category row is exported, otherwise as one layer."""
        combo = unit.get("split_combo")
        split = _split_export_value((combo.currentData() or "") if combo is not None else "")
        if split and not any(b.get("checked") for b in self._bucket_units(unit)):
            return ""
        return split

    def mapping(self):
        units = {}
        index = []
        for unit in self._units.values():
            layer_id = unit["layer_id"]
            fields = self._current_specs(unit)
            units[unit["key"]] = {
                "ref_path": list(unit.get("ref_path") or ()),
                "ref_layer": unit.get("ref_layer"),
                "fields": [dict(spec) for spec in fields],
                "use_ref_style": bool(self.chk_style.isChecked()) and unit.get("ref_layer") is not None,
                "panel_fields": unit.get("panel_fields") or [],
                "name_field": "Name",
                "checked": bool(unit.get("checked", True)),
            }
        seen = set()
        for unit in self._units.values():
            if unit.get("bucket"):
                continue
            layer_id = unit["layer_id"]
            if layer_id in seen or not self._row_exported(unit):
                continue
            seen.add(layer_id)
            index.append({
                "layer_id": layer_id,
                "base_path": list(unit.get("base_path") or ()),
                "split": bool(self._export_split(unit)),
                "layer_checked": bool(unit.get("checked", True)),
                "buckets": [bucket["bucket"] for bucket in self._bucket_units(unit) if bucket.get("checked", True)],
            })
        return {"units": units, "index": index}

    def qgis_jobs(self):
        """One job per exported row, in the folder tree of the page.

        A ticked layer row is the whole layer. A ticked category row is one
        layer of its own below the layer row's folder. Fields come from the
        settings of that row, exactly as for the KMZ export.
        """
        jobs = []

        def walk(item, path):
            for i in range(item.childCount()):
                child = item.child(i)
                data = child.data(0, Qt.ItemDataRole.UserRole)
                if not isinstance(data, tuple):
                    continue
                if data[0] == "group":
                    walk(child, path + [child.data(0, Qt.ItemDataRole.UserRole + 7) or ""])
                    continue
                if data[0] != "layer":
                    continue
                unit = self._units.get(self._unit_key(data[1]))
                if unit is None or not self._row_exported(unit):
                    continue
                legend = child.data(0, Qt.ItemDataRole.UserRole + 7) or ""
                split = self._export_split(unit)
                if unit.get("checked", True):
                    jobs.append({"name": legend, "folder": list(path), "bucket": None, "mother": legend,
                                 "fields": list(self._current_specs(unit)), "source": unit["layer"], "split": split,
                                 "write_fid": self.fid.exports(unit["layer_id"]),
                                 "hide_pk": bool(pref("refmap.hide_pk", True)),
                                 "write_project": bool(pref("refmap.gpkg_qgz", True))})
                for bucket in self._bucket_units(unit):
                    if bucket.get("checked", True):
                        jobs.append({"name": bucket["bucket"], "folder": list(path) + [legend], "bucket": bucket["bucket"],
                                     "mother": legend, "fields": list(self._current_specs(bucket)),
                                     "source": unit["layer"], "split": split,
                                     "write_fid": self.fid.exports(unit["layer_id"]),
                                     "hide_pk": bool(pref("refmap.hide_pk", True)),
                                     "write_project": bool(pref("refmap.gpkg_qgz", True))})
        walk(self.tree.invisibleRootItem(), [])
        return jobs

    def _on_export_qgis(self):
        """导出QGIS: shapefiles in a folder with a .qgz project, or one GeoPackage."""
        if not self._confirm_unmatched():
            return
        jobs = self.qgis_jobs()
        if not jobs:
            QMessageBox.information(self, tr("导出QGIS"), tr("没有勾选要导出的图层。"))
            return
        menu = QMenu(self)
        menu.addAction(tr("SHP：每个图层一个文件，并生成 .qgz 工程"),
                      lambda: self._export_qgis("shp", jobs))
        menu.addAction(tr("GPKG：所有图层存进一个文件"),
                      lambda: self._export_qgis("gpkg", jobs))
        menu.exec(self.btn_qgis.mapToGlobal(self.btn_qgis.rect().bottomLeft()))

    def _export_qgis(self, kind, jobs):
        start = getattr(self.host, "_refmap_out_dir", "") or ""
        if kind == "shp":
            target = QFileDialog.getExistingDirectory(self, tr("选择导出 SHP 的文件夹"), start)
            if not target:
                return
            if os.listdir(target):
                answer = QMessageBox.question(
                    self, tr("导出QGIS"), tr("文件夹不是空的，同名文件会被覆盖。是否继续？"),
                    QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No, QMessageBox.StandardButton.No,
                )
                if answer != QMessageBox.StandardButton.Yes:
                    return
        else:
            target, _selected = QFileDialog.getSaveFileName(self, tr("导出 GPKG"), start, tr("GeoPackage (*.gpkg)"))
            if not target:
                return
            if not target.lower().endswith(".gpkg"):
                target += ".gpkg"
        self.host._refmap_out_dir = os.path.dirname(target)
        progress, callback, canceled = self._progress_callback()
        try:
            written, notes, project_path, stopped = export_rows(
                jobs, target, kind, bool(self.chk_empty.isChecked()), callback,
            )
        finally:
            progress.close()
        if stopped:
            QMessageBox.warning(self, tr("导出QGIS"), tr("已取消导出。文件可能不完整。"))
            return
        text = tr("已导出 {0} 个图层到 {1}。").format(written, target)
        if project_path:
            text += "\n" + tr("工程文件：{0}").format(project_path)
        if notes:
            text += "\n" + "\n".join(dict.fromkeys(notes))
        self._finish_export(tr("导出QGIS"), text, True)

    def _start_export(self):
        self._save_options()
        if not self._confirm_unmatched():
            return
        selection = self.selection()
        if not selection.get("layers") and not selection.get("checked_groups"):
            QMessageBox.warning(self, tr("导出KMZ"), tr("请至少勾选一个图层或文件夹。"))
            return
        start = getattr(self.host, "_refmap_out_dir", "") or ""
        output, selected = QFileDialog.getSaveFileName(
            self, tr("导出KMZ/KML"), start, tr("KMZ (*.kmz);;KML (*.kml);;所有文件 (*.*)")
        )
        if not output:
            return
        low = output.lower()
        if not low.endswith(".kmz") and not low.endswith(".kml"):
            output += ".kmz" if selected and "kmz" in selected.lower() else ".kml"
        self.host._refmap_out_dir = os.path.dirname(output)
        progress, callback, canceled = self._progress_callback()
        ok, message = export_page_match(
            output, self,
            bool(getattr(self, "_summary_wanted", True)),
            bool(self.chk_empty.isChecked()),
            (progress, callback, canceled),
        )
        if ok:
            self._finish_export(tr("导出KMZ"), message, True)
        else:
            QMessageBox.warning(self, tr("导出KMZ"), message)

    def _confirm_unmatched(self):
        if not pref("refmap.warn_unmatched", True):
            return True
        missing = [
            unit for unit in self._units.values()
            if not unit.get("bucket") and self._row_exported(unit) and unit.get("ref_layer") is None
        ]
        if not missing:
            return True
        answer = QMessageBox.question(
            self, tr("导出"),
            tr("有 {0} 个 QGIS 图层未匹配 KMZ，是否继续？").format(len(missing)),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        return answer == QMessageBox.StandardButton.Yes

    def _finish_export(self, title, message, ok):
        mismatch = "数量不一致" in (message or "")
        if ok and mismatch and pref("refmap.count_popup", True):
            QMessageBox.warning(self, title, message)
        elif ok:
            QMessageBox.information(self, title, message)
        else:
            QMessageBox.warning(self, title, message)

    def _progress_callback(self):
        selection = self.selection()
        total = max(len(selection.get("layers") or {}), 1)
        progress = QProgressDialog(tr("正在导出 KMZ..."), tr("取消"), 0, total, self)
        progress.setWindowTitle(tr("导出 KMZ"))
        progress.setWindowModality(Qt.WindowModality.WindowModal)
        progress.setMinimumDuration(0)
        progress.setValue(0)
        canceled = {"stop": False}

        def on_progress(index, count, name):
            if progress.wasCanceled():
                canceled["stop"] = True
                return False
            progress.setMaximum(max(count, 1))
            progress.setValue(min(index, count))
            progress.setLabelText(tr("正在导出：{0}").format(name or ""))
            QApplication.processEvents()
            return True

        return progress, on_progress, canceled

    # ---------- options / scheme / bundle ----------

    def _load_options(self):
        settings = self._settings()
        self._style_wanted = True
        self._summary_wanted = True
        if settings is not None:
            self._summary_wanted = bool(settings.value("refmapShowSummary", True))
            self._style_wanted = bool(settings.value("refmapUseRefStyle", True))
            self.chk_empty.setChecked(bool(settings.value("refmapIncludeEmpty", True)))
            self.chk_fuzzy.setChecked(bool(settings.value("refmapFuzzy", True)))
            settings.endGroup()
        self.chk_summary.setChecked(self._summary_wanted)
        self._sync_style_enabled()

    def _save_options(self):
        settings = self._settings()
        if settings is not None:
            settings.setValue("refmapShowSummary", bool(getattr(self, "_summary_wanted", True)))
            settings.setValue("refmapUseRefStyle", bool(getattr(self, "_style_wanted", True)))
            settings.setValue("refmapIncludeEmpty", bool(self.chk_empty.isChecked()))
            settings.setValue("refmapFuzzy", bool(self.chk_fuzzy.isChecked()))
            settings.endGroup()

    def _settings(self):
        from qgis.PyQt.QtCore import QSettings
        store = QSettings()
        store.beginGroup("KMZRefMatch")
        return store

    def _scheme_data(self):
        units = []
        for unit in self._units.values():
            ref = unit.get("ref_layer")
            units.append({
                "key": unit["key"],
                "ref": " / ".join(ref.get("path") or ()) if ref else "",
                "specs": unit.get("specs") or [],
                "plain": unit.get("plain_specs") or [],
                "style": False,
                "split": unit.get("split") or "",
                "bucket": unit.get("bucket") or "",
                "checked": bool(unit.get("checked", True)),
            })
        checked = {}
        for layer_id, item in self._layer_items.items():
            unit = self._units.get(self._unit_key(layer_id))
            checked[layer_id] = bool(unit.get("checked", True)) if unit else item.checkState(0) == Qt.CheckState.Checked
        splits = {}
        for layer_id, unit in self._units.items():
            if unit.get("bucket"):
                continue
            combo = unit.get("split_combo")
            if combo is not None:
                splits[layer_id] = combo.currentData() or ""
        return {
            "ref": self.ref_path,
            "units": units,
            "checked": checked,
            "splits": splits,
            "fuzzy": bool(self.chk_fuzzy.isChecked()),
            "summary": bool(getattr(self, "_summary_wanted", True)),
            "style": bool(getattr(self, "_style_wanted", True)),
            "empty": bool(self.chk_empty.isChecked()),
        }

    def _load_scheme(self, data):
        if not isinstance(data, dict):
            return
        self._summary_wanted = bool(data.get("summary", getattr(self, "_summary_wanted", True)))
        self._style_wanted = bool(data.get("style", getattr(self, "_style_wanted", True)))
        was = self._block
        self._block = True
        try:
            if "fuzzy" in data:
                self.chk_fuzzy.setChecked(bool(data.get("fuzzy")))
            if "empty" in data:
                self.chk_empty.setChecked(bool(data.get("empty")))
        finally:
            self._block = was
        saved_ref = data.get("ref") or ""
        missing_ref = bool(saved_ref) and not os.path.isfile(saved_ref)
        if saved_ref and not missing_ref and os.path.abspath(saved_ref) != os.path.abspath(self.ref_path or ""):
            self._set_reference(saved_ref)
        by_path = {" / ".join(ref.get("path") or ()): ref for ref in self.ref_layers}
        # Splits go first: turning one on ticks its category rows and unticks the layer row.
        for layer_id, split_data in (data.get("splits") or {}).items():
            unit = self._units.get(self._unit_key(layer_id))
            combo = unit.get("split_combo") if unit else None
            if combo is not None and combo.currentData() != split_data:
                idx = combo.findData(split_data)
                combo.setCurrentIndex(max(idx, 0))
        for layer_id, checked in (data.get("checked") or {}).items():
            if layer_id in self._layer_items:
                self._sync_check_box(layer_id, Qt.CheckState.Checked if checked else Qt.CheckState.Unchecked)
                self._update_group_states(self._layer_items[layer_id])
        by_key = {}
        for saved in data.get("units") or []:
            by_key[saved.get("key")] = saved
        for key, unit in self._units.items():
            saved = by_key.get(key)
            if saved is None:
                continue
            if "checked" in saved:
                checked = bool(saved.get("checked"))
                if unit.get("bucket"):
                    self._set_bucket_checked(unit, checked)
                else:
                    self._sync_check_box(unit["layer_id"], Qt.CheckState.Checked if checked else Qt.CheckState.Unchecked)
            self._set_unit_ref(unit, by_path.get(saved.get("ref") or ""), manual=bool(saved.get("ref")))
            unit["specs"] = [dict(spec) for spec in (saved.get("specs") or [])]
            if saved.get("plain") is not None:
                unit["plain_specs"] = [dict(spec) for spec in (saved.get("plain") or [])]
        self._dirty.update(key for key, unit in self._units.items() if unit.get("specs"))
        for layer_id, item in self._layer_items.items():
            self._update_group_states(item)
        self._refresh_all()
        if missing_ref:
            QMessageBox.warning(
                self, tr("加载方案"),
                tr("方案里的参考 KMZ/KML 找不到：{0}。图层匹配没有恢复，请重新选择参考文件。").format(saved_ref),
            )

    def load_scheme_data(self, data):
        self.scheme.reload("")
        self._load_scheme(data)

    def bundle_data(self):
        self._save_options()
        return self._scheme_data()

    def load_bundle(self, data):
        if not isinstance(data, dict):
            return False
        self._load_scheme(data)
        return True


def export_page_match(output_path, page, default_summary, include_empty, progress_pack, on_progress=None):
    """Export twice: first with the normal KMZ writer, then field by field from the page.

    default_summary is the user's 显示摘要 choice. Layers matched to a reference
    layer with a readable balloon follow that reference instead.
    """
    selection = page.selection()
    mapping = page.mapping()
    progress, callback, canceled = progress_pack if progress_pack else (None, on_progress, {"stop": False})
    try:
        ok, message = export_project_kmz(
            output_path,
            default_summary,
            include_empty=include_empty,
            on_progress=callback,
            selection=selection,
            empty_name="",
            scope_mode="all",
            scope_polygon=None,
            scope_crs=None,
            legend_only=False,
        )
    except Exception as exc:
        ok, message = False, tr("导出失败：{0}").format(exc)
    finally:
        if progress is not None:
            progress.setValue(progress.maximum())
            progress.close()
    if not ok:
        return False, message
    if canceled.get("stop"):
        return False, tr("已取消导出。文件可能不完整。")
    try:
        report = _process_output(output_path, mapping, default_summary, callback)
    except Exception as exc:
        return False, tr("字段匹配写入失败：{0}").format(exc)
    extra = tr("字段匹配：重写 {0} 个要素，匹配单元 {1}，未匹配 {2}。").format(
        report.get("rewritten", 0), report.get("matched", 0), report.get("unmatched", 0)
    )
    return True, message + "\n" + extra


def build_refmap_page(host):
    page = KmzRefMatchPage(host)
    host._refmap_panel = page
    return page
