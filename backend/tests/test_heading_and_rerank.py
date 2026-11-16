from app.ai.engine import ChatEngine
from app.ai.knowledge import DefaultReranker, KnowledgeChunk, chunk_text


def test_heading_aware_chunking():
    markdown = """# Antigravity Corp

Welcome to our platform.

## Pricing Plans

### Pro Plan
The Pro plan costs $20 per month and includes unlimited messages.

### Enterprise Plan
The Enterprise plan has custom pricing with dedicated support.
"""
    chunks = chunk_text(markdown)
    assert len(chunks) >= 2
    # Verify section hierarchy is embedded in chunk
    assert any("Pricing Plans > Pro Plan" in c for c in chunks)
    assert any("Pricing Plans > Enterprise Plan" in c for c in chunks)


def test_default_reranker_boosts_exact_match():
    c1 = KnowledgeChunk(id="c1", content="General information about services and support.")
    c2 = KnowledgeChunk(id="c2", content="Pricing: The Pro plan is $20 per month.")
    c3 = KnowledgeChunk(id="c3", content="Contact us at info@example.com for inquiries.")

    reranker = DefaultReranker()
    # Query for pricing should rank c2 at the top
    reranked = reranker.rerank("pro plan pricing", [c1, c2, c3])
    assert reranked[0].id == "c2"


def test_query_rewriting_with_history(chatbot):
    class DummyEngine:
        _rewrite_query = ChatEngine._rewrite_query

    engine = DummyEngine()
    history = [
        {"role": "user", "content": "What are your opening hours?"},
        {"role": "assistant", "content": "We are open Monday to Friday 9am to 6pm."},
    ]

    # Follow-up with pronoun or query cue should pull in previous user question context
    rewritten = engine._rewrite_query("what about on weekends?", history)
    assert "opening hours" in rewritten
    assert "weekends" in rewritten

    rewritten_pronoun = engine._rewrite_query("how much is it?", history)
    assert "opening hours" in rewritten_pronoun


    # Independent standalone question should stay unchanged
    standalone = engine._rewrite_query("where is your physical office located in town?", history)
    assert standalone == "where is your physical office located in town?"
