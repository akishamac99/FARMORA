<<<<<<< HEAD

"""
FARMORA - ChromaDB Ingestion

Input:
    documents/farmora_chunks.json

ChromaDB storage:
    vector_db/

Collections:
    farmora_sections
    farmora_passages

Run:
    python ingest.py

IMPORTANT:
    This script rebuilds the two FARMORA collections each time.
    Run it after changing the knowledge base or build_chunks.py.
"""

import json
import os
from pathlib import Path

import chromadb
from chromadb.utils.embedding_functions import (
    SentenceTransformerEmbeddingFunction
)


# ============================================================
# CONFIGURATION
# ============================================================

BASE_DIR = Path(__file__).resolve().parent

JSON_FILE = BASE_DIR / "documents" / "farmora_chunks.json"
VECTOR_DB_DIR = BASE_DIR / "vector_db"

EMBEDDING_MODEL = "sentence-transformers/all-MiniLM-L6-v2"

SECTIONS_COLLECTION = "farmora_sections"
PASSAGES_COLLECTION = "farmora_passages"

BATCH_SIZE = 100

# Set offline mode if the model is already cached locally.
# Remove or set these to "0" if you need to download the model.
os.environ.setdefault("HF_HUB_OFFLINE", "1")
os.environ.setdefault("TRANSFORMERS_OFFLINE", "1")


# ============================================================
# STEP 1 - LOAD JSON
# ============================================================

def load_json():
    if not JSON_FILE.exists():
        raise FileNotFoundError(
            f"Chunk JSON not found:\n{JSON_FILE}\n\n"
            "Run this first:\n"
            "python build_chunks.py"
        )

    with JSON_FILE.open("r", encoding="utf-8") as file:
        data = json.load(file)

    if not isinstance(data, dict):
        raise ValueError("Invalid JSON format: expected an object.")

    if "sections" not in data or "chunks" not in data:
        raise ValueError(
            "Invalid JSON structure. Expected 'sections' and 'chunks'."
        )

    if not data["sections"]:
        raise ValueError("The sections list is empty.")

    if not data["chunks"]:
        raise ValueError("The chunks list is empty.")

    return data


# ============================================================
# STEP 2 - CREATE CHROMA CLIENT
# ============================================================

def get_client():
    VECTOR_DB_DIR.mkdir(
        parents=True,
        exist_ok=True
    )

    return chromadb.PersistentClient(
        path=str(VECTOR_DB_DIR)
    )


def get_embedding_function():
    """
    ChromaDB uses the same Sentence Transformers model
    for document and query embeddings.
    """

    return SentenceTransformerEmbeddingFunction(
        model_name=EMBEDDING_MODEL,
        device="cpu",
        normalize_embeddings=True
    )


# ============================================================
# STEP 3 - METADATA HELPERS
# ============================================================

def safe_metadata_value(value):
    """
    Chroma metadata values must be scalar values.
    Convert missing values and non-string values safely.
    """

    if value is None:
        return ""

    if isinstance(value, (str, int, float, bool)):
        return value

    return str(value)


def create_section_metadata(record):
    """
    Metadata for the whole-record collection.

    The legacy fields document, section, subject, and crop
    are retained for compatibility with retrieve.py.
    """

    subject = record.get("subject", "")
    title = record.get("title", "")
    category = record.get("category", "")

    metadata = {
        "record_id": record.get("record_id", ""),
        "position": int(record.get("position", 0)),
        "section_id": record.get(
            "section_id",
            record.get("record_id", "")

        ),

        # Existing retrieval compatibility fields
        "document": category,
        "section": title,
        "subject": subject,
        "crop": subject,

        # New knowledge-base fields
        "category": category,
        "agricultural_subcategory": record.get(
            "agricultural_subcategory", ""
        ),
        "topic": record.get("topic", ""),
        "subtopic": record.get("subtopic", ""),
        "content_type": record.get("content_type", ""),
        "scientific_name": record.get("scientific_name", ""),
        "keywords": record.get("keywords", ""),
        "specific_knowledge": record.get(
            "specific_knowledge", ""
        )
    }

    return {
        key: safe_metadata_value(value)
        for key, value in metadata.items()
    }


def create_passage_metadata(chunk, section_metadata):
    """
    A passage inherits the identifying metadata of its parent record.
    """

    metadata = dict(section_metadata)

    metadata["chunk_id"] = chunk.get("chunk_id", "")
    metadata["record_id"] = chunk.get("record_id", "")
    metadata["section_id"] = chunk.get(
        "section_id",
        chunk.get("record_id", "")
    )

    metadata["tokens"] = int(chunk.get("tokens", 0))

    return metadata


