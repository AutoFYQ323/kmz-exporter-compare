# -*- coding: utf-8 -*-
"""Pick which layers write a FID field. Default is every layer off."""

from qgis.PyQt.QtCore import Qt
from qgis.PyQt.QtWidgets import (
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QLabel,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from .i18n import tr
from .qtutil import run_dialog


class FidDialog(QDialog):
    def __init__(self, parent, selection, layers):
        """layers is a list of (layer id, name, feature count)."""
        super(FidDialog, self).__init__(parent)
        self.selection = selection
        self.layers = list(layers or [])
        self.setWindowTitle(tr("导出 FID"))
        self.resize(460, 420)
        root = QVBoxLayout(self)
        self.switch = QCheckBox(tr("导出 FID"))
        self.switch.setToolTip(tr("默认关闭，所有图层都不写 FID。打开后可以勾选部分图层。关掉再打开，勾选回到 0。"))
        self.switch.setChecked(bool(selection.enabled))
        self.summary = QLabel("")
        self.summary.setWordWrap(True)
        root.addWidget(self.switch)
        root.addWidget(self.summary)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        host = QWidget()
        self._rows = QVBoxLayout(host)
        self._rows.setAlignment(Qt.AlignmentFlag.AlignTop)
        self._boxes = []
        for layer_id, name, count in self.layers:
            row = QCheckBox("{0}  {1}".format(int(count or 0), name or layer_id))
            row.setProperty("layer_id", layer_id)
            row.setChecked(selection.exports(layer_id))
            row.setEnabled(bool(selection.enabled))
            row.toggled.connect(lambda checked, one=layer_id: self._on_layer(one, checked))
            self._rows.addWidget(row)
            self._boxes.append(row)
        if not self.layers:
            self._rows.addWidget(QLabel(tr("当前没有带 FID 字段的图层。")))
        scroll.setWidget(host)
        root.addWidget(scroll, 1)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(self.reject)
        buttons.clicked.connect(self.accept)
        root.addWidget(buttons)
        self.switch.toggled.connect(self._on_switch)
        self._refresh_summary()

    def _on_switch(self, checked):
        self.selection.set_enabled(bool(checked))
        for box in self._boxes:
            box.blockSignals(True)
            box.setEnabled(bool(checked))
            box.setChecked(False)
            box.blockSignals(False)
        self._refresh_summary()

    def _on_layer(self, layer_id, checked):
        self.selection.set_layer(layer_id, bool(checked))
        self._refresh_summary()

    def _refresh_summary(self):
        total, chosen = self.selection.summary([layer_id for layer_id, _name, _count in self.layers])
        self.summary.setText(tr("共 {0} 个图层，将导出 FID 的 {1} 个。").format(total, chosen))


def edit_fid(parent, selection, layers):
    dialog = FidDialog(parent, selection, layers)
    run_dialog(dialog)
    return selection
