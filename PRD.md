# Broadcast Studio
## 통합 방송 운영 소프트웨어 — PRD

- 프로젝트명: Broadcast Studio
- 문서 버전: 0.5
- 개발 환경: Windows 11 / Python / PySide6
- UI 형태: 단일 창 + 사이드바 + Dock 패널
- 첫 번째 편입 모듈: TTS Bot (`tts/`, 구 bangsong-chat-tts를 git 이력째 병합)
- 두 번째 모듈: 알림 (디스코드 웹훅, `notify.py`)
- 원칙: 실행 가능한 최소 구조로 시작하고, 두 번째 모듈이 생길 때 공통 구조를 만든다.

---

# 1. 프로젝트 목표

SOOP·YouTube 방송 운영 도구를 하나의 Windows 데스크톱 창에서 관리한다.

## 핵심 요구사항

1. 프로그램 실행 시 메인 창 하나만 표시한다.
2. 왼쪽 사이드바에서 모듈을 연다.
3. 모듈은 Dock 패널로 열리며, 분할·이동·크기 조절·닫기가 가능하다.
4. 레이아웃은 종료 시 저장되고 다음 실행 시 복원된다.
5. 모듈 하나당 패널은 하나만 존재한다 (중복 실행 방지).
6. 한 모듈(특히 TTS 서버)의 오류가 메인 UI를 멈추지 않는다.
7. 기존 TTS 기능과 동작(FIFO, 본문만 읽기 등)을 그대로 보존한다.

## 비목표 (현 단계)

- Chat / Audio / OBS 모듈 구현 (사이드바에 "준비 중"으로만 표시)
- 2·3·4분할 프리셋 (Dock 자유 배치로 대체)
- 플러그인식 모듈 시스템, Event Bus, Module Manager
- 위플랩 내장 브라우저 (기존 Tampermonkey 방식 유지)
- EXE 패키징

# 2. 기술 스택

| 영역 | 기술 | 용도 |
|---|---|---|
| Desktop UI | PySide6 (Qt Widgets) | 메인 창 |
| 분할/배치 | QDockWidget + `saveState`/`restoreState` | 분할·이동·레이아웃 저장 |
| TTS 연동 | `QProcess` + 기존 HTTP API (`127.0.0.1:8765`) | 서버 실행·제어 |
| HTTP 호출 | `urllib.request` (별도 스레드/QThreadPool) | UI 스레드 블로킹 방지 |
| 설정 | `QSettings` | 레이아웃·창 위치·TTS 경로 |
| 로그 | Python `logging` | 파일 하나 |

새 의존성은 PySide6 하나만 추가한다.

# 3. 시스템 구조

```text
[위플랩 브라우저 + Tampermonkey userscript]   ← 기존 그대로
        │ HTTP POST /speak
        ▼
[tts/server.py]                ← 별도 프로세스 (QProcess로 실행)
        │ FIFO 큐 → SAPI5 → (VB-CABLE) → OBS
        ▲
        │ HTTP: /health, /speak, (추가 예정) /queue, /pause, /resume, /skip
        │
[Broadcast Studio main.py]
  ├── Sidebar (TTS Bot / Chat·Audio·OBS 준비 중 / Settings)
  ├── Dock: TTS 패널
  ├── Dock: 알림 패널 (notify.py) ──HTTP──▶ Discord 웹훅 / YouTube RSS
  └── Status Bar: TTS 서버 상태 · 마지막 채팅 수신 시각
```

### 설계 결정

- **TTS 서버는 별도 프로세스로 유지한다.** 서버가 죽어도 UI는 살아 있고(요구사항 6), Studio 없이도 기존 방식대로 단독 실행 가능하다.
- **TTS 코드는 `tts/` 하위 폴더에 둔다.** 구 `bangsong-chat-tts` 저장소를 `git subtree`로 병합해 커밋 이력을 유지했고, 기존 저장소는 폐기한다. 가상환경과 `requirements.txt`는 루트 하나로 통합한다.
- **같은 화면을 여러 곳에 동시에 표시하지 않는다.** Qt 위젯은 부모가 하나뿐이므로, 모듈당 패널 하나로 제한한다. 이미 열린 모듈을 다시 열면 기존 패널로 포커스만 이동한다.
- **상태 표시줄에는 실제로 알 수 있는 정보만 표시한다.** 채팅은 위플랩 DOM을 거쳐 들어오므로 SOOP/YouTube 연결 여부는 알 수 없다. 표시 항목: TTS 서버 ON/OFF, 마지막 채팅 수신 시각(`/queue` 추가 이후).

# 4. 폴더 구조

