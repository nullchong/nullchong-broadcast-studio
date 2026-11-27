// ==UserScript==
// @name         Nullchong weflab Chat TTS
// @namespace    nullchong-local-tts
// @version      0.1.0
// @description  위플랩 채팅을 로컬 TTS 서버로 전달하는 초기 수집기
// @match        *://*/*
// @run-at       document-idle
// @grant        GM_xmlhttpRequest
// @connect      127.0.0.1
// ==/UserScript==

(() => {
  "use strict";

  // 1) 위플랩 채팅창 페이지에서만 켜지도록 실제 주소의 호스트명을 입력하세요.
  // 예: const TARGET_HOST = "chat.example.com";
  const TARGET_HOST = "weflab.com";

  // 2) 위플랩 채팅 행. .chat_fix(고정 채팅 복제본)는 제외해 중복 읽기 방지
  const CHAT_SELECTOR = ".chat_area .chat_list .chat_box";

  const SERVER = "http://127.0.0.1:8765/speak";
  const TOKEN = "change-this-local-token";

  if (!location.hostname.endsWith(TARGET_HOST)) {
    return;
  }

  // 같은 DOM 노드를 두 번 읽지 않도록 노드 단위로 기록 (같은 내용 반복 채팅은 정상적으로 읽음)
  const seen = new WeakSet();
  const PLATFORM_NAMES = { afreeca: "SOOP", soop: "SOOP", youtube: "YouTube" };

  // 위플랩 채팅 행 구조 (main.js 템플릿 기준):
  // <div class="chat_box {platform} chat" data-platform data-id data-name>
  //   <p class="name"><span class="nick">닉네임<span class="id">(아이디)</span></span></p>
  //   <p class="text">본문</p>
  // </div>
  function extractMessage(node) {
    if (!(node instanceof Element) || seen.has(node)) return null;
    seen.add(node);

    const nickname = (node.dataset.name || "").trim();
    const message = (node.querySelector(".text")?.textContent || "").replace(/\s+/g, " ").trim();
    if (!message) return null;

    const raw = (node.dataset.platform || "").toLowerCase();
    const platform = PLATFORM_NAMES[raw] || raw || "weflab";
    return { nickname, message, platform };
  }

  function sendToTTS(item) {
    const spoken = item.message;

    GM_xmlhttpRequest({
      method: "POST",
      url: SERVER,
      headers: {
        "Content-Type": "application/json",
        "X-TTS-Token": TOKEN
      },
      data: JSON.stringify({
        text: spoken,
        nickname: item.nickname,
        platform: item.platform
      }),
      onload: (response) => {
        if (response.status !== 202) {
          console.warn("[늘춍 TTS] 서버 응답 오류:", response.status, response.responseText);
        }
      },
      onerror: (error) => console.error("[늘춍 TTS] 로컬 서버 연결 실패:", error)
    });
  }

  function scanAddedNode(node) {
    if (!(node instanceof Element)) return;

    const candidates = [];
    if (node.matches(CHAT_SELECTOR)) candidates.push(node);
    node.querySelectorAll(CHAT_SELECTOR).forEach(el => candidates.push(el));

    for (const candidate of candidates) {
      const item = extractMessage(candidate);
      if (item) {
        console.log("[늘춍 TTS] 채팅 감지:", item);
        sendToTTS(item);
      }
    }
  }

  // 이미 화면에 있는 과거 채팅은 읽지 않고, 이후 새로 추가되는 메시지만 읽습니다.
  const observer = new MutationObserver(records => {
    for (const record of records) {
      for (const node of record.addedNodes) scanAddedNode(node);
    }
  });

  observer.observe(document.body, { childList: true, subtree: true });
  console.log("[늘춍 TTS] 수집기 로드 완료. CHAT_SELECTOR와 TARGET_HOST 설정을 확인하세요.");
})();
