# -*- coding: utf-8 -*-
"""Combo boxes that ignore the wheel until the list is open."""

from qgis.PyQt.QtWidgets import QComboBox


class NoWheelComboBox(QComboBox):
    """A closed list keeps its value when the wheel moves over it.

    Once the list is open, the wheel scrolls that list.
    """

    def wheelEvent(self, event):
        view = self.view()
        if view is not None and view.isVisible():
            view.wheelEvent(event)
            return
        event.ignore()
