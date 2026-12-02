Farmora v4

Farmora is an agriculture and farming chatbot built as a pure RAG (retrieval-augmented generation) system: no fine-tuning, a local Llama 3 model in Ollama, a FARMORA knowledge base, and a Flask web app.

Answers come only from the knowledge base. Farmora searches the knowledge base and writes the answer one section at a time, in the order of the knowledge base, each under its own heading. For each section the AI gets every line of it and writes that part: a short paragraph plus bullet points for an overview, bullet points, numbered steps or a table for a guide. It is told never to add facts of its own, and every sentence it writes is checked against the section before it is shown: a sentence with a number, crop or facts that aren't in it is left out. Any line the AI skipped is added word for word at the end of its own section; skipped background facts without figures (what a crop is, its nutrition) are listed at the end under "Additional information:". The sections used are listed as Sources under the answer.

Farmora works in English only. Questions in another language get a short English reply asking for the question in English.

What's new in v4
Feature	What it does
Grounded, formatted answers	The AI presents every point of the matching sections in their order, as paragraphs, lists or tables. Each sentence is checked against the sections (grounding.py); unsupported sentences are left out and logged in dropped_sentences.log. Skipped lines are added word for word in their own section; skipped background facts go under "Additional information:". NONE gives the usual "I couldn't find that…" reply.
Refined knowledge base	documents/farmora_knowledge_base_refined.pdf: 9 parts, 211 sections. Every section has a header block (DOMAIN, TOPIC, SECTION ID, SUBTOPIC, CONTENT TYPE, CROP or ANIMAL) and every crop guide uses the same subtopics (Overview and Growing Conditions, Planting, Nutrient and Water Management, Crop Care, Pests and Diseases, Harvest and Postharvest).
New chunking (build_chunks.py)	Loads the PDF with LangChain's PyPDFLoader, cleans the PDF layout, and splits each section with RecursiveCharacterTextSplitter using the embedding model's own tokenizer, so no chunk is cut off by the model.
Short context line for search	Each chunk is searched as one short context line ("Rice Production > Rice Seed and Seedbed Preparation") plus its text, so it fits the embedding model's 256-token limit.
Embedding model	all-MiniLM-L6-v2 (about 90 MB).
System prompt in the Modelfile	Farmora's persona and rules are the SYSTEM block of the Modelfile.
English only	Filipino questions, greetings and thanks get ENGLISH_ONLY_ANSWER. Questions are no longer translated.
Features from earlier versions
Feature	What it does
Sources	The documents the answer's lines come from are shown under it, just above the follow-up suggestions.
Works without Ollama	If Ollama isn't running, Farmora shows the matching sections themselves instead of an error.
Crop and animal check	If a question names a crop or animal, only sections about it are used. If the knowledge base has none (for example mango, sweet potato or tilapia), Farmora refuses instead of showing another crop's guide. Farm materials such as "rice hull" or "corn stover" don't count as a crop. Edit CROP_GROUPS in retrieve.py to add crops.
Planting-time check	"When should I plant…?" questions are answered only by sections that actually give a planting time or season.
Word mapping	Words people type are matched to the words the knowledge base uses: "pigery" and "piggery" find hog raising (CROP_GROUPS), and abbreviations such as "FPJ" find "Fermented Plant Juice" (TERM_ALIASES).
Helpful refusals	When the knowledge base can't answer, Farmora asks the user to say more (NO_INFO_ANSWER) and suggests 3 questions it does answer. The user's reply is read together with the earlier question.
Profanity handling	A farming question that contains profanity gets a calm opening line and then a normal answer. Any other angry message gets a calm, supportive reply.
Chat history sidebar	Every chat is saved in farmora.db and listed in the sidebar. Chats stay after a refresh or a server restart.
New, rename and delete chats	New chat starts a chat (saved with the first question and named after it). Hover over a chat to rename it with the pencil or delete it with the trash icon. Delete all chats is at the bottom of the sidebar.
Edit a question	Hover over your question and click the pencil. Save (or Enter) gets a new answer; Cancel (or Esc) keeps the old one. Messages after the edited question are removed.
Stop, regenerate, copy	The send button becomes a Stop button while Farmora answers (the partial answer is kept). The circular arrow answers the latest question again. The copy icon copies a message.
Starter and follow-up questions	The welcome screen shows 4 random farming questions. After each answer, Farmora suggests up to 3 related sections.
Test script	python test_questions.py checks which questions Farmora answers or refuses, and which source each answer comes from.
What Farmora can answer

