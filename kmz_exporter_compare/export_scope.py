# -*- coding: utf-8 -*-
"""Map extent and drawn-polygon filters for KMZ export."""

from qgis.PyQt.QtCore import Qt, pyqtSignal
from qgis.PyQt.QtGui import QColor
from qgis.core import (
    QgsCoordinateTransform,
    QgsFeatureRequest,
    QgsGeometry,
    QgsProject,
    QgsWkbTypes,
)
from qgis.gui import QgsMapTool, QgsRubberBand


def _geom_kind(name):
    enum = getattr(QgsWkbTypes, "GeometryType", None)
    if enum is not None and hasattr(enum, name):
        return getattr(enum, name)
    return getattr(QgsWkbTypes, name)


def _mouse_button(name):
    enum = getattr(Qt, "MouseButton", None)
    if enum is not None and hasattr(enum, name):
        return getattr(enum, name)
    return getattr(Qt, name)


def _key_code(name):
    enum = getattr(Qt, "Key", None)
    if enum is not None and hasattr(enum, name):
        return getattr(enum, name)
    return getattr(Qt, name)


def legend_checked(layer):
    """图层面板勾选，含上级组。找不到节点时当作没勾选。"""
    if layer is None:
        return False
    try:
        root = QgsProject.instance().layerTreeRoot()
    except Exception:
        return False
    if root is None:
        return False
    try:
        node = root.findLayer(layer.id())
    except Exception:
        return False
    if node is None:
        return False
    try:
        return bool(node.isVisible())
    except Exception:
        return False


def canvas_scope():
    """当前地图窗口的范围。没有画布或范围是空的时返回 None。"""
    try:
        from qgis.utils import iface

        canvas = iface.mapCanvas() if iface is not None else None
    except Exception:
        return None
    if canvas is None:
        return None
    try:
        rect = canvas.extent()
    except Exception:
        return None
    if rect is None or rect.isEmpty():
        return None
    geom = QgsGeometry.fromRect(rect)
    if geom is None or geom.isEmpty():
        return None
    try:
        crs = canvas.mapSettings().destinationCrs()
    except Exception:
        crs = None
    return geom, crs


def _scope_pair(mode, polygon, crs):
    if mode == "visible":
        return canvas_scope()
    if mode == "polygon":
        if polygon is None or polygon.isEmpty():
            return None
        return QgsGeometry(polygon), crs
    return None


def _scope_target(layer, scope):
    """把范围换到图层坐标系。换算失败时返回 None，调用方不再裁切。"""
    if scope is None or layer is None:
        return None
    poly, src = scope
    target = QgsGeometry(poly)
    try:
        layer_crs = layer.crs()
    except Exception:
        layer_crs = None
    if (
        layer_crs is not None
        and layer_crs.isValid()
        and src is not None
        and src.isValid()
        and layer_crs != src
    ):
        try:
            transform = QgsCoordinateTransform(src, layer_crs, QgsProject.instance())
            target.transform(transform)
        except Exception:
            return None
    try:
        box = target.boundingBox()
    except Exception:
        return None
    try:
        pad = max(box.width(), box.height(), 1.0) * 1e-9
        box.grow(pad)
    except Exception:
        box = target.boundingBox()
    engine = None
    try:
        engine = QgsGeometry.createGeometryEngine(target.constGet())
        engine.prepareGeometry()
    except Exception:
        engine = None
    return box, engine, target


def layer_scope_state(layer, mode, polygon, crs):
    """None 表示不裁切。'empty' 表示要裁但没有范围。元组是裁切参数。"""
    if mode not in ("visible", "polygon"):
        return None
    pair = _scope_pair(mode, polygon, crs)
    if pair is None:
        return "empty"
    target = _scope_target(layer, pair)
    if target is None:
        return None
    return target


def feature_in_layer_scope(feature, state):
    if state is None:
        return True
    if state == "empty":
        return False
    box, engine, target = state
    geometry = feature.geometry()
    if geometry is None or geometry.isEmpty():
        return False
    try:
        if not box.intersects(geometry.boundingBox()):
            return False
    except Exception:
        return False
    if engine is not None:
        try:
            return bool(engine.intersects(geometry.constGet()))
        except Exception:
            return False
    try:
        return bool(geometry.intersects(target))
    except Exception:
        return False


def iter_layer_features(layer, state):
    if layer is None or state == "empty":
        return []
    request = QgsFeatureRequest()
    if isinstance(state, tuple):
        try:
            request.setFilterRect(state[0])
        except Exception:
            request = QgsFeatureRequest()
    try:
        return layer.getFeatures(request)
    except Exception:
        return []


