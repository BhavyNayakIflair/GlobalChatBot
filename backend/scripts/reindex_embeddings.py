"""Embed knowledge chunks that have no vector yet, or one from a different embedding model.

Run after enabling pgvector on an existing database, after changing EMBEDDING_MODEL / provider,
or after embedding failures during upload. Safe to run repeatedly.

    python -m scripts.reindex_embeddings [--chatbot-id ID] [--batch 200]
"""

import argparse
import sys

from app.ai.embeddings import get_embedder
from app.ai.knowledge import chunks_needing_embedding, embed_chunks
from app.core.database import SessionLocal


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--chatbot-id", help="only this chatbot")
    parser.add_argument("--batch", type=int, default=200, help="chunks per commit")
    args = parser.parse_args()

    embedder = get_embedder()
    if not embedder:
        sys.exit("EMBEDDING_PROVIDER=none: nothing to do.")

    with SessionLocal() as db:
        chunks = chunks_needing_embedding(db, embedder, args.chatbot_id)
        print(f"{len(chunks)} chunks to embed with {embedder.name}")
        done = 0
        for start in range(0, len(chunks), args.batch):
            batch = chunks[start : start + args.batch]
            if not embed_chunks(batch, embedder):
                db.rollback()
                sys.exit(f"Embedding failed after {done} chunks (see log above).")
            db.commit()
            done += len(batch)
            print(f"  {done}/{len(chunks)}")
    print("Done.")


if __name__ == "__main__":
    main()
