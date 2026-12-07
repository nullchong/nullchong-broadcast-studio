import io
import json
import queue
import re
import tempfile
import threading
import time
import wave
import weakref
import winsound
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import urlopen

import pyttsx3

HOST = "127.0.0.1"
PORT = 8765
TOKEN = "change-this-local-token"

# 내 목소리 (GPT-SoVITS api_v2.py, C:\bangsong\GPT-SoVITS\go-api.bat 로 실행)
SOVITS_URL = "http://127.0.0.1:9880"
SOVITS_DIR = Path(r"C:\bangsong\GPT-SoVITS")
GPT_WEIGHTS = SOVITS_DIR / "GPT_weights_v2Pro" / "nullchong-tts-e15.ckpt"
SOVITS_WEIGHTS = SOVITS_DIR / "SoVITS_weights_v2Pro" / "nullchong-tts_e8_s128.pth"
REF_AUDIO = r"C:\bangsong\coding\tts-bot\30.wav"
REF_TEXT = "후원 감사합니다! 덕분에 오늘 저녁은 치킨이다."
QUEUE = queue.Queue()  # 모든 메시지를 FIFO 순서로 처리
RUNNING = threading.Event()  # 해제되면 일시정지 (현재 문장은 끝까지 읽고 멈춤)
RUNNING.set()
SKIP = threading.Event()  # 현재 읽는 문장 건너뛰기 요청
STATE = {"current": None, "last_received": None, "read_http": True, "voice": "sapi"}  # last_received: 마지막 채팅 수신 epoch초 (Studio 테스트 제외)


def queue_snapshot():
    with QUEUE.mutex:
        items = [{"text": i["text"], "platform": i["platform"]} for i in QUEUE.queue]
    return {
        "ok": True,
        "paused": not RUNNING.is_set(),
        "current": STATE["current"],
        "last_received": STATE["last_received"],
        "read_http": STATE["read_http"],
        "voice": STATE["voice"],
        "items": items,
    }


JAMO_WORDS = {"ㄷㄷ": "덜덜", "ㄱㄱ": "고고", "ㅇㅇ": "응응", "ㄹㅇ": "리얼", "ㄱㄷ": "기달"}
VOWEL_STRETCH = str.maketrans("ㅏㅑㅓㅕㅗㅛㅡㅣㅐㅔ", "아아어어오오으이애에")

def normalize_text(text):
    """채팅 자음·모음 낱자를 읽을 수 있게 변환 (규칙: tts/TEXT_RULES.md)."""
    text = re.sub(r"ㅋ+", lambda m: "크" * min(len(m[0]), 4), text)
    text = re.sub(r"ㅎ+", lambda m: "흐" * min(len(m[0]), 4), text)
    for k, v in JAMO_WORDS.items():
        text = text.replace(k, v)
    text = re.sub(r"[ㅠㅜ]", "", text)
    text = re.sub(r"(?<=[가-힣])[ㅏ-ㅣ]+", lambda m: m[0].translate(VOWEL_STRETCH), text)
    text = re.sub(r"[ㄱ-ㅣ]", "", text)
    return re.sub(r"\s+", " ", text).strip()

def clear_queue():
    with QUEUE.mutex:
        dropped = len(QUEUE.queue)
        QUEUE.queue.clear()
        QUEUE.unfinished_tasks -= dropped
    return dropped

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

def speak_sapi(text, voice_id):
    # ponytail: pyttsx3는 스레드에서 엔진을 재사용하면 두 번째부터 무음이 되는 버그가 있어 메시지마다 새로 만듦.
    engine = make_engine(voice_id)
    # 건너뛰기: stop()은 엔진을 만든 이 스레드에서 호출해야 SAPI5가 안전하게 멈춤
    # 콜백은 weakref로만 engine을 잡음: 강한 참조가 남으면 pyttsx3.init()이
    # 같은 엔진을 재사용해서 위의 무음 버그가 다시 생김
    ref = weakref.ref(engine)
    engine.connect("started-word", lambda **_: SKIP.is_set() and ref().stop())
    engine.say(text)
    engine.runAndWait()
    engine.stop()
    del engine

_custom_loaded = False

