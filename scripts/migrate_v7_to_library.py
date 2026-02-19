"""
V8 Migration Script: Vault Pairs → Document Library

Converts existing V6/V7 pair-based projects into individual V8 library
documents.  This is a NON-DESTRUCTIVE migration:
  - Files are COPIED, never moved or deleted.
  - The original `projects` table is left intact.
  - The original `vault/projects/` directories are left intact.
  - If a file with the same hash already exists in the library, it is
    silently skipped (idempotent — safe to run multiple times).

Usage:
    cd v2_enterprise-audit-demo
    python scripts/migrate_v7_to_library.py

    # Dry-run mode (prints what would happen, touches nothing):
    python scripts/migrate_v7_to_library.py --dry-run

    # Specify a different client ID:
    python scripts/migrate_v7_to_library.py --client-id acme_corp

Exit codes:
    0 — success (or nothing to migrate)
    1 — partial failure (some files could not be copied)
"""
import argparse
import hashlib
import json
import os
import shutil
import sys
import uuid

# ---------------------------------------------------------------------------
# Bootstrap: ensure the project root is on the Python path so we can import
# config and core modules regardless of where the script is invoked from.
# ---------------------------------------------------------------------------
_SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
_PROJECT_ROOT = os.path.dirname(_SCRIPT_DIR)
if _PROJECT_ROOT not in sys.path:
    sys.path.insert(0, _PROJECT_ROOT)

from config import VAULT_PROJECTS_DIR, VAULT_LIBRARY_PATH, DEFAULT_CLIENT_ID
from core.auth.database import VaultDatabase

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _hash_file(path: str) -> str:
    """SHA-256 of file contents."""
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _short_id(file_hash: str) -> str:
    return file_hash[:16]


def _build_capabilities(doc_dir: str) -> dict:
    """
    Inspect a source doc directory and record which artifacts already exist.
    Works for both V6 (doc1/doc2) and V7 (v7_doc_a/v7_doc_b) layouts.
    """
    caps = {}
    if os.path.exists(os.path.join(doc_dir, "raw_text.txt")):
        caps["text"] = True
    if os.path.exists(os.path.join(doc_dir, "chunks.json")):
        caps["chunks"] = True
    if os.path.exists(os.path.join(doc_dir, "faiss_index")):
        caps["embeddings"] = True
    if os.path.exists(os.path.join(doc_dir, "page_texts.json")):
        caps["page_texts"] = True

    # Count rendered pages
    pages_dir = os.path.join(doc_dir, "pages")
    if os.path.isdir(pages_dir):
        png_count = sum(1 for f in os.listdir(pages_dir) if f.endswith(".png"))
        if png_count:
            caps["pages_rendered"] = png_count

    return caps


def _detect_page_count(doc_dir: str) -> int:
    """Try to determine page count from page_map.json."""
    page_map_path = os.path.join(doc_dir, "page_map.json")
    if os.path.exists(page_map_path):
        try:
            with open(page_map_path, "r", encoding="utf-8") as f:
                data = json.load(f)
            return data.get("total_pages", 0)
        except Exception:
            pass

    # Fallback: count rendered PNGs
    pages_dir = os.path.join(doc_dir, "pages")
    if os.path.isdir(pages_dir):
        return sum(1 for f in os.listdir(pages_dir) if f.endswith(".png"))

    return 0


def _copy_artifacts(src_dir: str, dst_dir: str, dry_run: bool) -> None:
    """
    Mirror src_dir → dst_dir, mapping V6/V7 artifact names to V8 names.

    V6/V7 name          → V8 name
    ----------------------------------
    raw_text.txt        → raw_text.txt     (same)
    summary.txt         → summary.txt      (same)
    page_texts.json     → page_texts.json  (same)
    page_map.json       → page_map.json    (same)
    chunks.json         → chunks.json      (same)
    faiss_index/        → faiss_index/     (same)
    pages/              → pages/           (same)
    originals/source.pdf → original.pdf   (V7 specific — rename)
    """
    if not dry_run:
        os.makedirs(dst_dir, exist_ok=True)
        for subdir in ("pages", "tables", "xbrl"):
            os.makedirs(os.path.join(dst_dir, subdir), exist_ok=True)

    # Plain file artifacts
    file_map = {
        "raw_text.txt":   "raw_text.txt",
        "summary.txt":    "summary.txt",
        "page_texts.json": "page_texts.json",
        "page_map.json":  "page_map.json",
        "chunks.json":    "chunks.json",
    }
    for src_name, dst_name in file_map.items():
        src_path = os.path.join(src_dir, src_name)
        if os.path.exists(src_path):
            dst_path = os.path.join(dst_dir, dst_name)
            if not dry_run and not os.path.exists(dst_path):
                shutil.copy2(src_path, dst_path)

    # Directory artifacts (faiss_index, pages)
    for dir_name in ("faiss_index", "pages"):
        src_path = os.path.join(src_dir, dir_name)
        if os.path.isdir(src_path):
            dst_path = os.path.join(dst_dir, dir_name)
            if not dry_run and not os.path.isdir(dst_path):
                shutil.copytree(src_path, dst_path)

    # V7-specific: originals/source.pdf → original.pdf
    v7_pdf = os.path.join(src_dir, "originals", "source.pdf")
    dst_pdf = os.path.join(dst_dir, "original.pdf")
    if os.path.exists(v7_pdf) and not os.path.exists(dst_pdf):
        if not dry_run:
            shutil.copy2(v7_pdf, dst_pdf)


