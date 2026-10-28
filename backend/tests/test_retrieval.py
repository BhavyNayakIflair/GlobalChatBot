from app.ai import knowledge
from app.ai.embeddings import HashEmbedder, get_embedder
from app.ai.knowledge import BM25Retriever, HybridRetriever, VectorRetriever, chunks_needing_embedding, get_retriever
from app.core.database import SessionLocal
from app.models import KnowledgeChunk


def _add(client, auth, chatbot, title, content):
    res = client.post(
        f"/api/chatbots/{chatbot['id']}/knowledge/text", json={"title": title, "content": content}, headers=auth
    )
    assert res.status_code == 201, res.text


def test_chunks_are_embedded_on_upload(client, auth, chatbot):
    _add(client, auth, chatbot, "Hours", "Our store opening hours are Monday to Friday 9am to 6pm.")
    with SessionLocal() as db:
        chunk = db.query(KnowledgeChunk).one()
        assert chunk.embedding_model == "hash-v1"
        assert len(chunk.embedding) == get_embedder().dimensions


def test_hybrid_is_default_and_vector_search_ranks_relevant_chunk(client, auth, chatbot):
    assert isinstance(get_retriever(), HybridRetriever)
    _add(client, auth, chatbot, "Hours", "Our store opening hours are Monday to Friday 9am to 6pm.")
    _add(client, auth, chatbot, "Shipping", "We ship worldwide. Delivery takes 3 to 5 business days.")
    with SessionLocal() as db:
        hits = VectorRetriever(get_embedder()).retrieve(db, chatbot["id"], "Do you ship worldwide?")
        assert [c.document.title for c in hits][:1] == ["Shipping"]
        # Unrelated questions fall below the similarity threshold instead of returning noise.
        assert VectorRetriever(get_embedder()).retrieve(db, chatbot["id"], "zebra quantum") == []


def test_vector_search_ignores_other_models_until_reindexed(client, auth, chatbot):
    _add(client, auth, chatbot, "Hours", "Our store opening hours are Monday to Friday 9am to 6pm.")

    class OtherModel(HashEmbedder):
        name = "hash-other"

    other = OtherModel(get_embedder().dimensions)
    with SessionLocal() as db:
        assert VectorRetriever(other).retrieve(db, chatbot["id"], "opening hours") == []
        stale = chunks_needing_embedding(db, other)
        assert len(stale) == 1
        knowledge.embed_chunks(stale, other)
        db.commit()
        assert len(VectorRetriever(other).retrieve(db, chatbot["id"], "opening hours")) == 1


def test_embedding_failure_falls_back_to_keywords(client, auth, chatbot, monkeypatch):
    class Broken(HashEmbedder):
        def _embed_batch(self, texts):
            raise RuntimeError("embedding API down")

    monkeypatch.setattr(knowledge, "get_embedder", lambda: Broken(8))
    _add(client, auth, chatbot, "Hours", "Our store opening hours are Monday to Friday 9am to 6pm.")
    with SessionLocal() as db:
        assert db.query(KnowledgeChunk).one().embedding is None
        hybrid = HybridRetriever([VectorRetriever(Broken(8)), BM25Retriever()])
        assert [c.document.title for c in hybrid.retrieve(db, chatbot["id"], "opening hours")] == ["Hours"]


def test_bm25_mode_and_disabled_embeddings(monkeypatch):
    monkeypatch.setattr(knowledge.settings, "retrieval_mode", "bm25")
    assert isinstance(get_retriever(), BM25Retriever)
    monkeypatch.setattr(knowledge.settings, "retrieval_mode", "hybrid")
    monkeypatch.setattr(knowledge.settings, "embedding_provider", "none")
    assert get_embedder() is None
    assert isinstance(get_retriever(), BM25Retriever)