def _plain_feature_count(layer):
    try:
        count = int(layer.featureCount())
    except Exception:
        return 0
    if count >= 0:
        return count
    try:
        return sum(1 for _feature in layer.getFeatures())
    except Exception:
        return 0


def count_features_in_scope(layer, mode, polygon, crs):
    """How many features this layer would write for one extent mode."""
    if layer is None:
        return 0
    if mode not in ("visible", "polygon"):
        return _plain_feature_count(layer)
    state = layer_scope_state(layer, mode, polygon, crs)
    if state is None:
        return _plain_feature_count(layer)
    if state == "empty":
        return 0
    request = QgsFeatureRequest()
    try:
        request.setFilterRect(state[0])
    except Exception:
        request = QgsFeatureRequest()
    try:
        features = layer.getFeatures(request)
    except Exception:
        return 0
    total = 0
    for feature in features:
        if feature_in_layer_scope(feature, state):
            total += 1
    return total


def transformed_geometry(geom, transform):
    if geom is None or transform is None:
        return geom
    try:
        geom.transform(transform)
    except Exception:
        return None
    return geom


class ExportPolygonTool(QgsMapTool):
    """左键加点，右键或回车结束，Esc 取消。"""

    finished = pyqtSignal(object)

    def __init__(self, canvas):
        super(ExportPolygonTool, self).__init__(canvas)
        self._points = []
        self._done = False
        point = _geom_kind("PointGeometry")
        line = _geom_kind("LineGeometry")
        polygon = _geom_kind("PolygonGeometry")
        self._points_band = QgsRubberBand(canvas, point)
        self._line = QgsRubberBand(canvas, line)
        self._fill = QgsRubberBand(canvas, polygon)
        stroke = QColor(21, 101, 192)
        self._points_band.setColor(stroke)
        self._points_band.setIconSize(10)
        self._points_band.setWidth(2)
        self._line.setColor(stroke)
        self._line.setWidth(2)
        self._fill.setStrokeColor(stroke)
        self._fill.setFillColor(QColor(21, 101, 192, 40))
        self._fill.setWidth(2)

    def canvasPressEvent(self, event):
        if self._done:
            return
        if event.button() == _mouse_button("RightButton"):
            self._finish(len(self._points) >= 3)
            return
        if event.button() != _mouse_button("LeftButton"):
            return
        point = self._map_point(event)
        if point is None:
            return
        self._points.append(point)
        self._redraw(None)

    def canvasMoveEvent(self, event):
        if self._done or not self._points:
            return
        self._redraw(self._map_point(event))

    def keyPressEvent(self, event):
        if self._done:
            return
        if event.key() == _key_code("Key_Escape"):
            self._finish(False)
            return
        if event.key() in (_key_code("Key_Return"), _key_code("Key_Enter")):
            self._finish(len(self._points) >= 3)

    def _map_point(self, event):
        canvas = self.canvas()
        if canvas is None:
            return None
        try:
            return canvas.getCoordinateTransform().toMapCoordinates(event.pos().x(), event.pos().y())
        except Exception:
            return None

    def _redraw(self, ghost):
        self._points_band.reset(_geom_kind("PointGeometry"))
        self._line.reset(_geom_kind("LineGeometry"))
        for point in self._points:
            self._points_band.addPoint(point, False)
            self._line.addPoint(point, False)
        if ghost is not None:
            self._line.addPoint(ghost, False)
        if self._points:
            self._line.addPoint(self._points[0], True)
        else:
            self._line.update()
        self._points_band.update()
        self._fill.reset(_geom_kind("PolygonGeometry"))
        if len(self._points) >= 3:
            for point in self._points:
                self._fill.addPoint(point, False)
            self._fill.addPoint(self._points[0], True)

    def _clear(self):
        self._points_band.reset(_geom_kind("PointGeometry"))
        self._line.reset(_geom_kind("LineGeometry"))
        self._fill.reset(_geom_kind("PolygonGeometry"))

    def _finish(self, ok):
        if self._done:
            return
        self._done = True
        geom = None
        if ok and len(self._points) >= 3:
            ring = list(self._points) + [self._points[0]]
            geom = QgsGeometry.fromPolygonXY([ring])
            if geom is None or geom.isEmpty():
                geom = None
        self._clear()
        self.finished.emit(geom)

    def deactivate(self):
        if not self._done:
            self._done = True
            self._clear()
            self.finished.emit(None)
        else:
            self._clear()
        super(ExportPolygonTool, self).deactivate()
