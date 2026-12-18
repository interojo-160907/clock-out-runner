import ctypes
import filecmp
import hashlib
import json
import math
import os
import random
import re
import shutil
import subprocess
import sys
import tempfile
import time
import winreg
from ctypes import wintypes
from dataclasses import dataclass
from datetime import date, datetime, time as clock_time, timedelta
from pathlib import Path

from PySide6.QtCore import QLockFile, QPoint, QPointF, QRectF, QSettings, QStandardPaths, Qt, QTimer, QUrl
from PySide6.QtGui import QColor, QDesktopServices, QFont, QIcon, QPainter, QPainterPath, QPalette, QPen, QPixmap, QPolygonF, QRadialGradient
from PySide6.QtNetwork import QLocalServer, QLocalSocket, QNetworkAccessManager, QNetworkReply, QNetworkRequest
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFrame,
    QHeaderView, QHBoxLayout, QLabel, QLineEdit, QMenu, QMessageBox, QPushButton, QRadioButton,
    QSystemTrayIcon, QTableWidget, QVBoxLayout, QWidget,
)


APP_NAME = "퇴근 러너"
APP_VERSION = (1, 2, 1)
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
SPORTS = {"bottom": "swim", "right": "cycle", "top": "run", "left": "chute"}
CORNER_ACTIONS = {("bottom", "right"): "helmet", ("right", "top"): "shoes", ("top", "left"): "harness"}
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
QDialog#runnerSettings, QDialog#weeklySchedule { background: #f1f5fa; color: #182941; }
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
QLineEdit, QComboBox {
    color: #192b49; background: #f7fafd; border: 1px solid #d4e0ee;
    border-radius: 7px; padding: 5px 8px; min-height: 18px;
}
QLineEdit:focus, QComboBox:focus { border-color: #4976b7; }
QLineEdit:disabled, QComboBox:disabled {
    color: #596980; background: #edf2f8;
}
QTableWidget { color: #192b49; background: #ffffff; border: 0; }
QTableWidget::item:selected { background: #dceafe; color: #192b49; }
QHeaderView::section {
    background: #f0f5fb; color: #415978; border: 0; padding: 5px;
}
QCheckBox, QRadioButton { color: #354b68; spacing: 8px; }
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
        return self.rules.get(day.weekday(), self.default)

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
        for offset in range(7):
            if self.overlap_on(date(2000, 1, 3) + timedelta(days=offset), None):
                raise ValueError(f"{WEEKDAYS[offset]} 근무가 다음날 출근 시간과 겹칩니다.")
        if overtime and self.overlap_on(overtime.shift_date, overtime):
            raise ValueError("잔업 종료가 다음날 출근 시간과 겹칩니다.")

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


def configuration():
    return QSettings(QSettings.Format.IniFormat, QSettings.Scope.UserScope, "ClockOutRunner", "settings")


def installed_path():
    return Path(os.environ["LOCALAPPDATA"]) / "ClockOutRunner" / RELEASE_EXE


def runner_lock():
    directory = Path(QStandardPaths.writableLocation(QStandardPaths.StandardLocation.GenericDataLocation))
    directory.mkdir(parents=True, exist_ok=True)
    lock = QLockFile(str(directory / "ClockOutRunner.lock"))
    lock.setStaleLockTime(0)
    return lock


def control_name(target):
    identity = hashlib.sha256(str(target.parent).casefold().encode("utf-8")).hexdigest()[:12]
    return f"ClockOutRunner-{identity}"


def request_running(target, command):
    socket = QLocalSocket()
    socket.connectToServer(control_name(target))
    if not socket.waitForConnected(350):
        return False
    socket.write(command)
    if socket.bytesToWrite():
        socket.waitForBytesWritten(450)
    socket.disconnectFromServer()
    return True


def listen_for_commands(app, controller, target):
    server = QLocalServer(app)
    server.setSocketOptions(QLocalServer.SocketOption.UserAccessOption)

    def accept_connection():
        socket = server.nextPendingConnection()
        socket.disconnected.connect(socket.deleteLater)

        def handle_command():
            command = bytes(socket.readAll())
            if command == b"quit":
                app.quit()
            elif command == b"show":
                controller.show_settings()

        socket.readyRead.connect(handle_command)
        if socket.bytesAvailable():
            handle_command()

    server.newConnection.connect(accept_connection)
    server.listen(control_name(target))


def stop_legacy_runner(pid):
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel.OpenProcess.restype = wintypes.HANDLE
    kernel.QueryFullProcessImageNameW.argtypes = [
        wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD),
    ]
    kernel.TerminateProcess.argtypes = [wintypes.HANDLE, wintypes.UINT]
    kernel.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    kernel.WaitForSingleObject.restype = wintypes.DWORD
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    handle = kernel.OpenProcess(0x1000 | 0x00100000 | 0x0001, False, pid)
    if not handle:
        return False
    try:
        buffer = ctypes.create_unicode_buffer(32768)
        capacity = wintypes.DWORD(len(buffer))
        if not kernel.QueryFullProcessImageNameW(handle, 0, buffer, ctypes.byref(capacity)):
            return False
        path = Path(buffer.value)
        if not re.fullmatch(r"ClockOutRunner(?: ?\([0-9]+\))?\.exe", path.name, re.IGNORECASE):
            return False
        with path.open("rb") as exe:
            exe.seek(max(0, path.stat().st_size - 1048576))
            tail = exe.read()
        if b"edge_runner\0" not in tail or b"MEI\x0c\x0b\x0a\x0b\x0e" not in tail:
            return False
        return bool(kernel.TerminateProcess(handle, 0)) and kernel.WaitForSingleObject(handle, 4000) == 0
    finally:
        kernel.CloseHandle(handle)


def lock_for_update(target):
    lock = runner_lock()
    if lock.tryLock(0):
        return lock
    if request_running(target, b"quit") and lock.tryLock(2500):
        return lock
    owner = lock.getLockInfo()
    if owner:
        stop_legacy_runner(owner[0])
    if lock.tryLock(1600):
        return lock
    raise OSError("실행 중인 퇴근 러너를 종료할 수 없습니다. 트레이에서 종료한 뒤 다시 열어 주세요.")


def launch_installed(target, *arguments):
    environment = dict(os.environ, PYINSTALLER_RESET_ENVIRONMENT="1")
    subprocess.Popen([str(target), *arguments], cwd=target.parent, env=environment)


def install_download(source, target):
    target.parent.mkdir(parents=True, exist_ok=True)
    installer_lock = QLockFile(str(target.parent / "install.lock"))
    if not installer_lock.tryLock(5000):
        raise OSError("퇴근 러너 설치가 이미 진행 중입니다. 잠시 후 다시 열어 주세요.")
    try:
        published = configuration().value("installed_version", "", str)
        version = re.fullmatch(r"([0-9]+)\.([0-9]+)\.([0-9]+)", published)
        newer_installed = version is not None and tuple(map(int, version.groups())) > APP_VERSION
        if target.is_file() and (newer_installed or filecmp.cmp(source, target, shallow=False)):
            if not request_running(target, b"show"):
                lock = lock_for_update(target)
                lock.unlock()
                launch_installed(target, "--after-install")
            return
        with tempfile.NamedTemporaryFile(dir=target.parent, prefix="runner-", suffix=".tmp", delete=False) as tmp:
            staged = Path(tmp.name)
        try:
            shutil.copyfile(source, staged)
            lock = lock_for_update(target)
            try:
                deadline = time.monotonic() + 6
                while True:
                    try:
                        os.replace(staged, target)
                        break
                    except PermissionError:
                        if time.monotonic() >= deadline:
                            raise
                        time.sleep(0.15)
            finally:
                lock.unlock()
            launch_installed(target, "--after-install")
        finally:
            staged.unlink(missing_ok=True)
    finally:
        installer_lock.unlock()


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

    draw_silhouette(painter, head, paths, color)


def draw_silhouette(painter, head, paths, color, radius=3):
    _, fill, edge = RUNNER_COLORS[color]
    for paint_color, width, head_radius in (
        (QColor(edge), 3.5, radius + 0.5),
        (QColor(fill), 2.5, radius),
    ):
        painter.setPen(QPen(paint_color, width, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        for points in paths:
            for start, end in zip(points, points[1:]):
                painter.drawLine(QPointF(*start), QPointF(*end))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(paint_color)
        painter.drawEllipse(head, head_radius, head_radius)


def draw_water(painter, phase, color):
    _, fill, edge = RUNNER_COLORS[color]
    water = QPainterPath(QPointF(1.7, 18))
    ripple = math.sin(phase) * 0.6
    water.quadTo(5, 15.8 + ripple, 8, 18)
    water.quadTo(11, 20.2 - ripple, 14, 18)
    water.quadTo(17, 15.8 + ripple, 22, 18)
    painter.setBrush(Qt.BrushStyle.NoBrush)
    for stroke, width in ((edge, 2.4), (fill, 1.35)):
        painter.setPen(QPen(QColor(stroke), width, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        painter.drawPath(water)


def draw_sport(painter, sport, phase, color, dragging=False, landing=0, bike_lean=0, rider=True):
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    _, fill, edge = RUNNER_COLORS[color]
    wave = math.sin(phase)
    if sport == "swim":
        arm = 4 * wave
        head = QPointF(18, 12)
        body = (
            ((6, 14), (13, 13), (16, 13)),
            ((12, 13), (11 + arm, 7), (16 + arm, 8)),
            ((6, 14), (3, 13 + wave * 2), (1.8, 14 - wave * 2)),
        )
        draw_silhouette(painter, head, body, color, 2.5)
        draw_water(painter, phase, color)
    elif sport == "cycle":
        painter.translate(12, 12)
        painter.rotate(-90 + bike_lean)
        painter.translate(-12, -12)
        rear, front = QPointF(5, 16.6), QPointF(19, 16.6)
        frame = QPainterPath(rear)
        for point in (QPointF(10, 10.5), QPointF(13.2, 16.6), rear, QPointF(17, 10), front):
            frame.lineTo(point)
        frame.moveTo(17, 10)
        frame.lineTo(19, 9.5)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        for stroke, width in ((edge, 2.5), (fill, 1.5)):
            painter.setPen(QPen(QColor(stroke), width, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            painter.drawEllipse(rear, 3.7, 3.7)
            painter.drawEllipse(front, 3.7, 3.7)
            painter.drawPath(frame)
        if not rider:
            return
        crank = (13 + 2 * math.cos(phase), 15.2 + 2 * wave)
        draw_silhouette(painter, QPointF(15.6, 5.4),
                        (((14.5, 8), (9.5, 10.2)), ((14, 8.3), (17, 11), (19, 9.5)),
                         ((9.5, 10.2), (13 + wave, 11 + wave * 2), crank)), color, 2.2)
    elif sport == "chute":
        sway = wave * (2.6 if dragging else 1.35)
        center = 12 + sway
        spread = max(0.12, 1 - landing)
        left, right = 12 - 9 * spread, 12 + 9 * spread
        cap_y = 3 + 10 * landing
        canopy = QPainterPath(QPointF(left, cap_y + 5))
        canopy.cubicTo(left + 1, cap_y - 2.4, right - 1, cap_y - 2.4, right, cap_y + 5)
        canopy.quadTo(12 + 4 * spread, cap_y + 3.3, 12, cap_y + 5.2)
        canopy.quadTo(12 - 4 * spread, cap_y + 3.3, left, cap_y + 5)
        strings = QPainterPath(QPointF(left, cap_y + 4.5))
        strings.lineTo(center - 2.4, 14.6)
        strings.moveTo(right, cap_y + 4.5)
        strings.lineTo(center + 2.4, 14.6)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(QColor(edge), 2))
        painter.drawPath(strings)
        painter.setPen(QPen(QColor(fill), 1.05))
        painter.drawPath(strings)
        painter.setPen(QPen(QColor(edge), 1))
        painter.setBrush(QColor(fill))
        painter.drawPath(canopy)
        draw_silhouette(painter, QPointF(center, 12.4),
                        (((center - 2.5, 14.3), (center, 17), (center + 2.5, 14.3)),
                         ((center, 15.5), (center, 19)),
                         ((center, 18.8), (center - 2.7, 21.1), (center - 2.3, 22)),
                         ((center, 18.8), (center + 3, 20.5 + wave), (center + 3.5, 22))), color, 1.9)
    else:
        draw_runner(painter, phase, -1, "drag" if dragging else "run", color)


def draw_corner(painter, name, phase, progress, color):
    beat = math.sin(phase) * 0.8
    if name == "landing":
        draw_sport(painter, "chute", phase, color, landing=progress)
        return
    if name == "mount":
        draw_sport(painter, "cycle", phase, color, bike_lean=72 * max(0, 1 - 2 * progress),
                   rider=progress >= 0.5)
        return
    if name == "water-entry":
        if progress < 0.42:
            draw_silhouette(painter, QPointF(14, 5),
                            (((12, 8), (10, 14)), ((10, 14), (7, 18), (3, 17)),
                             ((10, 14), (15, 14), (17, 18)), ((12, 9), (16, 8), (20, 5)),
                             ((12, 9), (8, 9), (6, 6))), color, 2.7)
            return
        name, progress = "dive", (progress - 0.42) / 0.58
    if name == "dive":
        painter.translate(12, 12)
        painter.rotate(-22 + 51 * progress)
        painter.translate(-12, -12)
        draw_silhouette(painter, QPointF(16, 11),
                        (((3, 13), (9, 12), (13, 11)), ((12, 11), (17, 8.7), (22, 9)),
                         ((3, 15), (8, 14), (10, 12))), color, 2.4)
    elif name == "helmet":
        draw_silhouette(painter, QPointF(12, 6),
                        (((12, 10), (12, 17)), ((12, 12), (6, 10), (8, 5 + beat)),
                         ((12, 12), (18, 10), (16, 5 + beat)), ((7, 20), (12, 17), (17, 20))), color, 3.3)
    elif name == "shoes":
        draw_silhouette(painter, QPointF(12, 6),
                        (((11, 9), (8, 15)), ((8, 15), (5, 19), (10, 20)),
                         ((8, 15), (16, 14), (16, 20), (20, 20)),
                         ((11, 10), (14, 14), (16, 18 + beat))), color, 2.8)
    else:
        draw_silhouette(painter, QPointF(12, 5),
                        (((12, 9), (12, 15)), ((12, 15), (8, 20)),
                         ((12, 15), (16, 20)), ((12, 10), (7, 12), (10, 13 + beat)),
                         ((12, 10), (17, 12), (14, 13 + beat))), color, 2.6)
        _, fill, edge = RUNNER_COLORS[color]
        painter.setBrush(QColor(fill))
        painter.setPen(QPen(QColor(edge), 0.9))
        painter.drawRoundedRect(QRectF(9, 9.5, 6, 6), 1, 1)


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


class ReturnTether(QWidget):
    def __init__(self):
        super().__init__(None, OVERLAY_FLAGS | Qt.WindowType.WindowTransparentForInput)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.start = self.end = QPointF()
        self.color = "black"

    def display(self, anchor, carried, color):
        bounds = QRectF(QPointF(anchor), QPointF(carried)).normalized().adjusted(-5, -5, 5, 15)
        area = bounds.toAlignedRect()
        self.start = QPointF(anchor - area.topLeft())
        self.end = QPointF(carried - area.topLeft())
        self.color = color
        self.setGeometry(area)
        if not self.isVisible():
            self.show()
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        _, fill, edge = RUNNER_COLORS[self.color]
        path = QPainterPath(self.start)
        middle = (self.start + self.end) / 2 + QPointF(0, 9)
        path.quadTo(middle, self.end)
        for value, width in ((edge, 2.2), (fill, 1.05)):
            painter.setPen(QPen(QColor(value), width, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            painter.drawPath(path)
        painter.end()


class CourseMarker(QWidget):
    def __init__(self, sport):
        super().__init__(None, OVERLAY_FLAGS | Qt.WindowType.WindowTransparentForInput)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.size_px = RUNNER_SIZE
        self.color = "black"
        self.sport = sport

    def display(self, position, size_px, color):
        self.size_px = size_px
        self.color = color
        self.setFixedSize(size_px + 12, size_px + 12)
        self.move(position)
        if not self.isVisible():
            self.show()
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.translate(6, 6)
        scale = self.size_px / RUNNER_SIZE
        painter.scale(scale, scale)
        if self.sport == "swim":
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            draw_water(painter, 0, self.color)
        else:
            draw_sport(painter, "cycle", 0, self.color, bike_lean=73, rider=False)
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
        self.sport = "swim"
        self.held_sport = "swim"
        self.drag_anchor = None
        self.previous_course = None
        self.corner = None
        self.corner_progress = 0
        self.popup = CountdownBubble()
        self.tether = ReturnTether()
        self.dropped_bike = CourseMarker("cycle")
        self.water_marker = CourseMarker("swim")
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
        self.sport = SPORTS[self.edge]
        self.update_corner(area, progress, pose, ticks)
        if self.press_origin is None:
            if self.rejoin is not None:
                origin, started, duration = self.rejoin
                ratio = min(1.0, max(0.0, (ticks - started) / duration))
                if ratio < 1:
                    delta = self.route_target - origin
                    position = origin + delta * (ratio * (2 - ratio))
                    if self.held_sport == "chute":
                        position += QPoint(0, -round(28 * math.sin(math.pi * ratio)))
                    direction = 1 if delta.x() >= 0 else -1
                    pose = "run"
                    self.sport = "chute" if self.held_sport == "chute" else "run"
                else:
                    self.rejoin = None
                    action = {("swim", "swim"): "water-entry",
                              ("cycle", "cycle"): "mount"}.get((self.held_sport, self.sport))
                    if action:
                        duration = 0.82 if action == "water-entry" else 0.62
                        self.corner = (action, ticks, self.route_target, duration)
                        self.corner_progress = 0
            if self.corner is not None:
                position = self.corner[2]
                if self.corner[0] == "water-entry":
                    position = position + QPoint(0, -round(18 * math.sin(math.pi * self.corner_progress)))
            self.direction = direction
            self.move(position)
        elif self.dragging:
            pose = "drag"
            self.sport = "chute" if self.held_sport == "chute" else "run"
        pace = {"swim": 10, "cycle": 15, "run": 12, "chute": 3.6}[self.sport]
        self.phase = ticks * (pace * 1.45 if pose == "drag" else pace if pose == "run"
                              else 4 if pose == "warmup" else 8)
        self.pose = pose
        self.sprite_color = sprite_color
        self.remaining_text = remaining_text
        self.screen_area = area
        if not self.isVisible():
            self.show()
            self.next_raise_at = ticks
        self.update_drag_art()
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

    def update_drag_art(self):
        moving = self.dragging or self.rejoin is not None
        if moving and self.held_sport == "chute":
            anchor = self.route_target + QPoint(self.width() // 2, self.height() // 2)
            carried = self.geometry().center()
            self.tether.display(anchor, carried, self.sprite_color)
        else:
            self.tether.hide()
        if moving and self.held_sport == "cycle" and self.drag_anchor is not None:
            self.dropped_bike.display(self.drag_anchor, self.sprite_size, self.sprite_color)
        else:
            self.dropped_bike.hide()
        if moving and self.held_sport == "swim" and self.drag_anchor is not None:
            self.water_marker.display(self.drag_anchor, self.sprite_size, self.sprite_color)
        elif self.corner and self.corner[0] == "water-entry":
            self.water_marker.display(self.corner[2], self.sprite_size, self.sprite_color)
        else:
            self.water_marker.hide()

    def update_corner(self, area, progress, pose, ticks):
        previous = self.previous_course
        self.previous_course = (QRectF(area), self.edge, progress, pose, ticks)
        if self.press_origin is not None or self.rejoin is not None or pose in ("rest", "warmup"):
            self.corner = None
            return
        if self.corner:
            started = self.corner[1]
            self.corner_progress = (ticks - started) / self.corner[3]
            if not 0 <= self.corner_progress < 1 or previous[0] != area:
                self.corner = None
        if pose == "finish" and (previous is None or previous[3] != "finish"):
            self.corner = ("landing", ticks, self.route_target, 0.7)
            self.corner_progress = 0
        elif pose == "run" and previous is not None:
            old_area, old_edge, old_progress, old_pose, last_tick = previous
            if old_area != area or not 0 <= ticks - last_tick < 1.2:
                return
            if self.edge == "bottom" and progress < 0.08 and (old_pose == "warmup" or old_progress > 0.88):
                action = "dive"
            elif old_pose == "run" and 0 <= progress - old_progress < 0.08:
                action = CORNER_ACTIONS.get((old_edge, self.edge))
            else:
                action = None
            if action:
                duration = 0.52 if abs(progress - old_progress) > 0.004 else 0.95
                self.corner = (action, ticks, self.route_target, duration)
                self.corner_progress = 0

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
        self.held_sport = self.sport
        self.drag_anchor = None
        self.corner = None
        self.dragging = False
        self.popup_until = 0
        self.popup.hide()
        event.accept()

    def mouseMoveEvent(self, event):
        if self.press_origin is None:
            return super().mouseMoveEvent(event)
        point = event.globalPosition().toPoint()
        if self.dragging or (point - self.press_origin).manhattanLength() >= QApplication.startDragDistance():
            if not self.dragging:
                self.drag_anchor = self.pos()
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
        self.tether.hide()
        self.dropped_bike.hide()
        self.water_marker.hide()
        self.press_origin = None
        self.dragging = False
        self.rejoin = None
        self.previous_course = None
        self.corner = None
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
        if self.corner:
            draw_corner(painter, self.corner[0], self.phase, self.corner_progress, self.sprite_color)
        elif self.pose in ("run", "drag") and self.sport != "run":
            draw_sport(painter, self.sport, self.phase, self.sprite_color, self.pose == "drag")
        else:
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
        schedule = Schedule(start.minutes(), end.minutes(), self.items())
        schedule.offsets()
        return schedule

    def items(self):
        items = tuple(
            Break(self.cellWidget(row, 0).text().strip() or "휴식",
                  self.cellWidget(row, 1).minutes(), self.cellWidget(row, 2).minutes())
            for row in range(self.rowCount())
        )
        return items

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


class WeeklyScheduleDialog(QDialog):
    def __init__(self, parent, default, rules):
        super().__init__(parent)
        self.setObjectName("weeklySchedule")
        self.setWindowTitle("주별 근무 일정")
        self.resize(660, 415)
        self.default = default
        self.rules = dict(rules)
        self.rows = []
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel("월~일에 일별 설정이 표시됩니다. 다른 요일만 수정하세요."))
        self.table = QTableWidget(7, 5)
        self.table.setAccessibleName("월요일부터 일요일까지의 근무 일정")
        self.table.setHorizontalHeaderLabels(["요일", "출근", "퇴근", "휴식 시간", "휴무"])
        self.table.verticalHeader().hide()
        self.table.verticalHeader().setDefaultSectionSize(38)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        for column, width in ((0, 90), (4, 65)):
            self.table.horizontalHeader().setSectionResizeMode(column, QHeaderView.ResizeMode.Fixed)
            self.table.setColumnWidth(column, width)
        self.table.setShowGrid(False)
        layout.addWidget(self.table, 1)
        for index, name in enumerate(WEEKDAYS):
            schedule = self.rules.get(index, self.default)
            off = QCheckBox()
            off.setAccessibleName(f"{name} 휴무")
            off.setChecked(schedule is None)
            schedule = schedule or self.default
            start = TimeField(f"{name} 출근", schedule.start)
            end = TimeField(f"{name} 퇴근", schedule.end)
            rest = QPushButton()
            rest.setAutoDefault(False)
            rest.clicked.connect(lambda checked=False, day=index: self.open_breaks(day))
            off.toggled.connect(start.setDisabled)
            off.toggled.connect(end.setDisabled)
            off.toggled.connect(rest.setDisabled)
            for field in (start, end, rest):
                field.setDisabled(off.isChecked())
            label = QLabel(name)
            label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            off_cell = QWidget()
            off_layout = QHBoxLayout(off_cell)
            off_layout.setContentsMargins(0, 0, 0, 0)
            off_layout.addWidget(off, alignment=Qt.AlignmentFlag.AlignCenter)
            for column, widget in enumerate((label, start, end, rest, off_cell)):
                self.table.setCellWidget(index, column, widget)
            self.rows.append((start, end, rest, off))
        self.breaks = [(self.rules.get(index, default) or default).breaks for index in range(7)]
        for index in range(7):
            self.refresh_breaks(index)

        self.error = QLabel()
        self.error.setWordWrap(True)
        self.error.setStyleSheet("color: #9b202a")
        self.error.hide()
        layout.addWidget(self.error)
        buttons = QDialogButtonBox()
        apply = buttons.addButton("적용", QDialogButtonBox.ButtonRole.AcceptRole)
        apply.setDefault(True)
        buttons.addButton("취소", QDialogButtonBox.ButtonRole.RejectRole)
        buttons.accepted.connect(self.apply_schedule)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def refresh_breaks(self, index):
        items = self.breaks[index]
        title = "휴식 없음" if not items else items[0].name if len(items) == 1 else f"휴식 {len(items)}개"
        button = self.rows[index][2]
        button.setText(title[:15] + "…" if len(title) > 15 else title)
        button.setAccessibleName(f"{WEEKDAYS[index]} 휴식 수정")

    def open_breaks(self, index):
        dialog = QDialog(self)
        dialog.setObjectName("weeklySchedule")
        dialog.setWindowTitle(f"{WEEKDAYS[index]} 휴식 시간")
        dialog.resize(435, 260)
        layout = QVBoxLayout(dialog)
        table = BreakTable()
        table.set_breaks(self.breaks[index])
        layout.addWidget(table, 1)
        layout.addLayout(table.buttons())
        message = QLabel()
        message.setWordWrap(True)
        message.setStyleSheet("color: #9b202a")
        layout.addWidget(message)
        buttons = QDialogButtonBox()
        apply = buttons.addButton("적용", QDialogButtonBox.ButtonRole.AcceptRole)
        apply.setDefault(True)
        buttons.addButton("취소", QDialogButtonBox.ButtonRole.RejectRole)
        buttons.rejected.connect(dialog.reject)
        layout.addWidget(buttons)

        def save_breaks():
            try:
                self.breaks[index] = table.items()
            except ValueError as exc:
                message.setText(str(exc))
                return
            dialog.accept()

        buttons.accepted.connect(save_breaks)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self.refresh_breaks(index)
        dialog.deleteLater()

    def apply_schedule(self):
        changes = {}
        for index, (start, end, _, off) in enumerate(self.rows):
            try:
                schedule = None if off.isChecked() else Schedule(start.minutes(), end.minutes(), self.breaks[index])
                if schedule is not None:
                    schedule.offsets()
            except ValueError as exc:
                self.error.setText(f"{WEEKDAYS[index]} · {exc}")
                self.error.show()
                return
            if schedule != self.default:
                changes[index] = schedule
        try:
            ScheduleBook(self.default, changes).validate(None)
        except ValueError as exc:
            self.error.setText(str(exc))
            self.error.show()
            return
        self.rules = changes
        self.accept()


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
        modes = QHBoxLayout()
        self.daily_mode = QRadioButton("일별 적용")
        self.weekly_mode = QRadioButton("주별 적용")
        self.daily_mode.setChecked(not controller.weekly_apply)
        self.weekly_mode.setChecked(controller.weekly_apply)
        modes.addWidget(self.daily_mode)
        modes.addWidget(self.weekly_mode)
        modes.addStretch()
        self.manage_rules = QPushButton("월~일 편집")
        self.manage_rules.setEnabled(controller.weekly_apply)
        self.manage_rules.clicked.connect(self.open_weekly)
        self.weekly_mode.toggled.connect(self.weekly_selected)
        modes.addWidget(self.manage_rules)
        work_layout.addLayout(modes)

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
        book = self.schedule_book(schedule)
        self.overtime_date = book.overtime_date(datetime.now(), controller.overtime)
        overtime_schedule = book.for_date(self.overtime_date) or schedule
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

    def weekly_selected(self, checked):
        self.manage_rules.setEnabled(checked)
        if checked and not self.open_weekly():
            self.daily_mode.setChecked(True)

    def open_weekly(self):
        try:
            schedule = self.breaks.schedule(self.start, self.end)
        except ValueError as exc:
            self.error.setText(str(exc))
            self.error.show()
            return False
        dialog = WeeklyScheduleDialog(self, schedule, self.rules)
        applied = dialog.exec() == QDialog.DialogCode.Accepted
        if applied:
            self.rules = dialog.rules
            self.error.hide()
        dialog.deleteLater()
        return applied

    def schedule_book(self, schedule):
        return ScheduleBook(schedule, self.rules if self.weekly_mode.isChecked() else {})

    def overtime_schedule(self, schedule):
        selected = self.schedule_book(schedule).for_date(self.overtime_date)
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
            self.schedule_book(schedule).validate(overtime)
            self.controller.save(schedule, self.screens.currentData(), self.autostart.isChecked(),
                                 self.sizes.currentData(), self.colors.currentData(), overtime,
                                 self.finish_effect.isChecked(), self.rules, self.weekly_mode.isChecked())
        except (ValueError, OSError) as exc:
            self.error.setText(str(exc))
            self.error.show()
            return
        self.accept()


class Controller:
    def __init__(self, application):
        self.application = application
        self.config = configuration()
        self.schedule = Schedule()
        self.schedule_rules = {}
        self.weekly_apply = False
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
            box.setInformativeText("받은 실행 파일을 더블클릭하면 기존 퇴근 러너를 업데이트하고 다시 실행합니다.")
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
        current_format = self.config.contains("weekly_schedules")
        key = "weekly_schedules" if current_format else "schedule_rules"
        rules = {}
        try:
            records = json.loads(self.config.value(key, "[]", str))
        except (TypeError, ValueError):
            return
        if not isinstance(records, list):
            return
        for record in records:
            try:
                if current_format:
                    weekday, data = record
                else:
                    scope, _, weekday, data = record
                    if scope != "weekday":
                        continue
                if type(weekday) is int and 0 <= weekday < 7:
                    rules[weekday] = None if data is None else parse_schedule(data)
            except (TypeError, ValueError):
                continue
        self.schedule_rules = rules
        self.weekly_apply = self.config.value("weekly_apply", bool(rules), bool)

    def load_overtime(self):
        try:
            day, end = json.loads(self.config.value("overtime", "[]", str))
            if not isinstance(end, int) or not 0 <= end < 1440:
                return
            shift_date = date.fromisoformat(day)
            schedule = self.schedule_book().for_date(shift_date)
            if schedule is not None:
                schedule.overtime_minutes(end)
                self.overtime = Overtime(shift_date, end)
        except (TypeError, ValueError):
            self.overtime = None

    def save(self, schedule, monitor, autostart, runner_size, runner_color, overtime=None,
             finish_effect=False, schedule_rules=None, weekly_apply=False):
        if autostart != startup_enabled():
            set_startup(autostart)
        rules = self.schedule_rules if schedule_rules is None else schedule_rules
        self.config.setValue("schedule", json.dumps(schedule_data(schedule), ensure_ascii=False))
        self.config.setValue("weekly_schedules", json.dumps(
            [[key, schedule_data(value)] for key, value in sorted(rules.items())], ensure_ascii=False,
        ))
        self.config.setValue("weekly_apply", weekly_apply)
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
        self.weekly_apply = weekly_apply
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

    def schedule_book(self):
        return ScheduleBook(self.schedule, self.schedule_rules if self.weekly_apply else {})

    def tick(self, now=None):
        ticks = time.monotonic()
        now = now or datetime.now()
        state = self.schedule_book().state_at(now, self.overtime)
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
    target = installed_path()
    packaged = getattr(sys, "frozen", False)
    if packaged and Path(sys.executable).resolve() != target.resolve():
        try:
            install_download(Path(sys.executable), target)
        except OSError as exc:
            QMessageBox.warning(None, "설치 오류", f"퇴근 러너를 설치하거나 업데이트할 수 없습니다.\n{exc}")
            return 1
        return 0
    lock = runner_lock()
    if not lock.tryLock(0):
        if "--background" not in sys.argv:
            QMessageBox.information(None, APP_NAME, "이미 실행 중입니다. 작업표시줄 오른쪽의 트레이 아이콘을 눌러 설정을 열 수 있습니다.")
        return 0
    controller = Controller(app)
    listen_for_commands(app, controller, target)
    if packaged:
        controller.config.setValue("installed_version", VERSION_TEXT)
        controller.config.sync()
        if "--after-install" in sys.argv and startup_enabled():
            try:
                set_startup(True)
            except OSError:
                QMessageBox.warning(None, APP_NAME, "설치가 끝났습니다. Windows 로그인 시 자동 실행은 설정에서 다시 저장해 주세요.")
    if "--background" not in sys.argv:
        controller.show_settings()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
