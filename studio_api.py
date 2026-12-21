"""로컬 TTS 서버(tts/server.py) 요청 함수. TTS 패널과 신청곡 패널이 함께 씀."""
import json

from PySide6.QtCore import QByteArray, QUrl
from PySide6.QtNetwork import QNetworkReply, QNetworkRequest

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
