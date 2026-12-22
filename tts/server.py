import io
import json
import math
import queue
import random
import re
import tempfile
import threading
import time
import wave
import weakref
import winsound
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlparse
from urllib.request import Request, urlopen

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
STATE = {"playing": "", "current": None, "last_received": None, "read_http": True, "voice": "sapi"}  # last_received: 마지막 채팅 수신 epoch초 (Studio 테스트 제외)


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
        "requests": REQUESTS["items"],
        "history": REQUESTS.get("history", []),
        "playing": STATE["playing"],  # Studio가 재생 중인 신청곡 링크 (오버레이 표시용)
    }


JAMO_WORDS = {"ㄷㄷ": "덜덜", "ㄱㄱ": "고고", "ㅇㅇ": "응응", "ㄹㅇ": "리얼", "ㄱㄷ": "기달", "ㅎㅇ": "하이", "ㄲㅂ": "까비"}
VOWEL_STRETCH = str.maketrans("ㅏㅑㅓㅕㅗㅛㅡㅣㅐㅔ", "아아어어오오으이애에")
LETTERS = dict(zip("abcdefghijklmnopqrstuvwxyz", "에이 비 씨 디 이 에프 지 에이치 아이 제이 케이 엘 엠 엔 오 피 큐 알 에스 티 유 브이 더블유 엑스 와이 지".split()))
ENGLISH_WORDS = {"ok": "오케이", "hi": "하이", "bye": "바이", "nice": "나이스", "good": "굿", "wow": "와우", "omg": "오마이갓", "thx": "땡스"}
SPELL_WORDS = {"asmr", "bgm", "obs", "fps", "pc", "tts", "gg", "dm"}  # 글자 이름으로 읽음 (소문자로 써도)


def read_english(m):
    """사전 단어는 한글 발음, 약어(SPELL_WORDS 또는 대문자 2~4자)는 글자 이름, 나머지는 그대로."""
    w = m[0].lower()
    if w in ENGLISH_WORDS:
        return ENGLISH_WORDS[w]
    if w in SPELL_WORDS or (m[0].isupper() and 2 <= len(w) <= 4):
        return "".join(LETTERS[c] for c in w)
    return m[0]
DIGITS = "영일이삼사오육칠팔구"


def read_number(s):
    """'400' → '사백' (한자어 수사). 17자리 이상은 한 자리씩 읽음."""
    if len(s) > 16:
        return "".join(DIGITS[int(c)] for c in s)
    n = int(s)
    if n == 0:
        return "영"
    out = ""
    for unit in ["", "만", "억", "조"]:
        n, g = divmod(n, 10000)
        part = "".join(("" if d == "1" and u else DIGITS[int(d)]) + u
                       for d, u in zip(f"{g:04d}", ["천", "백", "십", ""]) if d != "0")
        if g:
            out = ("" if g == 1 and unit == "만" else part) + unit + out
    return out


# 고유어 수사로 읽는 단위 (예외: 개월, 시즌, 번째는 한자어)
COUNTERS = r"\s?(?:시(?!즌)|개(?!월)|명|살|마리|잔|병|권|장|그릇|가지|판|곡|번(?!째))"
NATIVE_TENS = ["", "열", "스물", "서른", "마흔", "쉰", "예순", "일흔", "여든", "아흔"]
NATIVE_ONES = ["", "한", "두", "세", "네", "다섯", "여섯", "일곱", "여덟", "아홉"]


