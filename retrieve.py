"""
Terminal version of Farmora (useful for quick testing without the browser).

Run:  python retrieve.py
"""
from rag import add_to_history, stream_answer

history = []

while True:
    question = input("\nAsk your farming question (or 'quit'): ").strip()
    if question.lower() in {"quit", "exit"}:
        break
    if not question:
        continue

    print("\nFarming Guide: ", end="", flush=True)
    answer = ""
    for piece in stream_answer(question, history):
        answer += piece
        print(piece, end="", flush=True)
    print()

    add_to_history(history, question, answer)