# ============================================================
# STEP 4 - VALIDATE INPUT
# ============================================================

def validate_input(data):
    sections = data["sections"]
    chunks = data["chunks"]

    section_ids = set()

    for record in sections:
        record_id = record.get(
            "record_id",
            record.get("section_id", "")
        )

        if not record_id:
            raise ValueError(
                "A section is missing record_id."
            )

        if record_id in section_ids:
            raise ValueError(
                f"Duplicate section ID: {record_id}"
            )

        section_ids.add(record_id)

        if not record.get("content", "").strip():
            raise ValueError(
                f"{record_id} has no complete record content."
            )

        if not record.get("retrieval_content", "").strip():
            raise ValueError(
                f"{record_id} has no original source content."
            )

    chunk_ids = set()

    for chunk in chunks:
        chunk_id = chunk.get("chunk_id", "")
        record_id = chunk.get("record_id", "")
        embedding_text = chunk.get("embed_text", "")

        if not chunk_id:
            raise ValueError("A chunk is missing chunk_id.")

        if chunk_id in chunk_ids:
            raise ValueError(
                f"Duplicate chunk ID: {chunk_id}"
            )

        chunk_ids.add(chunk_id)

        if record_id not in section_ids:
            raise ValueError(
                f"{chunk_id} refers to missing record {record_id}."
            )

        if not embedding_text.strip():
            raise ValueError(
                f"{chunk_id} has empty embedding text."
            )


# ============================================================
# STEP 5 - REBUILD COLLECTIONS
# ============================================================

def delete_collection_if_exists(client, name):
    existing = {
        collection.name
        for collection in client.list_collections()
    }

    if name in existing:
        client.delete_collection(name)

        print(f"Deleted old collection: {name}")


def create_collection(client, name, embedding_function):
    return client.create_collection(
        name=name,
        embedding_function=embedding_function,
        metadata={
            "hnsw:space": "cosine"
        }
    )


# ============================================================
# STEP 6 - INGEST SECTIONS
# ============================================================

def ingest_sections(collection, records):
    print("\nIngesting complete knowledge records...")

    ids = []
    documents = []
    metadatas = []

    for record in records:
        record_id = record.get(
            "record_id",
            record.get("section_id", "")
        )

        # Use only the original source text for section retrieval.
        # The complete A-G record remains in the JSON file.
        source_content = record.get(
            "retrieval_content",
            ""
        ).strip()

        if not source_content:
            continue

        ids.append(record_id)
        documents.append(source_content)
        metadatas.append(
            create_section_metadata(record)
        )

    for start in range(0, len(ids), BATCH_SIZE):
        end = start + BATCH_SIZE

        collection.add(
            ids=ids[start:end],
            documents=documents[start:end],
            metadatas=metadatas[start:end]
        )

        print(
            f"  Sections added: "
            f"{min(end, len(ids))}/{len(ids)}"
        )

    print(f"Total sections added: {len(ids)}")


# ============================================================
# STEP 7 - INGEST PASSAGES
# ============================================================

def ingest_passages(collection, chunks, section_lookup):
    print("\nIngesting searchable passages...")

    ids = []
    documents = []
    metadatas = []

    for chunk in chunks:
        record_id = chunk["record_id"]

        parent_record = section_lookup.get(record_id)

        if parent_record is None:
            raise ValueError(
                f"Parent record not found for {record_id}."
            )

        parent_metadata = create_section_metadata(
            parent_record
        )

        ids.append(chunk["chunk_id"])

        # This is the text that ChromaDB embeds and searches.
        documents.append(chunk["embed_text"])

        metadatas.append(
            create_passage_metadata(
                chunk,
                parent_metadata
            )
        )

    for start in range(0, len(ids), BATCH_SIZE):
        end = start + BATCH_SIZE

        collection.add(
            ids=ids[start:end],
            documents=documents[start:end],
            metadatas=metadatas[start:end]
        )

        print(
            f"  Passages added: "
            f"{min(end, len(ids))}/{len(ids)}"
        )

    print(f"Total passages added: {len(ids)}")


# ============================================================
# STEP 8 - VERIFY COLLECTIONS
# ============================================================