# ---------------------------------------------------------------------------
# Migration strategies
# ---------------------------------------------------------------------------

class MigrationResult:
    def __init__(self):
        self.migrated: list[dict] = []
        self.skipped_dedup: list[str] = []
        self.skipped_no_source: list[str] = []
        self.errors: list[tuple[str, str]] = []  # (path, error_message)

    def print_summary(self):
        print("\n" + "=" * 60)
        print("MIGRATION SUMMARY")
        print("=" * 60)
        print(f"  Migrated:          {len(self.migrated)}")
        print(f"  Skipped (dedup):   {len(self.skipped_dedup)}")
        print(f"  Skipped (no PDF):  {len(self.skipped_no_source)}")
        print(f"  Errors:            {len(self.errors)}")
        if self.errors:
            print("\nERRORS:")
            for path, msg in self.errors:
                print(f"  {path}: {msg}")
        print("=" * 60)


def migrate_v6_project(
    project_dir: str,
    client_id: str,
    library_path: str,
    db: VaultDatabase,
    dry_run: bool,
    result: MigrationResult,
) -> None:
    """
    Migrate a V6-style pair (doc1/ + doc2/) into two library documents.
    V6 projects do NOT have an original PDF stored — only text artifacts.
    """
    for doc_key in ("doc1", "doc2"):
        doc_dir = os.path.join(project_dir, doc_key)
        if not os.path.isdir(doc_dir):
            continue

        text_path = os.path.join(doc_dir, "raw_text.txt")
        if not os.path.exists(text_path):
            result.skipped_no_source.append(doc_dir)
            print(f"  SKIP (no text): {doc_dir}")
            continue

        # Hash the text file as a stand-in (no original PDF available)
        file_hash = _hash_file(text_path)
        doc_id = _short_id(file_hash)

        existing = db.get_document_by_hash(client_id, file_hash)
        if existing:
            result.skipped_dedup.append(doc_dir)
            print(f"  SKIP (dedup): {doc_dir} → already in library as {doc_id}")
            continue

        project_name = os.path.basename(project_dir)
        label = "Original" if doc_key == "doc1" else "Revised"
        display_name = f"{project_name} [{label}]"
        dst_dir = os.path.join(library_path, doc_id)

        print(f"  MIGRATE (V6): {doc_dir} → {dst_dir}")
        if dry_run:
            result.migrated.append({"id": doc_id, "name": display_name, "dry": True})
            continue

        try:
            _copy_artifacts(doc_dir, dst_dir, dry_run=False)
            caps = _build_capabilities(doc_dir)
            db.insert_document({
                "id":            doc_id,
                "client_id":     client_id,
                "file_hash":     file_hash,
                "display_name":  display_name,
                "original_name": f"{project_name}_{doc_key}.pdf",
                "file_size":     os.path.getsize(text_path),
                "page_count":    _detect_page_count(doc_dir),
                "doc_type":      "migrated_v6",
                "capabilities":  caps,
                "disk_path":     dst_dir,
                "status":        "text_ready" if caps.get("text") else "uploaded",
            })
            result.migrated.append({"id": doc_id, "name": display_name})
        except Exception as exc:
            result.errors.append((doc_dir, str(exc)))
            print(f"  ERROR: {exc}")


