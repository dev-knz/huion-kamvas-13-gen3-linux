"""Interactive schematic widget for the Huion Kamvas 13 Gen 3 (GS1333)."""

from __future__ import annotations

import math

from PySide6.QtCore import QEvent, QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import (
    QBrush,
    QColor,
    QFont,
    QHelpEvent,
    QMouseEvent,
    QPainter,
    QPaintEvent,
    QPen,
)
from PySide6.QtWidgets import QSizePolicy, QToolTip, QWidget

from .preferences import ThemeName
from .theme import get_palette


class KamvasTabletWidget(QWidget):
    """Clickable Kamvas 13 Gen 3 layout emitting ``control_selected(control_id)``."""

    control_selected = Signal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._selected = "BTN_0"
        self._hovered: str | None = None
        self._tooltips: dict[str, str] = {}
        self._theme: ThemeName = "light"
        self.setMouseTracking(True)
        self.setMinimumSize(420, 260)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

    def sizeHint(self) -> QSize:
        return QSize(470, 290)

    def set_theme(self, theme: ThemeName) -> None:
        self._theme = theme
        self.update()

    def selected_control(self) -> str:
        return self._selected

    def set_selected_control(self, control_id: str) -> None:
        if control_id != self._selected:
            self._selected = control_id
            self.update()

    def set_control_tooltips(self, tooltips: dict[str, str]) -> None:
        self._tooltips = dict(tooltips)

    def _geometry_map(
        self,
    ) -> tuple[QRectF, QRectF, dict[str, QRectF], dict[str, tuple[QPointF, float, float]]]:
        w = max(float(self.width()), 420.0)
        h = max(float(self.height()), 260.0)
        margin = 8.0

        # Maintain a generous landscape proportion centered inside the widget.
        avail_w = w - 2.0 * margin
        avail_h = h - 2.0 * margin
        target_aspect = 16.0 / 9.8
        if avail_w / avail_h > target_aspect:
            body_h = avail_h
            body_w = min(avail_w, body_h * target_aspect)
        else:
            body_w = avail_w
            body_h = min(avail_h, body_w / target_aspect)
        body_x = (w - body_w) / 2.0
        body_y = (h - body_h) / 2.0
        body = QRectF(body_x, body_y, body_w, body_h)

        # Left control strip split into two strictly non-overlapping columns:
        # Column 1: 5 express keys (BTN_0..BTN_4)
        # Column 2: 2 dials (top_dial/BTN_5, bottom_dial/BTN_6)
        strip_w = max(136.0, min(182.0, body.width() * 0.37))
        pad_x = 12.0
        btn_w = max(32.0, min(44.0, strip_w * 0.26))
        col_gap = 14.0
        btn_x = body.left() + pad_x
        dial_col_left = btn_x + btn_w + col_gap
        dial_col_right = body.left() + strip_w - 8.0
        dial_col_w = max(54.0, dial_col_right - dial_col_left)

        screen = QRectF(
            body.left() + strip_w + 10.0,
            body.top() + 14.0,
            max(130.0, body.width() - strip_w - 24.0),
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

        # Two dials centered in Column 2 with clean separation between ring and center button.
        cx = dial_col_left + dial_col_w / 2.0
        dial_outer_r = min(dial_col_w * 0.46, body.height() * 0.155)
        dial_inner_r = dial_outer_r * 0.46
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

    def event(self, event: QEvent) -> bool:
        if event.type() == QEvent.Type.ToolTip and isinstance(event, QHelpEvent):
            hit = self._hit_test(QPointF(event.pos()))
            if hit is not None and hit in self._tooltips:
                QToolTip.showText(event.globalPos(), self._tooltips[hit], self)
            else:
                QToolTip.hideText()
                event.ignore()
            return True
        return super().event(event)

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

    def _fill_color(self, control_id: str, base_hex: str, accent_hex: str) -> QColor:
        if control_id == self._selected:
            return QColor(accent_hex)
        base = QColor(base_hex)
        if control_id == self._hovered:
            return base.darker(108) if self._theme == "light" else base.lighter(128)
        return base

    def paintEvent(self, event: QPaintEvent) -> None:
        del event
        p = get_palette(self._theme)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        body, screen, buttons, dials = self._geometry_map()

        # Tablet chassis
        painter.setPen(QPen(QColor(p.tablet_chassis_border), 2.0))
        painter.setBrush(QBrush(QColor(p.tablet_chassis)))
        painter.drawRoundedRect(body, 14.0, 14.0)

        # Drawing display area
        painter.setPen(QPen(QColor(p.tablet_screen_border), 1.5))
        painter.setBrush(QBrush(QColor(p.tablet_screen)))
        painter.drawRoundedRect(screen, 8.0, 8.0)

        # Wrapped title inside screen (never clips at any window width)
        text_box = screen.adjusted(14.0, 14.0, -14.0, -14.0)
        painter.setPen(QColor(p.tablet_screen_text))
        title_font = QFont(self.font())
        base_pt = max(9, min(11, int(screen.width() / 22)))
        title_font.setPointSize(base_pt)
        title_font.setBold(True)
        painter.setFont(title_font)
        painter.drawText(
            text_box,
            int(Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap),
            "Huion Kamvas 13 Gen 3\n(GS1333)\n\nClick a button or dial ring to edit",
        )

        # Side buttons BTN_0..BTN_4
        small_font = QFont(self.font())
        small_font.setPointSize(max(8, min(9, self.font().pointSize() - 1)))
        small_font.setBold(True)
        painter.setFont(small_font)
        for name, rect in buttons.items():
            selected = name == self._selected
            fill = self._fill_color(name, p.tablet_btn, p.accent)
            border = QColor(p.accent) if selected else QColor(p.tablet_btn_border)
            painter.setPen(QPen(border, 1.8 if selected else 1.4))
            painter.setBrush(QBrush(fill))
            painter.drawRoundedRect(rect, 5.0, 5.0)
            painter.setPen(QColor("#FFFFFF") if selected else QColor(p.tablet_btn_text))
            painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, name.replace("BTN_", "B"))

        # Dials (smooth anti-aliased outer ring + subtle rim dots) and inner center button (B5/B6)
        for dial_name, center_btn, tag in (
            ("top_dial", "BTN_5", "Top Dial"),
            ("bottom_dial", "BTN_6", "Bottom Dial"),
        ):
            center, outer_r, inner_r = dials[dial_name]
            ring_selected = dial_name == self._selected
            ring_fill = self._fill_color(dial_name, p.tablet_ring, p.accent)
            ring_border = QColor(p.accent) if ring_selected else QColor(p.tablet_ring_border)
            painter.setPen(QPen(ring_border, 2.0 if ring_selected else 1.5))
            painter.setBrush(QBrush(ring_fill))
            painter.drawEllipse(center, outer_r, outer_r)

            # Subtle recessed groove circle between outer ring and center button.
            groove_color = QColor("#FFFFFF") if ring_selected else QColor(p.tablet_ring_border)
            groove_color.setAlpha(65 if ring_selected else 45)
            painter.setPen(QPen(groove_color, 1.0))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            groove_r = inner_r + (outer_r - inner_r) * 0.52
            painter.drawEllipse(center, groove_r, groove_r)

            # 8 tiny low-opacity dots near the outer rim to subtly suggest rotation.
            dot_color = QColor("#FFFFFF") if ring_selected else QColor(p.tablet_ring_border)
            dot_color.setAlpha(110 if ring_selected else 75)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QBrush(dot_color))
            dot_orbit = outer_r - 4.0
            if dot_orbit > inner_r + 3.0:
                for step in range(8):
                    angle = step * (math.tau / 8.0)
                    dot_pos = QPointF(
                        center.x() + math.cos(angle) * dot_orbit,
                        center.y() + math.sin(angle) * dot_orbit,
                    )
                    painter.drawEllipse(dot_pos, 1.1, 1.1)

            center_selected = center_btn == self._selected
            center_fill = self._fill_color(center_btn, p.tablet_center, p.accent)
            center_border = (
                QColor(p.accent) if center_selected else QColor(p.tablet_center_border)
            )
            painter.setPen(QPen(center_border, 1.8 if center_selected else 1.4))
            painter.setBrush(QBrush(center_fill))
            painter.drawEllipse(center, inner_r, inner_r)

            painter.setPen(
                QColor("#FFFFFF") if center_selected else QColor(p.tablet_btn_text)
            )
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

            label_font = QFont(self.font())
            label_font.setPointSize(max(7, min(8, self.font().pointSize() - 2)))
            painter.setFont(label_font)
            label_rect = QRectF(
                center.x() - outer_r - 12.0,
                center.y() + outer_r + 4.0,
                (outer_r + 12.0) * 2.0,
                15.0,
            )
            painter.setPen(QColor(p.tablet_label))
            painter.drawText(label_rect, Qt.AlignmentFlag.AlignCenter, tag)
            painter.setFont(small_font)
