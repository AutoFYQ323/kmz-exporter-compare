# -*- coding: utf-8 -*-
"""One home page, then a page for each export or compare job."""

import os

from qgis.PyQt.QtCore import QSettings, QSize, Qt, pyqtSignal
from qgis.PyQt.QtGui import QFont, QFontMetrics, QIcon, QPixmap
from qgis.PyQt.QtWidgets import (
    QAction,
    QCheckBox,
    QComboBox,
    QDialog,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMenu,
    QPushButton,
    QRadioButton,
    QSizePolicy,
    QStackedWidget,
    QToolBar,
    QVBoxLayout,
    QWidget,
)
from .help_dialog import show_help
from .qtutil import apply_taskbar_window, pointer_pos, polish_light_selection, run_menu
from .button_marks import decorate_button, mark_icon
from .i18n import current_language, language_changed, set_language, tr
from .i18n.stamp import retranslate_tree, stamp_tree

_SETTINGS = "KMZExporterCompare"
_KIND = Qt.ItemDataRole.UserRole
_PATH = Qt.ItemDataRole.UserRole + 1
_LAYER = Qt.ItemDataRole.UserRole + 2
_FIELDS = Qt.ItemDataRole.UserRole + 3

_STYLE = """
#KmzMainDialog {
    background: qlineargradient(x1:0,y1:0,x2:0,y2:1,
        stop:0 #d7f4fb, stop:0.45 #7ec8e3, stop:1 #0b6e99);
}
#KmzMainDialog QToolBar {
    background: transparent;
    border: none;
    spacing: 2px;
    padding: 0;
}
#KmzMainDialog QToolBar QToolButton {
    background: transparent;
    border: none;
    padding: 2px;
    min-width: 0px;
    border-radius: 4px;
}
#KmzMainDialog QToolBar QToolButton:hover {
    background: #e0f7fa;
}
#KmzMainDialog QFrame#homeRow {
    background: #f4fbfe;
    border: 1px solid #01579b;
    border-radius: 12px;
}
QGroupBox {
    font-size: 13px;
    font-weight: bold;
    border: 1px solid #81d4fa;
    border-radius: 10px;
    margin-top: 10px;
    padding: 14px 12px 12px 12px;
    background: #f4fbfe;
}
QGroupBox::title {
    subcontrol-origin: margin;
    subcontrol-position: top left;
    left: 16px;
    padding: 4px 12px;
    color: #01579b;
    background: #e0f7fa;
    border-radius: 8px;
    font-size: 12px;
}
QRadioButton, QCheckBox {
    spacing: 10px;
    color: #023e8a;
    font-size: 12px;
    padding: 4px 0;
}
QRadioButton::indicator, QCheckBox::indicator {
    width: 18px;
    height: 18px;
    border-radius: 9px;
    border: 2px solid #4fc3f7;
    background: #fff;
}
QRadioButton::indicator:checked, QCheckBox::indicator:checked {
    background: #0096c7;
    border-color: #0277bd;
}
QPushButton {
    background: qlineargradient(x1:0,y1:0,x2:0,y2:1,
        stop:0 #48cae4, stop:1 #0077b6);
    color: #fff;
    border: none;
    padding: 8px 12px;
    border-radius: 10px;
    min-width: 0px;
    font-size: 12px;
    font-weight: bold;
}
QPushButton:hover {
    background: qlineargradient(x1:0,y1:0,x2:0,y2:1,
        stop:0 #90e0ef, stop:1 #0096c7);
}
QPushButton:pressed { background: #014f86; }
#KmzMainDialog QFrame#hubBtn {
    background: qlineargradient(x1:0,y1:0,x2:0,y2:1,
        stop:0 #48cae4, stop:1 #0077b6);
    border: 1px solid #023e8a;
    border-bottom: 2px solid #023e8a;
    border-radius: 8px;
}
#KmzMainDialog QFrame#hubBtn:hover {
    background: qlineargradient(x1:0,y1:0,x2:0,y2:1,
        stop:0 #90e0ef, stop:1 #0096c7);
}
#KmzMainDialog QFrame#hubBtn[pressed="true"] {
    background: #014f86;
    border-bottom: 1px solid #023e8a;
}
#opList {
    background: transparent;
    border: none;
    font-size: 12px;
    outline: none;
}
#opList::item {
    padding: 6px 4px;
    min-height: 22px;
}
#opList::item:selected {
    background: #cfe3f7;
    color: #17324d;
    border-radius: 4px;
}
QTreeWidget, QTreeView, QTableWidget, QTableView, QListWidget, QListView {
    selection-background-color: #cfe3f7;
    selection-color: #17324d;
    show-decoration-selected: 1;
    outline: none;
}
QTreeWidget::item:selected, QTreeView::item:selected,
QTableWidget::item:selected, QTableView::item:selected,
QListWidget::item:selected, QListView::item:selected,
QTreeWidget::item:selected:active, QTreeView::item:selected:active,
QTableWidget::item:selected:active, QListWidget::item:selected:active,
QTreeWidget::branch:selected, QTreeView::branch:selected,
QTreeWidget::branch:selected:active, QTreeView::branch:selected:active {
    background: #cfe3f7;
    color: #17324d;
}
QTreeWidget::item:selected:!active, QTreeView::item:selected:!active,
QTableWidget::item:selected:!active, QListWidget::item:selected:!active,
QTreeWidget::branch:selected:!active, QTreeView::branch:selected:!active {
    background: #e4eef8;
    color: #17324d;
}
#KmzMainDialog QPushButton#homeOk {
    min-height: 26px;
    max-height: 28px;
    padding: 2px 8px;
    font-size: 12px;
}
#opFrame {
    border: 1px solid #81d4fa;
    border-radius: 10px;
    background: #f4fbfe;
}
#pageTitle {
    color: #01579b;
    font-size: 15px;
    font-weight: bold;
    background: transparent;
}
QTreeWidget, QTextEdit, QLineEdit, QComboBox {
    background: #fff;
    border: 1px solid #81d4fa;
    border-radius: 8px;
    padding: 4px;
    font-size: 12px;
    color: #023e8a;
}
QLabel { color: #023e8a; font-size: 12px; background: transparent; }
#hintLabel { color: #0277bd; font-size: 11px; }
"""

