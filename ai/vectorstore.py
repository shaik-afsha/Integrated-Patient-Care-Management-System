"""Semantic search over ai/knowledge_base.py's curated reference documents —
the "second data path" in CHATBOT_DATABASE_MECHANISM.md §11. This is
deliberately separate from every services/*.py module: those hit MySQL for
real, per-user, structured facts; this hits a small local vector store for
general reference notes that don't belong to any one patient.

Both chromadb and the embedding model are optional. If either is missing,
search() falls back to a simple case-insensitive keyword match over the same
documents, so callers never need to check availability themselves — a
missing optional dependency degrades search quality, it doesn't break
anything.
"""
import logging

from ai import embeddings, knowledge_base

log = logging.getLogger("smartcare.vectorstore")

_COLLECTION_NAME = "pcms_hs_knowledge_base"
_client = None
_collection = None


def _chromadb_available() -> bool:
    try:
        import chromadb  # noqa: F401
        return True
    except ImportError:
        return False


def _get_collection():
    """Lazily builds (and caches) an in-memory Chroma collection seeded from
    knowledge_base.DOCUMENTS. Returns None if chromadb or the embedding
    model isn't available."""
    global _client, _collection
    if _collection is not None:
        return _collection
    if not (_chromadb_available() and embeddings.available()):
        return None
    try:
        import chromadb
        _client = chromadb.Client()  # in-memory, no persistence needed for ~10 docs
        _collection = _client.get_or_create_collection(_COLLECTION_NAME)
        if _collection.count() == 0:
            docs = knowledge_base.DOCUMENTS
            vectors = embeddings.embed([d["text"] for d in docs])
            if vectors:
                _collection.add(
                    ids=[d["id"] for d in docs],
                    documents=[d["text"] for d in docs],
                    metadatas=[{"title": d["title"]} for d in docs],
                    embeddings=vectors,
                )
        return _collection
    except Exception:
        log.exception("failed to build the knowledge base vector store")
        return None


def _keyword_search(query: str, k: int):
    q = query.lower()
    scored = []
    for d in knowledge_base.DOCUMENTS:
        haystack = (d["title"] + " " + d["text"]).lower()
        score = sum(haystack.count(w) for w in q.split() if len(w) > 2)
        if score > 0:
            scored.append((score, d))
    scored.sort(key=lambda pair: pair[0], reverse=True)
    return [d for _, d in scored[:k]]


def search(query: str, k: int = 3):
    """Returns up to k dicts: {id, title, text}. Always returns something
    usable (falls back to keyword matching) rather than raising, since this
    is reference context, not a critical path."""
    if not query or not query.strip():
        return []

    collection = _get_collection()
    if collection is not None:
        try:
            vector = embeddings.embed(query)
            if vector:
                result = collection.query(query_embeddings=vector, n_results=k)
                ids = result.get("ids", [[]])[0]
                docs_text = result.get("documents", [[]])[0]
                metas = result.get("metadatas", [[]])[0]
                return [
                    {"id": i, "title": m.get("title", ""), "text": t}
                    for i, t, m in zip(ids, docs_text, metas)
                ]
        except Exception:
            log.exception("vector search failed, falling back to keyword search")

    return _keyword_search(query, k)
