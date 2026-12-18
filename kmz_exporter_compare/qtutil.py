# -*- coding: utf-8 -*-
"""Small call-name differences between QGIS 3 (Qt 5) and QGIS 4 (Qt 6)."""

from qgis.PyQt.QtCore import Qt
from qgis.PyQt.QtWidgets import QHeaderView


def _window_flag(*names):
    """Resolve Qt5 / Qt6 window flag enums."""
    window_type = getattr(Qt, "WindowType", None)
    for name in names:
        if window_type is not None and hasattr(window_type, name):
            return getattr(window_type, name)
        if hasattr(Qt, name):
            return getattr(Qt, name)
    return 0


def apply_taskbar_window(widget):
    """Top-level window with minimize, independent of the QGIS main window."""
    if widget is None:
        return widget
    flags = (
        _window_flag("Window")
        | _window_flag("WindowTitleHint")
        | _window_flag("WindowSystemMenuHint")
        | _window_flag("WindowMinMaxButtonsHint")
        | _window_flag("WindowCloseButtonHint")
    )
    widget.setWindowFlags(flags)
    return widget


def run_dialog(widget):
    from qgis.PyQt.QtWidgets import QMessageBox

    polish_light_selection(widget)
    if not isinstance(widget, QMessageBox):
        apply_taskbar_window(widget)
    runner = getattr(widget, "exec_", None)
    if not callable(runner):
        runner = widget.exec
    return runner()


def run_menu(menu, pos):
    runner = getattr(menu, "exec_", None)
    if not callable(runner):
        runner = menu.exec
    return runner(pos)


def pointer_pos(event):
    if hasattr(event, "position"):
        point = event.position()
        if hasattr(point, "toPoint"):
            return point.toPoint()
        return point
    return event.pos()


def header_mode(name):
    mode = getattr(QHeaderView, name, None)
    if mode is not None:
        return mode
    return getattr(QHeaderView.ResizeMode, name)


# One light row for every list, table and tree. The Windows style otherwise
# paints the indent with the dark system highlight and the cells with the stylesheet.
_SELECT_BG = "#cfe3f7"
_SELECT_BG_IDLE = "#e4eef8"
_SELECT_FG = "#17324d"
_SELECT_MARK = "kmz-light-select"
LIGHT_SELECT_QSS = (
    "QTreeWidget, QTreeView, QTableWidget, QTableView, QListWidget, QListView {"
    " selection-background-color: " + _SELECT_BG + ";"
    " selection-color: " + _SELECT_FG + ";"
    " show-decoration-selected: 1;"
    " outline: none;"
    "}"
    "QTreeWidget::item:selected, QTreeView::item:selected,"
    "QTableWidget::item:selected, QTableView::item:selected,"
    "QListWidget::item:selected, QListView::item:selected,"
    "QTreeWidget::item:selected:active, QTreeView::item:selected:active,"
    "QTableWidget::item:selected:active, QTableView::item:selected:active,"
    "QListWidget::item:selected:active, QListView::item:selected:active {"
    " background: " + _SELECT_BG + "; color: " + _SELECT_FG + "; border: none;"
    "}"
    "QTreeWidget::item:selected:!active, QTreeView::item:selected:!active,"
    "QTableWidget::item:selected:!active, QTableView::item:selected:!active,"
    "QListWidget::item:selected:!active, QListView::item:selected:!active {"
    " background: " + _SELECT_BG_IDLE + "; color: " + _SELECT_FG + "; border: none;"
    "}"
    "QTreeWidget::branch:selected, QTreeView::branch:selected,"
    "QTreeWidget::branch:selected:active, QTreeView::branch:selected:active {"
    " background: " + _SELECT_BG + ";"
    "}"
    "QTreeWidget::branch:selected:!active, QTreeView::branch:selected:!active {"
    " background: " + _SELECT_BG_IDLE + ";"
    "}"
)


def _palette_group(palette_type, name):
    nested = getattr(palette_type, "ColorGroup", None)
    if nested is not None and hasattr(nested, name):
        return getattr(nested, name)
    return getattr(palette_type, name)


def _palette_role(palette_type, name):
    nested = getattr(palette_type, "ColorRole", None)
    if nested is not None and hasattr(nested, name):
        return getattr(nested, name)
    return getattr(palette_type, name)


def apply_light_selection(widget):
    """Paint a selected row in one light colour, including the indent at the left."""
    if widget is None:
        return widget
    from qgis.PyQt.QtGui import QColor, QPalette

    light = QColor(_SELECT_BG)
    text = QColor(_SELECT_FG)
    palette = widget.palette()
    highlight = _palette_role(QPalette, "Highlight")
    highlighted = _palette_role(QPalette, "HighlightedText")
    for name in ("Active", "Inactive"):
        group = _palette_group(QPalette, name)
        palette.setColor(group, highlight, light)
        palette.setColor(group, highlighted, text)
    widget.setPalette(palette)
    viewport = widget.viewport() if hasattr(widget, "viewport") else None
    if viewport is not None:
        viewport.setPalette(palette)
    sheet = widget.styleSheet() or ""
    if _SELECT_MARK not in sheet:
        widget.setStyleSheet(sheet + "\n/* " + _SELECT_MARK + " */\n" + LIGHT_SELECT_QSS)
    return widget


def polish_light_selection(root):
    """Apply the light selection to a view and every view inside it."""
    if root is None:
        return
    from qgis.PyQt.QtWidgets import QAbstractItemView

    views = []
    if isinstance(root, QAbstractItemView):
        views.append(root)
    finder = getattr(root, "findChildren", None)
    if callable(finder):
        views.extend(finder(QAbstractItemView))
    for view in views:
        apply_light_selection(view)