def verify_collection(collection, expected_count, label):
    actual_count = collection.count()

    print(
        f"{label}: {actual_count:,} records"
    )

    if actual_count != expected_count:
        raise RuntimeError(
            f"{label} count mismatch. "
            f"Expected {expected_count}, got {actual_count}."
        )

    if actual_count > 0:
        sample = collection.get(
            limit=1,
            include=["documents", "metadatas"]
        )

        if not sample["documents"]:
            raise RuntimeError(
                f"{label} contains no stored documents."
            )

        if not sample["metadatas"]:
            raise RuntimeError(
                f"{label} contains no metadata."
            )


# ============================================================
# STEP 9 - FUNCTIONS USED BY retrieve.py
# ============================================================

def load_embedding_model():
    """
    Returns a LangChain embedding object for compatibility
    with the existing retrieve.py warm-up code.

    ChromaDB performs its own embedding through the same
    Sentence Transformers model.
    """

    try:
        from langchain_huggingface import HuggingFaceEmbeddings
    except ImportError:
        from langchain_community.embeddings import HuggingFaceEmbeddings

    return HuggingFaceEmbeddings(
        model_name=EMBEDDING_MODEL,
        model_kwargs={
            "device": "cpu"
        },
        encode_kwargs={
            "normalize_embeddings": True
        }
    )


def open_collection(collection_name, embedding_model=None):
    """
    Opens an existing ChromaDB collection.

    This function is imported by retrieve.py.
    """

    client = get_client()

    embedding_function = get_embedding_function()

    try:
        return client.get_collection(
            name=collection_name,
            embedding_function=embedding_function
        )
    except Exception as error:
        raise RuntimeError(
            f"Could not open ChromaDB collection "
            f"'{collection_name}'. Run python ingest.py first. "
            f"Original error: {error}"
        ) from error


# ============================================================
# STEP 10 - MAIN
# ============================================================

def main():
    print("\n========== FARMORA CHROMADB INGESTION ==========\n")

    data = load_json()

    records = data["sections"]
    chunks = data["chunks"]

    print(f"JSON file: {JSON_FILE}")
    print(f"Records: {len(records):,}")
    print(f"Passages: {len(chunks):,}")

    validate_input(data)

    client = get_client()
    embedding_function = get_embedding_function()

    # Rebuild both collections to prevent old chunks and
    # old metadata from remaining in the database.
    delete_collection_if_exists(
        client,
        SECTIONS_COLLECTION
    )

    delete_collection_if_exists(
        client,
        PASSAGES_COLLECTION
    )

    sections_collection = create_collection(
        client,
        SECTIONS_COLLECTION,
        embedding_function
    )

    passages_collection = create_collection(
        client,
        PASSAGES_COLLECTION,
        embedding_function
    )

    ingest_sections(
        sections_collection,
        records
    )

    section_lookup = {
        record.get(
            "record_id",
            record.get("section_id", "")
        ): record
        for record in records
    }

    ingest_passages(
        passages_collection,
        chunks,
        section_lookup
    )

    print("\nVerifying collections...")

    verify_collection(
        sections_collection,
        len(records),
        "Sections collection"
    )

    verify_collection(
        passages_collection,
        len(chunks),
        "Passages collection"
    )

    print("\n========== INGESTION COMPLETE ==========\n")
    print(f"Database location: {VECTOR_DB_DIR}")
    print(f"Sections: {sections_collection.count():,}")
    print(f"Passages: {passages_collection.count():,}")
    print("\nValidation: PASSED")
    print("\n========================================\n")


if __name__ == "__main__":
    main()
=======
from langchain_community.document_loaders import PyPDFLoader
from langchain_text_splitters import RecursiveCharacterTextSplitter
from langchain_huggingface import HuggingFaceEmbeddings
from langchain_chroma import Chroma

loader = PyPDFLoader(
    "documents/Farm-Planning-and-Organic-Agriculture-Management-Pactices.pdf"
)

documents = loader.load()

text_splitter = RecursiveCharacterTextSplitter(
    chunk_size=1000,
    chunk_overlap=200
)

chunks = text_splitter.split_documents(documents)

embedding_model = HuggingFaceEmbeddings(
    model_name="sentence-transformers/all-MiniLM-L6-v2"
)

vector_store = Chroma.from_documents(
    documents=chunks,
    embedding=embedding_model,
    persist_directory="vector_db"
)

print("\nSuccessfully stored document embeddings in ChromaDB!")
>>>>>>> 5ea50aafe07616135145f8dd0e4dd5ee906f945b
