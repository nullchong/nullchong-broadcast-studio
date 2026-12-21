"""Broadcast Studio — 단일 창 + 사이드바 + Dock 패널 (PRD M1)."""
import json
import re
import signal
import sys
import time
from urllib.parse import quote
from pathlib import Path

from PySide6.QtCore import QByteArray, QLoggingCategory, QProcess, QProcessEnvironment, QSettings, Qt, QTimer, QUrl
from PySide6.QtGui import QColor, QDesktopServices, QIcon, QKeySequence, QPalette, QPixmap, QShortcut
from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer
from PySide6.QtNetwork import QNetworkAccessManager, QNetworkReply, QNetworkRequest
from notify import NotifyPanel
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QDockWidget, QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem,
    QMainWindow, QPlainTextEdit, QPushButton, QSlider, QSpinBox, QTabWidget, QVBoxLayout, QWidget,
)

ROOT = Path(__file__).resolve().parent
SERVER_URL = "http://127.0.0.1:8765"
DEFAULT_TOKEN = "change-this-local-token"  # tts/server.py TOKEN과 같아야 함
SOVITS_URL = "http://127.0.0.1:9880"
DEFAULT_SOVITS_DIR = r"C:\bangsong\GPT-SoVITS"  # tts/server.py SOVITS_DIR과 같아야 함
# Google Material Icons (Apache 2.0) 24px path
ICON_PATHS = {
    "pause": "M6 19h4V5H6v14zm8-14v14h4V5h-4z",
    "play_arrow": "M8 5v14l11-7z",
    "skip_next": "M6 18l8.5-6L6 6v12zM16 6v12h2V6h-2z",
    "repeat": "M7 7h10v3l4-4-4-4v3H5v6h2V7zm10 10H7v-3l-4 4 4 4v-3h12v-6h-2v4z",
    "repeat_one": "M7 7h10v3l4-4-4-4v3H5v6h2V7zm10 10H7v-3l-4 4 4 4v-3h12v-6h-2v4zm-4-2V9h-1l-2 1v1h1.5v4H13z",
    "star": "M12 17.27L18.18 21l-1.64-7.03L22 9.24l-7.19-.61L12 2 9.19 8.63 2 9.24l5.46 4.73L5.82 21z",
    "volume_mute": "M7 9v6h4l5 5V4l-5 5H7z",
    "volume_down": "M18.5 12c0-1.77-1.02-3.29-2.5-4.03v8.05c1.48-.73 2.5-2.25 2.5-4.02zM5 9v6h4l5 5V4L9 9H5z",
    "volume_up": "M3 9v6h4l5 5V4L7 9H3zm13.5 3c0-1.77-1.02-3.29-2.5-4.03v8.05c1.48-.73 2.5-2.25 2.5-4.02zM14 3.23v2.06c2.89.86 5 3.54 5 6.71s-2.11 5.85-5 6.71v2.06c4.01-.91 7-4.49 7-8.77s-2.99-7.86-7-8.77z",
    "delete": "M6 19c0 1.1.9 2 2 2h8c1.1 0 2-.9 2-2V7H6v12zM19 4h-3.5l-1-1h-5l-1 1H5v2h14V4z",
}
HEALTH_INTERVAL_MS = 2000
TIMEOUT_MS = 1500


def material_icon(name, color="#e8eaed"):
    svg = f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" width="48" height="48"><path fill="{color}" d="{ICON_PATHS[name]}"/></svg>'
    pm = QPixmap()
    pm.loadFromData(svg.encode(), "SVG")
    return QIcon(pm)


def volume_icon_name(v):
    """음량 0~100을 1/3씩 나눠 아이콘 이름."""
    return "volume_mute" if v <= 33 else "volume_down" if v <= 66 else "volume_up"


def status_text(healthy, own_running, queue_size=0):
    """서버 상태 표시 문자열. healthy: /health 성공 여부, own_running: Studio가 띄운 프로세스 실행 중."""
    if healthy:
        who = "Studio 실행" if own_running else "외부 실행"
        return f"TTS: ON ({who}, 대기 {queue_size})"
    if own_running:
        return "TTS: 응답 없음"
    return "TTS: OFF"


