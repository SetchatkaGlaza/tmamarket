"""Полнотекстовый поиск с русской морфологией.

PostgreSQL: to_tsvector('russian', …) + GIN-индекс, ранжирование ts_rank.
SQLite: FTS5 по основам слов (стеммер Snowball, тот же алгоритм, что у словаря russian в PostgreSQL),
ранжирование bm25. «пледы», «пледом», «плед» находят одно и то же в обеих базах.
"""
from __future__ import annotations

import re

import snowballstemmer
from sqlalchemy import Float, Integer, func, literal_column, text
from sqlalchemy.ext.asyncio import AsyncSession

_stemmer = snowballstemmer.stemmer("russian")
_en = snowballstemmer.stemmer("english")
WORD = re.compile(r"[a-zа-я0-9]+")
STOP = {"и", "в", "во", "на", "с", "со", "для", "по", "из", "от", "до", "к", "у", "о", "а", "или", "не", "за", "без"}


def tokens(s: str) -> list[str]:
    s = (s or "").lower().replace("ё", "е")
    out = []
    for w in WORD.findall(s):
        if w in STOP:
            continue
        if re.fullmatch(r"[a-z]+", w):
            out.append(_en.stemWord(w))
        elif w.isdigit():
            out.append(w)
        else:
            out.append(_stemmer.stemWord(w))
    return out


def stem_text(*parts: str) -> str:
    return " ".join(tokens(" ".join(p or "" for p in parts)))


def ddl(dialect: str) -> list[str]:
    if dialect == "postgresql":
        return ["CREATE INDEX IF NOT EXISTS ix_listings_tsv ON listings USING GIN "
                "(to_tsvector('russian', title || ' ' || description))"]
    return ["CREATE VIRTUAL TABLE IF NOT EXISTS listings_fts USING fts5(body, tokenize='unicode61')"]


async def index_listing(s: AsyncSession, listing) -> None:
    """SQLite: обновить строку FTS5. В PostgreSQL индекс по выражению обновляется сам."""
    listing.search_text = stem_text(listing.title, listing.description)
    if s.bind.dialect.name == "postgresql":
        return
    await s.execute(text("DELETE FROM listings_fts WHERE rowid = :id"), {"id": listing.id})
    await s.execute(text("INSERT INTO listings_fts(rowid, body) VALUES (:id, :b)"),
                    {"id": listing.id, "b": listing.search_text})


def fts_query(q: str) -> str:
    """Запрос FTS5: каждая основа как префикс, все слова обязательны."""
    toks = tokens(q)[:8]
    return " AND ".join(f'"{t}"*' for t in toks)


def raw_words(q: str) -> list[str]:
    s = (q or "").lower().replace("ё", "е")
    return [w for w in WORD.findall(s) if w not in STOP][:8]


def apply(stmt, Listing, q: str, dialect: str):
    """Добавляет к select(Listing) фильтр поиска и возвращает (stmt, rank_expr)."""
    if not tokens(q):
        return stmt, None
    if dialect == "postgresql":
        # выражение совпадает с индексом ix_listings_tsv (без параметров) — планировщик берёт GIN
        tsv = literal_column("to_tsvector('russian', listings.title || ' ' || listings.description)")
        # слова отдаём как есть: PostgreSQL сам приведёт их к основе; «:*» — поиск по префиксу
        tsq = func.to_tsquery("russian", " & ".join(f"{w}:*" for w in raw_words(q)))
        return stmt.where(tsv.op("@@")(tsq)), func.ts_rank(tsv, tsq)
    fts = (text("SELECT rowid AS rid, -bm25(listings_fts) AS rank FROM listings_fts WHERE listings_fts MATCH :fq")
           .bindparams(fq=fts_query(q)).columns(rid=Integer, rank=Float).subquery("fts"))
    return stmt.join(fts, fts.c.rid == Listing.id), fts.c.rank