The knowledge base is compiled from 40 Department of Agriculture and Agricultural Training Institute (DA-ATI) extension leaflets:

Rice Production: hybrid rice, seedbed, land preparation, transplanting, nutrient management, split-method fertilizer computation, water and weeds, pests and diseases, harvest, plant nutrients
Corn and Integrated Farming Systems: SSNM for corn, integrated farming, corn–livestock and corn–vegetable systems
Strawberry: varieties, planting, fertilization and liming, irrigation, pests and diseases, harvest, GAP, runner production
Vegetable Crop Production: cabbage, okra, ampalaya, squash, tomato, hot pepper, pechay, pole sitaw, snap bean, pea-sized potato tubers
Organic Vegetable Production: seeds, seedlings, land preparation, fertilization, crop care, pests, harvest
Urban and Home Gardening: edible landscaping, container gardening, bottle gourd, eggplant, mustard, upland kangkong, zucchini, lettuce, Baguio bean
Soil Fertility, Composting and Organic Inputs: composting, vermicomposting, green manuring, organic concoctions (IMO, FPJ, FFJ, FAA, OHN, LABS, CalPhos), botanical pesticides, wood vinegar (mokusaku), fertigation
Livestock, Poultry and Animal Health: organic chicken and hog raising, goats and sheep, forage crops, African swine fever
Perennial Crops, Plant Propagation and Food Safety: coffee rejuvenation, cuttings, layering, budding, food safety hazards

It doesn't cover fruit trees such as mango or banana, fish, cattle or ducks.

Project structure
farmora-v4/
├── documents/
│   ├── farmora_knowledge_base_refined.pdf   The knowledge base (211 sections with header blocks)
│   └── farmora_chunks.json                  Chunks and sections made by build_chunks.py
├── static/
│   ├── fonts/                Poppins
│   ├── images/               Logo, welcome image and favicons
│   ├── vendor/               marked, DOMPurify, Tailwind
│   └── js/script.js          Chat interface: sidebar, streaming, stop, edit, suggestions
├── templates/
│   └── index.html            Page layout: sidebar, chat area, input
├── Modelfile                 The farming-guide model: Llama 3, settings and Farmora's system prompt
├── build_chunks.py           Loads the PDF (PyPDFLoader) and splits it into chunks (RecursiveCharacterTextSplitter)
├── ingest.py                 Stores the chunks and sections in vector_db/
├── retrieve.py               RAG engine: search, crop check, answer writing, completeness check, follow-ups
├── grounding.py              Word helpers used by retrieve.py (farming words, language check)
├── database.py               SQLite storage for chats and messages
├── app.py                    Flask server and REST API
├── test_questions.py         Answer-or-refuse tests
├── requirements.txt
└── .gitignore

Generated while running (not included): .venv/, vector_db/, farmora.db.

Setup
Install Ollama from https://ollama.com/download, then build the model from the project folder:
bash
ollama pull llama3:8b
ollama create farming-guide -f ./Modelfile

Run ollama create again every time you edit the Modelfile. Without Ollama, Farmora still works but shows the matching sections themselves.

Create a virtual environment and install the libraries:
bash
python -m venv .venv
.venv\Scripts\activate          # macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
Build the chunks from the knowledge base PDF:
bash
python build_chunks.py

It prints the number of sections (211), chunks and the longest chunk in tokens (at most 256), and saves documents/farmora_chunks.json. It stops with an error if a chunk is too long, two chunks share an ID, or any sentence of the PDF is missing from the chunks.

Build the knowledge base (run it again whenever farmora_chunks.json changes; it replaces the old data instead of adding duplicates):
bash
python ingest.py

The first run downloads the embedding model, all-MiniLM-L6-v2 (about 90 MB).

Coming from v3? Delete the old vector_db/ folder first (rmdir /s /q vector_db on Windows).

Check the answer-or-refuse tests:
bash
python test_questions.py
Start Farmora:
bash
python app.py

Open http://127.0.0.1:5050. Press Ctrl + C in the terminal to stop the server.

