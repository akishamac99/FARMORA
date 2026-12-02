<<<<<<< HEAD
# retrieve.py
# Farmora's RAG engine. Answers come only from the farming documents,
# word for word.
#
# Steps for every question:
#   1. Rewrite a follow-up question so it makes sense on its own
#      ("what about the second step?"). Only the search uses this.
#   2. Add the documents' words for crops and animals named in other
#      words ("pigery" -> "hog", "FPJ" -> "Fermented Plant Juice").
#   3. Search the small passages, score each section by its best
#      passage, and keep only sections close to the best match and
#      about the crop or animal the user named.
#   4. The AI writes the answer from the lines of those sections that
#      answer the question, in their order, as lists or a table.
#   5. Every sentence it writes is checked against the sections before
#      it is shown (grounding.py); a sentence with facts that aren't in
#      them is left out. A line the AI skipped is added word for word
#      only if it answers the question too (MIN_LINE_RELEVANCE).
#
# If the AI (Ollama) isn't running, Farmora shows the sections
# themselves instead.
# English reply asking for the question in English.
#
# Run "python retrieve.py" to try it in the terminal.

import json
import random
import re
import numpy as np

from langchain_core.documents import Document
from langchain_core.messages import HumanMessage, SystemMessage
from langchain_ollama import ChatOllama

from grounding import GroundingChecker, StreamingChecker, farming_words, missing_lines
from ingest import (
    PASSAGES_COLLECTION,
    SECTIONS_COLLECTION,
    load_embedding_model,
    open_collection
)


# ---------------------------------------------------------------
# Settings
# ---------------------------------------------------------------

# Scores go from 0 (unrelated) to 1 (same meaning). Questions the
# documents answer score about 0.50-0.85, unrelated questions below 0.47.
PASSAGES_TO_SEARCH = 40        # passages compared with each question
MIN_RELEVANCE = 0.48           # below this, the documents can't answer
SCORE_WINDOW = 0.08            # keep sections close to the best match
MAX_SECTIONS = 4               # most sections given to the AI
MAX_ANSWER_CHARACTERS = 14000  # most document text given to the AI (about 3,500 tokens)

# A line the AI skipped is put back only if it is this close to the
# question. Lines that answer a question score about 0.60-0.80; the
# other lines of the same section about 0.25-0.50.
MIN_LINE_RELEVANCE = 0.60

# Overview sections (what a crop is, its uses, nutrition) are only
# shown for questions that ask for that, or when nothing else matches
DESCRIPTION_QUESTION = re.compile(
    r"\b(?:what\s+(?:is|are)|what's|tell\s+me\s+about|describe|overview|"
    r"benefits?|uses?|nutrition|nutritional|importance|varieties|kinds|types)\b",
    re.IGNORECASE
)

# Heading match: a section whose heading shares a rare word with the
# question ("What is fertigation?" -> "7.10 Fertigation") counts as
# relevant even when the embedding model scores it low
RARE_HEADING_WORD = 4              # a heading word in at most this many sections
HEADING_MATCH_SCORE = 0.52         # score given to a heading match
MIN_HEADING_MATCH_RELEVANCE = 0.30 # its meaning must still be at least this close

# The AI that writes the answers (built from the Modelfile)
MODEL_NAME = "farming-guide"
CONTEXT_WINDOW = 8192          # tokens the AI can read
MAX_ANSWER_TOKENS = 1500       # longest answer

# How much of the conversation is used to understand a follow-up question
HISTORY_FOR_REWRITE = 6        # messages
HISTORY_ANSWER_LENGTH = 400    # characters kept from each earlier answer

# Sent to the browser after the answer, followed by the list of
# documents used (must match script.js)
SOURCES_MARKER = "[[FARMORA_SOURCES]]"

# When the documents can't answer, Farmora asks the user to say more
# instead of just refusing. Their reply is read together with the
# earlier question (rewrite_question), so "it's for my tomatoes" works.
# is_refusal() and script.js look for NO_INFO_START at the start.
NO_INFO_START = "I couldn't find that in my farming guides"
NO_INFO_ANSWER = (
    NO_INFO_START + ". Can you tell me a bit more about what you'd like to know? "
    "For example, which crop or animal it's about, and what you're trying "
    "to do or what problem you're seeing."
)

# Shown before the sections themselves when the AI isn't running
ANSWER_OPENING = "Here is what Farmora's farming guides say:\n\n"

# Suggested after a refusal, so the user has questions that work
REDIRECT_SUGGESTIONS = 3

GREETING_ANSWER = (
    "Hello! I'm Farmora, your farming guide. Ask me about rice, corn, "
    "vegetables, strawberry, composting, organic concoctions, or raising "
    "hogs, chickens, goats and sheep, and I'll show you what the farming "
    "guides say."
)

THANKS_ANSWER = "You're welcome! Let me know if you have another farming question."

ENGLISH_ONLY_ANSWER = (
    "I can only answer questions in English. "
    "Please ask your farming question in English."
)

GREETING_PATTERN = re.compile(
    r"^(hi|hello|hey|good (morning|afternoon|evening|day))\b[\s!.,?]*(farmora)?[\s!.]*$",
    re.IGNORECASE
)
THANKS_PATTERN = re.compile(
    r"^(thanks|thank you|thank you so much|ok|okay|great|nice)[\s!.,]*(farmora)?[\s!.]*$",
    re.IGNORECASE
)

# Profanity: Farmora stays calm instead of refusing or copying the words.
# Whole words only, so words like "shiitake" are not matched.
PROFANE_WORDS = [
    # English
    r"fuck\w*", r"motherfuck\w*", r"shit", r"shitty", r"bullshit", r"bitch\w*",
    r"bastards?", r"assholes?", r"dickhead", r"damn\w*", r"crap", r"crappy",
    r"wtf", r"stfu", r"pissed", r"screw you",
]
PROFANITY_PATTERN = re.compile(r"\b(" + "|".join(PROFANE_WORDS) + r")\b", re.IGNORECASE)

