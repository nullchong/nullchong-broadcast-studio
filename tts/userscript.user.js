// ==UserScript==
// @name         Nullchong weflab Chat TTS
// @namespace    nullchong-local-tts
// @version      0.2.1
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

  // 숲·치지직 채팅창: 서버에 쌓인 명령어 답장("chat": true)을 가져와 방송 채팅으로 보냄. 이 창을 방송 내내 열어둘 것
  // 플랫폼 이름은 위플랩에서 들어오는 이름(PLATFORM_NAMES)과 같아야 함
  const SENDERS = {
    "dashboard.sooplive.com": { platform: "SOOP", input: "#write_area", button: "#btn_send" },
    "chzzk.naver.com": { platform: "치지직", input: '[placeholder^="채팅을 입력"]', button: "#send_chat_or_donate" }
  };
  const sender = SENDERS[location.hostname];
  if (sender) {
    const outbox = [];
    const typeAndSend = (text) => {
      const input = document.querySelector(sender.input);
      const button = document.querySelector(sender.button);
      if (!input || !button) return console.warn("[늘춍 TTS] 채팅 입력창을 못 찾음:", sender);
      input.focus();
      if (input.tagName === "TEXTAREA") {  // React가 값 변경을 알아채도록 기본 setter 사용
        Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, "value").set.call(input, text);
      } else {  // contenteditable: 에디터가 알아채도록 실제 입력처럼 넣고, 안 되면 직접 넣음
        document.getSelection().selectAllChildren(input);
        document.execCommand("insertText", false, text);
        if (input.textContent !== text) input.textContent = text;
      }
      input.dispatchEvent(new Event("input", { bubbles: true }));
      pendingClick = button;  // 다음 틱에 전송 (React 반영 대기)
    };
    let pendingClick = null, odd = false;
    const tick = () => {
      if (pendingClick) { pendingClick.click(); pendingClick = null; return; }
      if ((odd = !odd)) return;  // 1초 틱 → 2초에 한 번 동작 (도배 방지)
      if (outbox.length) return typeAndSend(outbox.shift());
      GM_xmlhttpRequest({
        method: "GET",
        url: SERVER.replace("/speak", "/chat?platform=" + encodeURIComponent(sender.platform)),
        onload: (r) => { try { outbox.push(...JSON.parse(r.responseText).messages); } catch (e) { /* 서버 꺼짐 */ } }
      });
    };
    // 창이 최소화되면 크롬이 페이지 타이머를 1분 간격까지 늦춤 → Worker 타이머는 안 늦춰지므로 그걸로 틱을 받음
    try {
      const w = new Worker(URL.createObjectURL(new Blob(["setInterval(() => postMessage(0), 1000)"])));
      w.onmessage = tick;
    } catch (e) {
      console.warn("[늘춍 TTS] Worker 생성 실패, 일반 타이머 사용 (최소화 시 느려짐):", e);
      setInterval(tick, 1000);
    }
    console.log("[늘춍 TTS] 채팅 전송기 로드 완료:", sender.platform);
    return;
  }

  if (!location.hostname.endsWith(TARGET_HOST)) {
    return;
  }

  // 같은 DOM 노드를 두 번 읽지 않도록 노드 단위로 기록 (같은 내용 반복 채팅은 정상적으로 읽음)
  const seen = new WeakSet();
  const PLATFORM_NAMES = { afreeca: "SOOP", soop: "SOOP", chzzk: "치지직", naver: "치지직", youtube: "YouTube" };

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
