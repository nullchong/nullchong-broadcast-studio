"""신청곡 패널: 목록, 자동 재생, 즐겨찾기 (tts/PRD.md 4.6). 서버 상태는 TtsPanel 조회 결과를 apply_snapshot()로 받음."""
import json
import time
from urllib.parse import quote

from PySide6.QtCore import QRect, Qt, QTimer, QUrl
from PySide6.QtGui import QCursor, QDesktopServices, QIcon, QPixmap
from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer
from PySide6.QtNetwork import QNetworkAccessManager
from PySide6.QtWidgets import (
    QApplication, QComboBox, QHBoxLayout, QLabel, QListWidget, QListWidgetItem, QPushButton, QSlider, QSpinBox,
    QTabWidget, QToolTip, QVBoxLayout, QWidget,
)

from studio_api import api_post, api_post_quiet, api_request, flash, parse_reply, reply_error

# Google Material Icons (Apache 2.0) 24px path
ICON_PATHS = {
    "pause": "M6 19h4V5H6v14zm8-14v14h4V5h-4z",
    "play_arrow": "M8 5v14l11-7z",
    "skip_next": "M6 18l8.5-6L6 6v12zM16 6v12h2V6h-2z",
    "stop": "M6 6h12v12H6z",
    "repeat": "M7 7h10v3l4-4-4-4v3H5v6h2V7zm10 10H7v-3l-4 4 4 4v-3h12v-6h-2v4z",
    "repeat_one": "M7 7h10v3l4-4-4-4v3H5v6h2V7zm10 10H7v-3l-4 4 4 4v-3h12v-6h-2v4zm-4-2V9h-1l-2 1v1h1.5v4H13z",
    "star": "M12 17.27L18.18 21l-1.64-7.03L22 9.24l-7.19-.61L12 2 9.19 8.63 2 9.24l5.46 4.73L5.82 21z",
    "volume_mute": "M7 9v6h4l5 5V4l-5 5H7z",
    "volume_down": "M18.5 12c0-1.77-1.02-3.29-2.5-4.03v8.05c1.48-.73 2.5-2.25 2.5-4.02zM5 9v6h4l5 5V4L9 9H5z",
    "volume_up": "M3 9v6h4l5 5V4L7 9H3zm13.5 3c0-1.77-1.02-3.29-2.5-4.03v8.05c1.48-.73 2.5-2.25 2.5-4.02zM14 3.23v2.06c2.89.86 5 3.54 5 6.71s-2.11 5.85-5 6.71v2.06c4.01-.91 7-4.49 7-8.77s-2.99-7.86-7-8.77z",
    "delete": "M6 19c0 1.1.9 2 2 2h8c1.1 0 2-.9 2-2V7H6v12zM19 4h-3.5l-1-1h-5l-1 1H5v2h14V4z",
}


def material_icon(name, color="#e8eaed"):
    svg = f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" width="48" height="48"><path fill="{color}" d="{ICON_PATHS[name]}"/></svg>'
    pm = QPixmap()
    pm.loadFromData(svg.encode(), "SVG")
    return QIcon(pm)


def volume_icon_name(v):
    """음량 0~100을 1/3씩 나눠 아이콘 이름."""
    return "volume_mute" if v <= 33 else "volume_down" if v <= 66 else "volume_up"


def fmt_duration(seconds):
    """곡 길이 표시: 185 → '3:05'."""
    return f"{seconds // 60}:{seconds % 60:02d}"


def song_label(s):
    """목록 표시: '제목 (3:05) - 닉네임 14:30'."""
    return f"{s['title']} ({fmt_duration(s['duration'])}) - {s['nick']} {time.strftime('%H:%M', time.localtime(s['time']))}"


def fill_songs(widget, songs):
    """곡 목록 위젯 갱신 (내용이 같으면 그대로 둬서 선택 유지). 항목 데이터 = 링크."""
    labels = [song_label(s) for s in songs]
    if labels == [widget.item(n).text() for n in range(widget.count())]:
        return
    widget.clear()
    for label, s in zip(labels, songs):
        it = QListWidgetItem(label)
        it.setData(Qt.UserRole, s["url"])
        widget.addItem(it)