def speak_custom(text):
    """GPT-SoVITS로 합성 후 재생. 실패하면 예외 → 호출부에서 SAPI5로 fallback."""
    global _custom_loaded
    try:
        if not _custom_loaded:
            for ep, path in (("set_gpt_weights", GPT_WEIGHTS), ("set_sovits_weights", SOVITS_WEIGHTS)):
                urlopen(f"{SOVITS_URL}/{ep}?" + urlencode({"weights_path": str(path)}), timeout=120).read()
            _custom_loaded = True
        # 문장부호 없는 채팅은 끝을 올려 읽는 경향이 있어 마침표를 붙여 평서문으로 읽힘
        if not text.rstrip().endswith((".", "!", "?", "~")):
            text = text.rstrip() + "."
        q = urlencode({"text": text, "text_lang": "ko", "ref_audio_path": REF_AUDIO,
                       "prompt_text": REF_TEXT, "prompt_lang": "ko", "media_type": "wav"})
        data = urlopen(f"{SOVITS_URL}/tts?{q}", timeout=60).read()
    except Exception:
        _custom_loaded = False  # API 재시작 시 가중치 다시 로드
        raise
    with wave.open(io.BytesIO(data)) as w:
        seconds = w.getnframes() / w.getframerate()
    path = Path(tempfile.gettempdir()) / "nullchong_tts.wav"
    path.write_bytes(data)
    winsound.PlaySound(str(path), winsound.SND_FILENAME | winsound.SND_ASYNC)
    end = time.time() + seconds
    while time.time() < end and not SKIP.is_set():
        time.sleep(0.05)
    winsound.PlaySound(None, 0)

def tts_worker():
    voice_id = find_korean_voice()
    while True:
        RUNNING.wait()
        item = QUEUE.get()
        if item is None:
            break
        text = item["text"]
        try:
            print(f"[읽는 중] {text}")
            STATE["current"] = text
            SKIP.clear()
            if STATE["voice"] == "custom":
                try:
                    speak_custom(text)
                    continue
                except Exception as exc:
                    print(f"[TTS] 내 목소리 실패, 기본 음성으로 읽음: {exc}")
            speak_sapi(text, voice_id)
        except Exception as exc:
            print(f"[TTS 오류] {exc}")
        finally:
            STATE["current"] = None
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
        elif self.path == "/queue":
            self._send(200, queue_snapshot())
        else:
            self._send(404, {"ok": False, "error": "not found"})

    def do_POST(self):
        if self.path not in CONTROLS and self.path != "/speak":
            self._send(404, {"ok": False, "error": "not found"})
            return
        if self.headers.get("X-TTS-Token") != TOKEN:
            self._send(403, {"ok": False, "error": "invalid token"})
            return
        if self.path in CONTROLS:
            result = CONTROLS[self.path]()
            self._send(200, {**queue_snapshot(), "result": result})
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if length <= 0 or length > 20000:
                self._send(400, {"ok": False, "error": "invalid body size"})
                return
            payload = json.loads(self.rfile.read(length).decode("utf-8"))
            raw = str(payload.get("text", "")).strip()
            if not raw:
                self._send(400, {"ok": False, "error": "empty text"})
                return
            text = normalize_text(raw)
            if not text:  # 'ㅠㅠ'처럼 읽을 글자가 없는 채팅은 조용히 무시
                self._send(202, {"ok": True, "queued": False, "queue_size": QUEUE.qsize()})
                return
            # 메시지 길이 제한은 비정상적인 대량 입력 방지용이며, 정상 채팅은 그대로 읽음
            if len(text) > 1000:
                text = text[:1000]
            platform = payload.get("platform", "unknown")
            if platform == "http" and not STATE["read_http"]:
                self._send(202, {"ok": True, "queued": False, "queue_size": QUEUE.qsize()})
                return
            if platform != "studio":
                STATE["last_received"] = time.time()
            QUEUE.put({
                "text": text,
                "platform": platform,
                "nickname": payload.get("nickname", "")
            })
            self._send(202, {"ok": True, "queued": True, "queue_size": QUEUE.qsize()})
        except Exception as exc:
            self._send(400, {"ok": False, "error": str(exc)})

    def log_request(self, code="-", size="-"):
        if str(code).startswith(("4", "5")):
            super().log_request(code, size)

    def log_message(self, fmt, *args):
        print("[HTTP]", fmt % args)

CONTROLS = {
    "/pause": RUNNING.clear,
    "/resume": RUNNING.set,
    "/skip": SKIP.set,
    "/clear": clear_queue,
    "/http/on": lambda: STATE.update(read_http=True),
    "/http/off": lambda: STATE.update(read_http=False),
    "/voice/sapi": lambda: STATE.update(voice="sapi"),
    "/voice/custom": lambda: STATE.update(voice="custom"),
}


if __name__ == "__main__":
    threading.Thread(target=tts_worker, daemon=True).start()
    print(f"Nullchong TTS 서버 실행: http://{HOST}:{PORT}")
    print("종료하려면 Ctrl+C를 누르세요.")
    try:
        ThreadingHTTPServer((HOST, PORT), Handler).serve_forever()
    except KeyboardInterrupt:
        print("서버 종료")