def last_chat_text(last_received, now=None):
    """상태바용 마지막 채팅 수신 시각."""
    if not last_received:
        return "마지막 채팅: -"
    ago = int((now or time.time()) - last_received)
    clock = time.strftime("%H:%M:%S", time.localtime(last_received))
    if ago < 60:
        return f"마지막 채팅: {clock} ({ago}초 전)"
    return f"마지막 채팅: {clock} ({ago // 60}분 전)"


class TtsPanel(QWidget):
    def __init__(self, settings, on_status, on_last_chat):
        super().__init__()
        self.settings = settings
        self.on_status = on_status
        self.on_last_chat = on_last_chat
        self.paused = False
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

        # 대기열
        self.current = QLabel("읽는 중: -")
        self.current.setWordWrap(True)
        self.queue_list = QListWidget()
        self.pause_btn = QPushButton("일시정지")
        self.pause_btn.clicked.connect(lambda: self.control("/resume" if self.paused else "/pause"))
        skip_btn = QPushButton("건너뛰기")
        skip_btn.clicked.connect(lambda: self.control("/skip"))
        clear_btn = QPushButton("대기열 비우기")
        clear_btn.clicked.connect(lambda: self.control("/clear"))
        self.http_chk = QCheckBox("HTTP 메시지 읽기")
        self.http_chk.setChecked(self.settings.value("tts/read_http", True, type=bool))
        self.http_chk.toggled.connect(self._toggle_http)
        self.voice_box = QComboBox()
        self.voice_box.addItem("Windows 기본", "sapi")
        self.voice_box.addItem("내 목소리", "custom")
        self.voice_box.setCurrentIndex(max(0, self.voice_box.findData(self.settings.value("tts/voice", "sapi"))))
        self.voice_box.currentIndexChanged.connect(lambda _: self._set_voice(self.voice_box.currentData()))
        # 내 목소리(GPT-SoVITS API): "내 목소리" 선택 시 자동 실행, "Windows 기본"으로 바꾸면 종료(VRAM 반환)
        self.sovits = QProcess(self)
        self.sovits.setProcessChannelMode(QProcess.MergedChannels)
        self.sovits.readyReadStandardOutput.connect(self._read_sovits)
        self.sovits.finished.connect(lambda code, _s: self._sovits_write(f"[Studio] 내 목소리 API 종료 (코드 {code})"))
        self.sovits_label = QLabel("내 목소리: OFF")
        self.controls = [self.pause_btn, skip_btn, clear_btn]

        self.log = QPlainTextEdit(readOnly=True)
        self.log.setMaximumBlockCount(2000)
        self.sovits_log = QPlainTextEdit(readOnly=True)
        self.sovits_log.setMaximumBlockCount(2000)
        logs = QTabWidget()
        logs.addTab(self.log, "TTS")
        logs.addTab(self.sovits_log, "내 목소리 (SoVITS)")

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
        ctl = QHBoxLayout()
        for b in self.controls:
            ctl.addWidget(b)
        ctl.addWidget(self.http_chk)
        ctl.addWidget(self.voice_box)
        ctl.addWidget(self.sovits_label)
        layout.addWidget(self.current)
        layout.addLayout(ctl)
        # 신청곡 (tts/PRD.md 4.6): 더블클릭 = 링크 열기
        self.song_list = QListWidget()
        self.song_list.itemDoubleClicked.connect(lambda it: QDesktopServices.openUrl(QUrl(it.data(Qt.UserRole))))
        song_del = QPushButton(icon=material_icon("delete"), toolTip="선택 곡 삭제")
        song_del.clicked.connect(self._delete_song)
        songs = QWidget()
        sl = QVBoxLayout(songs)
        sl.setContentsMargins(0, 0, 0, 0)
        # 자동 재생: 목록 맨 위부터 재생, 끝나거나 실패하면 목록에서 지우고 다음 곡
        self.player = QMediaPlayer(self)
        self.audio = QAudioOutput(self)
        self.player.setAudioOutput(self.audio)
        # 소스가 비어 있으면(다음 곡 다운로드 대기 중) 이전 곡 stop/비우기에서 늦게 온 신호 → 무시
        # (안 막으면 받는 중인 곡이 재생 전에 삭제됨)
        self.player.mediaStatusChanged.connect(
            lambda st: st in (QMediaPlayer.EndOfMedia, QMediaPlayer.InvalidMedia)
            and not self.player.source().isEmpty() and self._song_done(st == QMediaPlayer.InvalidMedia))
        self.player.errorOccurred.connect(lambda *_: not self.player.source().isEmpty() and self._song_done(True))
        self.autoplay = True  # 앱 켜면 바로 신청곡 자동 재생
        self.song_url = None  # 재생(또는 준비) 중인 곡 링크
        self.song_done = set()  # 삭제 요청 보낸 곡: 목록 갱신 전 재시작 방지
        self.songs = []  # 마지막으로 받은 신청곡 목록
        self.song_files = {}  # 링크 → 받은 파일 경로 (실패는 None)
        self.fetching = set()  # 다운로드 중인 링크
        # 곡 끝나기 20초 전에 다음 곡을 미리 받아 둠
        self.player.positionChanged.connect(self._prefetch)
        self.play_btn = QPushButton(icon=material_icon("pause"), toolTip="신청곡 일시정지")
        self.play_btn.clicked.connect(self._toggle_play)
        next_btn = QPushButton(icon=material_icon("skip_next"), toolTip="다음 곡")
        next_btn.clicked.connect(lambda: self._song_done())
        # 재생 모드: 한 번 재생(끝나면 삭제) / 전체 반복(끝나면 맨 뒤로) / 한 곡 반복(무한 루프)
        self.mode_box = QComboBox()
        for icon, label, key in (("play_arrow", "한 번 재생", "once"), ("repeat", "전체 반복", "all"),
                                 ("repeat_one", "한 곡 반복", "one")):
            self.mode_box.addItem(material_icon(icon), "", key)
            self.mode_box.setItemData(self.mode_box.count() - 1, label, Qt.ToolTipRole)
        self.mode_box.currentIndexChanged.connect(lambda _: (
            self.settings.setValue("tts/song_mode", self.mode_box.currentData()),
            self.player.setLoops(QMediaPlayer.Infinite if self.mode_box.currentData() == "one" else 1)))
        self.mode_box.setCurrentIndex(max(0, self.mode_box.findData(self.settings.value("tts/song_mode", "once"))))
        self.player.setLoops(QMediaPlayer.Infinite if self.mode_box.currentData() == "one" else 1)
        fav_btn = QPushButton(icon=material_icon("star"), toolTip="즐겨찾기 추가")
        fav_btn.clicked.connect(self._add_fav)
        vol = QSlider(Qt.Horizontal, minimum=0, maximum=100, singleStep=1, pageStep=1)
        vol.setMinimumWidth(100)
        vol.setMaximumWidth(150)
        vol_num = QSpinBox(minimum=0, maximum=100)
        vol_icon = QLabel(pixmap=material_icon("volume_mute").pixmap(20, 20))
        vol_num.valueChanged.connect(vol.setValue)
        vol.valueChanged.connect(lambda v: (
            self.audio.setVolume(v / 100), self.settings.setValue("tts/song_volume", v), vol_num.setValue(v),
            vol_icon.setPixmap(material_icon(volume_icon_name(v)).pixmap(20, 20))))
        vol.setValue(self.settings.value("tts/song_volume", 50, type=int))
        self.audio.setVolume(vol.value() / 100)
        self.now_playing = QLabel("재생 중: -")
        prow = QHBoxLayout()
        for w in (self.play_btn, next_btn, self.mode_box, fav_btn, song_del, vol_icon, vol_num, vol):
            prow.addWidget(w)
        prow.addStretch()
        sl.addWidget(self.now_playing)
        sl.addWidget(self.song_list, 1)
        sl.addLayout(prow)
        # 즐겨찾기: studio.ini에 JSON으로 저장, 더블클릭 = 신청곡 큐 맨 뒤에 추가
        self.favs = json.loads(self.settings.value("tts/favorites", "[]"))
        self.fav_list = QListWidget()
        self.fav_list.itemDoubleClicked.connect(lambda it: self._song_post(
            "/requests/add", self.favs[self.fav_list.row(it)]))
        fav_del = QPushButton("즐겨찾기 해제")
        fav_del.clicked.connect(self._del_fav)
        favs = QWidget()
        fl = QVBoxLayout(favs)
        fl.setContentsMargins(0, 0, 0, 0)
        fl.addWidget(self.fav_list, 1)
        fl.addWidget(fav_del)
        self._show_favs()
        lists = QTabWidget()
        lists.addTab(self.queue_list, "대기열")
        lists.addTab(songs, "신청곡 (더블클릭: 링크 열기)")
        lists.addTab(favs, "즐겨찾기 (더블클릭: 큐에 추가)")
        layout.addWidget(lists, 1)
        layout.addWidget(logs, 1)

        self.timer = QTimer(self, interval=HEALTH_INTERVAL_MS, timeout=self.check_health)
        self.timer.start()
        self.start_server()  # 실행 시 자동 시작 (이미 떠 있으면 연결만)
        self._ensure_sovits(self.voice_box.currentData())

    # --- 헬퍼 ---
    def _own_running(self):
        return self.proc.state() != QProcess.NotRunning

    def _write(self, line):
        self.log.appendPlainText(line)

    def _sovits_write(self, line):
        self.sovits_log.appendPlainText(line)

    def _request(self, path):
        req = QNetworkRequest(QUrl(SERVER_URL + path))
        req.setTransferTimeout(TIMEOUT_MS)
        return req

    def _post(self, path, payload):
        req = self._request(path)
        req.setHeader(QNetworkRequest.ContentTypeHeader, "application/json")
        req.setRawHeader(b"X-TTS-Token", self.settings.value("tts/token", DEFAULT_TOKEN).encode())
        return self.net.post(req, QByteArray(json.dumps(payload, ensure_ascii=False).encode("utf-8")))

    def _set_status(self, data):
        healthy = bool(data and data.get("ok"))
        items = data.get("items", []) if healthy else []
        text = status_text(healthy, self._own_running(), len(items))
        if healthy and data.get("paused"):
            text += " · 일시정지"
        self.status.setText(text)
        self.on_status(text)
        self.on_last_chat(last_chat_text(data.get("last_received") if healthy else None))
        self.start_btn.setEnabled(not healthy and not self._own_running())
        self.stop_btn.setEnabled(self._own_running())

        # 서버 재시작 등으로 값이 어긋나면 체크박스 기준으로 맞춤
        if healthy and data.get("read_http", True) != self.http_chk.isChecked():
            self._toggle_http(self.http_chk.isChecked())
        if healthy and data.get("voice", "sapi") != self.voice_box.currentData():
            self._set_voice(self.voice_box.currentData())
        self.paused = healthy and bool(data.get("paused"))
        self.pause_btn.setText("재개" if self.paused else "일시정지")
        for b in self.controls:
            b.setEnabled(healthy)
        self.current.setText(f"읽는 중: {(data.get('current') if healthy else None) or '-'}")
        labels = [f"[{i.get('platform', '?')}] {i.get('text', '')}" for i in items]
        if labels != [self.queue_list.item(n).text() for n in range(self.queue_list.count())]:
            self.queue_list.clear()
            self.queue_list.addItems(labels)
        songs = data.get("requests", []) if healthy else []
        song_labels = [f"{s['title']} ({s['duration'] // 60}:{s['duration'] % 60:02d}) - {s['nick']} "
                       f"{time.strftime('%H:%M', time.localtime(s['time']))}" for s in songs]
        if song_labels != [self.song_list.item(n).text() for n in range(self.song_list.count())]:
            self.song_list.clear()
            for label, s in zip(song_labels, songs):
                it = QListWidgetItem(label)
                it.setData(Qt.UserRole, s["url"])
                self.song_list.addItem(it)
        self.songs = songs
        # 서버 목록에서 빠진 곡은 잊음: 안 그러면 같은 곡을 재신청하거나 즐겨찾기로 넣어도 영영 건너뜀
        self.song_done &= {s["url"] for s in songs}
        # 오버레이용: 실제 재생 중인 곡을 서버에 알림 (서버 재시작에도 다시 맞춰짐)
        playing = "" if self.player.source().isEmpty() else (self.song_url or "")
        if healthy and data.get("playing", "") != playing:
            r = self._post("/requests/playing", {"url": playing})
            r.finished.connect(r.deleteLater)
        self._song_next(songs)

    @staticmethod
    def _parse(reply):
        if reply.error() != QNetworkReply.NoError:
            return None
        try:
            return json.loads(bytes(reply.readAll()).decode("utf-8"))
        except ValueError:
            return None

    # --- 상태 확인 (/queue가 /health 정보를 포함) ---
    def check_health(self, then=None):
        self._check_sovits()
        reply = self.net.get(self._request("/queue"))

        def done():
            data = self._parse(reply)
            reply.deleteLater()
            self._set_status(data)
            if then:
                then(bool(data and data.get("ok")))

        reply.finished.connect(done)

    def control(self, path):
        reply = self._post(path, {})

        def done():
            data = self._parse(reply)
            reply.deleteLater()
            if data is None:
                self._write(f"[Studio] {path} 실패: {reply.errorString()}")
            else:
                if path == "/clear":
                    self._write(f"[Studio] 대기열 {data.get('result', 0)}건 삭제")
                self._set_status(data)

        reply.finished.connect(done)

    def _toggle_play(self):
        self.autoplay = not self.autoplay
        self.play_btn.setIcon(material_icon("pause" if self.autoplay else "play_arrow"))
        self.play_btn.setToolTip("신청곡 일시정지" if self.autoplay else "신청곡 재생")
        if not self.autoplay:
            self.player.pause()
        elif self.player.playbackState() == QMediaPlayer.PausedState:
            self.player.play()

    def _song_next(self, songs):
        if not self.autoplay or self.song_url:
            return
        song = next((s for s in songs if s["url"] not in self.song_done), None)
        if not song:
            self.now_playing.setText("재생 중: -")
            return
        self.song_url = song["url"]
        if song["url"] in self.song_files:  # 미리 받아 둔 곡
            self._play(song)
        else:
            self.now_playing.setText(f"재생 준비: {song['title']}")
            self._fetch(song)

    def _prefetch(self, pos):
        dur = self.player.duration()
        if not dur or dur - pos > 20000:
            return
        # 바로 다음 곡 하나만: 여러 곡을 받으면 서버가 최신 파일만 남기고 지워 미리 받은 곡이 사라짐
        song = next((s for s in self.songs if s["url"] not in self.song_done and s["url"] != self.song_url), None)
        if song and song["url"] not in self.song_files:
            self._fetch(song)

    def _fetch(self, song):
        url = song["url"]
        if url in self.fetching:
            return
        self.fetching.add(url)
        req = self._request("/stream?url=" + quote(url, safe=""))
        req.setTransferTimeout(120000)  # yt-dlp 다운로드 수 초~수십 초
        reply = self.net.get(req)

        def done():
            data = self._parse(reply)
            reply.deleteLater()
            self.fetching.discard(url)
            self.song_files[url] = data["stream"] if data and data.get("ok") else None
            # 받는 동안 이 곡 차례가 됐으면 바로 재생 ('다음 곡'으로 넘겼으면 받아만 둠)
            if self.song_url == url and self.player.source().isEmpty():
                self._play(song)

        reply.finished.connect(done)

    def _play(self, song):
        path = self.song_files.pop(song["url"])
        if not path:
            self._write(f"[신청곡] 재생 실패, 건너뜀: {song['title']}")
            self._song_done(True)
            return
        self.now_playing.setText(f"재생 중: {song['title']} ({song['nick']})")
        self.player.setSource(QUrl.fromLocalFile(path))
        if self.autoplay:
            self.player.play()

    def _song_done(self, failed=False):
        url, self.song_url = self.song_url, None
        if not url:
            return
        self.song_done.add(url)
        self.player.stop()
        self.player.setSource(QUrl())
        self.now_playing.setText("재생 중: -")
        # 전체 반복이면 맨 뒤로 (재생 실패한 곡은 무한 반복 막으려고 삭제)
        if self.mode_box.currentData() == "all" and not failed:
            self._song_post("/requests/requeue", {"url": url}, lambda: self.song_done.discard(url))
        else:
            self._song_post("/requests/delete", {"url": url})

    def _song_post(self, path, payload, before=None):
        reply = self._post(path, payload)

        def done():
            data = self._parse(reply)
            reply.deleteLater()
            if before:
                before()
            if data:
                self._set_status(data)

        reply.finished.connect(done)

    def _delete_song(self):
        it = self.song_list.currentItem()
        if it:
            self._song_post("/requests/delete", {"url": it.data(Qt.UserRole)})

    def _show_favs(self):
        self.settings.setValue("tts/favorites", json.dumps(self.favs, ensure_ascii=False))
        self.fav_list.clear()
        self.fav_list.addItems(f"{f['title']} ({f['duration'] // 60}:{f['duration'] % 60:02d})" for f in self.favs)

    def _add_fav(self):
        it = self.song_list.currentItem()
        song = it and next((s for s in self.songs if s["url"] == it.data(Qt.UserRole)), None)
        if song and all(f["url"] != song["url"] for f in self.favs):
            self.favs.append({k: song[k] for k in ("title", "url", "duration")})
            self._show_favs()

    def _del_fav(self):
        row = self.fav_list.currentRow()
        if row >= 0:
            del self.favs[row]
            self._show_favs()

    def _toggle_http(self, on):
        self.settings.setValue("tts/read_http", on)
        reply = self._post("/http/on" if on else "/http/off", {})
        reply.finished.connect(reply.deleteLater)

    def _set_voice(self, voice):
        self.settings.setValue("tts/voice", voice)
        self._ensure_sovits(voice)
        reply = self._post(f"/voice/{voice}", {})
        reply.finished.connect(reply.deleteLater)

    # --- 내 목소리 API ---
    def _sovits_running(self):
        return self.sovits.state() != QProcess.NotRunning

    def _check_sovits(self, then=None):
        req = QNetworkRequest(QUrl(SOVITS_URL + "/docs"))
        req.setTransferTimeout(TIMEOUT_MS)
        reply = self.net.get(req)

        def done():
            up = reply.error() == QNetworkReply.NoError
            reply.deleteLater()
            state = "ON" if up else "준비 중" if self._sovits_running() else "OFF"
            self.sovits_label.setText(f"내 목소리: {state}")
            if then:
                then(up)

        reply.finished.connect(done)

    def _ensure_sovits(self, voice):
        if voice != "custom":
            if self._sovits_running():
                self._sovits_write("[Studio] 내 목소리 API 종료")
                self.sovits.kill()
            return
        # 이미 떠 있으면(go-api.bat 단독 실행 포함) 새로 띄우지 않음
        if not self._sovits_running():
            self._check_sovits(then=lambda up: None if up or self._sovits_running() else self._spawn_sovits())

    def _spawn_sovits(self):
        root = Path(self.settings.value("tts/sovits_dir", DEFAULT_SOVITS_DIR))
        python = root / "runtime" / "python.exe"
        if not python.exists():
            self._sovits_write(f"[Studio] 내 목소리 API 실행 불가: {python} 없음")
            return
        env = QProcessEnvironment.systemEnvironment()
        env.insert("PATH", f"{root / 'runtime'};{env.value('PATH')}")
        env.insert("PYTHONUNBUFFERED", "1")
        env.insert("PYTHONIOENCODING", "utf-8")
        self.sovits.setProcessEnvironment(env)
        self.sovits.setWorkingDirectory(str(root))
        self._sovits_write("[Studio] 내 목소리 API 시작 (약 30초 소요)")
        self.sovits.start(str(python), ["-I", "api_v2.py", "-a", "127.0.0.1", "-p", "9880"])
        self.sovits_label.setText("내 목소리: 준비 중")

    def _read_sovits(self):
        text = bytes(self.sovits.readAllStandardOutput()).decode("utf-8", "replace")
        for line in text.splitlines():
            if re.search(r'HTTP/1\.\d" [23]\d\d', line):  # 정상 요청 access log 생략, 4xx/5xx만 표시
                continue
            self._sovits_write(line)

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
        self._set_status(None)

    def stop_server(self):
        if self._own_running():
            self._write("[Studio] 서버 정지")
            self.proc.kill()  # 강제 종료: 남은 대기열은 버려짐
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
        reply = self._post("/speak", {"text": text, "platform": "studio"})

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
        if self._sovits_running():
            self.sovits.kill()
            self.sovits.waitForFinished(2000)


