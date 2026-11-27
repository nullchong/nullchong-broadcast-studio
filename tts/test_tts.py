import pyttsx3

engine = pyttsx3.init("sapi5")
engine.setProperty("rate", 175)
engine.setProperty("volume", 1.0)
engine.say("늘춍 티티에스 테스트입니다. 한국어 음성이 들리면 성공입니다.")
engine.runAndWait()
print("테스트 완료")
