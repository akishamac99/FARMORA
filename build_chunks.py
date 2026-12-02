
"""
FARMORA - Knowledge Base Chunk Builder

Input:
    documents/farmora_knowledge_base.txt

Output:
    documents/farmora_chunks.json

Purpose:
    1. Parse complete A-G knowledge records.
    2. Preserve each complete record in the sections collection.
    3. Extract only original source text from Section B for retrieval.
    4. Create token-limited embedding chunks.
    5. Avoid duplicate text and repeated metadata in the JSON output.

Run:
    python build_chunks.py
"""

import json
import re
from pathlib import Path

from transformers import AutoTokenizer
from langchain_text_splitters import RecursiveCharacterTextSplitter


# ============================================================
# CONFIGURATION
# ============================================================

BASE_DIR = Path(__file__).resolve().parent

TEXT_FILE = BASE_DIR / "documents" / "farmora_knowledge_base.txt"
OUTPUT_FILE = BASE_DIR / "documents" / "farmora_chunks.json"

EMBEDDING_MODEL = "sentence-transformers/all-MiniLM-L6-v2"

MAX_TOKENS = 256
OVERLAP_TOKENS = 30

# Keep some room for the embedding model's special tokens.
TOKEN_SAFETY_MARGIN = 12

RECORD_START = re.compile(
    r"^###\s+([A-Z]+-[A-Z]+-\d{3}):\s*(.+?)\s*$"
)

CATEGORY_START = re.compile(
    r"^# MAIN CATEGORY:\s*(.+?)\s*$"
)

NOT_SPECIFIED = "NOT SPECIFIED IN SOURCE"


# ============================================================
# STEP 1 - LOAD KNOWLEDGE BASE
# ============================================================

def load_knowledge_base():
    if not TEXT_FILE.exists():
        raise FileNotFoundError(
            f"Knowledge base file not found:\n{TEXT_FILE}"
        )

    text = TEXT_FILE.read_text(encoding="utf-8")

    if not text.strip():
        raise ValueError("The knowledge base file is empty.")

    return text


# ============================================================
# STEP 2 - EXTRACT FIELDS
# ============================================================

def extract_field(text, field_name):
    """
    Extract a single Markdown field such as:
        - Subject: Rice

    Returns an empty string when the field is absent.
    """

    pattern = re.compile(
        rf"^\s*-\s*{re.escape(field_name)}:\s*(.*?)\s*$",
        re.MULTILINE | re.IGNORECASE
    )

    match = pattern.search(text)

    return match.group(1).strip() if match else ""


def extract_section(text, start_heading, end_heading=None):
    """
    Extract text between two Markdown headings.
    """

    start = re.search(
        re.escape(start_heading),
        text,
        re.IGNORECASE
    )

    if not start:
        return ""

    remaining = text[start.end():]

    if end_heading:
        end = re.search(
            re.escape(end_heading),
            remaining,
            re.IGNORECASE
        )

        if end:
            remaining = remaining[:end.start()]

    return remaining.strip()


def extract_original_source_content(record_text):
    """
    Extract only the original source text from Section B.

    Expected structure:

        #### B. Original source content

        ##### Source reference
        ...

        ##### Original text
        - Original sentence 1
        - Original sentence 2

        #### C. Content classification

    The function intentionally excludes source-reference details
    and all generated classification sections.
    """

    section_b = extract_section(
        record_text,
        "#### B. Original source content",
        "#### C. Content classification"
    )

    if not section_b:
        return ""

    original_text = extract_section(
        section_b,
        "##### Original text"
    )

    if original_text:
        return original_text.strip()

    # Fallback for records that do not use "Original text".
    # Remove the source-reference subsection if it exists.
    source_reference = re.search(
        r"#####\s+Source reference.*?(?=#####|\Z)",
        section_b,
        re.IGNORECASE | re.DOTALL
    )

    if source_reference:
        section_b = (
            section_b[:source_reference.start()]
            + section_b[source_reference.end():]
        )

    return section_b.strip()


def extract_metadata(record_text, fallback_category=""):
    """
    Read the A. Identification section.
    """

    identification = extract_section(
        record_text,
        "#### A. Identification",
        "#### B. Original source content"
    )

    category = (
        extract_field(identification, "Main category")
        or fallback_category
    )

    return {
        "category": category,
        "subject": extract_field(identification, "Subject"),
        "agricultural_subcategory": extract_field(
            identification, "Agricultural subcategory"
        ),
        "topic": extract_field(identification, "Topic"),
        "subtopic": extract_field(identification, "Subtopic"),
        "content_type": extract_field(
            identification, "Content type"
        ),
        "scientific_name": extract_field(
            identification, "Scientific name"
        ),
        "keywords": extract_field(identification, "Keywords"),
        "specific_knowledge": extract_field(
            identification, "Specific knowledge"
        ),
    }