# Reply when the message is only frustration or insults
CALM_ANSWER = (
    "I can tell you're frustrated, and that's completely understandable. "
    "Farming problems can be stressful. Let's take it one step at a time.\n\n"
    "Tell me what's happening: the crop or animal, what you're seeing, "
    "and when it started, and I'll find what the farming guides say."
)

# Added before the answer when a farming question includes profanity
CALM_OPENING = "I understand this is frustrating. Let's work through it together.\n\n"

# Questions shown on the welcome screen (4 are picked at random).
# Every one of these is answered by the documents.
STARTER_QUESTIONS = [
    "How do I prepare the land for hybrid rice?",
    "What are the symptoms of nitrogen deficiency in rice?",
    "How do I make compost at home?",
    "What is green manuring and what are its benefits?",
    "How do I grow strawberry runners?",
    "What are the benefits of an integrated farming system?",
    "How do I grow tomatoes?",
    "What is mokusaku and how is it used?",
    "How do I raise organic chickens?",
    "How can I prevent African swine fever?"
]

# Crops and animals: (words a user may type, words the documents use).
# Local names are kept only where the knowledge base itself uses them
# (palay, kalabasa, sili, kangkong, camote, ampalaya, sitaw, pechay, sibuyas).
# Longer names come first, so "sweet potato" is found before "potato".
CROP_GROUPS = [
    # Animals
    (["pig", "piggery", "pigery", "hog", "swine"], ["hog", "swine", "pig", "piggery"]),
    (["chicken", "poultry"], ["chicken", "poultry"]),
    (["goat"], ["goat"]),
    (["sheep"], ["sheep"]),
    (["duck"], ["duck"]),
    (["cattle", "cow"], ["cattle", "cow"]),
    (["carabao"], ["carabao"]),
    (["fish", "tilapia", "bangus"], ["fish", "tilapia", "bangus"]),
    (["shrimp"], ["shrimp"]),
    (["rabbit"], ["rabbit"]),
    (["bee", "honey"], ["bee", "honey"]),
    # Crops
    (["sweet potato", "camote", "kamote"], ["sweet potato", "camote"]),
    (["cassava"], ["cassava"]),
    (["bitter gourd", "ampalaya", "amplaya"], ["ampalaya", "bitter gourd"]),
    (["string bean", "sitaw"], ["sitaw", "asparagus bean"]),
    (["snap bean", "baguio bean"], ["snap bean", "baguio bean"]),
    (["bottle gourd", "upo"], ["upo", "bottle gourd"]),
    (["zucchini"], ["zucchini"]),
    (["mustard"], ["mustard"]),
    (["rice", "palay"], ["rice", "palay"]),
    (["corn", "maize"], ["corn", "maize"]),
    (["tomato"], ["tomato"]),
    (["eggplant"], ["eggplant"]),
    (["squash", "kalabasa"], ["squash", "kalabasa"]),
    (["pechay"], ["pechay"]),
    (["cabbage"], ["cabbage"]),
    (["okra"], ["okra"]),
    (["sili", "pepper", "chili"], ["pepper", "sili"]),
    (["strawberry", "strawberries"], ["strawberry", "strawberries"]),
    (["potato"], ["potato"]),
    (["kangkong"], ["kangkong"]),
    (["lettuce"], ["lettuce"]),
    (["onion", "sibuyas"], ["onion"]),
    (["garlic"], ["garlic"]),
    (["coffee"], ["coffee"]),
    (["mango"], ["mango"]),
    (["banana"], ["banana"]),
    (["coconut"], ["coconut"]),
    (["cacao"], ["cacao"]),
    (["papaya"], ["papaya"]),
    (["pineapple"], ["pineapple"]),
    (["calamansi"], ["calamansi"]),
    (["durian"], ["durian"]),
    (["lanzones"], ["lanzones"]),
    (["rambutan"], ["rambutan"]),
    (["avocado"], ["avocado"]),
    (["carrot"], ["carrot"]),
    (["mushroom"], ["mushroom"]),
]

# "rice hull", "corn stover" or "coconut water" are farm materials,
# not questions about growing rice, corn or coconut
MATERIAL_PATTERN = re.compile(
    r"\b(?:rice|palay|corn|maize|coconut|banana|coffee)\s+"
    r"(?:hulls?|husks?|straw|bran|stover|cobs?|water|wash|meat|oil|bracts?|"
    r"trunks?|stalks?|peels?|grounds|shells?|coir|dust)\b"
    # "chicken manure" or "fish bones" are farm materials too
    r"|\b(?:chicken|poultry|cow|cattle|carabao|goat|sheep|hog|pig|rabbit|fish|duck)\s+"
    r"(?:manure|dung|droppings|bones?|meal|oil|waste|amino)\b",
    re.IGNORECASE
)

# Other names for things in the documents, added to the search:
# (term, what the documents call it, match upper/lower case exactly)
TERM_ALIASES = [
    ("mokusaku", "wood vinegar", False),
    ("mokusako", "wood vinegar", False),
    ("IMO", "Indigenous Microorganisms", True),
    ("FPJ", "Fermented Plant Juice", True),
    ("FFJ", "Fermented Fruit Juice", True),
    ("FAA", "Fish Amino Acid", True),
    ("OHN", "Oriental Herbal Nutrient", True),
    ("LABS", "Lactic Acid Bacteria Serum", True),
    ("CalPhos", "Calcium Phosphate", False),
    ("SSNM", "Site-Specific Nutrient Management", True),
    ("IFS", "Integrated Farming System", True),
    ("ASF", "African Swine Fever", True),
    ("GAP", "Good Agricultural Practices", True),
    ("IPM", "Integrated Pest Management", True),
    ("MOET", "Minus-One Element Technique", True),
    ("LCC", "Leaf Color Chart", True),
]