_LANGUAGES = (
    ("en", "English"),
    ("zh", "中文"),
    ("es", "Español"),
    ("fr", "Français"),
    ("ar", "العربية"),
    ("it", "Italiano"),
    ("de", "Deutsch"),
    ("ja", "日本語"),
    ("ko", "한국어"),
)


def _plugin_version():
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "metadata.txt")
    try:
        with open(path, "r", encoding="utf-8") as handle:
            for line in handle:
                if line.startswith("version="):
                    return line.split("=", 1)[1].strip()
    except Exception:  # nosec B110
        pass
    return ""


_PAGE_SIZE = {
    "home": (640, 400),
    "export": (800, 700),
    "names": (640, 520),
    "auto": (560, 460),
    "manual": (560, 480),
    "coords": (800, 700),
    "refmap": (860, 720),
    "kedit": (920, 640),
}
_LAYOUT_ID = "16"


def _page_size(key, raw):
    parts = (raw or "").split(",")
    if len(parts) == 2:
        try:
            width = int(parts[0])
            height = int(parts[1])
        except ValueError:
            width = height = 0
        if width >= 320 and height >= 240:
            return width, height
    return _PAGE_SIZE.get(key, (350, 320))


_HOME_EDGE = 16  # dialog left/right margins
_HUB_COLS = 4
_HUB_ROWS = 2
_HUB_CELL = 150
_HUB_GAP = 8
_HUB_IMAGE_H = 100
_HUB_TITLE_H = 50
_HUB_ART = {
    "hub_export": "export_kmz.png",
    "hub_manual": "manual_style.png",
    "hub_auto": "auto_style.png",
    "hub_coords": "coord_compare.png",
    "hub_names": "layer_compare.png",
    "hub_refmap": "field_match.png",
    "hub_kedit": "kmz_edit.png",
}


def _home_grid_size():
    width = _HUB_COLS * _HUB_CELL + (_HUB_COLS - 1) * _HUB_GAP
    height = _HUB_ROWS * _HUB_CELL + (_HUB_ROWS - 1) * _HUB_GAP
    return width, height


def home_column_mins(title_font=None, desc_font=None):
    """Home width is the 4-column grid. Titles wrap inside each cell."""
    width, _height = _home_grid_size()
    return width, width + _HOME_EDGE


