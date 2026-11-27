from main import last_chat_text, status_text

assert status_text(True, True, 3) == "TTS: ON (Studio 실행, 대기 3)"
assert status_text(True, False) == "TTS: ON (외부 실행, 대기 0)"
assert status_text(False, True) == "TTS: 응답 없음"
assert status_text(False, False) == "TTS: OFF"
assert last_chat_text(None) == "마지막 채팅: -"
assert last_chat_text(1000, now=1030).endswith("(30초 전)")
assert last_chat_text(1000, now=1000 + 150).endswith("(2분 전)")
print("ok")
