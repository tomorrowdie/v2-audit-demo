"""
Unified Vault Database — Encrypted credential storage with SQLite.

Handles all CRUD for:
  - unified_credentials (encrypted API keys)
  - projects (V6/V7 legacy pair-based projects)
  - documents (V8 library — single-file entities)
  - comparisons (V8 lightweight A-vs-B comparison records)
  - usage_log (V8 cost ledger — every API call)

Uses Fernet (AES-128-CBC + HMAC-SHA256) for credential payload encryption.
Auto-generates TOKEN_ENC_KEY if missing from environment.
"""
import json
import os
import sqlite3
from datetime import datetime
from cryptography.fernet import Fernet
from dotenv import load_dotenv, set_key

load_dotenv()

# ---------------------------------------------------------------------------
# Fernet key bootstrap
# ---------------------------------------------------------------------------
_ENV_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", ".env")


def _get_or_create_fernet_key() -> bytes:
    """Return the Fernet key from env, or generate + persist one."""
    raw = os.environ.get("TOKEN_ENC_KEY", "")
    if raw:
        return raw.encode()
    new_key = Fernet.generate_key()
    os.environ["TOKEN_ENC_KEY"] = new_key.decode()
    # Persist to .env so it survives restarts
    env_path = os.path.normpath(_ENV_FILE)
    os.makedirs(os.path.dirname(env_path), exist_ok=True)
    if not os.path.isfile(env_path):
        open(env_path, "a").close()
    set_key(env_path, "TOKEN_ENC_KEY", new_key.decode())
    return new_key