# Planting-time questions need sections that really give a planting
# time, not wet/dry-season fertilizer or spacing notes
MONTHS = (
    "january|february|march|april|may|june|july|august|september|"
    "october|november|december"
)
SEASONS = r"(?:wet|dry|rainy|rain|summer|winter|cool)"
PLANTING_TIME_QUESTION = re.compile(
    r"\b(?:best\s+(?:season|time|month)s?\s+to\s+(?:plant|grow|sow)|"
    r"when\s+(?:should\s+i\s+|do\s+i\s+|to\s+)?(?:plant|grow|sow)|"
    r"planting\s+(?:season|time|period|month)|"
    r"what\s+(?:season|month)\b.{0,40}\b(?:plant|grow|sow))",
    re.IGNORECASE
)
PLANTING_TIME_EVIDENCE = re.compile(
    rf"\b(?:planting|sowing)\s+(?:is\s+done|should\s+be\s+done|may\s+be\s+done|"
    rf"takes\s+place|is\s+recommended)\b.{{0,100}}(?:{SEASONS}\s+(?:season|months)|{MONTHS})"
    rf"|\b(?:plant|sow)\s+(?:during|in)\s+(?:the\s+)?{SEASONS}\s+(?:season|months)\b"
    rf"|\b(?:ideal|best)\s+planting\s+(?:season|time|period|month)"
    rf"|\bplanting\s+(?:season|calendar|period)\b"
    rf"|\bbest\s+time\s+to\s+plant\b"
    rf"|\bplant(?:ing)?\s+(?:from|between)\s+(?:{MONTHS})\b"
    rf"|\b(?:{MONTHS})\s*(?:-|to|until)\s*(?:{MONTHS})\b",
    re.IGNORECASE
)

# Section names not worth suggesting as a follow-up
SKIPPED_FOLLOW_UP_SECTIONS = re.compile(
    r"introduction|references?|continued|contents|acknowledg|prepared by|"
    r"for more information|contact|source",
    re.IGNORECASE
)
MAX_FOLLOW_UP_NAME = 40


# ---------------------------------------------------------------
# Load the embedding model and the vector database
# ---------------------------------------------------------------

embedding_model = load_embedding_model()

passages = open_collection(PASSAGES_COLLECTION, embedding_model)
sections = open_collection(SECTIONS_COLLECTION, embedding_model)

if len(passages.get(limit=1)["ids"]) == 0:
    print("\n[Farmora] The knowledge base is empty. Run: python ingest.py\n")

# Writes the answers. Low temperature: stay close to the document text.
answer_llm = ChatOllama(
    model=MODEL_NAME,
    temperature=0,
    num_ctx=CONTEXT_WINDOW,
    num_predict=MAX_ANSWER_TOKENS,
    keep_alive="30m"
)

# Rewrites follow-up questions for the search (never answers)
helper_llm = ChatOllama(
    model=MODEL_NAME,
    temperature=0,
    num_ctx=CONTEXT_WINDOW,
    num_predict=80,
    keep_alive="30m"
)


def normalize_text(value):
    """Normalize text for simple comparisons."""
    return re.sub(
        r"[^a-z0-9\s]",
        "",
        str(value or "").lower()
    ).strip()


def is_general_crop_definition_question(question, metadata):
    """
    Detect questions asking for a general crop definition.

    Example:
        What is strawberry?

    Only applies when the question refers to the crop itself,
    not a specific variety such as Toyonoka.
    """

    match = re.match(
        r"^\s*(?:what\s+is|define|definition\s+of)\s+(?:a|an|the)?\s*(.+?)\s*[?.!]*$",
        question,
        re.IGNORECASE
    )

    if not match:
        return False

    requested_subject = normalize_text(match.group(1))
    crop = normalize_text(metadata.get("crop", ""))

    if not crop:
        return False

    # Apply this rule only when the question asks about the crop itself.
    return requested_subject in {
        crop,
        crop + " plant"
    }


def is_definition_record(metadata):
    """
    Check whether a knowledge-base record actually contains
    general definition or overview information.
    """

    fields = [
        metadata.get("topic", ""),
        metadata.get("subtopic", ""),
        metadata.get("content_type", ""),
        metadata.get("specific_knowledge", "")
    ]

    record_description = normalize_text(" ".join(map(str, fields)))

    allowed_terms = [
        "definition",
        "overview",
        "general information",
        "basic information"
    ]

    return any(
        term in record_description
        for term in allowed_terms
    )


def matches_question_intent(question, metadata):
    """
    Prevent related but unsuitable records from being used
    as answers to general definition questions.
    """

    if is_general_crop_definition_question(question, metadata):
        return is_definition_record(metadata)

    return True


def warm_up():
    # Loads both models so the first question doesn't wait for them
    try:
        embedding_model.embed_query("Farmora warm-up")
    except Exception as problem:
        print("\n[Farmora] Could not load the embedding model:", problem, "\n")

    try:
        helper_llm.invoke("Reply with OK.")
        print("\n[Farmora] Ready. Answers come only from the documents.\n")
    except Exception as problem:
        print("\n[Farmora] Ollama isn't reachable, so answers will show the "
              "document sections themselves:", problem, "\n")


# ---------------------------------------------------------------
# Small helper functions
# ---------------------------------------------------------------

def get_starter_questions():
    return random.sample(STARTER_QUESTIONS, 4)


def get_redirect_questions():
    # Questions the documents answer, suggested after a refusal
    return random.sample(STARTER_QUESTIONS, REDIRECT_SUGGESTIONS)


def is_refusal(answer):
    # The refusal can follow a calm opening line, so it is looked for
    # anywhere. "I'm sorry" is the refusal saved by older versions.
    return NO_INFO_START in answer or answer.strip().startswith("I'm sorry")


def remove_profanity(text):
    # Returns the text without profanity, and whether any was found
    cleaned, count = PROFANITY_PATTERN.subn(" ", text)
    cleaned = " ".join(cleaned.split())
    return cleaned, count > 0


def small_talk_answer(question):
    # Greetings and thanks don't need a document search
    text = question.strip()

    if GREETING_PATTERN.match(text):
        return GREETING_ANSWER
    if THANKS_PATTERN.match(text):
        return THANKS_ANSWER
    return None


