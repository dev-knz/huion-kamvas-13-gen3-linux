"""Interactive schematic widget for the Huion Kamvas 13 Gen 3 (GS1333)."""

from __future__ import annotations

import math

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QBrush, QColor, QFont, QMouseEvent, QPainter, QPaintEvent, QPen
from PySide6.QtWidgets import QSizePolicy, QWidget


class KamvasTabletWidget(QWidget):
    """Clickable Kamvas 13 Gen 3 layout emitting ``control_selected(control_id)``."""

    control_selected = Signal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._selected = "BTN_0"
        self._hovered: str | None = None
        self._labels: dict[str, str] = {}
        self.setMouseTracking(True)
        self.setMinimumSize(400, 260)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

    def sizeHint(self) -> QSize:
        return QSize(450, 300)

    def selected_control(self) -> str:
        return self._selected

    def set_selected_control(self, control_id: str) -> None:
        if control_id != self._selected:
            self._selected = control_id
            self.update()

    def set_control_labels(self, labels: dict[str, str]) -> None:
        self._labels = dict(labels)
        self.update()

    def _geometry_map(
        self,
    ) -> tuple[QRectF, QRectF, dict[str, QRectF], dict[str, tuple[QPointF, float, float]]]:
        w = max(float(self.width()), 400.0)
        h = max(float(self.height()), 260.0)
        margin = 12.0

        # Maintain a landscape tablet proportion centered vertically inside the widget.
        avail_w = w - 2.0 * margin
        avail_h = h - 2.0 * margin
        target_aspect = 16.0 / 10.0
        if avail_w / avail_h > target_aspect:
            body_h = avail_h
            body_w = min(avail_w, body_h * target_aspect)
        else:
            body_w = avail_w
            body_h = min(avail_h, body_w / target_aspect)
        body_x = (w - body_w) / 2.0
        body_y = (h - body_h) / 2.0
        body = QRectF(body_x, body_y, body_w, body_h)

        # Left control strip split into two non-overlapping columns:
        # Column 1: 5 express keys (BTN_0..BTN_4)
        # Column 2: 2 dials (top_dial/BTN_5, bottom_dial/BTN_6)
        strip_w = max(126.0, min(168.0, body.width() * 0.36))
        pad_x = 12.0
        btn_w = max(30.0, min(42.0, strip_w * 0.27))
        col_gap = 14.0
        btn_x = body.left() + pad_x
        dial_col_left = btn_x + btn_w + col_gap
        dial_col_right = body.left() + strip_w - 8.0
        dial_col_w = max(48.0, dial_col_right - dial_col_left)

        screen = QRectF(
            body.left() + strip_w + 10.0,
            body.top() + 14.0,
            max(120.0, body.width() - strip_w - 24.0),
            body.height() - 28.0,
        )

        # 5 express keys evenly spaced vertically in Column 1.
        usable_h = body.height() - 32.0
        gap = 8.0
        btn_h = max(20.0, (usable_h - gap * 4.0) / 5.0)
        start_y = body.top() + 16.0
        buttons: dict[str, QRectF] = {}
        for index in range(5):
            y = start_y + index * (btn_h + gap)
            buttons[f"BTN_{index}"] = QRectF(btn_x, y, btn_w, btn_h)

        # Two dials centered in Column 2 with guaranteed clearance from buttons and labels.
        cx = dial_col_left + dial_col_w / 2.0
        dial_outer_r = min(dial_col_w * 0.45, body.height() * 0.145)
        dial_inner_r = dial_outer_r * 0.50
        top_center = QPointF(cx, body.top() + body.height() * 0.27)
        bottom_center = QPointF(cx, body.top() + body.height() * 0.70)

        dials: dict[str, tuple[QPointF, float, float]] = {
            "top_dial": (top_center, dial_outer_r, dial_inner_r),
            "bottom_dial": (bottom_center, dial_outer_r, dial_inner_r),
        }
        return body, screen, buttons, dials

    def _hit_test(self, pos: QPointF) -> str | None:
        _, _, buttons, dials = self._geometry_map()

        for dial_name, center_btn in (("top_dial", "BTN_5"), ("bottom_dial", "BTN_6")):
            center, outer_r, inner_r = dials[dial_name]
            dist = math.hypot(pos.x() - center.x(), pos.y() - center.y())
            if dist <= inner_r:
                return center_btn
            if dist <= outer_r:
                return dial_name

        for name, rect in buttons.items():
            if rect.contains(pos):
                return name
        return None

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        hit = self._hit_test(event.position())
        if hit != self._hovered:
            self._hovered = hit
            self.setCursor(
                Qt.CursorShape.PointingHandCursor
                if hit is not None
                else Qt.CursorShape.ArrowCursor
            )
            self.update()
        super().mouseMoveEvent(event)

    def leaveEvent(self, event: object) -> None:
        if self._hovered is not None:
            self._hovered = None
            self.setCursor(Qt.CursorShape.ArrowCursor)
            self.update()
        super().leaveEvent(event)  # type: ignore[arg-type]

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            hit = self._hit_test(event.position())
            if hit is not None:
                self._selected = hit
                self.update()
                self.control_selected.emit(hit)
                return
        super().mousePressEvent(event)

    def _fill_color(self, control_id: str, base: QColor) -> QColor:
        if control_id == self._selected:
            return QColor("#2b7de9")
        if control_id == self._hovered:
            return base.lighter(135)
        return base

    def paintEvent(self, event: QPaintEvent) -> None:
        del event
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        body, screen, buttons, dials = self._geometry_map()

        # Tablet chassis
        painter.setPen(QPen(QColor("#4a4f58"), 2.0))
        painter.setBrush(QBrush(QColor("#1f2329")))
        painter.drawRoundedRect(body, 14.0, 14.0)

        # Drawing display area
        painter.setPen(QPen(QColor("#383e47"), 1.5))
        painter.setBrush(QBrush(QColor("#14171c")))
        painter.drawRoundedRect(screen, 6.0, 6.0)

        # Wrapped title inside screen (never clips at any window width)
        text_box = screen.adjusted(14.0, 14.0, -14.0, -14.0)
        painter.setPen(QColor("#9aa5b5"))
        title_font = QFont(self.font())
        base_pt = max(8, min(10, int(screen.width() / 22)))
        title_font.setPointSize(base_pt)
        title_font.setBold(True)
        painter.setFont(title_font)
        painter.drawText(
            text_box,
            int(Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap),
            "Huion Kamvas 13 Gen 3\n(GS1333)\n\nClick a button or dial to edit",
        )

        # Side buttons BTN_0..BTN_4
        small_font = QFont(self.font())
        small_font.setPointSize(max(7, min(9, self.font().pointSize() - 1)))
        painter.setFont(small_font)
        for name, rect in buttons.items():
            fill = self._fill_color(name, QColor("#323842"))
            border = QColor("#8cc0ff") if name == self._selected else QColor("#555d6b")
            painter.setPen(QPen(border, 1.5))
            painter.setBrush(QBrush(fill))
            painter.drawRoundedRect(rect, 5.0, 5.0)
            painter.setPen(QColor("#eef2f7"))
            short_label = name.replace("BTN_", "B")
            painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, short_label)

        # Dials + center buttons (BTN_5 top, BTN_6 bottom)
        for dial_name, center_btn, tag in (
            ("top_dial", "BTN_5", "Top"),
            ("bottom_dial", "BTN_6", "Bot"),
        ):
            center, outer_r, inner_r = dials[dial_name]
            dial_fill = self._fill_color(dial_name, QColor("#2c323b"))
            dial_border = (
                QColor("#8cc0ff") if dial_name == self._selected else QColor("#677182")
            )
            painter.setPen(QPen(dial_border, 2.0))
            painter.setBrush(QBrush(dial_fill))
            painter.drawEllipse(center, outer_r, outer_r)

            center_fill = self._fill_color(center_btn, QColor("#404854"))
            center_border = (
                QColor("#8cc0ff") if center_btn == self._selected else QColor("#7c8799")
            )
            painter.setPen(QPen(center_border, 1.5))
            painter.setBrush(QBrush(center_fill))
            painter.drawEllipse(center, inner_r, inner_r)

            painter.setPen(QColor("#eef2f7"))
            center_rect = QRectF(
                center.x() - inner_r,
                center.y() - inner_r,
                inner_r * 2.0,
                inner_r * 2.0,
            )
            painter.drawText(
                center_rect,
                Qt.AlignmentFlag.AlignCenter,
                center_btn.replace("BTN_", "B"),
            )

            label_rect = QRectF(
                center.x() - outer_r - 6.0,
                center.y() + outer_r + 3.0,
                (outer_r + 6.0) * 2.0,
                16.0,
            )
            painter.setPen(QColor("#b6c0cf"))
            painter.drawText(label_rect, Qt.AlignmentFlag.AlignCenter, tag)
