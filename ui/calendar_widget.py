"""ui/calendar_widget.py — 阅读时长月历热力图与 KPI 卡片组件。"""

from __future__ import annotations

from typing import Dict, Optional

from PyQt6.QtCore import QDate, QRect, Qt
from PyQt6.QtGui import QColor, QFont, QPainter, QPen
from PyQt6.QtWidgets import QCalendarWidget, QFrame, QLabel, QVBoxLayout


class HeatmapCalendarWidget(QCalendarWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.daily_totals_sec: Dict[str, int] = {}
        self.setGridVisible(True)
        self.setVerticalHeaderFormat(QCalendarWidget.VerticalHeaderFormat.NoVerticalHeader)
        self.setMinimumWidth(330)
        self.setMinimumHeight(285)

    def set_daily_totals(self, data: Dict[str, int]) -> None:
        self.daily_totals_sec = dict(data)
        self.updateCells()

    @staticmethod
    def _heat_color(minutes: int) -> Optional[QColor]:
        if minutes <= 0:
            return None
        if minutes < 30:
            return QColor("#D8F3DC")
        if minutes < 60:
            return QColor("#95D5B2")
        if minutes < 120:
            return QColor("#52B788")
        return QColor("#2D6A4F")

    def paintCell(self, painter: QPainter, rect: QRect, qdate: QDate) -> None:
        painter.save()
        mins = int(round(self.daily_totals_sec.get(qdate.toString("yyyy-MM-dd"), 0) / 60))
        in_month = qdate.month() == self.monthShown()
        is_selected = qdate == self.selectedDate()
        is_today = qdate == QDate.currentDate()

        bg = self._heat_color(mins)
        if bg is not None:
            if not in_month:
                bg = QColor(bg)
                bg.setAlpha(90)
            painter.fillRect(rect.adjusted(2, 2, -2, -2), bg)
        else:
            painter.fillRect(
                rect.adjusted(1, 1, -1, -1),
                QColor("#FFFFFF") if in_month else QColor("#F5F6F8"),
            )

        if is_selected:
            painter.setPen(QPen(QColor("#1B4332"), 2))
            painter.drawRect(rect.adjusted(2, 2, -2, -2))
        elif is_today:
            painter.setPen(QPen(QColor("#2563EB"), 1.5))
            painter.drawRect(rect.adjusted(2, 2, -2, -2))

        painter.setPen(
            QColor("#FFFFFF")
            if (mins >= 120 and in_month)
            else (QColor("#1F2937") if in_month else QColor("#9CA3AF"))
        )
        day_font = QFont(self.font())
        day_font.setBold(is_today or is_selected)
        painter.setFont(day_font)
        painter.drawText(
            rect.adjusted(4, 3, -4, -14),
            Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft,
            str(qdate.day()),
        )

        if mins > 0:
            sub_font = QFont(self.font())
            sub_font.setPointSize(7)
            painter.setFont(sub_font)
            painter.drawText(
                rect.adjusted(2, 12, -3, -2),
                Qt.AlignmentFlag.AlignBottom | Qt.AlignmentFlag.AlignRight,
                f"{mins}m" if mins < 60 else f"{mins / 60:.1f}h",
            )
        painter.restore()


class StatCard(QFrame):
    def __init__(self, title: str, parent=None):
        super().__init__(parent)
        self.setFrameShape(QFrame.Shape.StyledPanel)
        self.setStyleSheet(
            "QFrame { background-color: #FFFFFF; border: 1px solid #E5E7EB; border-radius: 8px; padding: 8px 12px; }"
        )
        layout = QVBoxLayout(self)
        layout.setContentsMargins(6, 4, 6, 4)
        layout.setSpacing(2)

        self.lbl_title = QLabel(title)
        self.lbl_title.setStyleSheet("color: #6B7280; font-size: 12px; border: none;")
        self.lbl_val = QLabel("0")
        self.lbl_val.setStyleSheet("color: #111827; font-size: 19px; font-weight: bold; border: none;")
        self.lbl_sub = QLabel("")
        self.lbl_sub.setStyleSheet("color: #6B7280; font-size: 11px; border: none;")

        layout.addWidget(self.lbl_title)
        layout.addWidget(self.lbl_val)
        layout.addWidget(self.lbl_sub)

    def set_data(self, val: str, sub: str = "") -> None:
        self.lbl_val.setText(val)
        self.lbl_sub.setText(sub)
        self.lbl_sub.setVisible(bool(sub))
