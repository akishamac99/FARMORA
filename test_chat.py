"""
Chat with the running web server from the terminal.
Start the server first (python app.py), then run: python test_chat.py
"""
import codecs
import http.cookiejar
import json
import urllib.request

URL = "http://127.0.0.1:5050/chat"


opener = urllib.request.build_opener(
    urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar())
)

while True:
    question = input("\nYou: ").strip()
    if question.lower() in {"quit", "exit"}:
        break
    if not question:
        continue

    request = urllib.request.Request(
        URL,
        data=json.dumps({"message": question}).encode("utf-8"),
        headers={"Content-Type": "application/json"},
    )
    decoder = codecs.getincrementaldecoder("utf-8")()

    print("Farmora: ", end="", flush=True)
    with opener.open(request) as response:
        while True:
            data = response.read1(1024)
            if not data:
                break
            print(decoder.decode(data), end="", flush=True)
    print()