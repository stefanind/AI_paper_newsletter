import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from config import CONFIG


DB_PATH = Path(CONFIG["database_path"])
USE_POSTGRES = bool(CONFIG["database_url"])


SQLITE_SCHEMA = """
CREATE TABLE IF NOT EXISTS papers (
    paper_id                TEXT PRIMARY KEY,
    source                  TEXT NOT NULL DEFAULT 'arxiv',
    title                   TEXT NOT NULL,
    abstract                TEXT,
    authors                 TEXT,
    published_date          TEXT,
    url                     TEXT,
    pdf_url                 TEXT,
    categories              TEXT,
    keyword_score           REAL DEFAULT 0,
    claude_rank             INTEGER,
    summary_short           TEXT,
    summary_deep            TEXT,
    actionability           TEXT,
    why_matched             TEXT,
    groundbreaking          INTEGER DEFAULT 0,
    groundbreaking_reason   TEXT,
    fetched_at              TEXT NOT NULL,
    featured_week           TEXT
);

CREATE TABLE IF NOT EXISTS newsletter_runs (
    id                      INTEGER PRIMARY KEY AUTOINCREMENT,
    week                    TEXT NOT NULL,
    issue_label             TEXT,
    ran_at                  TEXT NOT NULL,
    papers_fetched          INTEGER,
    papers_featured         INTEGER,
    subscribers             INTEGER,
    linkedin_post           TEXT,
    html_path               TEXT
);

CREATE TABLE IF NOT EXISTS subscribers (
    email                   TEXT PRIMARY KEY,
    name                    TEXT,
    added_at                TEXT NOT NULL
);
"""


POSTGRES_SCHEMA = [
    """
    CREATE TABLE IF NOT EXISTS papers (
        paper_id                TEXT PRIMARY KEY,
        source                  TEXT NOT NULL DEFAULT 'arxiv',
        title                   TEXT NOT NULL,
        abstract                TEXT,
        authors                 TEXT,
        published_date          TEXT,
        url                     TEXT,
        pdf_url                 TEXT,
        categories              TEXT,
        keyword_score           DOUBLE PRECISION DEFAULT 0,
        claude_rank             INTEGER,
        summary_short           TEXT,
        summary_deep            TEXT,
        actionability           TEXT,
        why_matched             TEXT,
        groundbreaking          INTEGER DEFAULT 0,
        groundbreaking_reason   TEXT,
        fetched_at              TEXT NOT NULL,
        featured_week           TEXT
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS newsletter_runs (
        id                      SERIAL PRIMARY KEY,
        week                    TEXT NOT NULL,
        issue_label             TEXT,
        ran_at                  TEXT NOT NULL,
        papers_fetched          INTEGER,
        papers_featured         INTEGER,
        subscribers             INTEGER,
        linkedin_post           TEXT,
        html_path               TEXT
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS subscribers (
        email                   TEXT PRIMARY KEY,
        name                    TEXT,
        added_at                TEXT NOT NULL
    )
    """,
]


def _utcnow() -> str:
    return datetime.now(timezone.utc).isoformat()


def get_conn():
    if USE_POSTGRES:
        try:
            import psycopg
            from psycopg.rows import dict_row
        except ImportError as exc:
            raise RuntimeError("Install `psycopg[binary]` to use DATABASE_URL/Postgres.") from exc

        return psycopg.connect(CONFIG["database_url"], row_factory=dict_row)

    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def _table_columns(conn, table_name: str) -> set[str]:
    if USE_POSTGRES:
        rows = conn.execute(
            """
            SELECT column_name
            FROM information_schema.columns
            WHERE table_name = %s
            """,
            (table_name,),
        ).fetchall()
        return {row["column_name"] for row in rows}

    rows = conn.execute(f"PRAGMA table_info({table_name})").fetchall()
    return {row["name"] for row in rows}


def _ensure_column(conn, table_name: str, column_name: str, definition: str) -> None:
    if column_name not in _table_columns(conn, table_name):
        conn.execute(f"ALTER TABLE {table_name} ADD COLUMN {column_name} {definition}")


def init_db() -> None:
    with get_conn() as conn:
        if USE_POSTGRES:
            for statement in POSTGRES_SCHEMA:
                conn.execute(statement)
        else:
            conn.executescript(SQLITE_SCHEMA)

        _ensure_column(conn, "papers", "groundbreaking", "INTEGER DEFAULT 0")
        _ensure_column(conn, "papers", "groundbreaking_reason", "TEXT")
        _ensure_column(conn, "newsletter_runs", "issue_label", "TEXT")

    print(f"Database ready ({'Postgres' if USE_POSTGRES else 'SQLite'})")


def already_seen(paper_id: str) -> bool:
    placeholder = "%s" if USE_POSTGRES else "?"
    with get_conn() as conn:
        row = conn.execute(f"SELECT 1 FROM papers WHERE paper_id = {placeholder}", (paper_id,)).fetchone()
    return row is not None


