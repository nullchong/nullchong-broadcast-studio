"""알림 패널 — 디스코드 웹훅으로 방송 시작·유튜브 업로드 알림 (PRD 5A)."""
import json
import time
import xml.etree.ElementTree as ET

from PySide6.QtCore import QByteArray, QTimer, QUrl
from PySide6.QtNetwork import QNetworkAccessManager, QNetworkReply, QNetworkRequest
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QFormLayout, QInputDialog, QGroupBox, QHBoxLayout, QLabel, QLineEdit, QPlainTextEdit, QPushButton,
    QVBoxLayout, QWidget,
)

from studio_api import flash, reply_error

RSS_URL = "https://www.youtube.com/feeds/videos.xml?channel_id={}"
RSS_INTERVAL_MS = 10 * 60 * 1000
TIMEOUT_MS = 10000
DEFAULT_CATEGORIES = ["엘소드", "종겜", "코딩"]
ADD_ITEM = "+ 추가하기"
NS = {"a": "http://www.w3.org/2005/Atom", "yt": "http://www.youtube.com/xml/schemas/2015"}


def build_message(title, links, description, everyone, category=""):
    """디스코드 웹훅 payload. links: [(이름, url)], 빈 url 제외. 제목에는 링크 없음."""
    # \[ \] = 대괄호 표시, [바로가기](url) = URL 숨김 링크
    lines = [description] + ([f"카테고리: {category}"] if category else []) + [rf"{name} \[[바로가기]({url})\]" for name, url in links if url]
    payload = {"embeds": [{"title": title, "description": "\n".join(lines)}]}
    if everyone:
        payload["content"] = "@everyone "
        payload["allowed_mentions"] = {"parse": ["everyone"]}
    else:
        payload["content"] = ""
        payload["allowed_mentions"] = {"parse": []}
    payload["content"] += "방송 켰어요!"
    return payload


def latest_video(xml_bytes):
    """유튜브 채널 RSS에서 최신 영상 (id, title, link). 없으면 None."""
    entry = ET.fromstring(xml_bytes).find("a:entry", NS)
    if entry is None:
        return None
    return (
        entry.findtext("yt:videoId", "", NS),
        entry.findtext("a:title", "", NS),
        entry.find("a:link", NS).get("href"),
    )


