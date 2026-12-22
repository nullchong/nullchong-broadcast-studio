"""대기열 API 검증 (음성 worker 없이 HTTP만). 실행: python tts/test_server.py"""
import json
import threading
import time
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
assert n("헐ㅠㅠ") == "헐우우" and n("ㅜㅜㅜㅜㅜㅜ") == "우우우우" and n("ㅁㄴㅇㄹ") == ""
assert n("캬ㅑㅑㅑ") == "캬아아아" == n("캬ㅏㅏㅏ") and n("눈나ㅏㅏㅏ") == "눈나아아아" and n("ㅔㅔ") == "에에"
assert n("디스코드 https://discord.gg/3TyxEwc87") == "디스코드 링크" and n("discord.gg/abc ㄱㄱ") == "링크 고고"
assert n("400 썼음") == "사백 썼음" and n("0") == "영" and n("1,000원") == "천원" and n("10000") == "만"
assert n("12345") == "만이천삼백사십오" and n("100000000") == "일억" and n("2026년") == "이천이십육년"
assert n("4시") == "네시" and n("3개") == "세개" and n("20살") == "스무살" and n("25명") == "스물다섯명" and n("2 마리") == "두 마리"
assert n("3시간 10분") == "세시간 십분" and n("3개월") == "삼개월" and n("100개") == "백개" and n("1번째") == "일번째"
assert n("3.5") == "삼점오" and n("1.5시간") == "일점오시간" and n("0.05") == "영점영오"
assert n("asmr 방송") == "에이에스엠알 방송" and n("ASMR방송") == "에이에스엠알방송" and n("gg ok") == "지지 오케이"
assert n("OBS 켜줘") == "오비에스 켜줘" and n("hello") == "hello" and n("Hello") == "Hello"
assert call(port, "/speak", {"text": "ㅁㄴㅇㄹ"})["queued"] is False

# 커스텀 명령어 (4.5)
import tempfile
from pathlib import Path
tmp = Path(tempfile.mkdtemp())
server.COMMANDS_FILE = tmp / "commands.json"
server.COMMANDS_FILE.write_text('{"!따라해": {"reply": "$nick: $args", "cooldown": 3}}', encoding="utf-8")
c = server.custom_command
assert c("!따라해 $nick 해봐", "늘춍", now=100) == "늘춍: $nick 해봐"  # 치환 결과는 재치환 안 함
assert c("!따라해 또", "늘춍", now=101) == ""  # 쿨타임 중
assert c("!따라해 또", "늘춍", now=104) == "늘춍: 또" and c("!없는명령 hi", "a") is None
server.COMMANDS_FILE.write_text('{"!금연": {"reply": "D+$days(2026-11-04)"}}', encoding="utf-8")
assert c("!금연", "a", now=time.mktime((2026, 12, 20, 12, 0, 0, 0, 0, -1))) == "D+47"
server.COMMANDS_FILE.write_text('{"!디코": {"reply": "링크", "chat": true}}', encoding="utf-8")
assert call(port, "/speak", {"text": "!디코", "platform": "SOOP"})["queued"] is False  # TTS로 안 읽음
assert server.CHAT_OUT.pop("SOOP") == ["링크"]
server.COMMANDS_FILE.write_text('{"!a": {"reply": "같음"}, "!b": {"same": "!a"}, "!c": {"same": "!없음"}}', encoding="utf-8")
assert server.load_commands()["!b"]["reply"] == "같음" and "!c" not in server.load_commands()  # same = 다른 명령어 답 공유
server.COMMANDS_FILE.write_text("{깨짐", encoding="utf-8")
assert c("!따라해 x", "a", now=999) is None  # 파일 깨지면 일반 채팅

# 신청곡 (4.6) — 조회는 가짜로 대체
server.REQUESTS_FILE = tmp / "requests.json"
server.REQUESTS.update(date="", count=0, items=[], history=[])
songs = {"짧은곡": {"title": "짧은곡", "url": "u1", "duration": 200},
         "긴곡": {"title": "긴곡", "url": "u2", "duration": 700}}
server.youtube_lookup = songs.get
s = server.request_song
assert s("짧은곡", "a", now=1000) == "신청곡 도착!"
assert s("짧은곡", "a", now=1020) is None  # 1인 쿨타임 30초
assert s("짧은곡", "b", now=1030) == "이미 신청된 곡이에요"
assert s("긴곡", "c", now=1030) == "10분 넘는 곡은 신청할 수 없어요"
assert s("없음", "d", now=1030) == "신청곡을 찾지 못했어요"
# 쿨타임 안내: 쿨타임당 한 번만, 접수 실패면 5초
assert server.cooldown_notice("a", now=1020) == "a님, 10초 뒤에 다시 신청해주세요!"
assert server.cooldown_notice("a", now=1021) is None
assert s("없음", "d", now=1034) is None and server.cooldown_notice("d", now=1034) == "d님, 1초 뒤에 다시 신청해주세요!"
assert s("없음", "d", now=1035) == "신청곡을 찾지 못했어요"  # 5초 뒤 재신청 가능
assert server.cooldown_notice("d", now=1036) == "d님, 4초 뒤에 다시 신청해주세요!"  # 새 쿨타임이면 다시 안내
server.SONG_LAST["연타"] = time.time()
server.enqueue_song("짧은곡", "연타", "SOOP"); server.enqueue_song("짧은곡", "연타", "SOOP")
assert len(server.CHAT_OUT.pop("SOOP")) == 1  # 채팅으로 한 번만 답장
assert json.loads(server.REQUESTS_FILE.read_text(encoding="utf-8"))["items"][0]["nick"] == "a"
songs["늦게신청"] = {"title": "늦게신청", "url": "u3", "duration": 100}
songs["먼저신청"] = {"title": "먼저신청", "url": "u4", "duration": 100}
s("늦게신청", "f", now=1050); s("먼저신청", "g", now=1040)  # 먼저 신청했지만 조회가 늦게 끝남
assert [i["url"] for i in server.REQUESTS["items"]] == ["u1", "u4", "u3"]
server.REQUESTS["items"] = server.REQUESTS["items"][:1]
server.REQUESTS["count"] = server.SONG_DAILY_MAX
assert s("새곡", "e", now=1030) == "오늘 신청곡이 마감됐어요"
assert call(port, "/queue")["requests"][0]["url"] == "u1"
assert call(port, "/requests/playing", {"url": "u1"})["playing"] == "u1"
with urllib.request.urlopen(f"http://127.0.0.1:{port}/overlay") as r:
    assert b"NOW PLAYING" in r.read() and "text/html" in r.headers["Content-Type"]
