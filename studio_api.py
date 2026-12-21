"""로컬 TTS 서버(tts/server.py) 요청 함수. TTS 패널과 신청곡 패널이 함께 씀."""
import json

from PySide6.QtCore import QByteArray, QPoint, QRect, QUrl
from PySide6.QtNetwork import QNetworkReply, QNetworkRequest
from PySide6.QtWidgets import QToolTip

SERVER_URL = "http://127.0.0.1:8765"
DEFAULT_TOKEN = "change-this-local-token"  # tts/server.py TOKEN과 같아야 함
TIMEOUT_MS = 1500


def api_request(path, timeout=TIMEOUT_MS):
    req = QNetworkRequest(QUrl(SERVER_URL + path))
    req.setTransferTimeout(timeout)
    return req


def api_post(net, settings, path, payload):
    req = api_request(path)
    req.setHeader(QNetworkRequest.ContentTypeHeader, "application/json")
    req.setRawHeader(b"X-TTS-Token", settings.value("tts/token", DEFAULT_TOKEN).encode())
    return net.post(req, QByteArray(json.dumps(payload, ensure_ascii=False).encode("utf-8")))


def api_post_quiet(net, settings, path, payload=None):
    """응답을 쓰지 않는 POST."""
    reply = api_post(net, settings, path, payload or {})
    reply.finished.connect(reply.deleteLater)


def parse_reply(reply):
    if reply.error() != QNetworkReply.NoError:
        return None
    try:
        return json.loads(bytes(reply.readAll()).decode("utf-8"))
    except ValueError:
        return None


ERROR_TEXT = {
    QNetworkReply.ConnectionRefusedError: "서버가 꺼져 있음",
    QNetworkReply.OperationCanceledError: "응답 시간 초과",  # setTransferTimeout 초과
    QNetworkReply.TimeoutError: "응답 시간 초과",
    QNetworkReply.ContentAccessDenied: "접근 거부 (403, 토큰 확인)",
    QNetworkReply.HostNotFoundError: "주소를 찾을 수 없음",
}


def reply_error(reply):
    """요청 실패 이유 (성공이면 None)."""
    if reply.error() == QNetworkReply.NoError:
        return None
    return ERROR_TEXT.get(reply.error(), reply.errorString())


def flash(btn, reason=None):
    """버튼 결과를 버튼 아래 툴팁으로 표시: 성공(reason 없음) ✓, 실패 ✗ 이유."""
    QToolTip.showText(btn.mapToGlobal(QPoint(0, btn.height())), f"✗ {reason}" if reason else "✓",
                      btn, QRect(), 4000 if reason else 1500)
