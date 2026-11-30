"""Retrieval: deterministic hashing embedder + pgvector / in-memory vector stores."""
import hashlib
import math
import re
from typing import Protocol
from sqlalchemy import text
from sqlalchemy.engine import Engine

TOKEN = re.compile(r"[a-z0-9]+")


def embed(text_: str, dim: int = 256) -> list[float]:
    """Hashing-trick bag-of-words embedding (swap for a real model in production)."""
    vec = [0.0] * dim
    for tok in TOKEN.findall(text_.lower()):
        h = int.from_bytes(hashlib.md5(tok.encode()).digest()[:4], "big")
        vec[h % dim] += 1.0 if (h >> 31) & 1 else -1.0
    norm = math.sqrt(sum(v * v for v in vec)) or 1.0
    return [v / norm for v in vec]


class VectorStore(Protocol):
    def add(self, tenant_id: str, content: str) -> None: ...
    def search(self, tenant_id: str, query: str, k: int = 3) -> list[str]: ...


class InMemoryVectorStore:
    def __init__(self, dim: int = 256):
        self.dim, self.rows = dim, []

    def add(self, tenant_id: str, content: str) -> None:
        self.rows.append((tenant_id, content, embed(content, self.dim)))

    def search(self, tenant_id: str, query: str, k: int = 3) -> list[str]:
        q = embed(query, self.dim)
        scored = [(sum(a * b for a, b in zip(q, v)), c) for t, c, v in self.rows if t == tenant_id]
        return [c for s, c in sorted(scored, reverse=True)[:k] if s > 0.05]


class PgVectorStore:
    """PostgreSQL + pgvector. Cosine distance via the `<=>` operator, tenant-scoped."""

    def __init__(self, engine: Engine, dim: int = 256):
        self.engine, self.dim = engine, dim
        with engine.begin() as conn:
            conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
            conn.execute(text(
                f"CREATE TABLE IF NOT EXISTS doc_chunks (id SERIAL PRIMARY KEY, tenant_id TEXT NOT NULL, "
                f"content TEXT NOT NULL, embedding vector({dim}) NOT NULL)"))
            conn.execute(text("CREATE INDEX IF NOT EXISTS doc_chunks_tenant ON doc_chunks (tenant_id)"))

    @staticmethod
    def _lit(vec: list[float]) -> str:
        return "[" + ",".join(f"{v:.6f}" for v in vec) + "]"

    def add(self, tenant_id: str, content: str) -> None:
        with self.engine.begin() as conn:
            conn.execute(text("INSERT INTO doc_chunks (tenant_id, content, embedding) "
                              "VALUES (:t, :c, CAST(:e AS vector))"),
                         {"t": tenant_id, "c": content, "e": self._lit(embed(content, self.dim))})

    def search(self, tenant_id: str, query: str, k: int = 3) -> list[str]:
        with self.engine.connect() as conn:
            rows = conn.execute(text(
                "SELECT content FROM doc_chunks WHERE tenant_id = :t "
                "ORDER BY embedding <=> CAST(:q AS vector) LIMIT :k"),
                {"t": tenant_id, "q": self._lit(embed(query, self.dim)), "k": k}).all()
        return [r[0] for r in rows]


def build_store(engine: Engine, dim: int) -> VectorStore:
    if engine.dialect.name == "postgresql":
        return PgVectorStore(engine, dim)
    return InMemoryVectorStore(dim)