with urllib.request.urlopen(f"http://127.0.0.1:{port}/quit") as r:
    assert "금연".encode() in r.read()
# 즐겨찾기 추가 (한도 무시, 중복 무시) + 전체 반복 (맨 뒤로)
assert call(port, "/requests/add", {"title": "즐찾", "url": "u9", "duration": 90})["result"] == 1
assert call(port, "/requests/add", {"title": "즐찾", "url": "u9"})["result"] == 0
assert [i["url"] for i in call(port, "/requests/requeue", {"url": "u1"})["requests"]] == ["u9", "u1"]
call(port, "/requests/delete", {"url": "u9"})
assert call(port, "/requests/delete", {"url": "u1"})["requests"] == []
# 신청 내역: 큐에 들어간 곡만 쌓임 (재생 후 삭제, 전체 반복 이동과 무관), 최근 20곡만
assert [i["url"] for i in call(port, "/queue")["history"]] == ["u1", "u3", "u4", "u9"]  # 큐에 들어간 순서
for n in range(25):
    server.add_request({"title": f"t{n}", "url": f"h{n}"})
assert len(server.REQUESTS["history"]) == 20 and server.REQUESTS["history"][0]["url"] == "h5"
server.add_request({"title": "t", "url": "nick", "nick": "철수"})  # 신청 내역에서 다시 넣으면 신청자 유지
assert server.REQUESTS["history"][-1]["nick"] == "철수" and server.REQUESTS["history"][-2]["nick"] == "★즐겨찾기"
server.REQUESTS["items"] = []

# 룰렛
server.load_roulette()  # 저장소의 roulette.json이 올바른지
server.ROULETTE_FILE = tmp / "roulette.json"
server.ROULETTE_FILE.write_text('{"cooldown": 60, "items": [{"name": "없음", "weight": 0}, {"name": "꽝", "weight": 3}, {"name": "당첨", "weight": 1}]}', encoding="utf-8")
sp = server.spin_roulette
reply, delay = sp("a", "SOOP", now=1000)
assert reply in ("a님 룰렛 결과: 꽝", "a님 룰렛 결과: 당첨") and delay == 5
assert sp("a", "SOOP", now=1001) == ("a님, 59초 뒤에 다시 돌려주세요!", 0) and sp("a", "SOOP", now=1002) == (None, 0)
assert sp("a", "치지직", now=1001)[1] == 13  # 다른 플랫폼은 다른 사람, 앞 룰렛(9초)이 끝난 뒤 시작
st = server.roulette_state
assert st(1003)["spin"]["elapsed"] == 3 and st(1010)["spin"]["elapsed"] == 1 and st(1018)["spin"] is None
assert sp("a", "SOOP", now=1060)[1] == 5  # 쿨타임 끝
for n in range(200):  # 멈추는 위치가 항상 당첨 칸 안, 꽝 0~0.75 / 당첨 0.75~1
    sp(f"n{n}", "SOOP", now=2000 + n * 10)
    x = server.ROULETTE["spins"][-1]
    assert (x["stop"] < .75) == (x["result"] == "꽝")
for n in range(15):
    sp(f"m{n}", "SOOP", now=9000)
assert len(server.ROULETTE["spins"]) == server.ROULETTE_WAIT_MAX
server.ROULETTE["spins"] = []
server.ROULETTE_SPIN = 0
assert call(port, "/speak", {"text": "!룰렛", "nickname": "z", "platform": "SOOP"})["queued"] is False
time.sleep(.2)
assert server.CHAT_OUT.pop("SOOP")[0].startswith("z님 룰렛 결과: ")
assert call(port, "/roulette/state")["spin"]["nick"] == "z"
with urllib.request.urlopen(f"http://127.0.0.1:{port}/roulette") as r:
    assert "룰렛".encode() in r.read()
for path, mime in server.SOUNDS.items():
    with urllib.request.urlopen(f"http://127.0.0.1:{port}{path}") as r:
        assert r.read(4) in (b"RIFF", b"fLaC") and r.headers["Content-Type"] == mime
server.ROULETTE_FILE.write_text("{깨짐", encoding="utf-8")
assert call(port, "/speak", {"text": "!룰렛", "nickname": "y"})["queued"] is False  # 설정이 깨져도 서버는 정상

httpd.shutdown()
print("ok")

# !팔로우 일수 계산 (오늘 팔로우 = 1일째)
import time
t0 = time.mktime(time.strptime("2024-01-01", "%Y-%m-%d"))
assert server.follow_days("2024-01-01 12:00:00", now=t0 + 3600) == 1
assert server.follow_days("2024-01-01 12:00:00", now=t0 + 86400 * 9 + 3600) == 10
print("follow ok")
