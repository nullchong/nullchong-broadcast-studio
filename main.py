"""Broadcast Studio — 단일 창 + 사이드바 + Dock 패널 (PRD M1)."""
import json
import sys
from pathlib import Path

from PySide6.QtCore import QByteArray, QProcess, QProcessEnvironment, QSettings, Qt, QTimer, QUrl
from PySide6.QtGui import QColor, QPalette
from PySide6.QtNetwork import QNetworkAccessManager, QNetworkReply, QNetworkRequest
from PySide6.QtWidgets import (
    QApplication, QDockWidget, QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem,
    QMainWindow, QPlainTextEdit, QPushButton, QVBoxLayout, QWidget,
)

ROOT = Path(__file__).resolve().parent
SERVER_URL = "http://127.0.0.1:8765"
DEFAULT_TOKEN = "change-this-local-token"  # tts/server.py TOKEN과 같아야 함
HEALTH_INTERVAL_MS = 2000
TIMEOUT_MS = 1500


def status_text(healthy, own_running, queue_size=0):
    """서버 상태 표시 문자열. healthy: /health 성공 여부, own_running: Studio가 띄운 프로세스 실행 중."""
    if healthy:
        who = "Studio 실행" if own_running else "외부 실행"
        return f"TTS: ON ({who}, 대기 {queue_size})"
    if own_running:
        return "TTS: 응답 없음"
    return "TTS: OFF"


class TtsPanel(QWidget):
    def __init__(self, settings, on_status):
        super().__init__()
        self.settings = settings
        self.on_status = on_status
        self.net = QNetworkAccessManager(self)
        self.proc = QProcess(self)
        self.proc.setProcessChannelMode(QProcess.MergedChannels)
        self.proc.readyReadStandardOutput.connect(self._read_output)
        self.proc.finished.connect(self._on_finished)

        self.status = QLabel("TTS: OFF")
        self.start_btn = QPushButton("서버 시작")
        self.stop_btn = QPushButton("서버 정지")
        self.stop_btn.setEnabled(False)
        self.start_btn.clicked.connect(self.start_server)
        self.stop_btn.clicked.connect(self.stop_server)

        self.input = QLineEdit(placeholderText="테스트 문장 입력 후 Enter")
        self.input.returnPressed.connect(self.speak)
        send_btn = QPushButton("읽기")
        send_btn.clicked.connect(self.speak)

        self.log = QPlainTextEdit(readOnly=True)
        self.log.setMaximumBlockCount(2000)

        top = QHBoxLayout()
        top.addWidget(self.status, 1)
        top.addWidget(self.start_btn)
        top.addWidget(self.stop_btn)
        say = QHBoxLayout()
        say.addWidget(self.input, 1)
        say.addWidget(send_btn)
        layout = QVBoxLayout(self)
        layout.addLayout(top)
        layout.addLayout(say)
        layout.addWidget(self.log, 1)

        self.timer = QTimer(self, interval=HEALTH_INTERVAL_MS, timeout=self.check_health)
        self.timer.start()
        self.check_health()

    # --- 헬퍼 ---
    def _own_running(self):
        return self.proc.state() != QProcess.NotRunning

    def _write(self, line):
        self.log.appendPlainText(line)

    def _request(self, path):
        req = QNetworkRequest(QUrl(SERVER_URL + path))
        req.setTransferTimeout(TIMEOUT_MS)
        return req

    def _set_status(self, healthy, queue_size=0):
        text = status_text(healthy, self._own_running(), queue_size)
        self.status.setText(text)
        self.on_status(text)
        self.start_btn.setEnabled(not healthy and not self._own_running())
        self.stop_btn.setEnabled(self._own_running())

    # --- 상태 확인 ---
    def check_health(self, then=None):
        reply = self.net.get(self._request("/health"))

        def done():
            healthy, size = False, 0
            if reply.error() == QNetworkReply.NoError:
                try:
                    data = json.loads(bytes(reply.readAll()).decode("utf-8"))
                    healthy, size = bool(data.get("ok")), int(data.get("queue_size", 0))
                except (ValueError, TypeError):
                    pass
            reply.deleteLater()
            self._set_status(healthy, size)
            if then:
                then(healthy)

        reply.finished.connect(done)

    # --- 서버 제어 ---
    def start_server(self):
        self.start_btn.setEnabled(False)
        # 이미 떠 있는 서버(단독 실행)가 있으면 새로 띄우지 않고 연결만 함
        self.check_health(then=lambda healthy: None if healthy else self._spawn())

    def _spawn(self):
        script = ROOT / "tts" / "server.py"
        env = QProcessEnvironment.systemEnvironment()
        env.insert("PYTHONUNBUFFERED", "1")
        env.insert("PYTHONIOENCODING", "utf-8")
        self.proc.setProcessEnvironment(env)
        self.proc.setWorkingDirectory(str(script.parent))
        self._write(f"[Studio] 서버 시작: {script}")
        self.proc.start(sys.executable, [str(script)])
        self._set_status(False)

    def stop_server(self):
        if self._own_running():
            self._write("[Studio] 서버 정지")
            self.proc.kill()  # ponytail: 강제 종료. 대기열 비우기 정책이 필요하면 M2의 /clear 후 종료로 변경
            self.proc.waitForFinished(2000)

    def _read_output(self):
        text = bytes(self.proc.readAllStandardOutput()).decode("utf-8", "replace")
        for line in text.splitlines():
            self._write(line)

    def _on_finished(self, code, _status):
        self._write(f"[Studio] 서버 종료 (코드 {code})")
        self.check_health()

    # --- 테스트 문장 ---
    def speak(self):
        text = self.input.text().strip()
        if not text:
            return
        req = self._request("/speak")
        req.setHeader(QNetworkRequest.ContentTypeHeader, "application/json")
        req.setRawHeader(b"X-TTS-Token", self.settings.value("tts/token", DEFAULT_TOKEN).encode())
        body = QByteArray(json.dumps({"text": text, "platform": "studio"}, ensure_ascii=False).encode("utf-8"))
        reply = self.net.post(req, body)

        def done():
            if reply.error() == QNetworkReply.NoError:
                self._write(f"[Studio] 전송: {text}")
                self.input.clear()
            else:
                self._write(f"[Studio] 전송 실패: {reply.errorString()}")
            reply.deleteLater()

        reply.finished.connect(done)

    def shutdown(self):
        self.timer.stop()
        self.stop_server()


