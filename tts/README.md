# 늘춍 TTS MVP (Windows)

## 현재 구현 범위
- 로컬 Python HTTP 서버
- Windows SAPI5 기반 TTS (`pyttsx3`)
- FIFO 대기열: 들어온 메시지를 순서대로 읽음
- Tampermonkey userscript 초안: 위플랩 DOM 변경 감지 후 로컬 서버로 전달

## 1. 설치
1. Python 3.11 또는 3.12를 설치합니다. 설치 화면에서 `Add Python to PATH`를 체크합니다.
2. 프로젝트 루트(`nullchong-broadcast-studio`)에서 주소창에 `cmd`를 입력해 명령 프롬프트를 엽니다.
3. 다음 명령을 실행합니다.

```bat
py -m venv .venv
.venv\Scripts\activate
python -m pip install --upgrade pip
pip install -r requirements.txt
```

## 2. 서버 실행
```bat
.venv\Scripts\activate
python tts/server.py
```

브라우저에서 `http://127.0.0.1:8765/health`를 열어 `{"ok": true ...}`가 나오면 서버가 켜진 것입니다.

## 3. TTS 단독 테스트
새 명령 프롬프트에서 다음을 실행합니다.

```bat
.venv\Scripts\activate
python tts/test_tts.py
```

## 4. 위플랩 연결 준비
1. Chrome에 Tampermonkey 확장 프로그램을 설치합니다.
2. Tampermonkey 대시보드에서 `userscript.user.js` 내용을 새 스크립트에 붙여넣습니다.
3. `TARGET_HOST`를 위플랩 채팅창 주소의 호스트명으로 바꿉니다.
4. `CHAT_SELECTOR`를 실제 채팅 메시지 요소의 CSS 선택자로 바꿉니다.
5. `TOKEN` 값은 `server.py`와 userscript에서 동일하게 유지합니다.
6. 위플랩 채팅창을 새로고침합니다.

**중요:** 위플랩의 실제 주소와 채팅 HTML 구조를 아직 확인하지 못했기 때문에 `TARGET_HOST`와 `CHAT_SELECTOR`는 초기값입니다. 이 두 값을 맞추기 전에는 채팅 자동 수집이 작동하지 않습니다. 브라우저에서 F12 → 요소 선택(화살표) → 채팅 한 줄 클릭 → 해당 요소의 `class`/HTML을 확인하면 선택자를 정할 수 있습니다. DOM이 iframe 안에 있으면 iframe 문서에 별도 적용이 필요할 수 있습니다.

## 보안
- 서버는 `127.0.0.1`에서만 수신하므로 외부 네트워크에 공개되지 않습니다.
- `TOKEN`은 임의의 문자열로 바꿔도 되며 두 파일에서 동일해야 합니다.
- 이 초기 버전은 채팅을 로컬 PC에서 음성으로 출력합니다. OBS 연결은 VB-CABLE 설치 후 별도 오디오 입력으로 추가합니다.

## 음원 출처
- 룰렛 효과음 `roulette.wav`: "Peliautomaatti, Yksikätinen rosvo / Old slot machine, game, mechanical One armed bandit from the 1970s (Aristocrat Olympia), playing sounds, big win, jackpot, jingle, coins fall into a metal cup, coins tinkle" by YleArkisto
  - 원본: https://freesound.org/s/316887/
  - 라이선스: [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)
  - 변경 사항: 원본의 일부를 잘라서 사용
- 당첨음 `roulette_win.flac`: "Tada Fanfare F" by plasterbrain, https://freesound.org/s/397354/, CC0
- 꽝 소리 `roulette_lose.wav`: "wah wah sad trombone.wav" by kirbydx, https://freesound.org/s/175409/, CC0

## 문제 해결
- 한국어 음성이 나오지 않으면 Windows 설정 → 시간 및 언어 → 언어 및 지역 → 한국어 언어 옵션에서 음성 기능을 확인합니다.
- `pyttsx3` 설치 오류가 나면 Python 3.11/3.12 64비트 환경을 권장합니다.
- 음성이 다른 출력 장치로 나오면 Windows 볼륨 믹서에서 Python의 출력 장치를 확인합니다.
