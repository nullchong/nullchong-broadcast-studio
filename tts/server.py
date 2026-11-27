import json
import queue
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pyttsx3

HOST = "127.0.0.1"
PORT = 8765
TOKEN = "change-this-local-token"
QUEUE = queue.Queue()  # 모든 메시지를 FIFO 순서로 처리

def make_engine(voice_id=None):
    engine = pyttsx3.init("sapi5")
    engine.setProperty("rate", 175)
    engine.setProperty("volume", 1.0)
    if voice_id:
        engine.setProperty("voice", voice_id)
    return engine

def find_korean_voice():
    try:
        for voice in make_engine().getProperty("voices"):
            info = f"{voice.id} {voice.name} {getattr(voice, 'languages', [])}".lower()
            if "0412" in info or "korean" in info or "ko-kr" in info or "한국" in info:
                print(f"[TTS] 한국어 음성 선택: {voice.name}")
                return voice.id
        print("[TTS] 한국어 음성을 찾지 못했습니다. Windows 음성 설정을 확인하세요.")
    except Exception as exc:
        print(f"[TTS] 음성 목록 확인 실패: {exc}")
    return None

def tts_worker():
    voice_id = find_korean_voice()
    while True:
        item = QUEUE.get()
        if item is None:
            break
        text = item["text"]
        try:
            print(f"[읽는 중] {text}")
            # ponytail: pyttsx3는 스레드에서 엔진을 재사용하면 두 번째부터 무음이 되는 버그가 있어 메시지마다 새로 만듦.
            # 지연이 문제되면 엔진 교체(PRD의 TTS 엔진 교체 항목) 때 해결.
            engine = make_engine(voice_id)
            engine.say(text)
            engine.runAndWait()
            engine.stop()
            del engine
        except Exception as exc:
            print(f"[TTS 오류] {exc}")
        finally:
            QUEUE.task_done()

class Handler(BaseHTTPRequestHandler):
    def _send(self, code, payload):
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if self.path == "/health":
            self._send(200, {"ok": True, "service": "Nullchong TTS", "queue_size": QUEUE.qsize()})
        else:
            self._send(404, {"ok": False, "error": "not found"})

    def do_POST(self):
        if self.path != "/speak":
            self._send(404, {"ok": False, "error": "not found"})
            return
        if self.headers.get("X-TTS-Token") != TOKEN:
            self._send(403, {"ok": False, "error": "invalid token"})
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if length <= 0 or length > 20000:
                self._send(400, {"ok": False, "error": "invalid body size"})
                return
            payload = json.loads(self.rfile.read(length).decode("utf-8"))
            text = str(payload.get("text", "")).strip()
            if not text:
                self._send(400, {"ok": False, "error": "empty text"})
                return
            # 메시지 길이 제한은 비정상적인 대량 입력 방지용이며, 정상 채팅은 그대로 읽음
            if len(text) > 1000:
                text = text[:1000]
            QUEUE.put({
                "text": text,
                "platform": payload.get("platform", "unknown"),
                "nickname": payload.get("nickname", "")
            })
            self._send(202, {"ok": True, "queued": True, "queue_size": QUEUE.qsize()})
        except Exception as exc:
            self._send(400, {"ok": False, "error": str(exc)})

    def log_message(self, fmt, *args):
        print("[HTTP]", fmt % args)

if __name__ == "__main__":
    threading.Thread(target=tts_worker, daemon=True).start()
    print(f"Nullchong TTS 서버 실행: http://{HOST}:{PORT}")
    print("종료하려면 Ctrl+C를 누르세요.")
    try:
        ThreadingHTTPServer((HOST, PORT), Handler).serve_forever()
    except KeyboardInterrupt:
        print("서버 종료")