def insert_papers(papers: list[dict]) -> int:
    now = _utcnow()
    new_count = 0

    with get_conn() as conn:
        candidate_ids = [paper["id"] for paper in papers]
        existing_ids: set[str] = set()
        if candidate_ids:
            if USE_POSTGRES:
                rows = conn.execute(
                    "SELECT paper_id FROM papers WHERE paper_id = ANY(%s)",
                    (candidate_ids,),
                ).fetchall()
            else:
                placeholders = ",".join("?" for _ in candidate_ids)
                rows = conn.execute(
                    f"SELECT paper_id FROM papers WHERE paper_id IN ({placeholders})",
                    candidate_ids,
                ).fetchall()
            existing_ids = {row["paper_id"] for row in rows}

        for paper in papers:
            if paper["id"] in existing_ids:
                continue

            if USE_POSTGRES:
                conn.execute(
                    """
                    INSERT INTO papers
                        (paper_id, title, abstract, authors, published_date,
                         url, pdf_url, categories, keyword_score, fetched_at)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                    """,
                    (
                        paper["id"],
                        paper["title"],
                        paper["abstract"],
                        json.dumps(paper.get("authors", [])),
                        paper["published_date"],
                        paper["url"],
                        paper.get("pdf_url", ""),
                        json.dumps(paper.get("categories", [])),
                        paper.get("keyword_score", 0),
                        now,
                    ),
                )
            else:
                conn.execute(
                    """
                    INSERT INTO papers
                        (paper_id, title, abstract, authors, published_date,
                         url, pdf_url, categories, keyword_score, fetched_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        paper["id"],
                        paper["title"],
                        paper["abstract"],
                        json.dumps(paper.get("authors", [])),
                        paper["published_date"],
                        paper["url"],
                        paper.get("pdf_url", ""),
                        json.dumps(paper.get("categories", [])),
                        paper.get("keyword_score", 0),
                        now,
                    ),
                )
            new_count += 1

    print(f"  -> {new_count} new papers stored ({len(papers) - new_count} already seen)")
    return new_count


def get_unfeatured_papers(limit: int) -> list[dict]:
    placeholder = "%s" if USE_POSTGRES else "?"
    with get_conn() as conn:
        rows = conn.execute(
            f"""
            SELECT *
            FROM papers
            WHERE featured_week IS NULL
            ORDER BY keyword_score DESC, published_date DESC
            LIMIT {placeholder}
            """,
            (limit,),
        ).fetchall()
    return [dict(row) for row in rows]


def mark_featured(paper_ids: list[str], issue_key: str) -> None:
    if not paper_ids:
        return

    query = (
        "UPDATE papers SET featured_week = %s, claude_rank = %s WHERE paper_id = %s"
        if USE_POSTGRES
        else "UPDATE papers SET featured_week = ?, claude_rank = ? WHERE paper_id = ?"
    )
    params = [(issue_key, rank, paper_id) for rank, paper_id in enumerate(paper_ids, start=1)]

    with get_conn() as conn:
        conn.executemany(query, params)


def update_summaries(
    paper_id: str,
    short: str,
    deep: str | None,
    actionability: str,
    why_matched: str,
    rank: int,
    groundbreaking: bool = False,
    groundbreaking_reason: str = "",
) -> None:
    query = (
        """
        UPDATE papers
        SET summary_short = %s,
            summary_deep = %s,
            actionability = %s,
            why_matched = %s,
            claude_rank = %s,
            groundbreaking = %s,
            groundbreaking_reason = %s
        WHERE paper_id = %s
        """
        if USE_POSTGRES
        else """
        UPDATE papers
        SET summary_short = ?,
            summary_deep = ?,
            actionability = ?,
            why_matched = ?,
            claude_rank = ?,
            groundbreaking = ?,
            groundbreaking_reason = ?
        WHERE paper_id = ?
        """
    )

    with get_conn() as conn:
        conn.execute(
            query,
            (
                short,
                deep,
                actionability,
                why_matched,
                rank,
                int(groundbreaking),
                groundbreaking_reason,
                paper_id,
            ),
        )


def get_subscribers() -> list[dict]:
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT email, name, added_at FROM subscribers ORDER BY added_at ASC"
        ).fetchall()
    return [dict(row) for row in rows]


def add_subscriber(email: str, name: str = "") -> None:
    normalized_email = email.strip().lower()
    normalized_name = name.strip()

    with get_conn() as conn:
        if USE_POSTGRES:
            conn.execute(
                """
                INSERT INTO subscribers (email, name, added_at)
                VALUES (%s, %s, %s)
                ON CONFLICT (email) DO NOTHING
                """,
                (normalized_email, normalized_name, _utcnow()),
            )
        else:
            conn.execute(
                "INSERT OR IGNORE INTO subscribers (email, name, added_at) VALUES (?, ?, ?)",
                (normalized_email, normalized_name, _utcnow()),
            )
    print(f"Subscribed: {normalized_email}")


def remove_subscriber(email: str) -> None:
    query = "DELETE FROM subscribers WHERE email = %s" if USE_POSTGRES else "DELETE FROM subscribers WHERE email = ?"
    normalized_email = email.strip().lower()
    with get_conn() as conn:
        conn.execute(query, (normalized_email,))
    print(f"Removed subscriber: {normalized_email}")


def log_run(
    issue_key: str,
    issue_label: str,
    papers_fetched: int,
    papers_featured: int,
    subscribers: int,
    linkedin_post: str,
    html_path: str,
) -> None:
    query = (
        """
        INSERT INTO newsletter_runs
            (week, issue_label, ran_at, papers_fetched, papers_featured, subscribers, linkedin_post, html_path)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
        """
        if USE_POSTGRES
        else """
        INSERT INTO newsletter_runs
            (week, issue_label, ran_at, papers_fetched, papers_featured, subscribers, linkedin_post, html_path)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """
    )

    with get_conn() as conn:
        conn.execute(
            query,
            (
                issue_key,
                issue_label,
                _utcnow(),
                papers_fetched,
                papers_featured,
                subscribers,
                linkedin_post,
                html_path,
            ),
        )