# ============================================================
# STEP 3 - PARSE MARKDOWN RECORDS
# ============================================================

def parse_records(text):
    """
    Split the knowledge base using record headings.

    Each record begins with a heading such as:
        ### CROP-RIC-001: Hybrid Rice Overview
    """

    lines = text.splitlines()

    records = []
    current_category = ""
    current_record_lines = []
    current_record_id = ""
    current_title = ""
    section_position = 0

    # IMPORTANT: This function must remain INSIDE parse_records().
    def save_current_record():
        nonlocal section_position

        if not current_record_lines:
            return

        full_text = "\n".join(current_record_lines).strip()

        if not full_text:
            return

        metadata = extract_metadata(
            full_text,
            fallback_category=current_category
        )

        source_content = extract_original_source_content(
            full_text
        )

        record = {
            "record_id": current_record_id,
            "section_id": current_record_id,
            "title": current_title,
            "position": section_position,
            **metadata,
            "content": full_text,
            "retrieval_content": source_content
        }

        records.append(record)

        # Move to the next section position.
        section_position += 1

    # Read every line in the knowledge base.
    for line in lines:

        category_match = CATEGORY_START.match(line)

        if category_match:
            current_category = category_match.group(1).strip()

        record_match = RECORD_START.match(line)

        if record_match:
            # Save the previous record before starting a new one.
            save_current_record()

            current_record_id = record_match.group(1).strip()
            current_title = record_match.group(2).strip()
            current_record_lines = [line]

        elif current_record_lines:
            current_record_lines.append(line)

    # Save the final record.
    save_current_record()

    return records



# ============================================================
# STEP 4 - CREATE EMBEDDING CONTEXT
# ============================================================

def create_embedding_context(record):
    """
    Add useful identifying context to each source passage.

    This context helps distinguish records about the same crop
    but different topics.
    """

    parts = []

    if record["category"]:
        parts.append(f"Category: {record['category']}")

    if record["subject"]:
        parts.append(f"Subject: {record['subject']}")

    if record["agricultural_subcategory"]:
        parts.append(
            "Agricultural subcategory: "
            + record["agricultural_subcategory"]
        )

    if record["topic"]:
        parts.append(f"Topic: {record['topic']}")

    if record["subtopic"]:
        parts.append(f"Subtopic: {record['subtopic']}")

    if record["title"]:
        parts.append(f"Record title: {record['title']}")

    return "\n".join(parts)


# ============================================================
# STEP 5 - TOKEN COUNTING
# ============================================================

def count_tokens(tokenizer, text):
    return len(
        tokenizer.encode(
            text,
            add_special_tokens=True
        )
    )


# ============================================================
# STEP 6 - CREATE CHUNKS
# ============================================================

def build_chunks(records, tokenizer):
    chunks = []

    for record in records:
        source_content = record["retrieval_content"]

        if not source_content.strip():
            print(
                "[WARNING] No original source text found:",
                record["record_id"]
            )
            continue

        context = create_embedding_context(record)

        context_tokens = count_tokens(
            tokenizer,
            context
        )

        available_tokens = (
            MAX_TOKENS
            - context_tokens
            - TOKEN_SAFETY_MARGIN
        )

        if available_tokens < 40:
            raise ValueError(
                f"Metadata is too long for {record['record_id']}. "
                f"Context uses {context_tokens} tokens."
            )

        splitter = RecursiveCharacterTextSplitter.from_huggingface_tokenizer(
            tokenizer,
            chunk_size=available_tokens,
            chunk_overlap=min(
                OVERLAP_TOKENS,
                available_tokens // 5
            ),
            separators=[
                "\n\n",
                "\n",
                ". ",
                "; ",
                ", ",
                " "
            ]
        )

        pieces = splitter.split_text(source_content)

        for index, piece in enumerate(pieces, start=1):
            piece = piece.strip()

            if not piece:
                continue

            embedding_text = (
                context + "\n\n" + piece
                if context
                else piece
            )

            token_count = count_tokens(
                tokenizer,
                embedding_text
            )

            if token_count > MAX_TOKENS:
                raise ValueError(
                    f"Chunk exceeds token limit: "
                    f"{record['record_id']}-{index:03d} "
                    f"({token_count} tokens)"
                )

            chunks.append({
                "chunk_id": (
                    f"{record['record_id']}-{index:03d}"
                ),
                "record_id": record["record_id"],
                "section_id": record["record_id"],
                "embed_text": embedding_text,
                "tokens": token_count
            })

    return chunks


# ============================================================
# STEP 7 - PREPARE SECTION RECORDS
# ============================================================