def word_in(word, text):
    # True if the word is in the text as a whole word ("hog" or "hogs",
    # but not "hedgehog")
    pattern = r"\b" + re.escape(word) + r"(?:s|es)?\b"
    return re.search(pattern, text, re.IGNORECASE) is not None


def count_word(word, text):
    pattern = r"\b" + re.escape(word) + r"(?:s|es)?\b"
    return len(re.findall(pattern, text, re.IGNORECASE))


def base_section_name(name):
    return re.sub(r"\s*\(continued\)\s*$", "", name, flags=re.IGNORECASE).strip()


# ---------------------------------------------------------------
# Step 1: Understand which crop or animal the question is about
# ---------------------------------------------------------------

def crops_in_question(question):
    # Returns the document words for every crop or animal the question
    # names. Farm materials such as "rice hull" don't count, and a
    # longer name hides the shorter one inside it ("sweet potato" is
    # not also "potato").
    text = MATERIAL_PATTERN.sub(" ", question)

    found = []
    for user_words, document_words in CROP_GROUPS:
        for word in user_words:
            if word_in(word, text):
                found.append(document_words)
                text = re.sub(r"\b" + re.escape(word) + r"(?:s|es)?\b", " ", text,
                              flags=re.IGNORECASE)
                break
    return found


def make_search_question(question):
    # Adds the documents' words to the search:
    #   "what is pigery" -> "what is pigery hog"
    extra = []

    for document_words in crops_in_question(question):
        if not any(word_in(word, question) for word in document_words):
            extra.append(document_words[0])

    # "what is mokusaku" -> "... wood vinegar", "what is FPJ" -> "... Fermented Plant Juice"
    for term, meaning, case_sensitive in TERM_ALIASES:
        flags = 0 if case_sensitive else re.IGNORECASE
        if re.search(r"(?<!\w)" + re.escape(term) + r"(?!\w)", question, flags):
            if meaning.lower() not in question.lower() and meaning not in extra:
                extra.append(meaning)

    if len(extra) == 0:
        return question
    return question + " " + " ".join(extra)


def is_about_crops(metadata, text, crops):
    # A section is about the crop if its document, subject or section
    # name names it, or its text mentions it more than once (a hog
    # guide that mentions corn once as feed is not a corn guide)
    if len(crops) == 0:
        return True

    # A general guide (composting, concoctions, botanical pesticides,
    # food safety ...) has no crop of its own and is always kept:
    # "How do I make FPJ from kangkong?" is answered by the FPJ section
    if metadata.get("crop", "") == "":
        return True

    label = " ".join([metadata["document"], metadata["subject"], metadata["section"]])

    for document_words in crops:
        if any(word_in(word, label) for word in document_words):
            return True
        if sum(count_word(word, text) for word in document_words) >= 2:
            return True
    return False


def gives_planting_time(metadata, text):
    if PLANTING_TIME_EVIDENCE.search(text):
        return True
    if re.search(r"planting (?:season|time|calendar|period)", metadata["section"], re.IGNORECASE):
        return re.search(rf"\b(?:{SEASONS}\s+season|{MONTHS})\b", text, re.IGNORECASE) is not None
    return False


# ---------------------------------------------------------------
# Step 2: Find the relevant sections of the documents
# ---------------------------------------------------------------

def build_heading_index():
    # The words of every section's headings ("7.10 Fertigation",
    # "Air layering"), and in how many sections each word appears
    found = sections.get(include=["metadatas"])
    index = []
    counts = {}
    for section_id, metadata in zip(found["ids"], found["metadatas"]):
        words = farming_words(metadata["document"] + " " + metadata["section"])
        index.append((section_id, metadata, words))
        for word in words:
            counts[word] = counts.get(word, 0) + 1
    return index, counts


HEADING_INDEX, HEADING_WORD_COUNTS = build_heading_index()


def heading_matches(search_question):
    # Sections whose headings share a rare word with the question, e.g.
    # "What is fertigation?" -> "7.10 Fertigation". The embedding model
    # scores rare technical words poorly, so these are found here too.
    words = farming_words(search_question)
    matches = {}
    for section_id, metadata, heading_words in HEADING_INDEX:
        shared = [word for word in words & heading_words
                  if HEADING_WORD_COUNTS[word] <= RARE_HEADING_WORD]
        if shared:
            matches[section_id] = len(shared)
    return matches

def chroma_similarity_search(collection, question, k=10, where=None):
    """
    Search a raw ChromaDB collection and return:
        [(Document, cosine_similarity_score), ...]

    Uses the same embedding model as the existing retrieval setup.
    """

    if collection.count() == 0:
        return []

    # Generate the query embedding.
    query_embedding = embedding_model.embed_query(question)

    # Limit results to the number of available records.
    n_results = min(k, collection.count())

    # Query ChromaDB directly.
    results = collection.query(
        query_embeddings=[query_embedding],
        n_results=n_results,
        where=where,
        include=[
            "documents",
            "metadatas",
            "embeddings"
        ]
    )

    documents = results["documents"][0]
    metadatas = results["metadatas"][0]
    embeddings = results["embeddings"][0]

    query_vector = np.asarray(query_embedding, dtype=np.float32)

    matched_results = []

    for content, metadata, stored_embedding in zip(
        documents,
        metadatas,
        embeddings
    ):
        if not content or stored_embedding is None:
            continue

        stored_vector = np.asarray(
            stored_embedding,
            dtype=np.float32
        )

        # Calculate cosine similarity.
        denominator = (
            np.linalg.norm(query_vector) *
            np.linalg.norm(stored_vector)
        )

        if denominator == 0:
            continue

        score = float(
            np.dot(query_vector, stored_vector) / denominator
        )

        document = Document(
            page_content=content,
            metadata=metadata or {}
        )

        matched_results.append((document, score))

    # Highest similarity first.
    matched_results.sort(
        key=lambda item: item[1],
        reverse=True
    )

    return matched_results