class MainWindow(QMainWindow):
    MODULES = [("tts", "TTS Bot"), ("chat", "Chat Manager"), ("audio", "Audio Manager"), ("obs", "OBS Controller")]

    def __init__(self):
        super().__init__()
        self.setWindowTitle("Broadcast Studio")
        self.resize(1200, 760)
        self.settings = QSettings(str(ROOT / "studio.ini"), QSettings.IniFormat)
        self.setDockNestingEnabled(True)

        self.status_label = QLabel("TTS: OFF")
        self.statusBar().addPermanentWidget(self.status_label)

        # 사이드바: 고정 dock
        self.sidebar = QListWidget()
        for mid, name in self.MODULES:
            item = QListWidgetItem(name if mid == "tts" else f"{name} (준비 중)")
            item.setData(Qt.UserRole, mid)
            if mid != "tts":
                item.setFlags(Qt.NoItemFlags)
            self.sidebar.addItem(item)
        self.sidebar.itemClicked.connect(lambda it: self.open_module(it.data(Qt.UserRole)))
        side = QDockWidget("모듈")
        side.setObjectName("dock_sidebar")
        side.setWidget(self.sidebar)
        side.setFeatures(QDockWidget.NoDockWidgetFeatures)
        self.addDockWidget(Qt.LeftDockWidgetArea, side)

        # 모듈 dock: 모듈당 하나만 생성
        self.tts = TtsPanel(self.settings, self.status_label.setText)
        self.docks = {"tts": self._make_dock("tts", "TTS Bot", self.tts)}

        placeholder = QLabel("사이드바에서 모듈을 여세요", alignment=Qt.AlignCenter)
        self.setCentralWidget(placeholder)

        # 보기 메뉴: 패널 켜기/끄기 + 배치 초기화
        self.default_state = self.saveState()
        view = self.menuBar().addMenu("보기(&V)")
        for dock in self.docks.values():
            view.addAction(dock.toggleViewAction())
        view.addSeparator()
        view.addAction("패널 배치 초기화", self.reset_layout)

        geo, state = self.settings.value("window/geometry"), self.settings.value("window/state")
        if geo:
            self.restoreGeometry(geo)
        if state:
            self.restoreState(state)

    def _make_dock(self, mid, title, widget):
        dock = QDockWidget(title, self)
        dock.setObjectName(f"dock_{mid}")  # restoreState에 필요
        dock.setWidget(widget)
        self.addDockWidget(Qt.RightDockWidgetArea, dock)
        return dock

    def open_module(self, mid):
        dock = self.docks.get(mid)
        if dock:
            if dock.isHidden() and dock.isFloating():
                dock.setFloating(False)  # 떼어낸 채 닫힌 패널은 창 뒤/밖에 뜰 수 있어 다시 붙여서 엶
            dock.show()
            dock.raise_()

    def reset_layout(self):
        for dock in self.docks.values():
            dock.setFloating(False)
        self.restoreState(self.default_state)
        for dock in self.docks.values():
            dock.show()

    def closeEvent(self, event):
        self.settings.setValue("window/geometry", self.saveGeometry())
        self.settings.setValue("window/state", self.saveState())
        self.tts.shutdown()
        super().closeEvent(event)


def dark_palette():
    p = QPalette()
    for role, color in [
        (QPalette.Window, "#202124"), (QPalette.WindowText, "#e8eaed"), (QPalette.Base, "#17181a"),
        (QPalette.AlternateBase, "#2a2b2e"), (QPalette.Text, "#e8eaed"), (QPalette.Button, "#2d2e31"),
        (QPalette.ButtonText, "#e8eaed"), (QPalette.Highlight, "#5b8def"), (QPalette.HighlightedText, "#ffffff"),
        (QPalette.ToolTipBase, "#2d2e31"), (QPalette.ToolTipText, "#e8eaed"), (QPalette.PlaceholderText, "#8a8d91"),
    ]:
        p.setColor(role, QColor(color))
    p.setColor(QPalette.Disabled, QPalette.Text, QColor("#6b6e72"))
    p.setColor(QPalette.Disabled, QPalette.ButtonText, QColor("#6b6e72"))
    return p


def main():
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    app.setPalette(dark_palette())
    win = MainWindow()
    win.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
