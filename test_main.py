from main import status_text

assert status_text(True, True, 3) == "TTS: ON (Studio 실행, 대기 3)"
assert status_text(True, False) == "TTS: ON (외부 실행, 대기 0)"
assert status_text(False, True) == "TTS: 응답 없음"
assert status_text(False, False) == "TTS: OFF"
print("ok")