class SongList(QListWidget):
    """곡 목록 (항목 데이터 = 링크): 우클릭 = 브라우저로 열기, 우더블클릭 = 링크 복사."""
    def __init__(self):
        super().__init__()
        self.link = ""
        self.double = False
        # 더블클릭인지 알 수 있을 때까지 기다렸다가 열기
        self.open_timer = QTimer(self, singleShot=True)
        self.open_timer.timeout.connect(lambda: QDesktopServices.openUrl(QUrl(self.link)))

    def mousePressEvent(self, e):
        super().mousePressEvent(e)
        it = self.itemAt(e.position().toPoint())
        if e.button() == Qt.RightButton and it:
            self.link = it.data(Qt.UserRole)
            self.open_timer.start(QApplication.doubleClickInterval())

    def mouseDoubleClickEvent(self, e):
        self.open_timer.stop()
        self.double = True

    def mouseReleaseEvent(self, e):
        super().mouseReleaseEvent(e)
        if not self.double:
            return
        # 더블클릭 동작은 버튼을 뗄 때 실행: 누를 때 툴팁을 띄우면 떼는 순간 Qt가 바로 숨김
        self.double = False
        it = self.itemAt(e.position().toPoint())
        if it and e.button() == Qt.LeftButton:
            self.itemDoubleClicked.emit(it)
        elif it and e.button() == Qt.RightButton:
            QApplication.clipboard().setText(it.data(Qt.UserRole))
            QToolTip.showText(QCursor.pos(), "링크 복사됨", self, QRect(), 3000)


