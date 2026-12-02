# grounding.py
# Checks every sentence the AI writes against the document sections it
# was given, before the user sees it.
#
# The AI (Llama 3) also knows a lot about farming from its training.
# The prompt tells it to use only the documents, but a prompt can't
# force it. So each sentence is checked:
#
#   1. Every number in it must appear in the sections.
#   2. Most of its farming words must appear in the sections.
#   3. Its meaning must be close to a sentence in the sections
#      (compared with the same embedding model the search uses).
#
# A sentence that fails is not shown, and is written to
# dropped_sentences.log so it can be reviewed. The documents of the
# sentences that pass become the answer's sources.

import re
from datetime import datetime

import numpy


# How close a sentence must be to the documents (0 to 1)
MIN_SIMILARITY = 0.72          # meaning, compared with the closest document sentence
MIN_WORD_COVERAGE = 0.80       # share of its farming words found in the sections
MIN_SIMILARITY_WITH_WORDS = 0.55   # meaning, when enough of the words match

DROPPED_LOG = "dropped_sentences.log"

# Words that say nothing about farming, so they are not counted
STOP_WORDS = set("""
a an the and or but if then than so as of in on at to for from by with without into onto
over under about after before during between through per via is are was were be been being
am do does did doing have has had having can could should would will shall may might must
it its this that these those there here which who whom whose what when where why how
you your yours we our ours they their them he she his her i me my not no nor only also
very more most less least much many some any each every all both either neither other such
same own just too again further once up down out off above below until while because
make makes made use uses used using get gets got keep keeps kept help helps give gives
well good best better important need needs needed way ways one two first second next
like including include includes etc e.g i.e can't don't doesn't it's you're that's
""".split())

def plain_text(line):
    # "1. **Plowing:** Plow the land" -> "Plowing: Plow the land"
    text = re.sub(r"^\s*(?:#{1,6}\s*|[-*•]\s+|\d+[.)]\s+)", "", line)
    text = text.replace("**", "").replace("__", "")
    text = re.sub(r"(?<!\w)[*_](\S[^*_]*?)[*_](?!\w)", r"\1", text)
    return text.strip()


def numbers_in(text):
    # "10-15 cm", "2.0 ha", "1:200" -> {"10", "15", "2.0", "1", "200"}
    # ".9 kgs" and "0.90 kg" are both "0.9"
    found = set()
    for number in re.findall(r"(?<![\d.])\.?\d+(?:[.,]\d+)?", text):
        number = number.replace(",", "")
        if "." in number:
            number = number.rstrip("0").rstrip(".") or "0"
            if number.startswith("."):
                number = "0" + number
        found.add(number)
    return found


def word_stem(word):
    # A rough stem, so "plants", "planted" and "planting" match "plant"
    word = word.lower()
    for ending in ("ings", "ing", "ies", "ied", "es", "ed", "s", "ly"):
        if word.endswith(ending) and len(word) - len(ending) >= 3:
            return word[:-len(ending)]
    return word


def farming_words(text):
    words = re.findall(r"[A-Za-z][A-Za-z\-']+", text.lower())
    return {word_stem(word) for word in words
            if word not in STOP_WORDS and len(word) > 2}


def split_sentences(text):
    # Splits document text into sentences and list items
    pieces = []
    for line in text.split("\n"):
        line = plain_text(line)
        for sentence in re.split(r"(?<=[.!?;])\s+(?=[A-Z0-9(])", line):
            if len(sentence.split()) >= 3:
                pieces.append(sentence.strip())
    return pieces


def heading_of(item):
    # "7.9 Wood Vinegar (Mokusaku)" + "Uses" -> "Wood Vinegar (Mokusaku) Uses"
    document = re.sub(r"^\d+(?:\.\d+)*\s+", "", item.get("document", ""))
    return (document + " " + item.get("section", "")).strip()


def word_in(word, text):
    return re.search(r"\b" + re.escape(word) + r"(?:s|es)?\b", text, re.IGNORECASE) is not None