def detect_question_intent(question):
    q = normalize_text(question)

    # Questions about named varieties or cultivars
    if any(term in q for term in [
        "varieties of",
        "strawberry varieties",
        "different varieties",
        "cultivars",
        "named varieties"
    ]):
        return "varieties"

    # Questions about botanical identity and origin
    if any(term in q for term in [
        "botanical name",
        "scientific name",
        "botanical classification",
        "origin of strawberry",
        "parent species",
        "what species"
    ]):
        return "botany"

    # Questions about flowering classifications
    if any(term in q for term in [
        "june bearing",
        "everbearing",
        "day neutral",
        "flowering types",
        "types of strawberry",
        "strawberry types"
    ]):
        return "types"

    # General definition
    if re.search(
        r"^(what is|define|definition of)\s+(the\s+)?strawberry$",
        q
    ):
        return "definition"

    return "general"


def matches_question_intent(question, metadata):
    intent = detect_question_intent(question)

    topic = normalize_text(metadata.get("topic", ""))
    subtopic = normalize_text(metadata.get("subtopic", ""))
    content_type = normalize_text(metadata.get("content_type", ""))

    record_text = " ".join([topic, subtopic, content_type])

    if intent == "varieties":
        return (
            "variet" in record_text
            or "cultivar" in record_text
        )

    if intent == "botany":
        return (
            "botan" in record_text
            or "classification" in record_text
        )

    if intent == "types":
        return (
            "flowering" in record_text
            or "types" in record_text
        )

    if intent == "definition":
        return (
            "definition" in record_text
            or "overview" in record_text
        )

    return True

def search_sections(search_question):
    # Searches passages, then scores each section by its best passage.
    results = chroma_similarity_search(
        passages,
        search_question,
        k=PASSAGES_TO_SEARCH
    )

    matches = heading_matches(search_question)

    if matches:
        results = results + chroma_similarity_search(
            passages,
            search_question,
            k=PASSAGES_TO_SEARCH,
            where={"section_id": {"$in": list(matches)}}
        )

    best = {}

    for document, score in results:
        section_id = document.metadata["section_id"]

        if section_id not in best or score > best[section_id][0]:
            best[section_id] = (score, document.metadata)

    for section_id, shared in matches.items():
        if section_id in best and best[section_id][0] >= MIN_HEADING_MATCH_RELEVANCE:
            score, metadata = best[section_id]
            raised = HEADING_MATCH_SCORE + 0.04 * (shared - 1)
            best[section_id] = (max(score, raised), metadata)

    # Filter results based on the actual question intent.
    filtered_results = []

    for score, metadata in best.values():
        if matches_question_intent(search_question, metadata):
            filtered_results.append((score, metadata))

    return sorted(
        filtered_results,
        key=lambda item: item[0],
        reverse=True
    )


def find_neighbours(metadata):
    # The PDFs were converted to text, so one topic sometimes continues
    # into the next section with the same name, e.g. "Land Preparation"
    # followed by "Land Preparation (continued)".
    found = sections.get(
        where={"$and": [
            {"document": metadata["document"]},
            {"position": {"$in": [metadata["position"] - 1, metadata["position"] + 1]}}
        ]}
    )

    neighbours = []
    for neighbour in found["metadatas"]:
        if base_section_name(neighbour["section"]).lower() == base_section_name(metadata["section"]).lower():
            neighbours.append(neighbour)
    return neighbours


def planting_time_sections(ranked, text_by_id):
    # Keeps the found sections that give a planting time. A planting
    # time is often one sentence inside a section about something else
    # (ampalaya's is under "Soil and Climatic Requirements"), so the
    # search may miss it: every section of the matching documents is
    # also checked, and each one found gets its document's best score.
    kept = [(score, metadata) for score, metadata in ranked
            if gives_planting_time(metadata, text_by_id.get(metadata["section_id"], ""))]
    kept_ids = {metadata["section_id"] for _, metadata in kept}

    document_score = {}
    for score, metadata in ranked:
        document_score.setdefault(metadata["document"], score)

    found = sections.get(where={"document": {"$in": list(document_score)}})
    for section_id, metadata, text in zip(found["ids"], found["metadatas"], found["documents"]):
        if section_id not in kept_ids and gives_planting_time(metadata, text):
            kept.append((document_score[metadata["document"]] - 0.01, metadata))
            kept_ids.add(section_id)
            text_by_id[section_id] = text

    return sorted(kept, key=lambda item: item[0], reverse=True)


