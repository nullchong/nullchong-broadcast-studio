- 사용자가 커밋 요청 시 관련 PRD(루트 `PRD.md`, TTS 변경이면 `tts/PRD.md`)를 업데이트하고, 한글로 commit 해줘. 완료 시 대답은 "PRD 업데이트 및 커밋 완료"로 할 것. 오류가 났다면 해결 여부도 알려줄 것.
  - 커밋 전 아래 구조지도가 최신이 아니면 업데이트한다.
  - PRD 업데이트 범위: 이번 커밋으로 충족된 마일스톤 완료 기준의 체크박스를 `[x]`로 바꾸고, 명세(요구사항)가 바뀌었으면 문서 버전을 올리고 변경 이력에 한 줄 추가한다. 해당 사항이 없으면 PRD는 그대로 둔다.
- 커밋 메시지는 `gitmoji 한글 제목` 형식으로 작성한다. 변경 성격에 맞는 gitmoji를 붙인다 (예: `✨ 새로운 기능`, `🐛 버그 수정`, `📝 문서 수정`).
  - Conventional Commits 타입 접두어(`feat:`, `fix:` 등)는 붙이지 않는다. `✨ feat: 새로운 기능` ❌
- git push 는 하지 말 것
- git commit 시 PowerShell here-string(@'...'@) 대신 변수에 담아서 사용할 것:
  $msg = "✨ 제목`n`n- 항목1`n- 항목2"; git commit -m $msg
- 코드 작성은 사용자가 명시적으로 지시한 뒤에만 시작한다 (PRD 상태 참고).
- 비밀값(서비스 계정 키, OAuth 시크릿, 웹훅 URL, 세션 키, Turnstile 시크릿, `.env`)은 저장소에 넣지 않는다.

## 문장 작성

- 가운뎃점(`·`) 나열 금지. 와/과, 및, 또는 사용
- 예: `PRD·구조지도 업데이트` ❌ → `PRD와 구조지도 업데이트` ✅, `키·시크릿` ❌ → `키 또는 시크릿` ✅

## 구조지도

- `main.py`: Broadcast Studio 데스크톱 앱
- `notify.py`: 디스코드 웹훅 방송 알림 모듈 (M3)
- `songs.py`: 신청곡 패널 (목록, 자동 재생, 즐겨찾기). 서버 상태는 `TtsPanel` 조회 결과를 `apply_snapshot()`으로 받음
- `studio_api.py`: 로컬 TTS 서버 요청 함수 (TTS, 신청곡 패널 공용). 버튼 결과 툴팁 `flash()`와 오류 이유 `reply_error()`도 여기
- `test_main.py`: 앱 테스트
- `studio.ini`: 로컬 설정 (gitignore, 비밀값 포함 가능)
- `requirements.txt`: 의존성
- `PRD.md`: 앱 PRD
- `README.md`: 설치 및 실행 안내
- `tts/`: TTS 서버·유저스크립트 (구 bangsong-chat-tts, subtree로 병합). 상세는 `tts/CLAUDE.md`
  - `server.py`: TTS 서버 / `userscript.user.js`: 채팅 유저스크립트
  - `commands.json`: 커스텀 명령어 목록 / `requests.json`: 신청곡 목록 (gitignore, yt-dlp 검색, 자동 재생은 `songs.py` QMediaPlayer + 서버 `/stream`)
  - `overlay.html`: OBS 브라우저 소스용 신청곡 오버레이 (`http://127.0.0.1:8765/overlay`)
  - `quit.html`: OBS 브라우저 소스용 금연 현황 오버레이 (`http://127.0.0.1:8765/quit`, 명단은 파일 안 `PEOPLE` 배열)
  - `roulette.html`: OBS 브라우저 소스용 룰렛 오버레이 (`http://127.0.0.1:8765/roulette`, `!룰렛`으로 돌림) / `roulette.json`: 항목, 확률, 쿨타임 / `roulette.wav`, `roulette_win.flac`, `roulette_lose.wav`: 효과음 (출처는 `tts/README.md`)
  - `test_server.py`, `test_tts.py`: 테스트
  - `PRD.md`, `README.md`, `VOICE_CLONE.md`: 문서 (VOICE_CLONE = GPT-SoVITS 내 목소리 가이드)
  - `TEXT_RULES.md`: 채팅 자음·모음 대치 규칙 (`server.py` `normalize_text()`에 적용)
  - 내 목소리: GPT-SoVITS API(`C:\bangsong\GPT-SoVITS`, 포트 9880). TTS 패널에서 "내 목소리" 선택 시 `main.py`가 자동 실행·종료, 로그는 "내 목소리 (SoVITS)" 탭. 모델 경로 상수는 `server.py` 상단
- 가상환경은 루트 `.venv` 하나만 사용