def read_native(s):
    """'3'(개) → '세', '20'(살) → '스무'. 1~99만, 나머지는 한자어."""
    n = int(s)
    if not 1 <= n <= 99:
        return read_number(s)
    return "스무" if n == 20 else NATIVE_TENS[n // 10] + NATIVE_ONES[n % 10]


def normalize_text(text):
    """채팅 자음·모음 낱자를 읽을 수 있게 변환 (규칙: tts/TEXT_RULES.md)."""
    text = re.sub(r"https?://\S+|discord\.gg/\S+|www\.\S+", " 링크 ", text)
    for k, v in JAMO_WORDS.items():
        text = text.replace(k, v)
    text = re.sub(r"ㅋ+", lambda m: "크" * min(len(m[0]), 4), text)
    text = re.sub(r"ㅎ+", lambda m: "흐" * min(len(m[0]), 4), text)
    text = re.sub(r"[ㅠㅜ]+", lambda m: "우" * min(len(m[0]), 4), text)
    text = text.translate(VOWEL_STRETCH)
    text = re.sub(r"[ㄱ-ㅣ]", "", text)
    text = re.sub(r"[A-Za-z]+", read_english, text)
    text = re.sub(r"(?<=\d),(?=\d{3})", "", text)  # 1,000 → 1000
    text = re.sub(r"(\d+)\.(\d+)", lambda m: read_number(m[1]) + "점" + "".join(DIGITS[int(c)] for c in m[2]), text)
    text = re.sub(rf"\d+(?={COUNTERS})", lambda m: read_native(m[0]), text)
    text = re.sub(r"\d+", lambda m: read_number(m[0]), text)
    return re.sub(r"\s+", " ", text).strip()

HERE = Path(__file__).resolve().parent
COMMANDS_FILE = HERE / "commands.json"
REQUESTS_FILE = HERE / "requests.json"
CMD_LAST = {}  # 명령어 → 마지막 사용 epoch초
CHAT_OUT = {}  # 플랫폼 → 방송 채팅으로 보낼 문구 목록 ("chat": true 명령어, 유저스크립트가 GET /chat 으로 가져감)
SENT_CHAT = []  # 최근 방송 채팅으로 보낸 문구 (채팅창에 되돌아오면 읽지 않음)
SONG_LAST = {}  # 닉네임 → 마지막 신청 epoch초
SONG_WARNED = set()  # 이번 쿨타임에 이미 안내한 닉네임 (연타해도 답장은 한 번)
SONG_FAIL_COOLDOWN = 5  # 접수 실패 시 쿨타임 (오타 고쳐 바로 재신청)
SONG_COOLDOWN, SONG_MAX_SECONDS, SONG_DAILY_MAX, SONG_HISTORY_MAX = 30, 600, 100, 20
SONG_LOCK = threading.Lock()


def load_commands():
    """commands.json을 매번 읽음 (재시작 없이 수정 반영). 없거나 깨지면 기능 끔."""
    try:
        data = json.loads(COMMANDS_FILE.read_text(encoding="utf-8"))
        data = {k: data.get(v["same"], v) if isinstance(v, dict) and "same" in v else v for k, v in data.items()}  # {"same": "!일정"} = 그 명령어와 같은 답
        return {k.lower(): v for k, v in data.items() if isinstance(v, dict) and v.get("reply")}
    except (OSError, ValueError, AttributeError):
        return {}


def custom_command(raw, nick, now=None):
    """등록된 !명령어면 읽을 문구, 쿨타임 중이면 "", 명령어가 아니면 None (PRD 4.5)."""
    name, _, args = raw.partition(" ")
    cmd = load_commands().get(name.lower())
    if not cmd:
        return None
    now = time.time() if now is None else now
    if now - CMD_LAST.get(name.lower(), -1e9) < float(cmd.get("cooldown", 3)):
        return ""
    CMD_LAST[name.lower()] = now
    reply = random.choice(str(cmd["reply"]).split("||"))
    # 한 번에 치환 → 치환 결과 안의 $는 다시 치환되지 않음
    # $days(2026-11-04) = 그 날을 1일로 친 오늘 일수 (예: 금연 D+)
    sub = {"nick": nick, "args": args.strip()}
    return re.sub(r"\$(nick|args|days\((\d{4}-\d{2}-\d{2})\))",
                  lambda m: str(follow_days(m[2], now)) if m[2] else sub[m[1]], reply).strip()


def load_requests():
    try:
        return json.loads(REQUESTS_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"date": "", "count": 0, "items": []}

REQUESTS = load_requests()


def record_history(item):
    """신청 내역: 큐에 새로 들어간 곡을 최근 SONG_HISTORY_MAX곡까지 보관 (오래된 것부터 삭제). SONG_LOCK 안에서 호출."""
    history = REQUESTS.setdefault("history", [])
    history.append(item)
    del history[:-SONG_HISTORY_MAX]


def save_requests():
    REQUESTS_FILE.write_text(json.dumps(REQUESTS, ensure_ascii=False, indent=1), encoding="utf-8")


def youtube_lookup(query):
    """링크면 그 영상, 아니면 제목 검색 첫 결과. {"title","url","duration"} 또는 None."""
    import yt_dlp  # 신청곡 쓸 때만 로드 (서버 시작 빠르게)
    target = query if re.match(r"https?://", query) else f"ytsearch1:{query}"
    with yt_dlp.YoutubeDL({"quiet": True, "no_warnings": True, "noplaylist": True}) as ydl:
        info = ydl.extract_info(target, download=False)
    if info and "entries" in info:
        info = next(iter(info["entries"] or []), None)
    if not info:
        return None
    return {"title": info.get("title", "?"), "url": info.get("webpage_url") or target,
            "duration": int(info.get("duration") or 0)}


def request_song(args, nick, now=None):
    """!신청곡 처리. 읽을 문구 반환, 쿨타임 중이면 None (PRD 4.6). 조회가 느려 스레드에서 호출."""
    now = time.time() if now is None else now
    today = time.strftime("%Y-%m-%d", time.localtime(now))
    with SONG_LOCK:
        if now - SONG_LAST.get(nick, -1e9) < SONG_COOLDOWN:
            return None
        if REQUESTS["date"] != today:
            REQUESTS.update(date=today, count=0)
        if REQUESTS["count"] >= SONG_DAILY_MAX:
            return "오늘 신청곡이 마감됐어요"
        if not args.strip():
            return "신청곡 뒤에 링크나 제목을 적어주세요"
        SONG_LAST[nick] = now
        SONG_WARNED.discard(nick)

    def fail(text):
        SONG_LAST[nick] = now - SONG_COOLDOWN + SONG_FAIL_COOLDOWN
        return text

    try:
        song = youtube_lookup(args.strip())
    except Exception as exc:
        print(f"[신청곡] 조회 실패: {exc}")
        song = None
    if not song:
        return fail("신청곡을 찾지 못했어요")
    if song["duration"] > SONG_MAX_SECONDS:
        return fail("10분 넘는 곡은 신청할 수 없어요")
    with SONG_LOCK:
        if any(i["url"] == song["url"] for i in REQUESTS["items"]):
            return fail("이미 신청된 곡이에요")
        if REQUESTS["count"] >= SONG_DAILY_MAX:
            return fail("오늘 신청곡이 마감됐어요")
        REQUESTS["items"].append({**song, "nick": nick, "time": now})
        record_history(dict(REQUESTS["items"][-1]))  # 복사: 전체 반복의 시각 변경이 내역에 번지지 않게
        # 조회 시간이 곡마다 달라(링크 빠름, 제목 검색 느림) 끝난 순서 ≠ 신청 순서 → 신청 시각 기준 FIFO
        REQUESTS["items"].sort(key=lambda i: i["time"])
        REQUESTS["count"] += 1
        save_requests()
    return "신청곡 도착!"


SONG_DIR = Path(tempfile.gettempdir()) / "nullchong_songs"


def stream_url(url):
    """재생 직전에 오디오를 임시 파일로 받아 경로 반환.
    stream URL을 플레이어가 직접 열면 yt-dlp 전용 헤더가 빠져 403이 나서 파일로 받음."""
    import yt_dlp
    SONG_DIR.mkdir(exist_ok=True)
    # 다음 곡을 미리 받을 때 재생 중인 곡(가장 최근 파일)은 남기고 나머지 정리
    for old in sorted(SONG_DIR.iterdir(), key=lambda f: f.stat().st_mtime)[:-1]:
        try:
            old.unlink()
        except OSError:  # 플레이어가 아직 잡고 있으면 다음에 정리
            pass
    opts = {"quiet": True, "no_warnings": True, "noplaylist": True, "format": "bestaudio", "noprogress": True,
            "outtmpl": str(SONG_DIR / "%(id)s.%(ext)s")}
    with yt_dlp.YoutubeDL(opts) as ydl:
        return ydl.prepare_filename(ydl.extract_info(url, download=True))


def delete_request(url):
    with SONG_LOCK:
        before = len(REQUESTS["items"])
        REQUESTS["items"] = [i for i in REQUESTS["items"] if i["url"] != url]
        save_requests()
        return before - len(REQUESTS["items"])


def requeue_request(url, now=None):
    """전체 반복: 재생 끝난 곡을 큐 맨 뒤로 (신청 시각을 지금으로)."""
    with SONG_LOCK:
        for i in REQUESTS["items"]:
            if i["url"] == url:
                i["time"] = time.time() if now is None else now
        REQUESTS["items"].sort(key=lambda i: i["time"])
        save_requests()


def add_request(song, now=None):
    """즐겨찾기나 신청 내역 곡을 큐 맨 뒤에 추가. 일일 한도와 쿨타임은 건너뜀, 이미 있으면 무시."""
    with SONG_LOCK:
        if any(i["url"] == song.get("url") for i in REQUESTS["items"]):
            return 0
        REQUESTS["items"].append({"title": str(song.get("title", "?")), "url": str(song["url"]),
                                  "duration": int(song.get("duration") or 0), "nick": str(song.get("nick") or "★즐겨찾기"),
                                  "time": time.time() if now is None else now})
        record_history(dict(REQUESTS["items"][-1]))
        REQUESTS["items"].sort(key=lambda i: i["time"])
        save_requests()
        return 1


SONG_GUIDE = "!신청곡 유튜브링크 로 곡을 신청할 수 있어요!"


def cooldown_notice(nick, now=None):
    """쿨타임에 걸린 신청자에게 보낼 채팅 답장. 이번 쿨타임에 이미 안내했으면 None."""
    now = time.time() if now is None else now
    with SONG_LOCK:
        if nick in SONG_WARNED:
            return None
        SONG_WARNED.add(nick)
        left = max(1, math.ceil(SONG_LAST.get(nick, now) + SONG_COOLDOWN - now))
    return f"{nick}님, {left}초 뒤에 다시 신청해주세요!"


def enqueue_song(args, nick, platform):
    if not args.strip():  # 링크 없이 !신청곡 → 방송 채팅으로 사용법 안내
        CHAT_OUT.setdefault(platform, []).append(SONG_GUIDE)
        return
    reply = request_song(args, nick)
    if reply is None:  # 쿨타임 → TTS 대신 방송 채팅으로 안내
        notice = cooldown_notice(nick)
        if notice:
            CHAT_OUT.setdefault(platform, []).append(notice)
    else:
        QUEUE.put({"text": normalize_text(reply), "platform": platform, "nickname": nick})


def follow_days(follow_date, now=None):
    """치지직 followDate("2024-01-01 12:00:00") → 오늘 포함 일수."""
    start = time.mktime(time.strptime(follow_date[:10], "%Y-%m-%d"))
    now = time.time() if now is None else now
    return int((now - start) // 86400) + 1


def chzzk_follow_reply(nick):
    """!팔로우: 스트리머 관리 API에서 닉네임으로 팔로우 날짜 조회. 설정은 루트 studio.ini."""
    import configparser
    ini = configparser.ConfigParser(interpolation=None)
    ini.read(HERE.parent / "studio.ini", encoding="utf-8")
    cid = re.search(r"live/([0-9a-f]{32})", ini.get("notify", "live_url_chzzk", fallback=""))
    aut, ses = ini.get("chzzk", "nid_aut", fallback=""), ini.get("chzzk", "nid_ses", fallback="")
    if not (cid and aut and ses):
        return f"{nick}님, 팔로우 조회 설정이 안 돼 있어요"
    # ponytail: 앞 10페이지(1000명)만 훑음, 팔로워가 많아지면 페이지 수 늘릴 것
    for page in range(10):
        req = Request(f"https://api.chzzk.naver.com/manage/v1/channels/{cid[1]}/followers?"
                      + urlencode({"page": page, "size": 100, "userNickname": nick}),
                      headers={"Cookie": f"NID_AUT={aut}; NID_SES={ses}", "User-Agent": "Mozilla/5.0"})
        data = json.loads(urlopen(req, timeout=10).read())["content"]["data"]
        for f in data:
            if f["user"]["nickname"] == nick:
                date = f["following"]["followDate"]
                return f"{nick}님은 {date[:10]}부터 {follow_days(date)}일째 팔로우 중이에요!"
        if len(data) < 100:
            break
    return f"{nick}님은 팔로우 기록이 없어요"


def enqueue_follow(nick, platform):
    try:
        reply = chzzk_follow_reply(nick)
    except Exception as exc:
        print("팔로우 조회 실패:", exc)
        reply = f"{nick}님, 팔로우 조회에 실패했어요"
    CHAT_OUT.setdefault(platform, []).append(reply)


# 룰렛: 추첨과 시간표는 서버가 정하고, roulette.html은 그대로 보여주기만 함
ROULETTE_FILE = HERE / "roulette.json"
ROULETTE_SPIN, ROULETTE_TOTAL, ROULETTE_WAIT_MAX = 5, 9, 10  # 도는 시간, 결과 표시까지 포함한 시간(초), 최대 대기 수
ROULETTE = {"id": 0, "spins": [], "last": {}, "warned": set()}
ROULETTE_LOCK = threading.Lock()
SOUNDS = {"/roulette.wav": "audio/wav", "/roulette_win.flac": "audio/flac", "/roulette_lose.wav": "audio/wav"}


def load_roulette():
    """roulette.json을 매번 읽음 (재시작 없이 수정 반영). weight는 상대값이라 합계 100이 아니어도 됨."""
    data = json.loads(ROULETTE_FILE.read_text(encoding="utf-8-sig"))
    items = [{"name": str(i["name"]), "weight": float(i["weight"])} for i in data["items"]]
    if any(not math.isfinite(i["weight"]) or i["weight"] < 0 for i in items):
        raise ValueError("weight는 0 이상의 숫자여야 함")
    items = [i for i in items if i["weight"] > 0]
    if not items:
        raise ValueError("weight가 0보다 큰 항목이 없음")
    return items, float(data.get("cooldown", 60))


def spin_roulette(nick, platform, now=None):
    """(채팅 답장 또는 None, 답장을 보낼 때까지 초). 쿨타임 안내는 쿨타임당 한 번만."""
    now = time.time() if now is None else now
    items, cooldown = load_roulette()
    key = (platform, nick)
    with ROULETTE_LOCK:
        left = ROULETTE["last"].get(key, -1e9) + cooldown - now
        if left > 0:
            if key in ROULETTE["warned"]:
                return None, 0
            ROULETTE["warned"].add(key)
            return f"{nick}님, {math.ceil(left)}초 뒤에 다시 돌려주세요!", 0
        spins = ROULETTE["spins"] = [s for s in ROULETTE["spins"] if s["start"] + ROULETTE_TOTAL > now]
        if len(spins) >= ROULETTE_WAIT_MAX:
            return None, 0
        ROULETTE["last"][key] = now
        ROULETTE["warned"].discard(key)
        weights = [i["weight"] for i in items]
        index = random.choices(range(len(items)), weights)[0]
        # 멈출 위치(0~1): 당첨 칸 안쪽. 경계선에 걸쳐 헷갈리지 않게 가장자리는 피함
        stop = (sum(weights[:index]) + weights[index] * random.uniform(.15, .85)) / sum(weights)
        start = spins[-1]["start"] + ROULETTE_TOTAL if spins else now
        ROULETTE["id"] += 1
        # id에 시각을 섞음 → 서버를 재시작해도 열려 있던 오버레이가 이전 룰렛과 혼동하지 않음
        spins.append({"id": f"{now}-{ROULETTE['id']}", "nick": nick, "items": items, "result": items[index]["name"],
                      "stop": stop, "start": start})
    return f"{nick}님 룰렛 결과: {items[index]['name']}", start + ROULETTE_SPIN - now


def roulette_state(now=None):
    now = time.time() if now is None else now
    with ROULETTE_LOCK:
        for s in ROULETTE["spins"]:
            if s["start"] <= now < s["start"] + ROULETTE_TOTAL:
                return {"ok": True, "spin": {**s, "elapsed": now - s["start"], "duration": ROULETTE_SPIN, "total": ROULETTE_TOTAL}}
    return {"ok": True, "spin": None}


def enqueue_roulette(nick, platform):
    try:
        reply, delay = spin_roulette(nick, platform)
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
        print("[룰렛] roulette.json 확인 필요:", exc)
        return
    if reply:  # 돌림판이 멈춘 뒤에 결과를 채팅으로 보냄 (공백 정리: 되돌아온 답장을 SENT_CHAT과 비교하기 위함)
        timer = threading.Timer(delay, lambda: CHAT_OUT.setdefault(platform, []).append(" ".join(reply.split())))
        timer.daemon = True
        timer.start()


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
        # 이모지가 있으면 SoVITS가 400 → 빼고 읽음 (이모지만 있으면 생략)
        text = re.sub(r"[\U00010000-\U0010FFFF\u2600-\u27BF\uFE0F\u200D]", "", text).strip()
        if not text:
            return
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
        elif self.path.startswith("/chat?"):  # 숲·치지직 채팅창 유저스크립트가 보낼 문구를 가져감
            platform = parse_qs(urlparse(self.path).query).get("platform", [""])[0]
            messages = CHAT_OUT.pop(platform, [])
            SENT_CHAT[:] = (SENT_CHAT + messages)[-20:]
            for m in messages:
                print(f"[채팅 전송] {platform}: {m[:30]}")
            self._send(200, {"ok": True, "messages": messages})
        elif self.path == "/roulette/state":
            self._send(200, roulette_state())
        elif self.path in ("/overlay", "/quit", "/roulette", *SOUNDS):  # OBS 브라우저 소스용 신청곡 / 금연 / 룰렛 오버레이, 룰렛 효과음
            sound = SOUNDS.get(self.path)
            data = (HERE / (self.path[1:] if sound else f"{self.path[1:]}.html")).read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", sound or "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
        elif self.path.startswith("/stream?"):  # 신청곡 자동 재생 (PRD 4.6)
            try:
                url = parse_qs(urlparse(self.path).query)["url"][0]
                self._send(200, {"ok": True, "stream": stream_url(url)})
            except Exception as exc:
                self._send(200, {"ok": False, "error": str(exc)})
        else:
            self._send(404, {"ok": False, "error": "not found"})

    def do_POST(self):
        if self.path not in CONTROLS and self.path not in ("/speak", "/requests/delete", "/requests/playing",
                                                                   "/requests/requeue", "/requests/add"):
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
            if self.path == "/requests/playing":
                STATE["playing"] = str(payload.get("url", ""))
                self._send(200, queue_snapshot())
                return
            if self.path == "/requests/delete":
                result = delete_request(str(payload.get("url", "")))
                self._send(200, {**queue_snapshot(), "result": result})
                return
            if self.path == "/requests/requeue":
                requeue_request(str(payload.get("url", "")))
                self._send(200, queue_snapshot())
                return
            if self.path == "/requests/add":
                if not payload.get("url"):
                    self._send(400, {"ok": False, "error": "no url"})
                    return
                self._send(200, {**queue_snapshot(), "result": add_request(payload)})
                return
            raw =str(payload.get("text", "")).strip()
            if not raw:
                self._send(400, {"ok": False, "error": "empty text"})
                return
            platform = payload.get("platform", "unknown")
            skipped = {"ok": True, "queued": False, "queue_size": QUEUE.qsize()}
            if platform == "http" and not STATE["read_http"]:
                self._send(202, skipped)
                return
            if platform != "studio":
                STATE["last_received"] = time.time()
            nick = str(payload.get("nickname", "")).strip() or "시청자"
            if raw in SENT_CHAT:  # 봇이 보낸 답장이 채팅창에 되돌아온 것 → 읽지도 명령어 처리도 안 함
                self._send(202, skipped)
                return
            name, _, args = raw.partition(" ")
            if name == "!신청곡":  # 조회가 수 초 걸려 응답은 스레드가 나중에 대기열에 넣음
                threading.Thread(target=enqueue_song, args=(args, nick, platform), daemon=True).start()
                self._send(202, skipped)
                return
            if name == "!룰렛":
                enqueue_roulette(nick, platform)
                self._send(202, skipped)
                return
            if name == "!팔로우":  # 치지직만 지원, API 조회라 스레드 (숲은 팔로우 날짜 조회 API가 없음)
                if platform == "치지직":
                    threading.Thread(target=enqueue_follow, args=(nick, platform), daemon=True).start()
                else:
                    CHAT_OUT.setdefault(platform, []).append("팔로우 조회는 치지직에서만 돼요!")
                self._send(202, skipped)
                return
            reply = custom_command(raw, nick) if raw.startswith("!") else None
            if reply is not None:
                print(f"[명령어] {platform} {nick}: {name} → " + (reply[:30] if reply else "쿨타임이라 무시"))
            if reply and load_commands().get(name.lower(), {}).get("chat"):  # TTS 대신 방송 채팅으로 답함
                CHAT_OUT.setdefault(platform, []).append(reply)
                self._send(202, skipped)
                return
            if reply is not None:
                raw = reply
            text = normalize_text(raw)
            if not text:  # 'ㅁㄴㅇㄹ'·쿨타임 중 명령어처럼 읽을 글자가 없으면 조용히 무시
                self._send(202, skipped)
                return
            # 메시지 길이 제한은 비정상적인 대량 입력 방지용이며, 정상 채팅은 그대로 읽음
            QUEUE.put({"text": text[:1000], "platform": platform, "nickname": nick})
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
