"""Golden-question RAG evaluation script runnable in CI against the offline mock provider.

Usage:
    python -m scripts.eval_rag
    python -m scripts.eval_rag --min-hit-rate 0.8 --min-answer-rate 0.8
"""

import argparse
import json
import os
import sys
import tempfile
from pathlib import Path

# Ensure offline SQLite + MockProvider + HashEmbedder only when executed as CLI script
if __name__ == "__main__":
    if "DATABASE_URL" not in os.environ:
        _tmp = tempfile.mkdtemp()
        os.environ["DATABASE_URL"] = f"sqlite:///{os.path.join(_tmp, 'eval.db')}"
    os.environ.setdefault("DEFAULT_LLM_PROVIDER", "mock")
    os.environ.setdefault("EMBEDDING_PROVIDER", "hash")
    os.environ.setdefault("REDIS_URL", "")

from sqlalchemy import create_engine  # noqa: E402
from sqlalchemy.orm import sessionmaker  # noqa: E402

from app.ai.engine import ChatEngine  # noqa: E402
from app.ai.knowledge import add_document, get_retriever  # noqa: E402
from app.models import Base, Chatbot, Conversation, Tenant  # noqa: E402

DEFAULT_DOCS = [
    {
        "title": "Opening Hours",
        "content": "Our support team and store are open Monday to Friday from 9am to 6pm EST. Closed on weekends.",
    },
    {
        "title": "Pricing",
        "content": "Starter websites begin at $999. E-commerce stores start at $2,499 with 3 months of free support.",
    },
    {
        "title": "Shipping & Returns",
        "content": "We ship worldwide in 3 to 5 business days. Returns are accepted within 30 days for a full refund.",
    },
]

DEFAULT_CASES = [
    {"question": "What are your opening hours?", "expected_source": "Opening Hours", "expected_contains": "9am to 6pm"},
    {"question": "How much does a starter website cost?", "expected_source": "Pricing", "expected_contains": "$999"},
    {"question": "Do you ship worldwide and what is your return policy?", "expected_source": "Shipping & Returns", "expected_contains": "30 days"},
]


def run_evaluation(cases: list[dict], docs: list[dict]) -> dict:
    db_file = os.path.join(tempfile.mkdtemp(), "eval_run.db")
    engine = create_engine(f"sqlite:///{db_file}", connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine)
    LocalSession = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)

    hits = 0
    answer_matches = 0
    details = []

    with LocalSession() as db:
        tenant = Tenant(name="Eval Corp")
        db.add(tenant)
        db.flush()
        bot = Chatbot(tenant_id=tenant.id, name="Eval Bot", llm_provider="mock")
        db.add(bot)
        db.commit()

        for d in docs:
            add_document(db, bot.id, d["title"], d["content"])

        retriever = get_retriever()
        for idx, case in enumerate(cases):
            question = case["question"]
            expected_src = case["expected_source"]
            expected_sub = case["expected_contains"]

            chunks = retriever.retrieve(db, bot.id, question, k=4)
            retrieved_titles = [c.document.title for c in chunks]
            hit = expected_src in retrieved_titles
            if hit:
                hits += 1

            conv = Conversation(chatbot_id=bot.id, visitor_id=f"eval-{idx}")
            db.add(conv)
            db.commit()

            reply = ""
            for event in ChatEngine(db, bot, conv).stream_reply(question):
                if event["type"] == "delta":
                    reply += event["text"]

            matched = expected_sub.lower() in reply.lower()
            if matched:
                answer_matches += 1

            details.append(
                {
                    "question": question,
                    "hit": hit,
                    "retrieved": retrieved_titles,
                    "answer_matched": matched,
                }
            )

    total = max(1, len(cases))
    return {
        "total": len(cases),
        "hit_rate": round(hits / total, 4),
        "answer_rate": round(answer_matches / total, 4),
        "details": details,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Evaluate RAG retrieval hit rate and answer accuracy.")
    parser.add_argument("--dataset", type=str, default="", help="Optional JSON file with {docs: [...], cases: [...]}")
    parser.add_argument("--min-hit-rate", type=float, default=0.8)
    parser.add_argument("--min-answer-rate", type=float, default=0.8)
    args = parser.parse_args()

    docs, cases = DEFAULT_DOCS, DEFAULT_CASES
    if args.dataset:
        data = json.loads(Path(args.dataset).read_text(encoding="utf-8"))
        docs = data.get("docs", DEFAULT_DOCS)
        cases = data.get("cases", DEFAULT_CASES)

    report = run_evaluation(cases, docs)
    print(json.dumps(report, indent=2))
    if report["hit_rate"] < args.min_hit_rate or report["answer_rate"] < args.min_answer_rate:
        print(
            f"Evaluation failed thresholds: hit_rate={report['hit_rate']} (min {args.min_hit_rate}), "
            f"answer_rate={report['answer_rate']} (min {args.min_answer_rate})",
            file=sys.stderr,
        )
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