def find_context(question):
    # Returns the sections to show, as a list of
    # {"document", "section", "subject", "position", "score", "text"}.
    # An empty list means the documents can't answer the question.
    search_question = make_search_question(question)
    crops = crops_in_question(question)
    ranked = search_sections(search_question)

    print("\n========== RETRIEVAL ==========")
    print("Search question:", search_question)
    for score, metadata in ranked[:8]:
        print(f"  {score:.3f}  {metadata['document']} / {metadata['section']}")

    ranked = [(score, metadata) for score, metadata in ranked if score >= MIN_RELEVANCE]
    if len(ranked) == 0:
        print("No section is relevant enough.")
        print("===============================\n")
        return []

    texts = sections.get(ids=[metadata["section_id"] for _, metadata in ranked])
    text_by_id = dict(zip(texts["ids"], texts["documents"]))

    # Keep only sections about the crop or animal the user named
    ranked = [(score, metadata) for score, metadata in ranked
              if is_about_crops(metadata, text_by_id.get(metadata["section_id"], ""), crops)]

    # A planting-time question needs a section that gives a planting time
    if PLANTING_TIME_QUESTION.search(question):
        ranked = planting_time_sections(ranked, text_by_id)

    if len(ranked) == 0:
        print("No section is about what was asked.")
        print("===============================\n")
        return []

    # Leave out overview sections unless the question asks what
    # something is, or an overview is all that matches
    if not DESCRIPTION_QUESTION.search(question):
        guides = [(score, metadata) for score, metadata in ranked
                  if not is_background(metadata)]
        if guides:
            ranked = guides

    # Keep sections that are almost as relevant as the best one
    cutoff = ranked[0][0] - SCORE_WINDOW
    chosen = [(score, metadata) for score, metadata in ranked if score >= cutoff][:MAX_SECTIONS]

    # Add "(continued)" sections next to the best match
    chosen_ids = {metadata["section_id"] for _, metadata in chosen}
    for neighbour in find_neighbours(chosen[0][1]):
        if neighbour["section_id"] not in chosen_ids:
            chosen.append((chosen[0][0] - 0.01, neighbour))
            chosen_ids.add(neighbour["section_id"])

    missing = [section_id for section_id in chosen_ids if section_id not in text_by_id]
    if missing:
        extra = sections.get(ids=missing)
        text_by_id.update(zip(extra["ids"], extra["documents"]))

    # Fill the space with the most relevant sections first
    context = []
    used = 0

    for score, metadata in chosen:
        text = text_by_id.get(metadata["section_id"], "").strip()
        room = MAX_ANSWER_CHARACTERS - used

        if text == "":
            continue
        if room < 300:
            print(f"  [!] Left out (no room): {metadata['document']} / {metadata['section']}")
            continue
        if len(text) > room:
            print(f"  [!] Cut to fit: {metadata['document']} / {metadata['section']} "
                  f"({room} of {len(text)} characters kept)")
            text = text[:room].rsplit("\n", 1)[0] + "\n[...]"

        used = used + len(text)
        context.append({
            "document": metadata["document"],
            "section": metadata["section"],
            "subject": metadata["subject"],
            "content_type": metadata.get("content_type", ""),
            "position": metadata["position"],
            "score": score,
            "text": text
        })

    # Show sections from the same document together and in their
    # original order, so steps that run across sections stay in order
    document_rank = {}
    for item in context:
        document_rank.setdefault(item["document"], len(document_rank))
    context.sort(key=lambda item: (document_rank[item["document"]], item["position"]))

    print(f"\nShowing {len(context)} sections ({used} characters):")
    for item in context:
        print(f"  {item['score']:.3f}  {item['document']} / {item['section']}")
    print("===============================\n")

    return context


# ---------------------------------------------------------------
# Formatting the sections (used when Ollama is not running)
# ---------------------------------------------------------------