# A sentence is supported when nearly all its farming words appear
# together in one document sentence
MIN_WORDS_IN_ONE_SENTENCE = 0.85


class GroundingChecker:

    def __init__(self, embedding_model, context, question, crop_words=()):
        # context: the sections given to the AI, as returned by find_context()
        # crop_words: names of crops and animals; a sentence naming one
        # that the sections never mention is not shown ("chickens and ducks")
        self.embedding_model = embedding_model
        self.question = question

        # Section headings count too ("Wood Vinegar (Mokusaku)"), without
        # their numbers ("7.9"), which aren't farming figures
        self.document_text = "\n".join(heading_of(item) + "\n" + item["text"] for item in context)
        self.document_numbers = numbers_in(self.document_text)
        self.document_words = farming_words(self.document_text)
        self.unknown_crops = [word for word in crop_words
                              if not word_in(word, self.document_text)]

        self.sentences = []
        self.sentence_document = []
        for item in context:
            for sentence in split_sentences(item["text"]):
                self.sentences.append(sentence)
                self.sentence_document.append(item["document"])

        # The farming words of every sentence and every line (so short
        # list items like "Brooder" can be matched), with its document
        self.word_sets = []
        for item in context:
            pieces = split_sentences(item["text"]) + item["text"].split("\n") + [heading_of(item)]
            for piece in pieces:
                words = farming_words(plain_text(piece))
                if words:
                    self.word_sets.append((words, item["document"]))

        if self.sentences:
            self.sentence_vectors = numpy.array(
                embedding_model.embed_documents(self.sentences))
        else:
            self.sentence_vectors = numpy.zeros((0, 1))

        self.supported_documents = []   # in the order they were used
        self.weak_documents = []        # supported only short phrases
        self.dropped = []

    def check(self, sentence):
        # Returns (keep, reason). Also remembers which document
        # supported a kept sentence.
        text = plain_text(sentence)

        if len(self.sentences) == 0:
            return False, "no document text"

        missing_numbers = numbers_in(text) - self.document_numbers
        if missing_numbers:
            return False, "numbers not in the documents: " + ", ".join(sorted(missing_numbers))

        for crop in self.unknown_crops:
            if word_in(crop, text):
                return False, f"names {crop}, which these sections don't mention"

        # Nearly all its words appear together in one document sentence
        words = farming_words(text)
        if words:
            needed = 1.0 if len(words) <= 4 else MIN_WORDS_IN_ONE_SENTENCE
            matches = [document for sentence_words, document in self.word_sets
                       if len(words & sentence_words) / len(words) >= needed]
            if matches:
                self.credit(matches, words)
                return True, "words found together in one document sentence"

        vector = numpy.array(self.embedding_model.embed_query(text))
        similarities = self.sentence_vectors @ vector
        best = int(numpy.argmax(similarities))
        similarity = float(similarities[best])

        coverage = 1.0
        if words:
            coverage = len(words & self.document_words) / len(words)

        # Enough of its words are in the sections and the meaning is close
        keep = coverage >= MIN_WORD_COVERAGE and similarity >= MIN_SIMILARITY_WITH_WORDS
        # Few matching words: only a very close meaning passes
        if coverage < MIN_WORD_COVERAGE:
            keep = similarity >= MIN_SIMILARITY + 0.08

        reason = f"similarity {similarity:.2f}, words {coverage:.0%}"

        if keep:
            self.credit([self.sentence_document[best]], words)

        return keep, reason

    def credit(self, documents, words):
        # Records which document supports a shown sentence. A document
        # the answer already uses is preferred, so a common phrase like
        # "increased soil fertility" doesn't add a new source, and a
        # short phrase ("This offers these benefits:") only counts if
        # nothing longer supports the answer.
        if any(document in self.supported_documents for document in documents):
            return
        if len(words) <= 4:
            if documents[0] not in self.weak_documents:
                self.weak_documents.append(documents[0])
            return
        self.supported_documents.append(documents[0])

    def sources(self):
        # The documents the shown answer came from
        return self.supported_documents or self.weak_documents

    def log_dropped(self, sentence, reason):
        self.dropped.append((sentence, reason))
        print(f"[Farmora] Dropped ({reason}): {sentence.strip()[:120]}")
        try:
            with open(DROPPED_LOG, "a", encoding="utf-8") as log:
                log.write(f"{datetime.now():%Y-%m-%d %H:%M}\t{self.question}\t{reason}\t{sentence.strip()}\n")
        except OSError:
            pass


