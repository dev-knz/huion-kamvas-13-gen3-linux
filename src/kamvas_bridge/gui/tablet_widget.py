"""Hardware-inspired interactive schematic for the Huion Kamvas 13 Gen 3 (GS1333)."""

from __future__ import annotations

import math

from PySide6.QtCore import QEvent, QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import (
    QBrush,
    QColor,
    QFont,
    QHelpEvent,
    QLinearGradient,
    QMouseEvent,
    QPainter,
    QPainterPath,
    QPaintEvent,
    QPen,
)
from PySide6.QtWidgets import QSizePolicy, QToolTip, QWidget

from .preferences import ThemeName
from .theme import get_palette


class KamvasTabletWidget(QWidget):
    """Clickable Kamvas 13 Gen 3 hardware illustration emitting ``control_selected``."""

    control_selected = Signal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._selected = "BTN_0"
        self._hovered: str | None = None
        self._tooltips: dict[str, str] = {}
        self._theme: ThemeName = "light"
        self.setMouseTracking(True)
        self.setMinimumSize(420, 250)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

    def sizeHint(self) -> QSize:
        return QSize(470, 285)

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
        h = max(float(self.height()), 250.0)
        margin = 8.0

        # Maintain a landscape Kamvas 13 proportion centered inside the widget.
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
        # Column 1: 5 tactile express keys (BTN_0..BTN_4)
        # Column 2: 2 concentric dials (top_dial/BTN_5, bottom_dial/BTN_6)
        strip_w = max(136.0, min(180.0, body.width() * 0.36))
        pad_x = 13.0
        btn_w = max(30.0, min(42.0, strip_w * 0.25))
        col_gap = 15.0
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

        # 5 tactile side buttons evenly spaced vertically in Column 1.
        usable_h = body.height() - 36.0
        gap = 8.0
        btn_h = max(20.0, (usable_h - gap * 4.0) / 5.0)
        start_y = body.top() + 18.0
        buttons: dict[str, QRectF] = {}
        for index in range(5):
            y = start_y + index * (btn_h + gap)
            buttons[f"BTN_{index}"] = QRectF(btn_x, y, btn_w, btn_h)

        # Two concentric dials centered in Column 2.
        cx = dial_col_left + dial_col_w / 2.0
        dial_outer_r = min(dial_col_w * 0.45, body.height() * 0.155)
        dial_inner_r = dial_outer_r * 0.46
        top_center = QPointF(cx, body.top() + body.height() * 0.28)
        bottom_center = QPointF(cx, body.top() + body.height() * 0.72)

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
            return base.lighter(124)
        return base

    def paintEvent(self, event: QPaintEvent) -> None:
        del event
        p = get_palette(self._theme)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        body, screen, buttons, dials = self._geometry_map()

        # Subtle hardware chassis with matte aluminum/graphite vertical gradient
        chassis_grad = QLinearGradient(body.topLeft(), body.bottomLeft())
        chassis_grad.setColorAt(0.0, QColor(p.tablet_chassis_top))
        chassis_grad.setColorAt(1.0, QColor(p.tablet_chassis_bottom))
        painter.setPen(QPen(QColor(p.tablet_chassis_border), 1.6))
        painter.setBrush(QBrush(chassis_grad))
        painter.drawRoundedRect(body, 14.0, 14.0)

        # Thin inner bezel + matte laminated glass display
        bezel = screen.adjusted(-2.5, -2.5, 2.5, 2.5)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QBrush(QColor(p.tablet_bezel)))
        painter.drawRoundedRect(bezel, 8.0, 8.0)

        glass_grad = QLinearGradient(screen.topLeft(), screen.bottomRight())
        glass_grad.setColorAt(0.0, QColor(p.tablet_glass_top))
        glass_grad.setColorAt(1.0, QColor(p.tablet_glass_bottom))
        painter.setBrush(QBrush(glass_grad))
        painter.drawRoundedRect(screen, 6.0, 6.0)

        # Barely perceptible diagonal matte-glass sheen
        painter.save()
        clip_path = QPainterPath()
        clip_path.addRoundedRect(screen, 6.0, 6.0)
        painter.setClipPath(clip_path)
        sheen = QPainterPath()
        sheen.moveTo(screen.left() + screen.width() * 0.12, screen.top())
        sheen.lineTo(screen.left() + screen.width() * 0.56, screen.top())
        sheen.lineTo(screen.left() + screen.width() * 0.24, screen.bottom())
        sheen.lineTo(screen.left() - screen.width() * 0.14, screen.bottom())
        sheen.closeSubpath()
        painter.setBrush(QBrush(QColor(255, 255, 255, 7)))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawPath(sheen)
        painter.restore()

        # Subtle hardware model engraving in the bottom-right corner of the bezel
        engrave_font = QFont(self.font())
        engrave_font.setPointSize(7)
        engrave_font.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 1.2)
        painter.setFont(engrave_font)
        painter.setPen(QColor(255, 255, 255, 60))
        painter.drawText(
            screen.adjusted(0.0, 0.0, -10.0, -7.0),
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignBottom,
            "GS1333",
        )

        # Tactile side buttons BTN_0..BTN_4
        small_font = QFont(self.font())
        small_font.setPointSize(8)
        small_font.setBold(True)
        painter.setFont(small_font)
        for name, rect in buttons.items():
            selected = name == self._selected
            fill = self._fill_color(name, p.tablet_btn, p.accent)
            border = QColor(p.accent) if selected else QColor(p.tablet_btn_border)
            painter.setPen(QPen(border, 1.6 if selected else 1.2))
            painter.setBrush(QBrush(fill))
            painter.drawRoundedRect(rect, 5.0, 5.0)
            painter.setPen(
                QColor(p.accent_text) if selected else QColor(p.tablet_btn_text)
            )
            painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, name.replace("BTN_", "B"))

        # Concentric dials (smooth outer ring + subtle rim dots) and center button (B5/B6)
        for dial_name, center_btn in (("top_dial", "BTN_5"), ("bottom_dial", "BTN_6")):
            center, outer_r, inner_r = dials[dial_name]
            ring_selected = dial_name == self._selected
            ring_fill = self._fill_color(dial_name, p.tablet_ring, p.accent)
            ring_border = QColor(p.accent) if ring_selected else QColor(p.tablet_ring_border)
            painter.setPen(QPen(ring_border, 1.8 if ring_selected else 1.4))
            painter.setBrush(QBrush(ring_fill))
            painter.drawEllipse(center, outer_r, outer_r)

            groove_color = QColor(p.accent_text) if ring_selected else QColor("#FFFFFF")
            groove_color.setAlpha(55 if ring_selected else 28)
            painter.setPen(QPen(groove_color, 1.0))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            groove_r = inner_r + (outer_r - inner_r) * 0.52
            painter.drawEllipse(center, groove_r, groove_r)

            dot_color = QColor(p.accent_text) if ring_selected else QColor("#FFFFFF")
            dot_color.setAlpha(110 if ring_selected else 55)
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
                    painter.drawEllipse(dot_pos, 1.0, 1.0)

            center_selected = center_btn == self._selected
            center_fill = self._fill_color(center_btn, p.tablet_center, p.accent)
            center_border = (
                QColor(p.accent) if center_selected else QColor(p.tablet_center_border)
            )
            painter.setPen(QPen(center_border, 1.8 if center_selected else 1.3))
            painter.setBrush(QBrush(center_fill))
            painter.drawEllipse(center, inner_r, inner_r)

            painter.setPen(
                QColor(p.accent_text) if center_selected else QColor(p.tablet_btn_text)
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