def create_section_collection(records):
    """
    Keep one copy of the complete A-G record.

    retrieval_content contains only the original source text.
    content contains the complete original Markdown record.
    """

    sections = []

    for record in records:
        sections.append({
            "record_id": record["record_id"],
            "section_id": record["section_id"],
            "title": record["title"],
            "category": record["category"],
            "subject": record["subject"],
            "agricultural_subcategory": (
                record["agricultural_subcategory"]
            ),
            "topic": record["topic"],
            "subtopic": record["subtopic"],
            "content_type": record["content_type"],
            "scientific_name": record["scientific_name"],
            "keywords": record["keywords"],
            "specific_knowledge": record["specific_knowledge"],
            "content": record["content"],
            "retrieval_content": record["retrieval_content"]
        })

    return sections


# ============================================================
# STEP 8 - VALIDATION
# ============================================================

def validate_records(records, chunks):
    if not records:
        raise ValueError(
            "No knowledge records were found. "
            "Check your ### RECORD-ID: Title headings."
        )

    if not chunks:
        raise ValueError(
            "No chunks were generated. "
            "Check Section B in your knowledge records."
        )

    record_ids = [
        record["record_id"]
        for record in records
    ]

    if len(record_ids) != len(set(record_ids)):
        raise ValueError("Duplicate record IDs detected.")

    chunk_ids = [
        chunk["chunk_id"]
        for chunk in chunks
    ]

    if len(chunk_ids) != len(set(chunk_ids)):
        raise ValueError("Duplicate chunk IDs detected.")

    required_fields = [
        "category",
        "subject",
        "topic"
    ]

    for record in records:
        missing = [
            field
            for field in required_fields
            if not record[field]
        ]

        if missing:
            raise ValueError(
                f"{record['record_id']} is missing metadata: "
                f"{', '.join(missing)}"
            )

        if not record["content"].strip():
            raise ValueError(
                f"{record['record_id']} has no complete content."
            )

        if not record["retrieval_content"].strip():
            raise ValueError(
                f"{record['record_id']} has no original source text."
            )

    chunk_record_ids = {
        chunk["record_id"]
        for chunk in chunks
    }

    missing_chunks = [
        record_id
        for record_id in record_ids
        if record_id not in chunk_record_ids
    ]

    if missing_chunks:
        raise ValueError(
            "These records have no chunks: "
            + ", ".join(missing_chunks)
        )

    oversized = [
        chunk["chunk_id"]
        for chunk in chunks
        if chunk["tokens"] > MAX_TOKENS
    ]

    if oversized:
        raise ValueError(
            f"Chunks exceed the token limit: {oversized}"
        )


# ============================================================
# STEP 9 - MAIN
# ============================================================

def main():
    print("\n========== FARMORA CHUNK BUILDER ==========\n")

    text = load_knowledge_base()

    print(f"Knowledge base: {TEXT_FILE}")
    print(f"Source characters: {len(text):,}")

    records = parse_records(text)

    print(f"Records detected: {len(records)}")

    if not records:
        raise ValueError(
            "No records detected. Expected headings such as "
            "'### CROP-RIC-001: Hybrid Rice Overview'."
        )

    print("\nLoading tokenizer...")

    tokenizer = AutoTokenizer.from_pretrained(
        EMBEDDING_MODEL
    )

    print("Generating source-only chunks...")

    chunks = build_chunks(
        records,
        tokenizer
    )

    print("Validating records and chunks...")

    validate_records(
        records,
        chunks
    )

    sections = create_section_collection(records)

    output = {
        "metadata": {
            "knowledge_base": "FARMORA",
            "version": "5.0",
            "embedding_model": EMBEDDING_MODEL,
            "max_tokens": MAX_TOKENS,
            "chunk_source": "Section B - Original source text",
            "total_records": len(records),
            "total_chunks": len(chunks)
        },
        "sections": sections,
        "chunks": chunks
    }

    OUTPUT_FILE.parent.mkdir(
        parents=True,
        exist_ok=True
    )

    # Compact JSON reduces unnecessary whitespace.
    with OUTPUT_FILE.open("w", encoding="utf-8") as file:
        json.dump(
            output,
            file,
            ensure_ascii=False,
            separators=(",", ":")
        )

    file_size_kb = OUTPUT_FILE.stat().st_size / 1024

    token_counts = [
        chunk["tokens"]
        for chunk in chunks
    ]

    print("\n========== BUILD RESULTS ==========\n")
    print(f"Records: {len(records):,}")
    print(f"Chunks: {len(chunks):,}")
    print(f"Smallest chunk: {min(token_counts)} tokens")
    print(f"Largest chunk: {max(token_counts)} tokens")
    print(
        f"Average chunk: "
        f"{sum(token_counts) / len(token_counts):.2f} tokens"
    )
    print(f"JSON size: {file_size_kb:,.2f} KB")
    print(f"Output: {OUTPUT_FILE}")
    print("\nValidation: PASSED")
    print("\n===================================\n")


if __name__ == "__main__":
    main()
