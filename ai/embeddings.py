"""Embedding model for ai/vectorstore.py's semantic search over
ai/knowledge_base.py. Guarded/lazy: if sentence-transformers isn't
installed, embed() returns None and vectorstore.py falls back to simple
keyword search instead of failing outright — this knowledge base is a small
"nice to have" reference layer, never something the rest of the app depends
on to function.
"""
import logging

log = logging.getLogger("smartcare.embeddings")

_MODEL_NAME = "BAAI/bge-small-en-v1.5"
_model = None


def available() -> bool:
    try:
        import sentence_transformers  # noqa: F401
        return True
    except ImportError:
        return False


def _get_model():
    global _model
    if _model is None:
        from sentence_transformers import SentenceTransformer
        _model = SentenceTransformer(_MODEL_NAME)
    return _model


def embed(texts):
    """texts: str or list[str]. Returns list[list[float]], or None if the
    embedding model isn't installed/available."""
    if not available():
        return None
    try:
        model = _get_model()
        single = isinstance(texts, str)
        vectors = model.encode([texts] if single else list(texts), normalize_embeddings=True)
        return vectors.tolist()
    except Exception:
        log.exception("embedding failed")
        return None
