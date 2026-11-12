"""
Farmora web server.

Run:  python app.py   then open http://127.0.0.1:5000
"""
import os
import uuid

from flask import Flask, Response, jsonify, render_template, request, session, stream_with_context

from rag import add_to_history, stream_answer

app = Flask(__name__)
app.secret_key = os.environ.get("FLASK_SECRET_KEY", "dev-only-change-me")


histories = {}


def get_history():
    if "sid" not in session:
        session["sid"] = uuid.uuid4().hex
    return histories.setdefault(session["sid"], [])


@app.route("/")
def index():
    get_history()
    return render_template("index.html")


@app.post("/chat")
def chat():
    data = request.get_json(silent=True) or {}
    question = (data.get("message") or "").strip()
    if not question:
        return jsonify(error="Message is empty."), 400

    history = get_history()

    def generate():
        answer = ""
        try:
            for piece in stream_answer(question, history):
                answer += piece
                yield piece
        except Exception: 
            app.logger.exception("Chat failed")
            yield "\n\n⚠️ Sorry, I couldn't reach the farming model. Make sure Ollama is running."
            return
        add_to_history(history, question, answer)

    return Response(stream_with_context(generate()), mimetype="text/plain; charset=utf-8")


@app.post("/reset")
def reset():
    history = get_history()
    history.clear()
    return jsonify(ok=True)


if __name__ == "__main__":
    app.run(debug=True, port=5050)