# ---------------------------------------------------------------------------
# VaultDatabase
# ---------------------------------------------------------------------------
class VaultDatabase:
    """SQLite-backed encrypted credential store."""

    def __init__(self, db_path: str = "vault.db"):
        self.db_path = db_path
        self._fernet = Fernet(_get_or_create_fernet_key())
        self._init_db()

    # -- bootstrap ----------------------------------------------------------

    def _init_db(self):
        with self._connect() as conn:
            conn.execute("PRAGMA journal_mode=WAL;")
            conn.execute("""
                CREATE TABLE IF NOT EXISTS unified_credentials (
                    id               INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id          TEXT    NOT NULL,
                    provider         TEXT    NOT NULL,
                    credential_type  TEXT    NOT NULL,
                    encrypted_payload TEXT   NOT NULL,
                    metadata         TEXT,
                    is_active        BOOLEAN NOT NULL DEFAULT 1,
                    updated_at       TEXT    DEFAULT (datetime('now')),
                    UNIQUE(user_id, provider, credential_type)
                );
            """)
            conn.execute("""
                CREATE TABLE IF NOT EXISTS projects (
                    id              TEXT PRIMARY KEY,
                    name            TEXT NOT NULL,
                    user_id         TEXT NOT NULL,
                    doc1_filename   TEXT,
                    doc1_hash       TEXT,
                    doc2_filename   TEXT,
                    doc2_hash       TEXT,
                    created_at      TEXT DEFAULT (datetime('now')),
                    status          TEXT DEFAULT 'processing',
                    disk_path       TEXT NOT NULL
                );
            """)
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_projects_hashes "
                "ON projects(doc1_hash, doc2_hash);"
            )

            # ------------------------------------------------------------------
            # V8: Document Library — single-file entities (replaces "pairs")
            # ------------------------------------------------------------------
            conn.execute("""
                CREATE TABLE IF NOT EXISTS documents (
                    id              TEXT PRIMARY KEY,
                    client_id       TEXT NOT NULL,
                    file_hash       TEXT NOT NULL,

                    display_name    TEXT NOT NULL,
                    original_name   TEXT NOT NULL,
                    file_size       INTEGER DEFAULT 0,
                    page_count      INTEGER DEFAULT 0,
                    doc_type        TEXT DEFAULT 'unknown',

                    -- JSON blob tracking which artifacts exist on disk.
                    -- e.g. {"text": true, "embeddings": true,
                    --        "pages_rendered": 42, "tables_extracted": 5}
                    capabilities    TEXT NOT NULL DEFAULT '{}',

                    disk_path       TEXT NOT NULL,
                    status          TEXT NOT NULL DEFAULT 'uploading',

                    created_at      TEXT DEFAULT (datetime('now')),
                    updated_at      TEXT DEFAULT (datetime('now'))
                );
            """)
            conn.execute(
                "CREATE UNIQUE INDEX IF NOT EXISTS idx_documents_client_hash "
                "ON documents(client_id, file_hash);"
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_documents_client "
                "ON documents(client_id);"
            )

            # ------------------------------------------------------------------
            # V8: Comparisons — lightweight record linking two library docs
            # ------------------------------------------------------------------
            conn.execute("""
                CREATE TABLE IF NOT EXISTS comparisons (
                    id              TEXT PRIMARY KEY,
                    client_id       TEXT NOT NULL,
                    doc_a_id        TEXT NOT NULL,
                    doc_b_id        TEXT NOT NULL,
                    comparison_type TEXT NOT NULL DEFAULT 'visual',
                    status          TEXT NOT NULL DEFAULT 'pending',
                    results_path    TEXT,
                    created_at      TEXT DEFAULT (datetime('now'))
                );
            """)
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_comparisons_client "
                "ON comparisons(client_id);"
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_comparisons_docs "
                "ON comparisons(doc_a_id, doc_b_id);"
            )

            # ------------------------------------------------------------------
            # V8: Usage Log — persistent cost ledger (every API call)
            # ------------------------------------------------------------------
            conn.execute("""
                CREATE TABLE IF NOT EXISTS usage_log (
                    id              INTEGER PRIMARY KEY AUTOINCREMENT,
                    timestamp       TEXT DEFAULT (datetime('now')),
                    session_id      TEXT,
                    client_id       TEXT,
                    document_id     TEXT,
                    operation       TEXT NOT NULL,
                    model_provider  TEXT NOT NULL,
                    model_name      TEXT NOT NULL,
                    input_tokens    INTEGER NOT NULL DEFAULT 0,
                    output_tokens   INTEGER NOT NULL DEFAULT 0,
                    estimated_cost  REAL NOT NULL DEFAULT 0.0
                );
            """)
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_usage_timestamp "
                "ON usage_log(timestamp);"
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_usage_client "
                "ON usage_log(client_id);"
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_usage_model "
                "ON usage_log(model_provider, model_name);"
            )

            # ------------------------------------------------------------------
            # V9: Extracted Drafts — versioned human-in-the-loop edits
            # ------------------------------------------------------------------
            conn.execute("""
                CREATE TABLE IF NOT EXISTS extracted_drafts (
                    id              INTEGER PRIMARY KEY AUTOINCREMENT,
                    document_id     TEXT    NOT NULL,
                    page_number     INTEGER NOT NULL,
                    version_type    TEXT    NOT NULL
                                    CHECK(version_type IN ('ai_raw', 'human_edited')),
                    content_json    TEXT    NOT NULL,
                    notes           TEXT    DEFAULT '',
                    saved_at        TEXT    DEFAULT (datetime('now')),
                    saved_by        TEXT    DEFAULT 'dev_admin',
                    UNIQUE(document_id, page_number, version_type)
                        ON CONFLICT REPLACE
                );
            """)
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_drafts_doc "
                "ON extracted_drafts(document_id, page_number);"
            )

            conn.commit()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    # -- encryption helpers -------------------------------------------------

    def _encrypt(self, payload: dict) -> str:
        return self._fernet.encrypt(json.dumps(payload).encode()).decode()

    def _decrypt(self, token: str) -> dict:
        return json.loads(self._fernet.decrypt(token.encode()).decode())

    # -- CRUD ---------------------------------------------------------------

    def save_credential(
        self,
        user_id: str,
        provider: str,
        credential_type: str,
        payload: dict,
        metadata: dict | None = None,
    ) -> None:
        """Encrypt payload and upsert into unified_credentials."""
        enc = self._encrypt(payload)
        meta_json = json.dumps(metadata) if metadata else None
        now = datetime.utcnow().isoformat()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO unified_credentials
                    (user_id, provider, credential_type, encrypted_payload, metadata, updated_at)
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(user_id, provider, credential_type)
                DO UPDATE SET
                    encrypted_payload = excluded.encrypted_payload,
                    metadata          = excluded.metadata,
                    is_active         = 1,
                    updated_at        = excluded.updated_at
                """,
                (user_id, provider, credential_type, enc, meta_json, now),
            )
            conn.commit()

    def get_credential(
        self, user_id: str, provider: str, credential_type: str
    ) -> dict | None:
        """Fetch and decrypt a credential. Returns None if not found."""
        with self._connect() as conn:
            row = conn.execute(
                """
                SELECT encrypted_payload, metadata
                FROM unified_credentials
                WHERE user_id = ? AND provider = ? AND credential_type = ?
                  AND is_active = 1
                """,
                (user_id, provider, credential_type),
            ).fetchone()
        if not row:
            return None
        result = self._decrypt(row["encrypted_payload"])
        if row["metadata"]:
            result["_meta"] = json.loads(row["metadata"])
        return result

    def delete_credential(
        self, user_id: str, provider: str, credential_type: str
    ) -> None:
        """Soft-delete (deactivate) a credential."""
        with self._connect() as conn:
            conn.execute(
                """
                UPDATE unified_credentials SET is_active = 0, updated_at = datetime('now')
                WHERE user_id = ? AND provider = ? AND credential_type = ?
                """,
                (user_id, provider, credential_type),
            )
            conn.commit()

    def list_credentials(self, user_id: str) -> list[dict]:
        """List all active credentials for a user (provider + type only, no secrets)."""
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT provider, credential_type, metadata, updated_at
                FROM unified_credentials
                WHERE user_id = ? AND is_active = 1
                ORDER BY provider, credential_type
                """,
                (user_id,),
            ).fetchall()
        return [
            {
                "provider": r["provider"],
                "credential_type": r["credential_type"],
                "metadata": json.loads(r["metadata"]) if r["metadata"] else None,
                "updated_at": r["updated_at"],
            }
            for r in rows
        ]

    # -- Project CRUD -------------------------------------------------------

    def insert_project(self, project: dict) -> None:
        """Insert a new project record."""
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO projects
                    (id, name, user_id, doc1_filename, doc1_hash,
                     doc2_filename, doc2_hash, status, disk_path)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    project["id"], project["name"], project["user_id"],
                    project.get("doc1_filename"), project.get("doc1_hash"),
                    project.get("doc2_filename"), project.get("doc2_hash"),
                    project.get("status", "processing"), project["disk_path"],
                ),
            )
            conn.commit()

    def find_project_by_hashes(
        self, doc1_hash: str, doc2_hash: str
    ) -> dict | None:
        """Find a completed project matching both document hashes."""
        with self._connect() as conn:
            row = conn.execute(
                """
                SELECT * FROM projects
                WHERE doc1_hash = ? AND doc2_hash = ? AND status = 'complete'
                ORDER BY created_at DESC LIMIT 1
                """,
                (doc1_hash, doc2_hash),
            ).fetchone()
        if not row:
            return None
        return dict(row)

    def update_project_status(self, project_id: str, status: str) -> None:
        """Update a project's status."""
        with self._connect() as conn:
            conn.execute(
                "UPDATE projects SET status = ? WHERE id = ?",
                (status, project_id),
            )
            conn.commit()

    def list_projects(self, user_id: str, limit: int = 10) -> list[dict]:
        """List recent projects for a user."""
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT id, name, doc1_filename, doc2_filename,
                       created_at, status, disk_path
                FROM projects
                WHERE user_id = ? AND status = 'complete'
                ORDER BY created_at DESC LIMIT ?
                """,
                (user_id, limit),
            ).fetchall()
        return [dict(r) for r in rows]

    def delete_project(self, project_id: str) -> None:
        """Delete a project record."""
        with self._connect() as conn:
            conn.execute("DELETE FROM projects WHERE id = ?", (project_id,))
            conn.commit()

    def wipe_all(self, user_id: str) -> None:
        """Hard-delete ALL credentials for a user."""
        with self._connect() as conn:
            conn.execute(
                "DELETE FROM unified_credentials WHERE user_id = ?",
                (user_id,),
            )
            conn.commit()

    # -- V8: Document Library CRUD ------------------------------------------

    def insert_document(self, doc: dict) -> None:
        """Insert a new library document. Silently ignores duplicate hashes."""
        with self._connect() as conn:
            conn.execute(
                """
                INSERT OR IGNORE INTO documents
                    (id, client_id, file_hash, display_name, original_name,
                     file_size, page_count, doc_type, capabilities, disk_path, status)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    doc["id"], doc["client_id"], doc["file_hash"],
                    doc["display_name"], doc["original_name"],
                    doc.get("file_size", 0), doc.get("page_count", 0),
                    doc.get("doc_type", "unknown"),
                    json.dumps(doc.get("capabilities", {})),
                    doc["disk_path"], doc.get("status", "processing"),
                ),
            )
            conn.commit()

    def get_document(self, doc_id: str) -> dict | None:
        """Fetch a single document by ID."""
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM documents WHERE id = ?", (doc_id,)
            ).fetchone()
        if not row:
            return None
        d = dict(row)
        d["capabilities"] = json.loads(d["capabilities"] or "{}")
        return d

    def get_document_by_hash(self, client_id: str, file_hash: str) -> dict | None:
        """Find an existing library document by content hash (dedup check)."""
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM documents WHERE client_id = ? AND file_hash = ?",
                (client_id, file_hash),
            ).fetchone()
        if not row:
            return None
        d = dict(row)
        d["capabilities"] = json.loads(d["capabilities"] or "{}")
        return d

    def list_documents(self, client_id: str, limit: int = 100) -> list[dict]:
        """List all non-errored library documents for a client, newest first."""
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT id, display_name, original_name, page_count,
                       doc_type, capabilities, status, created_at, disk_path
                FROM documents
                WHERE client_id = ? AND status != 'error'
                ORDER BY created_at DESC LIMIT ?
                """,
                (client_id, limit),
            ).fetchall()
        result = []
        for r in rows:
            d = dict(r)
            d["capabilities"] = json.loads(d["capabilities"] or "{}")
            result.append(d)
        return result

    def update_document(self, doc_id: str, updates: dict) -> None:
        """Patch arbitrary columns on a document row (status, capabilities, page_count, etc.)."""
        if not updates:
            return
        if "capabilities" in updates and isinstance(updates["capabilities"], dict):
            updates["capabilities"] = json.dumps(updates["capabilities"])
        updates["updated_at"] = datetime.utcnow().isoformat()
        set_clause = ", ".join(f"{k} = ?" for k in updates)
        values = list(updates.values()) + [doc_id]
        with self._connect() as conn:
            conn.execute(
                f"UPDATE documents SET {set_clause} WHERE id = ?", values
            )
            conn.commit()

    def delete_document(self, doc_id: str) -> None:
        """Hard-delete a document record (caller must also remove disk files)."""
        with self._connect() as conn:
            conn.execute("DELETE FROM documents WHERE id = ?", (doc_id,))
            conn.commit()

    # -- V8: Comparisons CRUD -----------------------------------------------

    def insert_comparison(self, comp: dict) -> None:
        """Record a new A-vs-B comparison."""
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO comparisons
                    (id, client_id, doc_a_id, doc_b_id, comparison_type, status, results_path)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    comp["id"], comp["client_id"],
                    comp["doc_a_id"], comp["doc_b_id"],
                    comp.get("comparison_type", "visual"),
                    comp.get("status", "pending"),
                    comp.get("results_path"),
                ),
            )
            conn.commit()

    def list_comparisons(self, client_id: str, limit: int = 20) -> list[dict]:
        """List recent comparisons for a client."""
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT c.id, c.comparison_type, c.status, c.created_at,
                       a.display_name AS doc_a_name,
                       b.display_name AS doc_b_name
                FROM comparisons c
                JOIN documents a ON c.doc_a_id = a.id
                JOIN documents b ON c.doc_b_id = b.id
                WHERE c.client_id = ?
                ORDER BY c.created_at DESC LIMIT ?
                """,
                (client_id, limit),
            ).fetchall()
        return [dict(r) for r in rows]

    # -- V8: Usage Ledger CRUD ----------------------------------------------

    def log_usage(self, entry: dict) -> None:
        """Append a single API call to the cost ledger."""
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO usage_log
                    (session_id, client_id, document_id, operation,
                     model_provider, model_name,
                     input_tokens, output_tokens, estimated_cost)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    entry.get("session_id"),
                    entry.get("client_id"),
                    entry.get("document_id"),
                    entry["operation"],
                    entry["model_provider"],
                    entry["model_name"],
                    entry.get("input_tokens", 0),
                    entry.get("output_tokens", 0),
                    entry.get("estimated_cost", 0.0),
                ),
            )
            conn.commit()

    def get_usage_summary(
        self,
        client_id: str | None = None,
        since: str | None = None,
    ) -> list[dict]:
        """
        Aggregate usage by model, optionally filtered by client and date.

        Args:
            client_id: Filter to a specific client. None = all clients.
            since: ISO date string lower bound, e.g. '2026-02-01'.

        Returns:
            List of dicts: model_provider, model_name, total_calls,
                           total_input_tokens, total_output_tokens, total_cost.
        """
        clauses, params = [], []
        if client_id:
            clauses.append("client_id = ?")
            params.append(client_id)
        if since:
            clauses.append("timestamp >= ?")
            params.append(since)
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""

        with self._connect() as conn:
            rows = conn.execute(
                f"""
                SELECT model_provider, model_name,
                       COUNT(*)           AS total_calls,
                       SUM(input_tokens)  AS total_input_tokens,
                       SUM(output_tokens) AS total_output_tokens,
                       SUM(estimated_cost) AS total_cost
                FROM usage_log {where}
                GROUP BY model_provider, model_name
                ORDER BY total_cost DESC
                """,
                params,
            ).fetchall()
        return [dict(r) for r in rows]

    def get_daily_burn(self, client_id: str | None = None, days: int = 30) -> list[dict]:
        """Return day-by-day cost totals for the last N days."""
        clauses = [f"timestamp >= datetime('now', '-{days} days')"]
        params = []
        if client_id:
            clauses.append("client_id = ?")
            params.append(client_id)
        where = "WHERE " + " AND ".join(clauses)

        with self._connect() as conn:
            rows = conn.execute(
                f"""
                SELECT DATE(timestamp) AS day,
                       COUNT(*)        AS calls,
                       SUM(estimated_cost) AS cost
                FROM usage_log {where}
                GROUP BY day
                ORDER BY day DESC
                """,
                params,
            ).fetchall()
        return [dict(r) for r in rows]

    def get_session_usage(self, session_id: str) -> dict:
        """Return token totals for the current browser session (for live badge)."""
        with self._connect() as conn:
            row = conn.execute(
                """
                SELECT COALESCE(SUM(input_tokens + output_tokens), 0) AS total_tokens,
                       COALESCE(SUM(estimated_cost), 0.0) AS total_cost
                FROM usage_log
                WHERE session_id = ?
                """,
                (session_id,),
            ).fetchone()
        return dict(row) if row else {"total_tokens": 0, "total_cost": 0.0}

    # -- V9: Extracted Drafts CRUD ------------------------------------------

    def save_draft(
        self,
        document_id: str,
        page_number: int,
        version_type: str,
        line_items: list | dict,
        notes: str = "",
        saved_by: str = "dev_admin",
    ) -> None:
        """
        Upsert a draft for a single page.

        version_type must be 'ai_raw' or 'human_edited'.
        line_items accepts either:
          - list  → Table mode (list of line-item dicts)
          - dict  → Prose mode ({"_type": "prose", "text": "..."})
        The UNIQUE(document_id, page_number, version_type) constraint uses
        ON CONFLICT REPLACE, so calling this always writes the latest version.
        """
        now = datetime.utcnow().isoformat()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO extracted_drafts
                    (document_id, page_number, version_type,
                     content_json, notes, saved_at, saved_by)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    document_id,
                    page_number,
                    version_type,
                    json.dumps(line_items, ensure_ascii=False),
                    notes or "",
                    now,
                    saved_by,
                ),
            )
            conn.commit()

    def get_draft(
        self,
        document_id: str,
        page_number: int,
        version_type: str = "human_edited",
    ) -> dict | None:
        """
        Fetch a single draft.  Returns a dict with keys:
            line_items (list), notes (str), saved_at (str), saved_by (str)
        or None if no matching row exists.
        """
        with self._connect() as conn:
            row = conn.execute(
                """
                SELECT content_json, notes, saved_at, saved_by
                FROM extracted_drafts
                WHERE document_id = ? AND page_number = ? AND version_type = ?
                """,
                (document_id, page_number, version_type),
            ).fetchone()
        if not row:
            return None
        return {
            "line_items": json.loads(row["content_json"]),
            "notes":      row["notes"] or "",
            "saved_at":   row["saved_at"],
            "saved_by":   row["saved_by"],
        }

    def list_drafts_for_doc(self, document_id: str) -> list[dict]:
        """
        Return a summary (no content_json) of all drafts for a document,
        ordered by page_number.  Useful for knowing which pages have been saved.
        """
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT page_number, version_type, saved_at, saved_by
                FROM extracted_drafts
                WHERE document_id = ?
                ORDER BY page_number, version_type
                """,
                (document_id,),
            ).fetchall()
        return [dict(r) for r in rows]
