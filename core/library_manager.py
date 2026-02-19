"""
LibraryManager — V8 Document Library persistence layer.

Replaces project_manager.py for new-style single-file management.
Files are uploaded once, stored forever, and can be selected for any
operation (comparison, audit, table extraction) without re-processing.

Vault layout (per client):
    vault/clients/{client_id}/library/{doc_id}/
        original.pdf
        raw_text.txt
        summary.txt
        page_texts.json
        page_map.json
        chunks.json
        faiss_index/
        pages/
        tables/      ← Phase 8C
        xbrl/        ← Phase 8C

The `capabilities` JSON column in the `documents` table tracks which
artifacts are present, so the UI never has to scan the filesystem.
"""
import hashlib
import json
import os
import shutil
import uuid
from datetime import datetime

from core.auth.database import VaultDatabase

try:
    from config import VAULT_LIBRARY_PATH, DEFAULT_CLIENT_ID, estimate_cost
except ImportError:
    VAULT_LIBRARY_PATH = "vault/clients/default/library"
    DEFAULT_CLIENT_ID = "default"

    def estimate_cost(provider, model, input_tokens, output_tokens):
        return 0.0


# ---------------------------------------------------------------------------
# LibraryManager
# ---------------------------------------------------------------------------

class LibraryManager:
    """Orchestrates the V8 per-client document library."""

    def __init__(self, db: VaultDatabase, library_path: str = VAULT_LIBRARY_PATH):
        self.db = db
        self.library_path = library_path
        os.makedirs(self.library_path, exist_ok=True)

    # -----------------------------------------------------------------------
    # Core helpers
    # -----------------------------------------------------------------------

    @staticmethod
    def _hash_bytes(data: bytes) -> str:
        return hashlib.sha256(data).hexdigest()

    @staticmethod
    def _short_id(file_hash: str) -> str:
        """First 16 hex chars used as the document ID and directory name."""
        return file_hash[:16]

    def _doc_dir(self, doc_id: str) -> str:
        return os.path.join(self.library_path, doc_id)

    # -----------------------------------------------------------------------
    # Upload & ingestion
    # -----------------------------------------------------------------------

    def upload_document(
        self,
        file_bytes: bytes,
        filename: str,
        client_id: str = DEFAULT_CLIENT_ID,
        doc_type: str = "unknown",
    ) -> dict:
        """
        Hash the file, deduplicate, create library directory, and register
        in the database.  Does NOT extract text or render pages — those are
        separate pipeline steps so the caller controls timing.

        Returns:
            dict with keys: id, is_new, disk_path, display_name, status, ...
            `is_new=False` means the file was already in the library.
        """
        file_hash = self._hash_bytes(file_bytes)
        doc_id = self._short_id(file_hash)

        # Deduplication check
        existing = self.db.get_document_by_hash(client_id, file_hash)
        if existing and os.path.isdir(existing["disk_path"]):
            existing["is_new"] = False
            return existing

        # Create library directory
        doc_dir = self._doc_dir(doc_id)
        os.makedirs(doc_dir, exist_ok=True)

        # Write original PDF
        pdf_path = os.path.join(doc_dir, "original.pdf")
        with open(pdf_path, "wb") as f:
            f.write(file_bytes)

        # Create artifact subdirectories (empty — filled by pipeline steps)
        for subdir in ("pages", "tables", "xbrl"):
            os.makedirs(os.path.join(doc_dir, subdir), exist_ok=True)

        # Strip extension for a clean default display name
        base_name = os.path.splitext(filename)[0][:80]

        doc = {
            "id":           doc_id,
            "client_id":    client_id,
            "file_hash":    file_hash,
            "display_name": base_name,
            "original_name": filename,
            "file_size":    len(file_bytes),
            "page_count":   0,        # updated after text extraction
            "doc_type":     doc_type,
            "capabilities": {},
            "disk_path":    doc_dir,
            "status":       "uploaded",
            "is_new":       True,
        }
        self.db.insert_document(doc)
        return doc

    # -----------------------------------------------------------------------
    # Artifact registration (called by the processing pipeline)
    # -----------------------------------------------------------------------

    def mark_text_ready(self, doc_id: str, page_count: int) -> None:
        """Record that text extraction + chunking artifacts are on disk."""
        doc = self.db.get_document(doc_id)
        if not doc:
            return
        caps = doc.get("capabilities", {})
        caps["text"] = True
        caps["chunks"] = True
        self.db.update_document(doc_id, {
            "capabilities": caps,
            "page_count": page_count,
            "status": "text_ready",
        })

    def mark_embeddings_ready(self, doc_id: str) -> None:
        """Record that FAISS index is on disk."""
        doc = self.db.get_document(doc_id)
        if not doc:
            return
        caps = doc.get("capabilities", {})
        caps["embeddings"] = True
        self.db.update_document(doc_id, {
            "capabilities": caps,
            "status": "ready",
        })

    def mark_pages_rendered(self, doc_id: str, count: int) -> None:
        """Update the rendered page count (accumulates across partial renders)."""
        doc = self.db.get_document(doc_id)
        if not doc:
            return
        caps = doc.get("capabilities", {})
        caps["pages_rendered"] = count
        self.db.update_document(doc_id, {"capabilities": caps})

    def mark_tables_extracted(self, doc_id: str, count: int) -> None:
        """Record Phase 8C table extraction results."""
        doc = self.db.get_document(doc_id)
        if not doc:
            return
        caps = doc.get("capabilities", {})
        caps["tables_extracted"] = count
        self.db.update_document(doc_id, {"capabilities": caps})

    def mark_error(self, doc_id: str, message: str) -> None:
        doc = self.db.update_document(doc_id, {"status": "error"})

    # -----------------------------------------------------------------------
    # Path resolution (the central artifact resolver)
    # -----------------------------------------------------------------------

    def resolve_paths(self, doc_id: str) -> dict | None:
        """
        Given a document ID, return a dict of all expected artifact paths.
        Callers should check whether paths exist before using them.

        Returns None if the document is not in the database.
        """
        doc = self.db.get_document(doc_id)
        if not doc:
            return None
        base = doc["disk_path"]
        return {
            # Source
            "original_pdf":  os.path.join(base, "original.pdf"),
            # Text pipeline (Phase 8A)
            "text":          os.path.join(base, "raw_text.txt"),
            "summary":       os.path.join(base, "summary.txt"),
            "page_texts":    os.path.join(base, "page_texts.json"),
            "page_map":      os.path.join(base, "page_map.json"),
            "chunks":        os.path.join(base, "chunks.json"),
            # Embeddings (Phase 8A)
            "faiss_index":   os.path.join(base, "faiss_index"),
            # Images (Phase 8A)
            "pages_dir":     os.path.join(base, "pages"),
            # Extraction (Phase 8C)
            "tables_dir":    os.path.join(base, "tables"),
            "xbrl_dir":      os.path.join(base, "xbrl"),
            # Metadata
            "doc_id":        doc_id,
            "display_name":  doc["display_name"],
            "capabilities":  doc["capabilities"],
            "page_count":    doc["page_count"],
            "status":        doc["status"],
        }

    # -----------------------------------------------------------------------
    # Queries (used by UI dropdowns)
    # -----------------------------------------------------------------------

    def list_documents(
        self,
        client_id: str = DEFAULT_CLIENT_ID,
        status_filter: str | None = "ready",
    ) -> list[dict]:
        """
        Return all library documents for a client.

        Args:
            status_filter: If set, only return documents with this status.
                           Pass None to return all (including 'text_ready', etc.)
        """
        docs = self.db.list_documents(client_id)
        if status_filter:
            docs = [d for d in docs if d["status"] == status_filter]
        return docs

    def get_document(self, doc_id: str) -> dict | None:
        """Fetch document metadata from DB."""
        return self.db.get_document(doc_id)

    def list_for_dropdown(
        self, client_id: str = DEFAULT_CLIENT_ID
    ) -> list[tuple[str, str]]:
        """
        Return (doc_id, label) pairs for use in st.selectbox.
        Label format: "display_name (N pages)"
        Only includes documents with status 'ready' or 'text_ready'.
        """
        docs = self.db.list_documents(client_id)
        usable = [
            d for d in docs
            if d["status"] in ("ready", "text_ready", "uploaded")
        ]
        return [
            (d["id"], f"{d['display_name']} ({d['page_count']} pages)")
            for d in usable
        ]

    # -----------------------------------------------------------------------
    # Rename / Delete
    # -----------------------------------------------------------------------

    def rename_document(self, doc_id: str, new_name: str) -> None:
        """Update the user-visible display name (does not touch disk)."""
        self.db.update_document(doc_id, {"display_name": new_name.strip()})

    def delete_document(self, doc_id: str, remove_files: bool = True) -> None:
        """
        Remove a document from the library.

        Args:
            remove_files: If True (default), delete the artifact directory.
                          Pass False to do a DB-only soft-delete (for debugging).
        """
        doc = self.db.get_document(doc_id)
        if not doc:
            return
        if remove_files and os.path.isdir(doc["disk_path"]):
            shutil.rmtree(doc["disk_path"])
        self.db.delete_document(doc_id)

    # -----------------------------------------------------------------------
    # Comparison records
    # -----------------------------------------------------------------------

    def create_comparison(
        self,
        client_id: str,
        doc_a_id: str,
        doc_b_id: str,
        comparison_type: str = "visual",
    ) -> str:
        """Register a new comparison and return its ID."""
        comp_id = uuid.uuid4().hex[:12]
        self.db.insert_comparison({
            "id":              comp_id,
            "client_id":       client_id,
            "doc_a_id":        doc_a_id,
            "doc_b_id":        doc_b_id,
            "comparison_type": comparison_type,
            "status":          "pending",
        })
        return comp_id

    def finish_comparison(self, comp_id: str, results_path: str) -> None:
        """Mark a comparison as complete and record the results path."""
        # Direct DB update — no dedicated method needed on VaultDatabase
        with self.db._connect() as conn:
            conn.execute(
                "UPDATE comparisons SET status = 'complete', results_path = ? WHERE id = ?",
                (results_path, comp_id),
            )
            conn.commit()
