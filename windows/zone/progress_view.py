"""Daily balance and week navigation; no polling while controls are hidden."""
from datetime import date, timedelta
import time

from PySide6.QtCore import Qt, QRectF
from PySide6.QtGui import QColor, QPainter, QPen, QFontMetricsF
from PySide6.QtWidgets import QWidget, QVBoxLayout, QHBoxLayout, QBoxLayout, QLabel, QPushButton, QFrame

# Dates and weeks come from the store so they share its injected local zone.
from .i18n import t, number, date_text, bind_text, current_catalog

FOREST = "#203f32"
MUTED = "#5b7062"
COLORS = ["#408d66", "#c9851b", "#c8493d"]


def hour_text(hour):
    language = current_catalog().language
    if language == "en":
        return f"{12 if hour % 12 == 0 else hour % 12} {'AM' if hour < 12 else 'PM'}"
    from PySide6.QtCore import QLocale, QTime
    return QLocale(language).toString(QTime(hour % 24, 0), QLocale.FormatType.ShortFormat)


def pattern_text(pattern):
    hour, tracked, untracked = pattern
    return (t("More reminders around {hour}.", hour=hour_text(hour)) + "  " +
            t("{tracked} tracked · {untracked} of camera time untracked", tracked=duration(tracked),
              untracked=t("{value}%", value=number(round(untracked*100)))))


def duration(seconds):
    if 0 < seconds < 1:
        return t("<1s")
    seconds = int(max(0, seconds))
    if seconds < 60:
        return t("{value}s", value=number(seconds))
    if seconds < 3600:
        minutes, remainder = divmod(seconds, 60)
        return t("{minutes}m {seconds}s", minutes=number(minutes), seconds=number(remainder)) if remainder else t("{value}m", value=number(minutes))
    hours, minutes = seconds//3600, seconds%3600//60
    return t("{hours}h {minutes}m", hours=number(hours), minutes=number(minutes)) if minutes else t("{value}h", value=number(hours))


class BalanceRing(QWidget):
    def __init__(self):
        super().__init__()
        self.day = None
        self.setFixedSize(170, 170)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        box = QRectF(15, 15, 140, 140)
        p.setPen(QPen(QColor("#e2e7df"), 13))
        p.drawEllipse(box)
        day = self.day
        total = day.tracked_seconds if day else 0
        angle = 90*16
        if total:
            for seconds, color in zip([day.green_seconds, day.yellow_seconds, day.red_seconds], COLORS):
                arc = seconds/total*360*16
                p.setPen(QPen(QColor(color), 13))
                p.drawArc(box, round(angle), -round(arc))
                angle -= arc
        p.setPen(QColor(FOREST))
        font = p.font()
        font.setPointSize(24)
        label = duration(total) if total else "—"
        while font.pointSize() > 9 and QFontMetricsF(font).horizontalAdvance(label) > 120:
            font.setPointSize(font.pointSize() - 1)
        p.setFont(font)
        p.drawText(QRectF(25, 55, 120, 40), Qt.AlignmentFlag.AlignCenter, label)
        font.setPointSize(10)
        p.setFont(font)
        p.setPen(QColor(MUTED))
        p.drawText(QRectF(20, 96, 130, 24), Qt.AlignmentFlag.AlignCenter, t("tracked"))