class MainWindow(QMainWindow):
    MODULES = [("tts", "TTS Bot"), ("notify", "알림"), ("chat", "Chat Manager"), ("audio", "Audio Manager"), ("obs", "OBS Controller")]

    def __init__(self):
        super().__init__()
        self.setWindowTitle("Broadcast Studio")
        self.resize(1200, 760)
        self.settings = QSettings(str(ROOT / "studio.ini"), QSettings.IniFormat)
        self.setDockNestingEnabled(True)

        self.status_label = QLabel("TTS: OFF")
        self.chat_label = QLabel("마지막 채팅: -")
        self.statusBar().addPermanentWidget(self.chat_label)
        self.statusBar().addPermanentWidget(self.status_label)

        # 사이드바 dock (다른 패널처럼 닫기, 떼어내기, 보기 메뉴로 다시 켜기 가능)
        self.sidebar = QListWidget()
        for mid, name in self.MODULES:
            item = QListWidgetItem(name if mid in ("tts", "notify") else f"{name} (준비 중)")
            item.setData(Qt.UserRole, mid)
            if mid not in ("tts", "notify"):
                item.setFlags(Qt.NoItemFlags)
            self.sidebar.addItem(item)
        self.sidebar.itemClicked.connect(lambda it: self.open_module(it.data(Qt.UserRole)))
        side = QDockWidget("모듈")
        side.setObjectName("dock_sidebar")
        side.setWidget(self.sidebar)
        self.addDockWidget(Qt.LeftDockWidgetArea, side)

        # 모듈 dock: 모듈당 하나만 생성
        self.tts = TtsPanel(self.settings, self.status_label.setText, self.chat_label.setText)
        self.notify = NotifyPanel(self.settings)
        self.docks = {
            "sidebar": side,
            "tts": self._make_dock("tts", "TTS Bot", self.tts),
            "notify": self._make_dock("notify", "알림", self.notify),
        }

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
        self.notify.shutdown()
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
    QLoggingCategory.setFilterRules("qt.text.font.db=false")  # 폰트 OpenType 경고 숨김 (동작 영향 없음)
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    app.setPalette(dark_palette())
    # 터미널 Ctrl+C: 창을 닫아 서버까지 정리 (타이머로 파이썬이 신호를 받을 틈을 줌)
    signal.signal(signal.SIGINT, lambda *_: app.closeAllWindows())
    restart, term_keys = [], []

    def do_restart():
        restart.append(1)
        app.closeAllWindows()

    def poll():  # 터미널 Ctrl+R은 스레드가 쌓고 메인 스레드가 처리
        if term_keys:
            term_keys.clear()
            do_restart()

    QTimer(app, interval=200, timeout=poll).start()
    if sys.platform == "win32" and sys.stdin and sys.stdin.isatty():
        import msvcrt
        import threading

        def read_keys():
            while True:
                if msvcrt.getwch() == "\x12":  # Ctrl+R
                    term_keys.append(1)

        threading.Thread(target=read_keys, daemon=True).start()
    while True:
        restart.clear()
        win = MainWindow()
        QShortcut(QKeySequence("Ctrl+R"), win, do_restart)
        win.show()
        code = app.exec()
        if not restart:
            sys.exit(code)


if __name__ == "__main__":
    main()
