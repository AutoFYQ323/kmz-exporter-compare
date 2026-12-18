# -*- coding: utf-8 -*-
"""Edit folder names, order, summary and the display field of a KMZ or KML.

Geometry, feature counts, icons and balloons stay as they are.
"""

import os
import zipfile

from qgis.PyQt.QtCore import QSize, Qt
from qgis.PyQt.QtGui import QBrush, QColor
from qgis.PyQt.QtWidgets import (
    QCheckBox,
    QFileDialog,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QSizePolicy,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from .button_marks import styled_button
from .engine import (
    _kml_find_document,
    _kml_find_folders,
    _kml_find_placemarks,
    _kml_folder_name,
    _kml_has_geometry,
    _kml_local_tag,
    _kml_placemark_name,
    _kmz_get_kml_root,
    _placemark_simple_pairs,
    _serialize_kml,
)
from .fid_choice import ref_display_path
from .i18n import tr
from .prefs import pref
from .qtutil import run_dialog
from .ref_profile import _ref_geom_kind
from .wheelbox import NoWheelComboBox

_VALUE_CAP = 3000


def _set_text(element, local, text):
    for child in list(element):
        if _kml_local_tag(child) == local:
            child.text = text
            return
    from xml.etree.ElementTree import Element  # nosec B405

    from .engine import KML_NS

    node = Element(KML_NS + local)
    node.text = text
    element.insert(0, node)


def _field_map(placemark):
    found = {}
    for name, value in _placemark_simple_pairs(placemark):
        if name and name not in found:
            found[name] = value
    return found


def _has_summary(placemark):
    """The list summary is Snippet. description is the balloon and stays untouched."""
    for child in list(placemark):
        if _kml_local_tag(child) == "Snippet":
            return True
    return False


def _summary_state(placemarks):
    """(readable, on). Mixed snippets in one layer count as unreadable."""
    if not placemarks:
        return False, False
    flags = []
    for pm in placemarks:
        try:
            flags.append(bool(_has_summary(pm)))
        except Exception:
            return False, False
    if any(flags) and not all(flags):
        return False, False
    return True, bool(flags and flags[0])


def _detect_field(placemarks):
    """A field only when every sampled name equals that field. Otherwise keep the current name."""
    sample = list(placemarks or [])[:30]
    if not sample:
        return None
    names = [_kml_placemark_name(pm) or "" for pm in sample]
    if all(not name for name in names):
        return ""
    first = _field_map(sample[0])
    current = names[0]
    for name, value in first.items():
        if (value or "") != current:
            continue
        if all((_field_map(pm).get(name, "") or "") == (_kml_placemark_name(pm) or "") for pm in sample):
            return name
    return None


class _EditTree(QTreeWidget):
    def __init__(self, page):
        super(_EditTree, self).__init__(page)
        self.page = page
        self._gap = None
        self._gap_at = None
        self.setDragDropMode(QTreeWidget.DragDropMode.InternalMove)
        self.setDefaultDropAction(Qt.DropAction.MoveAction)
        self.setSelectionMode(QTreeWidget.SelectionMode.SingleSelection)
        self.setDropIndicatorShown(False)

    def dragEnterEvent(self, event):
        if event.source() is self:
            event.acceptProposedAction()
        else:
            event.ignore()

    def dragMoveEvent(self, event):
        if event.source() is not self:
            event.ignore()
            return
        point = event.position().toPoint() if hasattr(event, "position") else event.pos()
        self._move_gap(point)
        event.acceptProposedAction()

    def dragLeaveEvent(self, event):
        self._clear_gap()
        super(_EditTree, self).dragLeaveEvent(event)

    def dropEvent(self, event):
        point = event.position().toPoint() if hasattr(event, "position") else event.pos()
        if self._gap_at is None:
            self._move_gap(point)
        parent, index = self._gap_at or (self.invisibleRootItem(), 0)
        dragged = self.currentItem()
        self._clear_gap()
        if dragged is None or self._contains(dragged, parent):
            event.ignore()
            return
        old_parent = dragged.parent() or self.invisibleRootItem()
        old_index = self._real_index(old_parent, dragged)
        taken = old_parent.takeChild(old_parent.indexOfChild(dragged))
        if old_parent is parent and old_index < index:
            index -= 1
        parent.insertChild(self._raw_index(parent, index), taken)
        self.setCurrentItem(taken)
        self.page.rebind()
        event.acceptProposedAction()

    def _contains(self, dragged, parent):
        node = parent
        while node is not None and node is not self.invisibleRootItem():
            if node is dragged:
                return True
            node = node.parent()
        return False

    def _real_index(self, parent, item):
        index = 0
        for row in range(parent.childCount()):
            child = parent.child(row)
            if child is item:
                return index
            if child.data(0, Qt.ItemDataRole.UserRole) != "__gap__":
                index += 1
        return index

    def _raw_index(self, parent, real_index):
        seen = 0
        for row in range(parent.childCount()):
            child = parent.child(row)
            if child.data(0, Qt.ItemDataRole.UserRole) == "__gap__":
                continue
            if seen == real_index:
                return row
            seen += 1
        return parent.childCount()

    def _move_gap(self, point):
        item = self.itemAt(point)
        if item is not None and item.data(0, Qt.ItemDataRole.UserRole) == "__gap__":
            return
        if item is None:
            parent = self.invisibleRootItem()
            real = self._real_index(parent, None)
            self._place_gap(parent, real)
            return
        parent = item.parent() or self.invisibleRootItem()
        rect = self.visualItemRect(item)
        token = item.data(0, Qt.ItemDataRole.UserRole)
        row = self.page.rows.get(token) if token else None
        if row and row.get("kind") == "folder" and rect.height() > 0:
            offset = point.y() - rect.top()
            if rect.height() * 0.3 < offset < rect.height() * 0.7:
                self._place_gap(item, self._real_index(item, None))
                return
        real = self._real_index(parent, item)
        if point.y() > rect.center().y():
            real += 1
        self._place_gap(parent, real)

    def _place_gap(self, parent, real_index):
        if self._gap_at == (parent, real_index):
            return
        self._clear_gap()
        gap = QTreeWidgetItem()
        gap.setData(0, Qt.ItemDataRole.UserRole, "__gap__")
        gap.setFlags(Qt.ItemFlag.NoItemFlags)
        gap.setSizeHint(0, QSize(0, 16))
        for column in range(self.columnCount()):
            gap.setBackground(column, QBrush(QColor("#b3e5fc")))
        parent.insertChild(self._raw_index(parent, real_index), gap)
        self._gap = gap
        self._gap_at = (parent, real_index)

    def _clear_gap(self):
        gap = self._gap
        self._gap = None
        self._gap_at = None
        if gap is None:
            return
        parent = gap.parent() or self.invisibleRootItem()
        index = parent.indexOfChild(gap)
        if index >= 0:
            parent.takeChild(index)


class KmzEditPage(QWidget):
    def __init__(self, host):
        super(KmzEditPage, self).__init__(host)
        self.host = host
        self.path = ""
        self.root = None
        self.doc = None
        self.rows = {}
        self._seq = 0
        self._build()

    def _build(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(8, 8, 8, 8)
        bar = QHBoxLayout()
        bar.setSpacing(8)
        self.btn_open = styled_button("选择 KMZ/KML")
        self.btn_up = styled_button("上移")
        self.btn_down = styled_button("下移")
        self.btn_save = styled_button("保存修改")
        self.btn_open.clicked.connect(self._pick)
        self.btn_up.clicked.connect(lambda: self._move(-1))
        self.btn_down.clicked.connect(lambda: self._move(1))
        self.btn_save.clicked.connect(self._save)
        self.chk_summary_all = QCheckBox("摘要")
        self.chk_summary_all.setTristate(True)
        self.chk_summary_all.setToolTip("一次打开或关闭所有已经读准摘要的图层。每个图层自己的开关还在。")
        self.chk_summary_all.setStyleSheet(
            "QCheckBox { color: #023e8a; font-weight: bold; }"
            "QCheckBox::indicator { width: 16px; height: 16px; border-radius: 8px;"
            " border: 2px solid #0277bd; background: #ffffff; }"
            "QCheckBox::indicator:checked { background: #0096c7; border-color: #01579b; }"
        )
        self.chk_summary_all.clicked.connect(self._on_master_summary)
        bar.setSpacing(12)
        for button in (self.btn_open, self.btn_up, self.btn_down, self.btn_save):
            full = button.property("fullText")
            if full:
                button.setText(full)
                button.setMinimumHeight(0)
            button.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
            button.setMaximumWidth(180)
            bar.addWidget(button, 1)
        bar.addStretch(1)
        bar.addWidget(self.chk_summary_all, 0)
        root.addLayout(bar)
        self.path_label = QLabel(tr("未选择 KMZ/KML"))
        self.path_label.setWordWrap(True)
        root.addWidget(self.path_label)
        box = QGroupBox(tr("KMZ 修改"))
        lay = QVBoxLayout(box)
        self.tree = _EditTree(self)
        self.tree.setColumnCount(5)
        self.tree.setHeaderLabels([tr("摘要"), tr("类型"), tr("图层"), tr("显示字段"), tr("字段值")])
        self.tree.setColumnWidth(0, 64)
        self.tree.setColumnWidth(1, 72)
        self.tree.setColumnWidth(2, 280)
        self.tree.setColumnWidth(3, 140)
        lay.addWidget(self.tree, 1)
        hint = QLabel(tr("每个图层只占一行。数量在名字左边。字段值在下拉里滚动查看，不列出每一条要素。图标、气球和要素条数不会改。"))
        hint.setWordWrap(True)
        lay.addWidget(hint)
        root.addWidget(box, 1)

    def _pick(self):
        start = os.path.dirname(self.path) if self.path else ""
        path, _selected = QFileDialog.getOpenFileName(
            self, tr("选择 KMZ/KML"), start, "KMZ/KML (*.kmz *.kml)"
        )
        if path:
            self.load(path)

    def load(self, path):
        root, _raw = _kmz_get_kml_root(path)
        if root is None:
            QMessageBox.warning(self, tr("KMZ 修改"), tr("无法读取这个 KMZ/KML。"))
            return
        doc = _kml_find_document(root) or root
        self.path = path
        self.root = root
        self.doc = doc
        self.rows = {}
        self._seq = 0
        self.path_label.setText(path)
        self.path_label.setToolTip(path)
        self.tree.clear()
        self._fill(doc, self.tree.invisibleRootItem())
        self.rebind()
        self.tree.expandAll()

    def _token(self):
        self._seq += 1
        return "n{0}".format(self._seq)

    def _fill(self, parent_el, parent_item):
        for folder in _kml_find_folders(parent_el):
            placemarks = [pm for pm in _kml_find_placemarks(folder) if _kml_has_geometry(pm)]
            nested = _kml_find_folders(folder)
            token = self._token()
            item = QTreeWidgetItem(parent_item)
            item.setData(0, Qt.ItemDataRole.UserRole, token)
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable | Qt.ItemFlag.ItemIsDragEnabled | Qt.ItemFlag.ItemIsDropEnabled)
            if placemarks and not nested:
                fields = []
                for pm in placemarks[:30]:
                    for name in _field_map(pm):
                        if name not in fields:
                            fields.append(name)
                detected = _detect_field(placemarks)
                readable, summary_on = _summary_state(placemarks)
                layer_name = _kml_folder_name(folder) or tr("（未命名）")
                self.rows[token] = {
                    "el": folder,
                    "kind": "layer",
                    "name": layer_name,
                    "initial_name": layer_name,
                    "count": len(placemarks),
                    "geom": _ref_geom_kind(placemarks),
                    "placemarks": placemarks,
                    "fields": fields,
                    "summary_ok": readable,
                    "summary": summary_on if readable else False,
                    "initial_summary": summary_on if readable else False,
                    "field": detected if isinstance(detected, str) else "__keep__",
                    "initial_field": detected if isinstance(detected, str) else "__keep__",
                }
            else:
                folder_name = _kml_folder_name(folder) or tr("（未命名）")
                self.rows[token] = {
                    "el": folder,
                    "kind": "folder",
                    "name": folder_name,
                    "initial_name": folder_name,
                    "count": 0,
                    "geom": "文件夹",
                }
                self._fill(folder, item)
                if placemarks:
                    child_token = self._token()
                    child = QTreeWidgetItem(item)
                    child.setData(0, Qt.ItemDataRole.UserRole, child_token)
                    fields = []
                    for pm in placemarks[:30]:
                        for name in _field_map(pm):
                            if name not in fields:
                                fields.append(name)
                    detected = _detect_field(placemarks)
                    readable, summary_on = _summary_state(placemarks)
                    local_name = tr("（本级要素）")
                    self.rows[child_token] = {
                        "el": folder,
                        "kind": "layer",
                        "name": local_name,
                        "initial_name": local_name,
                        "count": len(placemarks),
                        "geom": _ref_geom_kind(placemarks),
                        "placemarks": placemarks,
                        "fields": fields,
                        "summary_ok": readable,
                        "summary": summary_on if readable else False,
                        "initial_summary": summary_on if readable else False,
                        "field": detected if isinstance(detected, str) else "__keep__",
                        "initial_field": detected if isinstance(detected, str) else "__keep__",
                        "same_folder": True,
                    }
        self.tree.expandAll()

    def rebind(self):
        def walk(item):
            for index in range(item.childCount()):
                child = item.child(index)
                self._bind(child)
                walk(child)
        walk(self.tree.invisibleRootItem())
        self._sync_master()

    def _bind(self, item):
        mark = item.data(0, Qt.ItemDataRole.UserRole)
        if mark == "__gap__":
            return
        row = self.rows.get(mark)
        if not row:
            return
        item.setText(1, tr("文件夹") if row["kind"] == "folder" else (row.get("geom") or ""))
        host = QWidget()
        lay = QHBoxLayout(host)
        lay.setContentsMargins(2, 0, 2, 0)
        lay.setSpacing(6)
        if row["kind"] == "layer":
            count = QLabel(str(int(row.get("count") or 0)))
            count.setMinimumWidth(36)
            lay.addWidget(count)
        edit = QLineEdit(row.get("name") or "")
        edit.setToolTip(row.get("name") or "")
        if row.get("same_folder"):
            edit.setReadOnly(True)
        else:
            edit.textChanged.connect(lambda text, one=mark, box=edit: self._rename(one, text, box))
        lay.addWidget(edit, 1)
        self.tree.setItemWidget(item, 2, host)
        item.setText(2, "")
        item.setToolTip(2, ref_display_path((row.get("name") or "",)))
        if row["kind"] != "layer":
            return
        summary = QCheckBox()
        readable = bool(row.get("summary_ok"))
        summary.setChecked(bool(row.get("summary")) if readable else False)
        summary.setEnabled(readable)
        if readable:
            summary.setStyleSheet(
                "QCheckBox::indicator { width: 16px; height: 16px; border-radius: 8px;"
                " border: 2px solid #0277bd; background: #ffffff; }"
                "QCheckBox::indicator:checked { background: #0096c7; border-color: #01579b; }"
            )
            summary.toggled.connect(lambda checked, one=mark: self._set_summary(one, checked))
        else:
            summary.setStyleSheet(
                "QCheckBox::indicator { width: 16px; height: 16px; border-radius: 8px;"
                " border: 2px solid #c4a35a; background: #fff8e8; }"
            )
            summary.setToolTip(tr("这一层的摘要读不准，保存时不会改它。"))
        self.tree.setItemWidget(item, 0, summary)
        field = NoWheelComboBox()
        field.addItem(tr("（不显示）"), "")
        field.addItem(tr("（当前名称）"), "__keep__")
        for name in row.get("fields") or []:
            field.addItem(name, name)
        current = row.get("field")
        index = field.findData(current if current is not None else "__keep__")
        field.setCurrentIndex(index if index >= 0 else 1)
        field.currentIndexChanged.connect(lambda _i, one=mark, box=field: self._set_field(one, box))
        self.tree.setItemWidget(item, 3, field)
        values = NoWheelComboBox()
        values.setMaxVisibleItems(12)
        self._fill_values(values, row)
        self.tree.setItemWidget(item, 4, values)

    def _rename(self, token, text, box):
        row = self.rows.get(token)
        if row is None or row.get("same_folder"):
            return
        row["name"] = text
        box.setToolTip(text)

    def _set_summary(self, token, checked):
        row = self.rows.get(token)
        if row is None or not row.get("summary_ok"):
            return
        row["summary"] = bool(checked)
        self._sync_master()

    def _sync_master(self):
        rows = [row for row in self.rows.values() if row.get("kind") == "layer" and row.get("summary_ok")]
        box = getattr(self, "chk_summary_all", None)
        if box is None:
            return
        box.blockSignals(True)
        if not rows:
            box.setEnabled(False)
            box.setCheckState(Qt.CheckState.Unchecked)
        else:
            box.setEnabled(True)
            on = sum(1 for row in rows if row.get("summary"))
            if on == 0:
                box.setCheckState(Qt.CheckState.Unchecked)
            elif on == len(rows):
                box.setCheckState(Qt.CheckState.Checked)
            else:
                box.setCheckState(Qt.CheckState.PartiallyChecked)
        box.blockSignals(False)

    def _on_master_summary(self):
        rows = [row for row in self.rows.values() if row.get("kind") == "layer" and row.get("summary_ok")]
        if not rows:
            self._sync_master()
            return
        turn_on = any(not row.get("summary") for row in rows)
        for row in rows:
            row["summary"] = turn_on
        self.rebind()

    def _set_field(self, token, box):
        row = self.rows.get(token)
        if row is None:
            return
        row["field"] = box.currentData()
        item = self._item_for(token)
        if item is None:
            return
        values = self.tree.itemWidget(item, 4)
        if isinstance(values, NoWheelComboBox):
            self._fill_values(values, row)

    def _fill_values(self, box, row):
        box.blockSignals(True)
        box.clear()
        field = row.get("field")
        if field in ("", None):
            box.addItem(tr("（无）"))
            box.blockSignals(False)
            return
        seen = []
        for pm in row.get("placemarks") or []:
            if field == "__keep__":
                value = _kml_placemark_name(pm) or ""
            else:
                value = _field_map(pm).get(field, "")
            if value in seen:
                continue
            seen.append(value)
            if len(seen) >= _VALUE_CAP:
                break
        if not seen:
            box.addItem(tr("（无）"))
        for value in seen:
            box.addItem(value if value else tr("（空）"))
        if len(seen) >= _VALUE_CAP:
            box.addItem(tr("仅列出前 {0} 个不同值").format(_VALUE_CAP))
        box.setToolTip(tr("共 {0} 条要素，下拉可滚动。").format(len(row.get("placemarks") or [])))
        box.blockSignals(False)

    def _item_for(self, token):
        def walk(item):
            for index in range(item.childCount()):
                child = item.child(index)
                if child.data(0, Qt.ItemDataRole.UserRole) == token:
                    return child
                found = walk(child)
                if found is not None:
                    return found
            return None
        return walk(self.tree.invisibleRootItem())

    def _move(self, direction):
        item = self.tree.currentItem()
        if item is None:
            return
        parent = item.parent() or self.tree.invisibleRootItem()
        index = parent.indexOfChild(item)
        target = index + direction
        if target < 0 or target >= parent.childCount():
            return
        taken = parent.takeChild(index)
        parent.insertChild(target, taken)
        self.tree.setCurrentItem(taken)
        self.rebind()

    def _ordered_elements(self, item):
        elements = []
        for index in range(item.childCount()):
            child = item.child(index)
            token = child.data(0, Qt.ItemDataRole.UserRole)
            row = self.rows.get(token) or {}
            element = row.get("el")
            if element is not None and not row.get("same_folder") and element not in elements:
                elements.append(element)
            self._apply_row(row)
            self._ordered_elements(child)
        parent_el = self.doc if item is self.tree.invisibleRootItem() else self.rows.get(item.data(0, Qt.ItemDataRole.UserRole), {}).get("el")
        if parent_el is not None and elements:
            self._reorder(parent_el, elements)
        return elements

    def _apply_row(self, row):
        if not row:
            return
        element = row.get("el")
        changed_name = (row.get("name") or "") != (row.get("initial_name") or "")
        if row.get("kind") == "folder":
            if element is not None and changed_name:
                _set_text(element, "name", row.get("name") or "")
            return
        if element is not None and not row.get("same_folder") and changed_name:
            _set_text(element, "name", row.get("name") or "")
        self._apply_layer(row)

    def _apply_layer(self, row):
        placemarks = row.get("placemarks") or []
        if row.get("summary_ok") and bool(row.get("summary")) != bool(row.get("initial_summary")):
            if row.get("summary"):
                for pm in placemarks:
                    if not _has_summary(pm):
                        _set_text(pm, "Snippet", _kml_placemark_name(pm) or "")
            else:
                for pm in placemarks:
                    for child in list(pm):
                        if _kml_local_tag(child) == "Snippet":
                            pm.remove(child)
        field = row.get("field")
        if field == row.get("initial_field") or field == "__keep__":
            return
        for pm in placemarks:
            if not field:
                _set_text(pm, "name", "")
            else:
                _set_text(pm, "name", _field_map(pm).get(field, ""))

    def _reorder(self, parent, elements):
        current = [child for child in list(parent) if child in elements]
        if current == elements:
            return
        positions = [list(parent).index(child) for child in current]
        for child in current:
            parent.remove(child)
        for position, child in zip(positions, elements):
            parent.insert(min(position, len(list(parent))), child)

    def _changed_fields(self):
        changed = 0
        for row in self.rows.values():
            if row.get("kind") == "layer" and row.get("field") != row.get("initial_field"):
                changed += 1
        return changed

    def _save(self):
        if self.root is None or not self.path:
            QMessageBox.information(self, tr("KMZ 修改"), tr("请先选择 KMZ/KML。"))
            return
        if self._changed_fields() and pref("kedit.confirm_field", True):
            answer = QMessageBox.question(
                self, tr("KMZ 修改"),
                tr("有 {0} 个图层的显示字段要改，地标名称会重写。是否继续？").format(self._changed_fields()),
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if answer != QMessageBox.StandardButton.Yes:
                return
        start = os.path.dirname(self.path)
        output, selected = QFileDialog.getSaveFileName(
            self, tr("保存 KMZ/KML"), start, tr("KMZ (*.kmz);;KML (*.kml)")
        )
        if not output:
            return
        low = output.lower()
        if not low.endswith(".kmz") and not low.endswith(".kml"):
            output += ".kmz" if selected and "kmz" in selected.lower() else ".kml"
        if os.path.abspath(output) == os.path.abspath(self.path) and pref("kedit.confirm_overwrite", True):
            answer = QMessageBox.question(
                self, tr("KMZ 修改"),
                tr("这将覆盖原来的文件。是否继续？"),
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if answer != QMessageBox.StandardButton.Yes:
                return
        self._ordered_elements(self.tree.invisibleRootItem())
        try:
            _write_tree(self.path, output, self.root)
        except Exception as exc:
            QMessageBox.warning(self, tr("KMZ 修改"), str(exc))
            return
        QMessageBox.information(self, tr("KMZ 修改"), tr("已保存：{0}").format(output))
        self.load(output)


def _write_tree(source, output, root):
    data = _serialize_kml(root)
    if output.lower().endswith(".kml"):
        with open(output, "wb") as handle:
            handle.write(data)
        return
    temp = output + ".tmp"
    with zipfile.ZipFile(temp, "w", compression=zipfile.ZIP_DEFLATED) as dest:
        if source.lower().endswith(".kmz") and os.path.isfile(source):
            with zipfile.ZipFile(source, "r") as src:
                for info in src.infolist():
                    name = info.filename.replace("\\", "/")
                    base = name.rsplit("/", 1)[-1].lower()
                    if base in ("doc.kml", "document.kml") and name.count("/") == 0:
                        continue
                    if base.endswith(".kml") and name.count("/") == 0:
                        continue
                    dest.writestr(info, src.read(info.filename))
        dest.writestr("doc.kml", data)
    os.replace(temp, output)


def build_kedit_page(host):
    page = KmzEditPage(host)
    host._kedit_panel = page
    return page