class ProgressPage(QWidget):
    def __init__(self, store, learner=None):
        super().__init__()
        self.store = store
        self.learner = learner
        self.offset = 0
        self.selected = None
        layout = QVBoxLayout(self)
        layout.setContentsMargins(32, 12, 32, 18)
        layout.setSpacing(16)
        head = QHBoxLayout()
        titles = QVBoxLayout()
        heading = bind_text(QLabel(), "Progress")
        heading.setObjectName("heading")
        titles.addWidget(heading)
        self.date_label = QLabel(t("Today"))
        titles.addWidget(self.date_label)
        head.addLayout(titles)
        head.addStretch()
        numbers = QVBoxLayout()
        self.score = QLabel(t("— / 100"))
        self.score.setObjectName("score")
        self.score.setStyleSheet("font-size: 42px; font-weight: 500;")
        numbers.addWidget(self.score, alignment=Qt.AlignmentFlag.AlignRight)
        numbers.addWidget(bind_text(QLabel(), "Daily score"), alignment=Qt.AlignmentFlag.AlignRight)
        head.addLayout(numbers)
        layout.addLayout(head)
        panel = QFrame()
        panel.setObjectName("chartPanel")
        balance = QHBoxLayout(panel)
        balance.setContentsMargins(24, 14, 24, 14)
        balance.setSpacing(36)
        balance.addStretch()
        self.ring = BalanceRing()
        balance.addWidget(self.ring)
        panel.setMinimumHeight(self.ring.height() + 28)
        rows = QVBoxLayout()
        rows.setSpacing(18)
        self.rows = []
        for label, color in zip(["Green", "Yellow", "Red"], COLORS):
            row = QHBoxLayout()
            row.setSpacing(14)
            name = bind_text(QLabel(), label)
            name.setStyleSheet(f"color: {color}; font-weight: 600;")
            name.setMinimumWidth(66)
            row.addWidget(name)
            minutes = QLabel("—")
            minutes.setMinimumWidth(80)
            row.addWidget(minutes)
            percent = QLabel("—")
            percent.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            percent.setMinimumWidth(44)
            row.addWidget(percent)
            rows.addLayout(row)
            self.rows.append((minutes, percent))
        balance.addLayout(rows)
        balance.addStretch()
        layout.addWidget(panel)
        weeks = QHBoxLayout()
        previous = bind_text(QPushButton(), "Previous week")
        previous.clicked.connect(lambda: self.move_week(-1))
        weeks.addWidget(previous)
        self.week_label = QLabel()
        weeks.addWidget(self.week_label)
        self.next = bind_text(QPushButton(), "Next week")
        self.next.clicked.connect(lambda: self.move_week(1))
        weeks.addWidget(self.next)
        weeks.addStretch()
        self.today = bind_text(QPushButton(), "Today")
        self.today.clicked.connect(self.select_today)
        weeks.addWidget(self.today)
        layout.addLayout(weeks)
        days = QHBoxLayout()
        days.setDirection(QBoxLayout.Direction.LeftToRight)
        days.setSpacing(10)
        self.days = []
        for i in range(7):
            button = QPushButton()
            button.setObjectName("day")
            button.setCheckable(True)
            button.clicked.connect(lambda checked=False, index=i: self.select_day(index))
            self.days.append(button)
            days.addWidget(button, 1)
        # A dedicated LTR host prevents Qt's inherited RTL mirroring from
        # reversing the actual date order when the UI language changes.
        self.days_host = QWidget()
        self.days_host.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
        self.days_host.setLayout(days)
        layout.addWidget(self.days_host)
        self.error = QLabel()
        self.error.setWordWrap(True)
        layout.addWidget(self.error)
        layout.addStretch()
        footer = bind_text(QLabel(), "Score uses tracked time only. Pauses and time away are excluded.")
        footer.setObjectName("footer")
        layout.addWidget(footer)
        # Automatic reminder pattern; hidden unless the learner's evidence qualifies.
        self.pattern = QLabel()
        self.pattern.setObjectName("footer")
        self.pattern.setWordWrap(True)
        self.pattern.setVisible(False)
        layout.addWidget(self.pattern)
        # Explains that automatic learning; replaced by the insight once evidence qualifies.
        self.learning = bind_text(QLabel(), "As you work, Zone learns when your posture tends to slip, so you can notice habits worth changing. No logging, ratings or setup. Only small summaries stay on this computer: no footage, recordings or uploads.")
        self.learning.setObjectName("footer")
        self.learning.setWordWrap(True)
        layout.addWidget(self.learning)
        self.refresh()

    def refresh(self):
        today = self.store.today()
        selected = self.selected or today
        day = self.store.day(selected)
        self.date_label.setText(t("Today") if selected == today else date_text(date.fromisoformat(selected), "dddd, MMM dd"))
        self.score.setText(t("{score} / 100", score=number(round(day.score)) if day.score is not None else "—"))
        self.score.setAccessibleName(t("Daily score {score}", score=self.score.text()))
        self.ring.day = day
        self.ring.setAccessibleName(t("{duration} total tracked time", duration=duration(day.tracked_seconds)) if day.tracked_seconds else t("No tracked time yet"))
        self.ring.update()
        for (minutes, percent), seconds in zip(self.rows, [day.green_seconds, day.yellow_seconds, day.red_seconds]):
            minutes.setText(duration(seconds) if day.tracked_seconds else "—")
            percent.setText(t("{value}%", value=number(round(seconds/day.tracked_seconds*100))) if day.tracked_seconds else "—")
        week = self.store.week(self.offset)
        first, last = date.fromisoformat(week[0]), date.fromisoformat(week[-1])
        self.week_label.setText(t("{first} – {last}", first=date_text(first, "MMM dd"), last=date_text(last, "MMM dd, yyyy")))
        for button, day_id in zip(self.days, week):
            summary = self.store.day(day_id)
            caption = date_text(date.fromisoformat(day_id), "ddd")
            score = number(round(summary.score)) if summary.score is not None else "—"
            button.setText(caption+"\n"+score)
            button.setChecked(day_id == selected)
            button.setEnabled(day_id <= today)
            button.setAccessibleName(t("{date}, score {score}", date=date_text(date.fromisoformat(day_id), "dddd, MMM dd"), score=score))
            button.setToolTip(t("{duration} tracked", duration=duration(summary.tracked_seconds)) if summary.tracked_seconds else t("No tracked time"))
        self.next.setEnabled(self.offset < 0)
        self.today.setEnabled(self.offset != 0 or self.selected is not None)
        self.error.setText(self.store.error_message or "")
        self.error.setVisible(bool(self.store.error_message))
        pattern = self.learner.progress_pattern() if self.learner is not None else None
        if pattern is not None:
            self.pattern.setText(pattern_text(pattern))
        self.pattern.setVisible(pattern is not None)
        self.learning.setVisible(pattern is None)

    def select_day(self, index):
        self.selected = self.store.week(self.offset)[index]
        self.refresh()

    def select_today(self):
        self.offset, self.selected = 0, None
        self.refresh()

    def move_week(self, offset):
        self.offset = min(0, self.offset+offset)
        week = self.store.week(self.offset)
        self.selected = next((key for key in reversed(week) if self.store.day(key).tracked_seconds), week[0])
        self.refresh()
