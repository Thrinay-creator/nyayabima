from functools import lru_cache
import logging
import threading

from app.config import settings

logger = logging.getLogger(__name__)


class LocalModelUnavailableError(Exception):
    """Raised when local embedding or reranker models cannot be loaded."""


def prewarm_models(background: bool = True) -> None:
    """Pre-warm embedding and reranker models at startup only when sufficient RAM is available."""
    if not settings.PREWARM_MODELS:
        logger.info("Model pre-warming disabled via PREWARM_MODELS=false.")
        return

    try:
        import psutil
        avail_mb = psutil.virtual_memory().available / (1024 * 1024)
        if avail_mb < 900:
            logger.warning(
                "Skipping model pre-warming due to low available RAM (%.0f MB < 900 MB).",
                avail_mb,
            )
            return
    except Exception:
        pass

    def _load():
        try:
            get_embedding_model()
            get_reranker_model()
            logger.info("Local embedding and reranker models pre-warmed.")
        except Exception as exc:
            logger.warning("Model pre-warm skipped: %s", exc)

    if background:
        threading.Thread(target=_load, daemon=True).start()
    else:
        _load()


@lru_cache(maxsize=1)
def get_embedding_model():
    try:
        from sentence_transformers import SentenceTransformer

        try:
            return SentenceTransformer(settings.EMBEDDING_MODEL, local_files_only=True)
        except Exception:
            return SentenceTransformer(settings.EMBEDDING_MODEL)
    except Exception as exc:
        raise LocalModelUnavailableError(
            f"Failed to load local embedding model '{settings.EMBEDDING_MODEL}': {exc}. "
            "Ensure sentence-transformers is installed and the model is downloaded."
        ) from exc


@lru_cache(maxsize=1)
def get_reranker_model():
    try:
        from sentence_transformers import CrossEncoder

        try:
            return CrossEncoder(settings.RERANKER_MODEL, local_files_only=True)
        except Exception:
            return CrossEncoder(settings.RERANKER_MODEL)
    except Exception as exc:
        logger.warning("CrossEncoder reranker unavailable (%s); falling back to RRF order.", exc)
        return None


def embed_texts(texts: list[str]) -> list[list[float]]:
    """Generate normalized 384-dim embeddings using sentence-transformers/all-MiniLM-L6-v2."""
    if not texts:
        return []
    model = get_embedding_model()
    vectors = model.encode(texts, normalize_embeddings=True, show_progress_bar=False)
    return [vec.tolist() for vec in vectors]


def rerank_texts(query: str, texts: list[str]) -> list[float]:
    """Score (query, text) pairs with cross-encoder/ms-marco-MiniLM-L-6-v2."""
    if not texts:
        return []
    reranker = get_reranker_model()
    if reranker is None:
        return [0.0 for _ in texts]
    pairs = [(query, t) for t in texts]
    scores = reranker.predict(pairs)
    return [float(s) for s in scores]