class NotifyPanel(QWidget):
    def __init__(self, settings):
        super().__init__()
        self.settings = settings
        self.net = QNetworkAccessManager(self)

        def saved(key, placeholder, secret=False):
            edit = QLineEdit(self.settings.value(key, ""), placeholderText=placeholder)
            if secret:
                edit.setEchoMode(QLineEdit.Password)
            edit.textChanged.connect(lambda v: self.settings.setValue(key, v.strip()))
            return edit

        self.webhook = saved("notify/webhook", "https://discord.com/api/webhooks/...", secret=True)
        self.everyone = QCheckBox("@everyone 멘션")
        self.everyone.setChecked(self.settings.value("notify/everyone", True, type=bool))
        self.everyone.toggled.connect(lambda on: self.settings.setValue("notify/everyone", on))

        # 방송 시작
        self.title = QLineEdit(placeholderText="방송 제목")
        self.soop = saved("notify/live_url", "https://play.sooplive.co.kr/...")
        self.youtube = saved("notify/live_url_yt", "https://youtube.com/@.../live")
        self.chzzk = saved("notify/live_url_chzzk", "https://chzzk.naver.com/live/...")

        def use(key, label):
            chk = QCheckBox(label)
            chk.setChecked(self.settings.value(key, True, type=bool))
            chk.toggled.connect(lambda on: self.settings.setValue(key, on))
            chk.toggled.connect(self._update_btn)
            return chk

        self.soop_on = use("notify/use_soop", "SOOP 링크")
        self.youtube_on = use("notify/use_yt", "YouTube 링크")
        self.chzzk_on = use("notify/use_chzzk", "치지직 링크")
        self.category = QComboBox()
        self.category.addItems(json.loads(self.settings.value("notify/categories", json.dumps(DEFAULT_CATEGORIES))))
        self.category.addItem(ADD_ITEM)
        self.category.setCurrentText(self.settings.value("notify/category", DEFAULT_CATEGORIES[0]))
        self._last_category = self.category.currentIndex()
        self.category.activated.connect(self._on_category)
        self.live_btn = QPushButton("방송 시작 알림 보내기")
        self.live_btn.clicked.connect(self.send_live)
        for w in (self.title, self.soop, self.youtube, self.chzzk, self.webhook):
            w.textChanged.connect(self._update_btn)
        live_box = QGroupBox("방송 시작")
        lf = QFormLayout(live_box)
        lf.addRow("방송 제목", self.title)
        lf.addRow("카테고리", self.category)
        lf.addRow(self.soop_on, self.soop)
        lf.addRow(self.youtube_on, self.youtube)
        lf.addRow(self.chzzk_on, self.chzzk)
        lf.addRow(self.live_btn)

        # 유튜브 업로드
        self.channel = saved("notify/yt_channel", "UC...")
        self.yt_chk = QCheckBox("새 영상 감지 (10분 간격)")
        self.yt_chk.setChecked(self.settings.value("notify/yt_on", False, type=bool))
        self.yt_chk.toggled.connect(self._toggle_yt)
        self.yt_last = QLabel(f"마지막 감지: {self.settings.value('notify/yt_last_title', '-')}")
        self.yt_last.setWordWrap(True)
        yt_box = QGroupBox("유튜브 업로드")
        yf = QFormLayout(yt_box)
        yf.addRow("채널 ID", self.channel)
        yf.addRow(self.yt_chk)
        yf.addRow(self.yt_last)

        self.log = QPlainTextEdit(readOnly=True)
        self.log.setMaximumBlockCount(500)

        top = QFormLayout()
        top.addRow("웹훅 URL", self.webhook)
        layout = QVBoxLayout(self)
        layout.addLayout(top)
        row = QHBoxLayout()
        row.addWidget(self.everyone)
        row.addStretch()
        layout.addLayout(row)
        layout.addWidget(live_box)
        layout.addWidget(yt_box)
        layout.addWidget(self.log, 1)

        self.timer = QTimer(self, interval=RSS_INTERVAL_MS, timeout=self.check_youtube)
        self._update_btn()
        self._toggle_yt(self.yt_chk.isChecked())

    def _write(self, line):
        self.log.appendPlainText(f"{time.strftime('%H:%M:%S')} {line}")

    def _on_category(self, idx):
        if self.category.itemText(idx) != ADD_ITEM:
            self._last_category = idx
            self.settings.setValue("notify/category", self.category.itemText(idx))
            return
        name, ok = QInputDialog.getText(self, "카테고리 추가", "카테고리 이름")
        name = name.strip()
        if not ok or not name:
            self.category.setCurrentIndex(self._last_category)
            return
        if self.category.findText(name) < 0:
            self.category.insertItem(self.category.count() - 1, name)
            names = [self.category.itemText(i) for i in range(self.category.count() - 1)]
            self.settings.setValue("notify/categories", json.dumps(names, ensure_ascii=False))
        self._on_category(self.category.findText(name))
        self.category.setCurrentIndex(self._last_category)

    def _update_btn(self):
        has_link = any(url for _, url in self._live_links())
        self.live_btn.setEnabled(bool(self.title.text().strip() and self.webhook.text().strip() and has_link))

    def _send(self, payload, label, btn=None):
        url = self.webhook.text().strip()
        if not url:
            self._write(f"{label} 실패: 웹훅 URL 없음")
            if btn:
                flash(btn, "웹훅 URL 없음")
            return
        req = QNetworkRequest(QUrl(url))
        req.setTransferTimeout(TIMEOUT_MS)
        req.setHeader(QNetworkRequest.ContentTypeHeader, "application/json")
        reply = self.net.post(req, QByteArray(json.dumps(payload, ensure_ascii=False).encode("utf-8")))

        def done():
            # 재시도 없음: 중복 알림 방지 (PRD 5A.4)
            reason = reply_error(reply)
            if btn:
                flash(btn, reason)
            if not reason:
                self._write(f"{label} 전송 완료")
            else:
                self._write(f"{label} 실패: {reason}")
            reply.deleteLater()

        reply.finished.connect(done)

    def _live_links(self):
        """체크된 플랫폼만 (이름, url). 체크 해제돼도 입력값은 유지."""
        rows = [("SOOP", self.soop_on, self.soop), ("YouTube", self.youtube_on, self.youtube), ("치지직", self.chzzk_on, self.chzzk)]
        return [(name, edit.text().strip()) for name, chk, edit in rows if chk.isChecked()]

    def send_live(self):
        title = self.title.text().strip()
        self._send(build_message(title, self._live_links(), "", self.everyone.isChecked(), self.category.currentText()), f"방송 알림 '{title}'", self.live_btn)

    def _toggle_yt(self, on):
        self.settings.setValue("notify/yt_on", on)
        if on:
            self.timer.start()
            self.check_youtube()
        else:
            self.timer.stop()

    def check_youtube(self):
        cid = self.channel.text().strip()
        if not cid:
            self._write("유튜브 감지: 채널 ID 없음")
            return
        req = QNetworkRequest(QUrl(RSS_URL.format(cid)))
        req.setTransferTimeout(TIMEOUT_MS)
        reply = self.net.get(req)

        def done():
            data = bytes(reply.readAll())
            ok = reply.error() == QNetworkReply.NoError
            err = reply.errorString()
            reply.deleteLater()
            if not ok:
                self._write(f"유튜브 RSS 실패: {err}")
                return
            try:
                video = latest_video(data)
            except ET.ParseError as e:
                self._write(f"유튜브 RSS 파싱 실패: {e}")
                return
            if not video:
                return
            vid, title, link = video
            last = self.settings.value("notify/yt_last_id", "")
            if vid == last:
                return
            self.settings.setValue("notify/yt_last_id", vid)
            self.settings.setValue("notify/yt_last_title", title)
            self.yt_last.setText(f"마지막 감지: {title}")
            if not last:  # 첫 실행: 저장만 (PRD 5A.3)
                self._write(f"유튜브 기준 영상 저장: {title}")
                return
            self._send(build_message(title, [("YouTube", link)], "새 영상이 올라왔어요!", self.everyone.isChecked()), f"업로드 알림 '{title}'")

        reply.finished.connect(done)

    def shutdown(self):
        self.timer.stop()