```text
nullchong-broadcast-studio/
├── PRD.md
├── README.md
├── requirements.txt      # pyttsx3, PySide6
├── main.py               # 메인 창 + 사이드바 + TTS 패널 + 상태바
├── notify.py             # 알림 패널 (디스코드 웹훅, 유튜브 업로드 감지)
├── test_main.py          # TTS 클라이언트 로직 최소 검증
└── tts/                  # TTS 서버·userscript·TTS PRD (기존 코드)
```

두 번째 모듈(알림)은 루트 `notify.py`로 분리한다. 공통 모듈 인터페이스는 아직 만들지 않고, 세 번째 모듈이 생길 때 실제 공통점에서 뽑는다.

# 5. TTS Bot 편입

## 5.1 기존 시스템 현황 (TTS PRD v0.2 기준)

| 항목 | 상태 |
|---|---|
| `server.py` `/health`, `/speak`, 토큰 검증, FIFO 큐 | 완료 |
| SAPI5 한국어 음성 출력 | 완료 |
| 위플랩 DOM 선택자 확인, 채팅→음성 흐름 | 완료 |
| 본문만 읽기 (닉네임 미낭독) | 완료 |
| SOOP / YouTube 각각 수집 검증 | 미완 |
| 중복 제거, 후원, 입장 안내 | 미완 |
| VB-CABLE / OBS 수신 | 미완 |

TTS 자체 기능(수집·후원·입장·OBS)은 `tts/PRD.md`에서 관리한다. 이 문서는 **TTS를 Studio에서 제어하는 부분**만 다룬다.

## 5.2 TTS 패널 기능

1단계 (기존 API만 사용 — `tts/` 코드 변경 없음):
- 서버 시작 / 정지 (`QProcess`, 루트 `.venv` Python으로 `tts/server.py` 실행)
- `/health` 주기 확인 → 상태 표시 (ON / OFF / 응답 없음)
- 테스트 문장 입력 → `/speak` 전송
- 서버 stdout/stderr 로그 표시

2단계 (`tts/server.py`에 API 추가 필요):
- `GET /queue` — 대기 메시지 수, 현재 읽는 메시지, 마지막 수신 시각
- `POST /pause`, `POST /resume`, `POST /skip`, `POST /clear`
- 패널에 대기열 목록 및 제어 버튼 표시

API 추가는 `tts/server.py` 수정 커밋으로 분리하며, 기존 `/health`·`/speak` 동작은 바꾸지 않는다.

## 5.3 중복 실행 / 포트 충돌

- Studio가 서버를 시작하기 전에 `/health`를 먼저 호출한다.
- 이미 응답하면(단독 실행 중) 새로 띄우지 않고 그 서버에 연결만 한다. 이 경우 "정지" 버튼은 비활성화한다(Studio가 띄운 프로세스만 종료).
- Studio 종료 시 자신이 띄운 서버 프로세스만 종료한다.

## 5.4 토큰

- 토큰은 현재 `server.py`와 userscript에 상수로 존재한다. Studio는 설정(`QSettings`)에 같은 값을 저장해 사용한다.
- 로컬 전용(127.0.0.1) 토큰이므로 자격 증명 관리자는 사용하지 않는다. 외부 서비스 인증 정보(SOOP/YouTube/OBS 비밀번호 등)가 생기면 그때 Windows 자격 증명 관리자를 도입한다.

# 5A. 알림 모듈 (디스코드 웹훅)

## 5A.1 방식
- 디스코드 **봇이 아닌 웹훅**을 사용한다. 보내기만 필요하고, 상시 연결·의존성 추가가 없다.
- 명령어·역할 관리·24시간 동작이 필요해지면 봇으로 전환한다 (메시지 생성 로직은 재사용).
- HTTP는 기존 TTS 패널과 같은 `QNetworkAccessManager` 비동기 방식을 쓴다. 새 의존성 없음.

## 5A.2 방송 시작 알림
- 패널 입력: 방송 제목(매번 입력), 카테고리 드롭다운(기본 엘소드·종겜·코딩, "+ 추가하기"로 항목 추가, 목록·마지막 선택 저장), SOOP·YouTube·치지직 방송 링크 각각(저장, 하나만 있어도 전송), `@everyone` 멘션 체크박스(기본 켬, 저장).
- 버튼을 누르면 웹훅으로 임베드 전송: 제목 = 방송 제목(링크 없음), 본문에 `카테고리: <이름>`, `SOOP [바로가기]`, `YouTube [바로가기]`, `치지직 [바로가기]` 줄 단위 클릭 링크 (URL 문자열 숨김, 빈 링크 생략).
- 제목이 비었거나 링크가 둘 다 비어 있으면 버튼 비활성화.
- 자동 방송 감지(SOOP)는 하지 않는다. 수동 버튼만.

