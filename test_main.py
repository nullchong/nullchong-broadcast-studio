from main import last_chat_text, status_text

assert status_text(True, True, 3) == "TTS: ON (Studio 실행, 대기 3)"
assert status_text(True, False) == "TTS: ON (외부 실행, 대기 0)"
assert status_text(False, True) == "TTS: 응답 없음"
assert status_text(False, False) == "TTS: OFF"
assert last_chat_text(None) == "마지막 채팅: -"
assert last_chat_text(1000, now=1030).endswith("(30초 전)")
assert last_chat_text(1000, now=1000 + 150).endswith("(2분 전)")
print("ok")

from notify import build_message, latest_video

m = build_message("제목", [("SOOP", "https://s"), ("YouTube", "https://y")], "방송 시작", True)
assert m["content"] == "@everyone 방송 켰어요!" and m["embeds"][0]["title"] == "제목" and "url" not in m["embeds"][0]
assert m["embeds"][0]["description"] == "방송 시작\n" + r"SOOP \[[바로가기](https://s)\]" + "\n" + r"YouTube \[[바로가기](https://y)\]"
m = build_message("t", [("SOOP", ""), ("YouTube", "https://y")], "d", False)
assert m["content"] == "방송 켰어요!" and "SOOP" not in m["embeds"][0]["description"]
rss = b"""<feed xmlns="http://www.w3.org/2005/Atom" xmlns:yt="http://www.youtube.com/xml/schemas/2015">
<entry><yt:videoId>abc</yt:videoId><title>new</title><link rel="alternate" href="https://youtu.be/abc"/></entry>
<entry><yt:videoId>old</yt:videoId><title>old</title><link href="x"/></entry></feed>"""
assert latest_video(rss) == ("abc", "new", "https://youtu.be/abc")
assert latest_video(b'<feed xmlns="http://www.w3.org/2005/Atom"/>') is None
print("notify ok")
assert build_message("t", [("SOOP", "u")], "방송 시작", False, "엘소드")["embeds"][0]["description"].split("\n")[1] == "카테고리: 엘소드"
assert "카테고리" not in build_message("t", [("SOOP", "u")], "d", False)["embeds"][0]["description"]
print("category ok")

from songs import fmt_duration, volume_icon_name

assert fmt_duration(185) == "3:05" and fmt_duration(0) == "0:00" and fmt_duration(600) == "10:00"
assert volume_icon_name(0) == "volume_mute" and volume_icon_name(50) == "volume_down" and volume_icon_name(100) == "volume_up"
print("songs ok")
