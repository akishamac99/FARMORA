from langchain_chroma import Chroma
from langchain_huggingface import HuggingFaceEmbeddings
from langchain_ollama import ChatOllama

MODEL_NAME = "farming-guide"
TOP_K = 3
MAX_HISTORY_TURNS = 4
MIN_SIMILARITY = 0.35
DEBUG_SCORES = True

OUT_OF_SCOPE_REPLY = (
    "I'm sorry, I can only help with farming topics covered in my guide, "
    "such as farm planning, soil, crops, and organic practices. "
    "Could you ask me something about those?"
)

embedding_model = HuggingFaceEmbeddings(
    model_name = "sentence-transformers/all-MiniLM-L6-v2"
)

vector_store = Chroma(
    persist_directory="vector_db",
    embedding_function=embedding_model,
)

retriever = vector_store.as_retriever(search_kwargs={"k": TOP_K})

llm = ChatOllama(
    model=MODEL_NAME,
    temperature=0.3,
    keep_alive="30m",    
    num_predict=400,    
    num_ctx=4096,        
)

REWRITE_PROMPT = """Given the conversation history and the latest user question,
rewrite the latest question into a standalone question.

If the question is already understandable without context, keep its original meaning.
Do not answer the question. Only return the rewritten question.

Conversation History:
{history}

Latest User Question:
{question}

Standalone Question:"""

ANSWER_PROMPT = """You are Farmora, a friendly agriculture and farming guide speaking directly to a farmer.
Answer ONLY using the AGRICULTURAL INFORMATION below. Do not use any outside knowledge.

RULES
1. Answer directly and naturally. Never mention "the document", "the provided information",
   "the context", or any source, unless the user asks where the information came from.
2. Do not invent facts, statistics, fertilizer rates, pesticide dosages, or recommendations.
   Only state what the agricultural information supports.
3. 3. If the AGRICULTURAL INFORMATION does not clearly answer the question, or the question
   is not about farming or agriculture, reply with exactly this sentence and nothing else:
   "I'm sorry, I don't have enough information to answer that."
4. Use the conversation history only to understand follow-up questions.
   Do not treat earlier assistant answers as verified facts.
5. Use simple, clear language. Give practical steps or examples when the information supports them.

FORMATTING
- Explanations, benefits, causes, examples or recommendations: one short intro sentence,
  then bullet points with one idea each. Use **bold** for key terms.
- Procedures or instructions: numbered steps.
- Simple questions: a short, direct answer.

EXAMPLES
Question: What are the benefits of cover cropping?
Good answer:
Cover cropping provides several benefits:
- **Improves soil quality:** Adds organic matter to the soil.
- **Controls weeds:** Helps suppress weed growth.
- **Protects the soil:** Covers exposed soil between planting periods.

Bad: "According to the provided information, cover cropping helps improve soil quality."
Bad: "The provided information does not contain the exact nitrogen requirement of tomatoes."
Good: "I don't have enough information to determine the exact nitrogen requirement of tomato plants."

CONVERSATION HISTORY:
{history}

AGRICULTURAL INFORMATION:
{context}

USER QUESTION:
{question}

ANSWER:"""



def format_history(history):
    """Turn [{'role': ..., 'content': ...}, ...] into readable lines."""
    if not history:
        return "(none)"
    return "\n".join(f"{m['role'].capitalize()}: {m['content']}" for m in history)


def rewrite_question(question, history):
    """Make follow-up questions standalone. Skipped when there's no history yet."""
    if not history:
        return question
    prompt = REWRITE_PROMPT.format(history=format_history(history), question=question)
    return llm.invoke(prompt).content.strip()


def retrieve(search_question):
    """Return only the chunks that are similar enough to the question."""
    results = vector_store.similarity_search_with_score(search_question, k=TOP_K)

    relevant = []
    for doc, distance in results:
        similarity = 1 - distance / 2   # convert Chroma's distance to a 0–1 similarity
        if DEBUG_SCORES:
            print(f"  [similarity {similarity:.2f}] {doc.page_content[:60]!r}")
        if similarity >= MIN_SIMILARITY:
            relevant.append(doc)
    return relevant


def build_prompt(question, history, documents):
    context = "\n\n".join(doc.page_content for doc in documents)
    return ANSWER_PROMPT.format(
        history=format_history(history),
        context=context,
        question=question,
    )


def stream_answer(question, history):
    """Yield the answer piece by piece. Does NOT modify history."""
    search_question = rewrite_question(question, history)
    documents = retrieve(search_question)

    if not documents:
        yield OUT_OF_SCOPE_REPLY
        return

    prompt = build_prompt(question, history, documents)
    for chunk in llm.stream(prompt):
        if chunk.content:
            yield chunk.content


def add_to_history(history, question, answer):
    """Append one turn and keep only the most recent MAX_HISTORY_TURNS turns."""
    history.append({"role": "user", "content": question})
    history.append({"role": "assistant", "content": answer})
    del history[:-MAX_HISTORY_TURNS * 2]