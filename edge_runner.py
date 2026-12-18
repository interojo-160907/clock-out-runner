import json
import math
import os
import random
import re
import subprocess
import sys
import time
import winreg
from dataclasses import dataclass
from datetime import date, datetime, time as clock_time, timedelta

from PySide6.QtCore import QDate, QLockFile, QPoint, QPointF, QRectF, QSettings, QStandardPaths, Qt, QTimer, QUrl
from PySide6.QtGui import QColor, QDesktopServices, QFont, QIcon, QPainter, QPainterPath, QPalette, QPen, QPixmap, QPolygonF, QRadialGradient
from PySide6.QtNetwork import QNetworkAccessManager, QNetworkReply, QNetworkRequest
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QDateEdit, QDialog, QDialogButtonBox, QFrame,
    QHeaderView, QHBoxLayout, QLabel, QLineEdit, QListWidget, QMenu, QMessageBox, QPushButton,
    QSystemTrayIcon, QTableWidget, QVBoxLayout, QWidget,
)


APP_NAME = "퇴근 러너"
APP_VERSION = (1, 1, 7)
VERSION_TEXT = ".".join(map(str, APP_VERSION))
RELEASE_REPOSITORY = "interojo-160907/clock-out-runner"
RELEASES_URL = f"https://github.com/{RELEASE_REPOSITORY}/releases"
LATEST_RELEASE_API = f"https://api.github.com/repos/{RELEASE_REPOSITORY}/releases/latest"
RELEASE_EXE = "ClockOutRunner.exe"
DOWNLOAD_URL = f"{RELEASES_URL}/latest/download/{RELEASE_EXE}"
STARTUP_NAME = "ClockOutRunner"
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
RUNNER_SIZE = 24
WARMUP_MINUTES = 30
ANNOUNCEMENT_SECONDS = 4
OVERLAY_RAISE_INTERVAL = 0.5
RUNNER_SIZES = {"small": 18, "medium": RUNNER_SIZE, "large": 32}
RUNNER_COLORS = {
    "black": ("검정", "#17191d", "#dce4ed"),
    "white": ("흰색", "#ffffff", "#26354b"),
    "sky": ("하늘색", "#7dd3fc", "#183953"),
    "orange": ("주황색", "#ff9c4b", "#5e3219"),
}
OVERLAY_FLAGS = (Qt.WindowType.Tool | Qt.WindowType.FramelessWindowHint
                 | Qt.WindowType.WindowStaysOnTopHint | Qt.WindowType.WindowDoesNotAcceptFocus)
SETTINGS_STYLE = """
QDialog#runnerSettings, QDialog#scheduleRules { background: #f1f5fa; color: #182941; }
QFrame#hero {
    border: 1px solid #cfe1f6; border-radius: 17px;
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #e0efff, stop:1 #f4f8ff);
}
QFrame#card { background: white; border: 1px solid #dce6f1; border-radius: 15px; }
QLabel { color: #243653; background: transparent; }
QLabel#title { color: #14294c; font-size: 24px; font-weight: 700; }
QLabel#section { color: #152949; font-size: 16px; font-weight: 700; }
QLabel#field, QLabel#subtitle { color: #465e7d; }
QPushButton {
    color: #274367; background: #f5f8fd; border: 1px solid #cfdded;
    border-radius: 8px; padding: 7px 12px; min-height: 17px;
}
QPushButton:hover { background: #e5effb; border-color: #a7c0de; }
QPushButton:focus { border-color: #3566ad; }
QPushButton#save { background: #24539a; color: #ffffff; border-color: #24539a; font-weight: 700; min-width: 66px; }
QPushButton#save:hover, QPushButton#save:focus { background: #183f7d; border-color: #587fbd; }
QLineEdit, QComboBox, QDateEdit {
    color: #192b49; background: #f7fafd; border: 1px solid #d4e0ee;
    border-radius: 7px; padding: 5px 8px; min-height: 18px;
}
QLineEdit:focus, QComboBox:focus, QDateEdit:focus { border-color: #4976b7; }
QLineEdit:disabled, QComboBox:disabled, QDateEdit:disabled {
    color: #596980; background: #edf2f8;
}
QTableWidget { color: #192b49; background: #ffffff; border: 0; }
QTableWidget::item:selected { background: #dceafe; color: #192b49; }
QHeaderView::section {
    background: #f0f5fb; color: #415978; border: 0; padding: 5px;
}
QCheckBox { color: #354b68; spacing: 8px; }
"""


def apply_readable_palette(app):
    app.setStyle("Fusion")
    palette = QPalette()
    for role, color in {
        "Window": "#f1f5fa", "WindowText": "#182941", "Base": "#ffffff",
        "AlternateBase": "#edf3fa", "Text": "#182941", "Button": "#e7effa",
        "ButtonText": "#182941", "Highlight": "#24539a", "HighlightedText": "#ffffff",
        "ToolTipBase": "#ffffff", "ToolTipText": "#182941", "PlaceholderText": "#526682",
        "Link": "#24539a",
    }.items():
        palette.setColor(getattr(QPalette.ColorRole, role), QColor(color))
    for role in (QPalette.ColorRole.Text, QPalette.ColorRole.WindowText, QPalette.ColorRole.ButtonText):
        palette.setColor(QPalette.ColorGroup.Disabled, role, QColor("#58677b"))
    app.setPalette(palette)


def latest_release(data):
    tag = data.get("tag_name", "") if isinstance(data, dict) else ""
    match = re.fullmatch(r"v([0-9]+)\.([0-9]+)\.([0-9]+)", tag) if isinstance(tag, str) else None
    if match is None:
        raise ValueError("버전 정보를 읽을 수 없습니다.")
    assets = data.get("assets", [])
    if not isinstance(assets, list):
        raise ValueError("다운로드 정보를 읽을 수 없습니다.")
    has_exe = any(isinstance(asset, dict) and asset.get("name") == RELEASE_EXE
                  and asset.get("state") == "uploaded" for asset in assets)
    return tuple(map(int, match.groups())), tag, has_exe


@dataclass(frozen=True)
class Break:
    name: str
    start: int
    end: int


@dataclass(frozen=True)
class Overtime:
    shift_date: date
    end: int


@dataclass(frozen=True)
class RunnerState:
    progress: float
    pose: str
    label: str
    click_text: str
    since: datetime
    announcement: str = ""

    def announcement_at(self, now):
        return self.announcement if 0 <= (now - self.since).total_seconds() < ANNOUNCEMENT_SECONDS else ""