def _hub_pixmap(mark_key):
    name = _HUB_ART.get(mark_key) or ""
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "icons", "hub", name)
    pix = QPixmap(path)
    if pix.isNull():
        return pix
    target = QSize(_HUB_CELL, _HUB_IMAGE_H)
    if pix.size() != target:
        pix = pix.scaled(
            target,
            Qt.AspectRatioMode.IgnoreAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )
    return pix


def _two_lines(text, font, width):
    """One line when it fits, otherwise two. The second line is shortened."""
    raw = " ".join(str(text or "").split())
    if not raw:
        return ""
    metrics = QFontMetrics(font)
    if metrics.horizontalAdvance(raw) <= width:
        return raw
    limit = 1
    for index in range(1, len(raw) + 1):
        if metrics.horizontalAdvance(raw[:index]) <= width:
            limit = index
        else:
            break
    split_at = raw.rfind(" ", 0, limit + 1)
    if split_at < max(1, limit // 2):
        split_at = limit
    first = raw[:split_at].strip()
    second = raw[split_at:].strip()
    if not second:
        return metrics.elidedText(raw, Qt.TextElideMode.ElideRight, width)
    if metrics.horizontalAdvance(second) > width:
        second = metrics.elidedText(second, Qt.TextElideMode.ElideRight, width)
    return first + "\n" + second


def _settings():
    store = QSettings()
    store.beginGroup(_SETTINGS)
    return store


class FieldDialog(QDialog):
    def __init__(self, layer, specs, parent=None):
        super(FieldDialog, self).__init__(parent)
        apply_taskbar_window(self)
        self.setWindowTitle(tr("导出字段"))
        self.resize(420, 360)
        root = QVBoxLayout(self)
        self.rows = []
        saved = {}
        for spec in specs or []:
            saved[spec.get("source")] = spec
        for field in layer.fields():
            name = field.name()
            if not name:
                continue
            row = QHBoxLayout()
            check = QCheckBox(name)
            previous = saved.get(name)
            check.setChecked(True if previous is None else bool(previous.get("on", True)))
            edit = QLineEdit(name if previous is None else (previous.get("export") or name))
            row.addWidget(check)
            row.addWidget(edit, 1)
            root.addLayout(row)
            self.rows.append((name, check, edit))
        buttons = QHBoxLayout()
        ok = QPushButton(tr("确定"))
        cancel = QPushButton(tr("取消"))
        decorate_button(ok, mark_key="ok")
        decorate_button(cancel, mark_key="cancel")
        ok.clicked.connect(self.accept)
        cancel.clicked.connect(self.reject)
        buttons.addStretch(1)
        buttons.addWidget(ok)
        buttons.addWidget(cancel)
        root.addLayout(buttons)

    def specs(self):
        out = []
        for name, check, edit in self.rows:
            out.append({
                "source": name,
                "export": edit.text().strip() or name,
                "on": check.isChecked(),
            })
        return out


class PairDialog(QDialog):
    def __init__(self, source_names, ref_names, parent=None):
        super(PairDialog, self).__init__(parent)
        apply_taskbar_window(self)
        self.setWindowTitle(tr("手动配对"))
        self.resize(560, 360)
        root = QVBoxLayout(self)
        root.addWidget(QLabel(tr("左边是刚导出的文件夹，右边选参考 KMZ 里的文件夹。")))
        self.combos = []
        ref_names = list(ref_names)
        for name in source_names:
            row = QHBoxLayout()
            row.addWidget(QLabel(name), 1)
            combo = QComboBox()
            combo.addItem(tr("不套用"))
            combo.addItems(ref_names)
            if name in ref_names:
                combo.setCurrentText(name)
            row.addWidget(combo, 1)
            root.addLayout(row)
            self.combos.append((name, combo))
        buttons = QHBoxLayout()
        ok = QPushButton(tr("确定"))
        cancel = QPushButton(tr("取消"))
        decorate_button(ok, mark_key="ok")
        decorate_button(cancel, mark_key="cancel")
        ok.clicked.connect(self.accept)
        cancel.clicked.connect(self.reject)
        buttons.addStretch(1)
        buttons.addWidget(ok)
        buttons.addWidget(cancel)
        root.addLayout(buttons)

    def mapping(self):
        out = {}
        skip = tr("不套用")
        for name, combo in self.combos:
            chosen = combo.currentText()
            out[name] = "" if chosen == skip else chosen
        return out


class _HubButton(QFrame):
    clicked = pyqtSignal()

    def __init__(self, title, desc, mark_key=None, parent=None):
        super(_HubButton, self).__init__(parent)
        self._title_id = title
        self._desc_id = desc
        self.setObjectName("hubBtn")
        self.setProperty("hubDesc", desc)
        self.setProperty("pressed", False)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedSize(_HUB_CELL, _HUB_CELL)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        picture = QLabel()
        picture.setFixedSize(_HUB_CELL, _HUB_IMAGE_H)
        picture.setAlignment(Qt.AlignmentFlag.AlignCenter)
        picture.setPixmap(_hub_pixmap(mark_key))
        picture.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        layout.addWidget(picture)
        self.title_label = QLabel()
        self.title_label.setObjectName("hubTitle")
        self.title_label.setProperty("msgid", title)
        self.title_label.setAlignment(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignVCenter)
        self.title_label.setFixedSize(_HUB_CELL, _HUB_TITLE_H)
        self.title_label.setWordWrap(False)
        self.title_label.setStyleSheet(
            "color: #ffffff; font-weight: bold; background: transparent;"
        )
        self.title_label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        layout.addWidget(self.title_label)
        self.refresh_caption()

    def refresh_caption(self):
        shown = tr(self._title_id)
        chosen = None
        wrapped = shown
        for size in (12, 11, 10):
            font = QFont(self.font())
            font.setPixelSize(size)
            font.setBold(True)
            wrapped = _two_lines(shown, font, _HUB_CELL - 12)
            chosen = font
            second = wrapped.split("\n", 1)[1] if "\n" in wrapped else ""
            if not second.endswith("…"):
                break
        self.title_label.setFont(chosen)
        self.title_label.setText(wrapped)
        self.setToolTip(tr(self._desc_id))

    def _paint_pressed(self, pressed):
        self.setProperty("pressed", pressed)
        self.style().unpolish(self)
        self.style().polish(self)

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self._paint_pressed(True)
        super(_HubButton, self).mousePressEvent(event)

    def mouseReleaseEvent(self, event):
        self._paint_pressed(False)
        if event.button() == Qt.MouseButton.LeftButton and self.rect().contains(pointer_pos(event)):
            self.clicked.emit()
        super(_HubButton, self).mouseReleaseEvent(event)


class _PageStack(QStackedWidget):
    """Size follows the visible page, so the home page can stay narrow."""

    def sizeHint(self):
        current = self.currentWidget()
        if current is not None:
            return current.sizeHint()
        return QSize(350, 320)

    def minimumSizeHint(self):
        return QSize(280, 220)


class MainDialog(QDialog):
    def __init__(self, parent=None):
        super(MainDialog, self).__init__(parent)
        apply_taskbar_window(self)
        self.setObjectName("KmzMainDialog")
        self.setStyleSheet(_STYLE)
        self.setWindowTitle(self._title())
        self.setWindowIcon(QIcon(os.path.join(os.path.dirname(os.path.abspath(__file__)), "icon.png")))
        self.resize(640, 400)
        self._block = False
        self._page_key = "home"
        self._shown = False
        self._home_pos = None
        self._home_min_w = 640
        self._home_min_h = 400
        self._home_right_min = 0
        self._pages = {}
        root = QVBoxLayout(self)
        root.setContentsMargins(8, 6, 8, 8)
        root.setSpacing(6)
        self.toolbar = QToolBar()
        self.toolbar.setObjectName("KmzIconBar")
        self.toolbar.setMovable(False)
        self.toolbar.setFloatable(False)
        self.toolbar.setIconSize(QSize(24, 24))
        self.toolbar.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonIconOnly)
        self.act_language = QAction(self._language_icon(), "", self)
        self.act_language.setToolTip(tr("语言"))
        self.act_language.triggered.connect(self._show_language_menu)
        self.act_help = QAction(self._icon_file("help"), "", self)
        self.act_help.setToolTip(tr("帮助"))
        self.act_help.triggered.connect(lambda: show_help(self))
        self.act_import = QAction(self._theme_action_icon("mActionSharingImport.svg", "入", "#1565c0"), "", self)
        self.act_import.setToolTip(tr("导入"))
        self.act_import.triggered.connect(self._import_bundle)
        self.act_export_icon = QAction(self._theme_action_icon("mActionSharingExport.svg", "出", "#2e7d32"), "", self)
        self.act_export_icon.setToolTip(tr("导出"))
        self.act_export_icon.triggered.connect(self._show_export_menu)
        self.act_settings = QAction(self._theme_action_icon("mActionOptions.svg", "设", "#455a64"), "", self)
        self.act_settings.setToolTip(tr("设置"))
        self.act_settings.triggered.connect(self._show_settings_menu)
        # Language and Help swapped; five icons evenly spaced across the home top bar.
        home_actions = (
            self.act_language,
            self.act_import,
            self.act_export_icon,
            self.act_help,
            self.act_settings,
        )
        lead = QWidget()
        lead.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        self.toolbar.addWidget(lead)
        for index, action in enumerate(home_actions):
            if index:
                gap = QWidget()
                gap.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
                self.toolbar.addWidget(gap)
            self.toolbar.addAction(action)
        trail = QWidget()
        trail.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        self.toolbar.addWidget(trail)
        self.stack = _PageStack()
        root.addWidget(self.stack, 1)
        self._build_home()
        self._load_settings()
        stamp_tree(self)
        from .button_marks import watch_button_fit
        watch_button_fit(self)
        language_changed().connect(self._retranslate)

    def showEvent(self, event):
        super(MainDialog, self).showEvent(event)
        polish_light_selection(self)
        if not self._shown:
            self._shown = True
            self._apply_size(self._page_key)
            if self._page_key == "home":
                self._remember_home_pos()
            else:
                self._center_on_qgis()

    def closeEvent(self, event):
        from .origin_pages import disconnect_coord_page

        disconnect_coord_page(self)
        self._store_size(self._page_key)
        self._save_settings()
        super(MainDialog, self).closeEvent(event)

    def open_page(self, key):
        if key not in self._pages:
            build = {
                "export": self._build_export_page,
                "names": self._build_names_page,
                "auto": self._build_auto_page,
                "manual": self._build_manual_page,
                "refmap": self._build_refmap_page,
                "kedit": self._build_kedit_page,
                "coords": self._build_coords_page,
            }.get(key)
            if build is not None:
                build()
        if key not in self._pages:
            key = "home"
        leaving = self._page_key
        if self.isVisible():
            self._store_size(leaving)
            if leaving == "home":
                self._remember_home_pos()
        self._page_key = key
        self.stack.setCurrentWidget(self._pages[key])
        if leaving == "export" and key != "export":
            panel = getattr(self, "_export_panel", None)
            if panel is not None and hasattr(panel, "_unwatch_canvas"):
                panel._unwatch_canvas()
        if key == "export":
            panel = getattr(self, "_export_panel", None)
            if panel is not None and hasattr(panel, "_watch_canvas"):
                panel._watch_canvas()
                panel._schedule_scope_counts()
        if key == "coords":
            from .origin_pages import reload_coord_project
            reload_coord_project(self)
        if self.isVisible() or self._shown:
            self._apply_size(key)
            if key == "home":
                self._restore_home_pos()
            else:
                self._center_on_qgis()
            from .button_marks import refit_buttons
            refit_buttons(self)
        polish_light_selection(self._pages.get(key) or self)

    def _remember_home_pos(self):
        self._home_pos = self.pos()

    def _restore_home_pos(self):
        if self._home_pos is not None:
            self.move(self._home_pos)

    def _center_on_qgis(self):
        host = self.parentWidget()
        try:
            from qgis.utils import iface
            main = iface.mainWindow()
            if main is not None:
                host = main
        except Exception:  # nosec B110
            pass
        if host is not None:
            frame = host.frameGeometry()
        else:
            screen = self.screen()
            frame = screen.availableGeometry() if screen is not None else None
        if frame is None:
            return
        geo = self.frameGeometry()
        geo.moveCenter(frame.center())
        screen = self.screen() if self.screen() is not None else (host.screen() if host is not None else None)
        if screen is not None:
            avail = screen.availableGeometry()
            if geo.width() >= avail.width():
                geo.moveLeft(avail.left())
            elif geo.left() < avail.left():
                geo.moveLeft(avail.left())
            elif geo.right() > avail.right():
                geo.moveRight(avail.right())
            if geo.height() >= avail.height():
                geo.moveTop(avail.top())
            elif geo.top() < avail.top():
                geo.moveTop(avail.top())
            elif geo.bottom() > avail.bottom():
                geo.moveBottom(avail.bottom())
        self.move(geo.topLeft())

    def _store_size(self, key):
        store = _settings()
        store.setValue("size/" + key, "{0},{1}".format(self.width(), self.height()))
        store.endGroup()

    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_Escape and self._page_key != "home":
            self.open_page("home")
            return
        super(MainDialog, self).keyPressEvent(event)

    def minimumSizeHint(self):
        if getattr(self, "_page_key", "home") == "home":
            return QSize(getattr(self, "_home_min_w", 640), getattr(self, "_home_min_h", 400))
        return QSize(320, 240)

    def _apply_size(self, key):
        store = _settings()
        layout_id = store.value("layout", "", type=str) or ""
        raw = store.value("size/" + key, "", type=str) or ""
        if layout_id != _LAYOUT_ID:
            store.setValue("layout", _LAYOUT_ID)
            for name in ("export", "names", "auto", "manual", "coords", "manualMatch", "refmap"):
                store.remove("size/" + name)
            if key != "home":
                raw = ""
        store.endGroup()
        width, height = _page_size(key, raw)
        if key == "home":
            self._lock_home_chrome()
            width = max(width, self._home_min_w)
            self.setMinimumWidth(self._home_min_w)
            self.setMinimumHeight(self._home_min_h)
            self.setMaximumHeight(self._home_min_h)
            height = self._home_min_h
        else:
            self.setMaximumHeight(16777215)
            self.setMinimumWidth(320)
            self.setMinimumHeight(240)
        self.resize(width, height)

    def _home_row_frame(self):
        frame = QFrame()
        frame.setObjectName("homeRow")
        frame.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        frame.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        lay = QHBoxLayout(frame)
        lay.setContentsMargins(10, 8, 10, 8)
        lay.setSpacing(_HUB_GAP)
        return frame, lay

    def _build_home(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)
        top, top_lay = self._home_row_frame()
        top_lay.setContentsMargins(8, 2, 8, 2)
        top_lay.addWidget(self.toolbar)
        layout.addWidget(top)
        cards = (
            ("export", "导出 KMZ", "按组写出，可另存 KML", "hub_export"),
            ("manual", "手动样式", "配对后再替换样式", "hub_manual"),
            ("auto", "自动样式", "按文件夹名套参考样式", "hub_auto"),
            ("coords", "坐标对比", "仅一侧，或同名移动", "hub_coords"),
            ("names", "图层对比", "数量与 Name、字段或点线面", "hub_names"),
            ("refmap", "KMZ 字段匹配", "参考字段与气球", "hub_refmap"),
            ("kedit", "KMZ 修改", "改名称、顺序、摘要和显示字段", "hub_kedit"),
        )
        buttons = []
        for key, title, desc, hub_mark in cards:
            button = _HubButton(title, desc, hub_mark)
            if key == "refmap":
                button.clicked.connect(self._open_refmap)
            else:
                button.clicked.connect(lambda page=key: self.open_page(page))
            buttons.append(button)
        for start, end in ((0, 4), (4, len(buttons))):
            frame, row = self._home_row_frame()
            for button in buttons[start:end]:
                row.addWidget(button, 0, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
            row.addStretch(1)
            layout.addWidget(frame)
        self._add_page("home", page)
        self._lock_home_chrome()

    def _lock_home_chrome(self):
        page = self._pages.get("home")
        grid_w, _grid_h = _home_grid_size()
        margins = self.layout().contentsMargins() if self.layout() is not None else None
        extra_w = (margins.left() + margins.right()) if margins is not None else 16
        extra_h = (margins.top() + margins.bottom()) if margins is not None else 14
        height = page.sizeHint().height() if page is not None else 0
        if height < 280 or height > 560:
            height = 0
            if page is not None and page.layout() is not None:
                lay = page.layout()
                box = lay.contentsMargins()
                count = lay.count()
                height = box.top() + box.bottom() + lay.spacing() * max(0, count - 1)
                for index in range(count):
                    widget = lay.itemAt(index).widget()
                    hint_h = widget.sizeHint().height() if widget is not None else 0
                    if index == 0:
                        hint_h = min(max(hint_h, 32), 56)
                    else:
                        hint_h = min(max(hint_h, _HUB_CELL + 16), _HUB_CELL + 32)
                    height += hint_h
        if height < 280 or height > 560:
            height = 400
        self._home_right_min = grid_w
        self._home_min_w = grid_w + 20 + extra_w
        self._home_min_h = height + extra_h
        if self._page_key != "home":
            return
        self.setMinimumWidth(self._home_min_w)
        self.setMinimumHeight(self._home_min_h)
        self.setMaximumHeight(self._home_min_h)
        if self.isVisible() or self._shown:
            width = max(self.width(), self._home_min_w)
            if width != self.width() or self.height() != self._home_min_h:
                self.resize(width, self._home_min_h)

    def _build_export_page(self):
        from .origin_pages import build_export_page
        self._add_page("export", build_export_page(self))

    def _build_names_page(self):
        from .origin_pages import build_names_page
        self._add_page("names", build_names_page(self))

    def _build_auto_page(self):
        from .origin_pages import build_auto_page
        self._add_page("auto", build_auto_page(self))

    def _build_manual_page(self):
        from .origin_pages import build_manual_page
        self._add_page("manual", build_manual_page(self))

    def _build_refmap_page(self):
        from .ref_field_match import build_refmap_page
        self._add_page("refmap", build_refmap_page(self))
        store = _settings()
        saved = store.value("refmapPath", "", type=str) or ""
        store.endGroup()
        if saved:
            self._set_refmap(saved)
            panel = getattr(self, "_refmap_panel", None)
            if panel is not None and getattr(self, "_refmap_path", ""):
                panel._set_reference(self._refmap_path, restore=True)

    def _open_refmap(self):
        start = os.path.dirname(self._refmap_path) if getattr(self, "_refmap_path", "") else ""
        path, _selected = QFileDialog.getOpenFileName(
            self, tr("选择参考 KMZ/KML"), start, "KMZ/KML (*.kmz *.kml)"
        )
        if not path:
            return
        already = "refmap" in self._pages
        self._set_refmap(path)
        if getattr(self, "_refmap_path", "") != path:
            return
        self.open_page("refmap")
        if already:
            panel = getattr(self, "_refmap_panel", None)
            if panel is not None:
                panel._set_reference(path, restore=True)

    def _set_refmap(self, path):
        path = (path or "").strip()
        if not path or not os.path.isfile(path):
            return
        if not path.lower().endswith((".kmz", ".kml")):
            return
        self._refmap_path = path
        store = _settings()
        store.setValue("refmapPath", path)
        store.endGroup()
        label = getattr(self, "_refmap_label", None)
        if label is not None:
            label.setText(path)
            label.setToolTip(path)

    def _build_kedit_page(self):
        from .kmz_edit import build_kedit_page
        self._add_page("kedit", build_kedit_page(self))

    def _build_coords_page(self):
        from .origin_pages import build_coords_page
        self._add_page("coords", build_coords_page(self))

    def _add_page(self, key, page):
        if key == "home":
            page.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        else:
            page.setMinimumSize(0, 0)
            page.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Ignored)
        if self.property("i18nStamped"):
            stamp_tree(page)
        self._pages[key] = page
        self.stack.addWidget(page)

    def _sub_header(self, title):
        row = QHBoxLayout()
        label = self._label(title)
        label.setObjectName("pageTitle")
        row.addWidget(label)
        row.addStretch(1)
        return row

    def _label(self, msgid):
        widget = QLabel(tr(msgid))
        widget.setProperty("msgid", msgid)
        return widget

    def _button(self, msgid, slot=None, mark_key=None):
        from .button_marks import plain_button_text, wrap_button_text

        shown = plain_button_text(tr(msgid))
        widget = QPushButton(wrap_button_text(shown))
        widget.setProperty("msgid", msgid)
        widget.setProperty("fullText", shown)
        widget.setAutoDefault(False)
        widget.setDefault(False)
        decorate_button(widget, mark_key=mark_key, text=msgid)
        if slot is not None:
            widget.clicked.connect(slot)
        return widget

    def _check(self, msgid):
        widget = QCheckBox(tr(msgid))
        widget.setProperty("msgid", msgid)
        return widget

    def _radio(self, msgid):
        widget = QRadioButton(tr(msgid))
        widget.setProperty("msgid", msgid)
        return widget

    def _title(self):
        return "{0} {1}".format(tr("KMZ Exporter & Compare"), _plugin_version())

    def _icon_file(self, name):
        if name == "help":
            from .icons import tool_icon
            return tool_icon("mActionHelpContents.svg", "?", "#455a64")
        return QIcon()

    def _theme_action_icon(self, theme_name, letter, color):
        from .icons import tool_icon
        return tool_icon(theme_name, letter, color)

    def _language_icon(self, lang=None):
        folder = os.path.join(os.path.dirname(os.path.abspath(__file__)), "icons")
        code = lang or current_language()
        if code == "zh":
            name = "lang_zh_24.png"
            search = folder
        else:
            name = "lang_24.png"
            lang_dir = os.path.join(folder, code)
            search = lang_dir if os.path.exists(os.path.join(lang_dir, name)) else folder
        path = os.path.join(search, name)
        icon = QIcon()
        if os.path.exists(path):
            icon.addFile(path)
            path32 = os.path.join(search, name.replace("_24.png", "_32.png"))
            if os.path.exists(path32):
                icon.addFile(path32, QSize(32, 32))
        if icon.isNull():
            from .icons import tool_icon
            return tool_icon("", "文", "#6a1b9a")
        return icon

    def _show_export_menu(self):
        from .origin_pages import BUNDLE_PARTS, export_all_schemes, show_scheme_picker

        menu = QMenu(self)
        icons = {
            "all": self.act_export_icon.icon(),
            "export": mark_icon("hub_export", 16),
            "manual": mark_icon("hub_manual", 16),
            "refmap": mark_icon("hub_refmap", 16),
            "coords": mark_icon("hub_coords", 16),
        }
        for key, title in BUNDLE_PARTS:
            action = menu.addAction(icons.get(key, QIcon()), tr(title))
            action.setData(key)
        anchor = self.toolbar.widgetForAction(self.act_export_icon)
        if anchor is not None:
            chosen = run_menu(menu, anchor.mapToGlobal(anchor.rect().bottomLeft()))
        else:
            from qgis.PyQt.QtGui import QCursor
            chosen = run_menu(menu, QCursor.pos())
        if chosen is None:
            return
        key = str(chosen.data() or "")
        if key == "all":
            export_all_schemes(self)
            return
        if key in ("export", "manual", "refmap", "coords"):
            show_scheme_picker(self, key, anchor)

    def _import_bundle(self):
        from .origin_pages import load_bundle
        load_bundle(self)

    def _show_settings_menu(self):
        from .settings_dialog import show_settings
        show_settings(self)

    def _restore_default_sizes(self):
        from .origin_pages import restore_default_window_sizes
        restore_default_window_sizes(self)

    def _reset_all_settings(self):
        from .origin_pages import reset_saved_settings
        reset_saved_settings(self)

    def _show_language_menu(self):
        menu = QMenu(self)
        current = current_language()
        for key, label in _LANGUAGES:
            action = menu.addAction(self._language_icon(key), label)
            action.setCheckable(True)
            action.setChecked(key == current)
            action.triggered.connect(lambda _checked=False, lang=key: set_language(lang))
        anchor = self.toolbar.widgetForAction(self.act_language)
        if anchor is not None:
            run_menu(menu, anchor.mapToGlobal(anchor.rect().bottomLeft()))
        else:
            from qgis.PyQt.QtGui import QCursor
            run_menu(menu, QCursor.pos())

    def _retranslate(self, *_args):
        self.setWindowTitle(self._title())
        self.act_language.setToolTip(tr("语言"))
        self.act_language.setIcon(self._language_icon())
        self.act_help.setToolTip(tr("帮助"))
        self.act_import.setToolTip(tr("导入"))
        self.act_export_icon.setToolTip(tr("导出"))
        if getattr(self, "act_settings", None) is not None:
            self.act_settings.setToolTip(tr("设置"))
        retranslate_tree(self)
        from .button_marks import refit_buttons
        refit_buttons(self)
        panel = getattr(self, "_export_panel", None)
        if panel is not None and hasattr(panel, "_refresh_unconfigured"):
            panel._refresh_unconfigured()
        if panel is not None and hasattr(panel, "refresh_empty_group_tips"):
            panel.refresh_empty_group_tips()
        from .origin_pages import _refresh_tolerance_label, _set_coord_mode
        if getattr(self, "_coord_mode", None):
            _set_coord_mode(self, self._coord_mode)
        _refresh_tolerance_label(self)
        for widget in self.findChildren(QFrame):
            if widget.objectName() == "hubBtn" and hasattr(widget, "refresh_caption"):
                widget.refresh_caption()
        self._lock_home_chrome()

    def _load_settings(self):
        return

    def _save_settings(self):
        return
