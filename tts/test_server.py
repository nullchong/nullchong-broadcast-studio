"""대기열 API 검증 (음성 worker 없이 HTTP만). 실행: python tts/test_server.py"""
import json
import threading
import urllib.request
from http.server import ThreadingHTTPServer

import server


def call(port, path, body=None):
    req = urllib.request.Request(f"http://127.0.0.1:{port}{path}", method="POST" if body is not None else "GET",
                                 data=json.dumps(body).encode() if body is not None else None,
                                 headers={"X-TTS-Token": server.TOKEN, "Content-Type": "application/json"})
    with urllib.request.urlopen(req) as r:
        return json.loads(r.read())


httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
port = httpd.server_address[1]
threading.Thread(target=httpd.serve_forever, daemon=True).start()

q = call(port, "/queue")
assert q["items"] == [] and q["paused"] is False and q["last_received"] is None

call(port, "/speak", {"text": "테스트", "platform": "studio"})
assert call(port, "/queue")["last_received"] is None  # Studio 테스트 문장은 채팅 시각에 안 잡힘
call(port, "/speak", {"text": "안녕", "platform": "soop"})
q = call(port, "/queue")
assert [i["text"] for i in q["items"]] == ["테스트", "안녕"] and q["last_received"]

assert call(port, "/pause", {})["paused"] is True
assert call(port, "/resume", {})["paused"] is False
r = call(port, "/clear", {})
assert r["result"] == 2 and r["items"] == [] and server.QUEUE.unfinished_tasks == 0
call(port, "/skip", {})
assert server.SKIP.is_set()
assert call(port, "/queue")["voice"] == "sapi"
assert call(port, "/voice/custom", {})["voice"] == "custom"
assert call(port, "/voice/sapi", {})["voice"] == "sapi"

n = server.normalize_text
assert n("ㅋㅋㅋㅋㅋㅋ") == "크크크크" and n("ㅎㅎ") == "흐흐" and n("ㅎㅇ") == "하이"
assert n("ㄹㅇ 개웃김") == "리얼 개웃김" and n("ㄱㄷ") == "기달" and n("ㄷㄷ ㄱㄱ ㅇㅇ") == "덜덜 고고 응응"
assert n("헐ㅠㅠ") == "헐" and n("ㅁㄴㅇㄹ") == ""
assert n("캬ㅑㅑㅑ") == "캬아아아" == n("캬ㅏㅏㅏ") and n("눈나ㅏㅏㅏ") == "눈나아아아" and n("ㅔㅔ") == "에에"
assert call(port, "/speak", {"text": "ㅠㅠ"})["queued"] is False

httpd.shutdown()
print("ok")