## 5A.3 유튜브 업로드 알림
- 채널 ID 입력(저장) + 감지 on/off 체크박스.
- `QTimer`로 10분마다 `https://www.youtube.com/feeds/videos.xml?channel_id=<ID>` 조회, `xml.etree`로 파싱.
- 최신 영상 ID가 저장값과 다르면 웹훅으로 영상 제목·링크를 전송하고 저장값 갱신.
- 저장값이 없을 때(첫 실행)는 저장만 하고 알리지 않는다 (재시작 시 옛 영상 재알림 방지).
- `@everyone` 체크박스는 업로드 알림에도 동일 적용.

## 5A.4 실패 처리·비밀값
- 2xx가 아니면 패널 로그에 기록. 재시도하지 않는다 (중복 알림 방지).
- 웹훅 URL은 비밀값이다. git 제외된 `studio.ini`(QSettings)에만 저장하고, 입력란은 가림 처리한다.

## 5A.5 하지 않을 것
- 알림 문구 편집기, 다중 웹훅 동시 전송, 방송 종료 알림.

# 6. 안정성

- 모든 HTTP 호출은 UI 스레드 밖에서 실행하고, 타임아웃(1~2초)을 둔다.
- TTS 서버가 응답하지 않아도 메인 UI는 계속 작동한다.
- 서버 프로세스가 비정상 종료되면 상태를 OFF로 표시하고 로그를 남긴다 (자동 재시작은 하지 않음).

# 7. 마일스톤

## M1 — 단일 창 + TTS 1단계
- [x] PySide6 메인 창, 사이드바, 상태바
- [x] TTS Dock 패널: 시작/정지, `/health` 상태, 테스트 `/speak`, 로그
- [x] 이미 실행 중인 서버 감지 및 연결
- [x] Dock 레이아웃 저장·복원 (`QSettings`)
- [x] 다크 테마 (Qt 스타일시트 또는 Fusion 팔레트)
- [x] 보기 메뉴: 패널 켜기/끄기, 패널 배치 초기화

완료 조건: Studio 하나만 실행해 TTS 서버를 켜고, 테스트 문장이 들리고, 위플랩 채팅이 기존처럼 읽힌다.

## M2 — TTS 2단계 (대기열 제어)
- [x] `tts/server.py`에 `/queue`, `/pause`, `/resume`, `/skip`, `/clear` 추가
- [x] 패널에 대기열 표시 및 제어
- [x] 상태바에 마지막 채팅 수신 시각 표시

완료 조건: Studio에서 대기열을 보고 일시정지·건너뛰기가 가능하다.

## M3 — 알림 모듈 (디스코드 웹훅)
- [x] `notify.py` 분리, 사이드바·보기 메뉴에 알림 패널 추가
- [x] 웹훅 URL·방송 링크·채널 ID·`@everyone`(기본 켬) 설정 저장
- [x] 방송 시작 알림: 방송 제목 + 방송 링크 임베드 전송
- [x] 유튜브 RSS 10분 주기 감지 및 새 영상 알림 (첫 실행 시 알림 생략)
- [x] 메시지 생성·RSS 파싱 assert 테스트 (`test_main.py`)

완료 조건: 버튼 한 번으로 디스코드에 제목·링크가 담긴 방송 알림이 올라가고, 새 유튜브 영상이 10분 안에 자동 알림된다.

## 보류 — 위플랩 내장 브라우저
- 기존 Tampermonkey 방식이 정상 동작하므로 보류한다.
- 진행 시: Qt WebEngine에서는 `GM_xmlhttpRequest`가 없으므로, 스크립트를 `runJavaScript`/`QWebEngineScript`로 주입하고 QWebChannel로 Python에 직접 전달하는 방식을 검토한다. 로그인 세션 유지 여부를 먼저 검증한다.

# 8. 개발 원칙

- Git으로 관리한다 (루트 저장소 하나).
- 기존 정상 작동 코드는 검증 없이 교체하지 않는다.
- 추상화는 실제 사례가 두 개 생긴 뒤에 만든다.
- 실행 가능한 상태를 유지하면서 점진적으로 확장한다.

---

## 변경 이력

| 버전 | 날짜 | 내용 |
|---|---|---|
| 0.1 | 2026-11 | 초기 아키텍처 계획 작성 |
| 0.2 | 2026-11-27 | 검토 반영: TTS 서버 별도 프로세스 유지·경로 참조, QDockWidget 단일화, 공통 계층(Event Bus 등) 보류, Phase 순서 정리, 대기열 API 추가 계획, 포트 충돌·토큰 정책 명시, 상태바 표시 항목 현실화 |
| 0.3 | 2026-11-27 | TTS 저장소를 `tts/`로 병합(subtree, 이력 유지), 의존성·가상환경 루트로 통합 |
| 0.4 | 2026-12-02 | M3를 알림 모듈(디스코드 웹훅: 방송 시작 알림 제목·링크, 유튜브 업로드 알림)로 확정, `notify.py` 분리 |
| 0.5 | 2026-12-06 | 방송 시작 알림에 치지직 링크 추가 |
