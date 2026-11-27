- 사용자가 커밋 요청 시 관련 PRD(루트 `PRD.md`, TTS 변경이면 `tts/PRD.md`)를 업데이트하고, 한글로 commit 해줘. 완료 시 대답은 "PRD 업데이트 및 커밋 완료"로 할 것. 오류가 났다면 해결 여부도 알려줄 것.
  - PRD 업데이트 범위: 이번 커밋으로 충족된 마일스톤 완료 기준의 체크박스를 `[x]`로 바꾸고, 명세(요구사항)가 바뀌었으면 문서 버전을 올리고 변경 이력에 한 줄 추가한다. 해당 사항이 없으면 PRD는 그대로 둔다.
- 커밋 제목은 Conventional Commits 형식으로 작성한다. 변경 성격에 맞는 `feat:`, `fix:`, `refactor:`, `docs:`, `style:`, `chore:` 등의 접두어를 붙이고 제목은 한글로 쓴다 (예: `style: 할 일 제목 글꼴 크기 조정`).
- git push 는 하지 말 것
- git commit 시 PowerShell here-string(@'...'@) 대신 변수에 담아서 사용할 것:
  $msg = "제목`n`n- 항목1`n- 항목2"; git commit -m $msg
- 코드 작성은 사용자가 명시적으로 지시한 뒤에만 시작한다 (PRD 상태 참고).
- 비밀값(서비스 계정 키, OAuth 시크릿, 웹훅 URL, 세션 키, Turnstile 시크릿, `.env`)은 저장소에 넣지 않는다.


## 구조

- 루트 `main.py`: Broadcast Studio 데스크톱 앱 (M1 예정)
- `tts/`: TTS 서버·유저스크립트 (구 bangsong-chat-tts, subtree로 병합). 상세는 `tts/CLAUDE.md`
- 가상환경은 루트 `.venv` 하나만 사용
