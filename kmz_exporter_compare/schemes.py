# -*- coding: utf-8 -*-
"""Named schemes for export, manual style, and coordinate compare.

Opening a page does not apply a scheme. Load runs only from the load button.
"""

import json

from qgis.PyQt.QtCore import QSettings, Qt, pyqtSignal
from qgis.PyQt.QtWidgets import (
    QComboBox,
    QHBoxLayout,
    QInputDialog,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QMessageBox,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from .button_marks import stacked_button, styled_button
from .i18n import language_changed, tr
from .qtutil import run_dialog, run_menu

_GROUP = "KMZExporterCompare"
LEGACY_NAME = "上次保存"


def _settings():
    store = QSettings()
    store.beginGroup(_GROUP)
    return store


def _loads(raw):
    if not raw:
        return []
    try:
        data = json.loads(str(raw))
    except (TypeError, ValueError):
        return []
    if not isinstance(data, list):
        return []
    out = []
    for item in data:
        if not isinstance(item, dict):
            continue
        name = str(item.get("name") or "").strip()
        if not name:
            continue
        payload = item.get("data")
        if not isinstance(payload, dict):
            payload = {}
        out.append({"name": name, "data": payload})
    return out


def read_schemes(library):
    store = _settings()
    raw = store.value("schemes/" + library, "")
    store.endGroup()
    return _loads(raw)


def _write_schemes(library, items):
    store = _settings()
    store.setValue("schemes/" + library, json.dumps(items, ensure_ascii=False))
    store.endGroup()


def shown_scheme_name(name):
    title = str(name or "").strip()
    if title == LEGACY_NAME:
        return tr("上次保存")
    return title


def import_schemes(grouped, overwrite):
    """Add scheme records. grouped is {library: [{name, data}, ...]}. Does not apply them."""
    added = 0
    for library, items in (grouped or {}).items():
        if library not in ("export", "manual", "coords", "refmap"):
            continue
        for item in items or []:
            if not isinstance(item, dict):
                continue
            name = str(item.get("name") or "").strip()
            payload = item.get("data") if isinstance(item.get("data"), dict) else {}
            if not name:
                continue
            exists = scheme_data(library, name) is not None
            if exists and not overwrite:
                continue
            save_scheme(library, name, payload, True)
            added += 1
    return added


def scheme_conflicts(grouped):
    titles = {"export": "导出 KMZ", "manual": "手动样式", "coords": "坐标对比", "refmap": "KMZ 字段匹配"}
    names = []
    for library, items in (grouped or {}).items():
        if library not in titles:
            continue
        have = {item["name"] for item in read_schemes(library)}
        for item in items or []:
            if not isinstance(item, dict):
                continue
            name = str(item.get("name") or "").strip()
            if not name or name not in have:
                continue
            label = tr(titles[library]) + " / " + shown_scheme_name(name)
            if label not in names:
                names.append(label)
    return names


def scheme_data(library, name):
    wanted = str(name or "").strip()
    for item in read_schemes(library):
        if item["name"] == wanted:
            return item["data"]
    return None


def save_scheme(library, name, data, overwrite):
    """Return 'ok', 'exists', or 'empty'."""
    title = str(name or "").strip()
    if not title:
        return "empty"
    payload = data if isinstance(data, dict) else {}
    items = read_schemes(library)
    for item in items:
        if item["name"] != title:
            continue
        if not overwrite:
            return "exists"
        item["data"] = payload
        _write_schemes(library, items)
        return "ok"
    items.append({"name": title, "data": payload})
    _write_schemes(library, items)
    return "ok"


def delete_scheme(library, name):
    title = str(name or "").strip()
    items = [item for item in read_schemes(library) if item["name"] != title]
    _write_schemes(library, items)


def rename_scheme(library, old, new):
    """Return 'ok', 'missing', 'exists', or 'empty'."""
    source = str(old or "").strip()
    title = str(new or "").strip()
    if not title:
        return "empty"
    items = read_schemes(library)
    if any(item["name"] == title and item["name"] != source for item in items):
        return "exists"
    found = False
    for item in items:
        if item["name"] == source:
            item["name"] = title
            found = True
            break
    if not found:
        return "missing"
    _write_schemes(library, items)
    return "ok"


def _mark_migrated(library):
    store = _settings()
    store.setValue("schemesMigrated/" + library, "1")
    store.endGroup()


def _already_migrated(library):
    store = _settings()
    done = str(store.value("schemesMigrated/" + library, "") or "")
    store.endGroup()
    return done == "1"


def _legacy_json(key):
    store = _settings()
    raw = store.value(key, "")
    store.endGroup()
    if not raw:
        return None
    try:
        data = json.loads(str(raw))
    except (TypeError, ValueError):
        return None
    if not isinstance(data, dict):
        return None
    return data


def _legacy_flag(key, default):
    store = _settings()
    raw = store.value(key, None)
    store.endGroup()
    if raw is None or raw == "":
        return None if default is None else default
    return str(raw).strip().lower() not in ("0", "false", "no")


def migrate_library(library):
    """Copy the old single saved config into one scheme, once, without applying it."""
    if _already_migrated(library):
        return
    _mark_migrated(library)
    if read_schemes(library):
        return
    data = _legacy_payload(library)
    if not data:
        return
    save_scheme(library, LEGACY_NAME, data, True)


def _legacy_payload(library):
    if library == "export":
        return _legacy_json("kmzExportLastConfig")
    if library == "coords":
        store = _settings()
        present = any(store.value(key, None) not in (None, "") for key in (
            "coordCompareType", "coordTolerance", "coordSaveEdit", "coordAddResult", "coordShowEmpty",
        ))
        store.endGroup()
        if not present:
            return None
        compare = _legacy_flag("coordCompareType", None)
        tolerance = None
        store = _settings()
        raw_tolerance = store.value("coordTolerance", "")
        raw_path = store.value("coordFile", "")
        store.endGroup()
        if raw_tolerance not in (None, ""):
            try:
                tolerance = float(raw_tolerance)
            except (TypeError, ValueError):
                tolerance = None
        data = {}
        if compare is not None:
            data["compare_type"] = 1 if compare else 0
        if tolerance is not None:
            data["tolerance"] = tolerance
        save_edit = _legacy_flag("coordSaveEdit", None)
        add_result = _legacy_flag("coordAddResult", None)
        show_empty = _legacy_flag("coordShowEmpty", None)
        if save_edit is not None:
            data["save_edit"] = save_edit
        if add_result is not None:
            data["add_result"] = add_result
        if show_empty is not None:
            data["show_empty"] = show_empty
        if raw_path:
            data["path"] = str(raw_path)
        return data or None
    if library == "manual":
        flags = {
            "use_ref": _legacy_flag("kmzManualUseRefStructure", None),
            "use_source_root": _legacy_flag("kmzManualUseSourceRoot", None),
            "fuzzy": _legacy_flag("kmzManualFuzzy", None),
            "geom_filter": _legacy_flag("kmzManualGeomFilter", None),
            "hide_matched": _legacy_flag("kmzManualHideMatched", None),
        }
        data = {key: value for key, value in flags.items() if value is not None}
        return data or None
    return None


class _NoWheelCombo(QComboBox):
    def wheelEvent(self, event):
        event.ignore()


def _ask_text(parent, title, label, text=""):
    value, ok = QInputDialog.getText(parent, tr(title), tr(label), text=text)
    if not ok:
        return ""
    return str(value or "").strip()


def _confirm(parent, title, text):
    box = QMessageBox(parent)
    box.setWindowTitle(tr(title))
    box.setText(text)
    box.setIcon(QMessageBox.Icon.Question)
    box.setStandardButtons(QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
    box.setDefaultButton(QMessageBox.StandardButton.No)
    yes = box.button(QMessageBox.StandardButton.Yes)
    no = box.button(QMessageBox.StandardButton.No)
    if yes is not None:
        yes.setText(tr("确定"))
    if no is not None:
        no.setText(tr("取消"))
    return run_dialog(box) == QMessageBox.StandardButton.Yes


class SchemeBar(QWidget):
    """Scheme list, manage, and an explicit load button. Changing the list does not load."""

    loadRequested = pyqtSignal(object)

    def __init__(self, library, capture, parent=None, stacked=False, split=False):
        super(SchemeBar, self).__init__(parent)
        self._library = library
        self._capture = capture
        self.list = None
        self.combo = None
        migrate_library(library)
        if stacked or split:
            self.list = QListWidget()
            self.list.setObjectName("schemeList")
            self.list.setSelectionMode(QListWidget.SelectionMode.SingleSelection)
            self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
            self.list.setTextElideMode(Qt.TextElideMode.ElideRight)
            self.list.setMinimumWidth(0)
            lay = QHBoxLayout(self)
            lay.setContentsMargins(0, 0, 0, 0)
            lay.setSpacing(6)
            if split:
                self.list.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
                self.btn_manage = styled_button("方案管理")
                self.btn_load = styled_button("加载方案")
                buttons = QWidget()
                stack = QVBoxLayout(buttons)
                stack.setContentsMargins(0, 0, 0, 0)
                stack.setSpacing(4)
                for button in (self.btn_manage, self.btn_load):
                    button.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
                    button.setMinimumHeight(0)
                    stack.addWidget(button, 1)
                lay.addWidget(self.list, 3)
                lay.addWidget(buttons, 2)
                self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
                self.setFixedHeight(64)
            else:
                self.list.setFixedHeight(78)
                self.list.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
                self.btn_manage = stacked_button("方案管理", "save", self)
                self.btn_load = stacked_button("加载方案", "import_mode", self)
                lay.addWidget(self.list, 3)
                lay.addWidget(self.btn_manage, 2)
                lay.addWidget(self.btn_load, 2)
                self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        else:
            self.combo = _NoWheelCombo()
            self.combo.setObjectName("schemeCombo")
            self.btn_manage = styled_button("方案管理")
            self.btn_load = styled_button("加载方案")
            lay = QVBoxLayout(self)
            lay.setContentsMargins(0, 0, 0, 0)
            lay.setSpacing(4)
            self.combo.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
            lay.addWidget(self.combo, 1)
            row = QHBoxLayout()
            row.setSpacing(4)
            for button in (self.btn_manage, self.btn_load):
                button.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
            row.addWidget(self.btn_manage, 1)
            row.addWidget(self.btn_load, 1)
            lay.addLayout(row)
        self.btn_manage.clicked.connect(self._manage)
        self.btn_load.clicked.connect(self._load)
        language_changed().connect(self._on_language)
        self.reload()

    def _on_language(self, *_args):
        self.reload()

    def reload(self, select=""):
        current = select or self.current_name()
        if self.list is not None:
            self.list.blockSignals(True)
            self.list.clear()
            chosen = -1
            for item in read_schemes(self._library):
                name = item["name"]
                row = QListWidgetItem(shown_scheme_name(name))
                row.setData(Qt.ItemDataRole.UserRole, name)
                row.setToolTip(shown_scheme_name(name))
                self.list.addItem(row)
                if current and name == current:
                    chosen = self.list.count() - 1
            self.list.setCurrentRow(chosen)
            self.list.blockSignals(False)
            return
        self.combo.blockSignals(True)
        self.combo.clear()
        for item in read_schemes(self._library):
            name = item["name"]
            self.combo.addItem(shown_scheme_name(name), name)
        index = self.combo.findData(current) if current else -1
        self.combo.setCurrentIndex(index)
        self.combo.blockSignals(False)

    def current_name(self):
        if self.list is not None:
            item = self.list.currentItem()
            if item is None:
                return ""
            return str(item.data(Qt.ItemDataRole.UserRole) or "").strip()
        data = self.combo.currentData()
        return str(data or "").strip()

    def _shown_name(self):
        if self.list is not None:
            item = self.list.currentItem()
            return item.text() if item is not None else ""
        return self.combo.currentText()

    def _capture_now(self):
        if self._capture is None:
            return {}
        data = self._capture()
        if isinstance(data, dict):
            return data
        return {}

    def _manage(self):
        menu = QMenu(self.btn_manage)
        current = self.current_name()
        if current:
            save_menu = QMenu(tr("保存方案"), menu)
            overwrite = save_menu.addAction(tr("覆盖当前方案"))
            overwrite.setData("overwrite")
            create = save_menu.addAction(tr("新建方案"))
            create.setData("new")
            menu.addMenu(save_menu)
        else:
            create = menu.addAction(tr("保存方案"))
            create.setData("new")
        delete = menu.addAction(tr("删除方案"))
        delete.setData("delete")
        rename = menu.addAction(tr("重命名方案"))
        rename.setData("rename")
        chosen = run_menu(menu, self.btn_manage.mapToGlobal(self.btn_manage.rect().bottomLeft()))
        if chosen is None:
            return
        key = str(chosen.data() or "")
        if key == "overwrite":
            self._overwrite_current()
        elif key == "new":
            self._save_new()
        elif key == "delete":
            self._delete()
        elif key == "rename":
            self._rename()

    def _overwrite_current(self):
        current = self.current_name()
        if not current:
            QMessageBox.information(self, tr("保存方案"), tr("请先选择一个方案。"))
            return
        shown = self._shown_name() or current
        if not _confirm(self, "覆盖当前方案", tr("确定覆盖方案「{0}」吗？").format(shown)):
            return
        save_scheme(self._library, current, self._capture_now(), True)
        self.reload(current)

    def _save_new(self):
        name = _ask_text(self, "新建方案", "请输入方案名称：")
        if not name:
            return
        result = save_scheme(self._library, name, self._capture_now(), False)
        if result == "exists":
            if not _confirm(self, "新建方案", tr("已有同名方案「{0}」，要覆盖吗？").format(name)):
                return
            save_scheme(self._library, name, self._capture_now(), True)
        self.reload(name)

    def _delete(self):
        name = self.current_name()
        if not name:
            QMessageBox.information(self, tr("删除方案"), tr("请先选择一个方案。"))
            return
        shown = self._shown_name() or name
        if not _confirm(self, "删除方案", tr("确定删除方案「{0}」吗？").format(shown)):
            return
        delete_scheme(self._library, name)
        self.reload()

    def _rename(self):
        name = self.current_name()
        if not name:
            QMessageBox.information(self, tr("重命名方案"), tr("请先选择一个方案。"))
            return
        title = _ask_text(self, "重命名方案", "请输入新的方案名称：", self._shown_name() or name)
        if not title or title == name:
            return
        result = rename_scheme(self._library, name, title)
        if result == "exists":
            QMessageBox.information(self, tr("重命名方案"), tr("已经有这个名称。"))
            return
        self.reload(title)

    def _load(self):
        name = self.current_name()
        data = scheme_data(self._library, name) if name else None
        if not isinstance(data, dict):
            QMessageBox.information(self, tr("加载方案"), tr("请先选择一个方案。"))
            return
        self.loadRequested.emit(data)
        QMessageBox.information(self, tr("加载方案"), tr("方案已加载。"))