class SongPanel(QWidget):
    # studio.ini 키는 TTS 패널 시절 그대로 (tts/song_mode, tts/song_volume, tts/favorites): 기존 설정 보존
    def __init__(self, settings, log):
        super().__init__()
        self.settings = settings
        self.log = log
        self.net = QNetworkAccessManager(self)

        # 신청곡 목록: 더블클릭 = 즐겨찾기 추가
        self.song_list = SongList()
        self.song_list.itemDoubleClicked.connect(lambda _: self._add_fav())
        self.song_del = QPushButton(icon=material_icon("delete"), toolTip="선택 곡 삭제")
        self.song_del.clicked.connect(self._delete_song)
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
        self.next_btn = QPushButton(icon=material_icon("skip_next"), toolTip="다음 곡")
        self.next_btn.clicked.connect(lambda: self._song_done(btn=self.next_btn))
        # 켜 두면 지금 곡이 끝날 때 자동 재생을 멈춤 (한 번 쓰면 꺼짐)
        self.stop_after = QPushButton(icon=material_icon("stop"), toolTip="현재 곡까지만 재생하고 멈추기", checkable=True)
        self.stop_after.toggled.connect(lambda _: self._set_mode())
        # 재생 모드: 한 번 재생(끝나면 삭제) / 전체 반복(끝나면 맨 뒤로) / 한 곡 반복(무한 루프)
        self.mode_box = QComboBox()
        for icon, label, key in (("play_arrow", "한 번 재생", "once"), ("repeat", "전체 반복", "all"),
                                 ("repeat_one", "한 곡 반복", "one")):
            self.mode_box.addItem(material_icon(icon), "", key)
            self.mode_box.setItemData(self.mode_box.count() - 1, label, Qt.ToolTipRole)
        self.mode_box.currentIndexChanged.connect(lambda _: self._set_mode())
        self.mode_box.setCurrentIndex(max(0, self.mode_box.findData(self.settings.value("tts/song_mode", "once"))))
        self._set_mode()
        self.fav_btn = QPushButton(icon=material_icon("star"), toolTip="즐겨찾기 추가")
        self.fav_btn.clicked.connect(self._add_fav)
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
        for w in (self.play_btn, self.next_btn, self.stop_after, self.mode_box, self.fav_btn, self.song_del, vol_icon, vol_num, vol):
            prow.addWidget(w)
        prow.addStretch()

        # 신청 내역: 서버가 큐에 들어간 곡을 최근 20곡까지 보관 (최신이 위), 더블클릭 = 신청곡 큐 맨 뒤에 추가
        self.history = []
        self.history_list = SongList()
        self.history_list.itemDoubleClicked.connect(lambda it: self._song_post(
            "/requests/add", self.history[self.history_list.row(it)]))

        # 즐겨찾기: studio.ini에 JSON으로 저장, 더블클릭 = 신청곡 큐 맨 뒤에 추가
        self.favs = json.loads(self.settings.value("tts/favorites", "[]"))
        self.fav_list = SongList()
        self.fav_list.itemDoubleClicked.connect(lambda it: self._song_post(
            "/requests/add", self.favs[self.fav_list.row(it)]))
        self.fav_del = QPushButton("즐겨찾기 해제")
        self.fav_del.clicked.connect(self._del_fav)
        favs = QWidget()
        fl = QVBoxLayout(favs)
        fl.setContentsMargins(0, 0, 0, 0)
        fl.addWidget(self.fav_list, 1)
        fl.addWidget(self.fav_del)
        self._show_favs()

        tabs = QTabWidget()
        tabs.addTab(self.song_list, "신청곡")
        tabs.addTab(self.history_list, "신청내역")
        tabs.addTab(favs, "즐겨찾기")
        layout = QVBoxLayout(self)
        layout.addLayout(prow)  # 독 제목 바로 아래
        layout.addWidget(self.now_playing)
        layout.addWidget(tabs, 1)

    def apply_snapshot(self, data):
        """서버 /queue 스냅샷 반영 (None = 서버 응답 없음)."""
        songs = (data or {}).get("requests", [])
        fill_songs(self.song_list, songs)
        if data:  # 서버가 꺼져도 마지막 내역은 남겨 둠
            self.history = data.get("history", [])[::-1]
            fill_songs(self.history_list, self.history)
        self.songs = songs
        # 서버 목록에서 빠진 곡은 잊음: 안 그러면 같은 곡을 재신청하거나 즐겨찾기로 넣어도 영영 건너뜀
        self.song_done &= {s["url"] for s in songs}
        # 오버레이용: 실제 재생 중인 곡을 서버에 알림 (서버 재시작에도 다시 맞춰짐)
        playing = "" if self.player.source().isEmpty() else (self.song_url or "")
        if data and data.get("playing", "") != playing:
            api_post_quiet(self.net, self.settings, "/requests/playing", {"url": playing})
        self._song_next(songs)

    def _set_mode(self):
        self.settings.setValue("tts/song_mode", self.mode_box.currentData())
        one = self.mode_box.currentData() == "one" and not self.stop_after.isChecked()
        self.player.setLoops(QMediaPlayer.Infinite if one else 1)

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
        # yt-dlp 다운로드 수 초~수십 초
        reply = self.net.get(api_request("/stream?url=" + quote(url, safe=""), timeout=120000))

        def done():
            data = parse_reply(reply)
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
            self.log(f"[신청곡] 재생 실패, 건너뜀: {song['title']}")
            self._song_done(True)
            return
        self.now_playing.setText(f"재생 중: {song['title']} ({song['nick']})")
        self.player.setSource(QUrl.fromLocalFile(path))
        if self.autoplay:
            self.player.play()

    def _song_done(self, failed=False, btn=None):
        url, self.song_url = self.song_url, None
        if not url:
            if btn:
                flash(btn, "재생 중인 곡 없음")
            return
        self.song_done.add(url)
        if self.stop_after.isChecked() and not btn:  # 곡이 끝남 ('다음 곡' 버튼은 제외)
            self.stop_after.setChecked(False)
            if self.autoplay:
                self._toggle_play()
        self.player.stop()
        self.player.setSource(QUrl())
        self.now_playing.setText("재생 중: -")
        # 전체 반복이면 맨 뒤로 (재생 실패한 곡은 무한 반복 막으려고 삭제)
        if self.mode_box.currentData() == "all" and not failed:
            self._song_post("/requests/requeue", {"url": url}, lambda: self.song_done.discard(url), btn)
        else:
            self._song_post("/requests/delete", {"url": url}, btn=btn)

    def _song_post(self, path, payload, before=None, btn=None):
        reply = api_post(self.net, self.settings, path, payload)

        def done():
            data = parse_reply(reply)
            reply.deleteLater()
            if before:
                before()
            if btn:
                flash(btn, None if data else reply_error(reply) or "응답 해석 실패")
            if data:
                self.apply_snapshot(data)

        reply.finished.connect(done)

    def _delete_song(self):
        it = self.song_list.currentItem()
        if not it:
            flash(self.song_del, "곡을 선택하세요")
            return
        self._song_post("/requests/delete", {"url": it.data(Qt.UserRole)}, btn=self.song_del)

    def _show_favs(self):
        self.settings.setValue("tts/favorites", json.dumps(self.favs, ensure_ascii=False))
        self.fav_list.clear()
        for f in self.favs:
            it = QListWidgetItem(f"{f['title']} ({fmt_duration(f['duration'])})")
            it.setData(Qt.UserRole, f["url"])
            self.fav_list.addItem(it)

    def _add_fav(self):
        it = self.song_list.currentItem()
        song = it and next((s for s in self.songs if s["url"] == it.data(Qt.UserRole)), None)
        if not song:
            flash(self.fav_btn, "곡을 선택하세요")
        elif any(f["url"] == song["url"] for f in self.favs):
            flash(self.fav_btn, "이미 즐겨찾기에 있음")
        else:
            self.favs.append({k: song[k] for k in ("title", "url", "duration")})
            self._show_favs()
            flash(self.fav_btn)

    def _del_fav(self):
        row = self.fav_list.currentRow()
        if row < 0:
            flash(self.fav_del, "즐겨찾기를 선택하세요")
            return
        del self.favs[row]
        self._show_favs()
        flash(self.fav_del)
