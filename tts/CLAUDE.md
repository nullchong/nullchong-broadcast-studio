## 구조 지도

흐름: 위플랩 채팅창(브라우저) → `userscript.user.js` → HTTP POST `127.0.0.1:8765` → `server.py` 큐 → SAPI5 음성 → OBS 캡처

| 파일 | 역할 |
|---|---|
| `userscript.user.js` | Tampermonkey 유저스크립트. DOM에 추가된 채팅 노드 감지(`scanAddedNode`) → 플랫폼 판별(`identifyPlatform`, SOOP/YouTube) → 닉네임·내용 추출(`extractMessage`) → `GM_xmlhttpRequest`로 로컬 서버 전송(`sendToTTS`) |
| `server.py` | 로컬 HTTP 서버(`HOST`/`PORT`/`TOKEN` 상수). `Handler`가 요청을 받아 `QUEUE`(FIFO)에 넣고, `tts_worker` 스레드가 pyttsx3(SAPI5)로 순서대로 읽음. TTS 엔진 교체 시 `tts_worker`만 수정 |
| `commands.json` | 커스텀 명령어 목록 (PRD 4.5). `"chat": true`는 방송 채팅으로 답함(유저스크립트가 숲·치지직 팝업에서 `/chat` 폴링). `!신청곡`은 서버 내장 명령어(4.6), 목록은 `requests.json`(gitignore) |
| `overlay.html` | OBS 브라우저 소스용 신청곡 오버레이. 서버 `/overlay`로 제공, `/queue`를 2초마다 읽음 |
| `quit.html` | OBS 브라우저 소스용 금연 현황 오버레이. 서버 `/quit`로 제공, 명단은 파일 안 `PEOPLE` 배열 |
| `roulette.html` | OBS 브라우저 소스용 룰렛 오버레이. 서버 `/roulette`로 제공, `/roulette/state`를 0.5초마다 읽음. 추첨은 `server.py` `spin_roulette()` |
| `roulette.json` | 룰렛 항목, 확률(`weight`), 쿨타임. 효과음은 `roulette.wav`, `roulette_win.flac`, `roulette_lose.wav` (출처는 `README.md`) |
| `test_tts.py` | SAPI5 한국어 음성 단독 출력 확인용 스크립트 |
| (루트 `requirements.txt`) | 의존성 통합 관리 |
| `PRD.md` | 요구사항·마일스톤·변경 이력 (커밋 시 갱신 대상) |
| `README.md` | 설치·실행 안내 |