def tidy_text(text):
    # Layout fixes only; the words are not changed
    text = re.sub(r"(?m)^(\s*)(?:-\s+){2,}", r"\1- ", text)   # "- - Plowing" -> "- Plowing"
    text = re.sub(r"[ \t]+\n", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def format_answer(context):
    blocks = []
    last_heading = None

    for item in context:
        heading = base_section_name(item["section"])
        block = tidy_text(item["text"])

        if heading and heading.lower() != last_heading:
            block = f"### {heading}\n\n{block}"
            last_heading = heading.lower()

        blocks.append(block)

    return ANSWER_OPENING + "\n\n".join(blocks)


def list_sources(context):
    sources = []
    for item in context:
        if item["document"] not in sources:
            sources.append(item["document"])
    return sources


# ---------------------------------------------------------------
# Step 4: The AI chooses the lines that answer the question
# ---------------------------------------------------------------

# The system prompt (Farmora's persona and rules) is in the Modelfile.
# After editing it, run:  ollama create farming-guide -f Modelfile


def section_title(item):
    # "4.5 Tomato Production (...)" + "Tomato Planting"
    # -> "Tomato Production (...) - Tomato Planting"
    title = re.sub(r"^\d+(?:\.\d+)*\s+", "", item["document"])
    section = base_section_name(item["section"])
    if section and section.lower() not in title.lower():
        title = f"{title} - {section}"
    return title


def note_lines(text):
    # The lines of a section: every list item or paragraph is one line
    lines = []
    for line in tidy_text(text).split("\n"):
        line = line.strip()
        if line and line != "[...]":
            lines.append(line)
    return lines


def make_notes(item):
    # The FARM NOTES for one section: every line exactly as it is in
    # the knowledge base, in order
    lines = [f"### {section_title(item)}"]
    for line in note_lines(item["text"]):
        lines.append(line if line.startswith(("-", "|")) or re.match(r"\d+[.)]\s", line)
                     else "- " + line)
    return "\n".join(lines)


def is_background(item):
    # Overview sections (what a crop is, its uses and nutrition) are
    # background; the rest are guides on what to do
    return (item.get("content_type", "").lower() == "explanation"
            or "overview" in item["section"].lower())


# How the answer should be written
ANSWER_FORMAT = (
    "Use bullet points, one point per bullet, or a numbered list for steps "
    "done in order. Use a Markdown table if several items share the same "
    "details (rates, spacing, timings)."
)


def build_messages(question, search_question, item):
    meaning = ""
    if search_question.strip().lower() != question.strip().lower():
        meaning = f"\n(The question means: {search_question})"

    user_message = f"""FARM NOTES:

{make_notes(item)}

QUESTION:
{question}{meaning}

Answer the QUESTION from these FARM NOTES. Use only the FARM NOTES. Include every point that answers the QUESTION, in the same order as the notes, and leave out the points that don't answer it. {ANSWER_FORMAT} Do not write a heading or an introduction. Reply NONE if these notes don't help answer the QUESTION."""

    # No system message here: the Modelfile's SYSTEM prompt is used
    return [HumanMessage(content=user_message)]


def format_history(history):
    lines = []
    for message in history:
        content = message["content"]
        if message["role"] == "user":
            lines.append("User: " + content)
        else:
            if len(content) > HISTORY_ANSWER_LENGTH:
                content = content[:HISTORY_ANSWER_LENGTH].rstrip() + " ..."
            lines.append("Farmora: " + content)
    return "\n".join(lines)


def rewrite_question(question, history):
    # For the search only (the answer still comes only from the documents):
    #   "what about the second step?" -> a question that stands on its own
    if not history:
        return question

    conversation = format_history(history[-HISTORY_FOR_REWRITE:])

    messages = [
        SystemMessage(content=(
            "You rewrite questions so they can be understood on their own, "
            "in English. You never answer questions."
        )),
        HumanMessage(content=f"""Conversation:
{conversation}

Latest user question:
{question}

Rewrite the latest user question as one standalone question in English.
Replace words like "it", "that",
"this crop" or "the second step" with what they refer to. If it is already
a clear English question, return it unchanged. Return only the question on
one line.""")
    ]

    try:
        text = helper_llm.invoke(messages).content
    except Exception as problem:
        print("\n[Farmora] Could not rewrite the question:", problem, "\n")
        return question

    lines = [line.strip() for line in text.split("\n") if line.strip()]
    if not lines:
        return question

    rewritten = re.sub(r"^(standalone question|rewritten question|question)\s*:\s*",
                       "", lines[0], flags=re.IGNORECASE).strip().strip('"').strip()

    # A very long "rewrite" is probably an answer, not a question
    if rewritten == "" or len(rewritten) > max(300, len(question) * 4):
        return question

    print("\n[Farmora] Standalone question:", rewritten)
    return rewritten


def is_connection_problem(problem):
    text = (type(problem).__name__ + " " + str(problem)).lower()
    return "connect" in text or "refused" in text or "ollama" in text


# Added when the user named a crop or animal the sections don't cover
MISSING_DETAILS = "I don't have details on {}."

def as_bullet(line):
    return line if line.startswith(("-", "|")) or re.match(r"\d+[.)]\s", line) else "- " + line


def cosine(a, b):
    dot = sum(x * y for x, y in zip(a, b))
    size = (sum(x * x for x in a) ** 0.5) * (sum(y * y for y in b) ** 0.5)
    return dot / size if size else 0.0


def relevant_lines(question, lines):
    # The lines that answer the question (see MIN_LINE_RELEVANCE)
    if not lines:
        return []
    question_vector = embedding_model.embed_query(question)
    plain = [re.sub(r"^\s*(?:[-*•]|\d+[.)])\s+", "", line) for line in lines]
    line_vectors = embedding_model.embed_documents(plain)
    return [line for line, vector in zip(lines, line_vectors)
            if cosine(question_vector, vector) >= MIN_LINE_RELEVANCE]


def write_section(question, search_question, item):
    # Writes one section's part of the answer. The AI's sentences are
    # checked against this section before they are shown; the lines it
    # left out that still answer the question are then added word for
    # word at the end of its part.
    # Yields text, then ("done", wrote_anything, checker).
    checker = GroundingChecker(embedding_model, [item], question,
                               crop_words=[group[0] for _, group in CROP_GROUPS])
    stream = StreamingChecker(checker)
    heading = f"### {base_section_name(item['section'])}\n\n"

    reply = ""
    shown = ""
    started = False

    def show(text):
        # The heading comes before the first text that is shown; blank
        # text before it is held back, so a section whose sentences were
        # all left out shows no empty heading
        nonlocal shown
        if not shown.strip():
            if not text.strip():
                shown = shown + text
                return ""
            output = heading + text.lstrip("\n")
        else:
            output = text
        shown = shown + text
        return output

    for chunk in answer_llm.stream(build_messages(question, search_question, item)):
        if not chunk.content:
            continue
        reply = reply + chunk.content

        # Wait for the first few letters: a reply of NONE skips this section
        if not started:
            if len(reply.strip()) < 5 and reply.strip().upper() in "NONE":
                continue
            if re.match(r"\s*NONE\b", reply, re.IGNORECASE):
                break
            started = True
            text = stream.add(reply)
        else:
            text = stream.add(chunk.content)
        if text:
            yield show(text)

    if started:
        text = stream.finish()
        if text:
            yield show(text)

    print(f"\n========== MODEL REPLY: {item['section']} ==========")
    print(reply.strip())
    print(f"=== {len(checker.dropped)} sentence(s) left out ===\n")

    if not started:
        yield ("done", False, checker)
        return

    # Lines the AI skipped come back only if they answer the question;
    # the rest of the section is not what was asked
    left_out = relevant_lines(search_question, missing_lines(shown, note_lines(item["text"])))
    if left_out:
        print(f"[Farmora] {len(left_out)} relevant line(s) the AI left out of {item['section']}")
        text = "\n".join(as_bullet(line) for line in left_out) + "\n"
        # Straight after the AI's last line, so a list carries on
        yield show(("\n" if shown.strip() and not shown.endswith("\n") else "") + text)

    yield ("done", True, checker)


def write_answer(question, search_question, context):
    # The answer is written one section at a time, in the order of the
    # knowledge base, each under its own heading: a short paragraph for
    # background, bullet points, steps or a table for guides.
    # Yields text, then a final ("sources", [...]) or ("refused", []) tuple.

    # Crops or animals the user named that no section is about
    unknown = []
    for document_words in crops_in_question(search_question):
        if not any(is_about_crops(item, item["text"], [document_words]) for item in context):
            unknown.append(document_words[0])

    sources = []
    shown_any = False

    for item in context:
        wrote = False
        first = True
        for piece in write_section(question, search_question, item):
            if isinstance(piece, tuple):
                _, wrote, _ = piece
                continue
            if not piece:
                continue
            if first and shown_any:
                yield "\n\n"
            first = False
            shown_any = True
            yield piece

        if wrote and not first:
            if item["document"] not in sources:
                sources.append(item["document"])

    if not shown_any:
        yield ("refused", [])
        return

    if unknown:
        yield "\n" + MISSING_DETAILS.format(" or ".join(unknown))

    yield ("sources", sources)


def generate_response_stream(question, history=None):
    # This is a generator: "yield" sends each piece of the answer to
    # app.py as soon as it is checked. The last piece is SOURCES_MARKER
    # followed by the list of documents the answer came from.

    # Profanity is removed before searching, so it doesn't spoil the search
    question, has_profanity = remove_profanity(question)

    if has_profanity:
        print("\n[Farmora] Profanity found. Responding calmly.")

    canned = small_talk_answer(question)
    if canned is not None:
        yield canned
        yield SOURCES_MARKER + "[]"
        return

    # Only profanity, with no question left
    if not re.search(r"[A-Za-z]{2}", question):
        yield CALM_ANSWER if has_profanity else NO_INFO_ANSWER
        yield SOURCES_MARKER + "[]"
        return

    # An angry message is read on its own, not as a follow-up: otherwise
    # "I hate you, eat dirt" after a compost question became a compost
    # question and got a compost answer
    if has_profanity:
        search_question = rewrite_question(question, [])
    else:
        search_question = rewrite_question(question, history)
    context = find_context(search_question)

    if len(context) == 0:
        # Upset with no farming question in it: a calm reply that asks
        # what is happening on the farm
        yield CALM_ANSWER if has_profanity else NO_INFO_ANSWER
        yield SOURCES_MARKER + "[]"
        return

    if has_profanity:
        yield CALM_OPENING

    sources = []
    shown_any = False

    try:
        for piece in write_answer(question, search_question, context):
            if isinstance(piece, tuple):
                kind, sources = piece
                if kind == "refused":
                    if shown_any:
                        yield "\n\n"
                    yield NO_INFO_ANSWER
                    sources = []
            else:
                shown_any = True
                yield piece

    except Exception as problem:
        if shown_any or not is_connection_problem(problem):
            raise

        # Ollama isn't running: show the sections themselves
        print("\n[Farmora] Ollama isn't reachable; showing the sections instead.\n")
        answer = format_answer(context)
        for start in range(0, len(answer), 240):
            yield answer[start:start + 240]
        sources = list_sources(context)

    yield SOURCES_MARKER + json.dumps(sources, ensure_ascii=False)


# ---------------------------------------------------------------
# Step 5: Suggest follow-up questions
# Made from the names of other sections in the same documents, so
# every suggestion is something the documents cover.
# ---------------------------------------------------------------

def follow_up_for(metadata):
    if metadata["subject"] == "reference":
        return None    # abbreviations, units and the quick-reference table

    name = base_section_name(metadata["section"])
    name = re.sub(r"\s*\([^)]*\)", "", name).strip(" :.-")   # "Eggplant (lowland)" -> "Eggplant"

    if (name == "" or len(name) > MAX_FOLLOW_UP_NAME
            or SKIPPED_FOLLOW_UP_SECTIONS.search(name)
            or not re.search(r"[a-z]", name, re.IGNORECASE)):
        return None

    # Lower case, but keep short abbreviations such as ASF, GAP or IFS
    words = []
    for word in name.split():
        if word.isupper() and len(word.strip("()")) <= 4:
            words.append(word)
        else:
            words.append(word.lower())
    name = " ".join(words)

    subject = metadata["subject"].split(",")[0].strip() or metadata["document"]
    if subject.lower() in name.lower():
        return f"Tell me about {name}"
    return f"Tell me about {name} for {subject}"


def suggest_follow_ups(question, answer, sources=None):
    if not sources:
        return []

    shown = set(re.findall(r"(?m)^### (.+)$", answer))
    shown = {name.strip().lower() for name in shown}

    # Other sections of the same sources first, then the sections
    # nearest to them in the same part of the knowledge base
    # (after "1.3 Rice — Land Preparation": 1.4 Transplanting, 1.2 Seedbed ...)
    used = sections.get(where={"document": {"$in": list(sources)}})
    topics = list({metadata["topic"] for metadata in used["metadatas"]})
    if not topics:
        return []
    found = sections.get(where={"topic": {"$in": topics}})

    def heading_number(document):
        match = re.match(r"^(\d+(?:\.\d+)*)", document)
        return [int(part) for part in match.group(1).split(".")] if match else [999]

    first = heading_number(sources[0])

    def closeness(metadata):
        number = heading_number(metadata["document"])
        same_source = metadata["document"] in sources
        distance = abs((number[1] if len(number) > 1 else 0) - (first[1] if len(first) > 1 else 0))
        after = 0 if number >= first else 1    # prefer the next steps
        return (not same_source, number[:1] != first[:1], distance, after, metadata["position"])

    candidates = sorted(found["metadatas"], key=closeness)

    # A source's only section was the answer itself; skip it
    candidates = [metadata for metadata in candidates
                  if not (metadata["document"] in sources and metadata["position"] == 0
                          and sum(1 for other in used["metadatas"]
                                  if other["document"] == metadata["document"]) == 1)]

    suggestions = []

    for metadata in candidates:
        if base_section_name(metadata["section"]).lower() in shown:
            continue

        suggestion = follow_up_for(metadata)
        if suggestion is None or suggestion in suggestions:
            continue
        if suggestion.lower().rstrip("?") == question.lower().rstrip("?"):
            continue

        # Only suggest it if a search for it finds that section's document
        ranked = search_sections(make_search_question(suggestion))
        if ranked and ranked[0][0] >= MIN_RELEVANCE and ranked[0][1]["document"] == metadata["document"]:
            suggestions.append(suggestion)

        if len(suggestions) == 3:
            break

    return suggestions


# ---------------------------------------------------------------
# Terminal mode: run "python retrieve.py" to search without the website
# ---------------------------------------------------------------

if __name__ == "__main__":

    while True:
        question = input("\nAsk your farming question: ")

        if question.lower() in ["exit", "quit", "bye"]:
            break

        print("\nFarmora: ", end="")
        answer = ""

        for chunk in generate_response_stream(question):
            if chunk.startswith(SOURCES_MARKER):
                sources = json.loads(chunk[len(SOURCES_MARKER):])
                if sources:
                    print("\n\nSources:", "; ".join(sources))
                    for suggestion in suggest_follow_ups(question, answer, sources):
                        print("  Try:", suggestion)
                continue
            answer = answer + chunk
            print(chunk, end="", flush=True)

        print()
=======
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
>>>>>>> 5ea50aafe07616135145f8dd0e4dd5ee906f945b
