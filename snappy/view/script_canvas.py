"""Zoomable Fluent canvas for a script's triggers and execution order."""

from math import floor

from PySide6.QtCore import QLineF, QPoint, QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QBrush, QColor, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QGraphicsProxyWidget,
    QGraphicsScene,
    QGraphicsView,
    QVBoxLayout,
)
from qfluentwidgets import CaptionLabel, FluentIcon, IconWidget, SimpleCardWidget, SubtitleLabel

from snappy.application.i18n import tr
from snappy.application.palette import AppColor


class ScriptCanvas(QGraphicsView):
    """Render a derived flow and let users pan, zoom, and reorder within each lane."""

    node_selected = Signal(str)
    node_activated = Signal(str)
    node_menu_requested = Signal(str, QPoint)
    nodes_reordered = Signal(str, str)

    def __init__(self, parent):
        super().__init__(parent)
        self.setScene(QGraphicsScene(self))
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setRenderHint(QPainter.RenderHint.Antialiasing)
        self.setTransformationAnchor(QGraphicsView.ViewportAnchor.AnchorUnderMouse)
        self.setResizeAnchor(QGraphicsView.ViewportAnchor.AnchorViewCenter)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setCursor(Qt.CursorShape.OpenHandCursor)
        self.setMinimumWidth(300)
        self.cards = {}
        self._lanes = {}
        self._pan_at = None
        self._drag = None
        self._dragging = False
        self._initial_center = QPointF()
        self._center_pending = True
        self._has_nodes = False

    def set_flow(self, triggers, actions):
        self._drag = self._pan_at = None
        self._dragging = False
        self.setCursor(Qt.CursorShape.OpenHandCursor)
        previous_center = self.mapToScene(self.viewport().rect().center())
        has_nodes = bool(triggers or actions)
        if has_nodes != self._has_nodes:
            self._center_pending = True
        self._has_nodes = has_nodes
        # A menu action can rebuild the flow while its card is handling a signal.
        for item in self.scene().items():
            self.scene().removeItem(item)
            if isinstance(item, QGraphicsProxyWidget):
                item.deleteLater()
        self.cards.clear()
        self._lanes.clear()

        if not has_nodes:
            self._add_widget(self._placeholder(), 0, -94, 390)
            self._initial_center = QPointF()
        else:
            start = SimpleCardWidget()
            start.setBorderRadius(20)
            header = QVBoxLayout(start)
            header.setContentsMargins(12, 8, 12, 8)
            title = SubtitleLabel(tr("Starts"), start)
            title.setAlignment(Qt.AlignmentFlag.AlignCenter)
            header.addWidget(title)
            root = self._add_widget(start, 0, 0, 124)
            root_end = root.sceneBoundingRect().bottom()

            trigger_bottoms = []
            action_top = root_end + 72
            for index, (identity, card) in enumerate(triggers):
                x = (index - (len(triggers) - 1) / 2) * 332
                item = self._add_node(identity, card, x, root_end + 54, 300, "trigger")
                self._connect(QPointF(0, root_end), QPointF(x, item.y()))
                trigger_bottoms.append(QPointF(x, item.sceneBoundingRect().bottom()))
            if trigger_bottoms:
                action_top = max(point.y() for point in trigger_bottoms) + 60

            previous = QPointF(0, root_end)
            for index, (identity, card) in enumerate(actions):
                item = self._add_node(identity, card, 0, action_top, 406, "action")
                destination = QPointF(0, item.y())
                if index == 0 and trigger_bottoms:
                    junction = QPointF(0, destination.y() - 24)
                    for origin in trigger_bottoms:
                        self._connect(origin, junction, arrow=False)
                    self._connect(junction, destination)
                else:
                    self._connect(previous, destination)
                previous = QPointF(0, item.sceneBoundingRect().bottom())
                action_top = previous.y() + 46
            self._initial_center = QPointF(0, 0)

        self.setSceneRect(self.scene().itemsBoundingRect().adjusted(-1300, -1000, 1300, 1000))
        if self._center_pending and self.isVisible():
            self._center_flow()
        elif not self._center_pending:
            self.centerOn(previous_center)

    def _center_flow(self):
        center = self._initial_center
        if self._has_nodes:
            center += QPointF(0, self.viewport().height() / (2 * self.transform().m11()) - 48)
        self.centerOn(center)
        self._center_pending = False

    def showEvent(self, event):
        super().showEvent(event)
        if self._center_pending:
            self._center_flow()

    def _placeholder(self):
        widget = SimpleCardWidget()
        layout = QVBoxLayout(widget)
        layout.setContentsMargins(24, 22, 24, 22)
        layout.setSpacing(12)
        glyph = IconWidget(FluentIcon.CODE.icon(color=AppColor.SCRIPT_TEAL.color()), widget)
        glyph.setFixedSize(40, 40)
        layout.addWidget(glyph, alignment=Qt.AlignmentFlag.AlignHCenter)
        title = SubtitleLabel(tr("Build your script"), widget)
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(title)
        instructions = CaptionLabel(
            tr("Use Add trigger to choose how the script starts.")
            + "\n"
            + tr("Use Add action to build its steps."),
            widget,
        )
        instructions.setWordWrap(True)
        instructions.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(instructions)
        return widget

    def _add_widget(self, widget, x, y, width):
        # A top-level widget embedded in a scene otherwise paints the native
        # window palette behind the translucent Fluent card.
        widget.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        widget.setFixedWidth(width)
        widget.adjustSize()
        item = self.scene().addWidget(widget)
        item.setPos(x - width / 2, y)
        item.setZValue(1)
        return item

    def _add_node(self, identity, card, x, y, width, lane):
        item = self._add_widget(card, x, y, width)
        self.cards[identity] = item
        self._lanes[identity] = lane
        item.setData(0, identity)
        return item

    def _connect(self, start, end, *, arrow=True):
        color = AppColor.SCRIPT_NEUTRAL.color()
        pen = QPen(color, 1.4)
        mid_y = (start.y() + end.y()) / 2
        corners = (start, QPointF(start.x(), mid_y), QPointF(end.x(), mid_y), end)
        for left, right in zip(corners, corners[1:]):
            if left != right:
                self.scene().addLine(QLineF(left, right), pen)
        if arrow:
            tip = end - QPointF(0, 2)
            polygon = QPolygonF([tip, tip + QPointF(-4, -7), tip + QPointF(4, -7)])
            self.scene().addPolygon(polygon, QPen(Qt.PenStyle.NoPen), QBrush(color))

    def drawBackground(self, painter, rect: QRectF):
        painter.fillRect(rect, AppColor.DOCUMENT_BACKGROUND.color())
        color = QColor(AppColor.SCRIPT_NEUTRAL.color())
        color.setAlpha(78)
        pen = QPen(color, 1.5)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        painter.setPen(pen)
        step = 22
        left = floor(rect.left() / step) * step
        top = floor(rect.top() / step) * step
        for y in range(top, int(rect.bottom()) + 1, step):
            for x in range(left, int(rect.right()) + 1, step):
                painter.drawPoint(x, y)

    def wheelEvent(self, event):
        delta = event.angleDelta().y() or event.pixelDelta().y()
        if delta:
            current = self.transform().m11()
            target = max(0.35, min(2.5, current * 1.15 ** (delta / 120)))
            self.scale(target / current, target / current)
        event.accept()

    def mousePressEvent(self, event):
        if event.button() in (Qt.MouseButton.LeftButton, Qt.MouseButton.MiddleButton):
            pos = event.position().toPoint()
            if event.button() == Qt.MouseButton.LeftButton:
                item = self._node_at(pos)
                if item is not None:
                    self._drag = (item.data(0), pos, item.pos())
                    event.accept()
                    return
            self._pan_at = pos
            self.setCursor(Qt.CursorShape.ClosedHandCursor)
            event.accept()
            return
        super().mousePressEvent(event)

    def _node_at(self, position):
        item = self.itemAt(position)
        if isinstance(item, QGraphicsProxyWidget) and item.data(0):
            return item
        return None

    def mouseDoubleClickEvent(self, event):
        item = self._node_at(event.position().toPoint())
        if event.button() == Qt.MouseButton.LeftButton and item is not None:
            self._drag = None
            self.node_activated.emit(item.data(0))
            event.accept()
            return
        super().mouseDoubleClickEvent(event)

    def mouseMoveEvent(self, event):
        pos = event.position().toPoint()
        if self._pan_at is not None:
            delta = pos - self._pan_at
            self._pan_at = pos
            for bar, distance in (
                (self.horizontalScrollBar(), delta.x()),
                (self.verticalScrollBar(), delta.y()),
            ):
                bar.setValue(bar.value() - distance)
            event.accept()
            return
        if self._drag is not None:
            identity, origin, item_pos = self._drag
            if (pos - origin).manhattanLength() >= QApplication.startDragDistance():
                self._dragging = True
            if self._dragging:
                item = self.cards[identity]
                item.setZValue(2)
                item.setOpacity(0.72)
                item.setPos(item_pos + self.mapToScene(pos) - self.mapToScene(origin))
                self.setCursor(Qt.CursorShape.ClosedHandCursor)
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.RightButton:
            item = self._node_at(event.position().toPoint())
            if item is not None:
                self.node_menu_requested.emit(item.data(0), event.globalPosition().toPoint())
                event.accept()
                return
        if self._pan_at is not None:
            self._pan_at = None
            self.setCursor(Qt.CursorShape.OpenHandCursor)
            event.accept()
            return
        if self._drag is not None:
            identity, _, origin = self._drag
            self._drag = None
            item = self.cards[identity]
            moved, self._dragging = self._dragging, False
            item.setPos(origin)
            item.setZValue(1)
            item.setOpacity(1)
            self.setCursor(Qt.CursorShape.OpenHandCursor)
            if moved:
                point = self.mapToScene(event.position().toPoint())
                for target, candidate in self.cards.items():
                    if (
                        target != identity
                        and self._lanes[target] == self._lanes[identity]
                        and candidate.sceneBoundingRect().contains(point)
                    ):
                        self.nodes_reordered.emit(identity, target)
                        break
            else:
                self.node_selected.emit(identity)
            event.accept()
            return
        super().mouseReleaseEvent(event)