# ---------------------------------------------------------------
# Streaming: check the answer one sentence at a time
# ---------------------------------------------------------------

HEADING = re.compile(r"^\s*#{1,6}\s+\S")
# "**Materials:**" or "Here's how:" introduce what follows
LABEL = re.compile(r"^\s*(?:[-*•]\s+|\d+[.)]\s+)?\**[^.!?]{1,80}:\**\s*$")
LIST_MARKER = re.compile(r"^(\s*(?:[-*•]|\d+[.)])\s+)")
SENTENCE_END = re.compile(r"(?<=[.!?])\s+(?=[A-Z*\d(\"“])")

# "According to the notes, ..." -> "..."
SOURCE_PREFIX = re.compile(
    r"^(\s*(?:[-*•]\s+|\d+[.)]\s+)?)(?:according to|based on|as (?:stated|mentioned) in)\s+"
    r"(?:the\s+)?(?:farm\s+)?(?:notes?|documents?|leaflets?|guides?|sources?|information)\s*,\s*",
    re.IGNORECASE
)


# "I don't have details on feeding layers, though." adds no facts, so
# it may be shown without document support (but not with numbers)
NO_DETAILS = re.compile(
    r"^\s*(?:but\s+|however,?\s+)?i\s+(?:don't|do not|don’t)\s+have\s+(?:any\s+)?"
    r"(?:more\s+)?(?:details|information|info)\b[^0-9]{0,120}$",
    re.IGNORECASE
)


# "I don't have details on the rest." says nothing useful
VAGUE_NO_DETAILS = re.compile(
    r"^\s*(?:but\s+|however,?\s+)?i\s+(?:don't|do not|don’t)\s+have\s+(?:any\s+)?(?:more\s+)?"
    r"(?:details|information|info)(?:\s+on\s+(?:the\s+rest|that|this|everything else|other\s+\w+))?"
    r"[^a-z]*$",
    re.IGNORECASE
)

# Lines that say nothing: "Here's the answer:", "Answer:"
FILLER = re.compile(
    r"^(?:here(?:'s| is) (?:the|my|your) answer|answer|sure|certainly|of course)\s*[:!.]?\s*$",
    re.IGNORECASE
)


NUMBERED_MARKER = re.compile(r"^(\s*)\d+[.)]\s+$")

# Markdown tables: "| Spacing | 10 cm |" and the "|---|---|" line under the header
TABLE_ROW = re.compile(r"^\s*\|.*\|\s*$")
TABLE_SEPARATOR = re.compile(r"^\s*\|[\s:|-]+\|\s*$")

# The end of a sentence inside one line (never across a line break,
# so list items and headings stay on their own lines)
LINE_SENTENCE_END = re.compile(r"(?<=[.!?])[ \t]+(?=[A-Z*\d(\"“])")

# How fast checked words are passed on while the AI keeps writing:
# about one word for every piece the AI sends, faster if words pile up
WORDS_PER_PIECE = 1
MAX_WAITING_WORDS = 25


