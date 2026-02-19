"""
ProjectManager — Local Document Vault persistence layer.

Manages project lifecycle: hashing, deduplication, artifact storage,
and activation (providing paths to artifacts without copying).
V6.5: Deep Clean — Returns absolute paths instead of copying files.
"""
import hashlib
import os
import shutil
import uuid

from core.auth.database import VaultDatabase
try:
    from config import VAULT_PROJECTS_DIR
except ImportError:
    # Fallback if config not found during migration
    VAULT_PROJECTS_DIR = "vault/projects"


class ProjectManager:
    """Orchestrates project CRUD + filesystem artifact storage."""

    def __init__(self, db: VaultDatabase, base_dir: str = VAULT_PROJECTS_DIR):
        self.db = db
        self.base_dir = base_dir
        os.makedirs(self.base_dir, exist_ok=True)

    # -- Hashing ------------------------------------------------------------

    @staticmethod
    def _hash_bytes(data: bytes) -> str:
        return hashlib.sha256(data).hexdigest()

    # -- Project lifecycle --------------------------------------------------

    def get_or_create(
        self,
        user_id: str,
        file1_bytes: bytes,
        file1_name: str,
        file2_bytes: bytes,
        file2_name: str,
    ) -> dict:
        """Find an existing project by content hash, or create a new one.

        Returns a project dict with keys: id, name, is_new, disk_path, etc.
        """
        h1 = self._hash_bytes(file1_bytes)
        h2 = self._hash_bytes(file2_bytes)

        existing = self.db.find_project_by_hashes(h1, h2)
        if existing and os.path.isdir(existing["disk_path"]):
            existing["is_new"] = False
            return existing

        # Create new project
        project_id = uuid.uuid4().hex[:12]
        name = f"{self._short_name(file1_name)} vs {self._short_name(file2_name)}"
        disk_path = os.path.join(self.base_dir, project_id)
        os.makedirs(disk_path, exist_ok=True)

        project = {
            "id": project_id,
            "name": name,
            "user_id": user_id,
            "doc1_filename": file1_name,
            "doc1_hash": h1,
            "doc2_filename": file2_name,
            "doc2_hash": h2,
            "status": "processing",
            "disk_path": disk_path,
            "is_new": True,
        }
        self.db.insert_project(project)
        return project

    def project_dir(self, project_id: str) -> str:
        return os.path.join(self.base_dir, project_id)

    # -- Artifact I/O -------------------------------------------------------

    def save_artifacts(
        self,
        project_id: str,
        doc_key: str,
        text: str,
        summary: str,
        faiss_store,
    ) -> str:
        """Save text, summary, and FAISS index for one document.

        Args:
            project_id: UUID string.
            doc_key: "doc1" or "doc2".
            text: Raw extracted PDF text.
            summary: Generated summary string.
            faiss_store: A FAISS vectorstore object with .save_local().
        
        Returns:
            The absolute path to the saved directory.
        """
        pdir = self.project_dir(project_id)
        doc_dir = os.path.join(pdir, doc_key)
        os.makedirs(doc_dir, exist_ok=True)

        # Save Text
        with open(os.path.join(doc_dir, "raw_text.txt"), "w", encoding="utf-8") as f:
            f.write(text)

        # Save Summary
        with open(os.path.join(doc_dir, "summary.txt"), "w", encoding="utf-8") as f:
            f.write(summary)

        # Save FAISS Index
        # We save it into a subfolder 'faiss_index' inside doc_dir
        faiss_dir = os.path.join(doc_dir, "faiss_index")
        # cleanup old if exists
        if os.path.exists(faiss_dir):
            shutil.rmtree(faiss_dir)
        faiss_store.save_local(faiss_dir)
        
        return doc_dir

    def activate_project(self, project_id: str) -> dict:
        """
        V6.5: Generate absolute paths for the active project.
        Unlike V6.0, this does NOT copy files to the root directory.
        
        Returns:
            dict: {
                "doc1_text": "/abs/path/to/vault/.../raw_text.txt",
                "doc1_index": "/abs/path/to/vault/.../faiss_index",
                "doc1_summary": ...,
                "doc2_text": ...,
                ...
            }
        """
        pdir = os.path.abspath(self.project_dir(project_id))
        
        paths = {}
        for i in [1, 2]:
            doc_key = f"doc{i}"
            base_doc_path = os.path.join(pdir, doc_key)
            
            # Define expected paths
            paths[f"doc{i}_text"] = os.path.join(base_doc_path, "raw_text.txt")
            paths[f"doc{i}_summary"] = os.path.join(base_doc_path, "summary.txt")
            paths[f"doc{i}_index"] = os.path.join(base_doc_path, "faiss_index")
            
        return paths

    def mark_complete(self, project_id: str) -> None:
        self.db.update_project_status(project_id, "complete")

    def get_recent(self, user_id: str, limit: int = 5) -> list[dict]:
        return self.db.list_projects(user_id, limit)

    @staticmethod
    def _short_name(filename: str) -> str:
        """Strip extension and truncate for display."""
        name = os.path.splitext(filename)[0]
        return name[:30] if len(name) > 30 else name