def migrate_v7_project(
    project_dir: str,
    client_id: str,
    library_path: str,
    db: VaultDatabase,
    dry_run: bool,
    result: MigrationResult,
) -> None:
    """
    Migrate a V7-style project (v7_doc_a/ + v7_doc_b/) into two library documents.
    V7 projects store the original PDF under originals/source.pdf.
    """
    for doc_key in ("doc_a", "doc_b"):
        doc_dir = os.path.join(project_dir, f"v7_{doc_key}")
        if not os.path.isdir(doc_dir):
            continue

        pdf_path = os.path.join(doc_dir, "originals", "source.pdf")
        if not os.path.exists(pdf_path):
            # Fall back to hashing raw_text.txt if no PDF
            text_path = os.path.join(doc_dir, "raw_text.txt")
            if not os.path.exists(text_path):
                result.skipped_no_source.append(doc_dir)
                print(f"  SKIP (no source): {doc_dir}")
                continue
            hash_source = text_path
            has_pdf = False
        else:
            hash_source = pdf_path
            has_pdf = True

        file_hash = _hash_file(hash_source)
        doc_id = _short_id(file_hash)

        existing = db.get_document_by_hash(client_id, file_hash)
        if existing:
            result.skipped_dedup.append(doc_dir)
            print(f"  SKIP (dedup): {doc_dir} → already in library as {doc_id}")
            continue

        project_name = os.path.basename(project_dir)
        label = "A" if doc_key == "doc_a" else "B"
        display_name = f"{project_name} [Doc {label}]"
        dst_dir = os.path.join(library_path, doc_id)

        print(f"  MIGRATE (V7): {doc_dir} → {dst_dir}")
        if dry_run:
            result.migrated.append({"id": doc_id, "name": display_name, "dry": True})
            continue

        try:
            _copy_artifacts(doc_dir, dst_dir, dry_run=False)

            # If original PDF exists, also place it as original.pdf in dst
            if has_pdf:
                dst_pdf = os.path.join(dst_dir, "original.pdf")
                if not os.path.exists(dst_pdf):
                    shutil.copy2(pdf_path, dst_pdf)
                file_size = os.path.getsize(pdf_path)
            else:
                file_size = 0

            caps = _build_capabilities(doc_dir)
            db.insert_document({
                "id":            doc_id,
                "client_id":     client_id,
                "file_hash":     file_hash,
                "display_name":  display_name,
                "original_name": f"{project_name}_{doc_key}.pdf",
                "file_size":     file_size,
                "page_count":    _detect_page_count(doc_dir),
                "doc_type":      "migrated_v7",
                "capabilities":  caps,
                "disk_path":     dst_dir,
                "status":        "ready" if caps.get("embeddings") else
                                 "text_ready" if caps.get("text") else "uploaded",
            })
            result.migrated.append({"id": doc_id, "name": display_name})
        except Exception as exc:
            result.errors.append((doc_dir, str(exc)))
            print(f"  ERROR: {exc}")


# ---------------------------------------------------------------------------
# Main entry point
# ---------------------------------------------------------------------------

def run_migration(client_id: str, dry_run: bool) -> MigrationResult:
    db_path = os.path.join(_PROJECT_ROOT, "vault.db")
    db = VaultDatabase(db_path=db_path)

    library_path = VAULT_LIBRARY_PATH
    if not dry_run:
        os.makedirs(library_path, exist_ok=True)

    result = MigrationResult()

    if not os.path.isdir(VAULT_PROJECTS_DIR):
        print(f"No vault/projects directory found at: {VAULT_PROJECTS_DIR}")
        print("Nothing to migrate.")
        return result

    project_dirs = sorted(os.listdir(VAULT_PROJECTS_DIR))
    print(f"Found {len(project_dirs)} entries in vault/projects/")
    print(f"Target library: {library_path}")
    print(f"Client ID: {client_id}")
    if dry_run:
        print("[DRY RUN — no files will be written]\n")
    else:
        print()

    for name in project_dirs:
        full_path = os.path.join(VAULT_PROJECTS_DIR, name)
        if not os.path.isdir(full_path):
            continue

        print(f"\nProject: {name}")

        if name.startswith("v7_"):
            # V7 visual-lab project
            migrate_v7_project(full_path, client_id, library_path, db, dry_run, result)
        else:
            # V6 pair project (doc1/ + doc2/ layout)
            has_v6_docs = any(
                os.path.isdir(os.path.join(full_path, d))
                for d in ("doc1", "doc2")
            )
            if has_v6_docs:
                migrate_v6_project(full_path, client_id, library_path, db, dry_run, result)
            else:
                print(f"  SKIP (unrecognised layout): {name}")

    return result


def main():
    parser = argparse.ArgumentParser(
        description="Migrate V6/V7 vault pairs into V8 Document Library."
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Print what would be done without writing any files.",
    )
    parser.add_argument(
        "--client-id",
        default=DEFAULT_CLIENT_ID,
        help=f"Client ID for the library. Default: '{DEFAULT_CLIENT_ID}'",
    )
    args = parser.parse_args()

    result = run_migration(client_id=args.client_id, dry_run=args.dry_run)
    result.print_summary()

    sys.exit(1 if result.errors else 0)


if __name__ == "__main__":
    main()