class StreamingChecker:
    # Checks the AI's answer one sentence at a time as it streams.
    #
    # A sentence can only be checked once it is complete, so the answer
    # runs one sentence behind the AI. To keep it flowing instead of
    # appearing in bursts, checked words wait in a queue and are passed
    # on a few at a time, in step with the AI's writing.
    #
    # Headings and labels are held until something under them passes,
    # so no heading is shown with nothing under it. Numbered lists are
    # renumbered, so a dropped step doesn't leave a gap.

    def __init__(self, checker):
        self.checker = checker
        self.buffer = ""            # AI text not checked yet
        self.at_line_start = True
        self.line_marker = ""       # "- " or "1. " of the current line
        self.line_shown = False     # something of the current line was shown
        self.held = []              # headings/labels waiting for content
        self.paragraph_break = False
        self.kept_any = False
        self.list_number = 0
        self.shown = []             # word sets of shown sentences, so none is repeated
        self.waiting = []           # checked text waiting to be passed on
        self.table_held = []        # table header and "|---|" line, shown with the first row that passes
        self.table_shown = False    # the current table's header is shown

    # ---- streaming ----

    def add(self, text):
        self.buffer = self.buffer + text
        self.check_complete_pieces()
        return self.release(WORDS_PER_PIECE)

    def finish(self):
        self.check_complete_pieces()
        if self.buffer.strip():
            self.handle_piece(self.buffer, line_end=True)
        self.buffer = ""
        return self.release(len(self.waiting))

    def release(self, count):
        # Passes on "count" words, more if too many are waiting
        if len(self.waiting) > MAX_WAITING_WORDS:
            count = max(count, len(self.waiting) - MAX_WAITING_WORDS)
        output = "".join(self.waiting[:count])
        self.waiting = self.waiting[count:]
        return output

    def check_complete_pieces(self):
        # Takes every finished line or sentence out of the buffer
        while True:
            newline = self.buffer.find("\n")

            sentence_end = None
            # Headings and table rows end only at the end of the line
            # ("### Step 1. Soil", "| Spacing | 10 cm. 20 cm |")
            if not (self.at_line_start and self.buffer.lstrip()[:1] in ("#", "|")):
                start = 0
                if self.at_line_start:
                    marker = LIST_MARKER.match(self.buffer)
                    start = marker.end() if marker else 0
                sentence_end = LINE_SENTENCE_END.search(self.buffer, start)

            if newline >= 0 and (sentence_end is None or newline < sentence_end.start()):
                piece = self.buffer[:newline]
                self.buffer = self.buffer[newline + 1:]
                self.handle_piece(piece, line_end=True)
            elif sentence_end is not None:
                piece = self.buffer[:sentence_end.start()]
                self.buffer = self.buffer[sentence_end.end():]
                self.handle_piece(piece, line_end=False)
            else:
                return

    # ---- checking ----

    def handle_piece(self, piece, line_end):
        if self.at_line_start:
            piece = self.start_line(piece, line_end)
            if piece is None:
                return

        for sentence in LINE_SENTENCE_END.split(piece):
            if sentence.strip():
                self.check_sentence(sentence.strip())

        if line_end:
            if self.line_shown:
                self.waiting.append("\n")
            self.at_line_start = True
        else:
            self.at_line_start = False

    def start_line(self, piece, line_end):
        # Handles the start of a line. Returns the text to check, without
        # its "- " or "1. ", or None if the line is done (blank, a
        # heading, a label or filler).
        if piece.strip() == "":
            if line_end:
                self.end_table()
                self.paragraph_break = self.kept_any
                return None
            return piece

        if line_end and TABLE_ROW.match(piece):
            self.table_row(piece.strip())
            return None
        self.end_table()

        cleaned = SOURCE_PREFIX.sub(lambda match: match.group(1), piece)
        if cleaned != piece:
            # "According to the notes, compost ..." -> "Compost ..."
            start = len(LIST_MARKER.match(cleaned).group(1)) if LIST_MARKER.match(cleaned) else 0
            cleaned = cleaned[:start] + cleaned[start:start + 1].upper() + cleaned[start + 1:]
        piece = re.sub(r"^(\s*)[•●▪]\s*", r"\1- ", cleaned)   # "• item" -> "- item" (a Markdown list)

        if line_end:
            text = plain_text(piece)
            if FILLER.match(text) or VAGUE_NO_DETAILS.match(text):
                return None

            is_heading = HEADING.match(piece) is not None
            is_label = LABEL.match(piece) is not None and len(text.split()) <= 12
            if is_heading or is_label:
                if is_heading:
                    self.held = []    # a new heading replaces one that got no content
                self.held.append(piece.rstrip())
                self.list_number = 0
                return None

        marker = LIST_MARKER.match(piece)
        self.line_marker = marker.group(1) if marker else ""
        self.line_shown = False

        if not NUMBERED_MARKER.match(self.line_marker):
            self.list_number = 0
        return piece[len(self.line_marker):]

    # ---- tables ----

    def table_row(self, row):
        # The header row and the "|---|" line wait for the first row whose
        # facts are in the documents; a row that isn't is left out
        if TABLE_SEPARATOR.match(row):
            if self.table_held:
                self.table_held.append(row)
            return
        if not self.table_shown and len(self.table_held) < 2:
            self.table_held = [row]       # the header row (a newer one replaces it)
            return

        text = "; ".join(cell.strip() for cell in row.strip("| ").split("|"))
        keep, reason = self.checker.check(text)
        if not keep:
            self.checker.log_dropped(row, reason)
            return

        prefix = ""
        if not self.table_shown:
            if self.held:
                prefix = ("\n" if self.kept_any else "") + "\n".join(self.held) + "\n\n"
                self.held = []
            elif self.kept_any:
                prefix = "\n"           # a table needs a blank line before it
            prefix = prefix + "\n".join(self.table_held) + "\n"
            self.table_shown = True
        self.paragraph_break = False
        self.kept_any = True
        self.waiting.append(prefix + row + "\n")

    def end_table(self):
        if self.table_shown:
            self.paragraph_break = True
        self.table_held = []
        self.table_shown = False

    def check_sentence(self, sentence):
        text = plain_text(sentence)

        # Skip a sentence that repeats one already shown
        # ("However, leguminous plants..." = "Leguminous plants...")
        words = frozenset(farming_words(text))
        if words and any(len(words & old) / len(words | old) >= 0.8 for old in self.shown):
            return

        # A single word ("- Tomato") is not an answer to anything
        if len(re.findall(r"[A-Za-z0-9]+", text)) < 2:
            self.checker.log_dropped(sentence, "only one word")
            return

        if not NO_DETAILS.match(text):
            keep, reason = self.checker.check(sentence)
            if not keep:
                self.checker.log_dropped(sentence, reason)
                return

        if words:
            self.shown.append(words)
        self.show(sentence)

    def show(self, sentence):
        if self.line_shown:
            prefix = " "
        else:
            prefix = ""
            if self.held:
                if self.kept_any:
                    prefix = "\n"
                prefix = prefix + "\n".join(self.held) + "\n"
                if any(HEADING.match(held) for held in self.held):
                    prefix = prefix + "\n"
                self.held = []
            elif self.paragraph_break:
                prefix = "\n"
            self.paragraph_break = False

            marker = self.line_marker
            numbered = NUMBERED_MARKER.match(marker)
            if numbered:
                self.list_number = self.list_number + 1
                marker = f"{numbered.group(1)}{self.list_number}. "
            prefix = prefix + marker
            self.line_shown = True

        self.kept_any = True

        # Queued word by word, so the answer flows
        words = re.findall(r"\S+\s*", sentence)
        self.waiting.append(prefix + words[0])
        for word in words[1:]:
            self.waiting.append(word)
        if not sentence.endswith(" ") and words:
            # The space before the next sentence of this line is added by show()
            self.waiting[-1] = self.waiting[-1].rstrip()


# ---------------------------------------------------------------
# Completeness: which document lines the answer left out
# ---------------------------------------------------------------

# A line counts as covered when the answer has all its numbers and
# most of its farming words
MIN_LINE_COVERAGE = 0.7


def line_is_covered(line, answer_numbers, answer_words):
    text = plain_text(line)
    if not numbers_in(text) <= answer_numbers:
        return False
    words = farming_words(text)
    if not words:
        return True
    return len(words & answer_words) / len(words) >= MIN_LINE_COVERAGE


def missing_lines(answer, lines):
    # Returns the lines (in their order) that the answer doesn't cover
    answer_numbers = numbers_in(plain_text(answer))
    answer_words = farming_words(plain_text(answer))
    return [line for line in lines
            if not line_is_covered(line, answer_numbers, answer_words)]
