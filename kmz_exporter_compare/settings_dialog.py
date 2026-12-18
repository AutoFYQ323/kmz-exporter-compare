# -*- coding: utf-8 -*-
"""Home settings window. Eight pages in a left column, local preferences only."""

from qgis.PyQt.QtCore import QSize, Qt
from qgis.PyQt.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from .i18n import tr
from .prefs import DEFAULTS, pref, set_pref
from .qtutil import run_dialog

# page id, title, [(key, label, tip), ...]
TABS = (
    ("export", "导出 KMZ", (
        ("export.count_popup", "要素数与 QGIS 不一致时弹窗", "结果里始终写上两边的数量。勾选后，对不上时用警告窗口。"),
        ("export.other_bucket", "对不上分类的要素写入「其他」", "按分类或字段拆开时，对不上任何一类的要素单独成一层。"),
        ("export.warn_partial", "有分类未勾选时，导出前询问", "拆开之后若有分类没勾选，先问是否继续。"),
        ("export.show_note", "显示备注列", "勾选时在字段右边列出将要导出的字段。取消后这一列收起，宽度还给图层，字段仍按原样导出。"),
        ("export.warn_label", "基于标注未配置时，导出前询问", "图层选了基于标注、但还没有设置标注时，导出前先问是否继续。"),
    )),
    ("refmap", "KMZ 字段匹配", (
        ("refmap.count_popup", "要素数与 QGIS 不一致时弹窗", "导出 KMZ 和导出 QGIS 都核对数量。"),
        ("refmap.other_bucket", "对不上分类的要素写入「其他」", "对不上任何一类的要素单独成一层，便于和 QGIS 总数对齐。"),
        ("refmap.warn_unmatched", "有未匹配的 QGIS 图层时，导出前询问", "勾选了却没有 KMZ 图层的行，导出前先问是否继续。"),
        ("refmap.gpkg_qgz", "导出 GPKG 时附带 .qgz 工程", "工程里的图层顺序与 QGIS 图例一致。"),
        ("refmap.hide_pk", "GPKG 内部主键不作为业务字段", "GeoPackage 仍有内部整数主键。未勾选导出 FID 的图层，在配套工程里隐藏这一列。"),
        ("refmap.hide_matched", "隐藏已匹配图层", "默认勾选。一个 KMZ 图层被选过一次后，其他行的下拉框里不再出现。取消后，已匹配的 KMZ 仍出现在其他下拉框里。"),
        ("refmap.allow_multi", "允许同一 KMZ 被多次匹配", "只有关掉「隐藏已匹配图层」后才能打开。打开后，同一个 KMZ 图层可以同时配给多个 QGIS 图层。"),
    )),
    ("manual", "手动样式", (
        ("manual.confirm_unmatched", "有未匹配图层时，执行前询问", "关闭后直接按当前配对继续。"),
    )),
    ("auto", "自动样式", (
        ("auto.confirm_overwrite", "输出文件已存在时先询问", "关闭后直接覆盖同名的 KMZ 或 KML。"),
    )),
    ("coords", "坐标对比", (
        ("coords.confirm_clear", "清空配对前询问", "避免一次点掉已经配好的图层。"),
    )),
    ("names", "图层对比", (
        ("names.remember_path", "记住上次的 KMZ 路径", "只记在本机，不写入方案。"),
    )),
    ("kedit", "KMZ 修改", (
        ("kedit.confirm_overwrite", "覆盖源文件前询问", "另存为新文件时不会问。"),
        ("kedit.confirm_field", "保存前若改了显示字段，再确认一次", "确认后才重写地标名称。图标、气球和要素条数不变。"),
    )),
)

_ROW_H = 46
_STYLE = """
#KmzSettings {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 #d7f4fb, stop:0.42 #7ec8e3, stop:1 #0b6e99);
}
#KmzSettings QListWidget#settingsNav {
    background: #f4fbfe;
    color: #023e8a;
    border: 1px solid #01579b;
    border-radius: 12px;
    outline: none;
    font-size: 13px;
    padding: 4px;
}
#KmzSettings QListWidget#settingsNav::item {
    padding: 4px 10px;
    border-radius: 8px;
}
#KmzSettings QListWidget#settingsNav::item:selected {
    background: #cfe3f7;
    color: #17324d;
}
#KmzSettings QWidget#settingsPage {
    background: #f4fbfe;
    border: 1px solid #01579b;
    border-radius: 12px;
}
#KmzSettings QCheckBox, #KmzSettings QLabel {
    color: #023e8a;
    font-size: 13px;
    background: transparent;
}
#KmzSettings QCheckBox::indicator {
    width: 18px;
    height: 18px;
    border-radius: 9px;
    border: 2px solid #0277bd;
    background: #ffffff;
}
#KmzSettings QCheckBox::indicator:checked {
    background: #0096c7;
    border-color: #01579b;
}
#KmzSettings QPushButton {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 #48cae4, stop:1 #0077b6);
    color: #ffffff;
    border: 1px solid #023e8a;
    border-radius: 8px;
    padding: 6px 14px;
    font-weight: bold;
}
#KmzSettings QPushButton:hover {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 #90e0ef, stop:1 #0096c7);
}
#KmzSettings QPushButton:pressed { background: #014f86; }
"""


