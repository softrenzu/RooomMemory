from __future__ import annotations

import math
import re
import sqlite3
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Iterable

TOKEN_RE = re.compile(r"[A-Za-z0-9_]+|[\u3040-\u30ff\u3400-\u9fff]+")


def now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def tokens(text: str) -> set[str]:
    return {x.lower() for x in TOKEN_RE.findall(text) if len(x) > 1}


@dataclass(frozen=True, slots=True)
class Memory:
    id: int
    tenant: str
    subject: str
    content: str
    kind: str
    importance: float
    created_at: str


class MemoryStore:
    def __init__(self, path: str | Path):
        self.db = sqlite3.connect(Path(path), check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.executescript('''
        CREATE TABLE IF NOT EXISTS memory(
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          tenant TEXT NOT NULL, subject TEXT NOT NULL, content TEXT NOT NULL,
          kind TEXT NOT NULL, importance REAL NOT NULL, created_at TEXT NOT NULL,
          expires_at TEXT, deleted_at TEXT
        );
        CREATE INDEX IF NOT EXISTS idx_memory_tenant ON memory(tenant, deleted_at, id DESC);
        ''')
        self.db.commit()

    def add(self, tenant: str, subject: str, content: str, *, kind: str = "fact", importance: float = .5, ttl_days: int | None = None) -> Memory:
        if kind not in {"fact", "preference", "decision", "procedure", "lesson"}:
            raise ValueError("invalid kind")
        if not tenant.strip() or not subject.strip() or not content.strip():
            raise ValueError("tenant, subject and content are required")
        expires = None if ttl_days is None else (datetime.now(UTC) + timedelta(days=max(1, ttl_days))).isoformat(timespec="seconds")
        created = now()
        cur = self.db.execute(
            "INSERT INTO memory(tenant,subject,content,kind,importance,created_at,expires_at) VALUES(?,?,?,?,?,?,?)",
            (tenant, subject[:200], content[:12000], kind, max(0.0, min(1.0, importance)), created, expires),
        )
        self.db.commit()
        return self.get(tenant, cur.lastrowid)

    def get(self, tenant: str, memory_id: int) -> Memory:
        row = self.db.execute("SELECT * FROM memory WHERE tenant=? AND id=? AND deleted_at IS NULL", (tenant, memory_id)).fetchone()
        if row is None:
            raise KeyError(memory_id)
        return Memory(row['id'], row['tenant'], row['subject'], row['content'], row['kind'], row['importance'], row['created_at'])

    def search(self, tenant: str, query: str, limit: int = 8) -> list[Memory]:
        q = tokens(query)
        rows = self.db.execute(
            "SELECT * FROM memory WHERE tenant=? AND deleted_at IS NULL AND (expires_at IS NULL OR expires_at>?) ORDER BY id DESC LIMIT 2000",
            (tenant, now()),
        ).fetchall()
        ranked = []
        for row in rows:
            t = tokens(row['subject'] + ' ' + row['content'])
            overlap = len(q & t) / max(1, len(q))
            age = max(0, (datetime.now(UTC) - datetime.fromisoformat(row['created_at'])).days)
            recency = 1 / (1 + math.log1p(age))
            score = overlap * .75 + float(row['importance']) * .15 + recency * .10
            if score > .05:
                ranked.append((score, row))
        ranked.sort(key=lambda x: x[0], reverse=True)
        return [Memory(r['id'], r['tenant'], r['subject'], r['content'], r['kind'], r['importance'], r['created_at']) for _, r in ranked[:limit]]

    def forget(self, tenant: str, memory_id: int) -> None:
        cur = self.db.execute("UPDATE memory SET deleted_at=? WHERE tenant=? AND id=? AND deleted_at IS NULL", (now(), tenant, memory_id))
        self.db.commit()
        if cur.rowcount != 1:
            raise KeyError(memory_id)

    def purge_expired(self) -> int:
        cur = self.db.execute("UPDATE memory SET deleted_at=? WHERE deleted_at IS NULL AND expires_at IS NOT NULL AND expires_at<=?", (now(), now()))
        self.db.commit()
        return cur.rowcount
