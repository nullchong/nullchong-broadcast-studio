# Nullchong Broadcast Studio

SOOP, 치지직 방송에 쓰는 도구를 Windows 데스크톱 창 하나에서 관리하는 앱입니다.

## 주요 기능

- **TTS 패널**: 채팅 TTS 서버(`tts/server.py`) 시작 및 정지, 대기열 보기와 일시정지, 건너뛰기, 비우기, 목소리 선택 ("내 목소리"는 GPT-SoVITS)
- **채팅 명령어**: `tts/commands.json`에 적은 커스텀 명령어, `!신청곡 유튜브링크` (신청곡 자동 재생 + OBS 오버레이), `!팔로우` (치지직 팔로우 일수)
- **알림 패널**: 디스코드 웹훅으로 방송 시작 알림 보내기, 유튜브 새 영상 감지 후 알림 (10분 주기)
- **Dock 레이아웃**: 패널을 나누거나 옮기거나 크기를 바꿀 수 있고, 배치는 종료할 때 저장되어 다음 실행에 복원됩니다

## 설치

Python 3.11 또는 3.12가 필요합니다. 신청곡 기능(yt-dlp)을 쓰려면 [Deno](https://deno.com)도 설치해야 합니다.

```bat
py -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
```

## 실행

```bat
.venv\Scripts\activate
python main.py
```

TTS 서버는 앱의 TTS 패널에서 켭니다. 앱 없이 서버만 단독으로 실행할 수도 있습니다 (`python tts/server.py`).

- 채팅 연결 (Tampermonkey userscript): [tts/README.md](tts/README.md)
- 신청곡 오버레이: OBS 브라우저 소스에 `http://127.0.0.1:8765/overlay` 추가
- 내 목소리 설정: [tts/VOICE_CLONE.md](tts/VOICE_CLONE.md)

## 설정

설정은 루트의 `studio.ini`에 저장됩니다. 디스코드 웹훅 URL 같은 비밀값이 들어가므로 git에서 제외되어 있습니다. 커밋하지 마세요.

## 테스트

```bat
python test_main.py
python tts/test_server.py
```

## 폴더 구조

```text
main.py            # 메인 창, 사이드바, TTS 패널, 상태바
notify.py          # 알림 패널 (디스코드 웹훅, 유튜브 업로드 감지)
test_main.py       # 앱 테스트
requirements.txt
PRD.md             # 앱 PRD
tts/               # TTS 서버, userscript, 오버레이, 문서 (상세는 tts/README.md)
```
