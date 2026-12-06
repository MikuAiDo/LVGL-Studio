"""QProcess wrapper and binary protocol client for lvgl_preview.exe."""
from __future__ import annotations

import struct
import time
from pathlib import Path

from PySide6.QtCore import QObject, QProcess, QTimer, Qt, Signal
from PySide6.QtGui import QImage

from .frame_parser import Frame, FrameParser

INPUT_HEADER = struct.Struct("<BBhhh8x")
INPUT_MOVE = 1
INPUT_BUTTON = 2
INPUT_KEY = 3
INPUT_WHEEL = 5
INPUT_QUIT = 4
INPUT_KNOB = 6


class PreviewProcess(QObject):
    frame_ready = Signal(QImage)
    log_line = Signal(str)
    state_changed = Signal(str)
    error = Signal(str)
    fps_changed = Signal(float)
    first_frame = Signal()

    def __init__(self, preview_exe: Path, working_dir: Path, parent: QObject | None = None):
        super().__init__(parent)
        self._preview_exe = Path(preview_exe)
        self._working_dir = Path(working_dir)
        self._process = QProcess(self)
        self._process.setProcessChannelMode(QProcess.ProcessChannelMode.SeparateChannels)
        self._process.setWorkingDirectory(str(self._working_dir))
        self._parser = FrameParser()
        self._started_at = 0.0
        self._frame_count = 0
        self._fps_mark = 0.0
        self._first_frame_timer = QTimer(self)
        self._first_frame_timer.setSingleShot(True)
        self._first_frame_timer.timeout.connect(self._on_first_frame_timeout)
        self._stopping = False
        self._ever_started = False
        self._got_first_frame = False
        self._frame_interval_ms = 50
        self._pending_image: QImage | None = None
        self._last_image: QImage | None = None
        self._present_timer = QTimer(self)
        self._present_timer.setTimerType(Qt.TimerType.PreciseTimer)
        self._present_timer.timeout.connect(self._present_frame)

        self._process.readyReadStandardOutput.connect(self._on_stdout)
        self._process.readyReadStandardError.connect(self._on_stderr)
        self._process.finished.connect(self._on_finished)
        self._process.errorOccurred.connect(self._on_process_error)

    # ------------------------------------------------------------------ state
    @property
    def is_running(self) -> bool:
        return self._process.state() != QProcess.ProcessState.NotRunning

    @property
    def preview_exe(self) -> Path:
        return self._preview_exe

    # ------------------------------------------------------------------ start
    def start(self, width: int, height: int, fps: int) -> bool:
        if self.is_running:
            self.stop()
        if not self._preview_exe.is_file():
            self.error.emit(f"找不到预览程序：{self._preview_exe}")
            return False

        self._stopping = False
        self._ever_started = True
        self._parser.reset()
        self._frame_count = 0
        self._got_first_frame = False
        self._frame_interval_ms = max(1, int(round(1000.0 / max(1, int(fps)))))
        self._pending_image = None
        self._last_image = None
        self._present_timer.stop()
        self._started_at = time.monotonic()
        self._fps_mark = self._started_at
        self._process.setProgram(str(self._preview_exe))
        self._process.setArguments([
            "--width", str(int(width)),
            "--height", str(int(height)),
            "--fps", str(int(fps)),
        ])
        self.state_changed.emit("starting")
        self._process.start()
        if not self._process.waitForStarted(3000):
            self.error.emit(f"预览进程启动失败：{self._process.errorString()}")
            self.state_changed.emit("error")
            return False
        self._first_frame_timer.start(6000)
        return True

    # ------------------------------------------------------------------- stop
    def stop(self, wait_ms: int = 700) -> None:
        self._first_frame_timer.stop()
        self._present_timer.stop()
        self._pending_image = None
        self._last_image = None
        if not self.is_running:
            return
        self._stopping = True
        try:
            self.send_command(INPUT_QUIT)
            self._process.closeWriteChannel()
        except Exception:
            pass
        if not self._process.waitForFinished(wait_ms):
            self._process.terminate()
            if not self._process.waitForFinished(700):
                self._process.kill()
                self._process.waitForFinished(700)
        self.state_changed.emit("stopped")

    # ----------------------------------------------------------------- output
    def _on_stdout(self) -> None:
        chunk = bytes(self._process.readAllStandardOutput())
        if not chunk:
            return
        for frame in self._parser.feed(chunk):
            self._handle_frame(frame)

    def _handle_frame(self, frame: Frame) -> None:
        if frame.width <= 0 or frame.height <= 0:
            return
        expected = frame.stride * frame.height
        if len(frame.data) != expected:
            self.log_line.emit(
                f"[studio] frame size mismatch: {len(frame.data)} != {expected}")
            return
        if frame.pixel_format == 0:
            fmt = QImage.Format.Format_RGB16
        elif frame.pixel_format == 1:
            fmt = QImage.Format.Format_RGB32
        elif frame.pixel_format == 2:
            fmt = QImage.Format.Format_Grayscale8
        elif frame.pixel_format == 3:
            fmt = QImage.Format.Format_BGR888
        else:
            self.log_line.emit(f"[studio] unsupported frame format: {frame.pixel_format}")
            return
        image = QImage(frame.data, frame.width, frame.height,
                       frame.stride, fmt).copy()
        if image.isNull():
            self.log_line.emit("[studio] QImage conversion failed")
            return

        self._pending_image = image
        if not self._got_first_frame:
            self._got_first_frame = True
            self._first_frame_timer.stop()
            self.state_changed.emit("running")
            self.first_frame.emit()
        if not self._present_timer.isActive():
            self._present_timer.start(self._frame_interval_ms)

    def _present_frame(self) -> None:
        image = self._pending_image if self._pending_image is not None else self._last_image
        if image is None:
            return
        self._pending_image = None
        self._last_image = image

        self._frame_count += 1
        now = time.monotonic()
        elapsed = now - self._fps_mark
        if elapsed >= 1.0:
            self.fps_changed.emit(self._frame_count / elapsed)
            self._frame_count = 0
            self._fps_mark = now
        self.frame_ready.emit(image)

    def _on_stderr(self) -> None:
        chunk = bytes(self._process.readAllStandardError())
        if not chunk:
            return
        text = chunk.decode("utf-8", "replace")
        for line in text.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
            if line.strip():
                self.log_line.emit(line.rstrip())

    def _on_finished(self, exit_code: int, exit_status: QProcess.ExitStatus) -> None:
        self._first_frame_timer.stop()
        self._present_timer.stop()
        self._pending_image = None
        self._last_image = None
        if self._stopping:
            self.state_changed.emit("stopped")
        else:
            self.state_changed.emit("stopped")
            if exit_code != 0:
                self.error.emit(f"预览进程退出，代码 {exit_code}")

    def _on_process_error(self, error: QProcess.ProcessError) -> None:
        if self._stopping:
            return
        self.error.emit(f"预览进程错误：{self._process.errorString()}")

    def _on_first_frame_timeout(self) -> None:
        if not self.is_running:
            return
        self.error.emit("预览进程 6 秒内没有输出第一帧")
        self.stop()

    # ------------------------------------------------------------------ input
    def send_command(self, kind: int, state: int = 0,
                     x: int = 0, y: int = 0, value: int = 0) -> None:
        if not self.is_running:
            return
        payload = INPUT_HEADER.pack(int(kind), int(state), int(x), int(y), int(value))
        self._process.write(payload)

    def send_mouse_move(self, x: int, y: int) -> None:
        self.send_command(INPUT_MOVE, 0, x, y, 0)

    def send_mouse_button(self, pressed: bool, x: int = 0, y: int = 0) -> None:
        self.send_command(INPUT_BUTTON, 1 if pressed else 0, x, y, 0)

    def send_key(self, value: int, pressed: bool = True) -> None:
        self.send_command(INPUT_KEY, 1 if pressed else 0, 0, 0, value)

    def send_wheel(self, delta: int) -> None:
        self.send_command(INPUT_WHEEL, 0, 0, 0, delta)

    def send_knob_event(self, event: int) -> None:
        self.send_command(INPUT_KNOB, 0, 0, 0, event)