How v4 works
Building the knowledge base (build_chunks.py, ingest.py)
Load. PyPDFLoader reads farmora_knowledge_base_refined.pdf, one document per page. The pages are joined so a section that crosses a page break stays in one piece.
Clean. Part banners and the visible section headings are removed, and lines the PDF wrapped are joined back together. A numbered line is only treated as a heading when it sits directly above a [KNOWLEDGE BASE: header, so figures such as "10.87 kg/ha." are never lost.
Read sections. Each section starts at [KNOWLEDGE BASE:. Its header lines become labels; the text after CONTENT: is its content.
Split. Each section is split on its own (never mixing two crops) with RecursiveCharacterTextSplitter, using the all-MiniLM-L6-v2 tokenizer: 210 tokens per chunk, 40 tokens overlap, cutting at list items first, then sentences.
Two texts per chunk. embed_text (a short context line + the chunk) is what the search uses; full_text (the full header block + the chunk) keeps every label.
Store (ingest.py). Two ChromaDB collections are built:
Passages: one entry per chunk (embed_text). The search compares the question with these.
Sections: one entry per section, whole. These are what the AI reads.
Each entry is labelled with its source (document, e.g. "4.5 Tomato Production (Container/Home Garden)"), subtopic, crop or animal, part and position.
Answering a question (retrieve.py)
Small talk and language. Greetings and thanks get a fixed reply. Questions in Filipino get ENGLISH_ONLY_ANSWER.
Follow-up rewriting. A follow-up such as "what about the second step?" is rewritten into a question that stands on its own, using the conversation. This is used only for the search.
Word mapping. Words the knowledge base doesn't use are mapped to ones it does (CROP_GROUPS, TERM_ALIASES): "what is pigery" is searched as "what is pigery hog".
Search and relevance. Each section is scored by its best passage (cosine similarity, 0–1). Sections below MIN_RELEVANCE are dropped; if none are left, Farmora refuses. A section whose heading shares a rare word with the question ("What is fertigation?" → "7.10 Fertigation") is raised to HEADING_MATCH_SCORE.
Crop and planting-time checks. Only sections about the crop or animal named are kept. "When should I plant…?" questions keep only sections that state a planting time.
Writing the answer. The sections within SCORE_WINDOW of the best one (up to MAX_SECTIONS) are written one at a time, in order, under their headings. For each, the AI gets every line of the section and, following the Modelfile's system prompt, writes that part from it only (a paragraph and bullets for an overview, bullets, steps or a table for a guide), or replies NONE to skip it.
Checking the answer. Every sentence or table row is checked as it streams (grounding.py): its numbers must be in the sections, and its words and meaning must match a line of them. Sentences that fail are not shown. After each section, the lines of it that the answer doesn't cover are added word for word as bullets in that section (background facts without figures go under "Additional information:" at the end). If the user named a crop or animal the sections don't cover, "I don't have details on …" is added.
Sources and follow-ups. The sources are the documents the shown sentences come from. Follow-up suggestions are other sections of the same documents, each shown only if searching for it finds that document again.
Refusals. If the AI replies NONE, or no section is relevant, Farmora asks the user to say more and suggests 3 questions the knowledge base answers.
Without Ollama. If Ollama can't be reached, the matching sections are shown as they are.
The Modelfile

The Modelfile builds the farming-guide model from llama3:8b with temperature 0 and an 8,192-token context. Its SYSTEM block holds Farmora's persona and rules: use only the FARM NOTES, include every point in their order, keep numbers exactly, never apply a fact to another crop, choose paragraphs, lists or tables to suit the content, reply NONE when nothing answers. retrieve.py sends no system message of its own for answers, so the Modelfile prompt is used. (The follow-up rewriter sends its own short instruction, because its job is different.)

Profanity

Profanity is removed before searching, using the list in PROFANE_WORDS (retrieve.py).

Message	Reply
Profanity with a farming question the knowledge base covers	Calm opening line, then the answer
Any other message with profanity ("i hate you, eat dirt")	Calm, supportive reply asking what's happening on the farm
Testing (test_questions.py)

The script runs each question through the same search and checks the app uses, and prints PASS or FAIL with the sources found. A test can also name the source an answer must come from.

PASS  expected answer  got answer  How do I prepare the land for hybrid rice?
      sources: 1.3 Rice Land Preparation
PASS  expected refuse  got refuse  How do I grow sweet potato?
Add a test for every bad answer you find in the app, as a new line in TESTS.
Run the tests after any change to MIN_RELEVANCE, CROP_GROUPS, the embedding model or the knowledge base.
To tune MIN_RELEVANCE, set it roughly halfway between the lowest score of an "answer" question and the highest score of a "refuse" question (the scores are printed in the terminal under RETRIEVAL).
Database (database.py)

SQLite comes with Python, so no extra package is needed. The database file farmora.db is created automatically on first run.

Table	Columns
chats	id, title, created_at, updated_at
messages	id, chat_id, role (user / assistant), content, stopped, sources (JSON list), created_at

Deleting a chat also deletes its messages (ON DELETE CASCADE). To start over with no history, stop the server and delete farmora.db.

REST API (app.py)
Method	Route	Action
GET	/api/chats	List all chats (Read)
POST	/api/chats	Create a chat (Create)
GET	/api/chats/<id>	Get a chat with its messages (Read)
PATCH	/api/chats/<id>	Rename a chat (Update)
DELETE	/api/chats/<id>	Delete a chat (Delete)
DELETE	/api/chats	Delete all chats
POST	/api/chats/<id>/messages	Send a question; streams the answer as text
POST	/api/chats/<id>/regenerate	Answer the last question again; streams the answer
PATCH	/api/chats/<id>/messages/<message_id>	Edit a question and remove everything after it (Update)
GET	/api/suggestions	Get 4 starter questions
POST	/api/chats/<id>/follow-ups	Get follow-up questions for the last answer
Stop button

The browser cancels the request with an AbortController. Flask notices the closed connection and stops the answer generator. The partial answer is saved with stopped = 1.

Settings you can change
Setting	File	Default
SYSTEM prompt	Modelfile	Farmora's persona and answer-writing rules (run ollama create farming-guide -f Modelfile after changing)
PDF_FILE	build_chunks.py	documents/farmora_knowledge_base_refined.pdf
CHUNK_TOKENS / OVERLAP_TOKENS	build_chunks.py	210 / 40 tokens (run build_chunks.py and ingest.py after changing)
EMBEDDING_MODEL	ingest.py and build_chunks.py	all-MiniLM-L6-v2 (change both, then run build_chunks.py and ingest.py)
MIN_RELEVANCE	retrieve.py	0.48. Below this the knowledge base can't answer. Tune it with test_questions.py
MODEL_NAME	retrieve.py	"farming-guide"
SCORE_WINDOW / MAX_SECTIONS	retrieve.py	0.08 / 4 sections per answer
MAX_ANSWER_CHARACTERS	retrieve.py	7000 characters of sections given to the AI
CROP_GROUPS	retrieve.py	Crops and animals for the crop check and word mapping (English names, plus the local names the knowledge base uses)
TERM_ALIASES	retrieve.py	Abbreviations and other names, e.g. "FPJ" → "Fermented Plant Juice"
NO_INFO_ANSWER	retrieve.py	What Farmora says when the knowledge base can't answer
ENGLISH_ONLY_ANSWER	retrieve.py	What Farmora says to a question in another language
GREETING_ANSWER / THANKS_ANSWER / CALM_ANSWER	retrieve.py	Farmora's fixed replies
PROFANE_WORDS	retrieve.py	Profanity list
STARTER_QUESTIONS	retrieve.py	10 farming questions
port	app.py (last line)	5050
TITLE_LENGTH	app.py	Chat titles cut at 40 characters
Notes
If an answer looks wrong, compare the MODEL REPLY printed in the terminal with what was shown: sentences the check left out are printed as "Dropped (...)" and saved in dropped_sentences.log.
The crop check only knows listed crops. A crop or animal missing from CROP_GROUPS falls back to the relevance check alone. Add a row when you find one.
To change the knowledge, edit the knowledge base PDF (keep each section's header block and CONTENT: line), then run build_chunks.py and ingest.py again.
Follow-up suggestions are skipped after errors and stopped answers. After a refusal, 3 starter questions are suggested instead.
All chats are shared by everyone who opens the app on this server. It's designed for running locally on one computer.
Before deploying, set debug=False in app.run().