class SettingsDialog(QDialog):
    def __init__(self, host, page_id=None):
        super(SettingsDialog, self).__init__(host)
        self.host = host
        self.setObjectName("KmzSettings")
        self.setStyleSheet(_STYLE)
        self.setWindowTitle(tr("设置"))
        root = QVBoxLayout(self)
        root.setContentsMargins(12, 12, 12, 12)
        root.setSpacing(10)
        body = QHBoxLayout()
        body.setSpacing(10)
        self.nav = QListWidget()
        self.nav.setObjectName("settingsNav")
        self.nav.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.nav.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.nav.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.nav.setUniformItemSizes(True)
        self.nav.setSpacing(0)
        self.stack = QStackedWidget()
        self._boxes = []
        self._pref_boxes = {}
        self._ids = []
        for tab_id, title, rows in TABS:
            self._add_page(tab_id, title, self._option_page(rows))
        general = QWidget()
        general_lay = QVBoxLayout(general)
        general_lay.addWidget(QLabel(tr("窗口大小和已保存的路径可以在这里恢复。界面语言保持不变。")))
        restore = QPushButton(tr("恢复默认窗口"))
        restore.clicked.connect(self._restore_windows)
        wipe = QPushButton(tr("恢复全部配置"))
        wipe.clicked.connect(self._reset_all)
        general_lay.addWidget(restore)
        general_lay.addWidget(wipe)
        general_lay.addStretch(1)
        self._add_page("general", "通用", general)
        row_count = self.nav.count()
        self.nav.setFixedWidth(188)
        self.nav.setFixedHeight(_ROW_H * row_count + 18)
        body.addWidget(self.nav, 0)
        body.addWidget(self.stack, 1)
        root.addLayout(body, 1)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(self.reject)
        buttons.clicked.connect(self.accept)
        root.addWidget(buttons)
        self.nav.currentRowChanged.connect(self.stack.setCurrentIndex)
        index = self._ids.index(page_id) if page_id in self._ids else 0
        self.nav.setCurrentRow(index)
        self.stack.setCurrentIndex(index)
        self._sync_multi_box()
        self.setMinimumSize(680, _ROW_H * row_count + 96)
        self.resize(720, _ROW_H * row_count + 120)

    def _add_page(self, page_id, title, inner):
        page = QWidget()
        page.setObjectName("settingsPage")
        page.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        lay = QVBoxLayout(page)
        lay.setContentsMargins(14, 12, 14, 12)
        lay.addWidget(inner, 1)
        item = QListWidgetItem(tr(title))
        item.setData(Qt.ItemDataRole.UserRole, page_id)
        item.setSizeHint(QSize(168, _ROW_H))
        self.nav.addItem(item)
        self.stack.addWidget(page)
        self._ids.append(page_id)

    def _option_page(self, rows):
        host = QWidget()
        lay = QVBoxLayout(host)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(8)
        for key, label, tip in rows:
            box = QCheckBox(tr(label))
            box.setToolTip(tr(tip))
            box.setChecked(bool(pref(key, DEFAULTS.get(key, False))))
            box.toggled.connect(lambda checked, one=key: self._on_pref(one, checked))
            lay.addWidget(box)
            self._boxes.append((box, label, tip))
            self._pref_boxes[key] = box
        lay.addStretch(1)
        return host

    def _sync_multi_box(self):
        hide_box = self._pref_boxes.get("refmap.hide_matched")
        multi_box = self._pref_boxes.get("refmap.allow_multi")
        if hide_box is None or multi_box is None:
            return
        opened = not hide_box.isChecked()
        multi_box.setEnabled(opened)
        if not opened and multi_box.isChecked():
            multi_box.setChecked(False)

    def _reload_refmap(self):
        host = self.host
        panel = getattr(host, "_refmap_panel", None) if host is not None else None
        if panel is not None and hasattr(panel, "_reload_all_combos"):
            panel._reload_all_combos()

    def _on_pref(self, key, checked):
        set_pref(key, checked)
        if key == "refmap.hide_matched":
            self._sync_multi_box()
        host = self.host
        if host is None:
            return
        if key == "export.show_note":
            panel = getattr(host, "_export_panel", None)
            if panel is not None and hasattr(panel, "apply_note_column"):
                panel.apply_note_column()
        elif key in ("refmap.hide_matched", "refmap.allow_multi"):
            self._reload_refmap()

    def _restore_windows(self):
        host = self.host
        if host is not None and hasattr(host, "_restore_default_sizes"):
            host._restore_default_sizes()

    def _reset_all(self):
        host = self.host
        if host is not None and hasattr(host, "_reset_all_settings"):
            host._reset_all_settings()
        from .prefs import load_fid

        export = getattr(host, "_export_panel", None)
        if export is not None and hasattr(export, "fid"):
            export.fid = load_fid("export")
        refmap = getattr(host, "_refmap_panel", None)
        if refmap is not None and hasattr(refmap, "fid"):
            refmap.fid = load_fid("refmap")
        index = 0
        for _tab_id, _title, rows in TABS:
            for key, _label, _tip in rows:
                box = self._boxes[index][0]
                box.blockSignals(True)
                box.setChecked(bool(pref(key, DEFAULTS.get(key, False))))
                box.blockSignals(False)
                index += 1
        self._sync_multi_box()
        export = getattr(host, "_export_panel", None)
        if export is not None and hasattr(export, "apply_note_column"):
            export.apply_note_column()
        self._reload_refmap()


def show_settings(host, page_id=None):
    dialog = SettingsDialog(host, page_id=page_id)
    run_dialog(dialog)