@dataclass(frozen=True)
class Schedule:
    start: int = 9 * 60
    end: int = 18 * 60
    breaks: tuple[Break, ...] = (Break("점심", 12 * 60, 13 * 60),)

    def offsets(self):
        duration = (self.end - self.start) % 1440
        if not duration:
            raise ValueError("출근과 퇴근 시간은 서로 달라야 합니다.")
        intervals = []
        for item in self.breaks:
            begin = (item.start - self.start) % 1440
            end = begin + (item.end - item.start) % 1440
            if not begin < end <= duration:
                raise ValueError(f"‘{item.name}’의 시작과 종료를 근무 시간 안에서 설정해 주세요.")
            intervals.append((begin, end, item.name))
        intervals.sort()
        if any(first[1] > second[0] for first, second in zip(intervals, intervals[1:])):
            raise ValueError("휴식 시간이 서로 겹칩니다.")
        if sum(end - begin for begin, end, _ in intervals) == duration:
            raise ValueError("달릴 시간이 남도록 휴식 시간을 줄여 주세요.")
        return duration, intervals

    def start_on(self, day):
        return datetime.combine(day, clock_time(self.start // 60, self.start % 60))

    def most_recent_start(self, now):
        start = self.start_on(now.date())
        if now < start:
            start -= timedelta(days=1)
        return start

    def progress_at(self, now):
        duration, intervals = self.offsets()
        start = self.most_recent_start(now)
        elapsed = (now - start).total_seconds() / 60
        if elapsed >= duration:
            return None
        progress, resting = self.shift_progress(elapsed, duration, intervals)
        return progress, resting, start + timedelta(minutes=duration)

    @staticmethod
    def shift_progress(elapsed, duration, intervals):
        rest_elapsed = sum(max(0, min(elapsed, end) - begin) for begin, end, _ in intervals)
        work_duration = duration - sum(end - begin for begin, end, _ in intervals)
        resting = next((name for begin, end, name in intervals if begin <= elapsed < end), "")
        return (elapsed - rest_elapsed) / work_duration, resting

    def overtime_minutes(self, end):
        regular = (self.end - self.start) % 1440
        extra = (end - self.end) % 1440
        if not extra or regular + extra >= 1440:
            raise ValueError("잔업 종료는 기본 퇴근 이후부터 다음 출근 전까지로 설정해 주세요.")
        return extra

    def overtime_date(self, now, overtime=None):
        start = self.most_recent_start(now)
        end = start + timedelta(minutes=(self.end - self.start) % 1440)
        if overtime and overtime.shift_date == start.date():
            end += timedelta(minutes=self.overtime_minutes(overtime.end))
        return start.date() if now < end else now.date()

    def state_at(self, now, overtime=None):
        return ScheduleBook(self, {}).state_at(now, overtime)

    def shift_state(self, now, start, overtime=None):
        if now < start:
            return None
        duration, intervals = self.offsets()
        regular_end = start + timedelta(minutes=duration)
        has_overtime = overtime is not None and overtime.shift_date == start.date()
        end = regular_end + timedelta(minutes=self.overtime_minutes(overtime.end)) if has_overtime else regular_end
        if now < regular_end:
            elapsed = (now - start).total_seconds() / 60
            progress, resting = self.shift_progress(elapsed, duration, intervals)
            if resting:
                begin = next(begin for begin, finish, _ in intervals if begin <= elapsed < finish)
                return RunnerState(progress, "rest", f"{resting} 중", f"{resting} 시간이에요.",
                                   start + timedelta(minutes=begin), f"{resting}! 잠시 쉴게요.")
            resumed = max((finish for _, finish, _ in intervals if finish <= elapsed), default=0)
            next_break = next(((begin, name) for begin, _, name in intervals if begin > elapsed), None)
            click_text = countdown(end, now)
            if next_break:
                begin, name = next_break
                click_text += "\n" + countdown(start + timedelta(minutes=begin), now, name)
            return RunnerState(progress, "run", f"근무 진행률 {progress:.0%}", click_text,
                               start + timedelta(minutes=resumed),
                               "아자! 다시 달려볼까요?" if resumed else "출발! 오늘도 파이팅!")
        if now < end:
            progress = (now - regular_end) / (end - regular_end)
            return RunnerState(progress, "run", f"잔업 진행률 {progress:.0%}", countdown(end, now),
                               regular_end, "기본 근무 한 바퀴 완료! 잔업 출발!")
        if (now - end).total_seconds() < ANNOUNCEMENT_SECONDS:
            return RunnerState(1, "finish", "근무 종료", "퇴근! 오늘도 수고했어요.",
                               end, "퇴근! 오늘도 수고했어요.")
        return None


def period_key(scope, day):
    if scope == "week":
        day -= timedelta(days=day.weekday())
    elif scope == "month":
        day = day.replace(day=1)
    return day.isoformat() if scope != "weekday" else ""


def schedule_data(schedule):
    return None if schedule is None else [
        schedule.start, schedule.end, [[item.name, item.start, item.end] for item in schedule.breaks],
    ]


def parse_schedule(data):
    start, end, breaks = data
    if any(not isinstance(value, int) or not 0 <= value < 1440 for value in (start, end)):
        raise ValueError("Invalid shift time")
    schedule = Schedule(start, end, tuple(Break(*item) for item in breaks))
    schedule.offsets()
    return schedule


@dataclass(frozen=True)
class ScheduleBook:
    default: Schedule
    rules: dict

    def for_date(self, day):
        weekday = day.weekday()
        for scope, applicable in (("date", -1), ("week", weekday), ("week", -1),
                                  ("month", weekday), ("month", -1), ("weekday", weekday)):
            key = (scope, period_key(scope, day), applicable)
            if key in self.rules:
                return self.rules[key]
        return self.default

    def state_at(self, now, overtime=None):
        today = now.date()
        for day in (today, today - timedelta(days=1)):
            schedule = self.for_date(day)
            if schedule is not None:
                state = schedule.shift_state(now, schedule.start_on(day), overtime)
                if state is not None:
                    return state
        for day in (today, today + timedelta(days=1)):
            schedule = self.for_date(day)
            if schedule is not None:
                start = schedule.start_on(day)
                warmup = start - timedelta(minutes=WARMUP_MINUTES)
                if warmup <= now < start:
                    return RunnerState(0, "warmup", "준비운동 중", "준비운동 중!", warmup)
        return None

    def overtime_date(self, now, overtime=None):
        yesterday = now.date() - timedelta(days=1)
        previous = self.for_date(yesterday)
        today = self.for_date(now.date())
        if previous and (today is None or now < today.start_on(now.date())):
            if previous.shift_state(now, previous.start_on(yesterday), overtime) is not None:
                return yesterday
        return now.date()

    def validate(self, overtime):
        repeated = ScheduleBook(self.default, {key: value for key, value in self.rules.items() if key[0] == "weekday"})
        days = set()
        for scope, value, _ in self.rules:
            if scope != "weekday":
                first = date.fromisoformat(value)
                length = {"date": 1, "week": 7, "month": 31}[scope]
                days.update(first + timedelta(days=offset) for offset in range(-1, length))
        if overtime:
            days.add(overtime.shift_date)
        for offset in range(7):
            if repeated.overlap_on(date(2000, 1, 3) + timedelta(days=offset), None):
                raise ValueError("매주 반복 일정에서 다음 요일의 출근 시간과 근무가 겹칩니다.")
        for day in sorted(days):
            if self.overlap_on(day, overtime):
                raise ValueError(f"{day:%Y-%m-%d}의 근무 종료가 다음날 출근 시간과 겹칩니다.")

    def overlap_on(self, day, overtime):
        current = self.for_date(day)
        tomorrow = day + timedelta(days=1)
        upcoming = self.for_date(tomorrow)
        if current is None or upcoming is None:
            return False
        duration = (current.end - current.start) % 1440
        if overtime and overtime.shift_date == day:
            duration += current.overtime_minutes(overtime.end)
        return current.start_on(day) + timedelta(minutes=duration) > upcoming.start_on(tomorrow)


def countdown(end, now, target="퇴근"):
    hours, minutes = divmod(max(0, math.ceil((end - now).total_seconds() / 60)), 60)
    return f"{target}까지 {hours}시간 {minutes}분 남았습니다"


def preview_pose(elapsed):
    if elapsed < 1.5:
        return 0, "warmup", "준비운동 중!", "준비운동 중!"
    if elapsed < 4:
        return (elapsed - 1.5) * 0.15, "run", "퇴근까지 8시간 0분 남았습니다\n점심까지 2시간 0분 남았습니다", (
            "출발! 오늘도 파이팅!" if elapsed < 3 else ""
        )
    if elapsed < 5.7:
        return 0.375, "rest", "점심 시간이에요.", "점심! 잠시 쉴게요."
    if elapsed < 9.7:
        return 0.375 + (elapsed - 5.7) * 0.15625, "run", "퇴근까지 5시간 0분 남았습니다", (
            "아자! 다시 달려볼까요?" if elapsed < 7.2 else ""
        )
    return 1, "finish", "퇴근! 오늘도 수고했어요.", "퇴근! 오늘도 수고했어요."


def perimeter(progress, width, height):
    distance = max(0.0, min(progress, 1.0)) * (2 * width + 2 * height)
    if distance < width:
        return distance, height, 1, "bottom"
    distance -= width
    if distance < height:
        return width, height - distance, 1, "right"
    distance -= height
    if distance < width:
        return width - distance, 0, -1, "top"
    return 0, max(0, distance - width), -1, "left"


def draw_runner(painter, phase=0, direction=1, pose="run", color="black"):
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.translate(12, 0)
    painter.scale(direction, 1)
    painter.translate(-12, 0)
    if pose == "rest":
        head = QPointF(13, 8)
        paths = (
            ((12, 11), (10, 16)), ((10, 16), (15, 16), (17, 20)),
            ((11, 13), (13, 15), (16, 15)), ((10, 16), (8, 19), (12, 20)),
        )
    elif pose == "warmup":
        stretch = math.sin(phase)
        head = QPointF(12 + stretch * 2, 6)
        shoulder = (12 + stretch * 2, 10)
        paths = (
            (shoulder, (12, 15)), ((12, 15), (8, 18), (7, 21)),
            ((12, 15), (16, 18), (17, 21)),
            (shoulder, (8, 8 - stretch * 3), (5, 7 - stretch * 4)),
            (shoulder, (16, 8 + stretch * 3), (19, 7 + stretch * 4)),
        )
    elif pose == "drag":
        kick = math.sin(phase) * 3
        head = QPointF(12, 5)
        paths = (
            ((12, 8), (12, 14)), ((12, 14), (8, 17 + kick), (5, 19 + kick)),
            ((12, 14), (16, 17 - kick), (19, 19 - kick)),
            ((12, 9), (7, 10 - kick), (4, 7 - kick)),
            ((12, 9), (17, 10 + kick), (20, 7 + kick)),
        )
    elif pose == "finish":
        painter.translate(0, -abs(math.sin(phase)) * 2)
        head = QPointF(12, 6)
        paths = (
            ((12, 9), (12, 15)), ((12, 15), (9, 18), (8, 21)),
            ((12, 15), (15, 18), (16, 21)), ((11, 10), (7, 8), (6, 4)),
            ((13, 10), (17, 8), (18, 4)),
        )
    else:
        swing = math.sin(phase)
        painter.translate(0, -abs(swing))
        head = QPointF(15, 5)
        paths = (
            ((13, 9), (10, 14)), ((10, 14), (11 + 5 * swing, 17), (11 + 7 * swing, 21)),
            ((10, 14), (10 - 5 * swing, 17), (9 - 7 * swing, 21 - abs(swing))),
            ((13, 9), (13 - 4 * swing, 13), (15 - 4 * swing, 11)),
            ((12, 10), (11 + 4 * swing, 13), (13 + 4 * swing, 12)),
        )

    # Draw the faint outline first, so the silhouette stays solid at the joints.
    _, fill, edge = RUNNER_COLORS[color]
    for paint_color, width, radius in (
        (QColor(edge), 3.5, 3.5),
        (QColor(fill), 2.5, 3),
    ):
        painter.setPen(QPen(paint_color, width, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        for points in paths:
            for start, end in zip(points, points[1:]):
                painter.drawLine(QPointF(*start), QPointF(*end))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(paint_color)
        painter.drawEllipse(head, radius, radius)


def app_icon(color="black"):
    pixmap = QPixmap(48, 48)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.scale(2, 2)
    draw_runner(painter, 1.15, color=color)
    painter.end()
    return QIcon(pixmap)


class CountdownBubble(QWidget):
    BACKGROUND = QColor("#152238")
    FOREGROUND = QColor("#ffffff")
    SECONDARY = QColor("#bfdcff")
    TAIL_HEIGHT = 8
    PADDING_X = 14
    PADDING_Y = 9

    def __init__(self):
        super().__init__(None, OVERLAY_FLAGS | Qt.WindowType.WindowTransparentForInput)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        font = self.font()
        font.setWeight(QFont.Weight.DemiBold)
        self.setFont(font)
        self.message = ""
        self.lines = ()
        self.points_down = True
        self.tail_x = 0

    def place(self, message, area, runner):
        metrics = self.fontMetrics()
        lines = tuple(metrics.elidedText(line, Qt.TextElideMode.ElideRight,
                                         max(1, area.width() - 2 * self.PADDING_X))
                      for line in message.splitlines())
        if self.lines != lines:
            self.lines = lines
            self.message = "\n".join(lines)
            self.setFixedSize(max(map(metrics.horizontalAdvance, lines)) + 2 * self.PADDING_X,
                              metrics.lineSpacing() * len(lines) + 2 * self.PADDING_Y + self.TAIL_HEIGHT)
        width, height = self.width(), self.height()
        center = runner.center().x()
        x = max(area.left(), min(center - width // 2, area.right() - width + 1))
        y = runner.top() - height - 3
        self.points_down = y >= area.top()
        if not self.points_down:
            y = runner.bottom() + 4
        self.tail_x = max(15, min(center - x, width - 15))
        self.move(x, y)
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing)
        body_y = 1 if self.points_down else 1 + self.TAIL_HEIGHT
        body = QRectF(1, body_y, self.width() - 2, self.height() - self.TAIL_HEIGHT - 2)
        shape = QPainterPath()
        shape.addRoundedRect(body, 10, 10)
        base = body.bottom() - 2 if self.points_down else body.top() + 2
        tip = self.height() - 1 if self.points_down else 1
        tail = QPainterPath(QPointF(self.tail_x - 6, base))
        tail.lineTo(self.tail_x, tip)
        tail.lineTo(self.tail_x + 6, base)
        tail.closeSubpath()
        painter.setPen(QPen(QColor("#b9cce2"), 1))
        painter.setBrush(self.BACKGROUND)
        painter.drawPath(shape.united(tail))
        line_height = self.fontMetrics().lineSpacing()
        text_top = body.center().y() - line_height * len(self.lines) / 2
        alignment = Qt.AlignmentFlag.AlignVCenter | (
            Qt.AlignmentFlag.AlignLeft if len(self.lines) > 1 else Qt.AlignmentFlag.AlignHCenter
        )
        for index, line in enumerate(self.lines):
            painter.setPen(self.FOREGROUND if index == 0 else self.SECONDARY)
            line_rect = QRectF(self.PADDING_X, text_top + index * line_height,
                               self.width() - 2 * self.PADDING_X, line_height)
            painter.drawText(line_rect, alignment, line)
        painter.end()


@dataclass(frozen=True)
class GlassShard:
    texture: QPixmap
    bounds: QRectF
    center: QPointF
    drift: float
    fall: float
    tilt: float
    delay: float


class FinishEffect(QWidget):
    CRACK_TIME = 0.52
    SHATTER_END = 1.72
    FADE_START = 1.86
    DURATION = 2.54

    def __init__(self):
        super().__init__(None, OVERLAY_FLAGS | Qt.WindowType.WindowTransparentForInput)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.timer = QTimer(self)
        self.timer.setTimerType(Qt.TimerType.PreciseTimer)
        self.timer.setInterval(16)
        self.timer.timeout.connect(self.advance)
        QApplication.instance().screenRemoved.connect(self.screen_removed)
        self.target_screen = None
        self.started = 0
        self.elapsed = 0
        self.frame = QPixmap()
        self.rays = []
        self.shards = []
        self.impact = QPointF()
        self.halo_radius = 0

    def capture_frame(self, screen):
        return screen.grabWindow(0)

    def play(self, screen):
        self.stop()
        frame = self.capture_frame(screen)
        area = screen.geometry()
        if frame.isNull() or area.isEmpty():
            return
        frame.setDevicePixelRatio(1)
        self.frame = frame
        self.target_screen = screen
        self.setGeometry(area)
        self.prepare_glass(area.width(), area.height())
        self.elapsed = 0
        self.started = time.monotonic()
        self.show()
        self.raise_()
        self.update()
        self.timer.start()

    def prepare_glass(self, width, height):
        rng = random.Random(187)
        self.impact = QPointF(width * 0.56, height * 0.40)
        self.halo_radius = min(width, height) * 0.12
        corners = [QPointF(0, 0), QPointF(width, 0), QPointF(width, height), QPointF(0, height)]
        for index, (start, end) in enumerate(zip(corners, corners[1:] + corners[:1])):
            count = 7 if index % 2 == 0 else 5
            for position in range(count):
                step = (position + rng.uniform(-0.27, 0.27)) / count if position else 0
                edge_point = start + (end - start) * step
                ray = [self.impact]
                for low, high in ((0.055, 0.14), (0.19, 0.32), (0.38, 0.54), (0.64, 0.80)):
                    ray.append(self.impact + (edge_point - self.impact) * rng.uniform(low, high))
                ray.append(edge_point)
                self.rays.append(ray)
        for left, right in zip(self.rays, self.rays[1:] + self.rays[:1]):
            self.make_shard([self.impact, left[1], right[1]], rng, width, height)
            for ring in range(1, 5):
                a, b, c, d = left[ring], left[ring + 1], right[ring + 1], right[ring]
                if ring <= 2 and rng.random() < 0.55:
                    self.make_shard([a, b, d], rng, width, height)
                    self.make_shard([b, c, d], rng, width, height)
                else:
                    self.make_shard([a, b, c, d], rng, width, height)
        self.shards.sort(key=lambda shard: shard.delay, reverse=True)

    def make_shard(self, points, rng, width, height):
        polygon = QPolygonF(points)
        bounds = polygon.boundingRect()
        center = bounds.center()
        scale_x, scale_y = self.frame.width() / width, self.frame.height() / height
        source = QRectF(bounds.x() * scale_x, bounds.y() * scale_y,
                        bounds.width() * scale_x, bounds.height() * scale_y)
        pixel_width = max(1, math.ceil(source.width()))
        pixel_height = max(1, math.ceil(source.height()))
        texture = QPixmap(pixel_width, pixel_height)
        texture.fill(Qt.GlobalColor.transparent)
        mask = QPixmap(pixel_width, pixel_height)
        mask.fill(Qt.GlobalColor.transparent)
        painter = QPainter(mask)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.scale(pixel_width / bounds.width(), pixel_height / bounds.height())
        painter.translate(-bounds.topLeft())
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(Qt.GlobalColor.white)
        painter.drawPolygon(polygon)
        painter.end()

        painter = QPainter(texture)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        painter.drawPixmap(QRectF(texture.rect()), self.frame, source)
        painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_DestinationIn)
        painter.drawPixmap(0, 0, mask)
        painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceAtop)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.scale(pixel_width / bounds.width(), pixel_height / bounds.height())
        painter.translate(-bounds.topLeft())
        painter.setPen(QPen(QColor(223, 244, 255, 126), 1.4))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPolygon(polygon)
        painter.end()
        distance = math.hypot((center.x() - self.impact.x()) / width,
                              (center.y() - self.impact.y()) / height)
        self.shards.append(GlassShard(
            texture, bounds, center,
            (center.x() - self.impact.x()) * rng.uniform(0.18, 0.72) + rng.uniform(-28, 28),
            height * rng.uniform(1.55, 2.5),
            rng.uniform(-70, 70),
            min(0.27, distance * 0.28 + rng.uniform(0, 0.12)),
        ))

    def screen_removed(self, screen):
        if self.target_screen == screen:
            self.stop()

    def stop(self):
        self.timer.stop()
        self.hide()
        self.target_screen = None
        self.frame = QPixmap()
        self.rays.clear()
        self.shards.clear()

    def advance(self):
        self.elapsed = time.monotonic() - self.started
        if self.elapsed >= self.DURATION or self.target_screen.geometry() != self.geometry():
            self.stop()
        else:
            self.update()

    def paint_cracks(self, painter):
        painter.drawPixmap(QRectF(self.rect()), self.frame, QRectF(self.frame.rect()))
        fraction = min(1.0, self.elapsed / self.CRACK_TIME)
        growth = min(5.0, 5 * (1 - (1 - fraction) ** 2.7))
        cracks = QPainterPath()
        for ray in self.rays:
            cracks.moveTo(ray[0])
            for index, point in enumerate(ray[1:]):
                reveal = min(1.0, max(0.0, growth - index))
                cracks.lineTo(ray[index] + (point - ray[index]) * reveal)
        for level in range(1, 5):
            if growth >= level:
                for left, right in zip(self.rays, self.rays[1:] + self.rays[:1]):
                    reveal = min(1.0, (growth - level) * 2)
                    cracks.moveTo(left[level])
                    cracks.lineTo(left[level] + (right[level] - left[level]) * reveal)
        for color, width in ((QColor(11, 16, 25, 176), 2.25), (QColor(224, 245, 255, 220), 0.95)):
            painter.setPen(QPen(color, width, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            painter.drawPath(cracks)

        pulse = max(0.0, 1 - abs(fraction - 0.22) * 4)
        if pulse:
            halo = QRadialGradient(self.impact, self.halo_radius)
            halo.setColorAt(0, QColor(229, 247, 255, round(115 * pulse)))
            halo.setColorAt(0.28, QColor(191, 224, 255, round(36 * pulse)))
            halo.setColorAt(1, Qt.GlobalColor.transparent)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(halo)
            painter.drawEllipse(self.impact, self.halo_radius, self.halo_radius)

    def paint_shards(self, painter):
        progress = (self.elapsed - self.CRACK_TIME) / (self.SHATTER_END - self.CRACK_TIME)
        for shard in self.shards:
            drift = max(0.0, (progress - shard.delay) / (1 - shard.delay))
            if drift >= 1:
                continue
            painter.save()
            painter.translate(shard.center.x() + shard.drift * drift,
                              shard.center.y() + shard.fall * drift * drift - 12 * math.sin(math.pi * drift))
            painter.rotate(shard.tilt * drift)
            painter.scale(1 - 0.18 * drift, 1 - 0.43 * drift)
            painter.translate(-shard.center)
            painter.setOpacity(min(1.0, (1 - drift) * 5))
            painter.drawPixmap(shard.bounds, shard.texture, QRectF(shard.texture.rect()))
            painter.restore()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
        if self.elapsed < self.CRACK_TIME:
            self.paint_cracks(painter)
        elif self.elapsed < self.FADE_START:
            painter.fillRect(self.rect(), Qt.GlobalColor.black)
            if self.elapsed < self.SHATTER_END:
                self.paint_shards(painter)
        else:
            fade = min(1.0, (self.elapsed - self.FADE_START) / (self.DURATION - self.FADE_START))
            eased = fade * fade * (3 - 2 * fade)
            painter.fillRect(self.rect(), QColor(0, 0, 0, round(255 * (1 - eased))))
        painter.end()


class Runner(QWidget):
    def __init__(self):
        super().__init__(None, OVERLAY_FLAGS)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setFixedSize(RUNNER_SIZE + 12, RUNNER_SIZE + 12)
        self.sprite_size = RUNNER_SIZE
        self.sprite_color = "black"
        self.phase, self.direction, self.pose = 0, 1, "run"
        self.edge = "bottom"
        self.popup = CountdownBubble()
        self.press_origin = None
        self.grab_offset = QPoint()
        self.dragging = False
        self.rejoin = None
        self.route_target = QPoint()
        self.popup_until = 0
        self.automatic_text = ""
        self.remaining_text = ""
        self.screen_area = None
        self.next_raise_at = 0

    def display(self, screen, progress, pose, ticks, sprite_size=RUNNER_SIZE, remaining_text="",
                sprite_color="black", automatic_text=""):
        overlay = sprite_size + 12
        if self.sprite_size != sprite_size:
            self.sprite_size = sprite_size
            self.setFixedSize(overlay, overlay)
        area = screen.geometry().adjusted(1, 1, -1, -1)
        width = max(0, area.width() - overlay)
        height = max(0, area.height() - overlay)
        x, y, direction, self.edge = perimeter(progress, width, height)
        self.route_target = QPoint(area.x() + round(x), area.y() + round(y))
        position = self.route_target
        if self.press_origin is None:
            if self.rejoin is not None:
                origin, started, duration = self.rejoin
                ratio = min(1.0, max(0.0, (ticks - started) / duration))
                if ratio < 1:
                    delta = self.route_target - origin
                    position = origin + delta * (ratio * (2 - ratio))
                    direction = 1 if delta.x() >= 0 else -1
                    pose = "run"
                else:
                    self.rejoin = None
            self.direction = direction
            self.move(position)
        elif self.dragging:
            pose = "drag"
        self.phase = ticks * {"drag": 19, "run": 12, "warmup": 4}.get(pose, 8)
        self.pose = pose
        self.sprite_color = sprite_color
        self.remaining_text = remaining_text
        self.screen_area = area
        if not self.isVisible():
            self.show()
            self.next_raise_at = ticks
        self.update()
        if automatic_text and automatic_text != self.automatic_text:
            self.popup_until = 0
        self.automatic_text = automatic_text
        if ticks < self.popup_until and self.press_origin is None:
            self.show_popup()
        elif automatic_text and self.press_origin is None:
            self.show_popup(automatic_text)
        else:
            self.popup.hide()
        if ticks >= self.next_raise_at:
            # Another always-on-top window can move ahead of ours without clearing the Qt flag.
            self.raise_()
            if self.popup.isVisible():
                self.popup.raise_()
            self.next_raise_at = ticks + OVERLAY_RAISE_INTERVAL

    def show_popup(self, text=None):
        area = self.screen_area
        text = self.remaining_text if text is None else text
        if area is None or not text:
            return
        self.popup.place(text, area, self.geometry())
        if not self.popup.isVisible():
            self.popup.show()

    def mousePressEvent(self, event):
        if event.button() != Qt.MouseButton.LeftButton:
            return super().mousePressEvent(event)
        self.press_origin = event.globalPosition().toPoint()
        self.grab_offset = self.press_origin - self.pos()
        self.dragging = False
        self.popup_until = 0
        self.popup.hide()
        event.accept()

    def mouseMoveEvent(self, event):
        if self.press_origin is None:
            return super().mouseMoveEvent(event)
        point = event.globalPosition().toPoint()
        if self.dragging or (point - self.press_origin).manhattanLength() >= QApplication.startDragDistance():
            self.dragging = True
            self.rejoin = None
            self.move(point - self.grab_offset)
        event.accept()

    def mouseReleaseEvent(self, event):
        if event.button() != Qt.MouseButton.LeftButton or self.press_origin is None:
            return super().mouseReleaseEvent(event)
        self.press_origin = None
        now = time.monotonic()
        if self.dragging:
            offset = self.route_target - self.pos()
            duration = 1.5 * max(0.56, min(2.7, math.hypot(offset.x(), offset.y()) / 350))
            self.rejoin = (self.pos(), now, duration)
            self.dragging = False
        else:
            self.popup_until = now + 4
            self.show_popup()
        event.accept()

    def hideEvent(self, event):
        self.popup.hide()
        self.press_origin = None
        self.dragging = False
        self.rejoin = None
        self.popup_until = 0
        self.automatic_text = ""
        super().hideEvent(event)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        shifts = {"left": (-2, 0), "right": (2, 0), "top": (0, -2), "bottom": (0, 2)}
        painter.translate(*shifts[self.edge])
        painter.translate(6, 6)
        scale = self.sprite_size / RUNNER_SIZE
        painter.scale(scale, scale)
        draw_runner(painter, self.phase, self.direction, self.pose, self.sprite_color)
        painter.end()


def startup_enabled():
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
            winreg.QueryValueEx(key, STARTUP_NAME)
        return True
    except FileNotFoundError:
        return False


def set_startup(enabled):
    if enabled:
        arguments = [sys.executable]
        if not getattr(sys, "frozen", False):
            pythonw = os.path.join(os.path.dirname(sys.executable), "pythonw.exe")
            if os.path.isfile(pythonw):
                arguments[0] = pythonw
            arguments.append(os.path.abspath(__file__))
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
            winreg.SetValueEx(key, STARTUP_NAME, 0, winreg.REG_SZ,
                              subprocess.list2cmdline(arguments + ["--background"]))
    elif startup_enabled():
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
            winreg.DeleteValue(key, STARTUP_NAME)


class TimeField(QLineEdit):
    def __init__(self, label, value):
        super().__init__()
        self.setAccessibleName(label)
        self.setPlaceholderText("0830 또는 08:30")
        self.setToolTip("24시간제로 입력하세요. 0830이나 8:30은 08:30으로 표시됩니다.")
        self.set_minutes(value)
        self.editingFinished.connect(self.format_time)

    def set_minutes(self, value):
        hours, minutes = divmod(value, 60)
        self.setText(f"{hours:02d}:{minutes:02d}")

    def parsed_minutes(self):
        match = re.fullmatch(r"([0-9]{1,2}):?([0-9]{2})", self.text().strip())
        if match:
            hours, minutes = map(int, match.groups())
            if hours < 24 and minutes < 60:
                return hours * 60 + minutes
        return None

    def minutes(self):
        value = self.parsed_minutes()
        if value is None:
            self.setFocus()
            self.selectAll()
            raise ValueError(f"{self.accessibleName()} 시간을 0830 또는 08:30 형식으로 입력해 주세요.")
        return value

    def format_time(self):
        value = self.parsed_minutes()
        if value is not None:
            self.set_minutes(value)

    def focusInEvent(self, event):
        super().focusInEvent(event)
        QTimer.singleShot(0, self.selectAll)


def screen_id(screen):
    return screen.serialNumber() or screen.name()


class BreakTable(QTableWidget):
    def __init__(self):
        super().__init__(0, 3)
        self.setHorizontalHeaderLabels(["이름", "시작", "종료"])
        self.verticalHeader().hide()
        self.verticalHeader().setDefaultSectionSize(38)
        self.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.setShowGrid(False)
        self.setMinimumHeight(100)

    def add_break(self, item):
        row = self.rowCount()
        self.insertRow(row)
        self.setCellWidget(row, 0, QLineEdit(item.name))
        self.setCellWidget(row, 1, TimeField("휴식 시작", item.start))
        self.setCellWidget(row, 2, TimeField("휴식 종료", item.end))
        self.setCurrentCell(row, 0)

    def remove_break(self):
        if self.currentRow() >= 0:
            self.removeRow(self.currentRow())

    def set_breaks(self, items):
        self.setRowCount(0)
        for item in items:
            self.add_break(item)

    def schedule(self, start, end):
        items = tuple(
            Break(self.cellWidget(row, 0).text().strip() or "휴식",
                  self.cellWidget(row, 1).minutes(), self.cellWidget(row, 2).minutes())
            for row in range(self.rowCount())
        )
        schedule = Schedule(start.minutes(), end.minutes(), items)
        schedule.offsets()
        return schedule

    def buttons(self):
        row = QHBoxLayout()
        add = QPushButton("휴식 추가")
        add.clicked.connect(lambda: self.add_break(Break("휴식", 900, 910)))
        remove = QPushButton("선택한 휴식 삭제")
        remove.clicked.connect(self.remove_break)
        row.addWidget(add)
        row.addWidget(remove)
        row.addStretch()
        return row


WEEKDAYS = ("월요일", "화요일", "수요일", "목요일", "금요일", "토요일", "일요일")


class ScheduleRulesDialog(QDialog):
    def __init__(self, parent, default, rules):
        super().__init__(parent)
        self.setObjectName("scheduleRules")
        self.setWindowTitle("요일·주·월별 일정")
        self.resize(755, 475)
        self.default = default
        self.rules = dict(rules)
        self.keys = []
        self.selected = None
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel("특정 날짜 → 해당 주 → 해당 월 → 매주 요일 → 기본 일정 순으로 적용합니다."))
        panels = QHBoxLayout()
        layout.addLayout(panels, 1)

        left = QVBoxLayout()
        panels.addLayout(left, 2)
        self.saved = QListWidget()
        self.saved.setAccessibleName("저장된 일정")
        left.addWidget(self.saved, 1)
        actions = QHBoxLayout()
        add = QPushButton("새 일정")
        add.clicked.connect(self.new_rule)
        remove = QPushButton("삭제")
        remove.clicked.connect(self.remove_rule)
        actions.addWidget(add)
        actions.addWidget(remove)
        left.addLayout(actions)

        right = QVBoxLayout()
        panels.addLayout(right, 3)
        period = QHBoxLayout()
        self.scope = QComboBox()
        for name, key in (("매주 요일", "weekday"), ("해당 주", "week"),
                          ("해당 월", "month"), ("특정 날짜", "date")):
            self.scope.addItem(name, key)
        self.scope.setAccessibleName("일정 적용 범위")
        self.date = QDateEdit(QDate.currentDate())
        self.date.setCalendarPopup(True)
        self.date.setDisplayFormat("yyyy-MM-dd")
        self.date.setAccessibleName("기준 날짜")
        self.weekday = QComboBox()
        self.weekday.setAccessibleName("적용 요일")
        period.addWidget(self.scope)
        period.addWidget(self.date)
        period.addWidget(self.weekday)
        right.addLayout(period)
        self.scope.currentIndexChanged.connect(self.update_period_controls)
        self.off = QCheckBox("휴무")
        right.addWidget(self.off)
        self.fields = QWidget()
        fields = QVBoxLayout(self.fields)
        fields.setContentsMargins(0, 0, 0, 0)
        hours = QHBoxLayout()
        self.start = TimeField("출근", default.start)
        self.end = TimeField("퇴근", default.end)
        for title, field in (("출근", self.start), ("퇴근", self.end)):
            hours.addWidget(QLabel(title))
            hours.addWidget(field)
        fields.addLayout(hours)
        self.breaks = BreakTable()
        fields.addWidget(self.breaks)
        fields.addLayout(self.breaks.buttons())
        right.addWidget(self.fields, 1)
        self.off.toggled.connect(self.fields.setDisabled)
        self.error = QLabel()
        self.error.setWordWrap(True)
        self.error.setStyleSheet("color: #9b202a")
        right.addWidget(self.error)
        apply = QPushButton("이 일정 적용")
        apply.clicked.connect(self.apply_rule)
        apply.setDefault(True)
        right.addWidget(apply)
        right.addWidget(QLabel("편집을 마치면 완료를 누르고 설정을 저장하세요."))

        buttons = QDialogButtonBox()
        close = buttons.addButton("완료", QDialogButtonBox.ButtonRole.AcceptRole)
        buttons.addButton("취소", QDialogButtonBox.ButtonRole.RejectRole)
        close.setAutoDefault(False)
        buttons.accepted.connect(self.finish_editing)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self.saved.currentRowChanged.connect(self.load_rule)
        self.refresh_list()
        self.new_rule()

    def update_period_controls(self):
        scope = self.scope.currentData()
        self.date.setVisible(scope != "weekday")
        self.date.setDisplayFormat("yyyy-MM" if scope == "month" else "yyyy-MM-dd")
        self.date.setToolTip("선택한 날짜가 속한 월요일부터 일요일까지 적용합니다." if scope == "week" else "")
        self.weekday.setVisible(scope != "date")
        self.weekday.clear()
        if scope in ("week", "month"):
            self.weekday.addItem("모든 요일", -1)
        for index, name in enumerate(WEEKDAYS):
            self.weekday.addItem(name, index)
        if scope == "weekday":
            self.weekday.setCurrentIndex(QDate.currentDate().dayOfWeek() - 1)

    def refresh_list(self):
        self.saved.blockSignals(True)
        self.saved.clear()
        self.keys = sorted(self.rules)
        for scope, value, weekday in self.keys:
            day = WEEKDAYS[weekday] if weekday >= 0 else ""
            scope_label = {"weekday": "매주", "week": "주", "month": "월", "date": "날짜"}[scope]
            entry = self.rules[(scope, value, weekday)]
            date_text = value[:7] if scope == "month" else value
            timing = (f"{entry.start // 60:02}:{entry.start % 60:02}–{entry.end // 60:02}:{entry.end % 60:02}"
                      if entry is not None else "휴무")
            self.saved.addItem(" · ".join(part for part in (scope_label, date_text, day, timing) if part))
        self.saved.blockSignals(False)

    def display_schedule(self, schedule):
        self.off.setChecked(schedule is None)
        schedule = schedule or self.default
        self.start.set_minutes(schedule.start)
        self.end.set_minutes(schedule.end)
        self.breaks.set_breaks(schedule.breaks)
        self.error.clear()
        self.initial_form = self.form_values()

    def form_values(self):
        scope = self.scope.currentData()
        key = (scope, period_key(scope, self.date.date().toPython()),
               -1 if scope == "date" else self.weekday.currentData())
        if self.off.isChecked():
            return key, None
        items = tuple(tuple(self.breaks.cellWidget(row, column).text() for column in range(3))
                      for row in range(self.breaks.rowCount()))
        return key, (self.start.text(), self.end.text(), items)

    def new_rule(self):
        self.selected = None
        self.saved.setCurrentRow(-1)
        self.scope.setCurrentIndex(0)
        self.update_period_controls()
        self.weekday.setCurrentIndex(QDate.currentDate().dayOfWeek() - 1)
        self.date.setDate(QDate.currentDate())
        self.display_schedule(self.default)

    def load_rule(self, row):
        if row < 0:
            return
        self.selected = self.keys[row]
        scope, value, weekday = self.selected
        self.scope.setCurrentIndex(self.scope.findData(scope))
        self.update_period_controls()
        if value:
            self.date.setDate(QDate.fromString(value, Qt.DateFormat.ISODate))
        if scope != "date":
            self.weekday.setCurrentIndex(self.weekday.findData(weekday))
        self.display_schedule(self.rules[self.selected])

    def apply_rule(self):
        key, _ = self.form_values()
        try:
            schedule = None if self.off.isChecked() else self.breaks.schedule(self.start, self.end)
        except ValueError as exc:
            self.error.setText(str(exc))
            return False
        if self.selected != key:
            self.rules.pop(self.selected, None)
        self.rules[key] = schedule
        self.refresh_list()
        self.saved.setCurrentRow(self.keys.index(key))
        self.error.setText("목록에 적용했습니다.")
        return True

    def finish_editing(self):
        if self.form_values() == self.initial_form or self.apply_rule():
            self.accept()

    def remove_rule(self):
        if self.selected is not None:
            self.rules.pop(self.selected, None)
            self.refresh_list()
            self.new_rule()


class SettingsDialog(QDialog):
    def __init__(self, controller):
        super().__init__()
        self.controller = controller
        self.setObjectName("runnerSettings")
        self.setStyleSheet(SETTINGS_STYLE)
        self.setWindowTitle("퇴근 러너 설정")
        self.resize(540, 536)
        self.setMinimumWidth(490)
        schedule = controller.schedule
        self.rules = dict(controller.schedule_rules)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 18, 18, 16)
        layout.setSpacing(12)

        hero = QFrame()
        hero.setObjectName("hero")
        hero_layout = QHBoxLayout(hero)
        hero_layout.setContentsMargins(15, 12, 15, 12)
        artwork = QLabel()
        artwork.setFixedSize(48, 48)
        artwork.setAlignment(Qt.AlignmentFlag.AlignCenter)
        artwork.setPixmap(app_icon(controller.runner_color).pixmap(42, 42))
        hero_layout.addWidget(artwork)
        heading = QVBoxLayout()
        heading.setSpacing(2)
        heading.addWidget(self.label("퇴근 러너", "title"))
        heading.addWidget(self.label("화면 가장자리를 달리는 근무 타이머", "subtitle"))
        hero_layout.addLayout(heading, 1)
        preview = QPushButton("한 바퀴 미리보기")
        preview.clicked.connect(lambda: controller.preview(
            self.screens.currentData(), self.sizes.currentData(), self.colors.currentData(),
            self.finish_effect.isChecked(),
        ))
        hero_layout.addWidget(preview)
        layout.addWidget(hero)

        work_card, work_layout = self.card("기본 근무 일정")
        self.start = TimeField("출근", schedule.start)
        self.end = TimeField("퇴근", schedule.end)
        hours = QHBoxLayout()
        hours.setSpacing(12)
        for name, editor in (("출근", self.start), ("퇴근", self.end)):
            field = QVBoxLayout()
            field.setSpacing(4)
            label = self.label(name, "field")
            label.setBuddy(editor)
            field.addWidget(label)
            field.addWidget(editor)
            hours.addLayout(field, 1)
        work_layout.addLayout(hours)
        self.overtime_date = ScheduleBook(schedule, self.rules).overtime_date(datetime.now(), controller.overtime)
        overtime_schedule = ScheduleBook(schedule, self.rules).for_date(self.overtime_date) or schedule
        overtime = controller.overtime
        has_overtime = overtime is not None and overtime.shift_date == self.overtime_date
        overtime_row = QHBoxLayout()
        self.overtime_enabled = QCheckBox(f"잔업 추가 ({self.overtime_date:%m/%d})")
        self.overtime_enabled.setChecked(has_overtime)
        self.overtime_end = TimeField("잔업 종료", overtime.end if has_overtime else (overtime_schedule.end + 120) % 1440)
        self.overtime_end.setMaximumWidth(110)
        self.overtime_end.setEnabled(has_overtime)
        self.overtime_enabled.toggled.connect(self.overtime_end.setEnabled)
        overtime_label = self.label("잔업 종료", "field")
        overtime_label.setBuddy(self.overtime_end)
        overtime_row.addWidget(self.overtime_enabled)
        overtime_row.addStretch()
        overtime_row.addWidget(overtime_label)
        overtime_row.addWidget(self.overtime_end)
        work_layout.addLayout(overtime_row)
        presets = QHBoxLayout()
        presets.addWidget(self.label("해당 날짜의 퇴근 시각 기준", "field"))
        presets.addStretch()
        for caption, extra in (("+30분", 30), ("+1시간", 60), ("+2시간", 120)):
            button = QPushButton(caption)
            button.setAutoDefault(False)
            button.clicked.connect(lambda checked=False, offset=extra: self.set_overtime_preset(offset))
            presets.addWidget(button)
        work_layout.addLayout(presets)
        self.screens = QComboBox()
        self.screens.addItem("주 모니터 따라가기", "")
        for index, screen in enumerate(QApplication.screens(), 1):
            size = screen.size()
            model = screen.model().strip()
            label = f"모니터 {index}"
            if model:
                label += f" · {model}"
            label += f" · {size.width()} × {size.height()}"
            if screen == QApplication.primaryScreen():
                label += " · 주 모니터"
            self.screens.addItem(label, screen_id(screen))
        selected = self.screens.findData(controller.monitor)
        if selected < 0:
            self.screens.addItem("연결을 기다리는 모니터", controller.monitor)
            selected = self.screens.count() - 1
        self.screens.setCurrentIndex(selected)
        monitor_label = self.label("달릴 모니터", "field")
        monitor_label.setBuddy(self.screens)
        work_layout.addWidget(monitor_label)
        work_layout.addWidget(self.screens)
        size_row = QHBoxLayout()
        self.sizes = QComboBox()
        for caption, key in (("작게", "small"), ("보통", "medium"), ("크게", "large")):
            self.sizes.addItem(caption, key)
        self.sizes.setCurrentIndex(self.sizes.findData(controller.runner_size))
        size_label = self.label("캐릭터 크기", "field")
        size_label.setBuddy(self.sizes)
        size_row.addWidget(size_label)
        size_row.addWidget(self.sizes)
        size_row.addSpacing(10)
        self.colors = QComboBox()
        for key, (caption, _, _) in RUNNER_COLORS.items():
            self.colors.addItem(app_icon(key), caption, key)
        self.colors.setCurrentIndex(self.colors.findData(controller.runner_color))
        self.colors.currentIndexChanged.connect(
            lambda: artwork.setPixmap(app_icon(self.colors.currentData()).pixmap(42, 42))
        )
        color_label = self.label("색상", "field")
        color_label.setBuddy(self.colors)
        size_row.addWidget(color_label)
        size_row.addWidget(self.colors, 1)
        work_layout.addLayout(size_row)
        self.manage_rules = QPushButton("요일·주·월별 일정")
        self.manage_rules.clicked.connect(self.open_rules)
        work_layout.addWidget(self.manage_rules)
        self.refresh_rules_button()
        layout.addWidget(work_card)

        rest_card, rest_layout = self.card("기본 휴식 시간")
        self.breaks = BreakTable()
        self.breaks.set_breaks(schedule.breaks)
        rest_layout.addWidget(self.breaks, 1)
        rest_layout.addLayout(self.breaks.buttons())
        layout.addWidget(rest_card, 1)

        self.finish_effect = QCheckBox("퇴근할 때 화면 깨짐 효과")
        self.finish_effect.setChecked(controller.finish_effect_enabled)
        layout.addWidget(self.finish_effect)
        self.autostart = QCheckBox("Windows에 로그인하면 자동으로 실행")
        self.autostart.setChecked(startup_enabled())
        self.error = QLabel()
        self.error.setWordWrap(True)
        self.error.setStyleSheet("color: #b33036")
        self.error.hide()
        layout.addWidget(self.error)

        footer = QHBoxLayout()
        footer.addWidget(self.autostart)
        footer.addStretch()
        buttons = QDialogButtonBox()
        save = buttons.addButton("저장", QDialogButtonBox.ButtonRole.AcceptRole)
        save.setObjectName("save")
        save.setDefault(True)
        buttons.addButton("취소", QDialogButtonBox.ButtonRole.RejectRole)
        buttons.accepted.connect(self.save)
        buttons.rejected.connect(self.reject)
        footer.addWidget(buttons)
        layout.addLayout(footer)

    @staticmethod
    def label(text, name):
        label = QLabel(text)
        label.setObjectName(name)
        return label

    def card(self, title):
        card = QFrame()
        card.setObjectName("card")
        contents = QVBoxLayout(card)
        contents.setContentsMargins(14, 11, 14, 11)
        contents.setSpacing(6)
        contents.addWidget(self.label(title, "section"))
        return card, contents

    def add_break(self, item):
        self.breaks.add_break(item)

    def refresh_rules_button(self):
        clause = f" ({len(self.rules)}개)" if self.rules else ""
        self.manage_rules.setText(f"요일·주·월별 일정{clause}")

    def open_rules(self):
        try:
            schedule = self.breaks.schedule(self.start, self.end)
        except ValueError as exc:
            self.error.setText(str(exc))
            self.error.show()
            return
        dialog = ScheduleRulesDialog(self, schedule, self.rules)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self.rules = dialog.rules
            self.refresh_rules_button()
        dialog.deleteLater()

    def overtime_schedule(self, schedule):
        selected = ScheduleBook(schedule, self.rules).for_date(self.overtime_date)
        if selected is None:
            raise ValueError("해당 날짜가 휴무로 설정되어 있습니다.")
        return selected

    def set_overtime_preset(self, extra):
        try:
            # The preset only needs the end time from the main fields unless a rule overrides it.
            end = self.overtime_schedule(Schedule(end=self.end.minutes())).end
            self.overtime_end.set_minutes((end + extra) % 1440)
        except ValueError as exc:
            self.error.setText(str(exc))
            self.error.show()
            return
        self.overtime_enabled.setChecked(True)
        self.error.hide()

    def save(self):
        try:
            schedule = self.breaks.schedule(self.start, self.end)
            overtime = None
            if self.overtime_enabled.isChecked():
                end = self.overtime_end.minutes()
                self.overtime_schedule(schedule).overtime_minutes(end)
                overtime = Overtime(self.overtime_date, end)
            ScheduleBook(schedule, self.rules).validate(overtime)
            self.controller.save(schedule, self.screens.currentData(), self.autostart.isChecked(),
                                 self.sizes.currentData(), self.colors.currentData(), overtime,
                                 self.finish_effect.isChecked(), self.rules)
        except (ValueError, OSError) as exc:
            self.error.setText(str(exc))
            self.error.show()
            return
        self.accept()


class Controller:
    def __init__(self, application):
        self.application = application
        self.config = QSettings(QSettings.Format.IniFormat, QSettings.Scope.UserScope, "ClockOutRunner", "settings")
        self.schedule = Schedule()
        self.schedule_rules = {}
        self.overtime = None
        self.monitor = self.config.value("monitor", "", str)
        size = self.config.value("runner_size", "medium", str)
        self.runner_size = size if size in RUNNER_SIZES else "medium"
        color = self.config.value("runner_color", "black", str)
        self.runner_color = color if color in RUNNER_COLORS else "black"
        self.load_schedule()
        self.load_schedule_rules()
        self.load_overtime()
        self.runner = Runner()
        self.finish_effect = FinishEffect()
        self.finish_effect_enabled = self.config.value("finish_effect", False, bool)
        self.last_finish = None
        self.dialog = None
        self.preview_start = None
        self.preview_monitor = ""
        self.preview_size = self.runner_size
        self.preview_color = self.runner_color
        self.preview_finish_effect = False
        self.preview_finished = False

        self.tray = QSystemTrayIcon(application.windowIcon(), application)
        self.update_network = QNetworkAccessManager(application)
        self.menu = QMenu()
        self.status = self.menu.addAction(APP_NAME)
        self.status.setEnabled(False)
        self.menu.addSeparator()
        self.menu.addAction("설정", self.show_settings)
        self.menu.addAction("한 바퀴 미리보기", lambda: self.preview(self.monitor))
        self.update_action = self.menu.addAction("업데이트 확인", self.check_for_updates)
        self.menu.addAction("다운로드 링크 복사", self.copy_download_link)
        self.menu.addSeparator()
        self.menu.addAction("종료", application.quit)
        self.tray.setContextMenu(self.menu)
        self.tray.activated.connect(self.tray_activated)
        self.tray.show()
        self.timer = QTimer(application)
        self.timer.setInterval(80)
        self.timer.timeout.connect(self.tick)
        self.timer.start()
        self.tick()

    def copy_download_link(self):
        self.application.clipboard().setText(DOWNLOAD_URL)
        if QSystemTrayIcon.supportsMessages():
            self.tray.showMessage(APP_NAME, "Windows 다운로드 링크를 복사했습니다.", self.application.windowIcon())
        else:
            QMessageBox.information(self.dialog, APP_NAME, "Windows 다운로드 링크를 복사했습니다.")

    def check_for_updates(self):
        self.update_action.setEnabled(False)
        self.update_action.setText("업데이트 확인 중…")
        request = QNetworkRequest(QUrl(LATEST_RELEASE_API))
        request.setRawHeader(b"Accept", b"application/vnd.github+json")
        request.setRawHeader(b"User-Agent", f"ClockOutRunner/{VERSION_TEXT}".encode("ascii"))
        request.setTransferTimeout(8000)
        request.setAttribute(QNetworkRequest.Attribute.RedirectPolicyAttribute,
                             QNetworkRequest.RedirectPolicy.SameOriginRedirectPolicy)
        reply = self.update_network.get(request)
        reply.finished.connect(lambda: self.show_update_result(reply))

    def show_update_result(self, reply):
        try:
            if reply.error() != QNetworkReply.NetworkError.NoError:
                raise ValueError("지금은 GitHub에 연결할 수 없습니다.")
            version, tag, has_exe = latest_release(json.loads(bytes(reply.readAll())))
            if version <= APP_VERSION:
                QMessageBox.information(self.dialog, "업데이트 확인", f"최신 버전입니다.\n현재 버전 v{VERSION_TEXT}")
                return
            release_url = f"{RELEASES_URL}/tag/{tag}"
            self.update_message(f"현재 버전 v{VERSION_TEXT}\n새 버전 {tag}",
                                release_url, f"{RELEASES_URL}/download/{tag}/{RELEASE_EXE}" if has_exe else "")
        except ValueError:
            self.update_message("업데이트 정보를 가져오지 못했습니다. GitHub에서 직접 확인할 수 있습니다.",
                                RELEASES_URL)
        finally:
            reply.deleteLater()
            self.update_action.setEnabled(True)
            self.update_action.setText("업데이트 확인")

    def update_message(self, text, release_url, download_url=""):
        box = QMessageBox(QMessageBox.Icon.Information, "업데이트 확인", text,
                          QMessageBox.StandardButton.NoButton, self.dialog)
        close = box.addButton("닫기", QMessageBox.ButtonRole.RejectRole)
        box.setDefaultButton(close)
        release = box.addButton("GitHub 릴리스 보기", QMessageBox.ButtonRole.ActionRole)
        download = None
        if download_url:
            box.setInformativeText("업데이트하려면 트레이에서 퇴근 러너를 종료하고 기존 실행 파일을 새 파일로 교체하세요.")
            download = box.addButton("새 실행 파일 받기", QMessageBox.ButtonRole.ActionRole)
        box.exec()
        selected = box.clickedButton()
        if selected is not None and (selected is release or selected is download):
            QDesktopServices.openUrl(QUrl(download_url if selected is download else release_url))

    def load_schedule(self):
        if not self.config.contains("schedule"):
            return
        try:
            self.schedule = parse_schedule(json.loads(self.config.value("schedule", "", str)))
        except (TypeError, ValueError):
            pass

    def load_schedule_rules(self):
        try:
            records = json.loads(self.config.value("schedule_rules", "[]", str))
        except (TypeError, ValueError):
            return
        if not isinstance(records, list):
            return
        for record in records:
            try:
                scope, key, weekday, data = record
                if scope == "weekday" and 0 <= weekday <= 6:
                    key = ""
                elif scope in ("week", "month", "date") and -1 <= weekday <= 6:
                    key = period_key(scope, date.fromisoformat(key))
                    weekday = -1 if scope == "date" else weekday
                else:
                    continue
                self.schedule_rules[(scope, key, weekday)] = None if data is None else parse_schedule(data)
            except (TypeError, ValueError):
                continue

    def load_overtime(self):
        try:
            day, end = json.loads(self.config.value("overtime", "[]", str))
            if not isinstance(end, int) or not 0 <= end < 1440:
                return
            shift_date = date.fromisoformat(day)
            schedule = ScheduleBook(self.schedule, self.schedule_rules).for_date(shift_date)
            if schedule is not None:
                schedule.overtime_minutes(end)
                self.overtime = Overtime(shift_date, end)
        except (TypeError, ValueError):
            self.overtime = None

    def save(self, schedule, monitor, autostart, runner_size, runner_color, overtime=None,
             finish_effect=False, schedule_rules=None):
        if autostart != startup_enabled():
            set_startup(autostart)
        rules = self.schedule_rules if schedule_rules is None else schedule_rules
        self.config.setValue("schedule", json.dumps(schedule_data(schedule), ensure_ascii=False))
        self.config.setValue("schedule_rules", json.dumps(
            [[*key, schedule_data(value)] for key, value in sorted(rules.items())], ensure_ascii=False,
        ))
        self.config.setValue("monitor", monitor)
        self.config.setValue("runner_size", runner_size)
        self.config.setValue("runner_color", runner_color)
        self.config.setValue("finish_effect", finish_effect)
        if overtime is None:
            self.config.remove("overtime")
        else:
            self.config.setValue("overtime", json.dumps([overtime.shift_date.isoformat(), overtime.end]))
        self.config.sync()
        if self.config.status() != QSettings.Status.NoError:
            raise OSError("설정을 저장하지 못했습니다.")
        self.schedule, self.monitor = schedule, monitor
        self.schedule_rules = dict(rules)
        self.overtime = overtime
        self.runner_size = runner_size
        self.runner_color = runner_color
        self.finish_effect_enabled = finish_effect
        self.tick()

    def show_settings(self):
        if self.dialog is None:
            self.dialog = SettingsDialog(self)
            self.dialog.finished.connect(self.clear_dialog)
        self.dialog.showNormal()
        self.dialog.raise_()
        self.dialog.activateWindow()

    def clear_dialog(self):
        self.dialog.deleteLater()
        self.dialog = None

    def tray_activated(self, reason):
        if reason == QSystemTrayIcon.ActivationReason.Trigger:
            self.show_settings()

    def screen(self, monitor):
        return next((screen for screen in self.application.screens() if monitor and screen_id(screen) == monitor),
                    self.application.primaryScreen())

    def preview(self, monitor, runner_size=None, runner_color=None, finish_effect=None):
        self.preview_monitor = monitor
        self.preview_size = runner_size or self.runner_size
        self.preview_color = runner_color or self.runner_color
        self.preview_finish_effect = self.finish_effect_enabled if finish_effect is None else finish_effect
        self.preview_finished = False
        self.preview_start = time.monotonic()
        self.tick()

    def tick(self, now=None):
        ticks = time.monotonic()
        now = now or datetime.now()
        state = ScheduleBook(self.schedule, self.schedule_rules).state_at(now, self.overtime)
        label = state.label if state else "근무 시간 밖"
        tooltip = f"{APP_NAME} · {label}"
        if self.tray.toolTip() != tooltip:
            self.tray.setToolTip(tooltip)
            self.status.setText(label)

        if self.preview_start is not None:
            elapsed = ticks - self.preview_start
            screen = self.screen(self.preview_monitor)
            if elapsed < 12 and screen is not None:
                progress, pose, click_text, automatic_text = preview_pose(elapsed)
                if pose == "finish" and not self.preview_finished:
                    self.preview_finished = True
                    if self.preview_finish_effect:
                        self.finish_effect.play(screen)
                self.runner.display(screen, progress, pose, ticks, RUNNER_SIZES[self.preview_size],
                                    click_text, self.preview_color, automatic_text)
                if self.finish_effect.isVisible():
                    self.finish_effect.raise_()
                return
            self.preview_start = None
        screen = self.screen(self.monitor)
        if screen is not None and state is not None:
            if state.pose == "finish" and state.since != self.last_finish:
                self.last_finish = state.since
                if self.finish_effect_enabled:
                    self.finish_effect.play(screen)
            self.runner.display(screen, state.progress, state.pose, ticks, RUNNER_SIZES[self.runner_size],
                                state.click_text, self.runner_color, state.announcement_at(now))
            if self.finish_effect.isVisible():
                self.finish_effect.raise_()
        else:
            self.runner.hide()


def main():
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setApplicationVersion(VERSION_TEXT)
    app.setFont(QFont("Malgun Gothic", 10))
    apply_readable_palette(app)
    app.setWindowIcon(app_icon())
    app.setQuitOnLastWindowClosed(False)
    lock_dir = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.GenericDataLocation)
    os.makedirs(lock_dir, exist_ok=True)
    lock = QLockFile(os.path.join(lock_dir, "ClockOutRunner.lock"))
    if not lock.tryLock(0):
        if "--background" not in sys.argv:
            QMessageBox.information(None, APP_NAME, "이미 실행 중입니다. 작업표시줄 오른쪽의 트레이 아이콘을 눌러 설정을 열 수 있습니다.")
        return 0
    controller = Controller(app)
    if "--background" not in sys.argv:
        controller.show_settings()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
